<!-- Protected file. Edits require explicit user approval (project convention — pi has no edit-permission enforcement). -->

# MalariaSentinel — Agent Guide

## What this project is

**MalariaSentinel is a malaria Sentinel / Decision Support System (SDSS) for malaria elimination.** It is the "Centinela" — a framework that ingests spatial and epidemiological data, models transmission risk, and surfaces actionable insights to support elimination programmes in target regions.

**The reference framework is the SDSS for malaria elimination proposed by Kelly et al. (2012)** — see `papers/spatial-analysis/MalariaEliminationWithSpatialDecisionSupportSystems.md`. That paper argues for a spatial decision support framework that integrates surveillance, targeted interventions, and service delivery in endemic settings. The Centinela is the engineering realisation of that framework, parameterised for specific regions (Ghana being the first working case).

- **Stack**: Python (uv workspace).
- **Layout**: monorepo with 5 packages (see "Monorepo layout" below).
- **Runtime**: pi is the agent harness. Project configuration lives in `.pi/` (settings.json with pinned packages, subagents in `.pi/agents/`, skills in `.pi/skills/`, MCP in `.pi/mcp.json`); the EGM design-review bundle is vendored at `.pi/egm/`.

## How to build, test, run

```bash
# Sync the workspace
uv sync --all-packages

# Build the ABM inputs for accra-coastal-test (data plan: docs/plans/in-process/datos-download-ingest.md)
malariasim download --aoi accra-coastal-test --years 2024 --months 1,2,3
malariasim ingest --aoi accra-coastal-test

# Run the Ghana simulation (via mal-core CLI)
malariasim abm --aoi ghana --days 30
malariasim score --run-dir runs/abm --tier fast
malariasim train --run-dir runs/abm --epochs 50
malariasim predict --aoi ghana --year 2026

# Run dataset exploration
cd mal-data-explorer
uv run python 03_map_ghana.py
uv run python 12_bias_plot.py

# Download data for an AOI
malariasim download --aoi ghana --datasets era5 --outputs wind_6hourly --years 2024,2025

# Validate data completeness
uv run python -c "from mal_core.download.manifest import validate_completeness; print(validate_completeness('ghana'))"

# Run the scoring unit tests
cd mal-core && uv run pytest tests -k scoring -v
```

## Monorepo layout

| Package | Role | Internal deps |
|---|---|---|
| `mal-commonlib/` | Shared config, paths, data utilities and the dataset loaders. | — |
| `mal-core/` | The pipeline: download, ingest, ABM, scoring, training, prediction. | commonlib |
| `mal-execution/` | CLI entrypoints, batch jobs. | core + commonlib |
| `mal-data-explorer/` | Dataset visualisation, mapping, bias analysis. | — |
| `mal-ui/` | Live interface: Tauri app and TypeScript frontend over the ABM engine's C ABI (not a uv member). | — |
| `social-networks/` | Experiment: a social-network agent, outside the pipeline. | — |
| `data/`, `papers/`, `terrain/`, `runs/` | Datasets, papers, DEM tiles, experiment outputs (mostly gitignored). | — |

The workspace root's `pyproject.toml` is the sixth one: it declares the
workspace (`[tool.uv.workspace]`, five members), the shared dependency set and
the sync profiles; each package below has its own.

**Dependency rule**: nothing depends on research/script packages. When research code stabilises, promote to `mal-core` or `mal-commonlib` and update `mal-execution` scripts to use the promoted modules.

**Naming**: branches/PRs use `common/`, `core/`, `exec/`, `sim/`, `data/`, `docs/`. Python modules use `mal_commonlib.*`, `mal_core.*`, `mal_cli.*`.

## Experiments vs core

