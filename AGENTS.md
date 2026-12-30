# Hikayat Engineering Invariants & Best Practices

These architectural contracts apply to **every** code change in Hikayat (see [`DIRECTORY_MAP.md`](DIRECTORY_MAP.md) for the domain-to-module lookup index). They are enforced by `scripts/static_check.py` (crash-class & async/commit static bugs), `tests/contracts/test_codebase_contracts.py` (facade call resolution, layer boundaries, serialization, Pydantic dual-access, layout guardrails), `tests/contracts/test_agent_docs_contracts.py` (agent docs cite only real files, skills, flags, and facade functions), and `scripts/package_release.py` (personal path scan). See §5 for commands.

## 1. Domain-Driven Modularity & Package Contracts
- **4-Layer Separation & Import Direction**:
  1. **Static Data & Catalogs** (`content/json/**/*.json`, `content/`, `localization/`, `constants.py`, `catalog.py`, `game_engine/prompts/system_prompts.py`, `game_engine/text/keywords.py`)
  2. **Deterministic Mechanics & State Machines** (`mechanics/<domain>/`)
  3. **Persistence & Turn Orchestration** (`db/{core,sessions,characters,world,social,quests,dossiers}/`, `game_engine/`, `services/turn_service.py`)
  4. **Delivery Adapters** (`api/routes/`, `web/src/`)
  Never mix static lookup catalogs, raw SQLite queries, deterministic state transitions, and LLM prompt formatting in one file. `db/` must never import `services/` or `api/`, and `mechanics/` must never import delivery frameworks (`fastapi`, `api`) — enforced with zero exceptions by `tests/contracts/test_codebase_contracts.py`.
- **Cohesive Single-Window Modules**: Target ~300–800 lines for logic modules organized around one domain responsibility (pure static data/catalog/locale files are exempt; treat ~1,500+ lines in a logic module as a refactor trigger when responsibilities mix). Decompose by lifecycle role (`constants.py`, `repository.py`, `resolver.py`, `formatting.py`) rather than arbitrary byte caps or `import *` dumps.
- **AST Call Resolution & Facade Contract**: Every `db.<fn>()`, `game_engine.<fn>()`, and `llm_client.<fn>()` call across the repository **must** resolve to a real callable exported at the package root (`db/__init__.py`, `game_engine/__init__.py`, `llm_client/__init__.py`). Never add or move a function in a submodule without explicitly re-exporting it at the package root, and preserve live mutable `_http_client` / `_embed_http_client` / `_nsfw_http_client` proxy bindings in `llm_client/__init__.py` so `tests/conftest.py` network blocking remains active.

## 2. Type Safety, Serialization & Schema Contracts
- **Explicit Typing & Annotations**: Include `from __future__ import annotations` and explicit `typing` imports in Python modules so static checks and pytest collection never fail with `NameError`.
- **No Shadowing Local Imports or Branch-Only Bindings**: Never re-import a module-level name inside a function (`import db` / `import json` deep in a function makes that name local to the *whole* function → `UnboundLocalError` on earlier lines). Initialize any variable read after an `if`/`try` block *before* that block. `scripts/static_check.py` enforces both.
- **`CheckResult` JSON Safety**: `mechanics.system.skill_check.CheckResult` is a dataclass and fails raw `json.dumps()`. Always pass action dicts through `api/deps.py` (`serializable_action()`; `server._serializable_action` is kept as a compatibility alias) before JSON or WebSocket serialization.
- **Pydantic Dual-Access & Defensive Coercion**: LLM schemas in `models/llm_schemas.py` (`TurnOutcome`, `OpeningScene`, `ActionClassification`, `Choice`) must support **both** attribute (`obj.field`) and dict (`obj["field"]`, `obj.get()`) access, and gracefully coerce empty strings `""`, `None`, or malformed outputs returned by local/open-weights models.

