# Holistic Enemy System Overhaul — Design Specification

- **Date:** 2026-12-29
- **Status:** Ready for User Approval *(Builder Check + /grill-me Complete)*
- **Approach:** Approach 1+ — Dedicated `mechanics/enemies/` Pure Layer-2 Package + Split `content/json/enemies/` Catalogs + Option A Hybrid Real Gear & Anatomical Profiles + Full Anomalous Blueprint & Folklore Codex Parity + Lightweight `npc_capable` Enemy Bridge + Model 1 Dual-Layer Codexes (Per-Session Live Fog-of-War + Account Archive Toggle) in 2 Milestones
- **Target Architecture:** Hikayat 4-Layer Domain Modularity (`content/` → `mechanics/` → `db/` + `game_engine/` + `services/` → `api/` + `web/src/`)
- **Predecessor Specs:**
  - `docs/superpowers/specs/2026-12-15-equipment-system-overhaul-design.md` (18-slot gear, `dt_model: "additive_v2"`)
  - `docs/superpowers/specs/2026-12-24-combat-system-overhaul-design.md` (Dynamic-Initiative round engine, `VitalsLedger`, `STATUS_REGISTRY`, 3-hook bridge spine)
  - `docs/superpowers/specs/2026-12-26-elemental-affix-enchantment-mods-design.md` (15 canonical damage types, `mechanics/system/elements.py`, elemental reactions)
  - `docs/superpowers/specs/2026-12-27-consumables-food-drink-overhaul-design.md` (Schema v2 consumables, combat throwables/tonics)
  - `docs/superpowers/specs/2026-12-27-equipment-buildcraft-expansion-design.md` (`BUILDCRAFT_CAPS`, 12 combat buildcraft hooks)
  - `docs/superpowers/specs/2026-12-27-magic-system-overhaul-design.md` (Arts, Elements, Cast Modes, `SPELL_REGISTRY`, procedural spells)
  - `docs/superpowers/specs/2026-12-28-core-attributes-combat-stats-and-leveling-overhaul-design.md` (`mechanics/attributes/`, `1–10` Core Attributes, unified vitals, chapter soft-gating, `npc_profiles.py`)

---

## 1. Intent, Root-Cause Diagnosis, Goals, Non-Goals, Anti-Goals & Constraints

### 1.1 Intent & Root-Cause Diagnosis
With Core Attributes, Equipment, Weapons, Magic, and Consumables modernized in v5.0, Hikayat's enemy system still runs on a thin legacy backbone with seven verified structural cracks:

1. **Tiny, Conflated Static Roster (`mechanics/combat/enemy_profiles.py`):**
   - `SCENARIO_ENEMY_TEMPLATES` only defines **5–8 static templates per genre** and collapses species, combat role, and genre into 26 flat `"archetype"` strings (`Brute`, `Skirmisher`, `Security Drone`, `Chrome Cyberhound`, etc.).
   - There is no reusable semi-procedural **Species Chassis** layer separate from **Combat Role**, so a *Goblin* has no durable species identity (nimble physical combatant, basic melee/ranged gear, pack morale) that can compose cleanly across roles (*Skirmisher*, *Marksman*, *Stalker*, *Shaman*).
2. **Dead `combat_loadout` Attachment (`mechanics/combat/loadouts.py` vs `mechanics/combat/enemy_turn.py`):**
   - `ensure_combatant_loadout()` attaches a 3-slot `combat_loadout` to every enemy, **but `enemy_turn.py` never reads or executes `combat_loadout`**.
   - Enemies only branch on 6 generic intent strings (`heavy`, `magic`, `ambush`, `defensive`, `swarm`, `basic`) and ~8 static weapon/armor dicts, completely disconnected from v5.0 weapon archetypes/range bands, armor `type_dt` matchups, real spells (`mechanics/magic/spells/`), and combat consumables (`mechanics/items/consumables/`).
3. **Legacy Pre-v5.0 Taxonomy, Thin Affixes & Unmigrated Anomalous Vitals (`mechanics/combat/enemies.py` & `mechanics/world/anomalies/anomaly_engine.py`):**
   - `derive_taxonomy_weaknesses()` still emits legacy strings (`shock`, `poison`, `acid`, `cold`, `stabbing`, `magical`, `aoe`) instead of canonical `mechanics/system/elements.py` channels/elements, and `AFFIX_REGISTRY` only holds 8 affixes.
   - `anomaly_engine.py::instantiate_enemy_from_blueprint()` still uses pre-v5.0 flat vitals (`base_hp_by_rank = {1: 42..5: 300} + (lvl - 1) * 18`), flat `atk_bonus = 4 + t_rank * 2`, and unclamped `stat_weights` multipliers rather than routing through `mechanics/attributes/`.
4. **No General Procedural Enemy Name Engine (`content/namegen/`):**
   - `content/namegen/` generates people, places, organizations, and anomalous entities, but has **no general enemy naming engine**. Non-anomalous enemies only get `"{Affix} {Template Name}"` (`"Goblin Skirmisher #1"`), with no clan/corp/mod descriptors or named Elite/Boss epithet/title grammars.
5. **Loot, Pack Composition & Custom-Spawn Disconnect (`mechanics/combat/reconcile.py`, `enemies.py`):**
   - `award_post_combat_auto_loot()` rolls unrelated random items instead of dropping gear/consumables the enemy actually wielded/carried (WYSIWYG).
   - `generate_balanced_encounter()` picks unrelated random templates per enemy slot instead of coordinated packs (e.g., Goblin Skirmisher + Goblin Archer + Goblin Shaman).
   - Custom/LLM-spawned enemy names that don't exact-match a template silently fall back to `"Brute"` mundane humanoid.
6. **Hostile-to-NPC Discontinuity for Sapient Foes & Folklore Entities:**
   - Sapient anomalies, canonical folklore figures, and named faction officers have no lightweight NPC identity block during combat—so talking them down, sparing them, or pacifying them loses their personality, traits, and intrinsic stats or forces ad-hoc LLM improvisation.
7. **Incomplete Fog-of-War, Sparse Narrator Silhouettes & No Cross-Genre Bestiary:**
   - `api/routes/adventure/enrichment.py` (lines 610–622) only enforces weakness/resistance Fog-of-War sanitization for Anomalous Incursions, leaking raw arrays for other genres.
   - `game_engine/prompts/context.py::_describe_tracked_entity()` omits qualitative weapon, armor, species, and affix cues.
   - Only Anomalous Incursions has an Encyclopedia (`EncyclopediaSubTab.jsx` / `user_folklore_codex`); all other genres have no Bestiary progression.
8. **Folklore Codex Early-Reveal Bugs & UI Parity Gaps:**
   - `api/routes/encyclopedia.py` never gates `debug_reveal_all_info` through `resolve_actor_debug_reveal_all(request, eff_uid)`, and `mechanics/world/folklore/folklore_codex.py:838-842` blindly flips all 50 folklore entries to `stage = "contained"` whenever that setting flag is truthy.
   - `folklore_codex.py:775-787` merges account-wide `user_folklore_codex` + `user_patron_compendium` straight into brand-new Turn 1 sessions without checking `first_session_id`/`first_turn` provenance or separating active-campaign discovery from lifetime account history.
   - Even on first `sighted` (or while disguised), `folklore_codex.py:939-990` exposes true canonical name, subtitle, tradition, disposition, temperament, appearance, and sensory omen; `EncyclopediaSubTab.jsx` also renders raw uppercase English elements and has a `truncate` violation on line 254.
9. **Civilian vs. Anomalous Entity Bug (Four Compounding Root Causes):**
   - Four unsynced incorporeal predicates exist across `mechanics/combat/formulas.py`, `enemies.py`, `awakened_resonance.py`, `buildcraft_hooks.py`, and `anomalous_npc_tags.py` (plus `folklore_codex.py:567` defaulting missing `physicality` to `"ethereal"`), causing corporeal anomalies to be falsely treated as untouchable.
   - `anomalous_npc_tags.py:1630-1670` bypasses v5.0 combat math entirely (`randint(8, 14)` and hard-caps civilian damage vs. anomalies at `min(10, raw * 0.42)` forever regardless of level, stats, or weapon).
   - `is_supernatural_anomalous_entity()` (`anomalous_npc_tags.py:1246`) reads `target.get("categories")` (plural) while `enemies.py` writes `category` (singular) and defaults to `True`, misclassifying human hostiles.
   - Civilian Branch A ignores the weapon's damage channel, blocking even gifted elemental/anomalous gear or throwables.

### 1.2 Goals
1. **Unified Procedural Stats & Vitals:** Route all enemies—including Anomalous blueprints—through the v5.0 `mechanics/attributes/` spine (`1–10` Core Attributes, unified `compute_role_vitals()`, chapter soft-gating, and level-scaled budgets) with species biases and zero double-dipping between real gear and virtual scaling.
2. **Semi-Procedural 3-Axis Enemy Taxonomy Across All 10 Genres:** Separate **Species Chassis** (`content/json/enemies/species/<genre>.json`), **Combat Role** (`roles.json`), and **Tier / Elemental / Affix Variants** (`affixes.json`, 24 canonical affixes) on the 15-type `mechanics/system/elements.py` wheel so every archetype stays lore-consistent yet richly varied.
3. **Option A Hybrid Equipment + Real Move/Spell/Consumable Execution:** Armed foes roll real v5.0 combat-slot gear (`Main Weapon`, optional `Off-Hand/Shield`, `Armor`, plus `0–2` combat consumables) while beasts/swarms/constructs use anatomical profiles on the same `additive_v2` model. `enemy_turn.py` actually executes procedural `combat_loadout` moves, spells, consumables, and species/role-themed boss telegraphs via `mechanics/enemies/ai.py`.
4. **Expanded Procedural Enemy Name Engine:** Add `content/namegen/enemy_names.py` + `content/json/enemies/name_grammars.json` supporting genre/clan/corp descriptive names for Tier 1–2 foes and proper-name + epithet + title grammars for Tier 3–5 Elites/Bosses across 5 locales.
5. **Full Anomalous Blueprint Parity & Lightweight `npc_capable` Enemy Bridge (Zero 18-Slot Bloat):** Bring Track A (34 procedural anomaly forms) and Track B (50 canonical folklore entries) to full mechanical parity with the holistic enemy overhaul (unified stats/vitals, Option A hybrid/anatomical gear, procedural move kits, AI execution, 15-type elements, namegen, silhouettes, singular persistence) while keeping Taboos, Pacification, Vessel Tethers, Disguises, Dialogue Traps, Omen Paradoxes, and Containment Vault strictly unique to Anomalous scenarios. Attach a compact `npc_identity` + deterministic `intrinsic_profile` to sapient anomalies/folklore entities and named sapient elites/bosses, powering opposed mid-combat Parley/Calm/Intimidate checks and lazy atomic `promote_enemy_to_npc()` hydration strictly on explicit non-contained surrender/sparing/pacification/befriending.
6. **Holistic Cross-System Polish & Model 1 Dual-Layer Codexes:** Coordinated encounter packs, WYSIWYG loot drops, smart custom/LLM enemy name classification, qualitative narrator silhouettes (zero stat leaks), all-scenario Fog-of-War tactical combat HUD, Model 1 dual-layer codexes (**strict per-session live Fog-of-War** + explicit read-only **`Account Archive` toggle**) for **both** Folklore Codex and Bestiary, fixes for all 3 Folklore Codex early-reveal bugs, and 5-locale parity.
7. **Unified Incorporeal & Civilian Combat Math Fix:** Establish a single canonical `is_incorporeal_combatant()` predicate locking `form ↔ physicality` 1-to-1, fix `is_supernatural_anomalous_entity()`, retire the legacy `randint(8, 14)` / `min(10)` civilian hack, and route Civilians through real v5.0 combat math with a visible **`Unawakened`** trait badge (`100%` vs. humans, `-50%` uncapped mundane DMG vs. corporeal anomalies, `0 dmg` → Spotter Assist vs. genuinely incorporeal anomalies, bypassed naturally by elemental/anomalous weapons or flasks).

### 1.3 Non-Goals
- **No 18-Slot Clothing/Wardrobe Rolling on Enemies:** Armed enemies roll strictly combat-relevant slots (`Main Weapon`, optional `Off-Hand Weapon`/`Shield`, `Armor`, `0–2` combat consumables). `npc_capable` enemies carry a 1-line `outfit_summary` string used lazily upon NPC promotion.
- **No Replacing Canonical Folklore Codex or Anomaly Mechanics:** All 50 canonical folklore entries, 34 procedural anomaly forms, Vessel Tethers, Taboos, Disguises, and 12-element Stability/Breach mechanics remain intact; only stat/vital/loadout generation and `npc_capable` bridging unify onto `mechanics/enemies/`.
- **No Enemy Breakpoints or Tier-11 Apex:** Per the v5.0 Core Attributes spec, `4 / 7 / 10` Breakpoints apply to Players and Companions only, and Tier-11 Apex is Player-only. Enemies rely on `1–10` Core Attributes, gear/anatomical traits, affixes, and procedural moves.
- **No Supernatural Magic in Mundane Scenarios:** `high_school_drama`, `slice_of_life`, and `nuclear_post_apocalypse` remain strictly `0-MP` (`is_mundane_combat_scenario == True`), using mundane/improvised/ballistic kits and non-magical affixes/consumables.
- **No Bestiary Tracking in Debug Combat Sim:** `is_combat_sim_enemy == True` foes never mutate `user_bestiary_codex`.

### 1.4 Anti-Goals (Hard Failure Conditions)
- Double-dipping real gear stats on top of `scale_virtual_loadout` bonuses such that L1–L50 enemies blow past v5.0 combat damage bands (minion `6–10%`, elite `12–18%`, boss `22–32%` net hit vs player HP).
- Raw HP/MP/DT/ATK/AP integers, DC values, `[ITEM_JSON]`/`[GEAR_JSON]`/`[SPELLBOOK_JSON]`/`[CONSUMABLE_JSON]` tags, or unrevealed Fog-of-War weaknesses leaking into LLM prose or UI payloads.
- Direct layer inversions (`mechanics/enemies/` directly importing `db/`, `services/`, `api/`, or `fastapi`; `db/` importing `services/` or `api/`). *(Transitive `db` import via existing `mechanics/items/__init__.py` → `consumables/metadata.py` is accepted without out-of-scope refactoring `[Design Call]`.)*
- Breaking legacy facade callers of `mechanics.combat.enemies`, `mechanics.combat.enemy_profiles`, `db.__init__`, or `content.namegen`.
- Horizontal scrollbars (`overflow-x-auto`/`overflow-x-scroll`) or `truncate` on static UI labels in Bestiary or Tactical Combat HUD across all 5 locales or elevated `--ui-text-scale`.
- Missing locale keys in `localization/{en,pl,ms,de,zh}.py` or `web/src/locales/{en,pl,ms,de,zh}.json`.
- Personal/machine-local path leaks in any tracked file.

### 1.5 Constraints & Repository Invariants
- Every new/edited Python module starts with `from __future__ import annotations`, explicit `typing` imports, no shadowed local imports, and no branch-only bindings (`python scripts/static_check.py --changed` → `0` new findings).
- Keep logic modules cohesive (~220–600 lines; well below ~800–1,500L). Pure static JSON catalogs live exclusively under `content/json/enemies/`.
- All `async def` FastAPI routes run synchronous DB/engine helpers through `await adb(...)` inside coarse `ReadUnitOfWork` / `UnitOfWork` closures and enforce `verify_user_access` / `verify_session_participant`.
- Strict mode (`HIKAYAT_STRICT=1`) stays active; tests isolate SQLite via `db.use_temporary_db()` / `db.isolate_simulation_db()`.
- Calling `content.data_paths.clear_catalog_caches()` clears the new `load_enemies_catalog()` cache as well.
- Rebuild and verify `web/dist/` after `web/src/` changes (`npm run lint`, `npm run lint:tests`, `npm test`, `npm run build`).

---

## 2. Approaches Considered & Confirmed Decisions

### 2.1 Architectural Approaches Evaluated

| Approach | Summary | Trade-offs | Decision |
| :--- | :--- | :--- | :--- |
| **Approach 1 — Dedicated `mechanics/enemies/` + Split `content/json/enemies/` + Account-Wide Bestiary** | Pure Layer-2 package mirroring `mechanics/attributes/`, split JSON catalogs, account-wide `user_bestiary_codex` mirroring `user_folklore_codex`. | Cleanest 4-layer separation, JSON-extensible, lean modules, proven rollback-safe codex persistence. | **Base Selected** |
| **Approach 2 — `mechanics/combat/enemy_gen/` + Per-Campaign `session_bestiary`** | Keeps generator inside `combat/` and scopes Bestiary per save in `SESSION_TABLE_REGISTRY`. | Fresh per-run discovery, but heavy save/rollback table wiring and couples non-combat readers to `mechanics/combat/`. | Rejected |
| **Approach 3 — Unified "Living Combatant" Full 18-Slot NPC Fusion** | Rolls full NPC profiles + 18-slot gear on every armed enemy. | Seamless surrender/recruitment, but severe overhead/bloat on disposable mobs and poor fit for monsters/constructs/swarms. | Partially Adopted (No 18-slot) |
| **Approach 1+ (Hybrid)** | **Approach 1 Core + Selective Lightweight `npc_capable` Enemy Bridge + Full Anomalous Parity + Model 1 Dual-Layer Codexes** (combat-slot gear only + compact `npc_identity` & `intrinsic_profile` for sapient/folklore/named elites + lazy `promote_enemy_to_npc()`). | Captures Approach 3's narrative/social richness for sapient folklore & named foes with zero 18-slot overhead on mobs, unifies Anomalous & Folklore parity, and guarantees spoiler-free fresh runs with lifetime archiving. | **Selected (User Confirmed)** |

### 2.2 Confirmed Decisions & Design Calls

| Topic | Decision / Call | Source |
| :--- | :--- | :--- |
| **Equipment & Gear Model** | **Option A — Hybrid Real Gear + Anatomical Profiles**: armed/sapient foes synthesize real v5.0 combat-slot gear & consumables; beasts/swarms/constructs use anatomical profiles on `additive_v2`. | User Confirmed |
| **Holistic Polish & Persistence Scope** | **Scope 2**: Coordinated packs, WYSIWYG loot, custom/LLM enemy classifier, narrator silhouettes, all-scenario Fog-of-War tactical combat HUD, AND persistent cross-genre Bestiary Codex. | User Confirmed |
| **Architecture & NPC-Capable Bridge** | **Approach 1+**: Dedicated `mechanics/enemies/` package + split `content/json/enemies/` + selective lightweight `npc_capable` envelope (zero 18-slot gear) + lazy `promote_enemy_to_npc()`. | User Confirmed |
| **Anomalous Species vs Blueprints (Option c + Full Parity)** | Supernatural anomalies & canonical folklore stay on `generate_anomaly_blueprint()` → `anomalous_bridge.py` (gaining full unified stats/vitals, Option-A hybrid/anatomical gear, procedural move kits, AI execution, 15-type element parity, `npc_capable`, namegen, silhouettes, and singular persistence) and track in **Folklore Codex + Field Log + Vault** (with Taboos, Pacification, Tethers, Disguises, Dialogue Traps, Omen Paradoxes, and Vault strictly unique to Anomalous scenarios). `anomalous_incursions.json` defines 8–10 hostile human/faction species (Cultists, Syndicate, Rogue Exorcists, Relic Smugglers, etc.) tracked in Bestiary. | User Confirmed |
| **Lazy `promote_enemy_to_npc()` Triggers & `non_lethal_ko`** | `contained_via_parley` anomalies stay **Vault-only** (never auto-promoted to Contacts). `non_lethal_ko` foes do **not** auto-promote to Contacts and increment `times_defeated` in Bestiary. `promote_enemy_to_npc()` triggers strictly on explicit non-contained surrender, sparing, non-Vault pacification, befriending, or recruitment of `npc_capable` foes (never on lethal kill, KO, Vault capture, or Combat Sim). | User Confirmed |
| **Codex Discovery Model (Model 1 — Both Folklore Codex & Bestiary)** | Dual-layer **Per-Session Live Fog-of-War** (default `archive_mode="session"`, starts strictly at `0` on every new adventure, 100% turn-rollback safe, powers live recognition perks) + explicit read-only **`Account Archive` toggle** (`archive_mode="account"` browsing lifetime `user_folklore_codex` / `user_bestiary_codex`). | User Confirmed |
| **Folklore Codex Early-Reveal Bug Fixes & Polish** | Strict `resolve_actor_debug_reveal_all` operator gate (stamping `debug_revealed: True` instead of faking `"contained"`), disguise-safe 4-stage reveal (`undiscovered` → `sighted` cover/omen only → `verified` full lore/elements/moves/taboo → `contained`), 5-locale element skins + observed moves + `truncate` fix in `EncyclopediaSubTab.jsx`, and singular folklore session re-encounter persistence. | User Confirmed |
| **Mid-Combat Opposed Parley** | Route Parley/Calm/Persuade/Intimidate through `combat_parley`; for `npc_capable` foes use `compute_opposed_social_target` + `compute_difference_chance` with `raw_social_mod = clamp(-4, +4, -round(total_bonus / 15))`. | `[Design Call]` |
| **Direct Layer Purity** | Zero direct `db`/`services`/`api`/`fastapi` imports inside `mechanics/enemies/` (accepting existing transitive `db` import inside `mechanics/items/consumables/metadata.py`). | `[Design Call]` |
| **Anti-Double-Dip Calibration** | Normalize synthesized gear `atk_bonus`/`matk_bonus`/`base_dt`/`base_magic_dt` around `scale_virtual_loadout()` budgets (`0.85x–1.25x` bounded envelope) so real weapon/armor traits drive combat without breaking v5.0 damage bands. | `[Design Call]` |
| **Bestiary Mastery Perk** | Reaching `mastered` stage in the **current session** (`>= 3` defeats/pacifications OR Tier 3+ Elite/Boss defeat + `analyzed`) auto-reveals **1 canonical weakness on Round 1** in subsequent encounters with that `species_id` within the active campaign (100% rollback-safe, zero cross-campaign spoiler leaks). | `[Design Call]` |
| **Consumable Budget & WYSIWYG Rule** | Tier 1: `0` consumables; Tier 2 armed humanoid: `0–1` (25% chance); Tier 3 armed elite: `1`; Tier 4–5 armed boss: `1–2`. If an enemy uses a consumable mid-fight, it is removed from `carried_consumables` and cannot drop on death. | `[Design Call]` |
| **5-Pillar Species Chassis + Lineage Inheritance** | Organize species into `physiology`, `nature`, `cognition`, `appearance_profile` (compositional per-specimen descriptions), and `combat_chassis`, inheriting baseline traits/immunities from ~12 base lineages in `content/json/enemies/_lineages.json` plus chassis-derived status immunities and leader-death morale cascades. | User Confirmed |
| **Civilian vs. Anomalous Unified Fix** | Single canonical `is_incorporeal_combatant()` syncing `form ↔ physicality`; retire legacy `randint(8, 14)` / `min(10)` cap and route Civilians through `ally_turn.py` + `calculate_tactical_damage()`; apply visible **`Unawakened (Mundane vs. Anomaly: -50% DMG · Cannot harm Incorporeal)`** trait badge (`100%` vs. humans, `0.50×` mundane vs. corporeal anomalies with no 10 HP cap, `0 dmg` → Tactical Spotter Assist vs. genuinely incorporeal anomalies, bypassed naturally by infused/elemental weapons or flasks). | User Confirmed |
| **WYSIWYG Loot & Anatomical Salvage (`/grill-me`)** | **Curated WYSIWYG Spoils** — retain the clean `1 equipment + 1 consumable` cap per encounter (plus caster spellbooks on Elite/Boss and guaranteed `1` signature piece on Bosses), drawn directly from defeated foes' wielded gear / unconsumed consumables, or lineage/species **anatomical salvage drops** for beasts/constructs. | User Confirmed |
| **Enemy Consumable AI Bounds (`/grill-me`)** | **Capped & Readable** — max `1` heal consumable per enemy per fight (triggered at `<= 40% HP`, heal capped at `<= 30%` enemy `max_hp`), buffs/throwables cost their turn action, Hard-CC/Stagger blocks use, and carried consumables display on the Tactical Enemy Card for player counterplay. | User Confirmed |
| **Promoted `npc_capable` Scene Presence (`/grill-me`)** | **Stays On-Screen for Follow-Up** — moves cleanly from `nearby_enemies` into `current_npcs` (wary/yielded state) so the player can immediately interrogate, bargain, befriend, or dismiss them on the next turn before normal CastPlanner/departure rules apply. | User Confirmed |
| **Size & Locomotion Combat Math (`/grill-me`)** | **Clean Passive Modifiers (Zero Soft-Locks)** — `size_class` tunes EVA, poise/knockdown res, cleave, and weapon mass; `winged`/`hovering` gain melee EVA (`+6`), ground/earth trap immunity, and `+15%` vulnerability to ranged/wind/electric without ever blocking melee hits; `aquatic` ignores `Soaked` penalties (`+10%` rain/water EVA); `phasing` ignores cover; `burrowing` resists ranged cover fire on ambush. | User Confirmed |
| **Genre-Skinned Bestiary Labels (`/grill-me`)** | Available across all 10 genres with 5-locale genre-aware tab titles: `"Bestiary"` (Fantasy/Dark Fantasy/Isekai/Steampunk/Post-Apoc), `"Threat Dossier"` (Cyberpunk/Sci-Fi), `"Hostile Factions"` (Anomalous Incursions beside Folklore Codex), and `"Adversaries"` (High School Drama / Slice of Life). | User Confirmed |
| **Custom/LLM Enemy Bestiary Credit (`/grill-me`)** | **Mapped Canonical Species Only** — credit Bestiary whenever `classify_custom_enemy_spec()` matches a canonical `species_id`; skip Bestiary writes for unclassifiable one-off fallback names so `[Discovered / Total]` stays clean. | User Confirmed |
| **Singular Folklore Re-Encounter HP (`/grill-me`)** | **Same-Day Injury Continuity, Full Recovery Next Day** — same in-game day re-encounter retains remaining HP floored at `>= 30% max_hp` (plus level, moves, unmasked state, and revealed weaknesses); later days restore `100%` HP/MP while keeping all build/discovery continuity. | User Confirmed |
| **Delivery Cadence** | **2 Milestones**: M1 stabilizes core generation, gear/moves, AI execution, namegen, packs, WYSIWYG loot, Anomalous Blueprint & Folklore parity, Civilian vs. Anomalous fix, and `npc_capable` bridge against `simulate_combat.py`; M2 ships `v82` Model 1 dual-layer Bestiary & Folklore Codex DB/API/UI, early-reveal bug fixes, all-scenario Fog-of-War HUD, narrator silhouettes, and 5-locale parity. | `[Design Call]` |

---

## 3. Layer 1 — Split Static Catalogs (`content/json/enemies/`) & Procedural Enemy Name Engine

### 3.1 Catalog Registration (`content/data_paths.py`)
- Add `ENEMIES_CATALOG_DIR: Path = JSON_DIR / "enemies"`.
- Register `"enemies"` in `DIRECTORY_CATALOG_KEYS` and `ALL_CATALOG_PATHS`.
- Add `@functools.lru_cache(maxsize=1) def load_enemies_catalog() -> Dict[str, Any]` (re-exported by `content/__init__.py` and cleared inside `clear_catalog_caches()`).
- Loader merges:
  - `_meta.json` (schema version, canonical genre family list, scenario-key-to-family alias table covering all 21 keys in `scenarios.json` including `nsfw_*`, `furry_*`, and `anomalous_high_school*`),
  - `_lineages.json` (~12 base lineage templates — e.g., `humanoid`, `goblinoid`, `canid`, `undead`, `construct`, `robot`, `cyborg`, `demon`, `fae`, `aberration`, `spirit`, `swarm` — defining shared baseline affinities, status immunities, default `physicality`, and salvage drop pools inherited by species before per-species overrides),
  - `roles.json`,
  - `affixes.json`,
  - `packs.json`,
  - `name_grammars.json`,
  - `species/<genre_family>.json` for all 10 genre families (`fantasy`, `dark_fantasy`, `isekai_fantasy`, `sci_fi`, `cyberpunk`, `steampunk`, `postapoc`, `highschool`, `slice_of_life`, `anomalous_incursions`).

### 3.2 Canonical 10 Combat Roles (`content/json/enemies/roles.json`)
Every enemy pairs a Species Chassis with one compatible Combat Role:

| `role_id` | Legacy Archetype Bridge | Primary / Forbidden Stats | Typical Gear / Kit | AI Opening & Behavior |
| :--- | :--- | :--- | :--- | :--- |
| `skirmisher` | `Skirmisher` | `AGI, LUK` / `INT, CHA` | Light 1H melee or thrown, light armor | Flanks, mobile pressure, routes when morale breaks |
| `brute` | `Brute` | `STR, END` / `INT` | Heavy 2H or blunt/hack, medium armor | Targets highest-STR frontline, heavy windups & poise shred |
| `marksman` | `Security Drone` / `Scrap-Scavenger` | `PER, AGI` / `CHA` | Bow, crossbow, rifle, pistol, shotgun | Keeps ranged band, targets exposed/low-DT foes |
| `vanguard` | `Guardian` | `END, STR` / `AGI` | 1H + Shield or heavy plate/carapace | Taunts, braces defensively, protects frail pack allies |
| `stalker` | `Stalker` | `PER, AGI` / `CHA` | Dagger, katana, rapier, claws, light armor | Dives `<25% HP` wounded allies, AP ambush & bleed |
| `caster` | `Caster` | `INT, PER` / `STR` | Wand/staff/focus or innate magic, robe | Real spells (`SPELL_REGISTRY`/procedural), Overcast at T3+ |
| `support` | `Caster` (support) | `INT, CHA` / `STR` | Staff/alchemical kit/med-rig, light/robe | Heals wounded allies (`<50% HP`), buffs/cleanses pack |
| `swarmer` | `Void Swarm` | `AGI, LUK` / `CHA, INT` | Anatomical swarm attacks | Multiplies/heals, applies `Swarmed` accuracy debuffs |
| `controller` | `Netrunner Spec-Op` / `Psionic Alien` | `INT, PER` / `STR` | Neural deck/psionic/curse kit | Debuffs (`Disrupted`, `Exposed`, `Blinded`), status setups |
| `brawler` | `Campus Bully` / `Rival Debater` | `STR, END` or `CHA, INT` | Mundane improvised/unarmed/baton, clothes | Strictly `0-MP` mundane brawls, non-lethal in school zones |

### 3.3 Semi-Procedural Species Chassis (`content/json/enemies/species/<genre>.json`)
Target **10–14 rich species chassis per genre (~110+ total)** across all 10 genre families (preserving every legacy template name as a recognizable species/role combo so existing story references stay coherent). Each species JSON entry is organized into **5 orthogonal pillars** (`physiology`, `nature`, `cognition`, `appearance_profile`, `combat_chassis`) inheriting baseline defaults from `_lineages.json`:

```json
{
  "species_id": "fantasy_goblin",
  "display_name": "Goblin",
  "genre_family": "fantasy",
  "locales": {
    "en": {"name": "Goblin", "lore": "Wiry, opportunistic tunnel-raiders who overwhelm lone travelers with numbers and dirty tricks."},
    "pl": {"name": "...", "lore": "..."},
    "ms": {"name": "...", "lore": "..."},
    "de": {"name": "...", "lore": "..."},
    "zh": {"name": "...", "lore": "..."}
  },
  "physiology": {
    "lineage": "goblinoid",
    "body_plan": "humanoid",
    "physicality": "corporeal",
    "size_class": "small",
    "locomotion": "bipedal",
    "essence": "mundane"
  },
  "nature": {
    "temperament": "opportunistic",
    "activity_window": "nocturnal",
    "biomes": ["wilderness", "dungeon", "ruins", "forest", "caves"],
    "seasonal_tags": ["temperate", "nocturnal"],
    "weather_affinity": ["fog", "overcast"],
    "social_structure": "warband",
    "morale_profile": {"band": "cautious", "can_surrender": true}
  },
  "cognition": {
    "sapience": "sapient",
    "communication": "broken_speech",
    "tactical_intellect": "cunning"
  },
  "appearance_profile": {
    "builds": ["hunched and wiry", "lean and sinewy", "compact and scarred"],
    "surfaces": ["mottled moss-green skin", "soot-smudged olive hide", "ash-gray scarified skin"],
    "features": ["sharp yellow eyes and notched ears", "crooked grinning fangs", "bandaged talons and soot streaks"],
    "sensory_tells": ["smells of damp iron and tallow", "nervous teeth-clicking", "low rasping chuckles"]
  },
  "combat_chassis": {
    "gear_mode": "armed",
    "npc_capable_default": "elite_plus",
    "stat_bias": {"AGI": 1, "LUK": 1, "STR": -1, "END": -1},
    "allowed_roles": {"skirmisher": 40, "marksman": 30, "stalker": 15, "caster": 10, "brute": 5},
    "role_essence_overrides": {"caster": "primal"},
    "weapon_constraints": {
      "allowed_archetypes": ["dagger", "shortsword", "cleaver", "spear", "bow", "crossbow", "throwing", "mace"],
      "caster_archetypes": ["wand", "staff"],
      "max_mass": "medium"
    },
    "armor_constraints": {"allowed_archetypes": ["clothes", "leather"], "allow_shield": true},
    "consumable_policy": {"min_tier": 2, "chance_t2": 0.25, "families": ["healing", "throwable"]},
    "canonical_resistances": [],
    "canonical_weaknesses": ["fire"],
    "canonical_immunities": [],
    "salvage_drops": [],
    "signature_moves": [
      {
        "id": "goblin_ankle_slash",
        "name": "Ankle-Hobble",
        "category": "attack",
        "intent_code": "ambush",
        "mana_cost": 0,
        "cooldown": 3,
        "damage_mult": 1.10,
        "damage_type": "physical",
        "attack_subtype": "slash",
        "status_ailment": "Slowed [2 turns]",
        "target_type": "single_enemy"
      }
    ]
  },
  "name_culture": "goblinoid"
}
```

- **Anatomical & Hybrid Species** (`gear_mode: "anatomical"` or `"hybrid"`) additionally include `"anatomical_profile"`:
  - `natural_weapons`: 1–2 attacks with `name`, `attack_types`, `damage_types`, `range_band` (`melee`|`reach`|`ranged`), `crit_bonus`, `armor_penetration`, optional `on_hit_status`.
  - `natural_armor`: `name`, `armor_type` (`leather`|`plate`|`composite`|`magic_robe`|`unarmored`), `base_dt`, `base_magic_dt`, `type_dt` (additive_v2 signed deltas), `block_chance`, `eva_bonus`.
  - Example: `fantasy_dire_wolf` (`anatomical`: *Rending Fangs*, *Thick Pelt*), `steampunk_clockwork_automaton` (`anatomical`: *Pneumatic Piston*, *Riveted Brass Hull*), `cyberpunk_street_samurai` (`hybrid`: real *Katana* + *Subdermal Chrome Weave*).
- **Example Genre Breadth:**
  - `fantasy` / `isekai_fantasy`: Goblin, Orc, Bandit/Mercenary, Skeleton, Shade Knight, Dire Wolf, Giant Spider, Gargoyle, Arcane Golem, Corrupted Treant, Void Specter, Slime, Wyvern/Drake, Dark Elf.
  - `dark_fantasy`: Heresy Inquisitor, Flayed Penitent, Blood Hag, Grave Rotter, Flesh Abomination, Plague Swarm, Bone Knight, Cinder Cultist, Carrion Hound, Weeping Revenant.
  - `sci_fi`: Void Parasite, Sentry Drone, Alien Swarm-Drone, Rogue Security Mech, Xeno-Stalker, Cyborg Mercenary, Nanite Swarm, Psionic Alien, Space Pirate, Cryo-Turret Automaton.
  - `cyberpunk`: Enforcer Drone, Chrome Cyberhound, Corporate Operative, Street Samurai, Netrunner Phantom, Synth-Thug, Heavy Borg, Booster-Ganger, Combat Medic-Rig, Black-ICE Construct.
  - `steampunk`: Clockwork Automaton, Steam-Exo Enforcer, Brass Gutter-Sniper, Aether Chemist, Pneumatic Smasher, Smog Specter, Airship Corsair, Galvanic Hound, Boiler Golem, Clockwork Swarm.
  - `postapoc`: Irradiated Mutant, Scrap-Metal Construct, Feral Wastelander, Rad-Scorpion, Wasteland Raider, Toxic Abomination, Mutated Bear, Mire-Stalker, Dust-Sniper, Salvage Hound.
  - `highschool`: Rival Debater, Campus Bully, Hall Monitor, Gossip Monger, Delinquent Striker, Varsity Hothead, Rogue Club Captain, Security Prefect, Overworked Proctor, Alley Scrapper *(strictly 0-MP, non-lethal; strict mundane/athletic/school-life/improvised gear & loot filtering — e.g., wooden shinai, baseball bat, varsity jacket, energy drink, snacks; zero lethal blades or firearms unless an anomalous/urban-crime threat modifier is explicitly active; supernatural mascot/possessed variants gated off mundane realism unless anomaly/fantasy modifier is active)*.
  - `slice_of_life`: Street Thug, Debt Collector, Nightclub Bouncer, Moto Punk, Pool-Hall Hustler, Gym Brawler, Stray Alley Hound, Pickpocket, Dockside Bruiser, Back-Alley Guard *(strictly 0-MP; strict mundane/athletic/street/improvised gear & loot filtering — e.g., bats, jackets, energy drinks, snacks; zero lethal blades or firearms unless an anomalous/urban-crime threat modifier is explicitly active)*.
  - `anomalous_incursions`: **8–10 hostile human/faction species** (*Rift-Cult Fanatic*, *Cult Blood-Scribe*, *Syndicate Relic Enforcer*, *Syndicate Netrunner*, *Rogue Exorcist*, *Relic Smuggler*, *Touched Zealot*, *Black-Ops Contractor*, *Veil Mercenary*, *Occult Arsonist*) — armed with real v5.0 anomalous weapons, armor, and consumables, coordinated into faction packs, and tracked in **Bestiary**. All 50 canonical folklore entries & 34 procedural supernatural anomaly forms run through `generate_anomaly_blueprint()` + `anomalous_bridge.py` (with full v5.0 stats/vitals/gear/move/AI parity) and track exclusively in **Folklore Codex + Field Log + Vault**.

### 3.4 Expanded Affix Registry (`content/json/enemies/affixes.json` — 24 Canonical Affixes)
Expand from 8 legacy affixes to **24 genre-compatible, canonical-element affixes**, preserving all 8 legacy names (`Volatile`, `Overclocked`, `Vampiric`, `Phasing`, `Corrosive`, `Grounded`, `Hydro-Shielded`, `Tempest-Wreathed`) with canonicalized element keys (`shock` → `electric`, `poison`/`acid` → `bio`, `cold` → `ice`) and adding 16 new affixes:
- Elemental/Arcane: `Frostbitten` (`ice`), `Voltaic` (`electric`), `Venom-Gorged` (`bio`), `Umbral` (`dark`), `Sanctified` (`holy`), `Mind-Warped` (`psychic`), `Cinder-Clad` (`fire`), `Aether-Bound` (`arcane`).
- Tactical/Physical/Genre-True (valid in mundane/sci-fi/steampunk/postapoc too!): `Berserking` (+ATK, -EVA), `Armored-Plated` (+DT, -INIT), `Regenerating` (+5% HP/round, weak to `fire`/`bio`), `Thorns-Carapace` (melee thorns reflection), `Siphoning` (MP drain on hit), `Iron-Willed` (Hard-CC resistance), `Chem-Frenzied` (postapoc/cyberpunk stim boost), `Tactician` (buffs pack ACC/morale).
- Every affix defines strict compatibility rules (`allowed_essences`, `allowed_forms`, `allowed_categories`, `forbidden_categories`, `forbidden_weaknesses`, `allow_mundane: bool`), canonical grants (`resistances`, `weaknesses`, `immunities`), combat hook payloads, and 5-locale translations mirrored in `localization/{en,pl,ms,de,zh}.py::ENEMY_AFFIXES`.

