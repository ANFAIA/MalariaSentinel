// SPDX-License-Identifier: MIT
//! The scenario runs (plan mal-ui-escenarios, section 9, D1, D4, D5): the application launches the recorder of the saved
//! workspace (`mal-ui/tools/record_scenarios.py`) as a subprocess, one run at a time, and reads what it wrote to the
//! overlay folder (`<app data>/scenarios`: `report.json` and `recordings/<id>.json`). The result of the last report is
//! shown until a scenario is run again; a run merges its result into the overlay (the recorder does the merge).
//!
//! Independent of the live simulation and of the data jobs: a scenario run never touches the engine.
//!
//! Exit codes of the recorder (`record_scenarios.main` returns the return code of `pytest`, after it has written the
//! catalogue): 0 when every selected test passed; 1 when a test failed (the report then says `failed` for that id);
//! 5 when no test was selected; 2 for a usage error. So a failing scenario exits 1, not 0. A run is `finished` when
//! the recorder exits 0, or exits 1 and wrote a result for the id during this run (`result_written`): the failure of
//! the scenario is in the report, not a failure of the job. Any other exit, or a spawn error, is `failed`.

use crate::data_jobs::Emit;
use crate::workspace::{self, WorkspaceState};
use serde_json::{json, Value};
use std::fs;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::SystemTime;

/// The event the window listens to: `{id, state: "running" | "finished" | "failed", message?}`.
pub const EVENT: &str = "scenario-run";
/// The recorder of a workspace, relative to the workspace.
pub const RECORDER: &str = "mal-ui/tools/record_scenarios.py";
/// The folder of the overlay's report and recordings, inside the overlay folder.
pub const REPORT: &str = "report.json";
pub const RECORDINGS: &str = "recordings";
/// pytest's exit code when a selected test failed (the recorder returns it).
pub const EXIT_TESTS_FAILED: i32 = 1;

/// A scenario id: `L<n>` or `DA<n>` (the recorder's rule, `record_scenarios.ID_RE`).
pub fn valid_id(id: &str) -> bool {
    let digits = id.strip_prefix("DA").or_else(|| id.strip_prefix('L'));
    matches!(digits, Some(d) if !d.is_empty() && d.chars().all(|c| c.is_ascii_digit()))
}

fn refusal(reason: impl Into<String>) -> Value {
    json!({ "ok": false, "reason": reason.into() })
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
    recorder: PathBuf,
}

/// The decision of a finished recorder process (see the module note). `result_written`: the report got a result for the
/// id during this run. `last_err`: the last non-empty line of its error stream, which is the message of a failure.
pub fn classify(code: Option<i32>, result_written: bool, last_err: Option<&str>) -> Result<(), String> {
    match code {
        Some(0) => Ok(()),
        Some(EXIT_TESTS_FAILED) if result_written => Ok(()),
        _ => Err(match last_err {
            Some(line) => line.to_string(),
            None => match code {
                Some(code) => format!("the recorder ended with code {code}"),
                None => "the recorder ended by a signal".to_string(),
            },
        }),
    }
}

/// Whether the overlay's report got a result for `id` written at or after `since` (this run).
fn result_written(overlay: &Path, id: &str, since: SystemTime) -> bool {
    let path = overlay.join(REPORT);
    let written = fs::metadata(&path).and_then(|m| m.modified()).map(|t| t >= since).unwrap_or(false);
    written
        && read_json(&path)
            .ok()
            .flatten()
            .and_then(|report| report.get("results").and_then(|r| r.get(id)).cloned())
            .is_some()
}

/// The JSON of a file: None when the file is not there, an error when it cannot be read or parsed.
fn read_json(path: &Path) -> Result<Option<Value>, String> {
    if !path.is_file() {
        return Ok(None);
    }
    let text = fs::read_to_string(path).map_err(|e| format!("{} could not be read: {e}", path.display()))?;
    serde_json::from_str(&text).map(Some).map_err(|e| format!("{} is not JSON: {e}", path.display()))
}

