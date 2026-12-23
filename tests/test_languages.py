import hashlib
import json
from pathlib import Path

import pytest
from cli_support import xpt

from xpt.languages.scan import Call, calls
from xpt.languages.syntax import GO, RUST, TSX, TYPESCRIPT, Syntax

RUN = "20260101T000000-aaaa"


def found(text: str, syntax: Syntax, name: str = "xpect") -> list[tuple[str, list[str]]]:
    def args(c: Call) -> list[str]:
        return [text[a:b] for a, b in c.args]

    return [(" > ".join(c.scope), args(c)) for c in calls(text, syntax) if name in c.callee]


def fail(
    root: Path, path: str, line: int, column: int | None, actual: object, **record: object
) -> None:
    """Add what a language's library records for the call at a position to the run."""
    run = root / ".xpt/runs" / RUN
    (run / "sources").mkdir(parents=True, exist_ok=True)
    data = (root / path).read_bytes()
    source = hashlib.sha256(data).hexdigest()
    (run / "sources" / source).write_bytes(data)
    site = {"kind": "position", "path": str(root / path), "line": line, "source": source}
    if column is not None:
        site["column"] = column
    entry = {
        "schema_version": 1,
        "run": RUN,
        "test": "",
        "site": site,
        "status": "missing",
        "detail": "",
        "actual": actual,
        **record,
    }
    with (run / "js-1.jsonl").open("a", encoding="utf-8") as out:
        out.write(json.dumps(entry) + "\n")
    (root / ".xpt/latest").write_text(RUN)


def test_typescript_arguments_survive_generics_regexes_templates_and_jsx():
    text = """
describe.each([1])("a", () => {
  it("b", () => {
    expect(new Map<string, number>(), { a: "b)" });
    if (a < b) expect(a, b > c, `x${f({ a: "}" })}`);
    expect<Foo<A, B>>(/[)"]/g, /* no, */ "don't",);
  });
  test("jsx", () => { const y = <p>Don't</p>; o.expect(1) });
});
function helper(x) { expect(x) }
"""
    assert found(text, TYPESCRIPT) == [
        ("a > b", ["new Map<string, number>()", '{ a: "b)" }']),
        ("a > b", ["a", "b > c", '`x${f({ a: "}" })}`']),
        ("a > b", ['/[)"]/g', '"don\'t"']),
        ("a > jsx", ["1"]),
        ("helper", ["x"]),
    ]


@pytest.mark.parametrize(
    ("text", "syntax", "args"),
    [
        ("expect(f() as Record<string, number>[])", TYPESCRIPT, 1),
        ("expect(f() as Record<string, number> | undefined, 1)", TYPESCRIPT, 2),
        ('expect(wrap<string, (x: number) => void>("a"))', TYPESCRIPT, 1),
        ("expect(a<b, c>d)", TYPESCRIPT, 2),
        ("for (let i=0; i<n; i++) { expect(i>(2), 1) }", TYPESCRIPT, 2),
        ("expect!(BTreeMap::<String, i32>::new())", RUST, 1),
        ("expect!(x as Map<A, B>, 1)", RUST, 2),
        ("xpt.Expect[map[string]any](t, 5)", GO, 2),
        ("expect(<b>hi</b>)", TSX, 1),
        ("expect([<i>a, b</i>, <A {...x} on={() => 1} t='>' />, <></>], 2)", TSX, 2),
        ("expect(<a href={u}>https://x.io, don't</a>, 1)", TSX, 2),
        ("const f = <T,>(x: T) => x; expect(f(1), 2)", TSX, 2),
        ("expect(a < b, c > d)", TSX, 2),
    ],
)
def test_types_and_jsx_do_not_split_an_argument(text: str, syntax: Syntax, args: int):
    assert [len(a) for _, a in found(text, syntax)] == [args]


def test_go_arguments_survive_raw_strings_runes_and_comments():
    text = """
func (s *S) Foo(t int) { x := `a"(` ; xpt.Expect(t, map[string]int{"a": 1, "b": 2},
	// hi, there
	) }
func TestB[T any](t *testing.T) { t.Run("x", func(t *testing.T) { xpt.Expect(t, '"', []int{1,2}) })}
"""
    assert found(text, GO) == [
        ("Foo", ["t", 'map[string]int{"a": 1, "b": 2}']),
        ("TestB", ["t", "'\"'", "[]int{1,2}"]),
    ]


def test_rust_arguments_survive_raw_strings_lifetimes_and_nested_comments():
    text = """
mod tests {
    fn helper<'a>(x: &'a str) -> Vec<u8> { expect!(foo::<A, B>(1), r#"a ")" "#); }
    #[test] fn t() { xpt::expect!(vec!['(', '\\''], "multi
 line"); /* a /* b */ expect!(1) */ expect![x.y(1, 2)]; }
}
"""
    assert found(text, RUST) == [
        ("tests > helper", ["foo::<A, B>(1)", 'r#"a ")" "#']),
        ("tests > t", ["vec!['(', '\\'']", '"multi\n line"']),
        ("tests > t", ["x.y(1, 2)"]),
    ]


