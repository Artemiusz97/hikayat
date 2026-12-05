# Hikayat Release Changelog — v3.10.0

**Release Date:** 2026-12-05  
**Type:** Minor Release  
**Milestone:** ~5× Non-LLM Turn Hot-Path Speedup, Write-Invalidated UoW Read Cache, Frontend Verification Harness, Static Content Consolidation & Adversarial Audit Hardening

---

## 🌟 Overview

Hikayat **v3.10.0** delivers a ~5× speedup in non-LLM turn resolution (`~1,891 ms` → `~355 ms` mean across 6 turn archetypes in mature campaigns), adds a Vitest + React Testing Library frontend smoke verification harness integrated into the release gate, consolidates all static JSON catalogs and Python loaders under `content/`, and resolves all confirmed concurrency, rollback, serialization, and boundary audit findings.

---

## 🚀 Key Enhancements & Fixes

### 1. ~5× Non-LLM Turn Hot-Path Speedup & Write-Invalidated UoW Read Cache (`db/core/connection.py`, `db/`, `services/turn/`)
- **Write-Invalidated UoW Read Cache (`db/core/connection.py`)**: Added transaction-scoped `uow_cache_get()`, `uow_cache_set()`, `invalidate_uow_cache()`, `uow_fast_copy()`, and cross-connection `_GLOBAL_WRITE_EPOCH` invalidation inside active `UnitOfWork` and `ReadUnitOfWork` contexts, eliminating redundant synchronous SQLite reads and full-session JSON deserializations within a turn while preserving strict savepoint and rollback isolation.
- **Column-Pruned `db.get_session_meta()` (`db/sessions/sessions_repo.py`)**: Added lightweight metadata hydration without heavy JSON blobs (`history_json`, `last_turn_snapshot_json`, `merchant_json`, `physical_state_json`) or redundant anomaly materialization for read-mostly turn checks.
- **Deduplicated Sub-Queries & Compiled Token Cache**: Preloaded and deduplicated repeated quest/waypoint, world-node/event, contact enrichment, and actor physical-state reads (`services/turn/prepare.py`, `services/turn/resolve.py`, `db/quests/`, `db/social/`, `db/world/`, `game_engine/`), and precompiled regexes plus `lru_cache` person tokenization in `content/namegen/person_names.py`.
- **Verified Query-Budget Gate (`tests/test_hot_path_budgets.py`, `run_release_gate.py`)**: Wired deterministic SQL/hydration/hop budget enforcement into `run_release_gate.py` (mature resolve SQL queries reduced `~3,574` → `~170` per turn, duplicate SELECTs reduced `~3,059` → `~63`, full session hydrations reduced `~168` → `~4.3`).

### 2. Lightweight Frontend Verification Suite & UI Fixes (`web/`)
- **Vitest + React Testing Library Harness (`web/package.json`, `web/vitest.config.js`, `web/eslint.config.js`)**: Configured Vitest (`^3.2.7`), `jsdom` (`^26.1.0`), Testing Library DOM/React/User-Event, and `eslint-plugin-react` test linting (`npm run lint:tests`, `npm test`), wired directly into `run_release_gate.py` (`27` smoke tests across 5 suites covering i18n keys, API client, WebSocket turn transport, embarkation/character sheet, and LIFO Escape modal stacking).
- **Character Sheet Age-Lock Fix (`web/src/components/Sidebar/character/CharacterSheet.jsx`)**: Enforced scenario age locking consistently across both `playerProfile?.age_locked_by_scenario` and `character?.age_locked_by_scenario`.
- **Deduplicated Static Web Assets (`web/vite.config.js`, `server.py`)**: Set `build.copyPublicDir: false` (with `preview.proxy` rules for API and static routes) and mounted `/backgrounds` and `/phone-wallpapers` directly from `web/public/` via `SafeStaticFiles` (`public, max-age=86400`), removing `~3.23 MB` (`26%`) of duplicate `.webp` assets from `web/dist/` and `releases/hikayat-v3.10.0-clean.zip` (`~12.5 MB` → `~9.3 MB`) while keeping `web/public/` intact and rebuildable.

### 3. Static Content Package Consolidation (`content/`, `content/json/`)
- **Unified `content/` Root**: Consolidated static catalog loaders (`catalogs/` → `content/`) and static JSON assets (`data/catalogs/` → `content/json/`), keeping `data/` dedicated exclusively to runtime SQLite databases, backups, and generated scene images.

### 4. Adversarial MoA Audit Hardening & Rollback Safety (`db/`, `services/turn/`, `mechanics/`, `game_engine/`)
- **Transactional Savepoint & DDL Hardening (`db/core/connection.py`, `db/social/roster.py`)**: Moved `SAVEPOINT` acquisition ahead of rollback-depth ContextVar mutation so failed savepoints cannot leak `is_in_rollback_savepoint()`, propagated `ROLLBACK TO SAVEPOINT` errors out of `rollback_always=True` dry-runs so outer UoWs abort instead of committing partial writes, tracked raw DDL via `PRAGMA schema_version` across `UnitOfWork`/`get_conn`/`_get_independent_conn` and `ensure_table_group_once`, and normalized filesystem DB paths internally so relative/absolute/case path variants reuse pooled UoW connections cleanly without self-deadlock.
- **Cancel Safety & Post-Turn Fidelity (`mechanics/system/concurrency.py`, `services/turn/models.py`, `services/turn/resolve.py`, `services/turn/prepare.py`, `game_engine/turn/post_turn.py`)**: Unified `await_uninterruptible()` in `mechanics/system/concurrency.py` so direct inner task cancellation exits promptly without spinning, prevented `retry_narration` post-commit cancellation from double-advancing turns or overwriting recovered prose, replaced manual `refreshed_base_sess` reconstruction with a single coalesced `finalize_turn_memory` + `db.get_session()` sync reload, batched lazy contact enrichments in `prepare.py` into a single `UnitOfWork()`, and deep-copied cached preload bundles in `db/quests/core.py` and `db/social/contacts_repo.py`.
- **Previously Landed Audit & Reducer Fixes (`4395762`, `3c1090c`)**: Resolved stale character ID fallbacks, knockout passive regen suppression, downstream quest restitch/chapter plan suppression inside rollback savepoints, REST route locks, world map node resolution, and MoA security/N+1 audit findings.

---

## 📦 Distribution Packages
- **Clean Production Archive**: `releases/hikayat-v3.10.0-clean.zip` (Zero tests, zero icon assets, zero generated images, zero user fonts, zero `.exe` binaries, zero databases, zero secrets or personal path leaks).
- **Full Development Backup**: Branch `backup/v3.10.0` & Tag `v3.10.0-full` (Tracked repository snapshot mirrored to remote GitHub alongside local full test/dev backup archive `data/backups/hikayat-v3.10.0-tests-backup.zip`).
