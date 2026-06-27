"""Commit miner: the human picks commits from a repo's history (on the CLI), and
each pick becomes a task. No execution gate — the human commit B's diff IS the
oracle; accuracy is later measured by comparing each model's patch to it.

For each chosen commit B (parent A) we record committed_lines(B), the changed
files, and the oracle patch diff(A->B). Nothing is built, tested, or installed.

The repo path is an input. The user's working tree is never mutated — git ops run
read-only on the source and on an isolated clone (the clone is reused by the
runner for the agent's checkouts).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

from git import Repo

_EXCLUDE_SUFFIXES = (".lock", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".mp4",
                     ".webp", ".ico", ".pdf", ".woff", ".woff2", ".ttf")
_EXCLUDE_NAMES = ("uv.lock", "package-lock.json", "poetry.lock")

# Disable git-LFS smudge for all mining git ops (binaries are excluded anyway).
_GIT_ENV = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"}
_LFS_OFF = ["-c", "filter.lfs.smudge=cat", "-c", "filter.lfs.process=",
            "-c", "filter.lfs.required=false"]


def _git(cmd: list[str], cwd: Path, timeout: int = 600) -> str:
    p = subprocess.run(["git", *cmd], cwd=cwd, capture_output=True, text=True,
                       timeout=timeout, env=_GIT_ENV)
    if p.returncode != 0:
        raise RuntimeError(f"git {' '.join(cmd)} failed: {p.stderr.strip()}")
    return p.stdout


def ensure_clone(source: Path, work_dir: Path) -> Path:
    """Isolated clone reused by the runner for the agent's checkouts."""
    work_dir.mkdir(parents=True, exist_ok=True)
    clone = work_dir / (source.name + "-mine")
    if not (clone / ".git").exists():
        subprocess.run(["git", *_LFS_OFF, "clone", "--no-hardlinks", str(source), str(clone)],
                       check=True, capture_output=True, text=True, env=_GIT_ENV)
    else:
        _git(["fetch", "--all", "--quiet"], clone)
    return clone


def committed_lines(repo: Path, base: str, target: str) -> tuple[int, list[str]]:
    out = _git(["diff", "--numstat", base, target], repo)
    total, files = 0, []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, _, fname = parts
        if added == "-":  # binary
            continue
        if fname.endswith(_EXCLUDE_SUFFIXES) or Path(fname).name in _EXCLUDE_NAMES:
            continue
        total += int(added)
        files.append(fname)
    return total, files


def oracle_diff(repo: Path, base: str, target: str) -> str:
    return _git(["diff", base, target], repo)


def _pick_commits_interactive(repo: Repo, n: int) -> list[str]:
    commits = [c for c in repo.iter_commits(max_count=n) if c.parents]
    print("\n=== Pick commits to turn into tasks ===")
    for i, c in enumerate(commits):
        s = c.stats.total
        print(f"  [{i:>2}] {c.hexsha[:8]}  (+{s['insertions']}/-{s['deletions']}, "
              f"{s['files']}f)  {c.summary[:60]}")
    raw = input("Enter indices (e.g. 0,2,5) or shas, comma-separated: ").strip()
    chosen: list[str] = []
    for tok in raw.replace(" ", "").split(","):
        if not tok:
            continue
        chosen.append(commits[int(tok)].hexsha if tok.isdigit() and int(tok) < len(commits) else tok)
    return chosen


def cmd_mine(args: argparse.Namespace) -> int:
    from ..config import load_run
    run_cfg = load_run()

    source = args.repo.resolve()
    if not (source / ".git").exists():
        raise SystemExit(f"{source} is not a git repo")
    repo = Repo(source)
    clone = ensure_clone(source, Path(args.data_dir) / "work")

    interactive = not (getattr(args, "yes", False) or args.commit)
    if args.commit:
        target_shas = list(args.commit)
    elif interactive:
        target_shas = _pick_commits_interactive(repo, args.max_commits)
    else:
        max_files = int(run_cfg.mining.get("max_files_changed", 20))
        max_lines = int(run_cfg.mining.get("max_lines_changed", 400))
        target_shas = [
            c.hexsha for c in repo.iter_commits(max_count=args.max_commits)
            if c.parents and c.stats.total["files"] <= max_files
            and (c.stats.total["insertions"] + c.stats.total["deletions"]) <= max_lines
        ]

    out_path = Path(args.data_dir) / "tasks" / "candidates.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    found: list[dict] = []

    for sha in target_shas:
        if args.limit and len(found) >= args.limit:
            break
        try:
            c = repo.commit(sha)
        except Exception:
            print(f"[mine] {sha}: not found, skipping")
            continue
        if not c.parents:
            print(f"[mine] {sha[:8]}: root commit, skipping")
            continue
        B, A = c.hexsha, c.parents[0].hexsha
        lines, files = committed_lines(clone, A, B)
        if lines == 0:
            print(f"[mine] {B[:8]}: only excluded/binary files changed, skipping")
            continue

        found.append({
            "task_id": f"task_{B[:8]}", "repo": source.name,
            "base_commit": A, "target_commit": B,
            "commit_message": (c.message or "").strip(),
            "changed_files": files, "committed_lines": lines,
            "oracle_patch": oracle_diff(clone, A, B),
            "language": "python", "created_from": "commit_reconstruction",
        })
        print(f"[mine] task {B[:8]}: {lines} lines, {len(files)} files — {c.summary[:55]!r}")

    with out_path.open("w") as f:
        for c in found:
            f.write(json.dumps(c) + "\n")
    print(f"[mine] wrote {len(found)} task(s) -> {out_path}")
    return 0 if found else 1
