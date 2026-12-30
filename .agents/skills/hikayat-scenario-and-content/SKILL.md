---
name: hikayat-scenario-and-content
description: "Use this skill whenever authoring or expanding Hikayat game content: scenarios, genres, Living Starting Hooks, layered spatial locations, classes, Core Attributes/vitals, dual-axis equipment/affixes/mods, Schema v2 consumables, Arcane Arts/spells, enemies/bestiary catalogs, factions, bounties/clues, procedural namegen, or 5-language localization (en, pl, ms, zh, de)."
---

# Hikayat Scenario, Content & Localization Authoring Guide

All content in Hikayat feeds directly into deterministic Python mechanics. Always follow the exact schemas below (and copy-pasteable templates in `references/content_templates.md`) rather than inventing ad-hoc JSON fields.

---

## 1. Full 8-Point Scenario / Genre Expansion Checklist

When adding or overhauling a playable scenario (see `tests/scenarios/test_anomalous_incursions.py` as the reference pattern), wire **all 8 touchpoints** (see `references/content_templates.md` for JSON shapes):

1. **`content/json/campaigns/scenarios.json`**: Register scenario key (`name`, `display_name`, `emoji`, `dropdown_label`, `tags`, `description`, `tone_guidelines`).
2. **`content/scenario_data.py`**: Add scenario key aliases in `resolve_scenario_key()` and tag aliases in `resolve_tag_keys()`.
3. **`content/json/campaigns/genres.json` & `content/json/campaigns/starting_hooks/`**: Define genre/modifier metadata in `genres.json`:
   - `category`: `"genre"` or `"modifier"`.
   - `allowed_mechanics`: Subset of `"merchant_encounters"`, `"relationship_meter"`, `"contact_list"`, `"faction_reputation"`, `"tactical_combat"`, `"smartphone_hub"`, etc.
   - `starting_hooks`: `genres.json` retains legacy fallback hooks, while the 3-step Embarkation wizard reads split per-scenario catalogs in `content/json/campaigns/starting_hooks/` (with `_meta.json`, `_aliases.json`, and optional `include` composition). Provide **6 balanced hooks** — 2 `"hub_launchpad"`, 2 `"in_media_res"`, 2 `"delve_threshold"`. Each split hook includes `id`, `title`, `teaser`, 5-language `locales`, `archetype`, `starting_minute`, `hook`, `suggested_location` (3-tier `➔` path), `directive`, `focal_point`, `scheduled_roles`, `initial_physical_state` (`posture`, `posture_qualifier`, `holding`, `stance`, `composure`, `is_wet`), `starting_prop` (`name`, `item_type`, `effect`), and `visual_cues`.
4. **`content/json/characters/classes/`**: Add scenario classes inside per-scenario JSON files (with `_aliases.json` for alias scenarios) containing `description`, `starting_items` (`[name, item_type, effect_desc, qty]`), the canonical v4.5.0 **18-slot `starter_gear` map** (`Main Weapon`, `Off-Hand Weapon`, `Shield`, `Armor`, `Head`, `Face`, `Outer Top`, `Inner Top`, `Bottom`, `Gloves`, `Shoes`, `Bra`, `Underwear`, `Accessory 1`–`5` -> `[name, desc, tier]` or `null`), and per-class 5-language `locales` blocks (`display_name`, `description`).
5. **`content/json/characters/starting_weapons.json`**: Map scenario key to its list of canonical starter weapon names (`[]` if unarmed slice-of-life/high-school).
6. **`content/json/locations/seeds/` & `mechanics/world/locations/`**: Seed the 3-tier world graph in per-scenario JSON files (with `_aliases.json`) and register any dynamic `{session_*}` location tokens in `hierarchy.py` (`resolve_session_location_tokens`).
7. **`content/namegen/` & `content/json/characters/namegen_data.json`**: Add culturally/thematically appropriate name pools, settlement/agency generators, and faction names.
8. **Scenario Rosters & Gear Tables** (if specialized): Hook into `mechanics/characters/rosters/` (`school_roster.py`, `agent_roster.py`) and `mechanics/items/`.

