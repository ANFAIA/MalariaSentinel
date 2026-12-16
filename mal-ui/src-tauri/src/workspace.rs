// SPDX-License-Identifier: MIT
//! The workspace: the checkout of the repository whose Python environment provides `malariasim` (plan
//! mal-ui-datos, phase 1). The app does not package Python; it runs `<workspace>/.venv/bin/malariasim`.
//!
//! Resolution of the executable, in this order (`resolve`):
//! 1. the variable `MAL_UI_MALARIASIM` (a command line, split on spaces);
//! 2. the saved workspace, when it is valid (`<workspace>/.venv/bin/malariasim` exists);
//! 3. `malariasim` on the `PATH` (a Finder launch has only `/usr/bin:/bin`, so this rarely applies to the app).
//!
//! The saved workspace is a setting in the application's configuration folder (`workspace.json`). A candidate is only
//! suggested (`detect`): a folder above the current directory, above the executable or above the build checkout that
//! passes the same validation. Nothing is chosen without the user (or a valid saved setting).

use serde_json::{json, Value};
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

/// The file of the setting, inside the application's configuration folder.
pub const SETTINGS_FILE: &str = "workspace.json";

/// The relative path of the executable inside a workspace (the environment `uv sync` creates).
pub const VENV_MALARIASIM: &str = ".venv/bin/malariasim";

/// The executable of a workspace, whether or not it exists.
pub fn malariasim_in(workspace: &Path) -> PathBuf {
    workspace.join(VENV_MALARIASIM)
}

/// Checks a folder as a workspace. `Ok` with the executable; `Err` with the words of the message the screen shows,
/// saying what is missing.
pub fn validate(workspace: &Path) -> Result<PathBuf, String> {
    if !workspace.is_dir() {
        return Err(format!("{} is not a folder", workspace.display()));
    }
    let bin = malariasim_in(workspace);
    if !bin.is_file() {
        return Err(format!(
            "no malariasim in {}: expected {} (run `uv sync --all-packages` in that folder)",
            workspace.display(),
            bin.display()
        ));
    }
    Ok(bin)
}

/// The first valid workspace at or above one of the starting folders, or None.
pub fn detect(starts: &[PathBuf]) -> Option<PathBuf> {
    starts
        .iter()
        .flat_map(|s| s.ancestors())
        .find(|dir| validate(dir).is_ok() && malariasim_in(dir).with_file_name("python").exists())
        .map(Path::to_path_buf)
}

/// The folders a candidate is searched from: the current directory, the executable's folder and the checkout this
/// binary was built from (`CARGO_MANIFEST_DIR/../..`, which exists on the machine that built it).
pub fn candidate_starts() -> Vec<PathBuf> {
    let mut starts = Vec::new();
    if let Ok(cwd) = std::env::current_dir() {
        starts.push(cwd);
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            starts.push(dir.to_path_buf());
        }
    }
    starts.push(Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join(".."));
    starts
}

/// Where `malariasim` came from, for the screen.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Source {
    Env,
    Workspace,
    Path,
}

impl Source {
    pub fn word(self) -> &'static str {
        match self {
            Source::Env => "environment",
            Source::Workspace => "workspace",
            Source::Path => "path",
        }
    }
}

/// The command that runs `malariasim` (the first element is the program) and where it came from.
#[derive(Clone, Debug, PartialEq)]
pub struct Resolved {
    pub command: Vec<String>,
    pub source: Source,
}

