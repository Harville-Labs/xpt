from pathlib import Path

import pytest

from xpt import record

pytest_plugins = ["pytester"]


@pytest.fixture(autouse=True)
def recorder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> record.Recorder:
    fresh = record.Recorder(tmp_path, "20260101T000000-0000", "main", enabled=True, managed=True)
    monkeypatch.setattr(record, "recorder", fresh)
    return fresh


@pytest.fixture
def child_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keeps the caller's xpt settings from the pytest runs a test starts."""
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
    monkeypatch.delenv("XPT_REPORT", raising=False)
    monkeypatch.delenv("XPT_NO_RECORD", raising=False)


@pytest.fixture
def git_environment(
    child_environment: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Keeps the caller's git settings and repositories from the runs a test starts, too."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))


@pytest.fixture
def bare_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty working directory, without the caller's pytest settings."""
    monkeypatch.chdir(tmp_path)
    for name in ("PYTEST_ADDOPTS", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "PYTEST_PLUGINS"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path
