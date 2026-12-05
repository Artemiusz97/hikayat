# Hikayat Release Changelog — v3.9.0

**Release Date:** 2026-12-04  
**Type:** Minor Release  
**Milestone:** 4-Layer Domain Architecture Overhaul, Zero-Exception Boundary Enforcement, Split JSON Catalogs with Cached Loaders, 10 Core Monolith Decompositions, React Domain Consolidation & Age-Group Demographics

---

## 🌟 Overview

Hikayat **v3.9.0** completes the Phase 1 and Phase 2 architectural transformation alongside player/NPC age-group demographic grounding and targeted runtime fixes. Across the backend, static data, deterministic mechanics, persistence, turn orchestration, and delivery adapters now follow a strict **4-layer domain hierarchy** verified with zero layer exceptions across `623` logic files, paired with four split domain JSON catalog directories backed by cached loaders (`clear_catalog_caches()`). Ten remaining monolith modules across `catalogs/`, `mechanics/`, and `game_engine/` were decomposed into cohesive domain packages behind lossless submodule proxy barrels. On the frontend, modal and sidebar components are consolidated by domain (`Modals/`, `Sidebar/{character,codex,contacts,quests}/`), age-group selection and teen/student employment safeguards integrate across Discord and Web (`2,047` synchronized 5-language JSON locale keys), and `run_release_gate.py` adds byte-identical Vite rebuild verification.

---

## 🚀 Key Implementations & Enhancements

### 1. 4-Layer Domain Reorganization & Zero-Exception Layer Guardrails (`DIRECTORY_MAP.md`, `db/`, `mechanics/`, `game_engine/`, `api/`, `cogs/`)
- **Domain-Grouped Packages**: Organized persistence under `db/{core,sessions,characters,world,social,quests,dossiers}/`, deterministic simulation under `mechanics/{characters,combat,economy,intimacy,items,magic,narrative,phone,social,stealth,system,world}/`, turn orchestration under `game_engine/{turn,npcs,state,quests,prompts,text,choices_cleaner}/`, delivery routes/cogs under `api/routes/` and `cogs/{adventure,contacts,phone}/`, static catalog loaders under `catalogs/`, and scene artwork generators under `media/`, indexed in [`DIRECTORY_MAP.md`](../DIRECTORY_MAP.md).
- **Zero-Exception Boundary Enforcement**: Retired legacy `mechanics/` ↔ `db/` boundary shims and allowlist exceptions (`0` layer violations across `623` logic files).

### 2. Split Domain JSON Catalogs & Cached Loaders (`data/catalogs/`, `catalogs/data_paths.py`)
- **4 Split Catalog Directories**: Partitioned large static JSON catalogs into domain-specific chunks under `data/catalogs/locations/seeds/`, `data/catalogs/characters/classes/`, `data/catalogs/lore/folklore_codex/`, and `data/catalogs/locations/anomalous_sites/` governed by `_meta.json` and `_aliases.json` manifests.
- **Cached Directory Mergers**: Added cached merged directory loaders and `clear_catalog_caches()` in `catalogs/data_paths.py` so runtime reads stay fast while tests and tools can cleanly invalidate cached catalog state.

### 3. 10 Core Monolith-to-Package Decompositions (`catalogs/`, `mechanics/`, `game_engine/`)
- **Cohesive Domain Subpackages & Sibling Barrels**: Decomposed `mechanics/economy/merchant/`, `catalogs/namegen/`, `mechanics/characters/physical_state/`, `mechanics/social/factions/` (depth-3 sibling barrel), `mechanics/narrative/quests/bounty` (depth-3 sibling barrel), `mechanics/intimacy/intimate_excitement/`, `game_engine/quests/quest_engine/`, `game_engine/state/social/`, `game_engine/state/reducers/`, and `game_engine/npcs/stage_manager/` into single-responsibility submodules behind lossless proxy barrels.

### 4. Frontend Domain Consolidation, Documentation Sync & Release Gate Hardening (`web/src/`, `run_release_gate.py`, `README.md`, `.agents/`)
- **React Component Domain Consolidation (`web/src/components/`)**: Consolidated `CharacterCreatorModal.jsx`, `EmbarkationModal.jsx`, `MainMenuSubModals.jsx`, `MerchantModal.jsx`, `SavesModal.jsx`, and `SettingsModal.jsx` under `web/src/components/Modals/`, and grouped sidebar panels under `web/src/components/Sidebar/{character,codex,contacts,quests}/`.
- **Gate & Documentation Sync**: Updated `run_release_gate.py` to recognize byte-identical Vite `web/dist/` rebuilds safely and synchronized `README.md`, `DIRECTORY_MAP.md`, and `.agents/` skill references with the final Phase 2 tree.

### 5. Player/NPC Age-Group Demographics, Employment Policy & Stability Fixes (`models/trackers.py`, `cogs/character.py`, `mechanics/`, `api/`)
- **6 Canonical `age_group` Tiers**: Added `child`, `teen`, `young_adult`, `adult`, `middle_aged`, and `elder` demographic tracking across `models/trackers.py`, `CharacterCreatorModal.jsx`, `CharacterSheet.jsx`, Discord `/character` (`cogs/character.py`), `db/social/contacts_repo.py`, `roster_tags.py`, `employment_policy.py`, `image_prompt_composer.py`, and Phone DMs (`mechanics/phone/`, `PhoneDmsApp.jsx`), with `2,047` synchronized 5-language JSON locale keys.
- **Presence & World Map Payload Fixes**: Reused preloaded school rosters and classified student sport captains accurately as `teen` (`presence_preload.py`, `employment_policy.py`, `roster_tags.py`), and added stale `current_node_id` fallback resolution in `api/routes/adventure/locations.py`.

---

## 📦 Distribution Packages
- **Clean Production Archive**: `releases/hikayat-v3.9.0-clean.zip` (Zero tests, zero icon assets, zero generated images, zero user fonts, zero `.exe` binaries, zero databases, zero secrets or personal path leaks).
- **Release & Backup Refs**: Local branches `release/v3.9.0` & `backup/v3.9.0` and lightweight tag `v3.9.0-full`.
