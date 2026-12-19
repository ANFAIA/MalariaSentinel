// SPDX-License-Identifier: MIT
//! The data jobs against a fake `malariasim` (plan mal-ui-datos, DA2–DA9 at the backend level): a shell script in a
//! temporary workspace that records its arguments, prints lines, fails, or hangs, as the file `fake.mode` says.
//! The real command is exercised by the live scenarios (`mal-ui/tests/live/test_06_data_preparation.py`).
#![cfg(unix)]

use mal_ui_lib::data_jobs::{DataJobs, Emit, Step};
use mal_ui_lib::workspace::{malariasim_in, WorkspaceState};
use serde_json::{json, Value};
use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

const FAKE: &str = r#"#!/bin/sh
# fake malariasim: records its arguments; behaviour from fake.mode in the workspace (cwd)
echo "$@" >> calls.log
mode=$(cat fake.mode 2>/dev/null || echo ok)
case "$1:$mode" in
  download:lines)
    for i in 1 2 3 4; do echo "download line $i"; sleep 0.3; done ;;
  ingest:fail)
    echo "ingest: the environment file is missing" >&2
    exit 3 ;;
  download:credentials)
    echo 'MALARIASIM_DOWNLOAD_SUMMARY {"counts":{"downloaded":0,"failed":1,"not_requested":0,"present":0},"exit_code":4,"items":{"lc_class_fractions_100m":{"reason":"auth missing: credenciales de Earth Engine ausentes (earthengine authenticate)","status":"failed"}},"status":"failed"}'
    echo "download: lc_class_fractions_100m: credenciales de Earth Engine ausentes" >&2
    echo "download done"
    exit 4 ;;
  download:hang)
    echo "$$" > child.pid
    sleep 60 & echo "$!" > grandchild.pid
    echo "download started"
    wait ;;
esac
out=$(echo "$@" | sed -n 's/.*--output-dir \([^ ]*\).*/\1/p')
if [ "$1" = "download" ] && [ -n "$out" ]; then mkdir -p "$out" && echo data > "$out/accra-coastal-test_population.tif"; fi
echo "$1 done"
"#;

