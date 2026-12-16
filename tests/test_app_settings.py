from hexmap.model.app_settings import AppDefaults, defaults_path, load_defaults, save_defaults
from hexmap.model.geometry import Orientation
from hexmap.model.world import WorldSettings, Wrap


def test_defaults_when_no_file():
    d = load_defaults()
    assert (d.width, d.height, d.orientation, d.wrap) == (100, 75, Orientation.FLAT, Wrap.OFF)


def test_save_and_load_defaults():
    save_defaults(AppDefaults(40, 30, Orientation.POINTY, Wrap.BOTH, WorldSettings(vision_max=10)))
    d = load_defaults()
    assert (d.width, d.height, d.orientation, d.wrap) == (40, 30, Orientation.POINTY, Wrap.BOTH)
    assert d.world.vision_max == 10


def test_bad_defaults_file_falls_back():
    p = defaults_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('{"width": 5000, "orientation": "sideways", "world": {"vision_max": 9, "bogus": 1}}')
    d = load_defaults()
    assert d.width == 100 and d.orientation is Orientation.FLAT
    assert d.world.vision_max == 9
