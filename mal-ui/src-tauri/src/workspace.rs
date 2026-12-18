// SPDX-License-Identifier: MIT
//! How `malariasim` is run. Two sources are normal, plus two for development (plan mal-ui-datos, phase 1; the embedded
//! Python of the installed app, `mal-ui/README.md` section Release):
//! * the **embedded Python** of the bundle (`resources/python`): `mal_core` and `mal_commonlib` with their dependencies,
//!   run as `python -c "from mal_core import cli_main; cli_main()" <args>`. It needs no workspace and no `PATH`.
//! * the **workspace**: the checkout of the repository, `<workspace>/.venv/bin/malariasim`, the environment of `uv sync`.
//!
//! Resolution of the executable, in this order (`resolve`):
//! 1. the variable `MAL_UI_MALARIASIM` (a command line, split on spaces): a development override;
//! 2. the saved workspace, when it is valid: a development override, kept until the user removes it;
//! 3. the embedded Python of the bundle, when the application has one;
//! 4. `malariasim` on the `PATH` (a Finder launch has only `/usr/bin:/bin`, so this rarely applies to the app).
//!
//! The saved workspace is a setting in the application's configuration folder (`workspace.json`). A candidate is only
//! suggested (`detect`): a folder above the current directory, above the executable or above the build checkout that
//! passes the same validation. Nothing is chosen without the user (or a valid saved setting).
//!
//! The data root of an installed app is a folder of the user (`app_data_dir/data`): the bundle is read-only.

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

/// The folder of the embedded Python in the resources of the bundle (`stage-python.sh` stages it there).
pub const EMBEDDED_DIR: &str = "python";

/// The program the embedded Python runs: the entry point of `malariasim` (the `[project.scripts]` of mal-core).
pub const EMBEDDED_CODE: &str = "from mal_core import cli_main; cli_main()";

/// The interpreter of an embedded Python folder, whether or not it exists: `bin/python3.12`, `python.exe` on Windows.
pub fn embedded_python_in(python_dir: &Path) -> PathBuf {
    if cfg!(windows) {
        python_dir.join("python.exe")
    } else {
        python_dir.join("bin").join("python3.12")
    }
}

/// The catalogue of regions (`aois.yaml`) of an embedded Python folder: it is in the installed `mal_commonlib`.
pub fn embedded_catalogue_in(python_dir: &Path) -> PathBuf {
    python_dir
        .join("lib")
        .join("python3.12")
        .join("site-packages")
        .join("mal_commonlib")
        .join("aois.yaml")
}

/// The embedded Python folder, when its interpreter is there (else None: the app has no embedded Python).
pub fn embedded_dir(python_dir: &Path) -> Option<PathBuf> {
    embedded_python_in(python_dir).is_file().then(|| python_dir.to_path_buf())
}

/// Sets what a child process needs to run the embedded Python and nothing of the user's environment: no user
/// site-packages, no `PYTHONPATH` or `PYTHONHOME` of the shell, no bytecode written into the read-only bundle.
pub fn configure_embedded(cmd: &mut std::process::Command) {
    cmd.env_remove("PYTHONHOME")
        .env_remove("PYTHONPATH")
        .env("PYTHONNOUSERSITE", "1")
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .env("PYTHONUNBUFFERED", "1");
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
    Embedded,
    Path,
}

