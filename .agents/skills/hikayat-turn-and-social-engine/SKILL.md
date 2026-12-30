---
name: hikayat-turn-and-social-engine
description: "Use this skill whenever modifying, extending, or debugging Hikayat's deterministic turn pipeline (TurnService, Phases 1-5), action/intent classification, CastPlanner & NPC presence, LLM schema validation, Core Attributes/vitals, combat/enemies/bestiary engines, Truth Graph v2/scene directors, or the Five Normalized Models (Household/Genealogy, Intimacy Ledger, Social/Relationship Graph, Commitments & Schedules, Actor Physical State & Garment Layers)."
---

# Hikayat Turn Pipeline & Normalized Social Engine

Use this runbook when working on `services/turn_service.py`, `game_engine/`, `models/llm_schemas.py`, `mechanics/attributes/`, `mechanics/combat/`, `mechanics/enemies/`, `mechanics/narrative/`, `mechanics/characters/`, `mechanics/social/`, `mechanics/intimacy/`, `mechanics/academics/`, `mechanics/phone/`, `mechanics/system/`, or `mechanics/stealth/` (for persistence schemas, migrations, saves, or rollbacks under `db/`, use `hikayat-db-lifecycle-checklist`). See `references/v5_systems_and_directors.md` for detailed v5.0+ subsystem and director contracts.

---

## 1. End-to-End Turn Lifecycle

1. **Pre-Turn Preparation (`services/turn_service.py` -> `TurnService.prepare_and_roll_action`)**
   - Hydrates session, character, settings, world-events snapshot, and inventory in one read envelope via `db.preload_prepare_action_bundle()` (reusing preloaded inventory across downstream item/stealth checks).
   - Normalizes turn inputs (`choice_index`, `direct_choice`, `custom_action_text`, `combat_target`, `intent`, `skip_minutes`, `sleep_mode`, `is_stealth` / `stance == "stealth"`, `is_item_action` / `stat == "ITEM"`).
   - Classifies custom text via `mechanics/narrative/scene/intent.py` (`classify_action_intent`) into canonical `_VALID_INTENTS` and `_VALID_SUB_INTENTS` (`models/llm_schemas.py`).
   - Applies trait DC modifiers (`mechanics/characters/traits`) and persona/intimacy DC modifiers (`mechanics/characters/persona/`, `mechanics/intimacy/`), deducts MP/consumables/currency, and rolls `mechanics.system.skill_check.CheckResult`.
   - **Idempotency Guard**: If `raw_pick` already carries a resolved `check` + `char`, `prepare_and_roll_action` coerces dict `check` back into `CheckResult` without double-rolling or double-charging MP.

2. **Typed Execution Context & Transaction Envelopes (`game_engine/prompts/turn_context.py`, `services/turn_service.py`)**
   - `TurnExecutionContext` (aliased as `TurnContext`) hydrates cached world/quest/contact/appointment snapshots inside `db.ReadUnitOfWork()` (`hydrate_snapshot()` / `load_snapshot()`) and carries typed sub-dataclasses (`TurnClockStage`, `CombatStageState`, `EpistemicAndWorldStage`, `TurnNotices`) across `TurnService`, `game_engine.resolve_turn()`, `game_engine.apply_outcome()`, and `game_engine/state/reducers/` (with dict fallbacks when omitted). `TurnNotices.apply_to_outcome()` projects the 10 `_...` notice keys onto `outcome` for API callers and tests.
   - `_resolve_action_inner` loads party state via `db.preload_turn_party_bundle()`, batches pre-turn snapshot/events setup in one `db.UnitOfWork()`, keeps `game_engine.apply_outcome()` in its own `db.UnitOfWork()` call, and folds all post-`apply_outcome` sync hooks, single post-turn snapshot capture, choice enrichment, XP grants, history update, snapshot ring-buffer pruning, and readback into one `_post_turn_finalize_and_commit_bundle` inside `db.UnitOfWork()` (followed by `db.maybe_run_wal_maintenance()` outside commit).

