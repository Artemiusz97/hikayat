"""Pure, read-only GM Story Director prompt builders and causal payoff directives.

Belongs here: KV-cache-friendly Z1b story briefs, Z3 chapter story threads, qualitative tension dials,
scene-mode gating, genre tone bucketing, 5-locale veiled Prologue horizon strings, and payoff directives.
Does not belong here: SQLite writes (`db/`), FastAPI delivery (`api/`), or LLM network calls (`llm_client/`).
"""
from __future__ import annotations

import json
import re
from typing import Any, Literal, Mapping, Sequence

from mechanics.characters.physical_state import is_erotic_intimate_contact
from mechanics.combat.simulation_room import is_session_in_combat_sim
from mechanics.intimacy.desire_room import is_session_in_desire_room
from mechanics.narrative.quests.heat_engine import _is_v2_dossier
from mechanics.narrative.quests.prologue_compiler import is_prologue_quest
from mechanics.narrative.quests.quest_engines import normalize_quest_locale
from mechanics.world.locations.hierarchy import get_clean_leaf_location

from .quest_lifecycle import sanitize_dossier_prose

ToneBucket = Literal["cozy", "anomalous", "dark", "scifi", "fantasy"]
SceneGate = Literal["full", "subtle", "suppressed"]
TensionRegister = Literal[
    "Opening Thread",
    "Deepening Web",
    "Opposition Closing In",
    "Convergence Point",
]
DeliveryMode = Literal["comms", "present_ally", "wilderness_omen"]

_MAX_BRIEF_WORDS = 160

_REF_TAG_RE = re.compile(r"<ref\b[^>]*>(.*?)</ref>", re.IGNORECASE | re.DOTALL)
_EXTRA_STAT_TAG_RE = re.compile(
    r"(?:\[(?:ITEM|GEAR|SPELLBOOK)_JSON\][^\n]*"
    r"|\b(?:HP|MP|DC|XP|ATK|DEF|STR|PER|END|CHA|INT|AGI|LUK|LVL|LV)\s*[:=#+\-]?\s*\d+\b"
    r"|\b\d+\s*(?:HP|MP|XP|gold|gp|credits?|coins?|yen|rm|pln|eur|usd)\b"
    r"|[+-]?\d+(?:\.\d+)?\s*%"
    r"|\b\d+\s*/\s*\d+\b"
    r"|\{\s*[a-z_]+\s*\})",
    re.IGNORECASE,
)

_COZY_TOKENS: tuple[str, ...] = (
    "slice_of_life",
    "high_school_drama",
    "high_school",
    "romance",
    "school",
    "campus",
    "academy",
    "comedy",
    "cozy",
    "modern",
    "daily_life",
)
_ANOMALOUS_TOKENS: tuple[str, ...] = (
    "anomalous",
    "anomaly",
    "scp",
    "paranormal",
    "supernatural",
    "occult",
    "mystery",
    "investigation",
    "urban_fantasy",
)
_DARK_TOKENS: tuple[str, ...] = (
    "dark_fantasy",
    "nuclear_post_apocalypse",
    "post_apocalyp",
    "horror",
    "noir",
    "gothic",
    "grimdark",
    "thriller",
    "survival",
    "apocalypse",
)
_SCIFI_TOKENS: tuple[str, ...] = (
    "cyberpunk",
    "sci_fi",
    "scifi",
    "steampunk",
    "space",
    "mecha",
    "cyber",
    "futuristic",
    "dystopian",
)

_PROLOGUE_HORIZON_TEXTS: dict[str, dict[ToneBucket, str]] = {
    "en": {
        "cozy": "See what unexpected ripple disrupts today's routine.",
        "anomalous": "Trace the first anomaly before it slips past notice.",
        "dark": "Weather the opening omen and uncover what stirs beneath.",
        "scifi": "Follow the glitch in the network and see who pulls the strings.",
        "fantasy": "Uncover the quiet disturbance stirring beyond the gate.",
    },
    "pl": {
        "cozy": "Sprawdź, jakie nieoczekiwane wydarzenie zakłóci dzisiejszą rutynę.",
        "anomalous": "Wyśledź pierwszą anomalię, zanim umknie uwadze.",
        "dark": "Przetrwaj pierwszy zły znak i odkryj, co budzi się w cieniu.",
        "scifi": "Podążaj za zakłóceniem w sieci i sprawdź, kto pociąga za sznurki.",
        "fantasy": "Odkryj ciche poruszenie narastające tuż za bramą.",
    },
    "ms": {
        "cozy": "Lihat kejadian tidak dijangka yang mengusik rutin hari ini.",
        "anomalous": "Jejaki anomali pertama sebelum ia terlepas daripada perhatian.",
        "dark": "Hadapi petanda awal dan bongkar apa yang bergolak di sebalik bayang.",
        "scifi": "Ikuti gangguan dalam rangkaian dan lihat siapa di sebaliknya.",
        "fantasy": "Bongkar gangguan senyap yang mula muncul di luar gerbang.",
    },
    "de": {
        "cozy": "Finde heraus, welche unerwartete Wendung den heutigen Alltag durcheinanderbringt.",
        "anomalous": "Verfolge die erste Anomalie, bevor sie unbemerkt bleibt.",
        "dark": "Überstehe das erste Omen und enthülle, was im Schatten erwacht.",
        "scifi": "Folge der Störung im Netz und finde heraus, wer die Fäden zieht.",
        "fantasy": "Enthülle die stille Unruhe, die sich jenseits des Tors regt.",
    },
    "zh": {
        "cozy": "看看是什么意想不到的插曲打乱了今天的日常。",
        "anomalous": "在异象消失于视线之前追踪最初的异常迹象。",
        "dark": "熬过最初的征兆，揭开暗处正在苏醒的事物。",
        "scifi": "循着网络中的异常信号，查明幕后操控之人。",
        "fantasy": "揭开城门之外悄然涌动的异样波澜。",
    },
}

_INTIMATE_SUB_INTENTS = frozenset({
    "kiss",
    "foreplay",
    "manual_give",
    "manual_receive",
    "manual_mutual",
    "oral_give",
    "oral_receive",
    "oral_mutual",
    "intercourse",
    "anal_give",
    "anal_receive",
    "anal_mutual",
    "aftercare",
    "redress",
    "undress_partner",
    "undress_self",
    "round_two",
    "relocate_private",
    "relocate_discreet",
    "desire_room_enter",
    "desire_room_jump_high_heat",
    "desire_room_jump_aftercare",
    "combat_sim_enter",
})

_QUEST_ACTION_KEYWORDS = (
    "quest",
    "clue",
    "evidence",
    "mystery",
    "culprit",
    "suspect",
    "anomaly",
    "lead",
    "bounty",
    "contract",
    "investigate",
    "confront",
    "omen",
    "case",
    "dossier",
    "rumor",
    "trail",
    "seal",
)