The monorepo separates **production code** (the Centinela) from **experiments** (proof-of-concept work that informs the Centinela's design). This separation is structural, not aspirational — promotion is one-way and explicit.

| Tier | Packages | Purpose | Promotion? |
|---|---|---|---|
| **Core (the Centinela)** | `mal-commonlib/`, `mal-core/`, `mal-execution/` | Stable, reusable code that makes up the SDSS. `mal-core` is empty at the start of the project and is populated by promoting stable parts from experiments. `mal-execution` holds CLI scripts that call into `mal-core` and `mal-commonlib`. | Receives code from experiments. |
| **Experiments** | `social-networks/`, `mal-data-explorer/` | Hypothesis-driven, replaceable work that explores one approach to one piece of the SDSS. `social-networks/` is a social-network agent experiment. `mal-data-explorer` is a dataset visualisation + bias-analysis sandbox. Both depend on `mal-commonlib` but NOT on each other and NOT on `mal-core`. | Each experiment either dies (gets archived) or **promotes** parts of itself into `mal-core` or `mal-commonlib` (see "Promotion flow" below). |
| **Infrastructure** | `data/`, `papers/`, `terrain/`, `runs/` | Not part of the Centinela's runtime. Input data, research papers, terrain, and experiment outputs. | Never promoted. |

**The `mal-core` directory is the goal of the project.** Every stable function in the Centinela should eventually live there or in `mal-commonlib`. Experiments exist to discover what should go into core, and to be deleted once their insight has been promoted.

**Naming tells you which tier a package is in**:
- `mal-core`, `mal-commonlib`, `mal-execution` → core tier.
- `mal-<topic>-explorer` → experiment tier. New experiments follow this pattern.

## Promotion flow

Promotion moves stable, useful code from an experiment into the core tier. It is one-way (no demotion) and explicit (no auto-promotion).

1. **Verify the experiment works end-to-end** on real data. Tests pass, results are reproducible.
2. **Identify the stable parts** — functions, classes, modules that are not specific to the experiment's hypothesis and would be useful in the next experiment or in the Centinela.
3. **Refactor** those parts into the right home in `mal-core/` or `mal-commonlib/`. Add unit tests. Update any `pyproject.toml` deps.
4. **Delete the original code** from the experiment package. Leave a one-line comment pointing to the new location.
5. **Update `mal-execution/`** scripts to use the promoted module. The experiment may keep a thin wrapper for its own use, but the canonical implementation lives in core.

**Decision table: what goes where when promoting?**

| Stable code from experiment | Lives in |
|---|---|
| Configuration, paths, data utilities (no domain logic) | `mal-commonlib/` |
| Pipeline logic (a complete, reusable piece of the Centinela) | `mal-core/` |
| A CLI script that orchestrates the pipeline | `mal-execution/scripts/` |

**When NOT to promote**: code that is tied to the experiment's specific hypothesis (e.g., Ghana-specific terrain processing that won't generalise to another region), code that is exploratory (changes too fast to be "stable"), code that has no tests.

## Important tools (use these)

| Tool | Use it for | Notes |
|---|---|---|
| `read`, `write`, `edit` | File I/O. | Edits to protected files (below) need explicit user approval. |
| `bash` | Running shell commands. **Git lives here.** | `git ps` for force-with-lease pushes. `git diff`, `git log`, `git status` are safe. Destructive commands (`rm -r*`, `sudo`) trigger a pi-sessions confirmation dialog the user must approve. |
| `grep`, `find` | Finding content and files. | |
| `web_search` | Current information outside the repo. | Bing-backed extension (`web-search.ts`); returns snippets + URLs, not full pages. |
| `/skill:<name>` | Load a specialised skill on demand. | Skills live in `.pi/skills/` plus `.pi/egm/skills`. Most skills are manual-invocation only — ask the user to run `/skill:`. |
| `Agent` | Delegating to a subagent (`subagent_type`). Subagents get a brief, not the full conversation; fresh context by default. **Multiple `Agent` calls in one message run in parallel.** | Subagent types live in `.pi/agents/*.md` (incl. the EGM reviewers). `steer_subagent` redirects a running agent; `get_subagent_result` fetches a background result. |
| `SubagentWorkflow` | Deterministic multi-agent workflows (pipeline/parallel fan-out). | Only when the user explicitly opts into multi-agent scale. |
| `ctx_search` / `ctx_memory` / `ctx_note` / `ctx_expand` / `ctx_reduce` | Magic Context: archive search, project memory, session notes, transcript expansion, desk cleanup. | From the `@cortexkit/pi-magic-context` package. |
| `codemode` | Run JS that batches tool calls; also the bridge to MCP tools (e.g. playwright). | |
| `search_graph`, `query_graph`, `trace_path`, `get_code_snippet`, … | codebase-memory knowledge graph (17 tools). | From `cbmem.ts`; requires the `codebase-memory-mcp` binary installed on the machine. |

## Protected files (project convention — pi has no edit-permission enforcement)

| Path | Why |
|---|---|
| `AGENTS.md` | This file — the agent's own instructions. |
| `.gitignore` | Affects git tracking. |
| `data/` | Datasets. Prevents accidental edits. |

**Rules**:
- Every edit to a protected path is a real question. The user approves or denies. If denied, stop.
- Don't retry with a different phrasing. Don't batch the change with another edit. Don't delegate the edit to a subagent to bypass the prompt.
- Adding a new protected file = add the path to the table above and state it to the user.

