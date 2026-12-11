import pytest

from openagi_desktop.keys import VK_CONTROL, VK_LWIN, VK_SHIFT, parse_keys


def test_parse_keys():
    assert parse_keys("ctrl+shift+s") == [VK_CONTROL, VK_SHIFT, ord("S")]
    with pytest.raises(ValueError) as e:
        parse_keys("ctrl+banana")
    assert "ctrl+s" in str(e.value)  # error carries a usable example


def test_parse_keys_modifiers_first_and_names():
    assert parse_keys("s+ctrl") == [VK_CONTROL, ord("S")]
    assert parse_keys("f24") == [0x87]
    assert parse_keys("pause") == [0x13]
    with pytest.raises(ValueError):
        parse_keys("")


def test_win_key_is_a_modifier_and_separators_are_lenient():
    assert parse_keys("win+r") == [VK_LWIN, ord("R")]
    assert parse_keys("win,r") == [VK_LWIN, ord("R")]
    assert parse_keys("r+win") == [VK_LWIN, ord("R")]
    assert parse_keys("Win + R") == [VK_LWIN, ord("R")]
    assert parse_keys("cmd+l") == [VK_LWIN, ord("L")]


def test_aliases():
    assert parse_keys("escape") == parse_keys("esc")
    assert parse_keys("return") == parse_keys("enter")
    assert parse_keys("pgdn") == parse_keys("pagedown")
    assert parse_keys("control+a") == parse_keys("ctrl+a")


def test_insert_key_parses():
    assert parse_keys("shift+insert") == [0x10, 0x2D]
