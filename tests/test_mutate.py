"""`xpt mutate` breaks changed Python lines in a copy and lists the breaks no test noticed."""

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path

import pytest
from cli_support import Ran, xpt
from project_support import git, write_files

from xpt import api
from xpt.mutation import process

BASE = "def total(quantity, price):\n    return quantity * price\n"
PRICE = """\
def total(quantity, price):
    if quantity < 0:
        raise ValueError("no")
    if quantity >= 10:
        return quantity * price - 1
    return quantity * price


def save(rows, row):
    rows.append(row)


def unused():
    return total(1, 2)
"""
WEAK = """\
import pytest
from shop.price import save, total


def test_total():
    assert total(1, 5) == 5
    assert total(20, 5) == 99
    with pytest.raises(ValueError):
        total(-1, 5)


def test_save():
    save([], 3)
"""
STRONG = """\
import pytest
from shop.price import save, total, unused


@pytest.mark.parametrize(("quantity", "expected"), [(0, 0), (1, 5), (10, 49), (20, 99)])
def test_total(quantity, expected):
    assert total(quantity, 5) == expected


def test_total_refuses_less_than_nothing():
    with pytest.raises(ValueError):
        total(-1, 5)


def test_save():
    rows = []
    save(rows, 3)
    assert rows == [3]


def test_unused():
    assert unused() == 2
"""


@pytest.fixture
def shop(git_environment: None, bare_directory: Path) -> Path:
    root = bare_directory / "shop"
    write_files(
        root,
        {
            "pyproject.toml": '[tool.pytest.ini_options]\npythonpath = ["src"]\n',
            ".gitignore": ".xpt/\n__pycache__/\n",
            "src/shop/__init__.py": "",
            "src/shop/price.py": BASE,
            "tests/test_price.py": WEAK,
        },
    )
    git(root, "init", "-q", "-b", "main")
    git(root, "add", ".")
    git(root, "commit", "-qm", "base")
    write_files(root, {"src/shop/price.py": PRICE})
    return root


