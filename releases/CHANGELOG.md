# Changelog

All notable changes to **Hikayat** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning (SemVer 2.0.0)](https://semver.org/spec/v2.0.0.html).

---

## 🏷️ Version System Specification

Starting at **`v0.5.1`**, Hikayat uses **pre-1.0 Semantic Versioning (`0.Y.Z`)** while actively iterating toward a feature-complete game. **`v1.0.0`** is reserved strictly for when Hikayat is considered feature-complete; standard `MAJOR.MINOR.PATCH` SemVer applies from `v1.0.0` onward.

| Level | Identifier | Trigger Criteria | Examples |
| :--- | :--- | :--- | :--- |
| **Feature-Complete** | `1.0.0` | Reserved for when Hikayat's core vision and feature set are considered complete. | *(Future milestone)* |
| **Pre-1.0 Milestone** | `0.Y.0` | Major simulation/gameplay **paradigm shifts**, architectural overhauls, breaking API/save/interface changes, or multi-pillar feature eras prior to `1.0.0`. | *(Next major pre-1.0 era after `v0.5.x`)* |
| **Pre-1.0 Iterative** | `0.Y.Z` | New gameplay systems within the current era, targeted system overhauls, content/localization expansions, UI/UX refinements, perf/concurrency hardening, and bug fixes. | **`v0.5.1`** (Enemy & Bestiary, 3-Phase Narration/Pyrrhic/Choices, Merchant v2, Solo-First Cutover & README Overhaul) |

> **Versioning Transition Note:** Earlier releases (`v1.0.0`–`v5.0.0`) used legacy numbering and remain preserved below for historical accuracy. Treating `v5.0.0` as the `0.5.0` baseline, all subsequent releases follow **`0.Y.Z`** until `v1.0.0`.

---

## 📊 Version History Summary

| Version | Release Date | Type | Primary Milestone / Theme |
| :--- | :--- | :--- | :--- |
| **v0.5.3** | 2027-01-01 | **Pre-1.0** | Smartphone OS & Read-State Overhaul (`user_version = 87`), Courier Gifting, Unified Settings Redesign, Sandbox Isolation & Instant Combat Sim Controls: **Smartphone OS & Read-State (`v87`)** (`add_phone_read_state_and_acks_v87`, `phone_notification_acks`, `POST /api/phone/{session_id}/notifications/ack`, `POST /api/phone/{session_id}/messages/{npc_id}/gift`, node-level signal/jamming fidelity, synthetic read-only dispatch channels, `#VerifiedLead` Bestiary sightings, `protagonist_voice`-aligned DMs, localized `appointment_reminder_dm`, 19.5:9 Phone SPA overhaul w/ `Compact`/`Large` size toggle, wider `25.5rem` docked rail, shared `bountyScope.js` & CourierMart quick-equip/pin); **Unified Settings Redesign** (`SettingsPrimitives.jsx`, **Experience**/**System** grouped navigation w/ legacy tab aliases); **Sandbox Isolation & Instant Combat Sim** (`combat_sim_spawn_*`, `combat_sim_clear_bout`, Enemy Info Reveal, `is_combat_sim` bridge guards, Desire Room & Combat Sim `origin_choices`/state snapshot restoration & exit scrubbing); **Atlas Waypoint Hardening** (`_seed_missing_locations_and_waypoints`); rebuilt `web/dist/`, and **`4,961` synced 5-locale JSON keys** (`+166`) + 4 Python strings. |
| **v0.5.2** | 2027-01-01 | **Pre-1.0** | Entity Pacts & Patron Dwellings Modernization, Unified Intimate Preferences Engine, Protagonist Voice (`user_version = 86`), Model Readiness Probes, Path Security, Minimalist Frosted-Glass UI Consolidation & Contextual Sandbox Dock: **Entity Pacts (`410 Gone`)** (`mechanics/magic/pacts/{dwellings,encounters,taboos,turn_actions}.py`, isolated dwellings & containment chambers, unique `patron` Atlas icon, non-contact Patron actors, 2-stage taboos, tithe venue gating, 2-tab Contracts drawer); **Unified Intimate Preferences** (`mechanics/intimacy/preferences/`, ID-first catalog, salted deterministic rolling, structured matching, Desire Room tuning & choreography); **Protagonist Voice (`v86`) & Telemetry** (`add_protagonist_voice_v86`, `POST /api/settings/debug/probe-models`, `readiness_probe.py`, `p50/p90/p95`, speed tier & `last_served_provider`, `overhear.py`, `prompt_token_budget.py`, `path_security.py` CWE-22 hardening); **Frosted-Glass UI & Sandbox Dock Fix** (`Reduced Effects` toggle, decomposed Hero/Codex/Bounty/Outcome views, restored **Settings → Telemetry & Sandbox** with Calendar & Weather Sandbox, scoped `DebugSandboxPanel` strictly to active Combat Simulator / Room of Desires); rebuilt `web/dist/`, and **`4,795` synced 5-locale keys** (`+378`). |
| **v0.5.1** | 2026-12-30 | **Pre-1.0** | Pre-1.0 Versioning Cutover (`v5.0.0` → `v0.5.1`), Enemy & Dual-Layer Bestiary Overhaul, 3-Phase Narration / Pyrrhic Fail-Forward / Smart Choices, Merchant System Overhaul v2, Solo-First Cutover & README Overhaul (`user_version = 85`): **Enemy & Bestiary (`v82`)** (117 species across 10 genre families, 14 lineages, 10 roles, 24 affixes, 28 packs, 4 name grammars, WYSIWYG loot, `npc_capable` bridge, `Sighted → Analyzed → Mastered` Fog-of-War Bestiary, `EnemyTacticalCard`, `BestiarySubTab`); **Narration System Phase 1 (`v83`)** (Layer-2 `TurnBeatProfile` director, unified narration contract SSOT, overlap/off-quote guards, dual-field digests, `normal`/`adaptive`/`natural` defaults); **Fail-Forward Outcomes Phase 2** (pure Layer-2 `outcome_resolver`, opt-in amber **Pyrrhic Success**, Scene Friction rollback, 5-segment probability strip); **Smart Reactive Choices Phase 3** (`choice_director`, story-first ordering, anti-repeat, `Z3 CHOICE FOCUS` cues, bystander labels); **Merchant System Overhaul v2 (`v84`)** (`session_shops` spatial authority, patronage tiers, Pyrrhic haggling, cursed-relic gating, bulk trade, buyback, closed-shop peek, full-catalog online store, `MerchantModal` v2 & `PhoneShopApp` v2); **Solo-First Cutover (`v85`)** (retires 5 co-op REST routes & deprecates legacy rumor endpoint `HTTP 410`); overhauled contrast-first **`README.md`** w/ Mermaid turn diagram & 4 WebP screenshots in `docs/images/`; rebuilt `web/dist/`, and **`4,417` synced 5-locale keys** (`+176`). |
| **v5.0.0** | 2026-12-29 | **MAJOR** | Four-Pillar RPG Overhaul, Truth Graph v2, Venue-Slot Population, Dynamic Prologue & Living Starting Hooks (`user_version = 81`): Unified **Core Attributes** (`Body`/`Mind`/`Fate`, 21 breakpoints, 7 player-only Tier-11 Apex capstones, difference-curve checks, safe-hub respec, Migration `v81`, intrinsic NPC profiles, 3-stage Fog-of-War dossiers, `PER 11` `hidden_stature_sensed`, holistic combat/magic/economy/stealth/social/academics integration); **Consumables Schema v2** (archetype registry, 7-genre skins, Quick-Belt pinning & Option 1 filtering, OOC slotted buffs, 2-stage alcohol, share/gift, thermal/fatigue/intimacy hooks); **Magic Overhaul & Workshop Spellcraft** (6 Arcane Arts, 71+13 spells, Cast Modes, `1/1/2` role runes, Anomalous Resonant Convergence & Medium loops, Grimoire pins, Awakening re-attune, OOC casting, Resonance Scan); **Equipment Trait Synthesis & Buildcraft** (4x4 tier tables, compositional naming, `E0`–`E3` resonance, 57 curated affixes, branching E3 passives, 1–3 slot reversible workshop mods, elemental reactions, physical/magical workshops, `CharacterSheet` wards/passives); **Truth Graph Quest Engine v2** (Venue-Slot Situation Compiler, Unified Heat `0/6`, Semester Arc & Spirit Court v2 migration, decluttered quest/Caseboard UI); **Dynamic Venue-Slot NPC Population** across all 11 scenarios (Migration `v80`, compact zone pools, `world_roster`-bound faculty & faction leadership); **Quest Narrative Payoff, Inter-Chapter Bridge & Dynamic Prologue** (GM Story Director, walk-back-free debriefs, skip-prologue toggle); **Living Starting Hooks Composer** (upgraded catalogs, canon cast binder, marquee hooks, child gating, `preview_location`); plus `protective_facewear_matcher`, `"Hidden in Shadows"` sync, and `ReadUnitOfWork` write-guard fixes, rebuilt `web/dist/`, and **`4,241` synced 5-locale keys** (`+884`). |
| **v4.8.2** | 2026-12-25 | Patch | Combat System Overhaul, Zero-DDL Migration `v79`, Living World Combat Bridges, Physical Continuity Lexicon & Sakura Backdrops (`user_version = 79`): Single-commit `VitalsLedger` & session-scoped `GET /api/character/{uid}?session_id=`, symmetric hit/crit/damage math, canonical `STATUS_REGISTRY` & hybrid DoTs (`8%` boss cap), 3-Hook `CombatBridge` & `AnomalousCombatAdapter`, dynamic-initiative interleaved `round_engine.py`, 5-locale `custom_classifier.py`, pre-LLM terminal resolution (zero permadeath, non-lethal KO/surrender, `combat_report`, zero-stat Zone-3 directives), Awakened `0 MP` basic to `magic[0]` & guaranteed `AUTO` `DEFENSIVE_GUARD`; `INT`-weighted `derive_mp` + zero-DDL Migration `79`, Melee/Ranged weapon profiles, armor weight INIT/EVA/stagger/regen, shield `40%` block, HTTP 400 mid-combat armor lock (free Weapon/Shield/`swap_weapon_hands`), hybrid Quick-Belt `+100 INIT` consumables with persisted weapon coatings & merchant `vs_equipped` sync across haggle/buy; `CombatInitiativeRail`, `CombatModifiersStrip`, 6-variant `CombatReportCard`, shared `ActionChoiceCard`, 5-tab `CombatDeckGrid` (fog-of-war zero-spoiler pills, Lethal/Non-Lethal toggle, lockdown Flee gate, inline `Items`, `Scene`), `CharacterSheet`/`CharacterCreatorModal` fixes; 3 Living World bridge packs (`social_bridge.py`, `spatial_bridge.py` w/ materialized `clothing` wear & pre-snapshot rollback parity, `world_bridge.py` w/ Round-1 intel, word-boundary epistemic facts, zero-crime/zero-gold `parley_resolved`, PeerPulse, Threat Clock & pass-exempt `medical_excuse`); externalized `physical_continuity_lexicon.json`, portable-prop preservation, SDXL wardrobe/intimate grounding & NPC `physical_conditions` chips; 4 Sakura backdrops, `BackdropSwitcher.jsx`, light-theme tuning, rebuilt `web/dist/`, and `3,357` synced 5-locale keys (`+148`). |
| **v4.8.1** | 2026-12-24 | Patch | Three-Scenario Location Overhaul, Shared Seed Composition, Zero-DDL Migration `v78` & Cross-Mode Physical Continuity (`user_version = 78`): Layered `extends`/`zone_patches`/`facility_ref` composition (`content/data_paths.py`), shared 8-building campus fragment (`_fragments/campus_facilities.json`) with `wing`/`room`/`alcove` trees, `anomalous_high_school.json` collapsed to a 40-line manifest (net `-8,563` lines, `0` dropped `node_id`s), all 6 legacy `parent_sub_id` entries retired, Group A–D overhaul (`sub_park_thicket` duplicate fix, `loc_seaside_cafe` parity, expanded `loc_player_house`/6 realty estates/3 Spirit Court Villas, `realty_catalog.py`/`folklore_spirit_courts.py`/`folklore_ghoul.py` sync); 4 new `UNIT_TEMPLATES` w/ `attach_under_slug` & raw-conn safety, role-aware eager `residence_fog.py` NPC homes (fixed `"Quarters"` privacy leak), empty dynamic `FACILITY` rollback; Love Hotel owning-unit `suite_fee`, `SpatialGraphView.refresh_from_db()`, `same_suite_hop` & `< 12:00 PM` next-morning checkout grace parity; unified static-home/unit Sleep auto-walk, Living Room companion parking, expanded shower refresh, meal-hour Kitchen/Living/Bedroom staging, FACILITY-scoped recursive `resolve_node_id_from_location()`, club/shop alcove exemption; zero-DDL Migration `78` (`reconcile_three_scenario_room_trees_v78(conn)` strictly after `v77`/`v57`/`v60`/`v65`, patched `v57`, Spirit Villa visibility, `privacy_level`/`access_tier` sync, `contacts.relations_json`, stale foyer-to-loft edge cleanup); cross-mode physical continuity (`continuity.py`, `physical_guard.py`, `pre_turn.py` preview), excitement satisfaction/climax payloads, quest/dossier/parsing polish, `PlayerExcitementCard.jsx`/`PresentNpcsCard.jsx` HUD badges, rebuilt `web/dist/`, and `3,209` synced 5-locale keys (`+12`). |
| **v4.8.0** | 2026-12-23 | Minor | Recursive Room Trees, Unenclosed Discreet Alcoves, World Atlas Breadcrumb Drill-Down Overhaul & Persistent `world_seed` (`user_version = 77`): SQLite Migrations 76 (`sessions.world_seed`) & 77 (`world_nodes.space_role`, `created_turn`, `idx_world_nodes_parent_role`, full `parent_sub_id` runtime retirement, atomic dynamic-room rollback & top-down path disambiguation); `room_tree.py` (`MAX_ROOM_TREE_DEPTH = 3`, `MAX_DYNAMIC_ALCOVES_PER_ROOM = 2`, venue denylist, furniture-noun rejection), `unit_templates.py` (5 templates, eager player/Tier-1 purchase vs lazy fogged NPC units), Wave-1 alcoves across HQ/cafés/libraries/parks/hospital; multi-segment realm-aware badges & 2–5 segment prose arrow sanitizers; depth-1 adjacency, entrance auto-landing, companion Living Room parking, `can_sleep`-gated Bedroom auto-walk, role-aware eviction, shared-hall (`fac_agency_residence`/`fac_temple_residence`) ownership/unlock isolation, symmetric independent `privacy_level` unlock rank, non-service alcove shop/notice-board guards, awake `night`-block staging, server-stamped `create_alcove_spec` trust boundary; read-only `GET /api/locations/{sid}` `room_tree` contract + `quests.py`/`realty.py` API parity; Approach A World Atlas drill-down UI (`WorldMapIconTooltip`, `WorldMapLegendBar`, `WorldMapBreadcrumbs`, `WorldMapFacilityRow`, `WorldMapRoomTree`, icon-only `?`, viewport-clamped popovers, LIFO `Escape`, retired `WorldMapNodeCard.jsx`); in-world quest agency choices, Action Panel stat/odds capsule polish, `httpx>=0.27.0`, rebuilt `web/dist/`, and `3,197` synced 5-locale keys (`+48`). |
| **v4.7.0** | 2026-12-22 | Minor | Social System Overhaul, 3-Tier Venue Privacy & Relocation, Unified Phone DM Energy & Color-Coded Action Panel (`user_version = 75`): SQLite Migration 75 (`npc_social_composure` 7 new cols, `150`/`200` backfill, atomic rollback, `user_settings.show_social_meter` default `0`); 33-trait roster (`outgoing`/`reserved`/`easygoing`, symmetric incompatibilities, enriched `32` stances, domain-salted `axis` hashes), `14` hobbies, `12+3` Veil-aware topics (`arcane_creatures` Fantasy alias), `5` weather groups & seasonal/festival tastes (`hobbies_topics.py`); `NpcSocialProfile`, `9` `SOCIAL_CATEGORIES`, 3-tier dialogue privacy & `relocation.py` (`social_profile.py`, `LEWD_EXPLICIT_KEYWORDS` exported); Social Energy & Vibe engine, staleness, soft daily affinity taper, `3–5` turn borrowed-time departures, `35/25/20/20` context deck, hostile Clear-the-Air & stale bid suppression, `S0` topic steering + Zone-3 Provocative Voice, unified Phone DM Social Energy (`0.60× * dm_drain_mult`); `active_dialogue_social` & masked `seasonal_tastes` API payloads, color-coded `ChoiceList.jsx`, dialogue category filter chips, default-hidden social meter, localized season pills & Fantasy Codex deduplication across all 5 languages, rebuilt `web/dist/`, and `3,149` synced 5-locale keys (`+75`). |
| **v4.6.1** | 2026-12-21 | Patch | Intimate Micro-Spatial & Layered Clothing Continuity, Dynamic-First Choice Options, SDXL Intimate Prompting Overhaul & Player Excitement HUD (`user_version = 74`): SQLite Migration 74 (`user_settings.sdxl_intimate_explicitness`, `sdxl_intimate_framing`); pre-turn clothing barrier & micro-spatial transition directives, first-class tactile layered undressing (`undress_partner`/`undress_self`), canonical `scene_position`/`contact_surface` state & guarded `@@META cloth:` sync (respecting Commando/Bra-less & child safety), bare state-token filtering; Dynamic-First Slot Intent Contracts (3–4 fresh LLM choices + tail anchor preservation), personality soft DC alignment & `partner_meter >= 75%` finishing momentum lock; new `media/intimate_sdxl.py` helper (6-slot garment-to-Danbooru mapping, tiered arousal/climax/afterglow/demeanor expressions, 5 Desire Room themes + alcove & surface scenery, Explicit/Suggestive & POV/Duo framing, multi-partner group intimacy, NSFW-scenario SFW negative contrast, strict child-NPC/child-PC stripping); `player_excitement` & `intimate_micro_state` enrichment, `PlayerExcitementCard.jsx` above `PresentNpcsCard`, `IntimateMicroStateStrip.jsx` above choices, SDXL toggles in `SettingsPreferencesTab.jsx`, rebuilt `web/dist/`, and `3,074` synced 5-locale keys (`+38`). |
| **v4.6.0** | 2026-12-20 | Minor | High School Academics & 8-Plot Semester Arcs, NPC In-Scene Drives & Staged S0–S6 Intimacy Progression, and Interactive Room of Desires Sandbox (`user_version = 73`): SQLite Migration 73 (4 normalized academic tables, registry/save-load nested snapshot & co-op remapping, rollback replay) & `mechanics/academics/` package; Autumn Y1 D1 calendar anchor, rebalanced 14/21/28d school festivals, Winter snow closure weather override, campus gate & all 8 Semester Arc `WorldScar` mechanical overrides; classroom effort statuses (`Study Fatigue`, `Mental Burnout`, `Refreshed Mind`) with live expiry & sleep/nap/food recovery; 1-turn class attendance, 17-student `S/A/B/C/D/F` leaderboard, Top-3 `+10G/day` honor stipend, 1/day `INT` study, 2-paper skippable Term Exams + fast-forward + co-op Term 4 gating, live Term 4 Direct Epilogue + AHS Case A/B sync + NG+ Year 2+ rollover; 8-plot semester arcs catalog (`high_school_semester_arcs.json`) + Plot #7 protection, seasonal 12-chapter `CampaignSpine` & `dossier_compiler.py` seasonal peaks, `Academic Main Quest` (`is_story_quest = 0`), `GET/POST /api/adventure/academics/*`, 5-locale PeerPulse buzz, `SchoolClassBanner.jsx`, `AcademicsTab.jsx` & `TimeSkipModal.jsx`; SQLite Migration 72 (`npc_social_composure.drive_state_json`), `mechanics/social/drives/`, sharpened 4/7/7 axes, S0–S6 intimacy stage machine, anti-spoofing hardening & Option A UI pills; 6 interactive Desire Room sandbox endpoints (`api/routes/adventure/desire_room.py`), `DesireRoomControlBar.jsx` & `DesireRoomTunePopover.jsx`; refreshed `README.md`/`DIRECTORY_MAP.md` & `3,036` synced 5-locale keys. |
| **v4.5.1** | 2026-12-16 | Patch | Theme Pattern Deduplication & 1.5× HiDPI WebP Optimization, Combat Hit-Chance Odds, Sentinel/Choice-Cleaner Hardening & Narrative/Social/Wardrobe Fixes (`user_version = 71`): Moved all 28 theme pattern WebPs from `web/src/assets/patterns/` to `web/public/patterns/` (mounted via `SafeStaticFiles` `/patterns` and Vite `preview.proxy`, zero `.webp` emitted to `web/dist/`) and re-encoded at 1.5× HiDPI (`1440×504` / `672×672`, `q=78`, step-2 alpha quantization), cutting pattern weight from `~6.90 MB` duplicated to `1,510.1 KB` compressed and shrinking the clean release zip from `17.26 MB → 11.90 MB` (`−31%`); added `hit_chance` / `is_hit_chance` combat odds override (`OddsBreakdownBadge.jsx`, `2,863` synced 5-locale keys); hardened sentinel choice parsing/completion (`parsing.py`, `capabilities.py`, `transport_stream.py`), `<ref>`/CJK truncation checks, late-session `DynamicTokenBudget` caps, and inactive Combat Sim / Desire Room choice cleanup + exit refresh; retired legacy Epistemic Watch HUD in favor of lightweight eyewitness memories (`db.add_npc_memory()`); expanded activity tags (`activity_tags.py`, `sync_scene_npc_activities`), Desire Room wardrobe dossiers, beastfolk species/anatomy guardrails (`format_species_anatomy_guardrail`), pronoun tag hygiene, and quoted-text / `deduce_clues` travel guards. |
| **v4.5.0** | 2026-12-16 | Minor | Scenario-Aware 18-Slot Equipment Overhaul, Starting Hooks & 3-Step Embarkation, Calendar UX Pass C & Schedule Redirects, Valentine Events, Debug Sandboxes & Hardening (`user_version = 71`): SQLite Migration 71 (`migrate_equipment_slots_18_v71` + partial unique index `idx_inventory_char_equipped_slot`), Layer-2 Slot Engine (`mechanics/items/equipment/slots.py`) across 18 canonical `EQUIPMENT_SLOTS` (`Main Weapon`, `Off-Hand Weapon`, `Shield`, `Armor`, `Head`, `Face`, `Outer Top`, `Inner Top`, `Bottom`, `Gloves`, `Shoes`, `Bra`, `Underwear`, `Accessory 1`–`5`) with dynamic locks & 3-layer gating, new `facewear.py` & `undergarments.py` catalogs, split `CLOTHING_INNER_TOPS`/`CLOTHING_OUTER_TOPS`, updated 10 genre class JSONs (`88` classes) & starter paths, weapon-aware dual-wield & top-layer SPECIAL cap, atomic `UnitOfWork` `equip_item`/`unequip_slot`/`swap_weapon_hands`, `POST /api/inventory/swap-hands`, exposed-only undergarment continuity, and decomposed click-driven Equipment UI (`EquipmentTab.jsx`, `EquipmentExpandedModal.jsx`); 12 split Starting Hooks catalogs (`92` hooks) & 3-step Embarkation wizard (`StartingHookPicker.jsx`, `services/turn/embark.py`); Personal Calendar Pins (`/calendar/pins`), `DEFAULT_SEASON_LENGTH = 21`, festival memories & O(1) schedule redirects (`calendar_redirects.py`); student Valentine events (`valentine_events.py`), isolated Debug Combat Simulation Room (`simulation_room.py`) & Room of Desires (`desire_room/`), `DynamicTokenBudget` prompt budgeting, `.webp` theme patterns, retired `SettingsLanguageTab.jsx`, updated `README.md`/`DIRECTORY_MAP.md`, and `2,862` synced 5-locale keys. |
| **v4.4.0** | 2026-12-11 | Minor | Persistent Turn Outcome History, Unified Contacts & Natural Conversational Disclosure, Seasonal Item Badges & Hardening (`user_version = 70`): SQLite Migration 70 (`session_turn_outcomes` table + legacy arrival trigger upgrade) & `GET /api/adventure/{session_id}/outcomes`; dual **Outcome Logs** / **Narration** tabs, combat filter & `Prev`/`Next` stepping in `TurnHistoryModal.jsx` and `LatestOutcomeCard.jsx`; full turn-rollback parity for `phone_messages`, `phone_daily_interactions`, and `phone_gossip_feed`; retired `AcquaintancesView.jsx` in favor of unified Contacts/Codex views with roster workplace overlays, partner context tags & natural conversational dossier disclosure (`RelationshipUpdate`, `consequences.py`) plus scenario-aware Contact Exchange (`phone`/`correspondence`/`spirit_relay`); Layer-2 `mechanics/items/seasonal_badges.py`, source-attributed `compute_effective_special_modifiers` breakdowns, live thermal comfort sync on item equip/use (`_resolve_live_comfort_patch`), localized companion speak choice sync, slain combatant retirement (`retire_killed_combatants_in_session`), beastfolk coat/anatomy & child-profile safety guards, refreshed `README.md`, and `2,666` synced 5-locale keys. |
| **v4.3.0** | 2026-12-09 | Minor | Multi-Layer Festivals, Occult Omens, NPC Birthdays, Thermal Comfort & Seasonal Apex (`user_version = 69`): Multi-layer 5-locale festival & occult omen catalog (`festivals.json`, `festival_engine.py`) with spoiler-safe veil discovery; deterministic `blake2b` NPC birthdays, household/affinity visibility, gift multipliers & smartphone feed/DM reactivity; SQLite Migration 69 (`user_settings.seasonal_mechanics_intensity`: `Cozy`/`Balanced`/`Harsh`) + thermal comfort, wardrobe readiness, outdoor wetness & duo umbrella sharing (`comfort_engine.py`); elemental/stealth weather modifiers (`seasonal_modifiers.py`), festival bounties, **Seasonal Apex Contracts** (`festival_bounties.py`, `seasonal_spawns.py`), seasonal merchant/SchoolMart stock, **Omikuji** fortune draws & mystery items (`festival_shop.py`); shared canonical `seasonalDaylight.js` curves, `CalendarDayDetailPanel.jsx`, Telemetry sandbox controls (`/api/debug/{user_id}`) & `2,645` synced 5-locale keys. |
| **v4.2.0** | 2026-12-07 | Minor | Custom Calendar, Multi-Period Weather Engine & Hardening (`user_version = 68`): Deterministic 4-season calendar (`14`/`21`/`28`-day cycle) with seasonal sunrise/sunset daylight curves, 4 daily weather periods, 7-day forecast, indoor/temporal-stasis suppression, SQLite Migrations 67 (`result_display` removal) & 68 (`season_length`, `calendar_state_json`), prompt/SDXL climate grounding, split HUD pills, Calendar (`K`) & Weather (`W`) modals + ambient backdrop weather particles; unified backend/frontend input & choice bounds (`text_bounds.py`, `inputBounds.js`) with CRLF/422/WS validation & bool-slot rejection; cursor-paginated Phone DMs/Feed + 2,400-char tail-capped DM history; expandable Map NPC lists & GameMenu SFX toggle; interactive Sakura & Christmas canvas particles; adaptive LLM CoT stripping & examine pacing tokens (`2,519` synced 5-locale keys). |
| **v4.1.1** | 2026-12-07 | Patch | Seasonal Themes, Interactive Particles, Settings Tabs & Layout Hygiene (`user_version = 66`): Added `halloween` and `cny` dark OKLCH seasonal themes (`15` total themes grouped into Scenarios/Signature/Seasonal), ambient + interactive hybrid canvas particles, batched `viewportPatternSync.js` grid alignment (`960px 336px` tiles) & unified modal scrims; split Settings into dedicated Audio, Shortcuts (`hotkeysEnabled` toggle), and Others (Chronicle exports, alerts & offline cache) tabs; enforced ESLint `overflow-x-auto`/`scroll` ban & multi-locale wrapping (`2,403` synced 5-locale keys); refreshed `README.md` with zero Discord references. |
| **v4.1.0** | 2026-12-06 | Minor | Wave 1 Web-Native UX & Tier 1 Architecture/Concurrency Milestone (`user_version = 66`): Global hotkeys, `Ctrl+K` Command Palette, Action Lenses, Zen Focus & 40-choice / 320-char cap lift; Living Hypertext Prose, `CheckBreakdownPopover` & Turn History filters; 50 manual saves + 10 rolling `autosave:` slots, `.hikayat.json` import/export & Illustrated HTML / EPUB3 storybooks; Web Audio SFX, sentence-chunked TTS, Docked Phone + live toasts, network-first PWA `sw.js`, IndexedDB Offline Chronicle & Web Notifications (`2,384` verified 5-locale keys); plus `StoryFeed` `content-visibility`, `npm run typecheck`, `TaskSupervisor`, `Idempotency-Key`, Share-Mode rate limits, bounded WS queues, waterfall telemetry, `StreamingContext`, FTS5 `/api/search/{session_id}` & major React component splits. |
| **v4.0.0** | 2026-12-06 | **MAJOR** | Web-Only Overhaul Milestone: Complete Discord bot removal (`cogs/`, `bot.py`, `run_bot.bat`, `discord.py`), SQLite Migration 66 (`users`, `server_meta`, `sessions.{invite_code,is_public}`, drop `discord_users`/`session_locks` & obsolete columns), in-process lock registry (`db/core/locks.py`), local `scrypt` accounts + guest upgrades + `token_version` HMAC auth + admin remote debug + offline CLI recovery (`--reset-password`, `--set-admin`, `--revoke-admin`), Public/Invite-Only Co-op + `?join=<code>` links + Host Regenerate/Kick/Leave, multi-tab auth sync, Mobile PWA manifest, background-tab title notifications, Chronicle `.md` export & 5-locale sync (`2,149` keys). (`v3.11.0` preserved as final Discord + Web milestone.) |
| **v3.11.0** | 2026-12-06 | Minor | Final Dual-Channel (Discord + Web) Milestone: Optional Objectives Validation & Self-Healing (`mechanics/narrative/quests/optional_objectives.py`, `OptionalSpecsEnvelope`, `optional_templates_by_bucket`, 5-locale effect badges), Web Theme Overhaul (`Sakura` & `Christmas` OKLCH themes + `ThemeParticlesOverlay.jsx` ambient canvas particles), Character Creator Redesign with Selectable `teen` Age Group (`PLAYER_SELECTABLE_AGE_GROUPS`), and Cast Stage-Role / Dialogue Focal Continuity (`Talking with {names}`, choice stat-prefix stripping & direct `venv` launchers). |
| **v3.10.0** | 2026-12-05 | Minor | ~5× Non-LLM Turn Hot-Path Speedup (`~1,891 ms` → `~355 ms` mature mean via write-invalidated UoW read cache, column-pruned `db.get_session_meta()`, deduplicated quest/world/contact/physical-state reads, and compiled `person_names` token cache), Vitest + RTL Frontend Smoke Suite (`web/vitest.config.js`, `27` smoke tests wired into `run_release_gate.py`), Static Content Consolidation (`content/` & `content/json/`), Adversarial MoA Audit Hardening (savepoint/DDL/path/cancel safety, deep-copied preload bundles & `tests/test_hot_path_budgets.py` gate), and Static Web Asset Deduplication (`copyPublicDir: false` + direct FastAPI `web/public/` mounts, `-3.23 MB` clean release size). |
| **v3.9.0** | 2026-12-04 | Minor | 4-Layer Domain Architecture Overhaul (`DIRECTORY_MAP.md`, zero-exception boundary enforcement across `623` logic files), Split JSON Catalogs with Cached Loaders (`data/catalogs/`), 10 Core Monolith Decompositions (`merchant/`, `namegen/`, `physical_state/`, `factions/`, `bounty`, `intimate_excitement/`, `quest_engine/`, `state/social/`, `state/reducers/`, `stage_manager/`), React Domain Consolidation (`Modals/`, `Sidebar/`), and Player/NPC Age-Group Demographics (`age_group`, `2,047` locale keys). |
| **v3.8.0** | 2026-12-01 | Minor | Spatial Graph Consolidation & Migration 65 (`SpatialGraphView`, floorplans, 1-hop acoustic/sightline propagation, Room Anchors & Prop Cover), Social Hierarchy & Cultural Deference Engine (`mechanics/social/hierarchy/`), Closed-World Cast Continuity, Non-Blocking Embarkation Polling, Browser Auto-Open & Qualitative Excitement Mode. |
| **v3.7.0** | 2026-11-27 | Minor | Multi-Realm World Hierarchy & Dynamic Rifts (`realms/`, Migration 63), Veiled Spirit Realm v2 & 3 Spirit Courts with 90+ Sworn Ally Summons (Migrations 62/64), Dual-Form Al-Ghul, Categorized Online Store & SchoolMart, 24h Analog Clock Dial, Stature/Anatomy Reaction Engine, Tailscale Security & Full Package Decomposition. |
| **v3.6.0** | 2026-11-22 | Minor | Core Monolith Package Decompositions (`db/core/`, `db/social/`, `api/adventure/`, `services/turn/`, `game_engine/turn/`), Persistence SQL Purity, Expanded Python & ESLint 9 Quality Gates, and Concurrency/Audit Hardening. |
| **v3.5.0** | 2026-11-22 | Minor | Zero-Turn Scene Examine & Tactical Intel, Declarative 41-Table Session Registry (`db/registry.py`) & Pooled `ReadUnitOfWork`, Acrylic Glassmorphism UI & 12 `.webp` Scenario Backdrops, Drop-In Custom Fonts (`custom_fonts/`), 5-Mode Consumables & Scenario Currencies. |
| **v3.4.0** | 2026-11-20 | Minor | Outlaw Factions & 10-Wing HQs (Migration v60), 68 Special Agent Blueprints & 3-Stage Population Engine, Native `<dialog>` World Map Modal Overhaul, Narrative Pacing & Prose Styles (v58/v59), Hybrid Reasoning Streaming. |
| **v3.3.0** | 2026-11-17 | Minor | Migration v57 Anomalous Locations Integrity, Procedural Urban City Profiles, Unified Merchant UI Authority, Quest Climax & Remote Travel Guards, and Code Hygiene Sweep. |
| **v3.2.0** | 2026-11-16 | Minor | Dynamic NPC Wardrobe & Continuity Engine (`mechanics/social/wardrobe/`), SDXL Attire Prompt Synthesis, `KnownWardrobeCard` Fog-of-War UI & 5-Language Parity. |
| **v3.1.0** | 2026-11-16 | Minor | Anomalous Sites Package (36 Pacifiable Wild Sites, Spatial Puzzles & Harvesting), School Club & Rival Turf Hardening, Private Residence Access Gates & UI Parity. |
| **v3.0.0** | 2026-11-15 | **MAJOR** | Living World NPC Autonomy, Epistemic Asymmetry Matrix (`epistemic_facts` / `epistemic_knowledge`), Venue Activity Tags, Boundary UoW Tick & Server Fog-of-War Parity. |
| **v2.13.0** | 2026-11-15 | Minor | Closed-World NPC Engine (`world_roster`), Anchor-Node Schedules, Residential Fog-of-War, 6-Tier Presence Resolver, Progressive Routine Disclosure & Contacts/Acquaintances UI. |
| **v2.12.0** | 2026-11-14 | Minor | Combat Submodule Extraction, Boss Telegraph Sanitization, Crash Replay & LLM Tapes, Shielded Rollback & Web/Bot Parity. |
| **v2.11.0** | 2026-11-13 | Minor | Modular Combat Engine Decomposition, Chapter Plan & Clue Progression, 6-Segment Threat Clock, Quest Agency Overhaul, and 5-Language Parity. |
| **v2.10.0** | 2026-11-10 | Minor | Flow-Sensitive Static Bug Gate, Deterministic Social State Snapshots, Privacy Nudge Hierarchy, Contract Indexing & Packaging Hardening. |
| **v2.9.0** | 2026-11-10 | Minor | Entity Contracts & Pacts, Realty & Property Ownership, Folklore Veil Settlements, Social Pacing Engine, and Security Layer. |
| **v2.8.0** | 2026-11-06 | Minor | Folklore Codex, World Pulse Background Simulation, Multi-Engine Quest Architecture, Forensic Dossiers, and Awakened Resonance. |
| **v2.7.0** | 2026-10-28 | Minor | Cast Contract Authority, Dynamic Scenery & Lighting, Investigatory Spatial Immunity, Romance Choice Auto-Injection, Clean Headless Pruning & Production Release. |
| **v2.6.0** | 2026-10-27 | Minor | Five Normalized World Models, Anomalous Incursions, Stealth Escalation, Town & Campus Rosters, Web Contacts & Theme Dock, Test Concurrency Hardening. |
| **v2.5.0** | 2026-10-23 | Minor | Deterministic State Engine Phases 1–5, Stealth & Infiltration Package, Tactical Action Dock & Quick Belt, Graph Pathfinding & Access Gating, CI Concurrency Hardening. |
| **v2.4.0** | 2026-10-21 | Minor | SDXL Scene Image Generation, Living Scene Stage Manager, World Schedules, Spatial Graph & Dijkstra Navigation, Commitments Engine, Intimacy Ledger & 5-Language Localization. |
| **v2.3.0** | 2026-10-13 | Minor | Multi-Language Localization, NPC Gender & Pronoun Consistency, Combat Stance & Affinity Synergy, Sub-Facility Waypoints, Web UI Internationalization. |
| **v2.2.0** | 2026-10-12 | Minor | Deterministic Affinity Engine, In-Game Smartphone Narrative Bridge, Engine Auditor, Equipment Expansion & Web UI Overhaul. |
| **v2.1.0** | 2026-10-04 | Minor | Mechanics Domain Restructuring, Unified Web Frontend Architecture, Root Declutter, and Distribution Hardening. |
| **v2.0.0** | 2026-09-30 | **MAJOR** | Modern Modular Architecture, React Web Application, Decoupled API & Services, 3-Track Intimacy Consolidation. |
| **v1.8.1** | 2026-09-16 | Patch | Narrative Style Supremacy, Dynamic Paragraph Quotas, Equipment Slot Archetype Hardening & Loadout Isolation. |
| **v1.8.0** | 2026-09-15 | Minor | Modular Items & FNV Armor DT, 5-Tier Enemy Hierarchy, SQLite WAL Backend. |
| **v1.7.0** | 2026-09-06 | Minor | Action Intents, Quest UI & Model Headroom Safeguards. |
| **v1.6.0** | 2026-09-01 | Minor | Living World, Time Engine & Intimate Overhaul. |
| **v1.5.2** | 2026-08-20 | Patch | Biome Diversity, Fail-Forward & Map Polish. |
| **v1.5.1** | 2026-08-14 | Minor | Tactical Combat, Loadouts & Factions Overhaul. |
| **v1.4.0** | 2026-08-05 | Minor | Quest Log, Bounty Board & 10-Chapter Campaign. |
| **v1.3.0** | 2026-08-03 | Minor | Dynamic NSFW Routing & Fallback Cascade. |
| **v1.2.0** | 2026-08-03 | Minor | Locations, Debug Suite & Roster Expansion. |
| **v1.1.0** | 2026-08-01 | Patch | LLM Reliability & Narrative Balancing. |
| **v1.0.0** | 2026-07-25 | **MAJOR** | Genesis Release: Core RPG Engine, Discord Bot, FastAPI Web UI & Audio Engine. |

---

## Release Details

### [v0.5.3] - 2027-01-01

See [`releases/CHANGELOG-v0.5.3.md`](CHANGELOG-v0.5.3.md) for the complete breakdown. SQLite `user_version` advances cleanly to `87` (Migration `87`: `add_phone_read_state_and_acks_v87`; zero new runtime pip or npm dependencies; strictly additive API changes).

#### Key Highlights
- **Smartphone OS Overhaul & Read-State (`v87`):** `is_read` on `phone_messages`/`phone_gossip_feed`, normalized `phone_notification_acks`, `POST /api/phone/{session_id}/notifications/ack`, `POST /api/phone/{session_id}/messages/{npc_id}/gift` courier gifting, node-level `comms_isolated`/Faraday/`combat_jam_comms` signal fidelity, synthetic read-only dispatch channels, `#VerifiedLead` Bestiary sightings, `protagonist_voice`-aligned DMs, localized `appointment_reminder_dm`, 19.5:9 Phone SPA overhaul (`Compact`/`Large` size, `25.5rem` docked rail), shared `bountyScope.js` & CourierMart quick-equip/pin.
- **Unified Settings Redesign:** Shared `SettingsPrimitives.jsx`, grouped **Experience** (*Gameplay*, *Narration*, *Appearance*, *Audio*, *Shortcuts*) and **System** (*Data & Alerts*, *Account*, *Developer*) navigation with legacy tab aliases and streamlined tab layouts.
- **Combat Sim Instant Controls & Sandbox Isolation:** `combat_sim_spawn_*`, `combat_sim_clear_bout`, Enemy Info Reveal toggle, `is_combat_sim` bridge guards skipping Living World side effects, `origin_choices`/state snapshot restoration across both Combat Sim and Room of Desires, and exit scrubbing of sandbox entities/updates.
- **Atlas Waypoint Seeding Hardening:** Extracted `_seed_missing_locations_and_waypoints()` and skipped academic main quests and quests without incomplete sub-objectives or compiled dossiers.
- **Localization:** **`4,961`** synchronized UI JSON keys (`+166` over `v0.5.2`) plus 4 new Python strings across `en`, `pl`, `ms`, `de`, and `zh`.

---

### [v0.5.2] - 2027-01-01

See [`releases/CHANGELOG-v0.5.2.md`](CHANGELOG-v0.5.2.md) for the complete breakdown. SQLite `user_version` advances cleanly to `86` (Migration `86`: `add_protagonist_voice_v86`; zero new runtime pip or npm dependencies).

#### Breaking Changes
- **Direct Contract Mutation Endpoint (`api/routes/contracts.py`):** Returns `HTTP 410 Gone`; forging, haggling, deepening, and severing Entity Pacts now run deterministically through in-world Patron dialogue turns inside `TurnService`'s atomic `UnitOfWork`.

#### Key Highlights
- **Entity Pacts & Patron Dwellings:** Isolated Patron dwellings/chambers, unique `patron` Atlas icon, non-contact `anomaly_entity` actors, 2-stage taboo enforcement, tithe venue gating, contextual in-scene tithe choices, and streamlined 2-tab `Active`/`Archive` Contracts UI.
- **Unified Intimate Preferences:** Consolidated ID-first catalog & salted deterministic rolling (`mechanics/intimacy/preferences/`), structured matching, arousal/choreography helpers (`intimate_excitement/{aroused,choreography}.py`), and unified frosted-glass display.
- **Protagonist Voice (`v86`), Model Readiness & Hardening:** `protagonist_voice` (`silent`/`balanced`/`voiced`), `POST /api/settings/debug/probe-models` (`llm_client/readiness_probe.py`), `p50/p90/p95` latency/TTFT telemetry, `overhear.py` ambient banter, `prompt_token_budget.py`, `path_security.py` CWE-22 containment, and notice-board/Smartphone bounty access gating.
- **Frosted-Glass UI & Contextual Sandbox Dock:** `Reduced Effects` toggle, decomposed Hero/Codex/Bounty/Outcome views, restored **Settings → Telemetry & Sandbox** (with Calendar & Weather Sandbox), and restricted live `DebugSandboxPanel` strictly to active **Combat Simulator** / **Room of Desires** sessions with room-relevant controls only.
- **Localization:** **`4,795`** synchronized UI keys (`+378` over `v0.5.1`) across `en`, `pl`, `ms`, `de`, and `zh`.

---

### [v0.5.1] - 2026-12-30

See [`releases/CHANGELOG-v0.5.1.md`](CHANGELOG-v0.5.1.md) for the complete breakdown. Transitions Hikayat to **pre-1.0 versioning (`0.Y.Z`)** (treating `v5.0.0` as the `0.5.0` baseline; `v1.0.0` reserved for feature-complete). SQLite `user_version` advances cleanly to `85` (Migrations `82`–`85`; zero new runtime pip or npm dependencies).

#### Breaking Changes
- **Solo-First Cutover (Migration `v85`):** Retired multiplayer co-op lobby/join/kick/leave flows and removed 5 REST routes (`GET /api/adventure/lobbies`, `POST /api/adventure/join`, `POST /api/adventure/{session_id}/invite/regenerate`, `POST /api/adventure/{session_id}/kick`, `POST /api/adventure/{session_id}/leave`). Legacy rumor merchant endpoint deprecated (`HTTP 410`).

#### Added & Improved
- **Enemy & Dual-Layer Bestiary Overhaul (Migration `v82`):** `117` species across `10` genre families, `14` lineages, `10` roles, `24` affixes, `28` coordinated packs, `4` procedural name grammars, unified stats/tactical AI/Phase-2 shifts, WYSIWYG loot, `npc_capable` roster promotion, `session_bestiary_records`/`user_bestiary_codex` Fog-of-War discovery, `EnemyTacticalCard`, and `BestiarySubTab`.
- **Narration System Overhaul Phase 1 (Migration `v83`):** Layer-2 `TurnBeatProfile` director, unified narration contract SSOT, overlap/off-quote guards, dual-field history digests, 5-language voices, and `normal`/`adaptive`/`natural` prose defaults.
- **Fail-Forward Outcomes & Scene Friction Phase 2:** Pure Layer-2 `outcome_resolver`, opt-in amber **Pyrrhic Success**, creativity-aware custom classifier, unified hazard math, Scene Friction rollback, Threat Clock ticks, and 5-segment probability breakdown strip.
- **Smart Reactive Action Choices Phase 3:** Pure Layer-2 `choice_director`, story-first ordering, hybrid anti-repeat, post-exit suppression, dialogue Band 2/3 trimming, `Z3 CHOICE FOCUS` cues with retry parity, and 5-locale bystander labels.
- **Merchant System Overhaul v2 (Migration `v84`):** Normalized `session_shops` storefronts & turn snapshots, node-level spatial authority, patronage tiers, Pyrrhic haggling, cursed-relic gating, bulk trade (50-item cap), buyback, closed-shop peek, Fog-of-War hints, full-catalog online store, and decomposed `MerchantModal` v2 / `PhoneShopApp` v2.
- **GitHub Showcase Overhaul (`README.md`, `docs/images/`):** Contrast-first `README.md` with Mermaid turn pipeline diagram, annotated Pyrrhic Success walkthrough, updated 8-row comparison table, 5 RPG pillars, collapsible deep-dive drawers, 60-second Quickstart, and 4 optimized WebP screenshots; rebuilt `web/dist/` and **`4,417` synced 5-locale keys** (`+176`).

### [v5.0.0] - 2026-12-29

See [`releases/CHANGELOG-v5.0.0.md`](CHANGELOG-v5.0.0.md) for the complete breakdown. SQLite `user_version` advances cleanly to `81` (Migrations `80` & `81`; zero new runtime pip or npm dependencies).

#### Added & Improved
- **Core Attributes Overhaul, Breakpoints, Apex Capstones, NPC Fog-of-War Dossiers & Holistic Integration (Migration `v81`):** Pure Layer-2 `Body`/`Mind`/`Fate` attributes, difference-curve checks, 21 breakpoints, 7 player-only Tier-11 Apex capstones, `migrate_unified_vitals_and_xp_v81`, atomic safe-hub respec (`POST /api/character/respec`), milestone XP, intrinsic NPC profiles, 3-stage Fog-of-War dossiers (`PER 11` `hidden_stature_sensed`), asymmetric opposed conversations, qualitative Zone-3 cues, and holistic integration across `finesse_1h`, base+gear `STR` carry capacity, in-person/`SchoolMart` `CHA` discounts, `Archmind INT 11` `magic_dr_bonus`, stealth, academics, phone, examine, and social pacing.
- **Consumables Schema v2 (`mechanics/items/consumables/`, `api/routes/inventory_merchant.py`, `web/src/`):** Canonical archetype registry, 7-genre skins, role-aware restore/stacking, 27 starters, OOC slotted buffs, 2-stage alcohol, share/gift flows, throwable DT/Break & off-hand coatings, Quick-Belt pinning (`POST /api/inventory/quick-belt/pin`), Option 1 combat filtering, Backpack sub-filters, active buff pills, and non-combat shop badges.
- **Magic Overhaul, Workshop Spellcraft & Anomalous Medium Loops (`mechanics/magic/`, `api/routes/`, `web/src/`):** 6 Arcane Arts, 12-element alignment, streamlined 71+13 spells (36 aliases) with Cast Modes and `1/1/2` role runes, Anomalous Resonant Convergence / 20 keystones / 12 Break payoffs / Medium loops, Workshop Spellcraft, Grimoire pinning, Awakening re-attune, OOC casting, Resonance Scan, ward persistence, and tactical AI Cast Modes.
- **Equipment Trait Synthesis, Affixes, Workshop Mods & Buildcraft (`mechanics/items/`, `mechanics/economy/`, `web/src/`):** 4x4 tier tables, historical weapon taxonomy, unified synthesizer, compositional naming, `E0`–`E3` resonance, 57 curated affixes & branching `E3` passives (retiring `RANDOM_AFFIX_POOL`), universal elemental reactions, reversible 1–3 slot workshop mods, physical/magical workshops (`pick-1-of-3`, `reforge_affix`, `switch_passive`, additive enchanting), `buildcraft_hooks`, and `CharacterSheet` wards/passives panels.
- **Truth Graph Quest Engine v2, Venue-Slot Population, Dynamic Prologue & Living Starting Hooks (`mechanics/narrative/`, `mechanics/world/venues/`, `content/`, `web/src/`):** Venue-Slot Situation Compiler & Unified Heat (`0/6`) with decluttered Bounties/Caseboard/Archive UI; all-scenario venue slots & zone citizen pools (Migration `v80`, `world_roster`-bound faculty & faction leadership); GM Story Director, inter-chapter bridge, walk-back-free debriefs & dynamic prologue with skip toggle; Living Starting Hooks Composer with modernized catalogs, canon cast binding & child gating; plus `protective_facewear_matcher`, `"Hidden in Shadows"` sync, and `ReadUnitOfWork` write-guard fixes, rebuilt `web/dist/`, and **`4,241` synced 5-locale keys** (`+884`).

### [v4.8.2] - 2026-12-25

See [`releases/CHANGELOG-v4.8.2.md`](CHANGELOG-v4.8.2.md) for the complete breakdown. SQLite `user_version` advances cleanly to `79` (zero-DDL Migration 79; zero new runtime pip or npm dependencies).

#### Fixed & Improved
- **Core Combat Engine, `VitalsLedger`, Dynamic Initiative & Pre-LLM Terminal Resolution (`mechanics/combat/`, `services/turn/resolve.py`, `game_engine/turn/`, `api/routes/auth_characters.py`):** Replaced in-place HP mutations with single-commit `VitalsLedger` snapshots and session-scoped `GET /api/character/{user_id}?session_id=`; unified hit/crit/symmetric damage math, canonical `STATUS_REGISTRY`, and hybrid DoTs (`8%` boss cap); introduced the 3-hook `CombatBridge`, `EventBus` combat events, and `AnomalousCombatAdapter`; shipped interleaved dynamic-initiative `round_engine.py`, 5-locale `custom_classifier.py`, boss telegraphs, and Flee; resolved terminal extraction/parley outcomes pre-LLM (zero permadeath, non-lethal KO/surrender, `combat_report`, zero-stat Zone-3 directives); moved Awakened `0 MP` basic to `magic[0]`, made `DEFENSIVE_GUARD` guaranteed `AUTO`/`100`/`+80`, and hardened `parley_resolved` gold/salvage, duplicate-name lethal filtering, evidence display locations, and Volatile burst logging.
- **`INT`-Weighted MP (Migration `v79`), Gear Profiles, Mid-Combat Equip Lock & Quick-Belt Economy Sync (`content/character_data.py`, `db/`, `mechanics/items/`, `mechanics/economy/`, `api/routes/inventory_merchant.py`):** Switched `derive_mp`/`mp_regen` to `50 + INT*20 + END*5` with idempotent zero-DDL `migrate_int_weighted_mp_v79`; split Melee/Ranged weapon profiles, added armor weight INIT/EVA/stagger/regen & `40%` shield block, locked Armor/Clothing/Accessory swaps mid-combat (`HTTP 400 "Cannot change armor mid-fight"`) while keeping Weapon/Shield/`swap_weapon_hands` free, added hybrid spell heals and hybrid Quick-Belt `+100 INIT` consumables (persisted weapon coatings & `cure_status`), and forwarded `equipment=`/`char=` in post-haggle and post-buy merchant annotations to preserve `vs_equipped` deltas.
- **Combat UI/UX Overhaul, Unified Tactical Card Deck & 5-Language Parity (`web/src/`, `localization/`, `web/src/locales/`):** Added `CombatInitiativeRail`, `CombatModifiersStrip` (`py-0.5`), 6-variant `CombatReportCard`, `LatestOutcomeCard` banner, `CharacterSheet` & `CharacterCreatorModal` stat fixes, shared `ActionChoiceCard` (`AUTO` + MP badges), and 5-tab `CombatDeckGrid` (multi-enemy strip, fog-of-war zero-spoiler matchup pills, Lethal/Non-Lethal toggle, lockdown Flee gate, inline Quick-Belt `Items`, `Scene` tab, zero `overflow-x-auto`/`truncate`), synced across **`3,357` JSON keys** (`+148`) and 41 Python bridge labels in `en`, `pl`, `ms`, `de`, and `zh`.
- **Three Living World Combat Bridge Packs (`mechanics/combat/bridges/`):** Added Pack A (`social_bridge.py`: Trusted Synergy, Devoted Guardian Intercept incl. DoTs & Volatile, trait AI, Camaraderie canon contact matching, phone-gated Hospital Check-In DM), Pack B (`spatial_bridge.py`: Light/Heavy cover & melee bypass, dynamic prop cover brace, `Prone`/`Restrained`/Break Free, acoustic propagation, materialized `clothing` wear & pre-snapshot rollback parity, server-side `lockdown_until_cleared` flee blocking), and Pack C (`world_bridge.py`: Round-1 Tactical Intel & phrase clue matching, word-boundary monster-first epistemic facts, zero-crime/zero-gold `parley_resolved`, throttled phone-gated PeerPulse, Threat Clock `+1/-1`, pass-exempt school-hours `medical_excuse`).
- **Physical Continuity Lexicon, Portable-Prop Preservation, SDXL Grounding & Sakura Backdrops (`content/json/characters/physical_continuity_lexicon.json`, `db/characters/inventory.py`, `media/`, `web/public/backgrounds/sakura_*.webp`, `BackdropSwitcher.jsx`):** Externalized multilingual physical continuity tokens, added `reconcile_actor_conditions()` and tightened `physical_guard.py`, preserved portable props during 1H equips, grounded SDXL wardrobe/intimate prompts, added NPC `physical_conditions` chips in `PresentNpcsCard.jsx`, and shipped 4 Sakura backdrops with `BackdropSwitcher`, tone/pattern-only modes, and light-theme palette polish.

### [v4.8.1] - 2026-12-24

See [`releases/CHANGELOG-v4.8.1.md`](CHANGELOG-v4.8.1.md) for the complete breakdown. SQLite `user_version` advances cleanly to `78` (zero-DDL Migration 78; zero new runtime pip or npm dependencies).

#### Fixed & Improved
- **Layered Seed Composition & Three-Scenario Location Overhaul (`content/data_paths.py`, `content/json/locations/seeds/`, `seeds.py`, `realty_catalog.py`, `folklore_spirit_courts.py`, `folklore_ghoul.py`):** Added `extends`, `zone_patches` (with `override_fields`), and 7-step `facility_ref` composition; extracted all 8 shared High School buildings into `_fragments/campus_facilities.json` with `wing`/`room`/`alcove` trees; collapsed `anomalous_high_school.json` to a 40-line manifest (net `-8,563` lines, `0` dropped `node_id`s); retired all 6 legacy `parent_sub_id` entries; fixed `high_school_drama`'s duplicate willow bench and `loc_seaside_cafe` parity; expanded `loc_player_house`, 6 Tier 2–3 estates, and 3 Spirit Court Guest Villas; preserved nested club topology recursively; aligned starting hook wing paths & `world_schedule.py` markers; and gated the 3 new Ghoul guest-suite rooms behind Neutral (`0+`) standing.
- **New Unit Templates, Role-Aware NPC Homes, Unified Home UX & Love Hotel Checkout Grace (`unit_templates.py`, `residence_fog.py`, `venues_barriers.py`, `access_gate.py`, `room_tree.py`, `relocation.py`, `pathfinding.py`, `pre_turn.py`, `anchor_schedule.py`, `world_repo.py`, `venue_seeder.py`):** Added `attach_under_slug` + raw-connection support and 4 unit templates (`family_home_unit`, `love_hotel_mirrored_suite`, `love_hotel_jacuzzi_suite`, `mountain_cabin_unit`); upgraded `residence_fog.py` NPC homes eagerly with `created_turn=t_num`, fixed `"Quarters"` privacy coercion, and pruned empty dynamic `FACILITY` rows on rollback; unified Love Hotel owning-unit `suite_fee`, `SpatialGraphView.refresh_from_db()`, `same_suite_hop`, and `< 12:00 PM` next-morning checkout grace; unified static-home/unit Sleep auto-walk, companion Living Room parking, expanded shower refresh, meal-hour Kitchen/Living/Bedroom staging, FACILITY-scoped recursive `resolve_node_id_from_location()`, and club/shop alcove exemption.
- **Zero-DDL Migration `v78` & Save-Load Reconciliation (`db/core/`, `db/sessions/saves.py`, `lifecycle.py`):** Added idempotent `reconcile_three_scenario_room_trees_v78(conn)` strictly after `v77`/`v57`/`v60`/`v65`, patched `v57` (`loc_backstage_loft` & `soundproof` edge preservation), pruned stale foyer-to-loft shortcut edges & skipped depth-blocked parent edges, revealed new child rooms on already-granted Spirit Court Villas, synced `privacy_level`/`access_tier`, decoded `contacts.relations_json`, upgraded unlocked NPC homes (`created_turn=0`), and healed `sessions.current_node_id`/`current_location`.
- **Cross-Mode Physical Continuity, Intimate Excitement, Quest Agency & HUD Polish (`continuity.py`, `physical_guard.py`, `pre_turn.py`, `intimate_excitement/`, `desire_room/`, `quest_agency.py`, `enrichment.py`, `PlayerExcitementCard.jsx`, `PresentNpcsCard.jsx`):** Added deterministic posture/gear/garment action parsing, choice deduplication, stale modifier sanitization, pre-turn posture/gear preview, partner `excitement_climaxes_count`/`excitement_satisfaction` payloads, compact physical-state/removed-garment HUD chips, rebuilt `web/dist/`, and `+12` synced 5-locale keys (`3,209` total across `en`, `pl`, `ms`, `de`, and `zh`).

### [v4.8.0] - 2026-12-23

See [`releases/CHANGELOG-v4.8.0.md`](CHANGELOG-v4.8.0.md) for the complete breakdown. SQLite `user_version` advances cleanly to `77` (Migrations 76 & 77; adds `httpx>=0.27.0` runtime pip dependency; zero new npm dependencies).

#### Added & Improved
- **Migrations `v76` & `v77`, Recursive Room Trees & Full `parent_sub_id` Retirement (`db/`, `mechanics/world/locations/`):** Added persistent `sessions.world_seed` (`v76`) and `world_nodes.space_role`/`created_turn` + `idx_world_nodes_parent_role` (`v77`, zero new tables), idempotent `migrate_recursive_room_trees_v77()` (run before patched `v57` backfill on save load), `rollback_dynamic_room_nodes_after_turn()` cursor healing, top-down `resolve_node_id_from_location()` disambiguation, and independent 3-way unit-fog filtering. Retired all remaining runtime `parent_sub_id` readers.
- **Room-Tree Engine, Unit Templates, Wave-1 Alcoves & Formatting (`room_tree.py`, `unit_templates.py`, `graph_seeder.py`, `hierarchy.py`, `locationFormat.js`):** Enforced `MAX_ROOM_TREE_DEPTH = 3`, `MAX_DYNAMIC_ALCOVES_PER_ROOM = 2`, venue denylist, and furniture-noun rejection; added 5 residential unit templates (eager player/Tier-1 purchase vs lazy fogged NPC units, excluding standalone multi-room estates); seeded Wave-1 alcoves across HQ/cafés/libraries/parks/hospital (converting `sub_hq_canteen_booths` & `sub_hosp_rooftop_solarium` in-place); added `parse_location_chain()`, realm-aware `Leaf · ImmediateParent` compact badges, and 2–5 segment prose arrow sanitizers.
- **Pathfinding, Shared-Hall Isolation, Services, Presence & Strict Alcove Trust Boundary:** Added depth-1 implicit adjacency, zero-write preview (`persist_db=False`), `SpatialGraphView.refresh_from_db()` + `graph_dirty`, entrance auto-landing, companion Living Room parking, `can_sleep`-gated Bedroom sleep auto-walk, role-aware outward eviction, shared-hall (`fac_agency_residence`/`fac_temple_residence`) ownership/unlock isolation (`residences.py`, `db/world/properties.py`, `access_gate.py`, `pre_turn.py`), symmetric independent `privacy_level` unlock inheritance, legacy single-underscore discreet sibling priority (`relocation.py`), event-safe non-service alcove shop/notice-board guards, awake `night`-block NPC unit staging, doorbell `invite_node_id`, bounty/incursion exclusions, and server-stamped `create_alcove_spec` trust gating.
- **Read-Only World Atlas API, Approach A Drill-Down UI, Quest Agency & 5-Language Parity (`3,197` Synced Keys):** Exposed `room_tree`, `current_drill_path`, `total_room_count`, `feature_icons`, `known_npcs_by_room`, strict unit-fog/occupancy masking, and scoped locked-unit quest roll-up on read-only `GET /api/locations/{session_id}` (plus `quests.py` and `realty.py` API parity); replaced `WorldMapNodeCard.jsx` with breadcrumb drill-down components (`WorldMapIconTooltip`, `WorldMapLegendBar`, `WorldMapBreadcrumbs`, `WorldMapFacilityRow`, `WorldMapRoomTree`, icon-only `?`, viewport-clamped popovers, LIFO `Escape`, icon-only `Private`/`Restricted` chips including drilled header, localized chevron labels, 0-room empty state, direct quest drawer); added in-world quest agency choices, Action Panel stat/odds capsule polish, expanded `namegen_data.json`, rebuilt `web/dist/`, and synced `+48` keys across `en`, `pl`, `ms`, `de`, and `zh`.

### [v4.7.0] - 2026-12-22

See [`releases/CHANGELOG-v4.7.0.md`](CHANGELOG-v4.7.0.md) for the complete breakdown. SQLite `user_version` advances cleanly to `75` (Migration 75; zero new runtime pip or npm dependencies).

#### Added & Improved
- **Migration `v75`, 33-Trait Roster, Hobbies, Topics & Seasonal Tastes (`db/`, `traits/`, `hobbies_topics.py`, `social_profile.py`):** Added `7` normalized columns on `npc_social_composure`, opt-in `user_settings.show_social_meter` (default `0`), `33` traits with symmetric incompatibilities and domain-salted `axis` hashes, `14` hobbies, `12+3` Veil-aware topics (`arcane_creatures` Fantasy alias), `5` weather groups, seasonal/festival tastes, `9` `SOCIAL_CATEGORIES`, `LEWD_EXPLICIT_KEYWORDS` export, and 3-tier dialogue privacy.
- **Social Energy, Vibe Engine, Context Deck, Topic Steering & Unified Phone DM Energy (`mechanics/social/`, `mechanics/phone/`, `game_engine/`, `services/turn/`):** Replaced hard success cooldowns with Social Energy, Vibe, staleness, soft daily taper + `150`/`200` milestone gates, `3–5` turn borrowed-time departures, `35/25/20/20` context deck (preserving lone `flirt_chemistry` seeds and suppressing stale bids on hostile `<= -51` wrap-up), `S0` topic steering, Zone-3 Provocative Voice, and unified Phone DM energy (`0.60× * dm_drain_mult`).
- **3-Tier Venue Privacy, Relocation & Discovery Fixes (`relocation.py`, `consequences.py`, `relationships_engine.py`, `locales.py`):** Integrated venue privacy tiers and relocation flows, festival/weather prefix discovery matching with `map_weather_to_group()`, nested `active.archetype` weather resolution, 5-language `SEASON_LABELS` / `get_season_label()` discovery pills, atomic `record_npc_social_milestone`, and JSON-string `basic_info["hobbies"]` Fog-of-War stripping.
- **Color-Coded Action Panel, Codex & 5-Language Parity (`3,149` Synced Keys):** Enriched `active_dialogue_social` and masked `seasonal_tastes`, shipped color-coded `ChoiceList.jsx`, dialogue category filter chips, default-hidden social meter toggle, Fantasy Codex contextualized topic deduplication, `ms`/`de` typo fixes, `+75` synced 5-locale keys (`en`, `pl`, `ms`, `de`, `zh`), and rebuilt `web/dist/`.

### [v4.6.1] - 2026-12-21

See [`releases/CHANGELOG-v4.6.1.md`](CHANGELOG-v4.6.1.md) for the complete breakdown. SQLite `user_version` advances cleanly to `74` (Migration 74; zero new runtime pip or npm dependencies).

#### Fixed & Improved
- **Micro-Spatial & Layered Clothing Continuity (`mechanics/intimacy/intimate_excitement/`, `mechanics/characters/physical_state/`, `game_engine/`, `llm_client/parsing.py`):** Fixed giving/receiving spatial teleportation, added `[CLOTHING BARRIER & UNDRESSING DIRECTIVE]` and `[MICRO-SPATIAL & POSTURE TRANSITION DIRECTIVE]`, first-class tactile layer-by-layer undressing (`undress_partner`/`undress_self`), canonical `scene_position`/`contact_surface` materialization & reset, guarded `@@META cloth:` sync (preserving Commando/Bra-less & child-safety bounds), and bare state-token filtering (`disheveled`, `rumpled`, `messy`, `loosened`).
- **Dynamic-First Intimate Choice Options & Arousal-Aware NPC Momentum (`blueprints.py`, `prompt_builder.py`, `dialogue_stage.py`, `wants.py`, `initiative.py`):** Replaced verbatim boilerplate in Zone-3 `guide_lines` with Slot 1–5 Intent Contracts (keeping 3–4 fresh LLM choices plus `round_two`/`ask_partner_desire` tail anchors when budget allows), threaded `demeanor`/`dynamic`/`openness` soft DC alignment, locked finishing momentum at `partner_meter >= 75%`, and phrased `giving_oral` bids around pulling down worn bottoms.
- **SDXL / Illustrious Intimate Prompting Overhaul (Migration 74):** Added `sdxl_intimate_explicitness` (`explicit` | `suggestive`) and `sdxl_intimate_framing` (`pov` | `duo`) user settings, new `media/intimate_sdxl.py` helper (6-slot garment-to-Danbooru tags with zero `"displaced"` leak, tiered expressions, Desire Room 5-theme + alcove & surface scenery, Explicit vs Suggestive & POV vs Duo framing, active multi-partner group intimacy), non-intimate NSFW-scenario SFW negative contrast, and absolute child-NPC/child-PC stripping.
- **Player Excitement HUD, Intimate Micro-State Strip & 5-Language Parity (`3,074` Synced Keys):** Enriched `player_excitement` & `intimate_micro_state` payloads (child-safe & combat-gated), added `PlayerExcitementCard.jsx` above `PresentNpcsCard` on desktop rail/mobile sheet/sidebar, collapsible `IntimateMicroStateStrip.jsx` above `ChoiceList`, SDXL intimate toggles in `SettingsPreferencesTab.jsx`, synced `+38` 5-locale keys (`en`, `pl`, `ms`, `de`, `zh`), rebuilt `web/dist/`, and packaged `releases/hikayat-v4.6.1-clean.zip`.

### [v4.6.0] - 2026-12-20

See [`releases/CHANGELOG-v4.6.0.md`](CHANGELOG-v4.6.0.md) for the complete breakdown. SQLite `user_version` advances cleanly to `73` (Migrations 72 & 73; zero new runtime pip or npm dependencies).

#### Added & Improved
- **High School Academics & 8-Plot Semester Arcs (Migration 73):** 4 normalized academic tables with registry, save/load nested snapshot & co-op remapping, and event-ledger rollback replay; `mechanics/academics/` package; Autumn Y1 D1 calendar anchor, rebalanced 14/21/28d school festivals & Winter snow closure weather override; actor-scoped campus gate rules & all 8 Semester Arc `WorldScar` mechanical overrides; classroom effort statuses (`Study Fatigue`, `Mental Burnout`, `Refreshed Mind`) with live expiration and sleep/nap/food recovery; 1-turn class attendance, 17-student `S/A/B/C/D/F` leaderboard, Top-3 `+10G/day` honor stipend, 1/day `INT` study, 2-paper skippable Term Exams + fast-forward + co-op Term 4 gating, live Term 4 Direct Epilogue + AHS Case A/B sync + NG+ Year 2+ rollover; 8-plot semester arcs catalog (`high_school_semester_arcs.json`) + Plot #7 protection, seasonal 12-chapter `CampaignSpine` & `dossier_compiler.py` seasonal peaks, `Academic Main Quest` (`is_story_quest = 0`), `GET/POST /api/adventure/academics/*`, 5-locale PeerPulse buzz, `SchoolClassBanner.jsx`, `AcademicsTab.jsx`, and `TimeSkipModal.jsx`.
- **NPC In-Scene Drives & Staged S0–S6 Intimacy Progression (Migration 72):** `npc_social_composure.drive_state_json`, `mechanics/social/drives/`, sharpened 4/7/7 axes, S0–S6 stage machine (`bar_visible`/`active` split, warmup soft caps, S0–S2 romantic ladder, S3–S6 adaptive intimate slots, accepted bid D6 promotion), anti-spoofing hardening, and Option A drive pills + S1–S6 excitement bar UI.
- **Interactive Room of Desires Sandbox & 5-Language Parity (`3,036` Synced Keys):** 6 sandbox endpoints (`api/routes/adventure/desire_room.py`), expanded `mechanics/intimacy/desire_room/{sandbox,venues,lifecycle,partners,constants}.py`, `DesireRoomControlBar.jsx` & `DesireRoomTunePopover.jsx`, `3,036` synced 5-locale keys (`+173`), refreshed `README.md`/`DIRECTORY_MAP.md`, and clean archive `releases/hikayat-v4.6.0-clean.zip`.

### [v4.5.1] - 2026-12-16

See [`releases/CHANGELOG-v4.5.1.md`](CHANGELOG-v4.5.1.md) for the complete breakdown. SQLite `user_version` remains `71` (zero migrations; zero new runtime pip or npm dependencies).

#### Fixed & Improved
- **Theme Pattern Deduplication & 1.5× HiDPI WebP Optimization (`server.py`, `web/vite.config.js`, `web/src/index.css`, `web/public/patterns/*.webp`)**:
  - Moved all 28 pattern WebPs from `web/src/assets/patterns/` to `web/public/patterns/`, mounted `/patterns` directly via `SafeStaticFiles` (`public, max-age=86400`) and Vite `preview.proxy` to eliminate `web/dist/assets/*.webp` duplication (`-3.42 MB`), and re-encoded at 1.5× HiDPI (`1440×504` / `672×672`, `q=78`, step-2 alpha quantization). Clean release zip shrank from **17.26 MB → 11.90 MB** (`895 → 867` clean files; `1,510.1 KB` compressed patterns).
- **Combat Hit-Chance Odds, Sentinel Parsing & Choice-Cleaner Hardening (`api/deps.py`, `llm_client/`, `game_engine/choices_cleaner/`, `game_engine/prompts/`, `mechanics/system/memory/budget.py`, `web/src/`)**:
  - Added `hit_chance` / `is_hit_chance` odds display (`OddsBreakdownBadge.jsx`, `odds.stat_hit_chance` bringing 5-locale UI parity to **`2,863`** keys), removed redundant spell hit-% prefixes, stripped `<STAT>` / `<DC>` brackets & trailing `]` in sentinel choices, tightened `_is_sentinel_complete()`, bumped non-reasoning JSON max-token floor (`3500 → 4096`) and stream auto-continuations (`<= 2`), added `<ref>`-safe CJK-aware truncation checks and late-session `DynamicTokenBudget` caps, filtered inactive Combat Sim / Desire Room choices, and refreshed choices on sandbox room exit.
- **Eyewitness Memories, Activity Tags, Beastfolk Anatomy & Social/Wardrobe Fixes (`game_engine/`, `mechanics/`, `services/turn/resolve.py`, `db/social/contacts_enrichment.py`, `content/json/`, `web/src/`)**:
  - Retired the legacy Epistemic Watch HUD (`EpistemicWatchStrip`, `epistemic_hud`) and stripped `epistemic_tag`/`spotted_fact_key` in favor of `db.add_npc_memory()` eyewitness records; added `detect_scene_crisis_flags` and post-turn `sync_scene_npc_activities`; expanded beastfolk species (`avian/bird`, `lagomorph`, `reptilian`, `dragon`) & anatomy guardrails (`format_species_anatomy_guardrail`); added Desire Room partner wardrobe dossier handling; hardened pronoun tag stripping/registry logic; and prevented quoted text or `deduce_clues` actions from triggering accidental travel.

---

### [v4.5.0] - 2026-12-16

See [`releases/CHANGELOG-v4.5.0.md`](CHANGELOG-v4.5.0.md) for the complete breakdown. Advances SQLite `user_version` to `71` (Migration 71) with zero new runtime pip or npm dependencies.

#### Added & Enhanced
- **Scenario-Aware 18-Slot Equipment Overhaul & Migration 71 (`content/character_data.py`, `mechanics/items/equipment/slots.py`, `db/`, `api/routes/inventory_merchant.py`, `web/src/components/Sidebar/character/`)**:
  - Expanded canonical equipment to 18 `EQUIPMENT_SLOTS` (`Main Weapon`, `Off-Hand Weapon`, `Shield`, `Armor`, `Head`, `Face`, `Outer Top`, `Inner Top`, `Bottom`, `Gloves`, `Shoes`, `Bra`, `Underwear`, `Accessory 1`–`5`) governed by Layer-2 `slots.py` (dynamic mutual-exclusion locks, accessory uniqueness, 3-layer gating), added `facewear.py` & `undergarments.py`, split `CLOTHING_INNER_TOPS`/`CLOTHING_OUTER_TOPS`, updated all `10` genre class JSON catalogs (`88` classes) and starter paths, added weapon-aware dual-wield & top-layer SPECIAL caps, shipped SQLite Migration 71 (`migrate_equipment_slots_18_v71`, partial unique index `idx_inventory_char_equipped_slot`) + atomic `swap_weapon_hands` + `POST /api/inventory/swap-hands`, synced `OPTIONAL_ACCESSORY_GARMENT_SLOTS` & exposed-only undergarment continuity, and built the decomposed click-driven `EquipmentTab.jsx` & `EquipmentExpandedModal.jsx`.
- **Starting Hooks Catalog & 3-Step Embarkation Wizard (`content/json/campaigns/starting_hooks/*.json`, `web/src/components/Modals/embarkation/`, `mechanics/items/weapons.py`, `services/turn/embark.py`)**:
  - Added 12 split scenario Starting Hooks catalogs (`92` hooks), redesigned Embarkation into `ScenarioStep`, `StartingGearStep`, and `ToneAndRulesStep` with `StartingHookPicker.jsx`, and added custom weapon classification and archetype overrides.
- **Calendar UX Pass C, Personal Calendar Pins & O(1) Schedule Redirects (`mechanics/world/calendar/`, `mechanics/world/presence/`, `api/routes/adventure/`, `web/src/`)**:
  - Updated `DEFAULT_SEASON_LENGTH` to `21` days, added Personal Calendar Pins (`pins.py`, `POST`/`PUT`/`DELETE /api/adventure/{session_id}/calendar/pins`), festival memories & operational flags (`memories.py`, `operational_flags.py`), refreshed Calendar/TimeSkip/Weather modals, and added `CalendarScheduleContext` + O(1) festival, winter, eve, morning-after, and storm schedule redirects (`calendar_redirects.py`).
- **Valentine Events & Isolated Debug Sandboxes (`mechanics/intimacy/valentine_events.py`, `mechanics/combat/simulation_room.py`, `mechanics/intimacy/desire_room/`)**:
  - Added deterministic high-school Valentine's Day chocolate approach encounters (`VALENTINE_EVENT_ID`, `1.85×` affinity multiplier), isolated Debug Combat Simulation Room (`simulation_room.py`) with snapshot/restore rollback and level-scaled spawns, and isolated Debug Room of Desires (`desire_room/`) with clean exit partner purge.
- **Dynamic Prompt Budgeting, `.webp` Patterns & 5-Language Parity (`mechanics/system/memory/budget.py`, `game_engine/prompts/`, `llm_client/`, `web/src/`)**:
  - Added `DynamicTokenBudget` prompt allocation, `.webp` subtle/vivid theme pattern textures (`web/src/assets/patterns/`), consolidated Settings tabs (retiring `SettingsLanguageTab.jsx`), `docs/` packager exclusion, updated `README.md` & `DIRECTORY_MAP.md`, and `2,862` synchronized 5-locale UI keys (`+196`).

---

### [v4.4.0] - 2026-12-11

See [`releases/CHANGELOG-v4.4.0.md`](CHANGELOG-v4.4.0.md) for the complete breakdown. Advances SQLite `user_version` to `70` (Migration 70) with zero new runtime pip or npm dependencies.

#### Added & Enhanced
- **Persistent Turn Outcome History, Phone Rollback Parity & SQLite Migration 70 (`db/core/`, `db/sessions/memory.py`, `api/routes/adventure/routes_session.py`, `TurnHistoryModal.jsx`, `LatestOutcomeCard.jsx`)**:
  - Added `session_turn_outcomes` table via Migration 70 (`add_session_turn_outcomes_and_upgrade_arrival_v70`) with full save/load remapping, `delete_gt_turn` rollback, purge parity, and `GET /api/adventure/{session_id}/outcomes`.
  - Added **Outcome Logs** and **Narration** tabs, combat filtering, and `Prev` / `Next` turn stepping in Turn History & Latest Outcome, wired `phone_messages`/`phone_daily_interactions`/`phone_gossip_feed` to turn rollback handlers, and upgraded legacy arrival waypoint triggers (`_migrate_upgrade_legacy_arrival_triggers_v70`, `normalize_waypoint_trigger`).
- **Unified Contacts, Natural Conversational Dossier Disclosure & Contact Exchange (`web/src/components/Sidebar/contacts/`, `api/routes/codex_phone/`, `mechanics/social/relationships/`, `mechanics/phone/branding.py`, `models/trackers.py`)**:
  - Retired `AcquaintancesView.jsx` in favor of unified Contacts & Codex views with closed-world roster overlays and partner context tags, added natural conversational disclosure (`disclosed_likes`/`dislikes`/`intimate_facts` in `RelationshipUpdate`, `extract_natural_dialogue_discoveries`, `extract_discovered_body_prefs`) replacing affinity-tier gates, and added scenario-aware Contact Exchange templates (`phone`, `correspondence`, `spirit_relay`).
- **Seasonal Item Badges, Source-Attributed SPECIAL Modifiers & Live Comfort Sync (`mechanics/items/seasonal_badges.py`, `mechanics/items/envelope.py`, `mechanics/combat/attributes.py`, `mechanics/world/calendar/comfort_engine.py`, `api/routes/inventory_merchant.py`, `web/src/`)**:
  - Added Layer-2 `seasonal_badges.py` and envelope normalization driving consistent seasonal/festival badges in Inventory, Merchant, and Phone Shop; added source-attributed `compute_effective_special_modifiers` breakdowns (`Equipment`, `Status Effects`, `Weather & Comfort`, `Festival Attire`, `Spirit Court`, `Domain`) in `CharacterSheet.jsx`; added `_resolve_live_comfort_patch` on gear/consumable actions, thermal layering helpers, and `_evict_oldest_status_if_full`.
- **Companion Choice Sync, Combatant Retirement & Cast/Safety Hardening (`api/routes/codex_phone/party.py`, `game_engine/`, `services/turn/`, `mechanics/`, `db/social/contacts_repo.py`)**:
  - Added localized `"Speak with companion: {name}"` sync (`sync_companion_speak_choices_on_session`) and waiting/realm guards (`_is_companion_realm_restricted`), deterministic slain combatant retirement (`retire_killed_combatants_in_session`), weighted beastfolk coat diversity & anatomy mismatch guards (`select_weighted_beastfolk_coat`, `detect_beastfolk_anatomy_mismatch`), child-player intimacy safety blocks, spicy wearable gift checks, SQL `LIKE` escaping, refreshed `README.md`, and `2,666` synchronized 5-locale keys.

---

### [v4.3.0] - 2026-12-09

See [`releases/CHANGELOG-v4.3.0.md`](CHANGELOG-v4.3.0.md) for the complete breakdown. Advances SQLite `user_version` to `69` (Migration 69) with zero new runtime pip or npm dependencies.

#### Added & Enhanced
- **Multi-Layer Seasonal Festivals, Occult Omens & NPC Birthdays (`content/json/world/festivals.json`, `mechanics/world/calendar/`, `mechanics/system/calendar_context.py`, `mechanics/phone/festival_reactivity.py`)**:
  - Added layered festival schedules across `generic`, `modern_day`, `high_school`, `anomalous_incursions`, and genre `modifier` layers, spoiler-safe occult omen masking & `discovered_omens` persistence with turn-rollback parity, deterministic `blake2b` NPC birthdays with relationship/household visibility and holiday gift bonuses, and proactive birthday/festival PeerPulse feed & DM reactivity.
- **Seasonal Mechanics Intensity, Thermal Comfort & Duo Umbrellas (`content/json/world/seasonal_mechanics.json`, `db/`, `mechanics/world/calendar/`, `mechanics/system/seasonal_context.py`)**:
  - Added SQLite Migration 69 (`user_settings.seasonal_mechanics_intensity` = `cozy` / `balanced` / `harsh`), thermal comfort & wardrobe weather readiness evaluation, NPC seasonal outfit overrides, duo umbrella sharing, outdoor wetness synchronization, and prose-safe elemental combat / precipitation stealth modifiers (`seasonal_modifiers.py`).
- **Festival Bounties, Seasonal Apex Contracts & Omikuji Festival Shops (`mechanics/narrative/quests/festival_bounties.py`, `mechanics/world/calendar/seasonal_spawns.py`, `festival_shop.py`, `api/routes/inventory_merchant.py`)**:
  - Added seasonal spawn weights across folklore/enemies/bounties, time-limited `FEST-*` festival bounties and `APEX-*` **Seasonal Apex Contracts** with grace-window purge, seasonal & festival merchant/SchoolMart stock with festival discounts, **Omikuji** fortune draws, and anti-exploit mystery item handling.
- **Calendar Day Detail, Canonical Daylight Curves & Telemetry Sandbox (`web/src/`, `api/routes/settings_ws.py`, `media/image_prompt_composer.py`)**:
  - Added `CalendarDayDetailPanel.jsx`, shared `web/src/utils/seasonalDaylight.js` boundaries across HUD/clock/backdrop/SDXL art tags, Settings Preferences intensity selector, Telemetry & Debug Sandbox controls (`festival_id` jump, Apex Contract spawn, shop cache refresh), and `2,645` synchronized 5-language locale keys (`+126`).

---

### [v4.2.0] - 2026-12-07

See [`releases/CHANGELOG-v4.2.0.md`](CHANGELOG-v4.2.0.md) for the complete breakdown. Advances SQLite `user_version` to `68` (Migrations 67 & 68) with zero new runtime pip or npm dependencies.

#### Added & Enhanced
- **Custom 4-Season Calendar & Multi-Period Weather Engine (`mechanics/world/calendar/`, `content/json/world/calendar_weather.json`, `db/`, `api/`, `media/`, `web/src/`)**:
  - Added configurable `14`/`21`/`28`-day 4-season cycles, seasonal sunrise/sunset daylight curves, 4-period daily weather & 7-day deterministic forecasts, indoor/sheltered & temporal-stasis guards, SQLite Migration 68 (`season_length`, `calendar_state_json`), `GET /api/adventure/{session_id}/calendar`, prompt & SDXL weather/season grounding, split top-left HUD pills, `CalendarModal.jsx` (`K`), `WeatherForecastModal.jsx` (`W`), `WeatherParticlesOverlay.jsx`, seasonal `ScenarioBackdrop.jsx` grading, Settings controls, and Phase 1 MoA audit hardening (`F-01`–`F-16`).
- **Unified Input & Choice Bounds Contract (`mechanics/system/text_bounds.py`, `api/deps.py`, `api/routes/settings_ws.py`, `db/sessions/sessions_repo.py`, `web/src/constants/inputBounds.js`)**:
  - Centralized backend/frontend input, choice, and roster bounds with whitespace-aware `truncate_on_word_boundary()`, CRLF/strip pre-validation and Pydantic 422/WebSocket (`PARTY_CHAT_MAX`) enforcement, `formatApiErrorDetail()`, strict campaign slot validation, and aligned choice-cleaner limits (`game_engine/choices_cleaner/`, `conversation_choices.py`).
- **Phone Cursor Pagination, Interactive Seasonal Particles, CoT Hardening & Migration 67**:
  - Wrapped paginated Phone DM/PeerPulse queries in `ReadUnitOfWork`, bounded DM prompt history to `2,400` chars (`dm_grounding.py`), added `AbortController`/sequence guards in `usePhone.js`, enabled expandable known-NPC lists in `WorldMapNodeCard.jsx`, moved SFX mute into `GameMenu.jsx`, expanded interactive canvas particles to `sakura` and `snow` (`themeParticleEffects.js`), hardened unclosed CoT stripping (`llm_client/parsing.py`, `transport_batch.py`) and examine pacing tokens (`services/examine_service.py`), dropped retired `result_display` via Migration 67, and synced `2,519` keys across all 5 languages.

### [v4.1.1] - 2026-12-07

See [`releases/CHANGELOG-v4.1.1.md`](CHANGELOG-v4.1.1.md) for the complete breakdown. Zero database schema migrations (`user_version = 66`) and zero new runtime pip or npm dependencies.

#### Added & Improved
- **Halloween & Chinese New Year Themes + Grouped Theme Switcher (`themes.js`, `ThemeSwitcher.jsx`, `index.css`)**:
  - Added `halloween` and `cny` dark `manualOnly` OKLCH seasonal themes with etched SVG motifs, glowing highlights, gold accents, and `prefers-reduced-motion` pauses; organized all `15` themes into `Scenarios` (8), `Signature` (3), and `Seasonal` (4) via `THEME_GROUPS`.
- **Interactive Hybrid Canvas Effects & Viewport-Locked Pattern Sync (`themeParticleEffects.js`, `ThemeParticlesOverlay.jsx`, `viewportPatternSync.js`, `ThemeProvider.jsx`, `App.jsx`)**:
  - Added ambient + pointer-interactive canvas particles (`INTERACTIVE_VARIANTS`) for `halloween` (bats, wisps, spectral trails/bursts) and `cny` (sky lanterns, gold dust, firework sparks/bursts) with center reading-band dimming, plus batched rAF + `ResizeObserver` CSS `--hk-pattern-x`/`--hk-pattern-y` grid alignment (`960px 336px` tiles) and unified `.hk-modal-scrim-frame` / `.hk-modal-surface` backdrop tokens across modals, drawers, and lightboxes.
- **Settings Reorganization & Layout Hygiene (`SettingsModal.jsx`, `SettingsAudioTab.jsx`, `SettingsShortcutsTab.jsx`, `SettingsOthersTab.jsx`, `UiPreferencesProvider.jsx`, `web/eslint.config.js`, `locales/*.json`, `README.md`)**:
  - Extracted dedicated `Audio`, `Shortcuts` (with persisted `hotkeysEnabled` toggle and shared `ShortcutsReferenceGrid`), and `Others` (Chronicle `.md`/HTML/EPUB/`.hikayat.json` exports, alerts & offline cache) tabs with proper ARIA `tabpanel` wiring, removed `overflow-x-auto`/`overflow-x-scroll` via ESLint `no-restricted-syntax` rules, unwrapped static labels for multi-locale / `130%` scaling legibility (`2,403` synced keys across `en`, `pl`, `ms`, `de`, `zh`), and refreshed `README.md` with zero Discord references.

### [v4.1.0] - 2026-12-06

See [`releases/CHANGELOG-v4.1.0.md`](CHANGELOG-v4.1.0.md) for the complete Wave 1 & Tier 1 breakdown. Zero database schema migrations (`user_version = 66`) and zero new runtime pip or npm dependencies (`typescript` & `@playwright/test` added as frontend devDependencies).

#### Added & Enhanced
- **Phase 1 — Keyboard Ergonomics, `Ctrl+K` Command Palette, Action Lenses & Zen Focus (`useGameHotkeys.js`, `CommandPaletteModal.jsx`, `HotkeysCheatSheetModal.jsx`, `actionLens.js`, `OddsBreakdownBadge.jsx`, `useCustomActionDraft.js`, `game_engine/choices_cleaner/`, `api/deps.py`)**:
  - Added Escape-stack- and input-aware hotkeys (`1–9`, `/`, `Shift+R`, `M`, `E`, `P`, `I`, `C`, `H`, `F`, `?`), 4-section `Ctrl+K` Command Palette (`fuzzySearch.js`), categorized exploration Action Lenses (`All` / `Quest` / `Social` / `Room & Props` / `Travel`), hover/focus `OddsBreakdownBadge`, per-session draft persistence + 15-entry Up-Arrow recall, Zen Focus mode hiding desktop side rails, and lifted choice limits (`25/22` → `40` choices, `190` → `320` char word-boundary labels).
- **Phase 2 — Living Hypertext Prose, Skill-Check Math & History Filters (`proseEntityLinker.js`, `EntityQuickPeekPopover.jsx`, `CheckBreakdownPopover.jsx`, `HistoryCard.jsx`, `TurnHistoryModal.jsx`, `mechanics/system/skill_check.py`, `services/turn/prepare.py`)**:
  - Upgraded `<ref>` rendering and added CJK-safe discovery-gated entity auto-linking with strictly read-only `EntityQuickPeekPopover`, added interactive `CheckBreakdownPopover` with `base_stat + bonuses vs DC`, segmented roll strip & optional sweep animation, and added `All` / `Skill Checks` / `Crits` / `Failures` filter chips + match highlighting in `TurnHistoryModal.jsx`.
- **Phase 3 — Save Freedom, Auto-Checkpoints, Portable Bundles & Illustrated Storybooks (`db/sessions/saves.py`, `services/turn/resolve.py`, `services/storybook_export.py`, `api/routes/adventure/routes_session.py`, `web/src/components/Modals/SavesModal.jsx`, `web/src/utils/chronicleExport.js`)**:
  - Raised manual cap to `50` slots plus a separate rolling ring of `10` host-only `autosave:<trigger>_t<turn>` checkpoints (`chapter`, `boss`, `realm`, `periodic`), added 15 MB stream-capped `.hikayat.json` export/import with strict bounds/whitelist validation and scenario-mismatch detection, and added Illustrated HTML (`@media print` + `<canvas>` scene art + Chronicle Tapestry) and zero-dependency backend EPUB3 storybook exports (`?include_images`).
- **Phase 4 — Tactile Audio SFX, Sentence-Chunked Web TTS, Docked Phone & Offline PWA (`audioEngine.js`, `speechNarrator.js`, `PhoneModal.jsx`, `PhoneNotificationToast.jsx`, `web/public/sw.js`, `offlineChronicleStore.js`, `OfflineChronicleModal.jsx`, `webNotifications.js`, `server.py`)**:
  - Added procedural Web Audio SFX (`audioEngine.js`), sentence-chunked Web Speech API read-aloud + `"Play All from Here"` (`speechNarrator.js`), Desktop/Ultrawide Docked Phone keeping `ActionPanel` unlocked + live DM/gossip toasts, network-first PWA `/sw.js` bypassing `/api/*` & `/ws/*`, `user_id`-scoped IndexedDB Offline Chronicle Reader (wiped on logout/401 & fail-closed in Share Mode), and privacy-safe background Web Notifications (`2,384` verified 5-locale keys).
- **Tier 1 — Performance, Concurrency, Streaming Isolation, Component Splits & Archive Search (`services/task_supervisor.py`, `services/idempotency.py`, `db/sessions/archive_search.py`, `api/routes/codex_phone/lorebook.py`, `StreamingContext.jsx`, `web/jsconfig.json`)**:
  - Added CSS `content-visibility` on `StoryFeed.jsx`, `npm run typecheck` (`tsc -p jsconfig.json --noEmit`), `TaskSupervisor`, LRU+TTL HTTP `Idempotency-Key` deduplication (`IdempotencyStore`), Share-Mode rate limits, bounded WS backpressure queues, `/api/telemetry` turn waterfalls (`SettingsTelemetryTab.jsx`), isolated `StreamingContext` + `LiveStreamingSection`, full-session FTS5 `GET /api/search/{session_id}` with strict fog-of-war redaction, React component splits across `ActionPanel/`, `Modals/{embarkation,settings,worldMap}/`, `Sidebar/outcome/`, and `GameView` hooks (`useGameExports`, `useGameTurnActions`, `useGameViewUiState`), plus audit hardening (`752d343`, `cc9d771`).

### [v4.0.0] - 2026-12-06

See [`releases/CHANGELOG-v4.0.0.md`](CHANGELOG-v4.0.0.md) for the complete module-by-module breakdown.

#### Added & Enhanced
- **SQLite Migration 66 & In-Process Concurrency Locks (`db/core/schema.py`, `migrations.py`, `migrations_backfills.py`, `registry.py`, `locks.py`, `mechanics/system/concurrency.py`)**:
  - Added global tables `users` and `server_meta` plus `sessions.invite_code` and `sessions.is_public` (`idx_sessions_invite_code`) across `53` `SCHEMA` / `44` `SessionTableSpec` / `11` `GLOBAL_TABLES`.
  - Replaced SQLite `session_locks` polling with a thread-safe in-process lock registry (`db/core/locks.py`) for zero SQLite lock writes and zero executor thread hops.
- **Web-Native Local Accounts, `token_version` Revocation & Offline Admin CLI (`db/characters/users_repo.py`, `api/security.py`, `api/routes/auth_characters.py`, `server.py`)**:
  - Implemented `scrypt` credential hashing, `HIKAYAT_AUTH_SECRET`-signed `uid.ts.ver.sig` tokens with `token_version` revocation, optional `HIKAYAT_INVITE_CODE` registration/upgrade gating, localhost/admin remote-debug authorization, account CRUD/password/guest-upgrade endpoints (`/api/auth/*`), and offline CLI recovery flags (`--reset-password`, `--new-password`, `--set-admin`, `--revoke-admin`).
- **One-Click Co-op Invites, Visibility & Host Controls (`api/routes/adventure/routes_session.py`, `web/src/`)**:
  - Added Invite-Only vs. Public Lobby toggling (`is_public`), solo capacity alignment (`1` vs `4` via `isCoopSession()`), `POST /api/adventure/{session_id}/{invite/regenerate,kick,leave}`, terminal WS handling (`KICKED`, `LEFT_SESSION`, `ACCOUNT_DELETED`, `4003`), `?join=<code>` pending-join flow across Auth & Character Creation (`pendingJoin.js`), and `PartyWidget` host/member controls.
- **Web Auth UX, Account Settings, Multi-Tab Sync, PWA, Tab Notifications & Chronicle Export (`web/src/`, `web/public/manifest.webmanifest`, `server.py`)**:
  - Rebuilt `AuthView.jsx` (`Sign In`, `Create Account`, `Guest`), added mount `GET /api/auth/me` validation + cross-tab `storage` sync in `useAuth.js`, added `AccountSettingsTab.jsx` + `GuestNudgeBanner.jsx`, standalone Mobile PWA manifest & `/manifest.webmanifest` FastAPI route, background-tab title notifications (`useTabTurnNotification.js`), 1-click Chronicle `.md` story export (`chronicleExport.js` + `SavesModal.jsx`), and full 5-language locale sync (`2,149` JSON leaf keys).

#### Removed & Breaking
- **Complete Discord Bot & OAuth Link Removal (`db9826f`, `0f05f3f`, `706f404`)**:
  - Deleted `cogs/` (37 files), `bot.py`, `run_bot.bat`, `discord.py>=2.4.0`, `/api/auth/discord`, Discord prompt/embed helpers, Discord-only Python tests, `cogs/`-only Python locale keys, and `auth.discord_*` Web locale keys.
  - Migration 66 drops `discord_users`, `session_locks`, `sessions.{channel_id,choices_style,combat_ui_style}`, and `user_settings.{choices_style,combat_ui_style}` (keeping `result_display`). Legacy save slots tolerate omitted columns cleanly.

#### Migration & Preserved Baseline
- **Automatic DB Upgrade**: Running `server.py` upgrades existing v3.x SQLite databases seamlessly via Migration 66; stale v3.11 tokens clear cleanly to `AuthView`.
- **Preserved Discord + Web Milestone**: **v3.11.0** remains preserved on branches `release/v3.11.0` & `backup/v3.11.0` and tag `v3.11.0-full`.

### [v3.11.0] - 2026-12-06

#### Added & Enhanced
- **Optional Objectives Quality, Synthesis & Self-Healing (`mechanics/narrative/quests/optional_objectives.py`, `chapter_plan.py`, `dossier_compiler.py`, `models/llm_schemas.py`, `content/json/narrative/campaign_storylets.json`, `web/`, `cogs/`, `localization/`)**:
  - Added 5-locale optional-objective concreteness checks, anti-meta leak linting, room/cast disjointness healing, focused `OptionalSpecsEnvelope` utility-LLM recovery, `optional_templates_by_bucket` storylets, and role payoff badges (`Eases Climax`, `Skips Outer Stage`, `Rival Deal`, `Crisis Triage`) across Web & Discord.
- **Web Theme Overhaul & Ambient Particles (`web/src/components/Common/ThemeParticlesOverlay.jsx`, `web/src/theme/themes.js`, `ThemeProvider.jsx`, `web/src/index.css`, `web/src/App.jsx`)**:
  - Added `Sakura` (`🌸`) and `Christmas` (`🎄`) themes (replacing `Frutiger Aero`), refined OKLCH theme palettes, and introduced a DPR-aware, reduced-motion-safe ambient canvas particle overlay (`snow`, `sakura`, `midas`).
- **Character Creator Redesign & Selectable Teen Age Group (`web/src/components/Modals/CharacterCreatorModal.jsx`, `mechanics/characters/rosters/roster_tags.py`, `origin_mode.py`, `api/routes/auth_characters.py`, `cogs/character.py`)**:
  - Streamlined Character Creation with derived combat/vital previews (`Attack`, `Magic`, `Accuracy`, `Evasion`, `Crit`, `XP Gain`) and enabled explicit `teen` selection (`PLAYER_SELECTABLE_AGE_GROUPS`) outside school-locked scenarios.
- **Cast Continuity, Dialogue Focal Points, Choice Sanitization & Launchers (`game_engine/npcs/cast_planner.py`, `game_engine/turn/`, `game_engine/choices_cleaner/pipeline.py`, `llm_client/parsing.py`, `localization/`, `run_web.bat`, `launchers/`)**:
  - Synchronized NPC stage-role/attention-ring transitions, added localized `Talking with {names}` dialogue focal persistence, added `_strip_leading_choice_stat_prefix()`, and updated Windows `.bat` launchers to invoke `venv\Scripts\python.exe` directly.
- **UoW `contextvars` Scope Isolation (`db/core/connection.py`, `chapter_plan.py`, `optional_objectives.py`)**:
  - Guarded `_uow_conn_var` with thread/liveness scope tracking (`_uow_scope_var`), rolled back stray open transactions on pooled connection release, and scheduled background quest tasks with detached `contextvars.Context()` instances to prevent cross-thread pooled SQLite connection reuse/deadlocks.
- **Distribution Milestone**: Preserved as the final dual-channel (**Discord + Web**) baseline (`release/v3.11.0`, `backup/v3.11.0`, `v3.11.0-full`) before transitioning **v4.0.0** to Web-only on `release/v4.0.0`.

### [v3.10.0] - 2026-12-05

#### Added & Enhanced
- **~5× Non-LLM Turn Hot-Path Speedup & Write-Invalidated UoW Read Cache (`db/core/connection.py`, `db/`, `services/turn/`)**:
  - Added transaction-scoped `uow_cache_get()`, `uow_cache_set()`, `invalidate_uow_cache()`, `uow_fast_copy()`, and cross-connection `_GLOBAL_WRITE_EPOCH` invalidation inside `UnitOfWork` and `ReadUnitOfWork`.
  - Added column-pruned `db.get_session_meta()`, deduplicated quest/waypoint, world-node/event, contact enrichment, and physical-state reads, and added compiled regex + `lru_cache` person tokenization in `content/namegen/person_names.py` (`~1,891 ms` → `~355 ms` mature mean non-LLM turn latency; `~3,574` → `~170` SQL queries in resolve).
  - Enforced SQL/hydration/hop budgets via `tests/test_hot_path_budgets.py` integrated into `run_release_gate.py`.
- **Lightweight Frontend Verification Suite & UI Fix (`web/`)**:
  - Added Vitest (`^3.2.7`) + jsdom (`^26.1.0`) + React Testing Library smoke test setup (`web/vitest.config.js`, `npm run lint:tests`, `npm test` with 27 smoke tests) wired into `run_release_gate.py`, and fixed scenario age-lock checking in `web/src/components/Sidebar/character/CharacterSheet.jsx`.
  - Set `build.copyPublicDir: false` (plus `preview.proxy`) in `web/vite.config.js` and mounted `/backgrounds` and `/phone-wallpapers` directly from `web/public/` in `server.py` (`SafeStaticFiles`, `public, max-age=86400`), eliminating `~3.23 MB` of duplicate `.webp` assets from `web/dist/` and the clean archive.
- **Static Content Consolidation (`content/`, `content/json/`)**:
  - Consolidated `catalogs/` and `data/catalogs/` under `content/` and `content/json/`, reserving `data/` strictly for runtime databases, backups, and generated images.
- **Adversarial MoA Audit Hardening & Concurrency/Rollback Fixes (`4395762`, `3c1090c`, `b8dd2fc`)**:
  - Hardened `savepoint()` ContextVar cleanup and `rollback_always=True` error propagation, unified cancel-safe `await_uninterruptible()` in `mechanics/system/concurrency.py`, guarded `retry_narration` post-commit cancellation against double `advance_turn`, coalesced `finalize_turn_memory` + fresh `db.get_session()` reload in `services/turn/resolve.py`, tracked raw DDL via `PRAGMA schema_version`, normalized filesystem DB path nesting keys, batched `prepare.py` lazy contact enrichment into a single `UnitOfWork()`, deep-copied UoW preload bundles, and fixed stale character fallbacks & knockout regen suppression.

### [v3.9.0] - 2026-12-04

#### Added & Enhanced
- **4-Layer Domain Reorganization & Zero-Exception Boundary Enforcement (`DIRECTORY_MAP.md`, `db/`, `mechanics/`, `game_engine/`, `api/`, `cogs/`)**:
  - Grouped persistence modules under `db/{core,sessions,characters,world,social,quests,dossiers}/`, deterministic simulation modules under `mechanics/{characters,combat,economy,intimacy,items,magic,narrative,phone,social,stealth,system,world}/`, turn orchestration under `game_engine/{turn,npcs,state,quests,prompts,text,choices_cleaner}/`, delivery layers under `api/routes/` and `cogs/{adventure,contacts,phone}/`, static catalog loaders under `catalogs/`, and image generation under `media/`.
  - Retired legacy `mechanics/` ↔ `db/` boundary shims and allowlist exceptions (`0` layer violations across `623` logic files).
- **Split Domain JSON Catalogs & Cached Loaders (`data/catalogs/`, `catalogs/data_paths.py`)**:
  - Split mega JSON catalogs into domain directories (`data/catalogs/locations/seeds/`, `data/catalogs/characters/classes/`, `data/catalogs/lore/folklore_codex/`, `data/catalogs/locations/anomalous_sites/`) with `_meta.json` and `_aliases.json` manifests, cached directory mergers, and `clear_catalog_caches()` (`catalogs/data_paths.py`).
- **10 Core Monolith-to-Package Decompositions (`catalogs/`, `mechanics/`, `game_engine/`)**:
  - Decomposed `mechanics/economy/merchant/`, `catalogs/namegen/`, `mechanics/characters/physical_state/`, `mechanics/social/factions/` (depth-3 sibling barrel), `mechanics/narrative/quests/bounty` (depth-3 sibling barrel), `mechanics/intimacy/intimate_excitement/`, `game_engine/quests/quest_engine/`, `game_engine/state/social/`, `game_engine/state/reducers/`, and `game_engine/npcs/stage_manager/` into cohesive submodule packages behind lossless proxy barrels.
- **Frontend Domain Consolidation, Documentation Sync & Release Gate Hardening (`web/src/`, `run_release_gate.py`, `README.md`, `.agents/`)**:
  - Consolidated `CharacterCreatorModal.jsx`, `EmbarkationModal.jsx`, `MainMenuSubModals.jsx`, `MerchantModal.jsx`, `SavesModal.jsx`, and `SettingsModal.jsx` under `web/src/components/Modals/`, grouped sidebar panels under `web/src/components/Sidebar/{character,codex,contacts,quests}/`, hardened `run_release_gate.py` for byte-identical Vite rebuild verification, and synced `README.md`, `DIRECTORY_MAP.md`, and `.agents/` skill docs.
- **Player/NPC Age-Group Demographics, Employment Policy & Stability Fixes (`models/trackers.py`, `cogs/character.py`, `mechanics/`, `api/`)**:
  - Added 6 canonical `age_group` tiers (`child`, `teen`, `young_adult`, `adult`, `middle_aged`, `elder`) across `models/trackers.py`, `CharacterCreatorModal.jsx`, `CharacterSheet.jsx`, Discord `/character` (`cogs/character.py`), `db/social/contacts_repo.py`, `roster_tags.py`, `employment_policy.py`, `image_prompt_composer.py`, and Phone DMs (`mechanics/phone/`, `PhoneDmsApp.jsx`) alongside `2,047` synchronized 5-language JSON locale keys.
  - Reused preloaded school rosters and classified student sport captains accurately as `teen` (`presence_preload.py`, `employment_policy.py`, `roster_tags.py`), and added stale `current_node_id` fallback resolution in `api/routes/adventure/locations.py`.

### [v3.8.0] - 2026-12-01

#### Added & Enhanced
- **Spatial Graph Consolidation, Floorplans, Room Anchors & 1-Hop Propagation (`SpatialGraphView`, Migration 65, `mechanics/world/locations/propagation.py`)**:
  - Consolidated Epoch-2 campaigns onto `world_nodes` with per-turn cached `SpatialGraphView` (`game_engine/turn_context.py`), eliminating redundant SQLite queries and `session_locations` writes while keeping Epoch-1 legacy saves intact.
  - Added **Migration 65 (`world_edges_sound_transmission_and_sightline_v65`)**, corridor-hub floorplans across flagship multi-room buildings, legacy save-slot round-trip backfill (`db/saves.py`), 1-hop acoustic investigator arrivals & bleed (`evaluate_one_hop_acoustic_propagation`, `resolve_pending_acoustic_arrivals`, `apply_acoustic_alert_bump`), split-policy 1-hop sightline witness detection (`evaluate_pre_turn_witness_detection`), prop cover stealth bonuses (`resolve_actor_cover_bonus`), turn rollback `node_props_state` snapshots (`db/sessions.py`), `CosmeticActorPose` schemas (`models/llm_schemas.py`), and interactive Room Anchor & Cover actions in `ExamineModal.jsx` and `ActionPanel.jsx`.
- **Social Hierarchy, Cultural Deference & Etiquette Consequence Engine (`mechanics/social/hierarchy/`)**:
  - Added the 3-file hierarchy engine (`catalog.py`, `resolver.py`, `formatting.py`) spanning all 21 faction templates, `SocialStanding` & `DeferenceProtocol` resolution, 5-language honorifics (including non-binary address registers), formal conversation decks/exits, two-stage etiquette strike escalation with rollback & atonement (`game_engine/state/social.py`), Pass-8 5-language quote auditing (`audit_and_guard_hierarchy_quotes`), and hierarchy-aware Phone DMs, group threads, and gossip feeds.
- **Closed-World Cast Authority & Phase-Split Travel Continuity (`game_engine/npcs/`, `game_engine/turn/pre_turn.py`, `services/turn/prepare.py`)**:
  - Enforced closed-world cast lock prompts (`is_closed_world_session`, `resolve_present_pose_actor`), `npcs_present` canonicalization, origin-room prop leak filtering during room travel (`apply_llm_actor_pose_micro_updates`), step-out/co-op player anchor isolation, and departure vs. arrival travel directive phase splitting.
- **Non-Blocking Embarkation Polling, Browser Auto-Open & LLM/Choice Resilience (`api/adventure/routes_session.py`, `server.py`, `llm_client/`, `game_engine/choices_cleaner/pipeline.py`)**:
  - Converted `POST /api/adventure/start` into non-blocking background embarkation with `GET /api/adventure/start-status/{user_id}/{start_id}` polling and client auto-recovery (`useGameSession.js`), added `LLM_OPENING_TIMEOUT=75.0` (`.env.example`, `config.py`), added readiness-gated local browser auto-open (`--no-browser` / `HIKAYAT_NO_BROWSER=1`), hardened strict JSON extraction and 400/503/timeout fallback behavior (`llm_client/parsing.py`, `chapter_plan.py`), and enforced canonical choice tier priority.
- **Qualitative Excitement Meter Mode, Localized Phone Branding & 5-Language Parity (`SettingsModal.jsx`, `WorldOutcomeSidebar.jsx`, `phoneDevice.js`, `localization/`)**:
  - Added the *Numeric + Label* vs. *Qualitative Only* **Excitement Meter Display** setting across Web and Discord (`cogs/adventure/embeds/scene.py`, `derive_excitement_status_key`, `roll_partner_demand`), localized phone device branding (`_localize_phone_branding`), read-only faction dossier UoW safety (`api/codex_phone/factions.py`), and synchronized `2,042` web JSON locale keys + Python locale dictionaries across `en`, `pl`, `ms`, `zh`, and `de`.

### [v3.7.0] - 2026-11-27

#### Added & Enhanced
- **Multi-Realm World Hierarchy, Dynamic Ephemeral Rifts & Vessel Travel (`mechanics/world/locations/realms/`, `data/dynamic_realm_templates.json`, Migration 63)**:
  - Upgraded spatial modeling to a 4-tier *Realm ➔ Zone ➔ Facility ➔ Room* graph with seeded alternate realms across Fantasy, Sci-Fi (9 orbital/vessel/planetary realms + FTL `execute_starship_jump`), and Anomalous scenarios, temporal scaling (`time_scale`), realm comms isolation (`check_realm_comms_available`), same-realm fast-travel guards, ephemeral anomaly rifts (`anomalous_rift_open`, `anomalous_rift_lockdown`), and save-slot realm badges (`adventure_saves_realm_meta_v63`) + World Map gateway routing.
- **Hidden Veiled Spirit Realm v2, Three Autonomous Spirit Courts & Dual-Form Al-Ghul (Migrations 62 & 64, `folklore_spirit_realm.py`, `folklore_spirit_courts.py`, `folklore_ghoul.py`)**:
  - Expanded `realm_veiled_spirit_world` into 8 zones (*Dusk Confluence Bazaar* neutral hub + 4-wing Night Market, *Sato-no-Inari* Kitsune, *Kampung Kayangan* Orang Bunian, *The Pale Ossuary* Al-Ghul, and 4 frontier biomes) with deterministic procedural court naming (`folklore_spirit_naming.py`), 40 Spirit Realm NPC templates, sparring drills, Guest-Cottages (`>= 70` rep), **Sworn Ally (`90+`) Passive Stat Auras & Native 3-Turn Combat Summons** (`spirit_court_perks.py`), cross-realm commission boards (`spirit_court_bounties.py`), and 9 Spirit World events (`spirit_realm_events.py`, `data/world_events_catalog.json`).
  - Added **Dual-Form Al-Ghul (`folklore_ghoul.py`)** contextual humanoid/canid shifting (`striped_hyena`, `wolf`, `coyote`, `jackal`), Sentinel Toll/Nerve gates, and Ossuary Blood-Truce Exile & Atonement.
- **Categorized Online Store, Student SchoolMart & Phone Personalization (`mechanics/combat/online_store.py`, `PhoneShopApp.jsx`, `PhoneSettingsApp.jsx`)**:
  - Added daily-rotating category-tabbed smartphone shopping, 20%+ CHA student **SchoolMart** discounts, combat courier lockouts, realm-comms / Bone-Relay checks, `PhoneSettingsApp.jsx` with 11 bundled `.webp` wallpapers (`web/public/phone-wallpapers/`), and `PhonePhotoLightbox.jsx`.
- **24-Hour Analog Clock Dial, Build/Anatomy Reaction Engine & Employment Policy (`AnalogClockDial.jsx`, `anatomyOptions.js`, `intimate_excitement.py`, `employment_policy.py`)**:
  - Added draggable 24h `AnalogClockDial.jsx` in `TimeSkipModal.jsx` with Slider/Dial toggle (`SettingsModal.jsx`), `stature`/`physique`/`rear_size`/`rear_texture`/`species_surface` customization across React Web & `/character appearance` Discord UI, anatomy/preference excitement multipliers (`evaluate_anatomy_excitement_modifiers`), unified `IntimateDossierPanel.jsx` & `OperativeCombatDossierCard.jsx`, and `employment_policy.py` teen/student civilian job safeguards.
- **Full Monolith Package Completion, Layer-Boundary Inversion & Tailscale Security (`llm_client/`, `game_engine/choices_cleaner/`, `db/quests/`, `db/dossiers/`, `cogs/adventure/embeds/`, `api/codex_phone/`, `launchers/`)**:
  - Decomposed the remaining 6 backend monoliths and 5 large React modules (`GameView`, `useGameSession`, `PhoneModal`, `CodexPanel`, `ContactsPanel` + `useEscapeLayer.js`), inverted upward `db/` imports via `services/anomalous_containment_service.py`, added `is_trusted_tailscale_request` (`api/security.py`), organized secondary launchers into `launchers/`, hardened secret/LAN checks in `scripts/package_release.py`, and synchronized 5-language locale parity (`1,971` JSON keys) & `.agents/` release gates.

### [v3.6.0] - 2026-11-22

#### Added & Enhanced
- **Core Monolith-to-Package Decompositions (`db/core/`, `db/social/`, `api/adventure/`, `services/turn/`, `game_engine/turn/`)**:
  - Decomposed `db/core.py` into `db/core/` (`__init__.py`, `connection.py`, `lifecycle.py`, `migrations.py`, `migrations_backfills.py`, `module_proxy.py`, `schema.py`) with lossless `_SubmoduleProxyModule` forwarding (`install_submodule_proxy`, `unwrap_callable_target`, `callable_accepts_kwarg`).
  - Decomposed `db/social.py` into `db/social/` (`contacts_enrichment.py`, `contacts_repo.py`, `cooldowns.py`, `households_factions.py`, `phone_commitments.py`, `rosters_snapshots.py`), extracted `db/world_constants.py`, and cleaned package-root exports in `db/__init__.py`.
  - Extracted `services/turn/` (`embark.py`, `models.py`, `prepare.py`, `resolve.py`) behind `services/turn_service.py`, modularized `api/adventure/` (`enrichment.py`, `in_flight.py`, `locations.py`, `routes_session.py`, `routes_turn.py`), and split `game_engine/turn/` into `pre_turn.py`, `post_turn.py`, `encounter_narrative.py`, `prompt_assembly.py`, and typed `phase_state.py` (`PreTurnState`, `PromptAssemblyState`).
- **Expanded Static Gate & Flat ESLint 9 (`scripts/static_check.py`, `web/eslint.config.js`)**:
  - Added unused-import, shadowed-import, and package-facade static checks in `scripts/static_check.py`, and configured ESLint 9 (`web/eslint.config.js`, `npm run lint`) with React and React Hooks rules across `web/src/`.
- **Persistence SQL Purity, Shim Retirement & Concurrency Hardening (`db/`, `config.py`, `api/`, `cogs/`, `mechanics/`, `web/`)**:
  - Migrated remaining raw SQL from `api/` and `services/` into `db/`, retired post-v37 compatibility shims, fixed phantom roster SQL and `v53` save migration backfills, deferred runtime secret validation (`validate_runtime_config` + `HIKAYAT_TEST_MODE` in `config.py`), offloaded synchronous DB calls off asyncio event loops across `api/`, `cogs/`, `services/`, and `mechanics/system/`, hardened `ReadUnitOfWork` pooling, resolved SPA/WebSocket races (`useAuth.js`, `useGameSession.js`, `useSettings.js`), and updated `scripts/package_release.py` to include `bin/tunnel.py` while excluding `.exe` binaries.

### [v3.5.0] - 2026-11-22

#### Added & Enhanced
- **Zero-Turn Scene Examine & Tactical Intel (`mechanics/narrative/examine.py`, `services/examine_service.py`, `api/adventure.py`, `cogs/adventure/views/choices.py`, `web/src/components/Modals/ExamineModal.jsx`)**:
  - Added deterministic zero-turn snapshot inspection (`build_examine_snapshot`), LRU/TTL async sensory prose caching (`get_examine_payload`, `invalidate_examine_cache`, `scrub_examine_prose`), `GET /api/adventure/examine`, ephemeral Discord examine embeds, React `ExamineModal.jsx`, and generic look-around choice deduplication (`_is_generic_examine_choice`).
- **Declarative 41-Table Session Registry, Pooled `ReadUnitOfWork` & Typed `TurnExecutionContext` (`db/registry.py`, `db/core.py`, `db/saves.py`, `db/sessions.py`, `game_engine/turn_context.py`, `game_engine/state/reducers.py`, `scripts/static_check.py`)**:
  - Centralized all 41 session-scoped child tables (`SESSION_TABLE_REGISTRY` / `SessionTableSpec`) driving FK-safe purge, tiered save/load slot ID remapping, rollback, and ring-buffer snapshot pruning, enforced statically by `raw-conn-commit-outside-core` and `unregistered-session-table` gates.
  - Added pooled read connections (`ReadUnitOfWork`), `PRAGMA user_version` fast-path checks, batched action/party preloaders (`preload_prepare_action_bundle`, `preload_turn_party_bundle`), typed turn stage dataclasses (`TurnClockStage`, `CombatStageState`, `EpistemicAndWorldStage`, `TurnNotices`), and extracted state reducers.
- **Acrylic Glassmorphism UI, 12 Scenario Backdrops & Drop-In Custom Fonts (`api/fonts.py`, `custom_fonts/`, `web/`)**:
  - Added `UiPreferencesProvider.jsx` & `AcrylicModeSwitcher.jsx` (*Full, Focused, Solid*, 5%–95% opacity, 70%–130% text scale, `12h`/`24h` clock format), 12 bundled `.webp` backdrops (`ScenarioBackdrop.jsx`) with OKLCH time-of-day atmospheric grading & optional ambient scene blur, drop-in custom font loading (`GET /api/fonts`, `GET /fonts/{filename}`), searchable `TurnHistoryModal.jsx` (replacing `TurnOutcomePanel.jsx`), modular 8-app `PhoneModal`, and split `QuestLogPanel` sub-tabs.
- **5-Mode Consumables, Scenario Currencies & Post-Combat Auto-Loot (`mechanics/combat/items/consumables/`, `mechanics/combat/reconcile.py`, `scenario_data.py`, `web/src/utils/`)**:
  - Added `classify_consumable_usage_mode` (*non_consumable, throwable, mechanical, narrative, hybrid*), `is_hostile_or_covert_consumable`, `award_post_combat_auto_loot`, `transfer_item_between_users`, NPC gift possession tracking, stackable inventory grouping, and unified scenario currencies (`get_scenario_currency`, `CurrencyBadge.jsx`).
- **Quest Cast Hydration, Inquiry Sanitization, Stealth Toggle Sync & Demographics (`mechanics/`, `game_engine/choices_cleaner.py`, `web/src/utils/npcDemographics.js`)**:
  - Added deterministic quest cast & waypoint NPC hydration (`_resolve_and_register_quest_cast_npc`, `_hydrate_and_backfill_quest_waypoint_npc`, `roll_scenario_npc_race`), quest inquiry sanitization, dynamic stealth choice synchronization (`sync_stealth_choices_for_toggle`), localized NPC demographic pills, and 5-language UI parity.

### [v3.4.0] - 2026-11-20

#### Added & Enhanced
- **Outlaw Factions, 10-Wing HQs & Starter Safehouses (`db/core.py`, `mechanics/social/factions.py`, `mechanics/world/anomalous_sites/lifecycle.py`)**:
  - Implemented Schema Migration v60 (`_migrate_outlaw_factions_v60`) backfilling 10-wing headquarters for `loc_cult_sanctum_hq` and `loc_clandestine_syndicate_hq`, alongside starter safehouses and restricted inner wings. Added 5-tier anomalous faction promotion progression with archetype-specific perks, strict HQ action access gating, and clean transfer protocols.
- **68 Special Agent Blueprints & 3-Stage Procedural Population Engine (`mechanics/social/`, `db/roster.py`)**:
  - Authored 48 adult special agent blueprints and 20 anomalous high school student agents across 6 major factions.
  - Implemented Stage 0 zero-LLM bulk skeleton seeding (`ensure_world_population_seeded` in `population_seeder.py`), Stage 1 lazy scene hydration (`hydrate_roster_npc_on_scene`), and batch DB operations (`bulk_upsert_world_roster`).
- **Native `<dialog>` World Map Modal Overhaul (`web/src/components/Modals/WorldMapModal.jsx`)**:
  - Migrated world map to native HTML `<dialog>` with ESC auto-close, click-outside dismissal, responsive mobile dual-view (`list` vs. `detail`), active quest routing (`regions` vs. `quests`), deep linking with auto-scroll (`highlightedTarget`), sub-room access badges, and fast travel integration.
- **Narrative Pacing, Prose Styles & Combat Visual Settings (`db/core.py`, `cogs/settings.py`, `web/`)**:
  - Implemented Schema Migrations v58 and v59 adding `narrative_pacing` (*concise*, *balanced*, *novelistic*), stylized `verbosity` registers (*normal*, *vivid*, *noir*, *witty*, *shakespearean*, *brainrot*), and `show_enemy_hp` / `show_enemy_intent` toggles across database, Discord bot, and Web UI settings.
- **Hybrid Reasoning LLM Streaming & Bundled Turn Transactions (`services/turn_service.py`, `game_engine/turn/`, `llm_client.py`)**:
  - Added split stall thresholds (`LLM_TTFT_TIMEOUT` = 75s, `LLM_CHUNK_IDLE_TIMEOUT` = 25s, `LLM_STREAM_TOTAL_DEADLINE` = 150s), hybrid reasoning token ceilings and COT suppression, consolidated pre-/post-turn DB transactions, and micro-context ambient action classification (<250 tokens).

### [v3.3.0] - 2026-11-17

#### Added & Enhanced
- **Migration v57 & Anomalous Locations Integrity (`db/core.py`, `db/saves.py`, `mechanics/world/anomalous_sites/lifecycle.py`, `data/anomalous_sites_catalog.json`)**:
  - Added `_migrate_anomalous_locations_integrity_v57` and `backfill_anomalous_locations_integrity_v57` across schema migrations and `load_adventure_slot` to reparent misparented anomalous sites (`loc_hilltop_shrine`, `loc_backstage_loft`), normalize `sub_hosp_isolation_cell_1309`, reconcile canonical room renames across DB tables, and clear false restricted/residential/curfew drift.
- **Dynamic Urban City Profiles & Location Graph Seeding (`namegen.py`, `mechanics/world/`, `scenario_data.py`, `data/`)**:
  - Added procedural per-session `get_urban_city_profile`, `generate_urban_city_name`, and `get_session_city_name` wired into `scenario_prompt_block(session_id)`, `remap_town_node_for_scenario`, `world_schedule.py` (`is_university_node_or_location`, `_node_is_anomalous_flag`), and regenerated `data/locations_seed.json` & `data/scenarios.json`.
- **Unified Shop Staff Authority & Wardrobe Continuity (`mechanics/world/venue_seeder.py`, `db/roster.py`, `api/`, `cogs/`)**:
  - Added `resolve_scene_merchant_ui_state`, `heal_stale_civic_hq_staff`, `clear_roster_npc_merchant_archetypes`, and `_validate_or_clear_faction_quartermaster`, alongside `is_session_in_erotic_dialogue()` (`mechanics/social/physical_state.py`) and `active_incursion` wardrobe session wiring (`game_engine/state/reducers.py`).
- **Quest Climax Enforcement, Remote Travel & Save Parity (`game_engine/`, `db/`, `mechanics/world/waypoints/`)**:
  - Enforced Story Quest stage completion and MacGuffin acquisition before turn-in/disposal (`quest_agency.py`, `quests.py`, `quest_lifecycle.py`), added remote quest travel injection (`_inject_or_upgrade_remote_quest_travel` in `waypoints/choices.py` + travel guards in `waypoints/matching.py`), Hidden Lair climax redaction, `bypassed` projection parity (`db/quests.py`), `compiled_at_turn`/`reward_claimed` rollback parity (`db/dossiers.py`), and `state_events_json` inventory ID remapping (`db/saves.py`).
- **Frontend Stability, 5-Language Parity & Code Hygiene (`web/`, `localization/`, `llm_client.py`, `services/turn_service.py`)**:
  - Added `AbortController` sequence guards in `useCodex.js`, `can_travel` gating in `WorldMapModal.jsx`, closed-shop UI (`ActionPanel.jsx`), single-lead deduction updates (`QuestLogPanel.jsx`), `StreamingNarrativeExtractor` multi-field early-stop fixes, synced all 5 locales (`en`, `pl`, `ms`, `de`, `zh`), removed dead code/unused imports across Python & React modules, and rebuilt `web/dist/`.

### [v3.2.0] - 2026-11-16

#### Added & Enhanced
- **Dynamic NPC Wardrobe Engine (`mechanics/social/wardrobe/`)**:
  - Added cohesive `catalog.py`, `constants.py`, `dossier.py`, `requests.py`, and `resolver.py` modules governing core wardrobe presets (`duty`, `casual`, `sleepwear`), contextual activity kits (`swim`, `sport`, `dojo`, `bath`, `tactical`, `secret_faction`), overlays (`apron`, `lab_coat`, `modesty_robe`), wearable gift routing (`route_wearable_gift_to_preset`), and outfit request compliance (`evaluate_outfit_request_compliance`, `resolve_viewer_sleepwear_modesty`).
- **Physical State & Database Continuity (`mechanics/social/physical_state.py`, `game_engine/state/reducers.py`, `db/`)**:
  - Extended `actor_physical_states` (`db/core.py`) with turn rollback parity (`db/sessions.py`), batched witnessed wardrobe persistence (`upsert_wardrobe_preset_discoveries_batch` in `db/social_pacing.py`), and state reducer updates across `reducers.py`, `state/social.py`, and `stage_manager.py`.
- **SDXL Wardrobe Visual Continuity (`mechanics/narrative/image_prompt_composer.py`)**:
  - Added `_synthesize_sdxl_wardrobe_tags` and synchronized `format_npc_appearance_tags` + `compose_turn_image_prompt` with live NPC wardrobe states.
- **Omnichannel Known Wardrobe Dossier & 5-Language Parity (`web/`, `cogs/`, `mechanics/social/locales.py`)**:
  - Added `KnownWardrobeCard.jsx` (`ContactsPanel.jsx`, `AcquaintancesView.jsx`) showing co-located `Currently Wearing` badges and Fog-of-War masked presets, paired with `format_discord_known_wardrobe_value` (`cogs/contacts_routine_views.py`, `cogs/contacts.py`), 5-locale translations (`en`, `pl`, `ms`, `de`, `zh`), and rebuilt `web/dist/` production assets.

### [v3.1.0] - 2026-11-16

#### Added & Enhanced
- **Anomalous Sites Package & 36 Pacifiable Wild Sites (`mechanics/world/anomalous_sites/`, `data/anomalous_sites_catalog.json`)**:
  - Added modular `catalog.py`, `domain_rules.py`, `puzzles.py`, `harvest.py`, and `lifecycle.py` engines governing 36 pacifiable wild sites plus hostile HQ sites (`loc_cult_sanctum_hq`, `loc_clandestine_syndicate_hq`).
  - Implemented spatial loop travel checks, element-mapped ward/flare mitigation, multi-step site puzzle resolution (`resolve_anomalous_site_puzzle_step`), midnight site re-knitting (`lazy_midnight_reknit_site`), turn rollback parity, and site pacification harvesting (`complete_site_pacification`).
- **School Clubs, Rival Turf & Hidden Venue Hardening (`mechanics/social/factions.py`, `mechanics/world/locations/`)**:
  - Added school club subroom validation (`validate_major_club_subroom_action`), rival/hostile turf blocking (`check_rival_or_hostile_turf_block`), quartermaster hours gating (`validate_club_quartermaster_hours`), hidden club reveal/rollback (`reveal_hidden_club_facility`, `rollback_hidden_club_discoveries_after_turn`), HQ location healing, and expanded `data/locations_seed.json`.
- **Private Residence Access Gates, DM Grounding & Bounty Parity (`mechanics/world/locations/access_gate.py`, `mechanics/system/phone/dm_grounding.py`, `mechanics/narrative/bounty.py`)**:
  - Added NPC private residence node enforcement, phone DM grounding improvements, school club fallback bounties (`_build_school_club_fallback_bounties`), and combat/enemy/turn pipeline fixes (`mechanics/combat/`, `game_engine/turn/core.py`, `services/turn_service.py`).
- **Web, Discord & 5-Language Parity (`web/`, `cogs/`, `localization/`)**:
  - Updated `EncyclopediaSubTab.jsx` with `folklore` | `sites` | `field_log` views, `WorldMapModal.jsx`, `MerchantModal.jsx`, `api/codex_phone.py`, `cogs/contacts.py`, `cogs/adventure/faction_mixin.py`, 5-language translations (`en`, `pl`, `ms`, `de`, `zh`), and rebuilt `web/dist/` production assets.

### [v3.0.0] - 2026-11-15

#### Added & Enhanced
- **Epistemic Asymmetry Matrix Schema & Persistence (`db/epistemic.py`, `db/core.py`)**:
  - Added v55 normalized SQLite tables `epistemic_facts` and `epistemic_knowledge` with natural-key `(session_id, fact_key)` joins, living-world indexes, 10-turn snapshot rollback parity (`db/saves.py`, `db/sessions.py`), proof-artifact transitions (`downgrade_or_upgrade_proof_ref`), and strict server-side Fog-of-War filtering (`build_player_fog_of_war_summary`).
- **Deterministic Epistemic Engine & Propagation (`mechanics/social/epistemic_engine.py`, `epistemic_propagation.py`)**:
  - Added focus-weighted witness detection with mask/stealth culprit anonymization and dialogue overhearing, containment actions (hush/bribe/threaten/discretion/confide/deny/proof/leverage with +2 DC kin penalty), combat/knockout witness neutralization, 1-hop gossip propagation across time boundaries, 2+ source corroboration, Caught Lying alibi checks, rumor heat decay, Watch-role escalations, kin alerts, and server-side fencing of LLM `EpistemicSignal` outputs.
- **Off-Screen NPC Autonomy & Activity Tags (`mechanics/world/npc_autonomy.py`, `mechanics/social/activity_tags.py`, `mechanics/system/time_engine.py`)**:
  - Added deterministic off-screen NPC autonomy overrides, romance shields, boundary-tick deltas via `UnitOfWork`, venue-aware activity tags with 5-language localized labels, context swaps, telltale gating, and pair/activity join seeds.
- **Presence Cutover, Routine Overlay & Turn Reconciliation (`mechanics/world/presence_resolver.py`, `game_engine/npcs/`, `services/turn_service.py`)**:
  - Added Tier 5 presence caps, autonomy routine overlays, pair auto-joins, pre-turn witness feed alignment, Z2 epistemic filtering (`game_engine/context.py`), discreet encounter handling (`mechanics/social/discreet_encounters.py`), and atomic phone DM / TurnService reconciliation (`mechanics/system/phone/messaging.py`, `social_graph.py`).
- **Omnichannel UI, Server Fog-of-War Sanitizer & 5-Locale Parity (`api/`, `cogs/`, `web/`)**:
  - Updated `WorldOutcomeSidebar.jsx` and `KnownRoutineCard.jsx` alongside Discord embeds (`cogs/adventure/embeds.py`, `cogs/contacts_routine_views.py`), REST endpoints (`api/adventure.py`, `api/codex_phone.py`), 5-language locales (`en`, `pl`, `ms`, `de`, `zh`), and rebuilt frontend assets (`web/dist/`).

### [v2.13.0] - 2026-11-15

#### Added & Enhanced
- **Normalized Closed-World Roster & Lifecycle (`db/roster.py`, `db/roster_adapters.py`)**:
  - Added SQLite `world_roster` persistence, turn-indexed rollback snapshots, legacy roster adaptation, and atomic `seeded -> acquaintance -> promoted` progression synced with save/load slots (`db/saves.py`) and session lifecycle (`db/sessions.py`, `db/core.py`).
- **Anchor-Node Schedules & Residential Fog-of-War (`mechanics/world/anchor_schedule.py`, `mechanics/world/locations/residence_fog.py`)**:
  - Deterministic shift profiles (`day`, `evening`, `night`, `student`, `rotating`, `roaming_merchant`), rest-day rules, and `zone_residential_abstract` masking until concrete homes are unlocked by invitation, Friend-tier affinity, quest lead, tailing, family, or cohabitation.
- **Lazy Venue Seeder, Roamers & Staff-Bound Shops (`mechanics/world/venue_seeder.py`, `venue_templates.py`, `api/inventory_merchant.py`)**:
  - Seed-deterministic staff and rotating roamer population per venue, slot-fill matching, and merchant shop availability gated strictly by on-duty roster/contact staff.
- **Unified 6-Tier Presence Resolver & Doorbell Etiquette (`mechanics/world/presence_resolver.py`, `presence_preload.py`, `presence_graph.py`, `presence_doorbell.py`)**:
  - O(1)-preloaded turn resolution ordering Party -> Commitments -> Quest Pins -> Doorbell -> Active Schedules -> Crowd Flavor, eliminating travel-to-meet bypasses and N+1 waypoint queries.
- **Closed-World Turn Pipeline, 3-Step Promotion & DM Gate (`game_engine/npcs/stage_manager.py`, `cast_planner.py`, `turn/core.py`, `services/turn_service.py`)**:
  - Enforced closed-world stage plans, post-narration cast contract enforcement (`cast_contract.py`), 3-step NPC promotion, and phone DM contact gating.
- **Progressive Schedule Disclosure & Omnichannel Contacts | Acquaintances UI (`mechanics/world/routine_disclosure.py`, `api/codex_phone.py`, `cogs/contacts_routine_views.py`, `web/`)**:
  - Slot-by-slot discovery masking (`???` below affinity threshold), O(1) read-only contacts/acquaintances hydration, Discord routine embeds, React `AcquaintancesView.jsx` + `KnownRoutineCard.jsx`, and 5-language UI parity (`en`, `pl`, `ms`, `de`, `zh`).

### [v2.12.0] - 2026-11-14

#### Added & Enhanced
- **Combat Phase Submodule Extraction (`mechanics/combat/`)**:
  - Decomposed turn logic into `player_turn.py`, `player_spells.py`, `ally_turn.py`, `loadouts.py`, `enemy_turn.py`, `enemy_profiles.py`, `targeting.py`, and `post_combat.py`.
- **Boss Telegraph Sanitization & Stagger Meter (`api/adventure.py`)**:
  - Scrubbed raw `interrupt_threshold` and `accumulated_interrupt_damage` from enemy/boss payloads while computing qualitative `stagger_pct` progress bars.
- **Deterministic Crash Capture & LLM Tape Replay (`services/crash_capture.py`, `llm_client.py`)**:
  - Added ContextVar-scoped `use_llm_handler` and `record_llm_tape` plus opt-in pre-turn SQLite crash bundles with automatic local path scrubbing.
- **Cancellation-Shielded Rollback (`services/turn_service.py`)**:
  - Wrapped turn rollback in `asyncio.shield` and extended recovery to `combat_threat_ledger`, `combat_boss_telegraph`, `party_npcs`, and character `status_effects`.
- **Web, Discord & 5-Language Parity**:
  - Updated `PartyWidget.jsx`, `CharacterSheet.jsx`, `QuestLogPanel.jsx`, `StoryFeed.jsx`, and compiled production assets (`index-BAcdG7_s.js`, `index-h3KvT_y1.css`).

### [v2.11.0] - 2026-11-13

#### Added & Enhanced
- **Combat Engine Domain Decomposition (`mechanics/combat/`)**:
  - Decomposed monolithic combat core into focused submodules: `damage.py` (Fallout-style DT and reduction formulas), `precompute.py` (initiative and telegraphed enemy moves), `reconcile.py` (post-turn synchronization and rewards), `status_effects.py` (tick-based condition processing), and `types.py` (strongly typed phase models).
- **Chapter Plan & Clue Progression Engine (`mechanics/narrative/chapter_plan.py`)**:
  - Structured `ChapterPlan` schema (`models/llm_schemas.py`) driving non-linear clue discovery for Story Quests and Mystery/Social bounties.
  - 5-locale procedural clue prose with leak protection against stats, raw numbers, and system tags.
- **6-Segment Threat Clock Countdown (`mechanics/narrative/threat_clock.py`)**:
  - Tabletop doom clock ticking forward every 4 in-game hours, driving story tension and world escalation across Chapters 1–10.
  - Omnichannel UI display parity on Discord embeds and the Web UI Quest Log panel.
- **Multi-Engine Quest Agency & Dossier Expansion (`game_engine/quests.py`, `mechanics/narrative/dossier_compiler.py`)**:
  - Expanded `data/quest_engines_catalog.json` with 1,400+ lines of operational templates and forensic interview mechanics.
- **5-Language Localization Sync & Frontend Upgrades**:
  - Complete parity across English, Polish, Malay, German, and Chinese in `localization/` and `web/src/locales/`.
  - Recompiled production frontend assets (`dist/assets/index-DinMBlv-.css`, `dist/assets/index-C94Dvpsg.js`).

### [v2.10.0] - 2026-11-10

#### Added & Enhanced
- **Flow-Sensitive Static Bug Gate & Definite Assignment (`scripts/static_check.py`)**:
  - High-signal pylint crash checks paired with custom AST flow-sensitive definite-assignment analysis preventing `UnboundLocalError`, `NameError`, and import shadowing.
  - Baselined and zero-defect gate enforced across all 262 project modules (`scripts/static_baseline.json`).
- **Full-Fidelity Social & Contract Turn Snapshots (`services/turn_service.py`, `db/`)**:
  - Atomic pre/post turn snapshots for social states (`db.snapshot_session_social_state_for_turn`) and entity contracts alongside physical state.
  - Safe session resets for opening retry and character adventure start unlinking active session bindings and cleaning pact-locked items without integrity failures (`db/sessions.py`, `db/core.py`).
  - Added SQLite partial index `idx_inventory_pact_contract` on `linked_contract_key`.
- **Privacy Nudge & Spatial Access Hierarchy (`mechanics/world/locations/access_gate.py`)**:
  - Priority ranking for affiliated sibling rooms (balconies, terraces, alcoves, corners) and privacy zone fallbacks during discreet social encounters.
- **Resilient Opening Scene & Intent Generation (`game_engine/turn/generation.py`)**:
  - Defensive fallback wrappers and definite assignment scoping for starting hook contexts and scenario identifiers.
- **Clean Distribution Packaging Hardening (`scripts/package_release.py`)**:
  - Strict exclusion of local-only testmon state, test runners, simulation harnesses, and personal paths from release archives.

### [v2.9.0] - 2026-11-10

#### Added & Enhanced
- **Entity Contracts & Eldritch Covenants**:
  - Binding agreements with supernatural patrons and anomalous entities granting awakening perks in exchange for deterministic tithes, taboos, and geas restrictions (`api/contracts.py`, `cogs/adventure/views/contracts.py`, `db/contracts.py`, `mechanics/pacts/`).
  - Interactive pact negotiation UI on Discord and Web (`EntityContractsModal.jsx`).
- **Realty & Safehouse Ownership Subsystem**:
  - Property acquisition and lease engine (`api/realty.py`, `db/properties.py`, `mechanics/world/locations/realty_catalog.py`, `mechanics/world/locations/residences.py`).
  - Functional residences providing private storage, warding protection against anomalies, and discrete rendezvous venues.
- **Folklore Veil & Rural Mythological Settlements**:
  - Hidden spatial settlements and spiritual landmarks concealed behind perception and research thresholds (`mechanics/world/locations/folklore_veil.py`, `data/folklore_villages_catalog.json`).
- **Social Pacing & Conversational Deck Engine**:
  - Anti-burnout social pacing curves and structured 4-card conversational action deck (`db/social_pacing.py`, `mechanics/social/pacing.py`, `mechanics/social/deck.py`).
- **Chronicle Tapestry & Campaign History**:
  - Visual campaign timeline viewer navigating storylets, major world state shifts, and pivotal decisions (`web/src/components/Modals/ChronicleTapestryModal.jsx`, `data/campaign_storylets_catalog.json`).
- **Security & Input Sanitization Layer**:
  - Defense-in-depth sanitization preventing prompt injections, control tag spoofing (`[ITEM_JSON]`, `[GEAR_JSON]`), and malformed input vectors (`api/security.py`, `mechanics/system/input_sanitizer.py`).
- **Modular Anomalous Events Package**:
  - Replaced legacy monolithic module with modular domain package `mechanics/world/anomalous_events/`.

### [v2.8.0] - 2026-11-06

#### Added & Enhanced
- **Folklore Codex & Occult Research Engine**:
  - Structured mythical bestiary and occult lorebook (`mechanics/world/folklore_codex.py`, `data/folklore_codex.json`).
  - Interactive Encyclopedia tab in the React Web UI (`EncyclopediaSubTab.jsx`) unlocking tactical weaknesses against supernatural threats.
- **World Pulse & Background Event Simulation**:
  - Global and regional event engine (`mechanics/world/world_events/`, `data/world_events_catalog.json`, `db/world_events.py`, `api/world_events.py`).
  - Autonomous simulation of rumors, crises, scandals, and festivals with countdown timers and escalation rules.
  - Interactive Discord menu views (`cogs/adventure/views/world_pulse.py`, `world_pulse_mixin.py`) and Web UI lore feeds (`WorldPulseLoreSubTab.jsx`).
- **Multi-Engine Quest Architecture & Forensic Dossiers**:
  - Operational quest engines (Investigation, Bounty, Social Infiltration, Survival) in `mechanics/narrative/quest_engines.py` and `data/quest_engines_catalog.json`.
  - Structured suspect profiling, motive tracking, and clue verification in relational tables (`mechanics/narrative/dossier_compiler.py`, `db/dossiers.py`).
  - Campaign Spine framework coordinating story arcs across procedural chapters (`mechanics/narrative/campaign_spine.py`).
- **Awakened Resonance & Combat Overdrive**:
  - Elemental attunement, combat stances, and tiered spell overcharging (`mechanics/combat/awakened_resonance.py`, `mechanics/combat/spells/awakened_kits.py`).
- **Origin Modes & Specialized Roster Tags**:
  - Character origin trajectories, starting affiliations, and dialogue predispositions (`mechanics/social/origin_mode.py`, `mechanics/social/roster_tags.py`).
- **Procedural Anomaly Engine Expansion**:
  - Procedural spatial rifts and reality-warping hazards (`mechanics/world/anomaly_engine.py`, `data/anomaly_procedural_pools.json`).
- **Memory Tokenization & Context Budgeting**:
  - Token-aware compaction and sliding-window memory digests (`mechanics/system/memory/tokenization.py`).
- **Web UI Enhancements & Theme System**:
  - Refactored ActionPanel, QuestLogPanel, CodexPanel, and EmbarkationModal.
  - Custom vector favicons and expanded theme options.

### [v2.7.0] - 2026-10-28

#### Added & Enhanced
- **Cast Contract Authority & Protagonist Title Guardrails**:
  - Enforced rigid cast presence validation across `TurnService` and `CastPlanner`.
  - Guaranteed zero collision between protagonist titles/epithets and NPC presence in narrative dialogue.
- **Dynamic Scenery, Weather & Atmospheric Lighting Injection**:
  - Dynamic daylight, weather, and ambient light rendering injected into narrative generation and UI.
  - Pacing-safe ambient anchoring connecting scene generation with physical world state.
- **Investigatory Action Spatial Immunity**:
  - Examination and search actions maintain complete spatial continuity without triggering waypoint transitions or travel penalties.
- **Romance Intent Dedicated Choice Auto-Injection**:
  - Automatic injection of critical romantic milestone choices at high affinity thresholds without overriding player agency.
- **Culture-Aware Genealogy & Directory Sibling Extraction**:
  - Culture-specific surname inheritance and family tree consistency across Japanese, Canid, Felid, and standard rosters.
- **Household Concurrency & Foreign Key Resilience**:
  - Race-condition resilience during concurrent household table creation and cascade deletion.
- **Clean Headless Release & Zero Privacy Leaks**:
  - Test suites, test runners, and dev configurations untracked from git for lean production release.
  - Zero personal path tokens, local directory references, or machine usernames across the repository.

### [v2.6.0] - 2026-10-27

#### Added & Enhanced
- **Five Normalized World Models Cutover (`tests/test_five_normalized_models_cutover.py`)**:
  - **Model 1: Household & Genealogy (`households` table)**: Structured household units with mother/father matrices, sibling links, maiden names, and occupation profiles.
  - **Model 2: Intimacy Ledger (`intimate_events` table)**: Transactional intimacy history tracking timestamps, consent, and memory anchors with zero prose stat leakage.
  - **Model 3: Social & Relationship Graph (`social_persons`, `social_ties`, `npc_ties`)**: Multi-edge relationship network resolving partners, secret affairs, rivalries, and mentorships.
  - **Model 4: Commitments & Dynamic Schedules (`commitments` table)**: Persistent appointments, rendezvous arrival verification, and stale cleanup.
  - **Model 5: Actor Physical State & Garments (`physical_state_json`)**: 6-slot garment layers, stamina, fatigue, excitement meters, and posture tracking.
- **Anomalous Incursions & Reality Distortion Mechanics**:
  - Anomalous gear, weapons, and accessories with reality distortion multipliers (`mechanics/combat/items/anomalous_gear.py`).
  - Spatially bounded anomalous incursions, extraction gates, and story arc bounties with confiscation merchant protocols (`mechanics/world/anomalous_events.py`).
  - Specialized anomalous tags and covert agent roster resolution (`mechanics/social/agent_roster.py`).
- **Stealth Escalation & Infiltration System (`mechanics/stealth/escalation.py`)**:
  - Dynamic AI awareness shifts, patrol reinforcements, search pattern expansions, and combat escalation.
  - Deterministic Monte Carlo stealth fuzz simulator (`tests/simulators/stealth/`, `scripts/simulate_stealth.py`).
- **Town & Campus Rosters, Part-Time Shifts & Discreet Encounters**:
  - Comprehensive town resident schedules and facility presence (`mechanics/social/town_roster.py`).
  - Student and worker part-time shifts with curfew cutoffs and conflict resolution.
  - Discreet encounter mechanics resolving secret affair discovery, witness rumors, and emotional confrontations.
- **Web SPA Omnichannel Modernization**:
  - **Contacts Panel (`web/src/components/Sidebar/ContactsPanel.jsx`)**: Filterable directory with live search, tier badges, and phone shortcuts.
  - **Theme Switcher (`web/src/components/Common/ThemeSwitcher.jsx`, `web/src/theme/`)**: Instant visual palette switching (dark, parchment fantasy, sci-fi).
  - **Game Menu & Anchored Popovers (`AnchoredPopover.jsx`, `GameMenu.jsx`)**: Clean navigation and quick belt hotbars.
  - Full 5-language localization alignment across all new components (`web/src/locales/`).
- **Parallel Test Hardening & Concurrency Isolation**:
  - Resolved foreign key constraint race condition in `tests/test_household_concurrency.py` by ensuring dependent contacts are unlinked before household deletions.
  - Eliminated variable shadowing of `session_id` in `can_trigger_romantic_confession` (`mechanics/social/relationships.py`).
  - Culture-aware East Asian surname-first extraction in `tests/test_school_social_systems_integration.py`.

### [v2.5.0] - 2026-10-23

#### Added & Enhanced
- **Deterministic State Engine Architecture (Phases 1–5)**:
  - **Phase 1: Cast & Dialogue Authority (`game_engine/npcs/cast_planner.py`)**: `CastPlanner` deterministically arbitrates scene attendance, active dialogue partners, bystanders, and departures. Dialogue exits immediately drop conversational state across all present NPCs, preventing phantom responses.
  - **Phase 2: Physical & Intimacy Milestones (`game_engine/state/reducers.py`, `mechanics/social/`)**: Metaphor Guard ensures metaphorical expressions (*"kiss of death"*, *"penetrate armor"*) never trigger physical milestones. Enforces directional inversion, check failure gates, and strict spectator target isolation.
  - **Phase 3: Vitals, Currency & Economy (`game_engine/state/core.py`, `mechanics/combat/`)**: Ungrounded items invented by the LLM in narrative outcomes are automatically intercepted and rejected. Merchant transactions, item durability, encumbrance limits, and gold balances are strictly code-authorized.
  - **Phase 4: Spatial Movement & Pathfinding (`mechanics/world/locations/pathfinding.py`)**: Multi-edge Dijkstra/BFS shortest-path traversal across SQLite world edges with 3-tier canonical hierarchy (`Zone ➔ Facility ➔ Room`), access key/lockpicking gates, fog of war, combat flee displacement, and transit fare gating.
  - **Phase 5: Quests & Story Progression (`game_engine/quests.py`)**: Deterministic pre-turn quest progression, clue deduplication, suspect evidence extraction upon defeat, and two-phase climax waypoint discovery.
- **Stealth & Infiltration Mechanics Package (`mechanics/stealth/`)**:
  - **4-Stage Alert Tracker**: Models escalation through `UNAWARE` (0–25), `SUSPICIOUS` (26–60), `SEARCHING` (61–99), and `DETECTED` (100) with natural decay over unobserved turns.
  - **Acoustic & Environmental Modifiers**: Computes armor noise penalties, companion noise drag, action noise, and ambient lighting modifiers.
  - **Opposed Perception Checks**: Resolves opposed stealth checks deterministically against NPC perception and provides truth directives bounding narrative prose.
  - **Stealth Stance Toggle**: Allows players to enter or break stealth stances dynamically during exploration.
- **Tactical Action Dock & Quick Belt Hotbar (`web/src/components/`)**:
  - **Tactical Action Dock (`TacticalActionDock.jsx`)**: Persistent sidebar dock featuring one-click stealth toggles, combat target selectors, quick phone access, and modal openers.
  - **Quick Belt Popover (`QuickBeltPopover.jsx`)**: Instant-access popover displaying belt potions, remedies, snacks, and consumables for immediate one-click usage.
  - **Give Gift Modal (`GiveGiftModal.jsx`)**: Contextual gift-giving interface filtering player inventory items with immediate affinity calculation and NPC preference tracking.
  - **Time Skip Modal (`TimeSkipModal.jsx`)**: Direct time advancement interface allowing players to wait or rest while triggering appropriate world schedule migrations.
- **CI Concurrency Hardening & xdist Database Isolation**:
  - Isolated worker SQLite databases at process import time in `tests/conftest.py` via `PYTEST_XDIST_WORKER`, ensuring complete database separation during the collection phase.
  - Removed top-level unconditional `db.init_db()` from `server.py` (initialization is safely handled by FastAPI's startup lifespan).
  - Configured `PRAGMA busy_timeout = 30000` immediately upon connection in `db/core.py` and converted migration tracking to `INSERT OR IGNORE INTO schema_migrations`.
  - Re-exported `generate_faction_bounty_board` in `game_engine/core.py` to satisfy AST codebase contracts.

### [v2.4.0] - 2026-10-21

#### Added & Enhanced
- **SDXL Scene Image Generation & Local Media Persistence (mechanics/media/, services/image_service.py, pi/)**:
  - Local-first SDXL scene rendering engine synthesizing environment, lighting, character framing, and artistic atmosphere tokens directly from narrative prose.
  - Negative prompt conditioning and aesthetic genre presets eliminating visual artifacts.
  - Local disk persistence with content-hash deduplication and high-performance static asset streaming (/api/media/{hash}.png).
  - In-game Smartphone photo vault and media gallery integration with persistent captions.
- **Pre-Turn Stage Manager & Living Scene NPC Presence Arbitration (mechanics/world/stage_manager.py, game_engine/turn/)**:
  - Deterministic living scene orchestrator tracking NPC spatial presence (*Present in Scene*, *Nearby in Facility*, *Off-Site*).
  - Dynamic arrival and departure arbitration preventing phantom dialogue from distant characters.
  - Ambient crowd separation isolating transient background murmurs from persistent codex and directory characters.
- **World Routine & Dynamic NPC Schedules Engine (mechanics/world/schedules.py, mechanics/world/locations/)**:
  - Time-of-day activity matrices cycling characters through 8 distinct daily routine phases.
  - Behavioral scheduling reflecting character club, grade, role, and personality disposition.
  - Proactive rendezvous tracking allowing NPCs to travel and arrive on schedule for player appointments.
- **Spatial Graph Architecture, Dijkstra Navigation & Access Gates (mechanics/world/locations/spatial_graph.py, mechanics/world/locations/movement.py)**:
  - Formally modeled bidirectional spatial graph with Dijkstra shortest-path pathfinding and travel distance calculations.
  - Sub-facility waypoint preservation maintaining granular 3-tier precision (*Zone ➔ Facility ➔ Sub-Facility*).
  - Access control gates restricting unauthorized passage into private staff offices or restricted campus facilities.
- **Commitments, Promises & Scheduled Rendezvous Engine (mechanics/system/commitments_engine.py)**:
  - Centralized commitments ledger tracking player promises, deadlines, and social rendezvous across SQLite tables.
  - Multi-state lifecycle tracking (scheduled, 
eminder_sent, rrived, ulfilled, roken, xpired) with dynamic social consequences.
- **Intimacy Ledger & Normalized Relationship Graph (mechanics/social/relationship_graph.py, mechanics/social/persona/intimacy/ledger.py)**:
  - Physical intimacy ledger tracking intimate milestones and disclosure gating with immutable physical safeguard invariants.
  - Normalized relationship graph (social_ties, social_persons) tracking directed and mutual ties (dating, affairs, friendships, rivalries).
  - Automatic write-through materialization to legacy relations dictionaries for full web UI backward compatibility.
- **5-Language Internationalization Expansion (localization/, web/src/locales/)**:
  - Comprehensive 5-language localization across backend and frontend: English (n), Polish (pl), Malay (ms), German (de), and Simplified Chinese (zh).
  - Localized item lemmas, unicode icons, combat actions, dialogue intents, and UI interface strings.
- **Anti-Hallucination Pronoun Consistency & Deterministic Turn Pipeline (game_engine/pronoun_resolver.py, game_engine/turn/narration.py)**:
  - Multi-tier pronoun resolver eliminating gender drift in multi-character scenes.
  - Deterministic Turn Narration pipeline decoupling state calculation from creative prose.

### [v2.3.0] - 2026-10-13

#### Added & Enhanced
- **Multi-Language & Internationalization Subsystem (`localization/`, `web/src/locales/`, `web/src/i18n.js`)**:
  - Trilingual core support across Python backend and React frontend: English (`en`), Polish (`pl`), and Malay (`ms`).
  - Affix translations and canonicalization (`translate_affix`, `canonicalize_affix`) for equipment and combat modifiers.
  - Localized item lemmas and unicode icon resolvers (`get_item_icon`).
  - Localized intent recognizers, conversation exit phrasing, and movement prefixes.
  - React frontend `i18next` integration with dedicated `LanguageSwitcher.jsx` component and settings persistence.
- **NPC Identity, Gender & Pronoun Consistency Engine (`game_engine/keywords.py`, `game_engine/prompts.py`, `llm_client.py`)**:
  - Post-generation pronoun sanitizer (`sanitize_npc_pronoun_consistency`) matching narrative text against registered NPC directory records.
  - Explicit prompt directives (`MANDATORY GENDER & PRONOUN CANON`) preventing gender drift and pronoun hallucinations across turns.
  - Context formatters (`_describe_tracked_entity`, `format_persona_summary`) explicitly formatting pronouns (`he/him`, `she/her`).
- **Combat Stance & Affinity Mechanics Synergy (`mechanics/social/relationships.py`, `cogs/contacts.py`)**:
  - Deterministic 0-300 affinity scale milestones (*Stranger*, *Acquaintance*, *Friend*, *Close Friend*, *Confidant*).
  - Scaled companion recruitment costs and tactical cooperation based on affinity standing.
  - Combat stance mechanics synchronized with affinity tiers and martial roles.
- **Sub-Facility Waypoint Preservation & Multi-Occupant Roster (`mechanics/world/locations/movement.py`, `db/world.py`)**:
  - Hierarchical waypoint retention preserving complete navigation paths (*Zone ➔ Facility ➔ Sub-Facility*) across movement reconciliations.
  - Multi-occupant facility roster allowing multiple distinct NPCs to inhabit shared sub-locations without record collisions.
  - School directory and lorebook schema gender parity synchronization.
- **Modern Web Application Enhancements & Internationalization (`web/src/`)**:
  - Responsive language switcher component in top navigation and Settings modal.
  - Settings Modal and Saves Modal updated with localized strings and responsive drawers.
  - Fresh production bundle built in `web/dist/`.
- **Automated Contract Test Suites (`tests/`)**:
  - Added `test_localization_mechanics.py`, `test_npc_gender_and_pronoun_consistency.py`, `test_affinity_and_combat_stance.py`, and `test_subfacility_waypoint_preservation.py`.

### [v2.2.0] - 2026-10-12

#### Added & Enhanced
- **Deterministic Affinity Engine (`mechanics/social/affinity_engine.py`)**:
  - Algorithmic relationship tier progression, disposition shifts, and social consequence safeguards.
- **In-Game Smartphone Narrative Bridge (`mechanics/system/phone/`)**:
  - Narrative memory grounding for text messaging (`dm_grounding.py`), player-initiated DMs (`player_dm.py`), and media captions (`media_captions.py`).
- **Engine Runtime Auditor & Matching Architecture (`game_engine/auditor.py`, `matching.py`)**:
  - Automated state consistency audits, choice validation, fuzzy entity matching, and collective entity isolation.
- **Arsenal & Apparel Expansion (`mechanics/combat/items/`)**:
  - Over 2,000 lines of specialized weapons across genres (`weapons.py`), expanded clothing (`clothing.py`), and scenario consumables (`genres.json`).
- **Nuanced Intimacy & Affection Dynamics (`mechanics/social/persona/intimacy/`)**:
  - Dynamic excitement tracking (`intimate_excitement.py`), sensory narrative fidelity, and emotional boundary progression.
- **Modern Web SPA Overhaul (`web/src/`)**:
  - Turn outcome breakdown panel (`TurnOutcomePanel.jsx`), redesigned codex (`CodexPanel.jsx`), character sheet inspection, and bundled assets.
- **Simulation Harness & Test Suites (`scripts/`, `tests/simulators/`)**:
  - Automated gameplay simulators for combat, narrative, navigation, and social interactions with 20+ new contract tests.

### [v2.1.0] - 2026-10-04

#### Added & Enhanced
- **Mechanics Domain Restructuring (Phase 2)**:
  - Modularized domain systems from flat directory into organized sub-packages: `mechanics/combat/`, `mechanics/narrative/`, `mechanics/social/`, `mechanics/system/`, and `mechanics/world/`.
- **Unified Web Frontend Architecture (Phase 3)**:
  - Unified React frontend sources, configs, and production assets under `web/` (`web/src/`, `web/dist/`).
  - Integrated zero-configuration native FastAPI static asset serving.
- **Root Declutter (Phase 1)**:
  - Reorganized project root, relocating tunnels and background utilities to `bin/tunnel.py`.
- **Distribution & Packaging Hardening**:
  - Excluded asset and development artifacts from clean distribution archives (`scripts/package_release.py`).
  - Enforced strict privacy safeguards with automated personal information scanning.

### [v2.0.0] - 2026-09-30

#### Major Overhaul & Architecture Modernization
- **Modern Modular Architecture (Waves 1–9)**:
  - Deconstructed monolithic engine into modular packages: `api/` (modular FastAPI controllers), `services/` (`turn_service.py`), `game_engine/state/`, `game_engine/turn/`, `db/` (`core.py`, `social.py`, `world.py`, `inventory.py`, `characters.py`), and `models/` (`llm_schemas.py`, `trackers.py`).
  - Added token memory budgeting and vector compaction in `mechanics/memory/`.
- **Modern React Web Application (`frontend/src/`)**:
  - Full single-page React frontend featuring Tactical Battle Deck (`ActionPanel.jsx`), interactive Story Feed (`StoryFeed.jsx`), live Party Widget (`PartyWidget.jsx`), in-game Smartphone Modal (`PhoneModal.jsx`), and Codex & Quest Log (`CodexPanel.jsx`, `QuestLogPanel.jsx`).
- **Thematic Starting Gear Generation**:
  - Starter equipment dynamically generated to match chosen character class, race, and scenario setting.
- **Intimacy Schema Modernization**:
  - Fully excised legacy binary virginity fields from schemas in favor of the unified 3-track intimate experience system (Vaginal, Oral, Manual) in `mechanics/persona.py`.
- **Automated Test Suite Hardening**:
  - Modernized with `pytest.ini`, centralized fixtures in `tests/conftest.py`, and architectural contract verification tests.

### [v1.8.1] - 2026-09-16

#### Added & Enhanced
- **Dynamic Narrative Paragraph Quotas (`game_engine/turn.py`)**:
  - Implemented `get_narrative_requirements(verbosity, dialogue_mode)` providing dynamic per-turn constraints (`concise`, `direct`, `normal`, `vivid`, `shakespearean`) with `STRICTLY FORBIDDEN` negative constraints.
- **Two-Way Spoken Dialogue Mandate (`game_engine/core.py`)**:
  - Rewrote `DIALOGUE_INSTRUCTIONS` across all modes (`balanced`, `adaptive`, `rich`, `minimal`, `off`) to guarantee both characters participate in dialogue and eliminate one-sided exposition.
- **Style & Dialogue Supremacy Framing (`game_engine/context.py`, `llm_client.py`)**:
  - Stripped hardcoded vivid/paragraph requirements from `OUTCOME_SCHEMA`, `SCENE_SCHEMA`, and `SYSTEM_PROMPT`.
  - Added `STRICT SUPREMACY` header and footer framing in `_style_block()`.

#### Fixed & Hardened
- **Equipment Archetype Heuristics (`mechanics/equipment/metadata.py`)**:
  - Refactored `get_equipment_metadata()` with slot-aware keyword matching for Gloves, Shoes, Headwear, Accessories, and Shields, preventing erroneous fallback to `"sword"`.
- **Adventure Loadout Gear Application (`db/inventory.py`, `db/characters.py`)**:
  - Refined `is_combat_armor` predicate to exclude non-armor slots and non-armor item types, ensuring seamless starting gear equipping across all classes.
  - Added comprehensive test suites: `test_verbosity_and_dialogue_overhaul.py` and template class adventure loadout test suite.

### [v1.8.0] - 2026-09-15

#### Added
- **Modular Item & Equipment Architecture (`mechanics/items/`)**:
  - Subsystems modularized: weapons, armors, clothing, shields, accessories, consumables, tags.
  - Fallout: New Vegas style Damage Threshold (DT) and Damage Resistance (DR) mechanics.
  - Dedicated Clothing Slot ("Top") separate from combat body armor.
  - Weapons as tactical damage multipliers and stat scalers.
  - Dual-wielding weapon mechanics and versatile weapon handling.
  - Dynamically generated starter weapons and scenario loadouts.
- **Modular Magic & Spells Architecture (`mechanics/spells/`)**:
  - Dedicated package with elemental tags, spell taxonomy, MP cost scaling, and class kits.
- **5-Tier Enemy Hierarchy & Telegraphed Moves (`mechanics/combat/`, `enemies.py`)**:
  - 5-tier ladder: Minion, Standard, Elite, Champion, Boss.
  - Telegraphed moves (charging, casting, defending, swarming) and tactical responses (Defensive Guard, Diplomacy Taunt, Weakness Exploit, Evade/Flee).
  - Affixes: Volatile, Phasing, Ethereal, Incorporeal, morale routing.
- **Backend SQLite WAL Mode & Indexing**:
  - Added critical database indexes and enabled Write-Ahead Logging (WAL) mode.
- **Persistent Merchant Inventory (`mechanics/merchant.py`)**:
  - Persistent store stocks with timer-based restocks.

#### Fixed & Polished
- **Web API Endpoint Crashes (`server.py`)**:
  - Fixed NONE stat crashes and missing character action keys in choice_index and custom action paths.
  - Restored party tuple formatting and XP awards in turn resolution.
- **NSFW LLM Startup Probing**:
  - Validates both primary and NSFW LLM endpoints on bot launch.
- **Contact Command UI Error**:
  - Fixed command syntax error in contacts view.

### [v1.7.0] - 2026-09-06

#### Added
- **Action Intent Engine Expansion (`mechanics/intent.py`)**:
  - 8 new intent categories and fast-pathing execution in `game_engine.py`.
  - Gift consumption and affection milestone memories.
- **Model Reasoning Safeguards (`llm_client.py`, `bot.py`)**:
  - Minimum 3,500 token buffer in `call_llm_json` preventing truncated JSON.
  - Startup model capability probing and alert banners.
  - 4096 token limit for story quest generation.
- **Quest UI Overhaul (`cogs/adventure.py`)**:
  - Distinct Main Story Quest and Bounty Board interactive buttons.
  - Decluttered expandable bounty cards.
- **Campus Map Expansion (`data/locations_seed.json`)**:
  - Sports Complex, Arts Wing, Tech Laboratories, Rooftop Garden.

#### Changed / Refactored
- **Contact Profile Decluttering (`cogs/contacts.py`)**:
  - Streamlined primary profile view cards.
- **Unified Item Tagging Taxonomy**:
  - Standardized item tagging taxonomy across scenarios.

#### Fixed & Polished
- **Intimate Experience & Virginity Synchronization (`mechanics/persona.py`)**:
  - Single-source-of-truth priority preventing profile desync.
- **Canonical Family Member Locking**:
  - Locked family records on creation to prevent hallucinated relatives.
- **Romance Bleed Guard**:
  - Prevented platonic characters from unintentionally flipping to romantic status.
- **Beastfolk Subspecies Appearance**:
  - Scaled beastfolk correctly receive scale descriptions instead of fur.

### [v1.6.0] - 2026-09-01

#### Added
- **Time, Day/Night Cycle & Fatigue System (`mechanics/time_engine.py`)**:
  - Minute-by-minute persistent time, 8 time phases, dynamic time-of-day badges.
  - Sleep/Rest actions, cumulative fatigue debuffs, and full HP/MP recovery.
- **Smartphone & Texting System (`mechanics/phone.py`, `waypoints.py`)**:
  - `/phone` texting interface, appointment scheduling, rendezvous waypoints.
  - Cross-zone companion mobility (`mechanics/mobility.py`).
- **Unified Intent Classification Engine (`mechanics/intent.py`)**:
  - Eliminates false-positive combat triggers during peaceful roleplay.
- **3-Track Experience & Act Preferences Overhaul (`mechanics/persona.py`)**:
  - 3 independent tracks (Vaginal, Oral, Manual), symmetrical act preferences, proactive NPC initiation.
- **Genealogy & Family Line Tracker (`mechanics/genealogy.py`)**:
  - Dynamic generational family relationships.

#### Changed / Refactored
- **Paginated Contact Profile Embeds (`cogs/contacts.py`)**:
  - Dropdown tabs: Overview, Combat Sheet, Persona, Intimate Profile.
- **Social & Date Dialogue Pacing (`game_engine.py`)**:
  - Natural romantic and social dialogue without forced combat triggers.

#### Fixed & Polished
- **Companion & Location Persistence (`mechanics/locations.py`)**:
  - Fixed interior sub-location persistence.
- **Intimate Attribute Disclosure Guard**:
  - Protected intimate attributes behind Info Disclosure Level >= 3.

### [v1.5.2] - 2026-08-20

#### Added
- **Procedural Multi-Pattern Biome Engine (`namegen.py`, `mechanics/locations.py`)**:
  - Procedural generators for fantasy biomes with varied patterns.
- **"Failing Forward" Dramatic Resolution (`game_engine.py`)**:
  - Failed skill checks escalate complications rather than halting gameplay.
- **Success Percentage Toggle (`cogs/settings.py`)**:
  - `/settings percentages` command to show/hide raw success percentages.
- **Dynamic Map UI Badges (`cogs/adventure.py`)**:
  - Zone badges and quest markers on travel menus.

#### Changed / Refactored
- **Location & Scene Decoupling**:
  - Decoupled physical locations from decorative scene titles.
- **Gender-Specific Starter Equipment**:
  - Gender separation on starter gear templates.

#### Fixed & Cleaned Up
- **Intimate Profile Privacy**:
  - Fixed premature visibility of intimate attributes.
- **Combat Victory/Defeat Formatting**:
  - Cleaned up embed newlines.
- **Legacy Code Removal**:
  - Removed obsolete quest update helpers and regex blocks.

### [v1.5.1] - 2026-08-14

#### Added
- **Tactical Combat & Companions (`mechanics/combat.py`, `cogs/adventure.py`)**:
  - Companion AI, multi-target engagement, Combat/Turn Summary embeds, 7 tactical choices.
- **Adventure Starting Loadouts (`cogs/character.py`, `cogs/adventure.py`)**:
  - Decoupled class/equipment from character creation to adventure start.
- **Dual-Model Utility Architecture (`config.py`, `llm_client.py`)**:
  - `LLM_UTILITY_MODEL` for background tasks.
- **Quest Item Auto-Success**:
  - Automatic skill check bypass when holding relevant quest items.
- **Dedicated Factions System (`cogs/factions.py`)**:
  - Standalone factions cog with `/factions list` and `/factions detail`.
- **Dynamic Intimate Profiles (`mechanics/persona.py`)**:
  - ~30-item pools for sensitive spots and turn-ons.

#### Changed / Refactored
- **Persona Module Consolidation**:
  - Unified appearance, traits, mannerisms into a single module.
- **Traits & Preferences Separation**:
  - Distinct Traits (max 3) and Preferences (max 3).
- **Real-Time Settings Application**:
  - `/settings` changes apply immediately to active sessions.
- **Adventure Reset Flow**:
  - Starting a new adventure cleanly resets stats, conditions, and starting gear.

#### Fixed & Cleaned Up
- **Combat Clue Suppression**:
  - Disabled investigation clues during active combat turns.
- **Combat Narrative Immersion**:
  - Stripped raw HP digits from narrative prose.
- **Status Effect Sanitization**:
  - Capped status effects to concise 1-2 word descriptors.
- **Removed Obsolete Systems**:
  - Deprecated world_events and relic_collection code.

### [v1.4.0] - 2026-08-05

#### Added
- **Quest Log & Bounty Board (`db.py`, `cogs/adventure.py`)**:
  - Interactive `/quest` and `/bounty` commands with objectives and rewards.
- **10-Chapter Procedural Campaign System (`game_engine.py`)**:
  - Structured 10-chapter campaign progression.
- **Physical Appearance Expansion (`mechanics/appearance.py`)**:
  - Expanded physical appearance attributes and gender visibility.

#### Changed & Fixed
- **Structured Schema Quest Updates**:
  - Moved quest updates directly into JSON OUTCOME_SCHEMA.
- **Discord UI Interaction Timeouts**:
  - Added instant `interaction.response.defer()` calls.
- **SSL Certificate Configuration**:
  - Configured certifi CA bundle and unverified SSL context fallback.

### [v1.3.0] - 2026-08-03

#### Added
- **Dynamic NSFW Model Routing**:
  - Dedicated `NSFW_LLM_MODEL` / `NSFW_LLM_API_KEY` environment variables.
- **LLM Fallback Cascade & Timeout Controls**:
  - Multi-model fallback chains with per-attempt timeout management.
- **Opening Narrative Fallback Guardrail**:
  - Embedded SCENE_SCHEMA in initial prompts to prevent blank scenes.

### [v1.2.0] - 2026-08-03

#### Added
- **Location Tree & Dynamic Discovery**:
  - Tiered location navigation, fast travel dropdowns, dynamic location context.
- **Developer Debug Suite**:
  - `/debug` command with stat overrides and success modifiers.
- **Character Roster Expansion**:
  - Increased character slot limit from 3 to 6.

### [v1.1.0] - 2026-08-01

#### Added & Fixed
- **LLM Robustness & Concurrency Control**:
  - Rate-limiting semaphores, 120s timeouts, json_repair fallback extractors.
- **Narrative Length Balancing**:
  - Rebalanced turn narrative lengths between outcome and scene.
- **Active Session State Fix**:
  - Fixed active character session persistence bug on bot restart.

### [v1.0.0] - 2026-07-25

#### Added
- **Core RPG Engine**:
  - Discord bot framework (`bot.py`), SQLite schema (`db.py`), LLM client (`llm_client.py`), and turn resolution engine (`game_engine.py`).
- **Web Application Interface**:
  - FastAPI server (`server.py`), Single-page Web UI (`web/index.html`, `web/app.js`, `web/styles.css`), and Web Speech TTS audio engine (`web/audio.js`).
