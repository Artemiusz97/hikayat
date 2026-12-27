from __future__ import annotations
"""
mechanics/social/factions/hierarchy/formatting.py — Prompt Formatters & Post-Turn Quote Auditor
======================================================================================
Formats Z2 room hierarchy blocks, actor card speech registers, dialogue audience
directives, domain-aware exit labels, DM/group-DM/gossip directives, and Pass #8
post-turn quote auditing & EN-only royal vocative guard.
"""
import re
from typing import Any, Dict, List, Mapping, Optional, Pattern, Sequence, Tuple

from mechanics.social.factions.hierarchy.catalog import (
    DISRESPECT_SLANG_QUOTED_RE,
    QUOTED_SPAN_RE,
    DeferenceProtocol,
    SocialStanding,
)
from mechanics.characters.rosters.roster_tags import AGE_GROUP_TEEN, normalize_age_group

# Informal T-V pronoun patterns per language (detected in formal protocols; NEVER mutated outside EN)
_INFORMAL_TV_RE: Dict[str, Pattern[str]] = {
    "de": re.compile(r"\b(?:du|dich|dir|dein|deine|deinem|deinen|deiner|deines|digga|alter|kumpel)\b", re.IGNORECASE),
    "pl": re.compile(r"\b(?:ty|ci|ciebie|tobą|tobie|twój|twoja|twoje|twoim|ziomek|stary|mordo)\b", re.IGNORECASE),
    "ms": re.compile(r"\b(?:kau|engkau|aku|awak|kamu|lu|gua|bro)\b", re.IGNORECASE),
    "zh": re.compile(r"(?:你|哥们|老兄|老铁|小子|喂[，,\s])"),
    "en": re.compile(r"\b(?:hey\s+(?:dude|bro|man|pal|buddy|chief)|yo\s+(?:bro|dude|man)|bruh|bestie)\b", re.IGNORECASE),
}

_FORMAL_HONORIFIC_PRESENCE_RE: Dict[str, Pattern[str]] = {
    "zh": re.compile(r"(?:您|陛下|殿下|大人|阁下|局长|校长|老师|教授|会长|老大)"),
    "de": re.compile(r"\b(?:Sie|Ihnen|Ihr|Eure\s+Majestät|Eure\s+Hoheit|Eure\s+Gnaden|Eure\s+Eminenz|Chef|Chefin)\b"),
    "pl": re.compile(r"\b(?:Pan|Pani|Państwo|Panie|Wasza\s+Królewska\s+Mość|Wasza\s+Wysokość|Szefie|Szefowo|Osobo)\b"),
    "ms": re.compile(r"\b(?:Tuanku|Yang\s+Mulia|patik|Tuan|Puan|Yang\s+Berhormat|Cikgu|Pengetua|Bos)\b", re.IGNORECASE),
}


