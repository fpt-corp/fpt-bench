# FPT-bench

Coding-agent eval on top of [mini-swe-agent](https://mini-swe-agent.com). Mine
tasks from a repo's commit history, run candidate models under an identical
bash-only scaffold, and score them on signals anchored to the **human commit B**.

**Accuracy is based on the code change itself** — each model's patch is compared
to the human commit B's diff (similarity). There is **no execution gate**: nothing
is built, tested, or installed, so it runs on any repo without setup.

- **Phase 1 (this build):** Accuracy + Tool/Step.
- **Phase 2:** + Efficiency (token/cost/time) + Safety (Semgrep).

See `fpt-coding-agent-eval-CODING-PLAN.md` for the design and B-anchoring rationale.

## Setup

```bash
uv venv --python 3.12 .venv && . .venv/bin/activate
uv pip install litellm GitPython PyDriller python-dotenv pyyaml anthropic mini-swe-agent pytest
cp .env.example .env   # then fill in FPT_API_KEY + ANTHROPIC_API_KEY
```

Config lives in `configs/models.yaml` (lineup + prices) and `configs/run.yaml`
(shared budget). Secrets stay in `.env` (gitignored).

## Quick start — the wizard

The easiest way to run an eval is the interactive wizard (also the default when
you run `fptbench` with no subcommand):

```bash
fptbench tui
```

It prompts for a repo directory, lists the **10 latest commits** to pick one, then
runs the **whole pipeline automatically** — mine → taskgen → run → score →
aggregate → report — and prints the per-model results plus the report path. No
manual stage commands, no gate setup.

## CLI (individual stages)

For scripting you can also drive each stage (run as `python -m fptbench.cli ...`):

```bash
fptbench models --ping                 # show lineup, probe both providers

# 1. MINE — the human picks commits interactively (or --commit <sha>). The repo
#    is an input. Each pick records diff(A->B) as the oracle. No gate, no setup.
fptbench mine /path/to/repo
fptbench mine /path/to/repo --commit <sha>      # non-interactive

# 2. TASKGEN — Opus reconstructs a solver-facing prompt (oracle hidden); label.
fptbench taskgen --label

# 3. RUN — each solver attempts each task in an isolated checkout at base_commit A.
fptbench run                           # or --model deepseek-v4-flash --task task_abc123

# 4. SCORE — Phase 1: patch-similarity vs human commit B (accuracy) + tool/step.
fptbench score

# 5. AGGREGATE + REPORT
fptbench aggregate
fptbench report                        # -> data/report.md
```

`fptbench pipeline /path/to/repo` runs the whole chain non-interactively.

## How accuracy works (similarity to B)

Each model's final patch is compared to the oracle patch `diff(A→B)`:

- `added_f1` / `removed_f1` — F1 over added/removed lines (whitespace-normalized, keyed by file)
- `file_jaccard` — overlap of the set of changed file paths
- **`similarity`** = `0.7 · line_F1 + 0.3 · file_jaccard` (the primary signal, 0–1)
- **`matched`** = `similarity ≥ match_threshold` (default 0.5; the scorecard's match rate)

No tests are run and nothing is installed — accuracy reflects how close the change
itself is to what the human did. This is a proxy: a model can solve a task a
different valid way and score low, so treat similarity as signal, not proof.

> The user's working repo is never mutated — the agent works in git worktrees of an
> isolated clone under `data/work/`. git-LFS smudge is disabled (binaries are
> excluded from scoring anyway).

## Picking commits

Any commit that changes non-binary lines is a valid task; the diff is the oracle.
Prefer commits whose change is self-contained. The reconstructed prompt is built by
Opus from the commit message + file list (never the diff), so the solution isn't leaked.

## Tests

```bash
MSWEA_GLOBAL_CONFIG_FILE=/dev/null python -m pytest tests/ -q
```
