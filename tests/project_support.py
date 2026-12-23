import subprocess
from collections.abc import Mapping
from pathlib import Path

import pytest


def write_files(root: Path, files: Mapping[str, str]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def sample_project(pytester: pytest.Pytester, tests: str) -> pytest.Pytester:
    """A project that holds only `tests`, as test_sample.py."""
    write_files(pytester.path, {"test_sample.py": tests})
    pytester.makeini("[pytest]\n")
    return pytester


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )
