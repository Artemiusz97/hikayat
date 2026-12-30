# v5.0+ Deterministic Systems & Pure Layer-2 Scene Directors Reference

Progressive-disclosure reference companion to `hikayat-turn-and-social-engine`. All paths reflect `main` through `CURRENT_SCHEMA_VERSION = 83`.

---

## 1. Core Attributes, Opposed Checks & NPC Fog-of-War (`mechanics/attributes/`)

- **Grouping & Bounds (`mechanics/attributes/constants.py`)**:
  - `CORE_ATTRIBUTES`: `Body` (`STR`, `AGI`, `END`), `Mind` (`INT`, `PER`, `CHA`), `Fate` (`LUK`).
  - `BASE_STAT_VALUE = 1`, `POINT_BUY_POOL = 5`, `MAX_STAT_VALUE = 10`, player-only `APEX_STAT_VALUE = 11` (`APEX_MIN_LEVEL = 15`, `APEX_POINT_COST = 2`, `MAX_LEVEL = 50`).
- **Breakpoints & Apex Capstones (`mechanics/attributes/apex.py`)**:
  - `BREAKPOINT_SPECS` defines 28 specs total: 21 `4/7/10` attribute breakpoints plus 7 player-only Tier-11 Apex capstones, each with both combat and `non_combat_effects`.
  - Strict actor-role gating (`player`, `companion`, `enemy`) keeps Tier-11 Apex capstones player-only; `PER 11` unlocks `hidden_stature_sensed`.
- **Unified Vitals (`mechanics/attributes/vitals.py`)**:
  - `derive_hp(end, level) = 200 + (lvl - 1) * 14 + end * 45`
  - `derive_mp(end, int_, level) = 45 + (lvl - 1) * 4 + int_v * 18 + end * 5`
  - `compute_role_vitals()` scales `(max_hp, max_mp)` by `ROLE_VITAL_SCALARS` (`player`, `companion`, `civilian`, `minion`, `standard`, `special_agent`, `elite`, `miniboss`, `boss`).
- **Checks, Scaling & Intrinsic NPC Profiles (`mechanics/attributes/checks.py`, `scaling.py`, `npc_profiles.py`)**:
  - Difference-curve checks (`checks.py`), asymmetric opposed social matchups (`OPPOSED_SOCIAL_MATCHUPS`, `OPPOSED_CATEGORY_OFFSETS` in `constants.py`), and intrinsic NPC profiles driving 3-stage Fog-of-War dossiers and zero-digit qualitative LLM cues.

---

## 2. Combat Overhaul, Living World Bridges & Unified Enemy Engine

- **Combat Engine (`mechanics/combat/`)**:
  - Single-commit `VitalsLedger` (`vitals_ledger.py`) replaces ad-hoc in-place HP mutations.
  - Interleaved dynamic-initiative `round_engine.py`, 5-locale `custom_classifier.py`, symmetric hit/crit/damage math (`formulas.py`, `damage.py`), and equipment/affix/mod combat integration (`buildcraft_hooks.py`).
  - **3-Hook `CombatBridge` (`bridge.py`) + `AnomalousCombatAdapter` (`adapters/anomalous.py`)** plus 3 Living World bridge packs:
    - `bridges/social_bridge.py`: Trusted Synergy, Devoted Guardian Intercept, trait AI, Camaraderie canon matching, phone-gated follow-up DMs.
    - `bridges/spatial_bridge.py`: Light/Heavy cover, prop cover brace, `Prone`/`Restrained`, acoustic propagation, clothing wear rollback parity, lockdown Flee gating.
    - `bridges/world_bridge.py`: Round-1 Tactical Intel, word-boundary epistemic facts, zero-crime/zero-gold `parley_resolved`, PeerPulse, Threat Clock hooks, pass-exempt `medical_excuse`.
