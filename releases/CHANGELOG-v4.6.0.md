# Hikayat Release Changelog — v4.6.0

**Release Date:** 2026-12-20  
**Type:** Minor Release — High School Academics & 8-Plot Semester Arcs, NPC In-Scene Drives & Staged S0–S6 Intimacy Progression, and Interactive Room of Desires Sandbox Overhaul  
**Schema Version:** `user_version = 73` *(Migrations 72 & 73; zero new runtime pip/npm dependencies)*

---

## 🌟 Overview

Hikayat **v4.6.0** delivers three major simulation and storytelling expansions across **SQLite Migrations 72 & 73**: a full **High School Academics & 8-Plot Semester Arcs** system for preset High School and student Anomalous High School campaigns (`user_version = 73`), **NPC In-Scene Drives & Staged S0–S6 Intimacy Progression** (`user_version = 72`), and an interactive **Room of Desires Sandbox** overhaul with live partner tuning, stage/venue switching, and contact summoning. Alongside these systems, v4.6.0 expands **5-language localization parity** to **`3,036` synchronized UI keys** (`+173` over `v4.5.1`) across `en`, `pl`, `ms`, `de`, and `zh`, refreshes `DIRECTORY_MAP.md`, and preserves backward-compatible save/load and rollback guarantees across all **58 schema tables**.

---

## 🚀 Key Enhancements & Systems

### 1. High School Academics & 8-Plot Semester Arcs (SQLite Migration 73)
- **Normalized Persistence, Save/Load & Rollback (`db/core/schema.py`, `db/core/migrations.py`, `db/core/registry.py`, `db/sessions/academics.py`, `db/sessions/saves.py`, `mechanics/academics/rollback.py`)**:
  - Added Migration 73 (`high_school_academics_and_semester_arcs_v73`) introducing 4 session-scoped tables (`session_academic_state`, `session_academic_students`, `session_academic_ranks`, `session_academic_events`) registered with `load_tier` ordering after `contacts`, full purge/save wiring, and event-ledger rollback replay (including `'suspended'` rank reset and post-target student pruning).
  - Hardened `_hook_remap_academic_actor_key` in `db/sessions/saves.py` to drop non-host `player:` rows on solo slot load, quarantine unmapped `npc:` contact IDs as `npc:legacy_<id>`, and recursively remap nested `student_snapshot` / `ranks_snapshot` entries inside `session_academic_events.metadata_json`.
  - Preserved `calendar_anchor` across `reset_session_for_opening_retry()` and added partial-update `ON CONFLICT` scalar preservation in `upsert_academic_state()`.
- **Autumn Year 1 Anchor, Rebalanced School Calendar & Campus Scars (`content/json/world/festivals.json`, `mechanics/world/calendar/`, `mechanics/world/presence/world_schedule.py`, `mechanics/world/locations/access_gate.py`, `mechanics/social/relationships/consequences.py`)**:
  - Anchored student academic sessions to Autumn Year 1 Day 1 with rebalanced 14/21/28-day school festivals (`hs_autumn_break`, `hs_autumn_harvest_day`, `hs_winter_snow_closure`, `hs_spring_arts_day`), `modern_new_years_day` class suspension, and non-occult `heavy_snow` weather override via `get_festival_weather_override()`.
  - Enforced campus gate exit rules (actor-scoped per-player excused pass isolation in co-op), permanent school break overrides, and unbypassable lockouts/penalties across **all 8 Semester Arc `WorldScar`s** (`hs_scar_condemned_wing`, `hs_scar_early_curfew`, `hs_scar_club_lockout`, `hs_scar_conduct_crackdown`, `hs_scar_harsh_proctoring`, `hs_scar_morale_slump`, `hs_scar_classmate_suspended`, `hs_scar_heritage_closure`).
- **Classroom Effort Statuses, Attendance, Leaderboard & Recovery (`mechanics/combat/status_effects.py`, `mechanics/system/time_engine.py`, `mechanics/items/consumables/usage.py`, `mechanics/academics/`)**:
  - Added `Study Fatigue`, `Mental Burnout`, and `Refreshed Mind` status effects with skill-check and spell MP cost modifiers, monotonic minute-timed expiration in `advance_time()`, full clearing on `apply_sleep_rest()` (preserving dict status entries), and `Study Fatigue` clearing on `apply_nap_rest()` and food/drink/cafeteria/vending/nurse consumables.
  - Built the Layer-2 `mechanics/academics/` package (`constants.py`, `calendar_terms.py`, `timetable.py`, `rollback.py`, `grading.py`, `attendance.py`, `exams.py`, `semester_arcs.py`) powering 1-turn class attendance, off-campus rush/late tracking, chronological term-by-term missed-window sweeps, 17-student leaderboard seeding (`S/A/B/C/D/F` `GRADE_SCALE`), daily Top-3 `+10G` honor roll stipends (`0G` on fast-forward), and 1/day `INT` study recovery.
- **2-Paper Term Exams, Fast-Forward, Direct Epilogue & NG+ Year 2+ Rollover (`mechanics/academics/exams.py`, `game_engine/quests/quest_lifecycle.py`, `services/turn/resolve.py`, `game_engine/turn/pre_turn.py`)**:
  - Added 2-paper skippable Term Exams with co-op Term 4 completion gating, `POST /api/adventure/academics/{session_id}/fast-forward` (hardened auth: mandatory `Request`, `400` on query/body `user_id` mismatch, `403` when unauthorized), live Term 4 Direct Epilogue trigger wired into `resolve.py` and `pre_turn.py`, AHS Case A/B dual-quest sync, and complete NG+ Year 2+ rollover (clearing stale epilogue/idle flags, resetting `acad_main_<sid>`, drawing fresh arcs, recompiling Year 2+ spine, and activating `SQ-Y{new_year}-T1C1`).