### 3.5 Procedural Enemy Name Engine (`content/namegen/enemy_names.py` & `name_grammars.json`)
Add `content/namegen/enemy_names.py` (re-exported at `content/namegen/__init__.py`!) providing:
- `generate_enemy_name(species, role, tier_rank, *, affixes=(), scenario="fantasy", biome="", language="en", is_proper_named=None, rng=None) -> dict[str, Any]` returning `{"display_name", "base_name", "title", "is_proper_named", "clan_or_tag"}`:
  - **Tier 1–2 (Minion / Standard, generic):** Uses genre/species descriptive templates:
    - `[Optional Clan/Corp/Mod Prefix] + [Localized Affix] + [Species] + [Role Label]`
    - Examples: `"Red-Fang Goblin Marksman"`, `"Kuroda-Sec Sentry Drone"`, `"Soot-Crowned Clockwork Smasher"`, `"Rust-Jaw Wasteland Raider"`, `"Iron-Knuckle Alley Brawler"`.
    - Guaranteed to match `is_generic_enemy_name()` so multiple copies in a pack disambiguate cleanly (`"Red-Fang Goblin Skirmisher #1"`, `"#2"`).
  - **Tier 3 (Elite):** 50% descriptive elite title (*"Veteran Black-Tusk Orc Brute"*) / 50% proper-named for sapient species (*"Grishnak, Red-Fang Goblin Stalker"*, *"Sgt. Vance, Corp Heavy Vanguard"*).
  - **Tier 4–5 (Miniboss / Boss):** Always proper-named for sapient species (`"{ProperName} {Epithet}, {Species} {RoleTitle}"`, e.g., *"Grishnak the Iron-Jaw, Goblin Warboss"*, *"Inquisitor Malakor of the Ashen Watch"*, *"Director-Proxy Kurosawa 'Glass-Viper'"*) and Dread-Designation grammar for non-sapient monsters/constructs/mechs (`"{Designation} '{Callsign}' {Species}"`, e.g., *"MK-IX 'Siegebreaker' Clockwork Colossus"*, *"Blood-Scarred Alpha Dire Wolf"*).
  - **Phonetic Syllable Pools (`name_grammars.json`):** Distinct pools for `goblinoid`, `orcish`, `gothic_undead`, `arcane_fae`, `cyber_callsign`, `mech_serial`, `victorian_steam`, `wasteland_slang`, `urban_modern`, and `eldritch_anomaly`, plus 5-locale role/epithet dictionaries.
  - **Generic-Name Detector Upgrade:** `is_generic_enemy_name()` checks explicit `enemy.get("is_proper_named")` first when present, and falls back to species display names + role labels + `GENERIC_ENEMY_KEYWORDS` for string-only callers.

---

## 4. Layer 2 — Dedicated `mechanics/enemies/` Pure Package

- **Strict Layer-2 Purity:** Zero **direct** imports from `db/`, `services/`, `api/`, or `fastapi` anywhere inside `mechanics/enemies/` `[Design Call]`. (Transitive import of `db` through existing `mechanics/items/__init__.py` → `consumables/metadata.py` is accepted without out-of-scope refactoring.) All package exports are aggregated cleanly in `mechanics/enemies/__init__.py`.

| Module | Est. Size | Responsibilities |
| :--- | :---: | :--- |
| `mechanics/enemies/catalog.py` | ~220L | Cached typed accessors over `load_enemies_catalog()`, 21-scenario → 10-family resolution, species/role/affix/pack queries, legacy archetype bridging. |
| `mechanics/enemies/taxonomy.py` | ~420L | `_lineages.json` inheritance resolver, compositional `Species × Role × Element × Affixes` resolver, canonical `is_incorporeal_combatant()` syncing `form ↔ physicality`, chassis-derived status immunities, passive `size_class`/`locomotion` modifiers, `compose_enemy_appearance()`, canonical 15-type affinity merger, affix rolling, and word-boundary `classify_custom_enemy_spec()`. |
| `mechanics/enemies/stats.py` | ~260L | Unified `1–10` Core Attribute builder (species bias + role priorities), `compute_role_vitals()`, and Option A anti-double-dip gear/budget normalizer. |
| `mechanics/enemies/equipment.py` | ~400L | Real v5.0 combat-slot weapon/off-hand/shield/armor/consumable synthesizer (`gear_mode: armed/hybrid`), anatomical profile builder (`gear_mode: anatomical`), `visible_gear_summary`, and WYSIWYG loot extractor. |
| `mechanics/enemies/moves.py` | ~440L | Procedural 3–5 slot `combat_loadout` assembler (weapon/anatomical strike, species signature move, role tactic or real spell from `SPELL_REGISTRY`/`procedural.py`, Tier 3+ extra move, consumable actions, themed boss telegraphs). |
| `mechanics/enemies/ai.py` | ~380L | Deterministic tactical decision scorer (`select_enemy_action()`) executed by `enemy_turn.py`: handles cooldowns, MP/cantrip fallback, healing/buff/throwable consumables, ally triage, Overcast, and live intent updates. |
| `mechanics/enemies/packs.py` | ~320L | Biome/time/weather/season-weighted coordinated encounter pack generator + custom/LLM enemy hydrator. |
| `mechanics/enemies/npc_bridge.py` | ~280L | Selective `npc_capable` eligibility, lightweight `npc_identity` + deterministic `intrinsic_profile` attachment (zero 18-slot gear), mid-combat opposed social target export, `build_npc_promotion_payload()`, and symmetric `adapt_hostile_npc_for_combat()`. |
| `mechanics/enemies/anomalous_bridge.py` | ~220L | Unifies `anomaly_engine.py::instantiate_enemy_from_blueprint()` onto v5.0 vitals, `[1, 10]` stats, canonical move kits, and `npc_capable` identity for sapient/folklore anomalies without altering Folklore Codex/Tether/Taboo rules. |
| `mechanics/enemies/bestiary.py` | ~300L | 4-stage Bestiary progression (`undiscovered → sighted → analyzed → mastered`), current-session Mastered Round-1 recognition logic, and pure Layer-2 Bestiary API payload builder supporting `archive_mode="session" \| "account"`. |
| `mechanics/enemies/__init__.py` | ~100L | Package-root facade exporting public constants and functions in `__all__`. |

### 4.1 Canonical Taxonomy, Lineage Inheritance, Physiology & Appearance Composer (`taxonomy.py`)
- **Lineage Inheritance (`_lineages.json`):** Every species inherits baseline `taxonomy_categories`, `canonical_resistances`/`weaknesses`/`immunities`, chassis status immunities, default `physicality`, and `salvage_drops` from its `physiology.lineage` entry before merging species-specific overrides.
- **Single Canonical `is_incorporeal_combatant(target)`:** Locks `form ↔ physicality` 1-to-1 at spawn time (`corporeal ↔ corporeal`, `incorporeal ↔ non_corporeal`) and acts as the sole predicate across combat, spells, counters, and civilian rules — eliminating unsynced `is_ethereal`/`non_corporeal`/`incorporeal` drift.
- **Chassis-Derived Status Immunities:** Automatically derive `Bleeding`/`Poisoned` immunity from `lineage` (`construct`, `robot`, `incorporeal`) and `Demoralized`/`Confused`/verbal-Parley immunity from `cognition.sapience == "mindless"` — eliminating ad-hoc immunity drift.
- **Clean Passive `size_class` & `locomotion` Modifiers (Zero Soft-Locks):**
  - `size_class`: `tiny`/`small` gain EVA bonus and restrict heavy 2H mass; `large`/`huge` gain poise/knockdown resistance and cleave eligibility with slight EVA trade-off.
  - `locomotion`: `winged`/`hovering` gain melee EVA (`+6`), ground/earth trap immunity, and `+15%` vulnerability to `ranged`/`wind`/`electric` without ever blocking melee hits; `aquatic` ignores `Soaked` penalties (`+10%` rain/water EVA); `phasing` ignores cover; `burrowing` resists ranged cover fire on ambush.
- **Active Stealth & Ambush Chassis Hooks:** `mechanics/stealth/formulas.py::resolve_highest_npc_per()` and ambush/distraction checks read the 5-pillar chassis: `+1` to `+2` bounded sentry `PER` for `nocturnal`/keen-senses/optical-sensor species in matching night/dim light (`-1` for sluggish/dim-sighted), and `cognition.sapience == "mindless"` immunity to social distraction/bluff stealth tricks while remaining reactive to physical noise/movement.
- **Lazy Legacy Mid-Combat Hydrator `[Design Call]`:** `hydrate_legacy_enemy(enemy, scenario)` non-destructively upgrades pre-overhaul saves loaded mid-combat (canonicalizing legacy element strings, syncing `form ↔ physicality`, and filling safe default `size_class`/`locomotion`/`combat_loadout` without mutating active HP or injecting surprise gear).
- **Compositional Appearance Composer (`compose_enemy_appearance(species, equipped_items, affixes, rng)`):** Draws deterministically from `appearance_profile` (`builds`, `surfaces`, `features`, `sensory_tells`) so multiple specimens of the same species in a pack each receive distinct qualitative silhouettes (combined with visible gear/affix aura and `cognition.communication` mode — zero stat leaks).
- **Canonical 15-Type Affinities:** All resistances, weaknesses, and immunities resolve through `mechanics/system/elements.py::resolve_canonical_element()` (preserving physical subforms `slash`, `thrust`, `blunt` via `resolve_attack_subtype()`).
  - Merge order: `(1) Lineage baseline` → `(2) Form rules (incorporeal/swarm)` → `(3) Taxonomy category baseline` → `(4) Essence baseline` → `(5) Species canonical overrides` → `(6) Elemental infusion (if any)` → `(7) Affix grants`.
  - Conflict resolution invariant: `immunities` strip matching entries from `resistances` and `weaknesses`; `resistances` strip matching entries from `weaknesses` (except explicit species overrides).
- **Smart Custom/LLM Enemy Classifier (`classify_custom_enemy_spec(custom_name, custom_archetype, scenario)`):**
  - Tokenizes `custom_name` + `custom_archetype` with word-boundary regexes against:
    1. Exact/fuzzy species synonyms across the active genre family first, then cross-genre fallback (e.g., `"Frost Goblin Archer"` matches `species=fantasy_goblin`),
    2. Role keywords (`archer`/`sniper`/`gunner` → `marksman`, `shaman`/`mage`/`netrunner`/`witch` → `caster`, `assassin`/`rogue`/`stalker` → `stalker`, `knight`/`shield`/`warden`/`sentinel` → `vanguard`, `medic`/`cleric`/`alchemist` → `support`, `chief`/`brute`/`juggernaut` → `brute`),
    3. Elemental prefix tokens (`frost`/`cryo` → `ice`, `flame`/`pyro`/`cinder` → `fire`, `volt`/`storm` → `electric`, `venom`/`toxic`/`plague` → `bio`, `shadow`/`void` → `dark`, etc.).
  - Produces a lore-consistent species, role, and optional elemental infusion instead of defaulting to `"Brute"` mundane humanoid.

