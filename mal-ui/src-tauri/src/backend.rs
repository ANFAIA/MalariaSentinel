// SPDX-License-Identifier: MIT
//! The state machine and the day-by-day loop of the live simulation (contract sections 1 and 3).
//!
//! `Backend` knows nothing of Tauri: it publishes `sim-update` payloads through an `emit` callback, so the same
//! code runs inside the window (`app.rs`) and in the headless binary `sim_host`.
//!
//! States: none | idle | running | pausing | paused | finished | failed. One simulation at a time. While running, a
//! worker thread calls `run_until(day+1)` once per iteration, reads the summary and the density grid and publishes;
//! a pause or a close is honoured at the next day boundary (one day at most).

use crate::abi::{AbiError, Api, Engine};
use crate::config::{refused_live, ConfigProvider, LaunchError};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::sync::{Arc, Condvar, Mutex, MutexGuard};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

pub const R_ACTIVE: &str = "a simulation is already active";
pub const R_PASSED: &str = "the day has passed";
pub const R_POPULATION: &str = "population limit exceeded";
pub const R_PEOPLE: &str = "people cannot be removed";
pub const R_OUTSIDE: &str = "position outside the cell";

/// The longest `close` waits for the advance to end after asking it to stop (a day of computation at most).
pub const CLOSE_WAIT: Duration = Duration::from_secs(5);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum State {
    None,
    Idle,
    Running,
    Pausing,
    Paused,
    Finished,
    Failed,
}

impl State {
    pub fn as_str(self) -> &'static str {
        match self {
            State::None => "none",
            State::Idle => "idle",
            State::Running => "running",
            State::Pausing => "pausing",
            State::Paused => "paused",
            State::Finished => "finished",
            State::Failed => "failed",
        }
    }
}

type Emit = Arc<dyn Fn(Value) + Send + Sync>;

struct Core {
    state: State,
    day: i64,
    days_total: i64,
    options: Value,
    summary: Option<Value>,
    /// The summary of every completed day (day 1 on), in order: the population and weather series and the
    /// transmission series of the page (contract section 3, `history`). Cleared by a new launch.
    history: Vec<Value>,
    map: Option<Value>,
    /// The view (inclusive ranges `[r0, r1, c0, c1]`, clipped to the grid when read); None = the whole territory.
    view: Option<[i64; 4]>,
    /// The individuals of the one cell in view, read at the last day boundary (or by `set_view`); None otherwise.
    individuals: Option<Value>,
    failed_day: Option<i64>,
    reason: Option<String>,
    /// Metres of a cell (the engine configuration's `resolution_m`): a position is cell fraction * this.
    cell_size_m: f64,
    /// The accepted changes of this simulation, in order: {day, kind, target?, value} (contract section 3).
    changes: Vec<Value>,
    engine: Option<Arc<Engine>>,
    pause_requested: bool,
    closing: bool,
    launching: bool,
    worker: Option<JoinHandle<()>>,
}

impl Core {
    fn new() -> Self {
        Core {
            state: State::None,
            day: 0,
            days_total: 0,
            options: json!({}),
            summary: None,
            history: Vec::new(),
            map: None,
            view: None,
            individuals: None,
            failed_day: None,
            reason: None,
            cell_size_m: 0.0,
            changes: Vec::new(),
            engine: None,
            pause_requested: false,
            closing: false,
            launching: false,
            worker: None,
        }
    }

    /// `get_state` of contract section 3.
    fn state_json(&self) -> Value {
        let mut v = json!({"ok": true, "state": self.state.as_str(), "day": self.day, "days_total": self.days_total,
                           "options": self.options});
        if let Some(s) = &self.summary {
            v["summary"] = s.clone();
        }
        v["history"] = json!(self.history);
        if let Some(d) = self.failed_day {
            v["failed_day"] = json!(d);
        }
        if let Some(r) = &self.reason {
            v["reason"] = json!(r);
        }
        v["changes"] = json!(self.changes);
        v
    }

