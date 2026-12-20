// SPDX-License-Identifier: MIT
//! The backend against the REAL ABI (the library built with `malariasim abm --compile`), region accra-coastal-test.
//!
//! The configuration is the one `malariasim abm` hands to the engine: read from `MAL_UI_CONFIG_FIXTURE` (a JSON file) or
//! generated once with `mal-ui/tests/live/engine_worker.py config` in the workspace environment.

use mal_ui_lib::abi::default_library_path;
use mal_ui_lib::backend::Backend;
use mal_ui_lib::config::{ConfigProvider, FixtureConfig, LaunchError};
use serde_json::{json, Value};
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

static ONE_AT_A_TIME: Mutex<()> = Mutex::new(()); // the engines of one process take turns anyway (D1)
static BASE: OnceLock<Value> = OnceLock::new();

fn repo() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
}

fn base_config() -> Value {
    BASE.get_or_init(|| {
        if let Some(p) = std::env::var_os("MAL_UI_CONFIG_FIXTURE") {
            return FixtureConfig::from_file(std::path::Path::new(&p)).unwrap().config;
        }
        let python = std::env::var("MAL_UI_ENGINE_PYTHON").unwrap_or_else(|_| repo().join(".venv/bin/python").to_string_lossy().into());
        let out_dir = std::env::temp_dir().join(format!("mal_ui_cargo_{}", std::process::id()));
        std::fs::create_dir_all(&out_dir).unwrap();
        let mut child = Command::new(python)
            .args(["-I", repo().join("mal-ui/tests/live/engine_worker.py").to_str().unwrap(), "config", out_dir.to_str().unwrap()])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .expect("python of the workspace");
        use std::io::Write;
        child
            .stdin
            .take()
            .unwrap()
            .write_all(json!({"region": "accra-coastal-test", "year": 2024, "month": 1, "seed": 20261117, "days": 30, "threads": 1, "population_limit": 0}).to_string().as_bytes())
            .unwrap();
        let out = child.wait_with_output().unwrap();
        let text = String::from_utf8_lossy(&out.stdout);
        let line = text.lines().find(|l| l.starts_with("CONFIG ")).expect("a CONFIG line");
        serde_json::from_str(&line[7..]).unwrap()
    })
    .clone()
}

struct Fixed(Value);
impl ConfigProvider for Fixed {
    fn engine_config(&self, options: &Value) -> Result<Value, LaunchError> {
        let mut c = self.0.clone();
        if let Some(d) = options.get("days").and_then(Value::as_i64) {
            c["days"] = json!(d);
        }
        if let Some(l) = options
            .get("population_limit")
            .and_then(Value::as_i64)
            .filter(|l| *l > 0)
        {
            c["max_population"] = json!(l);
        }
        Ok(c)
    }
}

struct Rig {
    backend: Backend,
    events: Arc<Mutex<Vec<Value>>>,
    _turn: std::sync::MutexGuard<'static, ()>,
}

fn rig() -> Rig {
    let turn = ONE_AT_A_TIME.lock().unwrap_or_else(|p| p.into_inner());
    let events = Arc::new(Mutex::new(Vec::new()));
    let sink = Arc::clone(&events);
    let backend = Backend::new(
        Arc::new(Fixed(base_config())),
        default_library_path(),
        Arc::new(move |v| sink.lock().unwrap().push(v)),
    );
    Rig {
        backend,
        events,
        _turn: turn,
    }
}

fn options(days: i64) -> Value {
    json!({"region": "accra-coastal-test", "year": 2024, "month": 1, "seed": 20261117, "days": days, "threads": 1,
           "population_limit": 0, "n_rollouts": 1, "gif": false})
}

fn wait(b: &Backend, state: &str) -> Value {
    let v = b.wait_for(Some(state), None, Duration::from_secs(300));
    assert_eq!(v["reached"], json!(true), "never reached {state}: {v}");
    v
}

