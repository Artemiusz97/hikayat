# Hikayat Release Changelog — v3.8.0

**Release Date:** 2026-12-01  
**Type:** Minor Release  
**Milestone:** Spatial Graph Consolidation, Corridor Floorplans & 1-Hop Acoustic/Sightline Propagation (Migration 65), Interactive Room Props & Cover Positioning, Social Hierarchy & Cultural Deference Engine, Closed-World Cast Continuity, Non-Blocking Embarkation Polling, Browser Auto-Open & Qualitative Excitement Mode

---

## 🌟 Overview

Hikayat **v3.8.0** overhauls spatial simulation, social register enforcement, and session resilience. On the spatial layer, Epoch-2 campaigns consolidate onto `world_nodes` via cached `SpatialGraphView`, **Migration 65** introduces per-edge `sound_transmission` and `has_sightline` attributes driving **1-hop acoustic investigator arrivals** and **split-policy sightline witness detection**, and players gain interactive **Room Anchors & Prop Cover** actions across `ExamineModal`, `ActionPanel`, and structured actor pose schemas. On the social layer, the new **Social Hierarchy & Deference Engine** (`mechanics/social/hierarchy/`) enforces standing-aware speech registers, two-stage etiquette escalation with rollback recovery, and a 5-language quote auditor across live scenes, Phone DMs, and gossip feeds. Finally, v3.8.0 adds asynchronous campaign embarkation polling, automatic local browser launch on server readiness, LLM streaming/repair hardening, and a toggleable **Qualitative Excitement Meter Mode** synchronized across all 5 languages (`2,042` web i18n keys).

---

## 🚀 Key Implementations & Enhancements

### 1. Spatial Graph Consolidation, Floorplan Props, Tactical Cover & 1-Hop Propagation (Migration 65, `SpatialGraphView`, `mechanics/world/locations/propagation.py`)
- **Single-Source Spatial Graph & Per-Turn Cache (`game_engine/turn_context.py`, `db/world.py`)**: Added `SpatialGraphView` per-turn spatial caching (`get_one_hop_edges`, node/edge/state lookups) to cut redundant SQLite queries and consolidate Epoch-2 worlds onto `world_nodes` with zero `session_locations` writes while preserving full Epoch-1 legacy save compatibility.
- **Schema Migration v65 & Corridor Floorplans (`db/core/schema.py`, `db/core/migrations.py`, `db/core/migrations_backfills.py`, `db/saves.py`, `data/locations_seed.json`, `graph_seeder.py`, `seeds.py`, `seeding.py`)**: Added `sound_transmission` and `has_sightline` columns to `world_edges` (`world_edges_sound_transmission_and_sightline_v65`) with `_migrate_world_edges_propagation_v65` backfill, pre-v65 save-slot loading restoration (`db/saves.py`), and corridor-hub floorplan topologies across flagship multi-room facilities.
- **1-Hop Acoustic & Sightline Propagation (`mechanics/world/locations/propagation.py`, `mechanics/stealth/`, `mechanics/system/phone/social_graph.py`)**: Implemented 1-hop sound bleed and scheduled investigator arrivals (`evaluate_one_hop_acoustic_propagation`, `resolve_pending_acoustic_arrivals`) respecting locked thresholds and NPC door-key authority, `apply_acoustic_alert_bump` stealth escalation, prop cover stealth bonuses (`resolve_actor_cover_bonus`), and split-policy sightline witness detection (immediate sighting for overt crimes; local passerby checks plus a 1-turn close-call warning and context-gated cover prompt for discreet/intimate acts).
- **Interactive Room Anchors & Prop Positioning (`ExamineModal.jsx`, `ActionPanel.jsx`, `web/src/utils/roomAnchor.js`, `db/sessions.py`, `models/llm_schemas.py`)**: Added `CosmeticActorPose` and structured prop-interaction schemas, humanized focal-point labels (`humanize_focal_point`), turn-level `node_props_state` rollback snapshots (`ensure_turn_node_props_snapshot`), live position/cover badges in `ActionPanel`, and direct Move/Search/Take Cover/Step Out/Draft actions in `ExamineModal`.

### 2. Social Hierarchy, Cultural Deference & Etiquette Consequence Engine (`mechanics/social/hierarchy/`)
- **Hierarchical Standing & 5-Language Protocol Resolver (`catalog.py`, `resolver.py`, `formatting.py`)**: Built the 3-module hierarchy engine (`SocialStanding`, `DeferenceProtocol`) covering all 21 faction templates, faction leadership cross-references, adult/student institutional authority, and 5-language honorifics including non-binary address registers.
- **Etiquette Escalation, Pass-8 Quote Auditor & Phone Integration (`mechanics/social/deck.py`, `conversation_choices.py`, `game_engine/state/social.py`, `mechanics/system/phone/`)**: Wired hierarchy speech registers into actor cards, formal conversation decks, and pinned formal exit choices; added two-stage etiquette strike escalation with turn-rollback parity and "clear the air" atonement; enforced a 5-language Pass-8 quote auditor (`audit_and_guard_hierarchy_quotes`); and extended hierarchy protocols to Phone DMs, group threads, and gossip feeds.

