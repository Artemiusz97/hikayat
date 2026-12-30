from __future__ import annotations

"""Deterministic Band 1 (Quest/Rumor) & Band 2 (Dynamic Social) Fallback Synthesizers & Pronoun Sanitizers."""

import re
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import db
from content import scenario_data
from mechanics.social.conversation import deck
from mechanics.social.relationships.departure import _canon_npc_key, _locations_match
from mechanics.system.text_bounds import truncate_on_word_boundary

_PRONOUNS_BY_GENDER: Dict[str, Dict[str, str]] = {
    "female": {
        "subj": "she",
        "obj": "her",
        "poss": "her",
        "refl": "herself",
        "is_are": "is",
        "has_have": "has",
        "loves_love": "loves",
        "enjoys_enjoy": "enjoys",
        "likes_like": "likes",
        "wants_want": "wants",
        "shares_share": "shares",
        "handles_handle": "handles",
        "knows_know": "knows",
    },
    "male": {
        "subj": "he",
        "obj": "him",
        "poss": "his",
        "refl": "himself",
        "is_are": "is",
        "has_have": "has",
        "loves_love": "loves",
        "enjoys_enjoy": "enjoys",
        "likes_like": "likes",
        "wants_want": "wants",
        "shares_share": "shares",
        "handles_handle": "handles",
        "knows_know": "knows",
    },
    "they": {
        "subj": "they",
        "obj": "them",
        "poss": "their",
        "refl": "themselves",
        "is_are": "are",
        "has_have": "have",
        "loves_love": "love",
        "enjoys_enjoy": "enjoy",
        "likes_like": "like",
        "wants_want": "want",
        "shares_share": "share",
        "handles_handle": "handle",
        "knows_know": "know",
    },
}


def resolve_partner_pronouns(
    profile: Optional[Dict[str, Any]] = None,
    partner_name: str = "",
) -> Dict[str, str]:
    """Deterministically resolves gender and pronoun conjugations for a conversational partner."""
    if isinstance(profile, dict) and isinstance(profile.get("pronouns"), dict):
        return profile["pronouns"]

    gender = ""
    if isinstance(profile, dict):
        raw_g = profile.get("gender") or profile.get("sex")
        if raw_g:
            norm_g = str(raw_g).strip().lower()
            if norm_g in ("they", "them", "nonbinary", "non-binary", "neutral", "unspecified"):
                return _PRONOUNS_BY_GENDER["they"]
            if norm_g in ("female", "woman", "girl"):
                return _PRONOUNS_BY_GENDER["female"]
            if norm_g in ("male", "man", "boy"):
                return _PRONOUNS_BY_GENDER["male"]
            gender = norm_g

    if not gender or gender not in ("female", "male"):
        from mechanics.characters.persona.core import infer_contact_gender
        ref = profile if isinstance(profile, dict) else {}
        name = partner_name or str(ref.get("name") or "")
        contact_ref = ref.get("contact") or ref.get("scene_npc") or ref.get("lore_entity") or ref
        if not isinstance(contact_ref, dict):
            contact_ref = {"name": name}
        elif "name" not in contact_ref and name:
            contact_ref = dict(contact_ref)
            contact_ref["name"] = name
        inferred = infer_contact_gender(contact_ref)
        if inferred in ("female", "male"):
            gender = inferred

    if gender not in _PRONOUNS_BY_GENDER:
        gender = "they"
    return _PRONOUNS_BY_GENDER[gender]


def _recent_action_labels_lower(
    session: Optional[Dict[str, Any]],
    limit: int = 25,
    actions: Optional[List[Any]] = None,
    partner_name: str = "",
    ledgers_getter: Optional[Callable[[Optional[Dict[str, Any]]], Dict[str, Dict[str, Any]]]] = None,
) -> List[str]:
    labels: List[str] = []
    seen: Set[str] = set()

    def _add(val: Any) -> None:
        s = str(val or "").strip().lower()
        if s and s not in seen:
            seen.add(s)
            labels.append(s)

    for a in (actions or []):
        if isinstance(a, dict):
            _add(a.get("label") or a.get("text") or a.get("action"))

    if isinstance(session, dict):
        if partner_name and ledgers_getter:
            curr_day = int(session.get("current_day") or 1)
            l_key = f"{curr_day}:{_canon_npc_key(partner_name)}"
            ledgers = ledgers_getter(session)
            entry = ledgers.get(l_key) or {}
            for asked in (entry.get("asked_labels") or []):
                _add(asked)

        hist = session.get("history") or []
        for h in reversed(hist):
            if isinstance(h, dict):
                _add(h.get("label") or h.get("action_label") or h.get("action"))
                for sub_a in (h.get("actions") or []):
                    if isinstance(sub_a, dict):
                        _add(sub_a.get("label") or sub_a.get("text") or sub_a.get("action"))
            elif isinstance(h, str):
                m_str = re.search(r":\s*([^->]+?)(?:\s*->|$)", h)
                if m_str:
                    _add(m_str.group(1))
            if len(labels) >= limit:
                break
    return labels[:limit]


def _is_similar_to_recent(label: str, recent_labels: List[str]) -> bool:
    l_low = str(label or "").strip().lower()
    if not l_low or not recent_labels:
        return False
    if l_low in recent_labels:
        return True
    toks = {w for w in re.findall(r"\b[a-z]{4,}\b", l_low) if w not in {"with", "about", "what", "have", "from", "that", "this", "their", "your", "ask", "inquire"}}
    if len(toks) < 2:
        return False
    for rl in recent_labels:
        r_toks = set(re.findall(r"\b[a-z]{4,}\b", rl))
        if toks and len(toks & r_toks) >= max(2, len(toks) - 1):
            return True
    return False


