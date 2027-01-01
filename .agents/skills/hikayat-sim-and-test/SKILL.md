---
name: hikayat-sim-and-test
description: "Use this skill whenever running pytest, reproducing bugs with seeds, running Hikayat's 6 deterministic fuzz simulators (combat, narrative, navigation, social, stealth, intimacy), checking AST/codebase contracts, or packaging clean releases."
---

# Hikayat Testing, Fuzz Simulation & Release Verification Runbook

Hikayat contains 350+ Python test modules, a Vitest + React Testing Library smoke suite in `web/tests/` (`web/vitest.config.js`), and 6 deterministic fuzzing simulators. Always pick the fastest targeted runner below rather than running the entire test suite blindly. All of `tests/`, `web/tests/`, `web/e2e/`, `web/playwright.config.js`, `pytest.ini`, `scripts/run_tests.py`, `scripts/run_e2e_server.py`, `scripts/simulate_*.py`, and `crash_reports/` are **local-only (gitignored)**: run Python tests via `venv/Scripts/python.exe` (Windows) or `venv/bin/python` (POSIX), and never `git add -f` or commit them.

---

## 1. Static Bug Gate & Strict Mode (`scripts/static_check.py`, `tests/strict_mode.py`)

- **After any Python edit**: Run `python scripts/static_check.py --changed` (fast changed-file gate). Run `python scripts/static_check.py` for the full codebase or `python scripts/static_check.py tests/contracts/test_codebase_contracts.py` (or `--include-tests`) for explicit test validation. Keep `scripts/static_baseline.json` at `0` baselined findings.
- **Strict mode is enabled by default** (`HIKAYAT_STRICT=1`): Any test whose code path swallows `NameError`, `UnboundLocalError`, or an internal `ImportError` inside `except` fails immediately (`HIKAYAT_STRICT=2` also catches `TypeError` and `AttributeError`; `HIKAYAT_STRICT=0` disables only for diagnostics).

---

## 2. Accelerated Pytest Runner (`scripts/run_tests.py`)

Prefer these presets to keep execution fast and context output minimal (`agent` buffers stdout until exit, so use it for targeted files; use `full` for streaming parallel progress across `-n 6 --dist=worksteal` workers):

| Goal | Command | Behavior |
| :--- | :--- | :--- |
| **Tight AI Edit Loop** | `python scripts/run_tests.py agent [path/to/test.py]` | `-q --tb=short --maxfail=1 --no-header` (< 200 tokens, buffered until exit) |
| **Fast Unit Loop** | `python scripts/run_tests.py quick` | Runs `-m "unit and not simulator and not slow"` (auto `-n 6 --dist=worksteal` when no path/`-n` is passed) |
| **All Contracts Gate** | `python scripts/run_tests.py contracts` | Runs `-m "contract and not slow"` (auto `-n 6 --dist=loadfile`, keeping `_parsed_repo_asts()` cached on one worker) |
| **Simulator Suites** | `python scripts/run_tests.py sim` | Runs `-m simulator` pytest simulation suites |
| **Bytecode Impact Only** | `python scripts/run_tests.py impact` | Runs only tests affected by modified code (`--testmon`) |
| **Git Uncommitted Files** | `python scripts/run_tests.py changed` | Runs tests linked to uncommitted git changes (`--picked`) |
| **Re-run Last Failed** | `python scripts/run_tests.py failed` | `--lf -x -q --tb=short` |
| **Parallel Regression** | `python scripts/run_tests.py full` | `-n 6 --dist=worksteal -m "not simulator and not slow"` |
| **Complete Suite** | `python scripts/run_tests.py all` | `-n 6 --dist=worksteal` across all tests including simulators |

### Mandatory Contract & Cutover Checks After Structural Edits
```bash
python scripts/run_tests.py agent tests/contracts/test_codebase_contracts.py tests/contracts/test_five_normalized_models_cutover.py
python scripts/run_tests.py agent tests/contracts/test_agent_docs_contracts.py   # after editing AGENTS.md or .agents/
```

### Domain Test Routing (`tests/DIRECTORY_MAP.md`)
All Python test suites live inside domain packages under `tests/` (zero flat root `test_*` files; see `tests/DIRECTORY_MAP.md` for full inventory):

