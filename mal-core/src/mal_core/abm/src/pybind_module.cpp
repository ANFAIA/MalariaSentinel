// SPDX-License-Identifier: MIT
// pybind_module.cpp — Python binding of the ABM state API (plan abm-state-api; thin since plan abm-en-directo, F0a).
//
// The logic of the state API (run control, readings, constants, forcings, entity edits, the edit log and the
// refusals) lives in the library mal_abm_state_core (include/mal_abm_fast/state_api.hpp), which knows nothing of
// Python: its arguments and results are nlohmann::json and its refusals are `StateError` ("TOKEN: message"; a
// std::runtime_error, hence a Python RuntimeError with the same text as always).
//
// This file only converts Python values to and from JSON (pybind_json.hpp), releases the GIL around the calls
// that run days or build an engine, and names the methods of the Python class `Engine`.
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <memory>
#include <string>

#include "mal_abm_fast/prng.hpp"
#include "mal_abm_fast/state_api.hpp"
#include "pybind_json.hpp"

namespace py = pybind11;
using namespace mal_abm_fast;

namespace {

using state::Handle;
using state::refuse;

// The engine of a command-line run, built from the options dict (the work is the core's; the GIL is released).
std::unique_ptr<Handle> create_engine_cli(const py::dict& config, int rollout_index = 0, int n_rollouts = 1) {
    state::check_rollout_args(rollout_index, n_rollouts);
    nlohmann::json dict;
    try {
        dict = pyjson::py_to_json(config, "");
    } catch (const std::exception& e) {
        refuse("WRONG_VALUE", e.what());
    }
    py::gil_scoped_release nogil;
    return state::create_engine_cli(dict, rollout_index, n_rollouts);
}

// A state API reader as a Python method: the core returns JSON, the binding turns it into Python values.
template <class F>
auto json_reader(F f) {
    return [f](Handle& h) { return pyjson::json_to_py(f(h)); };
}

}  // namespace

PYBIND11_MODULE(mal_abm_state, m) {
    m.doc() = "State API of the ABM (plan abm-state-api). Walking skeleton: S0a, S1.";
    py::class_<Handle>(m, "Engine")
        .def("run_until", &Handle::run_until, py::arg("day"), py::call_guard<py::gil_scoped_release>())
        .def("stop_in", &Handle::stop_in)
        .def("continue_run", &Handle::continue_run, py::arg("until") = -1, py::call_guard<py::gil_scoped_release>())
        .def("stop_now", &Handle::stop_now)
        .def("launch", &Handle::launch, py::arg("hold_day"), py::arg("until") = -1)
        .def("release_hold", &Handle::release_hold)
        .def("wait_idle", &Handle::wait_idle, py::call_guard<py::gil_scoped_release>())
        .def("release_all", &Handle::release_all, py::call_guard<py::gil_scoped_release>())
        .def("is_running", [](const Handle& h) { return h.running.load(); })
        .def("is_broken", [](const Handle& h) { return h.broken.load(); })
        .def("broken_day", [](const Handle& h) { return h.broken_day; })
        .def("max_days", [](const Handle& h) { return h.max_days; })
        .def("completed_days", &Handle::completed)
        .def("read_mosquitos", json_reader(&state::read_mosquitos))
        .def("read_people", json_reader(&state::read_people))
        .def("read_bites", [](Handle& h, int day) { return pyjson::json_to_py(state::read_bites(h, day)); }, py::arg("day") = -1)
        .def("read_pools", json_reader(&state::read_pools))
        .def("read_cohorts", json_reader(&state::read_cohorts))
        .def("read_swarms", json_reader(&state::read_swarms))
        .def("read_stats", json_reader(&state::read_stats))
        .def("read_summary", json_reader(&state::read_summary))
        .def("read_cell_layers", [](Handle& h, bool humans) { return pyjson::json_to_py(state::read_cell_layers(h, humans)); }, py::arg("humans") = true)
        .def("write_outputs", [](Handle& h) { state::write_outputs(h); })
        .def("read_one", [](Handle& h, const std::string& kind, int64_t id) { return pyjson::json_to_py(state::read_one(h, kind, id)); }, py::arg("kind"), py::arg("id"))
        .def("read_in_cells", [](Handle& h, const std::string& kind, const py::list& cells) { return pyjson::json_to_py(state::read_in_cells(h, kind, pyjson::py_arg_to_json(cells))); }, py::arg("kind"), py::arg("cells"))
        .def("read_mark", [](Handle& h, const std::string& kind) { return pyjson::json_to_py(state::read_mark(h, kind)); }, py::arg("kind"))
        .def("last_warnings", [](const Handle& h) { return h.warnings; })
        .def("read_constants", json_reader(&state::read_constants))
        .def("change_constant", [](Handle& h, const std::string& path, const py::object& value) {
            // a tuple is not a list for the type checks: it is refused as a wrong type, like any other value that is not a number, a boolean or a list
            state::change_constant(h, path, py::isinstance<py::tuple>(value) ? nlohmann::json("<tuple>") : pyjson::py_arg_to_json(value));
        })
        .def("override_forcing", [](Handle& h, int day, const py::object& cell, const std::string& var, double value) {
            state::override_forcing(h, day, pyjson::py_arg_to_json(cell), var, value);
        })
        .def("read_forcing", [](Handle& h, int day, const py::object& cell, const std::string& var) {
            return pyjson::json_to_py(state::read_forcing(h, day, pyjson::py_arg_to_json(cell), var));
        })
        .def("read_density_grid", [](Handle& h) { return pyjson::json_to_py(state::read_density_grid(h), false, true); })
        .def("debug_view", json_reader(&state::debug_view))
        .def("animation_frame", json_reader(&state::animation_frame))
        .def("legacy_consumers", json_reader(&state::legacy_consumers))
        .def("grid_shape", [](Handle& h) { return pyjson::json_to_py(state::grid_shape(h), true); })
        .def("read_edit_log", [](Handle& h) { return pyjson::json_to_py(h.log); })
        .def("add_entity", [](Handle& h, const std::string& kind, const py::dict& d) {
            return pyjson::json_to_py(state::add_entity(h, kind, pyjson::py_arg_to_json(d)));
        })
        .def("remove_entity", [](Handle& h, const std::string& kind, int64_t id) { state::remove_entity(h, kind, id); })
        .def("edit_entity", [](Handle& h, const std::string& kind, const py::object& ident, const py::dict& changes) {
            return pyjson::json_to_py(state::edit_entity(h, kind, pyjson::py_arg_to_json(ident), pyjson::py_arg_to_json(changes)));
        });
    // The engine's sub-stream derivation (prng.cpp): the scenario fixtures of the harness derive their draws from the
    // master seed through it (a Python twin, tested against this one).
    m.def("derive_substream_seed", [](uint64_t master, const std::string& label) {
        return mal_abm_fast::derive_substream_seed(master, label);
    }, py::arg("master"), py::arg("label"));
    m.def("create_engine_cli", &create_engine_cli, py::arg("config"), py::arg("rollout_index") = 0,
          py::arg("n_rollouts") = 1);
}
