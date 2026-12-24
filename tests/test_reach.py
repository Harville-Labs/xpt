"""Which tests a change can reach in each language, read from the source without running it."""

from pathlib import Path

import pytest
from project_support import write_files
from reach_project import BUN, GO, RUST, changed, chosen, commit, edit, needs, repository

from xpt.reach.select import Reach

pytestmark = pytest.mark.usefixtures("git_environment")


@needs["go"]
def test_go_chooses_the_packages_whose_tests_build_on_the_change(tmp_path: Path):
    repository(tmp_path, GO)
    assert changed(tmp_path) == {"svc": set()}
    edit(tmp_path, "svc/price/price.go", "n - 1", "n - 2")
    assert changed(tmp_path) == {"svc": {"./price", "./cart"}}
    commit(tmp_path)
    edit(tmp_path, "svc/price/price_test.go", "Total(2)", "Total(1)")
    assert changed(tmp_path) == {"svc": {"./price"}}


@needs["cargo"]
def test_rust_chooses_the_packages_or_only_the_edited_test_targets(tmp_path: Path):
    repository(tmp_path, RUST)
    edit(tmp_path, "native/ship/src/lib.rs", "    5\n", "    6\n")
    assert changed(tmp_path) == {"native": {"ship"}}
    commit(tmp_path)
    edit(tmp_path, "native/price/tests/total.rs", "total(2), 2", "total(4), 4")
    assert changed(tmp_path) == {"native": {"price/total"}}
    [selection] = Reach.of(tmp_path).changed()
    [suite] = selection.commands
    assert suite.command[-4:] == ("-p", "price", "--test", "total")


@needs["bun"]
def test_typescript_follows_imports_aliases_and_compiled_names(tmp_path: Path):
    repository(tmp_path, BUN)
    edit(tmp_path, "web/lib/rate.ts", "0.1", "0.2")
    assert changed(tmp_path) == {"web": {"web/cart.test.ts"}}


@needs["bun"]
@needs["go"]
def test_one_line_names_the_tests_that_can_run_it(tmp_path: Path):
    repository(tmp_path, BUN, GO)
    reach = Reach.of(tmp_path)
    assert chosen(reach.line("web/lib/ship.ts", 1)) == {"web": {"web/ship.test.ts"}, "svc": set()}
    assert chosen(reach.line("svc/ship/ship.go", 3)) == {"web": set(), "svc": {"./ship"}}


@needs["bun"]
@pytest.mark.parametrize(
    ("files", "reason"),
    [
        ({"web/data.json": "{}"}, "no import shows which tests read it"),
        ({"package.json": "{}"}, "no import shows which tests read it"),
        ({"web/lib/unused.ts": "export {};"}, "no test file imports it"),
        ({"web/lib/__mocks__/a.ts": "export {};"}, "a mock can replace a module anywhere"),
    ],
)
def test_a_file_no_import_covers_runs_every_test(
    tmp_path: Path, files: dict[str, str], reason: str
):
    repository(tmp_path, BUN)
    write_files(tmp_path, files)
    found = changed(tmp_path)["web"]
    assert isinstance(found, str)
    assert reason in found


@needs["bun"]
@pytest.mark.parametrize(
    "code",
    [
        'import { spawnSync } from "node:child_process";\nspawnSync("node", ["cli.js"]);\n',
        "const name = './lib/ship';\nawait import(name);\n",
        'import { gone } from "./gone";\n',
        'import { readFileSync } from "node:fs";\nreadFileSync("lib/ship.ts");\n',
    ],
)
def test_a_test_file_that_can_reach_the_change_another_way_is_always_chosen(
    tmp_path: Path, code: str
):
    repository(tmp_path, BUN, {"web/odd.test.ts": code})
    edit(tmp_path, "web/lib/ship.ts", "5", "6")
    assert changed(tmp_path) == {"web": {"web/ship.test.ts", "web/odd.test.ts"}}


@needs["bun"]
@needs["go"]
def test_a_change_in_one_project_reaches_another_only_through_files_that_name_it(tmp_path: Path):
    reads = 'package ship\n\nimport (\n\t"os"\n\t"testing"\n)\n\nfunc TestWeb(t *testing.T) {\n\tos.ReadFile("../../web/lib/ship.ts")\n}\n'
    repository(tmp_path, BUN, GO)
    edit(tmp_path, "web/lib/ship.ts", "5", "6")
    assert changed(tmp_path) == {"web": {"web/ship.test.ts"}, "svc": set()}
    write_files(tmp_path, {"svc/ship/web_test.go": reads})
    commit(tmp_path)
    edit(tmp_path, "web/lib/ship.ts", "6", "7")
    assert changed(tmp_path) == {"web": {"web/ship.test.ts"}, "svc": {"./ship"}}


