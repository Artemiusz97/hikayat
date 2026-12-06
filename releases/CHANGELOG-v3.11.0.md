# Hikayat Release Changelog — v3.11.0

**Release Date:** 2026-12-06  
**Type:** Minor Release — Final Dual-Channel (Discord + Web) Milestone  
**Milestone:** Optional Objectives Self-Healing & Role Badges, Sakura/Christmas Themes & Ambient Particles, Character Creator Redesign with Selectable Teen Age Group, and Cast/Dialogue Continuity Hardening

---

## 🌟 Overview

Hikayat **v3.11.0** marks the final dual-channel (**Discord Bot + React Web SPA**) milestone prior to branching **v4.0.0** as a Web-only experience. This release introduces a dedicated Optional Objectives validation and self-healing engine across all 5 languages, expands the Web UI with `Sakura` and `Christmas` themes plus an ambient canvas particle overlay, streamlines Character Creation with derived combat/vital previews and selectable Teen age-group support outside school-locked scenarios, and hardens cast stage-role continuity, dialogue focal labels, choice sanitization, and Windows launcher scripts.

---

## 🚀 Key Enhancements & Fixes

### 1. Optional Objectives Quality, Synthesis & Self-Healing Engine (`mechanics/narrative/quests/`, `content/`, `game_engine/`, `web/`, `cogs/`, `localization/`)
- **Optional Objectives Validation & Repair (`mechanics/narrative/quests/optional_objectives.py`, `chapter_plan.py`, `dossier_compiler.py`, `models/llm_schemas.py`)**: Added 5-locale optional-objective concreteness checks, anti-meta leak linting (`[ITEM_JSON]`/`[GEAR_JSON]`/`[SPELLBOOK_JSON]` and raw stat/placeholder guards), room/cast disjointness healing, focused `OptionalSpecsEnvelope` utility-LLM repair, and write-path self-healing of corrupted optional leads.
- **Storylet Templates & Effect Role Badges (`content/json/narrative/campaign_storylets.json`, `quest_engines.py`, `game_engine/quests/quest_lifecycle.py`, `mechanics/world/waypoints/choices.py`, `web/src/components/Sidebar/quests/QuestObjectivesSection.jsx`, `cogs/adventure/embeds/quests.py`, 5-locale Python & Web dictionaries)**: Added `optional_templates_by_bucket` catalog templates and surfaced clear mechanical payoff labels (`Eases Climax`, `Skips Outer Stage`, `Rival Deal`, `Crisis Triage`) across both Web Quest Objectives and Discord quest embeds.

### 2. Web Theme Overhaul & Ambient Particle Overlay (`web/src/theme/`, `web/src/components/Common/ThemeParticlesOverlay.jsx`, `web/src/index.css`, `web/src/App.jsx`)
- **New `Sakura` (`🌸`) & `Christmas` (`🎄`) Themes & OKLCH Refinement (`web/src/theme/themes.js`, `ThemeProvider.jsx`, `web/src/locales/*.json`)**: Replaced `Frutiger Aero` with `Sakura` and `Christmas` themes, refined OKLCH dark/light surface palettes and accent gradients, and synced theme keys across all 5 Web locales.
- **DPR-Aware Ambient Canvas Particles (`web/src/components/Common/ThemeParticlesOverlay.jsx`)**: Added perimeter-weighted ambient canvas particle rendering (`snow`, `sakura`, `midas`) honoring `prefers-reduced-motion` and responsive desktop/mobile density caps.

### 3. Character Creator Redesign & Selectable Teen Age Group (`web/src/components/Modals/CharacterCreatorModal.jsx`, `mechanics/characters/rosters/`, `api/routes/auth_characters.py`, `cogs/character.py`)
- **Streamlined Character Creator & Vital Previews (`web/src/components/Modals/CharacterCreatorModal.jsx`, 5-locale JSONs)**: Refreshed the Character Creation modal layout with compact derived attribute previews (`Attack`, `Magic`, `Accuracy`, `Evasion`, `Crit`, `XP Gain`).
- **Selectable Teen Age Group (`mechanics/characters/rosters/roster_tags.py`, `origin_mode.py`, `api/routes/auth_characters.py`, `cogs/character.py`)**: Added `PLAYER_SELECTABLE_AGE_GROUPS` so players can explicitly select `teen` during character creation outside school-locked scenarios while preserving scenario age-locking invariants.

### 4. Cast Continuity, Dialogue Focal Points, Choice/Intent & Windows Launcher Hardening (`game_engine/`, `mechanics/`, `services/`, `api/`, `cogs/`, `localization/`, `launchers/`)
- **Cast Stage Roles & Dialogue Focal Persistence (`game_engine/npcs/cast_planner.py`, `game_engine/turn/pre_turn.py`, `game_engine/turn/post_turn.py`, `api/routes/adventure/enrichment.py`, `cogs/adventure/embeds/party.py`, `localization/`)**: Synchronized stage-role/attention-ring transitions (`ring_1_primary` / `ring_1_partner`), added localized `Talking with {names}` dialogue focal-point tracking, and tightened `actor_card.py` / `prompt_builder.py` / `intent.py` cues.
- **Choice Sanitization & Parser Resilience (`game_engine/choices_cleaner/pipeline.py`, `llm_client/parsing.py`, `services/turn/resolve.py`)**: Added `_strip_leading_choice_stat_prefix()` normalization and parsing guards so cleaned choices and turn outcomes stay consistent across models.
- **Direct Virtualenv Batch Launchers (`run_web.bat`, `launchers/run_web_share.bat`, `launchers/run_web_tailscale.bat`)**: Updated Windows launchers to verify and invoke `venv\Scripts\python.exe` directly with clear setup diagnostics.
- **UoW `contextvars` Scope Isolation & Background Task Safety (`db/core/connection.py`, `mechanics/narrative/quests/chapter_plan.py`, `optional_objectives.py`)**: Guarded `_uow_conn_var` with thread-local liveness tracking (`_uow_scope_var`), added safety rollback checks on pooled connection release, and launched background quest tasks with detached `contextvars.Context()` instances to prevent cross-thread pooled SQLite connection reuse/deadlocks.

---

## 📦 Distribution Packages
- **Clean Production Archive**: `releases/hikayat-v3.11.0-clean.zip` (Zero tests, zero icon assets, zero generated images, zero user fonts, zero `.exe` binaries, zero databases, zero secrets or personal path leaks).
- **Full Development Backup**: Branches `release/v3.11.0` & `backup/v3.11.0` and Tag `v3.11.0-full` (alongside local full test/dev backup archive `data/backups/hikayat-v3.11.0-tests-backup.zip`). This release serves as the preserved final dual-channel (**Discord + Web**) baseline prior to the **v4.0.0** Web-only branch (`release/v4.0.0`).
