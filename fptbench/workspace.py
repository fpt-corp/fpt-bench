"""Isolated checkout helpers shared by the runner and the scorer.

All ephemeral checkouts are git worktrees of the mine clone (data/work/<repo>-mine),
so the user's working repo is never touched and the object store is shared (cheap).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

# git-LFS smudge is disabled for every checkout: binaries are excluded from scoring
# and some LFS objects may be missing from the source remote.
_GIT_ENV = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"}


def _git(cmd: list[str], cwd: Path, timeout: int = 600, check: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run(["git", *cmd], cwd=cwd, capture_output=True, text=True,
                       timeout=timeout, env=_GIT_ENV)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(cmd)} failed: {p.stderr.strip()}")
    return p


def clone_path(data_dir: Path, repo_name: str) -> Path:
    """The mine clone created by the miner; also the worktree source."""
    return Path(data_dir) / "work" / f"{repo_name}-mine"


@contextmanager
def checkout_at(clone: Path, commit: str, scratch: Path) -> Iterator[Path]:
    """Yield a fresh detached worktree of `clone` at `commit`. Cleaned up after."""
    scratch.mkdir(parents=True, exist_ok=True)
    dest = scratch / f"wt_{commit[:8]}_{uuid.uuid4().hex[:6]}"
    _git(["worktree", "add", "--detach", "--force", str(dest), commit], clone)
    try:
        yield dest
    finally:
        _git(["worktree", "remove", "--force", str(dest)], clone, check=False)
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)


def apply_patch(worktree: Path, patch_text: str) -> tuple[bool, str]:
    """Apply a unified diff to the worktree. Returns (ok, message)."""
    if not patch_text.strip():
        return True, "empty patch"
    patch_file = worktree / ".fptbench_patch.diff"
    patch_file.write_text(patch_text)
    for args in (["apply", "--whitespace=nowarn", str(patch_file)],
                 ["apply", "--3way", "--whitespace=nowarn", str(patch_file)],
                 ["apply", "--reject", "--whitespace=nowarn", str(patch_file)]):
        p = _git(args, worktree, check=False)
        if p.returncode == 0:
            patch_file.unlink(missing_ok=True)
            return True, f"applied via git {args[0]} {args[1] if len(args) > 2 else ''}".strip()
    patch_file.unlink(missing_ok=True)
    return False, "patch did not apply cleanly"


def diff_against_head(worktree: Path) -> str:
    """The patch the agent produced: working-tree changes vs the checked-out commit."""
    _git(["add", "-A"], worktree, check=False)
    return _git(["diff", "--cached"], worktree).stdout
