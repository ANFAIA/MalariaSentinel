// SPDX-License-Identifier: MIT
//! `sim_host`: the same backend as the window, without a window, driven by JSON lines on stdin/stdout.
//!
//! stdin, one JSON object per line: `{"cmd":"launch","options":{..}}`, `{"cmd":"continue_run","until":N}`,
//! `{"cmd":"pause"}`, `{"cmd":"set_view","rows":[a,b],"cols":[c,d]}`, `{"cmd":"get_state"}`, `{"cmd":"wait","state":"paused","min_day":10,"timeout_s":600}`,
//! `{"cmd":"close"}` (the process then exits). End of input also closes.
//! stdout, one JSON object per line: `{"reply":{..}}` for each command, `{"event":"sim-update","payload":{..}}`.
//!
//! The configuration comes from `MAL_UI_CONFIG_FIXTURE` (a JSON file) when set, otherwise from the Python bridge.

use mal_ui_lib::abi::default_library_path;
use mal_ui_lib::backend::Backend;
use mal_ui_lib::config::{ConfigProvider, FixtureConfig, PythonBridge};
use serde_json::{json, Value};
use std::io::{BufRead, Write};
use std::sync::Arc;
use std::time::Duration;

fn print_line(v: &Value) {
    let stdout = std::io::stdout();
    let mut out = stdout.lock();
    let _ = writeln!(out, "{v}");
    let _ = out.flush();
}

/// `[a, b]` of a command's field (inclusive range); missing values make an empty range.
fn pair(cmd: &Value, key: &str) -> [i64; 2] {
    let a = cmd.get(key).and_then(Value::as_array);
    let at = |i: usize| {
        a.and_then(|v| v.get(i))
            .and_then(Value::as_i64)
            .unwrap_or(1)
    };
    [at(0), at(1)]
}

fn main() {
    let provider: Arc<dyn ConfigProvider> = match std::env::var_os("MAL_UI_CONFIG_FIXTURE") {
        Some(p) => Arc::new(
            FixtureConfig::from_file(std::path::Path::new(&p)).unwrap_or_else(|e| {
                eprintln!("sim_host: {e}");
                std::process::exit(2);
            }),
        ),
        None => Arc::new(PythonBridge::from_env()),
    };
    let emit =
        Arc::new(|payload: Value| print_line(&json!({"event": "sim-update", "payload": payload})));
    let backend = Backend::new(provider, default_library_path(), emit);
    for line in std::io::stdin().lock().lines() {
        let Ok(line) = line else { break };
        if line.trim().is_empty() {
            continue;
        }
        let cmd: Value = match serde_json::from_str(&line) {
            Ok(v) => v,
            Err(e) => {
                print_line(&json!({"reply": {"ok": false, "reason": format!("bad command: {e}")}}));
                continue;
            }
        };
        let reply = match cmd.get("cmd").and_then(Value::as_str).unwrap_or("") {
            "launch" => backend.launch(cmd.get("options").cloned().unwrap_or(json!({}))),
            "continue_run" => backend.continue_run(cmd.get("until").and_then(Value::as_i64)),
            "pause" => backend.pause(),
            "set_view" => backend.set_view(pair(&cmd, "rows"), pair(&cmd, "cols")),
            "get_state" => backend.get_state(),
            "wait" => backend.wait_for(
                cmd.get("state").and_then(Value::as_str),
                cmd.get("min_day").and_then(Value::as_i64),
                Duration::from_secs_f64(
                    cmd.get("timeout_s")
                        .and_then(Value::as_f64)
                        .unwrap_or(600.0),
                ),
            ),
            "close" => {
                let r = backend.close();
                print_line(&json!({"reply": r}));
                return;
            }
            other => json!({"ok": false, "reason": format!("unknown command '{other}'")}),
        };
        print_line(&json!({"reply": reply}));
    }
    backend.close();
}