def build_room_hierarchy_block(
    room_hierarchy: Mapping[str, Any],
    *,
    language: str = "en",
    narrative_style: str = "",
) -> str:
    """Builds compact Z2 [ROOM HIERARCHY & PROTOCOL] block when non-casual dynamics exist."""
    if not isinstance(room_hierarchy, Mapping):
        return ""

    p2n: Mapping[str, DeferenceProtocol] = room_hierarchy.get("player_to_npc_protocols") or {}
    n2p: Mapping[str, DeferenceProtocol] = room_hierarchy.get("npc_to_player_protocols") or {}
    n2n: Sequence[Tuple[str, str, DeferenceProtocol]] = room_hierarchy.get("npc_to_npc_protocols") or ()
    highest: Optional[SocialStanding] = room_hierarchy.get("highest_authority")
    standings: Mapping[str, SocialStanding] = room_hierarchy.get("npc_standings") or {}

    lines: List[str] = []
    if highest is not None and highest.authority_tier >= 4:
        role_tag = f" ({highest.title})" if highest.title else ""
        feral_note = " [Sacred Feral Sovereign Form — full royal reverence STILL applies!]" if highest.is_feral_sovereign else ""
        lines.append(
            f"- Supreme Authority Present: {highest.name}{role_tag} [Tier {highest.authority_tier} | {highest.domain}]{feral_note}. "
            f"Bystanders, guards, and courtiers naturally show visible deference in posture and address."
        )

    for npc_nm, proto in p2n.items():
        if not isinstance(proto, DeferenceProtocol):
            continue
        if proto.mode == "peer_casual":
            continue
        if proto.mode == "incognito_suppressed":
            lines.append(
                f"- Incognito Cover ({npc_nm}): Concealing true identity/station. "
                f"Do NOT utter royal or secret rank titles aloud in public or spoil their cover."
            )
            continue
        if proto.mode == "hostile_none":
            lines.append(f"- Hostile Confrontation ({npc_nm}): Armed enmity — courtly etiquette is suspended.")
            continue
        if proto.mode in ("family_exempt", "relaxed_private"):
            lines.append(
                f"- Private Exemption ({npc_nm}): {proto.mode.replace('_', ' ')} — personal intimacy overrides rigid public formality while strictly 1-on-1."
            )
            continue

        addr_str = " / ".join(proto.address_forms[:3]) if proto.address_forms else npc_nm
        strict_lbl = "STRICT" if proto.etiquette_strictness >= 3 else ("Formal" if proto.etiquette_strictness >= 2 else "Courteous")
        terr_note = " [In Sovereign/Faction Territory]" if proto.in_territory_bonus else ""
        extra = ""
        if proto.mode == "rival_parley":
            extra = " (Rival Parley: cold, guarded equal respect ONLY; NEVER subservient titles like Boss/My Liege)."
        elif proto.mode == "diplomatic_equal":
            extra = " (Diplomatic Equal: peer-to-peer dignity without kneeling or groveling)."
        elif proto.target_standing.is_humble_or_eccentric:
            extra = " (Humble/Eccentric Superior: waives strict ceremony and welcomes directness)."
        lines.append(
            f"- Addressing {npc_nm} [{proto.mode} | {strict_lbl}{terr_note}]: "
            f"Use '{addr_str}' inside spoken quotes.{extra}"
        )
        if proto.formal_pronoun_rule:
            lines.append(f"  * Spoken T-V Rule ({npc_nm}): {proto.formal_pronoun_rule}")

    for npc_nm, r_proto in n2p.items():
        if not isinstance(r_proto, DeferenceProtocol) or not r_proto.is_reverse:
            continue
        addr_str = " / ".join(r_proto.address_forms[:2]) if r_proto.address_forms else "Commander"
        lines.append(
            f"- Subordinate/Citizen to Player ({npc_nm} -> {r_proto.target_name}): "
            f"{npc_nm} MUST defer to the player ONLY inside spoken NPC quotes using '{addr_str}' "
            f"(narrator prose MUST still use second-person 'you' per PROTAGONIST TITLE EXCLUSIVITY)."
        )

    for sp_nm, tg_nm, np_proto in n2n:
        if not isinstance(np_proto, DeferenceProtocol) or np_proto.mode in ("peer_casual", "relaxed_private"):
            continue
        if np_proto.rebel_friction:
            addr = np_proto.address_forms[0] if np_proto.address_forms else tg_nm
            lines.append(
                f"- Companion Friction ({sp_nm} -> {tg_nm}): {sp_nm} has rebellious traits — "
                f"gives only grudging minimum formality ('{addr}') that visibly irritates {tg_nm}."
            )
            break  # Keep Z2 compact; detailed friction lives on actor cards / dialogue directive

    incognito_npcs = [nm for nm, st in standings.items() if st.is_incognito and nm not in p2n]
    for inc_nm in incognito_npcs:
        lines.append(f"- Incognito Cover ({inc_nm}): Do NOT expose hidden rank or species titles aloud.")

    if not lines:
        return ""

    style_low = str(narrative_style or "").strip().lower()
    if style_low in ("noir", "witty", "shakespearean", "brainrot"):
        if style_low == "brainrot":
            lines.append(
                "- Voice Preservation (brainrot): Keep energetic brainrot narrator voice in prose while preserving respectful formal honorifics inside spoken quotes for comedic contrast."
            )
        else:
            lines.append(
                f"- Voice Preservation ({style_low}): Preserve active {style_low} narrator voice while enforcing formal honorifics inside spoken quotes."
            )

    return "[ROOM HIERARCHY & PROTOCOL]:\n" + "\n".join(lines)


def build_actor_speech_register_line(
    standing: SocialStanding,
    protocol: Optional[DeferenceProtocol] = None,
    *,
    language: str = "en",
) -> str:
    """Builds the unified Speech Register bullet for Actor Direction Cards across ALL scenarios."""
    if not isinstance(standing, SocialStanding):
        return ""

    if standing.is_incognito:
        return (
            "Speech Register: INCOGNITO / UNDERCOVER — Conceals true rank/title in public. "
            "Must speak as an ordinary local/wanderer; NEVER invite public royal titles that spoil cover."
        )

    if protocol is not None:
        if protocol.mode == "hostile_none":
            return "Speech Register: Hostile confrontation — sharp, guarded, zero courtly pleasantries."
        if protocol.mode == "family_exempt":
            return "Speech Register: Private immediate family — warm, unguarded domestic cadence (zero stiff formality)."
        if protocol.mode == "relaxed_private":
            return "Speech Register: Private close bond — relaxed, candid 1-on-1 intimacy (resumes public decorum if onlookers enter)."
        if protocol.mode == "rival_parley":
            addr = " / ".join(protocol.address_forms[:2]) or standing.title or standing.name
            return f"Speech Register: Rival Faction Parley — cold, formal mutual distance ('{addr}'); zero subservience or slang."
        if protocol.mode == "diplomatic_equal":
            addr = " / ".join(protocol.address_forms[:2]) or standing.title or standing.name
            return f"Speech Register: Diplomatic Equal [Tier {standing.authority_tier}] — measured peer courtesy ('{addr}'), never subservient."
        if protocol.mode == "reverse_superior":
            addr = " / ".join(protocol.address_forms[:2]) or "Commander"
            return (
                f"Speech Register: Subordinate / Citizen addressing high-rank player — "
                f"must address the player deferentially ('{addr}') inside spoken quotes ONLY (narrator keeps 'you')."
            )
        if protocol.mode == "royal_court":
            addr = " / ".join(protocol.address_forms[:3]) or "Your Majesty"
            feral = " (Feral sovereign form still commands full reverence!)" if standing.is_feral_sovereign else ""
            humble = " Waives strict ceremony privately due to humble temperament." if standing.is_humble_or_eccentric else ""
            pron = f" {protocol.formal_pronoun_rule}" if protocol.formal_pronoun_rule and language != "en" else ""
            return (
                f"Speech Register: Royal / Sovereign Court [Tier {standing.authority_tier}]{feral} — "
                f"expects '{addr}'; formal court diction, zero slang.{humble}{pron}"
            )
        if protocol.mode in ("faction_subordinate", "courteous_outsider", "academic_civic"):
            addr = " / ".join(protocol.address_forms[:2]) or standing.title or standing.name
            return (
                f"Speech Register: {standing.domain.replace('_', ' ').title()} Authority [Tier {standing.authority_tier}] — "
                f"speaks with rank authority; addressed as '{addr}' without casual slang."
            )

    if standing.authority_tier >= 3 or standing.is_student_leader:
        tag = standing.title or f"Tier {standing.authority_tier} Authority"
        if standing.is_student_leader:
            return (
                f"Speech Register: Student Leader ({tag}) — commands light in-group deference ('{tag}') from own members; "
                f"casual peer register with unaffiliated students."
            )
        return (
            f"Speech Register: {tag} [Tier {standing.authority_tier} | {standing.domain}] — "
            f"speaks with measured institutional weight and expects polite address."
        )

    if standing.domain == "academic_civic" and normalize_age_group(standing.age_group) == AGE_GROUP_TEEN:
        return "Speech Register: Student peer — casual youth dialogue with classmates; polite respect toward adults/faculty."

    return ""


