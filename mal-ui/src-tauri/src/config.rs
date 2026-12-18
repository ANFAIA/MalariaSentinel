// SPDX-License-Identifier: MIT
//! The configuration bridge (contract section 2): the engine's JSON configuration comes from ONE run of the
//! `malariasim abm --print-engine-config` subprocess, which exits afterwards; nothing stays alive.

use crate::workspace::WorkspaceState;
use serde_json::{json, Value};
use std::path::PathBuf;
use std::process::Command;
use std::sync::Arc;

/// A launch the bridge could not honour, in the words of the IPC contract (`{ok:false, reason, option}`).
#[derive(Debug, Clone, PartialEq)]
pub struct LaunchError {
    pub reason: String,
    pub option: Option<String>,
}

impl LaunchError {
    pub fn new(reason: impl Into<String>, option: Option<&str>) -> Self {
        LaunchError {
            reason: reason.into(),
            option: option.map(str::to_string),
        }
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

/// How a form option reaches the command line.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Kind {
    /// `--flag value`, left out when the value is blank (the command line's default applies).
    Value,
    /// `--flag` when the option is true.
    Switch,
}

/// The options of the form that reach `malariasim abm --print-engine-config`: (option key, flag, kind). These are the
/// flags of `malariasim abm` a live run can take (contract section 5), `threads` and `population_limit` included (they
/// are flags of `abm` since the value rules live in the command: `option_rules.py`). `n_rollouts`, `gif` and the options
/// of `not_live` are refused by `refused_live` and never passed.
pub const LIVE_FLAGS: &[(&str, &str, Kind)] = &[
    ("region", "aoi", Kind::Value),
    ("year", "year", Kind::Value),
    ("month", "month", Kind::Value),
    ("seed", "seed", Kind::Value),
    ("days", "days", Kind::Value),
    ("threads", "threads", Kind::Value),
    ("population_limit", "population-limit", Kind::Value),
    ("snapshot_every", "snapshot-every", Kind::Value),
    ("bbox", "bbox", Kind::Value),
    ("scenario", "scenario", Kind::Value),
    ("seeding_mode", "seeding-mode", Kind::Value),
    (
        "seed_adults_per_patch",
        "seed-adults-per-patch",
        Kind::Value,
    ),
    (
        "seed_immatures_per_patch",
        "seed-immatures-per-patch",
        Kind::Value,
    ),
    (
        "host_seeding_radius_km",
        "host-seeding-radius-km",
        Kind::Value,
    ),
    ("n_detections", "n-detections", Kind::Value),
    (
        "n_adults_per_detection",
        "n-adults-per-detection",
        Kind::Value,
    ),
    (
        "n_larvae_per_detection",
        "n-larvae-per-detection",
        Kind::Value,
    ),
    ("detection_points", "detection-points", Kind::Value),
    ("detection_radius_km", "detection-radius-km", Kind::Value),
    ("enable_transmission", "enable-transmission", Kind::Switch),
    (
        "transmission_snapshot_every",
        "transmission-snapshot-every",
        Kind::Value,
    ),
    ("human_seeding_mode", "human-seeding-mode", Kind::Value),
    ("human_outbreak_day", "human-outbreak-day", Kind::Value),
    ("human_outbreak_foci", "human-outbreak-foci", Kind::Value),
    ("human_outbreak_cases", "human-outbreak-cases", Kind::Value),
    ("human_min_cell_pop", "human-min-cell-pop", Kind::Value),
    ("human_foci_coords", "human-foci-coords", Kind::Value),
    (
        "human_cluster_radius_km",
        "human-cluster-radius-km",
        Kind::Value,
    ),
    (
        "human_outbreak_min_density",
        "human-outbreak-min-density",
        Kind::Value,
    ),
    (
        "human_cluster_max_core_pop",
        "human-cluster-max-core-pop",
        Kind::Value,
    ),
    (
        "initial_human_prevalence",
        "initial-human-prevalence",
        Kind::Value,
    ),
    (
        "initial_vector_infected_frac",
        "initial-vector-infected-frac",
        Kind::Value,
    ),
    ("beta_hv", "beta-hv", Kind::Value),
    ("beta_vh", "beta-vh", Kind::Value),
    (
        "human_incubation_days",
        "human-incubation-days",
        Kind::Value,
    ),
    (
        "human_infectious_days",
        "human-infectious-days",
        Kind::Value,
    ),
    ("enable_immunity", "enable-immunity", Kind::Switch),
    (
        "immunity_duration_days",
        "immunity-duration-days",
        Kind::Value,
    ),
];

/// The options a live simulation cannot take (plan section 7), each with its default (the one of `malariasim abm`, as
/// in `options.ts`). A value other than the default is refused at launch, naming the option.
fn not_live() -> Vec<(&'static str, &'static str, Value)> {
    vec![
        ("gif_every", "gif every", json!(1)),
        ("gif_fps", "gif fps", json!(6)),
        ("gif_max_width", "gif max width", json!(1280)),
        ("compile", "compile", json!(false)),
        ("clean", "clean", json!(false)),
        ("worktree", "worktree", json!("")),
        ("timeout", "timeout", json!("")),
        ("cohort_log", "cohort log", json!("")),
        ("output_dir", "output dir", json!("runs/abm")),
        ("debug", "debug", json!(false)),
    ]
}

/// The first reason a live launch is refused (contract section 3, `launch`), or None: more than one rollout, a GIF,
/// then the options of `not_live` that are not at their default.
pub fn refused_live(options: &Value) -> Option<LaunchError> {
    if options
        .get("n_rollouts")
        .and_then(Value::as_i64)
        .unwrap_or(1)
        > 1
    {
        return Some(LaunchError::new(
            "several rollouts are not available in the live simulation",
            Some("rollouts"),
        ));
    }
    let gif = options.get("gif");
    if matches!(gif, Some(Value::Bool(true)))
        || matches!(gif, Some(Value::String(t)) if !t.is_empty())
    {
        return Some(LaunchError::new(
            "the gif is not available in the live simulation",
            Some("gif"),
        ));
    }
    not_live()
        .into_iter()
        .find(|(key, _, default)| differs_from(options.get(*key), default))
        .map(|(_, option, _)| {
            LaunchError::new(
                format!("{option} is not available in the live simulation"),
                Some(option),
            )
        })
}

/// A value the form sent that is not the default. A blank text or a missing value is "not given", never a change.
fn differs_from(value: Option<&Value>, default: &Value) -> bool {
    match value {
        None | Some(Value::Null) => false,
        Some(Value::String(s)) if s.trim().is_empty() => false,
        Some(v) => v != default,
    }
}

fn non_blank(value: Option<String>) -> Option<String> {
    value
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
}

/// Runs `malariasim abm --print-engine-config ...` once per launch.
pub struct PythonBridge {
    /// The command, e.g. `["uv","run","--all-packages","--group","abm","malariasim"]` or `["malariasim"]`.
    pub command: Vec<String>,
    pub data_root: Option<PathBuf>,
    pub workdir: Option<PathBuf>,
    /// The command is the embedded Python of the bundle: it runs with its own environment (`workspace::configure_embedded`).
    pub embedded: bool,
}

impl PythonBridge {
    /// The command that runs `malariasim`: `MAL_UI_MALARIASIM`, then the workspace found from the current directory,
    /// the executable or the build checkout, then the `PATH` (`workspace::resolve`). Used by the headless `sim_host`;
    /// the app resolves through its saved workspace (`WorkspaceBridge`).
    pub fn from_env() -> Self {
        let env = std::env::var("MAL_UI_MALARIASIM").ok();
        let ws = crate::workspace::detect(&crate::workspace::candidate_starts());
        let command = crate::workspace::resolve(env.as_deref(), ws.as_deref(), None, &crate::workspace::path_dirs())
            .map(|r| r.command)
            .unwrap_or_else(|_| vec!["malariasim".to_string()]);
        PythonBridge {
            command,
            data_root: std::env::var_os("MAL_UI_DATA_ROOT").map(PathBuf::from),
            workdir: ws,
            embedded: false,
        }
    }

