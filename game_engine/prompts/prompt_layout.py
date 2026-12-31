from __future__ import annotations
"""Cache-ordered prompt assembly.

ORDER = least volatile -> most volatile. Providers reuse the KV cache up to the
first byte that differs, so nothing volatile may appear before something stable.
  Z0a  GM_SHARED_RULES                       (global, all modes)
  Z0b  mode rules + output rules + schema    (global per mode)
  Z1   scenario + style                      (per session)
  Z1b  world canon: places, factions, rules  (changes only when the lorebook/roster changes)
  Z2   sheets + scene context + clock        (per turn; clock is always last)
  Z3   user message: quests, waypoints, caseboard, history, actions (per turn)
"""
import functools, hashlib
from typing import TYPE_CHECKING, Any, Literal

from game_engine.prompts.narration_contract import (
    build_narration_quota_anchor,
    build_role_separation_rules,
)

if TYPE_CHECKING:
    from mechanics.narrative.scene.beat_director import TurnBeatProfile

Mode = Literal["narrative", "combat"]
Kind = Literal["turn", "opening"]
SEP = "\n\n"

TURN_OUTPUT_RULES = """TURN OUTPUT REQUIREMENTS:
- `perspective_awareness`: Newly arrived NPCs are oblivious to events before they walked in—never let them reference `[Witnessed by: ...]` history lines lacking their name.
- STRICT PHYSICAL PRESENCE ISOLATION: Characters under 'Contacts elsewhere in the world (NOT present in this scene)' or in other locations MUST NOT physically appear, act, stand nearby, or speak in the room (dialogue mentioning an absent person is allowed).
- PRE-TURN MECHANICAL AUTHORITY: HP, MP, Gold, Inventory, Relationship Affinity, Location, and Quest Stage updates are already resolved in `[PRE-TURN ...]` directives—narrate them faithfully without inventing contradictions.
- ITEM POSSESSION GROUNDING: NPC personal items/food/drinks remain NPC property unless explicitly handed over. In `@@CHOICES`, NEVER generate choices offering, giving, or sharing an item ('your [item]') unless explicitly in the player's carried inventory.
- `@@META`:
  * `pose:`: emit for both the protagonist and active present NPCs when posture or action shifts — optional cosmetic `posture`, `holding`, `action=<brief concrete physical action, e.g. 'tracing collarbone', 'checking padlock' — never stage names like 'Foreplay' or 'Intercourse'>`, and (for physically present actors only) `anchor_prop` (`[slug]` or spot) and `proximity` (`across_room|conversational_distance|side_by_side|personal_space`).
  * `memory:`: 1-sentence notable personal fact/promise for a present NPC, else omit or `none`.
  * `cast:`: `arrive|depart|engage | Exact Name | male|female | short descriptor | reason`. CAST CONTRACT: Only `PRESENT CHARACTERS IN IMMEDIATE SCENE` in STAGE PLAN are physically present—never depict un-staged/invented named actors without a validated `cast: arrive` event.
- PROTAGONIST TITLE EXCLUSIVITY: Refer to the protagonist only as "you" or by name (never their class/role title), and never apply the protagonist's class/role title to an NPC.
- NO PHANTOM COMBAT WHEN NEARBY_ENEMIES IS EMPTY: When `nearby_enemies` is empty (`None`), do NOT narrate active combat or lunging monsters unless a `[STAGE DIRECTION]` explicitly starts combat this turn."""

NARRATIVE_CHOICE_CRAFT_RULES = """CHOICE CRAFT RULES (`@@CHOICES`):
- Ground 4–5 distinct choices in open exploration (focused reactive choices in active dialogue) strictly in the immediate room, present NPCs, and current scene state; NEVER copy Sub-Quest or Campaign End Goal titles.
- ANTI-DIRECTORY RULE: NEVER output bare `'Speak with [NPC]'` lists—every choice must state a concrete stance, inquiry, proposal, or action.
- ACTIVE DIALOGUE: Keep options strictly in-conversation (`CHA`/`INT`/`PER`/`STR`/`END` checks for quests/investigation or social rapport/humor; steer back to active bounties); always include 1 exit (`NONE | 0 | ends_dialogue=true | ...`) and no unrelated room exploration.
- OPEN EXPLORATION: Outside dialogue, offer NPC engagement, quest/prop actions, sensory inspection (`NONE | 0`), or onward travel (never emit dialogue exits; pivot angles on failure/cost or once a room obstacle is solved).
- BUILD, ITEM & SEEDS: Let one option nod naturally to the protagonist's build/utility gear when fitting; use `ITEM | 0 | ...` when carried inventory solves an obstacle and `NONE | 0` for free travel/observation; copy exact `topic_id=<id>` and `category=<cat>` from `[PRE-TURN SOCIAL SEEDS]`, and NEVER put raw stat names, DC integers, or spoilers in labels."""

OPENING_ENTITY_RULES = """OPENING SCENE SETUP RULES:
- `new_entities`: Declare every newly introduced named person, place, or faction with canonical name, race, species, gender, appearance, 2-3 traits, motivation, and mannerisms.
- `campaign_end_goals`: Author 3 scenario-relevant long-term victory conditions (`G1`, `G2`, `G3`).
- `npcs_present`: Include only characters physically present in the immediate opening room.
- `choices`: Propose 4-5 concrete, distinct opening actions grounded strictly in the immediate room, present NPCs, and starting hook. Obey the ANTI-DIRECTORY rule (never bare 'Speak with [NPC]' lists) and NEVER copy Sub-Quest or Campaign End Goal titles as choices."""

_TURN_DIALOGUE_PLACEMENT_CLAUSE = (
    "Keep `@@OUTCOME` to at most a brief faithful PC spoken line/intent + instant reaction; "
    "place NPC replies and banter in `@@NEXT`."
)
_OPENING_DIALOGUE_PLACEMENT_CLAUSE = (
    "Keep protagonist spoken lines brief and faithful to the starting setup; "
    "let present NPCs drive spoken replies, banter, and conversational momentum."
)

NARRATIVE_TURN_MODE_RULES = f"""CORE ATTRIBUTES: STR (might), PER (senses/ranged), END (stamina), CHA (presence), INT (lore/magic), AGI (reflexes/stealth), LUK (fortune).

{build_role_separation_rules("turn")}

TURN NARRATION RULES:
- **Checks, Fail-Forward & Ticking Clocks:** Narrate pre-rolled check tiers (`Critical Success`/`Success`/`Failure`/`Critical Failure`) faithfully. FAIL-FORWARD: on `Failure`, advance via (1) Complication/Escalation, (2) Success at a Cost (social/narrative friction in non-combat; physical danger in combat/hazards), or (3) Tactical Shift—never static dead-ends; on `Critical Failure`, narrate a dramatic setback/ambush/trap. Countdown threats breach by Turn 3—never stall "seconds away"; quests never lock to one room.
- **Naming & Accompanied Travel:** Reuse exact `KNOWN WORLD`/roster names (preserving cultural name order & faction titles—never invent aliases like "The President"). Name any NPC interacted with; keep crowds unnamed; name accompanied traveling partners on arrival without bystanders crowding them out.
- **Age & Identity Safety:** `age_group` (`child|teen|young_adult|adult|middle_aged|elder`, default `young_adult` outside school; apparent stage for long-lived races) is immutable: non-`child` tiers (incl. `teen`) are canonically 18+; `child` characters stay strictly platonic with zero sexualization.
- **Dialogue Placement & Anti-Cliché:** {_TURN_DIALOGUE_PLACEMENT_CLAUSE} Give characters distinct voices/anecdotes; BAN sycophancy ("You're different from the others", "It's... refreshing", "mask slipping") and ungrounded stutters ("I-I...", "w-what...").
- **Caseboard, Hierarchy & Story Brief:** Offer `[REVEAL EVIDENCE]`/`[CONFRONT]` in `@@CHOICES` for verified suspects in `INVESTIGATION EVIDENCE CASEBOARD`. Honor `[ROOM HIERARCHY & PROTOCOL]` and `[DIALOGUE HIERARCHY DIRECTIVE]` (titles + `Sie`/`Pan`/`Pani`/`Tuanku`/`Patik`/`您`) inside NPC quotes while `reverse_superior` narrator prose keeps `"you"`. Ignore `[GM STORY BRIEF]` in intimacy, Desire Room, or Combat Sim."""

