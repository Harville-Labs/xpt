import json
import os
import shutil
import sys
import time
from pathlib import Path

import pytest
from cli_support import xpt

from xpt.runners import suites

REPO = Path(__file__).parent.parent
BIN = REPO / "js/node_modules/.bin"

needs = {
    "go": pytest.mark.skipif(shutil.which("go") is None, reason="needs Go"),
    "cargo": pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust"),
    "bun": pytest.mark.skipif(
        shutil.which("bun") is None or not (REPO / "js/dist").is_dir(),
        reason="needs Bun and a built js/",
    ),
    "vitest": pytest.mark.skipif(
        shutil.which("vitest", path=BIN) is None or not (REPO / "js/dist").is_dir(),
        reason="needs a built js/ with its packages installed",
    ),
}

GO = """package shop

import (
	"testing"

	"github.com/Harville-Labs/xpt/go"
)

type order struct {
	ID    int
	Items []*line
	Meta  map[string]any
}

type level int

type line struct{ SKU string }

func TestOrder(t *testing.T) {
	xpt.Expect(t, order{7, []*line{{"a"}}, map[string]any{"n": int64(3), "zero": level(2)}})
	xpt.Expect(t, 3, 4)
	xpt.ExpectFile(t, map[int]string{10: "a", 9: "b"}, "testdata/map.json")
	t.Run("sub", func(t *testing.T) {
		xpt.Expect(t, "a\\nb", "")
	})
}
"""
GO_ACCEPTED = """func TestOrder(t *testing.T) {
	xpt.Expect(t, order{7, []*line{{"a"}}, map[string]any{"n": int64(3), "zero": level(2)}}, order{
		ID:    7,
		Items: []*line{&line{SKU: "a"}},
		Meta:  map[string]any{"n": int64(3), "zero": xpt.As[level](2)},
	})
	xpt.Expect(t, 3, 3)
	xpt.ExpectFile(t, map[int]string{10: "a", 9: "b"}, "testdata/map.json")
	t.Run("sub", func(t *testing.T) {
		xpt.Expect(t, "a\\nb", `a
b`)
	})
}
"""
RUST = """#[derive(Debug)]
struct Point {
    x: i32,
    name: &'static str,
}

#[test]
fn debug() {
    xpt::expect!(Point { x: 1, name: "a\\"#" });
    xpt::expect!(1 + 1, "3");
\txpt::expect!("line\\n  two\\n", "");
    xpt::expect_file!("big\\ntext\\n", "big.txt");
}
"""
RUST_ACCEPTED = """    xpt::expect!(Point { x: 1, name: "a\\"#" }, r##"
        Point {
            x: 1,
            name: "a\\"#",
        }
    "##);
    xpt::expect!(1 + 1, "2");
\txpt::expect!("line\\n  two\\n", r#"
\t    line
\t      two

\t"#);
"""
JAVASCRIPT = """import { describe, test } from "RUNNER";
import { expect } from "@harville-labs/xpt";

describe("cart > sum", () => {
  test("totals", () => {
    const smile = "😀"; expect(smile + 1, "x");
    expect({ total: 12.5, when: new Date(0), none: undefined, zero: -0 });
    expect(new Map([["k", new Set([1n])]]));
    expect.file({ rows: [1, 2] }, "rows.json");
  });
});
"""
JAVASCRIPT_ACCEPTED = """    const smile = "😀"; expect(smile + 1, "😀1");
    expect({ total: 12.5, when: new Date(0), none: undefined, zero: -0 }, {
      total: 12.5,
      when: new Date("1970-01-01T00:00:00.000Z"),
      none: undefined,
      zero: -0,
    });
    expect(new Map([["k", new Set([1n])]]), new Map([["k", new Set([1n])]]));
"""


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def go_module(root: Path) -> None:
    write(
        root,
        {
            "go.mod": "module example.com/shop\n\ngo 1.24\n\n"
            "require github.com/Harville-Labs/xpt/go v0.0.0\n\n"
            f'replace github.com/Harville-Labs/xpt/go => "{(REPO / "go").as_posix()}"\n',
            "shop_test.go": GO,
        },
    )


def age_past_the_go_cache_cutoff(module: Path) -> None:
    """Go never caches a test that read a file changed in the last few seconds."""
    an_hour_ago = time.time() - 3600
    for path in module.iterdir():
        os.utime(path, (an_hour_ago, an_hour_ago))