## The documentation layer

The conceptual documents under `docs/concepts/` are the reference for what
each stage of the pipeline does: one document per stage (`download`,
`ingest`, `abm`, `scoring`, `training`, `prediction`), each with its question
set beside it, and `docs/concepts/README.md` as the stance note that governs
how they are written.

Every value a document states is generated from the code
(`tools/gen_concepts_values.py`): a value the code changes breaks the
document's build instead of making the document quietly wrong. Each document
states its own precedence rule — values from `model_constants.yaml`, contract
names and versions from the generated contract table, semantics from the
document — and where two of them disagree, the lower authority is the bug.

The nine hand-written specifications under `docs/specs/` were retired in
favour of these documents. What each of their assertions became is recorded
in `docs/plans/in-process/spec-retirement-ledger.md`.

Two reviews run on every pull request, and both are advisors: they comment,
they never block, and they never require a file to change.

| review | what it asks | where it is described |
|---|---|---|
| the coherence review | does a document still match the code it describes? | `docs/concepts/coherence-review.md` |
| the agentic review | is the change documented, and does the documentation still say what the code does? | `docs/concepts/agentic-review.md` |

The agentic review runs three language-model reviewers over the pull request
(one lens each: documentation, structure, claims) with read-only tools. It
authenticates with OIDC: the run exchanges the identity token that GitHub
issues it for an access token that lasts an hour, so the repository stores no
credential at all; without that exchange the review is skipped and the pull
request is unaffected. A change that alters the shape of a stage — a default,
a contract, a channel list, an input or an output — must change the document
that states it in the same pull request: the mechanical gates cannot see it,
and the agentic review only reports it.

## The EGM flow: every artefact is temporary except the draft

**This applies whenever the EGM skills are used** (`egm-brainstorm`,
`egm-draft`, and the Goldfish reviewers behind them).

The EGM flow is: **brainstorm → RFC brief → drafted plan → implementation.**

| Artefact | Where it lives | Lifetime |
|---|---|---|
| The brainstorm brief and its companions (`*.decisions.md`, `*.odd-method.md`, `*.raw.md`) | working directory | **Temporary.** Consumed by the drafting step; deleted once the draft is written. |
| The RFC brief | `docs/designs/<feature>.md` | **Temporary.** It is the input to the drafting step, not the deliverable. When the draft exists, the brief is deleted — it survives in the git history. |
| **The draft (the plan)** | `docs/plans/in-process/<feature>.md` | **The only durable artefact.** It stays in `in-process/` until it is executed, and moves to `docs/plans/completed/<feature>.md` when the EGM process finishes. |

Rules:

1. **The draft is the deliverable.** It must be self-contained: everything it
   needs (the analysis, the alternatives, the decisions, the stance) goes into
   it — as sections or appendices. It must not link to a brief that is about to
   be deleted.
2. **Delete the brief once the draft is written.** Two documents stating the
   same thing with different wording is the failure mode this rule exists to
   prevent: the second one is never updated, and the two drift apart. When
   they disagree, an agent cannot tell which is current.
3. **Move the plan when the process ends.** In-process while it is being
   executed; `completed/` once it is done. `docs/plans/in-process/` means
   "being executed", `docs/plans/completed/` means "executed" — never leave a
   finished plan in `in-process/`.
4. **Nothing else survives.** The review reports, the intermediate drafts, the
   working copies: delete them. Before deleting, make sure the content that
   matters is in the plan (appendices) or already in the git history.

`docs/designs/SITEMAP.md` is the registry for briefs in that directory; a
brief that has been drafted is listed as a drafted plan, not as a design.

## Where knowledge lives

| What | Where |
|---|---|
| Procedural how-to (build, test, push, conventions) | This file (`AGENTS.md`). |
| Project-specific durable facts | GitHub issues, milestones, and PR descriptions. |
| Session working notes and summaries | The session's own context (auto-compacted by pi / Magic Context). |
| What a stage of the pipeline does | `docs/concepts/<stage>/` — the conceptual document and its question set. |

## Decision table: where does this go?

