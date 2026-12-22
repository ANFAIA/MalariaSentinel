// SPDX-License-Identifier: MIT
//! The scenario runs (plan mal-ui-escenarios, section 9, D1, D4, D5): the application launches the scenario runner of
//! the saved workspace (`mal-ui/tools/run_scenario.py`) as a subprocess, one run at a time, and reads what it wrote to
//! the overlay folder (`<app data>/scenarios/<id>/`: `result.json` and `<id>.recording.json`). A scenario is one of the
//! ABM behaviour cases E00..E22 (without the retired E12 and E17), E24..E28, E-DF, E40..E42. A scenario the catalogue
//! marks `implemented: false` is listed and never started. The result of the latest run of each scenario stays in the
//! overlay until a new run of that scenario replaces it.
//!
//! Independent of the live simulation and of the data jobs: a scenario run never touches the engine.
//!
//! Exit codes of the runner: 0 whenever `result.json` was written (the scenario passed, failed or was not run: the
//! status is in the result); 2 for a usage error; 3 for a crash (its last stderr line is the cause). A run is `finished`
//! when the runner exits 0 and wrote a result for the scenario during this run (`result_written`). Any other exit, or a
//! spawn error, is `failed`.

use crate::data_jobs::Emit;
use crate::workspace::{self, WorkspaceState};
use serde_json::{json, Map, Value};
use std::fs;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::SystemTime;

/// The event the window listens to: `{id, state: "running" | "finished" | "failed", message?}`.
pub const EVENT: &str = "scenario-run";
/// The scenario runner of a workspace, relative to the workspace.
pub const RUNNER: &str = "mal-ui/tools/run_scenario.py";
/// The file a run writes in its folder of the overlay (`<overlay>/<id>/result.json`).
pub const RESULT: &str = "result.json";
/// The scenarios catalogue of a workspace, relative to it (its `implemented` flags say what can run).
pub const CATALOGUE: &str = "mal-ui/scenarios/catalogue.json";
/// The recording of a scenario in its folder of the overlay (`<overlay>/<id>/<id>.recording.json`).
pub fn recording_file(id: &str) -> String {
    format!("{id}.recording.json")
}

/// A scenario id: `E` followed by two or more digits and at most one uppercase letter (E00, E01A, E42), or exactly
/// `E-DF`. The letter splits a replaced scenario in two (E01A and E01B replace E01).
pub fn valid_id(id: &str) -> bool {
    if id == "E-DF" {
        return true;
    }
    let Some(rest) = id.strip_prefix('E') else {
        return false;
    };
    let digits = rest.strip_suffix(|c: char| c.is_ascii_uppercase()).unwrap_or(rest);
    digits.len() >= 2 && digits.chars().all(|c| c.is_ascii_digit())
}

/// The catalogue order of the scenarios: the numeric ids, then the letter (E01A before E01B before E02), with E-DF
/// after E28 (before E40).
fn catalogue_key(id: &str) -> (u64, u8, u8) {
    if id == "E-DF" {
        return (28, 1, 0);
    }
    let rest = &id[1..];
    match rest.strip_suffix(|c: char| c.is_ascii_uppercase()) {
        Some(digits) => (digits.parse().unwrap_or(0), 0, rest.as_bytes()[rest.len() - 1]),
        None => (rest.parse().unwrap_or(0), 0, 0),
    }
}

fn refusal(reason: impl Into<String>) -> Value {
    json!({ "ok": false, "reason": reason.into() })
}

/// The reason a scenario cannot run because the catalogue of the workspace marks it `implemented: false`, or None.
/// Only that flag refuses: a missing catalogue or entry is left to the runner, which refuses the same way (defence in
/// depth, the screen never offers such a run).
fn unimplemented_reason(workspace: &Path, id: &str) -> Option<String> {
    let catalogue = read_json(&workspace.join(CATALOGUE)).ok()??;
    let entries = catalogue.get("scenarios").and_then(Value::as_array).or_else(|| catalogue.as_array())?;
    let entry = entries.iter().find(|e| e["id"] == id)?;
    if entry["implemented"] != Value::Bool(false) {
        return None;
    }
    let today = entry["today"].as_str().unwrap_or("see catalog.yaml");
    Some(format!("scenario {id} is not implemented, so it cannot run: {today}"))
}