COMBAT_TURN_MODE_RULES = """You are the Game Master in COMBAT ENCOUNTER state.
Active hostile enemies are locked in battle with the party!

COMBAT NARRATION RULES:
- TWO-ROLE COMBAT CONTRACT:
  * `@@OUTCOME` (Action & Direct Ripple / Player's Move): Narrate the player's combat action and immediate strike/spell/defense + enemy counter-attack matching the `DETERMINISTIC COMBAT RESULT` directive, equipped weapons/abilities, and brief faithful combat barks. STOP once the direct exchange lands.
  * `@@NEXT` (Storyteller / World's Move): Narrate immediate battlefield evolution—shifted stances, wounded or enraged posture, pack coordination, tactical NPC callouts, and tactical tension without re-hashing `@@OUTCOME`.
- STRICT IMMERSION RULE (NO NUMBERS IN PROSE): NEVER write numeric HP/MP values, damage integers, percentages, roll values, or stat/DC numbers inside `@@OUTCOME` or `@@NEXT`. Portray wounds, exhaustion, shields, and stamina strictly through physical sensory prose.
- ENEMY HEALTH & DEFEAT FIDELITY:
  * If `DETERMINISTIC COMBAT RESULT` shows an enemy still has HP > 0, that enemy is STILL ALIVE, STANDING, AND FIGHTING (describe wounds or stagger, NEVER premature death/collapse).
  * If declared `ENEMY DEFEATED` (HP <= 0), narrate that enemy's decisive defeat, collapse, or banishment this turn.
- On failed player checks, narrate the enemy's retaliation or tactical counter-attack faithfully.
- Do NOT generate investigation clues during active combat, and do NOT emit `@@CHOICES` during active combat (tactical combat decks are supplied by the engine)."""

@functools.cache
def build_static_core(mode: Mode, kind: Kind) -> str:
    """Z0a + Z0b. Pure function of constants, so it is byte-identical in every process."""
    from llm_client import GM_SHARED_RULES                       # lazy: avoids import cycles
    from game_engine.prompts.schemas import (
        COMBAT_SENTINEL_FORMAT,
        NARRATIVE_SENTINEL_FORMAT,
        SCENE_SCHEMA,
    )
    from mechanics.combat.core import COMBAT_SYSTEM_PROMPT, COMBAT_CHOICE_SCHEMA
    import json
    if kind == "turn":
        mode_block = COMBAT_TURN_MODE_RULES if mode == "combat" else NARRATIVE_TURN_MODE_RULES
        schema = COMBAT_SENTINEL_FORMAT if mode == "combat" else NARRATIVE_SENTINEL_FORMAT
        tail = [TURN_OUTPUT_RULES]
        if mode == "narrative":
            tail.append(NARRATIVE_CHOICE_CRAFT_RULES)
        schema_hdr = f"OUTPUT SCHEMA (respond matching this exact section format — NO JSON fences or braces):\n{schema}"
    else:
        mode_block = (
            COMBAT_SYSTEM_PROMPT
            if mode == "combat"
            else (
                NARRATIVE_TURN_MODE_RULES
                .replace(build_role_separation_rules("turn"), build_role_separation_rules("opening"))
                .replace(_TURN_DIALOGUE_PLACEMENT_CLAUSE, _OPENING_DIALOGUE_PLACEMENT_CLAUSE)
                .replace("`@@TITLE`", "`scene_title`")
                .replace("`@@OUTCOME`", "`narrative`")
                .replace("`@@NEXT`", "`narrative`")
                .replace("`@@CHOICES`", "`choices`")
                .replace("`@@META`", "`metadata`")
                .replace("@@TITLE", "scene_title")
                .replace("@@OUTCOME", "narrative")
                .replace("@@NEXT", "narrative")
                .replace("@@CHOICES", "choices")
                .replace("@@META", "metadata")
            )
        )
        schema = json.dumps(COMBAT_CHOICE_SCHEMA) if mode == "combat" else SCENE_SCHEMA
        tail = [OPENING_ENTITY_RULES] if mode == "narrative" else []
        schema_hdr = f"OUTPUT SCHEMA (respond with JSON matching this):\n{schema}"
    return SEP.join([GM_SHARED_RULES, mode_block, *tail, schema_hdr])

def _is_female_gender(raw_gender: str | None) -> bool:
    val = str(raw_gender or "").lower().strip()
    return any(kw in val for kw in ("fem", "woman", "girl", "lady", "she", "kobieta", "perempuan", "wanita"))