| If you want to… | Do this | Not this |
|---|---|---|
| Add a stable helper (reusable, no domain) | Put it in `mal-commonlib/`. | Don't put it in `social-networks/` (experiment) or `mal-core/` if it's not stable yet. |
| Add a CLI script | Put it in `mal-execution/scripts/`. | Don't put a batch job in `mal-core/` (core is library, not scripts). |
| Run a Ghana-specific experiment | Put it in `mal-data-explorer/` or `social-networks/` (experiment tier). | Don't run it inline in `mal-execution/`; that tier is for production. |
| Run a dataset visualisation / bias analysis | Put it in `mal-data-explorer/`. | Don't put it in `mal-core/`; that's for reusable pipeline logic. |
| Promote stable code from an experiment to core | Follow the "Promotion flow" above. | Don't copy-and-tweak — refactor + tests + delete the original. |
| Ask a one-off question | Ask directly in your reply. | Don't guess on irreversible choices. |
| Delegate a multi-step task | Use `Agent` with a `subagent_type`. | Don't do it in this context if the work needs a fresh window. |
| Execute N independent subtasks | Run them in one message: parallel `Agent` calls + parallel read/grep. | Don't serialise them across N turns. |
| Edit a protected file | Ask the user explicitly (project convention — no tool enforcement). | Don't delegate the edit to bypass the ask. |
| Push to remote after a rewrite | `git ps origin main` (force-with-lease). | Don't use `git push --force`. |

## Data format conventions

The manifest (`data/<aoi>/manifest.json`) is the **single source of truth** for an AOI's data inventory. The schema and the naming conventions are described in `docs/concepts/download/download.tex`; the code that owns them is `mal-core/src/mal_core/download/manifest.py` and `mal-core/tests/test_manifest.py`.

**Standard naming**:
- Time-series: `<aoi>_<product>_<year>.<ext>` (one file per year)
- Static: `<aoi>_<product>.<ext>` (one file per AOI)

**DOWNLOADER dict**: every loader module exports a `DOWNLOADER` dict with `name`, `outputs` (callable map), and `manifest_keys` (output→manifest key map). See `docs/concepts/download/download.tex` and `mal-core/tests/test_download_contract.py`.

**Loading is not downloading**: the loaders in `mal_commonlib.data.loaders` always fetch from the provider; there is no `load_or_download` symbol. The manifest is *written* by the download runner and *read* by the consumers. Never hardcode paths; resolve them from the manifest.

**ABM manifest mode**: `run_abm_from_manifest()` reads manifest, validates completeness, resolves paths, builds the engine in-process through the Handle (`create_engine_cli(config)` of the `mal_abm_state` module: one typed dict, with an optional inline `world`; an ensemble runs one Python process per rollout). Run `malariasim abm --aoi <aoi>` directly (CLI subcommand per stage).

**Adding a new dataset**: create loader module with `DOWNLOADER` dict → register in `registry.py` → run `malariasim download` → mark `required_for_abm` if ABM needs it. See `docs/concepts/download/download.tex` (the registry and the loader table) and `mal-core/src/mal_core/download/registry.py`.

## Scoring framework conventions

When adding a new biological feature (gonotrophic cycle, host-seeking,
reproduction, etc.) that affects adult survival, EIP, or population
dynamics:

1. **Check if an existing scorer covers the new feature.** If not, create
   a new scorer in `mal-core/src/mal_core/scoring/scorers/`, subclassing
   `Scorer` (`scorers/base.py`).
2. **Declare it on the class**: `name`, `kind` (`"composite"` or
   `"gate"`), `description`, `min_score` and `hard_floor` are class
   attributes of `Scorer`. Register the instance in
   `mal-core/src/mal_core/scoring/registry.py::build_registry`, and add
   its weight to `COMPOSITE_WEIGHTS` (same file). A gate also has to be
   listed in `GATES`: gates are evaluated separately and never enter the
   composite.
3. **Run the scoring tests**:
   `cd mal-core && uv run pytest tests -k scoring -v`.
   There is NO calibration pytest harness with `fast`/`full` markers: it
   was removed in 2026-10, and the scorers' unit tests live in
   `mal-core/tests/`.

Scorer naming: `D<id>_<name>.py` where `<id>` is the next number (D17, D18, ...).
The composite handles variable dimensions automatically via the geometric mean.

Delta comparison: a scorecard can be compared against a baseline run with
`--baseline <run-dir>` (`cli.py`), which reports the composite delta and the
dimensions that regressed by more than 0.05. Nothing tracks the best
historical run automatically: the baseline is the one the caller names.

## Context architecture

| Layer | Owner | Lives in |
|---|---|---|
| Operational | pi (main session) | The current session's context window. |
| Compaction | pi + Magic Context | Older turns compact into `<session-history>` (re-expand with `ctx_expand`, search with `ctx_search`). |

**Discipline**: keep the operational layer compact — objective, plan, key decisions, references (paths, commit IDs, proposal IDs). Never paste multi-thousand-line tool outputs into the main session's prompt. Long outputs go to a summary.

**Subagents** see a brief, not the full conversation. If they need more context, they ask the main session.

