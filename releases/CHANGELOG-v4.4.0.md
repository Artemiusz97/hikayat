# Hikayat Release Changelog — v4.4.0

**Release Date:** 2026-12-11  
**Type:** Minor Release — Persistent Turn Outcome History, Unified Contacts & Natural Conversational Disclosure, Seasonal Item Badges & SPECIAL Modifier Breakdowns, Companion Choice Sync, Combatant Retirement & Hardening  
**Schema Version:** `user_version = 70` *(Migration 70; zero new runtime pip/npm dependencies)*

---

## 🌟 Overview

Hikayat **v4.4.0** overhauls turn observability, character relationships, and gear/stat transparency. Campaigns now record structured per-turn outcome logs in SQLite (`session_turn_outcomes`, Migration 70) with a dual **Outcome Logs / Narration** viewer in **Turn History** and turn stepping on **Latest Outcome**, alongside full turn-rollback coverage for smartphone DMs, daily interactions, and gossip feeds. Contacts and Codex character dossiers are unified into a single streamlined workflow driven by **natural conversational disclosure**—replacing rigid affinity-tier lockouts—while seasonal/weather item badges, source-attributed effective **SPECIAL** modifier breakdowns, live thermal comfort syncing on equipment/item changes, companion dialogue sync, deterministic combatant retirement, and child/anatomy safety guards harden everyday play.

---

## 🚀 Key Enhancements & Systems

### 1. Persistent Turn Outcome History, Phone Rollback Parity & SQLite Migration 70
- **Turn Outcome Storage & Endpoint (`db/core/schema.py`, `db/core/migrations.py`, `db/core/registry.py`, `db/sessions/memory.py`, `api/routes/adventure/routes_session.py`)**:
  - Added the `session_turn_outcomes` table via Migration 70 (`add_session_turn_outcomes_and_upgrade_arrival_v70`), registered in `SESSION_TABLE_REGISTRY` with save/load slot remapping, `delete_gt_turn` rollback, and child-record purge parity (`save_turn_outcome_log`, `get_session_turn_outcomes`, `update_turn_outcome_log_narrative`).
  - Exposed `GET /api/adventure/{session_id}/outcomes` (`get_session_turn_outcomes_endpoint`) to fetch structured turn outcome logs separately from full narration history.
- **Outcome Logs & Narration History UI (`web/src/components/Modals/TurnHistoryModal.jsx`, `web/src/components/Sidebar/outcome/LatestOutcomeCard.jsx`)**:
  - Added dual **Outcome Logs** and **Narration** tabs in Turn History with combat filtering, turn-progress counters (`showing_turn_x_of_y`), and `Prev` / `Next` turn navigation controls.
- **Phone Rollback & Waypoint Migration Parity (`db/core/registry.py`, `db/core/migrations_backfills.py`, `mechanics/world/waypoints/matching.py`)**:
  - Wired `phone_messages`, `phone_daily_interactions`, and `phone_gossip_feed` in `SESSION_TABLE_REGISTRY` to `rollback_session_normalized_state_after_turn` so rewinding turns cleanly reverts smartphone history alongside narrative and quest state.
  - Added `_migrate_upgrade_legacy_arrival_triggers_v70` and `normalize_waypoint_trigger` to upgrade legacy arrival waypoint triggers during Migration 70.

### 2. Unified Contacts, Natural Conversational Dossier Disclosure & Contact Exchange
- **Unified Contacts & Codex Overlays (`web/src/components/Sidebar/contacts/`, `CodexCharactersTab.jsx`, `api/routes/codex_phone/contacts.py`, `api/routes/codex_phone/lorebook.py`)**:
  - Retired the standalone `AcquaintancesView.jsx` panel and consolidated contact and acquaintance browsing into unified Contacts and Codex views (`ContactsPanel.jsx`, `CodexPanel.jsx`), overlaying closed-world roster identities and workplaces (`_overlay_wr_identity_and_workplace`) alongside partner context badges (`Ex-Partner`, `Current Partner`, `FWB`, `Casual Hookup`, `Secret Affair`).
- **Natural Conversational Disclosure (`models/trackers.py`, `mechanics/social/relationships/consequences.py`, `IntimateDossierPanel.jsx`)**:
  - Added `disclosed_likes`, `disclosed_dislikes`, and `disclosed_intimate_facts` (with defensive `coerce_disclosed_fact_lists` coercion) to `RelationshipUpdate`, backed by `extract_natural_dialogue_discoveries` and `extract_discovered_body_prefs` so personal records and intimate history unlock through natural conversation and direct inquiry rather than fixed affinity-level gates.
- **Scenario-Aware Contact Exchange (`mechanics/phone/branding.py`, `mechanics/narrative/scene/intent.py`, `localization/*.py`)**:
  - Added `scenario_supports_contact_exchange`, `resolve_contact_exchange_mode`, and localized `CONTACT_EXCHANGE_TEMPLATES` (`phone`, `correspondence`, `spirit_relay`) plus `CONTACT_EXCHANGE_KEYWORDS` and intent matching (`_matches_localized_contact_exchange`) across genres.

