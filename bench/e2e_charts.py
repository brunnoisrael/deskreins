"""Charts from bench/opencode_e2e.py results: before vs after, per model.

    uv run --group bench python -m bench.e2e_charts bench/results/e2e.jsonl --out reports/e2e

Writes <out>-success.png (task success rate), <out>-errors.png (tool errors per run) and
<out>.md (the same numbers as a table).
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

SURFACE, TEXT, TEXT2, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
SERIES = ["#257de0", "#f47230"]  # categorical slots 1, 2 (validated default palette)


def load(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def summarize(rows: list[dict]) -> tuple[list[str], list[str], dict]:
    labels = list(dict.fromkeys(r["label"] for r in rows))
    models = list(dict.fromkeys(r["model"].removesuffix("-16k") for r in rows))
    agg: dict = defaultdict(lambda: {"n": 0, "ok": 0, "err": 0, "calls": 0, "false_done": 0,
                                     "wall": 0.0})
    for r in rows:
        a = agg[(r["label"], r["model"].removesuffix("-16k"))]
        a["n"] += 1
        a["ok"] += bool(r["success"])
        a["err"] += r["tool_errors"]
        a["calls"] += r["tool_calls"]
        a["false_done"] += bool(r["false_done"])
        a["wall"] += r["wall_s"]
    return labels, models, agg


def bars(labels, models, values, ylabel, title, out: Path, fmt, ymax=None) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7.5, 4.2), dpi=150, facecolor=SURFACE)
    ax.set_facecolor(SURFACE)
    width = 0.8 / max(1, len(labels))
    for i, label in enumerate(labels):
        xs = [m + (i - (len(labels) - 1) / 2) * width for m in range(len(models))]
        ys = [values.get((label, m)) for m in models]
        ys_plot = [y if y is not None else 0 for y in ys]
        rects = ax.bar(xs, ys_plot, width - 0.04, color=SERIES[i % len(SERIES)], label=label,
                       edgecolor=SURFACE, linewidth=2, zorder=3)
        for rect, y in zip(rects, ys, strict=True):
            if y is not None:
                ax.annotate(fmt(y), (rect.get_x() + rect.get_width() / 2, rect.get_height()),
                            xytext=(0, 3), textcoords="offset points", ha="center",
                            fontsize=8, color=TEXT)
    ax.set_xticks(range(len(models)), models, color=TEXT, fontsize=9)
    ax.set_ylabel(ylabel, color=TEXT2, fontsize=9)
    ax.set_title(title, color=TEXT, fontsize=11, loc="left")
    if ymax is not None:
        ax.set_ylim(0, ymax)
    ax.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=TEXT2, labelsize=8, length=0)
    if len(labels) > 1:
        ax.legend(frameon=False, fontsize=9, labelcolor=TEXT, loc="upper left",
                  bbox_to_anchor=(1, 1))
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("results", type=Path)
    ap.add_argument("--out", type=Path, required=True, help="path prefix for the outputs")
    a = ap.parse_args()
    rows = load(a.results)
    labels, models, agg = summarize(rows)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    rate = {k: 100 * v["ok"] / v["n"] for k, v in agg.items()}
    errs = {k: v["err"] / v["n"] for k, v in agg.items()}
    n_runs = max(v["n"] for v in agg.values())
    bars(labels, models, rate, "tasks done (%)",
         f"Task success, opencode + local model ({n_runs} runs per bar)",
         a.out.with_name(a.out.name + "-success.png"), lambda y: f"{y:.0f}%", ymax=105)
    bars(labels, models, errs, "tool errors per run", "Tool errors per run (lower is better)",
         a.out.with_name(a.out.name + "-errors.png"), lambda y: f"{y:.1f}")
    lines = ["| arm | model | runs | done | success | tool calls/run | tool errors/run | "
             "false 'done' | mean time (s) |", "|---|---|---|---|---|---|---|---|---|"]
    for (label, model), v in sorted(agg.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        lines.append(f"| {label} | {model} | {v['n']} | {v['ok']} | {100 * v['ok'] / v['n']:.0f}% | "
                     f"{v['calls'] / v['n']:.1f} | {v['err'] / v['n']:.1f} | {v['false_done']} | "
                     f"{v['wall'] / v['n']:.0f} |")
    per_task: dict = defaultdict(lambda: defaultdict(list))
    for r in rows:
        per_task[(r["model"].removesuffix("-16k"), r["task"])][r["label"]].append(r["success"])
    lines += ["", "| model | task | " + " | ".join(labels) + " |",
              "|---|---|" + "---|" * len(labels)]
    for (model, task), by in sorted(per_task.items()):
        cells = [f"{sum(by[lb])}/{len(by[lb])}" if by.get(lb) else "-" for lb in labels]
        lines.append(f"| {model} | {task} | " + " | ".join(cells) + " |")
    a.out.with_name(a.out.name + ".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