    /// The flags of the subprocess for these options: every live flag of `LIVE_FLAGS` that the form sent. The data root
    /// is the form's option, else the one of the environment.
    pub fn args(&self, options: &Value) -> Vec<String> {
        let mut a: Vec<String> = ["abm", "--print-engine-config"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        for (key, flag, kind) in LIVE_FLAGS {
            match kind {
                Kind::Switch => {
                    if options.get(*key).and_then(Value::as_bool) == Some(true) {
                        a.push(format!("--{flag}"));
                    }
                }
                Kind::Value => {
                    if let Some(v) = non_blank(text(options, key)) {
                        a.push(format!("--{flag}"));
                        a.push(v);
                    }
                }
            }
        }
        let root = non_blank(text(options, "data_root"))
            .map(PathBuf::from)
            .or_else(|| self.data_root.clone());
        if let Some(root) = root {
            a.push("--data-root".into());
            a.push(root.to_string_lossy().into_owned());
        }
        a
    }
}

impl ConfigProvider for PythonBridge {
    fn engine_config(&self, options: &Value) -> Result<Value, LaunchError> {
        let mut cmd = Command::new(&self.command[0]);
        if self.embedded {
            crate::workspace::configure_embedded(&mut cmd);
        }
        cmd.args(&self.command[1..]).args(self.args(options));
        if let Some(dir) = &self.workdir {
            cmd.current_dir(dir);
        }
        let out = cmd.output().map_err(|e| {
            LaunchError::new(
                format!("the configuration bridge could not start: {e}"),
                None,
            )
        })?;
        let stdout = String::from_utf8_lossy(&out.stdout);
        if out.status.success() {
            return serde_json::from_str::<Value>(stdout.trim()).map_err(|e| {
                LaunchError::new(
                    format!("the configuration bridge printed no JSON: {e}"),
                    None,
                )
            });
        }
        // exit code != 0: `{"error":{"option":..,"message":..}}` on stdout (contract section 2)
        if let Ok(v) = serde_json::from_str::<Value>(stdout.trim()) {
            if let Some(err) = v.get("error") {
                let message = err
                    .get("message")
                    .and_then(Value::as_str)
                    .unwrap_or("invalid option");
                return Err(LaunchError::new(
                    message,
                    err.get("option").and_then(Value::as_str),
                ));
            }
        }
        let tail: String = String::from_utf8_lossy(&out.stderr)
            .lines()
            .last()
            .unwrap_or("")
            .to_string();
        Err(LaunchError::new(
            format!("the configuration bridge failed ({}): {tail}", out.status),
            None,
        ))
    }
}

/// The configuration bridge of the application: each launch runs the `malariasim` of the workspace as it is now (the
/// workspace can change while the app runs, plan mal-ui-datos decision 1).
pub struct WorkspaceBridge {
    pub workspace: Arc<WorkspaceState>,
}

impl ConfigProvider for WorkspaceBridge {
    fn engine_config(&self, options: &Value) -> Result<Value, LaunchError> {
        let resolved = self
            .workspace
            .resolve()
            .map_err(|reason| LaunchError::new(reason, None))?;
        // The data the Data screen prepares live in the data root of the workspace or of the application: that is where
        // the simulation reads them, unless the environment says otherwise (DA12). The form's own data root still wins.
        let data_root = self.workspace.data_root();
        PythonBridge {
            command: resolved.command,
            data_root,
            workdir: self.workspace.workdir(),
            embedded: resolved.source == crate::workspace::Source::Embedded,
        }
        .engine_config(options)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bridge_flags_are_only_those_of_malariasim_abm() {
        let b = PythonBridge {
            command: vec!["malariasim".into()],
            data_root: None,
            workdir: None,
            embedded: false,
        };
        let a = b.args(&json!({"region":"accra-coastal-test","seed":1,"days":30,"threads":1,"population_limit":50,"n_rollouts":1}));
        assert!(
            a.windows(2).any(|w| w[0] == "--threads" && w[1] == "1"),
            "{a:?}"
        );
        assert!(
            a.windows(2)
                .any(|w| w[0] == "--population-limit" && w[1] == "50"),
            "{a:?}"
        );
        assert!(!a.iter().any(|x| x == "--n-rollouts"), "{a:?}");
        assert!(
            a.contains(&"--print-engine-config".to_string()) && a.contains(&"--aoi".to_string())
        );
    }

    #[test]
    fn threads_and_population_limit_are_flags_of_abm_with_their_values() {
        let a = PythonBridge {
            command: vec!["malariasim".into()],
            data_root: None,
            workdir: None,
            embedded: false,
        }
        .args(&json!({"region": "ghana", "threads": 4, "population_limit": 0}));
        assert!(
            a.windows(2).any(|w| w[0] == "--threads" && w[1] == "4"),
            "{a:?}"
        );
        assert!(
            a.windows(2)
                .any(|w| w[0] == "--population-limit" && w[1] == "0"),
            "{a:?}"
        );
    }
}

#[cfg(test)]
mod live_flags_tests {
    use super::*;

