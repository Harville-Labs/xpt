import os
import sys
import textwrap
from pathlib import Path

import pytest

from xpt.accept import accept
from xpt.group import group
from xpt.record import load_run

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the stand-in for xfmt is a script")

LONG = "expect([1, 2, 3])\n"
STAND_IN = """\
#!{python}
import pathlib, sys
paths = [a for a in sys.argv[1:] if a.endswith(".py")]
pathlib.Path("calls").open("a").write(" ".join(sys.argv[1:]) + "\\n")
for path in map(pathlib.Path, paths):
    text = path.read_text()
    if "--check" not in sys.argv:
        path.write_text(text.replace("[1, 2, 3], [", "[1, 2, 3],[").replace("  # wide", ""))
    elif "  # wide" in text:
        print(f"{{path}}:1:1 format: Not formatted.")
sys.exit({code})
"""


@pytest.fixture
def project(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch):
    programs = pytester.mkdir("programs")
    monkeypatch.setenv("PATH", f"{programs}{os.pathsep}{os.environ['PATH']}")

    def run(source: str = LONG, *, settings: bool = True, code: int = 0, dry_run: bool = False):
        program = programs / "xfmt"
        program.write_text(STAND_IN.format(python=sys.executable, code=code), encoding="utf-8")
        program.chmod(0o755)
        if settings:
            (pytester.path / "xfmt.toml").touch()
        test = pytester.path / "test_it.py"
        body = textwrap.indent(source, "    ")
        test.write_text(f"from xpt import expect\n\n\ndef test_it():\n{body}", encoding="utf-8")
        pytester.runpytest_subprocess("-p", "no:cacheprovider").assert_outcomes(failed=1)
        result = accept(pytester.path, group(load_run(pytester.path)), dry_run=dry_run)
        assert [o.status for o in result.outcomes] == ["accepted"]
        return test.read_text(encoding="utf-8").splitlines()[-1].strip()

    return run


def calls(root: Path) -> list[str]:
    file = root / "calls"
    return file.read_text(encoding="utf-8").splitlines() if file.exists() else []


def test_a_file_that_xfmt_laid_out_stays_that_way(project, pytester: pytest.Pytester):
    assert project() == "expect([1, 2, 3],[1, 2, 3])"
    assert calls(pytester.path) == [
        "--no-scripts --check --only format test_it.py",
        "--no-scripts test_it.py",
    ]


def test_a_file_that_xfmt_had_not_laid_out_only_gets_its_value(project):
    assert project("expect([1, 2, 3])  # wide\n") == "expect([1, 2, 3], [1, 2, 3])  # wide"


def test_a_project_without_settings_for_xfmt_is_left_alone(project, pytester: pytest.Pytester):
    assert project(settings=False) == "expect([1, 2, 3], [1, 2, 3])"
    assert calls(pytester.path) == []


def test_an_xfmt_that_fails_leaves_the_accepted_value(project):
    assert project(code=2) == "expect([1, 2, 3], [1, 2, 3])"


def test_a_dry_run_formats_nothing(project, pytester: pytest.Pytester):
    assert project(dry_run=True) == "expect([1, 2, 3])"
    assert calls(pytester.path) == []
