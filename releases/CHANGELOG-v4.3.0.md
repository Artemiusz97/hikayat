# Hikayat Release Changelog — v4.3.0

**Release Date:** 2026-12-09  
**Type:** Minor Release — Multi-Layer Seasonal Festivals, Occult Omens, NPC Birthdays, Thermal Comfort & Duo Umbrella Mechanics, Seasonal Modifiers & Apex Contracts, Omikuji Festival Shops & Telemetry Sandbox  
**Schema Version:** `user_version = 69` *(Migration 69; zero new runtime pip/npm dependencies)*

---

## 🌟 Overview

Hikayat **v4.3.0** brings the world calendar to life across mechanics, economy, social systems, prompts, and UI. Towns, schools, factions, and hidden enclaves now celebrate multi-layer **Seasonal Festivals** and hidden **Occult Omens** alongside deterministic **NPC Birthdays** with affinity-gated calendar visibility, gift bonuses, and proactive smartphone messages. Weather and seasons now actively shape gameplay through configurable **Seasonal Mechanics Intensity** (`Cozy` / `Balanced` / `Harsh`), **Thermal Comfort & Wardrobe Readiness**, **Duo Umbrella Sharing**, outdoor wetness tracking, elemental & stealth combat modifiers, **Seasonal Apex Contracts**, **Festival Bounties**, seasonal merchant/SchoolMart stalls with **Omikuji** fortune draws, shared canonical **Seasonal Daylight** curves, and an interactive **Calendar Day Detail** & **Seasonal Telemetry Sandbox**—bringing 5-language parity to **`2,645` synchronized UI keys**.

---

## 🚀 Key Enhancements & Systems

### Multi-Layer Seasonal Festivals, Occult Omens & NPC Birthdays (`content/json/world/festivals.json`, `mechanics/world/calendar/`, `mechanics/system/calendar_context.py`, `mechanics/phone/festival_reactivity.py`)
- **Layered Festival Catalog (`content/json/world/festivals.json`, `festival_engine.py`, `content/data_paths.py`)**: Added data-driven festivals and multi-day seasonal windows across `generic`, `modern_day`, `high_school`, `anomalous_incursions`, and genre `modifier` layers—scaling across `14` / `21` / `28`-day cycles with weather biases, quest/affinity modifiers, activity cues, and SDXL outdoor/indoor visual tags.
- **Spoiler-Safe Occult Omens & Discovery (`calendar_engine.py`, `calendar_state_json`, `services/turn/resolve.py`)**: Enclave-specific occult omens stay veiled (`is_masked_omen`, `masked_omen_copy`) until genuinely discovered via village/veil exploration, persisting `discovered_omens` inside `calendar_state_json` with turn-rollback parity.
- **Deterministic NPC Birthdays (`birthdays.py`, `calendar_context.py`)**: Added `blake2b`-seeded proportional NPC birthdays (`compute_npc_birthday`, `resolve_birthday_seed`) gated by household and relationship visibility (`is_contact_birthday_visible`, `resolve_visible_birthdays_for_year`) alongside birthday & holiday gift multipliers (`evaluate_holiday_or_birthday_gift_bonus`).
- **Proactive Festival & Birthday Smartphone Bridge (`mechanics/phone/festival_reactivity.py`, `db/social/phone_commitments.py`)**: Dispatches contextual PeerPulse gossip posts and close-contact DM wishes during festivals and birthdays with per-year deduplication and rollback cleanup.

### Seasonal Mechanics Intensity, Thermal Comfort, Duo Umbrellas & Combat/Stealth Modifiers (`content/json/world/seasonal_mechanics.json`, `mechanics/world/calendar/`, `mechanics/system/seasonal_context.py`, `db/`)
- **Configurable Intensity via Migration 69 (`db/core/migrations.py`, `schema.py`, `db/sessions/settings.py`, `api/deps.py`, `SettingsPreferencesTab.jsx`)**: Added `user_settings.seasonal_mechanics_intensity` (`cozy`, `balanced`, `harsh`; default `'balanced'`) with validated REST/WS updates (`SettingsUpdateRequest`) and multiplayer single-session isolation so cozy/balanced/harsh stakes adapt cleanly to player preference.
- **Thermal Comfort, Wardrobe Readiness & Duo Umbrellas (`comfort_engine.py`, `mechanics/characters/wardrobe/`)**: Evaluates active outfit warmth, cooling, and rain protection against felt temperature and shelter (`evaluate_actor_thermal_comfort`, `inspect_actor_weather_readiness`), resolves NPC seasonal outfit overrides (`resolve_seasonal_npc_wardrobe_override`), syncs scene outdoor wetness (`sync_scene_outdoor_wetness`), and detects **Duo Umbrella Sharing** interactions (`evaluate_duo_umbrella_sharing`).
- **Seasonal Combat, Stealth & Exposure Modifiers (`seasonal_modifiers.py`, `mechanics/combat/`, `mechanics/stealth/`)**: Applies bounded elemental damage/stability shifts (`resolve_combat_weather_modifiers`)—such as storm wet-electric synergy and frost/heat effects—alongside precipitation/fog stealth detection adjustments (`resolve_stealth_weather_modifiers`) and HUD condition chips (`resolve_active_condition_chips`), all strictly scrubbed by `sanitize_seasonal_prose()` to prevent stat leaks.

