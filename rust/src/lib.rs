//! Compare a value's text in a test, and record it when it differs, so that `xpt accept` can
//! write the actual text into the test source.
//!
//! ```
//! use xpt::expect;
//!
//! expect!([1, 2].map(|n| n * 2), r#"
//!     [
//!         2,
//!         4,
//!     ]
//! "#);
//! expect!("a b".to_uppercase(), "A B");
//! ```

mod environment;
mod record;

#[doc(hidden)]
pub mod private;

/// Fail unless the text of a value equals the expected text.
///
/// A string is compared as it is, and any other value by its `{:#?}` output. Leaving out the
/// expected text always fails, so a new expectation never passes unreviewed. Under `xpt test`
/// a failure is recorded, the test runs on, and xpt reports every failed call.
#[macro_export]
macro_rules! expect {
    ($actual:expr $(,)?) => {
        $crate::__xpt_check!($actual, $crate::private::Expected::Missing)
    };
    ($actual:expr, $expected:expr $(,)?) => {
        $crate::__xpt_check!($actual, $crate::private::Expected::Text($expected))
    };
}

/// Like [`expect!`], with the expected text kept in the file at a path beside the test file.
#[macro_export]
macro_rules! expect_file {
    ($actual:expr, $path:expr $(,)?) => {
        $crate::__xpt_check!($actual, $crate::private::Expected::File($path))
    };
}

#[doc(hidden)]
#[macro_export]
macro_rules! __xpt_check {
    ($actual:expr, $expected:expr) => {
        match &$actual {
            actual => {
                #[allow(unused_imports)]
                use $crate::private::{DebugText as _, PlainText as _};
                let text = (&$crate::private::Shown(actual)).xpt_text();
                let at = $crate::private::Position {
                    manifest: env!("CARGO_MANIFEST_DIR"),
                    file: file!(),
                    line: line!(),
                    column: column!(),
                    module: module_path!(),
                };
                if let Err(message) = $crate::private::check(text, $expected, at) {
                    panic!("{message}");
                }
            }
        }
    };
}
