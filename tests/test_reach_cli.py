"""`xpt affected` and `xpt test --affected` across the projects of one repository."""

import subprocess
import sys
from pathlib import Path

import pytest
from cli_support import xpt
from reach_project import BUN, GO, PYTHON, RUST, edit, needs, repository

pytestmark = [pytest.mark.usefixtures("git_environment"), needs["go"], needs["bun"]]


def build_map(root: Path) -> None:
    command = [sys.executable, "-m", "pytest", "--xpt-map", "-p", "no:cacheprovider"]
    subprocess.run(command, cwd=root / "api", check=True, capture_output=True)


def test_one_report_covers_every_language(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    repository(tmp_path, PYTHON, BUN, GO)
    build_map(tmp_path)
    edit(tmp_path, "api/price.py", "n - 1", "n - 2")
    edit(tmp_path, "svc/ship/ship.go", "5", "6")
    root = ("--root", str(tmp_path))
    ran = xpt(capsys, "affected", *root)
    assert ran.code == 0
    lines = ran.out.splitlines()
    assert lines[1:] == [
        "  test_price.py::test_total  ran price.py:total, which changed",
        "go svc: 1 package reaches the code changed since main:",
        "  ./ship  reaches svc/ship/ship.go, which changed",
        "bun web: nothing reaches the code changed since main.",
        "Next: xpt test --affected",
    ]
    data = xpt(capsys, "affected", "--json", *root).json
    assert [(s["runner"], s["level"], len(s["tests"])) for s in data["suites"]] == [
        ("pytest", "test", 1),
        ("go", "package", 1),
        ("bun", "file", 0),
    ]
    tested = xpt(capsys, "test", "--affected", *root)
    assert tested.code == 1
    assert [line.split(" in ")[0] for line in tested.out.splitlines()[-2:]] == [
        "pytest api: passed",
        "go svc: failed",
    ]


def test_nothing_changed_runs_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    repository(tmp_path, BUN, GO)
    ran = xpt(capsys, "test", "--affected", "--root", str(tmp_path))
    assert (ran.code, ran.out.splitlines()[-1]) == (0, "Nothing to run.")


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (("test", "--since", "main"), "only with --affected"),
        (("test", "--affected", "--", "go", "test"), "give no command"),
        (("affected", "--", "pytest"), "Run xpt test --affected"),
    ],
)
def test_options_that_do_not_fit_together_are_usage_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: tuple[str, ...], message: str
):
    repository(tmp_path, BUN, GO)
    ran = xpt(capsys, argv[0], "--root", str(tmp_path), *argv[1:])
    assert (ran.code, message in ran.err) == (2, True)


BREAKS = [
    ("svc/price/price.go", "return n\n", "return n + 7\n"),
    ("svc/ship/ship.go", "return 5", "return 6"),
    ("web/lib/rate.ts", "0.1", "0.1)"),
    ("web/lib/cart.ts", "return n;", "return n + 7;"),
    ("web/lib/ship.ts", "5", "6"),
    ("native/price/src/lib.rs", "    n\n", "    n + 7\n"),
    ("native/ship/src/lib.rs", "    5\n", "    6\n"),
    ("native/price/tests/other.rs", "3), 3", "3), 4"),
    ("api/price.py", "    return n\n", "    return n + 7\n"),
]


@needs["cargo"]
def test_every_project_that_fails_on_a_broken_line_fails_on_the_chosen_tests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    repository(tmp_path, PYTHON, BUN, GO, RUST)
    build_map(tmp_path)
    root = ("--root", str(tmp_path))
    for path, old, new in BREAKS:
        edit(tmp_path, path, old, new)
        full = xpt(capsys, "test", "--json", *root).json
        chosen = xpt(capsys, "test", "--affected", "--json", *root).json
        assert chosen["affected"]["all"] is False
        failing = [{s["directory"] for s in r["suites"] if s["code"]} for r in (full, chosen)]
        assert failing == [{path.split("/")[0]}] * 2, path
        edit(tmp_path, path, new, old)