def build_dialogue_hierarchy_directive(
    protocols: Sequence[DeferenceProtocol],
    *,
    language: str = "en",
    narrative_style: str = "",
) -> str:
    """Formats [DIALOGUE HIERARCHY DIRECTIVE] for active dialogue partners in dialogue.py."""
    active_items: List[str] = []
    style_notes: List[str] = []

    for proto in protocols or ():
        if not isinstance(proto, DeferenceProtocol):
            continue
        if proto.mode == "peer_casual":
            continue
        if proto.mode == "incognito_suppressed":
            active_items.append(
                f"- {proto.target_name} [INCOGNITO COVER]: Public cover is active. "
                f"Do NOT address them with royal/secret titles ({', '.join(proto.forbidden_forms[:4])}). Speak discreetly as an ordinary acquaintance."
            )
            continue
        if proto.mode == "hostile_none":
            active_items.append(f"- {proto.target_name} [HOSTILE]: Formal deference is suspended; hostile tension rules the exchange.")
            continue
        if proto.mode == "family_exempt":
            active_items.append(f"- {proto.target_name} [PRIVATE FAMILY]: Immediate family bond in private — drop public titles and speak naturally.")
            continue
        if proto.mode == "relaxed_private":
            active_items.append(
                f"- {proto.target_name} [RELAXED PRIVATE]: Close 1-on-1 private trust overrides stiff public rank "
                f"(immediately snap back to formal protocol if bystanders enter)."
            )
            continue

        addrs = " / ".join(proto.address_forms[:3]) or proto.target_name
        if proto.is_reverse:
            role_hdr = "YOUNGER TO OLDER PLAYER" if proto.mode == "age_seniority" else "REVERSE DEFERENCE"
            active_items.append(
                f"- {role_hdr} ({proto.speaker_name} -> {proto.target_name}): "
                f"{proto.speaker_name} is speaking to a senior/high-ranking player and MUST use '{addrs}' inside spoken NPC quotes ONLY. "
                f"Narrator prose MUST still refer to the player as second-person 'you'."
            )
            if proto.formal_pronoun_rule:
                active_items.append(f"  * {proto.formal_pronoun_rule}")
            continue

        if proto.mode == "campus_senior":
            active_items.append(
                f"- UPPERCLASSMAN ({proto.target_name}): Warm familiar peer address using '{addrs}' (no stiff distance)."
            )
            continue
        if proto.mode == "age_seniority":
            tone_lbl = "polite respectful" if proto.formality_level >= 2 else "warm familiar"
            active_items.append(
                f"- AGE SENIORITY ({proto.target_name}): Use {tone_lbl} honorifics '{addrs}' in spoken speech"
                + ("; NEVER casual slang ('dude', 'bro', etc.)." if proto.formality_level >= 2 else ".")
            )
            if proto.formal_pronoun_rule:
                active_items.append(f"  * Spoken T-V Rule: {proto.formal_pronoun_rule}")
            continue

        if proto.mode == "rival_parley":
            forbid = ", ".join(proto.forbidden_forms[:4])
            active_items.append(
                f"- RIVAL PARLEY ({proto.target_name}): Cold, guarded diplomatic parley. Use '{addrs}'. "
                f"STRICTLY FORBIDDEN: Never grovel or use subservient titles ({forbid})."
            )
        elif proto.mode == "diplomatic_equal":
            active_items.append(
                f"- DIPLOMATIC EQUAL ({proto.target_name}): Speak as high-rank peers using '{addrs}' with mutual respect — zero subservience."
            )
        else:
            feral = " [Feral Spirit Sovereign — preserve full Tier 5 court reverence!]" if proto.target_standing.is_feral_sovereign else ""
            rebel = (
                f" REBEL FRICTION: {proto.speaker_name} offers only clipped, reluctant formality that visibly irritates {proto.target_name}."
                if proto.rebel_friction
                else ""
            )
            humble = (
                f" ({proto.target_name} is humble/eccentric and waives offense at informality.)"
                if proto.target_standing.is_humble_or_eccentric
                else ""
            )
            active_items.append(
                f"- HIERARCHY ({proto.mode.upper()} -> {proto.target_name}{feral}): "
                f"Use honorifics '{addrs}' in spoken speech; NEVER casual slang ('dude', 'bro', etc.).{rebel}{humble}"
            )
        if proto.formal_pronoun_rule:
            active_items.append(f"  * Spoken T-V Rule: {proto.formal_pronoun_rule}")
        if proto.style_note and proto.style_note not in style_notes:
            style_notes.append(proto.style_note)

    if not active_items:
        return ""

    if not style_notes and narrative_style:
        st_low = str(narrative_style).strip().lower()
        if st_low == "brainrot":
            style_notes.append(
                "Preserve humorous comedic contrast: keep brainrot narrator prose voice while keeping respectful titles inside spoken quotes."
            )
        elif st_low in ("noir", "witty", "shakespearean"):
            style_notes.append(f"Preserve active {st_low} narrator voice alongside formal spoken quotes.")

    block = "[DIALOGUE HIERARCHY DIRECTIVE]:\n" + "\n".join(active_items)
    if style_notes:
        block += "\n- Style Harmony: " + " ".join(style_notes)
    return block


