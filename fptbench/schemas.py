"""Data records + JSONL I/O.

Accuracy is based on the CODE CHANGE ITSELF: each model's patch is compared to the
human commit B's diff (similarity). There is no execution gate — nothing is built,
tested, or installed.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, TypeVar

T = TypeVar("T")

# ---- Category taxonomy (SWE-chat intents) ----------------------------------
CATEGORIES = ["create", "refactor", "debug", "understand", "connect", "git", "test", "other"]
DIFFICULTIES = ["easy", "normal", "hard"]


@dataclass
class Task:
    task_id: str
    repo: str
    base_commit: str          # A
    target_commit: str        # B (the human commit / oracle)
    task_prompt: str
    oracle_patch: str         # diff(A -> B); scorer-only, hidden from the solver
    committed_lines: int = 0  # added/changed non-binary lines in B (B-anchor denominator)
    changed_files: list[str] = field(default_factory=list)
    category: str = "other"
    difficulty: str = "normal"
    language: str = "python"
    created_from: str = "commit_reconstruction"


@dataclass
class Run:
    run_id: str
    task_id: str
    model: str
    engine: str = "mini-swe-agent"
    input_tokens: int = 0
    output_tokens: int = 0
    cache_tokens: int = 0
    estimated_cost_usd: float = 0.0   # Phase 2
    bash_actions: dict[str, int] = field(default_factory=dict)
    total_steps: int = 0
    session_runtime_sec: float = 0.0
    final_patch: str = ""
    trajectory_path: str = ""
    error: str | None = None


@dataclass
class Eval:
    eval_id: str
    run_id: str
    task_id: str
    model: str
    category: str
    difficulty: str
    # ---- Phase 1 Accuracy: similarity of the agent patch to human commit B ----
    matched: bool = False             # similarity >= match_threshold
    similarity: float = 0.0           # primary accuracy signal (0..1), vs B
    added_f1: float = 0.0             # F1 over added lines vs B
    removed_f1: float = 0.0           # F1 over removed lines vs B
    file_jaccard: float = 0.0         # overlap of changed file paths vs B
    # ---- Phase 1 Tool/Step ----
    committed_lines: int = 0
    total_steps: int = 0
    bash_actions: dict[str, int] = field(default_factory=dict)
    steps_per_100_lines: float = 0.0  # B-anchored normalization
    # ---- Phase 2: Efficiency + Safety (null in Phase 1) ----
    token_per_100_lines: float | None = None
    cost_per_100_lines_usd: float | None = None
    time_per_100_lines_sec: float | None = None
    vulns_introduced_per_1k: float | None = None


# ---- JSONL helpers ----------------------------------------------------------

def write_jsonl(path: Path, records: Iterable[Any]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w") as f:
        for r in records:
            f.write(json.dumps(asdict(r) if hasattr(r, "__dataclass_fields__") else r))
            f.write("\n")
            n += 1
    return n


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def load_dataclasses(path: Path, cls: type[T]) -> list[T]:
    """Read JSONL and hydrate into dataclass instances (extra keys ignored)."""
    fields = set(cls.__dataclass_fields__)  # type: ignore[attr-defined]
    return [cls(**{k: v for k, v in row.items() if k in fields}) for row in read_jsonl(path)]