def crate(root: Path) -> None:
    write(
        root,
        {
            "Cargo.toml": '[package]\nname = "shop"\nversion = "0.0.0"\nedition = "2024"\n\n'
            f"[dev-dependencies]\nxpt = {{ path = '{REPO / 'rust'}' }}\n",
            "src/lib.rs": "",
            "tests/shop.rs": RUST,
        },
    )


def package(root: Path, runner: str) -> None:
    module = {"vitest": "vitest", "bun": "bun:test"}[runner]
    script = {"vitest": "vitest run", "bun": "bun test"}[runner]
    write(
        root,
        {
            "package.json": json.dumps({"type": "module", "scripts": {"test": script}}),
            "cart.test.ts": JAVASCRIPT.replace("RUNNER", module),
        },
    )
    modules = root / "node_modules"
    (modules / "@harville-labs").mkdir(parents=True)
    (modules / "@harville-labs/xpt").symlink_to(REPO / "js", target_is_directory=True)
    if runner == "vitest":
        (modules / ".bin").symlink_to(BIN, target_is_directory=True)
        (modules / "vitest").symlink_to(REPO / "js/node_modules/vitest", target_is_directory=True)


@pytest.mark.parametrize(
    ("runner", "source", "accepted"),
    [
        pytest.param("go", "shop_test.go", GO_ACCEPTED, marks=needs["go"]),
        pytest.param("cargo", "tests/shop.rs", RUST_ACCEPTED, marks=needs["cargo"]),
        pytest.param("vitest", "cart.test.ts", JAVASCRIPT_ACCEPTED, marks=needs["vitest"]),
        pytest.param("bun", "cart.test.ts", JAVASCRIPT_ACCEPTED, marks=needs["bun"]),
    ],
)
def test_one_accept_makes_every_failed_call_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], runner: str, source: str, accepted: str
):
    project = tmp_path / "part"
    if runner == "go":
        go_module(project)
    elif runner == "cargo":
        crate(project)
    else:
        package(project, runner)
    root = ("--root", str(tmp_path))
    ran = xpt(capsys, "test", *root)
    assert (ran.code, ran.out.splitlines()[-1].split(" in ")[0]) == (1, f"{runner} part: failed")
    assert "4 failures" in ran.out
    assert xpt(capsys, "accept", "--all", *root).code == 0
    assert accepted in (project / source).read_text(encoding="utf-8")
    ran = xpt(capsys, "test", *root)
    assert (ran.code, ran.out.split(" in ")[0]) == (0, f"{runner} part: passed")


def test_pytest_joins_the_run_of_the_repository_above_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    write(
        tmp_path,
        {
            "api/pyproject.toml": "[tool.pytest.ini_options]\n",
            "api/test_a.py": "from xpt import expect\n\ndef test_a():\n    expect(2, 3)\n",
        },
    )
    root = ("--root", str(tmp_path))
    ran = xpt(capsys, "test", *root)
    assert ran.code == 1
    assert "value: 3 -> 2" in ran.out
    [group] = xpt(capsys, "failures", "--json", *root).json["groups"]
    assert (group["site"]["path"], group["tests"]) == ("api/test_a.py", ["api/test_a.py::test_a"])
    assert xpt(capsys, "accept", "--all", "--verify", *root).code == 0


def test_a_failure_xpt_did_not_record_shows_the_runner_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    ran = xpt(
        capsys, "test", "--root", str(tmp_path), "--", sys.executable, "-c", "print('boom'); 1 / 0"
    )
    assert ran.code == 1
    assert "boom" in ran.out
    assert "ZeroDivisionError" in ran.out
    assert "failed in" in ran.out.splitlines()[-1]


def test_a_command_that_is_not_installed_fails_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    ran = xpt(capsys, "test", "--root", str(tmp_path), "--", "no-such-runner")
    assert (ran.code, ran.out.splitlines()[-1]) == (1, "command: did not start")
    assert "no-such-runner could not start" in ran.out


def test_nothing_to_test_is_an_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    ran = xpt(capsys, "test", "--root", str(tmp_path))
    assert ran.code == 2
    assert "found no project to test" in ran.err


