---
name: hikayat-llm-prose-and-prompts
description: "Use this skill whenever modifying LLM prompts, KV-cache prompt ordering, dual/NSFW model routing, narration retries, pronoun resolution, choice cleaning, anti-cliche/stat-leak sanitizers, 5-language narration directives, or SDXL/Illustrious image prompt composition in Hikayat."
---

# Hikayat LLM Orchestration, Prose Guardrails & Image Prompt Runbook

Use this guide whenever working on `llm_client/`, `game_engine/prompts/system_prompts.py`, `game_engine/prompts/narration_contract.py`, `game_engine/prompts/prompt_layout.py`, `game_engine/turn/narration.py`, `mechanics/narrative/scene/beat_director.py`, `mechanics/narrative/scene/outcome_resolver.py`, `mechanics/narrative/scene/choice_director.py`, `game_engine/text/pronoun_resolver.py`, `game_engine/choices_cleaner/`, `models/llm_schemas.py`, `mechanics/system/memory/budget.py`, `media/image_client.py`, `media/image_prompt_composer.py`, or `media/intimate_sdxl.py`.

---

## 1. Cache-Ordered Prompt Layout (`game_engine/prompts/prompt_layout.py`)

Hikayat orders prompt blocks strictly from **least volatile to most volatile** so OpenAI/Gemini/DeepSeek/Anthropic KV prefix caches hit across turns:

1. **`Z0a` (`GM_SHARED_RULES`)** & **`Z0b` (`SYSTEM_PROMPT` / `COMBAT_SYSTEM_PROMPT` + `TURN_OUTPUT_RULES` + Format Spec)**:
   - Assembled by `@functools.cache def build_static_core(mode, kind)`. Live turns (`kind="turn"`) use Sentinel-delimited sections (`NARRATIVE_SENTINEL_FORMAT` / `COMBAT_SENTINEL_FORMAT`), while `OpeningScene` (`kind="opening"`) and structured utility calls use repaired JSON (`SCENE_SCHEMA`).
   - **Never** inject timestamps, random IDs, or session-specific text into `Z0a` or `Z0b`.
2. **`Z1` (`build_session_zone`)**: Scenario, genre/recruitment scoping (`build_scenario_genre_zone_rules`), style/dialogue mode via the **Unified Narration Contract SSOT** (`game_engine/prompts/narration_contract.py`), and `build_language_directive(session, kind=kind)`:
   - `VALID_NARRATIVE_STYLES = ("normal", "vivid", "noir", "witty", "shakespearean", "brainrot")`, `VALID_NARRATIVE_PACINGS = ("concise", "adaptive", "novelistic")`, `VALID_DIALOGUE_MODES = ("off", "natural", "rich", "script")`, resolved by `resolve_style_and_pacing()` (defaults: `normal` / `adaptive` / `natural`).
   - `CANON_PERSISTENCE_SHIELD` / `OPENING_CANON_PERSISTENCE_SHIELD` confine style, slang, and archaisms strictly to player-facing text (`@@TITLE`, `@@OUTCOME`, `@@NEXT`, `@@CHOICES`) — never `@@META`, entity descriptions, clues, or 3-tier location paths.
3. **`Z1b` (`build_world_canon_zone`)**: Places, factions, and roster rules (mutates only when lorebook/directory changes).
4. **`Z2` & Hybrid Rolling Epoch (`resolve_prompt_epoch`)**: Character sheets, present cast (`STAGE PLAN`), enemies (qualitative silhouettes, zero raw stats), physical/garment states, and clock. `resolve_prompt_epoch` freezes `Z2` across up to 6 turns in the same scene/mode/settings (`sessions.extra_json["prompt_epoch"]`) and resets immediately on NPC departure or enemy defeat/removal, routing live vitals, live enemy updates, and turn deltas to `Z3`.
5. **`Z3` (User Message) & Dynamic Prompt Budgeting**: Active quests/waypoints, caseboard clues, epoch delta block, recent history (dual-field digest + `NEXT`-only support + overlap/off-quote guards + witty sampling), `[PRE-TURN ...]` deterministic zero-digit directives, `TurnBeatProfile` (`beat_director.py`), Pyrrhic/outcome/Scene Friction/threat-clock cues (`outcome_resolver.py`), `[CHOICE FOCUS]` cue (`choice_director.py`), qualitative Core Attribute/equipment/magic/consumable cues, `S0` topic steering + Zone-3 Provocative Voice social cues (`game_engine/turn/pre_turn.py`, `mechanics/social/conversation/deck.py`), guarded `@@META cloth:` sync (respecting Commando/Bra-less & child safety), and player action(s). History/output token caps scale via `DynamicTokenBudget` (`mechanics/system/memory/budget.py`) based on `SceneMode`.