3. **Deterministic Phases 1–5 (`game_engine/turn/`, `game_engine/npcs/`, `game_engine/state/`)**
   *(Phase names below are conceptual labels for the pipeline, not code identifiers.)*
   - **Phase 1 — Cast & Dialogue Authority**:
     - Managed by `game_engine/npcs/cast_planner.py` (`CastPlan`), `presence.py`, `stage_manager/`, `dialogue_tracking.py`, and `reconciliation.py`.
     - Python owns `present_npcs`, `dialogue_partners`, `bystander_npcs`, and `departing_npcs`. Never resurrect departed NPCs via prose quotation scraping; `dialogue_exit` closes active loops immediately.
   - **Phase 2 — Social, Intimacy & Physical State**:
     - Pre-turn disclosures and witness checks (`resolve_pre_turn_social_and_disclosures`, `evaluate_pre_turn_witness_detection`).
     - Post-turn reductions in `game_engine/state/social/` and `game_engine/state/reducers/` (`_reduce_social_and_milestones`, `_evaluate_npc_milestones`).
   - **Phase 3 — Vitals, Economy, Combat & Inventory**:
     - State reducers in `game_engine/state/reducers/` + `mechanics/combat/` (`vitals_ledger.py`, `round_engine.py`, `bridge.py`, `buildcraft_hooks.py`, `formulas.py`) + `mechanics/enemies/` + `mechanics/economy/merchant/`.
     - Emits domain events on `mechanics/narrative/scene/events.py` (`bus`: `LocationChangedEvent`, `NPCSpawnedEvent`, `ItemGainedEvent`, `QuestCompletedEvent`, etc.).
   - **Phase 4 — Spatial Movement & Access Gating**:
     - Dijkstra/BFS graph routing and gate validation in `mechanics/world/locations/` (`movement.py`, `pathfinding.py`, `access_gate.py`, `hierarchy.py`).
     - Stealth state updates (`UNAWARE`, `SUSPICIOUS`, `SEARCHING`, `DETECTED`) in `mechanics/stealth/`.
   - **Phase 5 — Bounded Narration, Directors & Post-Sanitizers**:
     - Pure Layer-2 scene directors (`mechanics/narrative/scene/beat_director.py`, `outcome_resolver.py`, `choice_director.py`) and unified narration contract (`game_engine/prompts/narration_contract.py`) drive `Z1`/`Z3` directives and retry parity.
     - Dual-model routing in `llm_client/` (`LLM_MODEL` for prose, `LLM_UTILITY_MODEL` for background tasks, `NSFW_LLM_*` isolation for mature scenarios, 3,500-token reasoning headroom).
     - Post-generation passes: `ensure_enemy_encounter_narrative` (`game_engine/turn/encounter_narrative.py`), `pronoun_resolver.py`, `sanitize_comparative_cliches`, and `choices_cleaner/`.

---

## 2. The Five Normalized Models (Critical State Invariants)

Hikayat persists complex social/world state in normalized SQLite tables rather than fragile JSON blobs (verified by `tests/contracts/test_five_normalized_models_cutover.py`):

1. **Normalized Household & Genealogy Model** (`mechanics/characters/genealogy.py`, `db/social/households_factions.py`)
   - Tracks canonical family trees (parents, siblings, spouses), shared residences, and household concurrency.
2. **Normalized Intimacy Ledger & Excitement Model** (`mechanics/intimacy/ledger.py`, `mechanics/intimacy/intimate_excitement/`)
   - Records structured intimate events (`record_intimate_event`, `get_intimate_events`), experience transitions, and immutable appearance profiles (`mechanics/intimacy/appearance.py`).
3. **Normalized Social Graph & Relationship Network** (`mechanics/social/relationships/relationship_graph.py`, `relationships_engine.py`, `affinity_engine.py`)
   - Tracks multi-axis NPC-to-player and NPC-to-NPC ties, mutual friends (`mechanics/phone/social_graph.py`), and romance tracks.
4. **Unified Commitments & Circadian Schedule Engine** (`mechanics/system/commitments_engine.py`, `mechanics/world/presence/npc_schedule.py`, `mechanics/system/time_engine.py`)
   - Commitments track promises, dates, and rendezvous windows (`add_commitment`, `get_commitment`, `cancel_commitment`).
   - `npc_schedule.py` uses **5 daily minute blocks** (`0..1439`): `morning` (360–719), `lunch` (720–779), `afternoon` (780–1019), `evening` (1020–1199), `night` (1200–1439 & 0–359), with `BLOCK_BOUNDARIES` (`commute` 420, `extracurricular` 900) and weekday vs. weekend station rules.