#[test]
fn launch_leaves_the_engine_idle_at_day_0() {
    let r = rig();
    assert_eq!(
        r.backend.launch(options(30)),
        json!({"ok": true, "state": "idle"})
    );
    let s = r.backend.get_state();
    assert_eq!(
        (
            s["state"].as_str(),
            s["day"].as_i64(),
            s["days_total"].as_i64()
        ),
        (Some("idle"), Some(0), Some(30))
    );
    assert_eq!(s["options"]["region"], "accra-coastal-test");
    let ev = r.events.lock().unwrap();
    assert_eq!(ev.len(), 1);
    let map = &ev[0]["map"];
    assert!(map["rows"].as_i64().unwrap() > 0 && map["cols"].as_i64().unwrap() > 0);
    assert!(map["cells"].is_array());
    assert_eq!(ev[0]["summary"]["day"], 0);
    drop(ev);
    // a second launch is refused while this one is active
    assert_eq!(
        r.backend.launch(options(30)),
        json!({"ok": false, "reason": "a simulation is already active"})
    );
}

#[test]
fn launch_refuses_rollouts_and_gif_naming_the_option() {
    let r = rig();
    let mut o = options(30);
    o["n_rollouts"] = json!(3);
    assert_eq!(r.backend.launch(o)["option"], "rollouts");
    let mut o = options(30);
    o["gif"] = json!(true);
    assert_eq!(r.backend.launch(o)["option"], "gif");
    assert_eq!(r.backend.get_state()["state"], "none");
}

#[test]
fn launch_refuses_the_other_options_not_available_live_and_names_them() {
    let r = rig();
    let mut o = options(30);
    o["compile"] = json!(true);
    assert_eq!(
        r.backend.launch(o),
        json!({"ok": false, "reason": "compile is not available in the live simulation", "option": "compile"})
    );
    let mut o = options(30);
    o["output_dir"] = json!("elsewhere");
    assert_eq!(r.backend.launch(o)["option"], "output dir");
    let mut o = options(30);
    o["gif_every"] = json!(3);
    assert_eq!(r.backend.launch(o)["option"], "gif every");
    assert_eq!(r.backend.get_state()["state"], "none");
}

#[test]
fn continue_until_pauses_exactly_there_and_a_passed_day_is_rejected() {
    let r = rig();
    r.backend.launch(options(30));
    assert_eq!(r.backend.continue_run(Some(3)), json!({"ok": true}));
    let s = wait(&r.backend, "paused");
    assert_eq!(s["day"], 3);
    assert_eq!(s["summary"]["day"], 3);
    for n in [3, 2] {
        assert_eq!(
            r.backend.continue_run(Some(n)),
            json!({"ok": false, "reason": "the day has passed"})
        );
    }
    let s = r.backend.get_state();
    assert_eq!(
        (s["state"].as_str(), s["day"].as_i64()),
        (Some("paused"), Some(3))
    );
}

#[test]
fn the_loop_publishes_one_event_per_day_and_finishes_at_the_last_day() {
    let r = rig();
    r.backend.launch(options(4));
    r.backend.continue_run(None);
    wait(&r.backend, "finished");
    let ev = r.events.lock().unwrap();
    let days: Vec<(String, i64)> = ev
        .iter()
        .map(|e| {
            (
                e["state"].as_str().unwrap().to_string(),
                e["day"].as_i64().unwrap(),
            )
        })
        .collect();
    let expected: Vec<(String, i64)> = [
        ("idle", 0),
        ("running", 0),
        ("running", 1),
        ("running", 2),
        ("running", 3),
        ("finished", 4),
    ]
    .iter()
    .map(|(s, d)| (s.to_string(), *d))
    .collect();
    assert_eq!(days, expected);
    assert!(ev
        .iter()
        .skip(1)
        .all(|e| e["map"]["cells"].is_array() && e["summary"]["females"].is_number()));
    drop(ev);
    assert_eq!(
        r.backend.continue_run(Some(4)),
        json!({"ok": false, "reason": "the day has passed"})
    );
    assert_eq!(r.backend.pause(), json!({"ok": true})); // finished: harmless
    assert_eq!(r.backend.get_state()["state"], "finished");
}