    /// The inclusive bounds of the view, clipped to the grid (`lo > hi` when the view holds no cell).
    fn bounds(&self) -> Option<[i64; 4]> {
        let map = self.map.as_ref()?;
        let rows = map.get("rows")?.as_i64()?;
        let cols = map.get("cols")?.as_i64()?;
        let [r0, r1, c0, c1] = self.view.unwrap_or([0, rows - 1, 0, cols - 1]);
        Some([r0.max(0), r1.min(rows - 1), c0.max(0), c1.min(cols - 1)])
    }

    /// The cell in view when the view holds exactly one cell (then individuals are read, not aggregates).
    fn single_cell(&self) -> Option<(i64, i64)> {
        let [r0, r1, c0, c1] = self.bounds()?;
        (r0 == r1 && c0 == c1).then_some((r0, c0))
    }

    /// The map of the view: every cell of the bounds, with its adults (0 when the engine lists none for it: the density
    /// grid lists only the cells with adults). Contract section 3, `map`.
    fn visible_map(&self) -> Value {
        let (Some(map), Some([r0, r1, c0, c1])) = (&self.map, self.bounds()) else {
            return self.map.clone().unwrap_or(Value::Null);
        };
        let listed: HashMap<(i64, i64), Value> = map
            .get("cells")
            .and_then(Value::as_array)
            .map(|a| {
                a.iter()
                    .filter_map(|c| Some(((c["row"].as_i64()?, c["col"].as_i64()?), c["adults"].clone())))
                    .collect()
            })
            .unwrap_or_default();
        let mut cells = Vec::new();
        for row in r0..=r1 {
            for col in c0..=c1 {
                let adults = listed.get(&(row, col)).cloned().unwrap_or(json!(0));
                cells.push(json!({"row": row, "col": col, "adults": adults}));
            }
        }
        json!({"rows": map["rows"], "cols": map["cols"], "cells": cells})
    }

    /// The `sim-update` event: state, day, days_total, summary, map (+ failed_day / reason when failed).
    fn update_json(&self) -> Value {
        let mut v = json!({"state": self.state.as_str(), "day": self.day, "days_total": self.days_total,
                           "summary": self.summary.clone().unwrap_or(Value::Null),
                           "history": self.history,
                           "map": self.visible_map(),
                           "individuals": self.individuals.clone().unwrap_or(Value::Null)});
        if let Some(d) = self.failed_day {
            v["failed_day"] = json!(d);
        }
        if let Some(r) = &self.reason {
            v["reason"] = json!(r);
        }
        v
    }
}

struct Shared {
    core: Mutex<Core>,
    changed: Condvar,
    provider: Arc<dyn ConfigProvider>,
    library: std::path::PathBuf,
    api: Mutex<Option<Arc<Api>>>,
    emit: Emit,
}

impl Shared {
    fn lock(&self) -> MutexGuard<'_, Core> {
        self.core.lock().unwrap_or_else(|p| p.into_inner())
    }

    /// Publishes the current snapshot (under the lock, so events keep the order of the transitions) and wakes waiters.
    fn publish(&self, core: &Core) {
        (self.emit)(core.update_json());
        self.changed.notify_all();
    }

    fn api(&self) -> Result<Arc<Api>, AbiError> {
        let mut slot = self.api.lock().unwrap_or_else(|p| p.into_inner());
        if slot.is_none() {
            *slot = Some(Api::load(&self.library)?);
        }
        Ok(Arc::clone(slot.as_ref().unwrap()))
    }
}

fn err_json(reason: &str, option: Option<&str>) -> Value {
    let mut v = json!({"ok": false, "reason": reason});
    if let Some(o) = option {
        v["option"] = json!(o);
    }
    v
}

fn launch_err(e: LaunchError) -> Value {
    err_json(&e.reason, e.option.as_deref())
}