5. **Normalized Actor Physical State & Garment Layer Model** (`mechanics/characters/physical_state/`)
   - Tracks posture, stance, composure, wetness, held props, and layered clothing/undergarment states per actor.

### Mandatory Lifecycle Hooks When Adding Normalized Tables/Columns
Any new or altered session-scoped table must be wired into save/load remapping, turn rollback, child-record purge, migration, and the `db/__init__.py` facade. Follow the `hikayat-db-lifecycle-checklist` skill step by step; it is the single source for this checklist.

---

## 3. Major Deterministic Subsystems (v4.6–v5.0+)

1. **Social System Overhaul (v4.7.0)**:
   - `mechanics/social/conversation/social_profile.py`: Unified `NpcSocialProfile`, `9` `SOCIAL_CATEGORIES`, 3-tier dialogue privacy matrix, and custom social action classifier.
   - `mechanics/world/locations/relocation.py`: Discreet and private venue relocation choice builders and DC evaluation when conversations heat up.
   - `mechanics/social/relationships/relationships_engine.py` & `departure.py`: Social Energy & Vibe engine, staleness decay, soft daily affinity taper, and `3–5` turn borrowed-time departures.
   - `mechanics/characters/traits/hobbies_topics.py`: 33-trait roster, `14` hobbies, Veil-aware topics, and seasonal/festival/weather tastes.
   - `mechanics/social/conversation/deck.py` & `mechanics/phone/player_dm.py`: 4-layer context deck (`35/25/20/20`) and unified Phone DM Social Energy sharing milestone gates and lockout rules.
2. **NPC Drives, S0–S6 Intimacy & Desire Room (v4.6.0–v4.6.1)**:
   - `mechanics/social/drives/` (`resolver.py`, `wants.py`, `initiative.py`): In-scene NPC drive resolution, mid-scene progression, and decline composure dips stored in `npc_social_composure.drive_state_json`.
   - `mechanics/intimacy/intimate_excitement/pre_turn.py` & `choice_guards.py`: S0–S6 staged intimacy progression, pre-turn clothing barrier & micro-spatial transition directives (`scene_position`/`contact_surface`), layered undressing, and partner finishing momentum lock.
   - `mechanics/intimacy/desire_room/` (`sandbox.py`, `lifecycle.py`, `partners.py`, `venues.py`): Interactive Room of Desires sandbox lifecycle.
3. **High School Academics & Semester Arcs (v4.6.0)**:
   - `mechanics/academics/` (`calendar_terms.py`, `timetable.py`, `grading.py`, `attendance.py`, `exams.py`, `semester_arcs.py`, `rollback.py`): 1-turn classes, 17-student leaderboard, 2-paper skippable Term Exams, NG+ rollover, and `WorldScar` campus overrides.
   - Backed by 4 normalized academic tables (`db/sessions/academics.py`), 8-plot semester arcs (`content/json/narrative/high_school_semester_arcs.json`), and seasonal 12-chapter `CampaignSpine` (`mechanics/narrative/quests/campaign_spine.py`).
4. **Core Attributes, Breakpoints & Opposed Checks (`mechanics/attributes/`, v5.0.0)**:
   - `Body`/`Mind`/`Fate` attributes, 21 `4/7/10` breakpoints + 7 player-only Tier-11 Apex capstones (`apex.py`), unified `derive_hp`/`derive_mp`/`compute_role_vitals` (`vitals.py`), difference-curve checks (`checks.py`), intrinsic NPC profiles (`npc_profiles.py`), and 3-stage Fog-of-War dossiers (`PER 11` `hidden_stature_sensed`).
