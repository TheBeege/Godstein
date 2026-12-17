"""Build the installable app.

    python packaging/build.py exe   # Windows: dist/Hexmap-<version>-windows-x64.exe (one file)
    python packaging/build.py deb   # Linux:   dist/hexmap_<version>_<arch>_<PC|RaspberryPi-ARM>.deb
    python packaging/build.py portable  # Linux: dist/Hexmap-<version>-linux-<arch>-<PC|RaspberryPi-ARM> (one file)

Run it from the repository root, in an environment where the app and PyInstaller
are installed (pip install . pyinstaller). Each build is checked by running the
finished program with --self-test, which draws and exports a small world.
"""

from __future__ import annotations

import os
import platform
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / "packaging"
BUILD = ROOT / "build"
DIST = ROOT / "dist"
NAME = "hexmap"


def version() -> str:
    from hexmap import __version__

    return __version__


def pyinstaller(onefile: bool) -> Path:
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--name", "Hexmap" if onefile else NAME,
        "--windowed",
        "--collect-data", "hexmap",
        "--icon", str(PACKAGING / "hexmap.ico"),
        "--distpath", str(BUILD / "pyinstaller"),
        "--workpath", str(BUILD / "work"),
        "--specpath", str(BUILD),
        "--onefile" if onefile else "--onedir",
        str(PACKAGING / "launcher.py"),
    ]
    subprocess.run(args, check=True, cwd=ROOT)
    out = BUILD / "pyinstaller"
    if not onefile:
        return out / NAME
    return out / ("Hexmap.exe" if sys.platform == "win32" else "Hexmap")


def self_test(program: Path) -> None:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", HEXMAP_CONFIG_DIR=str(BUILD / "selftest-config"))
    result = subprocess.run([str(program), "--self-test"], env=env, timeout=600)
    if result.returncode != 0:
        sys.exit(f"The built program failed its self-test ({program})")
    print(f"Self-test passed: {program}")


def build_exe() -> Path:
    exe = pyinstaller(onefile=True)
    self_test(exe)
    DIST.mkdir(exist_ok=True)
    target = DIST / f"Hexmap-{version()}-windows-x64.exe"
    shutil.copy2(exe, target)
    return target


def deb_arch() -> str:
    try:
        return subprocess.run(["dpkg", "--print-architecture"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine(), platform.machine())


def arch_label(arch: str) -> str:
    """The label after the architecture that tells people which file is theirs."""
    return {"amd64": "PC", "arm64": "RaspberryPi-ARM"}.get(arch, arch)


def build_portable() -> Path:
    """Linux: the whole app in one file that runs without installing anything."""
    program = pyinstaller(onefile=True)
    self_test(program)
    arch = deb_arch()
    DIST.mkdir(exist_ok=True)
    target = DIST / f"Hexmap-{version()}-linux-{arch}-{arch_label(arch)}"
    shutil.copy2(program, target)
    target.chmod(0o755)
    return target


def build_deb() -> Path:
    bundle = pyinstaller(onefile=False)
    self_test(bundle / NAME)
    arch, ver = deb_arch(), version()
    root = BUILD / "deb" / f"{NAME}_{ver}_{arch}"
    if root.exists():
        shutil.rmtree(root)
    shutil.copytree(bundle, root / "opt" / NAME, symlinks=True)
    (root / "usr" / "bin").mkdir(parents=True)
    os.symlink(f"/opt/{NAME}/{NAME}", root / "usr" / "bin" / NAME)
    for src, dest in (
        (PACKAGING / "linux" / "hexmap.desktop", "usr/share/applications/hexmap.desktop"),
        (PACKAGING / "linux" / "hexmap-mime.xml", "usr/share/mime/packages/hexmap.xml"),
        (ROOT / "src" / "hexmap" / "data" / "app_icon.png", "usr/share/icons/hicolor/256x256/apps/hexmap.png"),
    ):
        (root / dest).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, root / dest)
    installed_kb = sum(f.stat().st_size for f in root.rglob("*") if f.is_file() and not f.is_symlink()) // 1024
    control = (PACKAGING / "linux" / "control").read_text("utf-8").format(version=ver, arch=arch, size=installed_kb)
    (root / "DEBIAN").mkdir()
    (root / "DEBIAN" / "control").write_text(control, "utf-8")
    for d in [root, *root.rglob("*")]:  # dpkg wants sane permissions
        if d.is_symlink():
            continue
        mode = d.stat().st_mode
        if d.is_dir() or mode & stat.S_IXUSR:
            d.chmod(0o755)
        else:
            d.chmod(0o644)
    DIST.mkdir(exist_ok=True)
    # The architecture stays in the name dpkg expects; the label after it tells people
    # which file is theirs.
    target = DIST / f"{NAME}_{ver}_{arch}_{arch_label(arch)}.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(root), str(target)], check=True)
    return target


if __name__ == "__main__":
    kind = sys.argv[1] if len(sys.argv) > 1 else ""
    if kind == "exe":
        print(build_exe())
    elif kind == "deb":
        print(build_deb())
    elif kind == "portable":
        print(build_portable())
    else:
        sys.exit(__doc__)
