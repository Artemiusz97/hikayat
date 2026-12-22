# Hikayat Release Changelog — v4.7.0

**Release Date:** 2026-12-22  
**Type:** Minor Release — Social System Overhaul, 3-Tier Venue Privacy & Relocation, Unified Phone DM Energy & Color-Coded Action Panel  
**Schema Version:** `user_version = 75` *(Migration 75; zero new runtime pip/npm dependencies)*

---

## 🌟 Overview

Hikayat **v4.7.0** delivers a complete overhaul of social encounters, personality traits, hobbies, dialogue pacing, venue privacy, and Action Panel clarity. NPCs now carry richer **33-trait** temperaments, **14 hobbies**, **Veil-aware conversation topics**, and **seasonal/weather/festival tastes** that dynamically shape every conversation and smartphone DM. SQLite `user_version` advances cleanly to **`75`**, and **5-language localization parity** expands to **`3,149` synchronized UI keys** (`+75` over `v4.6.1`) across `en`, `pl`, `ms`, `de`, and `zh`.

---

## 🚀 Key Additions & Improvements

### 1. Migration `v75`, 33-Trait Roster, Hobbies, Topics & Seasonal Tastes (`db/`, `mechanics/characters/traits/`, `mechanics/social/conversation/social_profile.py`)
- **SQLite Migration `v75` (`npc_social_composure`)**: Added 7 normalized columns (`vibe_score`, `vibe_tier`, `recent_categories_json`, `second_wind_used_day`, `distinct_days_met`, `last_counted_day`, `milestone_flags_json`) with atomic rollback support and `150`/`200` relationship milestone backfills. Added opt-in `user_settings.show_social_meter` (default `0`, hidden for immersion) exposed via `SettingsUpdateRequest` and `api/routes/settings_ws.py`.
- **33-Trait Roster & Enriched Stances (`traits/core.py`, `traits/data.py`)**: Expanded traits with `outgoing`, `reserved`, and `easygoing`, symmetric `incompatible_with` pairs, `14` social temperament traits + `19` drive/quirk traits, slot-rolled `assign_npc_traits()`, deprioritized roll weights (`0.25`), enriched `32` social stances, and domain-salted `axis` hashes across `TRAIT_*_WEIGHTS`.
- **Hobbies, Veil-Aware Topics & Seasonal Tastes (`hobbies_topics.py`)**: Added `14` canonical hobbies, `12` core + `3` Veil-aware supernatural topics (with `arcane_creatures` Fantasy alias), `5` weather groups, and seasonal/festival taste affinities with ~65% activity / ~55% venue affinity bias and restricted agency/containment venue gating.
- **Unified Social Profile & 3-Tier Dialogue Privacy (`social_profile.py`)**: Introduced `NpcSocialProfile`, `9` canonical `SOCIAL_CATEGORIES`, `LEWD_EXPLICIT_KEYWORDS` (exported in `__all__`), 3-tier dialogue privacy evaluation, player common-ground checks, and custom-action classification with strict child-safety and flirt-eligibility gates.

