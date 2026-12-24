import sys
from pathlib import Path

import pytest

from xpt.attempt import Raised, Returned, attempt
from xpt.mcp import INTERNAL_ERROR, Server


def test_attempt_gives_back_the_value_or_the_error():
    assert attempt(int, "7") == Returned(7)
    failed = attempt(int, "seven")
    assert isinstance(failed, Raised)
    assert isinstance(failed.error, ValueError)


def test_attempt_lets_an_interrupt_and_an_exit_through():
    with pytest.raises(SystemExit):
        attempt(sys.exit, 3)


def test_the_mcp_server_answers_a_request_that_hits_a_bug_in_xpt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    def broken(self: Server, method: str, params: dict[str, object]) -> dict[str, object]:
        raise RuntimeError("boom")

    monkeypatch.setattr(Server, "_call", broken)
    answer = Server(tmp_path).handle('{"jsonrpc": "2.0", "id": 1, "method": "ping"}')
    assert answer == {
        "jsonrpc": "2.0",
        "id": 1,
        "error": {"code": INTERNAL_ERROR, "message": "Internal error: RuntimeError('boom')."},
    }
    assert "RuntimeError: boom" in capsys.readouterr().err
