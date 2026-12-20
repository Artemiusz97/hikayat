# Hikayat Release Changelog — v4.6.1

**Release Date:** 2026-12-21  
**Type:** Patch Release — Intimate Micro-Spatial & Layered Clothing Continuity, Dynamic-First Choice Options, SDXL Intimate Prompting Overhaul & Player Excitement HUD  
**Schema Version:** `user_version = 74` *(Migration 74; zero new runtime pip/npm dependencies)*

---

## 🌟 Overview

Hikayat **v4.6.1** resolves micro-spatial continuity bugs and silent clothing displacement during active intimate scenes while rolling out a cohesive polish package across **turn continuity**, **dynamic choice generation**, **SDXL / Illustrious intimate prompting**, and **live HUD visibility**. SQLite `user_version` advances cleanly to **`74`** (adding user preferences for SDXL explicitness and 1-on-1 scene framing), and **5-language localization parity** expands to **`3,074` synchronized UI keys** (`+38` over `v4.6.0`) across `en`, `pl`, `ms`, `de`, and `zh`.

---

## 🚀 Key Fixes & Improvements

### 1. Micro-Spatial & Layered Clothing Continuity (`mechanics/intimacy/intimate_excitement/`, `mechanics/characters/physical_state/`, `game_engine/`, `llm_client/parsing.py`)
- **Fixed Giving/Receiving Spatial Teleportation & Role Directionality**: Eliminated mismatched choice directionality (e.g., `oral_give` → `oral_receive` snaps), added deterministic `[MICRO-SPATIAL & POSTURE TRANSITION DIRECTIVE]` prompts when switching acts or roles, and hardened intent/sub-intent classification across `classifier.py`, `constants.py`, `intent.py`, and `band_fallbacks.py`.
- **First-Class Layered Undressing & Clothing Barriers**: Added `undress_partner` and `undress_self` sub-intents (`models/llm_schemas.py`, `game_engine/prompts/schemas.py`, `dialogue_stage.py`) and `apply_layered_undress_action()` so outer/named garments peel sequentially before underwear/lingerie (while skipping non-existent layers on Commando/Bra-less actors). Emits `[CLOTHING BARRIER & UNDRESSING DIRECTIVE]` when blocking lower garments are still worn before bare contact.
- **Canonical Spatial State & Guarded `@@META cloth:` Sync**: Added normalized `scene_position` and `contact_surface` resolution, materialization (`garments_db.py`), and automatic reset on location transitions (`transitions_gifts.py`), redress, or exit. Added `cloth:` / `clothing:` parsing in `_parse_sentinel_meta_line()` (`llm_client/parsing.py`) wired through `_apply_guarded_meta_clothing_updates()` (`physical_pipeline.py`), strictly scoped to adult NSFW S3–S6 scenes and honoring Commando/Bra-less invariants.
- **Clean Garment Labels**: Filtered bare state words (`disheveled`, `rumpled`, `messy`, `loosened`) out of `_GENERIC_GARMENT_LABELS` in `choice_guards.py` with slot-specific fallback names.

### 2. Dynamic-First Intimate Action Options & Arousal-Aware NPC Momentum (`blueprints.py`, `prompt_builder.py`, `dialogue_stage.py`, `wants.py`, `initiative.py`)
- **Dynamic-First Slot Intent Contracts**: Replaced verbatim canned choice strings in Zone-3 `guide_lines` with structured Slot 1–5 Intent Contracts grounded in live posture, worn garments, `scene_position`, `contact_surface`, and recent choices. Updated `merge_intimate_substantive_with_blueprints()` to retain 3–4 fresh LLM-authored choices while keeping `round_two` and `ask_partner_desire` tail anchors whenever slot budget allows (retaining verbatim blueprints strictly for fallback replenishment).
- **Personality Coloring & Soft DC Alignment**: Threaded partner `demeanor`, `dynamic`, and `openness` into `build_intimate_choice_blueprints()` for personality-aligned tone hints and gentle DC adjustments (`±1`, clamped `4–9`) without hiding unlocked acts.
- **Arousal-Aware Finishing Momentum**: Added `last_act`, `partner_meter`, `player_meter`, and lower-garment worn flags to `select_current_want()` and `_InitiativeContext`, suppressing disruptive position-switch bids when `partner_meter >= 75%` during partner-stimulating S4/S5 acts and phrasing `giving_oral` bids around pulling down worn bottoms.

