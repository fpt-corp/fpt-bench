"""Render the scorecard + recommendation to a Markdown report (Phase 1).

Accuracy here is similarity of each model's patch to the human commit B — no gate.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..recommend.rules import recommend


def _table(scorecard: dict) -> list[str]:
    lines = []
    for cat in scorecard["categories"]:
        diffs = scorecard["by_category"].get(cat, {})
        if not diffs:
            continue
        lines.append(f"\n### Category: `{cat}`\n")
        lines.append("| difficulty | model | n | match rate | mean sim | mean steps | steps/100L |")
        lines.append("| --- | --- | --: | --: | --: | --: | --: |")
        for diff, cell in diffs.items():
            for model, c in cell.items():
                lines.append(
                    f"| {diff} | {model} | {c['n']} | {c['match_rate']:.0%} | "
                    f"{c['mean_similarity']:.2f} | {c['mean_steps']} | "
                    f"{c['mean_steps_per_100_lines']} |"
                )
    return lines


def render(scorecard: dict, resolve_threshold: float, baseline: str | None = None) -> str:
    recs = recommend(scorecard, resolve_threshold, baseline=baseline)
    L = ["# FPT-bench Report — Phase 1 (Accuracy + Tool/Step)\n",
         "> **Accuracy = code-change similarity**: how close each model's patch is to "
         "the human commit B's diff (no tests run, no gate). **Tool/Step** = bash-action "
         "count, normalized per 100 committed lines of B. Efficiency and Safety: Phase 2.\n",
         "> `match rate` = fraction of tasks where similarity ≥ threshold. "
         "`sim` ∈ [0,1] blends line-F1 (0.7) and changed-file overlap (0.3) vs B.\n"]

    L.append("## Overall (all tasks)\n")
    L.append("| model | n | match rate | mean sim | mean steps | steps/100L |")
    L.append("| --- | --: | --: | --: | --: | --: |")
    for model, c in scorecard["overall"].items():
        L.append(f"| {model} | {c['n']} | {c['match_rate']:.0%} | {c['mean_similarity']:.2f} | "
                 f"{c['mean_steps']} | {c['mean_steps_per_100_lines']} |")

    L.append("\n## By category x difficulty")
    L += _table(scorecard)

    L.append("\n## Recommendation (rule-based)\n")
    L.append("```")
    for k, v in recs.items():
        L.append(f"{k:<18} -> {v}")
    L.append("```")

    L.append("\n---\n**Caveats:** similarity to B is a proxy — a model can solve a task a "
             "different (valid) way and score low, or match text without being correct. "
             "Reconstructed prompts may drift from the original intent. No execution means "
             "no hard correctness guarantee (that was the gate, dropped by design here).")
    return "\n".join(L)


def cmd_report(args: argparse.Namespace) -> int:
    from ..config import load_run
    data = Path(args.data_dir)
    sc_path = data / "scorecard.json"
    if not sc_path.exists():
        print("[report] no scorecard.json — run `fptbench aggregate` first")
        return 1
    scorecard = json.loads(sc_path.read_text())
    baseline = None
    try:
        from ..config import load_models
        solvers = load_models().solvers
        baseline = solvers[-1].name if solvers else None
    except Exception:  # noqa: BLE001
        pass
    md = render(scorecard, load_run().resolve_threshold, baseline=baseline)
    out = args.out or (data / "report.md")
    Path(out).write_text(md)
    print(f"[report] wrote report -> {out}")
    return 0
