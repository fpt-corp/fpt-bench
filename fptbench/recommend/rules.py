"""Rule-based routing recommendation.

Phase 1 (no cost data): for each (category, difficulty) pick the model with the
highest match rate (patches closest to the human commit B), tie-broken by fewest
steps-per-100-lines (a step-efficiency proxy). If no model clears the threshold at
"hard", recommend routing to the high-end baseline. Phase 2 swaps the tie-breaker
for actual cost-per-100-lines.
"""

from __future__ import annotations


def recommend(scorecard: dict, resolve_threshold: float, baseline: str | None = None) -> dict:
    baseline = baseline or (scorecard["models"][-1] if scorecard["models"] else None)
    out: dict[str, str] = {}

    for cat, diffs in scorecard["by_category"].items():
        for diff, cell in diffs.items():
            ranked = sorted(
                cell.items(),
                key=lambda kv: (-kv[1]["match_rate"], kv[1]["mean_steps_per_100_lines"]),
            )
            if not ranked:
                continue
            best_model, best = ranked[0]
            key = f"{cat}/{diff}"
            if best["match_rate"] >= resolve_threshold:
                out[key] = (f"{best_model} (match {best['match_rate']:.0%}, "
                            f"sim {best['mean_similarity']:.2f}, "
                            f"{best['mean_steps_per_100_lines']:.0f} steps/100L)")
            elif baseline and diff == "hard":
                out[key] = (f"route -> {baseline} (no model cleared threshold "
                            f"{resolve_threshold:.0%}; best was {best_model} "
                            f"at {best['match_rate']:.0%})")
            else:
                out[key] = (f"{best_model} (best available {best['match_rate']:.0%}, "
                            f"below threshold — low confidence)")
    return out