/// The engine key a refusal of the engine names (`config: 'seed' = -1 is out of range ...`), or None. The key is an
/// option of the form (`optionLabel` in the frontend turns it into its label), so the field of the refusal is marked.
fn engine_option(message: &str) -> Option<&str> {
    let rest = message.split("config: '").nth(1)?;
    let key = rest.split('\'').next()?;
    (!key.is_empty() && key.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')).then_some(key)
}

/// The full map `{rows, cols, cells:[{row,col,adults}]}` from `grid_shape` and `read_density_grid`.
fn read_map(engine: &Engine) -> Result<Value, AbiError> {
    let shape = engine.call("grid_shape", &json!({}))?;
    let grid = engine.call("read_density_grid", &json!({}))?;
    let cells: Vec<Value> = grid
        .as_array()
        .map(|a| {
            a.iter()
                .filter_map(|t| {
                    let t = t.as_array()?;
                    Some(json!({"row": t.first()?, "col": t.get(1)?, "adults": t.get(2)?}))
                })
                .collect()
        })
        .unwrap_or_default();
    Ok(json!({"rows": shape.get(0).cloned().unwrap_or(json!(0)), "cols": shape.get(1).cloned().unwrap_or(json!(0)),
              "cells": cells}))
}

/// The domain phrase of a refused edit (contract section 3); the engine's own words only when no phrase fits.
fn edit_reason(e: &AbiError) -> String {
    match e.token.as_str() {
        "POPULATION_MAX" => R_POPULATION.to_string(),
        "REMOVE_NOT_SUPPORTED" => R_PEOPLE.to_string(),
        "OUT_OF_MAP" => R_OUTSIDE.to_string(),
        "WRONG_VALUE" | "WRONG_TYPE" => format!("the value is not valid: {}", e.message),
        "READ_ONLY" => format!("the constant cannot be changed now: {}", e.message),
        _ if !e.message.is_empty() => e.message.clone(),
        _ => "the engine refused the change".to_string(),
    }
}

/// One mosquito as the contract lists it (`age` is the age in days; `position` is [x, y] in metres).
fn mosquito_entry(m: &Value) -> Value {
    json!({"id": m["id"], "sex": m["sex"], "age": m["age_days"], "gonotrophic_state": m["gonotrophic_state"],
           "infection_state": m["infection_state"], "position": [m["pos_x_m"], m["pos_y_m"]], "cell": m["cell"]})
}

/// The individuals of one cell: its adult mosquitoes, its people and its breeding pools (`read_in_cells`).
fn read_individuals(engine: &Engine, cell: (i64, i64)) -> Result<Value, AbiError> {
    let cells = json!([[cell.0, cell.1]]);
    let read = |kind: &str| -> Result<Vec<Value>, AbiError> {
        let found = engine.call("read_in_cells", &json!({"kind": kind, "cells": cells}))?;
        Ok(found.as_array().cloned().unwrap_or_default())
    };
    let mosquitoes: Vec<Value> = read("mosquito")?.iter().map(mosquito_entry).collect();
    let people: Vec<Value> = read("persona")?
        .iter()
        .map(|p| json!({"id": p["id"], "cell": p["cell"], "state": contract_state(p["state"].as_str().unwrap_or(""))}))
        .collect();
    let pools: Vec<Value> = read("charca")?
        .iter()
        .map(|p| json!({"id": p["id"], "cell": p["cell"], "habitat": p["habitat"], "wet": p["wet"],
                        "eggs": p["eggs"], "larvae": p["larvae"], "pupae": p["pupae"]}))
        .collect();
    Ok(json!({"cell": [cell.0, cell.1], "mosquitoes": mosquitoes, "people": people, "pools": pools}))
}

/// The engine's name of a kind the page lists (contract section 4): the engine calls a person `persona`, a pool `charca`.
fn engine_kind(kind: &str) -> Option<&'static str> {
    match kind {
        "mosquito" => Some("mosquito"),
        "person" => Some("persona"),
        "pool" => Some("charca"),
        _ => None,
    }
}