_FORMAL_EXIT_LABELS: Dict[str, Dict[str, str]] = {
    "leave": {
        "en": "Leave conversation with {t}",
        "pl": "Zakończ rozmowę z {t}",
        "ms": "Tinggalkan perbualan dengan {t}",
        "zh": "结束与{t}的对话",
        "de": "Gespräch mit {t} beenden",
    },
    "reverse": {
        "en": "Dismiss {t} respectfully and step away",
        "pl": "Uprzejmie odpraw {t} i odejdź",
        "ms": "Benarkan {t} beredar dengan hormat dan undur diri",
        "zh": "客气地让{t}退下，转身离开",
        "de": "{t} höflich entlassen und gehen",
    },
    "rival": {
        "en": "End the parley formally and step away from {t}",
        "pl": "Formalnie zakończ rokowania z {t} i odejdź",
        "ms": "Tamatkan rundingan dengan {t} secara rasmi dan beredar",
        "zh": "正式结束与{t}的谈判并离开",
        "de": "Die Unterredung mit {t} förmlich beenden und gehen",
    },
    "diplomatic": {
        "en": "Exchange formal farewells and take your leave of {t}",
        "pl": "Wymień formalne pożegnania i pożegnaj się z {t}",
        "ms": "Bertukar ucapan selamat tinggal secara rasmi dan minta diri daripada {t}",
        "zh": "与{t}正式道别后告辞",
        "de": "Sich förmlich von {t} verabschieden und gehen",
    },
    "royal": {
        "en": "Bow respectfully and take your leave of {t}",
        "pl": "Skłoń się z szacunkiem i pożegnaj się z {t}",
        "ms": "Sembah hormat dan mohon undur diri daripada {t}",
        "zh": "向{t}恭敬行礼后告退",
        "de": "Sich ehrerbietig vor {t} verneigen und sich verabschieden",
    },
    "sacred": {
        "en": "Offer a reverent bow and take your leave of {t}",
        "pl": "Skłoń się z czcią i pożegnaj się z {t}",
        "ms": "Tunduk dengan penuh hormat dan minta diri daripada {t}",
        "zh": "向{t}虔敬鞠躬后告辞",
        "de": "Sich andächtig vor {t} verbeugen und sich verabschieden",
    },
    "underworld": {
        "en": "Offer a respectful nod and take your leave of {t}",
        "pl": "Skiń z szacunkiem głową i pożegnaj się z {t}",
        "ms": "Angguk hormat dan minta diri daripada {t}",
        "zh": "向{t}恭敬点头后告辞",
        "de": "{t} respektvoll zunicken und sich verabschieden",
    },
    "academic": {
        "en": "Thank {t} respectfully and excuse yourself",
        "pl": "Podziękuj z szacunkiem {t} i przeproś, że musisz odejść",
        "ms": "Ucapkan terima kasih kepada {t} dengan hormat dan minta diri",
        "zh": "恭敬地向{t}道谢后告辞",
        "de": "{t} respektvoll danken und sich verabschieden",
    },
    "formal": {
        "en": "Salute and excuse yourself from {t}",
        "pl": "Zasalutuj i pożegnaj się z {t}",
        "ms": "Beri tabik dan minta diri daripada {t}",
        "zh": "向{t}敬礼后告辞",
        "de": "Vor {t} salutieren und sich verabschieden",
    },
}

_EXIT_JOINERS: Dict[str, str] = {"en": " and ", "pl": " i ", "ms": " dan ", "zh": "和", "de": " und "}
_EXIT_GROUP: Dict[str, str] = {"en": "the group", "pl": "grupą", "ms": "kumpulan", "zh": "大家", "de": "der Gruppe"}


def build_formal_exit_label(
    partners: Sequence[str],
    protocol: Optional[DeferenceProtocol] = None,
    *,
    language: str = "en",
) -> str:
    """
    Returns a domain-appropriate, localized (en/pl/ms/zh/de) conversational exit label.
    English labels always satisfy mechanics.narrative.scene.intent.is_conversational_exit(label);
    pinned exits are additionally stamped with intent=dialogue_exit/ends_dialogue by callers.
    """
    lang = str(language or "en").strip().lower().split("-")[0]
    if lang not in _EXIT_JOINERS:
        lang = "en"
    clean = [str(p).strip() for p in (partners or ()) if str(p).strip()]
    target = _EXIT_JOINERS[lang].join(clean[:2]) if clean else _EXIT_GROUP[lang]

    key = "leave"
    if isinstance(protocol, DeferenceProtocol):
        mode = protocol.mode
        dom = protocol.target_standing.domain
        if mode in ("peer_casual", "family_exempt", "relaxed_private", "incognito_suppressed", "hostile_none"):
            key = "leave"
        elif mode == "reverse_superior":
            key = "reverse"
        elif mode == "rival_parley":
            key = "rival"
        elif mode == "diplomatic_equal":
            key = "diplomatic"
        elif mode == "royal_court" or dom == "royal_court":
            key = "royal"
        elif dom == "sacred_esoteric":
            key = "sacred"
        elif dom == "faction_underworld":
            key = "underworld"
        elif dom == "academic_civic":
            key = "academic"
        elif dom == "faction_formal" or mode in ("faction_subordinate", "courteous_outsider"):
            key = "formal"
    return _FORMAL_EXIT_LABELS[key][lang].format(t=target)