_TENSION_CADENCE_BY_TONE: dict[ToneBucket, dict[TensionRegister, str]] = {
    "cozy": {
        "Opening Thread": "Keep everyday warmth front and center, nudged by one curious detail worth noticing.",
        "Deepening Web": "Connect new moments back to earlier hints; let social friction and curiosity pull forward.",
        "Opposition Closing In": "Heighten awkward timing, watchful eyes, and mounting stakes without harsh gloom.",
        "Convergence Point": "Bring every thread together into a candid, decisive moment with real emotional weight.",
    },
    "anomalous": {
        "Opening Thread": "Anchor mundane normalcy cracked by one uncanny detail; evoke quiet curiosity and unease.",
        "Deepening Web": "Link new readings or testimonies to prior anomalies; tighten investigative momentum.",
        "Opposition Closing In": "Show containment slipping, watchers closing in, and strange ripples reacting to your steps.",
        "Convergence Point": "Keep forward pull taut as converging anomalies force a decisive resolution.",
    },
    "dark": {
        "Opening Thread": "Balance bleak stillness against one sharp omen; invite wary scrutiny before the storm.",
        "Deepening Web": "Weave fresh discoveries into prior losses; sharpen dread, suspicion, and moral cost.",
        "Opposition Closing In": "Tighten pacing with hostile scrutiny, shrinking time, and a world reacting against you.",
        "Convergence Point": "Drive momentum straight into reckoning; every loose thread snaps taut.",
    },
    "scifi": {
        "Opening Thread": "Contrast polished routine with one telling anomaly in the system; spark sharp curiosity.",
        "Deepening Web": "Tie new signals to earlier breaches; heighten competing agendas and tight margins.",
        "Opposition Closing In": "Accelerate pressure with active traces, closing windows, and countermeasures waking.",
        "Convergence Point": "Focus every signal toward the pivotal interface where decisive choices lock in.",
    },
    "fantasy": {
        "Opening Thread": "Ground the scene in lived-in detail cracked by one unsettling omen; evoke wonder and caution.",
        "Deepening Web": "Connect new findings to earlier discoveries; sharpen stakes and rival friction.",
        "Opposition Closing In": "Tighter pacing, hostile scrutiny, time slipping away, and signs of the opposition reacting.",
        "Convergence Point": "High momentum; threads snapping shut toward decisive confrontation—keep forward pull taut.",
    },
}

_TONE_NOTES: dict[ToneBucket, str] = {
    "cozy": "Tone: Warm, grounded everyday stakes; favor curiosity, rapport, and personal friction over dark dread.",
    "anomalous": "Tone: Clinical normalcy bruised by uncanny intrusion; ground strange details in believable reactions.",
    "dark": "Tone: Somber weight, hard choices, and stark consequences; never soften atmosphere into fluff.",
    "scifi": "Tone: Crisp systemic tension, competing agendas, and tactile tech grounding.",
    "fantasy": "Tone: Evocative adventure grounded in human motives, lived-in venues, and earned drama.",
}

_DELIVERY_FRAMING: dict[DeliveryMode, str] = {
    "comms": "Deliver the inciting hook as an incoming message, courier dispatch, or sealed note reaching the player where they are—do NOT teleport distant NPCs into the room.",
    "present_ally": "Deliver the inciting hook organically through a physically present ally, contact, or overheard hub buzz in the current room—do NOT spawn un-staged strangers.",
    "wilderness_omen": "Deliver the inciting hook as an environmental omen, physical trace, or atmospheric sign echoing the arc crisis right where the player stands.",
}


def _extract_session_extra(session: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if not isinstance(session, Mapping):
        return {}
    extra = session.get("extra")
    if isinstance(extra, Mapping):
        return extra
    raw_extra = session.get("extra_json")
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            parsed = json.loads(raw_extra)
            if isinstance(parsed, Mapping):
                return parsed
        except (TypeError, ValueError):
            return {}
    return {}


def _get_session_field(session: Mapping[str, Any] | None, key: str, default: Any = None) -> Any:
    if not isinstance(session, Mapping):
        return default
    if key in session and session.get(key) is not None:
        return session.get(key)
    extra = _extract_session_extra(session)
    if key in extra and extra.get(key) is not None:
        return extra.get(key)
    return default


def _scrub_story_prose(text: Any) -> str:
    """Sanitize narrative directive text against internal tags, stat leaks, and pronoun markup."""
    if text is None:
        return ""
    raw = _REF_TAG_RE.sub(r"\1", str(text))
    cleaned = sanitize_dossier_prose(raw)
    cleaned = _EXTRA_STAT_TAG_RE.sub("", cleaned)
    cleaned = re.sub(r"\s*\(\s*\)", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip(" -;,|")


def _redact_terms(text: str, forbidden_terms: Sequence[str], replacement: str = "the hidden figure") -> str:
    out = str(text or "")
    for term in forbidden_terms:
        clean_t = str(term or "").strip()
        if not clean_t:
            continue
        is_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in clean_t)
        if not is_cjk and len(clean_t) < 2:
            continue
        if is_cjk:
            out = re.compile(re.escape(clean_t), re.IGNORECASE).sub(replacement, out)
        else:
            pat = re.compile(rf"(?<!\w){re.escape(clean_t)}(?!\w)", re.IGNORECASE)
            out = pat.sub(replacement, out)
    return re.sub(r"\s{2,}", " ", out).strip()


def _extract_v2_firewall_buckets(
    active_dossier: Mapping[str, Any] | None,
    *,
    chapter_stable: bool = False,
) -> tuple[bool, bool, bool, list[str], list[str], list[str]]:
    """Return `(secret_active, loc_hidden, culprit_hidden, id_tokens, loc_terms, culprit_terms)` for v2 dossiers."""
    dos = active_dossier if isinstance(active_dossier, Mapping) else {}
    climax = dos.get("climax_spec") if isinstance(dos.get("climax_spec"), Mapping) else {}
    sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
    loc_hidden = True if chapter_stable else (not bool(climax_sg.get("is_location_known", False)))
    culprit_hidden = True if chapter_stable else (not bool(climax_sg.get("is_culprit_known", False)))

    id_tokens: list[str] = []
    loc_terms: list[str] = []
    culprit_terms: list[str] = []

    def _add(bucket: list[str], val: Any, min_len: int = 2) -> None:
        s = str(val or "").strip()
        if len(s) >= min_len and all(s.lower() != existing.lower() for existing in bucket):
            bucket.append(s)

    def _add_loc(raw: Any) -> None:
        txt = str(raw or "").strip()
        if not txt:
            return
        _add(loc_terms, txt, min_len=3)
        parts = [p.strip() for p in re.split(r"\s*(?:➔|->|✖)\s*", txt) if p.strip()]
        if parts:
            _add(loc_terms, parts[-1], min_len=3)

    if loc_hidden:
        _add(id_tokens, climax_sg.get("node_id") or climax.get("node_id"), min_len=3)
        _add_loc(climax.get("location"))
        _add_loc(climax.get("target_location"))
        for k in ("location_name", "node_label", "location"):
            _add_loc(climax_sg.get(k))
        for unk in (sg.get("unknowns") or ()):
            if isinstance(unk, Mapping) and (chapter_stable or not unk.get("resolved")) and str(unk.get("kind") or "") in ("unknown_location", "locked_access"):
                tv = unk.get("truth_value") if isinstance(unk.get("truth_value"), Mapping) else {}
                _add(id_tokens, tv.get("node_id"), min_len=3)
                _add_loc(tv.get("location_display"))

    if culprit_hidden:
        _add(id_tokens, climax_sg.get("culprit_npc_id"), min_len=3)
        for cand in (
            climax_sg.get("culprit_name"),
            climax_sg.get("culprit_label"),
            climax.get("true_culprit"),
            climax.get("target_npc"),
            dos.get("target_npc"),
        ):
            nm = str(cand or "").strip()
            if nm and nm.lower() not in ("adversary", "unknown", "none"):
                _add(culprit_terms, nm, min_len=2)
        cb = dos.get("cast_bindings") if isinstance(dos.get("cast_bindings"), Mapping) else {}
        if isinstance(cb.get("target"), Mapping):
            _add(culprit_terms, cb["target"].get("name"), min_len=2)
        for unk in (sg.get("unknowns") or ()):
            if isinstance(unk, Mapping) and (chapter_stable or not unk.get("resolved")) and str(unk.get("kind") or "") == "unknown_identity":
                tv = unk.get("truth_value") if isinstance(unk.get("truth_value"), Mapping) else {}
                _add(id_tokens, tv.get("npc_id"), min_len=3)
                _add_loc_noop = tv.get("npc_name")
                _add(culprit_terms, _add_loc_noop, min_len=2)

    id_tokens.sort(key=len, reverse=True)
    loc_terms.sort(key=len, reverse=True)
    culprit_terms.sort(key=len, reverse=True)
    return (loc_hidden or culprit_hidden), loc_hidden, culprit_hidden, id_tokens, loc_terms, culprit_terms


def _redact_story_secrets(
    text: str,
    *,
    id_tokens: Sequence[str] = (),
    loc_terms: Sequence[str] = (),
    culprit_terms: Sequence[str] = (),
) -> str:
    out = str(text or "")
    for tok in id_tokens:
        if tok:
            out = re.compile(re.escape(tok), re.IGNORECASE).sub("", out)
    if loc_terms:
        out = _redact_terms(out, loc_terms, "an unknown location")
    if culprit_terms:
        out = _redact_terms(out, culprit_terms, "the hidden figure")
    return re.sub(r"\s{2,}", " ", out).strip(" -;,|")


def _clamp_words(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]).rstrip(",;:") + "…"