/// The python of a workspace: `.venv/bin/python`, else `python3` on the `PATH` folders. None when neither is there.
pub fn find_python(workspace: &Path, path_dirs: &[PathBuf]) -> Option<PathBuf> {
    let venv = workspace.join(".venv/bin/python");
    if venv.is_file() {
        return Some(venv);
    }
    path_dirs.iter().map(|d| d.join("python3")).find(|p| p.is_file())
}

/// What a run needs, checked before it starts.
struct Ready {
    workspace: PathBuf,
    python: PathBuf,
    runner: PathBuf,
}

/// The decision of a finished runner process (see the module note). `result_written`: the runner wrote a result for
/// the scenario during this run. `last_err`: the last non-empty line of its error stream, which is the message of a
/// failure.
pub fn classify(code: Option<i32>, result_written: bool, last_err: Option<&str>) -> Result<(), String> {
    match code {
        Some(0) if result_written => Ok(()),
        Some(0) => Err("the scenario runner wrote no result".to_string()),
        _ => Err(match last_err {
            Some(line) => line.to_string(),
            None => match code {
                Some(code) => format!("the scenario runner ended with code {code}"),
                None => "the scenario runner ended by a signal".to_string(),
            },
        }),
    }
}

/// Whether the scenario's folder of the overlay got its result written at or after `since` (this run).
fn result_written(overlay: &Path, id: &str, since: SystemTime) -> bool {
    fs::metadata(overlay.join(id).join(RESULT))
        .and_then(|m| m.modified())
        .map(|t| t >= since)
        .unwrap_or(false)
}

/// The JSON of a file: None when the file is not there, an error when it cannot be read or parsed.
fn read_json(path: &Path) -> Result<Option<Value>, String> {
    if !path.is_file() {
        return Ok(None);
    }
    let text = fs::read_to_string(path).map_err(|e| format!("{} could not be read: {e}", path.display()))?;
    serde_json::from_str(&text).map(Some).map_err(|e| format!("{} is not JSON: {e}", path.display()))
}

/// The scenario folders of the overlay (their names are scenario ids), in catalogue order.
fn scenario_folders(overlay: &Path) -> Vec<String> {
    let Ok(entries) = fs::read_dir(overlay) else {
        return Vec::new();
    };
    let mut ids: Vec<String> = entries
        .filter_map(Result::ok)
        .filter(|e| e.file_type().map(|t| t.is_dir()).unwrap_or(false))
        .filter_map(|e| e.file_name().into_string().ok())
        .filter(|name| valid_id(name))
        .collect();
    ids.sort_by_key(|id| catalogue_key(id));
    ids
}

/// The overlay's report: the result of every scenario that has one, and the latest `generated` among them. None when no
/// scenario has a result. An unreadable result is an error naming its file.
fn overlay_report(overlay: &Path) -> Result<Option<Value>, String> {
    let mut results = Map::new();
    let mut generated: Option<String> = None;
    for id in scenario_folders(overlay) {
        let Some(result) = read_json(&overlay.join(&id).join(RESULT))? else {
            continue;
        };
        if let Some(g) = result.get("generated").and_then(Value::as_str) {
            if generated.as_deref().map_or(true, |latest| g > latest) {
                generated = Some(g.to_string());
            }
        }
        results.insert(id, result);
    }
    if results.is_empty() {
        return Ok(None);
    }
    Ok(Some(json!({ "generated": generated, "results": results })))
}

/// The recording ids of the overlay: the scenarios whose folder holds their recording file, in catalogue order.
fn list_recordings(overlay: &Path) -> Vec<String> {
    scenario_folders(overlay)
        .into_iter()
        .filter(|id| overlay.join(id).join(recording_file(id)).is_file())
        .collect()
}

