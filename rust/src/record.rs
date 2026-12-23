use std::collections::HashMap;
use std::fmt::Write as _;
use std::fs::{self, OpenOptions};
use std::io::{self, Write as _};
use std::path::{Path, PathBuf};
use std::sync::{LazyLock, Mutex, PoisonError};

use crate::private::Position;

/// The run `xpt test` created, `None` when the tests run without it.
static RUN: LazyLock<Option<PathBuf>> = LazyLock::new(|| {
    std::env::var_os("XPT_RUN_DIR")
        .filter(|path| !path.is_empty())
        .map(PathBuf::from)
});

pub struct Site<'a> {
    pub source: &'a Path,
    pub at: Position,
    /// The file that holds the expected value, and whether it exists.
    pub stored: Option<(&'a Path, bool)>,
}

#[derive(Clone, Copy)]
pub enum Outcome<'a> {
    Passed(&'a str),
    Missing(&'a str),
    Mismatch { expected: &'a str, actual: &'a str },
}

type SiteKey = (&'static str, u32, u32, Option<PathBuf>);

/// What one call site has done so far. A call that passes for one case and fails for another
/// has no value that suits both, and the run shows that only if it holds the pass.
#[derive(Default)]
struct State {
    passed: Option<(String, String)>,
    failed: bool,
}

#[derive(Default)]
struct Seen {
    sites: HashMap<SiteKey, State>,
    /// The name of each file this process copied into the run.
    copies: HashMap<PathBuf, String>,
}

static SEEN: LazyLock<Mutex<Seen>> = LazyLock::new(Mutex::default);

/// Add a failed call to the run, and say whether there is one, so that the test runs on. A
/// passing call is added only when another case of it fails.
pub fn record(site: &Site, outcome: Outcome) -> io::Result<bool> {
    let Some(run) = RUN.as_deref() else {
        return Ok(false);
    };
    let test = test_name(site.at.module);
    let mut seen = SEEN.lock().unwrap_or_else(PoisonError::into_inner);
    let Seen { sites, copies } = &mut *seen;
    let file = site.stored.map(|(path, _)| path.to_owned());
    let state = sites
        .entry((site.at.file, site.at.line, site.at.column, file))
        .or_default();
    if let Outcome::Passed(text) = outcome {
        let known = state
            .passed
            .replace((test.clone(), text.to_owned()))
            .is_some();
        if state.failed && !known {
            write(run, site, &test, outcome, copies)?;
        }
        return Ok(true);
    }
    if let (false, Some((earlier, text))) = (state.failed, &state.passed) {
        write(run, site, earlier, Outcome::Passed(text), copies)?;
    }
    state.failed = true;
    write(run, site, &test, outcome, copies)?;
    Ok(true)
}

fn write(
    run: &Path,
    site: &Site,
    test: &str,
    outcome: Outcome,
    copies: &mut HashMap<PathBuf, String>,
) -> io::Result<()> {
    let mut place = format!(
        r#"{{"kind":"position","path":{},"line":{},"column":{},"source":{}"#,
        quoted(&site.source.to_string_lossy()),
        site.at.line,
        site.at.column,
        quoted(&copy(run, site.source, copies)?),
    );
    if let Some((path, exists)) = site.stored {
        let name = if exists {
            copy(run, path, copies)?
        } else {
            String::new()
        };
        let path = quoted(&path.to_string_lossy());
        place += &format!(r#","file":{path},"file_copy":{}"#, quoted(&name));
    }
    let id = run.file_name().unwrap_or_default().to_string_lossy();
    let (status, expected, actual) = match outcome {
        Outcome::Passed(text) => ("passed", Some(text), text),
        Outcome::Missing(actual) => ("missing", None, actual),
        Outcome::Mismatch { expected, actual } => ("mismatch", Some(expected), actual),
    };
    let mut line = format!(
        r#"{{"schema_version":1,"run":{},"test":{},"site":{place}}},"detail":"","status":"{status}","actual":{}"#,
        quoted(&id),
        quoted(test),
        quoted(actual),
    );
    if let Some(expected) = expected {
        line += &format!(r#","expected":{}"#, quoted(expected));
    }
    line += "}\n";
    let path = run.join(format!("rust-{}.jsonl", std::process::id()));
    OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)?
        .write_all(line.as_bytes())
}

/// The test's path with its crate, or "" when another thread than the test's makes the call.
fn test_name(module: &str) -> String {
    let krate = module.split("::").next().unwrap_or_default();
    match std::thread::current().name() {
        Some(name) if name != "main" && !name.contains(['-', ' ']) => format!("{krate}::{name}"),
        _ => String::new(),
    }
}

fn copy(run: &Path, path: &Path, copies: &mut HashMap<PathBuf, String>) -> io::Result<String> {
    if let Some(name) = copies.get(path) {
        return Ok(name.clone());
    }
    let directory = run.join("sources");
    fs::create_dir_all(&directory)?;
    let name = format!("rust-{}-{}", std::process::id(), copies.len());
    fs::write(directory.join(&name), fs::read(path)?)?;
    copies.insert(path.to_owned(), name.clone());
    Ok(name)
}

fn quoted(text: &str) -> String {
    let mut out = String::from('"');
    for c in text.chars() {
        match c {
            '"' => out += "\\\"",
            '\\' => out += "\\\\",
            c if c < ' ' => {
                let _ = write!(out, "\\u{:04x}", u32::from(c));
            }
            c => out.push(c),
        }
    }
    out.push('"');
    out
}