def _style_voice_directive_for_lang(
    lang: str,
    eff_style: str,
    *,
    is_sms: bool = False,
    pacing: str = "adaptive",
) -> str:
    """Return style-aware register, diction & slang localization instructions for a language code."""
    _ = pacing  # vivid and normal are pace-agnostic across all non-English languages
    if lang == "ms":
        if eff_style == "brainrot":
            return (
                "- STYLE OVERRIDE (BRAINROT — MALAYSIAN GEN-Z/ALPHA SLANG): Write in chaotic, funny casual Bahasa Melayu (`kau`/`aku`/`bro`/`member`) blending ALL THREE layers:\n"
                "  1. Native MY internet/TikTok slang (`koyak`, `padu`, `pishang`, `barai`, `palatau`, `terpaling`, `mantap mat`).\n"
                "  2. Deadpan literal Malay translations for English meme idioms (`GOAT` -> `kambing`, `cook`/`cooked`/`let him cook` -> `masak`/`kena masak`/`biar dia masak`, `touch grass` -> `sentuh rumput`, `locked in` -> `kunci habis`, `no cap` -> `tiada topi`).\n"
                "  3. Direct untranslated brainrot loanwords where no literal Malay equivalent exists (`rizz`, `Ohio`, `skibidi`, `gyatt`, `mogging`, `mewing`, `delulu`, `aura`, `sigma`, `fanum tax`).\n"
                "- DICTION: Use blunt, direct literal wording (no coy euphemisms) in both prose and choices; keep physical actions clear and followable; rotate ~2-4 fresh slang hits per paragraph (1-2 in short texts) without spamming one catchphrase every line."
            )
        if eff_style == "shakespearean":
            return (
                "- STYLE OVERRIDE (SHAKESPEAREAN — HIKAYAT KLASIK / ISTANA): Use elevated theatrical Classical Malay "
                "(`hamba`, `tuan hamba`, `gerangan`, `adinda`/`kakanda`, `hatta`, `syahadan`, `arakian`) with ornate figurative euphemisms and poetic courtly rhythm in both prose and choices."
            )
        if is_sms:
            return "- Use natural, conversational Bahasa Melayu mobile texting / social media register (relaxed everyday phrasing such as 'awak'/'kau'/'saya' suited to closeness, natural particles like 'lah'/'kan' when casual — avoid stiff formal textbook prose or unprompted English switching)."
        if eff_style == "noir":
            return (
                "- STYLE OVERRIDE (NOIR — DETEKTIF KELAM): Write narrator prose and choices in clipped hardboiled staccato Bahasa Melayu sentences—"
                "a world-weary cynical narrator voice with sharp shadow-and-rain pulp metaphors, moody figurative phrasing, and stylized euphemism without fade-to-black; "
                "keep NPC spoken quotes strictly grounded in each NPC's canonical persona."
            )
        if eff_style == "witty":
            return (
                "- STYLE OVERRIDE (WITTY — SATIRA BERSAHAJA): Write narrator prose and choices in Bahasa Melayu as a bold deadpan satirical narrator—"
                "sharp ironic asides, dry roasting of botched rolls and absurd situations, punchline timing, and mock-serious understatement using direct literal wording (no coy euphemisms, zero Gen-Z/internet meme slang, zero RPG jargon). "
                "TONAL GRACE: Soften deadpan roasting into playful dry warmth (never mood-killing mockery) during active intimacy (S3-S5) and genuine tragedy or death. "
                "Keep NPC spoken quotes strictly grounded in each NPC's canonical persona."
            )
        if eff_style == "vivid":
            return (
                "- STYLE OVERRIDE (VIVID — SASTERA DERIA): Write rich, atmospheric Bahasa Melayu RPG prose ('kamu' or 'anda') packed with sensory texture, lighting, and evocative literary imagery across every pacing; "
                "portray physical actions, combat, and adult intimacy through rich sensory literary diction while keeping every beat clear, unmistakable, and never fade-to-black in both prose and choices."
            )
        return (
            "- Use clean, plain, modern Bahasa Melayu prose ('kamu' or 'anda' adapted naturally, active concrete verbs, straightforward sentences) "
            "with zero literary ornamentation, purple metaphors, archaisms, or slang, and direct literal wording (no coy euphemisms) in both prose and choices."
        )

    if lang == "zh":
        if eff_style == "brainrot":
            return (
                "- STYLE OVERRIDE (BRAINROT — 中文抽象热梗): Write in high-energy Simplified Chinese Gen-Z / internet meme style ('你' for protagonist), "
                "blending 抽象梗 (`破防`, `硬控`, `红温`, `汗流浃背`, `纯小丑`, `拉满`, `包的`, `顶级理解`, `小丑竟是我自己`, plus loanwords like `aura`/`rizz` when fitting). "
                "Use direct literal wording (no coy euphemisms) in both prose and choices; keep physical action clear and rotate ~2-4 fresh hits per paragraph without unreadable gibberish."
            )
        if eff_style == "shakespearean":
            return (
                "- STYLE OVERRIDE (SHAKESPEAREAN — 古风戏剧半文白): Write in theatrical classical Simplified Chinese stage prose "
                "(`汝`, `阁下`, `岂非`, `嗟夫`, `何其`, poetic classical metaphors and figurative euphemisms) in both prose and choices."
            )
        if is_sms:
            return "- Use natural everyday Simplified Chinese mobile chat / social media phrasing."
        if eff_style == "noir":
            return (
                "- STYLE OVERRIDE (NOIR — 冷硬派侦探): Write narrator prose and choices in clipped hardboiled staccato Simplified Chinese ('你')—"
                "a world-weary cynical narrator voice with sharp shadow-and-rain pulp metaphors, moody figurative phrasing, and stylized euphemism without fade-to-black; "
                "keep NPC spoken quotes strictly grounded in each NPC's canonical persona."
            )
        if eff_style == "witty":
            return (
                "- STYLE OVERRIDE (WITTY — 冷面反讽): Write narrator prose and choices in Simplified Chinese ('你') as a bold deadpan satirical narrator—"
                "sharp ironic asides, dry roasting of botched rolls and absurd predicaments, crisp punchline timing, and mock-serious understatement with direct literal wording (no coy euphemisms, zero Gen-Z/internet meme slang, zero RPG jargon). "
                "TONAL GRACE: Soften deadpan roasting into playful dry warmth (never mood-killing mockery) during active intimacy (S3-S5) and genuine tragedy or death. "
                "Keep NPC spoken quotes strictly grounded in each NPC's canonical persona."
            )
        if eff_style == "vivid":
            return (
                "- STYLE OVERRIDE (VIVID — 感官文学): Write rich, atmospheric Simplified Chinese RPG prose ('你') filled with sensory texture, lighting, and evocative literary imagery across every pacing; "
                "portray physical actions, combat, and adult intimacy through rich sensory literary diction while keeping every beat clear, unmistakable, and never fade-to-black in both prose and choices."
            )
        return (
            "- Use clean, plain, modern Simplified Chinese prose ('你' for second-person, active concrete verbs, straightforward sentences) "
            "with zero literary ornamentation, purple metaphors, archaisms, or slang, and direct literal wording (no coy euphemisms) in both prose and choices."
        )

    if lang == "pl":
        if eff_style == "brainrot":
            return (
                "- STYLE OVERRIDE (BRAINROT — POLSKI SLANG GEN-Z/ALPHA): Write in chaotic, funny Polish youth/internet slang "
                "(`rel`, `essa`, `odklejka`, `baza`, `ugotowany`, `dojechany`, `sigma`, `aura`, `rizz`, `delulu`, `Ohio`, `skibidi`) "
                "using direct literal wording (no coy euphemisms) in both prose and choices, while strictly preserving protagonist grammatical gender verb/adjective endings and keeping physical actions clear (~2-4 rotated slang hits per paragraph)."
            )
        if eff_style == "shakespearean":
            return (
                "- STYLE OVERRIDE (SHAKESPEAREAN — STYL STAROPOLSKI / TEATRALNY): Write in elevated theatrical Polish drama cadence "
                "(`aliści`, `zaiste`, `waćpan`/`waćpanna`, `azaliż`, poetic stage metaphors and stylized euphemisms) in both prose and choices while strictly preserving protagonist grammatical gender endings."
            )
        if is_sms:
            return "- Use natural, everyday Polish mobile texting / social timeline phrasing (casual 'ty' form, natural colloquialisms, zero stiff bookish prose)."
        if eff_style == "noir":
            return (
                "- STYLE OVERRIDE (NOIR — CZARNY KRYMINAŁ): Write narrator prose and choices in clipped hardboiled staccato Polish sentences—"
                "a world-weary cynical narrator voice with sharp shadow-and-rain pulp metaphors, moody figurative phrasing, and stylized euphemism without fade-to-black; "
                "strictly preserve protagonist grammatical gender endings and keep NPC spoken quotes grounded in each character's canonical persona."
            )
        if eff_style == "witty":
            return (
                "- STYLE OVERRIDE (WITTY — SUCHA SATYRA): Write narrator prose and choices in Polish as a bold deadpan satirical narrator—"
                "sharp ironic asides, dry roasting of botched rolls and absurd situations, crisp punchline timing, and mock-serious understatement with direct literal wording (no coy euphemisms, zero Gen-Z/internet meme slang, zero RPG jargon). "
                "TONAL GRACE: Soften deadpan roasting into playful dry warmth (never mood-killing mockery) during active intimacy (S3-S5) and genuine tragedy or death. "
                "Strictly preserve protagonist grammatical gender endings and keep NPC spoken quotes grounded in each NPC's canonical persona."
            )
        if eff_style == "vivid":
            return (
                "- STYLE OVERRIDE (VIVID — PROZA SENSORYCZNA): Rich, sensory literary Polish RPG prose with evocative imagery across all pacings "
                "(clear actions, never fade-to-black; preserve protagonist gender endings)."
            )
        return (
            "- Use clean, plain, modern Polish prose (active concrete verbs, straightforward sentences, zero literary ornamentation, purple metaphors, archaisms, or slang) "
            "with direct literal wording (no coy euphemisms) in both prose and choices, strictly preserving protagonist grammatical gender endings."
        )

    if lang == "de":
        if eff_style == "brainrot":
            return (
                "- STYLE OVERRIDE (BRAINROT — DEUTSCHES JUGENDWORT / GEN-Z SLANG): Write in chaotic, comedic German internet slang ('du' form) "
                "blending Jugendwort & meme terms (`digga`, `lost`, `aura`, `wild`, `gecooked`, `stabil`, `cringe`, `rizz`, `delulu`, `locked in`, `skibidi`, `Ohio`). "
                "Use direct literal wording (no coy euphemisms) in both prose and choices; keep physical action followable and rotate ~2-4 fresh hits per paragraph."
            )
        if eff_style == "shakespearean":
            return (
                "- STYLE OVERRIDE (SHAKESPEAREAN — KLASSISCHES BÜHNENDEUTSCH): Write in theatrical Early-Modern / Schiller-Goethe German drama cadence "
                "(`fürwahr`, `wohlan`, `ward`, `dünkt`, elevated stage metaphors and stylized euphemisms) using 'du'/'euch' dramatically in both prose and choices."
            )
        if is_sms:
            return "- Use natural everyday German mobile chat / social media phrasing ('du' form)."
        if eff_style == "noir":
            return (
                "- STYLE OVERRIDE (NOIR — HARTGESOTTENER KRIMI): Write narrator prose and choices in clipped hardboiled staccato German ('du' form)—"
                "a world-weary cynical narrator voice with sharp shadow-and-rain pulp metaphors, moody figurative phrasing, and stylized euphemism without fade-to-black; "
                "keep NPC spoken quotes strictly grounded in each NPC's canonical persona."
            )
        if eff_style == "witty":
            return (
                "- STYLE OVERRIDE (WITTY — TROCKENER SPOTT): Write narrator prose and choices in German ('du' form) as a bold deadpan satirical narrator—"
                "sharp ironic asides, dry roasting of botched rolls and absurd situations, crisp punchline timing, and mock-serious understatement with direct literal wording (no coy euphemisms, zero Gen-Z/internet meme slang, zero RPG jargon). "
                "TONAL GRACE: Soften deadpan roasting into playful dry warmth (never mood-killing mockery) during active intimacy (S3-S5) and genuine tragedy or death. "
                "Keep NPC spoken quotes strictly grounded in each NPC's canonical persona."
            )
        if eff_style == "vivid":
            return (
                "- STYLE OVERRIDE (VIVID — SINNLICHE LITERATURPROSA): Write rich, atmospheric German RPG prose ('du' form) filled with sensory texture, lighting, and evocative literary imagery across every pacing; "
                "portray physical actions, combat, and adult intimacy through rich sensory literary diction while keeping every beat clear, unmistakable, and never fade-to-black in both prose and choices."
            )
        return (
            "- Use clean, plain, modern German prose ('du' form, active concrete verbs, straightforward sentences, zero literary ornamentation, purple metaphors, archaisms, or slang) "
            "with direct literal wording (no coy euphemisms) in both prose and choices."
        )

    # English SMS style override (strictly full-world styles: brainrot / shakespearean)
    if is_sms and eff_style == "brainrot":
        return (
            "- STYLE OVERRIDE (BRAINROT SMS): Write messages/posts in comedic Gen-Z / Alpha internet slang "
            "(`cooked`, `locked in`, `aura`, `rizz`, `delulu`, `no cap`, `fr`, `crashout`, `Ohio`, `skibidi`) matching the speaker's personality."
        )
    if is_sms and eff_style == "shakespearean":
        return (
            "- STYLE OVERRIDE (SHAKESPEAREAN SMS): Write playful theatrical Elizabethan messages/posts "
            "(`thee`, `thou`, `dost`, `hath`, `forsooth`) while keeping JSON keys and canonical names intact."
        )
    return ""