def snapshot(root: Path) -> Mapping[str, tuple[bytes, int]]:
    return {
        p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


def mutate(capsys: pytest.CaptureFixture[str], root: Path, *argv: str) -> Ran:
    return xpt(capsys, "mutate", "--root", str(root), *argv)


def test_breaks_that_weak_tests_miss_are_listed_and_strong_tests_catch_them(
    shop: Path, capsys: pytest.CaptureFixture[str]
):
    before = snapshot(shop)
    ran = mutate(capsys, shop)
    assert snapshot(shop) == before
    assert ran.code == 1
    *lines, summary = ran.out.splitlines()
    assert lines == [
        "src/shop/price.py:2 total: no test noticed this break",
        "  - if quantity < 0:",
        "  + if quantity <= 0:",
        "  ran: tests/test_price.py::test_total",
        "  next: strengthen a test. Add a case where `quantity` equals `0`, with expect(...).",
        "src/shop/price.py:4 total: no test noticed this break",
        "  - if quantity >= 10:",
        "  + if quantity > 10:",
        "  ran: tests/test_price.py::test_total",
        "  next: strengthen a test. Add a case where `quantity` equals `10`, with expect(...).",
        "src/shop/price.py:10 save: no test noticed this break",
        "  - rows.append(row)",
        "  + pass",
        "  ran: tests/test_price.py::test_save",
        "  next: strengthen a test. Check what `rows.append(...)` changes, with expect(...).",
        "src/shop/price.py: no test runs line 14. Write one first.",
    ]
    assert summary.startswith("Tests caught 4 of 7 breaks and missed 3, in ")

    write_files(shop, {"tests/test_price.py": STRONG})
    ran = mutate(capsys, shop, "--json")
    assert ran.code == 0, ran.out
    counts = ("made", "caught", "stopped", "survived", "invalid", "left_out")
    assert [ran.json[c] for c in counts] == [10, 10, 0, 0, 0, 0]
    assert (ran.json["survivors"], ran.json["unreached"], ran.json["since"]) == ([], [], "main")


def test_paths_lines_and_all_choose_what_is_broken(shop: Path, capsys: pytest.CaptureFixture[str]):
    git(shop, "commit", "-qam", "change")
    assert mutate(capsys, shop).out == "No code to break in the chosen lines (since main).\n"
    ran = mutate(capsys, shop, "src/shop/price.py:9-10", "--json")
    assert [(s["line"], s["kind"], s["function"]) for s in ran.json["survivors"]] == [
        (10, "call", "save")
    ]
    assert mutate(capsys, shop, "--all", "src", "--json").json["made"] == 12
    assert mutate(capsys, shop, "--all", "tests", "--json").json["made"] == 0


def test_a_command_narrows_the_tests(shop: Path, capsys: pytest.CaptureFixture[str]):
    ran = mutate(capsys, shop, "--json", "--", "pytest", "tests", "-k", "save")
    assert [s["line"] for s in ran.json["survivors"]] == [10]
    assert {u["line"] for u in ran.json["unreached"]} == {2, 3, 4, 5, 14}


def test_a_loop_without_end_is_stopped_and_counts_as_caught(
    shop: Path, capsys: pytest.CaptureFixture[str]
):
    write_files(
        shop,
        {
            "src/shop/price.py": "def count(n):\n    i = 0\n    while i < n:\n        i += 1\n"
            "    return i\n",
            "tests/test_price.py": "from shop.price import count\n\n\ndef test_count():\n"
            "    assert (count(0), count(2)) == (0, 2)\n",
        },
    )
    ran = mutate(capsys, shop, "src/shop/price.py:4", "--json")
    assert (ran.code, ran.json["stopped"], ran.json["survived"]) == (0, 1, 0)


def test_a_spent_budget_says_how_many_breaks_it_left_out(
    shop: Path, capsys: pytest.CaptureFixture[str]
):
    ran = mutate(capsys, shop, "--budget", "0.001")
    assert "Time is up: 6 breaks not tried in 0.001s." in ran.out
    assert mutate(capsys, shop, "--budget", "0").code == 2


def test_failing_and_flaky_tests_stop_it(shop: Path, capsys: pytest.CaptureFixture[str]):
    write_files(shop, {"tests/test_price.py": f"{WEAK}\n\ndef test_bad():\n    assert 0\n"})
    ran = mutate(capsys, shop)
    assert (ran.code, ran.out) == (2, "")
    assert "the pytest tests fail without any break (tests/test_price.py::test_bad)" in ran.err
    flaky = (
        "from pathlib import Path\nfrom shop.price import total\n\n\ndef test_once():\n"
        "    seen = Path(__file__).with_name('seen')\n    again = seen.exists()\n"
        "    seen.touch()\n    assert total(1, 5) == 5 and not again\n"
    )
    write_files(shop, {"tests/test_price.py": flaky})
    ran = mutate(capsys, shop)
    assert ran.code == 2
    assert "They are flaky or depend on other tests" in ran.err
    assert not (shop / "tests/seen").exists()


def test_the_project_map_is_used_when_it_is_current(shop: Path, capsys: pytest.CaptureFixture[str]):
    git(shop, "commit", "-qam", "change")
    command = [sys.executable, "-m", "pytest", "-q", "--xpt-map"]
    subprocess.run(command, cwd=shop, check=True, capture_output=True)
    stored = json.loads((shop / ".xpt/map.json").read_text())
    ran_lines = stored["tests"].pop("tests/test_price.py::test_save")
    stored["tests"]["tests/test_price.py::test_total"] = ran_lines
    (shop / ".xpt/map.json").write_text(json.dumps(stored))
    ran = mutate(capsys, shop, "src/shop/price.py:10", "--json")
    assert [s["tests"] for s in ran.json["survivors"]] == [["tests/test_price.py::test_total"]]


def test_an_editable_install_imports_the_copy(shop: Path, monkeypatch: pytest.MonkeyPatch):
    write_files(shop, {"pyproject.toml": "[tool.pytest.ini_options]\n"})
    monkeypatch.setenv("PYTHONPATH", str(shop / "src"))
    found = api.mutate(shop, ["src/shop/price.py:10"])
    assert [s.mutant.after for s in found.survivors] == ["pass"]


def test_outside_a_repository_or_with_a_missing_path_it_says_what_to_do(
    shop: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
):
    ran = mutate(capsys, shop, "src/none.py")
    assert (ran.code, ran.err.startswith("xpt: error: src/none.py is not a file")) == (2, True)
    ran = mutate(capsys, tmp_path)
    assert (ran.code, "not a git repository" in ran.err) == (2, True)


@pytest.fixture
def heard_interrupts():
    """A shell starts background jobs with SIGINT ignored, and so would every child."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, before)


@pytest.mark.usefixtures("heard_interrupts")
@pytest.mark.skipif(os.name != "posix", reason="needs POSIX signals")
@pytest.mark.parametrize("sent", [signal.SIGINT, signal.SIGTERM, signal.SIGKILL])
def test_stopping_it_leaves_the_project_as_it_was(shop: Path, tmp_path: Path, sent: signal.Signals):
    temporary = tmp_path / "tmp"
    temporary.mkdir()
    pids = tmp_path / "pids"
    slow = (
        "import os\nimport time\nfrom pathlib import Path\nfrom shop.price import total\n\n\n"
        "def test_total():\n    good = total(0, 5) == 0 and total(10, 5) == 49\n"
        f"    if not good:\n        Path({str(pids)!r}).write_text(str(os.getpid()))\n"
        "        time.sleep(5)\n    assert good\n"
    )
    write_files(shop, {"tests/test_price.py": slow})
    before = snapshot(shop)
    child = subprocess.Popen(
        [sys.executable, "-m", "xpt", "mutate", "--json"],
        cwd=shop,
        env={**os.environ, "TMPDIR": str(temporary)},
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    deadline = time.monotonic() + 60
    while not (pids.exists() and pids.read_text()) and time.monotonic() < deadline:
        time.sleep(0.05)
    child.send_signal(sent)
    out, _ = child.communicate(timeout=30)
    assert snapshot(shop) == before
    if sent is signal.SIGKILL:
        os.kill(int(pids.read_text()), signal.SIGKILL)
        return
    assert child.returncode == 130
    assert '"interrupted": true' in out
    assert list(temporary.iterdir()) == []
    with pytest.raises(ProcessLookupError):
        os.kill(int(pids.read_text()), 0)


@pytest.mark.skipif(os.name != "posix", reason="needs ps")
def test_a_break_that_takes_too_much_memory_is_stopped(tmp_path: Path):
    grows = "import time\nheld = bytearray(100_000_000)\ntime.sleep(20)\n"
    done = process.run([sys.executable, "-c", grows], tmp_path, os.environ, memory=50_000_000)
    assert (done.stopped, done.seconds < 10) == ("memory", True)