/// The recording ids of the overlay: the files `recordings/<id>.json` whose names are scenario ids.
fn list_recordings(overlay: &Path) -> Vec<String> {
    let Ok(entries) = fs::read_dir(overlay.join(RECORDINGS)) else {
        return Vec::new();
    };
    let mut ids: Vec<String> = entries
        .filter_map(Result::ok)
        .filter_map(|e| {
            let name = e.file_name().into_string().ok()?;
            let id = name.strip_suffix(".json")?;
            valid_id(id).then(|| id.to_string())
        })
        .collect();
    // L2 before L10, the L ids before the DA ids
    ids.sort_by_key(|id| (id.starts_with("DA"), id.trim_start_matches("DA").trim_start_matches('L').parse::<u64>().unwrap_or(0)));
    ids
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

    /// What a run needs, or why it cannot run: a valid saved workspace, its recorder, a python.
    fn check(&self) -> Result<Ready, String> {
        let Some(ws) = self.workspace.workspace() else {
            return Err(match self.workspace.saved() {
                Some(saved) => workspace::validate(&saved)
                    .err()
                    .unwrap_or_else(|| "the saved workspace is not valid".to_string()),
                None => "no workspace is saved: choose the folder of the repository on the Data screen".to_string(),
            });
        };
        let recorder = ws.join(RECORDER);
        if !recorder.is_file() {
            return Err(format!("the workspace has no scenario recorder: {} does not exist", recorder.display()));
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
            recorder,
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
            let outcome = run_recorder(&ready, &overlay, &id);
            // the run is no longer active before its final event: a window that starts the next run on it is not refused
            *active.lock().unwrap_or_else(|e| e.into_inner()) = None;
            match outcome {
                Ok(()) => emit(event(&id, "finished", None)),
                Err(message) => emit(event(&id, "failed", Some(&message))),
            }
        });
        json!({ "ok": true })
    }

    /// `{ok:true, report, recordings}`: the overlay's report (null when there is none) and the ids that have a recording.
    pub fn overlay(&self) -> Value {
        match read_json(&self.overlay.join(REPORT)) {
            Ok(report) => json!({
                "ok": true,
                "report": report,
                "recordings": list_recordings(&self.overlay),
            }),
            Err(reason) => refusal(format!("the overlay report is unreadable: {reason}")),
        }
    }

    /// `{ok:true, recording}`: the recording of `id` from the overlay (null when there is none).
    pub fn overlay_recording(&self, id: &str) -> Value {
        if !valid_id(id) {
            return refusal("the scenario id is not valid");
        }
        let path = self.overlay.join(RECORDINGS).join(format!("{id}.json"));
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

/// One run: the recorder with `--ids <id> --out <overlay>`, in the workspace. `Err` carries the message of a failure.
fn run_recorder(ready: &Ready, overlay: &Path, id: &str) -> Result<(), String> {
    let since = SystemTime::now();
    fs::create_dir_all(overlay).map_err(|e| format!("the scenario folder could not be created: {e}"))?;
    let mut child = Command::new(&ready.python)
        .arg(&ready.recorder)
        .args(["--ids", id, "--out"])
        .arg(overlay)
        .current_dir(&ready.workspace)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("the recorder could not start: {e}"))?;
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
    let status = child.wait().map_err(|e| format!("the recorder could not be followed: {e}"))?;
    let written = result_written(overlay, id, since);
    classify(status.code(), written, last_err.as_deref())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, Instant};

    /// The fake recorder: it takes `--ids` and `--out` like record_scenarios.py, merges a result per id into
    /// report.json (as the recorder plugin does), writes recordings/<id>.json with the working directory, and exits as
    /// pytest does. L2 fails its test (exit 1), L3 crashes before writing (exit 3, a stderr line), L4 is slow.
    const FAKE_RECORDER: &str = r#"
import json, os, sys, time
from pathlib import Path

args = sys.argv[1:]
ids = args[args.index("--ids") + 1].split(",")
out = Path(args[args.index("--out") + 1])
failed = False
for sid in ids:
    if sid == "L3":
        print("", file=sys.stderr)
        print("boom: the recorder crashed", file=sys.stderr)
        sys.exit(3)
    if sid == "L4":
        time.sleep(2)
    passed = sid != "L2"
    failed = failed or not passed
    out.mkdir(parents=True, exist_ok=True)
    report = out / "report.json"
    results = json.loads(report.read_text())["results"] if report.is_file() else {}
    results[sid] = {"status": "passed" if passed else "failed", "reason": None if passed else "assert 1 == 2"}
    report.write_text(json.dumps({"generated": "test", "results": results}))
    (out / "recordings").mkdir(exist_ok=True)
    (out / "recordings" / (sid + ".json")).write_text(json.dumps({"id": sid, "cwd": os.getcwd()}))