### 3. SDXL / Illustrious Intimate Prompting Overhaul & User Preferences (SQLite Migration 74)
- **Migration 74 & Settings API (`db/core/{schema,migrations}.py`, `db/sessions/settings.py`, `api/deps.py`, `api/routes/settings_ws.py`)**: Appended Migration 74 (`add_sdxl_intimate_preferences_v74`) adding `sdxl_intimate_explicitness` (`explicit` default | `suggestive`) and `sdxl_intimate_framing` (`pov` default | `duo`) to `user_settings`, validated and normalized end-to-end.
- **New `media/intimate_sdxl.py` Helper & Composer Integration (`media/image_prompt_composer.py`, `api/routes/adventure/enrichment.py`)**:
  - Accurate 6-slot clothing → Danbooru tags (never emitting raw `"displaced"`/`"disheveled"` state tokens; skirt vs pants mapping; `no panties`/`no bra` + matching negatives; `nude`/`fully clothed` negatives).
  - Tiered expression tags across `0–39%`, `40–74%`, `75–99%`, `100%` climax, `S6` afterglow, turn-off, and demeanor nuances.
  - All 5 Desire Room themes (`normal`, `succubus`, `moon`, `japanese`, `lounge`), `alcove` sub-venue, and grounded `contact_surface` scenery tags.
  - `explicit` vs `suggestive` act/position tag sets, `pov` (portrait, stripping `"pov hand"` from negative prompt on tactile POV turns) vs `duo` (wide `BREAK` composition with PC appearance & clothing), and active multi-partner group intimacy (replacing `"talking to each other"` and hardcoded calm NPC #2).
  - Preserved exact `DEFAULT_NEGATIVE_PROMPT` on SFW scenarios while appending SFW negative contrast tags on non-intimate turns inside NSFW scenarios, and enforced child-safety stripping for both child NPCs and child PCs.
  - Moved `user_settings` fetch before `compose_turn_image_prompt()` in `_trigger_scene_image_broadcast()`.

### 4. Player Excitement HUD, Intimate Micro-State Strip & 5-Language Parity (`api/routes/adventure/enrichment.py`, `web/src/`, `web/src/locales/*.json`)
- **Enriched HUD Payloads**: Populated `session["player_excitement"]` (S1–S6, meter > 0, or refractory) and `session["intimate_micro_state"]` (active S3–S6 scenes) with strict combat gating and child-safety checks covering both DB `char` and `session["character"]` fallbacks.
- **`PlayerExcitementCard.jsx` & `IntimateMicroStateStrip.jsx`**:
  - Added `PlayerExcitementCard.jsx` directly above `PresentNpcsCard` on the desktop right rail, mobile scene sheet (`GameView.jsx`), and `WorldOutcomeSidebar.jsx`, featuring Numeric/Qualitative mode support, delta badge, stage pill, refractory countdown, posture, and attire chips inside a collapsible semantic card.
  - Added collapsible `flex-wrap` `IntimateMicroStateStrip.jsx` right above `ChoiceList` in `ActionPanel.jsx` displaying stage, act, position, surface, and PC + partner clothing/lower-covered/commando/bra-less chips.
  - Added Explicitness Level and 1-on-1 Intimate Framing toggles to Section 1B of `SettingsPreferencesTab.jsx` (shown when `image_gen_enabled > 0`).
- **5-Language Locale Parity (`3,074` Synced Keys, `+38`)**: Synchronized `13` new `settings`, `11` new `scene`, and `14` new `scene.positions` keys across `en`, `pl`, `ms`, `de`, and `zh`.

---

## 📦 Distribution Notes
- **Schema Compatibility:** `user_version` advances cleanly from `73` → `74` (Migration 74); existing v4.x databases upgrade automatically on startup.
- **Clean Production Archive:** Packaged via `scripts/package_release.py` as `releases/hikayat-v4.6.1-clean.zip` (**12.27 MB**, `898` clean files; fresh `web/dist/` with zero `.webp` files, single-copy `web/public/patterns/`, zero `docs/`, zero test suites, zero dev/E2E runners, zero `icon/`, zero generated images, zero custom fonts, zero `.exe` binaries, zero SQLite DBs, and zero personal paths or secrets).
