"""Aggregate evals into a scorecard: model x category x difficulty.

Phase 1 reports the Capability axis (resolve rate) and the Tool/Step axis (steps,
steps per 100 committed lines). Cost/Safety columns are Phase 2 and stay absent.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

from ..schemas import read_jsonl


def _cell(rows: list[dict]) -> dict:
    n = len(rows)
    matched = sum(1 for r in rows if r.get("matched"))
    sims = [r.get("similarity", 0.0) for r in rows]
    steps = [r.get("total_steps", 0) for r in rows]
    per100 = [r.get("steps_per_100_lines", 0.0) for r in rows]
    return {
        "n": n,
        "match_rate": round(matched / n, 3) if n else 0.0,   # frac with sim >= threshold
        "mean_similarity": round(mean(sims), 3) if sims else 0.0,
        "mean_steps": round(mean(steps), 1) if steps else 0.0,
        "mean_steps_per_100_lines": round(mean(per100), 1) if per100 else 0.0,
    }


def build_scorecard(evals: list[dict]) -> dict:
    # group by (category, difficulty, model)
    groups: dict[tuple, list[dict]] = defaultdict(list)
    models, categories, difficulties = set(), set(), set()
    for e in evals:
        cat, diff, model = e["category"], e["difficulty"], e["model"]
        groups[(cat, diff, model)].append(e)
        models.add(model); categories.add(cat); difficulties.add(diff)

    by_category: dict = {}
    for cat in sorted(categories):
        by_category[cat] = {}
        for diff in sorted(difficulties):
            cell = {}
            for model in sorted(models):
                rows = groups.get((cat, diff, model), [])
                if rows:
                    cell[model] = _cell(rows)
            if cell:
                by_category[cat][diff] = cell

    # also a per-model overall roll-up
    overall: dict = {}
    for model in sorted(models):
        rows = [e for e in evals if e["model"] == model]
        overall[model] = _cell(rows)

    return {
        "models": sorted(models),
        "categories": sorted(categories),
        "difficulties": sorted(difficulties),
        "overall": overall,
        "by_category": by_category,
        "phase": 1,
    }


def cmd_aggregate(args: argparse.Namespace) -> int:
    data = Path(args.data_dir)
    evals = read_jsonl(data / "evals" / "evals.jsonl")
    if not evals:
        print("[aggregate] no evals.jsonl — run `fptbench score` first")
        return 1
    sc = build_scorecard(evals)
    out = data / "scorecard.json"
    out.write_text(json.dumps(sc, indent=2))
    print(f"[aggregate] wrote scorecard ({len(sc['models'])} models, "
          f"{len(sc['categories'])} categories) -> {out}")
    return 0