/// The one scenario run of the application (or none), its events to the window, and the overlay it writes to.
pub struct ScenarioJobs {
    active: Arc<Mutex<Option<String>>>,
    emit: Emit,
    workspace: Arc<WorkspaceState>,
    overlay: PathBuf,
    path_dirs: Vec<PathBuf>,
}

impl ScenarioJobs {
    /// The `PATH` folders are the application's (`workspace::path_dirs`).
    pub fn new(workspace: Arc<WorkspaceState>, overlay: PathBuf, emit: Emit) -> Self {
        Self::with_path_dirs(workspace, overlay, emit, workspace::path_dirs())
    }

    /// The same, with the `PATH` folders given (the tests look for their python there).
    pub fn with_path_dirs(workspace: Arc<WorkspaceState>, overlay: PathBuf, emit: Emit, path_dirs: Vec<PathBuf>) -> Self {
        ScenarioJobs {
            active: Arc::new(Mutex::new(None)),
            emit,
            workspace,
            overlay,
            path_dirs,
        }
    }

    /// What a run needs, or why it cannot run: a valid saved workspace, its scenario runner, a python.
    fn check(&self) -> Result<Ready, String> {
        let Some(ws) = self.workspace.workspace() else {
            return Err(match self.workspace.saved() {
                Some(saved) => workspace::validate(&saved)
                    .err()
                    .unwrap_or_else(|| "the saved workspace is not valid".to_string()),
                None => "no workspace is saved: choose the folder of the repository on the Data screen".to_string(),
            });
        };
        let runner = ws.join(RUNNER);
        if !runner.is_file() {
            return Err(format!("the workspace has no scenario runner: {} does not exist", runner.display()));
        }
        let python = find_python(&ws, &self.path_dirs).ok_or_else(|| {
            format!(
                "no python is found: neither {} nor python3 on the PATH",
                ws.join(".venv/bin/python").display()
            )
        })?;
        Ok(Ready {
            workspace: ws,
            python,
            runner,
        })
    }

    /// `{ok:true, available, reason?}`: whether a run can start now, and what is missing when it cannot.
    pub fn available(&self) -> Value {
        match self.check() {
            Ok(_) => json!({ "ok": true, "available": true }),
            Err(reason) => json!({ "ok": true, "available": false, "reason": reason }),
        }
    }

    /// Starts the run of `id` in one thread. The reply is `{ok:true}` or a refusal; the outcome comes as the `EVENT`.
    pub fn start(&self, id: &str) -> Value {
        if !valid_id(id) {
            return refusal("the scenario id is not valid");
        }
        let ready = match self.check() {
            Ok(ready) => ready,
            Err(reason) => return refusal(reason),
        };
        if let Some(reason) = unimplemented_reason(&ready.workspace, id) {
            return refusal(reason);
        }
        {
            let mut active = self.active.lock().unwrap_or_else(|e| e.into_inner());
            if active.is_some() {
                return refusal("a scenario run is already active");
            }
            *active = Some(id.to_string());
        }
        (self.emit)(event(id, "running", None));
        let active = Arc::clone(&self.active);
        let emit = Arc::clone(&self.emit);
        let overlay = self.overlay.clone();
        let id = id.to_string();
        thread::spawn(move || {
            let outcome = run_runner(&ready, &overlay, &id);
            // the run is no longer active before its final event: a window that starts the next run on it is not refused
            *active.lock().unwrap_or_else(|e| e.into_inner()) = None;
            match outcome {
                Ok(()) => emit(event(&id, "finished", None)),
                Err(message) => emit(event(&id, "failed", Some(&message))),
            }
        });
        json!({ "ok": true })
    }

    /// `{ok:true, report, recordings}`: the overlay's report (null when no scenario has a result) and the ids that have
    /// a recording. An unreadable result is a refusal naming its file.
    pub fn overlay(&self) -> Value {
        match overlay_report(&self.overlay) {
            Ok(report) => json!({
                "ok": true,
                "report": report,
                "recordings": list_recordings(&self.overlay),
            }),
            Err(reason) => refusal(format!("the overlay result is unreadable: {reason}")),
        }
    }