@pytest.mark.parametrize(
    ("actual", "written"),
    [
        ({"dict": {"a-b": 1}}, '{ "a-b": 1 }'),
        ({"dict": {"__proto__": 1}}, '{ ["__proto__"]: 1 }'),
        ({"js:Map": {"": {"dict": {"k": [None]}}}}, 'new Map([["k", [null]]])'),
        ({"js:Uint8Array": {"": [1, 2]}}, "new Uint8Array([1, 2])"),
        ({"js:RegExp": {"": "a/b\\d", "flags": "gi"}}, 'new RegExp("a/b\\\\d", "gi")'),
        ({"js:TypeError": {"": 'no "x"'}}, 'new TypeError("no \\"x\\"")'),
        ("\ud83d", '"\\ud83d"'),
        ("\ufeffid\u202e", '"\\ufeffid\\u202e"'),
        ({"float": "-inf"}, "Number.NEGATIVE_INFINITY"),
        ("a\n${b}`\\", "`a\n\\${b}\\`\\\\`"),
    ],
)
def test_accept_writes_typescript_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], actual: object, written: str
):
    path = tmp_path / "a.test.ts"
    path.write_text('test("a", () => {\n  expect(f());\n});\n')
    fail(tmp_path, "a.test.ts", 2, 3, actual)
    assert xpt(capsys, "accept", "--all", "--root", str(tmp_path)).code == 0
    assert path.read_text() == f'test("a", () => {{\n  expect(f(), {written});\n}});\n'


def test_a_column_after_an_emoji_is_counted_the_way_javascript_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    path = tmp_path / "a.ts"
    path.write_text('g("😀"); expect(1); expect(2);\n', encoding="utf-8")
    fail(tmp_path, "a.ts", 1, 22, 2)
    assert xpt(capsys, "accept", "--all", "--root", str(tmp_path)).code == 0
    assert path.read_text(encoding="utf-8") == 'g("😀"); expect(1); expect(2, 2);\n'


def test_accept_keeps_windows_line_ends(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    path = tmp_path / "a.ts"
    path.write_bytes(b'// a\r\n  expect(f(), "x");\r\n')
    fail(tmp_path, "a.ts", 2, 3, "a\nb", status="mismatch", expected="x")
    assert xpt(capsys, "accept", "--all", "--root", str(tmp_path)).code == 0
    assert path.read_bytes() == b"// a\r\n  expect(f(), `a\r\nb`);\r\n"


def test_accept_refuses_a_call_that_changed_or_moved_since_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    path = tmp_path / "a.ts"
    path.write_text("expect(f());\n")
    fail(tmp_path, "a.ts", 1, 1, 1)
    path.write_text("expect(g());\nexpect(f());\n")
    ran = xpt(capsys, "accept", "--all", "--root", str(tmp_path))
    assert (ran.code, path.read_text()) == (1, "expect(g());\nexpect(f());\n")
    assert "a.ts:1 changed since the run. Run the tests again." in ran.out


def test_a_go_line_with_two_calls_is_refused_because_go_reports_no_column(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    (tmp_path / "a_test.go").write_text("func T() { xpt.Expect(t, 1); xpt.Expect(t, 2) }\n")
    fail(tmp_path, "a_test.go", 1, None, 1)
    ran = xpt(capsys, "failures", "--root", str(tmp_path))
    assert "a_test.go:1 has 2 calls xpt could have recorded there." in ran.out


def test_a_go_type_needs_its_package_imported(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    path = tmp_path / "a_test.go"
    path.write_text(
        'package a\n\nimport m "x.io/money"\n'
        'import "github.com/Harville-Labs/xpt/go"\n\nfunc T() {\n\txpt.Expect(t, f())\n}\n'
    )
    fail(tmp_path, "a_test.go", 7, None, {"go:<x.io/money money>.Cents": {"": 3}})
    assert xpt(capsys, "accept", "--all", "--root", str(tmp_path)).code == 0
    assert "xpt.Expect(t, f(), xpt.As[m.Cents](3))" in path.read_text()


def test_accept_names_the_package_a_go_file_does_not_import(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    path = tmp_path / "a_test.go"
    path.write_text("package a\n\nfunc T() {\n\txpt.Expect(t, f())\n}\n")
    fail(tmp_path, "a_test.go", 4, None, {"go:<x.io/other other>.T": {"": 3}})
    ran = xpt(capsys, "accept", "--all", "--root", str(tmp_path))
    assert 'it needs the package "x.io/other". Import it and accept again.' in ran.out


@pytest.mark.parametrize(
    "tag",
    [
        "go:os.Exit(1);x",
        "js:constructor.constructor",
        "js:Uint8Array;x",
        "go:[]int{}, x",
    ],
)
def test_a_record_cannot_put_code_in_a_test_through_a_type_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], tag: str
):
    name = "a_test.go" if tag.startswith("go") else "a.ts"
    before = "xpt.Expect(t, f())\n" if tag.startswith("go") else "expect(f())\n"
    (tmp_path / name).write_text(before)
    fail(tmp_path, name, 1, None if tag.startswith("go") else 1, {tag: {"": [1]}})
    assert xpt(capsys, "accept", "--all", "--root", str(tmp_path)).code == 1
    assert (tmp_path / name).read_text() == before


def test_a_go_type_name_is_never_written_as_a_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    path = tmp_path / "a_test.go"
    path.write_text(
        'package a\n\nimport "os"\nimport "github.com/Harville-Labs/xpt/go"\n\n'
        "func T() {\n\txpt.Expect(t, f())\n}\n"
    )
    fail(tmp_path, "a_test.go", 7, None, {"go:<os os>.RemoveAll": {"": "/tmp/x"}})
    xpt(capsys, "accept", "--all", "--root", str(tmp_path))
    assert "RemoveAll(" not in path.read_text()


def test_a_long_value_needs_a_file_or_force(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    (tmp_path / "a.ts").write_text("expect(f());\n")
    fail(tmp_path, "a.ts", 1, 1, [f"row {i}" for i in range(300)])
    ran = xpt(capsys, "accept", "--all", "--root", str(tmp_path))
    assert ran.code == 1
    assert 'Use expect.file("NAME.json")' in ran.out