### 3. Closed-World Cast Authority, Travel Phase Splitting & Scene Continuity (`game_engine/npcs/`, `game_engine/turn/pre_turn.py`, `services/turn/prepare.py`)
- **Strict Cast Lock & Pose Reconciliation (`cast_planner.py`, `stage_manager.py`)**: Hardened closed-world cast lock prompts (`is_closed_world_session`, `resolve_present_pose_actor`), `npcs_present` canonicalization, origin-room prop leak rejection during room transitions (`apply_llm_actor_pose_micro_updates`), and step-out / co-op player anchor isolation against stale LLM pose echoes.
- **Phase-Split Travel Directives (`pre_turn.py`, `prepare.py`)**: Separated departure vs. arrival travel directives across phases, expanded movement intent matching, and guarded locked-target pre-turn travel validation.

### 4. Non-Blocking Embarkation Polling, Browser Auto-Open & LLM/Choice Resilience (`api/adventure/routes_session.py`, `api/adventure/in_flight.py`, `server.py`, `llm_client/`, `game_engine/choices_cleaner/`, `web/src/hooks/useGameSession.js`)
- **Async Campaign Embarkation & Polling Recovery (`routes_session.py`, `in_flight.py`, `useGameSession.js`, `.env.example`, `config.py`)**: Converted `POST /api/adventure/start` to execute embarkation asynchronously alongside `GET /api/adventure/start-status/{user_id}/{start_id}` polling and automatic client recovery, paired with `LLM_OPENING_TIMEOUT=75.0` failover tuning and sanitized 500 error messages on turn/retry endpoints.
- **Automatic Local Browser Launch (`server.py`, `run_web.bat`, `.env.example`)**: Added readiness-gated local browser auto-open (`_start_browser_auto_open`) when the web server boots, opt-out via `--no-browser` or `HIKAYAT_NO_BROWSER=1`.
- **LLM Parsing & Canonical Choice Ordering (`llm_client/parsing.py`, `mechanics/narrative/chapter_plan.py`, `game_engine/choices_cleaner/pipeline.py`)**: Tightened strict JSON payload detection (`_has_strict_valid_json_payload`), preserved sampling penalties when retrying `response_format` 400s, fast-failed `chapter_plan.py` on 503/timeout cascades, and enforced canonical tier ordering putting story/quest hooks ahead of bounties and generic observe actions.

### 5. Qualitative Excitement Meter Mode, Localized Phone Branding & 5-Language Parity (`web/src/utils/excitementMeter.js`, `phoneDevice.js`, `SettingsModal.jsx`, `WorldOutcomeSidebar.jsx`, `mechanics/social/intimate_excitement.py`, `localization/`)
- **Qualitative vs. Numeric Excitement Toggle (`SettingsModal.jsx`, `UiPreferencesProvider.jsx`, `WorldOutcomeSidebar.jsx`, `cogs/adventure/embeds/scene.py`, `intimate_excitement.py`)**: Added the **Excitement Meter Display** setting (*Numeric + Label* vs. *Qualitative Only*), canonical `derive_excitement_status_key` status derivation, `roll_partner_demand` mechanics, and localized Discord intimacy callouts (including turn-off/hypersensitive boundaries).
- **Phone Device Localization & 5-Language Sync (`phoneDevice.js`, `mechanics/system/phone/embeds.py`, `api/codex_phone/factions.py`, `localization/`, `web/src/locales/`)**: Added clean localized device branding (*Smartphone, Cyberdeck, Comms Pad, Telegraph Pad, Arcane Slate*), prevented nested UoW writes on read-only faction/dossier inspection, and synchronized `2,042` web JSON locale keys alongside Python locale dictionaries (`EXCITEMENT_STATUS_LABELS`, `EXCITEMENT_UI_LABELS`, `ROOM_ANCHOR_LABELS`, `PHONE_DEVICE_NAMES`) across `en`, `pl`, `ms`, `zh`, and `de`.

---

## 📦 Distribution Packages
- **Clean Production Archive**: `releases/hikayat-v3.8.0-clean.zip` (Zero tests, zero icon assets, zero generated images, zero user fonts, zero `.exe` binaries, zero databases, zero secrets or personal path leaks).
- **Full Development Backup**: Branch `backup/v3.8.0` & Tag `v3.8.0-full` (Tracked repository snapshot mirrored to remote GitHub alongside local full test/dev backup archive `data/backups/hikayat-v3.8.0-tests-backup.zip`).
