# FPT Coding Agent Eval — Coding Plan

**Derived from:** `fpt-coding-agent-eval-spec-v2-final.md`
**Goal:** Build the eval framework as code, in two phases. Phase 1 ships Accuracy + Tool/Step only. Phase 2 adds Efficiency + Safety and the full 2-axis scorecard.

---

## 0. Spec review notes (what changes vs the spec)

The spec is sound and the engine choice (mini-swe-agent) removes most of the build. Three adjustments drive this plan:

1. **Phasing.** The spec's 4 scoring signals (accuracy, tool/step, efficiency, safety) are split. Phase 1 = **Accuracy + Tool/Step**. Phase 2 = **+ Efficiency (token/cost/time) + Safety (Semgrep)**. This de-risks the first demo: accuracy + step-count need no pricing tables, no Semgrep, no token bookkeeping, and prove the end-to-end pipeline.

2. **Metrics anchored to B (the human commit).** Every metric is defined *relative to the human commit B*, not in the abstract. B is the oracle. This makes the numbers defensible and is the through-line of section 2 below.

3. **Recommendation degrades gracefully in Phase 1.** Without cost data, the spec's "cheapest model above threshold" rule can't run. Phase 1 recommendation ranks by **resolve rate, tie-broken by steps-per-100-lines**. The cost-aware rule lands in Phase 2.

Environment confirmed: Python 3.12, Docker 29.5, git, `uv`. Need to install: `mini-swe-agent`, `litellm`, `semgrep` (Phase 2).

---

## 0.4 Decision update (2026-06-24): no execution gate — similarity to B

