"""`xpt mutate` on TypeScript, Go, and Rust projects, with their own test runners."""

import shutil
from pathlib import Path

import pytest
from cli_support import xpt
from project_support import git, write_files

BIN = Path(__file__).parent.parent / "js/node_modules/.bin"

CODE = {
    "ts": (
        "export function fee(n: number): number {\n  if (n < 10) {\n    return 1;\n  }\n"
        "  return 0;\n}\n"
    ),
    "go": (
        "package shop\n\nfunc Fee(n int) int {\n\tif n < 10 {\n\t\treturn 1\n\t}\n\treturn 0\n}\n"
    ),
    "rs": "pub fn fee(n: i32) -> i32 {\n    if n < 10 {\n        return 1;\n    }\n    0\n}\n",
}
TYPESCRIPT_TEST = (
    'import { expect, test } from "RUNNER";\nimport { fee } from "./fee";\n\n'
    'test("fee", () => {\n  expect([1, 20].map(fee)).toEqual([1, 0]);\n});\n'
)
PROJECTS = {
    "bun": {
        "package.json": '{"scripts": {"test": "bun test"}}',
        "fee.ts": CODE["ts"],
        "fee.test.ts": TYPESCRIPT_TEST.replace("RUNNER", "bun:test"),
    },
    "vitest": {
        "package.json": '{"scripts": {"test": "vitest run"}}',
        "fee.ts": CODE["ts"],
        "fee.test.ts": TYPESCRIPT_TEST.replace("RUNNER", "vitest"),
    },
    "go": {
        "go.mod": "module example.com/shop\n\ngo 1.24\n",
        "fee.go": CODE["go"],
        "fee_test.go": 'package shop\n\nimport "testing"\n\nfunc TestFee(t *testing.T) {\n'
        '\tif Fee(1) != 1 || Fee(20) != 0 {\n\t\tt.Fatal("fee")\n\t}\n}\n',
    },
    "cargo": {
        "Cargo.toml": '[package]\nname = "shop"\nversion = "0.1.0"\nedition = "2021"\n',
        "src/lib.rs": f"{CODE['rs']}\n#[cfg(test)]\nmod tests {{\n    #[test]\n    fn fee() {{\n"
        "        assert_eq!((super::fee(1), super::fee(20)), (1, 0));\n    }\n}\n",
    },
}
STRONGER = {
    "bun": (
        "fee.test.ts",
        "[1, 20].map(fee)).toEqual([1, 0])",
        "[1, 10].map(fee)).toEqual([1, 0])",
    ),
    "vitest": (
        "fee.test.ts",
        "[1, 20].map(fee)).toEqual([1, 0])",
        "[1, 10].map(fee)).toEqual([1, 0])",
    ),
    "go": ("fee_test.go", "Fee(20)", "Fee(10)"),
    "cargo": ("src/lib.rs", "super::fee(20)", "super::fee(10)"),
}
REACHED = {"bun": "fee.test.ts", "vitest": "fee.test.ts", "go": ".", "cargo": "shop"}


@pytest.mark.parametrize("runner", ["bun", "vitest", "go", "cargo"])
def test_a_boundary_no_test_checks_is_listed_until_one_does(
    runner: str,
    git_environment: None,
    bare_directory: Path,
    capsys: pytest.CaptureFixture[str],
):
    if shutil.which(runner, path=BIN if runner == "vitest" else None) is None:
        pytest.skip(f"needs {runner}")
    root = write_files(bare_directory / "shop", PROJECTS[runner])
    if runner == "vitest":
        (root / "node_modules").symlink_to(BIN.parent)
    write_files(root, {".gitignore": "node_modules\ntarget/\nCargo.lock\n"})
    git(root, "init", "-q")
    ran = xpt(capsys, "mutate", "--root", str(root), "--json")
    assert ran.code == 1, ran.err
    [survivor] = ran.json["survivors"]
    assert survivor["before"].replace("(", "").replace(")", "") == "if n < 10 {"
    assert survivor["tests"] == [REACHED[runner]]

    name, weak, strong = STRONGER[runner]
    test = root / name
    test.write_text(test.read_text().replace(weak, strong))
    ran = xpt(capsys, "mutate", "--root", str(root), "--json")
    assert (ran.code, ran.json["survivors"]) == (0, []), ran.out
    assert ran.json["caught"] >= 1
    assert sorted(p.name for p in root.iterdir() if p.name == "target") == []


def test_a_break_runs_only_the_tests_that_import_its_file(
    git_environment: None, bare_directory: Path, capsys: pytest.CaptureFixture[str]
):
    if shutil.which("bun") is None:
        pytest.skip("needs bun")
    ran_it = (
        'import { appendFileSync } from "node:fs";\nappendFileSync(process.env.RAN_LOG!, "x");\n'
    )
    other = 'import { expect, test } from "bun:test";\ntest("other", () => expect(1).toBe(1));\n'
    alone = "export function alone(n: number) {\n  return n > 3;\n}\n"
    root = write_files(
        bare_directory / "shop",
        {**PROJECTS["bun"], "other.test.ts": ran_it + other, "alone.ts": alone},
    )
    git(root, "init", "-q")
    log = bare_directory / "log"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("RAN_LOG", str(log))
        ran = xpt(capsys, "mutate", "--root", str(root), "--json", "fee.ts")
    assert ran.json["survived"] + ran.json["caught"] >= 2
    assert log.read_text() == "xxx"
