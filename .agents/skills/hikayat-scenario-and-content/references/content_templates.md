# Hikayat Content & Schema Templates (`content/json/`, `mechanics/`)

Minimal valid shapes matching Hikayat's schema loaders (`content/scenario_data.py`, `content/character_data.py`, `mechanics/world/locations/`, `mechanics/items/envelope.py`, `mechanics/items/equipment/metadata.py`).

---

## 1. Genre & Starting Hook Entry (`content/json/campaigns/genres.json`)

Every genre/modifier defines `category`, `prompt_instructions`, `allowed_mechanics`, and **6 `starting_hooks`** (2 `"hub_launchpad"`, 2 `"in_media_res"`, 2 `"delve_threshold"`):

```json
{
  "<scenario_key>": {
    "name": "Display Genre Name",
    "category": "genre",
    "prompt_instructions": [
      "Core tonal and narrative directive 1.",
      "Core mechanic/stakes directive 2."
    ],
    "allowed_mechanics": [
      "merchant_encounters",
      "relationship_meter",
      "contact_list",
      "faction_reputation",
      "tactical_combat"
    ],
    "starting_hooks": [
      {
        "archetype": "hub_launchpad",
        "starting_minute": 540,
        "hook": "at 09:00 AM inside a bustling hub venue as regulars trade rumors",
        "suggested_location": "{session_kingdom} ➔ Hub Facility ➔ Main Hall",
        "directive": "Open Hub Exploration: establish 2-3 NPCs, spatial anchors, and open choices.",
        "focal_point": "Corner booth beside the notice board",
        "scheduled_roles": ["Venue Host", "Local Informant"],
        "initial_physical_state": {
          "posture": "sitting",
          "posture_qualifier": "at the timber table",
          "holding": "warm mug",
          "stance": "Relaxed",
          "composure": "composed",
          "is_wet": 0
        },
        "starting_prop": {
          "name": "Stamped Guild Pass",
          "item_type": "tool",
          "effect": "Grants initial entry credentials inside the hub district."
        },
        "visual_cues": "warm lantern glow, timber rafters, ambient crowd, detailed interior"
      }
    ]
  }
}
```

---

## 1b. Split Starting Hook Entry (`content/json/campaigns/starting_hooks/fantasy.json`)

The 3-step Embarkation wizard reads split per-scenario arrays (or `{ "include": [...], "hooks": [...] }` dicts) with 5-language `locales` (`pl`, `ms`, `de`, `zh` alongside English `title`/`teaser`):

```json
[
  {
    "id": "fantasy_tavern_contract",
    "title": "Tavern Contract",
    "teaser": "Lanterns flicker over oak tables as mercenaries trade rumors and an informant signals from the hearthside.",
    "locales": {
      "pl": { "title": "Zlecenie w Tawernie", "teaser": "..." },
      "ms": { "title": "Kontrak di Kedai Tuak", "teaser": "..." },
      "de": { "title": "Taverne & Aufträge", "teaser": "..." },
      "zh": { "title": "酒馆委托", "teaser": "..." }
    },
    "archetype": "hub_launchpad",
    "starting_minute": 540,
    "hook": "at 09:00 AM in a dimly lit, bustling tavern...",
    "suggested_location": "{session_kingdom} ➔ Adventurers' Guild Hall ➔ Guild Underground Tavern",
    "directive": "Open Hub Exploration: establish 2-3 NPCs, spatial anchors, and open choices.",
    "focal_point": "Hearthside corner table near the roaring stone fireplace",
    "scheduled_roles": ["Tavern Barkeep", "Guild Informant"],
    "initial_physical_state": {
      "posture": "sitting",
      "posture_qualifier": "at the heavy oak table",
      "holding": "clay ale flagon",
      "stance": "Relaxed",
      "composure": "composed",
      "is_wet": 0
    },
    "starting_prop": {
      "name": "Wax-Sealed Guild Contract",
      "item_type": "tool",
      "effect": "A bounty contract from the Adventurers' Guild detailing territorial anomalies"
    },
    "visual_cues": "warm hearth firelight, wooden tavern beams, flickering candles, lively tavern interior"
  }
]
```

---

## 2. Class Template Entry (`content/json/characters/classes/fantasy.json`)

Use canonical v4.5.0 **18-slot `starter_gear` keys** (`Main Weapon`, `Off-Hand Weapon`, `Head`, `Face`, `Armor`, `Outer Top`, `Inner Top`, `Bottom`, `Gloves`, `Shoes`, `Shield`, plus optional `Bra`, `Underwear`, `Accessory 1`–`5`) and per-class `locales`:

```json
{
  "<Class Name>": {
    "description": "Concise one-sentence class archetype description.",
    "starting_items": [
      ["Emblem Focus", "Quest", "Short functional effect text.", 1]
    ],
    "starter_gear": {
      "Main Weapon": ["Iron Broadsword", "Balanced steel blade.", 2],
      "Off-Hand Weapon": null,
      "Head": ["Traveler Hood", "Lightweight hood shielding against rain.", 1],
      "Face": null,
      "Armor": ["Brigandine Jerkin", "Riveted leather coat.", 2],
      "Outer Top": null,
      "Inner Top": ["Woven Linen Tunic", "Breathable tunic worn beneath armor.", 1],
      "Bottom": ["Sturdy Riding Trousers", "Reinforced wool trousers.", 1],
      "Gloves": ["Leather Half-Gloves", "Supple grip gloves.", 1],
      "Shoes": ["Cobbled Leather Boots", "Weatherproof buckled boots.", 1],
      "Shield": ["Oak Buckler", "Light round parrying shield.", 1]
    },
    "locales": {
      "pl": { "display_name": "...", "description": "..." },
      "ms": { "display_name": "...", "description": "..." },
      "de": { "display_name": "...", "description": "..." },
      "zh": { "display_name": "...", "description": "..." }
    }
  }
}
```

---

## 3. Structured SQLite Item Effect Envelopes

- **Consumable / General Item (`mechanics/items/envelope.py`):**
  ```python
  from mechanics.items.envelope import serialize_item

  effect_str = serialize_item({
      "category": "consumable",
      "hp_restore": 50,
      "mp_restore": 25,
      "uses": 1,
  })  # Produces: [ITEM_JSON]{"category":"consumable",...}
  ```

- **Equipment / Gear (`mechanics/items/equipment/metadata.py`):**
  ```python
  from mechanics.items.equipment.metadata import build_equipment_effect_str, normalize_dual_tier_metadata

  meta = normalize_dual_tier_metadata({
      "name": "Balanced Steel Longsword",
      "item_type": "Weapon",
      "archetype": "longsword",
      "quality_tier": "regular",     # worn | regular | high_quality | masterwork
      "enchantment_tier": "none",    # none | tier_3 | tier_2 | tier_1
      "tier": 3,
      "base_dt": 0,
      "multiplier": 1.15,
      "stat_modifiers": {},
  })
  effect_str = build_equipment_effect_str(meta)  # Produces: [GEAR_JSON]{...}
  ```