def build_dm_hierarchy_directive(
    protocol: Optional[DeferenceProtocol],
    *,
    sender_is_player: bool = True,
    is_group: bool = False,
    language: str = "en",
    has_incognito_member: bool = False,
) -> str:
    """Formats phone DM / Group DM hierarchy rules overriding casual emoji/slang prompts."""
    cover_note = (
        " [COVER RULE]: At least one thread member is undercover/incognito — never reveal or use their secret or royal titles."
        if has_incognito_member
        else ""
    )
    if not isinstance(protocol, DeferenceProtocol) or protocol.mode in ("peer_casual", "relaxed_private", "family_exempt"):
        return cover_note.strip()
    if protocol.mode == "incognito_suppressed":
        return (
            "[HIERARCHY & COVER RULE]: Target is incognito. Keep texts ordinary and discreet; "
            "NEVER drop royal or secret titles over messaging."
        )
    addrs = " / ".join(protocol.address_forms[:2]) or protocol.target_name
    grp_note = " (Group thread active — formal protocol holds strictly due to witnesses.)" if is_group else ""
    if protocol.is_reverse:
        if sender_is_player:
            # The player IS the superior (protocol.target); the recipient is their subordinate.
            return (
                f"[HIERARCHY OVERRIDE — SUPERIOR TO SUBORDINATE{grp_note}]: "
                f"You outrank {protocol.speaker_name}. Write with calm, composed authority: concise, courteous, "
                f"no buddy slang or playful emojis — and NEVER address {protocol.speaker_name} with deferential honorifics."
                f"{cover_note}"
            ).strip()
        return (
            f"[HIERARCHY OVERRIDE — SUBORDINATE TO SUPERIOR{grp_note}]: "
            f"The recipient holds superior rank. Address them respectfully ('{addrs}'); "
            f"NO casual slang, teasing emojis, or disrespectful intimacy. {protocol.formal_pronoun_rule}{cover_note}"
        ).strip()
    if protocol.mode == "rival_parley":
        return (
            f"[HIERARCHY OVERRIDE — RIVAL LEADER{grp_note}]: "
            f"Cold, guarded diplomatic texting only ({addrs}). NEVER use emojis, slang, or subservient titles like 'Boss'.{cover_note}"
        )
    if protocol.suppress_casual_banter:
        who = f"you are texting {protocol.target_name}" if sender_is_player else f"replying in formal {protocol.mode} station"
        return (
            f"[HIERARCHY OVERRIDE — FORMAL STATION{grp_note}]: "
            f"Because {who}, OVERRIDE casual texting emojis/slang. "
            f"Use respectful address ('{addrs}'), crisp polite syntax, and no flippant banter. {protocol.formal_pronoun_rule}{cover_note}"
        ).strip()
    return cover_note.strip()


_FORMAL_PLAYER_DM_FALLBACKS: Dict[str, Dict[str, str]] = {
    # {addr} = honorific for an upward target; {name} = recipient display name
    "up_meetup": {
        "en": "{addr}, might I request a brief audience today at your convenience?",
        "pl": "{addr}, czy mógłbym prosić o krótkie spotkanie dzisiaj, w dogodnej chwili?",
        "ms": "{addr}, bolehkah saya memohon untuk menghadap sebentar hari ini, bila-bila masa yang sesuai?",
        "zh": "{addr}，今日可否在您方便时拨冗一见？",
        "de": "{addr}, dürfte ich Sie heute zu einer kurzen Unterredung bitten, wann immer es Ihnen passt?",
    },
    "up_chat": {
        "en": "{addr}, I hope this message finds you well. I remain at your service.",
        "pl": "{addr}, mam nadzieję, że wiadomość zastaje Pana/Panią w dobrym zdrowiu. Pozostaję do dyspozycji.",
        "ms": "{addr}, semoga pesanan ini menemui anda dalam keadaan baik. Saya sedia berkhidmat.",
        "zh": "{addr}，愿您一切安好。随时听候吩咐。",
        "de": "{addr}, ich hoffe, diese Nachricht erreicht Sie wohlauf. Ich stehe Ihnen zur Verfügung.",
    },
    "down_meetup": {
        "en": "{name}, report to me in person today when you are able.",
        "pl": "{name}, zgłoś się do mnie dziś osobiście, gdy tylko będziesz mógł.",
        "ms": "{name}, sila datang berjumpa saya hari ini apabila berkelapangan.",
        "zh": "{name}，今天有空时来见我一趟。",
        "de": "{name}, melde dich heute persönlich bei mir, sobald du kannst.",
    },
    "down_chat": {
        "en": "{name}, send me a brief update when you have a moment.",
        "pl": "{name}, prześlij mi krótki raport, gdy znajdziesz chwilę.",
        "ms": "{name}, hantar laporan ringkas kepada saya bila ada masa.",
        "zh": "{name}，有空时给我发个简短汇报。",
        "de": "{name}, schick mir kurz einen Lagebericht, wenn du einen Moment hast.",
    },
    "rival": {
        "en": "{name}. We should talk. Name a neutral place.",
        "pl": "{name}. Musimy porozmawiać. Wskaż neutralne miejsce.",
        "ms": "{name}. Kita perlu berbincang. Pilih tempat yang neutral.",
        "zh": "{name}。我们该谈谈了。地点你定，要中立的。",
        "de": "{name}. Wir sollten reden. Nenne einen neutralen Ort.",
    },
}


