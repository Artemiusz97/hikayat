# Hikayat Release Changelog — v0.5.2

**Release Date:** 2027-01-01  
**Type:** Pre-1.0 Feature & UI Overhaul Release  
**Schema Version:** `user_version = 86` *(Migration `86`; zero new pip or npm runtime dependencies)*

---

## 🌟 Overview

Hikayat **v0.5.2** delivers the **Entity Pacts & Patron Dwellings Modernization**, the **Unified Intimate Preferences Engine**, **Protagonist Voice** (`Migration v86`), **on-demand LLM Model Readiness Probes**, **centralized CWE-22 path containment**, a broad **minimalist frosted-glass UI consolidation**, and a **contextual Sandbox Dock fix** restoring general developer tools to **Settings → Telemetry & Sandbox**.

SQLite `user_version` advances cleanly from `85` → **`86`**, and **5-language localization parity** expands to **`4,795` synchronized UI keys** (`+378` over `v0.5.1`) across `en`, `pl`, `ms`, `de`, and `zh`.

---

## ⚠️ Breaking Changes

- **Deprecated Direct Contract Mutation Endpoint (`api/routes/contracts.py`):** Direct out-of-band contract mutation requests now return **`HTTP 410 Gone`**. Forging, haggling, deepening, and severing Entity Pacts now occur deterministically through in-world Patron dialogue turns inside `TurnService`'s atomic `UnitOfWork`.

---

## 🚀 Key New Systems & Improvements

### 1. Entity Pacts & Patron Dwellings Modernization
- **Isolated Dwellings & Non-Contact Patron Actors (`mechanics/magic/pacts/{dwellings,encounters}.py`, `content/json/locations/seeds/`, `content/json/lore/entity_patrons.json`):** Placed patrons in isolated dwellings and containment chambers across faction vaults, Freelancer/Student intake wings, and rotating Crimson Auction cages with `patron` Atlas icons and zero random ambient spawns.
- **Turn-Based Pacts, 2-Stage Taboos & Tithe Gating (`mechanics/magic/pacts/{taboos,turn_actions}.py`, `mechanics/magic/pacts/resolver.py`):** Added deterministic in-scene sealing, deepening, one-time haggling, peaceful cleansing, combat Death's-Door whispers, 2-stage taboo enforcement, per-patron tithe venue gating, and contextual in-scene tithe choice injection.
- **Streamlined Contracts UI (`web/src/components/Modals/EntityContractsModal.jsx`, `web/src/components/Modals/contracts/`):** Replaced the legacy modal layout with a 2-tab `Active` / `Archive` frosted-glass drawer (`ActiveCovenantCard.jsx`, `PatronArchiveList.jsx`).

### 2. Unified Intimate Preferences Engine
- **Deduplicated ID-First Catalog & Structured Matching (`mechanics/intimacy/preferences/{catalog,generator,matcher,weights}.py`):** Consolidated overlapping desires, turn-offs, and act preferences into a single ID-first catalog with salted deterministic rolling across traits, demeanor, dynamic, openness, and species, paired with structured runtime matching and backwards-compatible legacy mirroring.
- **Choreography, Resonance & Desire Room Tuning (`mechanics/intimacy/intimate_excitement/{aroused,choreography}.py`, `mechanics/intimacy/desire_room/`, `web/src/components/ActionPanel/`):** Expanded arousal/choreography helpers, live qualitative resonance feedback, Desire Room partner tuning controls, and unified Intimate Preferences display (retiring standalone `IntimateMicroStateStrip.jsx` and `PlayerExcitementCard.jsx`).

