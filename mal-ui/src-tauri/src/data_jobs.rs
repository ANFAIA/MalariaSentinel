// SPDX-License-Identifier: MIT
//! The data jobs (plan mal-ui-datos, phase 2): `malariasim download` and `malariasim ingest` as subprocesses of the
//! workspace, their output live to the window, a stop that ends the process and its children, and one job at a time.
//!
//! Independent of the live simulation: a data job never touches the engine, and the engine never waits for a job.
//! The options are checked before anything starts; a refusal names the option (`{ok:false, reason, option}`).

use crate::workspace::WorkspaceState;
use serde_json::{json, Value};
use std::collections::{BTreeSet, VecDeque};
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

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

/// The time series of the registry, as `(dataset, output, in the ABM profile)`. The backend does not load the registry,
/// so this table copies it: `mal_core.download.registry` (`is_time_series`, `outputs`, `abm_default_outputs`). A change
/// there changes this table too.
const TIME_SERIES: &[(&str, &str, bool)] = &[
    ("chirps", "rainfall_daily", true),
    ("chirps", "v2_rainfall_daily", false),
    ("dynamic_world", "class_fractions", true),
    ("era5", "air_temp_daily", true),
    ("era5", "wind_6hourly", true),
    ("modis", "ndvi", false),
    ("smap", "salinity", false),
];

/// The 100 m land-cover artefact: a time series of the ABM profile, or named by `--datasets`.
const ARTEFACT: &str = "lc_class_fractions_100m";

/// Whether a download request includes a time series, and so needs `--years`: the same rule as the command
/// (`mal_core.download.runner.time_series_requested`). The ABM profile (no datasets and no outputs) includes them;
/// otherwise the datasets and the outputs named select them. A request of static outputs (e.g. `population`) needs none.
pub fn time_series_requested(datasets: Option<&str>, outputs: Option<&str>) -> bool {
    let ds: Option<Vec<&str>> = datasets.map(|d| d.split(',').map(str::trim).collect());
    let outs: Option<Vec<&str>> = outputs.map(|o| o.split(',').map(str::trim).collect());
    let profile = ds.is_none() && outs.is_none();
    if profile || ds.as_ref().is_some_and(|d| d.contains(&ARTEFACT)) {
        return true;
    }
    TIME_SERIES.iter().any(|&(dataset, output, in_profile)| {
        ds.as_ref().is_none_or(|d| d.contains(&dataset))
            && outs.as_ref().is_none_or(|o| o.contains(&output))
            && (!profile || in_profile)
    })
}

fn years_needed() -> Refusal {
    refuse("the years are needed: name the years the download covers, e.g. 2024", "years")
}

