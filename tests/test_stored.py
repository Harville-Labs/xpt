import json

import pytest

from xpt.cli import main
from xpt.value import from_json, to_json, to_plain_json

ROWS = """\
from xpt import expect

def test_rows():
    expect([{"i": i, "ok": True} for i in range(3)], expect.file("data/rows.json"))
"""


@pytest.fixture
def project(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    monkeypatch.chdir(pytester.path)
    return pytester


def test_accept_creates_the_file_and_the_test_then_passes(project: pytest.Pytester):
    source = project.makepyfile(test_a=ROWS).read_text()
    result = project.runpytest()
    result.stdout.fnmatch_lines(["*missing*", "*actual: *"])
    assert main(["accept", "--all"]) == 0
    stored = json.loads((project.path / "data/rows.json").read_text())
    assert stored[2] == {"i": 2, "ok": True}
    assert (project.path / "test_a.py").read_text() == source
    project.runpytest().assert_outcomes(passed=1)


def test_a_changed_value_shows_its_path_and_is_accepted_into_the_file(
    project: pytest.Pytester, capsys: pytest.CaptureFixture[str]
):
    project.makepyfile(test_a=ROWS)
    project.runpytest("--expect-create")
    test = project.path / "test_a.py"
    test.write_text(ROWS.replace("range(3)", "range(4)"))
    project.runpytest().stdout.fnmatch_lines(["  value?3?: added *"])
    capsys.readouterr()
    main(["accept", "--all"])
    assert "Changed data/rows.json (1 accepted)" in capsys.readouterr().out
    project.runpytest().assert_outcomes(passed=1)


def test_accept_refuses_when_the_file_changed_since_the_run(
    project: pytest.Pytester, capsys: pytest.CaptureFixture[str]
):
    project.makepyfile(test_a=ROWS)
    project.runpytest()
    path = project.path / "data" / "rows.json"
    path.parent.mkdir()
    path.write_text("[]\n")
    assert main(["accept", "--all"]) == 1
    assert "data/rows.json changed since the run" in capsys.readouterr().out
    assert path.read_text() == "[]\n"


def test_one_call_keeps_one_file_per_parametrized_case(project: pytest.Pytester):
    project.makepyfile(
        "import pytest\nfrom xpt import expect\n\n"
        "@pytest.mark.parametrize('n', [1, 2])\n"
        "def test_a(n):\n    expect(str(n) * 3, expect.file(f'{n}.txt'))\n"
    )
    project.runpytest("--expect-create")
    assert [(project.path / f"{n}.txt").read_text() for n in (1, 2)] == ["111", "222"]
    project.runpytest().assert_outcomes(passed=2)


def test_a_rejected_value_in_a_file_is_not_offered_again(
    project: pytest.Pytester, capsys: pytest.CaptureFixture[str]
):
    project.makepyfile(test_a=ROWS)
    project.runpytest()
    capsys.readouterr()
    main(["failures", "--json"])
    [group] = json.loads(capsys.readouterr().out)["groups"]
    assert group["site"]["file"] == "data/rows.json"
    assert main(["reject", group["id"]]) == 0
    main(["failures"])
    assert "1 rejected" in capsys.readouterr().out


def test_bytes_are_kept_as_they_are(project: pytest.Pytester):
    project.makepyfile(
        "from xpt import expect\n\ndef test_a():\n    expect(b'\\x00\\xff', expect.file('a.bin'))\n"
    )
    project.runpytest("--expect-create")
    assert (project.path / "a.bin").read_bytes() == b"\x00\xff"
    project.runpytest().assert_outcomes(passed=1)


def test_a_file_outside_the_project_is_never_written(project: pytest.Pytester):
    project.makepyfile(
        "from xpt import expect\n\ndef test_a():\n    expect('x', expect.file('../out.txt'))\n"
    )
    project.runpytest("--expect-create")
    assert not (project.path.parent / "out.txt").exists()


def test_accept_refuses_to_fill_the_source_with_a_large_value(
    project: pytest.Pytester, capsys: pytest.CaptureFixture[str]
):
    test = project.makepyfile(
        "from xpt import expect\n\ndef test_a():\n    expect([str(i) * 9 for i in range(300)])\n"
    )
    before = test.read_text()
    project.runpytest()
    capsys.readouterr()
    assert main(["accept", "--all"]) == 1
    out = capsys.readouterr().out
    assert 'expect.file("NAME.json")' in out
    assert "Next: keep large values in expect.file(), or run xpt accept --force" in out
    assert test.read_text() == before
    assert main(["accept", "--all", "--force"]) == 0
    project.runpytest().assert_outcomes(passed=1)


@pytest.mark.parametrize("value", [{}, {"a": 1}, {"tuple": [1]}, {"a": 1, "b": {"c": 2}}])
def test_a_plain_object_reads_back_as_the_dict_it_was(value: dict[str, object]):
    from xpt.serialize import serialize

    tree = serialize(value)
    assert from_json(to_plain_json(tree)) == tree == from_json(to_json(tree))
