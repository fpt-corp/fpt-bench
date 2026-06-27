"""`fptbench models` — show the configured lineup and optionally ping each model."""

from __future__ import annotations

import argparse


def cmd_models(args: argparse.Namespace) -> int:
    from ..config import load_models
    cfg = load_models()

    print("Solvers (candidates):")
    for s in cfg.solvers:
        base = f" via {s.api_base}" if s.api_base else ""
        print(f"  - {s.name:<20} {s.litellm_model}{base}")
    print(f"Task-gen: {cfg.taskgen.name} ({cfg.taskgen.litellm_model})")

    if not args.ping:
        return 0

    import litellm
    print("\nPinging each solver (1-token probe)...")
    rc = 0
    for s in cfg.solvers:
        kwargs = {"model": s.litellm_model, "api_key": s.api_key, "max_tokens": 1,
                  "messages": [{"role": "user", "content": "ping"}]}
        if s.api_base:
            kwargs["api_base"] = s.api_base
        try:
            litellm.completion(**kwargs)
            print(f"  - {s.name:<20} OK")
        except Exception as e:  # noqa: BLE001
            print(f"  - {s.name:<20} FAIL: {type(e).__name__}: {str(e)[:120]}")
            rc = 1
    return rc