### 3. Seasonal Item Badges, Source-Attributed SPECIAL Modifiers & Live Comfort Sync
- **Pure Layer-2 Seasonal Badges & Envelope Normalization (`mechanics/items/seasonal_badges.py`, `mechanics/items/envelope.py`, `DIRECTORY_MAP.md`)**:
  - Added `mechanics/items/seasonal_badges.py` (`extract_seasonal_item_badges`, `extract_seasonal_badge_labels`, `is_passive_pack_item`, `can_item_dry_wet`, `merge_normalized_stat_modifiers`, `format_equipment_stat_badges`) alongside `extract_item_envelope` and `normalize_legacy_item_metadata` so equipment and consumables render unified seasonal, weather, and festival badges across `InventoryPanel.jsx`, `MerchantModal.jsx`, and `PhoneShopApp.jsx`.
- **Source-Attributed SPECIAL Modifier Breakdown (`mechanics/combat/attributes.py`, `api/routes/auth_characters.py`, `web/src/components/Sidebar/character/CharacterSheet.jsx`)**:
  - Added `compute_effective_special_modifiers` and attributed modifier sources in `CharacterSheet.jsx` (`Equipment`, `Status Effects`, `Weather & Comfort`, `Festival Attire`, `Spirit Court`, `Domain`) and enemy status eviction caps (`_evict_oldest_status_if_full` in `mechanics/combat/status_effects.py`).
- **Live Thermal Comfort & Outfit Layering (`api/routes/inventory_merchant.py`, `mechanics/world/calendar/comfort_engine.py`, `mechanics/characters/rosters/population_seeder.py`)**:
  - Added `_resolve_live_comfort_patch` on equipment/consumable actions for immediate HUD thermal comfort feedback, plus heavy-armor and outerwear layering helpers (`_is_heavy_combat_armor`, `_is_top_or_bottom_clothing`, `_is_outerwear_top`) and clean scene-entry roster hydration (`hydrate_roster_npc_on_scene`).

### 4. Companion Dialogue Choices, Combatant Retirement & Cast/Safety Hardening
- **Companion Dialogue Sync & Realm Guards (`api/routes/codex_phone/party.py`, `game_engine/choices_cleaner/pipeline.py`, `services/turn/prepare.py`, `localization/*.py`)**:
  - Added localized `SPEAK_WITH_COMPANION_TEMPLATE` and `sync_companion_speak_choices_on_session`, alongside `_extract_waiting_outside_low`, `_resolve_eligible_party_companions`, and `_is_companion_realm_restricted` so quick-talk companion choices stay synchronized with who is actually present and able to accompany the player.
- **Combatant Retirement & Anomalous Encounter Hygiene (`game_engine/quests/quest_turn_resolver.py`, `game_engine/turn/post_turn.py`, `mechanics/narrative/scene/dossier_compiler.py`, `mechanics/world/events/anomalous/inquiries.py`)**:
  - Added `retire_killed_combatants_in_session` and `_collect_dead_combatant_names_low` to cleanly retire slain combatants from active scenes/bounties, alongside disguised anomaly safeguards (`is_quest_or_disguised_anomaly_name`, `_is_anomalous_quest_target`).
- **Demographics, Wardrobe & Query Safety (`mechanics/characters/persona/core.py`, `game_engine/text/keywords.py`, `mechanics/characters/rosters/origin_mode.py`, `mechanics/intimacy/discreet_encounters.py`, `mechanics/characters/wardrobe/requests.py`, `db/social/contacts_repo.py`)**:
  - Added weighted beastfolk coat selection (`select_weighted_beastfolk_coat`) and `detect_beastfolk_anatomy_mismatch` prose guards, strict child-player intimacy safety checks (`is_child_player_profile`, `_is_child_safety_blocked`), `is_spicy_wearable_gift` wearable gift detection, and SQL `LIKE` escaping (`_escape_sql_like`) in `contacts_repo.py`.

### 5. Documentation & 5-Language Localization (`2,666` Synced Keys)
- Refreshed [`README.md`](../README.md) with a streamlined comparison table and focused technical/gameplay overview (zero Discord references), updated [`DIRECTORY_MAP.md`](../DIRECTORY_MAP.md) to register `mechanics/items/seasonal_badges.py`, and synchronized **`2,666` UI locale keys** across `en`, `pl`, `ms`, `de`, and `zh` plus Python keyword/template tables in `localization/*.py`.

---

## 📦 Distribution Notes
- **Schema Compatibility:** `user_version` advances cleanly to `70` (Migration 70); existing v4.x databases upgrade automatically on server startup.
- **Clean Production Archive:** Packaged via `scripts/package_release.py` as `releases/hikayat-v4.4.0-clean.zip` (fresh `web/dist/`, zero test suites, zero dev/E2E runners, zero `icon/`, zero generated images, zero custom fonts, zero `.exe` binaries, zero SQLite DBs, and zero personal paths or secrets).
- **Full Development Backup:** Branch `backup/v4.4.0` & Tag `v4.4.0-full` (mirrored to GitHub alongside local full dev/test archive `data/backups/hikayat-v4.4.0-tests-backup.zip`).