    fn bridge(data_root: Option<&str>) -> PythonBridge {
        PythonBridge {
            command: vec!["malariasim".into()],
            data_root: data_root.map(PathBuf::from),
            workdir: None,
            embedded: false,
        }
    }

    /// The pairs `--flag value` (and the switches) of an argument list, for assertions on one flag at a time.
    fn value_of(args: &[String], flag: &str) -> Option<String> {
        let i = args.iter().position(|a| a == flag)?;
        args.get(i + 1).cloned()
    }

    #[test]
    fn every_live_option_reaches_the_command_line_with_its_value() {
        let o = json!({
            "region": "accra-coastal-test", "year": 2025, "month": 3, "seed": 7, "days": 40,
            "snapshot_every": 2, "bbox": "-0.3,5.5,-0.1,5.7", "scenario": "E01", "seeding_mode": "explicit",
            "seed_adults_per_patch": 12, "seed_immatures_per_patch": 90, "host_seeding_radius_km": 2.5,
            "n_detections": 4, "n_adults_per_detection": 60, "n_larvae_per_detection": 20,
            "detection_points": "5.6,-0.18;5.61,-0.19", "detection_radius_km": 3, "enable_transmission": true,
            "transmission_snapshot_every": 5, "human_seeding_mode": "uniform-legacy", "human_outbreak_day": 60,
            "human_outbreak_foci": 2, "human_outbreak_cases": 20.5, "human_min_cell_pop": 40,
            "human_foci_coords": "3,4:10", "human_cluster_radius_km": 1.5, "human_outbreak_min_density": 0.2,
            "human_cluster_max_core_pop": 300, "initial_human_prevalence": 0.1, "initial_vector_infected_frac": 0.05,
            "beta_hv": 0.5, "beta_vh": 0.25, "human_incubation_days": 12, "human_infectious_days": 200,
            "enable_immunity": true, "immunity_duration_days": 180,
        });
        let a = bridge(None).args(&o);
        assert_eq!(value_of(&a, "--aoi").as_deref(), Some("accra-coastal-test"));
        assert_eq!(value_of(&a, "--seeding-mode").as_deref(), Some("explicit"));
        assert_eq!(value_of(&a, "--bbox").as_deref(), Some("-0.3,5.5,-0.1,5.7"));
        assert_eq!(value_of(&a, "--scenario").as_deref(), Some("E01"));
        assert_eq!(
            value_of(&a, "--human-outbreak-cases").as_deref(),
            Some("20.5")
        );
        assert_eq!(
            value_of(&a, "--initial-vector-infected-frac").as_deref(),
            Some("0.05")
        );
        assert_eq!(
            value_of(&a, "--human-foci-coords").as_deref(),
            Some("3,4:10")
        );
        assert_eq!(
            value_of(&a, "--immunity-duration-days").as_deref(),
            Some("180")
        );
        assert!(
            a.contains(&"--enable-transmission".to_string())
                && a.contains(&"--enable-immunity".to_string())
        );
        // every key of LIVE_FLAGS that the test sends is passed, once
        for (key, flag, kind) in LIVE_FLAGS {
            if *kind == Kind::Value && o.get(*key).is_some() {
                assert_eq!(
                    a.iter().filter(|x| *x == &format!("--{flag}")).count(),
                    1,
                    "{key}"
                );
            }
        }
    }