/// The arguments of `malariasim download` (without the program). `data_root` is the default `--output-dir`.
/// The years are needed whenever the request includes a time series (`time_series_requested`): an absent field is
/// refused here, before anything starts, as the command would refuse it (exit 2). A years field that is there and blank
/// is refused too, whatever the request (plan mal-ui-datos, DA18): the screen prefills the field
/// (`DataJobs::years_default`), so a blank one is the user's choice.
pub fn download_args(opts: &Value, data_root: &Path, known: Option<&[String]>) -> Result<Vec<String>, Refusal> {
    let mut a = vec!["download".to_string(), "--aoi".into(), region(opts, known)?];
    let datasets = names(opts, "datasets", "datasets")?;
    if let Some(v) = &datasets {
        a.extend(["--datasets".into(), v.clone()]);
    }
    let outputs = names(opts, "outputs", "outputs")?;
    if let Some(v) = &outputs {
        a.extend(["--outputs".into(), v.clone()]);
    }
    if opts.get("years").is_some() && text(opts, "years").is_none() {
        return Err(years_needed());
    }
    match int_list(opts, "years", "years", 1900, 2100)? {
        Some(v) => a.extend(["--years".into(), v]),
        None if time_series_requested(datasets.as_deref(), outputs.as_deref()) => return Err(years_needed()),
        None => {}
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

/// The year of the current day (UTC), from the system clock: the days since 1970 turned into a civil year.
pub fn current_year() -> i64 {
    let days = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs() / 86_400).unwrap_or(0) as i64;
    // civil_from_days (H. Hinnant, public domain): the year and month of a day count
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    yoe + era * 400 + i64::from(month <= 2)
}

/// The years a region's manifest registers: every year the periods of its time series cover, and the years of their
/// files (a tif product is one file per year; a multi-year NetCDF registers each year it holds under its own key, next
/// to the primary file under the dataset's key, and an older manifest with only that key and its `period` is read by the
/// period). Empty when there is no such entry.
///
/// A year registered is a year whose file the download keeps and does not fetch again (`mal_core.download.runner`, per
/// year), so the field prefilled with all of them costs no network for the complete years and completes the rest.
pub fn registered_years(manifest: &Value) -> BTreeSet<i64> {
    let mut years = BTreeSet::new();
    let Some(datasets) = manifest.get("datasets").and_then(Value::as_object) else { return years };
    for entry in datasets.values() {
        if entry.get("type").and_then(Value::as_str) != Some("time-series") {
            continue;
        }
        if let Some(period) = entry.get("period") {
            let year_of = |key: &str| period.get(key).and_then(Value::as_str).and_then(|d| d.get(..4)?.parse::<i64>().ok());
            if let (Some(start), Some(end)) = (year_of("start"), year_of("end")) {
                if start <= end && end - start < 200 {
                    years.extend(start..=end);
                }
            }
        }
        if let Some(files) = entry.get("files").and_then(Value::as_object) {
            years.extend(files.keys().filter_map(|k| k.parse::<i64>().ok()).filter(|y| (1900..=2100).contains(y)));
        }
    }
    years
}

/// The default of the years field of a region, and where it comes from (`manifest`: the years the region's manifest
/// registers, as a list; `previous-year`: the year before `current`, whose data are complete, the current year's not).
pub fn default_years(data_root: Option<&Path>, region: &str, current: i64) -> (String, &'static str) {
    let slug_ok = !region.is_empty() && region.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-' || c == '_');
    if let (Some(root), true) = (data_root, slug_ok) {
        let manifest = root.join(region).join("manifest.json");
        if let Some(manifest) = std::fs::read_to_string(manifest).ok().and_then(|t| serde_json::from_str::<Value>(&t).ok()) {
            let years = registered_years(&manifest);
            if !years.is_empty() {
                let list: Vec<String> = years.iter().map(i64::to_string).collect();
                return (list.join(","), "manifest");
            }
        }
    }
    ((current - 1).to_string(), "previous-year")
}

/// The region names of the workspace's catalogue (`mal-commonlib/src/mal_commonlib/aois.yaml`: top-level keys).
/// None when the catalogue is not there: the region is then only checked as a name.
pub fn known_regions(catalogue: &Path) -> Option<Vec<String>> {
    let text = std::fs::read_to_string(catalogue).ok()?;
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
    /// The summary the download step printed (its `MALARIASIM_DOWNLOAD_SUMMARY` line), when it printed one.
    summary: Option<Value>,
}

/// The final line of the download step: the marker, then the summary as JSON (the CLI's contract, docs/concepts/download).
pub const SUMMARY_MARKER: &str = "MALARIASIM_DOWNLOAD_SUMMARY";
/// The download's exit code when something was not obtained (a missing credential included): the job fails in the
/// step `download`, and the ingest does not run (docs/concepts/download, "The result of a run").
pub const EXIT_FAILED: i32 = 4;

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
        let (workdir, command, embedded) = match self.prepare() {
            Ok(p) => p,
            Err(r) => return refusal(r),
        };
        // the regions of the workspace's catalogue, else of the embedded Python's; the data root is the one the
        // workspace or the application gives (`WorkspaceState::data_root`), never the bundle
        let known = self.workspace.catalogue().and_then(|c| known_regions(&c));
        let data_root = self.workspace.data_root().unwrap_or_else(|| workdir.join("data"));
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
        thread::spawn(move || run_plan(inner, emit, command, workdir, embedded, plan));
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

    /// `{ok, years, source}`: the default of the years field for a region (see `default_years`), in the data root the
    /// jobs use (`data_years`).
    pub fn years_default(&self, region: &str) -> Value {
        let root = self.workspace.data_root();
        let (years, source) = default_years(root.as_deref(), region, current_year());
        json!({ "ok": true, "years": years, "source": source })
    }

    /// The command that runs `malariasim` (the embedded Python, the workspace, or the `PATH`), the folder the jobs run in
    /// (the saved workspace, else the application's data folder) and whether the command is the embedded Python.
    fn prepare(&self) -> Result<(PathBuf, Vec<String>, bool), Refusal> {
        let resolved = self.workspace.resolve().map_err(|reason| Refusal {
            reason,
            option: Some("workspace".into()),
        })?;
        let workdir = self
            .workspace
            .workdir()
            .or_else(|| std::env::current_dir().ok())
            .unwrap_or_else(|| PathBuf::from("."));
        Ok((workdir, resolved.command, resolved.source == crate::workspace::Source::Embedded))
    }

    fn publish_state(&self) {
        publish(&self.inner, &self.emit);
    }
}