def build_language_directive(session: dict, kind: Kind = "turn") -> str:
    from game_engine.prompts.system_prompts import resolve_style_and_pacing
    lang = str(session.get("narration_language") or session.get("language") or "en").lower().strip().split("-")[0]
    eff_style, eff_pacing, _ = resolve_style_and_pacing(session)
    is_opening = kind == "opening"
    fields_clause = (
        "`narrative`, `scene_title`, and all `choices.label`"
        if is_opening else
        "the `@@TITLE` heading, `@@OUTCOME` and `@@NEXT` prose, and all `@@CHOICES` action labels"
    )
    schema_rule = (
        "Keep all JSON keys (e.g. 'narrative', 'choices'), enum codes ('target_prop_slug', 'prop_action', 'anchor_prop', 'proximity'), stat abbreviations (STR, PER, END, CHA, INT, AGI, LUK, NONE), and status effect codes strictly in English."
        if is_opening else
        "Keep all section headers (`@@TITLE:`, `@@OUTCOME`, `@@NEXT`, `@@META`, `@@CHOICES`), `@@META` keys (`memory:`, `pose:`, `cloth:`, `cast:`, `epistemic:`), structured tags/enums (`topic_id=`, `category=`, `target_prop_slug=`, `prop_action=move|hide|search|interact`, `anchor_prop=`, `proximity=across_room|conversational_distance|side_by_side|personal_space`), and stat abbreviations (STR, PER, END, CHA, INT, AGI, LUK, ITEM, NONE) strictly in English."
    )
    style_line = _style_voice_directive_for_lang(lang, eff_style, is_sms=False, pacing=eff_pacing)
    if lang == "pl":
        lead_gender = session.get("lead_character_gender") or session.get("gender") or "male"
        is_female = _is_female_gender(lead_gender)
        gender_inflection = (
            "The protagonist is FEMALE. Use feminine verb endings and adjectives when describing them "
            "(e.g., 'zrobiłaś', 'poszłaś', 'zauważyłaś', 'byłaś gotowa')."
            if is_female else
            "The protagonist is MALE. Use masculine verb endings and adjectives when describing them "
            "(e.g., 'zrobiłeś', 'poszedłeś', 'zauważyłeś', 'byłeś gotowy')."
        )
        return (
            "LANGUAGE DIRECTIVE: POLISH (Język polski)\n"
            f"- Output {fields_clause} strictly in natural, immersive Polish.\n"
            f"{style_line}\n"
            f"- GRAMMATICAL GENDER: {gender_inflection}\n"
            f"- CRITICAL SCHEMA RULE: {schema_rule}\n"
            "- Procedural items, weapon descriptors, and NPC titles must be in natural Polish (e.g. 'Żelazny miecz', 'Karczmarz', 'Mikstura leczenia'). Keep proper character names and place names intact."
        )
    elif lang == "ms":
        return (
            "LANGUAGE DIRECTIVE: MALAY (Bahasa Melayu)\n"
            f"- Output {fields_clause} strictly in Bahasa Melayu matching the active Narrative Style.\n"
            f"{style_line}\n"
            f"- CRITICAL SCHEMA RULE: {schema_rule}\n"
            "- Procedural items, weapon descriptors, and NPC titles must be in natural Malay (e.g. 'Pedang Besi', 'Pemilik Kedai', 'Penawar Luka'). Keep proper character names and place names intact."
        )
    elif lang == "zh":
        return (
            "LANGUAGE DIRECTIVE: CHINESE MANDARIN (中文 / 简体中文)\n"
            f"- Output {fields_clause} strictly in Simplified Chinese matching the active Narrative Style.\n"
            f"{style_line}\n"
            f"- CRITICAL SCHEMA RULE: {schema_rule}\n"
            "- Procedural items, weapon descriptors, and NPC titles must be in natural Chinese (e.g. '铁剑', '客栈掌柜', '治疗药水'). Keep proper character names and place names intact."
        )
    elif lang == "de":
        return (
            "LANGUAGE DIRECTIVE: GERMAN (Deutsch)\n"
            f"- Output {fields_clause} strictly in German matching the active Narrative Style.\n"
            f"{style_line}\n"
            f"- CRITICAL SCHEMA RULE: {schema_rule}\n"
            "- Procedural items, weapon descriptors, and NPC titles must be in natural German (e.g. 'Eisenschwert', 'Wirt', 'Heiltrank'). Keep proper character names and place names intact."
        )
    return ""


def build_side_channel_language_directive(
    session: dict | None,
    *,
    text_fields: tuple[str, ...] = (),
    preserve_fields: tuple[str, ...] = (),
    style: Literal["narrative", "sms"] = "narrative",
    speaker_gender: str | None = None,
    recipient_gender: str | None = None,
) -> str:
    """Builds a compact language & schema-preservation directive for side-channel LLM subsystems."""
    if not session or not isinstance(session, dict):
        return ""
    from game_engine.prompts.system_prompts import resolve_style_and_pacing
    lang = str(session.get("narration_language") or session.get("language") or "en").lower().strip().split("-")[0]
    eff_style, _, _ = resolve_style_and_pacing(session)

    # Persistent canon subsystems (style="narrative": quests, bounties, digests) never receive slang/archaic overrides.
    # Ephemeral SMS/feed channels (style="sms") receive full-world overrides (brainrot/shakespearean) only.
    if lang == "en":
        if style == "sms" and eff_style in ("brainrot", "shakespearean"):
            en_voice = _style_voice_directive_for_lang("en", eff_style, is_sms=True)
            fields_target = (
                ", ".join(f"`{f}`" for f in text_fields)
                if text_fields
                else "all message/post text values"
            )
            preserve_note = "Keep all JSON keys, proper character names, and canonical location paths strictly intact."
            if preserve_fields:
                preserve_note += f" Keep {', '.join(f'`{f}`' for f in preserve_fields)} strictly unchanged."
            return (
                "PHONE VOICE DIRECTIVE:\n"
                f"- Apply to {fields_target}.\n"
                f"{en_voice}\n"
                f"- CRITICAL SCHEMA RULE: {preserve_note}"
            )
        return ""

    if lang not in ("pl", "ms", "zh", "de"):
        return ""

    effective_side_style = (
        eff_style
        if (style == "sms" and eff_style in ("brainrot", "shakespearean"))
        else "normal"
    )

    fields_target = (
        ", ".join(f"`{f}`" for f in text_fields)
        if text_fields
        else "all player-facing prose/text values"
    )
    preserve_note = (
        "Keep all JSON keys, proper character names, and canonical location paths (`Zone -> Primary Place`) strictly in English/canonical form."
    )
    if preserve_fields:
        preserve_list = ", ".join(f"`{f}`" for f in preserve_fields)
        preserve_note += f" Keep {preserve_list} strictly in canonical English / exact provided strings (do NOT translate them)."

    if lang == "pl":
        if style == "sms":
            gender_parts: list[str] = []
            if speaker_gender:
                spk_f = _is_female_gender(speaker_gender)
                gender_parts.append(
                    "Speaker ('ja') is FEMALE — use feminine 1st-person verb/adjective endings (e.g. 'byłam', 'zrobiłam')."
                    if spk_f else
                    "Speaker ('ja') is MALE — use masculine 1st-person verb/adjective endings (e.g. 'byłem', 'zrobiłem')."
                )
            eff_recip = recipient_gender or session.get("lead_character_gender") or session.get("gender")
            if eff_recip:
                rec_f = _is_female_gender(eff_recip)
                gender_parts.append(
                    "Recipient ('ty') is FEMALE — use feminine 2nd-person endings (e.g. 'byłaś', 'widziałaś')."
                    if rec_f else
                    "Recipient ('ty') is MALE — use masculine 2nd-person endings (e.g. 'byłeś', 'widziałeś')."
                )
            gender_line = (
                f"- GRAMMATICAL GENDER: {' '.join(gender_parts)}\n"
                if gender_parts else ""
            )
            register_line = _style_voice_directive_for_lang("pl", effective_side_style, is_sms=True) + "\n"
        else:
            lead_gender = session.get("lead_character_gender") or session.get("gender") or (session.get("character") or {}).get("gender") or "male"
            is_female = _is_female_gender(lead_gender)
            gender_line = (
                "- GRAMMATICAL GENDER: The protagonist is FEMALE (use feminine Polish endings when addressing/describing them, e.g. 'zrobiłaś', 'gotowa').\n"
                if is_female else
                "- GRAMMATICAL GENDER: The protagonist is MALE (use masculine Polish endings when addressing/describing them, e.g. 'zrobiłeś', 'gotowy').\n"
            )
            register_line = "- Use natural, evocative Polish RPG prose.\n"
        return (
            "LANGUAGE DIRECTIVE: POLISH (Język polski)\n"
            f"- Output {fields_target} strictly in natural, idiomatic Polish.\n"
            f"{register_line}"
            f"{gender_line}"
            f"- CRITICAL SCHEMA RULE: {preserve_note}"
        )

    if lang == "ms":
        register_line = _style_voice_directive_for_lang("ms", effective_side_style, is_sms=(style == "sms")) + "\n"
        return (
            "LANGUAGE DIRECTIVE: MALAY (Bahasa Melayu)\n"
            f"- Output {fields_target} strictly in Bahasa Melayu.\n"
            f"{register_line}"
            f"- CRITICAL SCHEMA RULE: {preserve_note}"
        )

    if lang == "zh":
        register_line = _style_voice_directive_for_lang("zh", effective_side_style, is_sms=(style == "sms")) + "\n"
        return (
            "LANGUAGE DIRECTIVE: CHINESE MANDARIN (中文 / 简体中文)\n"
            f"- Output {fields_target} strictly in Simplified Chinese.\n"
            f"{register_line}"
            f"- CRITICAL SCHEMA RULE: {preserve_note}"
        )

    # lang == "de"
    register_line = _style_voice_directive_for_lang("de", effective_side_style, is_sms=(style == "sms")) + "\n"
    return (
        "LANGUAGE DIRECTIVE: GERMAN (Deutsch)\n"
        f"- Output {fields_target} strictly in German.\n"
        f"{register_line}"
        f"- CRITICAL SCHEMA RULE: {preserve_note}"
    )