    /// `{ok:true, recording}`: the recording of `id` from the overlay (null when there is none).
    pub fn overlay_recording(&self, id: &str) -> Value {
        if !valid_id(id) {
            return refusal("the scenario id is not valid");
        }
        let path = self.overlay.join(id).join(recording_file(id));
        match read_json(&path) {
            Ok(recording) => json!({ "ok": true, "recording": recording }),
            Err(reason) => refusal(format!("the recording of {id} is unreadable: {reason}")),
        }
    }
}

fn event(id: &str, state: &str, message: Option<&str>) -> Value {
    let mut ev = json!({ "id": id, "state": state });
    if let (Some(message), Some(obj)) = (message, ev.as_object_mut()) {
        obj.insert("message".into(), json!(message));
    }
    ev
}

/// One run: the runner with `--id <id> --out <overlay>/<id> --data-root <overlay>/../synthetic-aoi`, in the workspace.
/// The environment is inherited, as the data jobs inherit it (`PYTHONUNBUFFERED` set as they set it). `Err` carries the
/// message of a failure.
fn run_runner(ready: &Ready, overlay: &Path, id: &str) -> Result<(), String> {
    let since = SystemTime::now();
    fs::create_dir_all(overlay).map_err(|e| format!("the scenario folder could not be created: {e}"))?;
    let out = overlay.join(id);
    let data_root = overlay.parent().unwrap_or(overlay).join("synthetic-aoi");
    let mut child = Command::new(&ready.python)
        .arg(&ready.runner)
        .args(["--id", id, "--out"])
        .arg(&out)
        .arg("--data-root")
        .arg(&data_root)
        .current_dir(&ready.workspace)
        .env("PYTHONUNBUFFERED", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("the scenario runner could not start: {e}"))?;
    let mut last_err: Option<String> = None;
    if let Some(stderr) = child.stderr.take() {
        // lossy UTF-8 line by line, so a bad byte never stops the reading and blocks the child
        let mut reader = BufReader::new(stderr);
        let mut buf = Vec::new();
        loop {
            buf.clear();
            match reader.read_until(b'\n', &mut buf) {
                Ok(0) | Err(_) => break,
                Ok(_) => {
                    let line = String::from_utf8_lossy(&buf).trim().to_string();
                    if !line.is_empty() {
                        last_err = Some(line);
                    }
                }
            }
        }
    }
    let status = child.wait().map_err(|e| format!("the scenario runner could not be followed: {e}"))?;
    let written = result_written(overlay, id, since);
    classify(status.code(), written, last_err.as_deref())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, Instant};

    /// The fake runner: it takes `--id`, `--out` and `--data-root` like run_scenario.py, empties its out folder, writes
    /// `result.json` and `<id>.recording.json` (the working directory and the arguments, so the tests can check them),
    /// and exits as the runner does. E02 fails one check (exit 0: a failed scenario is a finished run), E03 crashes with
    /// a stderr line (exit 3, nothing written), E04 is slow (2 s), E-DF works like any other.
    const FAKE_RUNNER: &str = r#"
import json, os, shutil, sys, time
from pathlib import Path

args = sys.argv[1:]
sid = args[args.index("--id") + 1]
out = Path(args[args.index("--out") + 1])
data_root = args[args.index("--data-root") + 1]
if sid == "E03":
    print("", file=sys.stderr)
    print("boom: the scenario runner crashed", file=sys.stderr)
    sys.exit(3)
if sid == "E04":
    time.sleep(2)
shutil.rmtree(out, ignore_errors=True)
out.mkdir(parents=True)
failed_check = {"source": "abm", "name": "behaviour", "status": "failed", "assertion": "==", "observed": 1,
                "expected": 2, "message": "assert 1 == 2", "node_id": sid}