### Festival Bounties, Seasonal Apex Contracts & Omikuji Festival Shops (`mechanics/narrative/quests/festival_bounties.py`, `mechanics/world/calendar/seasonal_spawns.py`, `festival_shop.py`, `api/routes/inventory_merchant.py`)
- **Festival Bounties & Seasonal Apex Contracts (`festival_bounties.py`, `seasonal_spawns.py`, `mechanics/world/events/`, `folklore/`)**: Seeds time-limited `FEST-*` festival bounties and high-stakes `APEX-*` **Seasonal Apex Contracts** with aftermath grace-window persistence and clean expiry purges, plus seasonal/weather weighting across folklore codex entries, enemies, and bounty targets (`compute_folklore_seasonal_weight`, `compute_enemy_seasonal_weight`, `compute_bounty_seasonal_weight`).
- **Seasonal/Festival Merchant Stock, Discounts & Omikuji (`festival_shop.py`, `api/routes/inventory_merchant.py`, `MerchantModal.jsx`, `PhoneShopApp.jsx`)**: Populates merchants and SchoolMart with cache-busted seasonal gear, warm/cool outerwear, storm kit, festival attire, dynamic festival discount multipliers (`get_festival_discount_multiplier`), **Omikuji** fortune draws (`roll_omikuji_fortune`), and anti-exploit mystery festival item resolution (`resolve_mystery_festival_item_outcome`).

### Calendar Day Detail UI, Canonical Daylight Curves & Telemetry Sandbox (`web/src/`, `api/routes/settings_ws.py`, `media/image_prompt_composer.py`)
- **Calendar Day Detail Panel & HUD Condition Chips (`CalendarDayDetailPanel.jsx`, `CalendarModal.jsx`, `WeatherForecastModal.jsx`, `CharacterSheet.jsx`, `GameTopLeftControls.jsx`, `TimeSkipModal.jsx`)**: Added dedicated day inspection in the Calendar Modal showing active festivals, discount/stall badges, omen states, NPC birthdays, commitments, and world events, plus seasonal condition chips and Festival/Rain gear tabs in `MerchantModal.jsx`.
- **Canonical Seasonal Daylight (`web/src/utils/seasonalDaylight.js`, `ScenarioBackdrop.jsx`, `media/image_prompt_composer.py`)**: Unified sunrise/sunset daylight boundaries across HUD time pills, `TimeSkipModal.jsx`, backdrop atmospheric grading, and SDXL/Illustrious festival & weather scene tags.
- **Seasonal Telemetry & Debug Sandbox (`api/routes/settings_ws.py`, `SettingsTelemetryTab.jsx`, `api/deps.py`)**: Extended `/api/settings/debug/telemetry` and `/api/debug/{user_id}` to inspect live seasonal/comfort/shop state, jump directly to a festival (`festival_id`), spawn Seasonal Apex Contracts, and force festival shop cache refreshes.
- **5-Language Locale Parity (`2,645` keys)**: Added `126` synchronized localization keys across `en`, `pl`, `ms`, `de`, and `zh` in both `localization/*.py` and `web/src/locales/*.json`.

---

## 📦 Distribution Notes
- **Schema Compatibility:** `user_version` advances cleanly to `69` (Migration 69); existing v4.x databases upgrade automatically on server startup.
- **Clean Production Archive:** Packaged via `scripts/package_release.py` as `releases/hikayat-v4.3.0-clean.zip` (fresh `web/dist/`, zero test suites, zero dev/E2E runners, zero `icon/`, zero generated images, zero custom fonts, zero `.exe` binaries, zero SQLite DBs, and zero personal paths or secrets).
- **Full Development Backup:** Branch `backup/v4.3.0` & Tag `v4.3.0-full` (mirrored to GitHub alongside local full dev/test archive `data/backups/hikayat-v4.3.0-tests-backup.zip`).