#[test]
fn pause_in_mid_run_stops_at_a_day_boundary_and_pausing_twice_is_harmless() {
    let r = rig();
    r.backend.launch(options(30));
    r.backend.continue_run(None);
    r.backend
        .wait_for(Some("running"), Some(1), Duration::from_secs(300));
    assert_eq!(r.backend.pause(), json!({"ok": true}));
    let s = wait(&r.backend, "paused");
    let day = s["day"].as_i64().unwrap();
    assert!((1..30).contains(&day));
    assert_eq!(s["summary"]["day"], day);
    assert!(r
        .events
        .lock()
        .unwrap()
        .iter()
        .any(|e| e["state"] == "pausing"));
    assert_eq!(r.backend.pause(), json!({"ok": true}));
    let again = r.backend.get_state();
    assert_eq!(
        (again["state"].as_str(), again["day"].as_i64()),
        (Some("paused"), Some(day))
    );
}

#[test]
fn close_releases_the_engine_within_a_day_even_while_running_and_a_new_launch_works() {
    let r = rig();
    r.backend.launch(options(30));
    r.backend.continue_run(None);
    r.backend
        .wait_for(Some("running"), Some(2), Duration::from_secs(300));
    let t = Instant::now();
    assert_eq!(r.backend.close(), json!({"ok": true}));
    assert!(
        t.elapsed() < Duration::from_secs(10),
        "close took {:?}",
        t.elapsed()
    );
    assert_eq!(r.backend.get_state()["state"], "none");
    // the engine was destroyed: another one can be created in this process
    assert_eq!(r.backend.launch(options(30))["state"], "idle");
}

#[test]
fn close_is_harmless_without_a_simulation_and_when_repeated() {
    // the window's close and the process exit both call `close`: the second call must find nothing to do
    let r = rig();
    assert_eq!(r.backend.close(), json!({"ok": true}));
    assert_eq!(r.backend.close(), json!({"ok": true}));
    r.backend.launch(options(30));
    r.backend.continue_run(None);
    r.backend
        .wait_for(Some("running"), Some(1), Duration::from_secs(300));
    assert_eq!(r.backend.close(), json!({"ok": true}));
    assert_eq!(r.backend.close(), json!({"ok": true}));
    assert_eq!(r.backend.get_state()["state"], "none");
}

#[test]
fn a_low_population_limit_fails_the_run_with_the_day_and_the_reason() {
    let r = rig();
    let mut o = options(30);
    o["population_limit"] = json!(50);
    assert_eq!(r.backend.launch(o)["ok"], true);
    r.backend.continue_run(None);
    let s = wait(&r.backend, "failed");
    assert_eq!(s["reason"], "population limit exceeded");
    let failed = s["failed_day"].as_i64().unwrap();
    assert!((1..=30).contains(&failed));
    assert!(
        s["day"].as_i64().unwrap() < failed,
        "day {} failed_day {failed}",
        s["day"]
    );
    assert_eq!(r.events.lock().unwrap().last().unwrap()["state"], "failed");
    assert_eq!(r.backend.continue_run(None)["ok"], false);
}

