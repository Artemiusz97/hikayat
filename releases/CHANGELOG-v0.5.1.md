# Hikayat Release Changelog — v0.5.1

**Release Date:** 2026-12-30  
**Type:** Pre-1.0 Feature & Cutover Release *(Versioning Transition: legacy `v5.0.0` → pre-1.0 `v0.5.1`)*  
**Schema Version:** `user_version = 85` *(Migrations `82`–`85`; zero new pip or npm runtime dependencies)*

---

## 🌟 Overview

Hikayat **v0.5.1** marks our shift to **pre-1.0 versioning (`0.Y.Z`)** — reserving **`v1.0.0`** exclusively for when the game is considered feature-complete. Historical releases `v1.0.0`–`v5.0.0` remain preserved in [`CHANGELOG.md`](CHANGELOG.md); treating `v5.0.0` as the `0.5.0` baseline, this release ships as **`v0.5.1`**.

Feature-wise, **v0.5.1** unites five deep simulation overhauls landed across 80+ commits since `v5.0.0`, alongside a **Solo-First Architecture Cutover** (`Migration v85`, retiring the multiplayer co-op subsystem and 5 public REST endpoints) and a completely overhauled, contrast-first **`README.md`** backed by crisp WebP screenshots.

Across the simulation core, encounters move onto a unified **117-species dual-layer Bestiary & procedural enemy engine** (`v82`), narration shifts onto a centralized **Layer-2 `TurnBeatProfile` director** (`v83`) with opt-in amber **Pyrrhic Success** fail-forward outcomes and a **pure Layer-2 `choice_director`**, and commerce transitions to **normalized node-level `session_shops` storefronts** (`v84`) with patronage tiers, Pyrrhic haggling, cursed-relic gating, buyback, bulk trade, and full-catalog online shopping. SQLite `user_version` advances cleanly from `81` → **`85`**, and **5-language localization parity** expands to **`4,417` synchronized UI keys** (`+176` over `v5.0.0`) across `en`, `pl`, `ms`, `de`, and `zh`.

---

## ⚠️ Breaking Changes (Solo-First Cutover — Migration `v85`)

- **Retired Multiplayer Co-Op Subsystem:** Removed lobby/invite/kick/leave routes and client co-op join flows so solo campaigns and multi-user self-hosting stay lean, deterministic, and easier to maintain:
  - `GET /api/adventure/lobbies` *(removed)*
  - `POST /api/adventure/join` *(removed)*
  - `POST /api/adventure/{session_id}/invite/regenerate` *(removed)*
  - `POST /api/adventure/{session_id}/kick` *(removed)*
  - `POST /api/adventure/{session_id}/leave` *(removed)*
- **Deprecated Legacy Rumor Merchant Endpoint:** Returns `HTTP 410 Gone` in favor of unified spatial storefronts and live conversation hints.
- **Database Migration `v85` (`drop_multiplayer_coop_v85`):** Cleanly advances `user_version` to `85` while keeping existing solo campaigns, saves, and accounts intact.

---

## 🚀 Key New Systems & Improvements

### 1. Enemy & Dual-Layer Bestiary Overhaul (Migration `v82`)
- **Split 5-Pillar Enemy Catalogs & Procedural Engine (`mechanics/enemies/`, `content/json/enemies/`, `content/namegen/enemy_names.py`):** Introduced `117` species across `10` genre families, `14` lineages, `10` tactical roles, `24` affixes, `28` coordinated pack templates, and `4` procedural name grammars with 40 translated epithets.
- **Unified Stats, Tactical AI, Phase-2 Shifts & WYSIWYG Loot (`mechanics/combat/`, `mechanics/enemies/`):** Wired unified stat derivation, Option A gear normalization, procedural move kits, Phase-2 boss/elite shifts, stealth hooks, incorporeal/Unawakened anomalous parity, bidirectional `npc_capable` roster promotion, and WYSIWYG loot extraction.
- **Dual-Layer Bestiary & Fog-of-War UI (`db/dossiers/bestiary.py`, `api/routes/`, `web/src/`):** Added SQLite Migration `82` (`session_bestiary_records`, `user_bestiary_codex`) with rollback/lifecycle wiring, *Sighted → Analyzed → Mastered* progression, session-scoped Mastered perks, qualitative enemy silhouettes, `EnemyTacticalCard`, and `BestiarySubTab`.