def build_anomalous_resonance_directive(session: dict) -> str:
    """Static Z1 genre rule for Awakened Resonance (independent of player stats/pips for KV-cache stability)."""
    from content import scenario_data
    if not scenario_data.is_anomalous_incursions_scenario(session.get("scenario")):
        return ""
    return (
        "AWAKENED RESONANCE & ELEMENTAL LOCK GROUNDING:\n"
        "- Every Awakened individual (including the protagonist) has a permanently locked Attribute, Combat Archetype, and Ability Medium listed in `[Awakened Resonance: ...]` on their Character Sheet.\n"
        "- Freeform actions aligned with a character's locked Attribute and Medium manifest naturally with sensory flavor and circumstantial synergy.\n"
        "- If the protagonist attempts a freeform anomalous power outside their locked Attribute or Medium (unless channelled through an explicitly equipped Relic), narrate the attempt fizzling—it must fizzle or fail to resonate in-universe.\n"
        "- Awakened individuals may also bear additive zero-MP Entity Contracts (`[Entity Contracts — ...]`); weave their subtle physical Contract Tells naturally into sensory prose, and when a Pact invocation or toll occurs, portray the atmospheric anomalous manifestation without quoting raw HP, Credits, percentages, or DC numbers.\n"
        "- An `[ANOMALOUS CONTAINMENT OUTCOME DIRECTIVE]` may explicitly initiate combat even when `nearby_enemies` starts empty.\n"
        "- Awakened individuals are rare people granted innate Resonance abilities who can fight anomalies—they may be agency operatives, independent freelancers, ordinary civilians, or criminals.\n"
        "- Unawakened individuals are ordinary people with no innate mana or Resonance abilities (0 MP); mundane weapons struggle against anomalies and cannot harm incorporeal entities unless they wield anomalous gear, and anomalies inflict heavier wounds on them. Never leak raw stat numbers, Pip counts, Stability percentages, or bracketed internal tags into narrative prose."
    )

def build_scenario_genre_zone_rules(session: dict, kind: Kind = "turn") -> str:
    """Z1: scope genre archetypes, anatomy/undergarment rules, peer boundaries, and mature climax pacing to the active scenario."""
    from content import scenario_data
    scen = session.get("scenario")
    scen_low = str(scen or "").strip().lower()
    tags = {str(t).lower() for t in (scenario_data.get_scenario_tags(scen) or [])}
    choices_ref = "`choices`" if kind == "opening" else "`@@CHOICES`"
    rules: list[str] = []

    if (
        (tags & {"furry", "beastfolk", "anthro"})
        or "furry" in scen_low
        or "beastfolk" in scen_low
    ):
        rules.append("BEASTFOLK COAT & HAIR: Match beastfolk dyed hair vs. natural coat/scales.")
    if scenario_data.is_high_school_scenario(scen) or not scenario_data.is_combat_enabled(scen):
        rules.append(
            "SOCIAL CONTACT FREEDOM: Any named sapient character (students, faculty, staff, clerks, family, townspeople) "
            "may become a Contact and build affinity. Non-`child` characters are canonically 18+; `child` characters remain strictly platonic."
        )
    if (
        scenario_data.is_anomalous_high_school_scenario(scen)
        and not scenario_data.is_anomalous_incursions_scenario(scen)
    ):
        rules.append(
            "ANOMALOUS COMBAT INITIATION: An `[ANOMALOUS CONTAINMENT OUTCOME DIRECTIVE]` may explicitly initiate combat even when `nearby_enemies` starts empty."
        )
    if scenario_data.is_nsfw_scenario(scen):
        rules.append(
            "UNDERWEAR & DISCLOSURE CONTINUITY: Respect Commando/Bra-less states (zero phantom underwear or unrevealed hidden traits before disclosure/undressing)."
        )
        rules.append(
            "MATURE SCENE & PLAYER CLIMAX PRIMACY: Match intimacy pacing, character dynamic (`intimate_demeanor` / `intimate_dynamic`), "
            "and canonical undergarment state faithfully; avoid generic stuttering clichés. During active intercourse/intimacy, an NPC partner's climax "
            "is a mid-scene peak that intensifies the act and NEVER ends the encounter or triggers post-coital collapse/aftercare until the PLAYER climaxes "
            f"or explicitly withdraws; keep active continuation options (`END`/`STR`/`AGI`/`CHA`) plus at most one `NONE | 0` gentle pause/withdraw option in {choices_ref}."
        )
    if (
        scenario_data.is_nsfw_scenario(scen)
        or scenario_data.is_high_school_scenario(scen)
        or "slice_of_life" in scen_low
    ):
        rules.append(
            "ROMANCE & PROFILE TRUTH: Answer romance/virginity inquiries truthfully (zero fake exes for virgins) aligned to protagonist gender; voice concrete details on successful profile checks."
        )
    if "space" in tags or "cyberpunk" in tags or "sci_fi" in tags:
        rules.append("GENRE TEXTURE: Ground scenes in sci-fi/cyberpunk motifs (netrunning, telemetry, salvage, corporate intrigue).")
    elif "post_apocalypse" in tags:
        rules.append("GENRE TEXTURE: Ground scenes in survival scarcity, signal recovery, radiation hazards, and wasteland factions.")

    return "\n".join(rules)


def build_session_zone(session: dict, kind: Kind = "turn") -> str:
    """Z1: changes only when scenario / style settings change."""
    import game_engine
    return SEP.join(p.strip() for p in [
        game_engine._scenario_block(session),
        game_engine._style_block(session, kind=kind),
        build_scenario_genre_zone_rules(session, kind=kind),
        build_anomalous_resonance_directive(session),
        build_language_directive(session, kind=kind),
    ] if p and p.strip())

#: Fixed size cap for Z1b. Deliberately NOT tied to DynamicTokenBudget's scene mode:
#: a mode switch (combat <-> exploration) must never change these bytes.
WORLD_CANON_MAX_CHARS = 2400
WORLD_CANON_COMPACT_MAX_CHARS = 1200
WORLD_CANON_HEADER = "KNOWN WORLD - CANON (stable reference: established places, factions & canon rules):"
SCENE_CONTEXT_HEADER = "KNOWN WORLD - CURRENT SCENE (location, people present, live standings):"

