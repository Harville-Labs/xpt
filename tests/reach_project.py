"""A repository with a project in each language, for the commands that work across them."""

import os
import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path

import pytest
from project_support import git, write_files

from xpt.reach.model import Selection
from xpt.reach.select import Reach

needs = {
    "go": pytest.mark.skipif(shutil.which("go") is None, reason="needs Go"),
    "cargo": pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust"),
    "bun": pytest.mark.skipif(shutil.which("bun") is None, reason="needs Bun"),
}

GO = {
    "svc/go.mod": "module example.com/svc\n\ngo 1.24\n",
    "svc/price/price.go": "package price\n\nfunc Total(n int) int {\n\tif n > 10 {\n\t\treturn n - 1\n\t}\n\treturn n\n}\n",
    "svc/price/price_test.go": 'package price\n\nimport "testing"\n\nfunc TestTotal(t *testing.T) {\n\tif Total(2) != 2 {\n\t\tt.Fatal()\n\t}\n}\n',
    "svc/cart/cart.go": 'package cart\n\nimport "example.com/svc/price"\n\nfunc Sum(a, b int) int { return price.Total(a + b) }\n',
    "svc/cart/cart_test.go": 'package cart\n\nimport "testing"\n\nfunc TestSum(t *testing.T) {\n\tif Sum(1, 2) != 3 {\n\t\tt.Fatal()\n\t}\n}\n',
    "svc/ship/ship.go": "package ship\n\nfunc Cost() int { return 5 }\n",
    "svc/ship/ship_test.go": 'package ship\n\nimport "testing"\n\nfunc TestCost(t *testing.T) {\n\tif Cost() != 5 {\n\t\tt.Fatal()\n\t}\n}\n',
}
BUN = {
    "web/package.json": '{"name": "web", "scripts": {"test": "bun test"}}\n',
    "web/tsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["./lib/*"]}}} // aliases\n',
    "web/lib/rate.ts": "export const rate = () => 0.1;\n",
    "web/lib/cart.ts": 'import { rate } from "@/rate";\n\nexport function total(n: number): number {\n  // over the limit\n  if (n > 10) {\n    return n * (1 - rate());\n  }\n  return n;\n}\n',
    "web/lib/ship.ts": "export const ship = () => 5;\n",
    "web/cart.test.ts": 'import { expect, test } from "bun:test";\nimport { total } from "./lib/cart.js";\n\ntest("total", () => {\n  expect(total(2)).toBe(2);\n});\n',
    "web/ship.test.ts": 'import { expect, test } from "bun:test";\nimport { ship } from "./lib/ship";\n\ntest("ship", () => {\n  expect(ship()).toBe(5);\n});\n',
}
RUST = {
    "native/Cargo.toml": '[workspace]\nresolver = "2"\nmembers = ["price", "ship"]\n',
    "native/price/Cargo.toml": '[package]\nname = "price"\nversion = "0.1.0"\nedition = "2021"\n',
    "native/price/src/lib.rs": "pub fn total(n: u32) -> u32 {\n    if n > 10 {\n        return n - 1;\n    }\n    n\n}\n",
    "native/price/tests/total.rs": "#[test]\nfn total() {\n    assert_eq!(price::total(2), 2);\n}\n",
    "native/price/tests/other.rs": "#[test]\nfn other() {\n    assert_eq!(price::total(3), 3);\n}\n",
    "native/ship/Cargo.toml": '[package]\nname = "ship"\nversion = "0.1.0"\nedition = "2021"\n',
    "native/ship/src/lib.rs": "pub fn cost() -> u32 {\n    5\n}\n\n#[cfg(test)]\nmod tests {\n    #[test]\n    fn cost() {\n        assert_eq!(super::cost(), 5);\n    }\n}\n",
}
PYTHON = {
    "api/pyproject.toml": '[tool.pytest.ini_options]\npythonpath = ["."]\n',
    "api/price.py": "def total(n):\n    if n > 10:\n        return n - 1\n    return n\n\n\ndef cost():\n    return 5\n",
    "api/test_price.py": "from price import cost, total\n\n\ndef test_total():\n    assert total(2) == 2\n\n\ndef test_cost():\n    assert cost() == 5\n",
}


def repository(root: Path, *parts: Mapping[str, str]) -> Path:
    """The files of `parts` committed on main."""
    write_files(root, {".gitignore": "node_modules\ntarget\n__pycache__\n.xpt\nCargo.lock\n"})
    for files in parts:
        write_files(root, files)
    git(root, "init", "-q", "-b", "main")
    commit(root)
    return root


def commit(root: Path) -> None:
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "step")


def edit(root: Path, name: str, old: str, new: str) -> None:
    path = root / name
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))


def chosen(found: Iterable[Selection]) -> dict[str, set[str] | str]:
    """The tests of each project by its directory, or why all of them run."""
    return {
        s.suite.directory: s.everything if s.everything is not None else {p.test for p in s.tests}
        for s in found
    }


def changed(root: Path) -> dict[str, set[str] | str]:
    return chosen(Reach.of(root).changed())
