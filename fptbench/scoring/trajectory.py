"""Parse a mini-swe-agent trajectory into the SWE-chat bash-action taxonomy.

mini-swe-agent is bash-only: every action is a shell command in the linear message
history. We extract each executed command and classify it by its leading verb into
read / grep / edit / git / build / nav / submit / other (SWE-chat Table 5 style).

This is the Tool/Step signal (Phase 1). It works identically for every model
because no native tool-calling is involved.
"""

from __future__ import annotations

import re
from collections import Counter

# command bucket -> matching leading tokens / patterns
_RULES: list[tuple[str, re.Pattern]] = [
    ("submit", re.compile(r"\bCOMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\b")),
    ("git", re.compile(r"^\s*git\b")),
    ("read", re.compile(r"^\s*(cat|less|more|head|tail|nl|bat)\b|sed\s+-n")),
    ("grep", re.compile(r"^\s*(grep|rg|ag|ack)\b|find\b.*-name")),
    ("edit", re.compile(r"sed\s+-i|>>?\s|tee\b|cat\s*<<|patch\b|apply\b|python[0-9.]*\s+-c\s+.*open\(")),
    ("build", re.compile(r"^\s*(pytest|tox|nox|make|just|mkdocs|npm|yarn|pnpm|go\s+test|cargo|uv\s+run|uvx|python[0-9.]*\s+-m)\b")),
    ("nav", re.compile(r"^\s*(ls|cd|pwd|tree|find)\b")),
]


def classify_command(cmd: str) -> str:
    for name, pat in _RULES:
        if pat.search(cmd):
            return name
    return "other"


def _commands_from_messages(messages: list[dict]) -> list[str]:
    """Pull executed bash commands out of the assistant turns."""
    cmds: list[str] = []
    block = re.compile(r"```(?:bash|mswea_bash_command|sh)?\s*\n(.*?)\n```", re.DOTALL)
    for m in messages:
        if m.get("role") != "assistant":
            continue
        content = m.get("content") or ""
        if isinstance(content, list):  # multimodal content parts
            content = " ".join(p.get("text", "") for p in content if isinstance(p, dict))
        found = block.findall(content)
        if found:
            cmds.extend(c.strip() for c in found)
        else:
            # toolcall-style trajectories store the command in tool_calls
            for tc in (m.get("tool_calls") or []):
                args = (tc.get("function") or {}).get("arguments", "")
                mm = re.search(r'"command"\s*:\s*"(.*?)"', args, re.DOTALL)
                if mm:
                    cmds.append(mm.group(1))
    return cmds


def parse_trajectory(messages: list[dict]) -> tuple[dict[str, int], int]:
    """Return (bash_actions by bucket, total_steps)."""
    cmds = _commands_from_messages(messages)
    counts: Counter[str] = Counter()
    steps = 0
    for c in cmds:
        bucket = classify_command(c)
        if bucket == "submit":
            continue  # the terminal submit isn't a working step
        counts[bucket] += 1
        steps += 1
    return dict(counts), steps