/// The state event: the status without the log (the lines come as their own events).
fn publish(inner: &Arc<Mutex<Inner>>, emit: &Emit) {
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
        "result": result_of(g),
        "log": g.log.iter().cloned().collect::<Vec<Value>>(),
    })
}

/// What the download reported, item by item: `{status, counts, items: [{item, status, reason}]}`, or null before a
/// download has printed its summary.
fn result_of(g: &Inner) -> Value {
    let Some(summary) = g.summary.as_ref() else {
        return Value::Null;
    };
    let items: Vec<Value> = summary
        .get("items")
        .and_then(Value::as_object)
        .map(|items| {
            items
                .iter()
                .map(|(key, info)| {
                    json!({
                        "item": key,
                        "status": info.get("status").cloned().unwrap_or(Value::Null),
                        "reason": info.get("reason").cloned().unwrap_or(Value::Null),
                    })
                })
                .collect()
        })
        .unwrap_or_default();
    json!({
        "status": summary.get("status").cloned().unwrap_or(Value::Null),
        "counts": summary.get("counts").cloned().unwrap_or(Value::Null),
        "items": items,
    })
}

/// The causes of the download's failed items, `item: reason` joined by `; `; None when no item failed.
fn download_failure(summary: Option<&Value>) -> Option<String> {
    let mut failed: Vec<String> = summary
        .and_then(|s| s.get("items"))
        .and_then(Value::as_object)
        .map(|items| {
            items
                .iter()
                .filter(|(_, info)| info.get("status").and_then(Value::as_str) == Some("failed"))
                .map(|(key, info)| match info.get("reason").and_then(Value::as_str) {
                    Some(reason) => format!("{key}: {reason}"),
                    None => key.clone(),
                })
                .collect()
        })
        .unwrap_or_default();
    failed.sort(); // the items come in the summary's key order: the reason reads the same every time
    (!failed.is_empty()).then(|| failed.join("; "))
}

/// How a step that did not exit with 0 ended: always a failure, with its cause. The download's cause names the items
/// that were not obtained (a missing credential is one of them, with its dataset); any other failure, and a download
/// that printed no summary, is named by the step's last error line. `last_err` is that line.
pub fn classify_exit(name: &str, code: Option<i32>, summary: Option<&Value>, last_err: Option<String>) -> Result<(), String> {
    if name == "download" {
        if let Some(causes) = download_failure(summary) {
            return Err(causes);
        }
    }
    Err(match last_err {
        Some(line) => format!("the {name} step ended with {}: {line}", describe_code(code)),
        None => format!("the {name} step ended with {}", describe_code(code)),
    })
}