def _match_tone_token(raw_key: str) -> ToneBucket | None:
    tok = str(raw_key or "").strip().lower()
    if not tok:
        return None
    # Check anomalous before cozy so `anomalous_high_school` resolves to "anomalous".
    if any(k in tok for k in _ANOMALOUS_TOKENS):
        return "anomalous"
    if any(k in tok for k in _DARK_TOKENS):
        return "dark"
    if any(k in tok for k in _SCIFI_TOKENS):
        return "scifi"
    if any(k in tok for k in _COZY_TOKENS):
        return "cozy"
    if "fantasy" in tok or "isekai" in tok or "medieval" in tok or "adventure" in tok:
        return "fantasy"
    return None


def resolve_genre_tone_bucket(
    scenario_key: str,
    custom_tags: Sequence[str] | None = None,
) -> ToneBucket:
    """Map a preset scenario key (or custom primary tag) to one of 5 qualitative tone buckets."""
    scen = str(scenario_key or "").strip().lower()
    if scen == "custom" or scen.startswith("custom_") or scen.startswith("custom:"):
        if custom_tags:
            for tag in custom_tags:
                matched = _match_tone_token(str(tag or ""))
                if matched is not None:
                    return matched
            return "fantasy"
        matched_custom = _match_tone_token(scen)
        return matched_custom if matched_custom is not None else "fantasy"
    matched = _match_tone_token(scen)
    return matched if matched is not None else "fantasy"


def get_prologue_horizon_text(
    scenario_key: str,
    *,
    lang: str = "en",
    custom_tags: Sequence[str] | None = None,
) -> str:
    """Return localized veiled Prologue opening-horizon text without leaking end goals."""
    eff_lang = normalize_quest_locale(lang)
    bucket = resolve_genre_tone_bucket(scenario_key, custom_tags)
    table = _PROLOGUE_HORIZON_TEXTS.get(eff_lang, _PROLOGUE_HORIZON_TEXTS["en"])
    return table.get(bucket, table["fantasy"])


def _extract_session_custom_tags(session: Mapping[str, Any] | None) -> list[str]:
    raw = _get_session_field(session, "custom_tags")
    if isinstance(raw, (list, tuple)):
        return [str(t) for t in raw if str(t or "").strip()]
    if isinstance(raw, str) and raw.strip():
        return [p.strip() for p in raw.split(",") if p.strip()]
    return []


def _extract_localized_text(val: Any, lang: str = "en") -> str:
    """Resolve a localized dict (`{lang: text, 'en': text}`) or plain string to text."""
    if isinstance(val, Mapping):
        for key in (lang, "en"):
            candidate = val.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        for candidate in val.values():
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        return ""
    if val is None:
        return ""
    return str(val).strip()


def _get_mastermind_profile(spine: Mapping[str, Any] | None) -> Mapping[str, Any]:
    """Read mastermind_profile from top-level CampaignSpine (with hidden_bible fallback)."""
    if not isinstance(spine, Mapping):
        return {}
    top = spine.get("mastermind_profile")
    if isinstance(top, Mapping) and top:
        return top
    hidden = spine.get("hidden_bible")
    if isinstance(hidden, Mapping) and isinstance(hidden.get("mastermind_profile"), Mapping):
        return hidden["mastermind_profile"]
    return {}


def _extract_secret_firewall_terms(
    session: Mapping[str, Any],
    spine: Mapping[str, Any] | None,
    active_dossier: Mapping[str, Any] | None,
) -> tuple[bool, list[str]]:
    dos = active_dossier if isinstance(active_dossier, Mapping) else {}
    climax = dos.get("climax_spec") if isinstance(dos.get("climax_spec"), Mapping) else {}
    if _is_v2_dossier(dos):
        secret_active, _loc_h, _culp_h, id_toks, loc_terms, culprit_terms = _extract_v2_firewall_buckets(dos)
        terms = list(id_toks) + list(loc_terms) + list(culprit_terms)
    else:
        gate_mode = str(climax.get("gate_type") or climax.get("gate_mode") or "").strip().lower()
        is_unlocked = bool(climax.get("is_unlocked") or climax.get("climax_unlocked"))
        secret_active = gate_mode == "secret" and not is_unlocked

        terms = []
        if secret_active:
            for candidate in (
                climax.get("true_culprit"),
                climax.get("target_npc"),
                dos.get("target_npc"),
            ):
                nm = str(candidate or "").strip()
                if nm and nm.lower() not in ("adversary", "unknown", "none"):
                    terms.append(nm)
            twist = dos.get("twist_spec") if isinstance(dos.get("twist_spec"), Mapping) else {}
            for tk in ("true_culprit", "culprit", "name"):
                t_nm = str(twist.get(tk) or "").strip()
                if t_nm:
                    terms.append(t_nm)

    chapter = int(_get_session_field(session, "current_chapter", 1) or 1)
    is_pro = str(_get_session_field(session, "campaign_phase", "")).lower() == "prologue"
    hidden = spine.get("hidden_bible") if isinstance(spine, Mapping) and isinstance(spine.get("hidden_bible"), Mapping) else {}
    mastermind = _get_mastermind_profile(spine)
    if secret_active or chapter < 9 or is_pro:
        for mm_candidate in (mastermind.get("name"), hidden.get("mastermind_name")):
            mm_name = str(mm_candidate or "").strip()
            if mm_name:
                terms.append(mm_name)

    dedup: list[str] = []
    seen: set[str] = set()
    for t in terms:
        low = t.lower()
        if low not in seen:
            seen.add(low)
            dedup.append(t)
    return secret_active, dedup


def _extract_veiled_goal_terms(session: Mapping[str, Any]) -> list[str]:
    terms: list[str] = []
    goals = _get_session_field(session, "campaign_end_goals")
    if isinstance(goals, (list, tuple)):
        for g in goals:
            if isinstance(g, Mapping):
                for gk in ("title", "name", "label", "summary"):
                    val = str(g.get(gk) or "").strip()
                    if len(val) >= 4:
                        terms.append(val)
            elif isinstance(g, str) and len(g.strip()) >= 4:
                terms.append(g.strip())
    return terms


def _resolve_chapter_role_label(
    session: Mapping[str, Any],
    spine: Mapping[str, Any] | None,
    active_dossier: Mapping[str, Any] | None,
) -> str:
    phase = str(_get_session_field(session, "campaign_phase", "chapter_active") or "chapter_active").strip().lower()
    if phase == "prologue" or is_prologue_quest(active_dossier):
        return "Prologue — First Spark"
    if phase == "chapter_aftermath":
        bridge = _get_session_field(session, "chapter_bridge")
        if isinstance(bridge, Mapping) and bridge.get("outcome_kind") == "fallen_world":
            return "Aftermath Interlude — Fallen World Fallout"
        return "Aftermath Interlude — Recent Fallout"
    chapter = int(_get_session_field(session, "current_chapter", 1) or 1)
    if chapter >= 11:
        return "Playable Epilogue"
    if chapter == 10:
        return "Grand Finale"
    if chapter == 9:
        return "Pre-Climax"
    ch_bp: Mapping[str, Any] = {}
    if isinstance(spine, Mapping) and isinstance(spine.get("chapters_blueprint"), Mapping):
        raw_bp = spine["chapters_blueprint"].get(str(chapter))
        if isinstance(raw_bp, Mapping):
            ch_bp = raw_bp
    climax = (active_dossier or {}).get("climax_spec") if isinstance(active_dossier, Mapping) else {}
    if bool(ch_bp.get("is_peak")) or (isinstance(climax, Mapping) and bool(climax.get("is_peak"))):
        return "Peak Turning Point"
    return "Rising Buildup"