/// The resolution rule, without touching the process environment (testable). `path_dirs` is the `PATH` split.
pub fn resolve(env: Option<&str>, workspace: Option<&Path>, path_dirs: &[PathBuf]) -> Result<Resolved, String> {
    if let Some(cmd) = env.map(str::trim).filter(|c| !c.is_empty()) {
        return Ok(Resolved {
            command: cmd.split_whitespace().map(str::to_string).collect(),
            source: Source::Env,
        });
    }
    if let Some(ws) = workspace {
        if let Ok(bin) = validate(ws) {
            return Ok(Resolved {
                command: vec![bin.to_string_lossy().into_owned()],
                source: Source::Workspace,
            });
        }
    }
    if let Some(bin) = path_dirs.iter().map(|d| d.join("malariasim")).find(|p| p.is_file()) {
        return Ok(Resolved {
            command: vec![bin.to_string_lossy().into_owned()],
            source: Source::Path,
        });
    }
    Err(match workspace {
        Some(ws) => format!(
            "malariasim was not found: the saved workspace {} has no malariasim, and it is not on the PATH. Choose the workspace again",
            ws.display()
        ),
        None => "malariasim was not found: a workspace is needed (choose the folder of the repository on the Data screen)".into(),
    })
}

/// The `PATH` of the process, split into folders.
pub fn path_dirs() -> Vec<PathBuf> {
    std::env::var_os("PATH")
        .map(|p| std::env::split_paths(&p).collect())
        .unwrap_or_default()
}

/// The saved setting: `{"workspace": "<folder>"}` in the configuration folder of the application.
#[derive(Clone, Debug)]
pub struct Store {
    file: PathBuf,
}

impl Store {
    pub fn new(config_dir: &Path) -> Self {
        Store {
            file: config_dir.join(SETTINGS_FILE),
        }
    }

    /// The saved folder, or None when there is no setting (or it cannot be read: the screen then asks again).
    pub fn get(&self) -> Option<PathBuf> {
        let text = fs::read_to_string(&self.file).ok()?;
        let v: Value = serde_json::from_str(&text).ok()?;
        v.get("workspace")?
            .as_str()
            .filter(|s| !s.trim().is_empty())
            .map(PathBuf::from)
    }

    pub fn set(&self, workspace: &Path) -> io::Result<()> {
        if let Some(dir) = self.file.parent() {
            fs::create_dir_all(dir)?;
        }
        let body = json!({ "workspace": workspace.to_string_lossy() });
        fs::write(&self.file, format!("{body}\n"))
    }
}

/// The workspace of the application: the saved setting, the environment, the candidate. Shared by the data jobs and
/// the live simulation's configuration bridge, so both use the same executable.
pub struct WorkspaceState {
    store: Store,
    env: Option<String>,
    path_dirs: Vec<PathBuf>,
    candidates: Vec<PathBuf>,
}

impl WorkspaceState {
    pub fn new(config_dir: &Path, env: Option<String>, path_dirs: Vec<PathBuf>, candidates: Vec<PathBuf>) -> Self {
        WorkspaceState {
            store: Store::new(config_dir),
            env,
            path_dirs,
            candidates,
        }
    }

    /// The saved workspace, when it is still valid.
    pub fn workspace(&self) -> Option<PathBuf> {
        self.store.get().filter(|ws| validate(ws).is_ok())
    }

    /// The saved folder even when it is not valid any more (the screen shows why).
    pub fn saved(&self) -> Option<PathBuf> {
        self.store.get()
    }

    /// The valid candidate the screen suggests when there is no saved workspace.
    pub fn candidate(&self) -> Option<PathBuf> {
        detect(&self.candidates)
    }

    /// The command that runs `malariasim` now.
    pub fn resolve(&self) -> Result<Resolved, String> {
        resolve(self.env.as_deref(), self.saved().as_deref(), &self.path_dirs)
    }

    /// Validates a folder and saves it as the workspace. The error names what is missing.
    pub fn set(&self, workspace: &Path) -> Result<PathBuf, String> {
        validate(workspace)?;
        self.store
            .set(workspace)
            .map_err(|e| format!("the workspace could not be saved: {e}"))?;
        Ok(workspace.to_path_buf())
    }

