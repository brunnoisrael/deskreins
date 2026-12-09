from openagi_desktop.config import Config, load_config, save_config


def test_config_roundtrip(tmp_path):
    p = tmp_path / "config.toml"
    cfg = Config(allowed_apps={"notepad.exe"}, denied_apps=set())
    save_config(cfg, p); assert load_config(p) == cfg


def test_config_defaults_when_missing(tmp_path):
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg.max_image_edge == 1568 and cfg.stop_hotkey == "ctrl+alt+pause"
