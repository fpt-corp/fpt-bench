"""Accuracy by code-change similarity: compare a model's patch to human commit B.

No execution, no gate, no dependency installs. We parse both unified diffs into
per-file added/removed line sets, then measure how close the agent's change is to
the human's commit B:

    added_f1     F1 over added lines (whitespace-normalized)
    removed_f1   F1 over removed lines
    file_jaccard overlap of the set of changed file paths
    similarity   0.7 * line_f1 + 0.3 * file_jaccard         (the primary signal)

`matched` = similarity >= match_threshold (for the scorecard's match rate).
"""

from __future__ import annotations

import re

_HUNK_FILE = re.compile(r"^\+\+\+ b/(.+)$")
_OLD_FILE = re.compile(r"^--- a/(.+)$")


def _norm(line: str) -> str:
    return " ".join(line.split())


def parse_diff(patch: str) -> tuple[dict[str, set[str]], dict[str, set[str]], set[str]]:
    """Return (added_by_file, removed_by_file, changed_files)."""
    added: dict[str, set[str]] = {}
    removed: dict[str, set[str]] = {}
    cur = None
    for line in patch.splitlines():
        m = _HUNK_FILE.match(line)
        if m:
            cur = m.group(1) if m.group(1) != "/dev/null" else cur
            added.setdefault(cur, set()); removed.setdefault(cur, set())
            continue
        if line.startswith("--- "):
            continue
        if cur is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            s = _norm(line[1:])
            if s:
                added[cur].add(s)
        elif line.startswith("-") and not line.startswith("---"):
            s = _norm(line[1:])
            if s:
                removed[cur].add(s)
    files = set(added) | set(removed)
    return added, removed, files


def _f1(pred: set[str], gold: set[str]) -> tuple[float, float, float]:
    if not gold and not pred:
        return 1.0, 1.0, 1.0
    if not gold or not pred:
        return 0.0, 0.0, 0.0
    inter = len(pred & gold)
    precision = inter / len(pred)
    recall = inter / len(gold)
    f1 = 0.0 if (precision + recall) == 0 else 2 * precision * recall / (precision + recall)
    return round(precision, 4), round(recall, 4), round(f1, 4)


def _flat(d: dict[str, set[str]]) -> set[str]:
    out: set[str] = set()
    for f, lines in d.items():
        out |= {f"{f}::{ln}" for ln in lines}
    return out


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return round(len(a & b) / len(a | b), 4)


def score_similarity(agent_patch: str, oracle_patch: str, match_threshold: float = 0.5) -> dict:
    a_add, a_rem, a_files = parse_diff(agent_patch)
    o_add, o_rem, o_files = parse_diff(oracle_patch)

    # F1 over added / removed lines, keyed by file so identical text in different
    # files isn't credited.
    _, _, added_f1 = _f1(_flat(a_add), _flat(o_add))
    _, _, removed_f1 = _f1(_flat(a_rem), _flat(o_rem))
    file_jaccard = _jaccard(a_files, o_files)

    # combined line F1 over all changed lines
    _, _, line_f1 = _f1(_flat(a_add) | _flat(a_rem), _flat(o_add) | _flat(o_rem))
    similarity = round(0.7 * line_f1 + 0.3 * file_jaccard, 4)

    return {
        "similarity": similarity,
        "added_f1": added_f1,
        "removed_f1": removed_f1,
        "file_jaccard": file_jaccard,
        "matched": similarity >= match_threshold,
    }