/// The engine's name of a person state (the engine speaks Spanish; the contract speaks English).
fn engine_state(state: &str) -> Option<&'static str> {
    match state {
        "susceptible" => Some("susceptible"),
        "exposed" => Some("expuesto"),
        "infectious" => Some("infeccioso"),
        "recovered" => Some("recuperado"),
        _ => None,
    }
}

/// The contract's name of an engine person state (the inverse of `engine_state`).
fn contract_state(state: &str) -> &'static str {
    match state {
        "expuesto" => "exposed",
        "infeccioso" => "infectious",
        "recuperado" => "recovered",
        _ => "susceptible",
    }
}

/// Area of a breeding pool added from the page, in m2 (a small open pool; the page has no field for it yet).
const POOL_AREA_M2: f64 = 25.0;

fn reason_of(e: &AbiError) -> String {
    match e.token.as_str() {
        "POPULATION_MAX" => R_POPULATION.to_string(),
        _ => "the engine failed".to_string(),
    }
}

pub struct Backend {
    shared: Arc<Shared>,
}

impl Backend {
    pub fn new(provider: Arc<dyn ConfigProvider>, library: std::path::PathBuf, emit: Emit) -> Self {
        crate::abi::ensure_model_constants();
        Backend {
            shared: Arc::new(Shared {
                core: Mutex::new(Core::new()),
                changed: Condvar::new(),
                provider,
                library,
                api: Mutex::new(None),
                emit,
            }),
        }
    }

    /// `launch {options}` -> `{ok, state:"idle"}` or `{ok:false, reason, option?}`.
    pub fn launch(&self, options: Value) -> Value {
        let s = &self.shared;
        {
            let mut c = s.lock();
            if c.launching || matches!(c.state, State::Idle | State::Running | State::Pausing | State::Paused) {
                return err_json(R_ACTIVE, None);
            }
            if let Some(refused) = refused_live(&options) {
                return launch_err(refused);
            }
            c.launching = true;
        }
        let built = self.build_engine(&options);
        let mut c = s.lock();
        c.launching = false;
        match built {
            Err(e) => {
                s.changed.notify_all();
                launch_err(e)
            }
            Ok((engine, days_total, summary, map, cell_size_m)) => {
                c.engine = Some(Arc::new(engine));
                c.state = State::Idle;
                c.day = 0;
                c.days_total = days_total;
                c.cell_size_m = cell_size_m;
                c.changes = Vec::new();
                c.options = options;
                c.summary = Some(summary);
                c.history.clear();
                c.map = Some(map);
                c.failed_day = None;
                c.reason = None;
                c.pause_requested = false;
                c.closing = false;
                s.publish(&c);
                json!({"ok": true, "state": "idle"})
            }
        }
    }

    fn build_engine(&self, options: &Value) -> Result<(Engine, i64, Value, Value, f64), LaunchError> {
        let s = &self.shared;
        let config = s.provider.engine_config(options)?;
        let cell_size_m = config.get("resolution_m").and_then(Value::as_f64).unwrap_or(0.0);
        let api = s.api().map_err(|e| LaunchError::new(format!("the engine library is not available: {}", e.message), None))?;
        let (engine, made) = Engine::create(&api, &config).map_err(|e| {
            let option = engine_option(&e.message);
            LaunchError::new(format!("the engine could not be created: {}", e.message), option)
        })?;
        let days_total = made
            .get("max_days")
            .and_then(Value::as_i64)
            .or_else(|| options.get("days").and_then(Value::as_i64))
            .unwrap_or(0);
        let read = |e: AbiError| LaunchError::new(format!("the initial state could not be read: {}", e.message), None);
        let summary = engine.call("read_summary", &json!({})).map_err(read)?;
        let map = read_map(&engine).map_err(read)?;
        Ok((engine, days_total, summary, map, cell_size_m))
    }

