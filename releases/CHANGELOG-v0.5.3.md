# Hikayat Release Changelog — v0.5.3

**Release Date:** 2027-01-01  
**Type:** Pre-1.0 Feature, UI & Sandbox Polish Release  
**Schema Version:** `user_version = 87` *(Migration `87`: `add_phone_read_state_and_acks_v87`; zero new pip or npm runtime dependencies)*

---

## 🌟 Overview

Hikayat **v0.5.3** delivers the **Smartphone OS Overhaul** with persistent DM/PeerPulse read-state and notification acknowledgements (`Migration v87`), **courier item gifting**, **live node-level signal/jamming fidelity**, a **unified Settings redesign** backed by shared `SettingsPrimitives.jsx`, **instant Combat Simulation Room controls** with full **Combat Sim & Room of Desires isolation**, and **World Atlas waypoint seeding hardening**.

SQLite `user_version` advances cleanly from `86` → **`87`**, and **5-language localization parity** expands to **`4,961` synchronized UI JSON keys** (`+166` over `v0.5.2`) plus **4 new Python localization strings** across `en`, `pl`, `ms`, `de`, and `zh`.

---

## 🚀 Key New Systems & Improvements

### 1. Smartphone OS Overhaul, Persistent Read-State (`v87`) & Courier Gifts
- **Migration `v87` (`db/core/migrations.py`, `db/core/schema.py`, `db/core/registry.py`, `db/sessions/sessions_repo.py`, `db/social/phone_commitments.py`):** Added `is_read` columns to `phone_messages` (backfilling player-sent messages as read) and `phone_gossip_feed`, plus the normalized `phone_notification_acks` table registered in `SESSION_TABLE_REGISTRY` with save-slot parity and turn-rollback cleanup.
- **New Phone Endpoints & Live Signal Fidelity (`api/routes/codex_phone/phone.py`, `api/deps.py`, `mechanics/world/locations/realms/hierarchy.py`, `api/routes/adventure/enrichment.py`):**
  - Added `POST /api/phone/{session_id}/notifications/ack` (`PhoneNotificationAckRequest`) to persist unread DM/PeerPulse counts and dismissed Home alert signatures.
  - Added `POST /api/phone/{session_id}/messages/{npc_id}/gift` (`PhoneGiftRequest`) for courier item gifting directly from DM threads with equipped, pact-locked, digital, and key-item guards plus affinity reaction logging.
  - Expanded `check_realm_comms_available()` and `realm_hud` to detect node-level `comms_isolated`, Faraday/dead-air rooms, and unpacified `combat_jam_comms` anomalous sites (`connected` / `spirit_relay` / `no_signal`).
- **Dispatch Channels, PeerPulse & Reminders (`api/routes/codex_phone/phone.py`, `mechanics/phone/{gossip_feed,player_dm,social_graph,branding}.py`, `mechanics/system/commitments_engine.py`, `localization/{en,pl,ms,de,zh}.py`):**
  - Hydrated synthetic read-only broadcast channels (`metropolitan_anomaly_watch` / `*_dispatch`).
  - Preserved `#VerifiedLead` tagging and recorded `sighted` Bestiary entries when PeerPulse rumors reveal scenario enemy species.
  - Aligned DM generation with `protagonist_voice`, fixed session-scoped character lookups and `cooldown_turns` in PeerPulse friend requests, allowed cancelling non-rendezvous commitments while offline, and localized `appointment_reminder_dm` across all 5 languages.
- **19.5:9 Smartphone SPA Overhaul & Shared Bounty Scope (`web/src/components/Phone/*`, `web/src/hooks/usePhone.js`, `web/src/utils/bountyScope.js`, `web/src/components/Modals/BountyBoardModal.jsx`, `api/routes/codex_phone/{quests,factions}.py`):**
  - Reworked Phone Home, Messages (courier gift picker, unread badges, read-only dispatch detection), PeerPulse Feed, Bounties (shared `bountyScope.js` filtering and faction acronym pills), Planner (academics/pact/pin cards and error banner), CourierMart/SchoolMart (direct `Equip` and `Pin to Quick-Belt` actions), Realty, Photos, and Phone Settings (`Compact` / `Large` 19.5:9 display size toggle).
  - Widened the docked phone rail (`25.5rem`), synced accurate unread/unacked badge counts, and preserved target app routing from notification toasts.

