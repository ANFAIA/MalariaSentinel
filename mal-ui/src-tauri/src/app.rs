// SPDX-License-Identifier: MIT
//! The Tauri layer (contract section 3): commands `launch`, `continue_run`, `pause`, `get_state`, `close`,
//! `initial_options`, and the `sim-update` event. All the logic is in `backend`.

use crate::abi::{self, library_file_name, library_path};
use crate::backend::Backend;
use crate::config::WorkspaceBridge;
use crate::data_jobs::{self, DataJobs, Step};
use crate::workspace::{self, WorkspaceState};
use crate::launch_args::{self, OPTIONS_ENV};
use crate::scenario_jobs::{self, ScenarioJobs};
use serde_json::{json, Value};
use std::path::Path;
use std::sync::Arc;
use tauri::{Emitter, Manager, RunEvent, WindowEvent};

/// Points the engine at the files packaged with the app (the `engine` folder of the resources), unless the user set
/// the variable: the model constants, the lists of constants, and the GDAL and PROJ data.
fn use_packaged_engine(dir: &Path) {
    let files = [
        ("MAL_MODEL_CONSTANTS", "model_constants.yaml"),
        ("MAL_ABM_CONSTANTS_DIR", "constants"),
        ("GDAL_DATA", "gdal-data"),
        ("PROJ_DATA", "proj-data"),
        ("PROJ_LIB", "proj-data"),
    ];
    for (var, name) in files {
        let path = dir.join(name);
        if std::env::var_os(var).is_none() && path.exists() {
            std::env::set_var(var, path);
        }
    }
}

/// Commands run on Tauri's async pool, not on the main thread: `launch` blocks for the whole creation of the engine.
#[tauri::command(async)]
fn launch(state: tauri::State<'_, Arc<Backend>>, options: Value) -> Value {
    state.launch(options)
}

#[tauri::command(async)]
fn continue_run(state: tauri::State<'_, Arc<Backend>>, until: Option<i64>) -> Value {
    state.continue_run(until)
}

#[tauri::command(async)]
fn pause(state: tauri::State<'_, Arc<Backend>>) -> Value {
    state.pause()
}

/// `set_view {rows, cols}`: inclusive ranges of the view (contract section 3).
#[tauri::command(async)]
fn set_view(state: tauri::State<'_, Arc<Backend>>, rows: [i64; 2], cols: [i64; 2]) -> Value {
    state.set_view(rows, cols)
}

#[tauri::command(async)]
fn get_state(state: tauri::State<'_, Arc<Backend>>) -> Value {
    state.get_state()
}

#[tauri::command(async)]
fn close(state: tauri::State<'_, Arc<Backend>>) -> Value {
    state.close()
}

/// Edit tools (contract section 3): an accepted change is in the `changes` of `get_state`.
#[tauri::command(async)]
fn set_constant(state: tauri::State<'_, Arc<Backend>>, path: String, value: Value) -> Value {
    state.set_constant(&path, value)
}

#[tauri::command(async)]
fn add_mosquitoes(
    state: tauri::State<'_, Arc<Backend>>,
    cell: (i64, i64),
    positions: Vec<(f64, f64)>,
    sex: String,
) -> Value {
    state.add_mosquitoes(cell, &positions, &sex)
}

#[tauri::command(async)]
fn add_pools(
    state: tauri::State<'_, Arc<Backend>>,
    cell: (i64, i64),
    positions: Vec<(f64, f64)>,
) -> Value {
    state.add_pools(cell, &positions)
}

#[tauri::command(async)]
fn remove_individual(state: tauri::State<'_, Arc<Backend>>, kind: String, id: i64) -> Value {
    state.remove_individual(&kind, id)
}

#[tauri::command(async)]
fn edit_individual(
    state: tauri::State<'_, Arc<Backend>>,
    kind: String,
    id: i64,
    changes: Value,
) -> Value {
    state.edit_individual(&kind, id, &changes)
}

/// `read_constants {}`: every constant of the engine, with its value and why an edit is refused now (contract section 3).
#[tauri::command(async)]
fn read_constants(state: tauri::State<'_, Arc<Backend>>) -> Value {
    state.read_constants()
}