def _build_contextual_role_and_leisure_phrases(
    profile: Dict[str, Any],
    session: Optional[Dict[str, Any]],
    venue_leaf: str,
) -> Dict[str, str]:
    from mechanics.social.relationships.relationships_engine import format_public_character_role

    sess = session if isinstance(session, dict) else {}
    scen_key = str(sess.get("scenario") or "fantasy").lower()
    partner = str(profile.get("name") or "them").strip()
    pron = profile.get("_cached_pronouns")
    if not isinstance(pron, dict):
        pron = resolve_partner_pronouns(profile=profile, partner_name=partner)
        profile["_cached_pronouns"] = pron
    raw_role = str(profile.get("role") or "").strip()
    faction = str(profile.get("faction") or "").strip()
    contact = profile.get("contact") if isinstance(profile.get("contact"), dict) else {}
    b_info = (contact.get("basic_info") or {}) if isinstance(contact.get("basic_info"), dict) else {}
    scene_npc = profile.get("scene_npc") if isinstance(profile.get("scene_npc"), dict) else {}

    grade = str(b_info.get("grade") or contact.get("grade") or scene_npc.get("grade") or "").strip()
    club = str(b_info.get("club") or contact.get("club") or scene_npc.get("club") or faction or "").strip()
    activity = str(scene_npc.get("activity") or b_info.get("initial_activity") or "").strip()

    role_low = raw_role.lower()
    grade_low = grade.lower()
    club_low = club.lower()
    has_real_club = club_low not in ("", "none", "unaffiliated", "general", "faculty", "town", "staff", "administration")

    is_faculty_or_adult = bool(
        grade_low in ("faculty", "citizen", "staff")
        or b_info.get("is_faculty")
        or b_info.get("social_role_type") in ("faculty_staff", "adult_service")
        or any(
            w in role_low
            for w in (
                "teacher", "professor", "principal", "vice-principal", "dean", "counselor",
                "nurse", "librarian", "coach", "chef", "custodian", "groundskeeper", "janitor",
                "officer", "detective", "doctor", "barista", "clerk", "owner", "merchant",
                "shopkeeper", "guard", "captain", "agent", "commander", "director", "broker",
            )
        )
        and "student" not in role_low
        and "varsity" not in role_low
        and "club" not in role_low
        and "team" not in role_low
        and "class " not in role_low
    )

    is_student_or_peer = (not is_faculty_or_adult) and bool(
        grade_low in ("freshman", "sophomore", "junior", "senior", "student", "youth peer")
        or b_info.get("social_role_type") == "student_peer"
        or any(k in scen_key for k in ("high_school", "academy", "school"))
        or any(
            w in role_low
            for w in (
                "student", "classmate", "freshman", "sophomore", "junior", "senior",
                "clown", "slacker", "delinquent", "bookworm", "informant", "gamer",
                "tinkerer", "trendsetter", "sketch artist", "musician", "volunteer",
                "tutor", "skateboarder", "representative", "council", "varsity",
                "sprinter", "runner", "swimmer", "prodigy", "rookie", "columnist",
            )
        )
    )

    public_role = format_public_character_role(raw_role, grade=grade, club=club, scen_key=scen_key)
    v_clean = venue_leaf if venue_leaf not in ("", "here", "this spot") else ""

    if is_student_or_peer:
        if has_real_club:
            role_phrase = f"{pron['poss']} activities with the {club}"
            handle_phrase = f"everything with the {club} and classes"
            inspire_phrase = f"what first got {pron['obj']} into the {club}"
        elif activity and len(activity) <= 48:
            role_phrase = f"what {pron['subj']} {pron['is_are']} up to right now ({activity.lower()})"
            handle_phrase = "keeping up with classes and campus life"
            inspire_phrase = f"what {pron['subj']} {pron['enjoys_enjoy']} most about life at the academy"
        elif v_clean:
            role_phrase = f"what brings {pron['obj']} to the {v_clean} today"
            handle_phrase = "keeping up with classes and campus life"
            inspire_phrase = f"what {pron['subj']} {pron['enjoys_enjoy']} most about life at the academy"
        else:
            role_phrase = f"how {pron['poss']} classes and semester are going"
            handle_phrase = "keeping up with classes and campus life"
            inspire_phrase = f"what {pron['subj']} {pron['wants_want']} to pursue after graduation"

        return {
            "is_student_or_peer": "1",
            "public_role": public_role,
            "role_phrase": role_phrase,
            "handle_phrase": handle_phrase,
            "inspire_phrase": inspire_phrase,
            "unwind_outside_phrase": "after class and on weekends",
            "off_duty_phrase": "after school and on weekends",
            "outside_work_phrase": "outside of class",
            "duration_question": f"Ask {partner} which classes, clubs, or campus hangouts {pron['subj']} {pron['likes_like']} best",
        }

    clean_r = public_role or raw_role
    if clean_r:
        if any(k in scen_key for k in ("high_school", "academy", "school")) and is_faculty_or_adult:
            role_phrase = f"{pron['poss']} role on campus as {clean_r}"
            handle_phrase = f"{pron['poss']} responsibilities as {clean_r}"
            inspire_phrase = f"what inspired {pron['obj']} to become a {clean_r}"
            unwind_outside = "outside of school hours"
            off_duty = "outside of school hours"
            outside_work = "outside of campus life"
            duration_q = f"Ask {partner} how long {pron['subj']} {pron['has_have']} been with the academy"
        else:
            role_phrase = f"{pron['poss']} work as {clean_r}"
            handle_phrase = f"{pron['poss']} responsibilities as {clean_r}"
            inspire_phrase = f"what originally inspired {pron['obj']} to pursue being a {clean_r}"
            unwind_outside = f"outside of {pron['poss']} duties as {clean_r}"
            off_duty = f"in {pron['poss']} free time off duty"
            outside_work = "outside of work"
            duration_q = f"Ask {partner} how long {pron['subj']} {pron['has_have']} been around {v_clean or 'here'}"
    elif faction:
        role_phrase = f"{pron['poss']} involvement with {faction}"
        handle_phrase = f"{pron['poss']} role in {faction}"
        inspire_phrase = f"how {pron['subj']} first got involved with {faction}"
        unwind_outside = f"in {pron['poss']} free time"
        off_duty = f"in {pron['poss']} free time"
        outside_work = f"from {pron['poss']} personal life"
        duration_q = f"Ask {partner} how long {pron['subj']} {pron['has_have']} been around {v_clean or 'here'}"
    else:
        role_phrase = f"what brings {pron['obj']} to {v_clean}" if v_clean else f"{pron['poss']} background and daily routine"
        handle_phrase = f"{pron['poss']} daily routine"
        inspire_phrase = f"{pron['poss']} background and what drives {pron['obj']}"
        unwind_outside = f"in {pron['poss']} free time"
        off_duty = f"in {pron['poss']} free time"
        outside_work = f"from {pron['poss']} personal life"
        duration_q = f"Ask {partner} how long {pron['subj']} {pron['has_have']} been around {v_clean or 'here'}"

    return {
        "is_student_or_peer": "",
        "public_role": clean_r,
        "role_phrase": role_phrase,
        "handle_phrase": handle_phrase,
        "inspire_phrase": inspire_phrase,
        "unwind_outside_phrase": unwind_outside,
        "off_duty_phrase": off_duty,
        "outside_work_phrase": outside_work,
        "duration_question": duration_q,
    }