### 2. Narration System Overhaul — Phase 1 (Migration `v83`)
- **Centralized Narration Contract & Layer-2 Beat Director (`game_engine/prompts/narration_contract.py`, `mechanics/narrative/scene/beat_director.py`, `game_engine/turn/`):** Introduced deterministic `TurnBeatProfile` directing, unified narration contract SSOT, overlap/off-quote guards, `NEXT`-only support, witty sampling, 5-language voices, SMS scoping, epoch normalization, and dual-field history digests.
- **Migration `v83` & Prose UI Defaults (`db/core/migrations.py`, `web/src/`):** Added `narration_system_overhaul_v83` with `normal` / `adaptive` / `natural` prose defaults, reordered *Standard* first, and refined history labels and examine styling across all 5 locales.

### 3. Fail-Forward Outcomes & Scene Friction — Phase 2
- **Pure Layer-2 Outcome Resolver & Pyrrhic Success (`mechanics/narrative/scene/outcome_resolver.py`, `mechanics/system/skill_check.py`):** Added opt-in amber **Pyrrhic Success** (*succeed at a cost*), creativity-aware custom action classification, strict combat/stealth eligibility gates, unified hazard damage math, zero-digit prompts, and Scene Friction rollback with Threat Clock ticks.
- **Amber Pyrrhic Tier & 5-Segment Check Strip (`web/src/components/StoryFeed/`, `web/src/locales/`):** Added the amber **Pyrrhic Success** outcome badge, 5-segment probability breakdown strip (`Crit Fail | Fail | Pyrrhic | Success | Crit Success`), seam alignment fix, SFX cue, and 5-locale outcome strings.

### 4. Smart Reactive Action Choices — Phase 3
- **Pure Layer-2 Choice Director (`mechanics/narrative/scene/choice_director.py`, `game_engine/choices_cleaner/`):** Added story-first open-scene ordering, hybrid anti-repeat filtering (exempting ambient/utility choices), stealth integration, post-exit suppression, dialogue Band 2/3 trimming (`max_total = 8`), `Z3 CHOICE FOCUS` cues with retry parity, 5-locale bystander labels, and hardened choice trust keys / CJK person keys / untrusted marker scrubbing.

### 5. Merchant System Overhaul v2 (Migration `v84`)
- **Normalized Spatial Storefronts (`db/core/migrations.py`, `db/world/shops_repo.py`, `mechanics/economy/merchant/`):** Added SQLite Migration `84` (`session_shops`, `session_shop_turn_snapshots`) with atomic rollback snapshots, node-level spatial authority, workshop capability union, venue-tier living catalogs, gift catalog, slimmed `shop_generator`, patronage tiers, Pyrrhic haggling, cursed-relic gating, `40%` cap unified pricing stack, Fog-of-War social/bestiary hints, 5-locale greetings, and full-catalog online store (`online_general` / `SchoolMart`).
- **Merchant API & Decomposed `MerchantModal` v2 (`api/routes/inventory_merchant.py`, `web/src/components/Modals/merchant/`):** Enforced strict spatial merchant/workshop routes, bulk trade (50-item cap), buyback, closed-shop peek, *Talk-to-Clerk* prefill, quick-equip toast, dropdown switcher, patronage header, smart sell, and `PhoneShopApp` v2 across all 5 locales.

### 6. Overhauled GitHub Showcase (`README.md` & `docs/images/`)
- Rebuilt **`README.md`** into a contrast-first showcase explaining *why Hikayat differs from prompt-driven AI RPGs*: centered hero banner, Mermaid *"Anatomy of a Single Turn"* diagram, annotated Pyrrhic Success walkthrough, updated 8-row comparison table, 5 scannable RPG pillars, collapsible deep-dive drawers, 60-second Quickstart with supported LLM providers, and 4 optimized WebP screenshots (`docs/images/` — Main Play Cockpit, Campaign Dashboard, Embarkation Wizard, and Deep NPC Persona Dossier).

---

## 📦 Distribution Notes
- **Schema Compatibility:** `user_version` advances cleanly from `81` → **`85`** (Migrations `82`–`85`); existing v5.x databases and saves migrate automatically on startup/load.
- **API Compatibility:** Pre-1.0 breaking change — removes the 5 co-op multiplayer routes listed above and deprecates legacy rumor endpoint (`HTTP 410`); adds strict spatial merchant, buyback, bulk trade, and bestiary endpoints.
- **Runtime Dependencies:** Zero new pip or npm runtime dependencies.
- **Localization:** **`4,417`** synchronized JSON keys (`+176` over `v5.0.0`) across `en`, `pl`, `ms`, `de`, and `zh` with `0` mismatches.
- **Clean Production Archive:** Packaged via `scripts/package_release.py` as `releases/hikayat-v0.5.1-clean.zip` (**15.01 MB**, `1,047` clean files; fresh `web/dist/` with zero `.webp` files in `web/dist/assets/`, zero `docs/`, zero test suites, zero dev/E2E runners, zero SQLite DBs, and zero personal paths or secrets).
