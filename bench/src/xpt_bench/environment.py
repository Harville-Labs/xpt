"""What the commands that xpt-bench starts inherit."""

import os
from pathlib import Path

KEPT = {"CLAUDE_CONFIG_DIR", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX"}


def clean_env(cache: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    """The environment of a run, without what would attach its agent to the Claude Code session
    that started xpt-bench instead of a session of its own."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k in KEPT or not (k.startswith("CLAUDE") or k.startswith("XPT_") or k == "VIRTUAL_ENV")
    }
    env["UV_CACHE_DIR"] = str(cache)
    env.update(extra or {})
    return env


def judge_env(codex_home: Path) -> dict[str, str]:
    return {**os.environ, "CODEX_HOME": str(codex_home)}
