---
name: hikayat-crash-replay-and-perf
description: "Use this skill whenever reproducing a Hikayat turn/campaign bug with the headless playthrough bot, capturing or replaying crash bundles, replaying a live/legacy SQLite DB read-only, running golden-tape E2E tests, or profiling and budgeting turn hot-path SQL/CPU costs."
---

# Hikayat Crash Replay, Playthrough Bot & Hot-Path Profiling Runbook

Use this runbook when a bug needs deterministic reproduction outside the browser, when validating long multi-turn campaigns, or when optimizing the non-LLM turn pipeline. For the 6 fuzz simulators and pytest presets, see `hikayat-sim-and-test`; for turn pipeline internals see `hikayat-turn-and-social-engine`.

All tooling here is local-only/gitignored: `scripts/playthrough_bot.py`, `tests/playthrough/`, `tests/helpers/llm_tape.py`, `tests/perf/`, and `tests/contracts/test_hot_path_budgets.py`. Run Python through the repo venv (`venv/Scripts/python.exe` on Windows, `venv/bin/python` on POSIX) and never `git add -f` them.

---

## 1. Deterministic Playthrough Bot (`scripts/playthrough_bot.py`)

Three modes, all backed by `tests/playthrough/` (`engine.py`, `fake_llm.py`, `oracles.py`, `crash_bundle.py`, `save_replay.py`):

1. **Seeded multi-scenario sweep** (adversarial fake-LLM injection):
   ```bash
   python scripts/playthrough_bot.py --scenarios all --turns 10 --campaigns 1 --seed 20261114 --fault-rate 0.25 --fail-fast
   ```
   - Flags: `--scenarios`, `--turns`, `--campaigns`, `--seed`, `--fault-rate`, `--persona`, `--strict-level` (0/1/2), `--fail-fast`, `--cov`, `--crash-dir`.
   - `FaultInjectingLLM` personas: `valid_structured`, `sparse_empty`, `malformed_truncated`, `hallucinated_entities`, `stat_leak_bait`, `extreme_deltas`.
   - `PlaythroughRunner` exercises `TurnService.start_adventure`, multi-turn `prepare_and_roll_action` + `resolve_action`, mid-run save/load, and chained re-embarkation; `assert_turn_oracles` checks state/prose invariants after each turn.

2. **Read-only live/legacy DB replay** (snapshots via `sqlite3.Connection.backup` into a disposable temp DB; source sha256 must stay unchanged):
   ```bash
   python scripts/playthrough_bot.py --replay-db data/hikayat.db --turns 5 --seed 20261114 --fail-fast
   ```
   - Repeat `--replay-db` for multiple DBs (for example `hikayat.db` and `data/hikayat.db`). Never point writes at the live DB.

3. **Crash-bundle replay** (deterministic reproduction of one captured turn):
   ```bash
   python scripts/playthrough_bot.py --replay crash_reports/<bundle_id> --strict-level 1
   ```
   - Crash bundles are written by `services/crash_capture.py` (`write_crash_bundle`) as `crash_reports/<bundle_id>/pre_turn.db` + `crash_reports/<bundle_id>/repro.json`; production capture is opt-in via `HIKAYAT_CRASH_CAPTURE=1`. `replay_crash_bundle` restores the pre-turn SQLite snapshot and recorded RNG/LLM tape inside an isolated temp DB.

## 2. Golden-Tape E2E Replay

- Fixtures live in `tests/fixtures/tapes/`: `combat_and_loot.json`, `investigation_save_load.json`, `retry_and_cancel_rollback.json`.
- `ReplayTapeHandler` and `assert_turn_prose_clean` live in `tests/helpers/llm_tape.py`; tests live in `tests/engine/test_golden_tape_e2e.py`.
- `tests/engine/test_playthrough_bot.py` covers the bot, all 6 fake-LLM personas, chained campaigns/save-load, and zero-mutation DB replay.
  ```bash
  python scripts/run_tests.py agent tests/engine/test_golden_tape_e2e.py tests/engine/test_playthrough_bot.py
  ```
- When adding a golden tape, keep it hermetic (isolated temp DB + `llm_client.use_llm_handler` / `ReplayTapeHandler`) and assert prose has zero stat/tag leaks.

## 3. Hot-Path Profiling & Query Budgets

- **Profiler (`tests/perf/profile_hot_paths.py`)**: compares an isolated Fresh temp DB against an isolated Mature temp DB across 6 deterministic turn archetypes (`social_dialogue`, `combat`, `travel`, `stealth`, `item_use`, `intimacy`). Reports SQL counts, duplicate SELECTs, N+1 shapes, `await adb` hops, JSON deserialization stats, EXPLAIN QUERY PLAN scans, and cProfile CPU hotspots.
  ```bash
  python tests/perf/profile_hot_paths.py
  python tests/perf/profile_hot_paths.py --json
  ```
  It fingerprints `data/hikayat.db` before/after and asserts the live DB is untouched.

- **Query-budget regressions (`tests/contracts/test_hot_path_budgets.py`)**: covers UoW read cache behavior, session meta hydration, namegen token cache, mature turn hot-path budgets, byte-identical `Z0`/`Z1` prompt prefix across turns, and lorebook mutation prefix preservation.
  ```bash
  python scripts/run_tests.py agent tests/contracts/test_hot_path_budgets.py
  ```
- After any optimization, re-run both the budget suite and `python scripts/run_tests.py agent tests/contracts/test_codebase_contracts.py`, and check `hikayat-db-lifecycle-checklist` for UoW/transaction rules.

## 4. Common Mistakes & Red Flags

- Passing `--live-db` to any simulator/bot or calling `db.init_db()` on the live DB; always isolate via `db.use_temporary_db(...)` / `db.set_db_path(...)` / `db.isolate_simulation_db()`.
- Running multi-line Python via PowerShell `-c`; write scratch scripts instead.
- Weakening oracles or widening `except` blocks to make a seed pass (`HIKAYAT_STRICT=1` is on by default).
- Committing local-only `crash_reports/` bundles or test harness files (`git add -f`).
- Quoting raw simulator/bot stdout in reports; return failing seed/command, root cause `file:line`, and a compact diff.