    /// `continue_run {until?}`.
    pub fn continue_run(&self, until: Option<i64>) -> Value {
        let s = &self.shared;
        let mut c = s.lock();
        match c.state {
            State::Idle | State::Paused => {}
            State::Running | State::Pausing => return err_json("the simulation is already running", None),
            State::Finished => {
                return match until {
                    Some(_) => err_json(R_PASSED, None),
                    None => err_json("the simulation has finished", None),
                }
            }
            State::Failed => return err_json("the simulation has failed", None),
            State::None => return err_json("there is no simulation", None),
        }
        if let Some(n) = until {
            if n <= c.day {
                return err_json(R_PASSED, None);
            }
        }
        let engine = Arc::clone(c.engine.as_ref().expect("an idle or paused simulation has an engine"));
        if let Some(old) = c.worker.take() {
            // the previous worker has published its last state and is leaving: this wait is at most an instant
            drop(c);
            let _ = old.join();
            c = s.lock();
            if !matches!(c.state, State::Idle | State::Paused) {
                return err_json(R_ACTIVE, None);
            }
        }
        c.state = State::Running;
        c.pause_requested = false;
        s.publish(&c);
        let shared = Arc::clone(s);
        c.worker = Some(std::thread::spawn(move || run_loop(shared, engine, until)));
        json!({"ok": true})
    }

    /// `set_view {rows, cols}`: the view as inclusive ranges (clipped to the grid). Every update then carries only the
    /// cells in view; with exactly one cell in view it carries that cell's individuals, read now when the engine is
    /// not advancing (while it advances, the next day boundary carries them).
    pub fn set_view(&self, rows: [i64; 2], cols: [i64; 2]) -> Value {
        let s = &self.shared;
        let (engine, cell, advancing) = {
            let mut c = s.lock();
            c.view = Some([rows[0], rows[1], cols[0], cols[1]]);
            let Some(engine) = c.engine.clone() else { return json!({"ok": true}) };
            let cell = c.single_cell();
            let advancing = matches!(c.state, State::Running | State::Pausing);
            match cell {
                // one cell, not advancing: read first, so that a single update carries the map and the individuals
                Some(cell) if !advancing => (engine, cell, advancing),
                _ => {
                    c.individuals = None;
                    s.publish(&c);
                    return json!({"ok": true});
                }
            }
        };
        let read = read_individuals(&engine, cell);
        let mut c = s.lock();
        if c.single_cell() != Some(cell) || matches!(c.state, State::Running | State::Pausing) || advancing {
            return json!({"ok": true}); // the view or the engine moved on: the newer call or the next day publishes
        }
        c.individuals = read.as_ref().ok().cloned();
        s.publish(&c);
        match read {
            Ok(_) => json!({"ok": true}),
            Err(_) => err_json("the individuals of the cell could not be read", None),
        }
    }

    /// `pause {}`: takes effect at the next day boundary; harmless when not running.
    pub fn pause(&self) -> Value {
        let s = &self.shared;
        let mut c = s.lock();
        if c.state == State::Running {
            c.state = State::Pausing;
            c.pause_requested = true;
            s.publish(&c);
        }
        json!({"ok": true})
    }

    pub fn get_state(&self) -> Value {
        self.shared.lock().state_json()
    }

    /// Blocks until the state (and, if given, a minimum day) is reached, or the timeout passes. Returns `get_state`.
    pub fn wait_for(&self, state: Option<&str>, min_day: Option<i64>, timeout: Duration) -> Value {
        let s = &self.shared;
        let deadline = Instant::now() + timeout;
        let mut c = s.lock();
        loop {
            let ok = state.map_or(true, |st| c.state.as_str() == st) && min_day.map_or(true, |d| c.day >= d);
            let stuck = matches!(c.state, State::Finished | State::Failed | State::None) && state != Some(c.state.as_str());
            let now = Instant::now();
            if ok || stuck || now >= deadline {
                let mut v = c.state_json();
                v["reached"] = json!(ok);
                return v;
            }
            c = s.changed.wait_timeout(c, deadline - now).unwrap_or_else(|p| p.into_inner()).0;
        }
    }