def build_formal_player_dm_fallback(
    protocol: Optional[DeferenceProtocol],
    contact_name: str,
    *,
    intent: str = "chat",
    language: str = "en",
) -> str:
    """Rank-appropriate fallback for a PLAYER-authored DM when the LLM is unavailable.

    Returns "" when no formal protocol applies so callers keep their casual fallbacks.
    """
    if not isinstance(protocol, DeferenceProtocol):
        return ""
    lang = str(language or "en").lower().split("-")[0]
    name = str(contact_name or "").strip() or "there"
    is_meet = str(intent or "").strip().lower() == "meetup"
    if protocol.mode == "rival_parley":
        key = "rival"
    elif protocol.is_reverse:
        key = "down_meetup" if is_meet else "down_chat"
    elif protocol.suppress_casual_banter:
        key = "up_meetup" if is_meet else "up_chat"
    else:
        return ""
    addr = protocol.address_forms[0] if protocol.address_forms else name
    tmpl = _FORMAL_PLAYER_DM_FALLBACKS[key]
    return tmpl.get(lang, tmpl["en"]).format(addr=addr, name=name)


def build_formal_dm_fallback_reply(
    protocol: Optional[DeferenceProtocol],
    player_name: str,
    *,
    language: str = "en",
) -> str:
    """Replaces casual DM error fallback with rank-appropriate reply in all 5 languages."""
    lang = str(language or (protocol.language if isinstance(protocol, DeferenceProtocol) else "en") or "en").lower().split("-")[0]
    p_nm = str(player_name or "there").strip() or "there"
    if not isinstance(protocol, DeferenceProtocol) or (not protocol.suppress_casual_banter and not protocol.is_reverse):
        casual_map = {
            "ms": f"Hai {p_nm}, mesej diterima. Nanti kita sambung.",
            "pl": f"Hej {p_nm}! Dostałem wiadomość, odezwę się niedługo.",
            "zh": f"{p_nm}，收到消息了，回头再聊。",
            "de": f"Hey {p_nm}! Habe deine Nachricht erhalten, melden wir uns bald.",
        }
        return casual_map.get(lang, f"Hey {p_nm}! Got your message, let's catch up soon.")

    if protocol.is_reverse:
        addr = protocol.address_forms[0] if protocol.address_forms else p_nm
        rev_map = {
            "ms": f"Baik, {addr}. Patik/saya telah menerima pesanan tersebut dan akan bertindak segera.",
            "pl": f"Zrozumiano, {addr}. Wiadomość przyjęta; pozostaję do dyspozycji.",
            "zh": f"明白，{addr}。已收到您的指示，随时听候差遣。",
            "de": f"Verstanden, {addr}. Ihre Nachricht ist eingegangen; ich stehe bereit.",
        }
        return rev_map.get(lang, f"Understood, {addr}. Message received; I remain at your disposal.")

    # Superior replying cleanly with dignity
    sup_map = {
        "ms": f"Terima kasih atas makluman, {p_nm}. Perkara ini dalam perhatian saya.",
        "pl": f"Dziękuję za wiadomość, {p_nm}. Sprawa została przyjęta do wiadomości.",
        "zh": f"{p_nm}，来信已悉。相关事宜我会妥善处理。",
        "de": f"Vielen Dank für Ihre Nachricht, {p_nm}. Die Angelegenheit wird bearbeitet.",
    }
    return sup_map.get(lang, f"Thank you for your dispatch, {p_nm}. The matter has my attention.")


def build_gossip_hierarchy_directive(
    npcs: Sequence[Mapping[str, Any]],
    *,
    factions: Optional[Sequence[Mapping[str, Any]]] = None,
    scenario: str = "",
    language: str = "en",
) -> str:
    """Formats public gossip feed title rules while concealing incognito identities."""
    from mechanics.social.factions.hierarchy.resolver import resolve_social_standing

    lines: List[str] = []
    for npc in npcs or ():
        if not isinstance(npc, Mapping) or not npc.get("name"):
            continue
        st = resolve_social_standing(npc, factions=factions, scenario=scenario)
        if st.is_incognito:
            lines.append(
                f"- {st.name}: Keep strictly undercover on public feed — NEVER expose royal, spirit, or secret agency titles."
            )
        elif st.authority_tier >= 3:
            tag = st.title or f"Tier {st.authority_tier}"
            lines.append(
                f"- {st.name}: Reference publicly by dignified station/title ('{tag}') rather than mocking or familiar nicknames."
            )
    if not lines:
        return ""
    return "[GOSSIP FEED HIERARCHY & COVER RULES]:\n" + "\n".join(lines[:6])


_ROYAL_TITLE_PREFIXES = frozenset({
    "the", "king", "queen", "crown", "prince", "princess", "lord", "lady",
    "sultan", "sultana", "raja", "emperor", "empress", "duke", "duchess",
    "tengku", "director", "professor", "high",
})