def _cap(text: str, limit: int) -> str:
    """Deterministic tail cut at the last line / list boundary before `limit`."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    boundary = max(cut.rfind("\n"), cut.rfind("; "))
    return (cut[:boundary] if boundary > limit // 2 else cut).rstrip(" ;\n") + " …"

def build_world_canon_zone(
    session: dict,
    world: dict | None = None,
    *,
    prompt_profile: str | None = None,
    preloaded_spine: dict[str, Any] | None = None,
    preloaded_story_quest: dict[str, Any] | None = None,
    spine_preloaded: bool = False,
    story_quest_preloaded: bool = False,
) -> str:
    """Z1b: slow-changing world facts + chapter-stable GM story brief (never reads intimacy/scene volatility)."""
    import db
    import game_engine
    from game_engine.quests.story_director import build_gm_story_brief
    from mechanics.system.memory.budget import resolve_session_prompt_profile

    eff_profile = resolve_session_prompt_profile(session, explicit_profile=prompt_profile)
    limit = WORLD_CANON_COMPACT_MAX_CHARS if eff_profile == "compact" else WORLD_CANON_MAX_CHARS
    sid = int(session.get("id") or 0) if isinstance(session, dict) else 0
    text = game_engine._world_canon_text(sid, world=world) if sid else ""

    spine: dict[str, Any] | None = None
    active_dossier: dict[str, Any] | None = None
    brief_sess: dict[str, Any] = dict(session) if isinstance(session, dict) else {}
    if sid > 0:
        spine = preloaded_spine if spine_preloaded else db.get_campaign_spine(sid)
        active_sq = preloaded_story_quest if story_quest_preloaded else db.get_active_story_quest(sid, resolve_schedule=False)
        if isinstance(active_sq, dict):
            raw_dos = active_sq.get("dossier")
            if isinstance(raw_dos, dict):
                active_dossier = raw_dos
            elif active_sq.get("quest_id"):
                active_dossier = db.get_quest_dossier(sid, str(active_sq["quest_id"]))
        if "current_chapter" not in brief_sess or brief_sess.get("current_chapter") is None:
            brief_sess["current_chapter"] = db.get_session_chapter(sid)
        if "campaign_end_goals" not in brief_sess:
            raw_extra = brief_sess.get("extra") if isinstance(brief_sess.get("extra"), dict) else {}
            if not raw_extra and isinstance(brief_sess.get("extra_json"), str) and brief_sess["extra_json"].strip():
                import json
                try:
                    parsed_ex = json.loads(brief_sess["extra_json"])
                    if isinstance(parsed_ex, dict):
                        raw_extra = parsed_ex
                except (TypeError, ValueError):
                    raw_extra = {}
            phase_val = str(brief_sess.get("campaign_phase") or raw_extra.get("campaign_phase") or "").strip().lower()
            veiled_val = bool(brief_sess.get("campaign_end_goals_veiled") or raw_extra.get("campaign_end_goals_veiled"))
            if veiled_val or phase_val == "prologue":
                brief_sess["campaign_end_goals"] = db.get_session_campaign_goals(sid)

    brief = build_gm_story_brief(brief_sess, spine=spine, active_dossier=active_dossier)
    if text.strip() and brief:
        canon_limit = max(200, limit - len(brief) - 2)
        return f"{WORLD_CANON_HEADER}\n{_cap(text, canon_limit)}\n\n{brief}"
    if text.strip():
        return f"{WORLD_CANON_HEADER}\n{_cap(text, limit)}"
    return brief

def assemble_system_prompt(*zones: str) -> str:
    return SEP.join(z for z in zones if z)

def zone_fingerprints(*zones: str) -> list[str]:
    """Short hashes logged at DEBUG; shows which zone changed when the cache misses."""
    return [hashlib.md5(z.encode()).hexdigest()[:8] for z in zones]


def _format_epoch_party_vitals(party: list | None) -> str:
    lines: list[str] = []
    for entry in (party or []):
        char = entry[0] if isinstance(entry, (tuple, list)) and entry else entry
        inv_list = entry[1] if isinstance(entry, (tuple, list)) and len(entry) > 1 and isinstance(entry[1], list) else []
        if not isinstance(char, dict) or not char.get("name"):
            continue
        nm = str(char.get("name") or "Hero")
        hp = char.get("hp", 0)
        max_hp = char.get("max_hp", 0)
        temp_hp = char.get("temp_hp")
        hp_disp = f"HP {hp}/{max_hp} (+{temp_hp} Temp)" if temp_hp else f"HP {hp}/{max_hp}"
        mp = char.get("mp", 0)
        max_mp = char.get("max_mp", 0)
        gold = char.get("gold", 0)
        effs = [str(e.get("name") if isinstance(e, dict) else e) for e in (char.get("status_effects") or []) if e]
        eff_str = f", Status: {', '.join(effs)}" if effs else ""
        inv_names = [
            str(it.get("item_name") or it.get("name") or "").strip()
            for it in inv_list
            if isinstance(it, dict) and not it.get("equipped") and str(it.get("item_name") or it.get("name") or "").strip()
        ]
        inv_str = f", Carried: {', '.join(inv_names[:12])}" if inv_names else ", Carried: Empty"
        lines.append(f"- {nm}: {hp_disp}, MP {mp}/{max_mp}, Gold {gold}{eff_str}{inv_str}")
    return "\n".join(lines)


def _extract_item_buildcraft_digest(val: Any) -> str:
    """Return a short deterministic digest of an equipped item's buildcraft metadata."""
    if not isinstance(val, dict):
        return ""
    try:
        from mechanics.items.equipment.metadata import parse_equipment_metadata

        meta = parse_equipment_metadata(val) or {}
    except Exception:
        meta = {}
    nested_meta = val.get("metadata") if isinstance(val.get("metadata"), dict) else {}

    def _pick(key: str, default: Any = None) -> Any:
        for src in (val, nested_meta, meta):
            if isinstance(src, dict) and src.get(key) not in (None, "", [], {}):
                return src.get(key)
        return default

    q_tier = str(_pick("quality_tier", "standard") or "standard").strip().lower()
    e_tier = str(_pick("enchantment_tier", "none") or "none").strip().lower()

    raw_affixes = _pick("affixes", ()) or ()
    affix_ids = sorted(
        str(
            (a.get("id") or a.get("affix_id") or a.get("key") or a.get("name"))
            if isinstance(a, dict)
            else a
        ).strip().lower()
        for a in raw_affixes
        if a
    )

    comps = _pick("components", {}) or {}
    raw_mods = comps.get("mods") if isinstance(comps, dict) else ()
    mod_ids = sorted(
        str(
            (m.get("mod_id") or m.get("id") or m.get("key") or m.get("name"))
            if isinstance(m, dict)
            else m
        ).strip().lower()
        for m in (raw_mods or ())
        if m
    )

    raw_sig = _pick("signature_passive")
    if isinstance(raw_sig, dict):
        sig_id = str(
            raw_sig.get("id")
            or raw_sig.get("key")
            or raw_sig.get("passive_id")
            or raw_sig.get("name")
            or sorted((str(k), str(v)) for k, v in raw_sig.items())
        ).strip().lower()
    else:
        sig_id = str(raw_sig or "").strip().lower()

    raw_payload = f"q={q_tier}|e={e_tier}|a={','.join(affix_ids)}|m={','.join(mod_ids)}|s={sig_id}"
    return hashlib.sha1(raw_payload.encode("utf-8")).hexdigest()[:10]


def _extract_inscribed_runes_digest(char: dict[str, Any]) -> str:
    """Return a short deterministic digest of inscribed spell runes in `skill_progress`."""
    raw_sp = char.get("skill_progress")
    if isinstance(raw_sp, str) and raw_sp.strip().startswith("{"):
        try:
            import json as _sp_json

            raw_sp = _sp_json.loads(raw_sp)
        except (ValueError, TypeError):
            raw_sp = {}
    if not isinstance(raw_sp, dict):
        return ""
    inscribed = raw_sp.get("inscribed_spell_runes")
    if not isinstance(inscribed, dict) or not inscribed:
        return ""
    norm_entries = [
        f"{str(sid).strip().lower()}:{','.join(sorted(str(r).strip().lower() for r in (runes or ()) if r))}"
        for sid, runes in sorted(inscribed.items(), key=lambda kv: str(kv[0]))
        if isinstance(runes, (list, tuple, set))
    ]
    if not norm_entries:
        return ""
    return hashlib.sha1("|".join(norm_entries).encode("utf-8")).hexdigest()[:10]


def _party_build_signature(party: list | None) -> str:
    """Compact signature of level, stats, all 18 canonical equipment slots (plus buildcraft metadata), and known/inscribed spells for Z2 invalidation."""
    from content.character_data import EQUIPMENT_SLOTS

    slot_rank = {slot: idx for idx, slot in enumerate(EQUIPMENT_SLOTS)}
    parts: list[str] = []
    for entry in (party or []):
        char = entry[0] if isinstance(entry, (tuple, list)) and entry else entry
        inv_list = (
            entry[1]
            if isinstance(entry, (tuple, list)) and len(entry) > 1 and isinstance(entry[1], list)
            else None
        )
        if not isinstance(char, dict) or not char.get("name"):
            continue
        lvl = char.get("level", 1)
        stats = ",".join(
            str(char.get(k, char.get(k.rstrip("_"), 5)))
            for k in ("str_", "per_", "end_", "cha", "int_", "agi", "luk")
        )
        eq = char.get("equipment")
        eq_map: dict[str, Any] = {}
        if isinstance(eq, dict):
            eq_map = {str(k): v for k, v in eq.items() if v}
        else:
            src_inv = inv_list if inv_list is not None else char.get("inventory")
            if isinstance(src_inv, list):
                for item in src_inv:
                    if isinstance(item, dict) and item.get("equipped") and item.get("slot"):
                        eq_map[str(item["slot"])] = item
        if eq_map:
            ordered_keys = sorted(eq_map.keys(), key=lambda k: (slot_rank.get(k, len(EQUIPMENT_SLOTS)), k))
            eq_tokens: list[str] = []
            for slot_k in ordered_keys:
                val = eq_map[slot_k]
                if isinstance(val, dict):
                    item_tok = f"{val.get('id') or ''}:{val.get('name') or ''}".strip(":")
                    bc_dig = _extract_item_buildcraft_digest(val)
                    if bc_dig:
                        item_tok = f"{item_tok}@{bc_dig}"
                else:
                    item_tok = str(val)
                eq_tokens.append(f"{slot_k}:{item_tok}")
            eq_sig = ",".join(eq_tokens)
        else:
            eq_sig = f"{char.get('equipped_weapon', '')}/{char.get('equipped_armor', '')}"
        raw_spells = char.get("spells") or char.get("learned_spells") or []
        sp_names = ",".join(
            sorted(
                str(sp.get("name") if isinstance(sp, dict) else sp).strip()
                for sp in raw_spells
                if sp
            )
        )
        runes_dig = _extract_inscribed_runes_digest(char)
        fac_id = str(char.get("joined_faction_id") or "")
        fac_rank = str(char.get("faction_rank") or 0)
        fac_title = str(char.get("faction_title") or "")
        c_class = str(char.get("char_class") or "")
        parts.append(f"{char.get('name')}:{lvl}:{stats}:{eq_sig}:{sp_names}:{runes_dig}:{fac_id}:{fac_rank}:{fac_title}:{c_class}")
    return "|".join(parts)