### 4.2 Unified Stats & Anti-Double-Dip Calibration (`stats.py` & `equipment.py`)
- **Core Attributes (`1–10`):** Built via `build_combatant_stat_sheet(level, legacy_arch, role_tier=role_tier, custom_primary=role.primary_stats, custom_forbidden=role.forbidden_stats)`, then nudged by `species.stat_bias` (preserving `[1, 10]` clamp and total budget fairness).
- **Unified Vitals:** Computed via `mechanics.attributes.compute_role_vitals(level, stats, role_tier=role_tier, is_mundane=is_mundane)` (with optional `species.hp_scale` clamped within `[0.80, 1.25]` and `±8%` individual variance).
- **Option A Gear Synthesis & Anti-Double-Dip Normalization:**
  1. Compute v5.0 reference budget `(target_atk, target_matk, target_dt, target_mdt, target_ap)` via `mechanics.attributes.scale_virtual_loadout(legacy_arch, level, tier_rank)`.
  2. **If `gear_mode == "armed"` or `"hybrid"`:**
     - Synthesize real v5.0 items via `mechanics.items.synthesizer.synthesize_equipment()` constrained to `species.weapon_constraints ∩ role.preferred_weapon_families` and `species.armor_constraints ∩ role.preferred_armor_classes` using tier-appropriate `(quality_tier, enchantment_tier)`:
       - `tier_rank == 1`: `("poor"|"standard", "none")`
       - `tier_rank == 2`: `("standard"|"fine", "none")` (`"minor"` 15% if `level >= 10` and non-mundane)
       - `tier_rank == 3`: `("fine"|"masterwork", "none" if mundane else "minor"|"major")`
       - `tier_rank >= 4`: `("masterwork"|"relic", "none" if mundane else "major"|"mythic")`
     - **Elemental & Gear Thematic Coherence:** Whenever a species or Elemental Affix defines an element (`ice`, `electric`, `fire`, `bio`, `dark`, `holy`, `arcane`, `psychic`, etc.), lock synthesized weapon elemental infusions, caster spells, and signature telegraphs to that matching element.
     - **Mundane Genre Gear Filter (`highschool` / `slice_of_life`):** Restrict synthesized enemy weapons, armor, consumables, and spoils to mundane/athletic/school-life/improvised pools (zero lethal blades or firearms unless an explicit anomalous/urban-crime threat modifier is active).
     - Project `weapon_profile` from the real `Main Weapon` (preserving `name`, `archetype`, `handedness`, `attack_types`, `attack_profiles`, `damage_types`, `damage_model`, `projectile_type`, `crit_bonus`, `tags`, `elemental_conversion`, `on_hit_debuffs`, and `range_band`), then **normalize offensive bonus**:
       - `weapon_scale = clamp(0.85, 1.20, float(real_weapon.get("multiplier", 1.0)))`
       - `weapon_profile["atk_bonus"] = int(round(target_atk * weapon_scale))` (when physical/ballistic/draw)
       - `weapon_profile["matk_bonus"] = int(round(target_matk * weapon_scale))` (when catalyst/magical)
       - `weapon_profile["armor_penetration"] = min(0.50, max(target_ap, real_weapon_ap))`
     - Project `armor_profile` from real `Armor` (+ `Shield` `block_chance` if equipped; or `anatomical_profile.natural_armor` for `hybrid`), preserving `dt_model: "additive_v2"`, `armor_type`, `protection_types`, `type_dt` signed deltas, and `block_chance`, then **normalize DT**:
       - `armor_profile["base_dt"] = min(int(round(target_dt * 1.25)), max(target_dt, real_armor_base_dt))`
       - `armor_profile["base_magic_dt"] = min(int(round(target_mdt * 1.25)), max(target_mdt, real_armor_base_mdt))`
     - **Why this guarantees zero double-dipping:** `enemy_turn.py` computes `enemy_atk_attrs = calculate_combat_attributes(enemy, actor_role="enemy")` (base `1–10` stats only, NOT multiplying by `equipped_items`), adds `weapon_profile["atk_bonus"]`/`matk_bonus`, and resolves hits through `calculate_tactical_damage(..., weapon_meta=enemy_weapon, armor_meta=target_armor)`. Thus real weapon attack types, range bands, elemental conversions, projectile types, crit bonuses, armor type matchups, and shield blocks are 100% live, while raw ATK/DT stay bounded strictly inside `0.85x–1.25x` of the calibrated v5.0 `scale_virtual_loadout` curve!
  3. **If `gear_mode == "anatomical"`:** Build `weapon_profile` and `armor_profile` directly from `species.anatomical_profile` scaled to `(target_atk, target_matk, target_dt, target_mdt, target_ap)`. Attach 1–2 lineage/species **`salvage_drops`** (e.g., *Alchemical Gland*, *Scrap Circuitry*, *Aether Shard*, *Carapace Plate*) so hunting beasts, constructs, and mutants stays equally rewarding as looting armed humanoids.
  4. **Carried Consumables:** For `armed`/`hybrid` enemies meeting `species.consumable_policy`, roll `0–2` real combat consumables via `mechanics.items.consumables.generators.generate_random_consumable(scenario=scenario, party_level=level, context="combat")` filtered to usable combat categories (`healing`, `buff`, `throwable`) and store in `enemy["carried_consumables"]`.
  5. **Curated WYSIWYG Spoils Rule (`extract_enemy_loot_candidates`):** Post-combat spoils retain the clean **`1 equipment + 1 consumable` cap per encounter** (plus caster spellbooks on Elite/Boss and guaranteed `1` signature piece on Bosses), selecting directly from defeated foes' wielded gear and unconsumed `carried_consumables` (or `salvage_drops` for anatomical foes without carried gear). **Co-op Per-Player Instanced Rolls:** In 2+ player co-op sessions, each living human player gets their own independent `<= 1 equip + <= 1 consumable` WYSIWYG roll from the defeated pack's gear/consumable/salvage pool scaled by their own `LUK` (mirroring current `reconcile.py`), while Boss spellbooks and unique signature relics still grant 1 copy to the party.