    /// The engine of an idle or paused simulation, and the day it stands at. Edits need that state (L35, A4).
    fn editable(&self) -> Result<(Arc<Engine>, i64), Value> {
        let c = self.shared.lock();
        match c.state {
            State::Idle | State::Paused => {
                let engine = Arc::clone(c.engine.as_ref().expect("an idle or paused simulation has an engine"));
                Ok((engine, c.day))
            }
            State::Running | State::Pausing => Err(err_json("the simulation is running", None)),
            State::Finished => Err(err_json("the simulation has finished", None)),
            State::Failed => Err(err_json("the simulation has failed", None)),
            State::None => Err(err_json("there is no simulation", None)),
        }
    }

    /// Re-reads the summary, the map and (with one cell in view) the individuals after an accepted edit, then publishes
    /// them (`sim-update`).
    fn publish_after_edit(&self, engine: &Engine, change: Value) -> Value {
        let s = &self.shared;
        let cell = s.lock().single_cell();
        let read = engine.call("read_summary", &json!({})).and_then(|sum| {
            let map = read_map(engine)?;
            let individuals = match cell {
                Some(cell) => Some(read_individuals(engine, cell)?),
                None => None,
            };
            Ok((sum, map, individuals))
        });
        let mut c = s.lock();
        if let Ok((sum, map, individuals)) = read {
            c.summary = Some(sum);
            c.map = Some(map);
            c.individuals = individuals;
        }
        c.changes.push(change);
        s.publish(&c);
        json!({"ok": true})
    }

    /// `set_constant {path, value}`: an accepted constant is one entry of the changes, with its day.
    pub fn set_constant(&self, path: &str, value: Value) -> Value {
        let (engine, day) = match self.editable() {
            Ok(v) => v,
            Err(e) => return e,
        };
        match engine.call("change_constant", &json!({"path": path, "value": value})) {
            Err(e) => err_json(&edit_reason(&e), None),
            Ok(_) => self.publish_after_edit(&engine, json!({"day": day, "kind": "constant", "target": path, "value": value})),
        }
    }

    /// `add_mosquitoes {cell:[row,col], positions:[[fx,fy],...], sex}`: one action adds one mosquito per position,
    /// each at the metric position (col + fx, row + fy) of the cell (fractions in [0, 1), fy from the north border).
    /// The positions are checked before anything is added; an engine refusal in the middle keeps the ones before it
    /// (one change of the list, with the number added).
    pub fn add_mosquitoes(&self, cell: (i64, i64), positions: &[(f64, f64)], sex: &str) -> Value {
        let (engine, day) = match self.editable() {
            Ok(v) => v,
            Err(e) => return e,
        };
        if sex != "female" && sex != "male" {
            return err_json("the sex is not valid", Some("sex"));
        }
        let metres = match self.metres_in_cell(&engine, cell, positions) {
            Ok(m) => m,
            Err(e) => return e,
        };
        let mut added = 0i64;
        for (x, y) in metres {
            let data = json!({"sex": sex, "pos_x_m": x, "pos_y_m": y});
            if let Err(e) = engine.call("add_entity", &json!({"kind": "mosquito", "data": data})) {
                if added > 0 {
                    let _ = self.publish_after_edit(&engine, json!({"day": day, "kind": "mosquito", "value": added}));
                }
                return err_json(&edit_reason(&e), None);
            }
            added += 1;
        }
        self.publish_after_edit(&engine, json!({"day": day, "kind": "mosquito", "value": added}))
    }