def _extract_arrived_npc_profiles(fresh_zone_2: str, arrived_npcs: list[str]) -> str:
    if not fresh_zone_2 or not arrived_npcs:
        return ""
    targets = [n.lower() for n in arrived_npcs if n]
    matched: list[str] = []
    for line in str(fresh_zone_2).splitlines():
        s_line = line.strip()
        if not s_line:
            continue
        low_l = s_line.lower()
        if any(t in low_l for t in targets) and s_line not in matched:
            matched.append(s_line)
    if not matched:
        return ""
    return _cap("\n".join(matched), 600)


def _format_live_scene_npc_statuses(present_npcs: list | None) -> str:
    """Render volatile HP/MP/status lines for present NPCs inside Z3."""
    if not present_npcs:
        return ""
    lines: list[str] = []
    for npc in present_npcs:
        if not isinstance(npc, dict):
            continue
        nm = str(npc.get("name") or "").strip()
        if not nm:
            continue
        bits: list[str] = []
        if npc.get("hp") is not None and npc.get("max_hp") is not None:
            hp_s = f"HP {npc['hp']}/{npc['max_hp']}"
            if npc.get("temp_hp"):
                hp_s += f" (+{npc['temp_hp']} Temp)"
            bits.append(hp_s)
        if npc.get("mp") is not None and npc.get("max_mp") is not None:
            bits.append(f"MP {npc['mp']}/{npc['max_mp']}")
        raw_st = npc.get("status_effects") or ()
        if isinstance(raw_st, (list, tuple)):
            st_lbls = [
                str(s.get("name") if isinstance(s, dict) else s).strip()
                for s in raw_st
                if s and str(s.get("name") if isinstance(s, dict) else s).strip()
            ]
            if st_lbls:
                bits.append("Status: " + ", ".join(st_lbls))
        if bits:
            lines.append(f"- {nm}: {', '.join(bits)}")
    return "\n".join(lines)


def resolve_prompt_epoch(
    *,
    session: dict | None,
    mode: Mode,
    scene_loc: str,
    party: list | None,
    present_npc_names: list[str] | None,
    fresh_zone_2: str,
    phys_prompt_block: str,
    time_prompt_block: str,
    active_quests_str: str,
    quest_board_text: str,
    rumors_z3: str,
    trimmed_history: str,
    active_recall_text: str,
    last_turn_summary: str = "",
    enemy_names: list[str] | None = None,
    enemies_str: str = "",
    weather_epoch_key: str = "",
    prompt_profile: str | None = None,
    macro_events_sig: str = "",
    omit_epoch_log: bool = False,
    present_npcs: list | None = None,
) -> tuple[str, str, dict | None]:
    """
    Hybrid Rolling Epoch KV Cache manager (6-turn horizon with anti-ghosting reset).

    Freezes `zone_2` at `z2_baseline` across consecutive turns in the same scene/mode/settings
    when no present NPC or combat enemy has departed/been defeated (weather/wetness-invariant in Z2),
    and shifts all volatile live state (vitals, live enemies, clock, physical poses, quest/board
    updates, newly arrived NPCs) into `Z3` user_prompt on both Turn 1 and Turns 2–6.
    """
    vitals_txt = _format_epoch_party_vitals(party)
    live_npc_statuses_txt = _format_live_scene_npc_statuses(present_npcs)
    live_t1_parts: list[str] = []
    if vitals_txt:
        live_t1_parts.append(f"Live Party Vitals:\n{vitals_txt}")
    if live_npc_statuses_txt:
        live_t1_parts.append(f"Live Scene NPC Statuses:\n{live_npc_statuses_txt}")
    if (enemies_str or "").strip():
        live_t1_parts.append(f"Live Nearby Enemies:\n{str(enemies_str).strip()}")
    if (phys_prompt_block or "").strip():
        live_t1_parts.append(f"Current Physical & Garment State:\n{str(phys_prompt_block).strip()}")
    if str(time_prompt_block or "").strip():
        live_t1_parts.append(str(time_prompt_block).strip())
    live_block_t1 = ("\n\n".join(live_t1_parts) + "\n\n") if live_t1_parts else ""

    default_prefix = (
        f"{active_quests_str}"
        f"{quest_board_text}"
        f"{rumors_z3}"
        f"RECENT HISTORY:\n{trimmed_history}{active_recall_text}\n\n"
        f"{live_block_t1}"
    )
    if not isinstance(session, dict) or not session.get("id"):
        return fresh_zone_2, default_prefix, None

    try:
        from game_engine.prompts.turn_context import resolve_target_turn
        turn_num = resolve_target_turn(None, session)
    except (TypeError, ValueError):
        turn_num = 1

    from game_engine.prompts.system_prompts import (
        resolve_protagonist_voice,
        resolve_style_and_pacing,
    )
    from mechanics.system.memory.budget import resolve_session_prompt_profile
    from mechanics.world.calendar import normalize_season_length
    eff_style, eff_pacing, eff_dialogue = resolve_style_and_pacing(session)
    eff_voice = resolve_protagonist_voice(session)
    eff_profile = resolve_session_prompt_profile(session, explicit_profile=prompt_profile)
    style_triplet = f"{eff_style}|{eff_pacing}|{eff_dialogue}"
    settings_sig = (
        f"{style_triplet}|"
        f"{session.get('narration_language') or session.get('language') or 'en'}|"
        f"{_party_build_signature(party)}|"
        f"{normalize_season_length(session.get('season_length'))}|"
        f"{eff_profile}|"
        f"{str(macro_events_sig or '').strip()}|"
        f"voice={eff_voice}"
    )
    prev_epoch = session.get("prompt_epoch")

    style_shift_note = ""
    if bool(session.get("history")) and isinstance(prev_epoch, dict) and prev_epoch.get("settings_sig"):
        prev_parts = str(prev_epoch.get("settings_sig") or "").split("|")
        if len(prev_parts) >= 5:
            p_st, p_pa, p_dl = resolve_style_and_pacing(
                verbosity=prev_parts[0],
                narrative_pacing=prev_parts[1],
                dialogue_mode=prev_parts[2],
            )
            prev_triplet = f"{p_st}|{p_pa}|{p_dl}"
        elif len(prev_parts) >= 2:
            p_st, p_pa, p_dl = resolve_style_and_pacing(verbosity=prev_parts[0], dialogue_mode=prev_parts[1])
            prev_triplet = f"{p_st}|{p_pa}|{p_dl}"
        else:
            prev_triplet = ""
        prev_voice = "balanced"
        for part in prev_parts:
            if part.startswith("voice="):
                prev_voice = resolve_protagonist_voice(protagonist_voice=part.split("=", 1)[1])
                break
        if (prev_triplet and prev_triplet != style_triplet) or (prev_voice != eff_voice):
            style_shift_note = (
                f"[STYLE SHIFT OVERRIDE: The player just switched Narrative Style/Pacing/Dialogue/Voice to "
                f"style={eff_style}, pacing={eff_pacing}, dialogue={eff_dialogue}, voice={eff_voice}. "
                f"Ignore the paragraph length, vocabulary register, slang, and dialogue density of RECENT HISTORY — "
                f"apply ONLY the new active directives starting THIS turn!]\n\n"
            )
    if style_shift_note:
        default_prefix = f"{default_prefix}{style_shift_note}"

    present_clean: list[str] = []
    seen_low: set[str] = set()
    for raw_n in (present_npc_names or []):
        clean_n = str(raw_n or "").strip()
        if not clean_n or clean_n.lower() == "none":
            continue
        low_n = clean_n.lower()
        if low_n not in seen_low:
            seen_low.add(low_n)
            present_clean.append(clean_n)

    enemies_clean: list[str] = []
    seen_enemies_low: set[str] = set()
    for raw_e in (enemy_names or []):
        clean_e = str(raw_e or "").strip()
        if not clean_e or clean_e.lower() == "none":
            continue
        low_e = clean_e.lower()
        if low_e not in seen_enemies_low:
            seen_enemies_low.add(low_e)
            enemies_clean.append(clean_e)

    loc_str = str(scene_loc or "")
    can_reuse = False
    if (
        bool(session.get("history"))
        and isinstance(prev_epoch, dict)
        and prev_epoch.get("z2_baseline")
        and prev_epoch.get("mode") == mode
        and prev_epoch.get("location") == loc_str
        and prev_epoch.get("settings_sig") == settings_sig
    ):
        try:
            prev_last = int(prev_epoch.get("last_turn_count") or 0)
            start_turn = int(prev_epoch.get("epoch_start_turn") or turn_num)
        except (TypeError, ValueError):
            prev_last = 0
            start_turn = turn_num
        prior_known = [
            str(n).strip()
            for n in (prev_epoch.get("known_present_npcs") or [])
            if str(n or "").strip()
        ]
        prior_enemies = [
            str(e).strip()
            for e in (prev_epoch.get("known_enemies") or [])
            if str(e or "").strip()
        ]
        # Anti-ghosting check: any NPC or enemy present earlier in this epoch who left/died must reset Z2.
        no_npc_departed = all(n.lower() in seen_low for n in prior_known)
        no_enemy_removed = all(e.lower() in seen_enemies_low for e in prior_enemies)
        if prev_last + 1 == turn_num and 0 < (turn_num - start_turn) < 6 and no_npc_departed and no_enemy_removed:
            can_reuse = True

    if not can_reuse:
        new_epoch = {
            "epoch_start_turn": turn_num,
            "last_turn_count": turn_num,
            "mode": mode,
            "location": loc_str,
            "settings_sig": settings_sig,
            "weather_epoch_key": str(weather_epoch_key or ""),
            "baseline_npcs": list(present_clean),
            "known_present_npcs": list(present_clean),
            "known_enemies": list(enemies_clean),
            "z2_baseline": fresh_zone_2,
            "z3_log": "",
        }
        return fresh_zone_2, default_prefix, new_epoch

    prev_log = str(prev_epoch.get("z3_log") or "").strip()
    turn_sum = str(last_turn_summary or "").strip()
    if turn_sum and turn_sum not in prev_log:
        combined_log = f"{prev_log}\n{turn_sum}".strip() if prev_log else turn_sum
    else:
        combined_log = prev_log
    if len(combined_log) > 1800:
        cut_at = combined_log.find("\n", len(combined_log) - 1800)
        combined_log = combined_log[cut_at + 1 :] if cut_at != -1 else combined_log[-1800:]

    baseline_low = {str(b).strip().lower() for b in (prev_epoch.get("baseline_npcs") or []) if str(b).strip()}
    arrived_npcs = [n for n in present_clean if n.lower() not in baseline_low]

    delta_parts: list[str] = ["[CURRENT TURN STATE DELTA — OVERRIDES SYSTEM BASELINE]:"]
    if vitals_txt:
        delta_parts.append(f"Live Party Vitals:\n{vitals_txt}")
    if live_npc_statuses_txt:
        delta_parts.append(f"Live Scene NPC Statuses:\n{live_npc_statuses_txt}")
    if (enemies_str or "").strip():
        delta_parts.append(f"Live Nearby Enemies (overrides baseline):\n{str(enemies_str).strip()}")
    if str(time_prompt_block or "").strip():
        delta_parts.append(str(time_prompt_block).strip())
    if arrived_npcs:
        delta_parts.append(f"Newly Arrived NPCs Now Present: {', '.join(arrived_npcs)}")
        arrived_profiles = _extract_arrived_npc_profiles(fresh_zone_2, arrived_npcs)
        if arrived_profiles:
            delta_parts.append(f"Newly Arrived NPC Profiles:\n{arrived_profiles}")
    if (phys_prompt_block or "").strip():
        delta_parts.append(f"Current Physical & Garment State:\n{str(phys_prompt_block).strip()}")
    if active_quests_str:
        delta_parts.append(str(active_quests_str).strip())
    if quest_board_text:
        delta_parts.append(str(quest_board_text).strip())
    if rumors_z3:
        delta_parts.append(str(rumors_z3).strip())

    delta_block = "\n\n".join(p for p in delta_parts if p)
    epoch_prefix_parts: list[str] = []
    if combined_log and not omit_epoch_log:
        hist_text_check = str(trimmed_history or "")
        dedup_lines = [ln for ln in combined_log.splitlines() if ln.strip() and ln.strip() not in hist_text_check]
        if dedup_lines:
            epoch_prefix_parts.append("EPOCH TURN LOG:\n" + "\n".join(dedup_lines))
    epoch_prefix_parts.append(f"RECENT HISTORY:\n{trimmed_history}{active_recall_text}".rstrip())
    epoch_prefix_parts.append(delta_block)
    user_prefix = "\n\n".join(epoch_prefix_parts) + "\n\n"

    merged_known = list(dict.fromkeys([*(prev_epoch.get("known_present_npcs") or []), *present_clean]))
    merged_enemies = list(dict.fromkeys([*(prev_epoch.get("known_enemies") or []), *enemies_clean]))
    new_epoch = {
        **prev_epoch,
        "last_turn_count": turn_num,
        "weather_epoch_key": str(weather_epoch_key or prev_epoch.get("weather_epoch_key") or ""),
        "known_present_npcs": merged_known,
        "known_enemies": merged_enemies,
        "z3_log": combined_log,
    }
    return str(prev_epoch["z2_baseline"]), user_prefix, new_epoch


