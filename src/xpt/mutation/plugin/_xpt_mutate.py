"""A pytest plugin for the runs `xpt mutate` starts. It imports nothing from xpt, because the
project being tested may be xpt, with a break in it."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest

SETTINGS = "xpt_mutate_settings"


class Report:
    """Runs the tests `settings` lists, in that order, and writes what happened beside it."""

    def __init__(self, config: pytest.Config, settings: Path) -> None:
        self.config = config
        self.out = settings.with_suffix(".out.json")
        given = json.loads(settings.read_text(encoding="utf-8"))
        self.original: str = given["original"]
        self.seconds: dict[str, float] = defaultdict(float)
        self.failed: list[str] = []
        if given["tests"]:
            config.args = given["tests"]

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self.seconds[report.nodeid] += report.duration
        if report.failed:
            self.failed.append(report.nodeid)

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.failed:
            self.failed.append(report.nodeid)

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self) -> None:
        said = {
            "root": str(self.config.rootpath),
            "seconds": self.seconds,
            "failed": list(dict.fromkeys(self.failed)),
            "original": self.imported(),
            "parallel": getattr(self.config.option, "numprocesses", None) is not None,
        }
        self.out.write_text(json.dumps(said), encoding="utf-8")

    def imported(self) -> list[str]:
        """The modules that came from the original project, not from its copy."""
        found = []
        for name, module in list(sys.modules.items()):
            file: Any = getattr(module, "__file__", None)
            if name == __name__ or not isinstance(file, str):
                continue
            path = Path(file)
            if path.is_relative_to(self.original) and "site-packages" not in path.parts:
                found.append(name)
        return sorted(found)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--xpt-mutate", dest=SETTINGS, type=Path, help="Used by xpt mutate.")


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    if not hasattr(config, "workerinput"):
        config.pluginmanager.register(Report(config, config.getoption(SETTINGS)), "xpt-mutate")