    #[test]
    fn blank_values_and_switches_that_are_off_are_not_passed() {
        let o = json!({"region": "ghana", "bbox": "", "scenario": "", "human_foci_coords": "", "detection_points": "",
                       "enable_transmission": false, "enable_immunity": false, "initial_human_prevalence": "  "});
        let a = bridge(None).args(&o);
        for flag in [
            "--bbox",
            "--scenario",
            "--human-foci-coords",
            "--detection-points",
            "--enable-transmission",
            "--enable-immunity",
            "--initial-human-prevalence",
            "--data-root",
        ] {
            assert!(!a.iter().any(|x| x == flag), "{flag} in {a:?}");
        }
    }

    #[test]
    fn the_options_refused_live_are_never_passed() {
        let o = json!({"region": "ghana", "n_rollouts": 1, "gif": false, "gif_every": 1, "gif_fps": 6,
                       "gif_max_width": 1280, "compile": false, "clean": false, "worktree": "", "timeout": "",
                       "cohort_log": "", "output_dir": "runs/abm", "debug": false});
        let a = bridge(None).args(&o);
        for flag in [
            "--n-rollouts",
            "--gif",
            "--gif-every",
            "--compile",
            "--clean",
            "--worktree",
            "--timeout",
            "--cohort-log",
            "--output-dir",
            "--debug",
        ] {
            assert!(!a.iter().any(|x| x == flag), "{flag} in {a:?}");
        }
    }