| Domain | Directory | Primary Scope & Command |
| :--- | :--- | :--- |
| Contracts & Invariants | `tests/contracts/` | AST facades, doc links, schemas, query budgets, legacy upgrades (`python scripts/run_tests.py contracts`) |
| Persistence & Migrations | `tests/db/` | SQLite lifecycle, migrations, save/load cloning, rollbacks (`python scripts/run_tests.py agent tests/db/`) |
| Gameplay Mechanics | `tests/mechanics/` (`tests/combat/`, `tests/items/`, `tests/intimacy/`) | Combat, weapons/armor, economy, stealth, intimacy, wardrobes (`python scripts/run_tests.py agent tests/mechanics/`) |
| World & Calendar | `tests/world/` | 3-tier spatial graph, schedules, weather, festivals, world events (`python scripts/run_tests.py agent tests/world/`) |
| Social, Epistemic & Phone | `tests/social/` | Relationship graph, contacts, epistemic leaks, phone, commitments (`python scripts/run_tests.py agent tests/social/`) |
| Quests & Story Arcs | `tests/quests/` | Quest pipeline, bounties, caseboard, chapter plans, FoW (`python scripts/run_tests.py agent tests/quests/`) |
| Turn Engine & LLM Prose | `tests/engine/` | Turn pipeline, CastPlanner, choice cleaner, pronouns, SDXL prompts (`python scripts/run_tests.py agent tests/engine/`) |
| Scenarios & Content | `tests/scenarios/` | 21 scenario matrix, class templates, embarkation, folklore, namegen (`python scripts/run_tests.py agent tests/scenarios/`) |
| FastAPI Web & Auth | `tests/api/` | REST/WebSocket routes, auth gates, PWA, search, exports (`python scripts/run_tests.py agent tests/api/`) |
| Headless Simulators | `tests/simulators/` | 6 deterministic AI/fuzzer pytest harnesses (`python scripts/run_tests.py sim`) |
| Cross-Cutting Audits | `tests/regressions/` (`tests/integration/`, `tests/unit/`) | Multi-domain audit waves, integration smoke suites & unit suites (`python scripts/run_tests.py agent tests/regressions/`) |

---

## 3. Deterministic CLI Fuzz Simulators (`scripts/simulate_*.py`)

All 6 simulators automatically create an isolated temporary SQLite DB via `db.isolate_simulation_db()` (never pass `--live-db` unless explicitly requested) and support `--seed <INT>` for exact deterministic replay of any failure:

1. **Tactical Combat Simulator** (`tests/simulators/combat/`):
   ```bash
   python scripts/simulate_combat.py --battles 50 --scenario all --fail-fast
   python scripts/simulate_combat.py --seed 7253080 --scenario fantasy --level 5 --verbose
   ```
2. **Narrative, Intent, Choices & Memory Simulator** (`tests/simulators/narrative/`):
   - Modes: `turn` (multi-turn loop), `intent` (NLU benchmark), `choices` (DC/diversity), `memory-stress` (long-campaign compaction & quest retention).
   ```bash
   python scripts/simulate_narrative.py --mode intent --samples 150 --fuzz adversarial_stress
   python scripts/simulate_narrative.py --mode choices --scenario fantasy
   python scripts/simulate_narrative.py --mode memory-stress --turns 40
   ```
3. **World Navigation & Spatial Graph Simulator** (`tests/simulators/world/`):
   ```bash
   python scripts/simulate_navigation.py --journeys 50 --scenario all --fuzz stress
   python scripts/simulate_navigation.py --seed 42091 --scenario high_school_drama --verbose
   ```
4. **Social Dynamics & Persona Simulator** (`tests/simulators/social/`):
   ```bash
   python scripts/simulate_social.py --simulations 20 --scenario all --fuzz adversarial_stress
   python scripts/simulate_social.py --seed 42091 --scenario high_school_drama --archetype romance_seeker --verbose
   ```
5. **Stealth & Infiltration Simulator** (`tests/simulators/stealth/`):
   ```bash
   python scripts/simulate_stealth.py --count 50 --scenario all
   python scripts/simulate_stealth.py --profile ghost --mission heist --verbose
   ```
6. **Intimacy & Excitement Meter Simulator** (`tests/simulators/intimacy/`):
   ```bash
   python scripts/simulate_intimacy.py --simulations 20 --scenario all --fuzz adversarial_stress
   ```