### Split Catalog Directories & Cached Loaders (`content/data_paths.py`)
- Large static catalogs live in **6 split domain directories** under `content/json/` and are assembled by `@functools.lru_cache` loaders in `content/data_paths.py` (re-exported by `content/__init__.py`):
  - `content/json/campaigns/starting_hooks/` -> `load_starting_hooks_catalog()` (per-scenario JSON files + `_meta.json` + `_aliases.json` + optional `include` composition, plus `nsfw_{anomalous_high_school,anomalous_incursions,high_school_drama,isekai_fantasy}.json` overlays feeding the Living Starting Hooks Composer in `mechanics/narrative/hooks/`)
  - `content/json/locations/seeds/` -> `load_locations_seed_catalog()` (per-scenario JSON files + `_meta.json` + `_aliases.json` + `_fragments/` layered `extends` / `zone_patches` / `facility_ref` composition)
  - `content/json/characters/classes/` -> `load_class_templates_catalog()` (per-scenario JSON files + `_meta.json` + `_aliases.json`)
  - `content/json/lore/folklore_codex/` -> `load_folklore_codex_catalog()` (`_meta.json`, `taboo_locales.json`, and per-tradition JSON files)
  - `content/json/locations/anomalous_sites/` -> `load_anomalous_sites_catalog()` (`_meta.json` + site-group JSON files)
  - `content/json/enemies/` -> `load_enemies_catalog()` (`_meta.json`, `_lineages.json`, `affixes.json`, `name_grammars.json`, `packs.json`, `roles.json`, and 10 species JSON files under `content/json/enemies/species/` paired with `content/namegen/enemy_names.py`)
- **9 single-file cached loaders** also cleared by `clear_catalog_caches()` (`15` loaders total):
  - `load_calendar_weather_catalog()`, `load_festivals_catalog()`, `load_seasonal_mechanics_catalog()`, `load_high_school_semester_arcs_catalog()`, `load_physical_continuity_lexicon()`, `load_prologue_profiles_catalog()`, `load_quest_venue_capabilities_catalog()`, `load_slot_secrets_catalog()`, and `load_venue_profiles_catalog()`.
- Call `clear_catalog_caches()` (`content/data_paths.py`) in tests whenever mutating or mocking split or cached catalog files on disk.

---

## 2. 3-Tier Spatial Locations (`content/json/locations/seeds/`)

World geography uses a 3-tier hierarchy joined by `" ➔ "` (`Zone ➔ Primary Facility ➔ Sub-Location`):

```json
{
  "id": "zone_school_main",
  "name": "Main Academy Campus",
  "is_hub": true,
  "theme": "Modern Multistory High School Academic Wing",
  "features": "Polished linoleum corridors, classroom wings, library, rooftop.",
  "sensory": "School bells, muffled lectures, cedar chalkboards, bright daylight.",
  "primary_locations": [
    {
      "id": "loc_homeroom",
      "name": "Homeroom Classroom",
      "sub_locations": [
        {
          "id": "sub_homeroom_classroom_entrance",
          "name": "Classroom Sliding Door Entrance",
          "is_entrance": 1
        },
        {
          "id": "sub_player_desk",
          "name": "Player's Desk"
        }
      ]
    }
  ]
}
```
- **Entrance Invariant**: Every `primary_location` **must** mark at least one `sub_location` with `"is_entrance": 1` so `graph_seeder.py` and `pathfinding.py` can wire bidirectional traversal edges.
- Access restrictions, curfew rules, and key gates are evaluated in `mechanics/world/locations/access_gate.py`.

---

## 3. Core Attributes, Equipment, Consumables, Spells & Enemies

- **Core Attributes & Unified Vitals (`mechanics/attributes/constants.py`, `mechanics/attributes/vitals.py`, `mechanics/attributes/apex.py`)**:
  - 7 stats grouped into `Body` (`STR`, `AGI`, `END`), `Mind` (`INT`, `PER`, `CHA`), and `Fate` (`LUK`).
  - `BASE_STAT_VALUE = 1`, `POINT_BUY_POOL = 5`, `MAX_STAT_VALUE = 10`, player-only `APEX_STAT_VALUE = 11` (`APEX_MIN_LEVEL = 15`, `APEX_POINT_COST = 2`; 21 `4/7/10` breakpoints + 7 Tier-11 Apex capstones in `BREAKPOINT_SPECS`).
  - Unified vitals: `derive_hp(end, level) = 200 + (level - 1) * 14 + end * 45`, `derive_mp(end, int_, level) = 45 + (level - 1) * 4 + int_ * 18 + end * 5`, and role-scaled `compute_role_vitals()` via `ROLE_VITAL_SCALARS`.