### 3. Protagonist Voice (`v86`), Model Readiness Probes & Security Hardening
- **Migration `v86` (`db/core/migrations.py`, `db/core/schema.py`, `api/routes/settings_ws.py`, `SettingsNarrationTab.jsx`):** Added `protagonist_voice` (`silent` / `balanced` / `voiced`) across `user_settings`, `sessions`, API settings updates, narration prompts, and Narration settings UI.
- **Model Readiness Probes & Extended Telemetry (`llm_client/readiness_probe.py`, `api/routes/settings_ws.py`, `SettingsTelemetryTab.jsx`):** Added `POST /api/settings/debug/probe-models` for on-demand Narrator/Utility/NSFW behavioral checks alongside `p50`/`p90`/`p95` latency/TTFT percentiles, speed tier badges, and `last_served_provider` telemetry.
- **Passive Overhear Banter & Prompt Token Budget CLI (`mechanics/social/conversation/overhear.py`, `scripts/prompt_token_budget.py`):** Added zero-digit ambient NPC-to-NPC overhear/eavesdrop cues (wired into `api/deps.py` action lens) and an in-memory prompt zone token-budget diagnostic CLI.
- **Path Containment & Bounty Access Gating (`mechanics/system/path_security.py`, `api/routes/fonts.py`, `api/routes/codex_phone/quests.py`):** Centralized root-directory containment (CWE-22) for custom font file resolution and enforced physical notice-board / Smartphone connectivity checks for remote bounty generation and acceptance.

### 4. Minimalist Frosted-Glass UI Consolidation & Accessibility
- **Decomposed Character, Codex, Quest & Outcome Views (`web/src/`):** Split `CharacterSheet.jsx` into `HeroHeader`, `HeroStatsTab`, `HeroCombatTab`, `HeroAppearanceModal`, and `characterSheetUtils.js`; added dedicated Codex detail modals (`CodexBestiaryModal`, `CodexCharacterModal`, `CodexEncyclopediaModal`, `CodexFactionModal`); consolidated `BountiesTab.jsx`/`CampaignTab.jsx` into `BountyBoardModal.jsx`; added `CombatEncounterRailCard`, `SceneStatusCard`, `AnomalousTagBadge`, and `Reduced Effects` toggle (`SettingsInterfaceTab.jsx`) while upgrading contrast/font floors across frosted-glass views.

### 5. Contextual Sandbox Dock & Restored Settings → Telemetry & Sandbox
- **Restored `Settings → Telemetry & Sandbox` (`SettingsModal.jsx`, `SettingsTelemetryTab.jsx`, `DebugCalendarSection.jsx`, `web/src/locales/{en,de,ms,pl,zh}.json`):** Restored the tab label and moved Skill Check/Stat overrides, Full Heal/Set HP to 1, NPC Info Reveal, Reset All Overrides, Combat Simulator / Room of Desires enter/exit buttons, and **Calendar & Weather Sandbox** back into Settings while keeping Model Readiness and waterfall telemetry intact.
- **Scoped `DebugSandboxPanel` (`web/src/components/Sidebar/debug/DebugSandboxPanel.jsx`, `web/src/views/GameView.jsx`):** Restricted the live `DEBUG` dock (and `/api/debug/` polling) strictly to active **Combat Simulator** or **Room of Desires** sessions with room-relevant controls only—removing Calendar & Weather and unrelated buttons from sandbox rooms, and auto-expanding only on sandbox room entry.

---

## 📦 Distribution Notes
- **Schema Compatibility:** `user_version` advances cleanly from `85` → **`86`** (Migration `86`: `add_protagonist_voice_v86`); existing databases and saves migrate automatically on startup/load.
- **API Compatibility:** Direct contract mutation endpoint deprecated (`HTTP 410 Gone`); adds `POST /api/settings/debug/probe-models` and `protagonist_voice` settings field.
- **Runtime Dependencies:** Zero new pip or npm runtime dependencies.
- **Localization:** **`4,795`** synchronized JSON keys (`+378` over `v0.5.1`) across `en`, `pl`, `ms`, `de`, and `zh` with `0` mismatches.
- **Clean Production Archive:** Packaged via `scripts/package_release.py` as `releases/hikayat-v0.5.2-clean.zip` (**15.28 MB**, `1,080` clean files; fresh `web/dist/` with zero `.webp` files in `web/dist/assets/`, zero `docs/`, zero test suites, zero dev/E2E runners, zero SQLite DBs, and zero personal paths or secrets).