fn temp(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("mal-ui-jobs-{name}-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir
}

/// A workspace with the fake executable and the catalogue of two regions.
fn workspace(name: &str) -> PathBuf {
    let ws = temp(name);
    let bin = malariasim_in(&ws);
    fs::create_dir_all(bin.parent().unwrap()).unwrap();
    fs::write(&bin, FAKE).unwrap();
    fs::set_permissions(&bin, fs::Permissions::from_mode(0o755)).unwrap();
    let cat = ws.join("mal-commonlib/src/mal_commonlib");
    fs::create_dir_all(&cat).unwrap();
    fs::write(cat.join("aois.yaml"), "ghana:\n  name: Ghana\naccra-coastal-test:\n  name: test\n").unwrap();
    ws
}

struct Harness {
    jobs: DataJobs,
    ws: PathBuf,
    events: Arc<Mutex<Vec<(Instant, Value)>>>,
}

fn harness(name: &str) -> Harness {
    let ws = workspace(name);
    let config = temp(&format!("{name}-config"));
    let state = Arc::new(WorkspaceState::new(&config, None, vec![], vec![]));
    state.set(&ws).expect("the fake workspace is valid");
    let events: Arc<Mutex<Vec<(Instant, Value)>>> = Arc::new(Mutex::new(Vec::new()));
    let sink = Arc::clone(&events);
    let emit: Emit = Arc::new(move |v: Value| sink.lock().unwrap().push((Instant::now(), v)));
    Harness {
        jobs: DataJobs::new(state, emit),
        ws,
        events,
    }
}

fn wait_idle(jobs: &DataJobs, within: Duration) -> Value {
    let start = Instant::now();
    loop {
        let s = jobs.state();
        if s["status"] != "running" {
            return s;
        }
        assert!(start.elapsed() < within, "still running after {within:?}: {s}");
        std::thread::sleep(Duration::from_millis(50));
    }
}

fn calls(ws: &Path) -> Vec<String> {
    fs::read_to_string(ws.join("calls.log"))
        .unwrap_or_default()
        .lines()
        .map(str::to_string)
        .collect()
}

fn alive(pid: &str) -> bool {
    std::process::Command::new("kill")
        .args(["-0", pid.trim()])
        .stderr(std::process::Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

/// DA2: without options the download asks for all datasets and outputs, for the years given (the prefilled default) and
/// the workspace data root; the ingest covers every year (no `--year`). The steps run in order.
#[test]
fn da2_prepare_with_no_options_runs_download_then_ingest_with_the_defaults() {
    let h = harness("da2");
    let reply = h.jobs.start(&[Step::Download, Step::Ingest], &json!({"region": "accra-coastal-test", "years": "2025"}));
    assert_eq!(reply["ok"], true, "{reply}");
    let s = wait_idle(&h.jobs, Duration::from_secs(30));
    assert_eq!(s["status"], "finished", "{s}");
    let c = calls(&h.ws);
    let data = h.ws.join("data");
    assert_eq!(c.len(), 2, "{c:?}");
    assert_eq!(c[0], format!("download --aoi accra-coastal-test --years 2025 --output-dir {}", data.display()));
    assert_eq!(c[1], format!("ingest --aoi accra-coastal-test --data-root {}", data.display()));
}

/// DA3: every advanced option reaches its flag of the right step.
#[test]
fn da3_every_advanced_option_reaches_the_command() {
    let h = harness("da3");
    let root = temp("da3-root");
    let options = json!({
        "region": "accra-coastal-test", "datasets": "era5", "outputs": "wind_6hourly",
        "years": "2024,2025", "months": "1,2", "data_root": root.to_string_lossy(),
        "ingest_year": "2024", "ingest_scope": "env"
    });
    assert_eq!(h.jobs.start(&[Step::Download, Step::Ingest], &options)["ok"], true);
    let s = wait_idle(&h.jobs, Duration::from_secs(30));
    assert_eq!(s["status"], "finished", "{s}");
    let c = calls(&h.ws);
    let root = root.display();
    assert_eq!(
        c[0],
        format!("download --aoi accra-coastal-test --datasets era5 --outputs wind_6hourly --years 2024,2025 --months 1,2 --output-dir {root}")
    );
    assert_eq!(c[1], format!("ingest --aoi accra-coastal-test --year 2024 --data-root {root} --what env"));
}

/// DA4: an invalid option starts nothing and names the option.
#[test]
fn da4_an_invalid_option_runs_nothing_and_names_it() {
    let h = harness("da4");
    for (options, option, bad_value) in [
        (json!({"region": "accra-coastal-test", "years": "twenty"}), "years", "twenty"),
        (json!({"region": "accra-coastal-test"}), "years", "the years are needed"),
        (json!({"region": "atlantis", "years": "2024"}), "region", "atlantis"),
        (json!({"region": "accra-coastal-test", "years": "2024", "ingest_scope": "everything"}), "ingest scope", "everything"),
    ] {
        let reply = h.jobs.start(&[Step::Download, Step::Ingest], &options);
        assert_eq!(reply["ok"], false, "{reply}");
        assert_eq!(reply["option"], option, "{reply}");
        assert!(reply["reason"].as_str().unwrap().contains(bad_value), "{reply}");
        assert_eq!(h.jobs.state()["status"], "idle");
    }
    assert!(calls(&h.ws).is_empty(), "no process was started");
}

/// DA5: the lines of the process reach the window while it runs, in order.
#[test]
fn da5_the_output_of_the_process_is_shown_as_it_is_produced() {
    let h = harness("da5");
    fs::write(h.ws.join("fake.mode"), "lines").unwrap();
    assert_eq!(h.jobs.start(&[Step::Download], &json!({"region": "accra-coastal-test", "years": "2024"}))["ok"], true);
    let s = wait_idle(&h.jobs, Duration::from_secs(30));
    assert_eq!(s["status"], "finished", "{s}");
    let texts: Vec<String> = s["log"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|l| l["stream"] == "out")
        .map(|l| l["text"].as_str().unwrap().to_string())
        .collect();
    assert_eq!(texts, vec!["download line 1", "download line 2", "download line 3", "download line 4", "download done"]);
    // live: the first line was emitted well before the job ended (the script sleeps 0.3 s between lines)
    let events = h.events.lock().unwrap();
    let first = events.iter().find(|(_, v)| v["kind"] == "line" && v["text"] == "download line 1").unwrap().0;
    let last = events.iter().rev().find(|(_, v)| v["kind"] == "state").unwrap().0;
    assert!(last.duration_since(first) >= Duration::from_millis(600), "lines were not emitted as they came");
}

/// DA6: stopping ends the job as stopped, and no process of the job is left alive (the child and its grandchild).
#[test]
fn da6_stopping_ends_the_job_and_its_processes() {
    let h = harness("da6");
    fs::write(h.ws.join("fake.mode"), "hang").unwrap();
    assert_eq!(h.jobs.start(&[Step::Download], &json!({"region": "accra-coastal-test", "years": "2024"}))["ok"], true);
    let start = Instant::now();
    while !h.ws.join("grandchild.pid").exists() {
        assert!(start.elapsed() < Duration::from_secs(20), "the job never started its children");
        std::thread::sleep(Duration::from_millis(50));
    }
    let child = fs::read_to_string(h.ws.join("child.pid")).unwrap();
    let grandchild = fs::read_to_string(h.ws.join("grandchild.pid")).unwrap();
    let t = Instant::now();
    h.jobs.stop();
    let s = wait_idle(&h.jobs, Duration::from_secs(10));
    assert_eq!(s["status"], "stopped", "{s}");
    assert!(t.elapsed() < Duration::from_secs(10));
    assert!(!alive(&child), "the step's shell is still alive");
    assert!(!alive(&grandchild), "a child of the step is still alive");
}

/// DA8: a second job while one runs is refused, and the first keeps running.
#[test]
fn da8_only_one_data_job_runs_at_a_time() {
    let h = harness("da8");
    fs::write(h.ws.join("fake.mode"), "hang").unwrap();
    assert_eq!(h.jobs.start(&[Step::Download], &json!({"region": "accra-coastal-test", "years": "2024"}))["ok"], true);
    let second = h.jobs.start(&[Step::Ingest], &json!({"region": "accra-coastal-test"}));
    assert_eq!(second["ok"], false);
    assert_eq!(second["reason"], "a data job is already active");
    assert_eq!(h.jobs.state()["status"], "running");
    h.jobs.stop();
    wait_idle(&h.jobs, Duration::from_secs(10));
}

/// DA9: a failing ingest ends the job as failed in the step ingest; the downloaded files stay.
#[test]
fn da9_a_failed_ingest_says_in_which_step_and_keeps_the_download() {
    let h = harness("da9");
    fs::write(h.ws.join("fake.mode"), "fail").unwrap();
    assert_eq!(h.jobs.start(&[Step::Download, Step::Ingest], &json!({"region": "accra-coastal-test", "years": "2024"}))["ok"], true);
    let s = wait_idle(&h.jobs, Duration::from_secs(30));
    assert_eq!(s["status"], "failed", "{s}");
    assert_eq!(s["failed_step"], "ingest", "{s}");
    assert!(s["reason"].as_str().unwrap().contains("ingest"), "{s}");
    // the reason carries the last message of the step, so the screen can say what went wrong
    assert!(s["reason"].as_str().unwrap().contains("environment file is missing"), "{s}");
    assert!(h.ws.join("data/accra-coastal-test_population.tif").exists(), "the download was removed");
    let stderr: Vec<String> = s["log"].as_array().unwrap().iter().filter(|l| l["stream"] == "err").map(|l| l["text"].as_str().unwrap().to_string()).collect();
    assert!(stderr.iter().any(|l| l.contains("environment file is missing")), "{stderr:?}");
}

/// Without a workspace the job says so and starts nothing.
#[test]
fn without_a_workspace_nothing_starts_and_the_screen_is_told() {
    let config = temp("no-ws-config");
    let state = Arc::new(WorkspaceState::new(&config, None, vec![], vec![]));
    let jobs = DataJobs::new(state, Arc::new(|_| {}));
    let reply = jobs.start(&[Step::Download], &json!({"region": "accra-coastal-test"}));
    assert_eq!(reply["ok"], false);
    assert_eq!(reply["option"], "workspace");
}

/// DA17: without Earth Engine credentials the download fails in its step, naming the dataset and the missing
/// credentials; the ingest does not run.
#[test]
fn da17_missing_earth_engine_credentials_fail_the_download_and_the_ingest_does_not_run() {
    let h = harness("da17");
    fs::write(h.ws.join("fake.mode"), "credentials").unwrap();
    let reply = h.jobs.start(&[Step::Download, Step::Ingest], &json!({"region": "accra-coastal-test", "years": "2024"}));
    assert_eq!(reply["ok"], true, "{reply}");
    let s = wait_idle(&h.jobs, Duration::from_secs(30));
    assert_eq!(s["status"], "failed", "{s}");
    assert_eq!(s["failed_step"], "download", "{s}");
    let reason = s["reason"].as_str().unwrap_or_default();
    assert!(reason.contains("lc_class_fractions_100m"), "{reason}");
    assert!(reason.contains("credenciales de Earth Engine ausentes"), "{reason}");
    assert_eq!(s["result"]["status"], "failed", "{s}");
    let c = calls(&h.ws);
    assert_eq!(c.len(), 1, "the ingest must not run after a failed download: {c:?}");
    assert!(c[0].starts_with("download "), "{c:?}");
}

