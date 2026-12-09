import pytest

from openagi_desktop.keys import VK_CONTROL, VK_SHIFT, is_forbidden, parse_keys


def test_parse_keys():
    assert parse_keys("ctrl+shift+s") == [VK_CONTROL, VK_SHIFT, ord("S")]
    with pytest.raises(ValueError):
        parse_keys("ctrl+banana")


def test_parse_keys_modifiers_first_and_names():
    assert parse_keys("s+ctrl") == [VK_CONTROL, ord("S")]
    assert parse_keys("f24") == [0x87]
    assert parse_keys("pause") == [0x13]
    with pytest.raises(ValueError):
        parse_keys("ctrl+")


def test_forbidden():
    assert is_forbidden(parse_keys("win+r")) and is_forbidden(parse_keys("ctrl+esc"))
    assert not is_forbidden(parse_keys("alt+tab"))
    assert not is_forbidden(parse_keys("ctrl+s"))


def test_insert_key_parses():
    from openagi_desktop.keys import parse_keys as _pk
    assert _pk("shift+insert") == [0x10, 0x2D]
