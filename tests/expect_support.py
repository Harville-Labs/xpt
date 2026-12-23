import shutil
import subprocess
from typing import Any

import pytest

from xpt import expect


def failure(actual: object, *expected: object, **how: Any) -> str:
    """The message of an expect() that must fail."""
    with pytest.raises(AssertionError) as info:
        expect(actual, *expected, **how)
    return str(info.value)


def ruff_changes(src: str) -> str:
    """The diff `ruff format` would make to `src`, which is empty for source laid out its way."""
    ruff = shutil.which("ruff")
    assert ruff, "ruff must be installed in the dev environment"
    done = subprocess.run(
        [ruff, "format", "--isolated", "--line-length", "100", "--diff", "-"],
        input=src,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    return done.stdout