/// `initial_options`: the launch options given to the app at start, `{ok, options}` with `options` null when none
/// (contract section 3). The window fills its form with them; it does not launch.
#[tauri::command]
fn initial_options() -> Value {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let env = std::env::var(OPTIONS_ENV).ok();
    match launch_args::initial_options(&args, env.as_deref()) {
        Ok(options) => json!({ "ok": true, "options": options }),
        Err(reason) => json!({ "ok": false, "reason": reason }),
    }
}

/// `data_workspace {}`: `{workspace, source, candidate, error}`: the saved workspace (when valid), where `malariasim`
/// comes from now, a suggested candidate, and why the saved one is not valid (plan mal-ui-datos, DA10, DA11).
#[tauri::command]
fn data_workspace(state: tauri::State<'_, Arc<WorkspaceState>>) -> Value {
    let mut v = state.describe();
    if let Some(o) = v.as_object_mut() {
        o.insert("ok".into(), json!(true));
    }
    v
}

/// `data_set_workspace {path}`: validates and saves the folder; a refusal names what is missing (`option: workspace`).
#[tauri::command]
fn data_set_workspace(state: tauri::State<'_, Arc<WorkspaceState>>, path: String) -> Value {
    match state.set(Path::new(path.trim())) {
        Ok(ws) => json!({ "ok": true, "workspace": ws.to_string_lossy() }),
        Err(reason) => json!({ "ok": false, "reason": reason, "option": "workspace" }),
    }
}

/// `data_prepare {options}`: download, then ingest, with the options given (blank = the defaults of the command line).
#[tauri::command]
fn data_prepare(state: tauri::State<'_, Arc<DataJobs>>, options: Value) -> Value {
    state.start(&[Step::Download, Step::Ingest], &options)
}

#[tauri::command]
fn data_download(state: tauri::State<'_, Arc<DataJobs>>, options: Value) -> Value {
    state.start(&[Step::Download], &options)
}

#[tauri::command]
fn data_ingest(state: tauri::State<'_, Arc<DataJobs>>, options: Value) -> Value {
    state.start(&[Step::Ingest], &options)
}

#[tauri::command]
fn data_stop(state: tauri::State<'_, Arc<DataJobs>>) -> Value {
    state.stop()
}

#[tauri::command]
fn data_state(state: tauri::State<'_, Arc<DataJobs>>) -> Value {
    state.state()
}

/// `data_years {region}`: the default of the years field for the region, `{ok, years, source}` (`manifest`: the years the
/// region's manifest registers; `previous-year`: the year before the current one). The screen fills the field with it.
#[tauri::command]
fn data_years(state: tauri::State<'_, Arc<DataJobs>>, region: String) -> Value {
    state.years_default(region.trim())
}

/// `scenario_run_available {}`: `{ok, available, reason?}`: whether a scenario run can start (plan mal-ui-escenarios, sec. 9).
#[tauri::command]
fn scenario_run_available(state: tauri::State<'_, Arc<ScenarioJobs>>) -> Value {
    state.available()
}

/// `scenario_run {id}`: starts the run of one scenario; the outcome comes as the `scenario-run` event.
#[tauri::command]
fn scenario_run(state: tauri::State<'_, Arc<ScenarioJobs>>, id: String) -> Value {
    state.start(&id)
}

/// `scenario_overlay {}`: `{ok, report, recordings}`: the report of the last run (null when none) and the recorded ids.
#[tauri::command]
fn scenario_overlay(state: tauri::State<'_, Arc<ScenarioJobs>>) -> Value {
    state.overlay()
}

/// `scenario_overlay_recording {id}`: `{ok, recording}`: the recording of the id from the overlay (null when none).
#[tauri::command]
fn scenario_overlay_recording(state: tauri::State<'_, Arc<ScenarioJobs>>, id: String) -> Value {
    state.overlay_recording(&id)
}

