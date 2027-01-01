"""Layer-3 unified narration contract (Single Source of Truth).

Centralizes canonical Narrative Style, Pacing, Dialogue Mode, alias tables,
two-role @@OUTCOME / @@NEXT section contracts, choice-length guidance,
Examine style guidance, and Z3 narration quota anchors.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from mechanics.narrative.scene.beat_director import TurnBeatProfile

VALID_NARRATIVE_STYLES: tuple[str, ...] = (
    "normal",
    "vivid",
    "noir",
    "witty",
    "shakespearean",
    "brainrot",
)
VALID_NARRATIVE_PACINGS: tuple[str, ...] = ("concise", "adaptive", "novelistic")
VALID_DIALOGUE_MODES: tuple[str, ...] = ("off", "natural", "rich", "script")
VALID_PROTAGONIST_VOICES: tuple[str, ...] = ("silent", "balanced", "voiced")

STYLE_ALIASES: dict[str, str] = {
    "standard": "normal",
    "satirical": "witty",
}
PACING_ALIASES: dict[str, str] = {
    "balanced": "adaptive",
    "direct": "concise",
    "default": "adaptive",
    "standard": "adaptive",
}
DIALOGUE_ALIASES: dict[str, str] = {
    "adaptive": "natural",
    "balanced": "natural",
    "minimal": "natural",
    "default": "natural",
    "concise": "natural",
    "atmospheric": "natural",
}
PROTAGONIST_VOICE_ALIASES: dict[str, str] = {
    "mute": "silent",
    "quiet": "silent",
    "default": "balanced",
    "standard": "balanced",
    "natural": "balanced",
    "expressive": "voiced",
    "speaking": "voiced",
    "talkative": "voiced",
}

# Underscore compatibility aliases re-exported through system_prompts.py
_STYLE_ALIASES = STYLE_ALIASES
_PACING_ALIASES = PACING_ALIASES
_DIALOGUE_ALIASES = DIALOGUE_ALIASES


def resolve_style_and_pacing(
    source: dict[str, Any] | None = None,
    *,
    verbosity: str | None = None,
    narrative_pacing: str | None = None,
    dialogue_mode: str | None = None,
) -> tuple[str, str, str]:
    """Resolve effective (style, pacing, dialogue_mode) with backward-compatible legacy mapping."""
    src = source if isinstance(source, dict) else {}
    raw_style = verbosity if verbosity is not None else (src.get("verbosity") or src.get("narrative_style"))
    raw_pacing = narrative_pacing if narrative_pacing is not None else (src.get("narrative_pacing") or src.get("pacing"))
    raw_dialogue = dialogue_mode if dialogue_mode is not None else src.get("dialogue_mode")

    style_low = str(raw_style or "normal").strip().lower()
    pacing_low = str(raw_pacing or "adaptive").strip().lower()
    dialogue_low = str(raw_dialogue or "natural").strip().lower()

    if style_low in ("concise", "direct"):
        eff_style = "normal"
        if raw_pacing is not None and str(raw_pacing).strip() != "":
            mapped_pacing = PACING_ALIASES.get(pacing_low, pacing_low)
            eff_pacing = mapped_pacing if mapped_pacing in VALID_NARRATIVE_PACINGS else "concise"
        else:
            eff_pacing = "concise"
    else:
        mapped_style = STYLE_ALIASES.get(style_low, style_low)
        eff_style = mapped_style if mapped_style in VALID_NARRATIVE_STYLES else "normal"
        mapped_pacing = PACING_ALIASES.get(pacing_low, pacing_low)
        eff_pacing = mapped_pacing if mapped_pacing in VALID_NARRATIVE_PACINGS else "adaptive"

    mapped_dialogue = DIALOGUE_ALIASES.get(dialogue_low, dialogue_low)
    eff_dialogue = mapped_dialogue if mapped_dialogue in VALID_DIALOGUE_MODES else "natural"
    return eff_style, eff_pacing, eff_dialogue


def resolve_protagonist_voice(
    source: dict[str, Any] | None = None,
    *,
    protagonist_voice: str | None = None,
) -> str:
    """Resolve effective protagonist voice ('silent' | 'balanced' | 'voiced')."""
    src = source if isinstance(source, dict) else {}
    raw_voice = protagonist_voice if protagonist_voice is not None else src.get("protagonist_voice")
    voice_low = str(raw_voice or "balanced").strip().lower()
    if not voice_low:
        return "balanced"
    mapped = PROTAGONIST_VOICE_ALIASES.get(voice_low, voice_low)
    return mapped if mapped in VALID_PROTAGONIST_VOICES else "balanced"


CANON_PERSISTENCE_SHIELD = (
    "CANON PERSISTENCE SHIELD: Style and voice directives govern ONLY player-facing story text "
    "(`@@TITLE`, `@@OUTCOME`, `@@NEXT`, `@@CHOICES`). Keep `@@META`, `new_entities.description`, "
    "`quest_updates`/`current_clues`, and 3-tier `location` paths in clean grounded canon prose—never inject slang, memes, or archaisms there."
)

OPENING_CANON_PERSISTENCE_SHIELD = (
    "CANON PERSISTENCE SHIELD: Style and voice directives govern ONLY player-facing story text "
    "(`scene_title`, `narrative`, `choices[].label`). Keep `new_entities.description`, `campaign_end_goals`, "
    "and 3-tier `location` paths (`Zone ➔ Primary Place ➔ Sub-Area`) strictly in clean, grounded canon prose — "
    "NEVER inject internet slang, memes, or archaisms into entity metadata or location paths."
)

VERBOSITY_INSTRUCTIONS: dict[str, str] = {
    "normal": (
        "NARRATIVE STYLE — STANDARD (Clean Modern Prose): "
        "Write clear, modern, direct prose with active concrete verbs and straightforward sentences "
        "(avoid literary ornamentation, purple metaphors, archaic diction, or internet slang). "
        "DICTION: Describe physical actions, bodies, violence, and adult intimacy directly and literally in plain modern words — "
        "skip coy euphemisms in both prose and `@@CHOICES` (never fade to black). "
        "Example cadence: 'You pull the rusted latch loose and push the study door open. Ash sits cold in the fireplace, and the desk drawers hang half-shut.'"
    ),
    "vivid": (
        "NARRATIVE STYLE — VIVID (Rich Sensory Literary Prose — Pace-Agnostic): "
        "Write rich, atmospheric RPG prose with evocative sensory texture, lighting, and literary imagery across every pacing "
        "(avoid flat, dry, or rushed summaries). "
        "DICTION: Portray physical actions, bodies, combat, and adult intimacy through rich sensory and literary diction while keeping "
        "every physical beat clear, unmistakable, and never fade-to-black in both prose and `@@CHOICES`. "
        "Example cadence: 'Rain needles the leaded glass while the iron latch yields with a reluctant groan, spilling cold salt air over cedar shelves and cooling embers.'"
    ),
    "noir": (
        "NARRATIVE STYLE — NOIR (Clipped Hardboiled Pulp): "
        "Write narrator prose, `@@TITLE`, and `@@CHOICES` in clipped hardboiled staccato sentences—a world-weary cynical narrator voice "
        "with sharp shadow-and-rain pulp metaphors (zero bright optimism or meme slang). "
        "DICTION: Favor moody, figurative, pulp-noir phrasing and stylized euphemism for physical violence and adult intimacy in both prose and `@@CHOICES` "
        "(keeping every physical beat followable without fade-to-black). "
        "Keep NPC spoken quotes grounded in each NPC's own canonical persona. "
        "Example cadence: 'The lock folds like a cheap alibi under hot lamps. Somebody scrubbed the study clean—all except the cold ash rotting in the grate.'"
    ),
    "witty": (
        "NARRATIVE STYLE — WITTY (Bold Deadpan Satirical Narrator): "
        "Write narrator prose, `@@TITLE`, and `@@CHOICES` as a bold deadpan satirical observer (in the spirit of Terry Pratchett or Disco Elysium)—"
        "deliver sharp ironic asides, dry roasting of botched rolls and absurd predicaments, crisp punchline timing, and mock-serious understatement on every beat. "
        "TONAL GRACE: Soften deadpan roasting into playful dry warmth—never mood-killing mockery—during active intimacy (S3–S5) and genuine tragedy or death. "
        "DICTION: Keep physical actions, bodies, and adult intimacy direct and literal rather than coyly euphemistic in both prose and `@@CHOICES`, "
        "pairing plain words with sharp comedic timing. "
        "NARRATOR-ONLY SCOPE: Keep NPC spoken quotes strictly grounded in each NPC's own canonical persona for comedic contrast. "
        "STRICTLY FORBIDDEN: Zero Gen-Z/Alpha meme slang and zero fourth-wall RPG mechanics jargon (never mention DC, HP, roll, NPC, or quest log). "
        "Example cadence: 'The rusted latch surrenders like a witness who wasn't even offered a lawyer. Inside, the study looks as though someone tried to file their secrets alphabetically and lost a fistfight with the letter A.'"
    ),
    "shakespearean": (
        "NARRATIVE STYLE — SHAKESPEAREAN (Theatrical Elizabethan): "
        "Write narration, `@@TITLE`, `@@CHOICES`, and spoken quotes in exaggerated theatrical Early Modern English (`thee`, `thou`, `dost`, `hath`, `wherefore`, `forsooth`), elaborate metaphors, and stage-play cadence (no modern slang). "
        "DICTION: Use ornate, figurative, Elizabethan euphemism and poetic metaphor for physical combat and adult intimacy in both prose and `@@CHOICES` (never fade to black). "
        "Example cadence: 'Hark! The rusted bolt doth yield unto thy cunning hand, unveiling a chamber thick with parchment and dying embers.'"
    ),
    "brainrot": (
        "NARRATIVE STYLE — BRAINROT (Playable Comedic Gen-Z / Alpha Slang): "
        "Write narration, `@@TITLE`, `@@CHOICES`, and spoken dialogue (flavored per NPC) with chaotic comedic Gen-Z/Alpha slang (`cooked`, `locked in`, `aura`, `rizz`, `crashout`, `glazing`, `no cap`, `fr`, `mogging`, `delulu`, `skibidi`, `Ohio`, `sigma`, `GOAT`). "
        "DICTION: Keep physical actions, bodies, and adult intimacy direct, blunt, and unapologetically literal (no coy euphemisms) in both prose and `@@CHOICES`, mixed with natural slang. "
        "Keep physical actions followable and rotate ~2–4 fresh slang hits per paragraph (no repetitive catchphrase spam, unreadable word-salad, stat leaks, or renamed places/characters). "
        "Example cadence: 'You lock in and pop that rusted latch cleanly—pure +aura stealth play, zero fumble. Inside, the study smells straight out of Ohio, with fresh ash giving away whoever tried to flee.'"
    ),
    # Legacy keys retained for direct-lookup backwards compatibility
    "concise": (
        "NARRATIVE LENGTH: Output one punchy `@@OUTCOME` beat and one compact `@@NEXT` beat using plain, direct modern vocabulary. "
        "Short sentences. No metaphors or filler."
    ),
    "direct": (
        "NARRATIVE LENGTH: Output tight `@@OUTCOME` and `@@NEXT` beats focused strictly on immediate physical momentum and concrete consequences."
    ),
}

NARRATIVE_PACING_INSTRUCTIONS: dict[str, str] = {
    "concise": (
        "PACING — CONCISE (Tightest Lens): "
        "Cut straight to the concrete result and next beat without lingering atmosphere. "
        "Keep light beats to a brief sentence or two, standard beats to a single tight focused beat, "
        "and heavy beats to one punchy short paragraph per section (`@@OUTCOME` and `@@NEXT`)."
    ),
    "adaptive": (
        "PACING — ADAPTIVE (Beat-Elastic Pacing): "
        "Flex dynamically via `[TURN BEAT WEIGHT]`—never pad routine turns and never starve major shifts. "
        "`@@OUTCOME` and `@@NEXT` scale independently: write only what each section's role genuinely needs for this turn."
    ),
    "novelistic": (
        "PACING — NOVELISTIC (Slow-Burn Immersion): "
        "Deliver unhurried, slow-burn immersion lingering on sensory texture, body language, subtext, and evolving world detail—"
        "still honoring `@@OUTCOME` vs. `@@NEXT` stop-lines and `[TURN BEAT WEIGHT]` so even light beats stay purposeful rather than padded filler."
    ),
}

PACING_CHOICE_INSTRUCTIONS: dict[str, str] = {
    "concise": (
        "CHOICE DESCRIPTIONS: Keep `@@CHOICES` action labels crisp and direct (6–12 words, "
        "e.g. 'Pick the rusted study lock before patrols return')."
    ),
    "adaptive": (
        "CHOICE DESCRIPTIONS: Write clear, concrete, scannable `@@CHOICES` action labels (10–16 words, "
        "e.g. 'Counter-rotate the eastern ring with your focus while signaling your ally to hold the doorway')."
    ),
    "novelistic": (
        "CHOICE DESCRIPTIONS: Write slightly more evocative, still scannable `@@CHOICES` action labels (12–18 words, "
        "never bloated 25-word sentences, e.g. 'Trace the scorched sigil along the doorframe while signaling your companion to watch the stairwell')."
    ),
}

_NATURAL_DIALOGUE_INSTRUCTION = (
    "Context- and pacing-adaptive dialogue: keep quiet/solo/stealth beats purely prose or a brief muttered line, use terse urgent barks in combat, "
    "and let NPCs drive natural spoken exchanges in social, investigation, and romance scenes (no hardcoded turn-count quota). "
    "PLACEMENT & AGENCY: Keep `@@OUTCOME` to at most the protagonist's brief faithful spoken line/intent plus instant reaction, "
    "and place NPC spoken replies, banter, and conversational momentum in `@@NEXT`. Keep protagonist speech brief and strictly faithful "
    "to the chosen action—never invent multi-turn protagonist speeches or unsolicited decisions."
)

_OPENING_NATURAL_DIALOGUE_INSTRUCTION = (
    "Context- and pacing-adaptive dialogue: keep quiet/solo/stealth beats purely prose or a brief muttered line, use terse urgent barks in combat, "
    "and let NPCs drive natural spoken exchanges in social, investigation, and romance scenes (no hardcoded turn-count quota). "
    "PLACEMENT & AGENCY: Keep protagonist spoken lines brief and faithful to the starting setup; let present NPCs drive spoken replies, "
    "banter, and conversational momentum—never invent multi-turn protagonist speeches or unsolicited decisions."
)

DIALOGUE_INSTRUCTIONS: dict[str, str] = {
    "off": (
        "Narrative ONLY: zero spoken dialogue or quotation marks for any character; convey intent, emotion, and information strictly through "
        "body language, action, and third-person narrative summary."
    ),
    "natural": _NATURAL_DIALOGUE_INSTRUCTION,
    "rich": (
        "Dialogue-forward novel prose: let character voices, subtext, teasing, and banter carry the scene woven smoothly into prose paragraphs "
        "(no `**Name** *(action)*:` script prefixes and no walls of exposition; no rigid minimum exchange count). "
        "PLACEMENT & AGENCY: Keep `@@OUTCOME` to at most the protagonist's brief faithful action line plus instant reaction; place extended NPC "
        "banter and replies in `@@NEXT`, letting NPCs carry the bulk of spoken turns while keeping protagonist speech concise and faithful."
    ),
    "script": (
        "Stage/visual-novel script formatting on distinct lines: `**Name** *(brief physical action or vocal tone)*: \"Quote\"`, "
        "with ultra-brief connecting prose (no rigid minimum exchange count). "
        "PLACEMENT & AGENCY: Keep `@@OUTCOME` to at most a brief faithful protagonist script line plus instant reaction; place NPC script "
        "exchanges and replies in `@@NEXT`, without auto-piloting extra protagonist decisions."
    ),
    # Legacy dict lookup keys mapped cleanly to natural (zero forced exchange-count quotas)
    "minimal": _NATURAL_DIALOGUE_INSTRUCTION,
    "balanced": _NATURAL_DIALOGUE_INSTRUCTION,
    "adaptive": _NATURAL_DIALOGUE_INSTRUCTION,
    "default": _NATURAL_DIALOGUE_INSTRUCTION,
    "concise": _NATURAL_DIALOGUE_INSTRUCTION,
    "atmospheric": _NATURAL_DIALOGUE_INSTRUCTION,
}

OPENING_DIALOGUE_INSTRUCTIONS: dict[str, str] = {
    "off": DIALOGUE_INSTRUCTIONS["off"],
    "natural": _OPENING_NATURAL_DIALOGUE_INSTRUCTION,
    "rich": (
        "Dialogue-forward novel prose: let character voices, subtext, teasing, and banter carry the scene woven smoothly into prose paragraphs "
        "(no `**Name** *(action)*:` script prefixes and no walls of exposition; no rigid minimum exchange count). "
        "PLACEMENT & AGENCY: Keep protagonist spoken lines brief and faithful to the starting setup; let present NPCs carry extended "
        "banter and replies while keeping protagonist speech concise and faithful."
    ),
    "script": (
        "Stage/visual-novel script formatting on distinct lines: `**Name** *(brief physical action or vocal tone)*: \"Quote\"`, "
        "with ultra-brief connecting prose (no rigid minimum exchange count). "
        "PLACEMENT & AGENCY: Keep protagonist script lines brief and faithful to the starting setup; let present NPCs drive script "
        "exchanges and replies without auto-piloting extra protagonist decisions."
    ),
    "minimal": _OPENING_NATURAL_DIALOGUE_INSTRUCTION,
    "balanced": _OPENING_NATURAL_DIALOGUE_INSTRUCTION,
    "adaptive": _OPENING_NATURAL_DIALOGUE_INSTRUCTION,
    "default": _OPENING_NATURAL_DIALOGUE_INSTRUCTION,
    "concise": _OPENING_NATURAL_DIALOGUE_INSTRUCTION,
    "atmospheric": _OPENING_NATURAL_DIALOGUE_INSTRUCTION,
}

OPENING_PACING_INSTRUCTIONS: dict[str, str] = {
    "concise": (
        "PACING — CONCISE (Snappy Opening): "
        "Brief, punchy opening establishing the immediate scene and hook directly (1–2 short beats without extended padding)."
    ),
    "adaptive": (
        "PACING — ADAPTIVE (Elastic Opening): "
        "Naturally sized opening establishing scene, atmosphere, present cast, and immediate tension without padding."
    ),
    "novelistic": (
        "PACING — NOVELISTIC (Slow-Burn Opening): "
        "Unhurried, rich atmospheric opening lingering on sensory texture, mood, and character staging."
    ),
}

OPENING_CHOICE_INSTRUCTIONS: dict[str, str] = {
    "concise": (
        "CHOICE DESCRIPTIONS: Keep `choices[].label` crisp and direct (6–12 words, "
        "e.g. 'Pick the rusted study lock before patrols return')."
    ),
    "adaptive": (
        "CHOICE DESCRIPTIONS: Write clear, concrete, scannable opening action labels in `choices[].label` (10–16 words, "
        "e.g. 'Counter-rotate the eastern ring with your focus while signaling your ally to hold the doorway')."
    ),
    "novelistic": (
        "CHOICE DESCRIPTIONS: Write slightly more evocative, still scannable opening action labels in `choices[].label` (12–18 words, "
        "never bloated 25-word sentences, e.g. 'Trace the scorched sigil along the doorframe while signaling your companion to watch the stairwell')."
    ),
}

_SECTION_PACING_INSTRUCTIONS: dict[str, dict[str, str]] = {
    "concise": {
        "outcome": (
            "`outcome_narrative`: Tightest lens—cut straight to the immediate result (brief sentence or two for light beats, "
            "one punchy short paragraph max for heavy beats). STRICTLY FORBIDDEN: Do NOT pad with lingering atmosphere."
        ),
        "next": (
            "`next_narrative`: Tightest lens—one compact beat or one punchy short paragraph max moving the scene forward. "
            "STRICTLY FORBIDDEN: Do NOT write extended scene-painting."
        ),
        "opening": "`narrative`: Brief, punchy opening establishing the immediate scene and hook directly (1–2 short beats).",
    },
    "adaptive": {
        "outcome": (
            "`outcome_narrative`: Beat-elastic execution—flex via `[TURN BEAT WEIGHT]` from a few sharp sentences on light beats "
            "to room to breathe on heavy shifts, stopping once the direct consequence lands."
        ),
        "next": (
            "`next_narrative`: Beat-elastic storyteller beat—flex independently via `[TURN BEAT WEIGHT]` to carry NPC behavior, "
            "world shifts, and the next hook without padding."
        ),
        "opening": "`narrative`: Naturally sized opening establishing scene, atmosphere, present cast, and immediate tension without padding.",
    },
    "novelistic": {
        "outcome": (
            "`outcome_narrative`: Unhurried slow-burn execution lingering on tactile detail and consequence while still honoring "
            "`[TURN BEAT WEIGHT]` and stopping once the direct ripple lands."
        ),
        "next": (
            "`next_narrative`: Unhurried slow-burn storyteller sequence rich in sensory texture, body language, subtext, "
            "and evolving world detail."
        ),
        "opening": "`narrative`: Unhurried, rich atmospheric opening lingering on sensory texture, mood, and character staging.",
    },
}

_EXAMINE_STYLE_VOICE: dict[str, str] = {
    "normal": "Clean, modern, direct observational prose using concrete everyday language—zero purple metaphors, archaisms, or slang.",
    "vivid": "Rich, atmospheric, sensory literary observational prose capturing lighting, texture, and spatial depth clearly.",
    "noir": "Clipped, hardboiled, cynical pulp observational prose with sharp shadow-and-grit metaphors.",
    "witty": (
        "Bold deadpan satirical observer voice—sharp dry irony and wry commentary on room absurdities (zero Gen-Z meme slang, "
        "zero fourth-wall RPG mechanics jargon, and playful dry warmth rather than mockery around intimate or tragic details)."
    ),
    "shakespearean": "Theatrical Early Modern English observational prose (`thee`, `thou`, `dost`, `hath`, stage-play cadence).",
    "brainrot": "Playable comedic Gen-Z/Alpha slang observational prose (~2–4 fresh slang hits per paragraph) keeping spatial facts clear.",
}


def get_section_pacing_instructions(pacing: str) -> dict[str, str]:
    """Return outcome, next, and opening section-length instructions for a pacing tier."""
    low = str(pacing or "adaptive").strip().lower()
    mapped = PACING_ALIASES.get(low, low)
    spec = _SECTION_PACING_INSTRUCTIONS.get(mapped, _SECTION_PACING_INSTRUCTIONS["adaptive"])
    return dict(spec)


def build_role_separation_rules(kind: Literal["turn", "opening"] = "turn") -> str:
    """Return the canonical Player's-Move vs. World's-Move role contract."""
    if kind == "opening":
        return (
            "OPENING SCENE CONTRACT:\n"
            "- Author a single `narrative` JSON field obeying active Narrative Style, Opening Pacing, and Dialogue rules.\n"
            "- Establish the immediate opening situation, present cast, and immediate tension using only the JSON schema fields "
            "(`scene_title`, `narrative`, `choices`)."
        )
    return (
        "TWO-ROLE TURN CONTRACT (PLAYER'S MOVE -> WORLD'S MOVE):\n"
        "- `@@OUTCOME` (Action & Direct Ripple): Narrate what the player actually chose to do in the protagonist's class/race voice, "
        "its immediate check-tier consequence (including fail-forward cost, setback, or complication), immediate target impact, and direct "
        "`[QUEST BEAT PAYOFF]`/`[QUEST COMPLICATION PAYOFF]` shift. STOP as soon as the direct consequence lands—never begin staging the "
        "next problem, linger on room atmosphere, recap `RECENT HISTORY`, or start an unrelated NPC monologue.\n"
        "- `@@NEXT` (The Storyteller / World's Move): Build the next beat off what just happened—autonomous NPC behavior and replies, how the "
        "world/setting operates, environmental/temporal shifts, `[CHAPTER STORY THREAD]`/`[DRAMATIC TENSION DIAL]` forward pull, arriving/departing "
        "cast behavior, and the hook leading into `@@CHOICES`. Never paraphrase, summarize, re-quote, or re-execute `@@OUTCOME`, and never "
        "pre-execute the player's next gear, clothing, or travel decision.\n"
        "- `@@TITLE`: Emit a fresh heading on genuine scene pivots (new arrival, twist, escalation) calibrated to the active Narrative Style."
    )


PROTAGONIST_VOICE_INSTRUCTIONS: dict[str, str] = {
    "silent": (
        "Silent protagonist: NEVER write quoted spoken lines or speech for the protagonist (in `@@OUTCOME`, `@@NEXT`, or script format). "
        "Convey the protagonist's intent, replies, and reactions strictly through physical action, gesture, expression, or third-person narration "
        "while NPCs continue speaking normally."
    ),
    "balanced": (
        "Balanced protagonist voice: keep protagonist spoken lines brief, grounded, and strictly faithful to the chosen action while letting NPCs "
        "carry conversational momentum (no multi-turn protagonist speeches or unsolicited decisions)."
    ),
    "voiced": (
        "Voiced protagonist: give the protagonist vivid, expressive spoken lines in character matching their background/class and the active narrative "
        "style during social, dialogue, and dramatic beats, staying faithful to the player's chosen action without auto-piloting extra decisions."
    ),
}

OPENING_PROTAGONIST_VOICE_INSTRUCTIONS: dict[str, str] = {
    "silent": (
        "Silent protagonist: NEVER write quoted spoken lines or speech for the protagonist in `narrative`. "
        "Convey the protagonist's intent and reactions strictly through physical action, gesture, expression, or third-person narration "
        "while NPCs continue speaking normally."
    ),
    "balanced": (
        "Balanced protagonist voice: keep protagonist spoken lines brief, grounded, and strictly faithful to the starting setup while letting "
        "present NPCs carry conversational momentum (no multi-turn protagonist speeches or unsolicited decisions)."
    ),
    "voiced": (
        "Voiced protagonist: give the protagonist vivid, expressive spoken lines in character matching their background/class and the active narrative "
        "style during the opening scene, staying faithful to the starting setup without auto-piloting extra decisions."
    ),
}


def build_active_dialogue_mode_directive(
    dialogue_mode: str,
    pacing: str,
    partner_str: str,
    *,
    protagonist_voice: str = "balanced",
) -> str:
    """Build the active-conversation dialogue directive without forced turn-count quotas."""
    _, eff_pacing, eff_dlg = resolve_style_and_pacing(
        narrative_pacing=pacing,
        dialogue_mode=dialogue_mode,
    )
    eff_voice = resolve_protagonist_voice(protagonist_voice=protagonist_voice)
    partner_label = str(partner_str or "your companion").strip() or "your companion"
    if eff_dlg == "off":
        return (
            f"- 🔇 DIALOGUE MODE = OFF: Zero spoken quotes for player or {partner_label} in `@@OUTCOME` or `@@NEXT`; "
            "convey intent, reaction, and emotion purely in third-person prose.\n"
        )
    if eff_voice == "silent":
        pc_outcome_note = (
            "Keep `@@OUTCOME` strictly silent for the protagonist (zero quoted PC speech—express intent via action, gesture, or expression only)"
        )
        pc_next_note = "keeping the protagonist completely silent while NPCs speak normally"
    elif eff_voice == "voiced":
        pc_outcome_note = (
            "Give the protagonist an expressive, in-character spoken line in `@@OUTCOME` faithful to the chosen action plus instant reaction"
        )
        pc_next_note = "letting the protagonist exchange expressive in-character lines faithful to the chosen action without auto-piloting extra decisions"
    else:
        pc_outcome_note = (
            "Keep `@@OUTCOME` to at most the protagonist's brief faithful spoken line/intent plus instant reaction"
        )
        pc_next_note = "keeping protagonist speech brief and strictly faithful to the chosen action"
    if eff_dlg == "script":
        return (
            f"- 🎬 STAGE SCRIPT DIALOGUE DIRECTIVE ({eff_pacing} pacing): Format dialogue on distinct lines as "
            "`**Name** *(brief physical action or vocal tone)*: \"Quote\"` with ultra-brief connecting prose (no rigid exchange-count quota). "
            f"{pc_outcome_note}; place {partner_label}'s script replies and exchanges in `@@NEXT`, {pc_next_note}.\n"
        )
    if eff_dlg == "rich":
        return (
            f"- 🎭 RICH NOVEL DIALOGUE DIRECTIVE ({eff_pacing} pacing): Let expressive banter between {partner_label} and the protagonist "
            "carry the scene woven smoothly into prose (no `**Name** *(action)*:` script prefixes; no rigid exchange-count quota). "
            f"{pc_outcome_note}; place extended {partner_label} banter and replies in `@@NEXT`, {pc_next_note}.\n"
        )
    return (
        f"- 💬 DIALOGUE MODE = NATURAL ({eff_pacing} pacing): Let {partner_label} drive natural spoken exchange scaled to scene weight and "
        f"{eff_pacing} pacing (no rigid turn-count quota). {pc_outcome_note}, and place {partner_label}'s spoken replies and conversational "
        f"momentum in `@@NEXT`, {pc_next_note}.\n"
    )


def _adapt_for_opening(text: str) -> str:
    return (
        text
        .replace("`@@TITLE`", "`scene_title`")
        .replace("`@@CHOICES`", "`choices[].label`")
        .replace("`@@OUTCOME`", "`narrative`")
        .replace("`@@NEXT`", "`narrative`")
        .replace("@@TITLE", "scene_title")
        .replace("@@CHOICES", "choices[].label")
        .replace("@@OUTCOME", "narrative")
        .replace("@@NEXT", "narrative")
    )


def build_style_block(session: dict[str, Any] | None, *, kind: str = "turn") -> str:
    """Build the Z1 session style, pacing, dialogue, and canon-shield prompt block."""
    sess = session if isinstance(session, dict) else {}
    style, pacing, dialogue_mode = resolve_style_and_pacing(sess)
    protagonist_voice = resolve_protagonist_voice(sess)
    style_text = VERBOSITY_INSTRUCTIONS.get(style, VERBOSITY_INSTRUCTIONS["normal"])
    if kind == "opening":
        style_text = _adapt_for_opening(style_text)
        dlg_text = OPENING_DIALOGUE_INSTRUCTIONS.get(dialogue_mode, OPENING_DIALOGUE_INSTRUCTIONS["natural"])
        voice_text = OPENING_PROTAGONIST_VOICE_INSTRUCTIONS.get(
            protagonist_voice, OPENING_PROTAGONIST_VOICE_INSTRUCTIONS["balanced"]
        )
        pacing_text = OPENING_PACING_INSTRUCTIONS.get(pacing, OPENING_PACING_INSTRUCTIONS["adaptive"])
        choice_note = OPENING_CHOICE_INSTRUCTIONS.get(pacing, OPENING_CHOICE_INSTRUCTIONS["adaptive"])
        shield_text = OPENING_CANON_PERSISTENCE_SHIELD
    else:
        dlg_text = DIALOGUE_INSTRUCTIONS.get(dialogue_mode, DIALOGUE_INSTRUCTIONS["natural"])
        voice_text = PROTAGONIST_VOICE_INSTRUCTIONS.get(
            protagonist_voice, PROTAGONIST_VOICE_INSTRUCTIONS["balanced"]
        )
        pacing_text = NARRATIVE_PACING_INSTRUCTIONS.get(pacing, NARRATIVE_PACING_INSTRUCTIONS["adaptive"])
        choice_note = PACING_CHOICE_INSTRUCTIONS.get(pacing, PACING_CHOICE_INSTRUCTIONS["adaptive"])
        shield_text = CANON_PERSISTENCE_SHIELD

    voice_block = f"PROTAGONIST VOICE: {voice_text}\n" if dialogue_mode != "off" else ""

    lang_code = (
        str(sess.get("narration_language") or sess.get("language") or "en")
        .lower().strip().split("-")[0]
    )
    locale_note = (
        "\nLOCALE NOTE: Apply the active style's cadence, register, and humor strictly in the target language "
        "specified by LANGUAGE DIRECTIVE below (using native target-language phrasing/slang rather than English example words)."
        if lang_code in ("pl", "ms", "zh", "de")
        else ""
    )

    return (
        "=== ACTIVE NARRATIVE STYLE, PACING & DIALOGUE DIRECTIVES (STRICT SUPREMACY — OVERRIDES ALL OTHER INSTRUCTIONS) ===\n"
        f"STYLE: {style_text}\n"
        f"PACING: {pacing_text}\n"
        f"DIALOGUE: {dlg_text}\n"
        f"{voice_block}"
        f"{choice_note}\n"
        f"{shield_text}"
        f"{locale_note}\n"
        "=== END STYLE & DIALOGUE DIRECTIVES — ALL OTHER INSTRUCTIONS IN THIS PROMPT MUST COMPLY WITH THESE DIRECTIVES ==="
    )


def build_examine_style_directive(style: str, pacing: str) -> str:
    """Build observational Examine prose guidance for any style and pacing."""
    eff_style, eff_pacing, _ = resolve_style_and_pacing(
        verbosity=style,
        narrative_pacing=pacing,
    )
    voice_line = _EXAMINE_STYLE_VOICE.get(eff_style, _EXAMINE_STYLE_VOICE["normal"])
    return (
        f"EXAMINE OBSERVATIONAL STYLE ({eff_style.upper()} / {eff_pacing} pacing): {voice_line} "
        "SCOPE GUARD: Write strictly third-person/second-person observational narrator prose only — "
        "zero spoken dialogue or quotes, no action choices, and no time advancement or action execution."
    )


def get_narrative_requirements(
    verbosity: str,
    dialogue_mode: str,
    narrative_pacing: str | None = None,
    *,
    kind: str = "turn",
    protagonist_voice: str | None = None,
) -> str:
    """Generate dynamic NARRATIVE REQUIREMENTS text from Narrative Style, Pacing, and Dialogue Style."""
    style, pacing, d = resolve_style_and_pacing(
        verbosity=verbosity,
        narrative_pacing=narrative_pacing,
        dialogue_mode=dialogue_mode,
    )
    eff_voice = resolve_protagonist_voice(protagonist_voice=protagonist_voice)
    section_pacing = get_section_pacing_instructions(pacing)
    voice_line = VERBOSITY_INSTRUCTIONS.get(style, VERBOSITY_INSTRUCTIONS["normal"])

    if kind == "opening":
        voice_line = _adapt_for_opening(voice_line)
        dlg_line = OPENING_DIALOGUE_INSTRUCTIONS.get(d, OPENING_DIALOGUE_INSTRUCTIONS["natural"])
        pc_voice_part = (
            f"- PROTAGONIST VOICE RULE: {OPENING_PROTAGONIST_VOICE_INSTRUCTIONS[eff_voice]}\n"
            if d != "off" and protagonist_voice is not None
            else ""
        )
        return (
            f"- {section_pacing['opening']}\n"
            f"- {voice_line}\n"
            f"- DIALOGUE RULE: {dlg_line}\n"
            f"{pc_voice_part}"
            f"- {OPENING_CHOICE_INSTRUCTIONS[pacing]}\n"
            f"- {OPENING_CANON_PERSISTENCE_SHIELD}"
        )

    dlg_line = DIALOGUE_INSTRUCTIONS.get(d, DIALOGUE_INSTRUCTIONS["natural"])
    pc_voice_part = (
        f"- PROTAGONIST VOICE RULE: {PROTAGONIST_VOICE_INSTRUCTIONS[eff_voice]}\n"
        if d != "off" and protagonist_voice is not None
        else ""
    )
    return (
        f"- {section_pacing['outcome']}\n"
        f"- {section_pacing['next']}\n"
        f"- {voice_line}\n"
        f"- DIALOGUE RULE: {dlg_line}\n"
        f"{pc_voice_part}"
        f"- {PACING_CHOICE_INSTRUCTIONS[pacing]}\n"
        f"- {CANON_PERSISTENCE_SHIELD}"
    )


def build_narration_quota_anchor(
    session: dict[str, Any] | None,
    beat_profile: TurnBeatProfile | None = None,
    *,
    in_active_intimacy: bool = False,
) -> str:
    """Build the Z3 narration quota anchor and optional TurnBeatProfile line."""
    eff_style, eff_pacing, eff_dialogue = resolve_style_and_pacing(session)
    eff_voice = resolve_protagonist_voice(session)
    parts = [
        f"[ACTIVE NARRATION QUOTA: style={eff_style} | pacing={eff_pacing} | dialogue={eff_dialogue} | voice={eff_voice} "
        "— obey role split & keep @@META, 3-tier location paths, new_entities.description, and quest clues in clean grounded canon.]"
    ]
    if beat_profile is not None and getattr(beat_profile, "compact_directive", ""):
        parts.append(str(beat_profile.compact_directive))
    if in_active_intimacy and eff_dialogue != "off":
        parts.append(
            "[ACTIVE INTIMACY SENSORY CUE: Favor breath, tactile sensation, and sparse broken fragments over full conversational sentences.]"
        )
    return "\n".join(parts)
