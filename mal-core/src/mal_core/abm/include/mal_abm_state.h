/* SPDX-License-Identifier: MIT */
/*
 * mal_abm_state.h -- the plain C ABI of the ABM state API (library mal_abm_state_capi).
 *
 * Plan abm-en-directo, F0b. This is the only door a non-C++ program (the Rust crate of F1, a ctypes test) uses to
 * drive the engine. It is a thin layer over the library mal_abm_state_core: it knows nothing of Python, and no
 * C++ exception ever crosses it.
 *
 * ---- Shape -----------------------------------------------------------------------------------------------
 *   mal_abm_state_create   builds an engine from its configuration (JSON text: the same dict `create_engine_cli`
 *                          takes, e.g. the keys of `malariasim abm`);
 *   mal_abm_state_call     one entry point for every operation, by name, with JSON arguments;
 *   mal_abm_state_stop_now / _is_running / _completed_days   the three operations that may be called from
 *                          another thread while a day is being computed;
 *   mal_abm_state_destroy  ends the engine; mal_abm_state_free_string  gives back every string the library returned.
 *
 * ---- JSON envelope ---------------------------------------------------------------------------------------
 * Every JSON string the library returns is one of
 *   {"ok":true,"result":<value>}
 *   {"ok":false,"error":{"code":<int>,"token":"<TOKEN>","message":"<text>"}}
 * `code` is the stable number of `token` (table below, also returned by mal_abm_state_code_table()). Numbers are
 * never reused. A caller compares the CODE (or the token), never the message. Codes:
 *    1 RUN_IN_PROGRESS   2 ENGINE_BROKEN   3 DAY_PASSED        4 RUN_ENDED          5 DAY_UNAVAILABLE
 *    6 NOT_FOUND         7 OUT_OF_MAP      8 WRONG_TYPE        9 WRONG_VALUE       10 READ_ONLY
 *   11 IMMUTABLE_FIELD  12 DERIVED_FIELD  13 REMOVE_NOT_SUPPORTED  14 CONSTANT_NOT_DELETABLE
 *   15 CAPACITY_EXCEEDED 16 POPULATION_MAX 17 NOT_IMPLEMENTED 18 ENGINE_FAILED   (1000: a token outside the table)
 * Besides the refusals of the engine, the layer itself uses: WRONG_VALUE (a NULL engine or operation name),
 * WRONG_TYPE (arguments that are not a JSON object, or a field of the wrong type or missing), NOT_IMPLEMENTED
 * (an unknown operation name), ENGINE_FAILED (any other failure, including a non-std exception).
 *
 * ---- Operations of mal_abm_state_call (arguments are one JSON object; "{}" or NULL when none) ---------------
 *  run control   run_until {day} -> {day, warnings[]}   continue_run {until?} -> {day, warnings[]}
 *                (both run whole days and return when the day is reached, the run ends, or stop_now is seen at a
 *                day boundary; a failure of the engine is the error POPULATION_MAX or ENGINE_FAILED)
 *                max_days {} -> int   is_broken {} -> bool   broken_day {} -> int   last_warnings {} -> [str]
 *  readings      read_mosquitos, read_people, read_pools, read_cohorts, read_swarms, read_stats, read_summary,
 *                read_constants (every entry of the constants also carries `edit_refusal`: the reason a change is refused
 *                now whatever its value, null when the constant can be changed),
 *                read_density_grid, grid_shape, read_constants, read_edit_log  {}        -> list or object
 *                read_bites {day?}   read_kind {kind}   read_one {kind,id}   read_mark {kind}
 *                read_in_cells {kind,cells:[[r,c],...]}   read_forcing {day,cell:[r,c],var} -> number or null
 *                read_view {rows:[r0,r1], cols:[c0,c1], limit, people?:bool} -> {rows, cols, mosquitoes[], mosquitoes_total,
 *                  people[], people_total, pools[], pools_total, swarms[], swarms_total, bites[], bites_total, *_stride}: the
 *                  individuals of an inclusive rectangular view, one pass per kind; each item has its "cell" and
 *                  "frac" = [fx, fy] inside the cell (fx from the west border, fy from the north border). A kind with
 *                  more than `limit` items is sampled at a fixed stride (`*_stride` > 1); `*_total` counts them all.
 *                  `people` is read only when true (transmission); `swarms` lists only the sites with males (occupancy).
 *                  Added in version 1 (additive: no operation or field changed meaning).
 *                read_cell_layers {humans?:bool} -> {pools: [[row,col,pools,wet,with_immatures]], humans:
 *                  [[row,col,S,E,I,R]] by home cell, or null (no human population, or humans:false)}: the per-cell
 *                  layers of the whole map. Additive, as above.
 *  edits         change_constant {path,value}   override_forcing {day,cell:[r,c],var,value}
 *                add_entity {kind,data:{...}} -> {id}   remove_entity {kind,id}
 *                edit_entity {kind,ident,changes:{...}}   write_outputs {}
 *  The operations are those of the Python module `mal_abm_state` (same names, same meaning, same refusals) plus
 *  `read_summary` and `read_cell_layers`, which the Python module exposes too: `read_summary`: {day, females, males, infectious, eggs, larvae, pupae, wet_pools, pools,
 *  pools_with_immatures, rain_mm, temperature_c, moisture_z, transmission, people} (the "Now" panel and the weather of the
 *  GIF; `day` is the number of completed days it describes). rain_mm and temperature_c are land means of the day
 *  (null when the grid does not carry them); moisture_z is the mean of the pluvial moisture z in [0,1] (null when
 *  there is no pluvial cell); transmission is null without a transmission model, else
 *  {human_s, human_e, human_i, human_r, vector_i, bites, bites_human, bites_animal} of the day (bites: the bites of that
 *  day, all hosts; bites_human + bites_animal = bites).
 *  `kind` of a reading is one of "mosquito", "persona", "picadura", "charca", "cohorte", "enjambre",
 *  "estadistica"; of an edit, one of "mosquito", "persona", "charca", "cohorte", "enjambre". A cell is the array [row, col] (never a tuple). Operations of the Python module that have no
 *  place here: launch/stop_in/wait_idle/release_*, the debug and legacy consumers.
 *
 * ---- NaN and infinity ------------------------------------------------------------------------------------
 * JSON has no NaN. Every non-finite number the engine produces (e.g. read_forcing of a cell with no data) is
 * written as `null`; a reader must treat `null` where a number is expected as "no value". Input is parsed as
 * strict JSON, so a NaN cannot be sent: `null` where a number is required is WRONG_TYPE.
 *
 * ---- Threads ---------------------------------------------------------------------------------------------
 *  - Everything done through mal_abm_state_call on ONE engine is serialized by the library (a mutex per
 *    engine): run_until, readings and edits never overlap, whatever the threads. A call made while a day is
 *    being computed by another thread waits for the call in progress to return (up to one day, or the whole
 *    run_until target); it does NOT fail with RUN_IN_PROGRESS. To read during a run, run day by day.
 *  - mal_abm_state_stop_now, _is_running and _completed_days take no lock and may be called at any time from
 *    any thread, including while another thread is inside run_until. stop_now is honoured at the end of the day
 *    in progress, never in the middle of a day; a stop_now sent while no run is in progress is lost (run_until
 *    clears the flag when it starts).
 *  - mal_abm_state_destroy must not run concurrently with any other call on that engine: stop the threads that
 *    use it first. It sends stop_now and waits for a call in progress (at most one day) before ending the engine.
 *  - The engine uses OpenMP (the `threads` key of the configuration; exact repeatability needs the same value).
 *  - D1 (interim): the constants of the engine live in a process-wide configuration that each day installs
 *    under a global lock, so two engines in one process take turns: they are correct, not parallel. Creating an
 *    engine (slow: it reads the data) holds the same lock.
 *  - Do not load libtorch (or any other second OpenMP runtime) in the process that loads this library.
 *
 * ---- Memory ----------------------------------------------------------------------------------------------
 * Every `char*` returned (mal_abm_state_call, mal_abm_state_create's `out_json`, mal_abm_state_code_table) is
 * allocated by the library, NUL-terminated UTF-8, owned by the caller, and must be released exactly once with
 * mal_abm_state_free_string (never with the caller's own free). NULL is returned only when memory is exhausted.
 * Strings passed in are copied; the library keeps no pointer to them. The engine handle is released only by
 * mal_abm_state_destroy (explicit: it ends the engine, its session and its output files).
 */
