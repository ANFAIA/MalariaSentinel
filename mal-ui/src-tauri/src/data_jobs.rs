// SPDX-License-Identifier: MIT
//! The data jobs (plan mal-ui-datos, phase 2): `malariasim download` and `malariasim ingest` as subprocesses of the
//! workspace, their output live to the window, a stop that ends the process and its children, and one job at a time.
//!
//! Independent of the live simulation: a data job never touches the engine, and the engine never waits for a job.
//! The options are checked before anything starts; a refusal names the option (`{ok:false, reason, option}`).

use crate::workspace::WorkspaceState;
use serde_json::{json, Value};
use std::collections::VecDeque;
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

/// The event the window listens to (payloads: `{kind:"state", ...}` and `{kind:"line", step, stream, text}`).
pub const EVENT: &str = "data-update";
/// Lines kept in memory for a window that is reloaded during a job.
pub const LOG_KEEP: usize = 2000;
/// After the stop signal, the process group is killed when it is still there after this time.
pub const STOP_GRACE: Duration = Duration::from_secs(5);

pub type Emit = Arc<dyn Fn(Value) + Send + Sync>;

/// The two steps of a data job.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Step {
    Download,
    Ingest,
}

impl Step {
    pub fn name(self) -> &'static str {
        match self {
            Step::Download => "download",
            Step::Ingest => "ingest",
        }
    }
}

/// A refusal of the options, naming the option (the form's label: `years`, `ingest scope`, ...).
#[derive(Debug, Clone, PartialEq)]
pub struct Refusal {
    pub reason: String,
    pub option: Option<String>,
}

fn refuse(reason: impl Into<String>, option: &str) -> Refusal {
    Refusal {
        reason: reason.into(),
        option: Some(option.to_string()),
    }
}

/// A form value as text, blank or missing = not given. Numbers are taken as their text.
fn text(opts: &Value, key: &str) -> Option<String> {
    match opts.get(key)? {
        Value::String(s) => Some(s.trim().to_string()).filter(|s| !s.is_empty()),
        Value::Number(n) => Some(n.to_string()),
        _ => None,
    }
}

/// A comma-separated list of integers in `lo..=hi`, spaces allowed. The message names the option and the bad value.
fn int_list(opts: &Value, key: &str, label: &str, lo: i64, hi: i64) -> Result<Option<String>, Refusal> {
    let Some(raw) = text(opts, key) else { return Ok(None) };
    let mut out = Vec::new();
    for part in raw.split(',').map(str::trim) {
        match part.parse::<i64>() {
            Ok(n) if (lo..=hi).contains(&n) => out.push(n.to_string()),
            _ => {
                return Err(refuse(
                    format!("{label} must be whole numbers from {lo} to {hi}, not \"{part}\""),
                    label,
                ))
            }
        }
    }
    Ok(Some(out.join(",")))
}

/// A single integer in `lo..=hi` for `label`.
fn int_one(opts: &Value, key: &str, label: &str, lo: i64, hi: i64) -> Result<Option<String>, Refusal> {
    int_list(opts, key, label, lo, hi).map(|v| v.filter(|s| !s.contains(',')))
}

/// A comma-separated list of names (datasets, outputs): letters, digits and underscores.
fn names(opts: &Value, key: &str, label: &str) -> Result<Option<String>, Refusal> {
    let Some(raw) = text(opts, key) else { return Ok(None) };
    let parts: Vec<String> = raw.split(',').map(|p| p.trim().to_string()).collect();
    for part in &parts {
        let ok = !part.is_empty() && part.chars().all(|c| c.is_ascii_alphanumeric() || c == '_');
        if !ok {
            return Err(refuse(format!("{label} must be comma-separated names, not \"{part}\""), label));
        }
    }
    Ok(Some(parts.join(",")))
}

/// The region (an AOI slug). Required. When the workspace's catalogue is known, the region must be in it.
fn region(opts: &Value, known: Option<&[String]>) -> Result<String, Refusal> {
    let Some(r) = text(opts, "region") else {
        return Err(refuse("a region is needed", "region"));
    };
    let slug_ok = r.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-' || c == '_');
    if !slug_ok {
        return Err(refuse(format!("\"{r}\" is not a region name (lowercase letters, digits, - and _)"), "region"));
    }
    if let Some(list) = known {
        if !list.iter().any(|k| k == &r) {
            return Err(refuse(format!("unknown region \"{r}\""), "region"));
        }
    }
    Ok(r)
}