pub fn run(context: tauri::Context<tauri::Wry>) {
    let app = tauri::Builder::default()
        .setup(|app| {
            let handle = app.handle().clone();
            let emit = Arc::new(move |payload: Value| {
                let _ = handle.emit("sim-update", payload);
            });
            // A packaged app finds its engine in the resources; a checkout (`cargo run`, run-app.sh) has none there.
            let packaged = app
                .path()
                .resource_dir()
                .ok()
                .map(|dir| dir.join("engine"))
                .filter(|dir| dir.join(library_file_name()).exists());
            if let Some(dir) = &packaged {
                use_packaged_engine(dir);
            }
            // The workspace (plan mal-ui-datos, phase 1): the setting lives in the configuration folder of the app.
            let config_dir = app
                .path()
                .app_config_dir()
                .unwrap_or_else(|_| std::env::temp_dir().join("malariasentinel"));
            // The embedded Python of the bundle (resources/python) and the folder of the app's own data: the data root of
            // an installed app is `<app data>/data`, since the bundle is read-only (mal-ui/README.md, section Release).
            let app_dir = app
                .path()
                .app_data_dir()
                .unwrap_or_else(|_| std::env::temp_dir().join("malariasentinel-data"));
            // the jobs and the bridge run in this folder: it must exist before the first launch (a first start has none)
            let _ = std::fs::create_dir_all(&app_dir);
            let scenario_overlay = app_dir.join("scenarios");
            let embedded = app
                .path()
                .resource_dir()
                .ok()
                .map(|dir| dir.join(workspace::EMBEDDED_DIR));
            let workspace = Arc::new(
                WorkspaceState::new(
                    &config_dir,
                    std::env::var("MAL_UI_MALARIASIM").ok(),
                    workspace::path_dirs(),
                    workspace::candidate_starts(),
                )
                .with_embedded(embedded, app_dir),
            );
            // The engine's constants: the bundle's copy, else the workspace's (unless the user set the variable).
            if std::env::var_os("MAL_MODEL_CONSTANTS").is_none() {
                if let Some(p) = abi::model_constants_path(packaged.as_deref(), workspace.workspace().as_deref()) {
                    std::env::set_var("MAL_MODEL_CONSTANTS", p);
                }
            }
            let data_emit = {
                let handle = app.handle().clone();
                Arc::new(move |payload: Value| {
                    let _ = handle.emit(data_jobs::EVENT, payload);
                }) as data_jobs::Emit
            };
            app.manage(Arc::new(DataJobs::new(Arc::clone(&workspace), data_emit)));
            let scenario_emit = {
                let handle = app.handle().clone();
                Arc::new(move |payload: Value| {
                    let _ = handle.emit(scenario_jobs::EVENT, payload);
                }) as data_jobs::Emit
            };
            app.manage(Arc::new(ScenarioJobs::new(Arc::clone(&workspace), scenario_overlay, scenario_emit)));
            let backend = Backend::new(
                Arc::new(WorkspaceBridge {
                    workspace: Arc::clone(&workspace),
                }),
                library_path(packaged.as_deref()),
                emit,
            );
            app.manage(workspace);
            app.manage(Arc::new(backend));
            Ok(())
        })
        .on_window_event(|window, event| {
            // The window closes only after the advance has stopped and the engine is released. `close` stops the advance
            // (stop_now), waits for its thread at most CLOSE_WAIT, then releases the engine. The window is not kept open
            // (no prevent_close): when its last window closes, Tauri exits and the process ends.
            if let WindowEvent::CloseRequested { .. } = event {
                eprintln!("mal-ui: window close requested");
                if let Some(b) = window.app_handle().try_state::<Arc<Backend>>() {
                    b.close();
                }
                eprintln!("mal-ui: advance stopped, engine released; the window closes");
            }
        })
        .invoke_handler(tauri::generate_handler![
            launch,
            continue_run,
            pause,
            set_view,
            get_state,
            close,
            set_constant,
            add_mosquitoes,
            add_pools,
            remove_individual,
            edit_individual,
            read_constants,
            initial_options,
            data_workspace,
            data_set_workspace,
            data_prepare,
            data_download,
            data_ingest,
            data_stop,
            data_state,
            data_years,
            scenario_run_available,
            scenario_run,
            scenario_overlay,
            scenario_overlay_recording
        ])
        .build(context)
        .expect("error while building the tauri application");
    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(b) = handle.try_state::<Arc<Backend>>() {
                b.close();
            }
        }
    });
}
