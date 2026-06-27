"""Unit tests for the pure-logic pieces (no engine / no network)."""

import os

os.environ.setdefault("MSWEA_GLOBAL_CONFIG_FILE", "/dev/null")

from fptbench.scoring.trajectory import classify_command, parse_trajectory
from fptbench.scoring.similarity import score_similarity, parse_diff
from fptbench.aggregation.scorecard import build_scorecard
from fptbench.recommend.rules import recommend
from fptbench import config


def test_classify_command():
    assert classify_command("cat foo.py") == "read"
    assert classify_command("grep -rn needle src/") == "grep"
    assert classify_command("git diff HEAD") == "git"
    assert classify_command("sed -i 's/a/b/' f.py") == "edit"
    assert classify_command("uv run pytest -q") == "build"
    assert classify_command("ls -la") == "nav"
    assert classify_command("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT") == "submit"
    assert classify_command("whoami") == "other"


def test_parse_trajectory_counts_steps_skips_submit():
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "task"},
        {"role": "assistant", "content": "look\n```mswea_bash_command\nls -la\n```"},
        {"role": "assistant", "content": "read\n```bash\ncat a.py\n```"},
        {"role": "assistant", "content": "done\n```mswea_bash_command\necho COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\n```"},
    ]
    actions, steps = parse_trajectory(messages)
    assert steps == 2
    assert actions == {"nav": 1, "read": 1}


_ORACLE = ("diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@\n"
           "-def f():\n-    return 1\n+def f():\n+    return 2\n")


def test_similarity_exact_match():
    s = score_similarity(_ORACLE, _ORACLE, match_threshold=0.5)
    assert s["similarity"] == 1.0 and s["matched"] is True
    assert s["added_f1"] == 1.0 and s["file_jaccard"] == 1.0


def test_similarity_partial_and_empty():
    agent = ("diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@\n"
             "-def f():\n-    return 1\n+def f():\n+    return 3\n")  # same file, diff value
    s = score_similarity(agent, _ORACLE, match_threshold=0.5)
    assert 0.0 < s["similarity"] < 1.0
    assert s["file_jaccard"] == 1.0          # same file touched
    empty = score_similarity("", _ORACLE, match_threshold=0.5)
    assert empty["similarity"] == 0.0 and empty["matched"] is False


def test_parse_diff_tracks_files():
    added, removed, files = parse_diff(_ORACLE)
    assert files == {"m.py"}
    assert "def f():" in added["m.py"]


def _eval(model, cat, diff, matched, sim, steps, per100):
    return {"model": model, "category": cat, "difficulty": diff,
            "matched": matched, "similarity": sim, "total_steps": steps,
            "steps_per_100_lines": per100}


def test_scorecard_and_recommendation():
    evals = [
        _eval("deepseek", "debug", "easy", True, 0.8, 10, 20),
        _eval("deepseek", "debug", "easy", True, 0.7, 12, 24),
        _eval("claude", "debug", "easy", True, 0.9, 8, 16),
        _eval("claude", "debug", "easy", False, 0.3, 9, 18),
        _eval("deepseek", "refactor", "hard", False, 0.1, 30, 60),
        _eval("claude", "refactor", "hard", False, 0.2, 25, 50),
    ]
    sc = build_scorecard(evals)
    assert sc["by_category"]["debug"]["easy"]["deepseek"]["match_rate"] == 1.0
    assert sc["by_category"]["debug"]["easy"]["claude"]["match_rate"] == 0.5
    assert sc["by_category"]["debug"]["easy"]["deepseek"]["mean_similarity"] == 0.75

    recs = recommend(sc, resolve_threshold=0.4, baseline="claude")
    assert recs["debug/easy"].startswith("deepseek")     # higher match rate
    assert "route -> claude" in recs["refactor/hard"]      # nobody cleared threshold


def test_env_expansion(monkeypatch):
    monkeypatch.setenv("FOO_BAR", "secret123")
    assert config._expand("${FOO_BAR}") == "secret123"
    assert config._expand({"k": ["${FOO_BAR}"]}) == {"k": ["secret123"]}
