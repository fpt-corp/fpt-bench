"""Interactive wizard: pick a repo + a commit, then run the whole pipeline.

`fptbench tui` (or just `fptbench` with no subcommand) walks the user through:

    1. repo directory        (typed in; validated as a git repo)
    2. one of the 10 latest commits   (numbered list, pick one)

then runs mine -> taskgen -> run -> score -> aggregate -> report automatically
and prints where the report landed. No manual stage commands, no gate/setup.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import DATA_DIR

_BANNER = r"""
╭───────────────────────────────────────────────╮
│            FPT-bench  ·  eval wizard            │
│   pick a repo + commit → full pipeline runs     │
╰───────────────────────────────────────────────╯
"""


def _ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    ans = input(f"{prompt}{suffix}: ").strip()
    return ans or default


def _prompt_repo() -> Path:
    while True:
        raw = _ask("Repo directory", str(Path.cwd()))
        repo = Path(raw).expanduser().resolve()
        if (repo / ".git").exists():
            return repo
        print(f"  ! {repo} is not a git repo — try again.\n")


def _prompt_commit(repo: Path) -> str:
    from git import Repo
    commits = [c for c in Repo(repo).iter_commits(max_count=10) if c.parents]
    if not commits:
        raise SystemExit("no non-root commits found in this repo")
    print("\nLatest commits:")
    for i, c in enumerate(commits):
        s = c.stats.total
        print(f"  [{i}] {c.hexsha[:8]}  +{s['insertions']}/-{s['deletions']} "
              f"{s['files']}f  {c.summary[:58]}")
    while True:
        raw = _ask("\nPick a commit number", "0")
        if raw.isdigit() and int(raw) < len(commits):
            return commits[int(raw)].hexsha
        print("  ! invalid choice.")


def _pipeline_args(repo: Path, commit: str, data_dir: Path) -> argparse.Namespace:
    return argparse.Namespace(
        # shared
        data_dir=data_dir,
        # mine
        repo=repo, commit=[commit], yes=True, limit=1, max_commits=10,
        # taskgen
        label=False, no_llm=False,
        # run
        model=None, task=None,
        # report
        out=None,
    )


def cmd_tui(args: argparse.Namespace) -> int:
    from .mining.miner import cmd_mine
    from .taskgen.reconstruct import cmd_taskgen
    from .runner.batch import cmd_run
    from .scoring.score import cmd_score
    from .aggregation.scorecard import cmd_aggregate
    from .report.markdown import cmd_report

    print(_BANNER)
    repo = _prompt_repo()
    commit = _prompt_commit(repo)

    data_dir = getattr(args, "data_dir", None) or DATA_DIR
    p = _pipeline_args(repo, commit, Path(data_dir))

    print(f"\n▶ Running full pipeline on {commit[:8]} ...\n")
    stages = [("mine", cmd_mine), ("taskgen", cmd_taskgen), ("run", cmd_run),
              ("score", cmd_score), ("aggregate", cmd_aggregate), ("report", cmd_report)]
    for name, fn in stages:
        print(f"── {name} " + "─" * (44 - len(name)))
        rc = fn(p)
        if rc != 0:
            print(f"\n✗ pipeline stopped at `{name}` (rc={rc}).")
            if name == "mine":
                print("  The chosen commit changed only binary/excluded files "
                      "(nothing to diff). Try another commit.")
            return rc

    _print_summary(Path(data_dir))
    return 0


def _print_summary(data_dir: Path) -> None:
    report = data_dir / "report.md"
    evals_path = data_dir / "evals" / "evals.jsonl"
    print("\n" + "═" * 50)
    print("  RESULTS")
    print("═" * 50)
    if evals_path.exists():
        for line in evals_path.read_text().splitlines():
            e = json.loads(line)
            flag = "MATCH" if e["matched"] else "  -  "
            print(f"  {e['model']:<22} {flag}  sim={e['similarity']}  "
                  f"steps={e['total_steps']}  per100={e['steps_per_100_lines']}")
    print(f"\n  Full report: {report}")
