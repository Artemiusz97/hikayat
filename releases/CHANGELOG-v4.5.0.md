# Hikayat Release Changelog — v4.5.0

**Release Date:** 2026-12-16  
**Type:** Minor Release — Scenario-Aware 18-Slot Equipment Overhaul, Starting Hooks & 3-Step Embarkation, Calendar UX Pass C & Schedule Redirects, Valentine Events, Debug Sandboxes & Hardening  
**Schema Version:** `user_version = 71` *(Migration 71; zero new runtime pip/npm dependencies)*

---

## 🌟 Overview

Hikayat **v4.5.0** delivers a scenario-aware **18-slot equipment overhaul** (SQLite Migration 71) alongside major campaign-start, living-calendar, and narrative-sandbox expansions. Characters now equip items across 18 canonical slots (`Main Weapon`, `Off-Hand Weapon`, `Shield`, `Armor`, `Head`, `Face`, `Outer Top`, `Inner Top`, `Bottom`, `Gloves`, `Shoes`, `Bra`, `Underwear`, and `Accessory 1`–`5`) governed by a deterministic Layer-2 Slot Engine with dynamic cross-slot locks, weapon-aware dual-wield math, atomic hand swaps, exposed-only undergarment continuity, and a click-driven Equipment UI. Beyond gear, v4.5.0 introduces 12 split scenario **Starting Hooks** catalogs (`92` hooks) paired with a redesigned 3-step Embarkation wizard, **Personal Calendar Pins** with festival memories and O(1) schedule redirects (`DEFAULT_SEASON_LENGTH = 21`), high-school **Valentine's Day** chocolate approach events, isolated **Combat Simulation Room** and **Room of Desires** debug testbeds, dynamic prompt token budgeting (`DynamicTokenBudget`), crisp `.webp` panel/reading patterns, consolidated Settings tabs, and **`2,862` synchronized 5-language locale keys** (`+196` over v4.4.0).

---

## 🚀 Key Enhancements & Systems

### 1. Scenario-Aware 18-Slot Equipment Overhaul & SQLite Migration 71
- **Canonical 18-Slot Roster & Layer-2 Slot Engine (`content/character_data.py`, `mechanics/items/equipment/slots.py`, `localization/*.py`)**:
  - Expanded `EQUIPMENT_SLOTS` from 12 to 18 canonical slots with `SLOT_GROUPS`, `COMBAT_STANCE_LABELS`, 5-locale slot keywords, accessory uniqueness enforcement (`validate_accessory_uniqueness`), dynamic mutual-exclusion & suppression rules (`compute_slot_states`, `compute_visible_slots`, `resolve_equip_conflicts`), full-body garment/enclosed-headwear/lingerie-set lock checks, and 3-layer scenario visibility gating (`is_undergarment_slots_enabled`, `is_non_combat_scenario`).
- **Expanded Item Catalogs, Class Kits & Starters (`mechanics/items/`, `content/json/characters/classes/*.json`)**:
  - Added dedicated `mechanics/items/facewear.py` and `mechanics/items/undergarments.py` catalogs, split clothing tops into `CLOTHING_INNER_TOPS` and `CLOTHING_OUTER_TOPS` (`mechanics/items/clothing.py`), propagated slot-engine flags across shops, SchoolMart, pacts, and lore catalogs, and updated all `10` genre class JSON catalogs (`88` classes × 5 locales) plus all starter-gear generation paths.
- **Weapon-Aware Combat & Dual-Wield (`mechanics/combat/attributes.py`, `mechanics/combat/player_turn.py`, `mechanics/combat/formulas.py`)**:
  - Enforced slot-driven weapon stances (1H+Shield, Dual-Wield, 2H), scaled off-hand weapon multipliers, shared canonical equipped-slot lookup, and capped top-layer garment **SPECIAL** stat contributions so layered clothing and armor remain balanced.
- **SQLite Migration 71, Atomic Hand Swap & API Payloads (`db/core/schema.py`, `db/core/migrations.py`, `db/core/migrations_backfills.py`, `db/characters/inventory.py`, `api/routes/inventory_merchant.py`)**:
  - Added Migration 71 (`migrate_equipment_slots_18_v71` / `_migrate_equipment_slots_v71`) and partial unique index `idx_inventory_char_equipped_slot` on `inventory(character_id, slot)`.
  - Added transactional `UnitOfWork` `equip_item`, `unequip_slot`, and `swap_weapon_hands` operations (safely staging hand swaps past the unique slot index), legacy slot migration & save-restore deduplication, plus `POST /api/inventory/swap-hands` and slot-state / combat-stance API responses.
- **Physical Continuity & Click-Driven Equipment UI (`mechanics/characters/physical_state/`, `web/src/components/Sidebar/character/`)**:
  - Synced `OPTIONAL_ACCESSORY_GARMENT_SLOTS` (`Head`, `Face`, `Gloves`) and undergarment continuity with exposed-only lingerie affinity effects and SFW/child-profile prompt guards (`defaults.py`, `transitions_gifts.py`, `prompt_builder.py`).
  - Replaced legacy inventory equipment layout with decomposed click-driven components (`EquipmentTab.jsx`, `EquipmentExpandedModal.jsx`, `EquipmentSlotTile.jsx`, `EquippableTray.jsx`, `BackpackTab.jsx`, `equipmentHelpers.js`).