---

## 2. Client Routing, Circuit Breakers & Schema Coercion

- **Client Isolation (`llm_client/`)**:
  - Standard scenarios route through `_client` (`LLM_MODEL` + `LLM_FALLBACK_MODELS`).
  - Mature scenarios (`content.scenario_data.uses_nsfw_model(scen_key)`) route through `_nsfw_client` (`NSFW_LLM_*`) when configured, falling back cleanly when unset.
  - Per-model health uses `trip_model_circuit(model_name, cooldown_sec)` and `is_model_healthy(model_name)` so rate-limited or down models fail over without stalling every turn.
  - Live gameplay turns and retries stream unescaped prose through `call_llm_narrator_stream()` / `DualModeStreamingExtractor` (`@@TITLE:`, `@@OUTCOME`, `@@NEXT`, pipe `@@CHOICES`, `@@META`), with split TTFT/chunk-idle timers (`LLM_TTFT_TIMEOUT`, `LLM_CHUNK_IDLE_TIMEOUT`), CoT suppression (`LLM_SUPPRESS_NARRATION_COT`), and transparent JSON fallback.
  - Raw responses strip `<think>...</think>` blocks (`_THINK_TAG_RE`), unwrap markdown fences, and repair malformed JSON via `json_repair` (with assistant `'{'` prefill and corrective error-feedback retries when `json_mode` is unsupported) before Pydantic validation.
- **Pydantic Dual-Access Contract (`models/llm_schemas.py`)**:
  - `TurnOutcome`, `OpeningScene`, `ActionClassification`, `NarrationOutcome`, and `Choice` **must** support both attribute (`obj.field`) and dict (`obj["field"]`, `obj.get()`) access, and coerce `""` or `None` into safe defaults for local/open-weights models.

---

## 3. Frozen-State Narration Retry (`game_engine/turn/narration.py`)

When a turn produces empty/emergency fallback prose (`_is_fallback_narrative`), `TurnService.retry_narration()` (or manual retry) calls `run_narration_pass(session, snapshot, attempt)`:
- **Immutable Mechanics (Invariant D13)**: `snapshot["applied"]` is authoritative. Retry updates **only** `outcome_narrative`, `next_narrative`, `scene_title`, and `next_choices`/`choices`.
- **Director Retry Parity**: `run_narration_pass` reconstructs `beat_profile` via `classify_turn_beat` and forwards `choice_focus_directive` from `snapshot["applied"]` so retried narration obeys identical beat-weight and choice-focus directives.
- **Cast & Spatial Freeze**: Any `cast_events` emitted during retry are popped and ignored; `location`, `current_node_id`, `focal_point`, `npcs_present`, and `dialogue_partners` are forcefully restored from `snapshot["applied"]`.

---

## 4. Prose Sanitizers, Pronouns, Choices & Localization

1. **Zero Stat & Tag Leakage**:
   - Player-facing prose (`outcome_narrative`, `next_narrative`, choice labels) must **never** expose raw HP/MP numbers, dice `%`, `DC` integers, dice-string spell damage, or `[ITEM_JSON]` / `[GEAR_JSON]` / `[CONSUMABLE_JSON]` / `[SPELLBOOK_JSON]` / `[DIGITAL_JSON]` envelopes.
   - Always pass prose through `sanitize_comparative_cliches` and enemy encounter guards (`ensure_enemy_encounter_narrative` when hostile enemies are present; no phantom combat when `nearby_enemies` is empty).
2. **Pronoun Resolution (`game_engine/text/pronoun_resolver.py`)**:
   - Wraps resolved 3rd-person pronouns in `<ref char="Name" role="Role">pronoun</ref>` using `build_actor_registry()`.
   - Always call `strip_pronoun_tags()` / `format_pronouns_for_prompt()` before injecting stored history back into LLM prompts so `<ref>` markup never leaks into future completions.
3. **Hybrid Choice Pipeline (`game_engine/choices_cleaner/`, `mechanics/narrative/scene/choice_director.py`)**:
   - Uses story-first open-scene ordering, Dynamic-First Slot Intent Contracts (3–4 fresh LLM choices + tail anchor preservation), and the 4-layer social context deck (`35/25/20/20`).
   - Trims dialogue Band 2 to `3–4` options and gates contextual Band 3 utilities within `max_total=8`, routing active-bid choices into the body before utility checks in `pin_dialogue_exit_last`, enforcing post-exit suppression, stealth integration, 5-locale bystander labels, and untrusted marker scrubbing.
   - Deduplicates semantically overlapping LLM choices via hybrid anti-repeat (`_extract_choice_semantic_stems()`, exempting ambient/utility choices) and strips leaked leading `STAT | DC |` and social `topic_id`/`category` pipe prefixes (`pipeline.py`).
   - Enforces Hikayat's check rules: active dialogue choices require skill checks (`DC 5–8`) except the 1 dedicated `dialogue_exit` choice (`stat: "NONE"`, `requirement: 0`, `"ends_dialogue": true`); quest actions require skill checks; never offer/share items not in the player's carried inventory.