## 3. Database, Concurrency & Test Isolation
- **Never Mutate Live `hikayat.db` in Tests**: Always isolate tests and simulators via `db.use_temporary_db()` / `db.set_db_path(...)` (which resets pooled connections and updates `db.DB_PATH`, `db.core.DB_PATH`, and `config.DB_PATH` atomically) or `db.isolate_simulation_db()`, with guaranteed teardown restoration.
- **Async DB Execution, Transactions & Query Hygiene**: Inside `async def` routes, services, and `TurnService`, run synchronous SQLite calls through `await adb(...)` using coarse `db.ReadUnitOfWork()` / `db.UnitOfWork()` closures (`scripts/static_check.py` enforces `sync-db-in-async` and `raw-conn-commit-outside-core`). Keep multi-step writes and turn rollbacks in one `db.UnitOfWork()` (never run schema/DDL rebuilds when `db.is_in_uow()` is true), respect `distributed_session_lock` / `distributed_user_lock`, and avoid N+1 `await adb(...)` loops when state is already in memory.
- **Normalized Table Lifecycle Parity**: Any new or modified session-scoped table in `db/` must be registered in `db/core/registry.py` and wired into save/load slot remapping (`db/sessions/saves.py`), turn rollback (`db/sessions/sessions_repo.py`), child-record purge (`db/core/lifecycle.py`), and idempotent schema migration (`db.init_db()`). See the `hikayat-db-lifecycle-checklist` skill.

## 4. Headless Architecture, Security & Prose Guardrails
- **Scope-Lock & Ask-Before-Changing Features**: Never silently add, remove, or alter user-facing features, mechanics, or UI disclosures outside the user's explicit request. When proposing a better approach, simplification, or cross-system synergy (see `hikayat-design-advisor`), present it briefly and wait for explicit approval before editing code.
- **Deterministic Single Source of Truth**: Resolve all game mechanics deterministically in `services/turn_service.py`, `game_engine/`, and `mechanics/` with idempotent retry handling. Never fork core game rules exclusively inside FastAPI `api/`.
- **FastAPI Auth & Scope Boundaries (`api/security.py`)**: Session-scoped routes must verify `verify_session_participant`, user-scoped routes must verify `verify_user_access`, and privileged/debug routes must gate on `is_strict_auth_context(request)` rather than `is_share_mode_active()`.
- **5-Language Locale Parity**: Keep every user-visible UI string and localized keyword table synchronized across all 5 languages (`en`, `pl`, `ms`, `de`, `zh`) in both `localization/{en,pl,ms,zh,de}.py` and `web/src/locales/{en,pl,ms,de,zh}.json`.
- **UI Layout Hygiene (Zero Horizontal Scrollbars & Untruncated Controls)**: Size or wrap modals, tablists, toolbars, and menus cleanly across all 5 locales and elevated `--ui-text-scale` without horizontal scrollbars (`overflow-x-auto`/`overflow-x-scroll`) or `truncate` on static UI labels (enforced by `web/eslint.config.js` and `web/tests/`).
- **Zero Stat Leakage in Prose**: Raw HP/MP integers, dice percentages, DC numbers, and internal enum/JSON tags (`[ITEM_JSON]`, `[GEAR_JSON]`, `[CONSUMABLE_JSON]`, `[SPELLBOOK_JSON]`, `[DIGITAL_JSON]`) must **never** leak into player-facing narrative prose.
- **Zero Personal Path Leaks**: Never hardcode machine-local user home paths or usernames in tracked files, comments, or skills. `scripts/package_release.py` scans all candidate text files and aborts on personal path tokens.

