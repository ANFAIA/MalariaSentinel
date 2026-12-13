// SPDX-License-Identifier: MIT
// pybind_json.hpp — conversion helpers between Python values and nlohmann::json for the binding.
//
// Only pybind_module.cpp includes this file. It is the whole of the Python <-> JSON boundary of the state
// API: the core (state_api.hpp) takes and returns JSON and knows nothing of Python.
#pragma once

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <nlohmann/json.hpp>
#include <string>

namespace mal_abm_fast::pyjson {

namespace py = pybind11;
using Json = nlohmann::json;

/// A Python value as a typed JSON value (no text in between): bool, int, float, str, list, dict, None.
/// Strict: any other type, a non-string key or an integer out of range is an error (used for the config of a run).
inline Json py_to_json(const py::handle& v, const std::string& where) {
    using J = Json;
    if (v.is_none()) return J(nullptr);
    if (py::isinstance<py::bool_>(v)) return J(v.cast<bool>());
    if (py::isinstance<py::int_>(v)) {
        try { return J(v.cast<int64_t>()); }
        catch (const py::cast_error&) { throw std::runtime_error("config: '" + where + "' is an integer out of range"); }
    }
    if (py::isinstance<py::float_>(v)) return J(v.cast<double>());
    if (py::isinstance<py::str>(v)) return J(v.cast<std::string>());
    if (py::isinstance<py::dict>(v)) {
        J o = J::object();
        for (auto kv : v.cast<py::dict>()) {
            if (!py::isinstance<py::str>(kv.first)) throw std::runtime_error("config: '" + where + "' has a key that is not a string");
            const std::string k = kv.first.cast<std::string>();
            o[k] = py_to_json(kv.second, where.empty() ? k : where + "." + k);
        }
        return o;
    }
    if (py::isinstance<py::list>(v) || py::isinstance<py::tuple>(v)) {
        J a = J::array();
        size_t i = 0;
        for (auto item : v) a.push_back(py_to_json(item, where + "[" + std::to_string(i++) + "]"));
        return a;
    }
    throw std::runtime_error("config: '" + where + "' has a value of type " +
                             std::string(py::str(py::type::of(v).attr("__name__"))) + " that a config cannot hold");
}

/// A Python argument of an edit or a read order as JSON. Lenient: what JSON cannot hold (a numpy integer, an
/// arbitrary object, ...) becomes a string, which the core refuses with the same WRONG_TYPE the Python type
/// checks gave. A tuple travels as an array (a cell or a position pair); the one place where a tuple is NOT a
/// list, the value of change_constant, is handled by its binding function.
inline Json py_arg_to_json(const py::handle& v) {
    using J = Json;
    if (v.is_none()) return J(nullptr);
    if (py::isinstance<py::bool_>(v)) return J(v.cast<bool>());
    if (py::isinstance<py::int_>(v)) {
        try { return J(v.cast<int64_t>()); } catch (const py::cast_error&) {}
        try { return J(v.cast<uint64_t>()); } catch (const py::cast_error&) {}
        return J(v.cast<double>());
    }
    if (py::isinstance<py::float_>(v)) return J(v.cast<double>());
    if (py::isinstance<py::str>(v)) return J(v.cast<std::string>());
    if (py::isinstance<py::dict>(v)) {
        J o = J::object();
        for (auto kv : v.cast<py::dict>()) {
            if (!py::isinstance<py::str>(kv.first)) throw std::runtime_error("a key that is not a string");
            o[kv.first.cast<std::string>()] = py_arg_to_json(kv.second);
        }
        return o;
    }
    if (py::isinstance<py::list>(v)) {
        J a = J::array();
        for (auto item : v) a.push_back(py_arg_to_json(item));
        return a;
    }
    if (py::isinstance<py::tuple>(v)) {
        J a = J::array();
        for (auto item : v) a.push_back(py_arg_to_json(item));
        return a;
    }
    return J(std::string("<") + std::string(py::str(py::type::of(v).attr("__name__"))) + ">");
}

/// JSON as a Python value. The arrays under the keys "cell", "home_cell" and "object" become tuples (a cell is a
/// tuple in the Python API) and the items of the arrays under "cells" and "rows" too. `tuple_self` makes the top-level array a
/// tuple; `tuple_items` makes each item of the top-level array one.
inline py::object json_to_py(const Json& j, bool tuple_self = false, bool tuple_items = false) {
    switch (j.type()) {
        case Json::value_t::null: return py::none();
        case Json::value_t::boolean: return py::bool_(j.get<bool>());
        case Json::value_t::number_integer: return py::int_(j.get<int64_t>());
        case Json::value_t::number_unsigned: return py::int_(j.get<uint64_t>());
        case Json::value_t::number_float: return py::float_(j.get<double>());
        case Json::value_t::string: return py::str(j.get<std::string>());
        case Json::value_t::object: {
            py::dict d;
            for (auto it = j.begin(); it != j.end(); ++it) {
                const std::string& k = it.key();
                const bool t = k == "cell" || k == "home_cell" || k == "object";
                d[py::str(k)] = json_to_py(it.value(), t, k == "cells" || k == "rows");
            }
            return d;
        }
        case Json::value_t::array: {
            if (tuple_self) {
                py::tuple t(j.size());
                size_t i = 0;
                for (const auto& e : j) t[i++] = json_to_py(e);
                return t;
            }
            py::list l;
            for (const auto& e : j) l.append(json_to_py(e, tuple_items));
            return l;
        }
        default: return py::none();
    }
}

}  // namespace mal_abm_fast::pyjson
