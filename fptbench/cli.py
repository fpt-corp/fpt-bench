"""fptbench command-line interface.

Pipeline stages, each a subcommand:

    mine       repo commit history -> tasks (human picks commits)
    taskgen    reconstruct prompts (Opus) + optional HITL labeling
    run        run solver models via mini-swe-agent
    score      Phase 1: patch-similarity vs B + trajectory tool/step counts
    aggregate  scorecard by category x difficulty
    report     markdown report + recommendation
    pipeline   mine -> taskgen -> run -> score -> aggregate -> report
    models     show configured lineup / ping endpoints
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .config import DATA_DIR


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--data-dir", type=Path, default=DATA_DIR,
                   help="where tasks/runs/evals JSONL live (default: ./data)")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fptbench", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"fptbench {__version__}")
    sub = p.add_subparsers(dest="command", required=False)

    # tui (default when no subcommand) — guided wizard for the whole pipeline
    tui = sub.add_parser("tui", help="interactive wizard: pick repo+commit, run pipeline")
    _add_common(tui)

    # mine
    m = sub.add_parser("mine", help="pick commits from a repo's history -> tasks")
    m.add_argument("repo", type=Path, help="path to the local git repo (input)")
    m.add_argument("--commit", action="append", default=None,
                   help="commit sha(s) to turn into tasks (non-interactive); repeatable")
    m.add_argument("--yes", action="store_true",
                   help="non-interactive: auto-scan commits by size")
    m.add_argument("--limit", type=int, default=20, help="max tasks to emit")
    m.add_argument("--max-commits", type=int, default=30, help="commits to list/scan")
    _add_common(m)

    # taskgen
    t = sub.add_parser("taskgen", help="reconstruct prompts (Opus) and label tasks")
    t.add_argument("--label", action="store_true", help="run interactive HITL labeling")
    t.add_argument("--no-llm", action="store_true", help="skip LLM, use commit msg as prompt")
    _add_common(t)

    # run
    r = sub.add_parser("run", help="run solver models on tasks via mini-swe-agent")
    r.add_argument("--model", action="append", default=None,
                   help="solver name(s) to run; default: all configured solvers")
    r.add_argument("--task", action="append", default=None, help="restrict to task_id(s)")
    _add_common(r)

    # score
    s = sub.add_parser("score", help="Phase 1: accuracy + tool/step scoring")
    _add_common(s)

    # aggregate
    a = sub.add_parser("aggregate", help="build scorecard by category x difficulty")
    _add_common(a)

    # report
    rep = sub.add_parser("report", help="render markdown report + recommendation")
    rep.add_argument("--out", type=Path, default=None, help="output .md path")
    _add_common(rep)

    # pipeline
    pl = sub.add_parser("pipeline", help="run the full chain end-to-end")
    pl.add_argument("repo", type=Path)
    pl.add_argument("--limit", type=int, default=10)
    _add_common(pl)

    # models
    mo = sub.add_parser("models", help="show lineup and ping endpoints")
    mo.add_argument("--ping", action="store_true", help="send a 1-token probe to each model")

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cmd = args.command

    if cmd is None or cmd == "tui":
        from .tui import cmd_tui
        if not hasattr(args, "data_dir"):
            args.data_dir = DATA_DIR
        return cmd_tui(args)
    if cmd == "mine":
        from .mining.miner import cmd_mine
        return cmd_mine(args)
    if cmd == "taskgen":
        from .taskgen.reconstruct import cmd_taskgen
        return cmd_taskgen(args)
    if cmd == "run":
        from .runner.batch import cmd_run
        return cmd_run(args)
    if cmd == "score":
        from .scoring.score import cmd_score
        return cmd_score(args)
    if cmd == "aggregate":
        from .aggregation.scorecard import cmd_aggregate
        return cmd_aggregate(args)
    if cmd == "report":
        from .report.markdown import cmd_report
        return cmd_report(args)
    if cmd == "models":
        from .runner.models import cmd_models
        return cmd_models(args)
    if cmd == "pipeline":
        return _pipeline(args)

    print(f"unknown command: {cmd}", file=sys.stderr)
    return 2


def _pipeline(args: argparse.Namespace) -> int:
    """Convenience wrapper that threads the same args through every stage."""
    from .mining.miner import cmd_mine
    from .taskgen.reconstruct import cmd_taskgen
    from .runner.batch import cmd_run
    from .scoring.score import cmd_score
    from .aggregation.scorecard import cmd_aggregate
    from .report.markdown import cmd_report

    args.model = None
    args.task = None
    args.label = False
    args.no_llm = False
    args.max_commits = 30
    args.out = None
    # mining stage in a pipeline runs non-interactively
    args.commit = getattr(args, "commit", None)
    args.yes = True
    for stage in (cmd_mine, cmd_taskgen, cmd_run, cmd_score, cmd_aggregate, cmd_report):
        rc = stage(args)
        if rc != 0:
            print(f"pipeline stopped: {stage.__module__} returned {rc}", file=sys.stderr)
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