def test_suites_finds_each_project_once(tmp_path: Path):
    write(
        tmp_path,
        {
            "pyproject.toml": "[tool.pytest.ini_options]\n",
            "libs/a/pyproject.toml": "[tool.pytest.ini_options]\n",
            "libs/b/pyproject.toml": "[tool.pytest.ini_options]\n",
            "libs/b/uv.lock": "",
            "web/package.json": '{"devDependencies": {"vitest": "5"}}',
            "web/node_modules/dep/package.json": '{"scripts": {"test": "bun test"}}',
            "cli/package.json": '{"scripts": {"test": "bun test --coverage"}}',
            "site/package.json": '{"scripts": {"build": "vite build"}}',
            "svc/go.mod": "module svc\n",
            "native/Cargo.toml": "[workspace]\nmembers = ['one']\n",
            "native/one/Cargo.toml": "[package]\nname = 'one'\n",
            "tests/fixtures/go.mod": "module fixture\n",
        },
    )
    assert [(s.runner, s.directory) for s in suites(tmp_path, [tmp_path])] == [
        ("pytest", "."),
        ("pytest", "libs/b"),
        ("bun", "cli"),
        ("cargo", "native"),
        ("go", "svc"),
        ("vitest", "web"),
    ]


def test_suites_keeps_a_nested_project_that_the_one_above_does_not_test(tmp_path: Path):
    write(
        tmp_path,
        {
            "pyproject.toml": "[tool.pytest.ini_options]\ntestpaths = ['tests']\n",
            "tests/one/pytest.ini": "[pytest]\n",
            "libs/a/pyproject.toml": "[tool.pytest.ini_options]\n",
            "Cargo.toml": "[workspace]\nmembers = ['one']\nexclude = ['fuzz']\n",
            "one/Cargo.toml": "[package]\nname = 'one'\n",
            "fuzz/Cargo.toml": "[package]\nname = 'fuzz'\n",
        },
    )
    found = [(s.runner, s.directory) for s in suites(tmp_path, [tmp_path])]
    assert found == [("pytest", "."), ("pytest", "libs/a"), ("cargo", "."), ("cargo", "fuzz")]


@pytest.mark.parametrize(
    ("files", "paths", "message"),
    [
        ({"a/go.mod": "", "b/x": ""}, ["a", "b"], "found no project to test in"),
        ({"package.json": '{"scripts": {},}'}, [], "package.json is not valid JSON"),
        ({"Cargo.toml": "[", "a/Cargo.toml": ""}, [], "Cargo.toml is not valid TOML"),
    ],
)
def test_a_project_that_cannot_be_found_or_read_is_an_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    files: dict[str, str],
    paths: list[str],
    message: str,
):
    write(tmp_path, files)
    ran = xpt(capsys, "test", "--root", str(tmp_path), *paths)
    assert (ran.code, message in ran.err) == (2, True)


@needs["go"]
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_accept_keeps_a_formatted_go_file_formatted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], newline: str
):
    go_module(tmp_path)
    path = tmp_path / "shop_test.go"
    path.write_bytes(GO.replace("\n", newline).encode())
    root = ("--root", str(tmp_path))
    xpt(capsys, "test", *root)
    assert xpt(capsys, "accept", "--all", *root).code == 0
    assert GO_ACCEPTED.replace("\n", newline).encode() in path.read_bytes()


@needs["go"]
def test_go_does_not_cache_a_recorded_failure_as_a_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    go_module(tmp_path / "part")
    age_past_the_go_cache_cutoff(tmp_path / "part")
    codes = [xpt(capsys, "test", "--root", str(tmp_path)).code for _ in range(4)]
    assert codes == [1, 1, 1, 1]


def test_a_child_of_a_test_run_does_not_join_its_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    write(
        tmp_path,
        {
            "pyproject.toml": "[tool.pytest.ini_options]\n",
            "test_a.py": "import os\n\ndef test_a():\n    assert 'XPT_RUN_DIR' not in os.environ\n",
        },
    )
    assert xpt(capsys, "test", "--root", str(tmp_path)).code == 0


def test_verify_refuses_values_from_other_runners(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    from test_languages import fail

    write(tmp_path, {"a.ts": "expect(f());\n"})
    fail(tmp_path, "a.ts", 1, 1, 1)
    ran = xpt(capsys, "accept", "--all", "--verify", "--root", str(tmp_path))
    assert ran.code == 2
    assert "Accept without it, then run xpt test." in ran.err
    assert (tmp_path / "a.ts").read_text() == "expect(f());\n"