def build_gm_story_brief(
    session: Mapping[str, Any],
    *,
    spine: Mapping[str, Any] | None = None,
    active_dossier: Mapping[str, Any] | None = None,
) -> str:
    """Build the chapter-stable Z1b `[GM STORY BRIEF]` block (<= 160 words, zero stats, spoiler-safe)."""
    sess = session if isinstance(session, Mapping) else {}
    scen_key = str(_get_session_field(sess, "scenario", "fantasy") or "fantasy")
    lang = normalize_quest_locale(_get_session_field(sess, "narration_language") or _get_session_field(sess, "language") or "en")
    custom_tags = _extract_session_custom_tags(sess)
    tone_bucket = resolve_genre_tone_bucket(scen_key, custom_tags)

    phase = str(_get_session_field(sess, "campaign_phase", "chapter_active") or "chapter_active").strip().lower()
    is_prologue = phase == "prologue" or is_prologue_quest(active_dossier)
    goals_veiled = is_prologue or bool(_get_session_field(sess, "campaign_end_goals_veiled", False))

    is_v2 = _is_v2_dossier(active_dossier)
    v2_loc_hidden = False
    v2_culp_hidden = False
    v2_id_tokens: list[str] = []
    v2_loc_terms: list[str] = []
    v2_culp_terms: list[str] = []
    if is_v2:
        # Keep Z1b chapter-invariant for KV-cache prefix stability: live revealed facts stay in Z3.
        secret_active, v2_loc_hidden, v2_culp_hidden, v2_id_tokens, v2_loc_terms, v2_culp_terms = _extract_v2_firewall_buckets(
            active_dossier, chapter_stable=True
        )
        _, all_fw_terms = _extract_secret_firewall_terms(sess, spine, active_dossier)
        # Merge mastermind/non-v2 terms into culprit redactions without duplicating location/id tokens.
        existing_low = {t.lower() for t in (*v2_id_tokens, *v2_loc_terms, *v2_culp_terms)}
        for extra_t in all_fw_terms:
            if extra_t.lower() not in existing_low:
                v2_culp_terms.append(extra_t)
                existing_low.add(extra_t.lower())
        secret_terms = []
    else:
        secret_active, secret_terms = _extract_secret_firewall_terms(sess, spine, active_dossier)
    veiled_goal_terms = _extract_veiled_goal_terms(sess) if goals_veiled else []

    def _clean(raw: Any) -> str:
        txt = _scrub_story_prose(raw)
        if is_v2:
            txt = _redact_story_secrets(
                txt,
                id_tokens=v2_id_tokens,
                loc_terms=v2_loc_terms,
                culprit_terms=v2_culp_terms,
            )
        elif secret_terms:
            txt = _redact_terms(txt, secret_terms, "the hidden figure")
        if veiled_goal_terms:
            txt = _redact_terms(txt, veiled_goal_terms, "the deeper thread ahead")
        return txt

    role_label = _resolve_chapter_role_label(sess, spine, active_dossier)
    lines: list[str] = ["[GM STORY BRIEF]", f"Arc Phase: {role_label}"]

    if is_prologue:
        horizon = _clean(get_prologue_horizon_text(scen_key, lang=lang, custom_tags=custom_tags))
        lines.append(f"Opening Horizon: {horizon}")
    else:
        hidden = spine.get("hidden_bible") if isinstance(spine, Mapping) and isinstance(spine.get("hidden_bible"), Mapping) else {}
        crisis = hidden.get("crisis") if isinstance(hidden.get("crisis"), Mapping) else {}
        crisis_title = _clean(_extract_localized_text(crisis.get("title"), lang))
        crisis_omen = _clean(_extract_localized_text(crisis.get("omen"), lang))
        if crisis_title or crisis_omen:
            premise_parts = [p for p in (crisis_title, crisis_omen) if p]
            lines.append(f"Arc Premise: {_clamp_words(' — '.join(premise_parts), 34)}")
        mastermind = _get_mastermind_profile(spine)
        mm_role = _clean(mastermind.get("role") or mastermind.get("archetype") or "").replace("_", " ")
        if mm_role:
            lines.append(f"Shadow Behind Events: {mm_role} working beneath the surface.")

    dos = active_dossier if isinstance(active_dossier, Mapping) else {}
    climax = dos.get("climax_spec") if isinstance(dos.get("climax_spec"), Mapping) else {}
    dq_raw = str(climax.get("chapter_dramatic_question") or "").strip()
    if dq_raw:
        dq_clean = _clean(dq_raw)
        if veiled_goal_terms and any(vt.lower() in dq_raw.lower() for vt in veiled_goal_terms):
            dq_clean = ""
        if dq_clean:
            lines.append(f"Dramatic Question: {_clamp_words(dq_clean, 24)}")
    elif not is_prologue:
        sg = climax.get("situation_graph") if is_v2 and isinstance(climax.get("situation_graph"), Mapping) else {}
        main_obj = _clean(sg.get("goal_summary") or climax.get("main_objective_text") or "")
        if main_obj:
            lines.append(f"Dramatic Question: What will it cost to resolve {_clamp_words(main_obj, 18)}?")

    lines.append(_TONE_NOTES.get(tone_bucket, _TONE_NOTES["fantasy"]))
    if secret_active:
        if is_v2 and v2_loc_hidden and v2_culp_hidden:
            firewall_line = (
                "Spoiler Firewall: Do NOT reveal or confirm the hidden culprit or secret destination in prose/dialogue; "
                "use pattern clues, suspicion, and dramatic irony only."
            )
        elif is_v2 and v2_loc_hidden and not v2_culp_hidden:
            firewall_line = (
                "Spoiler Firewall: Do NOT reveal or confirm the hidden destination in prose/dialogue; "
                "use leads, suspicion, and dramatic irony only."
            )
        else:
            firewall_line = (
                "Spoiler Firewall: Do NOT reveal or confirm the hidden culprit's name or twist in prose/dialogue; "
                "use pattern clues, suspicion, and dramatic irony only."
            )
    else:
        firewall_line = ""
    if firewall_line:
        lines.append(firewall_line)

    assembled = "\n".join(lines)
    if len(assembled.split()) <= _MAX_BRIEF_WORDS:
        return assembled

    # Enforce hard word cap while always preserving the header and Spoiler Firewall line.
    reserved_words = len(firewall_line.split()) if firewall_line else 0
    budget = max(20, _MAX_BRIEF_WORDS - reserved_words)
    body_lines = [ln for ln in lines if ln != firewall_line]
    kept: list[str] = []
    used = 0
    for ln in body_lines:
        wc = len(ln.split())
        if used + wc <= budget:
            kept.append(ln)
            used += wc
        else:
            rem = budget - used
            if rem >= 4:
                kept.append(_clamp_words(ln, rem))
            break
    if firewall_line:
        kept.append(firewall_line)
    return "\n".join(kept)


def _has_alive_enemies(session: Mapping[str, Any]) -> bool:
    enemies = session.get("nearby_enemies")
    if not isinstance(enemies, (list, tuple)):
        return False
    for enemy in enemies:
        if isinstance(enemy, Mapping):
            hp = enemy.get("hp")
            if hp is not None:
                try:
                    if int(hp) <= 0:
                        continue
                except (TypeError, ValueError):
                    pass
            return True
        if isinstance(enemy, str) and enemy.strip().lower() not in ("", "none", "null", "[]"):
            return True
    return False