# First names that are also everyday English words; auto-patching these would corrupt ordinary speech.
_EN_COMMON_WORD_NAMES = frozenset({
    "will", "grace", "may", "mark", "grant", "hope", "faith", "joy", "rose", "april", "june",
    "august", "summer", "autumn", "dawn", "eve", "pat", "bill", "rich", "sage", "hunter",
    "king", "prince", "duke", "earl", "noble", "frank", "rob", "drew", "chase", "art", "ray",
    "sky", "storm", "wolf", "fox", "crow", "ash", "max", "victor", "justice", "honor", "honour",
})


def _surgical_en_royal_vocative_patch(text: str, protocol: DeferenceProtocol) -> Tuple[str, int]:
    """
    Rewrites unambiguous bare first-name vocatives inside quotes ONLY for EN Tier 4-5
    royal_court superiors when the player was NOT committing an etiquette breach.
    Returns (patched_text, replacement_count).
    """
    parts = [p for p in protocol.target_name.split() if p]
    while parts and parts[0].lower() in _ROYAL_TITLE_PREFIXES:
        parts.pop(0)
    if not parts:
        return text, 0
    first = parts[0].strip(",.!?:;")
    if len(first) < 2:
        return text, 0
    primary_addr = protocol.address_forms[0] if protocol.address_forms else ("Your Majesty" if protocol.target_standing.authority_tier >= 5 else "Your Highness")
    if primary_addr.lower() in (first.lower(), protocol.target_name.lower()):
        primary_addr = "Your Majesty" if protocol.target_standing.authority_tier >= 5 else "Your Highness"

    first_esc = re.escape(first)
    if first.lower() in _EN_COMMON_WORD_NAMES:
        # Names that collide with ordinary English words ("Will", "Grace", "May") are never auto-patched.
        return text, 0
    # Vocative positions only (name is case-sensitive so ordinary words never match):
    #   1. quote-initial:  "Aldric, ..." / "Hey Aldric! ..." (but NOT "Aldric, who ruled ...")
    #   2. quote-final:    "..., Aldric!" / "..., Aldric."
    #   3. greeting:       "... thank you, Aldric, ..."
    _greet = r"(?i:hey|yo|oi|listen|look|wait|sorry|well|please|thanks|thank\s+you|oh|ah)"
    _rel = r"(?i:who|whom|whose|which)\b"
    voc_res = (
        re.compile(rf"^(\s*(?:{_greet}[,!]?\s+)?){first_esc}(?=\s*[,!](?!\s*{_rel}))"),
        re.compile(rf"(,\s+){first_esc}(?=\s*[.!?…]*\s*$)"),
        re.compile(rf"(\b{_greet},?\s+){first_esc}(?=\s*[,.!?])"),
    )

    total_repl = 0

    def _replace_quote_match(qm: re.Match[str]) -> str:
        nonlocal total_repl
        full_q = qm.group(0)
        # Skip if quote already includes a formal royal honorific
        if re.search(r"\b(?:your\s+(?:majesty|highness|sovereign|eminence|grace)|my\s+(?:liege|lord|lady)|sire|tuanku|yang\s+mulia|-sama)\b", full_q, re.IGNORECASE):
            return full_q
        g_idx = next((i for i in range(1, (qm.re.groups or 0) + 1) if qm.group(i) is not None), 0)
        if not g_idx:
            return full_q
        inner = qm.group(g_idx)
        lead = full_q[: qm.start(g_idx) - qm.start(0)]
        tail = full_q[qm.end(g_idx) - qm.start(0):]

        def _voc_sub(vm: re.Match[str]) -> str:
            nonlocal total_repl
            total_repl += 1
            return f"{vm.group(1)}{primary_addr}"

        for vre in voc_res:
            inner = vre.sub(_voc_sub, inner)
        return f"{lead}{inner}{tail}"

    patched = QUOTED_SPAN_RE.sub(_replace_quote_match, text)
    return patched, total_repl


_SPEECH_ATTRIBUTION_WINDOW = 100


_DOMAIN_SPEAKER_TOKENS: Dict[str, Tuple[str, ...]] = {
    "royal_court": (
        "könig", "königin", "kaiser", "prinz", "prinzessin", "król", "królowa", "książę",
        "raja", "permaisuri", "sultan", "tengku", "tuanku", "国王", "女王", "皇帝", "女皇", "王后", "陛下", "殿下", "亲王",
    ),
    "faction_formal": ("direktor", "kommandant", "dyrektor", "dowódca", "pengarah", "komander", "局长", "指挥官", "长官"),
    "faction_underworld": ("boss", "szef", "bos", "老大", "首领", "帮主"),
    "sacred_esoteric": ("priester", "hohepriester", "kapłan", "arcykapłan", "pendeta", "祭司", "大祭司", "长老"),
    "academic_civic": ("direktor", "schulleiter", "dyrektor", "nauczyciel", "pengetua", "cikgu", "校长", "老师", "教授", "会长"),
}


def _superior_name_tokens(proto: DeferenceProtocol) -> List[str]:
    """Lowercased name/title tokens that identify the superior (target) side of a protocol."""
    toks: List[str] = []
    for raw in (proto.target_name, getattr(proto.target_standing, "title", "") or ""):
        for t in re.findall(r"[^\W\d_]+", str(raw or "").lower()):
            if len(t) >= 3 and t not in ("the", "and", "von", "van", "bin", "binti"):
                toks.append(t)
    dom = str(getattr(proto.target_standing, "domain", "") or "")
    for dt in _DOMAIN_SPEAKER_TOKENS.get(dom, ()):
        if dt not in toks:
            toks.append(dt)
    if proto.is_reverse:
        toks.append("you")
    return toks


