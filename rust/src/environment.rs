use std::path::PathBuf;
use std::sync::LazyLock;

/// The run `xpt test` created, `None` when the tests run without it.
pub static RUN: LazyLock<Option<PathBuf>> = LazyLock::new(|| {
    std::env::var_os("XPT_RUN_DIR")
        .filter(|path| !path.is_empty())
        .map(PathBuf::from)
});
