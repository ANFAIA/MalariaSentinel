// SPDX-License-Identifier: MIT
#![recursion_limit = "256"] // the options of the form are one `json!` object
//! The configuration bridge against the REAL command line: every live option the form sends is accepted by
//! `malariasim abm --print-engine-config`, and an invalid one is named back. Needs `MAL_UI_MALARIASIM` (the command)
//! and `MAL_UI_DATA_ROOT` (the data with the accra-coastal-test manifest); without them the test says so and passes.

use mal_ui_lib::config::{ConfigProvider, LaunchError, PythonBridge};
use serde_json::{json, Value};
use std::path::PathBuf;

fn real_bridge() -> Option<PythonBridge> {
    let command = std::env::var("MAL_UI_MALARIASIM").ok()?;
    Some(PythonBridge {
        command: command.split_whitespace().map(str::to_string).collect(),
        data_root: std::env::var_os("MAL_UI_DATA_ROOT").map(PathBuf::from),
        workdir: None,
        embedded: false,
    })
}

/// Every live option of the form, at a value the command line must take (the defaults plus some changes).
fn live_options() -> Value {
    json!({
        "region": "accra-coastal-test", "year": 2024, "month": 1, "seed": 20261117, "days": 30, "threads": 1,
        "population_limit": 0, "snapshot_every": 1, "bbox": "", "scenario": "", "data_root": "",
        "seeding_mode": "random-viable", "seed_adults_per_patch": 30, "seed_immatures_per_patch": 270,
        "host_seeding_radius_km": 5.0, "n_detections": 3, "n_adults_per_detection": 50, "n_larvae_per_detection": 30,
        "detection_points": "", "detection_radius_km": 5.0, "enable_transmission": true,
        "transmission_snapshot_every": 0, "human_seeding_mode": "random-viable", "human_outbreak_day": 0,
        "human_outbreak_foci": 3, "human_outbreak_cases": 50.0, "human_min_cell_pop": 50.0, "human_foci_coords": "",
        "human_cluster_radius_km": 0.0, "human_outbreak_min_density": 0.0, "human_cluster_max_core_pop": 0.0,
        "initial_human_prevalence": 0.1, "initial_vector_infected_frac": 0.05, "beta_hv": 0.5, "beta_vh": 0.25,
        "human_incubation_days": 12, "human_infectious_days": 200, "enable_immunity": true,
        "immunity_duration_days": 180, "n_rollouts": 1, "gif": false, "gif_every": 1, "gif_fps": 6,
        "gif_max_width": 1280, "compile": false, "clean": false, "worktree": "", "timeout": "",
        "cohort_log": "", "output_dir": "runs/abm", "debug": false,
    })
}

#[test]
fn the_command_line_takes_every_live_option_the_form_sends() {
    let Some(bridge) = real_bridge() else {
        eprintln!("skipped: MAL_UI_MALARIASIM is not set");
        return;
    };
    let config = bridge
        .engine_config(&live_options())
        .expect("the command line takes every live option");
    assert_eq!(config["threads"], 1);
    assert_eq!(config["aoi"], "accra-coastal-test");
    assert_eq!(config["days"], 30);
}

#[test]
fn the_command_line_names_an_invalid_live_option_back() {
    let Some(bridge) = real_bridge() else {
        eprintln!("skipped: MAL_UI_MALARIASIM is not set");
        return;
    };
    let mut o = live_options();
    o["seeding_mode"] = json!("banana");
    let e: LaunchError = bridge
        .engine_config(&o)
        .expect_err("an unknown seeding mode is refused");
    assert_eq!(e.option.as_deref(), Some("seeding mode"));
}
