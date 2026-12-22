// SPDX-License-Identifier: MIT
// config.cc — YAML-subset micro-parser + ModelConfig loader (plan §4).
// No yaml-cpp: engine deps stay find_package. Schema and business
// invariants are validated ONCE in mal_core/config_validation.py (R2);
// this parser only enforces syntax and reports missing key access.
//
// Supported subset (exactly what model_constants.yaml needs):
//   * top-level `key:` sections, nested `key:` blocks by 2-space indent
//   * scalars: int, float, bare string, "quoted string"
//   * inline flow list  [a, b, c]   and flow map  {k: v, k2: v2}
//   * full-line comments and trailing `#` comments
// Rejected (loud, with line numbers): tab indentation, duplicate keys,
// YAML anchors/multi-line literals (`&x`, `|`, `>`), NaN/inf values.
#include "mal_abm_fast/config.hpp"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <sstream>

#include <nlohmann/json.hpp>

#ifdef _WIN32
#include <windows.h>
#elif defined(__APPLE__)
#include <mach-o/dyld.h>
#else
#include <limits.h>
#include <unistd.h>
#endif
#include <cstring>

namespace mal_abm_fast {

// ---------------------------------------------------------------------------
// Mini YAML-subset parser
// ---------------------------------------------------------------------------

namespace {

struct YNode {
    enum class Kind { Scalar, Map, List };
    Kind kind = Kind::Scalar;
    std::string scalar;
    bool quoted = false;
    // map/list keep (parsed child); list items are scalars in this subset.
    std::map<std::string, YNode> map;
    std::vector<YNode> list;
    int line = 0;
};

struct Line {
    int number;
    int indent;
    std::string key;   // empty for a bare list item (unused)
    std::string rest;  // text after 'key:' (may be empty)
};

std::string strip_quotes(std::string s) {
    if (s.size() >= 2 && (s.front() == '"' || s.front() == '\'') &&
        s.back() == s.front()) {
        s = s.substr(1, s.size() - 2);
    }
    return s;
}

std::string trim(const std::string& s) {
    size_t a = 0, b = s.size();
    while (a < b && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
    return s.substr(a, b - a);
}

// Net bracket depth of a (comment-stripped) line, honouring quotes.
int bracket_depth(const std::string& s);

// Strip a comment honouring single/double quotes.
std::string strip_comment(const std::string& raw, int line_no) {
    bool in_s = false, in_d = false;
    for (size_t i = 0; i < raw.size(); ++i) {
        const char c = raw[i];
        if (c == '\'' && !in_d) in_s = !in_s;
        else if (c == '"' && !in_s) in_d = !in_d;
        else if (c == '#' && !in_s && !in_d) {
            if (raw.find("&") == 0)
                throw ConfigError("config parse error line " +
                                  std::to_string(line_no) +
                                  ": YAML anchors are not supported");
            if (i > 0 && (raw[i - 1] == '|' || raw[i - 1] == '>'))
                throw ConfigError("config parse error line " +
                                  std::to_string(line_no) +
                                  ": block literals are not supported");
            return raw.substr(0, i);
        }
    }
    return raw;
}

std::vector<Line> scan_lines(const std::string& path) {
    std::ifstream fh(path);
    if (!fh) throw ConfigError("cannot open model constants file: " + path);
    std::vector<Line> lines;
    std::string raw;
    int n = 0;
    while (std::getline(fh, raw)) {
        ++n;
        if (raw.find('\t') != std::string::npos) {
            throw ConfigError("config parse error line " + std::to_string(n) +
                              ": tab indentation is not allowed");
        }
        const std::string first = trim(strip_comment(raw, n));
        if (first.empty()) continue;
        if (first.front() == '&' || first.front() == '*' ||
            first.front() == '|' || first.front() == '>') {
            throw ConfigError("config parse error line " + std::to_string(n) +
                              ": YAML anchors/blocks are not supported");
        }
        // Bracket continuation: an inline list/map may wrap to following
        // lines (e.g. habitat_types.types). Accumulate until balanced.
        std::string content = first;
        if (bracket_depth(content) > 0) {
            std::string more;
            while (bracket_depth(content) > 0 && std::getline(fh, more)) {
                ++n;
                if (more.find('\t') != std::string::npos) {
                    throw ConfigError("config parse error line " +
                                      std::to_string(n) +
                                      ": tab indentation is not allowed");
                }
                const std::string add = trim(strip_comment(more, n));
                if (add.empty()) continue;
                content += " " + add;
            }
        }
        int indent = 0;
        while (indent < static_cast<int>(raw.size()) &&
               raw[static_cast<size_t>(indent)] == ' ')
            ++indent;
        Line line;
        line.number = n;
        line.indent = indent;
        const size_t colon = content.find(':');
        if (colon == std::string::npos) {
            throw ConfigError("config parse error line " + std::to_string(n) +
                              ": expected 'key: value' or 'key:' (" + content +
                              ")");
        }
        line.key = trim(content.substr(0, colon));
        line.rest = trim(content.substr(colon + 1));
        lines.push_back(line);
    }
    return lines;
}



// Net bracket depth of a (comment-stripped) line, honouring quotes.
int bracket_depth(const std::string& s) {
    int depth = 0;
    bool in_s = false, in_d = false;
    for (const char c : s) {
        if (c == '\'' && !in_d) in_s = !in_s;
        else if (c == '"' && !in_s) in_d = !in_d;
        else if (!in_s && !in_d) {
            if (c == '[' || c == '{') ++depth;
            if (c == ']' || c == '}') --depth;
        }
    }
    return depth;
}


double parse_scalar_double(const std::string& raw, int line_no) {
    const std::string s = strip_quotes(trim(raw));
    try {
        size_t consumed = 0;
        const double v = std::stod(s, &consumed);
        if (consumed != s.size() || !std::isfinite(v)) {
            throw std::invalid_argument("bad");
        }
        return v;
    } catch (const std::exception&) {
        throw ConfigError("config parse error line " + std::to_string(line_no) +
                          ": numeric value expected, got '" + s + "'");
    }
}

int parse_scalar_int(const std::string& raw, int line_no) {
    const std::string s = strip_quotes(trim(raw));
    try {
        size_t consumed = 0;
        const double d = std::stod(s, &consumed);
        if (consumed != s.size() || !std::isfinite(d) ||
            std::fabs(d - std::llround(d)) > 1e-12) {
            throw std::invalid_argument("bad");
        }
        return static_cast<int>(std::llround(d));
    } catch (const std::exception&) {
        throw ConfigError("config parse error line " + std::to_string(line_no) +
                          ": integer value expected, got '" + s + "'");
    }
}

std::vector<std::string> parse_flow_list(const std::string& raw, int line_no) {
    if (raw.front() != '[' || raw.back() != ']') {
        throw ConfigError("config parse error line " + std::to_string(line_no) +
                          ": inline list expected, got '" + raw + "'");
    }
    std::vector<std::string> out;
    std::string item;
    int depth = 0;
    bool quoted = false;
    char q = 0;
    for (const char c : raw.substr(1, raw.size() - 2)) {
        if (quoted) {
            item += (c == q) ? (quoted = false, ' ') : c;
            continue;
        }
        if (c == '"' || c == '\'') { quoted = true; q = c; continue; }
        if (c == '[' || c == '{') ++depth;
        if (c == ']' || c == '}') --depth;
        if (c == ',' && depth == 0) {
            out.push_back(strip_quotes(trim(item)));
            item.clear();
        } else {
            item += c;
        }
    }
    out.push_back(strip_quotes(trim(item)));
    return out;
}

std::map<std::string, std::string> parse_flow_map(const std::string& raw,
                                                  int line_no) {
    if (raw.front() != '{' || raw.back() != '}') {
        throw ConfigError("config parse error line " + std::to_string(line_no) +
                          ": inline map expected, got '" + raw + "'");
    }
    std::map<std::string, std::string> out;
    std::string item;
    int depth = 0;
    bool quoted = false;
    char q = 0;
    const std::string inner = raw.substr(1, raw.size() - 2);
    for (size_t i = 0; i <= inner.size(); ++i) {
        const bool end = i == inner.size();
        const char c = end ? ',' : inner[i];
        if (!end && !quoted) {
            if (c == '"' || c == '\'') { quoted = true; q = c; }
            if (c == '[' || c == '{') ++depth;
            if (c == ']' || c == '}') --depth;
        }
        if (!end && (c != ',' || depth != 0 || quoted)) {
            item += c;
            continue;
        }
        const size_t colon = item.find(':');
        if (colon == std::string::npos) {
            throw ConfigError("config parse error line " +
                              std::to_string(line_no) +
                              ": inline map item without ':' ('" + item + "')");
        }
        out[strip_quotes(trim(item.substr(0, colon)))] =
            trim(item.substr(colon + 1));
        item.clear();
        if (!end) continue;
    }
    return out;
}

bool starts_inline_container(const std::string& rest) {
    return !rest.empty() && (rest.front() == '{' || rest.front() == '[');
}

YNode parse_block(const std::vector<Line>& lines, size_t& cursor, int indent);

YNode parse_scalar_node(Line line) {
    YNode node;
    node.line = line.number;
    const std::string rest = line.rest;
    if (starts_inline_container(rest)) {
        if ((rest.front() == '{' && rest.back() != '}') ||
            (rest.front() == '[' && rest.back() != ']')) {
            throw ConfigError("config parse error line " +
                              std::to_string(line.number) +
                              ": unterminated inline container");
        }
        if (rest.front() == '{') {
            node.kind = YNode::Kind::Map;
            for (const auto& kv : parse_flow_map(rest, line.number)) {
                YNode child;
                child.kind = YNode::Kind::Scalar;
                child.scalar = kv.second;
                child.line = line.number;
                node.map[kv.first] = child;
            }
        } else {
            node.kind = YNode::Kind::List;
            for (const auto& item : parse_flow_list(rest, line.number)) {
                YNode child;
                child.kind = YNode::Kind::Scalar;
                child.scalar = item;
                child.line = line.number;
                node.list.push_back(child);
            }
        }
        return node;
    }
    node.kind = YNode::Kind::Scalar;
    node.scalar = rest;
    node.quoted = rest.size() >= 2 &&
                  (rest.front() == '"' || rest.front() == '\'');
    return node;
}

YNode parse_block(const std::vector<Line>& lines, size_t& cursor,
                  const int indent) {
    YNode node;
    node.kind = YNode::Kind::Map;
    bool first = true;
    int child_indent = -1;
    while (cursor < lines.size()) {
        const Line line = lines[cursor];
        if (line.indent < indent) break;
        if (first) { child_indent = line.indent; first = false; }
        if (line.indent > child_indent) {
            throw ConfigError("config parse error line " +
                              std::to_string(line.number) +
                              ": unexpected extra indentation");
        }
        ++cursor;
        if (node.map.count(line.key)) {
            throw ConfigError("config parse error line " +
                              std::to_string(line.number) +
                              ": duplicate key '" + line.key + "'");
        }
        if (starts_inline_container(line.rest) ||
            !line.rest.empty()) {
            node.map[line.key] = parse_scalar_node(line);
        } else {
            // nested block; children must be indented deeper
            if (cursor >= lines.size() ||
                lines[cursor].indent <= line.indent) {
                YNode empty_child;
                empty_child.kind = YNode::Kind::Map;  // tolerated empty
                node.map[line.key] = empty_child;
            } else {
                node.map[line.key] =
                    parse_block(lines, cursor, lines[cursor].indent);
            }
        }
    }
    return node;
}

// ---------------------------------------------------------------------------
// Required-key accessor + error bookkeeping.  Unknown keys and
// cross-section invariants belong to the Python validator (R2).
// ---------------------------------------------------------------------------

const std::array<const char*, 6> kNamedSpecies = {
    "coluzzii", "gambiae_ss", "funestus", "arabiensis", "melas",
    "stephensi"};

template <typename T>
struct Checked {  // typed accessor with error bookkeeping
};

struct Loader {
    const YNode* root;
    std::string path;
    std::vector<std::string> missing;
    std::vector<std::string> bad_type;

    const YNode* section(const YNode* node, const char* name) {
        if (node == nullptr || node->kind != YNode::Kind::Map) {
            missing.push_back(name);
            return nullptr;
        }
        auto it = node->map.find(name);
        if (it == node->map.end()) {
            missing.push_back(std::string(name));
            return nullptr;
        }
        return &it->second;
    }

    const YNode* key(const YNode* section_node, const std::string& sname,
                     const char* kname) {
        if (section_node == nullptr) return nullptr;
        auto it = section_node->map.find(kname);
        if (it == section_node->map.end()) {
            missing.push_back(sname + "." + kname);
            return nullptr;
        }
        return &it->second;
    }

    double num(const YNode* v, const std::string& dotted) {
        if (v == nullptr || v->kind != YNode::Kind::Scalar ||
            v->quoted) {
            bad_type.push_back(dotted + " (expected number)");
            return 0.0;
        }
        try {
            return std::stod(strip_quotes(v->scalar));
        } catch (const std::exception&) {
            bad_type.push_back(dotted + " (expected number)");
            return 0.0;
        }
    }

    int integer(const YNode* v, const std::string& dotted) {
        if (v == nullptr || v->kind != YNode::Kind::Scalar) {
            bad_type.push_back(dotted + " (expected int)");
            return 0;
        }
        try {
            size_t consumed = 0;
            const double d = std::stod(strip_quotes(v->scalar), &consumed);
            if (consumed != v->scalar.size() ||
                std::fabs(d - std::llround(d)) > 1e-12) {
                throw std::invalid_argument("x");
            }
            return static_cast<int>(std::llround(d));
        } catch (const std::exception&) {
            bad_type.push_back(dotted + " (expected int)");
            return 0;
        }
    }

    bool boolean(const YNode* v, const std::string& dotted) {
        if (v == nullptr || v->kind != YNode::Kind::Scalar || v->quoted) {
            bad_type.push_back(dotted + " (expected true|false)");
            return false;
        }
        const std::string s = trim(v->scalar);
        if (s == "true") return true;
        if (s == "false") return false;
        bad_type.push_back(dotted + " (expected true|false)");
        return false;
    }

    std::string str(const YNode* v, const std::string& dotted) {
        if (v == nullptr || v->kind != YNode::Kind::Scalar) {
            bad_type.push_back(dotted + " (expected string)");
            return "";
        }
        return strip_quotes(v->scalar);
    }

    std::vector<std::string> list_of(const YNode* v, const std::string& dotted) {
        if (v == nullptr || v->kind != YNode::Kind::List) {
            bad_type.push_back(dotted + " (expected list)");
            return {};
        }
        std::vector<std::string> out;
        for (const auto& item : v->list) out.push_back(item.scalar);
        return out;
    }

    void raise() const {
        std::ostringstream msg;
        size_t n = missing.size() + bad_type.size();
        if (n == 0) return;
        msg << "config access: " << n << " problem(s) in " << path << ":\n";
        if (!missing.empty()) {
            msg << "  missing keys:\n";
            for (const auto& m : missing) msg << "    " << m << "\n";
        }
        if (!bad_type.empty()) {
            msg << "  wrong types:\n";
            for (const auto& m : bad_type) msg << "    " << m << "\n";
        }
        throw ConfigError(msg.str());
    }
};

}  // namespace

std::optional<ZoneId> zone_id_of_habitat(const std::string& name) {
    static const std::map<std::string, ZoneId> table = {
        {"surface_persistent", ZoneId::JRC_PERSISTENT},
        {"urban_persistent", ZoneId::URBAN_PERSISTENT},
        {"wetland_persistent", ZoneId::WETLAND},
        {"open_pluvial", ZoneId::OPEN_PLUVIAL},
        {"crop_pluvial", ZoneId::CROP},
    };
    auto it = table.find(name);
    if (it == table.end()) return std::nullopt;
    return it->second;
}

ModelConfig parse_config_file(const std::string& path) {
    const std::vector<Line> lines = scan_lines(path);
    size_t cursor = 0;
    const YNode root = lines.empty() ? YNode{} : parse_block(lines, cursor, 0);
    Loader L;
    L.root = &root;
    L.path = path;

    // Forbidden keys (plan charcas-individuales, TP §12): soil moisture and
    // groundwater are excluded from the model, not deferred.
    {
        static const char* const kForbidden[] = {"humidity", "soil", "lambda_h", "s_c", "s_w"};
        auto is_forbidden = [](const std::string& k) {
            for (const char* f : kForbidden) if (k == f) return true;
            return false;
        };
        for (const auto& [name, node] : root.map) {
            if (is_forbidden(name)) {
                L.bad_type.push_back(name + " (forbidden key: soil moisture and groundwater are excluded, plan TP section 12)");
            }
            for (const auto& [inner, _unused] : node.map) {
                if (is_forbidden(inner)) {
                    L.bad_type.push_back(name + "." + inner + " (forbidden key: soil moisture and groundwater are excluded, plan TP section 12)");
                }
            }
        }
    }

    ModelConfig cfg;
    cfg.version = L.integer(L.key(&root, "", "version"), "version");
    const YNode* contracts = L.section(&root, "contracts");
    cfg.contracts.env_nc = L.str(L.key(contracts, "contracts", "env_nc"),
                                 "contracts.env_nc");
    cfg.contracts.cogs_state = L.str(
        L.key(contracts, "contracts", "cogs_state"), "contracts.cogs_state");
    cfg.contracts.habitat = L.str(
        L.key(contracts, "contracts", "habitat"), "contracts.habitat");

    // -- habitat_types -------------------------------------------------------
    const YNode* ht = L.section(&root, "habitat_types");
    cfg.habitat_types.types = L.list_of(
        L.key(ht, "habitat_types", "types"), "habitat_types.types");
    const YNode* dyn = L.key(ht, "habitat_types", "dynamics");
    if (dyn != nullptr && dyn->kind == YNode::Kind::Map) {
        for (const auto& kv : dyn->map) {
            cfg.habitat_types.dynamics[kv.first] =
                trim(kv.second.scalar);
        }
    }

    // -- pluvial -------------------------------------------------------------
    const YNode* pluv = L.section(&root, "pluvial");
    cfg.pluvial.rain_scale_mm = L.num(
        L.key(pluv, "pluvial", "rain_scale_mm"), "pluvial.rain_scale_mm");
    cfg.pluvial.dry_memory_days = L.num(
        L.key(pluv, "pluvial", "dry_memory_days"),
        "pluvial.dry_memory_days");
    cfg.pluvial.delta_days = L.num(
        L.key(pluv, "pluvial", "delta_days"), "pluvial.delta_days");
    cfg.pluvial.cold_start_z = L.num(
        L.key(pluv, "pluvial", "cold_start_z"), "pluvial.cold_start_z");

    // -- aquatic_stress ------------------------------------------------------
    const YNode* aq = L.section(&root, "aquatic_stress");
    cfg.aquatic_stress.desicc_grace_days = L.num(
        L.key(aq, "aquatic_stress", "desicc_grace_days"),
        "aquatic_stress.desicc_grace_days");
    cfg.aquatic_stress.desicc_base_daily = L.num(
        L.key(aq, "aquatic_stress", "desicc_base_daily"),
        "aquatic_stress.desicc_base_daily");
    cfg.aquatic_stress.desicc_ramp_decay = L.num(
        L.key(aq, "aquatic_stress", "desicc_ramp_decay"),
        "aquatic_stress.desicc_ramp_decay");
    cfg.aquatic_stress.vulnerable_instar_max = L.integer(
        L.key(aq, "aquatic_stress", "vulnerable_instar_max"),
        "aquatic_stress.vulnerable_instar_max");
    cfg.aquatic_stress.desicc_late_grace_days = L.num(
        L.key(aq, "aquatic_stress", "desicc_late_grace_days"),
        "aquatic_stress.desicc_late_grace_days");
    cfg.aquatic_stress.desicc_late_daily = L.num(
        L.key(aq, "aquatic_stress", "desicc_late_daily"),
        "aquatic_stress.desicc_late_daily");

    // -- urban ---------------------------------------------------------------
    const YNode* urb = L.section(&root, "urban");
    cfg.urban.beta_urban = L.num(L.key(urb, "urban", "beta_urban"),
                                 "urban.beta_urban");
    cfg.urban.rain_pools_built_damage = L.num(
        L.key(urb, "urban", "rain_pools_built_damage"),
        "urban.rain_pools_built_damage");

    // -- species -------------------------------------------------------------
    const YNode* sp = L.section(&root, "species");
    cfg.species.default_species = L.str(
        L.key(sp, "species", "default_species"), "species.default_species");
    for (const char* name : kNamedSpecies) {
        const YNode* row = L.key(sp, "species", name);
        if (row == nullptr) continue;
        SpeciesRow out;
        out.name = name;
        const YNode* w = L.key(row, std::string("species.") + name, "weights");
        if (w != nullptr && w->kind == YNode::Kind::Map) {
            for (const auto& [gname, val] : w->map) {
                if (gname == "wetland_pluvial") {
                    // No ZoneId in the engine; the Python validator pins it
                    // to 0.00 (plan §2), so there is nothing to map here.
                    continue;
                }
                const auto zone = zone_id_of_habitat(gname);
                if (!zone.has_value()) continue;
                out.weights[static_cast<size_t>(*zone)] =
                    L.num(&val, std::string("species.") + name +
                                    ".weights." + gname);
            }
        }
        out.salinity_hi_tol_ppt = L.num(
            L.key(row, std::string("species.") + name, "salinity_hi_tol_ppt"),
            std::string("species.") + name + ".salinity_hi_tol_ppt");
        out.salinity_opt_ppt = L.num(
            L.key(row, std::string("species.") + name, "salinity_opt_ppt"),
            std::string("species.") + name + ".salinity_opt_ppt");
        out.salinity_slope = L.num(
            L.key(row, std::string("species.") + name, "salinity_slope"),
            std::string("species.") + name + ".salinity_slope");
        // v2: activity_weights inline list [DAY, EVENING, NIGHT, DAWN]
        if (const YNode* aw = L.key(row, std::string("species.") + name,
                                    "activity_weights");
            aw != nullptr && aw->kind == YNode::Kind::List) {
            if (aw->list.size() != 4) {
                L.bad_type.push_back(std::string("species.") + name +
                                     ".activity_weights (expected 4 items)");
            }
            for (size_t i = 0; i < aw->list.size() && i < 4; ++i) {
                out.activity_weights[i] =
                    L.num(&aw->list[i], std::string("species.") + name +
                                            ".activity_weights[" +
                                            std::to_string(i) + "]");
            }
        }
        // v2: pref inline map, HostType BY NAME (never positional).
        if (const YNode* pf = L.key(row, std::string("species.") + name,
                                    "pref");
            pf != nullptr && pf->kind == YNode::Kind::Map) {
            static const std::array<const char*, 5> kHostNames = {
                "human", "cattle", "goat", "sheep", "wildlife"};
            for (size_t i = 0; i < kHostNames.size(); ++i) {
                if (const YNode* v = L.key(pf, std::string("species.") + name +
                                                    ".pref",
                                           kHostNames[i]);
                    v != nullptr) {
                    out.pref[i] = L.num(v, std::string("species.") + name +
                                               ".pref." + kHostNames[i]);
                }
            }
        } else if (pf != nullptr && pf->kind == YNode::Kind::List) {
            // the list form (what the state API writes): the five host types in HostType order
            if (pf->list.size() != 5) {
                L.bad_type.push_back(std::string("species.") + name +
                                     ".pref (expected 5 items)");
            }
            for (size_t i = 0; i < pf->list.size() && i < 5; ++i) {
                out.pref[i] = L.num(&pf->list[i], std::string("species.") + name +
                                                      ".pref[" + std::to_string(i) + "]");
            }
        }
        out.p_animal = L.num(
            L.key(row, std::string("species.") + name, "p_animal"),
            std::string("species.") + name + ".p_animal");
        out.co2_activation_radius_m = L.num(
            L.key(row, std::string("species.") + name, "co2_activation_radius_m"),
            std::string("species.") + name + ".co2_activation_radius_m");
        out.olfactory_radius_m = L.num(
            L.key(row, std::string("species.") + name, "olfactory_radius_m"),
            std::string("species.") + name + ".olfactory_radius_m");
        out.visual_radius_m = L.num(
            L.key(row, std::string("species.") + name, "visual_radius_m"),
            std::string("species.") + name + ".visual_radius_m");
        out.terminal_radius_m = L.num(
            L.key(row, std::string("species.") + name, "terminal_radius_m"),
            std::string("species.") + name + ".terminal_radius_m");
        out.flight_speed_ms = L.num(
            L.key(row, std::string("species.") + name, "flight_speed_ms"),
            std::string("species.") + name + ".flight_speed_ms");
        out.exploration_range_m = L.num(
            L.key(row, std::string("species.") + name, "exploration_range_m"),
            std::string("species.") + name + ".exploration_range_m");
        out.exploration_step_m = L.num(
            L.key(row, std::string("species.") + name, "exploration_step_m"),
            std::string("species.") + name + ".exploration_step_m");
        out.exploration_step_correlation = L.num(
            L.key(row, std::string("species.") + name, "exploration_step_correlation"),
            std::string("species.") + name + ".exploration_step_correlation");
        out.casting_probability = L.num(
            L.key(row, std::string("species.") + name, "casting_probability"),
            std::string("species.") + name + ".casting_probability");
        out.casting_angle_deg = L.num(
            L.key(row, std::string("species.") + name, "casting_angle_deg"),
            std::string("species.") + name + ".casting_angle_deg");
        out.plume_memory_s = L.num(
            L.key(row, std::string("species.") + name, "plume_memory_s"),
            std::string("species.") + name + ".plume_memory_s");
        out.anemotaxis_rule = L.str(
            L.key(row, std::string("species.") + name, "anemotaxis_rule"),
            std::string("species.") + name + ".anemotaxis_rule");
        out.anemotaxis_deviation_deg = L.num(
            L.key(row, std::string("species.") + name, "anemotaxis_deviation_deg"),
            std::string("species.") + name + ".anemotaxis_deviation_deg");
        out.wind_reference = L.str(
            L.key(row, std::string("species.") + name, "wind_reference"),
            std::string("species.") + name + ".wind_reference");
        out.wind_block_threshold_ms = L.num(
            L.key(row, std::string("species.") + name, "wind_block_threshold_ms"),
            std::string("species.") + name + ".wind_block_threshold_ms");
        out.daily_move_capacity_m = L.num(
            L.key(row, std::string("species.") + name, "daily_move_capacity_m"),
            std::string("species.") + name + ".daily_move_capacity_m");
        out.directed_flight_budget_h = L.num(
            L.key(row, std::string("species.") + name, "directed_flight_budget_h"),
            std::string("species.") + name + ".directed_flight_budget_h");
        out.blood_meal_target_ul = L.num(
            L.key(row, std::string("species.") + name, "blood_meal_target_ul"),
            std::string("species.") + name + ".blood_meal_target_ul");
        out.first_cycle_target_ul = L.num(
            L.key(row, std::string("species.") + name, "first_cycle_target_ul"),
            std::string("species.") + name + ".first_cycle_target_ul");
        out.blood_meal_size_ul = L.num(
            L.key(row, std::string("species.") + name, "blood_meal_size_ul"),
            std::string("species.") + name + ".blood_meal_size_ul");
        out.meal_size_min_ul = L.num(
            L.key(row, std::string("species.") + name, "meal_size_min_ul"),
            std::string("species.") + name + ".meal_size_min_ul");
        out.blood_meal_refractory_days = L.num(
            L.key(row, std::string("species.") + name, "blood_meal_refractory_days"),
            std::string("species.") + name + ".blood_meal_refractory_days");
        out.eggs_per_ul = L.num(
            L.key(row, std::string("species.") + name, "eggs_per_ul"),
            std::string("species.") + name + ".eggs_per_ul");
        out.arrested_daily_survival = L.num(
            L.key(row, std::string("species.") + name, "arrested_daily_survival"),
            std::string("species.") + name + ".arrested_daily_survival");
        out.aestivation_supported = L.boolean(
            L.key(row, std::string("species.") + name, "aestivation_supported"),
            std::string("species.") + name + ".aestivation_supported");
        out.male_ratio = L.num(
            L.key(row, std::string("species.") + name, "male_ratio"),
            std::string("species.") + name + ".male_ratio");
        out.male_daily_survival = L.num(
            L.key(row, std::string("species.") + name, "male_daily_survival"),
            std::string("species.") + name + ".male_daily_survival");
        cfg.species.rows[name] = out;
    }
    const YNode* neutral = L.key(sp, "species", "neutral");
    if (neutral != nullptr && neutral->kind == YNode::Kind::Map) {
        const YNode* w = L.key(neutral, "species.neutral", "weights");
        if (w != nullptr && w->kind == YNode::Kind::List) {
            // the list form (what the state API writes): the six zones in ZoneId order
            if (w->list.size() != kNumZoneId) {
                L.bad_type.push_back("species.neutral.weights (expected " +
                                     std::to_string(kNumZoneId) + " items)");
            }
            for (size_t i = 0; i < w->list.size() && i < kNumZoneId; ++i) {
                cfg.species.neutral_weights[i] = L.num(
                    &w->list[i], "species.neutral.weights[" + std::to_string(i) + "]");
            }
        } else if (w != nullptr && w->kind == YNode::Kind::Map) {
            for (const auto& [gname, val] : w->map) {
                if (gname == "wetland_pluvial") {
                    // No ZoneId in the engine; the Python validator pins it
                    // to 0.00 (plan §2), so there is nothing to map here.
                    continue;
                }
                const auto zone = zone_id_of_habitat(gname);
                if (!zone.has_value()) continue;
                cfg.species.neutral_weights[static_cast<size_t>(*zone)] =
                    L.num(&val, "species.neutral.weights." + gname);
            }
        }
    }

    // -- integration ---------------------------------------------------------
    const YNode* integ = L.section(&root, "integration");
    if (const YNode* pd = L.key(integ, "integration", "phase_duration_hours");
        pd != nullptr && pd->kind == YNode::Kind::List) {
        if (pd->list.size() != 4) {
            L.bad_type.push_back(
                "integration.phase_duration_hours (expected 4 items)");
        }
        for (size_t i = 0; i < pd->list.size() && i < 4; ++i) {
            cfg.integration.phase_duration_hours[i] = L.num(
                &pd->list[i], "integration.phase_duration_hours[" +
                                  std::to_string(i) + "]");
        }
    } else if (pd != nullptr) {
        L.bad_type.push_back("integration.phase_duration_hours (expected list)");
    }
    cfg.integration.directed_flight_budget_h = L.num(
        L.key(integ, "integration", "directed_flight_budget_h"), "integration.directed_flight_budget_h");
    cfg.integration.dt_terminal_s = L.num(
        L.key(integ, "integration", "dt_terminal_s"), "integration.dt_terminal_s");
    cfg.integration.dt_olfactory_s = L.num(
        L.key(integ, "integration", "dt_olfactory_s"), "integration.dt_olfactory_s");
    cfg.integration.plume_memory_s = L.num(
        L.key(integ, "integration", "plume_memory_s"), "integration.plume_memory_s");
    cfg.integration.landing_speed_mm_s = L.num(
        L.key(integ, "integration", "landing_speed_mm_s"), "integration.landing_speed_mm_s");
    cfg.integration.landing_speed_hold_s = L.num(
        L.key(integ, "integration", "landing_speed_hold_s"), "integration.landing_speed_hold_s");

    // -- mating --------------------------------------------------------------
    const YNode* mat = L.section(&root, "mating");
    cfg.mating.p_mate_male_fraction = L.num(
        L.key(mat, "mating", "p_mate_male_fraction"), "mating.p_mate_male_fraction");
    cfg.mating.p_mate_pairs_per_individual = L.num(
        L.key(mat, "mating", "p_mate_pairs_per_individual"), "mating.p_mate_pairs_per_individual");
    cfg.mating.p_mate_size_exponent = L.num(
        L.key(mat, "mating", "p_mate_size_exponent"), "mating.p_mate_size_exponent");
    cfg.mating.male_swarm_reference_size = L.num(
        L.key(mat, "mating", "male_swarm_reference_size"), "mating.male_swarm_reference_size");
    cfg.mating.male_detection_q = L.num(
        L.key(mat, "mating", "male_detection_q"), "mating.male_detection_q");
    cfg.mating.swarm_min_separation_m = L.num(
        L.key(mat, "mating", "swarm_min_separation_m"), "mating.swarm_min_separation_m");
    cfg.mating.swarm_capture_radius_m = L.num(
        L.key(mat, "mating", "swarm_capture_radius_m"), "mating.swarm_capture_radius_m");
    cfg.mating.swarm_olfactory_radius_m = L.num(
        L.key(mat, "mating", "swarm_olfactory_radius_m"), "mating.swarm_olfactory_radius_m");
    cfg.mating.swarm_visual_radius_m = L.num(
        L.key(mat, "mating", "swarm_visual_radius_m"), "mating.swarm_visual_radius_m");
    cfg.mating.swarm_attraction_weight = L.num(
        L.key(mat, "mating", "swarm_attraction_weight"), "mating.swarm_attraction_weight");
    cfg.mating.swarm_attraction_size_exponent = L.num(
        L.key(mat, "mating", "swarm_attraction_size_exponent"), "mating.swarm_attraction_size_exponent");
    cfg.mating.local_swarm_male_offer_factor = L.num(
        L.key(mat, "mating", "local_swarm_male_offer_factor"), "mating.local_swarm_male_offer_factor");
    cfg.mating.male_females_per_night_max = L.integer(
        L.key(mat, "mating", "male_females_per_night_max"), "mating.male_females_per_night_max");
    cfg.mating.swarm_markers_per_km2 = L.num(
        L.key(mat, "mating", "swarm_markers_per_km2"), "mating.swarm_markers_per_km2");
    cfg.mating.swarm_markers_source = L.str(
        L.key(mat, "mating", "swarm_markers_source"), "mating.swarm_markers_source");
    cfg.mating.swarm_size_peak_mean = L.num(
        L.key(mat, "mating", "swarm_size_peak_mean"), "mating.swarm_size_peak_mean");
    cfg.mating.swarm_size_peak_sd = L.num(
        L.key(mat, "mating", "swarm_size_peak_sd"), "mating.swarm_size_peak_sd");
    cfg.mating.swarm_size_peak_max_observed = L.num(
        L.key(mat, "mating", "swarm_size_peak_max_observed"), "mating.swarm_size_peak_max_observed");
    cfg.mating.pairs_per_male_slope = L.num(
        L.key(mat, "mating", "pairs_per_male_slope"), "mating.pairs_per_male_slope");
    cfg.mating.pairs_intercept = L.num(
        L.key(mat, "mating", "pairs_intercept"), "mating.pairs_intercept");
    cfg.mating.swarm_radius_m = L.num(
        L.key(mat, "mating", "swarm_radius_m"), "mating.swarm_radius_m");
    cfg.mating.male_female_detection_distance_m = L.num(
        L.key(mat, "mating", "male_female_detection_distance_m"), "mating.male_female_detection_distance_m");

    // -- geodesy -------------------------------------------------------------
    const YNode* geo = L.section(&root, "geodesy");
    cfg.geodesy.earth_radius_m = L.num(L.key(geo, "geodesy", "earth_radius_m"),
                                       "geodesy.earth_radius_m");
    cfg.geodesy.metres_per_deg_lat = L.num(
        L.key(geo, "geodesy", "metres_per_deg_lat"),
        "geodesy.metres_per_deg_lat");

    // -- ingest --------------------------------------------------------------
    const YNode* ing = L.section(&root, "ingest");
    cfg.ingest.nodata_sentinel = L.num(
        L.key(ing, "ingest", "nodata_sentinel"), "ingest.nodata_sentinel");
    cfg.ingest.nodata_sentinel_int = L.integer(
        L.key(ing, "ingest", "nodata_sentinel_int"),
        "ingest.nodata_sentinel_int");
    cfg.ingest.residential_from_indoor_frac = L.num(
        L.key(ing, "ingest", "residential_from_indoor_frac"),
        "ingest.residential_from_indoor_frac");
    cfg.ingest.coastline_buffer_m = L.num(
        L.key(ing, "ingest", "coastline_buffer_m"),
        "ingest.coastline_buffer_m");
    cfg.ingest.coastline_resolution = L.str(
        L.key(ing, "ingest", "coastline_resolution"),
        "ingest.coastline_resolution");
    cfg.ingest.sea_water_floor = L.num(
        L.key(ing, "ingest", "sea_water_floor"),
        "ingest.sea_water_floor");
    cfg.ingest.cell_size_hint_m = L.num(
        L.key(ing, "ingest", "cell_size_hint_m"), "ingest.cell_size_hint_m");
    cfg.ingest.min_dilation_radius_cells = L.integer(
        L.key(ing, "ingest", "min_dilation_radius_cells"),
        "ingest.min_dilation_radius_cells");
    cfg.ingest.fill_frac_valid_max = L.num(
        L.key(ing, "ingest", "fill_frac_valid_max"),
        "ingest.fill_frac_valid_max");
    cfg.ingest.ocean_mask_threshold = L.num(
        L.key(ing, "ingest", "ocean_mask_threshold"),
        "ingest.ocean_mask_threshold");
    cfg.ingest.land_mask_threshold = L.num(
        L.key(ing, "ingest", "land_mask_threshold"),
        "ingest.land_mask_threshold");
    cfg.ingest.valid_count_epsilon = L.num(
        L.key(ing, "ingest", "valid_count_epsilon"),
        "ingest.valid_count_epsilon");
    cfg.ingest.grid_degrees_step_max = L.integer(
        L.key(ing, "ingest", "grid_degrees_step_max"),
        "ingest.grid_degrees_step_max");
    cfg.ingest.nc_compression_level = L.integer(
        L.key(ing, "ingest", "nc_compression_level"),
        "ingest.nc_compression_level");

    // -- adults --------------------------------------------------------------
    const YNode* ad = L.section(&root, "adults");
    cfg.adults.daily_mort_basal = L.num(
        L.key(ad, "adults", "daily_mort_basal"), "adults.daily_mort_basal");
    cfg.adults.opt_c = L.num(L.key(ad, "adults", "opt_c"), "adults.opt_c");
    cfg.adults.sigma_c = L.num(L.key(ad, "adults", "sigma_c"),
                               "adults.sigma_c");
    cfg.adults.mort_cap = L.num(L.key(ad, "adults", "mort_cap"),
                                "adults.mort_cap");
    cfg.adults.mort_floor = L.num(L.key(ad, "adults", "mort_floor"),
                                  "adults.mort_floor");

    // -- eip -----------------------------------------------------------------
    const YNode* eipn = L.section(&root, "eip");
    cfg.eip.base_c = L.num(L.key(eipn, "eip", "base_c"), "eip.base_c");
    cfg.eip.threshold_gd = L.num(L.key(eipn, "eip", "threshold_gd"),
                                 "eip.threshold_gd");

    // -- transmission --------------------------------------------------------
    const YNode* txn = L.section(&root, "transmission");
    cfg.transmission.beta_hv = L.num(
        L.key(txn, "transmission", "beta_hv"), "transmission.beta_hv");
    cfg.transmission.beta_vh = L.num(
        L.key(txn, "transmission", "beta_vh"), "transmission.beta_vh");
    cfg.transmission.human_incubation_days = L.integer(
        L.key(txn, "transmission", "human_incubation_days"),
        "transmission.human_incubation_days");
    cfg.transmission.human_infectious_days = L.integer(
        L.key(txn, "transmission", "human_infectious_days"),
        "transmission.human_infectious_days");
    cfg.transmission.human_immunity_days = L.integer(
        L.key(txn, "transmission", "human_immunity_days"),
        "transmission.human_immunity_days");
    cfg.transmission.initial_human_prevalence = L.num(
        L.key(txn, "transmission", "initial_human_prevalence"),
        "transmission.initial_human_prevalence");
    cfg.transmission.initial_vector_infected_frac = L.num(
        L.key(txn, "transmission", "initial_vector_infected_frac"),
        "transmission.initial_vector_infected_frac");

    // -- dispersal -----------------------------------------------------------
    const YNode* dsp = L.section(&root, "dispersal");
    cfg.dispersal.wind_migration_prob = L.num(
        L.key(dsp, "dispersal", "wind_migration_prob"),
        "dispersal.wind_migration_prob");
    cfg.dispersal.wind_flight_hours = L.num(
        L.key(dsp, "dispersal", "wind_flight_hours"),
        "dispersal.wind_flight_hours");
    cfg.dispersal.wind_survival = L.num(
        L.key(dsp, "dispersal", "wind_survival"), "dispersal.wind_survival");
    cfg.dispersal.wind_self_speed_ms = L.num(
        L.key(dsp, "dispersal", "wind_self_speed_ms"),
        "dispersal.wind_self_speed_ms");
    cfg.dispersal.flight_hour = L.integer(
        L.key(dsp, "dispersal", "flight_hour"), "dispersal.flight_hour");
    cfg.dispersal.night_start_hour = L.integer(
        L.key(dsp, "dispersal", "night_start_hour"),
        "dispersal.night_start_hour");
    cfg.dispersal.night_end_hour = L.integer(
        L.key(dsp, "dispersal", "night_end_hour"),
        "dispersal.night_end_hour");

    // -- host_seeking --------------------------------------------------------
    const YNode* hs = L.section(&root, "host_seeking");
    cfg.host_seeking.starvation_days = L.integer(
        L.key(hs, "host_seeking", "starvation_days"),
        "host_seeking.starvation_days");
    cfg.host_seeking.indoor_attraction_add = L.num(
        L.key(hs, "host_seeking", "indoor_attraction_add"),
        "host_seeking.indoor_attraction_add");
    cfg.host_seeking.urbanicity_add = L.num(
        L.key(hs, "host_seeking", "urbanicity_add"),
        "host_seeking.urbanicity_add");
    cfg.host_seeking.indoor_fraction_urban = L.num(
        L.key(hs, "host_seeking", "indoor_fraction_urban"),
        "host_seeking.indoor_fraction_urban");
    cfg.host_seeking.indoor_fraction_rural = L.num(
        L.key(hs, "host_seeking", "indoor_fraction_rural"),
        "host_seeking.indoor_fraction_rural");
    cfg.host_seeking.heuristic_mode = L.str(
        L.key(hs, "host_seeking", "heuristic_mode"),
        "host_seeking.heuristic_mode");
    if (cfg.host_seeking.heuristic_mode != "approx" &&
        cfg.host_seeking.heuristic_mode != "oracle") {
        L.bad_type.push_back(
            "host_seeking.heuristic_mode (expected 'approx' or 'oracle', got '" +
            cfg.host_seeking.heuristic_mode + "')");
    }
    cfg.host_seeking.animal_search_radius_m = L.num(
        L.key(hs, "host_seeking", "animal_search_radius_m"),
        "host_seeking.animal_search_radius_m");
    cfg.host_seeking.animal_jump_radius_m = L.num(
        L.key(hs, "host_seeking", "animal_jump_radius_m"),
        "host_seeking.animal_jump_radius_m");
    cfg.host_seeking.animal_ratio_reference = L.num(
        L.key(hs, "host_seeking", "animal_ratio_reference"),
        "host_seeking.animal_ratio_reference");

    // -- oviposition ---------------------------------------------------------
    const YNode* ov = L.section(&root, "oviposition");
    cfg.oviposition.timeout_days = L.integer(
        L.key(ov, "oviposition", "timeout_days"),
        "oviposition.timeout_days");
    cfg.oviposition.perception_radius_m = L.num(
        L.key(ov, "oviposition", "perception_radius_m"),
        "oviposition.perception_radius_m");
    cfg.oviposition.edge_weight = L.num(
        L.key(ov, "oviposition", "edge_weight"), "oviposition.edge_weight");
    cfg.oviposition.none_weight = L.num(
        L.key(ov, "oviposition", "none_weight"), "oviposition.none_weight");

    // -- aquatic_stages ------------------------------------------------------
    const YNode* stg = L.section(&root, "aquatic_stages");
    cfg.aquatic_stages.egg_daily_mort = L.num(
        L.key(stg, "aquatic_stages", "egg_daily_mort"),
        "aquatic_stages.egg_daily_mort");
    cfg.aquatic_stages.pupa_daily_mort = L.num(
        L.key(stg, "aquatic_stages", "pupa_daily_mort"),
        "aquatic_stages.pupa_daily_mort");
    cfg.aquatic_stages.last_larval_instar = L.integer(
        L.key(stg, "aquatic_stages", "last_larval_instar"),
        "aquatic_stages.last_larval_instar");
    cfg.aquatic_stages.salinity_missing_psu = L.num(
        L.key(stg, "aquatic_stages", "salinity_missing_psu"),
        "aquatic_stages.salinity_missing_psu");

    // -- pools / larva / rain_loss / cohort (plan charcas-individuales) -------
    const YNode* pl = L.section(&root, "pools");
    cfg.pools.n0_per_km2 = L.num(L.key(pl, "pools", "n0_per_km2"), "pools.n0_per_km2");
    cfg.pools.area_ln_mu = L.num(L.key(pl, "pools", "area_ln_mu"), "pools.area_ln_mu");
    cfg.pools.area_ln_sigma = L.num(L.key(pl, "pools", "area_ln_sigma"), "pools.area_ln_sigma");
    cfg.pools.area_min_m2 = L.num(L.key(pl, "pools", "area_min_m2"), "pools.area_min_m2");
    cfg.pools.area_max_m2 = L.num(L.key(pl, "pools", "area_max_m2"), "pools.area_max_m2");
    cfg.pools.area_xi_correlation = L.num(
        L.key(pl, "pools", "area_xi_correlation"), "pools.area_xi_correlation");
    cfg.pools.block_degrees = L.num(L.key(pl, "pools", "block_degrees"), "pools.block_degrees");
    cfg.pools.water_block_min_fraction = L.num(
        L.key(pl, "pools", "water_block_min_fraction"), "pools.water_block_min_fraction");
    cfg.pools.shoreline_width_m = L.num(
        L.key(pl, "pools", "shoreline_width_m"), "pools.shoreline_width_m");
    const YNode* lv = L.section(&root, "larva");
    cfg.larva.survival_s0 = L.num(L.key(lv, "larva", "survival_s0"), "larva.survival_s0");
    cfg.larva.capacity_per_m2 = L.num(L.key(lv, "larva", "capacity_per_m2"), "larva.capacity_per_m2");
    const YNode* rl = L.section(&root, "rain_loss");
    cfg.rain_loss.l_max = L.num(L.key(rl, "rain_loss", "l_max"), "rain_loss.l_max");
    cfg.rain_loss.q_ref = L.num(L.key(rl, "rain_loss", "q_ref"), "rain_loss.q_ref");
    cfg.rain_loss.stage_ratio_l1 = L.num(L.key(rl, "rain_loss", "stage_ratio_l1"), "rain_loss.stage_ratio_l1");
    cfg.rain_loss.stage_ratio_l2 = L.num(L.key(rl, "rain_loss", "stage_ratio_l2"), "rain_loss.stage_ratio_l2");
    cfg.rain_loss.stage_ratio_l3 = L.num(L.key(rl, "rain_loss", "stage_ratio_l3"), "rain_loss.stage_ratio_l3");
    cfg.rain_loss.stage_ratio_l4 = L.num(L.key(rl, "rain_loss", "stage_ratio_l4"), "rain_loss.stage_ratio_l4");
    cfg.rain_loss.egg_ratio = L.num(L.key(rl, "rain_loss", "egg_ratio"), "rain_loss.egg_ratio");
    cfg.rain_loss.pupa_ratio = L.num(L.key(rl, "rain_loss", "pupa_ratio"), "rain_loss.pupa_ratio");
    const YNode* co = L.section(&root, "cohort");
    cfg.cohort.merge_tolerance = L.num(L.key(co, "cohort", "merge_tolerance"), "cohort.merge_tolerance");
    cfg.cohort.merge_lnp_tolerance = L.num(
        L.key(co, "cohort", "merge_lnp_tolerance"), "cohort.merge_lnp_tolerance");

    // -- thermal -------------------------------------------------------------
    const YNode* thm = L.section(&root, "thermal");
    cfg.thermal.efd_max_eggs_per_day = L.num(
        L.key(thm, "thermal", "efd_max_eggs_per_day"),
        "thermal.efd_max_eggs_per_day");
    cfg.thermal.efd_tmin_c = L.num(L.key(thm, "thermal", "efd_tmin_c"),
                                   "thermal.efd_tmin_c");
    cfg.thermal.efd_tmax_c = L.num(L.key(thm, "thermal", "efd_tmax_c"),
                                   "thermal.efd_tmax_c");
    cfg.thermal.efd_topt_c = L.num(L.key(thm, "thermal", "efd_topt_c"),
                                   "thermal.efd_topt_c");
    cfg.thermal.egg_development_tmin_c = L.num(
        L.key(thm, "thermal", "egg_development_tmin_c"),
        "thermal.egg_development_tmin_c");
    cfg.thermal.egg_development_tmax_c = L.num(
        L.key(thm, "thermal", "egg_development_tmax_c"),
        "thermal.egg_development_tmax_c");
    cfg.thermal.egg_development_scale = L.num(
        L.key(thm, "thermal", "egg_development_scale"),
        "thermal.egg_development_scale");
    cfg.thermal.larva_development_tmin_c = L.num(
        L.key(thm, "thermal", "larva_development_tmin_c"),
        "thermal.larva_development_tmin_c");
    cfg.thermal.larva_development_tmax_c = L.num(
        L.key(thm, "thermal", "larva_development_tmax_c"),
        "thermal.larva_development_tmax_c");
    cfg.thermal.larva_development_scale = L.num(
        L.key(thm, "thermal", "larva_development_scale"),
        "thermal.larva_development_scale");
    cfg.thermal.pupa_development_tmin_c = L.num(
        L.key(thm, "thermal", "pupa_development_tmin_c"),
        "thermal.pupa_development_tmin_c");
    cfg.thermal.pupa_development_tmax_c = L.num(
        L.key(thm, "thermal", "pupa_development_tmax_c"),
        "thermal.pupa_development_tmax_c");
    cfg.thermal.pupa_development_scale = L.num(
        L.key(thm, "thermal", "pupa_development_scale"),
        "thermal.pupa_development_scale");

    // -- gonotrophic ---------------------------------------------------------
    const YNode* gon = L.section(&root, "gonotrophic");
    cfg.gonotrophic.cycle_duration_days = L.num(
        L.key(gon, "gonotrophic", "cycle_duration_days"),
        "gonotrophic.cycle_duration_days");
    cfg.gonotrophic.first_cycle_days = L.num(
        L.key(gon, "gonotrophic", "first_cycle_days"),
        "gonotrophic.first_cycle_days");
    cfg.gonotrophic.feeding_success_rate = L.num(
        L.key(gon, "gonotrophic", "feeding_success_rate"),
        "gonotrophic.feeding_success_rate");
    cfg.gonotrophic.egg_batch_mean = L.integer(
        L.key(gon, "gonotrophic", "egg_batch_mean"),
        "gonotrophic.egg_batch_mean");
    cfg.gonotrophic.egg_batch_n = L.integer(
        L.key(gon, "gonotrophic", "egg_batch_n"),
        "gonotrophic.egg_batch_n");
    cfg.gonotrophic.egg_batch_min = L.integer(
        L.key(gon, "gonotrophic", "egg_batch_min"),
        "gonotrophic.egg_batch_min");
    cfg.gonotrophic.egg_batch_max = L.integer(
        L.key(gon, "gonotrophic", "egg_batch_max"),
        "gonotrophic.egg_batch_max");
    cfg.gonotrophic.resting_duration_days = L.num(
        L.key(gon, "gonotrophic", "resting_duration_days"),
        "gonotrophic.resting_duration_days");
    cfg.gonotrophic.require_insemination = L.boolean(
        L.key(gon, "gonotrophic", "require_insemination"),
        "gonotrophic.require_insemination");

    // -- mobility (plan individualization-paso-2d, section 4.4) --------------
    // Phase order DAY, EVENING, NIGHT, DAWN; sex order female, male.
    const YNode* mob = L.section(&root, "mobility");
    cfg.mobility.out_radius_person_m = L.num(
        L.key(mob, "mobility", "out_radius_person_m"), "mobility.out_radius_person_m");
    cfg.mobility.male_fraction_default = L.num(
        L.key(mob, "mobility", "male_fraction_default"), "mobility.male_fraction_default");
    {
        static const char* const kPhases[4] = {"DAY", "EVENING", "NIGHT", "DAWN"};
        static const char* const kSexes[2] = {"female", "male"};
        const YNode* outf = L.key(mob, "mobility", "out_fraction");
        const YNode* indf = L.key(mob, "mobility", "indoor_fraction");
        for (size_t p = 0; p < 4; ++p) {
            const std::string pname = kPhases[p];
            const YNode* row = L.key(outf, "mobility.out_fraction", kPhases[p]);
            for (size_t x = 0; x < 2; ++x) {
                const std::string dotted =
                    "mobility.out_fraction." + pname + "." + kSexes[x];
                cfg.mobility.out_fraction[p][x] =
                    L.num(L.key(row, "mobility.out_fraction." + pname, kSexes[x]), dotted);
            }
            cfg.mobility.indoor_fraction[p] = L.num(
                L.key(indf, "mobility.indoor_fraction", kPhases[p]),
                "mobility.indoor_fraction." + pname);
        }
    }

    L.raise();

    // -- derived values (plan §9.5: never stored in the YAML) ---------------
    cfg.habitat_types.num_persistent = 0;
    std::fill(cfg.habitat_types.persistent_zone.begin(),
              cfg.habitat_types.persistent_zone.end(), false);
    for (const auto& kv : cfg.habitat_types.dynamics) {
        if (kv.second == "persistent") ++cfg.habitat_types.num_persistent;
        if (const auto zone = zone_id_of_habitat(kv.first);
            zone.has_value()) {
            cfg.habitat_types.persistent_zone[static_cast<size_t>(*zone)] =
                kv.second == "persistent";
        }
    }

    return cfg;
}

// ---------------------------------------------------------------------------
// Path resolution + singleton
// ---------------------------------------------------------------------------

static std::string exe_dir() {
#ifdef _WIN32
    char buf[MAX_PATH];
    GetModuleFileNameA(nullptr, buf, MAX_PATH);
    std::string full = buf;
    const size_t slash = full.find_last_of("\\/");
    return slash == std::string::npos ? "." : full.substr(0, slash);
#elif defined(__APPLE__)
    uint32_t size = 0;
    _NSGetExecutablePath(nullptr, &size);
    std::string full(size + 1, '\0');
    if (_NSGetExecutablePath(full.data(), &size) != 0) return ".";
    full.resize(std::strlen(full.data()));
    const size_t slash = full.find_last_of('/');
    return slash == std::string::npos ? "." : full.substr(0, slash);
#else
    std::array<char, PATH_MAX> buf{};
    const ssize_t n = ::readlink("/proc/self/exe", buf.data(), buf.size() - 1);
    if (n <= 0) return ".";
    std::string full(buf.data(), static_cast<size_t>(n));
    const size_t slash = full.find_last_of('/');
    return slash == std::string::npos ? "." : full.substr(0, slash);
#endif
}

std::string executable_dir() { return exe_dir(); }

std::string resolve_config_path() {
    if (const char* env = std::getenv("MAL_MODEL_CONSTANTS")) {
        return env;
    }
    std::string dir = exe_dir();
    std::string previous;
    for (int depth = 0; depth < 8; ++depth) {
        for (const char* candidate :
             {"config/model_constants.yaml", "model_constants.yaml",
              "mal-core/config/model_constants.yaml"}) {
            const std::string p = dir + "/" + candidate;
            std::ifstream fh(p);
            if (fh.good()) return p;
        }
        const size_t slash = dir.find_last_of('/');
        if (slash == std::string::npos) break;
        const std::string parent = dir.substr(0, slash);
        if (parent == previous) break;
        previous = dir;
        dir = parent;
        if (dir.empty() || dir == "/") break;
    }
    throw ConfigError(
        "model_constants.yaml not found: set MAL_MODEL_CONSTANTS or place "
        "config/model_constants.yaml next to the binary");
}

ModelConfig& mutable_config_for_state_api();   // forward: defined below

ModelConfig& mutable_config_for_state_api() {
    static ModelConfig cfg = []() {
        const std::string path = resolve_config_path();
        std::clog << "model_constants: " << path << "\n";
        return parse_config_file(path);
    }();
    return cfg;
}

const ModelConfig& load_config() { return mutable_config_for_state_api(); }



}  // namespace mal_abm_fast
