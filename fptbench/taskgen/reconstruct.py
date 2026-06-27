"""Reconstruct a solver-facing task prompt from a commit, then label it.

The prompt is built by Claude Opus from the commit message + changed-file list
ONLY — never the diff — so the oracle solution is not leaked. Category/difficulty
are assigned heuristically and can be overridden interactively with --label.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ..schemas import CATEGORIES, DIFFICULTIES, Task, read_jsonl, write_jsonl

_SYS = (
    "You write concise software task instructions for a coding agent. "
    "Given a commit message and the list of files it changed, write the TASK the "
    "developer was trying to accomplish, as an instruction to an agent that will "
    "start from the PARENT commit. Do NOT reveal the solution, specific line "
    "changes, or that a fix already exists. 2-4 sentences, imperative voice."
)


def _heuristic_category(msg: str) -> str:
    m = msg.lower()
    if any(w in m for w in ("fix", "bug", "broken", "error", "crash", "lint", "format")):
        return "debug"
    if any(w in m for w in ("refactor", "cleanup", "rename", "move")):
        return "refactor"
    if any(w in m for w in ("add", "new", "introduce", "recipe", "support")):
        return "create"
    if any(w in m for w in ("test", "coverage")):
        return "test"
    if any(w in m for w in ("doc", "readme", "comment")):
        return "understand"
    return "other"


def _heuristic_difficulty(committed_lines: int, n_files: int) -> str:
    if committed_lines <= 20 and n_files <= 2:
        return "easy"
    if committed_lines <= 120 and n_files <= 6:
        return "normal"
    return "hard"


def _reconstruct_prompt(msg: str, files: list[str]) -> str:
    from ..config import load_models
    import litellm

    tg = load_models().taskgen
    file_list = "\n".join(f"- {f}" for f in files[:40])
    user = f"Commit message:\n{msg}\n\nChanged files:\n{file_list}"
    kwargs = {"model": tg.litellm_model, "api_key": tg.api_key,
              "messages": [{"role": "system", "content": _SYS},
                           {"role": "user", "content": user}],
              "max_tokens": 400, "temperature": 1.0}  # Opus 4.8 only supports temperature=1
    if tg.api_base:
        kwargs["api_base"] = tg.api_base
    resp = litellm.completion(**kwargs)
    return resp["choices"][0]["message"]["content"].strip()


def _label_interactive(task: Task) -> None:
    print(f"\n--- {task.task_id} ---")
    print(f"prompt: {task.task_prompt}")
    print(f"files : {task.committed_lines} lines")
    print(f"suggested category={task.category} difficulty={task.difficulty}")
    cat = input(f"category {CATEGORIES} [{task.category}]: ").strip()
    if cat in CATEGORIES:
        task.category = cat
    diff = input(f"difficulty {DIFFICULTIES} [{task.difficulty}]: ").strip()
    if diff in DIFFICULTIES:
        task.difficulty = diff


def cmd_taskgen(args: argparse.Namespace) -> int:
    data = Path(args.data_dir)
    candidates = read_jsonl(data / "tasks" / "candidates.jsonl")
    if not candidates:
        print("[taskgen] no candidates.jsonl — run `fptbench mine` first")
        return 1

    tasks: list[Task] = []
    for c in candidates:
        files = c.get("changed_files", [])
        msg = c.get("commit_message", "")
        if args.no_llm:
            prompt = msg.splitlines()[0] if msg else "Make the failing checks pass."
        else:
            try:
                prompt = _reconstruct_prompt(msg, files)
            except Exception as e:  # noqa: BLE001
                print(f"[taskgen] LLM failed for {c['task_id']} ({e}); using commit summary")
                prompt = msg.splitlines()[0] if msg else "Make the failing checks pass."

        task = Task(
            task_id=c["task_id"], repo=c["repo"],
            base_commit=c["base_commit"], target_commit=c["target_commit"],
            task_prompt=prompt, oracle_patch=c.get("oracle_patch", ""),
            committed_lines=int(c.get("committed_lines", 0)),
            changed_files=files,
            category=_heuristic_category(msg),
            difficulty=_heuristic_difficulty(int(c.get("committed_lines", 0)), len(files)),
            language=c.get("language", "python"),
        )
        if args.label:
            _label_interactive(task)
        tasks.append(task)

    out = data / "tasks" / "tasks.jsonl"
    n = write_jsonl(out, tasks)
    print(f"[taskgen] wrote {n} task(s) -> {out}")
    return 0