/// The arguments of `malariasim download` (without the program). `data_root` is the default `--output-dir`.
pub fn download_args(opts: &Value, data_root: &Path, known: Option<&[String]>) -> Result<Vec<String>, Refusal> {
    let mut a = vec!["download".to_string(), "--aoi".into(), region(opts, known)?];
    if let Some(v) = names(opts, "datasets", "datasets")? {
        a.extend(["--datasets".into(), v]);
    }
    if let Some(v) = names(opts, "outputs", "outputs")? {
        a.extend(["--outputs".into(), v]);
    }
    if let Some(v) = int_list(opts, "years", "years", 1900, 2100)? {
        a.extend(["--years".into(), v]);
    }
    if let Some(v) = int_list(opts, "months", "months", 1, 12)? {
        a.extend(["--months".into(), v]);
    }
    let root = text(opts, "data_root")
        .map(PathBuf::from)
        .unwrap_or_else(|| data_root.to_path_buf());
    a.extend(["--output-dir".into(), root.to_string_lossy().into_owned()]);
    Ok(a)
}

/// The arguments of `malariasim ingest` (without the program). `data_root` is the default `--data-root`.
pub fn ingest_args(opts: &Value, data_root: &Path, known: Option<&[String]>) -> Result<Vec<String>, Refusal> {
    let mut a = vec!["ingest".to_string(), "--aoi".into(), region(opts, known)?];
    if let Some(v) = int_one(opts, "ingest_year", "ingest year", 1900, 2100)? {
        a.extend(["--year".into(), v]);
    }
    if let Some(v) = int_one(opts, "ingest_month", "ingest month", 1, 12)? {
        a.extend(["--month".into(), v]);
    }
    let root = text(opts, "data_root")
        .map(PathBuf::from)
        .unwrap_or_else(|| data_root.to_path_buf());
    a.extend(["--data-root".into(), root.to_string_lossy().into_owned()]);
    if let Some(dir) = text(opts, "data_dir") {
        a.extend(["--data-dir".into(), dir]);
    }
    if let Some(scope) = text(opts, "ingest_scope") {
        if !["env", "hosts", "all"].contains(&scope.as_str()) {
            return Err(refuse(
                format!("the ingest scope is env, hosts or all, not \"{scope}\""),
                "ingest scope",
            ));
        }
        a.extend(["--what".into(), scope]);
    }
    Ok(a)
}

