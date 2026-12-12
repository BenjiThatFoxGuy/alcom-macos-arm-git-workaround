/*
 * Copyright (c) 2023 anatawa12 and other contributors
 * SPDX-License-Identifier: MPL-2.0
 *
 * This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org.
 */

//! OS-specific functionality.

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[allow(dead_code)]
pub(crate) enum BringUnityToFrontResult {
    BroughtToFront,
    FailedToBringToFront,
    WindowNotFound,
    Unsupported,
}

/// How to start a process, in addition to the command line.
#[derive(Debug, Default)]
pub(crate) struct StartOptions {
    /// Append to `LD_LIBRARY_PATH` of the process
    #[cfg(target_os = "linux")]
    pub library_dir: Option<std::path::PathBuf>,
    /// Override the Unity process PATH when a native Apple Silicon Git is available.
    #[cfg(target_os = "macos")]
    pub path: Option<std::ffi::OsString>,
}

#[cfg(target_os = "macos")]
pub(crate) fn homebrew_git_path() -> Option<std::ffi::OsString> {
    // CLT 27's libxcrun lacks an x86_64 slice. Prefer Apple Silicon Homebrew's
    // native Git for Unity and its child processes when ALCOM itself is native ARM.
    if !cfg!(target_arch = "aarch64") {
        return None;
    }

    let homebrew_bin = std::path::Path::new("/opt/homebrew/bin");
    if !homebrew_bin.join("git").is_file() {
        return None;
    }

    let current_path = std::env::var_os("PATH").unwrap_or_else(|| {
        std::env::join_paths(["/usr/bin", "/bin", "/usr/sbin", "/sbin"])
            .expect("fixed macOS system PATH entries are valid")
    });
    prepend_path_entry(Some(&current_path), homebrew_bin)
}

#[cfg(any(target_os = "macos", test))]
fn prepend_path_entry(
    current: Option<&std::ffi::OsStr>,
    entry: &std::path::Path,
) -> Option<std::ffi::OsString> {
    let mut entries = current
        .map(std::env::split_paths)
        .into_iter()
        .flatten()
        .collect::<Vec<_>>();
    if entries.first().is_some_and(|first| first == entry) {
        return current.map(std::ffi::OsStr::to_os_string);
    }
    entries.retain(|existing| existing != entry);
    entries.insert(0, entry.to_path_buf());
    std::env::join_paths(entries).ok()
}

#[cfg(test)]
mod tests {
    use super::prepend_path_entry;
    use std::{env, ffi::OsStr, path::PathBuf};

    #[test]
    fn prepends_homebrew_bin_without_duplicate_entries() {
        let original = env::join_paths(["/usr/bin", "/bin", "/opt/homebrew/bin"]).unwrap();

        let updated = prepend_path_entry(
            Some(&original),
            PathBuf::from("/opt/homebrew/bin").as_path(),
        )
        .unwrap();

        assert_eq!(
            env::split_paths(&updated).collect::<Vec<_>>(),
            [PathBuf::from("/opt/homebrew/bin"), PathBuf::from("/usr/bin"), PathBuf::from("/bin")]
        );
    }

    #[test]
    fn creates_path_when_parent_has_no_path() {
        let updated = prepend_path_entry(None, PathBuf::from("/opt/homebrew/bin").as_path())
            .unwrap();

        assert_eq!(updated, OsStr::new("/opt/homebrew/bin"));
    }
}

cfg_select! {
    windows => {
        #[path = "os_windows.rs"]
        mod platform;
    }
    unix => {
        #[path = "os_posix.rs"]
        mod platform;
    }
}

pub(crate) use platform::*;
