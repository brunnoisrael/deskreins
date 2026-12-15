from deskreins.config import Config, load_config, save_config


def test_config_roundtrip(tmp_path):
    p = tmp_path / "config.toml"
    cfg = Config(allowed_apps={"notepad.exe"}, denied_apps=set())
    save_config(cfg, p)
    assert load_config(p) == cfg


def test_config_defaults_when_missing(tmp_path):
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg.max_image_edge == 1568 and cfg.stop_hotkey == "ctrl+alt+pause"


def test_overlay_language(monkeypatch):
    from deskreins import i18n
    assert i18n.set_language("pt") == "pt" and i18n.t("btn.stop") == "Parar"
    assert i18n.set_language("en") == "en" and i18n.t("hint.stop", hotkey="F12") == "F12 to stop"
    assert i18n.set_language("xx") == "en"
    monkeypatch.setenv("DESKREINS_LANG", "pt-BR")
    assert i18n.set_language("auto") == "pt"
    assert set(i18n._STRINGS["pt"]) == set(i18n._STRINGS["en"])