- **Unified Enemy Engine & Dual-Layer Bestiary (`mechanics/enemies/`, `game_engine/state/social/enemy_promotion.py`, `db/dossiers/bestiary.py`)**:
  - Catalog-driven instantiation (`catalog.py`, `taxonomy.py`, `stats.py`, `moves.py`, `equipment.py`, `packs.py`, `ai.py`, `anomalous_bridge.py`) backed by `content/json/enemies/`.
  - **Bidirectional `npc_capable` Bridge (`npc_bridge.py`, `game_engine/state/social/enemy_promotion.py`)**: atomic promotion between combatants and persistent NPCs with Anomaly/loadout guards.
  - **Model 1 Fog-of-War (`bestiary.py`, `db/dossiers/bestiary.py`)**: dual-layer per-session rollback-safe table + monotonic account archive (`undiscovered` -> `sighted` -> `analyzed` -> `mastered`), preserving `genre_family` on progress updates.

---

## 3. Truth Graph Quests v2, Venue-Slot Population & Living Hooks

- **Truth Graph Quests v2 (`mechanics/narrative/quests/`, `game_engine/quests/`)**:
  - Venue-Slot Situation Compiler (`situation_compiler.py`, `situation_evaluator.py`, `situation_phrasing.py`, `anchor_fallbacks.py`, `game_engine/quests/situation_judge.py`).
  - Unified Heat `0/6` (`heat_engine.py`), Dynamic Prologue (`prologue_compiler.py`), and GM Story Director with inter-chapter bridge (`game_engine/quests/story_director.py`).
- **Venue-Slot NPC Population (`mechanics/world/venues/`)**:
  - `slot_resolver.py`, `slot_modifiers.py`, and `zone_pool_seeder.py` populate compact zone citizen pools and `world_roster`-bound faculty/leadership across all scenarios (Migration `v80`).
- **Living Starting Hooks Composer (`mechanics/narrative/hooks/`)**:
  - `schema.py`, `composer.py`, `cast_binder.py`, `personalizer.py`, `prompt_context.py`, `prop_builder.py`, `social_seeder.py`, and `tactical_seeder.py` assemble Turn 0 canon cast, starting props, weather overrides, and child-safety fences.
- **Demographics & Scandal (`mechanics/social/relationships/`)**:
  - `partner_demographics.py` and `scandal.py` handle partner age/role checks and social fallout.

---

## 4. Pure Layer-2 Scene Directors (`mechanics/narrative/scene/`)

All three directors are pure Layer 2 (stdlib + `typing` + `dataclasses` + `re` only; zero DB/LLM/API imports) and emit **zero-digit** qualitative directives consumed by `Z3` prompt assembly and retry paths:

1. **Beat-Weight Director (`beat_director.py`)**:
   - `TurnBeatProfile` sets independent `outcome_weight` (`@@OUTCOME`) and `story_weight` (`@@NEXT`) in `("light", "standard", "heavy")`.
   - Elasticity phrases scale across `("concise", "adaptive", "novelistic")` pacings; protagonist speech hints scale across `("off", "natural", "rich", "script")` dialogue modes.
2. **Outcome & Scene Friction Resolver (`outcome_resolver.py`)**:
   - Opt-in Pyrrhic (`partial_success`) band with strict eligibility gates (never allow Pyrrhic combat checks when `nearby_enemies` is empty).
   - Worst non-free tier ranking: `crit_fail > fail > partial_success > success > crit_success > free`.
   - Domain priority: `physical_hazard > spell_strain > stealth > social > quest_beat > exploration`.
   - Unified hazard bounds (mechanical-only — never emitted as digits in `Z3` prompt text: `partial_success`: 1–8, `fail`: 1–25, `crit_fail`: 2–35) and rolling per-location `SceneFrictionState` (Strike 1 `warning` -> Strike 2 `pressure` -> Strike 3 `scene_breach`) with threat-clock ticks and turn-rollback parity.
3. **Choice Director (`choice_director.py`)**:
   - Emits zero-digit `Z3` `[CHOICE FOCUS]` cues, soft build-synergy hints, and stat-aware multilingual recent-action near-repeat detection (exempting ambient/utility choices).
   - Enforces story-first open-scene ordering, dialogue Band 2 trim (`3–4`), contextual Band 3 utility gating within `max_total=8`, and post-exit suppression.
