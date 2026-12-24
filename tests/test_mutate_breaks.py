"""Which breaks `xpt mutate` makes in source text, for each language."""

import pytest

from xpt.languages.table import for_path
from xpt.mutation import python, scanned


def breaks(path: str, text: str, lines: set[int] | None = None) -> list[tuple[str, str]]:
    source = text.encode()
    language = for_path(path)
    found = (
        python.mutants(path, source, lines)
        if language is None
        else scanned.mutants(path, source, language, lines)
    )
    return [(m.before, m.after) for m in found]


def after(path: str, text: str) -> list[str]:
    return [new for _, new in breaks(path, text)]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("if a < b: x()", ["if a <= b: x()", "if a < b: pass"]),
        ("y = a == b", ["y = a != b"]),
        ("y = a is not None", ["y = a is None"]),
        ("y = k not in d", ["y = k in d"]),
        ("y = a and b", ["y = a or b"]),
        ("y = a or (b  # or\n    )", ["y = a and (b  # or"]),
        ("y = 0 < a and b == c", ["y = 0 <= a and b == c", "y = 0 < a or b == c"]),
        ("if not a: y = 2", ["if a: y = 2", "if not a: y = 3"]),
        ("if ready(): y = a", ["if not ready(): y = a"]),
        ("if (n := f()): y = a", ["if (not (n := f())): y = a"]),
        ("y = [i for i in a if i.ok]", ["y = [i for i in a if not i.ok]"]),
        ("return a", ["return None"]),
        ("return a > b", ["return a >= b"]),
        ("return True", ["return False"]),
        ("return 'a'", ['return ""']),
        ("return", []),
        ("return None", []),
        ("raise ValueError('a')", ["pass"]),
        ("raise NotImplementedError", []),
        ("save(a)", ["pass"]),
        ("await save(a)", ["pass"]),
        ("yield a", ["yield None"]),
        ("y = a[1:]", ["y = a[2:]"]),
        ("y = a + 1", ["y = a - 1"]),
        ("y += a", ["y -= a"]),
        ("y = a + 'b'", []),
        ("y = f'{a + 1}'", []),
    ],
)
def test_python_breaks(line: str, expected: list[str]):
    text = "async def f():\n" + "".join(f"    {part}\n" for part in line.split("\n"))
    assert after("a.py", text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "if TYPE_CHECKING:\n    x = f(1)\n",
        "if __name__ == '__main__':\n    main()\n",
        "if sys.version_info >= (3, 12):\n    x = 1\n",
        "TIMEOUT = 30\n",
        "def f(a: Literal[1] | None) -> Literal[2]:\n    '''Give 1.'''\n",
        "class A:\n    def __repr__(self):\n        return self.a + 1\n",
        "@dataclass(frozen=True)\nclass A:\n    a: int\n",
        "class A(Protocol):\n    def f(self):\n        return self.a\n",
        "@overload\ndef f(a=1): ...\n",
        "def f():\n    logger.info('a', 1)\n    self.log.debug(a == b)\n    warnings.warn('a')\n",
        "def f():\n    file.close()\n    time.sleep(1)\n    print('a', file=sys.stderr)\n",
        "def f():\n    assert a == b\n",
        "def f():\n    return a  # pragma: no mutate\n",
        "def f(:\n",
    ],
)
def test_python_code_whose_break_says_nothing_is_left_alone(text: str):
    assert breaks("a.py", text) == []


def test_only_the_wanted_lines_are_broken():
    text = "def f(a, b):\n    if a < 1:\n        return b\n    return a\n"
    assert breaks("a.py", text, {2, 4}) == [
        ("if a < 1:", "if a <= 1:"),
        ("return a", "return None"),
    ]


def test_a_break_after_text_that_is_not_ascii_lands_on_its_operator():
    assert after("a.py", "def f():\n    y = 'é' in a and b < c\n") == [
        "y = 'é' in a or b < c",
        "y = 'é' in a and b <= c",
    ]


TYPESCRIPT = """
export function total(items: Map<string, number>, on: true | null) {
  // a < b
  if (items.size < 1) {
    throw new Error("a && b");
  }
  console.log(items.size === 1);
  items.set("x", 1);
  const f = (x: number) => !x;
  if (on === null || !f(1)) return items.size;
  return a >= b;
}
"""
GO = """
func Total(rows []int, ch chan int) (int, error) {
	if len(rows) == 0 {
		return 0, errors.New("empty")
	}
	ch <- 1
	log.Printf("a")
	store.Save(rows)
	return n + 1, nil
}
"""
RUST = """
fn total<'a, T: Add + Copy>(rows: &'a [T], on: &&bool) -> Result<i32, String> {
    if rows.len() > 3 && ready(|| true) {
        return Err("too many".into());
    }
    out.push(1);
    Ok(n - 1)
}

#[cfg(test)]
mod tests {
    #[test]
    fn a() { assert!(1 < 2); }
}
"""


@pytest.mark.parametrize(
    ("path", "text", "expected"),
    [
        (
            "a.ts",
            TYPESCRIPT,
            [
                "if (items.size <= 1) {",
                "(removed)",
                "(removed)",
                "const f = (x: number) => x;",
                "if (on === null && !f(1)) return items.size;",
                "return a > b;",
            ],
        ),
        (
            "a.go",
            GO,
            ["if len(rows) != 0 {", "(removed)", "(removed)", "return n - 1, nil"],
        ),
        (
            "a.rs",
            RUST,
            [
                "if rows.len() >= 3 && ready(|| true) {",
                "if rows.len() > 3 || ready(|| true) {",
                "(removed)",
                "(removed)",
                "Ok(n + 1)",
            ],
        ),
    ],
)
def test_breaks_in_other_languages(path: str, text: str, expected: list[str]):
    assert after(path, text) == expected
