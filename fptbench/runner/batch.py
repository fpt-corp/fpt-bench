"""Run solver models on tasks via mini-swe-agent (bash-only / textbased scaffold).

Each (model, task) pair gets a fresh isolated worktree checked out at base_commit
A. The agent works there; we capture its final patch (git diff) and its linear
trajectory, then derive the Tool/Step counts. Same budget + scaffold for every
model → fair cross-model comparison (spec §13).
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import yaml

from ..config import ModelSpec, load_models, load_run
from ..schemas import Run, load_dataclasses, read_jsonl, write_jsonl, Task
from ..workspace import checkout_at, clone_path, diff_against_head
from ..scoring.trajectory import parse_trajectory


def _agent_templates() -> dict:
    """Load the bundled bash-only (textbased) templates from mini-swe-agent."""
    import minisweagent
    cfg_path = Path(minisweagent.package_dir) / "config" / "default.yaml"
    return yaml.safe_load(cfg_path.read_text()).get("agent", {})


def _build_model(spec: ModelSpec):
    from minisweagent.models.litellm_textbased_model import LitellmTextbasedModel
    model_kwargs: dict = {"temperature": 0.0}
    if spec.api_key:
        model_kwargs["api_key"] = spec.api_key
    if spec.api_base:
        model_kwargs["api_base"] = spec.api_base
    # We price tokens ourselves (Phase 2); ignore mini-swe-agent's internal cost
    # tracking, which can't map custom gateway models like the FPT-hosted ones.
    return LitellmTextbasedModel(model_name=spec.litellm_model, model_kwargs=model_kwargs,
                                 cost_tracking="ignore_errors")


def _run_one(task: Task, spec: ModelSpec, clone: Path, scratch: Path,
             traj_dir: Path, run_cfg) -> Run:
    from minisweagent.agents.default import DefaultAgent
    from minisweagent.environments.local import LocalEnvironment

    run_id = f"run_{task.task_id}_{spec.name}"
    traj_path = traj_dir / f"{run_id}.json"
    templates = _agent_templates()
    started = time.time()
    run = Run(run_id=run_id, task_id=task.task_id, model=spec.name,
              trajectory_path=str(traj_path))

    try:
        with checkout_at(clone, task.base_commit, scratch) as wt:
            model = _build_model(spec)
            env = LocalEnvironment(cwd=str(wt), timeout=180)
            agent = DefaultAgent(
                model, env,
                system_template=templates["system_template"],
                instance_template=templates["instance_template"],
                step_limit=run_cfg.max_steps,
                cost_limit=run_cfg.token_budget / 1_000_000 * 20,  # generous $ ceiling
                wall_time_limit_seconds=run_cfg.timeout_sec,
                output_path=traj_path,
            )
            try:
                agent.run(task=task.task_prompt)
            except Exception as e:  # LimitsExceeded / Submitted / etc. — still capture work
                run.error = f"{type(e).__name__}: {e}"
            run.final_patch = diff_against_head(wt)
            run.bash_actions, run.total_steps = parse_trajectory(agent.messages)
            run.estimated_cost_usd = float(getattr(agent, "cost", 0.0) or 0.0)
    except Exception as e:  # noqa: BLE001 — infra failure shouldn't kill the batch
        run.error = f"infra: {type(e).__name__}: {e}"

    run.session_runtime_sec = round(time.time() - started, 1)
    return run


def cmd_run(args: argparse.Namespace) -> int:
    data = Path(args.data_dir)
    tasks = load_dataclasses(data / "tasks" / "tasks.jsonl", Task)
    if not tasks:
        print("[run] no tasks.jsonl — run `fptbench taskgen` first")
        return 1
    if args.task:
        tasks = [t for t in tasks if t.task_id in set(args.task)]

    models_cfg = load_models()
    solvers = models_cfg.solvers
    if args.model:
        wanted = set(args.model)
        solvers = [s for s in solvers if s.name in wanted]
    if not solvers:
        print(f"[run] no matching solvers; configured: {[s.name for s in models_cfg.solvers]}")
        return 1

    run_cfg = load_run()
    repo_name = tasks[0].repo
    clone = clone_path(data, repo_name)
    if not (clone / ".git").exists():
        print(f"[run] mine clone not found at {clone}; run `fptbench mine` first")
        return 1
    scratch = data / "work" / "scratch"
    traj_dir = data / "runs" / "traj"
    traj_dir.mkdir(parents=True, exist_ok=True)

    # upsert into runs.jsonl
    existing = {(r["task_id"], r["model"]): r for r in read_jsonl(data / "runs" / "runs.jsonl")}
    for task in tasks:
        for spec in solvers:
            print(f"[run] {task.task_id} x {spec.name} ...", flush=True)
            run = _run_one(task, spec, clone, scratch, traj_dir, run_cfg)
            existing[(task.task_id, spec.name)] = _to_dict(run)
            status = run.error or f"{run.total_steps} steps, {len(run.final_patch)} patch chars"
            print(f"        -> {status}")

    write_jsonl(data / "runs" / "runs.jsonl", list(existing.values()))
    print(f"[run] wrote {len(existing)} run record(s) -> {data/'runs'/'runs.jsonl'}")
    return 0


def _to_dict(run: Run) -> dict:
    from dataclasses import asdict
    return asdict(run)