sys.exit(1 if failed else 0)
"#;

    fn system_python() -> PathBuf {
        workspace::path_dirs()
            .iter()
            .map(|d| d.join("python3"))
            .find(|p| p.is_file())
            .expect("the scenario tests need a python3 on the PATH")
    }

    /// A temporary workspace (saved or not), its recorder and python, the overlay, and the events the jobs emit.
    struct Fixture {
        ws: PathBuf,
        overlay: PathBuf,
        events: Arc<Mutex<Vec<Value>>>,
        jobs: ScenarioJobs,
    }

    impl Fixture {
        fn new(name: &str, saved: bool, recorder: bool, python: bool, path_dirs: Vec<PathBuf>) -> Fixture {
            let root = std::env::temp_dir().join(format!("mal-ui-scen-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&root);
            let ws = root.join("ws");
            let bin = ws.join(".venv/bin");
            fs::create_dir_all(&bin).unwrap();
            fs::write(bin.join("malariasim"), "").unwrap();
            if python {
                std::os::unix::fs::symlink(system_python(), bin.join("python")).unwrap();
            }
            if recorder {
                let tools = ws.join("mal-ui/tools");
                fs::create_dir_all(&tools).unwrap();
                fs::write(tools.join("record_scenarios.py"), FAKE_RECORDER).unwrap();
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
    fn the_ids_are_l_or_da_and_digits() {
        for ok in ["L1", "L56", "DA1", "DA12"] {
            assert!(valid_id(ok), "{ok}");
        }
        for bad in ["", "L", "DA", "l1", "LDA1", "X1", "L1 ", " L1", "L1;rm", "L-1", "L١"] {
            assert!(!valid_id(bad), "{bad:?}");
        }
    }

    #[test]
    fn availability_names_what_is_missing() {
        let none = Fixture::new("avail-none", false, true, true, vec![]);
        let r = none.jobs.available();
        assert_eq!(r["available"], false);
        assert!(r["reason"].as_str().unwrap().contains("no workspace is saved"), "{r}");

        let no_recorder = Fixture::new("avail-recorder", true, false, true, vec![]);
        let r = no_recorder.jobs.available();
        assert_eq!(r["available"], false);
        assert!(r["reason"].as_str().unwrap().contains("record_scenarios.py"), "{r}");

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
        for id in ["", "L", "l1", "LDA1", "L1 ", "X1", "DA", "L1;rm"] {
            let r = f.jobs.start(id);
            assert_eq!(r, json!({ "ok": false, "reason": "the scenario id is not valid" }), "{id:?}");
        }
        assert!(f.events.lock().unwrap().is_empty());
        assert!(!f.overlay.exists());
    }

    #[test]
    fn a_passing_scenario_runs_to_finished_and_the_overlay_holds_its_report_and_recording() {
        let f = Fixture::ready("pass");
        assert_eq!(f.jobs.start("L1"), json!({ "ok": true }));
        let end = f.wait_end("L1");
        assert_eq!(end, json!({ "id": "L1", "state": "finished" }));
        assert_eq!(f.events.lock().unwrap()[0], json!({ "id": "L1", "state": "running" }));

        let overlay = f.jobs.overlay();
        assert_eq!(overlay["ok"], true);
        assert_eq!(overlay["report"]["results"]["L1"]["status"], "passed");
        assert_eq!(overlay["recordings"], json!(["L1"]));

        let rec = f.jobs.overlay_recording("L1");
        assert_eq!(rec["ok"], true);
        let cwd = PathBuf::from(rec["recording"]["cwd"].as_str().unwrap());
        assert_eq!(cwd.canonicalize().unwrap(), f.ws.canonicalize().unwrap(), "the recorder runs in the workspace");

        assert_eq!(f.jobs.overlay_recording("L9"), json!({ "ok": true, "recording": null }));
        assert_eq!(f.jobs.overlay_recording("../x")["ok"], false);
    }

    #[test]
    fn a_failing_test_is_a_finished_run_and_the_report_says_failed() {
        let f = Fixture::ready("fail-test");
        f.jobs.start("L2");
        assert_eq!(f.wait_end("L2"), json!({ "id": "L2", "state": "finished" }));
        let overlay = f.jobs.overlay();
        assert_eq!(overlay["report"]["results"]["L2"]["status"], "failed");
    }

    #[test]
    fn a_crashed_recorder_fails_the_run_with_its_last_error_line() {
        let f = Fixture::ready("crash");
        f.jobs.start("L3");
        let end = f.wait_end("L3");
        assert_eq!(end, json!({ "id": "L3", "state": "failed", "message": "boom: the recorder crashed" }));
        // the failed run is no longer active: the next one starts
        assert_eq!(f.jobs.start("L1"), json!({ "ok": true }));
        f.wait_end("L1");
    }

    #[test]
    fn a_second_run_is_refused_while_one_is_active() {
        let f = Fixture::ready("concurrent");
        assert_eq!(f.jobs.start("L4"), json!({ "ok": true }));
        assert_eq!(f.jobs.start("L1"), json!({ "ok": false, "reason": "a scenario run is already active" }));
        assert_eq!(f.wait_end("L4"), json!({ "id": "L4", "state": "finished" }));
        assert_eq!(f.jobs.start("L1"), json!({ "ok": true }));
        f.wait_end("L1");
    }

    #[test]
    fn a_run_that_cannot_start_its_python_fails_with_the_spawn_error() {
        let f = Fixture::ready("spawn");
        // a file that is not executable: the workspace looks ready, the spawn fails
        let python = f.ws.join(".venv/bin/python");
        fs::remove_file(&python).unwrap();
        fs::write(&python, "").unwrap();
        assert_eq!(f.jobs.available()["available"], true);
        f.jobs.start("L1");
        let end = f.wait_end("L1");
        assert_eq!(end["state"], "failed");
        assert!(end["message"].as_str().unwrap().starts_with("the recorder could not start"), "{end}");
    }

    #[test]
    fn an_overlay_without_a_report_is_empty() {
        let f = Fixture::ready("empty");
        assert_eq!(f.jobs.overlay(), json!({ "ok": true, "report": null, "recordings": [] }));
    }

    #[test]
    fn an_unreadable_overlay_report_is_refused() {
        let f = Fixture::ready("bad-report");
        fs::create_dir_all(&f.overlay).unwrap();
        fs::write(f.overlay.join(REPORT), "{not json").unwrap();
        assert_eq!(f.jobs.overlay()["ok"], false);
    }

    #[test]
    fn the_recorder_exit_codes_are_read_as_the_recorder_writes_them() {
        // exit 0: finished; exit 1 with a result written during the run: finished (the test failed, the report says so)
        assert!(classify(Some(0), false, None).is_ok());
        assert!(classify(Some(1), true, None).is_ok());
        // exit 1 without a result (a crash inside pytest, or nothing selected): failed, with the last line
        assert_eq!(classify(Some(1), false, Some("Traceback")), Err("Traceback".to_string()));
        // usage error (2), no test collected (5), a signal: failed
        assert_eq!(classify(Some(2), true, None), Err("the recorder ended with code 2".to_string()));
        assert_eq!(classify(Some(5), false, Some("no tests ran")), Err("no tests ran".to_string()));
        assert_eq!(classify(None, false, None), Err("the recorder ended by a signal".to_string()));
    }

    #[test]
    fn the_recordings_are_listed_in_order_and_only_the_scenario_ids_count() {
        let dir = std::env::temp_dir().join(format!("mal-ui-scen-list-{}", std::process::id()));
        let rec = dir.join(RECORDINGS);
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&rec).unwrap();
        for name in ["DA1.json", "L10.json", "L2.json", "notes.txt", "x.json", "L3.json.bak"] {
            fs::write(rec.join(name), "{}").unwrap();
        }
        assert_eq!(list_recordings(&dir), vec!["L2", "L10", "DA1"]);
        assert!(list_recordings(&dir.join("missing")).is_empty());
    }
}