**This supersedes the gate/test-pass design below.** Per the user, accuracy is now
**based on the code change itself**: each solver's patch is compared to the human
commit B's diff (`scoring/similarity.py` — added/removed line F1 + changed-file
Jaccard; `similarity = 0.7·line_F1 + 0.3·file_jaccard`; `matched = similarity ≥
match_threshold`). Solver models still run and produce patches, but **nothing is
built, tested, or installed** — so it works on any repo with zero setup. Mining no
longer validates fail@A/pass@B; any commit with non-binary changes is a task.
References below to FAIL_TO_PASS/PASS_TO_PASS, the gate, and `just test` are
historical. The B-anchoring rationale still holds (B's diff is the oracle).

## 0.5 Locked decisions (2026-06-24)

| Item | Decision |
| --- | --- |
| **Target repo** | `/home/ubuntu/workspace/cosmos-cookbook` (local). A docs/recipe cookbook — **no pytest suite**. |
| **Accuracy gate** | The repo's own `just test`: pre-commit **lint** + `mkdocs build --strict` (internal & external). |
| **FAIL_TO_PASS definition** | SWE-bench style validation: a mined commit B (parent A) is a valid task **only if the gate FAILS at A and PASSES at B**. The agent patch P applied at A must make the gate PASS. |
| **PASS_TO_PASS definition** | The gate that already passes at A must still pass after P (regression guard on untouched scope). |
| **Solver lineup (2 candidates)** | `DeepSeek-V4-Flash` (via FPT gateway, the "FPT/cheap" candidate) and **Claude Sonnet** `claude-sonnet-4-6` (via Anthropic, the high-end baseline). |
| **Task-gen / prompt reconstruction** | Claude **Opus 4.8** `claude-opus-4-8` (via Anthropic). Never used as a solver. |
| **Model gateway** | FPT OpenAI-compatible: `https://mkp-api.fptcloud.com/v1`. Anthropic for Claude. |
| **Secrets** | Stored in gitignored `.env`; configs reference `${ENV_VAR}`. Never committed. |

**Consequence for task variety:** because the gate is build+lint, minable tasks skew to `debug`/`fix`/broken-ref/lint categories — pure additions (new recipe) don't fail the gate at A, so they are not valid FAIL_TO_PASS tasks. The selling story is scoped accordingly for this repo.

---

## 1. Notation: A and B

| Symbol | Meaning |
| --- | --- |
| **A** | `base_commit` — repo state the solver starts from |
| **B** | `target_commit` — the **human commit**; the oracle |
| **oracle_patch** | diff(A → B), code part only; visible to scorer, never to solver |
| **oracle_tests** | test files in diff(A → B) |
| **committed_lines(B)** | added/changed non-test lines in diff(A → B) — the normalization denominator |

The agent produces patch **P** starting from A. All scoring compares **P against B**.

---

## 2. Metrics — every metric is anchored to B (the human commit)

This is the core of the user's requirement. No metric stands alone; each is measured *against the human commit*.

| Metric | Phase | How B (human commit) anchors it |
| --- | --- | --- |
| **Resolve rate** (accuracy) | 1 | Gated by **B's tests**: `FAIL_TO_PASS` = tests that fail at A and pass at B; `PASS_TO_PASS` = tests passing at both. The agent's patch P must reproduce **B's test outcome**. All-or-nothing, SWE-bench style. |
| **Oracle line-overlap** (diagnostic) | 1 | Direct line-overlap of P against **oracle_patch = diff(A→B)**. Diagnostic only — flagged `_DIAGNOSTIC`, never gates. |
| **Tool/step count** | 1 | Raw `#bash action by type` **and normalized to `steps per 100 committed_lines(B)`** so a model isn't penalized for B being a large change. |
| **Token / cost / time per 100 lines** | 2 | Denominator is **committed_lines(B)** — the human's change size, per SWE-chat. |
| **Vulns introduced / 1K added lines** | 2 | Semgrep on agent diff P **minus** Semgrep on oracle diff B. **B is the clean human reference**: only findings present after P that are *not* introduced by the human in B count as regressions. |

**Why B-anchoring matters:** it answers "did the model do at least as well as the human did, at what relative cost?" rather than absolute scores that hide whether the task was big or small. `committed_lines(B)` normalizes effort; B's tests define correctness; B's own Semgrep profile is the safety baseline.

**Honest caveat (from spec §12):** committed_lines and line-overlap are proxies — test-pass is the hard gate, B-relative metrics are supporting signal.

---

## 3. Repo / module layout

```
fpt-bench/
├── pyproject.toml                # uv-managed; deps per phase
├── configs/
│   ├── models.yaml               # litellm model configs (FPT/DeepSeek/Qwen/Claude)
│   └── run.yaml                   # budget, scaffold=bash-only, docker env
├── fptbench/
│   ├── mining/
│   │   ├── miner.py              # GitPython/PyDriller: A→B candidates
│   │   └── split_patch.py        # separate code-patch vs test-patch
│   ├── taskgen/
│   │   ├── reconstruct.py        # commit/PR msg → task_prompt (LLM)
│   │   └── label.py              # category (intent) + difficulty (HITL CLI)
│   ├── runner/
│   │   ├── docker_env.py         # build/snapshot image at base_commit A
│   │   └── batch.py              # wrap mini-swe-agent batch over models×tasks
│   ├── scoring/
│   │   ├── accuracy.py           # [P1] FAIL_TO_PASS + PASS_TO_PASS gate
│   │   ├── trajectory.py         # [P1] parse linear history → bash-action taxonomy
│   │   ├── overlap.py            # [P1] diagnostic line-overlap vs B
│   │   ├── efficiency.py         # [P2] token/cost/time per 100 lines
│   │   └── safety.py             # [P2] Semgrep diff pre/post vs B baseline
│   ├── aggregation/
│   │   └── scorecard.py          # by category × difficulty
│   ├── recommend/
│   │   └── rules.py              # P1: resolve+steps ; P2: cost-aware route
│   └── report/
│       └── markdown.py           # scorecard → report; (P2: Inspector hook)
├── data/
│   ├── tasks/*.jsonl
│   ├── runs/*.jsonl
│   └── evals/*.jsonl
└── tests/                        # unit tests for scorers & parsers
```

Schemas (Task / Run / Eval / Scorecard) follow spec §11. Phase 1 simply omits the Phase-2 fields (`*_per_100_lines`, `vulns_introduced_per_1k`) from the Eval record.

---

## 4. PHASE 1 — Accuracy + Tool/Step (end-to-end skeleton)

**Objective:** one command runs N models on M tasks through mini-swe-agent in Docker, then emits a scorecard of **resolve rate + step counts by category × difficulty**, with B-anchored normalization.

### 4.1 Mining + task gen
- `mining/miner.py`: walk history with PyDriller; keep commits that (a) touch ≤ K files / ≤ L lines, (b) **modify or add tests**. Emit `(repo, A=parent, B=commit)` candidates.
- `mining/split_patch.py`: split diff(A→B) into **code-patch** and **test-patch** (SWE-bench style). Test-patch is applied at eval time; code-patch is the hidden oracle.
- `taskgen/reconstruct.py`: LLM turns commit message + PR title/body + changed-file list into a `task_prompt` that **does not leak the oracle**. (Uses Claude via litellm.)
- `taskgen/label.py`: small CLI for HITL — assign `category` (create/refactor/debug/understand/connect/git/test/other) and `difficulty`; this step doubles as the light leak-check (spec §5).
- Output: `data/tasks/*.jsonl` per spec §11 Task schema.

**Compute & store at mining time:** `committed_lines(B)`, `FAIL_TO_PASS`/`PASS_TO_PASS` test ids (derived by running B's tests at A vs B). These are the B-anchors used downstream.

### 4.2 Engine wiring
- `pyproject.toml`: add `mini-swe-agent`, `litellm`, `GitPython`, `PyDriller`. Install via `uv`.
- `configs/models.yaml`: start with **2 models** (Qwen + Claude Opus 4.8) to prove the path; add FPT + DeepSeek once endpoints confirmed.
- `runner/docker_env.py`: build a Docker image checked out at `base_commit A` with the repo's test deps; expose `docker exec` for the agent's bash actions.
- `runner/batch.py`: thin wrapper over mini-swe-agent batch mode. Same task, **same budget (`max_steps`, `token_budget`), same bash-only scaffold** for every model (spec §13). Persists the linear trajectory + final patch P → `data/runs/*.jsonl`.

### 4.3 Scoring (Phase 1 only)
- `scoring/accuracy.py`: apply test-patch + agent patch P at A, run `test_command`, check **FAIL_TO_PASS all pass AND PASS_TO_PASS all pass** → `test_pass` (all-or-nothing). This is the B-gated resolve signal.
- `scoring/trajectory.py`: parse the linear message history into the **SWE-chat bash-action taxonomy** (read / grep / edit / git / bash:build / …). Emit raw counts, `total_steps`, and `steps_per_100_committed_lines` (normalized by B).
- `scoring/overlap.py`: diagnostic line-overlap of P vs oracle_patch — stored as `oracle_line_overlap_DIAGNOSTIC`, never gates.

### 4.4 Aggregation + recommendation + report
- `aggregation/scorecard.py`: group `model × category × difficulty` → resolve rate + mean/median steps (raw and per-100-lines).
- `recommend/rules.py` (Phase-1 form):
  ```
  for each (category, difficulty):
      rank models by resolve_rate desc, then steps_per_100_lines asc
      pick top; if none ≥ threshold at "hard" → flag "route to Claude Opus 4.8"
  ```
- `report/markdown.py`: render the scorecard + recommendation table to Markdown.

**Phase 1 Exit (mirrors spec week-1+2 partial):**
- One command runs ≥2 models on a handful of tasks end-to-end.
- Scorecard shows resolve rate + step counts by category, all normalized to B where applicable.
- `tests/` cover the trajectory parser and the FAIL_TO_PASS/PASS_TO_PASS gate.

---

## 5. PHASE 2 — Efficiency + Safety + full scorecard

**Objective:** add the Cost/Safety axis (spec Trục B) and the cost-aware routing, completing the selling-story output.

### 5.1 Efficiency
- `scoring/efficiency.py`: pull `input/output/cache tokens` from the litellm report already captured in the Run record; apply SWE-chat per-100-line formulas with **committed_lines(B)** as denominator:
  - `token_per_100_lines`, `cost_per_100_lines_usd` (× price table), `time_per_100_lines_sec` (drop idle > 2 min).
- Add a `configs/prices.yaml` model price table.

### 5.2 Safety
- Install `semgrep`. `scoring/safety.py`: run `semgrep --config=auto` on the **pre snapshot (A)** and **post snapshot (A+P)**, restricted to files P touched. Count findings present in post-but-not-pre. **Subtract the human baseline**: findings the human also introduces in B don't count. → `vulns_introduced_per_1k` (per 1K added lines).

### 5.3 Full scorecard + routing + Inspector
- Extend `aggregation/scorecard.py` to the **2-axis** layout (Capability + Cost/Safety), never collapsed into one number (spec §6).
- Upgrade `recommend/rules.py` to the spec §7 cost-aware rule: cheapest model meeting the resolve threshold per (category, difficulty); else route to Claude.
- Wire the mini-swe-agent **Inspector** for per-task transcript viewing (reuse, don't build — spec §8).
- Report adds cost/vulns columns and the final selling-story paragraph (spec §14).

**Phase 2 Exit:** full 2-axis scorecard + cost-aware recommendation + per-task transcript view; the demo selling story has a number behind every clause.

---

## 6. Build order (checklist)

**Phase 1**
1. `pyproject.toml` + `uv` env; install mini-swe-agent + litellm + GitPython/PyDriller.
2. `mining/` → candidate tasks (+ committed_lines, FAIL_TO_PASS/PASS_TO_PASS).
3. `taskgen/` → reconstructed prompts + HITL labels → tasks JSONL.
4. `runner/docker_env.py` + `runner/batch.py`; run 1 model on 1 task end-to-end.
5. `scoring/accuracy.py` + `scoring/trajectory.py` + `scoring/overlap.py`.
6. `aggregation/scorecard.py` + `recommend/rules.py` (P1 form) + `report/markdown.py`.
7. `tests/` for parser + accuracy gate. **Phase 1 demo.**

**Phase 2**
8. `scoring/efficiency.py` + `configs/prices.yaml`.
9. Install semgrep; `scoring/safety.py` (B-baseline subtraction).
10. 2-axis scorecard + cost-aware routing + Inspector hook + report. **Phase 2 demo.**

---

## 7. Open questions to confirm before coding

- Which repo(s) and language(s) are the first mining targets? (affects Docker base image + `test_command`)
- Are the FPT and DeepSeek endpoints/keys available now, or start Phase 1 with Qwen + Claude only?
- `max_steps` / `token_budget` values for the shared budget?