    /// `{workspace, source, candidate, error}` for the screen (`data_workspace`).
    pub fn describe(&self) -> Value {
        let saved = self.saved();
        let valid = saved.as_deref().map(|ws| validate(ws).is_ok()).unwrap_or(false);
        let error = match &saved {
            Some(ws) if !valid => validate(ws).err(),
            _ => None,
        };
        let resolved = self.resolve().ok();
        json!({
            "workspace": if valid { saved.as_ref().map(|p| p.to_string_lossy().into_owned()) } else { None },
            "source": resolved.as_ref().map(|r| r.source.word()),
            "candidate": self.candidate().map(|p| p.to_string_lossy().into_owned()),
            "error": error,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("mal-ui-ws-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    /// A folder with the executable of a workspace (an empty file; the tests never run it).
    fn workspace_with_malariasim(name: &str) -> PathBuf {
        let ws = temp(name);
        let bin = malariasim_in(&ws);
        fs::create_dir_all(bin.parent().unwrap()).unwrap();
        fs::write(&bin, "").unwrap();
        // a candidate also needs the venv's python (detect): a venv copied from another machine does not qualify
        fs::write(bin.with_file_name("python"), "").unwrap();
        ws
    }

    #[test]
    fn validation_names_the_missing_executable() {
        let ws = temp("empty");
        let err = validate(&ws).unwrap_err();
        assert!(err.contains(".venv/bin/malariasim"), "{err}");
        assert!(validate(&workspace_with_malariasim("ok")).is_ok());
        assert!(validate(&ws.join("nope")).unwrap_err().contains("not a folder"));
    }

    #[test]
    fn the_environment_variable_wins_over_the_workspace_and_the_path() {
        let ws = workspace_with_malariasim("env-wins");
        let r = resolve(Some("uv run malariasim"), Some(&ws), &[]).unwrap();
        assert_eq!(r.source, Source::Env);
        assert_eq!(r.command, vec!["uv", "run", "malariasim"]);
    }

    #[test]
    fn the_saved_workspace_comes_before_the_path() {
        let ws = workspace_with_malariasim("ws-before-path");
        let path_dir = temp("path-dir");
        fs::write(path_dir.join("malariasim"), "").unwrap();
        let r = resolve(None, Some(&ws), std::slice::from_ref(&path_dir)).unwrap();
        assert_eq!(r.source, Source::Workspace);
        assert!(r.command[0].ends_with(VENV_MALARIASIM));
    }

    #[test]
    fn the_path_is_the_last_resort_and_the_failure_says_what_to_do() {
        let path_dir = temp("path-only");
        fs::write(path_dir.join("malariasim"), "").unwrap();
        let r = resolve(None, None, std::slice::from_ref(&path_dir)).unwrap();
        assert_eq!(r.source, Source::Path);
        let err = resolve(None, None, &[]).unwrap_err();
        assert!(err.contains("workspace is needed"), "{err}");
    }

    #[test]
    fn an_invalid_saved_workspace_is_not_used() {
        let ws = temp("stale");
        let err = resolve(None, Some(&ws), &[]).unwrap_err();
        assert!(err.contains("has no malariasim"), "{err}");
    }

    #[test]
    fn the_setting_is_kept_between_runs() {
        let config = temp("config");
        let ws = workspace_with_malariasim("kept");
        let state = WorkspaceState::new(&config, None, vec![], vec![]);
        assert!(state.workspace().is_none());
        state.set(&ws).unwrap();
        // a new state, as after a restart of the application
        let again = WorkspaceState::new(&config, None, vec![], vec![]);
        assert_eq!(again.workspace().as_deref(), Some(ws.as_path()));
    }

    #[test]
    fn a_folder_without_malariasim_is_refused_and_not_saved() {
        let config = temp("refused");
        let state = WorkspaceState::new(&config, None, vec![], vec![]);
        let err = state.set(&temp("no-venv")).unwrap_err();
        assert!(err.contains("no malariasim"), "{err}");
        assert!(state.saved().is_none());
    }

    #[test]
    fn detection_finds_the_first_ancestor_that_is_a_workspace() {
        let ws = workspace_with_malariasim("detect");
        let deep = ws.join("a").join("b");
        fs::create_dir_all(&deep).unwrap();
        assert_eq!(detect(std::slice::from_ref(&deep)).as_deref(), Some(ws.as_path()));
    }
}