- **8-Plot Semester Arcs & Seasonal 12-Chapter `CampaignSpine` (`content/json/narrative/high_school_semester_arcs.json`, `mechanics/narrative/quests/campaign_spine.py`, `mechanics/narrative/scene/dossier_compiler.py`)**:
  - Added 8 localized plots × 3 chapters × 5 locales with Plot #7 framed-classmate protection, year-scoped scar event keys, seasonal 12-chapter High School spine (`4 terms × 3 chapters`, omitting universal mastermind/lieutenant scaffolding), semester idle-gate idempotency, seasonal peak/climax gating in `compile_quest_dossier()`, and Chronicle Tapestry integration with grade, rank, and all 4 arc outcomes.
- **API, 5-Locale PeerPulse & React UI (`api/routes/adventure/routes_academics.py`, `mechanics/phone/gossip_feed.py`, `web/src/components/ActionPanel/SchoolClassBanner.jsx`, `web/src/components/Sidebar/academics/AcademicsTab.jsx`, `web/src/components/Modals/TimeSkipModal.jsx`, `web/src/components/Sidebar/quests/QuestLogPanel.jsx`)**:
  - Added co-primary `Academic Main Quest` (`is_story_quest = 0`), `GET /api/adventure/academics/{session_id}`, 5-locale `ACADEMIC_STRINGS` / `SCHOOL_BANNER_STRINGS` wiring across PeerPulse/embark/banner/exams/attendance, `SchoolClassBanner.jsx`, `AcademicsTab.jsx`, and `TimeSkipModal.jsx` fast-forward controls (zero `overflow-x-*`, zero `truncate` on static labels).

### 2. NPC In-Scene Drives & Staged S0–S6 Intimacy Progression (SQLite Migration 72)
- **Migration 72 & Drive Engine (`db/core/migrations.py`, `mechanics/social/drives/`)**:
  - Added `npc_social_composure.drive_state_json` (Migration 72: `npc_in_scene_drives_v72`) plus the `mechanics/social/drives/` package (`constants.py`, `wants.py`, `initiative.py`, `resolver.py`, `formatting.py`) providing concrete `current_want` selection, spotlight rotation, hybrid initiative resolution, safety/fidelity/companion gates, turn-off matching, and one-way phone priming.
- **Sharpened 4/7/7 Axes & S0–S6 Stage Machine (`mechanics/intimacy/intimate_excitement/`, `game_engine/choices_cleaner/`, `services/turn/`)**:
  - Sharpened intimacy openness axes with legacy normalizers, implemented the S0–S6 stage machine (`bar_visible`/`active` split, warmup soft caps, staged S0–S2 romantic ladder, S3–S6 adaptive intimate slots, accepted NPC bid D6 promotion, afterglow cooling), hardened LLM/client anti-spoofing for bid/round/consent choice keys, and added Option A NPC drive pills and the S1–S6 staged excitement bar in the React UI.

### 3. Room of Desires Interactive Sandbox Overhaul & 5-Language Parity (`3,036` Synced Keys)
- **Interactive Sandbox Endpoints & UI (`api/routes/adventure/desire_room.py`, `mechanics/intimacy/desire_room/{sandbox,venues,lifecycle,partners,constants}.py`, `web/src/components/ActionPanel/{DesireRoomControlBar,DesireRoomTunePopover}.jsx`)**:
  - Added 6 Desire Room sandbox routes (`/eligible-contacts`, `/reroll`, `/stage`, `/summon-contact`, `/tune-partner`, `/venue`), expanded partner tuning, venue switching, and contact summoning, and shipped `DesireRoomControlBar.jsx` and `DesireRoomTunePopover.jsx`.
- **5-Language Parity (`localization/*.py`, `web/src/locales/*.json`) & Documentation**:
  - Synchronized **`3,036` JSON locale keys** (`+173` over `v4.5.1`) and **`2,142` frontend `t(...)` keys** across `en`, `pl`, `ms`, `de`, and `zh` with zero missing/mismatch issues (including gender-neutral Polish PeerPulse verbs, Malay `"Suara Astaka"` correction, and Chinese ellipsis standardization).
  - Updated [`README.md`](../README.md), [`DIRECTORY_MAP.md`](../DIRECTORY_MAP.md), and added agent workflow skills (`hikayat-crash-replay-and-perf`, `hikayat-e2e-playwright`, `hikayat-release-and-versioning`).

---

## 📦 Distribution Notes
- **Schema Compatibility:** `user_version` advances cleanly from `71` → `73` (Migrations 72 & 73); existing v4.x databases upgrade automatically on startup.
- **Clean Production Archive:** Packaged via `scripts/package_release.py` as `releases/hikayat-v4.6.0-clean.zip` (fresh `web/dist/` with zero `.webp` files, single-copy `web/public/patterns/`, zero `docs/`, zero test suites, zero dev/E2E runners, zero `icon/`, zero generated images, zero custom fonts, zero `.exe` binaries, zero SQLite DBs, and zero personal paths or secrets).