def _extract_physical_state(session: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if not isinstance(session, Mapping):
        return {}
    for key in ("_physical_state", "physical_state", "physical_state_json"):
        raw = _get_session_field(session, key)
        if isinstance(raw, Mapping) and raw:
            return raw
        if isinstance(raw, str) and raw.strip():
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, Mapping) and parsed:
                    return parsed
            except (TypeError, ValueError):
                continue
    return {}


def _is_intimate_or_aftercare_scene(session: Mapping[str, Any], actions: Sequence[Any] | None) -> bool:
    if bool(_get_session_field(session, "_in_active_erotic_dlg", False)):
        return True
    phys = _extract_physical_state(session)
    if phys:
        ic_str = str(phys.get("intimate_contact") or "").strip()
        if is_erotic_intimate_contact(ic_str) or "aftercare" in ic_str.lower():
            return True

    for act in (actions or ()):
        if isinstance(act, Mapping):
            if act.get("is_nsfw") or act.get("is_desire_room_choice") or act.get("is_combat_sim_choice"):
                return True
            intent = str(act.get("intent") or "").strip().lower()
            sub_intent = str(act.get("sub_intent") or "").strip().lower()
            if intent in ("intimate_act", "debug_desire_room", "debug_combat_sim"):
                return True
            if sub_intent in _INTIMATE_SUB_INTENTS:
                return True
    return False


def _action_has_quest_keyword(actions: Sequence[Any] | None) -> bool:
    for act in (actions or ()):
        lbl = str(act.get("label") or "") if isinstance(act, Mapping) else str(act or "")
        low = lbl.lower()
        if any(re.search(rf"\b{re.escape(kw)}\b", low) for kw in _QUEST_ACTION_KEYWORDS):
            return True
    return False


def _collect_dossier_locations_and_npcs(
    active_quest: Mapping[str, Any] | None,
    active_dossier: Mapping[str, Any] | None,
) -> tuple[set[str], set[str]]:
    loc_leaves: set[str] = set()
    npc_names: set[str] = set()

    def _add_loc(raw: Any) -> None:
        leaf = get_clean_leaf_location(str(raw or ""), default="").strip().lower()
        if leaf:
            loc_leaves.add(leaf)

    def _add_npc(raw: Any) -> None:
        nm = str(raw or "").strip().lower()
        if nm and nm not in ("none", "unknown", "player", "adversary"):
            npc_names.add(nm)

    if isinstance(active_dossier, Mapping):
        _add_npc(active_dossier.get("target_npc"))
        _add_npc(active_dossier.get("informant_npc"))
        cast = active_dossier.get("cast_bindings")
        if isinstance(cast, Mapping):
            for entry in cast.values():
                if isinstance(entry, Mapping):
                    _add_npc(entry.get("name"))
        climax = active_dossier.get("climax_spec")
        if isinstance(climax, Mapping):
            if _is_v2_dossier(active_dossier):
                sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
                climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
                loc_known = bool(climax_sg.get("is_location_known", False))
                culp_known = bool(climax_sg.get("is_culprit_known", False))
                if loc_known:
                    _add_loc(climax.get("location"))
                if culp_known:
                    _add_npc(climax.get("target_npc"))
                secret_nid = str(climax_sg.get("node_id") or climax.get("node_id") or "").strip()
                secret_npc_id = str(climax_sg.get("culprit_npc_id") or "").strip()
                for anc in (sg.get("anchors") or ()):
                    if isinstance(anc, Mapping) and str(anc.get("status") or "open").lower() in ("open", "active"):
                        if loc_known or str(anc.get("node_id") or "").strip() != secret_nid:
                            _add_loc(anc.get("location"))
                        if culp_known or str(anc.get("npc_id") or "").strip() != secret_npc_id:
                            _add_npc(anc.get("npc_name"))
            else:
                if climax.get("is_unlocked") or climax.get("climax_unlocked"):
                    _add_loc(climax.get("location"))
                    _add_npc(climax.get("target_npc"))
                for st in (climax.get("main_stages") or ()):
                    if not isinstance(st, Mapping):
                        continue
                    if str(st.get("status") or "").lower() == "active":
                        _add_loc(st.get("target_location"))
                        _add_npc(st.get("target_npc"))
                        for src in (st.get("clue_sources") or ()):
                            if isinstance(src, Mapping) and str(src.get("status") or "open").lower() == "open":
                                _add_loc(src.get("location"))
                                _add_npc(src.get("npc_name"))

    if isinstance(active_quest, Mapping):
        _add_loc(active_quest.get("target_location"))
        _add_npc(active_quest.get("target_npc"))
        for wp in (active_quest.get("waypoints") or ()):
            if isinstance(wp, Mapping) and not wp.get("completed"):
                _add_loc(wp.get("target_location"))
                _add_npc(wp.get("target_npc"))

    return loc_leaves, npc_names


def resolve_story_director_scene_gate(
    session: Mapping[str, Any],
    actions: Sequence[Any] | None = None,
    *,
    active_quest: Mapping[str, Any] | None = None,
    active_dossier: Mapping[str, Any] | None = None,
    in_combat: bool = False,
) -> SceneGate:
    """Gate Story Director prompt density based on active scene mode."""
    sess = session if isinstance(session, Mapping) else {}
    sess_dict = sess if isinstance(sess, dict) else dict(sess)
    if is_session_in_desire_room(sess_dict) or is_session_in_combat_sim(sess_dict):
        return "suppressed"
    if _is_intimate_or_aftercare_scene(sess, actions):
        return "suppressed"

    if in_combat or bool(_get_session_field(sess, "is_in_combat", False)) or bool(_get_session_field(sess, "in_combat", False)) or _has_alive_enemies(sess):
        return "full"

    phase = str(_get_session_field(sess, "campaign_phase", "chapter_active") or "chapter_active").strip().lower()
    if phase == "chapter_aftermath":
        return "full"

    climax = active_dossier.get("climax_spec") if isinstance(active_dossier, Mapping) and isinstance(active_dossier.get("climax_spec"), Mapping) else {}
    if bool(climax.get("is_unlocked") or climax.get("climax_unlocked")):
        return "full"
    if _is_v2_dossier(active_dossier):
        sg_gate = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
        climax_sg_gate = sg_gate.get("climax") if isinstance(sg_gate.get("climax"), Mapping) else {}
        if bool(climax_sg_gate.get("is_location_known") and climax_sg_gate.get("is_culprit_known")):
            return "full"
        c_oid = str(climax_sg_gate.get("objective_id") or "").strip()
        if c_oid:
            for obj_g in (sg_gate.get("objectives") or ()):
                if (
                    isinstance(obj_g, Mapping)
                    and str(obj_g.get("obj_id") or obj_g.get("objective_id") or "").strip() == c_oid
                    and str(obj_g.get("status") or "").strip().lower() in ("open", "active")
                ):
                    return "full"
    for st in (climax.get("main_stages") or ()):
        if isinstance(st, Mapping) and st.get("is_climax_stage") and str(st.get("status") or "").lower() == "active":
            return "full"

    for act in (actions or ()):
        if not isinstance(act, Mapping):
            continue
        ctype = str(act.get("contract_type") or "").strip().lower()
        if (
            act.get("is_quest_action")
            or act.get("is_climax_action")
            or str(act.get("quest_id") or "").strip()
            or str(act.get("targets_quest_id") or "").strip()
            or ctype.startswith("chapter_bridge_")
        ):
            return "full"
        intent = str(act.get("intent") or "").strip().lower()
        sub_intent = str(act.get("sub_intent") or "").strip().lower()
        if intent in ("investigate_clue", "area_scout", "inspect_board") or sub_intent in ("deduce_clues", "present_proof"):
            return "full"

    loc_leaves, npc_names = _collect_dossier_locations_and_npcs(active_quest, active_dossier)
    curr_leaf = get_clean_leaf_location(str(_get_session_field(sess, "current_location", "") or ""), default="").strip().lower()
    if curr_leaf and curr_leaf in loc_leaves:
        return "full"

    raw_partners = _get_session_field(sess, "dialogue_partners")
    partner_names: set[str] = set()
    if isinstance(raw_partners, (list, tuple)):
        partner_names.update(str(p).strip().lower() for p in raw_partners if str(p or "").strip())
    single_partner = str(_get_session_field(sess, "dialogue_partner", "") or "").strip().lower()
    if single_partner:
        partner_names.add(single_partner)
    for act in (actions or ()):
        if isinstance(act, Mapping):
            tnpc = str(act.get("target_npc") or "").strip().lower()
            if tnpc:
                partner_names.add(tnpc)
    if partner_names and (partner_names & npc_names):
        return "full"

    return "subtle"