passed = sid != "E02"
result = {
    "id": sid, "version": "test", "status": "passed" if passed else "failed",
    "reason": None if passed else "assert 1 == 2", "variant": None, "variants_run": 1,
    "generated": "2026-12-21T00:00:00+00:00", "duration_s": 0.1,
    "checks": [] if passed else [failed_check], "failed": [] if passed else [sid],
}
(out / "result.json").write_text(json.dumps(result))
recording = {"id": sid, "cwd": os.getcwd(), "out": str(out), "data_root": data_root}
(out / (sid + ".recording.json")).write_text(json.dumps(recording))
sys.exit(0)
"#;

    fn system_python() -> PathBuf {
        workspace::path_dirs()
            .iter()
            .map(|d| d.join("python3"))
            .find(|p| p.is_file())
            .expect("the scenario tests need a python3 on the PATH")
    }

    /// A temporary workspace (saved or not), its runner and python, the overlay, and the events the jobs emit.
    struct Fixture {
        ws: PathBuf,
        overlay: PathBuf,
        events: Arc<Mutex<Vec<Value>>>,
        jobs: ScenarioJobs,
    }

    impl Fixture {
        fn new(name: &str, saved: bool, runner: bool, python: bool, path_dirs: Vec<PathBuf>) -> Fixture {
            let root = std::env::temp_dir().join(format!("mal-ui-scen-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&root);
            let ws = root.join("ws");
            let bin = ws.join(".venv/bin");
            fs::create_dir_all(&bin).unwrap();
            fs::write(bin.join("malariasim"), "").unwrap();
            if python {
                std::os::unix::fs::symlink(system_python(), bin.join("python")).unwrap();
            }
            if runner {
                let tools = ws.join("mal-ui/tools");
                fs::create_dir_all(&tools).unwrap();
                fs::write(tools.join("run_scenario.py"), FAKE_RUNNER).unwrap();
            }
            let state = Arc::new(WorkspaceState::new(&root.join("config"), None, path_dirs.clone(), vec![]));
            if saved {
                state.set(&ws).unwrap();
            }
            let overlay = root.join("app/scenarios");
            let events = Arc::new(Mutex::new(Vec::new()));
            let sink = Arc::clone(&events);
            let emit: Emit = Arc::new(move |v: Value| sink.lock().unwrap().push(v));
            let jobs = ScenarioJobs::with_path_dirs(state, overlay.clone(), emit, path_dirs);
            Fixture { ws, overlay, events, jobs }
        }

        fn ready(name: &str) -> Fixture {
            Fixture::new(name, true, true, true, workspace::path_dirs())
        }

        /// The first final event (`finished` or `failed`) of `id`, waiting for it.
        fn wait_end(&self, id: &str) -> Value {
            let until = Instant::now() + Duration::from_secs(30);
            loop {
                let found = self
                    .events
                    .lock()
                    .unwrap()
                    .iter()
                    .find(|e| e["id"] == id && e["state"] != "running")
                    .cloned();
                if let Some(ev) = found {
                    return ev;
                }
                assert!(Instant::now() < until, "no final event for {id}");
                thread::sleep(Duration::from_millis(50));
            }
        }
    }

    #[test]
    fn the_ids_are_e_with_two_digits_or_e_df() {
        for ok in ["E00", "E22", "E24", "E42", "E-DF", "E01A", "E01B"] {
            assert!(valid_id(ok), "{ok}");
        }
        for bad in [
            "", "E", "E1", "E-", "E-df", "DA1", "L1", "e00", "E0a", "E01a", "E01AB", "E1A", "E 01", " E00", "E00 ",
            "E00;rm", "E٠١", "EDF",
        ] {
            assert!(!valid_id(bad), "{bad:?}");
        }
    }

    #[test]
    fn the_catalogue_order_puts_the_letter_between_its_number_and_the_next() {
        let mut ids = vec!["E40", "E02", "E01B", "E-DF", "E00", "E28", "E01A"];
        ids.sort_by_key(|id| catalogue_key(id));
        assert_eq!(ids, ["E00", "E01A", "E01B", "E02", "E28", "E-DF", "E40"]);
    }

    #[test]
    fn availability_names_what_is_missing() {
        let none = Fixture::new("avail-none", false, true, true, vec![]);
        let r = none.jobs.available();
        assert_eq!(r["available"], false);
        assert!(r["reason"].as_str().unwrap().contains("no workspace is saved"), "{r}");

        let no_runner = Fixture::new("avail-runner", true, false, true, vec![]);
        let r = no_runner.jobs.available();
        assert_eq!(r["available"], false);
        assert!(r["reason"].as_str().unwrap().contains("run_scenario.py"), "{r}");

        let no_python = Fixture::new("avail-python", true, true, false, vec![]);
        let r = no_python.jobs.available();
        assert_eq!(r["available"], false);
        assert!(r["reason"].as_str().unwrap().contains("no python"), "{r}");

        let ready = Fixture::ready("avail-ok");
        let r = ready.jobs.available();
        assert_eq!(r["ok"], true);
        assert_eq!(r["available"], true);
        assert!(r.get("reason").is_none(), "{r}");
    }

    #[test]
    fn python_is_the_venv_else_python3_on_the_path() {
        let dir = std::env::temp_dir().join(format!("mal-ui-scen-python-{}", std::process::id()));
        let ws = dir.join("ws");
        let path_dir = dir.join("bin");
        fs::create_dir_all(&path_dir).unwrap();
        fs::write(path_dir.join("python3"), "").unwrap();
        assert_eq!(find_python(&ws, std::slice::from_ref(&path_dir)), Some(path_dir.join("python3")));
        assert_eq!(find_python(&ws, &[]), None);
        fs::create_dir_all(ws.join(".venv/bin")).unwrap();
        fs::write(ws.join(".venv/bin/python"), "").unwrap();
        assert_eq!(find_python(&ws, &[]), Some(ws.join(".venv/bin/python")));
    }

    #[test]
    fn an_invalid_id_is_refused_and_starts_nothing() {
        let f = Fixture::ready("bad-id");
        for id in ["", "E", "E1", "e00", "E-df", "E00 ", "DA1", "E00;rm"] {
            let r = f.jobs.start(id);
            assert_eq!(r, json!({ "ok": false, "reason": "the scenario id is not valid" }), "{id:?}");
        }
        assert!(f.events.lock().unwrap().is_empty());
        assert!(!f.overlay.exists());
    }

    #[test]
    fn a_passing_scenario_runs_to_finished_and_the_overlay_holds_its_result_and_recording() {
        let f = Fixture::ready("pass");
        assert_eq!(f.jobs.start("E01"), json!({ "ok": true }));
        let end = f.wait_end("E01");
        assert_eq!(end, json!({ "id": "E01", "state": "finished" }));
        assert_eq!(f.events.lock().unwrap()[0], json!({ "id": "E01", "state": "running" }));

        let overlay = f.jobs.overlay();
        assert_eq!(overlay["ok"], true);
        assert_eq!(overlay["report"]["results"]["E01"]["status"], "passed");
        assert_eq!(overlay["report"]["generated"], "2026-12-21T00:00:00+00:00");
        assert_eq!(overlay["recordings"], json!(["E01"]));

        let rec = f.jobs.overlay_recording("E01");
        assert_eq!(rec["ok"], true);
        let cwd = PathBuf::from(rec["recording"]["cwd"].as_str().unwrap());
        assert_eq!(cwd.canonicalize().unwrap(), f.ws.canonicalize().unwrap(), "the runner runs in the workspace");
        assert_eq!(PathBuf::from(rec["recording"]["out"].as_str().unwrap()), f.overlay.join("E01"));
        assert_eq!(
            PathBuf::from(rec["recording"]["data_root"].as_str().unwrap()),
            f.overlay.parent().unwrap().join("synthetic-aoi"),
            "the data root is the app-cache sibling of the overlay"
        );

        assert_eq!(f.jobs.overlay_recording("E09"), json!({ "ok": true, "recording": null }));
        assert_eq!(f.jobs.overlay_recording("../x")["ok"], false);
    }

    #[test]
    fn the_e_df_scenario_runs_like_any_other() {
        let f = Fixture::ready("e-df");
        f.jobs.start("E-DF");
        assert_eq!(f.wait_end("E-DF"), json!({ "id": "E-DF", "state": "finished" }));
        assert_eq!(f.jobs.overlay()["report"]["results"]["E-DF"]["status"], "passed");
        assert_eq!(f.jobs.overlay_recording("E-DF")["recording"]["id"], "E-DF");
    }

    #[test]
    fn a_failing_scenario_is_a_finished_run_and_the_overlay_holds_its_failed_check() {
        let f = Fixture::ready("fail-check");
        f.jobs.start("E02");
        assert_eq!(f.wait_end("E02"), json!({ "id": "E02", "state": "finished" }));
        let overlay = f.jobs.overlay();
        let result = &overlay["report"]["results"]["E02"];
        assert_eq!(result["status"], "failed");
        assert_eq!(result["failed"], json!(["E02"]));
        assert_eq!(result["checks"].as_array().unwrap().len(), 1);
        assert_eq!(result["checks"][0]["status"], "failed");
    }

    #[test]
    fn a_crashed_runner_fails_the_run_with_its_last_error_line() {
        let f = Fixture::ready("crash");
        f.jobs.start("E03");
        let end = f.wait_end("E03");
        assert_eq!(end, json!({ "id": "E03", "state": "failed", "message": "boom: the scenario runner crashed" }));
        // the failed run is no longer active: the next one starts
        assert_eq!(f.jobs.start("E01"), json!({ "ok": true }));
        f.wait_end("E01");
    }

    #[test]
    fn an_unimplemented_scenario_is_refused_and_starts_nothing() {
        let f = Fixture::ready("unimplemented");
        let dir = f.ws.join("mal-ui/scenarios");
        fs::create_dir_all(&dir).unwrap();
        let catalogue = json!({ "version": 2, "scenarios": [
            { "id": "E01", "implemented": true, "today": "" },
            { "id": "E04", "implemented": false, "today": "Not implemented: needs Step 3 (the blood-meal volume)." },
        ] });
        fs::write(dir.join("catalogue.json"), catalogue.to_string()).unwrap();
        let reply = f.jobs.start("E04");
        assert_eq!(reply["ok"], json!(false));
        assert_eq!(
            reply["reason"],
            json!("scenario E04 is not implemented, so it cannot run: Not implemented: needs Step 3 (the blood-meal volume).")
        );
        assert!(f.events.lock().unwrap().is_empty(), "no running event for a refused run");
        assert!(!f.overlay.join("E04").exists());
        // an implemented scenario of the same catalogue still runs
        assert_eq!(f.jobs.start("E01"), json!({ "ok": true }));
        assert_eq!(f.wait_end("E01"), json!({ "id": "E01", "state": "finished" }));
    }

    #[test]
    fn a_second_run_is_refused_while_one_is_active() {
        let f = Fixture::ready("concurrent");
        assert_eq!(f.jobs.start("E04"), json!({ "ok": true }));
        assert_eq!(f.jobs.start("E01"), json!({ "ok": false, "reason": "a scenario run is already active" }));
        assert_eq!(f.wait_end("E04"), json!({ "id": "E04", "state": "finished" }));
        assert_eq!(f.jobs.start("E01"), json!({ "ok": true }));
        f.wait_end("E01");
    }

    #[test]
    fn a_run_that_cannot_start_its_python_fails_with_the_spawn_error() {
        let f = Fixture::ready("spawn");
        // a file that is not executable: the workspace looks ready, the spawn fails
        let python = f.ws.join(".venv/bin/python");
        fs::remove_file(&python).unwrap();
        fs::write(&python, "").unwrap();
        assert_eq!(f.jobs.available()["available"], true);
        f.jobs.start("E01");
        let end = f.wait_end("E01");
        assert_eq!(end["state"], "failed");
        assert!(end["message"].as_str().unwrap().starts_with("the scenario runner could not start"), "{end}");
    }

    #[test]
    fn an_overlay_without_a_result_is_empty() {
        let f = Fixture::ready("empty");
        assert_eq!(f.jobs.overlay(), json!({ "ok": true, "report": null, "recordings": [] }));
    }

    #[test]
    fn an_unreadable_result_is_refused_naming_the_file() {
        let f = Fixture::ready("bad-result");
        fs::create_dir_all(f.overlay.join("E01")).unwrap();
        fs::write(f.overlay.join("E01").join(RESULT), "{not json").unwrap();
        let r = f.jobs.overlay();
        assert_eq!(r["ok"], false);
        assert!(r["reason"].as_str().unwrap().contains("result.json"), "{r}");
    }

    #[test]
    fn the_report_takes_the_latest_generated_of_the_results() {
        let f = Fixture::ready("latest");
        for (id, generated) in [("E01", "2026-01-01T00:00:00Z"), ("E02", "2026-06-01T00:00:00Z")] {
            let dir = f.overlay.join(id);
            fs::create_dir_all(&dir).unwrap();
            fs::write(dir.join(RESULT), json!({ "id": id, "status": "passed", "generated": generated }).to_string()).unwrap();
        }
        let r = f.jobs.overlay();
        assert_eq!(r["report"]["generated"], "2026-06-01T00:00:00Z");
        assert_eq!(r["report"]["results"]["E01"]["generated"], "2026-01-01T00:00:00Z");
    }

    #[test]
    fn the_report_carries_the_mismatches_of_a_reported_scenario() {
        let f = Fixture::ready("mismatches");
        let dir = f.overlay.join("E24");
        fs::create_dir_all(&dir).unwrap();
        let mismatch = json!({
            "target": "E24.days_with_water", "unit": "days",
            "expected": { "point": 61.8, "se": 10.5, "low": null, "high": null, "stated_as": "point_se" },
            "simulated": { "mean": 190.0, "n": 10, "ci95": null, "values": [190.0] },
            "mismatch": { "signed": 128.2, "relative_pct": 207.4, "interval_distance": null, "interval_status": null, "z": 12.2 }
        });
        fs::write(dir.join(RESULT), json!({ "id": "E24", "status": "reported", "mismatches": [mismatch.clone()] }).to_string()).unwrap();
        let r = f.jobs.overlay();
        assert_eq!(r["report"]["results"]["E24"]["status"], "reported");
        assert_eq!(r["report"]["results"]["E24"]["mismatches"], json!([mismatch]));
    }

    #[test]
    fn the_exit_codes_are_read_as_the_runner_writes_them() {
        // exit 0 with a result written during the run: finished (a failed scenario is in the result)
        assert!(classify(Some(0), true, None).is_ok());
        assert!(classify(Some(0), true, Some("a warning")).is_ok());
        // exit 0 without a result: failed
        assert_eq!(classify(Some(0), false, None), Err("the scenario runner wrote no result".to_string()));
        // a crash (3) with its last line, a usage error (2) without one, and a signal: failed
        assert_eq!(classify(Some(3), false, Some("boom")), Err("boom".to_string()));
        assert_eq!(classify(Some(2), false, None), Err("the scenario runner ended with code 2".to_string()));
        assert_eq!(classify(Some(3), true, None), Err("the scenario runner ended with code 3".to_string()));
        assert_eq!(classify(None, false, None), Err("the scenario runner ended by a signal".to_string()));
    }

    #[test]
    fn the_recordings_are_listed_in_catalogue_order_and_only_the_scenarios_with_a_recording_count() {
        let dir = std::env::temp_dir().join(format!("mal-ui-scen-list-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        for id in ["E40", "E-DF", "E13", "E02", "E28", "E00"] {
            let folder = dir.join(id);
            fs::create_dir_all(&folder).unwrap();
            fs::write(folder.join(recording_file(id)), "{}").unwrap();
        }
        // a folder without a recording, a folder that is not a scenario id, and a recording in the wrong place
        fs::create_dir_all(dir.join("E03")).unwrap();
        fs::create_dir_all(dir.join("DA1")).unwrap();
        fs::write(dir.join("E01.recording.json"), "{}").unwrap();
        assert_eq!(list_recordings(&dir), vec!["E00", "E02", "E13", "E28", "E-DF", "E40"]);
        assert!(list_recordings(&dir.join("missing")).is_empty());
    }
}