4. **5-Language Narration (`en`, `pl`, `ms`, `zh`, `de`)**:
   - `build_language_directive(session)` localizes `outcome_narrative`, `next_narrative`, `scene_title`, and choice labels (including Polish protagonist grammatical gender inflections) while keeping all JSON keys, stat codes (`STR`, `PER`, `END`, `CHA`, `INT`, `AGI`, `LUK`, `NONE`), and status codes strictly in English.

---

## 5. Deterministic Image Prompt Composer (`media/image_prompt_composer.py`, `media/intimate_sdxl.py`)

- **`media/image_prompt_composer.py`**: Converts structured state (scenario style tokens, `format_species_tags`, canonical appearance, qualitative enemy silhouettes, 5-pillar combat art prompt tags, garment/undergarment layers including commando/bra-less fidelity, posture/holding props, 24h clock lighting, and room features) into Danbooru/SDXL/Illustrious tag strings (`DIMENSION_PORTRAIT = "832x1216"`, `DIMENSION_WIDE = "1216x832"`).
- **`media/intimate_sdxl.py`**: Composes intimate scene blocks (`compose_intimate_scene_sdxl_block`) with:
  - `format_intimate_clothing_sdxl_tags`: 6-slot garment-to-Danbooru mapping that strips raw internal state tokens (e.g., `"displaced"`, `"pulled down"`, `"undressed"`).
  - `format_intimate_expression_sdxl_tags`: tiered arousal/climax/afterglow/demeanor expression tags.
  - `format_desire_room_and_surface_sdxl_tags`: 5 Desire Room themes (`normal`, `succubus`, `moon`, `japanese`, `lounge`) + alcove and grounded contact-surface scenery.
  - User-selectable `explicit`/`suggestive` and `pov`/`duo` framing toggles (`normalize_sdxl_intimate_explicitness`, `normalize_sdxl_intimate_framing`), multi-partner support, and strict child-NPC/child-PC stripping.
- Never leak unrevealed hidden intimate traits into visual tags or third-person narration prior to in-scene disclosure/undressing.

---

## 6. Verification Commands
```bash
python .agents/skills/hikayat-llm-prose-and-prompts/scripts/audit_prompt_hygiene.py
python scripts/run_tests.py agent tests/contracts/test_codebase_contracts.py tests/engine/test_cast_contract_and_protagonist_title.py tests/engine/test_unnamed_actor_presence_and_pronouns.py
python scripts/simulate_narrative.py --mode choices --scenario fantasy
```

---

## 7. Common Mistakes & Red Flags
- **Breaking live HTTP client proxy interception**: Replacing `_http_client`, `_embed_http_client`, or `_nsfw_http_client` proxy bindings in `llm_client/__init__.py` with static imports breaks `tests/conftest.py` offline blocking (`test_module_proxies_preserve_submodule_bindings_on_patch_and_delattr`).
- **Polluting `Z0a` / `Z0b` static zones**: Injecting timestamps, random IDs, or session state inside `@functools.cache def build_static_core` destroys KV-cache hit rates and leaks across sessions.
- **Unfrozen retry side effects**: Allowing `run_narration_pass` (`game_engine/turn/narration.py`) to mutate vitals, location, or `npcs_present` violates Invariant D13; always restore mechanical state from `snapshot["applied"]`.
- **Re-feeding raw `<ref>` tags**: Passing stored history into prompts without `strip_pronoun_tags()` / `format_pronouns_for_prompt()` leaks `<ref char="...">` markup into completions.
- **Single-access LLM schemas**: Adding fields to `models/llm_schemas.py` without dict access (`obj["field"]`, `obj.get()`) and `""`/`None` coercion breaks local/open-weights model handling.
- **Leaking raw state tokens, digits in Z3 cues, or choice metadata prefixes**: Allowing raw garment state tokens (`"displaced"`), `[CONSUMABLE_JSON]`/`[DIGITAL_JSON]` envelopes, digits inside zero-digit `Z3` director cues, or `STAT | DC |` / `topic_id` / `category` pipe prefixes into player-facing output violates prose/visual hygiene.
- **Violating `CANON_PERSISTENCE_SHIELD` or dropping retry director parity**: Letting narrative slang/archaisms leak into `@@META`/entity descriptions/location paths, or omitting `beat_profile=` / `choice_focus_directive=` when `run_narration_pass` forwards directives into prompt assembly, breaks canon persistence and retry parity.