    /// The metric positions (x, y) of fractions of a cell, checked before anything is added: each fraction in [0, 1),
    /// the cell on the map, the cell size known. Position (col + fx, row + fy) in cells, fy from the north border.
    fn metres_in_cell(&self, engine: &Engine, cell: (i64, i64), positions: &[(f64, f64)]) -> Result<Vec<(f64, f64)>, Value> {
        if positions.iter().any(|&(fx, fy)| !(0.0..1.0).contains(&fx) || !(0.0..1.0).contains(&fy)) {
            return Err(err_json(R_OUTSIDE, None));
        }
        let shape = engine.call("grid_shape", &json!({})).map_err(|e| err_json(&edit_reason(&e), None))?;
        let (rows, cols) = (shape[0].as_i64().unwrap_or(0), shape[1].as_i64().unwrap_or(0));
        let (row, col) = cell;
        if row < 0 || col < 0 || row >= rows || col >= cols {
            return Err(err_json("the cell is outside the map", None));
        }
        let res = self.shared.lock().cell_size_m;
        if res <= 0.0 {
            return Err(err_json("the cell size of the simulation is unknown", None));
        }
        Ok(positions
            .iter()
            .map(|&(fx, fy)| ((col as f64 + fx) * res, (rows as f64 - row as f64 - fy) * res))
            .collect())
    }

    /// `add_pools {cell, positions}`: one breeding pool per position, as `add_mosquitoes` places them (L41).
    /// One action is one entry of the changes (kind `pool`, value = the number added).
    pub fn add_pools(&self, cell: (i64, i64), positions: &[(f64, f64)]) -> Value {
        let (engine, day) = match self.editable() {
            Ok(v) => v,
            Err(e) => return e,
        };
        let metres = match self.metres_in_cell(&engine, cell, positions) {
            Ok(m) => m,
            Err(e) => return e,
        };
        let mut added = 0i64;
        for (x, y) in metres {
            let data = json!({"pos_x_m": x, "pos_y_m": y, "area_m2": POOL_AREA_M2});
            if let Err(e) = engine.call("add_entity", &json!({"kind": "charca", "data": data})) {
                if added > 0 {
                    let _ = self.publish_after_edit(&engine, json!({"day": day, "kind": "pool", "value": added}));
                }
                return err_json(&edit_reason(&e), None);
            }
            added += 1;
        }
        self.publish_after_edit(&engine, json!({"day": day, "kind": "pool", "value": added}))
    }

    /// `remove_individual {kind, id}`: one accepted removal is one entry of the changes (target `remove`, value = id).
    /// A person cannot be removed: the engine refuses it and the page says so (L40).
    pub fn remove_individual(&self, kind: &str, id: i64) -> Value {
        let (engine, day) = match self.editable() {
            Ok(v) => v,
            Err(e) => return e,
        };
        let Some(ekind) = engine_kind(kind) else {
            return err_json("the kind is not valid", Some("kind"));
        };
        match engine.call("remove_entity", &json!({"kind": ekind, "id": id})) {
            Err(e) => err_json(&edit_reason(&e), None),
            Ok(_) => self.publish_after_edit(&engine, json!({"day": day, "kind": kind, "target": "remove", "value": id})),
        }
    }

    /// `edit_individual {kind, id, changes}`: a person's state, the one edit of an individual so far (L39). Accepted:
    /// one entry of the changes (kind `person`, target `state=<state>`, value = id).
    pub fn edit_individual(&self, kind: &str, id: i64, changes: &Value) -> Value {
        let (engine, day) = match self.editable() {
            Ok(v) => v,
            Err(e) => return e,
        };
        if kind != "person" {
            return err_json("this kind of individual cannot be edited", Some("kind"));
        }
        let state = changes.get("state").and_then(Value::as_str).unwrap_or("");
        let Some(estate) = engine_state(state) else {
            return err_json("the state is not valid", Some("state"));
        };
        let edit = json!({"kind": "persona", "ident": id, "changes": {"state": estate}});
        match engine.call("edit_entity", &edit) {
            Err(e) => err_json(&edit_reason(&e), None),
            Ok(_) => self.publish_after_edit(&engine, json!({"day": day, "kind": "person", "target": format!("state={state}"), "value": id})),
        }
    }