/// The region names of the workspace's catalogue (`mal-commonlib/src/mal_commonlib/aois.yaml`: top-level keys).
/// None when the catalogue is not there: the region is then only checked as a name.
pub fn known_regions(workspace: &Path) -> Option<Vec<String>> {
    let text = std::fs::read_to_string(workspace.join("mal-commonlib/src/mal_commonlib/aois.yaml")).ok()?;
    let keys: Vec<String> = text
        .lines()
        .filter_map(|l| l.strip_suffix(':'))
        .filter(|k| !k.is_empty() && k.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-' || c == '_'))
        .map(str::to_string)
        .collect();
    (!keys.is_empty()).then_some(keys)
}

#[derive(Default)]
struct Inner {
    status: &'static str,
    steps: Vec<&'static str>,
    step: Option<&'static str>,
    failed_step: Option<&'static str>,
    reason: Option<String>,
    /// The last line the running step printed on its error stream: it goes into the reason of a failure.
    last_err: Option<String>,
    log: VecDeque<Value>,
    pid: Option<u32>,
    stop_requested: bool,
}

/// The one data job of the application (or none).
pub struct DataJobs {
    inner: Arc<Mutex<Inner>>,
    emit: Emit,
    workspace: Arc<WorkspaceState>,
}

impl DataJobs {
    pub fn new(workspace: Arc<WorkspaceState>, emit: Emit) -> Self {
        DataJobs {
            inner: Arc::new(Mutex::new(Inner {
                status: "idle",
                ..Inner::default()
            })),
            emit,
            workspace,
        }
    }

    /// `{status, steps, step, failed_step, reason, log}` (`data_state`).
    pub fn state(&self) -> Value {
        let g = self.inner.lock().unwrap_or_else(|e| e.into_inner());
        snapshot(&g)
    }

    /// Checks the options of the steps and starts them in one thread. The reply is `{ok:true, status, steps}` or a refusal.
    pub fn start(&self, steps: &[Step], options: &Value) -> Value {
        let (ws, command) = match self.prepare() {
            Ok(p) => p,
            Err(r) => return refusal(r),
        };
        let known = known_regions(&ws);
        let data_root = ws.join("data");
        let mut plan: Vec<(Step, Vec<String>)> = Vec::new();
        for step in steps {
            let args = match step {
                Step::Download => download_args(options, &data_root, known.as_deref()),
                Step::Ingest => ingest_args(options, &data_root, known.as_deref()),
            };
            match args {
                Ok(a) => plan.push((*step, a)),
                Err(r) => return refusal(r),
            }
        }
        let names: Vec<&'static str> = steps.iter().map(|s| s.name()).collect();
        {
            let mut g = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            if g.status == "running" {
                return refusal(Refusal {
                    reason: "a data job is already active".into(),
                    option: None,
                });
            }
            *g = Inner {
                status: "running",
                steps: names.clone(),
                ..Inner::default()
            };
        }
        self.publish_state();
        let inner = Arc::clone(&self.inner);
        let emit = Arc::clone(&self.emit);
        thread::spawn(move || run_plan(inner, emit, command, ws, plan));
        json!({ "ok": true, "status": "running", "steps": names })
    }

    /// Stops the job: the process group of the running step gets SIGTERM, then SIGKILL after STOP_GRACE. A stopped job
    /// ends as `stopped`; stopping an idle application is not an error.
    pub fn stop(&self) -> Value {
        let pid = {
            let mut g = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            if g.status != "running" {
                return json!({ "ok": true, "status": g.status });
            }
            g.stop_requested = true;
            g.pid
        };
        // no pid yet: the step thread sees the stop request right after it spawns the process (run_step)
        if let Some(pid) = pid {
            end_group(Arc::clone(&self.inner), pid);
        }
        self.publish_state();
        json!({ "ok": true, "status": "running" })
    }

    fn prepare(&self) -> Result<(PathBuf, Vec<String>), Refusal> {
        let ws = self.workspace.workspace().ok_or_else(|| match self.workspace.saved() {
            Some(saved) => {
                let why = crate::workspace::validate(&saved).err().unwrap_or_default();
                Refusal { reason: why, option: Some("workspace".into()) }
            }
            None => Refusal {
                reason: "a workspace is needed: choose the folder of the repository".into(),
                option: Some("workspace".into()),
            },
        })?;
        let resolved = self.workspace.resolve().map_err(|reason| Refusal { reason, option: None })?;
        Ok((ws, resolved.command))
    }

    fn publish_state(&self) {
        let snap = {
            let g = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            let mut s = snapshot(&g);
            if let Some(obj) = s.as_object_mut() {
                obj.remove("log");
                obj.insert("kind".into(), json!("state"));
            }
            s
        };
        (self.emit)(snap);
    }
}

fn refusal(r: Refusal) -> Value {
    match r.option {
        Some(option) => json!({ "ok": false, "reason": r.reason, "option": option }),
        None => json!({ "ok": false, "reason": r.reason }),
    }
}

fn snapshot(g: &Inner) -> Value {
    json!({
        "ok": true,
        "status": g.status,
        "steps": g.steps,
        "step": g.step,
        "failed_step": g.failed_step,
        "reason": g.reason,
        "log": g.log.iter().cloned().collect::<Vec<Value>>(),
    })
}

/// Sends a signal to the process group `pid` (the child was started as a group leader). Best effort: a group that is
/// already gone is not an error.
fn signal_group(pid: u32, sig: &str) {
    let _ = Command::new("kill")
        .args(["-s", sig, "--", &format!("-{pid}")])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
}

/// Ends a process group: SIGTERM now, SIGKILL after STOP_GRACE if the step is still there.
fn end_group(inner: Arc<Mutex<Inner>>, pid: u32) {
    signal_group(pid, "TERM");
    thread::spawn(move || {
        thread::sleep(STOP_GRACE);
        let still = inner.lock().map(|g| g.pid == Some(pid)).unwrap_or(false);
        if still {
            signal_group(pid, "KILL");
        }
    });
}

fn push_line(inner: &Arc<Mutex<Inner>>, emit: &Emit, step: &'static str, stream: &'static str, text: String) {
    let entry = json!({ "step": step, "stream": stream, "text": text });
    {
        let mut g = inner.lock().unwrap_or_else(|e| e.into_inner());
        if stream == "err" && !text.trim().is_empty() {
            g.last_err = Some(text.trim().to_string());
        }
        g.log.push_back(entry.clone());
        while g.log.len() > LOG_KEEP {
            g.log.pop_front();
        }
    }
    let mut ev = entry;
    if let Some(obj) = ev.as_object_mut() {
        obj.insert("kind".into(), json!("line"));
    }
    emit(ev);
}

/// Reads a pipe line by line (lossy UTF-8, so a bad byte never stops the reading and blocks the child).
fn pump(
    stream: Option<impl Read + Send + 'static>,
    inner: Arc<Mutex<Inner>>,
    emit: Emit,
    step: &'static str,
    name: &'static str,
) -> Option<thread::JoinHandle<()>> {
    let stream = stream?;
    Some(thread::spawn(move || {
        let mut reader = BufReader::new(stream);
        let mut buf = Vec::new();
        loop {
            buf.clear();
            match reader.read_until(b'\n', &mut buf) {
                Ok(0) | Err(_) => break,
                Ok(_) => {
                    let line = String::from_utf8_lossy(&buf).trim_end_matches(['\n', '\r']).to_string();
                    push_line(&inner, &emit, step, name, line);
                }
            }
        }
    }))
}

fn describe_exit(status: &ExitStatus) -> String {
    match status.code() {
        Some(code) => format!("code {code}"),
        None => "a signal".to_string(),
    }
}

/// Runs the steps in order, stopping at the first failure or at a stop request. Ends with one final state.
fn run_plan(
    inner: Arc<Mutex<Inner>>,
    emit: Emit,
    command: Vec<String>,
    workspace: PathBuf,
    plan: Vec<(Step, Vec<String>)>,
) {
    for (step, args) in plan {
        if inner.lock().map(|g| g.stop_requested).unwrap_or(true) {
            break;
        }
        let name = step.name();
        {
            let mut g = inner.lock().unwrap_or_else(|e| e.into_inner());
            g.step = Some(name);
        }
        let outcome = run_step(&inner, &emit, &command, &workspace, name, &args);
        let stopped = inner.lock().map(|g| g.stop_requested).unwrap_or(true);
        if stopped {
            break;
        }
        if let Err(reason) = outcome {
            let mut g = inner.lock().unwrap_or_else(|e| e.into_inner());
            g.failed_step = Some(name);
            g.reason = Some(reason);
            g.status = "failed";
            break;
        }
    }
    {
        let mut g = inner.lock().unwrap_or_else(|e| e.into_inner());
        if g.stop_requested {
            g.status = "stopped";
            g.reason = Some("stopped by the user".into());
        } else if g.status == "running" {
            g.status = "finished";
        }
        g.step = None;
        g.pid = None;
    }
    let snap = {
        let g = inner.lock().unwrap_or_else(|e| e.into_inner());
        let mut s = snapshot(&g);
        if let Some(obj) = s.as_object_mut() {
            obj.remove("log");
            obj.insert("kind".into(), json!("state"));
        }
        s
    };
    emit(snap);
}

/// One step: spawns the process as a group leader, pumps its output, waits. `Err` carries the reason of a failure.
fn run_step(
    inner: &Arc<Mutex<Inner>>,
    emit: &Emit,
    command: &[String],
    workspace: &Path,
    name: &'static str,
    args: &[String],
) -> Result<(), String> {
    // the error line of this step only (an earlier step's message is not this step's failure)
    inner.lock().unwrap_or_else(|e| e.into_inner()).last_err = None;
    let mut cmd = Command::new(&command[0]);
    cmd.args(&command[1..])
        .args(args)
        .current_dir(workspace)
        .env("PYTHONUNBUFFERED", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0);
    }
    push_line(inner, emit, name, "app", format!("$ {} {}", command.join(" "), args.join(" ")));
    let mut child: Child = cmd
        .spawn()
        .map_err(|e| format!("the {name} step could not start: {e}"))?;
    let pending_stop = {
        let mut g = inner.lock().unwrap_or_else(|e| e.into_inner());
        g.pid = Some(child.id());
        g.stop_requested
    };
    if pending_stop {
        end_group(Arc::clone(inner), child.id());
    }
    let readers = [
        pump(child.stdout.take(), Arc::clone(inner), Arc::clone(emit), name, "out"),
        pump(child.stderr.take(), Arc::clone(inner), Arc::clone(emit), name, "err"),
    ];
    let status = child.wait().map_err(|e| format!("the {name} step could not be followed: {e}"));
    // a stopped step may leave children in its group: the group goes too (a missing group is not an error)
    let stopped = inner.lock().map(|g| g.stop_requested).unwrap_or(true);
    if stopped {
        if let Ok(g) = inner.lock() {
            if let Some(pid) = g.pid {
                signal_group(pid, "KILL");
            }
        }
    }
    for r in readers.into_iter().flatten() {
        let _ = r.join();
    }
    {
        let mut g = inner.lock().unwrap_or_else(|e| e.into_inner());
        g.pid = None;
    }
    let status = status?;
    if status.success() {
        return Ok(());
    }
    let last = {
        let mut g = inner.lock().unwrap_or_else(|e| e.into_inner());
        g.last_err.take()
    };
    Err(match last {
        Some(line) => format!("the {name} step ended with {}: {line}", describe_exit(&status)),
        None => format!("the {name} step ended with {}", describe_exit(&status)),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn opts(v: Value) -> Value {
        v
    }

    #[test]
    fn download_with_the_region_only_asks_for_everything_and_the_workspace_data_root() {
        let a = download_args(&opts(json!({"region": "accra-coastal-test"})), Path::new("/ws/data"), None).unwrap();
        assert_eq!(a, vec!["download", "--aoi", "accra-coastal-test", "--output-dir", "/ws/data"]);
    }

    #[test]
    fn every_download_option_reaches_its_flag() {
        let a = download_args(
            &opts(json!({"region": "accra-coastal-test", "datasets": "era5", "outputs": "wind_6hourly",
                         "years": "2024, 2025", "months": "1,2", "data_root": "/elsewhere"})),
            Path::new("/ws/data"),
            None,
        )
        .unwrap();
        let pair = |f: &str| a.windows(2).find(|w| w[0] == f).map(|w| w[1].clone());
        assert_eq!(pair("--datasets").as_deref(), Some("era5"));
        assert_eq!(pair("--outputs").as_deref(), Some("wind_6hourly"));
        assert_eq!(pair("--years").as_deref(), Some("2024,2025"));
        assert_eq!(pair("--months").as_deref(), Some("1,2"));
        assert_eq!(pair("--output-dir").as_deref(), Some("/elsewhere"));
    }

    #[test]
    fn an_invalid_year_is_refused_naming_the_years() {
        let r = download_args(&opts(json!({"region": "accra-coastal-test", "years": "twenty"})), Path::new("/d"), None)
            .unwrap_err();
        assert_eq!(r.option.as_deref(), Some("years"));
        assert!(r.reason.contains("twenty"), "{}", r.reason);
    }

    #[test]
    fn an_unknown_region_is_refused_when_the_catalogue_is_known() {
        let known = vec!["ghana".to_string(), "accra-coastal-test".to_string()];
        let r = download_args(&opts(json!({"region": "atlantis"})), Path::new("/d"), Some(&known)).unwrap_err();
        assert_eq!(r.option.as_deref(), Some("region"));
        assert!(download_args(&opts(json!({"region": "ghana"})), Path::new("/d"), Some(&known)).is_ok());
    }

    #[test]
    fn a_missing_region_is_refused() {
        let r = download_args(&opts(json!({})), Path::new("/d"), None).unwrap_err();
        assert_eq!(r.option.as_deref(), Some("region"));
    }

    #[test]
    fn an_ingest_scope_other_than_env_hosts_or_all_is_refused_naming_the_scope() {
        let r = ingest_args(&opts(json!({"region": "ghana", "ingest_scope": "everything"})), Path::new("/d"), None)
            .unwrap_err();
        assert_eq!(r.option.as_deref(), Some("ingest scope"));
        let ok = ingest_args(&opts(json!({"region": "ghana", "ingest_scope": "env", "ingest_year": "2024"})), Path::new("/d"), None)
            .unwrap();
        assert!(ok.windows(2).any(|w| w == ["--what", "env"]));
        assert!(ok.windows(2).any(|w| w == ["--year", "2024"]));
        assert!(ok.windows(2).any(|w| w == ["--data-root", "/d"]));
    }

    #[test]
    fn the_known_regions_are_the_top_level_keys_of_the_catalogue() {
        let ws = std::env::temp_dir().join(format!("mal-ui-aois-{}", std::process::id()));
        let dir = ws.join("mal-commonlib/src/mal_commonlib");
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("aois.yaml"), "ghana:\n  name: Ghana\n  bbox: [1, 2]\naccra-coastal-test:\n  name: x\n").unwrap();
        assert_eq!(known_regions(&ws).unwrap(), vec!["ghana", "accra-coastal-test"]);
    }
}
