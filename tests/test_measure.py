"""`xpt coverage` without a command runs each project's own coverage tool and joins the lines."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from cli_support import xpt
from project_support import write_files
from reach_project import BUN, GO, PYTHON, RUST, edit, needs, repository

pytestmark = pytest.mark.usefixtures("git_environment")


def has_llvm_tools() -> bool:
    if shutil.which("rustc") is None:
        return False
    command = ["rustc", "--print", "sysroot"]
    sysroot = subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()
    return any(Path(sysroot).glob("lib/rustlib/*/bin/llvm-cov*"))


def not_run(capsys: pytest.CaptureFixture[str], root: Path) -> dict[str, list[int]]:
    """The changed lines that did not run, by `path function`."""
    data = xpt(capsys, "coverage", "--json", "--root", str(root)).json
    assert data["unmeasured"] == []
    return {
        f"{f['path']} {f['function']}": [n["line"] for n in f["not_run"]]
        for f in data["functions"]
        if f["not_run"]
    }


@needs["go"]
def test_go_reports_blocks_no_test_ran_even_in_a_package_without_tests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    repository(tmp_path, GO)
    total = "package price\n\nfunc Total(n int) int {\n\t// limits\n\tif n > 10 {\n\t\treturn n - 2\n\t} else if n < 0 {\n\t\treturn 0\n\t}\n\treturn n +\n\t\t0\n}\n"
    alone = "package alone\n\ntype T struct{ A int }\n\nfunc (t *T) Get() int {\n\treturn t.A\n}\n"
    write_files(tmp_path, {"svc/price/price.go": total, "svc/alone/alone.go": alone})
    assert not_run(capsys, tmp_path) == {
        "svc/price/price.go Total": [6, 8],
        "svc/alone/alone.go T.Get": [6],
    }


@needs["bun"]
def test_bun_reports_lines_no_test_ran_even_in_a_file_no_test_loads(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    repository(tmp_path, BUN)
    edit(tmp_path, "web/lib/cart.ts", "return n * (1", "return n * (2")
    alone = "export interface A {\n  a: number;\n}\n\nexport function alone(): number {\n  return 1;\n}\n"
    write_files(tmp_path, {"web/lib/alone.ts": alone})
    assert not_run(capsys, tmp_path) == {
        "web/lib/cart.ts total": [6],
        "web/lib/alone.ts alone": [6],
    }


@pytest.mark.skipif(not has_llvm_tools(), reason="needs rustup component add llvm-tools")
def test_rust_reports_lines_no_test_ran_and_counts_documentation_tests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    repository(tmp_path, RUST)
    source = "pub struct Cart(pub u32);\n\nimpl Cart {\n    /// ```\n    /// assert_eq!(price::Cart(1).twice(), 2);\n    /// ```\n    pub fn twice(&self) -> u32 {\n        self.0 * 2\n    }\n\n    pub fn half(&self) -> u32 {\n        self.0 / 2\n    }\n}\n"
    path = tmp_path / "native/price/src/lib.rs"
    path.write_text(path.read_text(encoding="utf-8") + source, encoding="utf-8")
    edit(tmp_path, "native/price/src/lib.rs", "n - 1", "n - 2")
    assert not_run(capsys, tmp_path) == {
        "native/price/src/lib.rs total": [3],
        "native/price/src/lib.rs Cart::half": [17, 18],
    }


VITEST = f"""#!{sys.executable}
import json, os, sys
options = dict(a.split("=", 1) for a in sys.argv if a.startswith("--") and "=" in a)
assert options["--coverage.include"] == "lib/cart.ts"
def span(start, end):
    return {{"start": {{"line": start, "column": 0}}, "end": {{"line": end, "column": None}}}}
file = {{
    "statementMap": {{"0": span(5, 7), "1": span(6, 6), "2": span(8, 8)}},
    "fnMap": {{"0": {{"name": "total", "loc": span(3, 9)}}}},
    "s": {{"0": 1, "1": 0, "2": 1}},
}}
directory = options["--coverage.reportsDirectory"]
os.makedirs(directory)
with open(os.path.join(directory, "coverage-final.json"), "w") as out:
    json.dump({{os.path.join(os.getcwd(), "lib/cart.ts"): file}}, out)
"""


def vitest_project(root: Path, *packages: str) -> Path:
    files = {k: v for k, v in BUN.items() if "package.json" not in k}
    repository(root, files, {"web/package.json": json.dumps({"devDependencies": {"vitest": "5"}})})
    installed = {f"web/node_modules/{p}/package.json": '{"version": "5.1.2"}' for p in packages}
    write_files(root, installed | {"web/node_modules/.bin/vitest": VITEST})
    (root / "web/node_modules/.bin/vitest").chmod(0o755)
    for old, new in (("n > 10", "n > 11"), ("n * (1", "n * (2"), ("return n;", "return n + 0;")):
        edit(root, "web/lib/cart.ts", old, new)
    return root


@pytest.mark.skipif(sys.platform == "win32", reason="runs a script by its first line")
def test_vitest_reads_statements_from_the_installed_provider(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    vitest_project(tmp_path, "vitest", "@vitest/coverage-v8")
    data = xpt(capsys, "coverage", "--json", "--root", str(tmp_path)).json
    [function] = data["functions"]
    assert (function["function"], function["changed"]) == ("total", [5, 6, 8])
    assert [n["line"] for n in function["not_run"]] == [6]


def test_a_missing_coverage_package_is_named_with_its_install_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    vitest_project(tmp_path, "vitest")
    ran = xpt(capsys, "coverage", "--root", str(tmp_path))
    assert ran.code == 1
    assert ran.out.splitlines() == [
        "not in the coverage data, left out: web/lib/cart.ts",
        "vitest web was not measured: it needs @vitest/coverage-v8. Install it with "
        "npm install -D @vitest/coverage-v8@5.1.2.",
        "No changed line was measured (since main).",
    ]


@needs["go"]
@needs["bun"]
def test_one_report_covers_every_language_and_a_failing_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    repository(tmp_path, PYTHON, BUN, GO)
    edit(tmp_path, "api/price.py", "n - 1", "n - 2")
    edit(tmp_path, "svc/ship/ship.go", "5", "6")
    ran = xpt(capsys, "coverage", "--root", str(tmp_path))
    assert ran.code == 1
    assert ran.out.splitlines() == [
        "api/price.py total: 1 of 1 changed line not run",
        "  3 |         return n - 2",
        "go svc exited 1: tests failed, and a failing test may stop before its lines.",
        "1 of 2 changed lines not run, in 1 function (since main).",
    ]
