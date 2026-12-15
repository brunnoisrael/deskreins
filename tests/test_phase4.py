from __future__ import annotations

from pathlib import Path

from deskreins.actionlog import ActionLog, session_report
from deskreins.bandit import ExecutionBandit
from deskreins.i18n import set_language, t
from deskreins.resolver import ConformalResolver
from deskreins.uia import Element


def test_conformal_resolver_selects_clear_winner_and_abstains_on_tie():
    r = ConformalResolver()
    e_save = Element(1, "Save", "Button", (100, 100, 180, 130), frozenset({"invoke"}), False, True, 1)
    e_cancel = Element(2, "Cancel", "Button", (200, 100, 280, 130), frozenset({"invoke"}), False, True, 1)
    res = r.resolve([e_save, e_cancel], query="Save", point=(140, 115), exe="notepad.exe")
    assert not res.ambiguous and res.chosen == e_save and res.margin > 0.5

    # Two identical buttons: must abstain with ambiguous=True and return prediction_set
    e_ok1 = Element(3, "OK", "Button", (10, 10, 50, 30), frozenset({"invoke"}), False, True, 1)
    e_ok2 = Element(4, "OK", "Button", (10, 40, 50, 60), frozenset({"invoke"}), False, True, 1)
    tie = r.resolve([e_ok1, e_ok2], query="OK", exe="notepad.exe")
    assert tie.ambiguous and tie.chosen is None and len(tie.prediction_set) == 2

    # Mondrian calibration lowers threshold after enough samples
    r.calibrate("notepad.exe", [0.05] * 35)
    assert r.threshold_for("notepad.exe") == 0.05


def test_execution_bandit_learns_best_arm():
    b = ExecutionBandit(seed=42)
    try:
        for _ in range(15):
            b.update("notepad.exe", "Button", "click", "uia", True)
            b.update("notepad.exe", "Button", "click", "postmessage", False)
        picks = [b.select("notepad.exe", "Button", "click", ["uia", "postmessage"]) for _ in range(10)]
        assert picks.count("uia") >= 8
    finally:
        b.close()


def test_session_report_and_spanish_i18n(tmp_path: Path):
    log_path = tmp_path / "actions.jsonl"
    log = ActionLog(log_path)
    log.write("click", "click Save", {"target": 2}, "ok: left click\nafter: changed", sensitive=False)
    log.write("key", "save file", {"keys": "ctrl+s"}, "ok: pressed\nafter: no_change", sensitive=False)
    rep = session_report(log_path)
    assert f"session={log.session}" in rep
    assert "steps=2" in rep and "click Save" in rep

    prev = set_language("es")
    try:
        assert prev == "es"
        assert t("btn.stop") == "Detener"
    finally:
        set_language("en")