## 5. Verification & the Local-Only Test Suite
- **Local-Only Tooling & Venv**: `tests/`, `web/tests/`, `pytest.ini`, `scripts/run_tests.py`, `scripts/simulate_*.py`, and `.desloppify/` exist in the working tree but are **gitignored** (kept out of the public repo). Use them freely, never `git add -f` or commit them, and run Python commands through the repo virtualenv (`venv/Scripts/python.exe` on Windows, `venv/bin/python` on POSIX).
- **After any Python edit**: `python scripts/static_check.py --changed` must report 0 new findings (keep `scripts/static_baseline.json` at `0`). Full scan: `python scripts/static_check.py`. Install the commit gate once with `python scripts/static_check.py --install-hook`.
- **After any `web/src/` edit**: Run `npm run lint`, `npm test` (Vitest + RTL suite configured by `web/vitest.config.js`; also `npm run lint:tests` after editing `web/tests/`), and `npm run build` in `web/` (`0` ESLint errors/warnings) and commit rebuilt `web/dist/` (`server.py` serves `web/dist/` directly).
- **Strict mode is on by default** in pytest and the fuzz simulators (`tests/strict_mode.py`): a test fails if its code path *swallowed* a `NameError`, `UnboundLocalError`, or an `ImportError` of a Hikayat module inside an `except` block. Fix the bug; don't widen the `except`. `HIKAYAT_STRICT=0` disables, `HIKAYAT_STRICT=2` also reports `TypeError`/`AttributeError`.
- **After structural or `db/` edits**: `python scripts/run_tests.py agent tests/contracts/test_codebase_contracts.py tests/contracts/test_five_normalized_models_cutover.py`
- **After editing `AGENTS.md` or `.agents/`**: `python scripts/run_tests.py agent tests/contracts/test_agent_docs_contracts.py`
- **Before a release**: `python scripts/package_release.py --dry-run`

## 6. Domain Skill Routing (Read Before Editing)
| Touching | Skill |
| :--- | :--- |
| `db/` schemas, migrations, saves, rollbacks | `hikayat-db-lifecycle-checklist` |
| `services/turn_service.py`, `game_engine/turn/`, `mechanics/attributes/`, `mechanics/combat/`, `mechanics/enemies/`, `mechanics/narrative/scene/{beat_director,outcome_resolver,choice_director}.py`, 5 normalized models | `hikayat-turn-and-social-engine` |
| `llm_client/`, `game_engine/prompts/`, `game_engine/prompts/narration_contract.py`, `game_engine/choices_cleaner/`, `media/image_client.py`, `media/image_prompt_composer.py` | `hikayat-llm-prose-and-prompts` |
| `api/`, `api/routes/`, `web/src/` (REST/WS protocol, SPA UI) | `hikayat-web-ui` |
| Designing, styling, laying out, or writing UI copy in `web/src/` (frosted glass, contrast, minimalism, UX perf) | `hikayat-ui-design` |
| Designing new gameplay/UI features, system overhauls, or major feature changes (skip for trivial bugfixes/tweaks) | `hikayat-design-advisor` |
| `content/json/**/*.json`, `content/json/enemies/`, `content/`, scenarios, `mechanics/items/`, `mechanics/magic/`, `localization/`, `web/src/locales/` | `hikayat-scenario-and-content` |
| Pytest presets, 6 fuzz simulators, seed replay, release packaging | `hikayat-sim-and-test` |
| Splitting >800L Python/React modules, package barrels, layer inversions | `hikayat-refactoring-playbook` |
| Release cuts, version bumps, changelogs, OpenAPI/PWA refresh, clean zip packaging | `hikayat-release-and-versioning` |
| Playthrough bot, crash-bundle replay, read-only DB replay, golden tapes, hot-path profiling | `hikayat-crash-replay-and-perf` |
| Playwright E2E, Vitest/RTL, deterministic E2E server, mobile/tablet layout checks | `hikayat-e2e-playwright` |

**Subagent Offloading (`.agents/agents/`):** Delegate noisy read-only verification sweeps to `hikayat-fuzz-hunter` (fuzz sims & seed replay), `hikayat-locale-audit` (Web + Python 5-locale & route-auth parity), `hikayat-db-migration-auditor` (`db/` lifecycle & UoW checks), `hikayat-prose-prompt-auditor` (prompt cache, retries, pronouns & `llm_client/`), and `hikayat-release-gatekeeper` (pre-release Go/No-Go matrix).