    #[test]
    fn the_data_root_of_the_form_wins_over_the_environment() {
        let a = bridge(Some("/env/root")).args(&json!({"region": "ghana", "data_root": ""}));
        assert_eq!(value_of(&a, "--data-root").as_deref(), Some("/env/root"));
        let a =
            bridge(Some("/env/root")).args(&json!({"region": "ghana", "data_root": "/form/root"}));
        assert_eq!(value_of(&a, "--data-root").as_deref(), Some("/form/root"));
        let a = bridge(None).args(&json!({"region": "ghana"}));
        assert!(!a.iter().any(|x| x == "--data-root"));
    }

    #[test]
    fn a_refused_option_names_itself_and_a_default_is_accepted() {
        let d = json!({"region": "ghana", "n_rollouts": 1, "gif": false, "gif_every": 1, "gif_fps": 6,
                       "gif_max_width": 1280, "compile": false, "clean": false, "worktree": "", "timeout": "",
                       "cohort_log": "", "output_dir": "runs/abm", "debug": false});
        assert_eq!(refused_live(&d), None);
        let cases = [
            (json!({"n_rollouts": 3}), "rollouts"),
            (json!({"gif": true}), "gif"),
            (json!({"gif": "runs/x.gif"}), "gif"),
            (json!({"compile": true}), "compile"),
            (json!({"clean": true}), "clean"),
            (json!({"worktree": "wt"}), "worktree"),
            (json!({"timeout": 30}), "timeout"),
            (json!({"cohort_log": "c.json"}), "cohort log"),
            (json!({"output_dir": "elsewhere"}), "output dir"),
            (json!({"gif_every": 2}), "gif every"),
            (json!({"gif_fps": 12}), "gif fps"),
            (json!({"gif_max_width": 640}), "gif max width"),
            (json!({"debug": true}), "debug"),
        ];
        for (change, option) in cases {
            let mut o = d.clone();
            for (k, v) in change.as_object().unwrap() {
                o[k] = v.clone();
            }
            let e = refused_live(&o).unwrap_or_else(|| panic!("{option} accepted: {o}"));
            assert_eq!(e.option.as_deref(), Some(option), "{o}");
            assert!(
                e.reason.contains(option) || option == "rollouts" || option == "gif",
                "{}",
                e.reason
            );
        }
    }
}

/// For tests: a fixed configuration read from a JSON file (the options only matter to the caller).
pub struct FixtureConfig {
    pub config: Value,
}

impl FixtureConfig {
    pub fn from_file(path: &std::path::Path) -> Result<Self, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
        Ok(FixtureConfig {
            config: serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?,
        })
    }
}

impl ConfigProvider for FixtureConfig {
    fn engine_config(&self, options: &Value) -> Result<Value, LaunchError> {
        // A fixture knows one region: another one is an invalid option, as the real bridge would say.
        if let (Some(asked), Some(have)) = (
            options.get("region").and_then(Value::as_str),
            self.config.get("aoi").and_then(Value::as_str),
        ) {
            if asked != have {
                return Err(LaunchError::new(
                    format!("unknown region '{asked}'"),
                    Some("region"),
                ));
            }
        }
        // the two engine keys of the form, as the real command sets them (threads; population_limit 0 = no limit)
        let mut config = self.config.clone();
        if let Some(t) = options.get("threads").and_then(Value::as_i64) {
            config["threads"] = json!(t);
        }
        if let Some(limit) = options
            .get("population_limit")
            .and_then(Value::as_i64)
            .filter(|l| *l > 0)
        {
            config["max_population"] = json!(limit);
        }
        Ok(config)
    }
}