- **Dual-Axis Equipment, Affixes & Workshop Mods (`mechanics/items/`)**:
  - **4×4 Tier Matrix (`mechanics/items/equipment/tables.py`)**: `QUALITY_TIERS = ('crude', 'standard', 'fine', 'masterwork')` × `ENCHANTMENT_TIERS = ('none', 'minor', 'major', 'mythic')` (`E0`–`E3` resonance; legacy integer tier `3/2/1` retained only via `LEGACY_TIER_TO_DUAL_AXIS`).
  - **Curated Affixes & Passives (`mechanics/items/equipment/affix_catalog.py`, `mechanics/items/equipment/affixes.py`)**: 57 curated affixes in `CURATED_AFFIX_POOL` (legacy `RANDOM_AFFIX_POOL` is retired) plus 13 branching `E3_SIGNATURE_PASSIVES`.
  - **Workshop Mods & Synthesis (`mechanics/items/mods/`, `mechanics/items/synthesizer/`, `mechanics/items/naming.py`, `mechanics/items/workshops.py`)**: 81 reversible 1–3 slot workshop mods in `MOD_CATALOG` (`mechanics/items/mods/catalog.py`), unified synthesis tables (`synthesizer/`), and compositional item naming (`naming.py`).
  - **Weapon & Armor Archetypes + 18-Slot Engine (`mechanics/items/`)**: `WEAPON_ARCHETYPES` (`weapons.py`), `EQUIPMENT_SLOTS` (`equipment/slots.py`: `Main Weapon`, `Off-Hand Weapon`, `Shield`, `Armor`, `Head`, `Face`, `Outer Top`, `Inner Top`, `Bottom`, `Gloves`, `Shoes`, `Bra`, `Underwear`, `Accessory 1`–`5`) with 3-layer gating, dynamic locks, and weapon-aware dual-wield rules; split `CLOTHING_INNER_TOPS` / `CLOTHING_OUTER_TOPS` (`clothing.py`), `facewear.py`, `undergarments.py`, `seasonal_badges.py`.
- **Consumables Schema v2 (`mechanics/items/consumables/`)**:
  - 44 `CONSUMABLE_ARCHETYPES`, 7-genre `GENRE_SKIN_TABLES`, and 14 `VENUE_MENU_PROFILES` (`catalog.py`), unified synthesis (`synthesizer.py`), slotted OOC/combat effects, 2-stage alcohol, throwable DT/Break & off-hand coatings (`effects.py`, `usage.py`), and `[CONSUMABLE_JSON]` serialization (`metadata.py`).
- **SQLite Item Effect Envelopes (`mechanics/items/envelope.py`, `mechanics/items/consumables/metadata.py`, `mechanics/items/equipment/metadata.py`)**:
  - Structured items serialize metadata into the `effect` column with prefix `[ITEM_JSON]{...}` (`serialize_item()`, generic/non-v2 items), `[GEAR_JSON]{...}` (`build_equipment_effect_str()`), `[CONSUMABLE_JSON]{...}` (`serialize_consumable_metadata()`, preferred for Schema v2 consumables), `[SPELLBOOK_JSON]{...}`, or `[DIGITAL_JSON]{...}`.
  - Key items (`item_type == "Key Item"`) are protected from dropping.
- **Magic Overhaul (`mechanics/magic/spells/`, `mechanics/system/elements.py`)**:
  - 6 `ARCANE_ARTS` (`conduit`, `bastion`, `bane`, `noetics`, `calling`, `flux` in `arts.py`), 11 `CANONICAL_ELEMENTS` + 4 `CANONICAL_CHANNELS` (`15` `ALL_CANONICAL_DAMAGE_TYPES` in `mechanics/system/elements.py`).
  - Streamlined `CORE_SPELLS` (`71`) + `ANOMALOUS_LEGACY_SPELLS` (`13`) with `36` `LEGACY_SPELL_ID_ALIASES`, `CAST_MODES`, and `RUNE_BUDGET_BY_TIER = {3: 1, 2: 1, 1: 2}` (`catalog.py`, `registry.py`, `kits.py`, `awakened_kits.py`), plus Workshop Spellcraft (`spellcraft.py`), OOC casting (`out_of_combat.py`), and procedural spells (`procedural.py`).