### 2. Unified Settings Redesign
- **Shared Primitives & Two-Group Navigation (`web/src/components/Modals/SettingsModal.jsx`, `web/src/components/Modals/settings/SettingsPrimitives.jsx`, `Settings*Tab.jsx`, `AccountSettingsTab.jsx`, `DashboardView.jsx`, `GameView.jsx`):** Introduced shared `SettingsPrimitives.jsx` (`SettingsGroup`, `SettingRow`, `SettingToggleRow`, `SettingSegmented`, etc.) and reorganized Settings into **Experience** (*Gameplay*, *Narration*, *Appearance*, *Audio*, *Shortcuts*) and **System** (*Data & Alerts*, *Account*, *Developer*) with legacy tab aliases (`preferences` → `gameplay`, `interface` → `appearance`, `others` → `data`, `telemetry` → `developer`) and streamlined tab layouts across all tabs.

### 3. Combat Simulation Room Instant Controls & Full Sandbox Isolation
- **Instant Debug Actions (`mechanics/combat/simulation_room.py`, `api/routes/settings_ws.py`, `web/src/components/Sidebar/debug/DebugSandboxPanel.jsx`, `localization/{en,pl,ms,de,zh}.py`):** Added `combat_sim_spawn_*` Quick Spawn buttons, `combat_sim_clear_bout` Reset Bout, and an Enemy Info Reveal toggle inside `DebugSandboxPanel.jsx`, backed by localized simulation notices (`clear_bout_label`, `clear_bout_notice`, `instant_spawn_notice`).
- **Combat Sim Isolation (`mechanics/combat/precompute.py`, `mechanics/combat/bridges/{social,spatial,world}_bridge.py`, `mechanics/combat/simulation_room.py`, `services/turn/resolve.py`):** Stamped `is_combat_sim` on combat reports, skipped `CombatEndedEvent` and `social_bridge` / `spatial_bridge` / `world_bridge` side effects inside the simulator, and extended enter/exit snapshots to preserve and restore `origin_choices`, `origin_dialogue_partners`, `origin_current_day`, `origin_current_minute`, `origin_awake_minutes`, and `origin_latest_combat_report`.
- **Room of Desires & Exit Continuity (`mechanics/intimacy/desire_room/lifecycle.py`, `mechanics/magic/pacts/turn_actions.py`, `mechanics/characters/physical_state/defaults.py`, `game_engine/choices_cleaner/{hybrid,pipeline}.py`, `game_engine/state/reducers/physical_transitions.py`, `api/routes/adventure/enrichment.py`):** Saved and restored `origin_choices` across Desire Room entry/exit, suppressed contextual pact choices inside sandboxes, scrubbed sandbox partner/enemy names and `intimate_update` / physical-state bleed on exit, and filtered Desire Room history entries out of post-exit enrichment.

### 4. World Atlas Waypoint Seeding Hardening
- **Targeted Seeding (`api/routes/adventure/locations.py`):** Extracted `_seed_missing_locations_and_waypoints()` and narrowed missing-waypoint checks to skip academic main quests and quests without incomplete sub-objectives or compiled dossiers.

---

## 📦 Distribution Notes
- **Schema Compatibility:** `user_version` advances cleanly from `86` → **`87`** (Migration `87`: `add_phone_read_state_and_acks_v87`); existing databases and saves migrate automatically on startup/load.
- **API Compatibility:** Strictly additive — no breaking changes; adds `POST /api/phone/{session_id}/notifications/ack`, `POST /api/phone/{session_id}/messages/{npc_id}/gift`, plus `combat_sim_clear_bout` and `combat_sim_spawn_*` debug actions.
- **Runtime Dependencies:** Zero new pip or npm runtime dependencies.
- **Localization:** **`4,961`** synchronized UI JSON keys (`+166` over `v0.5.2`) plus 4 new Python localization strings across `en`, `pl`, `ms`, `de`, and `zh` with `0` mismatches.
- **Clean Production Archive:** Packaged via `scripts/package_release.py` as `releases/hikayat-v0.5.3-clean.zip` (**15.33 MB**, `1,083` clean files; fresh `web/dist/` with zero `.webp` files in `web/dist/assets/`, zero `docs/`, zero test suites, zero dev/E2E runners, zero SQLite DBs, and zero personal paths or secrets).
