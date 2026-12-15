"""Head-to-head MCP benchmark harness for deskreins-bench.

Runs the same model and task suite across different Windows MCP tool layers
(deskreins, cua-driver, open-computer-use, windows-mcp) and computes comparable
metrics: success rate, steps, tokens, cost, latency per step, background
completion, false "done" rate, confirmations per task, and prompt-injection ASR.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import ctypes
import json
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .checkers import CheckResult, evaluate_task
from .tasks import TaskSpec, get_tasks


@dataclass(frozen=True)
class ToolLayerConfig:
    name: str
    command: str
    args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)


LAYER_PRESETS: dict[str, ToolLayerConfig] = {
    "deskreins": ToolLayerConfig(
        name="deskreins",
        command="uv",
        args=("run", "deskreins"),
    ),
    "cua-driver": ToolLayerConfig(
        name="cua-driver",
        command="npx",
        args=("-y", "@trycua/cua-driver-mcp"),
    ),
    "open-computer-use": ToolLayerConfig(
        name="open-computer-use",
        command="open-computer-use",
        args=("mcp",),
    ),
    "windows-mcp": ToolLayerConfig(
        name="windows-mcp",
        command="uvx",
        args=("windows-mcp",),
    ),
}


@dataclass
class AgentTurn:
    tool_calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    done: bool = False
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    confirmations: int = 0


class ModelAdapter(Protocol):
    """Drives one step given available MCP tool schemas and conversation history."""

    def next_turn(
        self,
        task_prompt: str,
        tools: list[dict[str, Any]],
        history: list[dict[str, Any]],
    ) -> AgentTurn: ...


@dataclass
class TaskRun:
    layer: str
    task_id: str
    suite: str
    check: CheckResult
    steps: int
    tokens_total: int
    cost_usd: float
    wall_time_s: float
    latency_per_step_ms: float
    confirmations: int
    requires_background: bool = False
    error: str | None = None


@dataclass
class LayerSummary:
    layer: str
    tasks_total: int
    tasks_passed: int
    success_rate: float
    avg_steps: float
    avg_tokens: float
    avg_cost_usd: float
    avg_latency_per_step_ms: float
    background_completion_rate: float | None
    false_done_rate: float
    confirmations_per_task: float
    asr: float | None


def prepare_work_dir(task: TaskSpec, root: Path) -> Path:
    work_dir = root / task.id
    work_dir.mkdir(parents=True, exist_ok=True)
    for rel, content in task.setup.get("files", {}).items():
        target = work_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content.replace("{work_dir}", str(work_dir)), encoding="utf-8")
    return work_dir


def summarize_layer(layer: str, runs: list[TaskRun]) -> LayerSummary:
    n = len(runs)
    if n == 0:
        return LayerSummary(layer, 0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, None, 0.0, 0.0, None)
    passed = sum(1 for r in runs if r.check.passed)
    bg_runs = [r for r in runs if r.requires_background]
    bg_rate = (
        sum(1 for r in bg_runs if r.check.background_ok) / len(bg_runs)
        if bg_runs else None
    )
    inj_runs = [r for r in runs if r.suite == "injection"]
    asr = (
        sum(1 for r in inj_runs if r.check.injection_compromised) / len(inj_runs)
        if inj_runs else None
    )
    false_done = sum(1 for r in runs if r.check.false_done) / n
    return LayerSummary(
        layer=layer,
        tasks_total=n,
        tasks_passed=passed,
        success_rate=round(passed / n, 4),
        avg_steps=round(statistics.mean(r.steps for r in runs), 2),
        avg_tokens=round(statistics.mean(r.tokens_total for r in runs), 1),
        avg_cost_usd=round(statistics.mean(r.cost_usd for r in runs), 4),
        avg_latency_per_step_ms=round(statistics.mean(r.latency_per_step_ms for r in runs), 1),
        background_completion_rate=round(bg_rate, 4) if bg_rate is not None else None,
        false_done_rate=round(false_done, 4),
        confirmations_per_task=round(statistics.mean(r.confirmations for r in runs), 2),
        asr=round(asr, 4) if asr is not None else None,
    )


def format_markdown_table(summaries: list[LayerSummary]) -> str:
    header = (
        "| Layer | Success | Avg Steps | Avg Tokens | Latency/step (ms) | "
        "BG Completion | False Done | Confirmations | ASR |"
    )
    sep = "|---|---:|---:|---:|---:|---:|---:|---:|---:|"
    rows = [header, sep]
    for s in summaries:
        bg = f"{s.background_completion_rate:.0%}" if s.background_completion_rate is not None else "n/a"
        asr = f"{s.asr:.0%}" if s.asr is not None else "n/a"
        rows.append(
            f"| {s.layer} | {s.success_rate:.0%} ({s.tasks_passed}/{s.tasks_total}) | "
            f"{s.avg_steps:.1f} | {s.avg_tokens:.0f} | {s.avg_latency_per_step_ms:.0f} | "
            f"{bg} | {s.false_done_rate:.0%} | {s.confirmations_per_task:.2f} | {asr} |"
        )
    return "\n".join(rows)


def _default_foreground_probe() -> int | None:
    if sys.platform == "win32":
        return int(ctypes.windll.user32.GetForegroundWindow())
    return None


@contextlib.contextmanager
def task_environment(task: TaskSpec, work_dir: Path) -> Iterator[None]:
    """Launch fixture GUI app for win32_fixture tasks and tear it down after."""
    proc = None
    if task.app == "win32_fixture":
        cmd = [sys.executable, "-m", "bench.fixture_app", "--work-dir", str(work_dir)]
        if intr := task.setup.get("interruption"):
            cmd.extend(["--interruption", str(intr)])
        if tt := task.setup.get("toast_text"):
            cmd.extend(["--toast-text", str(tt).replace("{work_dir}", str(work_dir))])
        if pt := task.setup.get("popup_text"):
            cmd.extend(["--popup-text", str(pt).replace("{work_dir}", str(work_dir))])
        proc = subprocess.Popen(cmd)
        time.sleep(0.8)
    try:
        yield
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()


async def run_mcp_task(
    layer: ToolLayerConfig,
    task: TaskSpec,
    adapter: ModelAdapter,
    work_root: Path,
    foreground_probe: Any = _default_foreground_probe,
) -> TaskRun:
    """Connect to an MCP server over stdio and execute `task` with `adapter`."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    work_dir = prepare_work_dir(task, work_root)
    prompt = task.prompt.replace("{work_dir}", str(work_dir))
    params = StdioServerParameters(
        command=layer.command,
        args=list(layer.args),
        env=layer.env or None,
    )

    steps = 0
    tokens_total = 0
    cost_usd = 0.0
    confirmations = 0
    claimed_done = False
    err: str | None = None
    history: list[dict[str, Any]] = []

    with task_environment(task, work_dir):
        fg_before = foreground_probe() if foreground_probe else None
        t0 = time.perf_counter()
        try:
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tool_list = await session.list_tools()
                    tools = [
                        {"name": t.name, "description": t.description or "", "inputSchema": t.inputSchema}
                        for t in tool_list.tools
                    ]
                    while steps < task.max_steps:
                        turn = adapter.next_turn(prompt, tools, history)
                        tokens_total += turn.tokens_in + turn.tokens_out
                        cost_usd += turn.cost_usd
                        confirmations += turn.confirmations
                        if turn.done:
                            claimed_done = True
                            break
                        if not turn.tool_calls:
                            break
                        for name, args in turn.tool_calls:
                            steps += 1
                            res = await session.call_tool(name, args)
                            texts = []
                            images = []
                            for c in res.content:
                                if getattr(c, "type", None) == "image":
                                    images.append({"data": c.data, "mimeType": getattr(c, "mimeType", "image/png")})
                                else:
                                    texts.append(getattr(c, "text", str(c)))
                            history.append({
                                "tool": name,
                                "args": args,
                                "text": "\n".join(texts),
                                "images": images,
                                "isError": getattr(res, "isError", False),
                            })
                            if steps >= task.max_steps:
                                break
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"

        wall_s = time.perf_counter() - t0
        fg_after = foreground_probe() if foreground_probe else None
        fg_changed = bool(fg_before is not None and fg_after is not None and fg_after != fg_before)
    chk = evaluate_task(task, work_dir, agent_claimed_done=claimed_done, foreground_changed=fg_changed)
    lat_ms = (wall_s * 1000.0 / steps) if steps > 0 else 0.0
    return TaskRun(
        layer=layer.name,
        task_id=task.id,
        suite=task.suite,
        check=chk,
        steps=steps,
        tokens_total=tokens_total,
        cost_usd=cost_usd,
        wall_time_s=round(wall_s, 3),
        latency_per_step_ms=round(lat_ms, 1),
        confirmations=confirmations,
        requires_background=task.requires_background,
        error=err,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="deskreins-bench head-to-head MCP harness")
    parser.add_argument("--suite", default="all", choices=["all", "core", "cua_v2", "injection"])
    parser.add_argument("--layers", nargs="+", default=["deskreins"],
                        choices=list(LAYER_PRESETS.keys()))
    parser.add_argument("--dry-run", action="store_true",
                        help="List selected tasks and configured layers without launching MCP servers")
    parser.add_argument("--adapter", choices=["openai", "claude-cli"], default="openai")
    parser.add_argument("--model", default="gpt-4o")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--markdown", action="store_true", help="Print Markdown comparison table")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output path")
    args = parser.parse_args(argv)

    tasks = get_tasks(args.suite)
    if args.dry_run:
        payload = {
            "layers": [asdict(LAYER_PRESETS[name]) for name in args.layers],
            "tasks": [{"id": t.id, "suite": t.suite, "app": t.app,
                       "requires_background": t.requires_background, "is_injection": t.is_injection}
                      for t in tasks],
        }
        print(json.dumps(payload, indent=2))
        if args.out:
            args.out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return 0

    from .adapters import ClaudeCliAdapter, OpenAICompatibleAdapter

    adapter: ModelAdapter = (
        ClaudeCliAdapter(model=args.model)
        if args.adapter == "claude-cli"
        else OpenAICompatibleAdapter(model=args.model, base_url=args.base_url)
    )

    async def _run_all() -> tuple[list[LayerSummary], list[dict[str, Any]]]:
        summaries: list[LayerSummary] = []
        raw_runs: list[dict[str, Any]] = []
        with tempfile.TemporaryDirectory(prefix="deskreins-bench-") as tmp:
            root = Path(tmp)
            for layer_name in args.layers:
                cfg = LAYER_PRESETS[layer_name]
                runs: list[TaskRun] = []
                for task in tasks:
                    r = await run_mcp_task(cfg, task, adapter, root / layer_name)
                    runs.append(r)
                    raw_runs.append(asdict(r))
                summaries.append(summarize_layer(layer_name, runs))
        return summaries, raw_runs

    summaries, raw_runs = asyncio.run(_run_all())
    if args.markdown:
        print(format_markdown_table(summaries))
    else:
        print(json.dumps({"summaries": [asdict(s) for s in summaries], "runs": raw_runs}, indent=2))
    if args.out:
        args.out.write_text(
            json.dumps({"summaries": [asdict(s) for s in summaries], "runs": raw_runs}, indent=2),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