    /// `close {}`: asks the advance to stop (`stop_now`), waits for its thread at most `CLOSE_WAIT`, then releases
    /// the engine. Past the limit the thread is left behind: the caller is closing the process, which ends it.
    pub fn close(&self) -> Value {
        let s = &self.shared;
        let (worker, engine) = {
            let mut c = s.lock();
            c.closing = true;
            c.pause_requested = true;
            (c.worker.take(), c.engine.clone())
        };
        if let Some(e) = &engine {
            e.stop_now();
        }
        let mut ended = true;
        if let Some(w) = worker {
            let deadline = Instant::now() + CLOSE_WAIT;
            while !w.is_finished() {
                if Instant::now() >= deadline {
                    ended = false;
                    break;
                }
                std::thread::sleep(Duration::from_millis(10));
            }
            if ended {
                let _ = w.join();
            } else {
                eprintln!("mal-ui: the advance did not stop within {CLOSE_WAIT:?}; leaving it behind");
            }
        }
        drop(engine);
        let mut c = s.lock();
        c.engine = None; // the last reference is the advance thread's when it is still running: it destroys the engine
        if !ended {
            // `closing` stays set: the advance returns at its next check without publishing
            s.changed.notify_all();
            return json!({"ok": true});
        }
        let keep = c.launching;
        *c = Core::new();
        c.launching = keep;
        s.changed.notify_all();
        json!({"ok": true})
    }
}

impl Drop for Backend {
    fn drop(&mut self) {
        self.close();
    }
}

/// The advance: one day per iteration, a reading and an update at each boundary.
fn run_loop(shared: Arc<Shared>, engine: Arc<Engine>, until: Option<i64>) {
    loop {
        let target = {
            let mut c = shared.lock();
            if c.closing {
                return;
            }
            if c.pause_requested {
                c.pause_requested = false;
                c.state = State::Paused;
                shared.publish(&c);
                return;
            }
            c.day + 1
        };
        let outcome = engine.call("run_until", &json!({"day": target})).and_then(|_| {
            let cell = shared.lock().single_cell();
            let individuals = match cell {
                Some(cell) => Some(read_individuals(&engine, cell)?),
                None => None,
            };
            Ok((engine.call("read_summary", &json!({}))?, read_map(&engine)?, individuals))
        });
        let mut c = shared.lock();
        if c.closing {
            return;
        }
        match outcome {
            Err(e) => {
                let broken = engine.call("broken_day", &json!({})).ok().and_then(|v| v.as_i64());
                c.failed_day = Some(broken.filter(|d| *d > 0).unwrap_or(target));
                c.reason = Some(reason_of(&e));
                c.state = State::Failed;
                shared.publish(&c);
                return;
            }
            Ok((summary, map, individuals)) => {
                c.day = summary.get("day").and_then(Value::as_i64).unwrap_or(target);
                if c.day >= 1 {
                    c.history.push(summary.clone());
                }
                c.summary = Some(summary);
                c.map = Some(map);
                c.individuals = individuals;
                let paused = c.pause_requested;
                if c.day >= c.days_total {
                    c.state = State::Finished;
                } else if until == Some(c.day) || paused {
                    c.pause_requested = false;
                    c.state = State::Paused;
                }
                shared.publish(&c);
                if c.state != State::Running && c.state != State::Pausing {
                    return;
                }
            }
        }
    }
}

#[cfg(test)]
mod engine_option_tests {
    use super::engine_option;

    #[test]
    fn the_key_an_engine_refusal_names_is_the_option() {
        let m = "rollout 1: no arrancó el motor: ENGINE_FAILED: the run did not start (code 1) config: 'seed' = -1 is out of range [0, 2.14748e+09]";
        assert_eq!(engine_option(m), Some("seed"));
        assert_eq!(engine_option("config: 'human_seeding_mode' = 'banana' is not valid"), Some("human_seeding_mode"));
    }

    #[test]
    fn a_message_without_a_key_names_no_option() {
        assert_eq!(engine_option("the engine library is not available"), None);
        assert_eq!(engine_option("config: '' = 1"), None);
        assert_eq!(engine_option("config: 'a b' = 1"), None);
    }
}
