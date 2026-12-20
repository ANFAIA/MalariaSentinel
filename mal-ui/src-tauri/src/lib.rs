// SPDX-License-Identifier: MIT
//! MalariaSentinel live-simulation backend: the C ABI of the ABM state engine, the configuration bridge, the
//! state machine and the Tauri commands. The `sim_host` binary runs the same `backend` without a window.

pub mod abi;
pub mod app;
pub mod backend;
pub mod config;
pub mod data_jobs;
pub mod launch_args;
pub mod scenario_jobs;
pub mod workspace;
