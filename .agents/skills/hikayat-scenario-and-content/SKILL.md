---
name: hikayat-scenario-and-content
description: "Use this skill whenever authoring or expanding Hikayat game content: scenarios, genres, starting hooks, 3-tier spatial locations, classes, weapons/armor/consumables ([ITEM_JSON]/[GEAR_JSON]), spells, factions, bounties/clues, procedural namegen, or 5-language localization (en, pl, ms, zh, de)."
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
- Large static catalogs live in **5 split domain directories** under `content/json/` and are assembled by `@functools.lru_cache` loaders in `content/data_paths.py` (re-exported by `content/__init__.py`):
  - `content/json/campaigns/starting_hooks/` -> `load_starting_hooks_catalog()` (per-scenario JSON files + `_meta.json` + `_aliases.json` + optional `include` composition)
  - `content/json/locations/seeds/` -> `load_locations_seed_catalog()` (per-scenario JSON files + `_meta.json` + `_aliases.json`)
  - `content/json/characters/classes/` -> `load_class_templates_catalog()` (per-scenario JSON files + `_meta.json` + `_aliases.json`)
  - `content/json/lore/folklore_codex/` -> `load_folklore_codex_catalog()` (`_meta.json`, `taboo_locales.json`, and per-tradition JSON files)
  - `content/json/locations/anomalous_sites/` -> `load_anomalous_sites_catalog()` (`_meta.json` + site-group JSON files)
- Single-file cached loaders also cleared by `clear_catalog_caches()`: `load_calendar_weather_catalog()`, `load_festivals_catalog()`, `load_seasonal_mechanics_catalog()`, and `load_high_school_semester_arcs_catalog()`.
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

## 3. Equipment, Weapons, Consumables & Spells

- **Stats (`content/character_data.py`)**: 7 stats (`STR`, `PER`, `END`, `CHA`, `INT`, `AGI`, `LUK`), base `1`, point-buy pool `5`, hard cap `10`.
  - HP: `200 + (END * 100)` | Mana: `50 + (END * 25)` | Inventory slots: `30 + (STR * 3)`.
- **Rarity Tiers (`mechanics/items/equipment/tables.py`)**: `3` = Standard (70%), `2` = Enchanted/Superior (25%), `1` = Legendary/Relic (5%).
- **Weapon & Armor Archetypes (`mechanics/items/`)**:
  - Weapons (`weapons.py` -> `WEAPON_ARCHETYPES`): `mass` (`light`/`medium`/`heavy`), `handedness` (`1H`/`Versatile`/`2H`), `attack_types`, `default_damage` (`physical`/`magical`/`ballistic`...), `multiplier`, `crit_bonus`, `base_acc`, `base_eva`, optional `projectile_type`.
  - **18-Slot Equipment Engine (`mechanics/items/equipment/slots.py`)**: Canonical `EQUIPMENT_SLOTS` (`Main Weapon`, `Off-Hand Weapon`, `Shield`, `Armor`, `Head`, `Face`, `Outer Top`, `Inner Top`, `Bottom`, `Gloves`, `Shoes`, `Bra`, `Underwear`, `Accessory 1`–`5`) with 3-layer gating, dynamic locks, and weapon-aware dual-wield rules.
  - Armor & Slots (`armors.py`, `shields.py`, `headwear.py`, `facewear.py`, `gloves.py`, `shoes.py`, `undergarments.py`, `accessories.py`, `clothing.py` with split `CLOTHING_INNER_TOPS` / `CLOTHING_OUTER_TOPS`, plus `seasonal_badges.py`): Damage Threshold (`base_dt`, `type_dt`) + affixes from `RANDOM_AFFIX_POOL`.
- **SQLite Item Effect Envelopes (`envelope.py`, `equipment/metadata.py`)**:
  - Structured items serialize metadata into the `effect` column with prefix `[ITEM_JSON]{...}`, `[GEAR_JSON]{...}`, or `[SPELLBOOK_JSON]{...}` via `serialize_item()` / `build_equipment_effect_str()`.
  - Key items (`item_type == "Key Item"`) are protected from dropping.
- **Spells (`mechanics/magic/spells/`)**: Register canonical spells in `registry.py`, class starter kits in `kits.py`, and procedural scaling in `procedural.py`.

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
- **Exposing raw metadata prefixes**: Allowing `[ITEM_JSON]`, `[GEAR_JSON]`, or `[SPELLBOOK_JSON]` strings to bypass UI/prose strippers leaks internal payloads to players.
- **Stale cached catalog reads in tests**: Mutating or patching JSON files under the 5 split catalog directories (`campaigns/starting_hooks/`, `locations/seeds/`, `characters/classes/`, `lore/folklore_codex/`, `locations/anomalous_sites/`) or cached single-file catalogs without calling `clear_catalog_caches()` (`content/data_paths.py`) returns cached pre-edit payloads.
- **Legacy 8-slot `starter_gear` keys**: Using pre-v4.5.0 keys like `"Weapon"` or `"Top"` instead of canonical 18-slot keys (`"Main Weapon"`, `"Off-Hand Weapon"`, `"Inner Top"`, `"Outer Top"`, `"Face"`, `"Bra"`, `"Underwear"`, `"Accessory 1"`–`"5"`) breaks slot validation and class templates.