### 2. Social Energy, Vibe Engine, 4-Layer Context Deck & Topic Steering (`mechanics/social/`, `game_engine/`, `services/turn/`)
- **Social Energy, Vibe, Staleness & Borrowed-Time Departures**: Replaced retired 8h/24h success cooldowns and hard daily cliffs with Social Energy drains, Vibe progression, repetition staleness (`k=0/1/2+`), soft daily affinity taper + `150`/`200` milestone gates, `3–5` turn borrowed-time departures, group listener ripples, `observed_activity` hobby unlocks, unified `mood_dc_mod`, disliked gift drain, and locked overnight recovery.
- **4-Layer Context Deck (`deck.py`, `conversation_choices.py`)**: Weighted `35/25/20/20` context deck dealing with NSFW `lewd_explicit` gating, Fog-of-War-safe `discovered_resonance`, repeatable hostile Clear-the-Air (`<= -51`) protection (including suppressing stale `active_bid` choices during `is_warm_wrapup`), `warm_wrapup` bands, lone `flirt_chemistry` seed preservation against `covert_aura_read` replacement, and individual group exits (`cast_planner.py`).
- **S0 Topic Steering & Zone-3 Social Directives (`prompt_assembly.py`, `pre_turn.py`, `post_turn.py`, `departure.py`)**: Added `active_steered_hook` topic steering, `S1`/`S2` drive preservation in `warm_wrapup`, Provocative Voice directives, canonical seasonal/weather/festival facts (with nested `active.archetype` weather resolution), milestone hooks, and zero raw stat/enum leaks.
- **Unified Phone DM Social Energy (`mechanics/phone/`)**: Connected smartphone DMs to shared Social Energy (`0.60× * dm_drain_mult`), retired hard `chat`/`flirt` caps (keeping `photo`/`spicy`/`rumor`/`meetup` caps), added `meetup` bypass, `spicy` `S1`/`S2` continuity, `clear_the_air`/cold-shoulder refusals, and child-player / milestone clamp guards.

### 3. 3-Tier Venue Privacy, Relocation Engine & Discovery Fixes (`mechanics/world/locations/relocation.py`, `mechanics/social/relationships/`)
- **3-Tier Venue Privacy & Relocation**: Checkpointed and integrated venue privacy tiers alongside `mechanics/world/locations/relocation.py` for natural scene relocation flows and discreet conversation transitions.
- **Discovery Unlocks & Fog-of-War Projection (`consequences.py`, `relationships_engine.py`, `locales.py`)**: Matched deck festival/weather discovery prefixes (`calendar_fest_`, `calendar_upcoming_fest_`, `calendar_past_fest_`) with `map_weather_to_group()`, localized season discovery pill labels (`SEASON_LABELS` / `get_season_label()` across all 5 languages while keeping canonical English `fact_value`), atomized `record_npc_social_milestone`, and stripped JSON-string `basic_info["hobbies"]` under Fog of War.

### 4. Color-Coded Action Panel, Codex Display & 5-Language Parity (`api/`, `web/src/`, `web/src/locales/*.json`)
- **Read-Only API Enrichment (`api/routes/adventure/enrichment.py`, `api/routes/codex_phone/contacts.py`)**: Populated `active_dialogue_social` (whitespace-normalized partner matching) and Fog-of-War masked `seasonal_tastes`.
- **Color-Coded Choices & Opt-In Social Meter (`ChoiceList.jsx`, `ActionPanel.jsx`, `SettingsPreferencesTab.jsx`, `CodexCharactersTab.jsx`)**: Distinct category accents and icons across dialogue actions, dialogue category filter chips replacing exploration lens tabs during active conversations, default-hidden visual social energy bar & countdown (`show_social_meter` toggle in Settings), contextualized Fantasy occult topic display & non-English Codex deduplication across all 5 languages, and zero horizontal scrollbars.
- **5-Language Locale Parity (`3,149` Synced Keys, `+75`)**: Synchronized all social categories, traits, hobbies, topics (including Fantasy contextual labels), weather groups, seasons, vibe/energy labels, and UI strings across `en`, `pl`, `ms`, `de`, and `zh` (plus fixed `ms`/`de` label typos).

---

## 📦 Distribution Notes
- **Schema Compatibility:** `user_version` advances cleanly from `74` → `75` (Migration 75); existing v4.x databases upgrade automatically on startup.
- **Clean Production Archive:** Packaged via `scripts/package_release.py` as `releases/hikayat-v4.7.0-clean.zip` (**12.40 MB**, `901` clean files; fresh `web/dist/` with zero `.webp` files, single-copy `web/public/patterns/`, zero `docs/`, zero test suites, zero dev/E2E runners, zero `icon/`, zero generated images, zero custom fonts, zero `.exe` binaries, zero SQLite DBs, and zero personal paths or secrets).