#ifndef MAL_ABM_STATE_H
#define MAL_ABM_STATE_H

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32)
#define MAL_ABM_STATE_API __declspec(dllexport)
#else
#define MAL_ABM_STATE_API __attribute__((visibility("default")))
#endif

/* Version of this ABI; it changes when a function or the meaning of an operation changes incompatibly. */
#define MAL_ABM_STATE_ABI_VERSION 1

/* The engine. Opaque. */
typedef struct mal_abm_state mal_abm_state;

MAL_ABM_STATE_API int mal_abm_state_abi_version(void);

/*
 * Builds an engine from `config_json` (a JSON object). Returns 0 and sets *out_engine on success, otherwise the
 * code of the error and *out_engine = NULL. `out_json` (may be NULL) receives the envelope: on success
 * {"ok":true,"result":{"max_days":N,"completed_days":0}}. Slow (reads the data).
 */
MAL_ABM_STATE_API int mal_abm_state_create(const char* config_json, mal_abm_state** out_engine, char** out_json);

/* Runs one operation. Always returns an envelope (see above). Thread-safe per engine (serialized). */
MAL_ABM_STATE_API char* mal_abm_state_call(mal_abm_state* engine, const char* op, const char* args_json);

/* Callable at any time from any thread, with no lock. -1 for a NULL engine. */
MAL_ABM_STATE_API int mal_abm_state_stop_now(mal_abm_state* engine);        /* 0 on success */
MAL_ABM_STATE_API int mal_abm_state_is_running(const mal_abm_state* engine); /* 1 or 0 */
MAL_ABM_STATE_API int mal_abm_state_completed_days(const mal_abm_state* engine);

/* The table token -> code as a JSON object {"RUN_IN_PROGRESS":1,...}. */
MAL_ABM_STATE_API char* mal_abm_state_code_table(void);

/* Ends the engine (a NULL pointer is accepted and ignored). Never throws. */
MAL_ABM_STATE_API void mal_abm_state_destroy(mal_abm_state* engine);

/* Releases a string returned by this library (a NULL pointer is accepted). */
MAL_ABM_STATE_API void mal_abm_state_free_string(char* s);

#ifdef __cplusplus
}
#endif

#endif /* MAL_ABM_STATE_H */