5. **Combat Overhaul, Living World Bridges & Unified Enemy Engine (`mechanics/combat/`, `mechanics/enemies/`, v4.8.2–v5.0+)**:
   - Single-commit `VitalsLedger` (`vitals_ledger.py`), dynamic-initiative `round_engine.py`, `CombatBridge` + 3 Living World bridge packs (`social_bridge.py`, `spatial_bridge.py`, `world_bridge.py`), `buildcraft_hooks.py`, unified enemy engine (`catalog.py`, `ai.py`, `packs.py`, `bestiary.py`, `npc_bridge.py`), bidirectional `npc_capable` atomic promotion (`game_engine/state/social/enemy_promotion.py`), and dual-layer Model 1 Bestiary (`db/dossiers/bestiary.py`).
6. **Truth Graph Quests v2, Venue-Slot Population & Living Hooks (v5.0.0)**:
   - Venue-Slot Situation Compiler (`situation_compiler.py`, `situation_evaluator.py`), Unified Heat `0/6` (`heat_engine.py`), Dynamic Prologue (`prologue_compiler.py`), GM Story Director (`game_engine/quests/story_director.py`), venue-slot zone pools (`mechanics/world/venues/`), and Living Starting Hooks Composer (`mechanics/narrative/hooks/`).
7. **Pure Layer-2 Scene Directors (`mechanics/narrative/scene/`, v5.0+ `v83`)**:
   - `beat_director.py` (`TurnBeatProfile`), `outcome_resolver.py` (opt-in Pyrrhic band, unified hazard math, 3-strike `SceneFrictionState`), and `choice_director.py` (zero-digit `[CHOICE FOCUS]`, anti-repeat, Band 2/3 gating). See `references/v5_systems_and_directors.md`.

---

## 4. Verification Checklist
```bash
python scripts/run_tests.py agent tests/contracts/test_five_normalized_models_cutover.py tests/contracts/test_codebase_contracts.py
python scripts/run_tests.py impact
```

---

## 5. Common Mistakes & Red Flags
- **Splitting rollback transactions**: Splitting `_rollback_turn_failure` (`services/turn/resolve.py`) across separate `db.UnitOfWork()` closures or calling helpers that open independent connections / commit mid-rollback leaves partial state behind on failure.
- **Skipping rollback parity for social/academic state**: Updating `npc_social_composure` (`drive_state_json` / social energy) or the 4 academic tables without keeping `mechanics/academics/rollback.py` and `db/core/registry.py` rollback handlers atomic leaves stale state after turn cancel/retry.
- **Bypassing child-PC / child-NPC NSFW gates**: Always enforce child safety across social categories, intimacy drives, Desire Room, and Phone DM paths (`mechanics/social/conversation/social_profile.py`, `mechanics/phone/player_dm.py`).
- **Mutating DB state inside read projections or `ReadUnitOfWork`**: Never perform silent repair writes inside pure read endpoints such as `GET /api/adventure/active-session/{user_id}` or inside `db.ReadUnitOfWork()`; keep read envelopes strictly read-only.
- **Mutating HP/MP outside `VitalsLedger`**: Always route combat vital deltas through `mechanics/combat/vitals_ledger.py` rather than mutating actor dicts in place.
- **Allowing Pyrrhic checks on empty-enemy combat intents**: `outcome_resolver.py` gates Pyrrhic (`partial_success`) strictly — never emit Pyrrhic outcomes for combat intents when `nearby_enemies` is empty.
- **Missing rollback parity for `SceneFrictionState` or `db/dossiers/bestiary.py`**: Ensure scene-friction counters, threat-clock ticks, and dual-layer bestiary session records roll back atomically on turn cancel/retry.
- **Leaking Model 1 Fog-of-War data**: Never expose unrevealed enemy stats, folklore slugs/elements, or intrinsic NPC profile tiers before in-session discovery/analysis.
- **Coercing stripped `approach` to `""`**: Preserving `None` (not `""`) when stripping non-combat `approach` in `services/turn/prepare.py` is required for downstream narrative routing.
- **Omitting the `db.get_equipment()` fallback**: When callers pass an empty `inventory=[]` with a valid `user_id` to `game_engine/prompts/context.py` (`_character_sheet_text`), still hydrate equipment via `db.get_equipment()`.
- **Resurrecting departed NPCs from prose**: Always trust `CastPlan` (`present_npcs`, `dialogue_partners`, `departing_npcs`); never re-add departed characters by scraping quoted dialogue.