impl Source {
    pub fn word(self) -> &'static str {
        match self {
            Source::Env => "environment",
            Source::Workspace => "workspace",
            Source::Embedded => "embedded",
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

/// The resolution rule, without touching the process environment (testable). `path_dirs` is the `PATH` split;
/// `embedded` is the embedded Python folder of the bundle, when the application has one.
pub fn resolve(
    env: Option<&str>,
    workspace: Option<&Path>,
    embedded: Option<&Path>,
    path_dirs: &[PathBuf],
) -> Result<Resolved, String> {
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
    if let Some(dir) = embedded {
        let python = embedded_python_in(dir);
        if python.is_file() {
            return Ok(Resolved {
                command: vec![
                    python.to_string_lossy().into_owned(),
                    "-c".into(),
                    EMBEDDED_CODE.into(),
                ],
                source: Source::Embedded,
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
    /// The embedded Python folder of the bundle, when the application has one (`with_embedded`).
    embedded: Option<PathBuf>,
    /// The folder of the application's own data (`app_data_dir`): the data root of an installed app is `<it>/data`.
    app_dir: Option<PathBuf>,
}

impl WorkspaceState {
    pub fn new(config_dir: &Path, env: Option<String>, path_dirs: Vec<PathBuf>, candidates: Vec<PathBuf>) -> Self {
        WorkspaceState {
            store: Store::new(config_dir),
            env,
            path_dirs,
            candidates,
            embedded: None,
            app_dir: None,
        }
    }

    /// Gives the state the embedded Python of the bundle (`python_dir`, when its interpreter is there) and the folder
    /// the application writes its data to (`app_dir`): the data root and the working folder of the jobs live there.
    pub fn with_embedded(mut self, python_dir: Option<PathBuf>, app_dir: PathBuf) -> Self {
        self.embedded = python_dir.as_deref().and_then(embedded_dir);
        self.app_dir = Some(app_dir);
        self
    }

    /// The embedded Python folder, when the application has one.
    pub fn embedded(&self) -> Option<PathBuf> {
        self.embedded.clone()
    }

    /// The data root the jobs and the simulation use when the screen gives none: `MAL_UI_DATA_ROOT`, else the data of
    /// the saved workspace (a development checkout), else `<app data>/data` (an installed app).
    pub fn data_root(&self) -> Option<PathBuf> {
        if let Some(dir) = std::env::var_os("MAL_UI_DATA_ROOT").filter(|d| !d.is_empty()) {
            return Some(PathBuf::from(dir));
        }
        if let Some(ws) = self.workspace() {
            return Some(ws.join("data"));
        }
        self.app_dir.as_ref().map(|dir| dir.join("data"))
    }

    /// The folder a job runs in: the saved workspace, else the application's data folder (the bundle is read-only).
    pub fn workdir(&self) -> Option<PathBuf> {
        self.workspace().or_else(|| self.app_dir.clone())
    }

    /// The catalogue of regions (`aois.yaml`) of the saved workspace, else of the embedded Python; None when neither.
    pub fn catalogue(&self) -> Option<PathBuf> {
        let in_ws = self.workspace().map(|ws| ws.join("mal-commonlib/src/mal_commonlib/aois.yaml"));
        let embedded = self.embedded.as_deref().map(embedded_catalogue_in);
        in_ws.into_iter().chain(embedded).find(|p| p.is_file())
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
        resolve(
            self.env.as_deref(),
            self.saved().as_deref(),
            self.embedded.as_deref(),
            &self.path_dirs,
        )
    }

    /// Validates a folder and saves it as the workspace. The error names what is missing.
    pub fn set(&self, workspace: &Path) -> Result<PathBuf, String> {
        validate(workspace)?;
        self.store
            .set(workspace)
            .map_err(|e| format!("the workspace could not be saved: {e}"))?;
        Ok(workspace.to_path_buf())
    }

    /// `{workspace, source, candidate, error, embedded, data_root}` for the screen (`data_workspace`). `embedded` says
    /// the application runs its own Python: the screen then asks for no folder.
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
            "embedded": self.embedded.is_some(),
            "data_root": self.data_root().map(|p| p.to_string_lossy().into_owned()),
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
        let r = resolve(Some("uv run malariasim"), Some(&ws), None, &[]).unwrap();
        assert_eq!(r.source, Source::Env);
        assert_eq!(r.command, vec!["uv", "run", "malariasim"]);
    }

    #[test]
    fn the_saved_workspace_comes_before_the_path() {
        let ws = workspace_with_malariasim("ws-before-path");
        let path_dir = temp("path-dir");
        fs::write(path_dir.join("malariasim"), "").unwrap();
        let r = resolve(None, Some(&ws), None, std::slice::from_ref(&path_dir)).unwrap();
        assert_eq!(r.source, Source::Workspace);
        assert!(r.command[0].ends_with(VENV_MALARIASIM));
    }

    #[test]
    fn the_path_is_the_last_resort_and_the_failure_says_what_to_do() {
        let path_dir = temp("path-only");
        fs::write(path_dir.join("malariasim"), "").unwrap();
        let r = resolve(None, None, None, std::slice::from_ref(&path_dir)).unwrap();
        assert_eq!(r.source, Source::Path);
        let err = resolve(None, None, None, &[]).unwrap_err();
        assert!(err.contains("workspace is needed"), "{err}");
    }

    /// A folder that stands for the embedded Python of the bundle: an interpreter file and the catalogue inside it.
    fn embedded_folder(name: &str) -> PathBuf {
        let dir = temp(name);
        let py = embedded_python_in(&dir);
        fs::create_dir_all(py.parent().unwrap()).unwrap();
        fs::write(&py, "").unwrap();
        let cat = embedded_catalogue_in(&dir);
        fs::create_dir_all(cat.parent().unwrap()).unwrap();
        fs::write(&cat, "ghana:\n").unwrap();
        dir
    }

    #[test]
    fn the_embedded_python_runs_the_entry_point_and_needs_no_workspace_or_path() {
        let py = embedded_folder("embedded-only");
        let r = resolve(None, None, Some(&py), &[]).unwrap();
        assert_eq!(r.source, Source::Embedded);
        assert_eq!(r.command[0], embedded_python_in(&py).to_string_lossy());
        assert_eq!(&r.command[1..], ["-c", EMBEDDED_CODE]);
    }

    #[test]
    fn the_embedded_python_comes_after_the_workspace_and_before_the_path() {
        let py = embedded_folder("order");
        let ws = workspace_with_malariasim("order-ws");
        let path_dir = temp("order-path");
        fs::write(path_dir.join("malariasim"), "").unwrap();
        let dirs = std::slice::from_ref(&path_dir);
        assert_eq!(resolve(None, Some(&ws), Some(&py), dirs).unwrap().source, Source::Workspace);
        assert_eq!(resolve(None, None, Some(&py), dirs).unwrap().source, Source::Embedded);
        assert_eq!(resolve(None, None, None, dirs).unwrap().source, Source::Path);
    }

    #[test]
    fn a_folder_without_the_interpreter_is_not_an_embedded_python() {
        let dir = temp("no-interpreter");
        assert!(embedded_dir(&dir).is_none());
        assert!(embedded_dir(&embedded_folder("with-interpreter")).is_some());
    }

    #[test]
    fn the_catalogue_is_the_one_of_the_embedded_package_when_there_is_no_workspace() {
        let py = embedded_folder("catalogue");
        let state = WorkspaceState::new(&temp("catalogue-config"), None, vec![], vec![])
            .with_embedded(Some(py.clone()), temp("catalogue-app"));
        assert_eq!(state.catalogue(), Some(embedded_catalogue_in(&py)));
        assert_eq!(state.resolve().unwrap().source, Source::Embedded);
        assert!(state.data_root().unwrap().ends_with("data"));
    }

    #[test]
    fn an_invalid_saved_workspace_is_not_used() {
        let ws = temp("stale");
        let err = resolve(None, Some(&ws), None, &[]).unwrap_err();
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