- **Enemy Catalog & Namegen (`content/json/enemies/`, `content/namegen/enemy_names.py`, `mechanics/enemies/`)**:
  - Species JSONs under `content/json/enemies/species/`, paired with `_meta.json`, `_lineages.json`, `affixes.json`, `name_grammars.json`, `packs.json`, and `roles.json`, drive unified enemy instantiation and dual-layer Bestiary progression.

---

## 4. Dual-Layer 5-Language Localization (`en`, `pl`, `ms`, `zh`, `de`)

Whenever adding item categories, 2H weapon keywords, enemy affixes, movement prefixes, or UI labels, update **both** layers across all 5 locales and verify with `.agents/skills/hikayat-scenario-and-content/scripts/check_locale_parity.py`:
1. **Backend Mechanics (`localization/{en,pl,ms,zh,de}.py`)**: `ENEMY_AFFIXES`, `ITEM_ICON_KEYWORDS`, `TWO_HANDED_KEYWORDS`, and localized intent/item lemmas aggregated by `localization/__init__.py`.
2. **Frontend SPA (`web/src/locales/{en,pl,ms,zh,de}.json`)**: Mirror every new `react-i18next` translation key (and `{placeholder}` tokens) across all 5 JSON files.

---

## 5. Content Validation Commands
```bash
python .agents/skills/hikayat-scenario-and-content/scripts/check_locale_parity.py --check-usage
python scripts/run_tests.py agent tests/world/test_locations.py tests/scenarios/test_class_templates.py tests/scenarios/test_tags_scenarios_refactor.py tests/world/test_tier3_locations_vs_props_separation.py
```

---

## 6. Common Mistakes & Red Flags
- **Missing `is_entrance: 1`**: Adding a `primary_location` in `content/json/locations/seeds/` without an entrance `sub_location` breaks `graph_seeder.py` traversal wiring.
- **Portal/passageway words inside Tier-3 props**: Using structural movement nouns (`door`, `gate`, `stairs`, `corridor`, `exit`, `stairwell`) in static room `props` fails `tests/world/test_tier3_locations_vs_props_separation.py`.
- **Locale key or `{placeholder}` drift**: Editing `web/src/locales/en.json` or `localization/en.py` without updating `pl`, `ms`, `zh`, and `de` (or dropping `{dest}` / `{npc}` tokens) fails parity checks.
- **Hardcoded class totals**: Adding or counting classes without accounting for anomalous faction classes breaks `content/character_data.py` template tests (`tests/scenarios/test_class_templates.py`).
- **Exposing raw metadata prefixes**: Allowing `[ITEM_JSON]`, `[GEAR_JSON]`, `[CONSUMABLE_JSON]`, `[SPELLBOOK_JSON]`, or `[DIGITAL_JSON]` strings to bypass UI/prose strippers leaks internal payloads to players.
- **Stale cached catalog reads in tests**: Mutating or patching JSON files under the 6 split catalog directories (`campaigns/starting_hooks/`, `locations/seeds/`, `characters/classes/`, `lore/folklore_codex/`, `locations/anomalous_sites/`, `enemies/`) or any of the 9 single-file cached catalogs (`15` loaders total in `content/data_paths.py`) without calling `clear_catalog_caches()` returns cached pre-edit payloads.
- **Retired `RANDOM_AFFIX_POOL`, old HP/MP formulas, or non-canonical tier names**: Always use `CURATED_AFFIX_POOL` (`affix_catalog.py`), `mechanics/attributes/vitals.py` (`derive_hp`/`derive_mp`/`compute_role_vitals`), `QUALITY_TIERS` (`crude`/`standard`/`fine`/`masterwork`), and `ENCHANTMENT_TIERS` (`none`/`minor`/`major`/`mythic`) rather than legacy formulas or `worn`/`regular`/`high_quality`/`tier_1` aliases.
- **Legacy 8-slot `starter_gear` keys**: Using pre-v4.5.0 keys like `"Weapon"` or `"Top"` instead of canonical 18-slot keys (`"Main Weapon"`, `"Off-Hand Weapon"`, `"Inner Top"`, `"Outer Top"`, `"Face"`, `"Bra"`, `"Underwear"`, `"Accessory 1"`–`"5"`) breaks slot validation and class templates.