def _is_quote_spoken_by_superior(text: str, start: int, end: int, prev_end: int, next_start: int, sup_tokens: Sequence[str]) -> bool:
    """True when the narration adjacent to a quote (same paragraph, no other quote between) names the superior."""
    if not sup_tokens:
        return False
    before = text[max(prev_end, start - _SPEECH_ATTRIBUTION_WINDOW):start]
    after = text[end:min(next_start, end + _SPEECH_ATTRIBUTION_WINDOW)]
    before = before.rsplit("\n", 1)[-1]
    after = after.split("\n", 1)[0]
    # Attribution after the quote wins ("..." the King says); otherwise the last non-empty sentence before it.
    after_l = after.lstrip()
    after_clause = ("" if after_l[:1] in ".!?。！？" else re.split(r"[.!?。！？]", after_l, maxsplit=1)[0]).lower()
    before_parts = [s for s in re.split(r"[.!?。！？]+", before) if s.strip()]
    before_clause = before_parts[-1].lower() if before_parts else ""
    for clause in (after_clause, before_clause):
        if not clause.strip():
            continue
        sup_idx = _first_token_index(clause, sup_tokens)
        if sup_idx < 0:
            continue
        # The earliest-mentioned party is treated as the speaker ("You tell Aldric: ..." -> the player speaks).
        ply_idx = _first_token_index(clause, _PLAYER_SUBJECT_TOKENS) if "you" not in sup_tokens else -1
        if ply_idx < 0 or sup_idx < ply_idx:
            return True
    return False


_PLAYER_SUBJECT_TOKENS: Tuple[str, ...] = ("you", "your", "du", "dein", "ty", "twój", "kau", "awak", "anda", "你")


def _first_token_index(clause: str, tokens: Sequence[str]) -> int:
    best = -1
    for t in tokens:
        if not t:
            continue
        m = re.search(rf"(?<![^\W\d_]){re.escape(t)}(?![^\W\d_])", clause) if t.isascii() else None
        idx = m.start() if m else (clause.find(t) if not t.isascii() else -1)
        if idx >= 0 and (best < 0 or idx < best):
            best = idx
    return best


def audit_and_guard_hierarchy_quotes(
    text: str,
    protocols: Sequence[DeferenceProtocol],
    *,
    language: str = "en",
    is_etiquette_breach_turn: bool = False,
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Post-turn Pass #8 quote auditor.
    - Skips immediately if is_etiquette_breach_turn=True.
    - Detects casual slang / informal T-V leaks inside quotes across ALL 5 languages.
    - Applies surgical bare-name vocative replacement ONLY in EN for non-incognito,
      non-relaxed, non-family, non-humble Tier 4-5 royal_court protocols.
    - ZERO text mutation for pl, de, ms, zh.
    """
    if not text or not isinstance(text, str) or is_etiquette_breach_turn:
        return text, []

    lang = str(language or "en").strip().lower().split("-")[0]
    violations: List[Dict[str, Any]] = []
    out_text = text

    # 1. Surgical EN-only royal court vocative replacement
    if lang == "en":
        for proto in protocols or ():
            if not isinstance(proto, DeferenceProtocol):
                continue
            if (
                proto.mode == "royal_court"
                and proto.target_standing.authority_tier >= 4
                and not proto.target_standing.is_incognito
                and not proto.target_standing.is_humble_or_eccentric
            ):
                out_text, n_rep = _surgical_en_royal_vocative_patch(out_text, proto)
                if n_rep > 0:
                    violations.append({
                        "type": "royal_bare_vocative_patched",
                        "target": proto.target_name,
                        "language": lang,
                        "count": n_rep,
                    })

    # 2. Detect slang / T-V leaks across all 5 languages (audit only, never mutate non-EN prose)
    active_formal = [
        p for p in (protocols or ())
        if isinstance(p, DeferenceProtocol)
        and (p.suppress_casual_banter or p.is_reverse)
        and not p.target_standing.is_incognito
        and not p.target_standing.is_humble_or_eccentric
        and p.mode not in ("hostile_none", "family_exempt", "relaxed_private", "incognito_suppressed")
    ]
    if not active_formal:
        return out_text, violations

    spans: List[Tuple[int, int, str]] = []
    for qm in QUOTED_SPAN_RE.finditer(out_text):
        g_txt = next((g for g in qm.groups() if g), "")
        if g_txt:
            spans.append((qm.start(), qm.end(), g_txt))

    if not spans:
        return out_text, violations

    sup_tokens: List[str] = []
    for p in active_formal:
        sup_tokens.extend(_superior_name_tokens(p))

    tv_pat = _INFORMAL_TV_RE.get(lang)
    for idx, (q_start, q_end, q) in enumerate(spans):
        slang_hit = DISRESPECT_SLANG_QUOTED_RE.search(q)
        tv_hit = tv_pat.search(q) if tv_pat else None
        if not (slang_hit or tv_hit):
            continue
        prev_end = spans[idx - 1][1] if idx > 0 else 0
        next_start = spans[idx + 1][0] if idx + 1 < len(spans) else len(out_text)
        # The superior addressing an inferior downward ("Was willst du?") is never a hierarchy leak.
        if _is_quote_spoken_by_superior(out_text, q_start, q_end, prev_end, next_start, sup_tokens):
            continue
        token = (slang_hit.group(0) if slang_hit else tv_hit.group(0))
        violations.append({
            "type": "casual_or_tv_leak",
            "target": active_formal[0].target_name,
            "mode": active_formal[0].mode,
            "language": lang,
            "token": token,
        })

    return out_text, violations