/// A fresh, empty scratch folder for one test.
fn scratch(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("mal_ui_record_{name}_{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    dir
}

/// The lines of a recording: each one a JSON object, every line terminated.
fn recorded_lines(path: &std::path::Path) -> Vec<Value> {
    let text = std::fs::read_to_string(path).expect("the recording file exists");
    assert!(text.is_empty() || text.ends_with('\n'), "every line is terminated");
    text.lines()
        .map(|l| serde_json::from_str(l).expect("each line is one JSON object"))
        .collect()
}

/// The event without its `map`.
fn without_map(v: &Value) -> Value {
    let mut c = v.clone();
    c.as_object_mut().unwrap().remove("map");
    c
}

#[test]
fn recording_holds_every_update_in_order_and_the_whole_map_even_in_a_one_cell_view() {
    let _turn = ONE_AT_A_TIME.lock().unwrap_or_else(|p| p.into_inner());
    let dir = scratch("in_process");
    let path = dir.join("nested").join("run.jsonl"); // the folder is made when missing
    let events = Arc::new(Mutex::new(Vec::new()));
    let sink = Arc::clone(&events);
    let backend = Backend::with_record(
        Arc::new(Fixed(base_config())),
        default_library_path(),
        Arc::new(move |v| sink.lock().unwrap().push(v)),
        Some(path.clone()),
    );
    assert_eq!(backend.launch(options(4))["ok"], true);
    let (row, col) = {
        let ev = events.lock().unwrap();
        let first = &ev[0]["map"]["cells"][0];
        (first["row"].as_i64().unwrap(), first["col"].as_i64().unwrap())
    };
    assert_eq!(backend.set_view([row, row], [col, col])["ok"], true);
    backend.continue_run(None);
    wait(&backend, "finished");

    let emitted = events.lock().unwrap().clone();
    let lines = recorded_lines(&path);
    // launch, the view, the start of the run and one update per day: 4 days give 7 lines
    assert_eq!(lines.len(), 7);
    assert_eq!(emitted.len(), lines.len());
    for (line, event) in lines.iter().zip(&emitted) {
        assert_eq!(without_map(line), without_map(event), "only the map differs");
    }
    let days: Vec<i64> = lines.iter().map(|l| l["day"].as_i64().unwrap()).collect();
    assert_eq!(days, vec![0, 0, 0, 1, 2, 3, 4]);
    let last = lines.last().unwrap();
    assert_eq!((last["state"].as_str(), last["day"].as_i64()), (Some("finished"), Some(4)));
    for line in &lines {
        assert!(line.get("summary").is_some() && line.get("map").is_some());
        let (rows, cols) = (line["map"]["rows"].as_i64().unwrap(), line["map"]["cols"].as_i64().unwrap());
        assert_eq!(line["map"]["cells"].as_array().unwrap().len() as i64, rows * cols);
    }
    // the page gets the view only (one cell), the recording gets the whole territory
    assert_eq!(emitted[1]["map"]["cells"].as_array().unwrap().len(), 1);
    assert_eq!(emitted.last().unwrap()["map"]["cells"].as_array().unwrap().len(), 1);
    assert_eq!(emitted.last().unwrap()["individuals"]["cell"], json!([row, col]));
}

#[test]
fn the_variable_in_the_environment_records_a_run_and_without_it_nothing_is_written() {
    let _turn = ONE_AT_A_TIME.lock().unwrap_or_else(|p| p.into_inner());
    let dir = scratch("environment");
    let fixture = dir.join("fixture.json");
    let mut config = base_config();
    config["days"] = json!(3);
    std::fs::write(&fixture, config.to_string()).unwrap();
    let record = dir.join("env").join("run.jsonl");
    let script = [
        json!({"cmd": "launch", "options": options(3)}),
        json!({"cmd": "continue_run"}),
        json!({"cmd": "wait", "state": "finished", "timeout_s": 300}),
        json!({"cmd": "close"}),
    ];
    // sim_host, the same binary the app runs headless: the variable is only what the environment gives it
    let run = |record: Option<&PathBuf>, cwd: &std::path::Path| -> String {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_sim_host"));
        cmd.env("MAL_UI_CONFIG_FIXTURE", &fixture)
            .current_dir(cwd)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        match record {
            Some(p) => cmd.env("MAL_UI_RECORD", p),
            None => cmd.env_remove("MAL_UI_RECORD"),
        };
        let mut child = cmd.spawn().expect("sim_host starts");
        {
            use std::io::Write;
            let mut stdin = child.stdin.take().unwrap();
            for c in &script {
                writeln!(stdin, "{c}").unwrap();
            }
        }
        let out = child.wait_with_output().unwrap();
        String::from_utf8_lossy(&out.stdout).into_owned()
    };

    let stdout = run(Some(&record), &dir);
    assert!(stdout.contains("\"reached\":true"), "{stdout}");
    let lines = recorded_lines(&record);
    // launch, the start of the run and one update per day: 3 days give 5 lines
    let days: Vec<i64> = lines.iter().map(|l| l["day"].as_i64().unwrap()).collect();
    assert_eq!(days, vec![0, 0, 1, 2, 3]);
    assert_eq!(lines.last().unwrap()["state"], "finished");
    for line in &lines {
        let (rows, cols) = (line["map"]["rows"].as_i64().unwrap(), line["map"]["cols"].as_i64().unwrap());
        assert_eq!(line["map"]["cells"].as_array().unwrap().len() as i64, rows * cols);
    }

    let quiet = scratch("environment_absent");
    let stdout = run(None, &quiet);
    assert!(stdout.contains("\"reached\":true"), "{stdout}");
    assert_eq!(std::fs::read_dir(&quiet).unwrap().count(), 0, "no file without the variable");
}
