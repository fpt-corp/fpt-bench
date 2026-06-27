"""Phase 1 scoring: Accuracy (patch similarity vs human commit B) + Tool/Step.

No execution, no gate, no dependency installs. Accuracy compares each model's
final patch to the oracle patch diff(A->B). Steps come from the trajectory and are
normalized per 100 committed lines of B. Efficiency/Safety are Phase 2 (null here).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ..schemas import Eval, Task, load_dataclasses, read_jsonl, write_jsonl
from .similarity import score_similarity


def cmd_score(args: argparse.Namespace) -> int:
    from ..config import load_run
    data = Path(args.data_dir)
    tasks = {t.task_id: t for t in load_dataclasses(data / "tasks" / "tasks.jsonl", Task)}
    runs = read_jsonl(data / "runs" / "runs.jsonl")
    if not tasks or not runs:
        print("[score] need tasks.jsonl and runs.jsonl (run mine/taskgen/run first)")
        return 1

    threshold = load_run().match_threshold
    evals: list[Eval] = []
    for r in runs:
        task = tasks.get(r["task_id"])
        if task is None:
            continue
        cl = task.committed_lines or 0
        per100 = round(int(r.get("total_steps", 0)) / cl * 100, 2) if cl else 0.0

        sim = score_similarity(r.get("final_patch", ""), task.oracle_patch, threshold)
        steps = int(r.get("total_steps", 0))
        evals.append(Eval(
            eval_id=f"eval_{r['run_id']}", run_id=r["run_id"], task_id=task.task_id,
            model=r["model"], category=task.category, difficulty=task.difficulty,
            matched=sim["matched"], similarity=sim["similarity"],
            added_f1=sim["added_f1"], removed_f1=sim["removed_f1"],
            file_jaccard=sim["file_jaccard"],
            committed_lines=cl, total_steps=steps,
            bash_actions=r.get("bash_actions", {}), steps_per_100_lines=per100,
        ))
        flag = "MATCH" if sim["matched"] else "  -  "
        print(f"[score] {r['run_id']}: {flag} sim={sim['similarity']} "
              f"(added_f1={sim['added_f1']} files={sim['file_jaccard']}) steps={steps}")

    n = write_jsonl(data / "evals" / "evals.jsonl", evals)
    print(f"[score] wrote {n} eval(s) -> {data/'evals'/'evals.jsonl'}")
    return 0
