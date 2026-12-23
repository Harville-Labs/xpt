import re
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple

import pytest

from xpt.serialize import UnsupportedValue, serialize
from xpt.source import to_source
from xpt.value import from_json, to_json

SAMPLE = """\
import re
from typing import NamedTuple

from xpt import expect


class Size(NamedTuple):
    w: int
    h: int


def test_all():
    expect(b"a\\x00\\"'")
    expect(Size(1, 2))
    expect(re.compile("a+", re.I | re.M))
    expect(re.compile(b"a+"))
    expect({"kind": int, "size": Size})
    import types
    expect(types.SimpleNamespace(a=1, b=[2]))
"""


def test_new_types_are_accepted_and_then_pass(pytester: pytest.Pytester):
    test = pytester.makepyfile(SAMPLE)
    pytester.runpytest("--expect-create")
    text = Path(test).read_text()
    assert "expect(Size(1, 2), Size(w=1, h=2))" in text
    assert 're.compile("a+", flags=10))' in text
    assert 'expect({"kind": int, "size": Size}, {"kind": int, "size": Size})' in text
    assert "SimpleNamespace(a=1, b=[2]))" in text
    pytester.runpytest().assert_outcomes(passed=1)


@pytest.mark.parametrize("value", [b"", b"'", b'"', b"'\"", b"\\n\n\x00\xff", bytes(range(256))])
def test_bytes_round_trip_through_source_and_records(value: bytes):
    tree = serialize(value)
    assert eval(to_source(tree)) == value
    assert from_json(to_json(tree)) == tree


def test_an_object_with_no_equality_suggests_vars():
    class Plain:
        pass

    with pytest.raises(UnsupportedValue, match=r"expect vars\(\) of it"):
        serialize([Plain()])


def test_a_local_class_is_still_refused():
    class Local(NamedTuple):
        x: int

    with pytest.raises(UnsupportedValue):
        serialize(Local)
    assert serialize(SimpleNamespace(p=re.compile("a")))
