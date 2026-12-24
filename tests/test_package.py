import ast
import importlib.metadata
import sys
from pathlib import Path

import xpt

PACKAGE = Path(xpt.__file__).parent
TYPE_ONLY = {"_typeshed"}
ALLOWED = {
    "pytest_plugin.py": {"pytest", "_pytest"},
    "terminal.py": {"pytest", "_pytest"},
    "mutation/plugin/_xpt_mutate.py": {"pytest"},
    "startup/sitecustomize.py": {"sitecustomize"},
}


def third_party_imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        else:
            continue
        found |= {name.split(".")[0] for name in names}
    return found - set(sys.stdlib_module_names) - TYPE_ONLY - {"xpt"}


def test_package_has_no_runtime_dependencies():
    assert importlib.metadata.requires("xpt") is None


def test_the_package_imports_only_the_standard_library_and_pytest_in_its_plugin():
    imports = {
        path.relative_to(PACKAGE).as_posix(): third_party_imports(path)
        for path in PACKAGE.rglob("*.py")
    }
    unexpected = {
        name: found - ALLOWED.get(name, set())
        for name, found in imports.items()
        if found - ALLOWED.get(name, set())
    }
    assert unexpected == {}, (
        "xpt has no runtime dependencies, and adapters recognize library types by class name "
        "without importing them. Remove these imports or move pytest code into pytest_plugin.py."
    )


def test_the_api_module_exports_every_name_it_lists():
    from xpt import api

    assert all(hasattr(api, name) for name in api.__all__)
    assert {"load_run", "group", "accept", "Group", "Outcome", "AcceptResult"} <= set(api.__all__)