---

## 4. Writing New Tests Safely

- **Isolate SQLite Paths**: Always isolate tests with `db.use_temporary_db()` or `db.set_db_path(test_db)` (which clears pooled connections and updates `db.DB_PATH`, `db.core.DB_PATH`, and `config.DB_PATH` atomically) before calling `db.init_db()`:
  ```python
  test_db = str(tmp_path / "test_feature.db")
  with db.use_temporary_db(test_db):
      db.init_db()
      ...
  ```
  (If patching via `monkeypatch`, redirect both `db.DB_PATH` and `db.core.DB_PATH` and restore on teardown.)
- **Mock External LLM / Image Calls**: Patch `llm_client` / `TurnService.resolve_action` with `unittest.mock.AsyncMock` or `MagicMock` so unit/integration tests remain fast, offline, and deterministic.
- **Domain Placement & Path Helpers (`tests/helpers`)**: Place new test modules in the appropriate `tests/<domain>/` package (never flat at `tests/` root), use `from tests.helpers import REPO_ROOT, TESTS_ROOT, FIXTURES_DIR` (or `tests.helpers.factories`) instead of `__file__` traversal or `sys.path` mutations (`tests/contracts/test_codebase_contracts.py` enforces both).
- **Apply Pytest Markers** (`pytest.ini`): Every `tests/**/test_*.py` file must declare a file-level `pytestmark` containing at least one tier marker (`unit`, `contract`, `integration`, `api`, `simulator`, `slow`) or mark every `test_*` function/method with at least one tier marker (enforced by `tests/contracts/test_codebase_contracts.py`).

---

## 5. Pre-Release Packaging & One-Shot Gate

Before cutting a release or closing a milestone, run the one-shot read-only release gate (combines `static_check.py`, `package_release.py --dry-run`, all bundled skill checkers, contract suites including `tests/contracts/test_openapi_contract.py`, optional `tests/contracts/test_hot_path_budgets.py` query-budget suite, `web` ESLint (`npm run lint` + `npm run lint:tests`), `web/tests/` Vitest checks when present, git/dist hygiene, and live `hikayat.db` protection), the frontend smoke suite, or the packager dry-run directly:
```bash
cd web && npm run lint && npm run lint:tests && npm run test:agent
python .agents/skills/hikayat-sim-and-test/scripts/run_release_gate.py
python scripts/package_release.py --dry-run
```

### Post-Feature & Pre-PR Adversarial Audit (`[MoA:AUDIT]`)

After deterministic tests pass on a multi-file feature or milestone (especially changes touching `mechanics/`, `db/`, `services/`, `api/`, or `web/src/`), suggest running **`[MoA:AUDIT]`** with the matching copy-paste prompt:

- **Uncommitted multi-file feature (before commit — highest recall):**
  > `[MoA:AUDIT] Audit my uncommitted changes (depth="standard"). Focus on logic bugs, DB save/load & rollback parity, presence/auth guards, UI race conditions, and silent fallbacks.`
- **Full branch diff (before PR / release):**
  > `[MoA:AUDIT] Audit my branch diff against <base-branch> (mode="diff", base_ref="<base-branch>", depth="deep", include_coderabbit=true).`
- **Targeted subsystem check:**
  > `[MoA:AUDIT] Audit <subsystem-dir> (mode="codebase", depth="standard") for edge cases, state leaks, and missing test coverage.`

---

## 6. Common Mistakes & Red Flags
- **Widening `except` blocks instead of fixing bugs**: Swallowing `NameError` or `UnboundLocalError` fails `HIKAYAT_STRICT=1`; fix the root cause rather than silencing the exception.
- **Partial `DB_PATH` patching**: Mutating `db.DB_PATH` alone leaves pooled connections in `db/core/connection.py` pointing at live `hikayat.db`; always use `db.use_temporary_db()` or `db.set_db_path(...)`.
- **Unseeded RNG in combat/stealth tests**: Leaving random rolls unseeded causes intermittent one-shot/crit flakes during parallel `run_tests.py full` runs.
- **Git-adding local-only files or PowerShell `python -c` multi-line scripts**: Never `git add -f` `tests/`, `scripts/run_tests.py`, or `scripts/simulate_*.py`; write multi-line Python helpers to scratch `.py` files instead of inline PowerShell `-c` strings.