fn describe_code(code: Option<i32>) -> String {
    match code {
        Some(code) => format!("code {code}"),
        None => "a signal".to_string(),
    }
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
        // the download's summary: the last such line is the one kept (an unreadable line is only shown)
        if step == "download" && stream == "out" {
            if let Some(body) = text.trim().strip_prefix(SUMMARY_MARKER) {
                if let Ok(summary) = serde_json::from_str::<Value>(body.trim()) {
                    g.summary = Some(summary);
                }
            }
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

/// Runs the steps in order, stopping at the first failure or at a stop request. Ends with one final state.
fn run_plan(
    inner: Arc<Mutex<Inner>>,
    emit: Emit,
    command: Vec<String>,
    workspace: PathBuf,
    embedded: bool,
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
        publish(&inner, &emit);
        let outcome = run_step(&inner, &emit, &command, &workspace, embedded, name, &args);
        let stopped = inner.lock().map(|g| g.stop_requested).unwrap_or(true);
        if stopped {
            break;
        }
        match outcome {
            Ok(()) => {}
            Err(reason) => {
                let mut g = inner.lock().unwrap_or_else(|e| e.into_inner());
                g.failed_step = Some(name);
                g.reason = Some(reason);
                g.status = "failed";
                break;
            }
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
    publish(&inner, &emit);
}

/// One step: spawns the process as a group leader, pumps its output, waits. `Err` carries the reason of a failure.
fn run_step(
    inner: &Arc<Mutex<Inner>>,
    emit: &Emit,
    command: &[String],
    workspace: &Path,
    embedded: bool,
    name: &'static str,
    args: &[String],
) -> Result<(), String> {
    // the error line of this step only (an earlier step's message is not this step's failure)
    inner.lock().unwrap_or_else(|e| e.into_inner()).last_err = None;
    let mut cmd = Command::new(&command[0]);
    if embedded {
        crate::workspace::configure_embedded(&mut cmd);
    }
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
    let (last, summary) = {
        let mut g = inner.lock().unwrap_or_else(|e| e.into_inner());
        let summary = if name == "download" { g.summary.clone() } else { None };
        (g.last_err.take(), summary)
    };
    classify_exit(name, status.code(), summary.as_ref(), last)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn opts(v: Value) -> Value {
        v
    }

    #[test]
    fn download_with_the_region_and_years_asks_for_everything_and_the_workspace_data_root() {
        let a = download_args(&opts(json!({"region": "accra-coastal-test", "years": "2025"})), Path::new("/ws/data"), None)
            .unwrap();
        assert_eq!(a, vec!["download", "--aoi", "accra-coastal-test", "--years", "2025", "--output-dir", "/ws/data"]);
    }

    #[test]
    fn a_time_series_request_without_years_is_refused_naming_the_years() {
        // the profile (no datasets, no outputs), a dataset of time series, the artefact and an output of time series
        for options in [
            json!({"region": "accra-coastal-test"}),
            json!({"region": "accra-coastal-test", "datasets": "chirps"}),
            json!({"region": "accra-coastal-test", "datasets": "lc_class_fractions_100m"}),
            json!({"region": "accra-coastal-test", "outputs": "rainfall_daily"}),
            json!({"region": "accra-coastal-test", "datasets": "era5", "outputs": "wind_6hourly"}),
        ] {
            let r = download_args(&opts(options.clone()), Path::new("/ws/data"), None).unwrap_err();
            assert_eq!(r.option.as_deref(), Some("years"), "{options}");
            assert!(r.reason.starts_with("the years are needed"), "{}", r.reason);
        }
    }

    #[test]
    fn a_static_request_needs_no_years() {
        for options in [
            json!({"region": "accra-coastal-test", "datasets": "worldpop"}),
            json!({"region": "accra-coastal-test", "outputs": "population"}),
            json!({"region": "accra-coastal-test", "datasets": "worldpop", "outputs": "rainfall_daily"}),
        ] {
            let a = download_args(&opts(options.clone()), Path::new("/ws/data"), None).unwrap_or_else(|r| panic!("{options}: {r:?}"));
            assert!(!a.iter().any(|x| x == "--years"), "{a:?}");
        }
    }

    #[test]
    fn the_time_series_rule_follows_the_command() {
        assert!(time_series_requested(None, None));
        assert!(time_series_requested(Some("era5"), None));
        assert!(time_series_requested(Some("modis"), None));
        assert!(time_series_requested(Some("era5,worldpop"), Some("wind_6hourly")));
        assert!(!time_series_requested(Some("worldpop"), None));
        assert!(!time_series_requested(None, Some("population,land_mask")));
        assert!(!time_series_requested(Some("era5"), Some("population")));
    }

    #[test]
    fn a_blank_years_field_is_refused_naming_the_years_and_starts_nothing() {
        for options in [json!({"region": "accra-coastal-test", "years": ""}), json!({"region": "accra-coastal-test", "years": "  "})] {
            let r = download_args(&opts(options), Path::new("/ws/data"), None).unwrap_err();
            assert_eq!(r.option.as_deref(), Some("years"));
            assert!(r.reason.starts_with("the years are needed"), "{}", r.reason);
        }
    }

    #[test]
    fn the_manifest_registers_the_years_its_time_series_cover() {
        let manifest = json!({"datasets": {
            "chirps_rainfall_daily": {"type": "time-series", "period": {"start": "2024-01-01", "end": "2025-12-31"}},
            "dw_class_fractions": {"type": "time-series", "period": {"start": "2024-01-01", "end": "2024-01-01"}},
            "worldpop": {"type": "static", "period": None::<String>},
            "ghsl": {"type": "time-series", "files": {"2023": "a.tif", "x": "b.tif"}}
        }});
        assert_eq!(registered_years(&manifest).into_iter().collect::<Vec<_>>(), vec![2023, 2024, 2025]);
        assert!(registered_years(&json!({})).is_empty());
    }

    #[test]
    fn a_multi_year_file_registered_year_by_year_gives_every_year() {
        // the manifest of two runs, 2024 and 2025: the primary file under the key, one key per year
        let manifest = json!({"datasets": {"chirps_rainfall_daily": {
            "type": "time-series",
            "files": {"chirps_rainfall_daily": "a_2025_2025_daily.nc", "2024": "a_2024_2024_daily.nc", "2025": "a_2025_2025_daily.nc"},
            "period": {"start": "2025-01-01", "end": "2025-12-31"}
        }}});
        assert_eq!(registered_years(&manifest).into_iter().collect::<Vec<_>>(), vec![2024, 2025]);
    }

    #[test]
    fn the_default_years_are_the_manifest_years_else_the_previous_year() {
        let root = std::env::temp_dir().join(format!("mal-ui-years-{}", std::process::id()));
        let region = root.join("accra-coastal-test");
        std::fs::create_dir_all(&region).unwrap();
        std::fs::write(
            region.join("manifest.json"),
            r#"{"datasets": {"chirps": {"type": "time-series", "period": {"start": "2024-01-01", "end": "2024-12-31"}}}}"#,
        )
        .unwrap();
        assert_eq!(default_years(Some(&root), "accra-coastal-test", 2026), ("2024".to_string(), "manifest"));
        assert_eq!(default_years(Some(&root), "ghana", 2026), ("2025".to_string(), "previous-year"));
        assert_eq!(default_years(None, "accra-coastal-test", 2026), ("2025".to_string(), "previous-year"));
        assert_eq!(default_years(Some(&root), "../etc", 2026), ("2025".to_string(), "previous-year"));
    }

    #[test]
    fn the_current_year_is_the_calendar_year_of_the_clock() {
        let year = current_year();
        assert!((2025..=2200).contains(&year), "{year}");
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
        assert!(download_args(&opts(json!({"region": "ghana", "years": "2024"})), Path::new("/d"), Some(&known)).is_ok());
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

    fn summary_of(items: Value) -> Value {
        json!({"status": "failed", "exit_code": 4, "counts": {}, "items": items})
    }

    #[test]
    fn a_missing_credential_fails_the_download_and_names_the_dataset_and_the_cause() {
        let s = summary_of(json!({
            "lc_class_fractions_100m": {"status": "failed", "reason": "auth missing: credenciales de Earth Engine ausentes (earthengine authenticate)"},
            "st.product": {"status": "downloaded"},
        }));
        let err = classify_exit("download", Some(EXIT_FAILED), Some(&s), None).unwrap_err();
        assert_eq!(
            err,
            "lc_class_fractions_100m: auth missing: credenciales de Earth Engine ausentes (earthengine authenticate)"
        );
    }

    #[test]
    fn a_failure_exit_of_the_download_names_every_failed_item_and_its_cause() {
        let s = summary_of(json!({
            "st.product": {"status": "failed", "reason": "provider unreachable"},
            "ee.product": {"status": "failed", "reason": "credenciales de Earth Engine ausentes"},
        }));
        let err = classify_exit("download", Some(EXIT_FAILED), Some(&s), None).unwrap_err();
        assert_eq!(err, "ee.product: credenciales de Earth Engine ausentes; st.product: provider unreachable");
    }

    #[test]
    fn a_download_exit_without_a_summary_keeps_its_last_error_line() {
        let err = classify_exit("download", Some(EXIT_FAILED), None, Some("boom".into())).unwrap_err();
        assert_eq!(err, "the download step ended with code 4: boom");
    }

    #[test]
    fn exit_3_is_not_used_any_more_so_it_is_a_failure_of_any_step() {
        assert!(classify_exit("download", Some(3), None, None).is_err());
        assert!(classify_exit("ingest", Some(3), None, None).is_err());
    }

    #[test]
    fn any_other_failure_keeps_the_last_error_line_of_its_step() {
        let err = classify_exit("ingest", Some(1), None, Some("boom".into())).unwrap_err();
        assert_eq!(err, "the ingest step ended with code 1: boom");
    }

    #[test]
    fn the_summary_line_of_the_download_is_kept_and_shown_in_the_result() {
        let inner = Arc::new(Mutex::new(Inner { status: "running", ..Inner::default() }));
        let emit: Emit = Arc::new(|_| {});
        let line = format!(
            "{SUMMARY_MARKER} {}",
            json!({"status": "failed", "exit_code": 4, "counts": {"failed": 1}, "items": {"ee.p": {"status": "failed", "reason": "credenciales de Earth Engine ausentes"}}})
        );
        push_line(&inner, &emit, "download", "out", line);
        let g = inner.lock().unwrap();
        let result = result_of(&g);
        assert_eq!(result["status"], "failed");
        assert_eq!(result["items"][0]["item"], "ee.p");
        assert_eq!(result["items"][0]["status"], "failed");
        assert_eq!(result["items"][0]["reason"], "credenciales de Earth Engine ausentes");
    }

    #[test]
    fn a_summary_printed_by_another_step_is_not_the_downloads() {
        let inner = Arc::new(Mutex::new(Inner::default()));
        let emit: Emit = Arc::new(|_| {});
        push_line(&inner, &emit, "ingest", "out", format!("{SUMMARY_MARKER} {{\"status\":\"x\"}}"));
        assert!(inner.lock().unwrap().summary.is_none());
    }

    #[test]
    fn the_known_regions_are_the_top_level_keys_of_the_catalogue() {
        let dir = std::env::temp_dir().join(format!("mal-ui-aois-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let catalogue = dir.join("aois.yaml");
        std::fs::write(&catalogue, "ghana:\n  name: Ghana\n  bbox: [1, 2]\naccra-coastal-test:\n  name: x\n").unwrap();
        assert_eq!(known_regions(&catalogue).unwrap(), vec!["ghana", "accra-coastal-test"]);
    }
}