def compute_tension_register(
    session: Mapping[str, Any],
    *,
    active_dossier: Mapping[str, Any] | None = None,
    pre_turn_quest_res: Mapping[str, Any] | None = None,
) -> TensionRegister:
    """Compute one of 4 qualitative dramatic tension registers (zero numeric outputs)."""
    sess = session if isinstance(session, Mapping) else {}
    dos = active_dossier if isinstance(active_dossier, Mapping) else {}
    climax = dos.get("climax_spec") if isinstance(dos.get("climax_spec"), Mapping) else {}
    pre = pre_turn_quest_res if isinstance(pre_turn_quest_res, Mapping) else {}

    phase = str(_get_session_field(sess, "campaign_phase", "chapter_active") or "chapter_active").strip().lower()
    if phase == "prologue" or is_prologue_quest(dos):
        return "Opening Thread"

    chapter = int(_get_session_field(sess, "current_chapter", 1) or 1)
    if _is_v2_dossier(dos):
        sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
        climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
        climax_obj_id = str(climax_sg.get("objective_id") or "").strip()
        completed_count = 0
        climax_obj_active = False
        for obj in (sg.get("objectives") or ()):
            if not isinstance(obj, Mapping):
                continue
            o_id = str(obj.get("obj_id") or obj.get("objective_id") or "").strip()
            o_stat = str(obj.get("status") or "").strip().lower()
            if o_stat in ("completed", "done", "bypassed"):
                completed_count += 1
            elif climax_obj_id and o_id == climax_obj_id and o_stat in ("open", "active"):
                climax_obj_active = True
        for anc in (sg.get("anchors") or ()):
            if isinstance(anc, Mapping) and str(anc.get("status") or "").strip().lower() in ("claimed", "completed", "done"):
                completed_count += 1
        staged_v2 = pre.get("staged_advances")
        if staged_v2:
            completed_count += 1
        if pre.get("completed_sub_quests"):
            completed_count += len(pre.get("completed_sub_quests") or ())
        climax_ready = bool(
            climax.get("is_unlocked")
            or climax.get("climax_unlocked")
            or pre.get("climax_unlocked")
            or (climax_sg.get("is_location_known") and climax_sg.get("is_culprit_known"))
            or climax_sg.get("sequence_broken")
            or climax_obj_active
            or chapter == 10
        )
        if climax_ready:
            return "Convergence Point"
        heat = sg.get("heat") if isinstance(sg.get("heat"), Mapping) else {}
        heat_enabled = bool(heat.get("enabled")) and not bool(heat.get("paused"))
        heat_filled = int(heat.get("filled") or 0)
        is_peak_v2 = bool(climax.get("is_peak") or _get_session_field(sess, "is_peak_chapter", False))
        if (heat_enabled and heat_filled >= 2) or (is_peak_v2 and completed_count >= 1):
            return "Opposition Closing In"
        if completed_count >= 1 or chapter >= 3:
            return "Deepening Web"
        return "Opening Thread"

    main_stages = [s for s in (climax.get("main_stages") or ()) if isinstance(s, Mapping)]
    completed_indices: set[int] = set()
    climax_stage_active = False
    for idx, st in enumerate(main_stages, 1):
        st_idx = int(st.get("stage_index") or idx)
        status = str(st.get("status") or "").strip().lower()
        if st.get("completed") or status in ("completed", "bypassed"):
            completed_indices.add(st_idx)
        elif st.get("is_climax_stage") and status == "active":
            climax_stage_active = True

    for item in (pre.get("completed_sub_quests") or ()):
        if isinstance(item, Mapping):
            s_idx = int(item.get("stage_index") or item.get("sub_obj_id") or 0)
            if s_idx > 0:
                completed_indices.add(s_idx)
        elif isinstance(item, int) and item > 0:
            completed_indices.add(item)

    staged = pre.get("staged_advances")
    if isinstance(staged, Mapping) and staged:
        completed_indices.add(len(completed_indices) + 1)
    elif isinstance(staged, (list, tuple)) and staged:
        completed_indices.add(len(completed_indices) + 1)

    climax_unlocked = bool(climax.get("is_unlocked") or climax.get("climax_unlocked") or pre.get("climax_unlocked"))
    if climax_unlocked or climax_stage_active or chapter == 10:
        return "Convergence Point"

    alert_level = int(climax.get("alert_level") or dos.get("alert_level") or _get_session_field(sess, "alert_level", 0) or 0)
    max_alert = int(dos.get("max_alert") or climax.get("max_alert") or climax.get("max_alert_level") or 3)
    tc = climax.get("threat_clock") if isinstance(climax.get("threat_clock"), Mapping) else {}
    tc_enabled = bool(tc.get("enabled")) and not bool(tc.get("paused"))
    tc_filled = int(tc.get("filled") or 0)
    is_peak = bool(climax.get("is_peak") or _get_session_field(sess, "is_peak_chapter", False))

    if alert_level >= max(2, max_alert // 2) or (tc_enabled and tc_filled >= 2) or (is_peak and len(completed_indices) >= 1):
        return "Opposition Closing In"

    if len(completed_indices) >= 1 or chapter >= 3:
        return "Deepening Web"

    return "Opening Thread"


def build_chapter_story_thread(
    session: Mapping[str, Any],
    active_dossier: Mapping[str, Any] | None,
    *,
    pre_turn_quest_res: Mapping[str, Any] | None = None,
    gate: str = "full",
) -> str:
    """Build Z3 `[CHAPTER STORY THREAD]` merging persisted stages with in-memory pre-turn results."""
    if gate == "suppressed":
        return ""
    dos = active_dossier if isinstance(active_dossier, Mapping) else {}
    pre = pre_turn_quest_res if isinstance(pre_turn_quest_res, Mapping) else {}
    climax = dos.get("climax_spec") if isinstance(dos.get("climax_spec"), Mapping) else {}

    is_v2 = _is_v2_dossier(dos)
    if is_v2:
        _sec_act, _lh, _ch, v2_id_tokens, v2_loc_terms, v2_culp_terms = _extract_v2_firewall_buckets(dos)
        _, all_fw_terms = _extract_secret_firewall_terms(session if isinstance(session, Mapping) else {}, None, dos)
        existing_low = {t.lower() for t in (*v2_id_tokens, *v2_loc_terms, *v2_culp_terms)}
        for extra_t in all_fw_terms:
            if extra_t.lower() not in existing_low:
                v2_culp_terms.append(extra_t)
                existing_low.add(extra_t.lower())

        def _clean(raw: Any) -> str:
            txt = _scrub_story_prose(raw)
            return _redact_story_secrets(
                txt,
                id_tokens=v2_id_tokens,
                loc_terms=v2_loc_terms,
                culprit_terms=v2_culp_terms,
            )
    else:
        _, secret_terms = _extract_secret_firewall_terms(session if isinstance(session, Mapping) else {}, None, dos)

        def _clean(raw: Any) -> str:
            txt = _scrub_story_prose(raw)
            return _redact_terms(txt, secret_terms, "the hidden figure") if secret_terms else txt

    established: list[str] = []
    seen_low: set[str] = set()

    def _add_fact(raw: Any) -> None:
        cleaned = _clean(raw)
        if not cleaned:
            return
        low = cleaned.lower()
        if low not in seen_low:
            seen_low.add(low)
            established.append(cleaned)

    active_stage_label = ""
    heat_pressure_note = ""
    if is_v2:
        sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
        climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
        climax_unlocked = bool(climax_sg.get("is_location_known") and climax_sg.get("is_culprit_known"))
        climax_oid = str(climax_sg.get("objective_id") or "").strip()
        for obj in (sg.get("objectives") or ()):
            if not isinstance(obj, Mapping):
                continue
            oid = str(obj.get("obj_id") or obj.get("objective_id") or "").strip()
            o_stat = str(obj.get("status") or "").strip().lower()
            if o_stat in ("completed", "done", "bypassed"):
                _add_fact(obj.get("label"))
            elif o_stat in ("open", "active") and not active_stage_label:
                if climax_oid and oid == climax_oid and not climax_unlocked:
                    continue
                active_stage_label = _clean(obj.get("label") or "")
        for anc in (sg.get("anchors") or ()):
            if isinstance(anc, Mapping) and str(anc.get("status") or "").strip().lower() in ("claimed", "completed", "done"):
                _add_fact(anc.get("reveal_fact") or anc.get("label"))
        heat = sg.get("heat") if isinstance(sg.get("heat"), Mapping) else {}
        if bool(heat.get("enabled")) and not bool(heat.get("paused")):
            h_filled = int(heat.get("filled") or 0)
            if h_filled >= 6:
                heat_pressure_note = "Opposition forces are actively moving on the trail."
            elif h_filled >= 4:
                heat_pressure_note = "Scrutiny has tightened and local contacts grow guarded."
            elif h_filled >= 2:
                heat_pressure_note = "Watchful eyes have begun noticing recent moves."
    else:
        main_stages = [s for s in (climax.get("main_stages") or ()) if isinstance(s, Mapping)]
        for st in main_stages:
            status = str(st.get("status") or "").strip().lower()
            if st.get("completed") or status in ("completed", "bypassed"):
                bc = st.get("beat_contract") if isinstance(st.get("beat_contract"), Mapping) else {}
                kc = st.get("key_clue") if isinstance(st.get("key_clue"), Mapping) else {}
                fact = bc.get("reveal") or kc.get("lead_text") or st.get("stage_label") or st.get("label")
                _add_fact(fact)
            elif status == "active" and not active_stage_label:
                active_stage_label = _clean(st.get("stage_label") or st.get("label") or "")

    # Merge in-memory pre-turn dry-run results (immune to persist_db=False rollback).
    staged = pre.get("staged_advances")
    staged_items: Sequence[Any]
    if isinstance(staged, Mapping):
        staged_items = list(staged.values())
    elif isinstance(staged, (list, tuple)):
        staged_items = staged
    else:
        staged_items = ()
    for adv in staged_items:
        if isinstance(adv, Mapping):
            _add_fact(adv.get("reveal") or adv.get("key_clue_lead") or adv.get("stage_label") or adv.get("summary"))
        elif isinstance(adv, str):
            _add_fact(adv)

    for c_sub in (pre.get("completed_sub_quests") or ()):
        if isinstance(c_sub, Mapping):
            _add_fact(c_sub.get("reveal") or c_sub.get("text") or c_sub.get("label"))

    preview_kc = pre.get("preview_key_clue")
    if isinstance(preview_kc, Mapping):
        _add_fact(preview_kc.get("lead_text") or preview_kc.get("title"))
    elif isinstance(preview_kc, (list, tuple)):
        for kc_item in preview_kc:
            if isinstance(kc_item, Mapping):
                _add_fact(kc_item.get("lead_text") or kc_item.get("title"))

    sg_goal = (
        climax["situation_graph"].get("goal_summary")
        if is_v2 and isinstance(climax.get("situation_graph"), Mapping)
        else ""
    )
    main_obj = _clean(sg_goal or climax.get("main_objective_text") or dos.get("objective") or "")
    teaser = _clean(climax.get("masked_climax_teaser") or "")

    if not established and not active_stage_label and not main_obj:
        return ""

    if gate == "subtle":
        lines = ["[CHAPTER STORY THREAD]"]
        if established:
            lines.append(f"- Latest Thread: {_clamp_words(established[-1], 20)}")
        elif active_stage_label:
            lines.append(f"- Background Thread: {_clamp_words(active_stage_label, 20)}")
        return "\n".join(lines)

    lines = ["[CHAPTER STORY THREAD]"]
    if established:
        lines.append("Established So Far:")
        for fact in established[-4:]:
            lines.append(f"- {fact}")
    if active_stage_label or main_obj or teaser:
        target_link = main_obj or teaser
        if active_stage_label and target_link:
            bridge_line = f"Tracing '{active_stage_label}' directly advances '{target_link}'"
        elif active_stage_label:
            bridge_line = f"Active thread: {active_stage_label}"
        else:
            bridge_line = f"Current aim: {target_link}"
        if teaser and teaser.lower() not in bridge_line.lower():
            bridge_line = f"{bridge_line} before {teaser}"
        lines.append(f"Why This Stage Matters Now: {bridge_line}.")
    if heat_pressure_note:
        lines.append(f"Opposition Pressure: {heat_pressure_note}")
    return "\n".join(lines)


def build_dramatic_tension_dial(
    session: Mapping[str, Any],
    *,
    active_dossier: Mapping[str, Any] | None = None,
    pre_turn_quest_res: Mapping[str, Any] | None = None,
    gate: str = "full",
    actions: Sequence[Any] | None = None,
) -> str:
    """Build qualitative Z3 `[DRAMATIC TENSION DIAL]` respecting scene-mode suppression."""
    if gate == "suppressed":
        return ""
    sess = session if isinstance(session, Mapping) else {}
    dos = active_dossier if isinstance(active_dossier, Mapping) else {}
    climax = dos.get("climax_spec") if isinstance(dos.get("climax_spec"), Mapping) else {}
    register = compute_tension_register(sess, active_dossier=dos, pre_turn_quest_res=pre_turn_quest_res)
    is_peak = bool(climax.get("is_peak") or _get_session_field(sess, "is_peak_chapter", False))

    if gate == "subtle" and register != "Convergence Point" and not is_peak and not _action_has_quest_keyword(actions):
        return ""

    scen_key = str(_get_session_field(sess, "scenario", "fantasy") or "fantasy")
    bucket = resolve_genre_tone_bucket(scen_key, _extract_session_custom_tags(sess))
    cadence = _TENSION_CADENCE_BY_TONE.get(bucket, _TENSION_CADENCE_BY_TONE["fantasy"])[register]
    return f"[DRAMATIC TENSION DIAL — {register}]\n{cadence}"


def _norm_tone(tone_bucket: str) -> ToneBucket:
    return resolve_genre_tone_bucket(str(tone_bucket or "fantasy"))


def build_quest_beat_payoff_directive(
    *,
    quest_title: str,
    stage_label: str,
    reveal: str = "",
    handover: str = "",
    next_pointer: str = "",
    key_clue_lead: str = "",
    optional_effects: Sequence[str] = (),
    tone_bucket: str = "fantasy",
) -> str:
    """Build per-turn `[QUEST BEAT PAYOFF]` directive turning completed beats into causal drama."""
    bucket = _norm_tone(tone_bucket)
    q_title = _scrub_story_prose(quest_title)
    st_lbl = _scrub_story_prose(stage_label)
    lines = [
        "[QUEST BEAT PAYOFF]",
        f"Beat Resolved: {q_title} — {st_lbl}" if q_title and st_lbl else f"Beat Resolved: {q_title or st_lbl}",
    ]
    if reveal:
        lines.append(f"What Shifted / Reveal: {_scrub_story_prose(reveal)}")
    if key_clue_lead:
        lines.append(f"Key Discovery: {_scrub_story_prose(key_clue_lead)}")
    if handover:
        lines.append(f"Tangible Handover: {_scrub_story_prose(handover)}")
    clean_opts = [_scrub_story_prose(eff) for eff in (optional_effects or ()) if _scrub_story_prose(eff)]
    if clean_opts:
        lines.append(f"Optional Advantage Gained: {'; '.join(clean_opts)}")
    if next_pointer:
        lines.append(f"Forward Pull: {_scrub_story_prose(next_pointer)}")
    lines.append(
        "In `@@OUTCOME`, dramatize the exact shift/discovery above; in `@@NEXT`, land its ripple across NPCs and the story thread "
        f"({_TONE_NOTES.get(bucket, _TONE_NOTES['fantasy'])})"
    )
    return "\n".join(lines)


def build_quest_complication_payoff_directive(
    *,
    quest_title: str,
    complication_text: str,
    open_approaches: Sequence[str] = (),
    tone_bucket: str = "fantasy",
) -> str:
    """Build per-turn `[QUEST COMPLICATION PAYOFF]` directive for fail-forward quest checks."""
    bucket = _norm_tone(tone_bucket)
    q_title = _scrub_story_prose(quest_title)
    comp = _scrub_story_prose(complication_text)
    lines = [
        "[QUEST COMPLICATION PAYOFF]",
        f"Setback On: {q_title}" if q_title else "Setback On Active Thread",
        f"What Backfired: {comp or 'The first angle stirred resistance and raised stakes.'}",
    ]
    clean_apprs = [_scrub_story_prose(a) for a in (open_approaches or ()) if _scrub_story_prose(a)]
    if clean_apprs:
        lines.append(f"Open Angles Remaining: {'; '.join(clean_apprs)}")
    lines.append(
        "Fail forward cleanly in the active style—never stall on 'nothing happens'. "
        f"In `@@OUTCOME`, land the exact setback/cost; in `@@NEXT`, show the world/NPC ripple and hint at remaining angles "
        f"({_TONE_NOTES.get(bucket, _TONE_NOTES['fantasy'])})"
    )
    return "\n".join(lines)


def build_quest_closure_payoff_directive(
    *,
    quest_title: str,
    fate_summary: str,
    reward_note: str = "",
    fallout_hook: str = "",
    tone_bucket: str = "fantasy",
) -> str:
    """Build per-turn `[QUEST CLOSURE PAYOFF]` directive for concluding quests."""
    bucket = _norm_tone(tone_bucket)
    lines = [
        "[QUEST CLOSURE PAYOFF]",
        f"Quest Concluded: {_scrub_story_prose(quest_title)}",
        f"Resolution & Fate: {_scrub_story_prose(fate_summary) or 'The central conflict has been settled.'}",
    ]
    if reward_note:
        lines.append(f"Qualitative Outcome: {_scrub_story_prose(reward_note)}")
    if fallout_hook:
        lines.append(f"Lingering Ripple: {_scrub_story_prose(fallout_hook)}")
    lines.append(
        "In `@@OUTCOME`, land the decisive closure/fate; in `@@NEXT`, show the emotional weight, visible reaction, and lingering ripple; "
        f"keep reward framing purely qualitative ({_TONE_NOTES.get(bucket, _TONE_NOTES['fantasy'])})"
    )
    return "\n".join(lines)


def build_chapter_wrap_up_payoff_directive(
    *,
    chapter: int,
    quest_title: str,
    outcome_kind: str,
    fallout_summary: str,
    is_prologue: bool = False,
    tone_bucket: str = "fantasy",
) -> str:
    """Build per-turn `[CHAPTER WRAP-UP PAYOFF]` directive when a Prologue or Chapter concludes."""
    del chapter  # Keep output strictly free of raw numeric chapter counters.
    bucket = _norm_tone(tone_bucket)
    heading = "Prologue Concluded" if is_prologue else "Chapter Arc Concluded"
    norm_outcome = _scrub_story_prose(outcome_kind or "victory").replace("_", " ")
    lines = [
        "[CHAPTER WRAP-UP PAYOFF]",
        f"Milestone: {heading} — {_scrub_story_prose(quest_title)} ({norm_outcome})",
        f"Fallout: {_scrub_story_prose(fallout_summary) or 'Dust settles across the scene as the immediate crisis closes.'}",
        "Do NOT launch the next chapter's full mission deck yet. Give the player a resonant wrap-up beat "
        f"and room to breathe ({_TONE_NOTES.get(bucket, _TONE_NOTES['fantasy'])})",
    ]
    return "\n".join(lines)


def build_bounty_closure_payoff_directive(
    *,
    quest_title: str,
    client_name: str = "",
    client_present: bool = False,
    outcome_summary: str = "",
    tone_bucket: str = "fantasy",
) -> str:
    """Build per-turn `[BOUNTY CLOSURE PAYOFF]` directive for walk-back-free `in_field` bounties."""
    bucket = _norm_tone(tone_bucket)
    clean_client = _scrub_story_prose(client_name)
    lines = [
        "[BOUNTY CLOSURE PAYOFF]",
        f"Contract Completed: {_scrub_story_prose(quest_title)}",
        f"Outcome: {_scrub_story_prose(outcome_summary) or 'The contract objective is wrapped up cleanly.'}",
    ]
    if clean_client and client_present:
        lines.append(
            f"Client Reaction: {clean_client} is physically present right here—have them react directly in-scene to the finished job."
        )
    elif clean_client:
        lines.append(
            f"Remote Confirmation: {clean_client} is NOT physically present—do NOT spawn them in the room. "
            "Briefly note word/confirmation will reach them via remote message or courier."
        )
    else:
        lines.append("Briefly note the finished job settles cleanly and payout confirmation follows naturally.")
    lines.append(f"Keep reward language purely qualitative ({_TONE_NOTES.get(bucket, _TONE_NOTES['fantasy'])})")
    return "\n".join(lines)


def build_inciting_hook_directive(
    *,
    next_chapter: int,
    next_title: str,
    delivery_mode: DeliveryMode,
    fallout_summary: str = "",
    prologue_thread: str = "",
    hook_teaser: str = "",
    tone_bucket: str = "fantasy",
) -> str:
    """Build per-turn `[NEXT CHAPTER BUILD-UP & INCITING HOOK]` directive honoring anti-teleportation."""
    del next_chapter  # Keep output strictly free of raw numeric chapter counters.
    bucket = _norm_tone(tone_bucket)
    eff_mode: DeliveryMode = delivery_mode if delivery_mode in _DELIVERY_FRAMING else "comms"
    lines = [
        "[NEXT CHAPTER BUILD-UP & INCITING HOOK]",
        f"Opening Arc: {_scrub_story_prose(next_title)}",
    ]
    if fallout_summary:
        lines.append(f"Aftermath Carry-Over: {_scrub_story_prose(fallout_summary)}")
    if prologue_thread:
        lines.append(f"Prologue Thread Callback: {_scrub_story_prose(prologue_thread)}")
    if hook_teaser:
        lines.append(f"Inciting Hook: {_scrub_story_prose(hook_teaser)}")
    lines.append(_DELIVERY_FRAMING[eff_mode])
    lines.append(
        "Let this new thread emerge naturally without dumping an objective checklist "
        f"({_TONE_NOTES.get(bucket, _TONE_NOTES['fantasy'])})"
    )
    return "\n".join(lines)
