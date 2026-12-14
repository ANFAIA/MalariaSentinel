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
use crate::config::{ConfigProvider, LaunchError};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::sync::{Arc, Condvar, Mutex, MutexGuard};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

pub const R_ACTIVE: &str = "a simulation is already active";
pub const R_PASSED: &str = "the day has passed";
pub const R_POPULATION: &str = "population limit exceeded";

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
    map: Option<Value>,
    /// The view (inclusive ranges `[r0, r1, c0, c1]`, clipped to the grid when read); None = the whole territory.
    view: Option<[i64; 4]>,
    /// The individuals of the one cell in view, read at the last day boundary (or by `set_view`); None otherwise.
    individuals: Option<Value>,
    failed_day: Option<i64>,
    reason: Option<String>,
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
            map: None,
            view: None,
            individuals: None,
            failed_day: None,
            reason: None,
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
        if let Some(d) = self.failed_day {
            v["failed_day"] = json!(d);
        }
        if let Some(r) = &self.reason {
            v["reason"] = json!(r);
        }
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
    let people: Vec<Value> = read("persona")?.iter().map(|p| json!({"id": p["id"], "cell": p["cell"]})).collect();
    let pools: Vec<Value> = read("charca")?
        .iter()
        .map(|p| json!({"id": p["id"], "cell": p["cell"], "habitat": p["habitat"], "wet": p["wet"],
                        "eggs": p["eggs"], "larvae": p["larvae"], "pupae": p["pupae"]}))
        .collect();
    Ok(json!({"cell": [cell.0, cell.1], "mosquitoes": mosquitoes, "people": people, "pools": pools}))
}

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
            if options.get("n_rollouts").and_then(Value::as_i64).unwrap_or(1) > 1 {
                return err_json("several rollouts are not available in the live simulation", Some("rollouts"));
            }
            let gif = options.get("gif");
            if matches!(gif, Some(Value::Bool(true))) || matches!(gif, Some(Value::String(t)) if !t.is_empty()) {
                return err_json("the gif is not available in the live simulation", Some("gif"));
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
            Ok((engine, days_total, summary, map)) => {
                c.engine = Some(Arc::new(engine));
                c.state = State::Idle;
                c.day = 0;
                c.days_total = days_total;
                c.options = options;
                c.summary = Some(summary);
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

    fn build_engine(&self, options: &Value) -> Result<(Engine, i64, Value, Value), LaunchError> {
        let s = &self.shared;
        let config = s.provider.engine_config(options)?;
        let api = s.api().map_err(|e| LaunchError::new(format!("the engine library is not available: {}", e.message), None))?;
        let (engine, made) = Engine::create(&api, &config).map_err(|e| {
            LaunchError::new(format!("the engine could not be created: {}", e.message), None)
        })?;
        let days_total = made
            .get("max_days")
            .and_then(Value::as_i64)
            .or_else(|| options.get("days").and_then(Value::as_i64))
            .unwrap_or(0);
        let read = |e: AbiError| LaunchError::new(format!("the initial state could not be read: {}", e.message), None);
        let summary = engine.call("read_summary", &json!({})).map_err(read)?;
        let map = read_map(&engine).map_err(read)?;
        Ok((engine, days_total, summary, map))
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

    /// `close {}`: ends the advance (at the day boundary in progress) and releases the engine.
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
        if let Some(w) = worker {
            let _ = w.join();
        }
        drop(engine);
        let mut c = s.lock();
        c.engine = None; // the last reference: `Engine::drop` destroys it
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
