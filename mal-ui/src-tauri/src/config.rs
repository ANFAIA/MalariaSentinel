// SPDX-License-Identifier: MIT
//! The configuration bridge (contract section 2): the engine's JSON configuration comes from ONE run of the
//! `malariasim abm --print-engine-config` subprocess, which exits afterwards; nothing stays alive.

use serde_json::{json, Value};
use std::path::PathBuf;
use std::process::Command;

/// A launch the bridge could not honour, in the words of the IPC contract (`{ok:false, reason, option}`).
#[derive(Debug, Clone, PartialEq)]
pub struct LaunchError {
    pub reason: String,
    pub option: Option<String>,
}

impl LaunchError {
    pub fn new(reason: impl Into<String>, option: Option<&str>) -> Self {
        LaunchError { reason: reason.into(), option: option.map(str::to_string) }
    }
}

pub trait ConfigProvider: Send + Sync {
    /// The engine configuration for these launch options (the object of contract section 5).
    fn engine_config(&self, options: &Value) -> Result<Value, LaunchError>;
}

fn text(options: &Value, key: &str) -> Option<String> {
    match options.get(key)? {
        Value::String(s) => Some(s.clone()),
        Value::Number(n) => Some(n.to_string()),
        _ => None,
    }
}

/// Runs `malariasim abm --print-engine-config ...` once per launch.
pub struct PythonBridge {
    /// The command, e.g. `["uv","run","--all-packages","--group","abm","malariasim"]` or `["malariasim"]`.
    pub command: Vec<String>,
    pub data_root: Option<PathBuf>,
    pub workdir: Option<PathBuf>,
}

impl PythonBridge {
    /// `MAL_UI_MALARIASIM` (a command line split on spaces) names the executable; by default `malariasim` from the
    /// workspace environment (`<repo>/.venv/bin/malariasim` when it exists).
    pub fn from_env() -> Self {
        let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("..");
        let command = match std::env::var("MAL_UI_MALARIASIM") {
            Ok(c) if !c.trim().is_empty() => c.split_whitespace().map(str::to_string).collect(),
            _ => {
                let venv = repo.join(".venv/bin/malariasim");
                vec![if venv.exists() { venv.to_string_lossy().into_owned() } else { "malariasim".to_string() }]
            }
        };
        PythonBridge { command, data_root: std::env::var_os("MAL_UI_DATA_ROOT").map(PathBuf::from), workdir: None }
    }

    /// The flags of the subprocess for these options.
    pub fn args(&self, options: &Value) -> Vec<String> {
        let mut a: Vec<String> = ["abm", "--print-engine-config"].iter().map(|s| s.to_string()).collect();
        let flag = |name: &str, key: &str, a: &mut Vec<String>| {
            if let Some(v) = text(options, key) {
                a.push(format!("--{name}"));
                a.push(v);
            }
        };
        flag("aoi", "region", &mut a);
        flag("year", "year", &mut a);
        flag("month", "month", &mut a);
        flag("seed", "seed", &mut a);
        flag("days", "days", &mut a);
        // `threads` and `population_limit` are not options of `malariasim abm`: they are engine configuration keys
        // and are applied to the printed config (see `apply_engine_overrides`).
        flag("seeding-mode", "seeding_mode", &mut a);
        if options.get("enable_transmission").and_then(Value::as_bool) == Some(true) {
            a.push("--enable-transmission".into());
        }
        if let Some(root) = &self.data_root {
            a.push("--data-root".into());
            a.push(root.to_string_lossy().into_owned());
        }
        a
    }
}

impl ConfigProvider for PythonBridge {
    fn engine_config(&self, options: &Value) -> Result<Value, LaunchError> {
        let mut cmd = Command::new(&self.command[0]);
        cmd.args(&self.command[1..]).args(self.args(options));
        if let Some(dir) = &self.workdir {
            cmd.current_dir(dir);
        }
        let out = cmd
            .output()
            .map_err(|e| LaunchError::new(format!("the configuration bridge could not start: {e}"), None))?;
        let stdout = String::from_utf8_lossy(&out.stdout);
        if out.status.success() {
            return serde_json::from_str::<Value>(stdout.trim())
                .map(|c| apply_engine_overrides(c, options))
                .map_err(|e| LaunchError::new(format!("the configuration bridge printed no JSON: {e}"), None));
        }
        // exit code != 0: `{"error":{"option":..,"message":..}}` on stdout (contract section 2)
        if let Ok(v) = serde_json::from_str::<Value>(stdout.trim()) {
            if let Some(err) = v.get("error") {
                let message = err.get("message").and_then(Value::as_str).unwrap_or("invalid option");
                return Err(LaunchError::new(message, err.get("option").and_then(Value::as_str)));
            }
        }
        let tail: String = String::from_utf8_lossy(&out.stderr).lines().last().unwrap_or("").to_string();
        Err(LaunchError::new(format!("the configuration bridge failed ({}): {tail}", out.status), None))
    }
}

/// The options that are engine configuration keys and not flags of `malariasim abm`: `threads` and
/// `population_limit` (key `max_population`, 0 = no limit).
pub fn apply_engine_overrides(mut config: Value, options: &Value) -> Value {
    if let Some(t) = options.get("threads").and_then(Value::as_i64) {
        config["threads"] = json!(t);
    }
    if let Some(limit) = options.get("population_limit").and_then(Value::as_i64) {
        if limit > 0 {
            config["max_population"] = json!(limit);
        }
    }
    config
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bridge_flags_are_only_those_of_malariasim_abm() {
        let b = PythonBridge { command: vec!["malariasim".into()], data_root: None, workdir: None };
        let a = b.args(&json!({"region":"accra-coastal-test","seed":1,"days":30,"threads":1,"population_limit":50,"n_rollouts":1}));
        assert!(!a.iter().any(|x| x == "--threads" || x == "--population-limit"), "{a:?}");
        assert!(a.contains(&"--print-engine-config".to_string()) && a.contains(&"--aoi".to_string()));
    }

    #[test]
    fn threads_and_population_limit_go_into_the_config() {
        let c = apply_engine_overrides(json!({"days":30}), &json!({"threads":1,"population_limit":50}));
        assert_eq!(c["threads"], 1);
        assert_eq!(c["max_population"], 50);
        let c = apply_engine_overrides(json!({"days":30}), &json!({"population_limit":0}));
        assert!(c.get("max_population").is_none());
    }
}

/// For tests: a fixed configuration read from a JSON file (the options only matter to the caller).
pub struct FixtureConfig {
    pub config: Value,
}

impl FixtureConfig {
    pub fn from_file(path: &std::path::Path) -> Result<Self, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
        Ok(FixtureConfig { config: serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))? })
    }
}

impl ConfigProvider for FixtureConfig {
    fn engine_config(&self, options: &Value) -> Result<Value, LaunchError> {
        // A fixture knows one region: another one is an invalid option, as the real bridge would say.
        if let (Some(asked), Some(have)) = (options.get("region").and_then(Value::as_str), self.config.get("aoi").and_then(Value::as_str)) {
            if asked != have {
                return Err(LaunchError::new(format!("unknown region '{asked}'"), Some("region")));
            }
        }
        Ok(apply_engine_overrides(self.config.clone(), options))
    }
}