### 4.3 Procedural Move Kits & Tactical AI Execution (`moves.py` & `ai.py`)
- **Move Kit Structure (`enemy["combat_loadout"]`, 3–5 entries):**
  - `slot 1`: Primary attack derived from equipped weapon or anatomical attack (or 0-MP genre cantrip for `caster`/`controller`).
  - `slot 2`: Species signature move (`species.signature_moves`, e.g., Goblin *Ankle-Hobble*, Wolf *Pack Pounce*, Automaton *Steam Vent*).
  - `slot 3`: Role tactical skill (weapon-validated: e.g., *Shield Bash* requires shield, *Suppressive Burst* requires automatic firearm, *Hamstring Ambush* for light melee) OR—for `caster`/`support`/`controller` in non-mundane scenarios—a **real spell** drawn from `SPELL_REGISTRY` or deterministically generated via `mechanics.magic.spells.procedural.generate_procedural_spell(scenario, tier, art, element, seed)` matching the enemy's `essence`/`element`/`role` (locked to the species/affix element for thematic coherence when defined)!
  - `slot 4` *(Tier 3+ Elite/Miniboss/Boss)*: Affix-powered or secondary elemental/tactical ability (e.g., *Volatile Detonation*, *Overclocked Arc Surge*, *Vampiric Siphon*, *Tactician's Rally*).
  - **Boss Telegraph (`tier_rank >= 4`):** Populates `supreme_skill_name`, `supreme_skill_label`, and `supreme_skill_spec` (`damage_type`, `damage_mult`, `status_ailment`, `aoe_splash`) from `species + role + element` (locked to the species/affix element when defined) instead of generic `"Cataclysmic Onslaught"`.
  - **Role-Driven Phase-2 Shifts (`<= 50% HP`, one-time, alongside desperation telegraph):**
    - Summoners / Warbosses / Pack Alphas summon `1–2` thematic minions once (hard cap `<= 5` living battlefield foes; flagged `is_phase2_reinforcement=True` so they never duplicate Boss drops or bypass encounter loot caps),
    - Casters / Elementals / Controllers trigger an Elemental Overcharge aura shift,
    - Brutes / Beasts / Vanguards enter an Enraged / Fortified stance shift.
- **Tactical AI Decision Flow (`ai.py::select_enemy_action` called inside `enemy_turn.py::resolve_enemy_step`):**
  - AI decision sharpness scales with `cognition.tactical_intellect`: `feral` attacks closest/highest threat; `cunning` flanks and uses consumables/dirty tricks; `disciplined` focuses healers and respects cover; `mastermind` intentionally sets up elemental reactions (e.g., `Soaked → Electric`).
  1. Armed Boss Telegraph or Overcast pending → unleash that exact move (keeping existing `targeting.py` interrupt/stagger/surge contracts intact).
  2. **Capped & Readable Emergency Recovery** (`hp / max_hp <= 0.40`, max **`1` heal consumable per enemy per fight**, heal capped at **`<= 30%` enemy `max_hp`** so bosses never full-heal, blocked while Hard-CC/Staggered): use a healing consumable from `carried_consumables` (removing it so it won't drop as loot!) OR an off-cooldown healing spell/skill. Buff stims and offensive throwables spend the enemy's turn action and are likewise blocked by Hard-CC/Stagger.
  3. Pack Support (`role == "support"` or `Tactician` affix): if a living allied enemy is `< 50% HP` and heal skill is ready, heal them; else on Round 1–2 if a buff skill/stim is ready, apply it.
  4. Offensive / Tactical Selection: score all off-cooldown, MP-affordable moves in `combat_loadout` + throwable consumables by:
     - Elemental advantage (if target is wet/burning/chilled for elemental reactions, or target lacks resistance),
     - Debuff value (skip applying a status the target already has),
     - Role priority (`role.ai_profile`) + `tactical_intellect` + seeded tactical variance (avoiding identical repeated spam),
     - Fallback to 0-MP Cantrip (for OOM casters) or Slot 1 Basic Strike.
  5. **Leader-Death Morale Cascade:** When a Tier 3+ pack leader falls, surviving `opportunistic`/`cautious` packmates receive 1-turn `Demoralized` (feeding into morale routing), while `pack_loyal` allies trigger a 2-turn `Enraged [+15% ATK, -10% EVA]` surge.
  6. **`morale_profile`-Driven Routing (`enemy_turn.py`):** Replace legacy `_ROUTING_ARCHETYPES` checks with `nature.morale_profile`: `mindless` and `fanatical` foes never rout; Tier 1–2 `cautious`/`opportunistic` foes can rout at `<20% HP` or when `Demoralized`; Tier 1–2 `disciplined`/`pack_loyal` foes only rout after a pack leader falls and at `<15% HP`. Fled foes count as `sighted` only in Bestiary (zero `times_defeated` / `times_pacified` credit) and drop no full WYSIWYG spoils (only a dropped weapon when an armed enemy explicitly drops it in the flee log).
  7. Stamp cooldown into `enemy["skill_cooldowns"]`, deduct MP (or remove used consumable), set `active_intent` / `intent` / `intent_code` for next round's telegraph preview, and execute damage/status/reaction through the existing `enemy_turn.py` + `formulas.py` pipeline!
  - **Existing Invariants Preserved:** Low-morale routing/surrender, Hard-CC & Stability-Breach skips, solo 1vN 2-direct-strike token cap, Mirage Decoy, Riposte/Thorns, Fate-Touched/Unbreakable/Slipstream Apex hooks, and garment wear remain 100% intact.

### 4.4 Lightweight `npc_capable` Enemy Bridge (`npc_bridge.py` — Zero 18-Slot Bloat)
- **Eligibility (`should_attach_npc_identity`):**
  - `True` when `sapience == "sapient"` AND any of:
    1. `is_canonical_folklore == True` or `anomalous_sapient_entity == True`,
    2. `tier_rank >= 3` and `species.npc_capable_default in ("elite_plus", "always")`,
    3. `species.npc_capable_default == "always"` (e.g., named rivals, special agents, story captains),
    4. Explicitly proper-named (`enemy["is_proper_named"] == True`) or marked `is_story_opponent == True`.
  - `False` for Tier 1–2 generic minions, feral beasts, swarms, non-sapient drones/constructs, and `instinctual`/`non_sapient` anomalies.
- **Payload (`enemy["npc_identity"]` — compact JSON, zero 18-slot generation):**
  ```json
  {
    "npc_id": "enemy_npc_grishnak_iron_jaw",
    "gender": "male",
    "race": "Goblin",
    "personality_traits": ["Cunning", "Aggressive", "Opportunistic"],
    "motivation": "Expand the Red-Fang warband's toll over the trade road",
    "mannerism": "clacks a notched iron dagger against his belt buckle when gauging odds",
    "outfit_summary": "patched scrap-leather jerkin over soot-stained tunic, notched iron belt",
    "can_be_befriended": true,
    "can_be_recruited": false,
    "intrinsic_profile": { "...output of mechanics.attributes.npc_profiles.generate_npc_intrinsic_profile..." }
  }
  ```
- **Mid-Combat Opposed Social Checks (`[Design Call]`):** Route all mid-combat social attempts (Parley, Calm, Persuade, Intimidate) through the existing `combat_parley` tactical archetype (no extra redundant deck buttons). For `npc_capable` enemies, compute the opposed requirement via `mechanics.attributes.checks.compute_opposed_social_target()` + `compute_difference_chance()`, converting existing `compute_morale_parley_bonus()` leverage (`total_bonus`: low HP, outnumbering, faction standing, authority stand-down, overt armor intimidate) into `raw_social_mod = clamp(-4, +4, -round(total_bonus / 15))` (negative favors the player, matching `checks.py` sign convention). Non-`npc_capable` enemies keep the existing `d100` morale curve unchanged. Anomalous taboo/tether/sapience gates remain strictly enforced.
- **Lazy Atomic Promotion (`game_engine/state/social/enemy_promotion.py::promote_enemy_to_npc`):**
  - Triggered ONLY when an `npc_capable` enemy experiences an **explicit non-contained surrender** (`surrendered` and NOT `contained_via_parley`), **explicit sparing**, **non-Vault pacification**, **befriending**, or **recruitment**. Strictly **NEVER** on lethal kill, **NEVER** on `non_lethal_ko`, **NEVER** on Vault containment (`contained_via_parley` anomalies stay Vault-only), and **NEVER** inside Combat Sim!
  - Inside a single `db.UnitOfWork()`, materializes them into:
    1. `contacts` (with `basic_info_json` carrying their exact `intrinsic_profile`, `race`, `personality_traits`, `motivation`, `mannerism`, and carried weapon/armor summary—zero stat/persona amnesia!),
    2. `social_persons` (initial disposition `"wary"` / `"respectful"` depending on pacification vs surrender),
    3. `actor_physical_states` + `actor_garments` (hydrated from `outfit_summary` using the exact same compact pattern as `folklore_roster_lifecycle.py::_sync_villager_physical_garments`—no 18-slot inventory bloat!),
    4. `lorebook` (marked discovered), and appends a clear post-combat notice (`🤝 <Name> stood down and can now be found in your Contacts / Codex.`).
  - **Stays On-Screen for Follow-Up:** Moves the promoted enemy cleanly from `nearby_enemies` into `current_npcs` in a wary/yielded state so the player can immediately interrogate, bargain, befriend, or dismiss them on the next turn before normal `CastPlan` / departure rules apply.
- **Symmetric NPC → Hostile Combat Adapter (`adapt_hostile_npc_for_combat(npc, scenario)`):** When an existing friendly/neutral NPC turns hostile (betrayal, duel, brawl, caught stealing), derive a real 3–5 slot `combat_loadout`, `tactical_intellect`, and canonical 15-type resistances from their existing v5.0 stats, equipped gear, and anomalous tag — preserving their real identity and 18-slot wardrobe — and stamp `is_promoted_from_npc=True` so they skip Bestiary logging.

### 4.5 Anomalous Blueprint & Folklore Codex Full-Parity Unification (`anomalous_bridge.py`)
- Refactor `mechanics/world/anomalies/anomaly_engine.py::instantiate_enemy_from_blueprint()` to delegate stat clamping, vitals, Option A hybrid/anatomical profiles, elemental move kit building, naming, silhouettes, and `npc_capable` identity to `mechanics/enemies/anomalous_bridge.py`:
  - **Unified Stats, Vitals & Scaling:** Core Attributes bounded strictly to `[1, 10]` (applying `combat_prof["stat_weights"]` before final `[1, 10]` clamp). Vitals computed via `compute_role_vitals(lvl, stats, role_tier=role_tier)` × `clamp(0.75, 1.30, hp_scale)` (retaining `0.72×` non-lethal subdue adjustment when `requires_non_lethal_subdue=True`). Offense/DT scaled via `scale_virtual_loadout(archetype, lvl, tier_rank=t_rank)` — replacing legacy flat `42–300 + lvl*18` HP and `4 + t_rank*2` ATK.
  - **Option A Hybrid / Anatomical Profiles:** Weapon-bearing folklore (e.g., *Kuchisake-onna*'s tailor's shears, *Oni*'s kanabo, *Tengu*'s blade/fan, *Dullahan*'s whip, plus `relic_gear_profile` entries) use `hybrid`/`armed` Option A profiles normalized against `scale_virtual_loadout()`. Pure spirits, cryptids, swarms, and phenomena use `anatomical` profiles on `additive_v2`.
  - **Procedural Form & Folklore Move Kits + AI Execution:** Replace the single generic `"Manifestation"` attack and `"Cataclysmic Onslaught"` telegraph with **3–5 slot procedural `combat_loadout` kits** per procedural anomaly form plus custom overrides for iconic canonical folklore (signature moves, elemental anomaly spells/pulses, and folklore/form-themed boss telegraphs) executed by `enemy_turn.py` via `ai.py`.
  - **Canonical 15-Type Element & Reaction Alignment:** Eliminate stray `"kinetic"` fallbacks (`folklore_codex.py:553`) and route all anomaly/folklore elements through `mechanics/system/elements.py` so elemental reactions (*Conductive Surge*, *Flash Freeze*, *Shatter*, *Volatile Ignite*) synergize cleanly with Anomalous Stability & Breaches.
  - **Track-A Naming & Qualitative Silhouettes:** Enrich procedural anomaly naming via `content/namegen/enemy_names.py` eldritch/designation grammars and feed qualitative `appearance`, held weapon/relic, and sensory omen cues into `game_engine/prompts/context.py` (zero raw stat or taboo leaks).
  - **Singular Folklore Re-Encounter Consistency (Same-Day Injury Continuity):** When a `singular` folklore creature retreats or is spared without Vault containment, cache its state (`last_day`, `remaining_hp`, `max_hp`, `level`, `stats`, `combat_loadout`, `observed_moves`, `revealed_weaknesses`, `unmasked`) inside `sessions.extra_json["singular_folklore_states"]` keyed by `codex_id` (automatically snapshot/rollback-safe). Re-encountering it on the **same in-game day** preserves its remaining HP floored at `>= 30% max_hp`; on any later day it recovers to `100%` HP/MP while retaining all level, moves, unmasked state, and revealed-weakness continuity.
  - **Lightweight `npc_capable` Bridge:** Attach `npc_identity` whenever `sapience == "sapient"` or `is_canonical_folklore` (for sapient folklore entries), powering opposed mid-combat social/dialogue checks while respecting §4.4 (Vaulted `contained_via_parley` specimens and `non_lethal_ko` foes never auto-promote to Contacts).
  - **Anomalous-Exclusive Mechanics Preserved:** Keep all 50 canonical folklore entries, 34 procedural anomaly forms, Taboos, Pacification, Vessel Tethers, Disguises, Dialogue Traps, Omen Paradoxes, 12-element Stability/Breach, and Containment Vault strictly unique to Anomalous scenarios.

### 4.6 Unified Incorporeal & Civilian vs. Anomalous Combat Fix
- **Single Canonical `is_incorporeal_combatant(target)`:** Adopt this helper uniformly across `mechanics/combat/ally_turn.py`, `formulas.py`, `player_turn.py`, `player_spells.py`, `buildcraft_hooks.py`, and `mechanics/characters/rosters/anomalous_npc_tags.py`, and change `folklore_codex.py:567` so missing `physicality` defaults to `"corporeal"` (never `"ethereal"`). Corporeal anomalies are strictly targetable and damagable.
- **Fix `is_supernatural_anomalous_entity(target)`:** Inspect both `category` and `categories`, `physiology.lineage`/`essence`, `is_human_operative`, and `anomaly_blueprint` so human hostiles (Cultists, Syndicate, thugs, mercenaries) never get misclassified as supernatural anomalies.
- **Retire Legacy Civilian Damage Hack (`anomalous_npc_tags.py:1630-1670`):** Replace `randint(8, 14)` and the `min(10, raw * 0.42)` cap by routing Civilian allies through `ally_turn.py` + `calculate_tactical_damage()` using their real Level, `npc_profiles.py` Core Attributes, and weapon profile, governed by the **channel-aware `Unawakened` trait**:
  - **vs. human hostiles:** full **`100%`** damage.
  - **vs. corporeal supernatural anomalies** with mundane physical/ballistic channels: flat **`-50%` (`0.50×`)** damage with **no `10 HP` cap** (armed police/security scale realistically with level & gear).
  - **vs. genuinely incorporeal anomalies** with mundane physical/ballistic channels: **`0` damage**, automatically pivoting to **Tactical Spotter & Cover Assist** (`+5% EVA` & `+1` containment bonus).
  - **Elemental / Anomalous Bypass (Free from Option A):** Checking the **attack's damage channel** means a civilian equipped with an elemental/anomalous weapon or throwing an elemental flask naturally bypasses the mundane penalty!

---

## 5. Layer 3 — Persistence (`db/`), Combat Wiring & Narrator Prompts

### 5.1 Dual-Layer Persistence (`v82` Migration — Model 1)
Both **Bestiary** and **Folklore Codex** run on **Model 1**: strict **per-session live Fog-of-War** (starting at `0` on every fresh adventure, 100% turn-rollback safe, driving live combat recognition) paired with a read-only **lifetime Account Archive** toggled explicitly in the UI.

1. **Live Session Bestiary (`session_bestiary_records` in `SESSION_TABLE_REGISTRY`, migration `v82`):**
   ```sql
   CREATE TABLE IF NOT EXISTS session_bestiary_records (
       session_id INTEGER NOT NULL,
       species_id TEXT NOT NULL,
       genre_family TEXT NOT NULL DEFAULT 'fantasy',
       unlock_stage TEXT NOT NULL DEFAULT 'sighted',
       times_sighted INTEGER NOT NULL DEFAULT 1,
       times_defeated INTEGER NOT NULL DEFAULT 0,
       times_pacified INTEGER NOT NULL DEFAULT 0,
       highest_tier_seen INTEGER NOT NULL DEFAULT 1,
       first_turn INTEGER NOT NULL DEFAULT 0,
       turn_updated INTEGER NOT NULL DEFAULT 0,
       discovered_weaknesses_json TEXT NOT NULL DEFAULT '[]',
       discovered_resistances_json TEXT NOT NULL DEFAULT '[]',
       discovered_immunities_json TEXT NOT NULL DEFAULT '[]',
       discovered_moves_json TEXT NOT NULL DEFAULT '[]',
       stage_history_json TEXT NOT NULL DEFAULT '[]',
       PRIMARY KEY (session_id, species_id)
   );
   ```
   - Registered in `db/core/registry.py` (`include_in_save_slot=True`, `rollback_mode="handler"`, `rollback_handler="db.dossiers.bestiary.rollback_session_bestiary_after_turn"`), wired into save/load slot remapping (`db/sessions/saves.py`), session child purge (`db/core/lifecycle.py`), and turn rollback (`db/sessions/sessions_repo.py`).
   - Counter semantics: `non_lethal_ko` increments `times_defeated` (NOT `times_pacified`). Explicit non-combat pacification/surrender/sparing increments `times_pacified`.
   - Promotes to `mastered` automatically when `(times_defeated + times_pacified >= 3)` OR `(highest_tier_seen >= 3 and (times_defeated + times_pacified >= 1) and rank >= 2)`.
2. **Live Session Folklore Codex (Zero New Folklore Table):**
   - `build_encyclopedia_payload(..., archive_mode="session")` aggregates current-session `session_anomaly_records` (`record_type IN ('field_log', 'contained_log')`, which already supports save/load/purge/turn rollback via `stage_history`!).
   - Every brand-new adventure starts cleanly at **`0 / 50`** Folklore Codex entries with zero carryover from prior campaigns or `user_patron_compendium`.
   - `user_has_folklore_recognition()` checks current-session `session_anomaly_records` whenever `session_id` is provided (so past-campaign verification never spoils a fresh run).
3. **Lifetime Account Archive Tables (`GLOBAL_TABLES`, migration `v82`):**
   - Keep `user_folklore_codex` and add `user_bestiary_codex` in `GLOBAL_TABLES` (`db/core/schema.py`, `db/core/migrations.py`, `db/core/registry.py`) plus user-delete cleanup and orphan-user check in `db/characters/users_repo.py` (mirroring lines 505 & 535):
   ```sql
   CREATE TABLE IF NOT EXISTS user_bestiary_codex (
       user_id INTEGER NOT NULL,
       species_id TEXT NOT NULL,
       genre_family TEXT NOT NULL DEFAULT 'fantasy',
       unlock_stage TEXT NOT NULL DEFAULT 'sighted',
       times_sighted INTEGER NOT NULL DEFAULT 1,
       times_defeated INTEGER NOT NULL DEFAULT 0,
       times_pacified INTEGER NOT NULL DEFAULT 0,
       highest_tier_seen INTEGER NOT NULL DEFAULT 1,
       discovered_weaknesses_json TEXT NOT NULL DEFAULT '[]',
       discovered_resistances_json TEXT NOT NULL DEFAULT '[]',
       discovered_immunities_json TEXT NOT NULL DEFAULT '[]',
       discovered_moves_json TEXT NOT NULL DEFAULT '[]',
       first_discovered_at REAL NOT NULL DEFAULT 0,
       updated_at REAL NOT NULL DEFAULT 0,
       first_session_id INTEGER DEFAULT NULL,
       first_turn INTEGER DEFAULT NULL,
       PRIMARY KEY (user_id, species_id)
   );
   CREATE INDEX IF NOT EXISTS idx_user_bestiary_codex_uid ON user_bestiary_codex(user_id);
   ```
   - Updated monotonically on non-sim live discoveries; read **ONLY** when the user explicitly selects `archive_mode="account"` in the Codex UI.
4. **`db/dossiers/bestiary.py` (re-exported in `db/dossiers/__init__.py` & `db/__init__.py`):**
   - `get_session_bestiary_records(session_id, conn=None) -> dict[str, dict[str, Any]]`
   - `rollback_session_bestiary_after_turn(session_id, turn_number, conn=None) -> dict[str, int]`
   - `get_user_bestiary_codex(user_id, conn=None) -> dict[str, dict[str, Any]]`
   - `get_users_bestiary_codex_batch(user_ids, conn=None) -> dict[int, dict[str, dict[str, Any]]]`
   - `record_bestiary_progress(session_id, user_ids, species_id, *, genre_family="fantasy", stage="sighted", defeated=False, pacified=False, tier_rank=1, discovered_weaknesses=(), discovered_resistances=(), discovered_immunities=(), discovered_moves=(), turn_number=None, conn=None)` — writes both `session_bestiary_records` (rollback-safe `stage_history_json`) and monotonic `user_bestiary_codex` (stamping `_bestiary_first_sightings` provenance).
   - `session_has_bestiary_mastery(session_id, species_id, conn=None) -> bool` (live recognition checks current session only).
5. **4-Stage Disguise-Safe Folklore Reveal (`mechanics/world/folklore/folklore_codex.py`):**
   - `undiscovered`: biome/time rumor hint only (`???`).
   - `sighted`: sensory omen + visible silhouette/cover guise **only** — hides true canonical name, subtitle, tradition, and form while disguised, and locks disposition, temperament, elements, moves, and taboo/protocol until `verified`.
   - `verified`: full lore summary, canonical 15-type element chart, combat role, weapon/relic profile, observed signature moves, taboo rule & containment protocol.
   - `contained`: full dossier including bound vessel / appeasement / relic details and recognition perk badge.
   - `debug_reveal_all=True` (strictly operator-gated!) stamps `debug_revealed: True` instead of falsifying `unlock_stage="contained"`.

### 5.2 Combat Pipeline & WYSIWYG Loot Integration
- **Backward-Compatible Facades (`mechanics/combat/enemies.py` & `enemy_profiles.py`):** Keep all existing public function signatures (`generate_scenario_enemy`, `generate_balanced_encounter`, `build_enemy_stat_sheet`, `derive_taxonomy_weaknesses`, `roll_enemy_affixes`, `is_generic_enemy_name`, `disambiguate_enemy_list`, `get_enemy_weapon_profile`, `get_enemy_armor_profile`, `SCENARIO_ENEMY_TEMPLATES`, `SCENARIO_ENEMIES`, `AFFIX_REGISTRY`, `is_anomalous_danger_zone`, `should_allow_random_encounter`) delegating to `mechanics/enemies/` so zero existing callers/tests break.
- **Turn-1 Hook Seeder & Combat Sim / Sparring Guards `[Design Call]`:**
  - Route `mechanics/narrative/hooks/tactical_seeder.py` and `mechanics/combat/simulation_room.py::generate_combat_sim_enemies()` through `mechanics/enemies/` (using coordinated `packs.py` for multi-foe sim buttons while preserving the exact 9-choice console contract in `build_combat_sim_console_choices()`).
  - Strictly exclude `is_combat_sim_enemy`, `is_sparring_monster` (`mechanics/combat/sparring.py`), and `is_promoted_from_npc` from Bestiary logging and `promote_enemy_to_npc()`.
  - Fallback supernatural anomalies spawned via `mechanics/world/events/anomalous/containment.py` (`Spatial Stalker` / `Cognitohazard Caster` without a blueprint) remain classified as supernatural anomalies and never pollute the human-faction Bestiary (`is_supernatural_anomalous_entity(e) == True` → excluded from Bestiary).
  - Run `hydrate_legacy_enemy()` inside `precompute.py` for legacy in-progress saves loaded mid-combat, and wire `mechanics/stealth/formulas.py` to the species chassis stealth hooks.
- **Encounter Entry (`precompute.py` / `enemies.py`):**
  - When a non-sim combat encounter starts, record `sighted` in `session_bestiary_records` + `user_bestiary_codex` (for enemies mapped to a canonical `species_id` — skipping unclassifiable one-off LLM fallback names so `[Discovered / Total]` stays clean!) or `session_anomaly_records` + `user_folklore_codex` for Anomalous blueprints, batched inside the existing turn UoW.
  - If `session_has_bestiary_mastery(session_id, species_id)` is True (**Current-Campaign Mastered Tactical Perk** — strictly scoped to current-session `session_bestiary_records`, zero carryover from Account Archive), auto-reveal 1 unrevealed canonical weakness into `enemy["revealed_weaknesses"]`, grant **`+5%` Crit chance** and **`+1` opposed Parley/Intimidate bonus** against that species, and emit a subtle combat log note (`📖 Bestiary Mastery: Recognized <Species> vulnerability!`).
- **Mid-Combat Discovery (`player_turn.py` & `enemy_turn.py`):**
  - **Hit-Triggered Learning:** Whenever a player or companion lands a hit that triggers a weakness, resistance, or immunity on an enemy, append that canonical damage type into `enemy["revealed_weaknesses"]` / `revealed_resistances` / `revealed_immunities` so the Tactical HUD updates organically.
  - **Scan (`WEAKNESS_EXPLOIT`) & `PER >= 7` / `PER 11 Deadeye`:** Reveal affinities for **all genres** (not just Anomalous) and advance Bestiary stage to `analyzed` (or Folklore to `verified`).
  - **Enemy Move Observation:** Whenever an enemy executes a named signature/role/spell move in `enemy_turn.py`, record its `move_id`/`name` into `enemy["_observed_moves"]` for Bestiary / Folklore Codex sync.
  - **Leader-Death Morale Cascade Hook:** When a Tier 3+ pack leader falls during combat or reconciliation, apply the §4.3 morale reaction (`Demoralized` for `opportunistic`/`cautious` packmates, `Enraged` for `pack_loyal` allies).
- **Post-Combat Reconciliation (`reconcile.py`):**
  - **Curated WYSIWYG Spoils Priority:** In `award_post_combat_auto_loot()`, retain the clean `1 equipment + 1 consumable` cap per encounter (plus caster spellbooks on Elite/Boss and guaranteed `1` signature piece on Bosses), using **per-player instanced WYSIWYG rolls** in co-op sessions (each living player rolls independently scaled by their own `LUK`; Boss spellbooks/relics grant 1 copy to the party) and excluding `is_phase2_reinforcement` foes from bypassing loot caps or duplicating Boss drops. Morale-routed **fled** enemies yield no full WYSIWYG spoils (only a dropped weapon when an armed enemy explicitly drops it in the flee log). Pull candidates from `mechanics.enemies.equipment.extract_enemy_loot_candidates(dead_enemy)` first (unconsumed `carried_consumables`, wielded weapon/armor/shield rolled with existing `equip_chance` + `LUK` breakpoint modifiers, and `salvage_drops` for anatomical foes).
  - **Bestiary & Folklore Sync:** Batch-record `defeated` (including `non_lethal_ko`) / `pacified` progress, `highest_tier_seen`, discovered affinities, and `_observed_moves` into `session_bestiary_records` + `user_bestiary_codex` (canonical mapped `species_id` only; morale-routed **fled** foes stay `sighted` only with zero `times_defeated`/`times_pacified` credit) or `session_anomaly_records` + `user_folklore_codex` (for blueprints) inside the post-combat UoW (skipped when `is_combat_sim_enemy`).
  - **Singular Folklore State Sync:** If a `singular` folklore enemy escapes or is spared without Vault containment, persist `last_day`, `remaining_hp`, `max_hp`, and continuity fields into `sessions.extra_json["singular_folklore_states"]`.
  - **Lazy NPC Promotion:** Strictly for non-contained surrendered, spared, non-Vault pacified, befriended, or recruited enemies with `npc_capable == True` (never lethal kill, never `non_lethal_ko`, never `contained_via_parley`, never Combat Sim), invoke `promote_enemy_to_npc()` inside the post-combat UoW, moving them cleanly from `nearby_enemies` into `current_npcs` for immediate next-turn follow-up.

### 5.3 Qualitative Narrator Silhouettes & Combat Art Prompts (`game_engine/prompts/context.py`, `media/image_prompt_composer.py`)
Upgrade `_describe_tracked_entity()` for hostile `nearby_enemies`:
- Append compact qualitative cues:
  - Compositional species appearance (`entity.get("appearance_cue")`, built from `appearance_profile`, or `species_label`),
  - Communication cue from `cognition.communication` (preventing mindless skeletons or silent drones from delivering speeches),
  - Visible held gear (`"wielding <weapon_name>, wearing <armor_name>"` or natural weapons/hide for anatomical foes),
  - Active localized affix aura descriptors (e.g., `"cracking with volatile heat"` rather than numeric percentages),
  - Telegraphed upcoming move name (if present),
  - Brief demeanor cue from `npc_identity["mannerism"]` if `npc_capable`.
- **Zero Stat Leakage Guard:** Never include raw DT, ATK, MATK, AP, stat numbers, `[GEAR_JSON]`/`[ITEM_JSON]` payloads, or unrevealed Fog-of-War weaknesses in prose-facing prompt text (preserving existing compact state header format while keeping narrative cues purely qualitative).
- **SDXL / Illustrious Combat Image Prompts (`media/image_prompt_composer.py`):** Upgrade the `if nearby_enemies:` combat prompt branch (replacing blanket `"1monster, glowing eyes, snarling, wielding weapon"`) to consume the 5-pillar chassis: select accurate subject tags from `physiology.body_plan` + `npc_identity.gender` (`1person`/`1boy`/`1girl` for humanoids, `mecha`/`robot`/`drone` for constructs, `1monster`/`creature` for beasts/aberrations), include real `visible_gear` weapon/armor tags only for `armed`/`hybrid` foes, inject compositional `appearance_cue` visual traits, and add elemental affix aura tags (keeping zero stat/JSON-tag leakage).

---

## 6. Layer 4 — FastAPI Delivery, React SPA UI & 5-Language Localization

### 6.1 FastAPI Endpoints & Fog-of-War Sanitizer
- **`api/routes/encyclopedia.py`:**
  - Update `GET /api/codex/encyclopedia` and add `GET /api/codex/bestiary`:
    - Query params: `session_id: Optional[int]`, `user_id: Optional[int]`, `lang: Optional[str]`, `archive_mode: Literal["session", "account"] = "session"`, plus `include_all_genres: bool = False` on Bestiary.
    - Auth: Enforces `verify_user_access(request, eff_uid)`, `verify_session_participant(request, eff_sid, eff_uid, session=sess)`, and strictly resolves `debug_reveal_all = await resolve_actor_debug_reveal_all(request, eff_uid)` (`api/security.py`), passing `debug_reveal_all` explicitly to payload builders (never reading raw `user_settings["debug_reveal_all_info"]` without the operator check!).
    - Calls `await adb(...)` using `db.ReadUnitOfWork()` to fetch either current-session records (`archive_mode="session"`, default) or lifetime global tables (`archive_mode="account"`), then delegates to `build_encyclopedia_payload(...)` / `mechanics.enemies.bestiary.build_bestiary_payload(...)`.
- **`api/routes/adventure/enrichment.py` (lines 535–625):**
  - Unify enemy HUD Fog-of-War sanitization across **ALL scenarios** (removing the anomalous-only branch gap):
    - Project `display_weaknesses`, `display_resistances`, `display_immunities` strictly from `revealed_*` / `discovered_*` (unless `debug_reveal_all_info` is enabled), masking unrevealed slots as `"?"` counts without leaking raw `weaknesses`/`resistances`/`immunities` arrays to the client.
    - Strip internal `npc_identity.intrinsic_profile` raw numbers and raw `equipped_items` JSON envelopes; expose clean UI projection fields:
      - `species_id`, `species_label`, `role_id`, `role_label`, `gear_mode`,
      - `size_class`, `locomotion`, `appearance_cue`,
      - `visible_gear` (`{"weapon": str|null, "offhand": str|null, "armor": str|null}` — clean display names only),
      - `carried_consumable_cues` (qualitative type/count cues only, e.g., `"Carrying Tonic"`, `"Carrying Flask"`, enabling counterplay without leaking raw item JSON),
      - `localized_affixes` (5-locale list),
      - `telegraphed_move_name` (only when `show_enemy_intent` is active or boss telegraph is armed),
      - `npc_capable: bool`, `bestiary_stage: str`, `threat_gap_tier: str|null`.

### 6.2 React SPA UI (`web/src/`)
1. **`web/src/hooks/useCodex.js`:**
   - Fetch `/api/codex/bestiary?session_id=...&user_id=...&lang=...&archive_mode=...` for **all scenarios** alongside `/api/codex/encyclopedia?...&archive_mode=...` (Anomalous); expose `bestiary`, `archiveMode` toggles, and `refreshBestiary`.
2. **`web/src/components/Sidebar/codex/BestiarySubTab.jsx` (new, ~340L):**
   - Renders cross-genre Bestiary inside `CodexPanel.jsx`:
     - Header progress bar `[Discovered / Total]` + **`This Campaign` / `Account Archive`** toggle pill (defaulting to `This Campaign`) + Genre toggle (`Current Genre` vs `All Genres`),
     - Search input + Stage filter pills (`All`, `Mastered`, `Analyzed`, `Sighted`, `Undiscovered`) — all `flex-wrap` with zero horizontal scrollbars and zero `truncate` on static labels (`AGENTS.md` §4),
     - Expandable species cards showing:
       - `undiscovered`: silhouette badge + habitat clue only,
       - `sighted`: localized name, genre/body-plan/gear-mode tags, habitat, lore summary, sighting/defeat/pacify counters,
       - `analyzed`: adds canonical Weaknesses / Resistances / Immunities (using `resolveElementLabel` genre skins), typical Combat Roles, and observed Moves,
       - `mastered`: adds Mastered gold/emerald crest (`Round-1 Weakness Recognition + +5% Crit / +1 Parley Active` in `This Campaign` mode), highest tier defeated, and typical gear/loot profile.
3. **`web/src/components/Sidebar/codex/CodexPanel.jsx` & `EncyclopediaSubTab.jsx`:**
   - Enable the Bestiary sub-tab across **all 10 scenarios** with **5-locale Genre-Skinned Sub-Tab Labels**: `"Bestiary"` (Fantasy/Dark Fantasy/Isekai/Steampunk/Post-Apoc), `"Threat Dossier"` (Cyberpunk/Sci-Fi), `"Hostile Factions"` (Anomalous Incursions, exposed as a view mode alongside `Folklore Codex`, `Field Log`, and `Sites` inside `EncyclopediaSubTab.jsx`), and `"Adversaries"` (High School Drama / Slice of Life).
   - Upgrade `EncyclopediaSubTab.jsx`:
     - Add the **`This Campaign` / `Account Archive`** toggle pill (defaulting to `This Campaign`),
     - Replace raw English uppercase element badges with `resolveElementLabel()` 5-locale genre skins,
     - Display **Observed Signature Moves** & **Combat Role / Weapon-Relic** pills on `verified`/`contained` folklore cards (matching `BestiarySubTab.jsx`),
     - Render disguised `sighted` cards safely (cover/silhouette + sensory omen only, never leaking true name/subtitle/tradition/form),
     - Fix the existing `truncate` violation on site-filter buttons (line 254) using `flex-wrap`.
4. **In-Combat Tactical Enemy Card (`web/src/components/ActionPanel/CombatDeckGrid.jsx` + `EnemyTacticalCard.jsx`):**
   - Upgrade the active target header / expandable inspect drawer inside `CombatDeckGrid.jsx` to show:
     - Species, Role, `size_class`, and `locomotion` pills + Localized Affix badges + Threat Gap badge (`Formidable` / `Overwhelming`),
     - Compositional `appearance_cue` snippet + Visible Gear strip (weapon + armor/hide icon & clean name),
     - `carried_consumable_cues` badges (e.g., `"Carrying Tonic"`, `"Carrying Flask"`) for player counterplay,
     - Fog-of-War Weaknesses / Resistances / Immunities chips (with `?` mystery pips for unrevealed traits),
     - `Sapient · Negotiable` pill when `npc_capable` is true,
     - Next telegraphed move name when `showEnemyIntent` is enabled, and Bestiary stage indicator.
   - **`web/src/components/StoryFeed/StoryFeed.jsx` (Compact Feed Cards):** Keep inline enemy cards in `StoryFeed.jsx` ultra-compact — add only a concise localized `Species · Role · Affix` subtitle and a carried-consumable icon pill, keeping full gear, appearance, and Fog-of-War affinity matrices inside `EnemyTacticalCard.jsx` in `CombatDeckGrid.jsx`.
5. **Civilian `Unawakened` Trait Badge (`PartyWidget.jsx` / `OperativeCombatDossierCard.jsx`):**
   - In Anomalous scenarios, display the localized **`Unawakened (Mundane vs. Anomaly: -50% DMG · Cannot harm Incorporeal)`** trait badge on Civilian allied/dossier cards so the penalty and elemental-weapon bypass are transparent to the player.

### 6.3 5-Language Localization (`en`, `pl`, `ms`, `de`, `zh`)
- **Backend (`localization/{en,pl,ms,de,zh}.py`):** Expand `ENEMY_AFFIXES` (and `REVERSE_ENEMY_AFFIXES`) from 8 → all 24 canonical affixes.
- **Content (`content/json/enemies/`):** Include 5-locale `locales` blocks for species names/lore, role titles, and namegen epithets/prefixes.
- **Frontend (`web/src/locales/{en,pl,ms,de,zh}.json`):** Add synchronized `bestiary.*` and `combat.tactical_card.*` translation keys across all 5 JSON files, verified with `check_locale_parity.py --check-usage`.

---

## 7. Two-Milestone Delivery & Verification Plan

### Milestone 1 — Core Enemy Engine, AI Execution, Namegen, Packs, WYSIWYG Loot, Anomalous/Folklore Full Parity, Civilian Fix & `npc_capable` Bridge
- **Scope:**
  - `content/json/enemies/` (`_meta.json`, `_lineages.json`, all 10 genre species files in the 5-pillar schema — with `anomalous_incursions.json` holding 8–10 human/faction hostiles — `roles.json`, `affixes.json`, `packs.json`, `name_grammars.json`) + `content/data_paths.py` loader & cache reset.
  - `content/namegen/enemy_names.py` + `content/namegen/__init__.py` exports.
  - `mechanics/enemies/` full package (`catalog`, `taxonomy`, `stats`, `equipment`, `moves`, `ai`, `packs`, `npc_bridge`, `anomalous_bridge`, `bestiary`, `__init__`).
  - Thin facades in `mechanics/combat/{enemies,enemy_profiles}.py`; `mechanics/narrative/hooks/tactical_seeder.py` & `mechanics/combat/simulation_room.py` routed through `mechanics/enemies/` (exact 9-choice console contract preserved; `is_combat_sim_enemy`/`is_sparring_monster`/`is_promoted_from_npc` and `containment.py` fallback supernatural anomalies excluded from Bestiary & promotion); `mechanics/stealth/formulas.py` wired to chassis stealth hooks (`nocturnal`/sensor `PER` mod & `mindless` bluff immunity); `hydrate_legacy_enemy()` invoked in `precompute.py` for mid-combat legacy saves; `enemy_turn.py` AI move/spell/capped-consumable execution, role-driven Boss Phase-2 shifts (`<= 5` foe cap, `is_phase2_reinforcement`), `morale_profile`-driven routing (`mindless`/`fanatical` never rout; fled foes `sighted`-only + dropped-weapon-only loot), & leader-death morale cascades; `ally_turn.py` + `anomalous_npc_tags.py` unified Civilian v5.0 combat math (`Unawakened` `-50%` mundane penalty, no `10 HP` cap, `is_incorporeal_combatant()` everywhere, fixed `is_supernatural_anomalous_entity()`); `player_turn.py` hit-reveal, all-genre Scan, and opposed `npc_capable` Parley (`combat_parley` leverage conversion); `reconcile.py` Curated WYSIWYG Spoils (per-player instanced co-op rolls, `is_phase2_reinforcement` exclusion) + anatomical salvage, same-day singular folklore state persistence, & strict `promote_enemy_to_npc()` moving promoted NPCs into `current_npcs` (`game_engine/state/social/enemy_promotion.py`); `adapt_hostile_npc_for_combat()` preserving identity & 18-slot wardrobe; `anomaly_engine.py` & `folklore_codex.py` full parity (Option A weapon-bearing folklore, form/folklore move kits, canonical 15-type element cleanup eliminating `"kinetic"` fallback, default `"corporeal"` physicality, Track-A naming); `localization/{en,pl,ms,de,zh}.py` 24 affixes.
- **M1 Verification Gate:**
  - `venv/Scripts/python.exe scripts/static_check.py --changed` → `0` new findings.
  - `venv/Scripts/python.exe scripts/run_tests.py agent tests/contracts/test_codebase_contracts.py tests/contracts/test_five_normalized_models_cutover.py` → `100%` pass.
  - Dedicated M1 pytest suite validating: `_lineages.json` inheritance & 5-pillar species validation across all 10 genres (`1–10` clamped stats), passive `size_class`/`locomotion` modifiers (zero melee soft-locks), active stealth chassis hooks (`nocturnal`/sensor `PER` mod & `mindless` bluff immunity), `hydrate_legacy_enemy()` non-destructive legacy save hydration, compositional appearances, Option A anti-double-dip damage bands (L1, L15, L35, L50 across minion/standard/elite/boss), elemental gear/spell/telegraph thematic coherence, `highschool`/`slice_of_life` mundane gear & loot filtering, `enemy_turn.py` executing weapon/species/spell/consumable moves, Boss Phase-2 role shifts & 5-foe cap (`is_phase2_reinforcement` loot exclusion), capped enemy healing consumables (`<= 30% max_hp`, blocked by Hard-CC/Stagger), leader-death morale cascades, `morale_profile`-driven routing (`mindless`/`fanatical` never rout; fled foes `sighted`-only + dropped-weapon-only loot), Curated WYSIWYG Spoils (`1 equip + 1 consumable` cap, co-op per-player instanced rolls, consumed-item exclusion, Boss guaranteed signature piece) + anatomical salvage, custom/LLM enemy name classification, coordinated packs, `tactical_seeder.py` + Combat Sim 9-choice & `is_sparring_monster` guards, `containment.py` fallback-anomaly Bestiary exclusion, procedural namegen generic vs proper-name disambiguation, Anomalous/Folklore full parity (weapon-bearing folklore Option A gear, form/folklore move kits, canonical 15-type elements, singular same-day HP `>= 30%` vs next-day full HP, preserved tethers/taboos/folklore), `npc_capable` opposed Parley (`[-4, +4]` leverage) + strict `promote_enemy_to_npc()` (stays on-screen in `current_npcs`, zero 18-slot bloat, never promotes `contained_via_parley` Vault anomalies or `non_lethal_ko` foes) + symmetric `adapt_hostile_npc_for_combat()` (preserves identity & 18-slot wardrobe, stamps `is_promoted_from_npc=True` to skip Bestiary), and **Civilian vs. Anomalous regression tests** (full `100%` vs human, `-50%` uncapped real-stat damage vs corporeal anomaly, `0 dmg` + Spotter Assist vs genuinely incorporeal anomaly, infused/elemental weapon bypass, fixed `is_supernatural_anomalous_entity` `category`/`categories`).
  - Multi-seed `scripts/simulate_combat.py` fuzz sweep across `fantasy`, `cyberpunk`, `highschool`, and `anomalous_incursions` confirming zero strict-mode crashes and balanced TTK/damage envelopes.

### Milestone 2 — Model 1 Dual-Layer Codexes (`v82`), Folklore Bug Fixes, All-Scenario Fog-of-War API, Narrator Silhouettes, Bestiary/Folklore UI & 5-Locale Parity
- **Scope:**
  - `db/core/{schema,migrations,registry}.py` (`v82` `session_bestiary_records` in `SESSION_TABLE_REGISTRY` + `user_bestiary_codex` in `GLOBAL_TABLES`), `db/characters/users_repo.py`, `db/dossiers/bestiary.py`, `db/dossiers/__init__.py`, `db/__init__.py`.
  - Bestiary & Folklore live-session sighting/analysis/defeat/pacification hooks in `precompute.py`, `player_turn.py`, `reconcile.py` (`non_lethal_ko` → `times_defeated`, mapped canonical `species_id` only for custom/LLM foes, strictly excluding `is_combat_sim_enemy`, plus current-session Bestiary `Mastered` tactical perk: `+5%` Crit & `+1` opposed Parley/Intimidate).
  - `folklore_codex.py` Model 1 `archive_mode` split + disguise-safe 4-stage reveal + `debug_revealed: True` instead of faking `"contained"`, and `user_has_folklore_recognition()` current-session scoping.
  - `api/routes/encyclopedia.py` (`GET /api/codex/encyclopedia` & `GET /api/codex/bestiary` with `archive_mode` + `resolve_actor_debug_reveal_all` operator gate), `api/routes/adventure/enrichment.py` (all-scenario Fog-of-War sanitizer, visible gear, `carried_consumable_cues`, `size_class`/`locomotion`/`appearance_cue`).
  - `game_engine/prompts/context.py` (compositional qualitative enemy & anomaly silhouettes + `communication` cues, zero stat/taboo leakage) & `media/image_prompt_composer.py` (5-pillar combat art prompt tags: `body_plan` + `gender`, `visible_gear` for `armed`/`hybrid` only, `appearance_cue`, elemental affix aura).
  - `web/src/` (`useCodex.js`, `BestiarySubTab.jsx`, `CodexPanel.jsx` with 5-locale genre-skinned tab titles `Bestiary`/`Threat Dossier`/`Hostile Factions`/`Adversaries`, `EncyclopediaSubTab.jsx` with `This Campaign`/`Account Archive` toggle, 5-locale element skins, observed moves, role/relic pills & line-254 `truncate` fix, `CombatDeckGrid.jsx`, `EnemyTacticalCard.jsx` with `carried_consumable_cues`, `StoryFeed.jsx` compact subtitle + consumable icon pill, `PartyWidget.jsx`/`OperativeCombatDossierCard.jsx` Civilian `Unawakened` penalty badge, 5 locale JSONs, rebuilt `web/dist/`).
- **M2 Verification Gate:**
  - `venv/Scripts/python.exe scripts/static_check.py --changed` → `0` new findings.
  - `venv/Scripts/python.exe scripts/run_tests.py agent tests/contracts/test_codebase_contracts.py tests/contracts/test_five_normalized_models_cutover.py` → `100%` pass.
  - DB lifecycle & rollback pytest suite: idempotent `v82` migration, `session_bestiary_records` save/load slot remapping + session purge + turn rollback (`stage_history_json`), `non_lethal_ko` → `times_defeated`, custom/LLM canonical-only Bestiary credit (unclassified fallback skipped), Bestiary `Mastered` tactical perk (`+5%` Crit & `+1` opposed Parley/Intimidate strictly in current session), `user_bestiary_codex` user deletion cleanup, Combat Sim exclusion, `ReadUnitOfWork` purity & strict route-auth checks on both `/api/codex/encyclopedia` and `/api/codex/bestiary`.
  - **Folklore Codex Early-Reveal Regression Suite:** (1) `debug_reveal_all_info=1` without operator privileges reveals nothing, and with operator privileges stamps `debug_revealed=True` instead of falsifying `"contained"`; (2) brand-new Turn-1 session starts at `0/50` Folklore & `0/N` Bestiary in `archive_mode="session"` even when account tables have prior discoveries; (3) disguised `sighted` folklore entries hide true canonical name, subtitle, tradition, form, disposition, elements, and taboo.
  - Combat art prompt tests (`media/image_prompt_composer.py`): humanoid vs construct vs beast/unarmed subject tags, real `visible_gear` only on `armed`/`hybrid`, `appearance_cue` visual traits, and elemental affix aura (zero stat/JSON-tag leakage).
  - UI & Locale checks: Genre-skinned Bestiary tab titles across all 10 genres & 5 locales, Tactical Card `carried_consumable_cues`, `StoryFeed.jsx` compact subtitle + consumable icon pill, and Civilian `Unawakened` badge rendering.
  - `venv/Scripts/python.exe .agents/skills/hikayat-scenario-and-content/scripts/check_locale_parity.py --check-usage` → `0` missing/mismatched keys.
  - In `web/`: `npm run lint && npm run lint:tests && npm test && npm run build` → `0` errors/warnings, rebuilt `web/dist/`.
  - `venv/Scripts/python.exe scripts/package_release.py --dry-run` → `0` personal path leaks.

---

## 8. Explicitly Left to the Builder
The implementation planner and builders may settle these details directly without coming back to the user:
- Exact per-species flavor sentences, silhouette wording, and phonetic syllable lists inside `content/json/enemies/species/*.json` and `name_grammars.json` (provided all 10 genres have 10–14 lore-authentic species with 5-locale translations and every legacy template name remains covered).
- Exact Tailwind styling classes, iconography, and layout spacing for `BestiarySubTab.jsx` and `EnemyTacticalCard.jsx` (provided they match existing `CodexPanel`/`CombatDeckGrid` visual tokens and obey zero horizontal scrollbars and zero `truncate` on static labels).
- Exact pytest file organization and fixture layout under `tests/` and `web/tests/`.
- Exact numeric scoring weights inside `mechanics/enemies/ai.py` (provided tactical priorities follow §4.3 and `simulate_combat.py` confirms healthy win rates and move diversity).
