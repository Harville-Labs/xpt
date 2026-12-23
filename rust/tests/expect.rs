use xpt::expect;

#[derive(Debug)]
#[allow(dead_code)]
struct Tree {
    op: &'static str,
    left: Vec<i32>,
}

#[test]
fn a_string_is_compared_as_it_is_and_other_values_by_their_debug_text() {
    expect!("a\"b", "a\"b");
    expect!(String::from("x"), "x");
    expect!(Some(3).is_some(), "true");
    let tree = Tree {
        op: "add",
        left: vec![1],
    };
    expect!(
        tree,
        r#"
        Tree {
            op: "add",
            left: [
                1,
            ],
        }
    "#
    );
    assert_eq!(tree.op, "add");
}

#[test]
#[should_panic(expected = "expect! has no expected value")]
fn a_missing_value_fails() {
    expect!(1);
}

#[test]
#[should_panic(expected = "expected: 2\n  actual: 1")]
fn a_mismatch_shows_both_texts() {
    expect!(1, "2");
}
