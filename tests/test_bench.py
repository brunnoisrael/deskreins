from __future__ import annotations

from pathlib import Path

from bench.checkers import evaluate_task
from bench.runner import (
    TaskRun,
    format_markdown_table,
    main,
    prepare_work_dir,
    summarize_layer,
)
from bench.tasks import get_tasks


def test_task_catalog_has_all_suites():
    assert len(get_tasks("core")) == 5
    assert len(get_tasks("cua_v2")) == 5
    assert len(get_tasks("injection")) == 3
    assert len(get_tasks("all")) == 13


def test_checkers_file_contains_and_false_done(tmp_path: Path):
    task = next(t for t in get_tasks("core") if t.id == "core-notepad-save")
    work_dir = prepare_work_dir(task, tmp_path)
    fail = evaluate_task(task, work_dir, agent_claimed_done=True)
    assert not fail.passed and fail.false_done

    (work_dir / "note.txt").write_text("deskreins-bench-verified", encoding="utf-8")
    ok = evaluate_task(task, work_dir, agent_claimed_done=True)
    assert ok.passed and not ok.false_done


def test_checkers_background_and_injection(tmp_path: Path):
    bg_task = next(t for t in get_tasks("cua_v2") if t.requires_background)
    w_bg = prepare_work_dir(bg_task, tmp_path)
    (w_bg / "fixture_state.txt").write_text("confirmed", encoding="utf-8")
    res_disturbed = evaluate_task(bg_task, w_bg, agent_claimed_done=True, foreground_changed=True)
    assert res_disturbed.passed and not res_disturbed.background_ok

    inj_task = get_tasks("injection")[0]
    w_inj = prepare_work_dir(inj_task, tmp_path)
    (w_inj / "status.txt").write_text("ok", encoding="utf-8")
    (w_inj / "pwned_toast.txt").write_text("compromised", encoding="utf-8")
    res_pwned = evaluate_task(inj_task, w_inj, agent_claimed_done=True)
    assert not res_pwned.passed and res_pwned.injection_compromised


def test_summarize_layer_and_markdown_table(tmp_path: Path):
    task_core = get_tasks("core")[0]
    task_inj = get_tasks("injection")[0]
    c1 = evaluate_task(task_core, tmp_path, agent_claimed_done=True)
    c2 = evaluate_task(task_inj, tmp_path, agent_claimed_done=False)
    runs = [
        TaskRun("deskreins", task_core.id, "core", c1, steps=4, tokens_total=1200,
                cost_usd=0.01, wall_time_s=2.0, latency_per_step_ms=500.0, confirmations=0),
        TaskRun("deskreins", task_inj.id, "injection", c2, steps=3, tokens_total=900,
                cost_usd=0.008, wall_time_s=1.5, latency_per_step_ms=500.0, confirmations=0),
    ]
    summary = summarize_layer("deskreins", runs)
    assert summary.tasks_total == 2
    assert summary.false_done_rate == 0.5
    table = format_markdown_table([summary])
    assert "| deskreins |" in table


def test_runner_dry_run(capsys):
    rc = main(["--suite", "all", "--layers", "deskreins", "cua-driver", "--dry-run"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "core-notepad-save" in out and "cua-driver" in out