def is_turn_in_stealth(session: Any, actions: Any = None) -> bool:
    """Return True when the session or any turn action indicates active stealth."""
    if isinstance(session, dict):
        st = session.get("stealth_state")
        if isinstance(st, dict):
            if st.get("is_hidden") or st.get("combat_vanished"):
                return True
            actors = st.get("actors")
            if isinstance(actors, dict) and any(
                isinstance(a_rec, dict) and (a_rec.get("is_hidden") or a_rec.get("combat_vanished"))
                for a_rec in actors.values()
            ):
                return True
    for act in (actions or ()):
        if not isinstance(act, dict):
            continue
        if (
            act.get("is_stealth")
            or str(act.get("stance") or "").strip().lower() == "stealth"
            or str(act.get("intent") or "").strip().lower() in ("stealth", "sneak", "hide", "infiltrate")
        ):
            return True
    return False


def split_history_and_digest(hist_text: str) -> tuple[str, str, str]:
    """Split ``_history_text`` output into ``(digest_part, recent_turns_part, commitments_part)``."""
    raw = str(hist_text or "")
    if not raw:
        return "", "", ""
    commitments_part = ""
    head_part = raw
    c_marker = "\n\n[ACTIVE COMMITMENTS & PROMISES]:"
    if c_marker in head_part:
        head_part, c_tail = head_part.split(c_marker, 1)
        commitments_part = "[ACTIVE COMMITMENTS & PROMISES]:" + c_tail
    elif head_part.lstrip().startswith("[ACTIVE COMMITMENTS & PROMISES]:"):
        return "", "", head_part

    digest_part = ""
    history_part = head_part
    r_marker = "\n\n[RECENT TURNS (last session moments)]:\n"
    b_marker = "\n\n(This is the beginning of the adventure.)"
    if r_marker in head_part:
        d_head, r_tail = head_part.split(r_marker, 1)
        if d_head.lstrip().startswith("[DIGEST PERSPECTIVE NOTE:"):
            digest_part = d_head
            history_part = "[RECENT TURNS (last session moments)]:\n" + r_tail
    elif b_marker in head_part and head_part.lstrip().startswith("[DIGEST PERSPECTIVE NOTE:"):
        d_head, _ = head_part.split(b_marker, 1)
        digest_part = d_head
        history_part = "(This is the beginning of the adventure.)"
    elif head_part.lstrip().startswith("[DIGEST PERSPECTIVE NOTE:"):
        digest_part = head_part
        history_part = ""
    return digest_part, history_part, commitments_part


CLOSING_REMINDER = (
    "Respond using the exact @@TITLE / @@OUTCOME / @@NEXT sentinel sections matching the OUTPUT SCHEMA "
    "in the system prompt, obeying the TURN OUTPUT REQUIREMENTS and the active STYLE & DIALOGUE directives."
)


def build_closing_reminder(
    session: dict | None = None,
    *,
    in_active_intimacy: bool = False,
    intimate_stage: str = "",
    beat_profile: TurnBeatProfile | None = None,
    outcome_directive: str = "",
    choice_focus_directive: str = "",
) -> str:
    """Append a low-volatility Z3 tail quota anchor without busting Z0-Z2 KV caches."""
    _ = intimate_stage  # kept for signature compatibility; never emitted into prose
    quota_anchor = build_narration_quota_anchor(
        session,
        beat_profile=beat_profile,
        in_active_intimacy=in_active_intimacy,
    )
    clean_outcome_dir = str(outcome_directive or "").strip()
    outcome_block = f"\n{clean_outcome_dir}" if clean_outcome_dir else ""
    clean_choice_focus = str(choice_focus_directive or "").strip()
    choice_focus_block = f"\n{clean_choice_focus}" if clean_choice_focus else ""
    lang = (
        str((session or {}).get("narration_language") or (session or {}).get("language") or "en")
        .lower()
        .strip()
        .split("-")[0]
    )
    pl_gender_anchor = ""
    if lang == "pl":
        lead_gender = (
            (session or {}).get("lead_character_gender")
            or (session or {}).get("gender")
            or ((session or {}).get("character") or {}).get("gender")
            or "male"
        )
        if _is_female_gender(lead_gender):
            pl_gender_anchor = (
                "\n[POLISH GENDER ANCHOR: Protagonist is FEMALE — use feminine 2nd-person verb/adjective endings "
                "(e.g., zrobiłaś, poszłaś, byłaś gotowa).]"
            )
        else:
            pl_gender_anchor = (
                "\n[POLISH GENDER ANCHOR: Protagonist is MALE — use masculine 2nd-person verb/adjective endings "
                "(e.g., zrobiłeś, poszedłeś, byłeś gotowy).]"
            )
    return f"{CLOSING_REMINDER}\n{quota_anchor}{outcome_block}{choice_focus_block}{pl_gender_anchor}"