@needs["bun"]
def test_a_change_above_the_root_runs_every_test(tmp_path: Path):
    repository(tmp_path, BUN)
    write_files(tmp_path, {"bun.lock": "{}"})
    assert changed(tmp_path / "web") == {
        ".": "bun.lock changed outside this directory; run xpt from the repository root"
    }


@needs["bun"]
def test_typescript_follows_a_package_of_the_same_workspace(tmp_path: Path):
    files = {
        "web/pkg/lib/package.json": '{"name": "@w/lib", "exports": "./src/lib.ts"}',
        "web/pkg/lib/src/lib.ts": "export const lib = 1;\n",
        "web/lib.test.ts": 'import { lib } from "@w/lib";\n',
    }
    repository(tmp_path, BUN, files)
    (tmp_path / "web/node_modules/@w").mkdir(parents=True)
    (tmp_path / "web/node_modules/@w/lib").symlink_to(tmp_path / "web/pkg/lib")
    edit(tmp_path, "web/pkg/lib/src/lib.ts", "1", "2")
    assert changed(tmp_path) == {"web": {"web/lib.test.ts"}}


@needs["go"]
def test_go_runs_a_test_that_starts_the_changed_program_without_the_cache(tmp_path: Path):
    test = 'package e2e\n\nimport (\n\t"os/exec"\n\t"testing"\n)\n\nfunc TestE2E(t *testing.T) {\n\texec.Command("go", "run", "../cmd").Run()\n}\n'
    repository(
        tmp_path,
        GO,
        {"svc/cmd/main.go": "package main\n\nfunc main() {}\n", "svc/e2e/e2e_test.go": test},
    )
    edit(tmp_path, "svc/cmd/main.go", "main() {}", "main() { panic(1) }")
    [selection] = Reach.of(tmp_path).changed()
    assert [p.test for p in selection.tests] == ["./e2e"]
    assert selection.commands[0].command == ("go", "test", "-count=1", "./e2e")


@needs["cargo"]
def test_rust_follows_renamed_and_build_dependencies(tmp_path: Path):
    manifest = '[package]\nname = "{}"\nversion = "0.1.0"\nedition = "2021"\n[{}]\n{}\n'
    files = {
        "native/Cargo.toml": '[workspace]\nresolver = "2"\nmembers = ["price", "ship", "one", "two"]\n',
        "native/one/Cargo.toml": manifest.format(
            "one", "dependencies", 'cost = { path = "../ship", package = "ship" }'
        ),
        "native/one/src/lib.rs": "",
        "native/two/Cargo.toml": manifest.format(
            "two", "build-dependencies", 'one = { path = "../one" }'
        ),
        "native/two/src/lib.rs": "",
    }
    repository(tmp_path, RUST, files)
    edit(tmp_path, "native/ship/src/lib.rs", "    5\n", "    6\n")
    assert changed(tmp_path) == {"native": {"ship", "one", "two"}}


@needs["bun"]
def test_prose_above_a_project_reaches_only_the_tests_that_name_it(tmp_path: Path):
    reads = 'import { readFileSync } from "node:fs";\nreadFileSync("../README.md");\n'
    repository(tmp_path, BUN, {"README.md": "# a\n"})
    write_files(tmp_path, {"README.md": "# b\n"})
    assert changed(tmp_path) == {"web": set()}
    write_files(tmp_path, {"web/readme.test.ts": reads})
    commit(tmp_path)
    write_files(tmp_path, {"README.md": "# c\n"})
    assert changed(tmp_path) == {"web": {"web/readme.test.ts"}}


@needs["bun"]
@pytest.mark.parametrize(("named", "everything"), [("../shared/a.css", True), ("shared", False)])
def test_configuration_reaches_a_directory_beside_the_project_only_by_going_up(
    tmp_path: Path, named: str, everything: bool
):
    config = {"web/bunfig.toml": f'x = "{named}"\n', "shared/a.css": "a {}\n"}
    repository(tmp_path, BUN, config)
    write_files(tmp_path, {"shared/a.css": "b {}\n"})
    assert isinstance(changed(tmp_path)["web"], str) is everything
