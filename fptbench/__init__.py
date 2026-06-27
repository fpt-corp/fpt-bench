"""FPT coding-agent eval framework.

A thin layer over mini-swe-agent: mine tasks from a repo's commit history,
run candidate models, and score them on execution-based signals.

Phase 1 scores Accuracy + Tool/Step. Phase 2 adds Efficiency + Safety.
"""

__version__ = "0.1.0"