### 2. Starting Hooks Catalog & Redesigned 3-Step Embarkation Wizard
- **12 Scenario Starting-Hook Catalogs (`content/json/campaigns/starting_hooks/*.json`, `services/turn/embark.py`, `mechanics/items/weapons.py`)**:
  - Added split scenario hook catalogs (`92` hooks across `12` genre files plus `_aliases.json` and `_meta.json`), wired embarkation hook seeding, and added custom weapon classification and archetype overrides during character/campaign setup.
- **3-Step Embarkation Flow (`web/src/components/Modals/embarkation/`)**:
  - Reorganized campaign creation into clear wizard steps (`ScenarioStep.jsx`, `StartingHookPicker.jsx`, `StartingGearStep.jsx`, `ToneAndRulesStep.jsx`, `useEmbarkationState.js`) with live starting-gear previews across the 18-slot system.

### 3. Calendar UX Pass C, Personal Calendar Pins & Calendar-Aware NPC Schedules
- **Personal Calendar Pins, Memories & Operational Flags (`mechanics/world/calendar/pins.py`, `memories.py`, `operational_flags.py`, `constants.py`, `db/core/schema.py`)**:
  - Updated `DEFAULT_SEASON_LENGTH` to `21` days, added pure validation/clamping for personal calendar pins (`clean_pin_text`, `clamp_pin_day_for_season_length`), festival memory retention (`FESTIVAL_MEMORY_RETENTION_YEARS`), and day/year operational schedule & severe-weather flags.
  - Added `POST`, `PUT`, and `DELETE /api/adventure/{session_id}/calendar/pins` endpoints alongside `CalendarDayPinsAndBirthday.jsx`, `calendarUxHelpers.js`, and refreshed `CalendarModal.jsx`, `CalendarDayDetailPanel.jsx`, `TimeSkipModal.jsx`, and `WeatherForecastModal.jsx`.
- **O(1) Calendar-Aware Schedule Redirects (`mechanics/world/presence/calendar_redirects.py`, `calendar_schedule_ctx.py`)**:
  - Added `CalendarScheduleContext` and deterministic O(1) NPC schedule redirects for festivals, winter off-seasons, festival eves, morning-after windows, and storm shelters integrated cleanly with `npc_schedule.py`, `npc_autonomy.py`, `presence_resolver.py`, and `routine_disclosure.py`.

### 4. Student Valentine's Day Encounters & Isolated Debug Sandboxes
- **High-School Valentine's Day Encounters (`mechanics/intimacy/valentine_events.py`)**:
  - Added deterministic classmate chocolate approach encounters (`VALENTINE_EVENT_ID`) gated to campus/time windows with romantic-partner/rival/secret-admirer candidate weighting, rollback-safe chocolate gifting, 4 special interaction choices, and elevated `VALENTINE_AFFINITY_MULTIPLIER` (`1.85×`) affinity gain.
- **Isolated Debug Combat Simulation Room (`mechanics/combat/simulation_room.py`)**:
  - Added an isolated debug combat testbed (`COMBAT_SIM_REALM_ID` / `COMBAT_SIM_ROOM_ID` / `COMBAT_SIM_INTENT`) featuring pre-entry snapshot/restore rollback, a 9-choice console builder, and level-scaled weak/elite/boss/multi enemy spawning.
- **Isolated Debug Room of Desires (`mechanics/intimacy/desire_room/`)**:
  - Added the `desire_room/` domain package (`constants.py`, `lifecycle.py`, `partners.py`) providing an isolated romantic/intimate/aftercare sandbox (`enter_desire_room`, `exit_desire_room`, `spawn_desire_room_partners`, `apply_desire_room_phase_jump`, `purge_desire_room_ephemeral_partners`) with clean exit cleanup.

### 5. LLM Context Budgeting, `.webp` Theme Patterns & 5-Language Localization (`2,862` Synced Keys)
- **Token-Aware Prompt Budgeting & LLM Transport (`mechanics/system/memory/budget.py`, `game_engine/prompts/`, `llm_client/`)**:
  - Added `DynamicTokenBudget` (`SceneMode`) to allocate input prompt budgets dynamically across context sections without shrinking generation output caps, alongside transport and capability refinements (`capabilities.py`, `state.py`, `transport_batch.py`, `transport_stream.py`) and process-local template DB cloning for isolated test initialization (`db/core/migrations.py`).
- **`.webp` Theme Patterns, Settings Consolidation & Documentation (`web/src/assets/patterns/*.webp`, `web/src/locales/*.json`, `README.md`, `DIRECTORY_MAP.md`, `scripts/package_release.py`)**:
  - Added crisp subtle/vivid `.webp` panel and reading pattern textures for signature and seasonal themes, retired the standalone `SettingsLanguageTab.jsx` into consolidated Preferences/Telemetry tabs, added `npm run test:agent`, excluded `docs/` from clean release packaging (`scripts/package_release.py`), updated [`README.md`](../README.md) & [`DIRECTORY_MAP.md`](../DIRECTORY_MAP.md), and synchronized **`2,862` UI locale keys** across `en`, `pl`, `ms`, `de`, and `zh`.

---

## 📦 Distribution Notes
- **Schema Compatibility:** `user_version` advances cleanly to `71` (Migration 71); existing v4.x databases upgrade automatically on server startup.
- **Clean Production Archive:** Packaged via `scripts/package_release.py` as `releases/hikayat-v4.5.0-clean.zip` (fresh `web/dist/`, zero `docs/`, zero test suites, zero dev/E2E runners, zero `icon/`, zero generated images, zero custom fonts, zero `.exe` binaries, zero SQLite DBs, and zero personal paths or secrets).