## Git push workflow

### Pull requests are the user's, not the agent's

**Never open a pull request from an agent session.** Work on a feature branch,
commit and push it; the user opens the pull request, with all of the branch's
changes, when they decide to. A PR opened by an agent splits the branch's
history across two artefacts and leaves the branch littered with the working
files of the phase — which the user then has to clean by hand.

### Force-push

When local history was rewritten (`reset`, `rebase`, `amend`), a plain `git push` refuses with "non-fast-forward". Use `git ps` — a global alias for `push --force-with-lease`:

```bash
git config --global alias.ps "push --force-with-lease"
```

| Command | Behaviour |
|---|---|
| `git push origin main` | Default: refuses if `origin/main` is not an ancestor of `HEAD`. Safe. |
| `git ps origin main` | Force-pushes `HEAD`, but **aborts** if the remote ref moved since the last fetch. |
| `git push --force origin main` | Unconditional clobber. **Do not use.** |

Pre-push sanity check:

```bash
git fetch origin
git log --oneline origin/main..HEAD   # commits you have that the remote does not
git log --oneline HEAD..origin/main   # commits the remote has that you do not
git merge-base HEAD origin/main       # divergence point, if any
```

## Session lifecycle

**End** (non-trivial sessions only):
1. Edit `AGENTS.md` if a new convention emerged (requires user approval — protected file).

**Skip the contract for trivial sessions** (single tool call, no state change).

## Milestones and kanban (M* system)

The project follows numbered milestones (**M1**, **M2**, …). Each milestone is a named deliverable (e.g. "ABM scaffolding", "U-Net training", "End-to-end run"). Milestones are tracked as GitHub milestones; this file only describes the format and the workflow.

**Milestone shape** (what every milestone looks like):
- A numbered identifier (`M<n>`), a short deliverable name, and an acceptance threshold (model metric, run time, artifact output).
- A list of granular issues in GitHub, each with the milestone label (`M<n>`) and a type label (`enhancement`, `investigation`).
- A `blocked` label on any issue gated by an external dependency.
- The GitHub milestone has the same name and due date.

### Issue <-> board <-> agent workflow

Every milestone decomposes into issues tracked on the **MalariaSentinel GitHub Project v2 kanban** (ANFAIA #11). The board has three status columns:

| Column | Meaning |
|---|---|
| **Todo** | Issue is scoped but not yet in progress |
| **In Progress** | Exactly one issue at a time; the active task the agent is working on |
| **Done** | Completed, verified, closed |

**Labels on every issue**: the milestone (`M1`...`M6`), the type (`enhancement`, `investigation`), and `blocked` if an external dependency is unresolved.

### How the agent manages the board

The main session agent is responsible for keeping the board in sync with the session's work:

1. **Entering a milestone**: read the open issues for the milestone from GitHub. Move the highest-priority unblocked issue to **In Progress**.
2. **Working on an issue**: keep it in **In Progress** until all acceptance criteria pass. If a new blocker is discovered, add the `blocked` label, post a comment with the reason, and move to **Todo**.
3. **Completing an issue**: run the acceptance criteria (tests pass, lint clean). Close the issue with a comment referencing the commit SHA. Move it to **Done**.
4. **New work emerging mid-session**: create the issue in Todo with the right milestone/labels. Do not derail the current In Progress item — finish it first.
5. **End of milestone**: close the GitHub milestone (which auto-closes remaining issues or moves them to the next milestone). Write a summary comment on the last issue.

**Discipline**: exactly one issue In Progress at a time. Never batch closes. Always reference the commit SHA in the closing comment so the board is traceable.

## Specialised subagents

Invoke with `Agent({subagent_type: "<name>"})` or an `@<name>` mention. Each subagent's prompt lives at `.pi/agents/<name>.md`. Brief summary:

| Agent | Role | Auto-invoked by main session? |
|---|---|---|
| `test-fixer` | Iterate a check command until it exits 0. | `allow` |
| `code-reviewer` | Review a diff; return structured findings. Read-only. | `ask` |
| `doc-researcher` | Research documentation and code; returns a brief with sources. | `ask` |
| `security-auditor` | OWASP-style audit. Read-only. | `ask` |

There is no separate primary-agent switch: the pi main session IS the orchestrator (it owns the running context, decomposes work, and delegates to subagents). Project rules live here in `AGENTS.md`; pi subagent definitions live in `.pi/agents/`. The EGM design-review flow adds the `egm-*` Goldfish reviewer subagents and the synthesizer/orchestrator coordinators — see `.pi/egm/ORIGIN.md`.
