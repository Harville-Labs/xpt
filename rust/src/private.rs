use std::fmt::Debug;
use std::fs;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};

use crate::record::{Outcome, Site, record};

const INDENT: &str = "    ";
const REVIEW: &str = "Run `xpt test` to review it and accept it.";

pub struct Shown<'a, T: ?Sized>(pub &'a T);

pub trait PlainText {
    fn xpt_text(&self) -> String;
}

impl<T: AsRef<str> + ?Sized> PlainText for Shown<'_, T> {
    fn xpt_text(&self) -> String {
        self.0.as_ref().to_owned()
    }
}

/// Implemented on a reference, so a method call picks [`PlainText`] first where both apply.
pub trait DebugText {
    fn xpt_text(&self) -> String;
}

impl<T: Debug + ?Sized> DebugText for &Shown<'_, T> {
    fn xpt_text(&self) -> String {
        format!("{:#?}", self.0)
    }
}

pub enum Expected<'a> {
    Missing,
    Text(&'a str),
    File(&'a str),
}

#[derive(Clone, Copy)]
pub struct Position {
    pub manifest: &'static str,
    pub file: &'static str,
    pub line: u32,
    pub column: u32,
    pub module: &'static str,
}

impl Position {
    /// The source file, which `file!()` names from the workspace root and not the package's.
    fn path(&self) -> PathBuf {
        Path::new(self.manifest)
            .ancestors()
            .map(|directory| directory.join(self.file))
            .find(|path| path.is_file())
            .unwrap_or_else(|| PathBuf::from(self.file))
    }
}

pub fn check(actual: String, expected: Expected, at: Position) -> Result<(), String> {
    let source = at.path();
    let mut stored = None;
    let wanted = match expected {
        Expected::Missing => None,
        Expected::Text(text) => Some(unindented(text)),
        Expected::File(name) => {
            if name.ends_with(".json") {
                return Err(format!(
                    "{name} would hold text and not JSON. Name the file .txt."
                ));
            }
            let path = source.with_file_name("").join(name);
            let text = match fs::read_to_string(&path) {
                Ok(text) => Some(text),
                Err(error) if error.kind() == ErrorKind::NotFound => None,
                Err(error) => return Err(format!("xpt cannot read {}: {error}", path.display())),
            };
            stored = Some((path, text.is_some()));
            text
        }
    };
    let site = Site {
        source: &source,
        at,
        stored: stored.as_ref().map(|(p, e)| (p.as_path(), *e)),
    };
    let outcome = match wanted.as_deref() {
        None => Outcome::Missing(&actual),
        Some(expected) if expected == actual => Outcome::Passed(expected),
        Some(expected) => Outcome::Mismatch {
            expected,
            actual: &actual,
        },
    };
    let recorded =
        record(&site, outcome).map_err(|error| format!("xpt could not record a call: {error}"))?;
    if recorded || matches!(outcome, Outcome::Passed(_)) {
        return Ok(());
    }
    Err(match wanted {
        None => format!("expect! has no expected value. {REVIEW}\nactual: {actual}"),
        Some(wanted) => {
            format!("expect! mismatch. {REVIEW}\nexpected: {wanted}\n  actual: {actual}")
        }
    })
}

/// The text between the quotes of a literal that starts with a new line, one level less
/// indented than its closing quote. Any other text is as written.
fn unindented(text: &str) -> String {
    let Some((lines, closing)) = text
        .strip_prefix('\n')
        .and_then(|body| body.rsplit_once('\n'))
    else {
        return text.to_owned();
    };
    if !closing.trim().is_empty() {
        return text.to_owned();
    }
    let strip = |line: &str| match line.strip_prefix(closing) {
        Some(rest) => rest
            .strip_prefix(INDENT)
            .unwrap_or(rest.trim_start_matches(' '))
            .to_owned(),
        None => line.trim_start().to_owned(),
    };
    lines.split('\n').map(strip).collect::<Vec<_>>().join("\n")
}

#[cfg(test)]
mod tests {
    use super::unindented;

    #[test]
    fn text_on_its_own_lines_loses_the_indentation_of_the_code_around_it() {
        assert_eq!(
            unindented("\n        a {\n            b\n\n        }\n    "),
            "a {\n    b\n\n}"
        );
        assert_eq!(unindented("\n    \n    a\n"), "\na");
        assert_eq!(unindented("\n\t\t    a\n\t\t    \tb\n\t\t"), "a\n\tb");
    }

    #[test]
    fn other_text_is_as_written() {
        for text in ["", "a", "a\n  b", "\na"] {
            assert_eq!(unindented(text), text);
        }
    }
}