def sanitize_contextual_dialogue_label(
    label: str,
    profile: Optional[Dict[str, Any]],
    session: Optional[Dict[str, Any]] = None,
) -> str:
    """Rewrites meta-trope 'job' phrasing for students and aligns gendered pronouns."""
    raw = str(label or "").strip()
    if not raw or not isinstance(profile, dict):
        return raw
    sess = session if isinstance(session, dict) else {}
    curr_loc = str(sess.get("current_location") or "").strip()
    venue_leaf = curr_loc.split("➔")[-1].strip() if curr_loc else "here"
    ctx_phrases = _build_contextual_role_and_leisure_phrases(profile, sess, venue_leaf)
    is_student = bool(ctx_phrases.get("is_student_or_peer"))
    partner = str(profile.get("name") or "").strip()
    pron = profile.get("_cached_pronouns")
    if not isinstance(pron, dict):
        pron = resolve_partner_pronouns(profile=profile, partner_name=partner)
        profile["_cached_pronouns"] = pron
    subj = pron["subj"]
    poss = pron["poss"]
    low = raw.lower()

    if is_student or any(
        t in low
        for t in (
            "class clown", "slacker", "rebellious delinquent", "introverted bookworm",
            "gossip informant", "cafeteria gamer", "tech tinkerer", "trendsetter",
        )
    ):
        if re.search(r"\b(?:their|her|his\s+)?(?:work|job|career|profession|duties)\s+as\b", low):
            raw = re.sub(
                r"\b(?:their|her|his\s+)?(?:work|job|career|profession|duties)\s+as\s+[^,.?!]+",
                ctx_phrases["role_phrase"],
                raw,
                flags=re.IGNORECASE,
            )
        if "when they are off duty" in low or "when off duty" in low:
            raw = re.sub(r"\bwhen\s+(?:they\s+are\s+)?off\s+duty\b", ctx_phrases["off_duty_phrase"], raw, flags=re.IGNORECASE)
        if "outside of work" in low or "outside work" in low:
            raw = re.sub(r"\boutside\s+(?:of\s+)?work\b", ctx_phrases["outside_work_phrase"], raw, flags=re.IGNORECASE)

    if subj in ("she", "he"):
        raw = re.sub(r"\bask\s+how\s+their\s+day\b", f"ask how {poss} day", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bpolitely\s+how\s+their\s+day\b", f"politely how {poss} day", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bwhat\s+they\s+love\s+doing\b", f"what {subj} {pron['loves_love']} doing", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bwhat\s+they\s+usually\s+enjoy\s+doing\b", f"what {subj} usually {pron['enjoys_enjoy']} doing", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bcompliment\s+on\s+their\s+style\b", f"compliment on {poss} style", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bhow\s+capably\s+they\s+handle\b", f"how capably {subj} {pron['handles_handle']}", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bhow\s+they\s+first\s+got\s+into\b", f"how {subj} first got into", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bhow\s+they\s+have\s+really\s+been\s+holding\s+up\b", f"how {subj} {pron['has_have']} really been holding up", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\babout\s+their\s+([a-z0-9_-]+)\s+streak\b", rf"about {poss} \g<1> streak", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\babout\s+their\s+fondness\s+for\b", f"about {poss} fondness for", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\babout\s+their\s+favorite\s+spot\b", f"about {poss} favorite spot", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bwhat\s+they\s+know\s+regarding\b", f"what {subj} {pron['knows_know']} regarding", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bif\s+they\s+have\s+heard\b", f"if {subj} {pron['has_have']} heard", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bwhat\s+is\s+on\s+their\s+mind\b", f"what is on {poss} mind", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bwhat\s+they\s+know\b", f"what {subj} {pron['knows_know']}", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\bsecret\s+they\s+rarely\s+share\b", f"secret {subj} rarely {pron['shares_share']}", raw, flags=re.IGNORECASE)

    return raw


def synthesize_choice_from_seed(
    seed: Dict[str, Any],
    profile: Dict[str, Any],
    session: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Builds a grounded player-facing choice button from a server-dealt social seed when an LLM slot is missing."""
    sess = session if isinstance(session, dict) else {}
    target = str(seed.get("target_npc") or profile.get("name") or "them").strip()
    pron = resolve_partner_pronouns(profile=profile, partner_name=target)
    curr_loc = str(sess.get("current_location") or "").strip()
    venue_leaf = curr_loc.split("➔")[-1].strip() if curr_loc else "here"
    ctx_phrases = _build_contextual_role_and_leisure_phrases(profile, sess, venue_leaf)

    t_id = str(seed.get("topic_id") or "friendly_situational:chat").strip()
    cat = str(seed.get("category") or "friendly_situational").strip()
    stat = str(seed.get("stat") or "CHA").strip().upper()
    max_dc = 14 if cat == "lewd_explicit" else 12
    dc = max(3, min(max_dc, int(seed.get("dc") or 5)))

    label_map = {
        "clear_the_air:etiquette_formal_apology": f"Bow your head and offer {target} a solemn formal apology for breaching protocol",
        "clear_the_air:etiquette_humble_deference": f"Accept {target}'s reprimand with quiet dignity and pledge strict propriety",
        "clear_the_air:etiquette_diplomatic_amend": f"Clarify your intentions respectfully before {target} and make proper amends",
        "clear_the_air:etiquette_tribute": f"Present a respectful token of amends to {target}",
        "clear_the_air:etiquette_formal_oath": f"Stand at formal attention and offer {target} earnest restitution",
        "court_petition": f"Bow respectfully and present your petition before {target}",
        "court_counsel": f"Offer measured counsel to {target} regarding affairs of the realm",
        "court_etiquette_read": f"Observe the court atmosphere and respond attentively to {target}",
        "court_bold_dissent": f"Stand firm and voice a respectful yet bold counter-proposal to {target}",
        "chain_report": f"Deliver a concise status report to {target}",
        "chain_orders": f"Respectfully request clarification on priorities and orders from {target}",
        "chain_situational_read": f"Share sharp tactical observations relevant to {target}'s command",
        "chain_principled_pushback": f"Respectfully challenge an assumption and request broader discretion from {target}",
        "envoy_credentials": f"Present yourself courteously and state your purpose to {target}",
        "envoy_territory_respect": f"Acknowledge {target}'s authority and inquire carefully about local affairs",
        "envoy_common_ground": f"Propose measured common ground or mutually beneficial terms to {target}",
        "envoy_firm_boundary": f"Hold your side's position with quiet resolve before {target}",
        "parley_truce_terms": f"State your faction's terms to {target} with cold, guarded formality",
        "parley_read_intent": f"Probe {target}'s motives and watch for concealed leverage during the parley",
        "parley_counter_leverage": f"Cite verifiable facts and establish reciprocal boundaries with {target}",
        "parley_steely_pushback": f"Push back firmly on {target}'s demands without yielding equal footing",
        "equal_accord": f"Address {target} as an equal peer and discuss shared strategic concerns",
        "equal_intel_exchange": f"Exchange high-level intelligence and perspective with {target}",
        "equal_read_alliance": f"Gauge {target}'s readiness to cooperate as mutual equals",
        "equal_candid_disagreement": f"Voice a candid strategic disagreement with {target} on equal footing",
        "academic_inquiry": f"Speak politely with {target} regarding coursework, duties, or permission",
        "academic_explanation": f"Explain the situation calmly and respectfully to {target}",
        "academic_attentive": f"Listen attentively to {target}'s guidance and ask a thoughtful follow-up",
        "academic_respectful_appeal": f"Make a respectful, reasoned appeal to {target}",
        "commander_directive": f"Issue calm instructions to {target} and request a status briefing",
        "commander_assess": f"Assess {target}'s readiness and inspect what they have uncovered",
        "commander_strategy": f"Question {target} on tactical details and assign next steps",
        "commander_reassurance": f"Offer measured commendation to {target} for their steady service",
        "clear_the_air:sincere_apology": f"Own up sincerely and apologize to {target} without making excuses",
        "clear_the_air:steady_accountability": f"Hear {target} out patiently and promise concrete follow-through",
        "clear_the_air:plausible_explanation": f"Calmly explain your side to {target} so {pron['subj']} sees the full picture",
        "clear_the_air:peace_offering": f"Offer a thoughtful peace gesture to {target} to break the tension",
        "clear_the_air:stand_ground": f"Stand your ground with {target} and address the friction head-on",
        "get_to_know:interests": f"Ask {target} what {pron['subj']} genuinely {pron['enjoys_enjoy']} {ctx_phrases['unwind_outside_phrase']}",
        "get_to_know:ambitions": f"Ask {target} about {ctx_phrases['inspire_phrase']}",
        "get_to_know:peeves": f"Lightly ask {target} what everyday habits get under {pron['poss']} skin",
        "get_to_know:routine": f"Ask {target} how {pron['subj']} usually spends {pron['poss']} days around {venue_leaf or 'here'}",
        "get_to_know:covert_aura_read": f"Subtly attune your senses to read {target}'s guarded emotions",
        "friendly_situational:room_prop": f"Strike up easy conversation with {target} about {ctx_phrases['role_phrase']}",
        "friendly_situational:lend_hand": f"Offer {target} a steady, practical hand with what {pron['subj']} {pron['is_are']} doing",
        "friendly_situational:unwind": f"Share a grounded breather with {target} about the pace around {venue_leaf or 'here'}",
        "humor_banter:witty_remark": f"Trade a dry, observational quip with {target} about the moment",
        "humor_banter:playful_tease": f"Offer {target} some light, good-natured banter",
        "humor_banter:lucky_riff": f"Crack an off-the-cuff, disarming joke with {target}",
        "humor_banter:deft_bit": f"Play off the moment with {target} using quick, nimble humor",
        "flirt_chemistry:subtle_charm": f"Offer {target} a warm, attentive compliment with a hint of charm",
        "flirt_chemistry:lingering_gaze": f"Hold {target}'s gaze and remark on something striking about {pron['obj']}",
        "flirt_chemistry:bold_chemistry": f"Flirt boldly with {target} to test the chemistry between you",
        "lewd_explicit:risque_tease": f"Drop a brazen, suggestive tease toward {target} to test {pron['poss']} nerve",
        "lewd_explicit:intimate_curiosity": f"Ask {target} candidly about {pron['poss']} private tastes and turn-ons",
        "lewd_explicit:bold_proposition": f"Make a bold, sensual proposition to slip away somewhere private with {target}",
        "friction_rivalry:friendly_challenge": f"Issue {target} a spirited, competitive challenge to test {pron['poss']} mettle",
        "friction_rivalry:sharp_pushback": f"Push back firmly on {target}'s stance and hold your ground",
        "friction_rivalry:call_bluff": f"Call {target} out directly on what {pron['subj']} {pron['is_are']} holding back",
        "callbacks_history:shared_moment": f"Check in with {target} on how {pron['subj']} {pron['has_have']} been holding up lately",
        "callbacks_history:mutual_ties": f"Ask {target} about mutual acquaintances and local happenings",
        "friendly_situational:wildcard_str": f"Offer {target} a steady, practical hand with something right here",
        "get_to_know:wildcard_per": f"Note a subtle detail about {target} and ask the story behind it",
        "friendly_situational:wildcard_end": f"Share a calm, grounded word with {target} about getting through long days",
        "get_to_know:wildcard_int": f"Offer {target} a thoughtful observation about {ctx_phrases['role_phrase']}",
        "humor_banter:wildcard_agi": f"Match {target}'s tempo with quick timing and a playful remark",
        "humor_banter:wildcard_luk": f"Toss {target} an offbeat, lucky icebreaker to see how {pron['subj']} reacts",
    }

    if t_id.startswith("friendly_situational:gossip_"):
        cue = str(seed.get("prompt_cue") or "")
        m_ev = re.search(r"'([^']+)'", cue)
        ev_title = m_ev.group(1) if m_ev else "the latest talk around town"
        lbl = f"Chat casually with {target} about '{ev_title}'"
    elif t_id.startswith(("friendly_situational:calendar_upcoming_fest_", "friendly_situational:calendar_weather_", "callbacks_history:calendar_past_fest_", "get_to_know:hobby_", "get_to_know:topic_", "steered_reply:")):
        cue_clean = str(seed.get("prompt_cue") or "keep the conversation going").split("(")[0].strip()
        lbl = cue_clean if target.lower() in cue_clean.lower() else f"Talk with {target}: {cue_clean}"
    else:
        lbl = label_map.get(t_id) or f"Talk with {target}: {str(seed.get('prompt_cue') or 'keep the conversation going').split('(')[0].strip()}"

    if seed.get("is_direct_reply") and not lbl.lower().startswith(("answer ", "reply ", "own up", "calmly", "catch ", "follow up", "pick up")):
        lbl = f"Answer {target} and {lbl[0].lower() + lbl[1:]}"

    from mechanics.social.conversation.social_profile import canonicalize_social_category

    soc_cat = canonicalize_social_category(str(seed.get("social_category") or cat))
    out_choice: Dict[str, Any] = {
        "label": sanitize_contextual_dialogue_label(lbl[:180], profile, session=sess),
        "stat": stat,
        "requirement": dc,
        "mp_cost": int(seed.get("mp_cost") or 0),
        "intent": "dialogue_init",
        "topic_id": t_id,
        "category": cat,
        "social_category": soc_cat,
        "social_topic_id": str(seed.get("social_topic_id") or ""),
        "discovered_resonance": seed.get("discovered_resonance"),
        "target_npc": target,
        "is_direct_reply": bool(seed.get("is_direct_reply")),
        "is_covert_ability": bool(seed.get("is_covert_ability")),
        "_steered_reply": bool(seed.get("_steered_reply")),
        "is_fallback": False,
        "_deterministic_supplement": True,
        "_band": 2,
        "_server_stamped": True,
    }
    for extra_k in ("_hobby_id", "_stance_id", "_turn_on_id", "steered_hook_type", "steered_hook_key"):
        if seed.get(extra_k):
            out_choice[extra_k] = seed[extra_k]
    return out_choice


_INQUIRY_OBJECT_VERBS = frozenset({
    "investigate", "inspect", "examine", "analyze", "study", "check",
    "verify", "confirm", "corroborate", "research", "assess", "evaluate",
    "review", "survey",
})

_ACTION_TASK_VERBS = frozenset({
    "search", "trace", "track", "find", "locate", "uncover", "discover",
    "expose", "decode", "decipher", "obtain", "procure", "retrieve",
    "recover", "acquire", "gather", "collect", "secure", "deliver",
    "return", "rescue", "escort", "protect", "defend", "contain",
    "neutralize", "eliminate", "stop", "halt", "disrupt", "sabotage",
    "disable", "breach", "infiltrate", "map", "scout", "establish",
    "resolve", "settle", "confront", "advance", "follow", "identify",
    "read", "help", "aid", "assist", "warn", "alert", "clear", "clean",
    "win", "defeat", "subdue", "pacify", "stabilize", "hold", "reach",
    "enter", "question", "interrogate", "ask", "press", "convince",
    "persuade", "negotiate",
})


def _partner_matches_target(
    partner: str,
    target_text: str,
    *,
    exact_name_field: bool = False,
) -> bool:
    p_clean = str(partner or "").strip().lower()
    t_low = str(target_text or "").strip().lower()
    if not p_clean or not t_low:
        return False
    if p_clean == t_low or re.search(rf"\b{re.escape(p_clean)}\b", t_low):
        return True
    parts = [tok for tok in re.findall(r"[a-z0-9]+", p_clean) if len(tok) >= 3]
    if exact_name_field:
        return any(re.search(rf"\b{re.escape(tok)}\b", t_low) for tok in parts)
    return bool(parts and len(parts[0]) >= 4 and re.search(rf"\b{re.escape(parts[0])}\b", t_low))


def _has_quest_text_leak(text: str) -> bool:
    low = str(text or "").lower()
    return bool(
        not low.strip()
        or "_json" in low
        or "hidden lair" in low
        or "uncover leads" in low
        or re.search(r"\b(?:HP|MP|DC)\b", str(text or ""))
    )


def _clean_quest_inquiry_text(raw: str) -> str:
    txt = str(raw or "").strip()
    if not txt:
        return ""
    txt = re.sub(r"^(?:[⭐🎯⚡💌🔹🌙⏳🤝\s]+|\s*\[[^\]]+\]\s*)+", "", txt).strip()
    txt = re.sub(
        r"^(?:chapter\s*#?\d+\s*[:\-–—]\s*|stage\s*\d+\s*[:\-–—]\s*|on-screen\s+triage\s*[:\-–—]\s*|"
        r"main\s+objective\s*[:\-–—]\s*|optional\s*(?:objective)?\s*[:\-–—]\s*|objective\s*[:\-–—]\s*)",
        "",
        txt,
        flags=re.IGNORECASE,
    ).strip()
    txt = re.sub(
        r"\s*\((?:STR|PER|END|CHA|INT|AGI|LUK|FREE|NONE|Auto-Success)\)\s*$",
        "",
        txt,
        flags=re.IGNORECASE,
    ).strip()
    if len(txt) > 115:
        first_clause = re.split(r"[.;]\s+", txt, maxsplit=1)[0].strip()
        if len(first_clause) >= 16:
            txt = first_clause
    if len(txt) > 110:
        txt = truncate_on_word_boundary(txt, 110)
    return txt.rstrip(" .;,")


def _find_relevant_quest_context(
    q: Dict[str, Any],
    profile: Dict[str, Any],
    session: Dict[str, Any],
) -> Tuple[bool, Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Resolves whether quest `q` applies to this dialogue partner/location and returns its active beat context."""
    q_id = str(q.get("quest_id") or q.get("id") or "").strip()
    partner = str(profile.get("name") or "").strip()
    curr_loc = str(session.get("current_location") or "").strip()
    sess_id = session.get("id")

    relevant_wps: List[Dict[str, Any]] = []
    for rwp in (profile.get("relevant_quests") or []):
        if isinstance(rwp, dict) and str(rwp.get("quest_id") or "").strip() == q_id:
            relevant_wps.append(rwp)

    q_wps: List[Dict[str, Any]] = []
    for cand in (q.get("active_waypoints") or []):
        if isinstance(cand, dict):
            q_wps.append(cand)
    if not q_wps and isinstance(q.get("active_waypoint"), dict):
        q_wps.append(q["active_waypoint"])
    if not q_wps:
        for cand in (q.get("waypoints") or []):
            if isinstance(cand, dict) and str(cand.get("status") or "").lower() == "active":
                q_wps.append(cand)

    for wp in q_wps:
        npc_hit = _partner_matches_target(partner, str(wp.get("target_npc") or ""), exact_name_field=True)
        wp_loc = str(wp.get("effective_location") or wp.get("target_location") or "").strip()
        loc_hit = bool(curr_loc and wp_loc and _locations_match(curr_loc, wp_loc, session_id=sess_id))
        if (npc_hit or loc_hit) and wp not in relevant_wps:
            relevant_wps.append(wp)

    relevant_wps.sort(
        key=lambda w: (
            0 if _partner_matches_target(partner, str(w.get("target_npc") or ""), exact_name_field=True) else 1,
            0 if w.get("sub_obj_id") in (None, 0) else 1,
        )
    )
    matched_wp = relevant_wps[0] if relevant_wps else (q_wps[0] if q_wps else None)
    is_relevant = bool(relevant_wps)

    dos = q.get("dossier") if isinstance(q.get("dossier"), dict) else None
    if dos is None and sess_id and q_id:
        try:
            dos = db.get_quest_dossier(int(sess_id), q_id)
        except Exception:
            dos = None

    active_stage: Optional[Dict[str, Any]] = None
    matched_clue_src: Optional[Dict[str, Any]] = None
    if isinstance(dos, dict):
        climax_sp = dos.get("climax_spec") or {}
        main_stages = [s for s in (climax_sp.get("main_stages") or []) if isinstance(s, dict)]
        is_main_wp = matched_wp is None or matched_wp.get("sub_obj_id") in (None, 0)
        if is_main_wp and main_stages:
            wp_sidx = matched_wp.get("stage_index") if matched_wp else None
            if wp_sidx is not None:
                active_stage = next((s for s in main_stages if int(s.get("stage_index") or 0) == int(wp_sidx)), None)
            if active_stage is None:
                active_stage = next((s for s in main_stages if str(s.get("status") or "").lower() == "active"), None)
        if isinstance(active_stage, dict):
            for src in (active_stage.get("clue_sources") or []):
                if not isinstance(src, dict) or src.get("bonus") or src.get("revealed") is False or src.get("is_hidden"):
                    continue
                src_npc = str(src.get("npc_name") or "").strip()
                src_loc = str(src.get("location") or "").strip()
                if str(src.get("kind") or "").lower() == "witness" and _partner_matches_target(partner, src_npc, exact_name_field=True):
                    matched_clue_src = src
                    is_relevant = True
                    break
                if curr_loc and src_loc and _locations_match(curr_loc, src_loc, session_id=sess_id):
                    if matched_clue_src is None:
                        matched_clue_src = src
                    is_relevant = True

        if q.get("climax_ready") and curr_loc:
            clx_loc = str(climax_sp.get("location") or q.get("target_location") or "").strip()
            if clx_loc and _locations_match(curr_loc, clx_loc, session_id=sess_id):
                is_relevant = True

    if _partner_matches_target(partner, str(q.get("client_npc") or ""), exact_name_field=True):
        is_relevant = True

    main_obj = q.get("main_objective") if isinstance(q.get("main_objective"), dict) else {}
    obj_text = str(main_obj.get("text") or q.get("objective") or "").strip()
    if _partner_matches_target(partner, obj_text) or _partner_matches_target(partner, str(q.get("stage_label") or "")):
        is_relevant = True

    return is_relevant, matched_wp, active_stage, matched_clue_src


def _resolve_quest_dialogue_inquiry_spec(
    q: Dict[str, Any],
    profile: Dict[str, Any],
    session: Dict[str, Any],
    pron: Dict[str, str],
    matched_wp: Optional[Dict[str, Any]],
    active_stage: Optional[Dict[str, Any]],
    matched_clue_src: Optional[Dict[str, Any]],
    is_bounty: bool,
) -> Optional[Tuple[str, str]]:
    """Builds specific objective/waypoint-grounded dynamic dialogue choice labels (never meta chapter titles)."""
    partner = str(profile.get("name") or "them").strip()
    raw_lang = str(session.get("narration_language") or session.get("language") or "en").strip().lower()
    lang = "zh" if raw_lang.startswith("zh") else (raw_lang.split("-")[0].split("_")[0] or "en")
    if lang not in ("en", "pl", "ms", "zh", "de"):
        lang = "en"

    main_obj = q.get("main_objective") if isinstance(q.get("main_objective"), dict) else {}
    beat_contract = (active_stage or {}).get("beat_contract") if isinstance((active_stage or {}).get("beat_contract"), dict) else {}
    candidates_raw = [
        str((matched_clue_src or {}).get("approach_hint") or "").strip(),
        str(beat_contract.get("player_verb") or "").strip(),
        str((matched_wp or {}).get("stage_label") or (active_stage or {}).get("stage_label") or q.get("stage_label") or "").strip(),
        str(main_obj.get("text") or q.get("objective") or "").strip(),
        str(q.get("title") or "").strip(),
    ]

    clean_spec = ""
    for raw_c in candidates_raw:
        if not raw_c or _has_quest_text_leak(raw_c):
            continue
        cleaned = _clean_quest_inquiry_text(raw_c)
        if cleaned:
            clean_spec = cleaned
            break

    if not clean_spec:
        return None

    clean_spec_short = truncate_on_word_boundary(clean_spec, 96)
    if _partner_matches_target(partner, clean_spec):
        primary_lbl = clean_spec
        m_top = re.search(r"\b(?:about|regarding|on|for)\s+(.+)$", clean_spec, re.IGNORECASE)
        if lang == "en" and m_top and len(m_top.group(1).strip()) >= 4:
            top_short = truncate_on_word_boundary(m_top.group(1).strip(), 96)
            secondary_lbl = f"Cross-check details about {top_short} with {partner}"
        elif lang == "en":
            secondary_lbl = f"Cross-check {partner}'s account for inconsistencies"
        else:
            secondary_lbl = {
                "pl": f"Zweryfikuj z {partner} szczegóły: {clean_spec_short}",
                "ms": f"Semak silang butiran bersama {partner}: {clean_spec_short}",
                "zh": f"与{partner}核实「{clean_spec_short}」的细节",
                "de": f"Gleiche Details mit {partner} ab: {clean_spec_short}",
            }[lang]
        return truncate_on_word_boundary(primary_lbl, 160), truncate_on_word_boundary(secondary_lbl, 160)

    if lang != "en":
        primary_map = {
            "pl": f"Zapytaj {partner} o wskazówki dotyczące: {clean_spec_short}",
            "ms": f"Tanya {partner} petunjuk mengenai: {clean_spec_short}",
            "zh": f"向{partner}打探关于「{clean_spec_short}」的具体线索",
            "de": f"Frage {partner} nach Hinweisen zu: {clean_spec_short}",
        }
        secondary_map = {
            "pl": f"Zweryfikuj z {partner} szczegóły dotyczące: {clean_spec_short}",
            "ms": f"Semak silang butiran dengan {partner} mengenai: {clean_spec_short}",
            "zh": f"与{partner}核实「{clean_spec_short}」的细节",
            "de": f"Gleiche Details zu '{clean_spec_short}' mit {partner} ab",
        }
        return truncate_on_word_boundary(primary_map[lang], 160), truncate_on_word_boundary(secondary_map[lang], 160)

    m_verb = re.match(r"^([A-Za-z]+(?:-[A-Za-z]+)?)\s+(.+)$", clean_spec)
    v_low = m_verb.group(1).lower() if m_verb else ""
    v_rest = m_verb.group(2).strip() if m_verb else ""
    v_rest_short = truncate_on_word_boundary(v_rest, 96) if v_rest else ""

    if v_low in _INQUIRY_OBJECT_VERBS and v_rest_short:
        if v_rest_short.lower().startswith(("why ", "how ", "who ", "what ", "where ", "whether ", "if ")):
            primary_lbl = f"Ask {partner} if {pron['subj']} {pron['knows_know']} {v_rest_short}"
            secondary_lbl = f"Cross-check with {partner} to {v_low} {v_rest_short}"
        else:
            primary_lbl = (
                f"Question {partner} for field leads on {v_rest_short}"
                if is_bounty
                else f"Ask {partner} what {pron['subj']} {pron['knows_know']} about {v_rest_short}"
            )
            secondary_lbl = f"Cross-check details about {v_rest_short} with {partner}"
    elif v_low in _ACTION_TASK_VERBS and v_rest_short:
        action_phrase = f"{v_low} {v_rest_short}"
        primary_lbl = (
            f"Question {partner} for field leads to {action_phrase}"
            if is_bounty
            else f"Ask {partner} what {pron['subj']} {pron['knows_know']} to help {action_phrase}"
        )
        secondary_lbl = f"Cross-check details with {partner} to {action_phrase}"
    else:
        primary_lbl = (
            f"Question {partner} for field leads on {clean_spec_short}"
            if is_bounty
            else f"Ask {partner} what {pron['subj']} {pron['knows_know']} about {clean_spec_short}"
        )
        secondary_lbl = f"Cross-check details about {clean_spec_short} with {partner}"

    return truncate_on_word_boundary(primary_lbl, 160), truncate_on_word_boundary(secondary_lbl, 160)


def generate_band1_quest_and_rumor_fallbacks(
    profile: Dict[str, Any],
    session: Optional[Dict[str, Any]],
    char: Optional[Dict[str, Any]] = None,
    actions: Optional[List[Any]] = None,
    active_quests: Optional[List[Any]] = None,
    ledgers_getter: Optional[Callable[[Optional[Dict[str, Any]]], Dict[str, Dict[str, Any]]]] = None,
    require_partner_relevance: bool = False,
    **kwargs: Any,
) -> List[Dict[str, Any]]:
    """Generates deterministic Band 1 skill-check choices prioritizing active quests/bounties and discovered rumors."""
    sess = session if isinstance(session, dict) else {}
    sess_id = sess.get("id")
    scen_key = str(sess.get("scenario") or "fantasy").lower()
    partner = str(profile.get("name") or "them").strip()
    pron = profile.get("_cached_pronouns")
    if not isinstance(pron, dict):
        pron = resolve_partner_pronouns(profile=profile, partner_name=partner)
        profile["_cached_pronouns"] = pron
    role = str(profile.get("role") or "").strip()
    recent = _recent_action_labels_lower(sess, actions=actions, partner_name=partner, ledgers_getter=ledgers_getter)

    candidates: List[Dict[str, Any]] = []

    if sess_id:
        try:
            if active_quests is None:
                active_quests = db.get_session_quests(int(sess_id), status="Active") or []
            for q in active_quests[:3]:
                if not isinstance(q, dict):
                    continue
                q_id = str(q.get("quest_id") or q.get("id") or "")
                is_bounty = "bounty" in str(q.get("quest_type") or "").lower() or q_id.lower().startswith("bnt-")
                is_rel, matched_wp, active_stage, matched_clue_src = _find_relevant_quest_context(q, profile, sess)
                if require_partner_relevance and not is_rel:
                    continue
                spec = _resolve_quest_dialogue_inquiry_spec(
                    q,
                    profile,
                    sess,
                    pron,
                    matched_wp,
                    active_stage,
                    matched_clue_src,
                    is_bounty,
                )
                if not spec:
                    continue
                primary_lbl, secondary_lbl = spec
                candidates.append({
                    "label": primary_lbl,
                    "stat": "CHA",
                    "requirement": 6,
                    "mp_cost": 0,
                    "intent": "investigate_clue",
                    "target_npc": partner,
                    "quest_id": q_id,
                    "_active_quest_inquiry": True,
                    "is_fallback": False,
                    "_deterministic_supplement": True,
                    "_band": 1,
                    "_server_stamped": True,
                })
                candidates.append({
                    "label": secondary_lbl,
                    "stat": "INT",
                    "requirement": 6,
                    "mp_cost": 0,
                    "intent": "investigate_clue",
                    "target_npc": partner,
                    "quest_id": q_id,
                    "_active_quest_inquiry": True,
                    "is_fallback": False,
                    "_deterministic_supplement": True,
                    "_band": 1,
                    "_server_stamped": True,
                })
        except Exception:
            pass

    _snap_b1_local = (sess.get("_world_events_snapshot") or db.get_world_events_snapshot(int(sess["id"]))) if sess.get("id") else None

    if sess.get("id") and isinstance(_snap_b1_local, dict):
        try:
            from mechanics.world.events.modifiers import compute_rumor_defensive_dc
            from mechanics.world.events.social_hooks import can_break_news_today, is_npc_aware_of_event
            _sid_we = int(sess["id"])
            _npc_slug = str(partner or "").strip().lower().replace(" ", "_")
            _curr_d = int(sess.get("current_day") or 1)
            _def_dc = compute_rumor_defensive_dc(_snap_b1_local, npc_name=partner)
            for _rm in (_snap_b1_local.get("discovered_rumors") or [])[:2]:
                if _rm.get("status") != "active":
                    continue
                _rm_title = str(_rm.get("title") or "the rumor").strip()
                _ev_k = str(_rm.get("event_key") or "")
                _rm_qid = str(_rm.get("linked_quest_id") or "")
                if is_npc_aware_of_event(_sid_we, _ev_k, _npc_slug):
                    _cand_rm = {
                        "label": f"Press {partner} for leads on '{_rm_title}'"[:180],
                        "stat": "CHA",
                        "requirement": 6 + _def_dc,
                        "mp_cost": 0,
                        "intent": "investigate_clue",
                        "target_npc": partner,
                        "event_key": _ev_k,
                        "_is_world_rumor_inquiry": True,
                        "is_fallback": False,
                        "_deterministic_supplement": True,
                        "_band": 1,
                        "_server_stamped": True,
                    }
                    if _rm_qid:
                        _cand_rm["quest_id"] = _rm_qid
                        _cand_rm["linked_quest_id"] = _rm_qid
                        _cand_rm["is_quest_action"] = True
                    candidates.append(_cand_rm)
                elif can_break_news_today(_sid_we, _curr_d, _npc_slug, pity_state=_snap_b1_local.get("pity_state")):
                    candidates.append({
                        "label": f"[Break the News] Share what you heard about '{_rm_title}' with {partner}"[:180],
                        "stat": "CHA",
                        "requirement": 5,
                        "mp_cost": 0,
                        "intent": "break_the_news",
                        "target_npc": partner,
                        "event_key": _ev_k,
                        "_is_break_the_news": True,
                        "is_fallback": False,
                        "_deterministic_supplement": True,
                        "_band": 1,
                        "_server_stamped": True,
                    })
        except Exception:
            pass

    if sess.get("id") and isinstance(_snap_b1_local, dict):
        try:
            from mechanics.world.events import extract_minor_events, is_npc_aware_of_minor_event
            _sid_mnr = int(sess["id"])
            _npc_slug_mnr = str(partner or "").strip().lower().replace(" ", "_")
            _curr_loc_mnr = str(sess.get("current_location") or "")
            for _mev in extract_minor_events(_snap_b1_local, statuses=("active",)):
                _l_qid = str(_mev.get("linked_quest_id") or "")
                if _mev.get("status") == "active" and _l_qid.upper().startswith("MNR-"):
                    if is_npc_aware_of_minor_event(_sid_mnr, _mev, _npc_slug_mnr, npc_profile=profile, current_location=_curr_loc_mnr):
                        _m_title = str(_mev.get("title") or "the local incident").strip()
                        candidates.append({
                            "label": f"Ask {partner} what {pron['subj']} noticed about '{_m_title}'"[:180],
                            "stat": "PER",
                            "requirement": 5,
                            "mp_cost": 0,
                            "intent": "investigate_clue",
                            "target_npc": partner,
                            "event_key": str(_mev.get("event_key") or ""),
                            "quest_id": _l_qid,
                            "linked_quest_id": _l_qid,
                            "is_quest_action": True,
                            "_is_world_rumor_inquiry": True,
                            "is_fallback": False,
                            "_deterministic_supplement": True,
                            "_band": 1,
                            "_server_stamped": True,
                        })
                        break
        except Exception:
            pass

    if scenario_data.is_anomalous_high_school_scenario(scen_key) or scenario_data.is_anomalous_incursions_scenario(scen_key):
        rumor_specs = [
            ("INT", f"Query {partner} about strange occurrences or anomalous readings nearby", 6),
            ("CHA", f"Ask {partner} if {pron['subj']} {pron['has_have']} heard any notable rumors lately", 6),
        ]
    elif any(k in scen_key for k in ("high_school", "academy", "school")):
        rumor_specs = [
            ("CHA", f"Ask {partner} if {pron['subj']} {pron['has_have']} heard any notable campus rumors lately", 6),
            ("INT", f"Inquire with {partner} about upcoming school events or student council news", 5),
        ]
    else:
        from mechanics.social.relationships.relationships_engine import format_public_character_role
        pub_role = format_public_character_role(role, scen_key=scen_key)
        role_hint = f" as {pub_role}" if (pub_role and len(pub_role) < 28) else ""
        rumor_specs = [
            ("CHA", f"Ask {partner} about recent local rumors, bounties, or trouble in the area", 6),
            ("INT", f"Question {partner} for practical intel {pron['subj']} {pron['has_have']} noticed{role_hint}", 6),
        ]

    for st, lbl, dc in rumor_specs:
        candidates.append({
            "label": lbl,
            "stat": st,
            "requirement": dc,
            "mp_cost": 0,
            "intent": "investigate_clue",
            "target_npc": partner,
            "_is_generic_rumor": True,
            "is_fallback": False,
            "_deterministic_supplement": True,
            "_band": 1,
            "_server_stamped": True,
        })

    return [c for c in candidates if not _is_similar_to_recent(c["label"], recent)]


def generate_band2_social_choices(
    profile: Dict[str, Any],
    session: Optional[Dict[str, Any]],
    actions: Optional[List[Any]] = None,
    party: Optional[List[Any]] = None,
    ledgers_getter: Optional[Callable[[Optional[Dict[str, Any]]], Dict[str, Dict[str, Any]]]] = None,
) -> List[Dict[str, Any]]:
    """Generates dynamic 7-SPECIAL, fixed DC 3-12 social choices for Band 2."""
    sess = session if isinstance(session, dict) else {}
    partner = str(profile.get("name") or "them").strip()
    recent = _recent_action_labels_lower(sess, actions=actions, partner_name=partner, ledgers_getter=ledgers_getter)

    pre_seeds = sess.get("_dealt_social_seeds")
    if isinstance(pre_seeds, list) and pre_seeds:
        seeds = [s for s in pre_seeds if isinstance(s, dict)]
    else:
        seeds = deck.deal_social_deck_seeds(
            session=sess,
            partners=[partner],
            party=party,
            desired_count=7,
        )

    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for s in seeds:
        ch = synthesize_choice_from_seed(s, profile, session=sess)
        lk = ch["label"].lower()
        if lk in seen or _is_similar_to_recent(ch["label"], recent):
            continue
        seen.add(lk)
        out.append(ch)
    return out


def is_romantic_ladder_active(
    pace_ctx: Dict[str, Any],
    *,
    allows_flirt: bool = True,
) -> bool:
    """Return True only when the conversation is actually in S1-S2 or has an explicit romantic/intimate bid."""
    flow_stage = str(pace_ctx.get("stage") or "S0").strip().upper()
    if flow_stage in ("S1", "S2") or bool(pace_ctx.get("romantic_engaged")):
        return True
    active_bid = pace_ctx.get("active_bid") if isinstance(pace_ctx.get("active_bid"), dict) else None
    if not active_bid:
        return False
    bid_type = str(active_bid.get("bid_type") or "").strip().lower()
    if (
        bid_type in ("romantic_confession", "date_invite", "relocate_private", "relocate_discreet", "want", "escalate", "finish_me", "round_two")
        or bid_type.startswith("escalate")
    ):
        return True
    if bid_type == "social_s0":
        s0_drive = str(pace_ctx.get("s0_drive") or "").strip().lower()
        want_id = str(active_bid.get("want_id") or "").strip().lower()
        return bool(allows_flirt and (s0_drive == "romantic_spark" or want_id == "s0_romantic_spark"))
    return False


def build_s0_s2_romantic_ladder_choices(
    *,
    profile: Dict[str, Any],
    session: Optional[Dict[str, Any]],
    pace_ctx: Dict[str, Any],
    existing_band2: List[Dict[str, Any]],
    desired_min_b2: int,
    desired_max_b2: int,
    lead_char: Optional[Dict[str, Any]] = None,
    allows_flirt: bool = True,
) -> List[Dict[str, Any]]:
    """Assembles 3-4 (up to 5 elastic) context-adaptive Band 2 slots for S0 romantic bids and S1-S2 scenes."""
    flow_stage = str(pace_ctx.get("stage") or "S0").strip().upper()
    active_bid = pace_ctx.get("active_bid") if isinstance(pace_ctx.get("active_bid"), dict) else None
    romantic_engaged = bool(pace_ctx.get("romantic_engaged"))

    if not is_romantic_ladder_active(pace_ctx, allows_flirt=allows_flirt):
        return list(existing_band2)
    if not allows_flirt and active_bid is None:
        return list(existing_band2)

    partner = str(profile.get("name") or "them").strip() or "them"
    pron = resolve_partner_pronouns(profile, partner)
    subj = pron["subj"]
    poss = pron["poss"]
    want_verb = pron["wants_want"]
    eff_max = max(1, min(5, int(desired_max_b2 or 4)))
    eff_min = max(1, min(eff_max, int(desired_min_b2 or 3)))

    # Slot 1: Direct response to active NPC bid (FREE when consented / S0-S2), else current_want
    slot1: Optional[Dict[str, Any]] = None
    if active_bid:
        bid_npc = str(active_bid.get("npc_name") or partner).strip() or partner
        bid_type = str(active_bid.get("bid_type") or "").strip().lower()
        if bid_type == "date_invite":
            want_lbl = f"Accept {bid_npc}'s invitation to spend time together"
        elif bid_type == "romantic_confession":
            want_lbl = f"Hear {bid_npc} out and lean into {poss} feelings"
        else:
            raw_choice_lbl = str(active_bid.get("choice_label") or "").strip()
            raw_want_lbl = str(active_bid.get("want_label") or "").strip()
            if raw_choice_lbl:
                want_lbl = raw_choice_lbl
            elif raw_want_lbl and "about you" not in raw_want_lbl.lower():
                want_lbl = raw_want_lbl
            elif bid_type == "relocate_discreet":
                _raw_dl = str(active_bid.get("target_location") or "").strip()
                dest_short = _raw_dl.split("➔")[-1].strip() if _raw_dl else ""
                want_lbl = (
                    f"Slip into {dest_short} with {bid_npc}"
                    if dest_short
                    else f"Find a quieter spot nearby with {bid_npc}"
                )
            elif bid_type == "relocate_private":
                _raw_pl = str(active_bid.get("target_location") or "").strip()
                dest_short = _raw_pl.split("➔")[-1].strip() if _raw_pl else ""
                _bid_fee = int(active_bid.get("suite_fee") or 0)
                if active_bid.get("partner_treating_love_hotel") and dest_short:
                    want_lbl = f"Go with {bid_npc} to {dest_short} (Partner's Treat)"
                elif _bid_fee > 0 and dest_short:
                    want_lbl = f"Go with {bid_npc} to {dest_short} (${_bid_fee})"
                elif dest_short:
                    want_lbl = f"Go somewhere private — {dest_short} with {bid_npc}"
                else:
                    want_lbl = f"Go somewhere quiet and private with {bid_npc}"
            elif bid_type == "social_s0":
                want_lbl = f"Meet {bid_npc} halfway and respond to what {subj} brought up"
            else:
                want_lbl = f"Meet {bid_npc} halfway and lean into what {subj} started"
        is_social_s0 = bid_type == "social_s0"
        s0_drive_bid = str(pace_ctx.get("s0_drive") or "").strip().lower()
        want_id_bid = str(active_bid.get("want_id") or "").strip().lower()
        is_s0_romantic_spark = bool(
            allows_flirt and (s0_drive_bid == "romantic_spark" or want_id_bid == "s0_romantic_spark")
        )
        is_free = False if is_social_s0 else bool(
            active_bid.get("guaranteed_consent", True) or flow_stage in ("S0", "S1", "S2")
        )
        slot_cat = (
            "flirt_chemistry"
            if (allows_flirt and (not is_social_s0 or is_s0_romantic_spark))
            else "friendly_situational"
        )
        slot1 = {
            "label": want_lbl,
            "stat": "NONE" if is_free else "CHA",
            "requirement": 0 if is_free else 5,
            "mp_cost": 0,
            "_band": 2,
            "_accept_active_bid": True,
            "accept_active_bid": True,
            "_free_bid": is_free,
            "free_bid": is_free,
            "bid_type": bid_type,
            "stage_target": str(active_bid.get("stage_target") or ""),
            "want_id": str(active_bid.get("want_id") or ""),
            "want_category": str(active_bid.get("want_category") or ""),
            "sub_intent": str(active_bid.get("sub_intent") or ""),
            "target_node_id": str(active_bid.get("target_node_id") or ""),
            "target_location": str(active_bid.get("target_location") or ""),
            "suite_fee": int(active_bid.get("suite_fee") or 0),
            "_partner_treating_love_hotel": bool(active_bid.get("partner_treating_love_hotel")),
            "_requires_residence_unlock": bool(active_bid.get("requires_residence_unlock")),
            "_fogged_residence_npc": str(active_bid.get("fogged_residence_npc") or ""),
            "guaranteed_consent": bool(active_bid.get("guaranteed_consent", True)),
            "target_npc": bid_npc,
            "category": slot_cat,
            "_server_stamped": True,
        }
    elif allows_flirt and (flow_stage in ("S1", "S2") or romantic_engaged):
        try:
            from mechanics.social.drives import select_current_want

            contact_arg = (
                dict(profile["contact"])
                if isinstance(profile.get("contact"), dict)
                else {
                    "name": partner,
                    "relationship_score": int(profile.get("score") or 0),
                    "track": str(profile.get("track") or "romantic"),
                }
            )
            cur_want = select_current_want(
                contact_arg,
                stage=flow_stage,
                drive_state=pace_ctx.get("drive_state") or {},
                player_char=lead_char or {},
                session_id=int((session or {}).get("id") or 0),
                turn_number=int((session or {}).get("turn_number") or 0),
                is_private_venue_now=bool(profile.get("is_private_venue")),
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            cur_want = None
        if isinstance(cur_want, dict) and str(cur_want.get("choice_label") or cur_want.get("want_label") or "").strip():
            slot1 = {
                "label": str(cur_want.get("choice_label") or cur_want["want_label"]).strip(),
                "stat": "CHA",
                "requirement": 6,
                "mp_cost": 0,
                "_band": 2,
                "want_id": str(cur_want.get("want_id") or ""),
                "want_category": str(cur_want.get("want_category") or ""),
                "sub_intent": str(cur_want.get("sub_intent") or ""),
                "target_npc": partner,
                "category": "flirt_chemistry",
                "_server_stamped": True,
            }

    # Filter out duplicates / anchor choices from incoming Band 2 so slots stay clean and ordered
    from mechanics.social.drives import detect_ask_partner_desire, detect_player_yielding

    existing_ask: Optional[Dict[str, Any]] = None
    existing_yield: Optional[Dict[str, Any]] = None
    existing_slow: Optional[Dict[str, Any]] = None
    existing_decline: Optional[Dict[str, Any]] = None
    middle: List[Dict[str, Any]] = []
    seen_low: Set[str] = {slot1["label"].strip().lower()} if slot1 else set()
    for c in existing_band2:
        if not isinstance(c, dict):
            continue
        lbl = str(c.get("label") or "").strip()
        lk = lbl.lower()
        sub_l = str(c.get("sub_intent") or "").strip().lower()
        if not lk or lk in seen_low:
            continue
        if c.get("_accept_active_bid") or c.get("accept_active_bid"):
            if slot1 is None:
                slot1 = dict(c)
                seen_low.add(lk)
            continue
        if sub_l in ("ask_partner_desire", "ask_desire", "partner_desire") or detect_ask_partner_desire(lbl, sub_l):
            if existing_ask is None:
                existing_ask = dict(c)
            continue
        if sub_l in ("player_yielded", "let_partner_lead", "partner_lead", "yield_lead") or detect_player_yielding(lbl, sub_l):
            if existing_yield is None:
                existing_yield = dict(c)
            continue
        if sub_l == "slow_down" or any(k in lk for k in ("slow down", "keep the pace gentle", "ease the pace")):
            if existing_slow is None:
                existing_slow = dict(c)
            continue
        if c.get("_is_bid_decline") or sub_l in ("keep_friendly", "decline_bid", "decline_relocate"):
            if existing_decline is None:
                existing_decline = dict(c)
            continue
        seen_low.add(lk)
        middle.append(dict(c))

    # Same-stage romantic chemistry candidates when middle is thin
    if allows_flirt:
        if flow_stage == "S2":
            chem_cands = [
                {
                    "label": f"Kiss {partner} slowly and trace {poss} jawline",
                    "stat": "CHA",
                    "requirement": 7,
                    "mp_cost": 0,
                    "_band": 2,
                    "category": "flirt_chemistry",
                    "target_npc": partner,
                },
                {
                    "label": f"Hold {partner} flush against you and whisper close to {poss} ear",
                    "stat": "STR",
                    "requirement": 6,
                    "mp_cost": 0,
                    "_band": 2,
                    "category": "flirt_chemistry",
                    "target_npc": partner,
                },
            ]
        elif flow_stage == "S1":
            chem_cands = [
                {
                    "label": f"Brush {partner}'s fingers lightly and hold {poss} warm gaze",
                    "stat": "CHA",
                    "requirement": 6,
                    "mp_cost": 0,
                    "_band": 2,
                    "category": "flirt_chemistry",
                    "target_npc": partner,
                },
                {
                    "label": f"Notice {partner}'s fluttered breathing and lean a fraction closer",
                    "stat": "PER",
                    "requirement": 6,
                    "mp_cost": 0,
                    "_band": 2,
                    "category": "flirt_chemistry",
                    "target_npc": partner,
                },
            ]
        else:
            chem_cands = [
                {
                    "label": f"Pay {partner} a warm, attentive compliment with unmistakable spark",
                    "stat": "CHA",
                    "requirement": 6,
                    "mp_cost": 0,
                    "_band": 2,
                    "category": "flirt_chemistry",
                    "target_npc": partner,
                },
            ]
        for cc_item in chem_cands:
            ck = cc_item["label"].strip().lower()
            if ck not in seen_low and len(middle) < 3:
                seen_low.add(ck)
                middle.append(cc_item)

    # Next-stage step-up slot
    step_up: Optional[Dict[str, Any]] = None
    if allows_flirt:
        if flow_stage == "S0" and romantic_engaged:
            step_up = {
                "label": f"Step inside {partner}'s personal space and test the romantic spark",
                "stat": "CHA",
                "requirement": 7,
                "mp_cost": 0,
                "_band": 2,
                "category": "flirt_chemistry",
                "target_npc": partner,
            }
        elif flow_stage == "S1":
            step_up = {
                "label": f"Tilt {partner}'s chin up gently and close the distance for a lingering kiss",
                "stat": "CHA",
                "requirement": 7,
                "mp_cost": 0,
                "_band": 2,
                "category": "flirt_chemistry",
                "target_npc": partner,
            }
        elif flow_stage == "S2":
            if profile.get("is_private_venue"):
                step_up = {
                    "label": f"Guide {partner} closer and cross into breathless intimacy",
                    "stat": "CHA",
                    "requirement": 8,
                    "mp_cost": 0,
                    "_band": 2,
                    "category": "flirt_chemistry",
                    "target_npc": partner,
                }
            else:
                _sess_sid = int((session or {}).get("id") or 0) if isinstance(session, dict) else 0
                _curr_nid_fb = str((session or {}).get("current_node_id") or "").strip() if isinstance(session, dict) else ""
                _grounded_fb = None
                if _sess_sid and _curr_nid_fb:
                    try:
                        from mechanics.world.locations.relocation import (
                            build_discreet_relocation_choice,
                            build_private_relocation_choice,
                        )

                        _grounded_fb = build_private_relocation_choice(
                            _sess_sid, _curr_nid_fb, partner, session, party=None
                        ) or build_discreet_relocation_choice(
                            _sess_sid, _curr_nid_fb, partner, session
                        )
                    except Exception:
                        _grounded_fb = None
                if _grounded_fb is not None:
                    step_up = {
                        "label": str(_grounded_fb),
                        "stat": str(getattr(_grounded_fb, "stat", "CHA") or "CHA"),
                        "requirement": int(getattr(_grounded_fb, "requirement", 7) or 7),
                        "mp_cost": 0,
                        "_band": 2,
                        "intent": str(getattr(_grounded_fb, "intent", "social_invite") or "social_invite"),
                        "sub_intent": str(getattr(_grounded_fb, "sub_intent", "relocate_private") or "relocate_private"),
                        "target_node_id": str(getattr(_grounded_fb, "target_node_id", "") or ""),
                        "target_location": str(getattr(_grounded_fb, "target_location", "") or ""),
                        "suite_fee": int(getattr(_grounded_fb, "suite_fee", 0) or 0),
                        "_privacy_nudge": True,
                        "is_privacy_nudge": True,
                        "_relocation_tier": str(getattr(_grounded_fb, "_relocation_tier", "private") or "private"),
                        "_requires_residence_unlock": bool(getattr(_grounded_fb, "_requires_residence_unlock", False)),
                        "_fogged_residence_npc": str(getattr(_grounded_fb, "_fogged_residence_npc", "") or ""),
                        "_partner_treating_love_hotel": bool(getattr(_grounded_fb, "_partner_treating_love_hotel", False)),
                        "_partner_on_shift": bool(getattr(_grounded_fb, "_partner_on_shift", False)),
                        "category": "flirt_chemistry",
                        "target_npc": partner,
                    }
                elif not _sess_sid:
                    step_up = {
                        "label": f"Suggest finding somewhere quiet and private together with {partner}",
                        "stat": "CHA",
                        "requirement": 7,
                        "mp_cost": 0,
                        "_band": 2,
                        "sub_intent": "relocate_private",
                        "category": "flirt_chemistry",
                        "target_npc": partner,
                    }

    # Anchors: S0 romantic_confession decline, Ask Partner, Player Yield, and Slow down (all FREE)
    ask_choice = existing_ask or {
        "label": f"Ask {partner} what {subj} {want_verb} next",
        "stat": "NONE",
        "requirement": 0,
        "mp_cost": 0,
        "_band": 2,
        "sub_intent": "ask_partner_desire",
        "target_npc": partner,
        "_server_stamped": True,
    }
    yield_choice = existing_yield or {
        "label": f"Let {partner} take the lead",
        "stat": "NONE",
        "requirement": 0,
        "mp_cost": 0,
        "_band": 2,
        "sub_intent": "player_yielded",
        "target_npc": partner,
        "_server_stamped": True,
    }
    slow_choice = existing_slow or {
        "label": f"Slow down and keep the pace gentle with {partner}",
        "stat": "NONE",
        "requirement": 0,
        "mp_cost": 0,
        "_band": 2,
        "sub_intent": "slow_down",
        "target_npc": partner,
        "_server_stamped": True,
    }

    anchors: List[Dict[str, Any]] = []
    bid_type_now = str(active_bid.get("bid_type") or "").strip().lower() if active_bid else ""
    if flow_stage == "S0" and bid_type_now == "romantic_confession":
        decline_choice = existing_decline or {
            "label": "Keep things friendly for now",
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "_band": 2,
            "sub_intent": "keep_friendly",
            "_is_bid_decline": True,
            "target_npc": partner,
            "_server_stamped": True,
        }
        anchors.append(decline_choice)
        anchors.append(ask_choice)
    elif flow_stage in ("S1", "S2"):
        if eff_max >= 5:
            anchors.extend([ask_choice, yield_choice, slow_choice])
        elif existing_yield is not None:
            anchors.extend([yield_choice, slow_choice])
        else:
            anchors.extend([ask_choice, slow_choice])
    else:
        allow_ask_anchor = bool(
            romantic_engaged
            or flow_stage in ("S1", "S2")
            or bid_type_now in ("romantic_confession", "relocate_private", "relocate_discreet", "date_invite", "want")
            or bid_type_now.startswith("escalate")
        )
        if allow_ask_anchor:
            anchors.append(ask_choice)
        if existing_yield is not None and eff_max >= 5:
            anchors.append(yield_choice)
        if active_bid and bid_type_now.startswith("escalate"):
            anchors.append(slow_choice)

    # Assemble [slot1, same-stage..., step_up, anchors] within [eff_min, eff_max]
    reserved = (1 if slot1 else 0) + len(anchors)
    middle_budget = max(0, eff_max - reserved)
    selected_mid: List[Dict[str, Any]] = []
    if step_up and step_up["label"].strip().lower() not in seen_low and middle_budget >= 1:
        if middle_budget == 1:
            selected_mid = [step_up]
        else:
            selected_mid = middle[: middle_budget - 1] + [step_up]
    else:
        selected_mid = middle[:middle_budget]

    result: List[Dict[str, Any]] = []
    if slot1:
        result.append(slot1)
    result.extend(selected_mid)
    for anc in anchors:
        if len(result) >= eff_max:
            break
        result.append(anc)

    # Backfill middle if still below desired_min_b2
    if len(result) < eff_min:
        used = {str(x.get("label") or "").strip().lower() for x in result}
        for extra in middle:
            ek = str(extra.get("label") or "").strip().lower()
            if ek and ek not in used:
                result.insert(max(0, len(result) - len(anchors)), extra)
                used.add(ek)
            if len(result) >= eff_min:
                break

    return result[:eff_max]
