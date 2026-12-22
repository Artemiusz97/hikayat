from __future__ import annotations

"""Sims-meets-CRPG Dynamic Social Seed Dealer for Hikayat.

Deals server-authoritative topic seeds (`topic_id`, `category`, `stat`, `dc`, `target_npc`, `is_direct_reply`, `prompt_cue`)
across 6 Sims categories + ambient world-event gossip, enforcing:
- Fixed World/NPC-driven DCs (DC 3-12; zero player-stat rubber-banding)
- Full 7-stat SPECIAL matrix with >=1 top non-CHA wildcard slot
- Reply-First 2-3 answer split when an NPC ends their turn asking a direct question/challenge
- Turn 1 Clear-the-Air gate after flaked commitments or crit_fail walk-aways
- <=1 optional MP/class ability slot in Fantasy/Anomaly/Sci-Fi
- Merchant/Faculty/Clerk role filtering & full pause during active erotic scenes
- Round-robin target_npc split in 2+ NPC group conversations
"""

import hashlib
import json
import re
from typing import Any

import db
from mechanics.characters.traits.core import is_gift_item
from mechanics.social.conversation import pacing
from mechanics.characters.physical_state import is_session_in_erotic_dialogue
from mechanics.social.relationships.relationships_engine import is_contact_eligible
from mechanics.world.events.social_hooks import (
    is_npc_aware_of_event,
    is_npc_aware_of_minor_event,
)

SPECIAL_STATS: tuple[str, ...] = ("STR", "PER", "END", "CHA", "INT", "AGI", "LUK")
NON_CHA_STATS: tuple[str, ...] = ("STR", "PER", "END", "INT", "AGI", "LUK")

ROLE_NO_FLIRT_TOKENS: tuple[str, ...] = (
    "teacher",
    "professor",
    "faculty",
    "principal",
    "vice-principal",
    "dean",
    "headmaster",
    "counselor",
    "custodian",
    "janitor",
    "merchant",
    "shopkeeper",
    "vendor",
    "clerk",
    "cashier",
    "parent",
    "mother",
    "father",
)

SUPERNATURAL_OR_TECH_SCENARIOS: tuple[str, ...] = (
    "fantasy",
    "anomalous",
    "anomaly",
    "sci_fi",
    "scifi",
    "cyberpunk",
    "dungeon",
    "isekai",
)

WILDCARD_STAT_ANGLES: dict[str, tuple[str, str]] = {
    "STR": ("friendly_situational", "Offer grounded, practical physical help with something right here in the scene (do not invent a walk or destination)"),
    "PER": ("get_to_know", "Notice a subtle detail in their expression, gear, or posture and ask about the story behind it"),
    "END": ("friendly_situational", "Share a grounded, patient perspective on enduring long hours or tough pressure"),
    "INT": ("get_to_know", "Connect an insightful observation about their craft, studies, or local affairs"),
    "AGI": ("humor_banter", "Match their tempo with quick reflexes, light physical timing, or a deft situational gesture"),
    "LUK": ("humor_banter", "Toss out an unexpectedly lucky guess or offbeat icebreaker that catches them off guard"),
}

CATEGORY_TEMPLATES: list[dict[str, Any]] = [
    {
        "category": "get_to_know",
        "subtopics": [
            ("interests", "PER", 4, "Ask about their personal interests, favorite pastimes, or what they genuinely enjoy"),
            ("ambitions", "INT", 6, "Ask about their goals, craft, or what drives them when nobody is watching"),
            ("peeves", "CHA", 5, "Lightly ask what habits or situations get under their skin"),
            ("routine", "END", 4, "Ask how they usually spend their days around here and where they unwind"),
        ],
    },
    {
        "category": "friendly_situational",
        "subtopics": [
            ("room_prop", "PER", 3, "Comment naturally on something immediate in the surroundings or what they are doing right now"),
            ("lend_hand", "STR", 4, "Offer a practical, low-key hand with something right here in front of them (do not assume you are walking somewhere together)"),
            ("unwind", "END", 4, "Share a calm, relatable remark about the pace of the day and taking a breather"),
        ],
    },
    {
        "category": "humor_banter",
        "subtopics": [
            ("witty_remark", "INT", 5, "Make a dry, observational quip about the current situation"),
            ("playful_tease", "CHA", 6, "Offer a light, good-natured tease without crossing into cruelty"),
            ("lucky_riff", "LUK", 5, "Try an off-the-cuff, charmingly improvised joke to spark a laugh"),
            ("deft_bit", "AGI", 5, "Play off the moment with quick timing and nimble banter"),
        ],
    },
    {
        "category": "flirt_chemistry",
        "subtopics": [
            ("subtle_charm", "CHA", 7, "Pay a warm, attentive compliment with unmistakable romantic undertone"),
            ("lingering_gaze", "PER", 8, "Notice something striking about them up close and let the tension linger"),
            ("bold_chemistry", "LUK", 9, "Take a bold, playful romantic gamble to test mutual spark"),
        ],
    },
    {
        "category": "friction_rivalry",
        "subtopics": [
            ("friendly_challenge", "STR", 7, "Issue a direct, spirited challenge that tests their pride or competitive streak"),
            ("sharp_pushback", "END", 8, "Stand your ground and push back firmly on their stance or attitude"),
            ("call_bluff", "PER", 8, "Call out what they are holding back behind their guarded front"),
        ],
    },
    {
        "category": "callbacks_history",
        "subtopics": [
            ("shared_moment", "CHA", 4, "Bring up what you have been through recently or check in on how they are holding up since last time"),
            ("mutual_ties", "INT", 5, "Ask after mutual acquaintances, local ties, or unfinished business between you"),
        ],
    },
]


def _clamp_dc(val: int) -> int:
    return max(3, min(12, int(val)))


def _resolve_top_non_cha_stat(stats: dict[str, Any]) -> str:
    best_stat = "PER"
    best_val = -999
    for st in NON_CHA_STATS:
        try:
            v = int(stats.get(st, 5))
        except (TypeError, ValueError):
            v = 5
        if v > best_val:
            best_val = v
            best_stat = st
    return best_stat


def _ends_with_npc_question_or_challenge(last_narrative: str) -> bool:
    text = str(last_narrative or "").strip()
    if not text:
        return False
    tail = text[-320:]
    quotes = re.findall(r'["“]([^"”]{4,240})["”]', tail)
    if quotes and "?" in quotes[-1]:
        return True
    last_sent = re.split(r"(?<=[.!?])\s+", tail)[-1].strip()
    return last_sent.endswith("?")


def _parse_drive_state(
    composure_row: dict[str, Any] | None,
    session_id: int = 0,
    partner_name: str = "",
    session: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extracts partner NPC drive state from in-turn session cache, preloaded composure, or DB."""
    if isinstance(session, dict) and isinstance(session.get("npc_drives"), dict) and partner_name:
        p_low = partner_name.strip().lower()
        for k, v in session["npc_drives"].items():
            if str(k or "").strip().lower() == p_low and isinstance(v, dict):
                return dict(v)
    if isinstance(composure_row, dict):
        raw = composure_row.get("drive_state_json")
        if isinstance(raw, dict):
            return dict(raw)
        if isinstance(raw, str) and raw.strip():
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
    if session_id > 0 and partner_name:
        try:
            d = db.get_npc_drive_state(int(session_id), partner_name)
            if isinstance(d, dict):
                return d
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    return {}


def extract_romantic_pacing_context(
    session: dict[str, Any] | None,
    partner_name: str = "",
    *,
    composure_row: dict[str, Any] | None = None,
    contact_obj: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Computes S0-S6 stage, matched active_bid, partner drive state, and romantic engagement."""
    sess = session if isinstance(session, dict) else {}
    phys = sess.get("physical_state")
    if isinstance(phys, str) and phys.strip():
        try:
            phys = json.loads(phys)
        except Exception:
            phys = {}
    if not isinstance(phys, dict):
        phys = {}

    flow = phys.get("intimacy_flow") if isinstance(phys.get("intimacy_flow"), dict) else {}
    flow_stage = str(flow.get("stage") or "S0").strip().upper() or "S0"
    if flow_stage not in ("S0", "S1", "S2", "S3", "S4", "S5", "S6"):
        flow_stage = "S0"
    romantic_heat = int(flow.get("romantic_heat") or 0)

    raw_bid = flow.get("active_bid") if isinstance(flow.get("active_bid"), dict) else None
    matched_bid: dict[str, Any] | None = None
    p_low = str(partner_name or "").strip().lower()
    if raw_bid:
        bid_npc = str(raw_bid.get("npc_name") or "").strip().lower()
        if not p_low or not bid_npc or bid_npc == p_low:
            matched_bid = dict(raw_bid)

    sid = int(sess.get("id") or 0)
    drive_state = _parse_drive_state(composure_row, session_id=sid, partner_name=partner_name, session=sess)
    partner_drive = str(drive_state.get("state") or "neutral").strip().lower()
    s0_drive = str(drive_state.get("s0_drive") or "none").strip().lower()
    drive_heat = int(drive_state.get("heat") or 0)
    track = str((contact_obj or {}).get("track") or "").strip().lower()

    romantic_engaged = bool(
        flow_stage in ("S1", "S2")
        or (
            partner_drive in ("wants_romance", "lustful")
            and (
                romantic_heat > 0
                or matched_bid is not None
                or track == "romantic"
                or s0_drive == "romantic_spark"
                or drive_heat > 0
            )
        )
    )
    return {
        "stage": flow_stage,
        "romantic_heat": romantic_heat,
        "active_bid": matched_bid,
        "drive_state": drive_state,
        "partner_drive": partner_drive,
        "s0_drive": s0_drive,
        "romantic_engaged": romantic_engaged,
    }


def _npc_allows_flirt(
    npc_name: str,
    npc_obj: dict[str, Any] | None,
    contact_obj: dict[str, Any] | None,
    scenario: str,
    *,
    session: dict[str, Any] | None = None,
    session_id: int = 0,
) -> bool:
    basic = (contact_obj or {}).get("basic_info") if isinstance((contact_obj or {}).get("basic_info"), dict) else {}
    role_parts = [
        str((npc_obj or {}).get("role") or ""),
        str((npc_obj or {}).get("occupation") or ""),
        str((npc_obj or {}).get("grade") or ""),
        str(basic.get("role") or ""),
        str(basic.get("occupation") or ""),
        str(basic.get("grade") or ""),
    ]
    joined_role = " ".join(p for p in role_parts if p).strip()
    low_role = joined_role.lower()
    if any(tok in low_role for tok in ROLE_NO_FLIRT_TOKENS):
        return False
    eff_sid = int(session_id or (session.get("id") if isinstance(session, dict) else 0) or 0)
    target_ref: str | dict[str, Any] = npc_name
    for cand in (contact_obj, npc_obj):
        if isinstance(cand, dict) and cand.get("name"):
            target_ref = dict(cand)
            break
    return bool(
        is_contact_eligible(
            target_ref,
            role=joined_role,
            scenario=scenario,
            session_id=eff_sid,
            preloaded_session=session,
            skip_session_lookup=not bool(eff_sid),
        )
    )


def _compute_npc_dc_modifiers(
    contact_obj: dict[str, Any] | None,
    composure_row: dict[str, Any] | None,
    category: str,
) -> int:
    score = int((contact_obj or {}).get("relationship_score") or 0)
    traits_raw = (contact_obj or {}).get("unlocked_traits") or (contact_obj or {}).get("traits") or []
    traits_low = " ".join(str(t).lower() for t in traits_raw if t)
    mood_mod = int((composure_row or {}).get("mood_dc_mod") or 0)

    rel_mod = 0
    if category == "flirt_chemistry":
        if score < 50:
            rel_mod = 2  # High-DC early gamble (DC 9-11) for Strangers instead of regex ban!
        elif score < 100:
            rel_mod = 1
        elif score >= 160:
            rel_mod = -2
        else:
            rel_mod = -1
        c_app_dc = (contact_obj or {}).get("appearance") if isinstance((contact_obj or {}).get("appearance"), dict) else {}
        raw_op_dc = c_app_dc.get("erotic_openness") or c_app_dc.get("openness")
        if raw_op_dc not in (None, ""):
            from mechanics.intimacy import compute_with_you_comfort, normalize_openness_tier

            op_t_dc = normalize_openness_tier(raw_op_dc)
            rel_t_dc = str((contact_obj or {}).get("relationship_track") or (contact_obj or {}).get("track") or "platonic")
            sh_dc = len((contact_obj or {}).get("gameplay_intimate_events") or [])
            host_dc = str((contact_obj or {}).get("disposition") or "").strip().lower() == "hostile"
            comf_dc = compute_with_you_comfort(
                op_t_dc,
                relationship_score=score,
                relationship_track=rel_t_dc,
                shared_intimate_count=sh_dc,
                is_hostile=host_dc,
            )
            if op_t_dc == "shameless":
                rel_mod -= 2
            elif op_t_dc == "bold":
                rel_mod -= 1
            elif op_t_dc == "prude":
                if comf_dc["stage"] == "guarded":
                    rel_mod += 2
                elif comf_dc["stage"] == "warming_up":
                    rel_mod += 1
    elif category in ("get_to_know", "callbacks_history"):
        if score < 30:
            rel_mod = 1
        elif score >= 120:
            rel_mod = -1

    trait_mod = 0
    if any(k in traits_low for k in ("guarded", "cautious", "stoic", "cold", "suspicious", "aloof")):
        trait_mod += 1
    if any(k in traits_low for k in ("warm", "cheerful", "outgoing", "friendly", "chatty")) and category in ("get_to_know", "friendly_situational", "humor_banter"):
        trait_mod -= 1

    return rel_mod + trait_mod + mood_mod


def _build_clear_the_air_seeds(
    npc_name: str,
    reason: str,
    top_non_cha: str,
    has_gift_item: bool,
    desired_count: int,
    protocol: Any = None,
) -> list[dict[str, Any]]:
    reason_raw = str(reason or "prior tension").strip().lower()
    reason_clean = reason_raw.replace("_", " ")
    hon = ""
    if protocol is not None and getattr(protocol, "address_forms", None):
        hon = str(protocol.address_forms[0] or "").strip()

    if reason_raw == "etiquette_breach":
        addr_hint = f" as '{hon}'" if hon else ""
        stances = [
            {
                "topic_id": "clear_the_air:etiquette_formal_apology",
                "category": "clear_the_air",
                "stat": "CHA",
                "dc": 7,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Address {npc_name}{addr_hint} with a solemn formal apology for your prior breach of protocol",
            },
            {
                "topic_id": "clear_the_air:etiquette_humble_deference",
                "category": "clear_the_air",
                "stat": "END",
                "dc": 7,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Offer a humble bow or salute to {npc_name}{addr_hint} and accept their reprimand with quiet dignity",
            },
            {
                "topic_id": "clear_the_air:etiquette_diplomatic_amend",
                "category": "clear_the_air",
                "stat": "INT",
                "dc": 8,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Clarify your intentions respectfully before {npc_name}{addr_hint} and pledge proper decorum going forward",
            },
            {
                "topic_id": "clear_the_air:etiquette_tribute" if has_gift_item else "clear_the_air:etiquette_formal_oath",
                "category": "clear_the_air",
                "stat": "LUK" if has_gift_item else (top_non_cha if top_non_cha not in ("CHA", "END", "INT") else "STR"),
                "dc": 6 if has_gift_item else 8,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "item_offer": bool(has_gift_item),
                "prompt_cue": (
                    f"Present a respectful token of amends to {npc_name}{addr_hint}"
                    if has_gift_item
                    else f"Stand respectfully at attention and pledge earnest restitution to {npc_name}{addr_hint}"
                ),
            },
        ]
    else:
        stances = [
            {
                "topic_id": "clear_the_air:sincere_apology",
                "category": "clear_the_air",
                "stat": "CHA",
                "dc": 7,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Own up sincerely and apologize to {npc_name} regarding the {reason_clean} without making excuses",
            },
            {
                "topic_id": "clear_the_air:steady_accountability",
                "category": "clear_the_air",
                "stat": "END",
                "dc": 7,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Take their frustration squarely on the chin and promise {npc_name} concrete follow-through",
            },
            {
                "topic_id": "clear_the_air:plausible_explanation",
                "category": "clear_the_air",
                "stat": "INT",
                "dc": 8,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Explain the circumstances behind the {reason_clean} calmly so {npc_name} sees the full picture",
            },
            {
                "topic_id": "clear_the_air:peace_offering" if has_gift_item else "clear_the_air:stand_ground",
                "category": "clear_the_air",
                "stat": "LUK" if has_gift_item else (top_non_cha if top_non_cha not in ("CHA", "END", "INT") else "STR"),
                "dc": 6 if has_gift_item else 9,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "item_offer": bool(has_gift_item),
                "prompt_cue": (
                    f"Offer a thoughtful peace offering to {npc_name} to break the ice"
                    if has_gift_item
                    else f"Address the {reason_clean} directly without backing down, challenging {npc_name} to hear you out"
                ),
            },
        ]
    count = max(3, min(len(stances), int(desired_count or 4)))
    out = stances[:count]
    if not any(s["stat"] == top_non_cha for s in out):
        out[-1] = dict(out[-1], stat=top_non_cha)
    return out


def deal_social_deck_seeds(
    session: dict[str, Any],
    partners: list[str],
    party: list[tuple[dict[str, Any], list[Any]]] | None = None,
    current_npcs: list[dict[str, Any]] | None = None,
    desired_count: int = 5,
    last_narrative: str = "",
    protocol: Any = None,
) -> list[dict[str, Any]]:
    """Deterministically deals 4-6 contextual social topic seeds for Phase 3 prompt injection & Phase 5 reconciliation."""
    if not isinstance(session, dict) or not partners:
        return []
    if is_session_in_erotic_dialogue(session):
        return []

    clean_partners = [str(p).strip() for p in partners if str(p).strip()]
    if not clean_partners:
        return []

    sid = int(session.get("id") or 0)
    scen_key = str(session.get("scenario") or "fantasy").strip().lower()
    cur_day = int(session.get("current_day") or 1)
    cur_min = int(session.get("current_minute") or 480)
    cur_loc = str(session.get("current_location") or "")
    venue_leaf = cur_loc.split("➔")[-1].strip() if cur_loc else ""
    turn_num = len(session.get("history") or [])

    player_char: dict[str, Any] = {}
    inv_items: list[Any] = []
    if party and isinstance(party, list) and len(party) > 0 and isinstance(party[0], (list, tuple)):
        player_char = dict(party[0][0] or {})
        inv_items = list(party[0][1] or []) if len(party[0]) > 1 else []
    elif sid and session.get("character_id"):
        try:
            c_found = db.get_character_by_id(int(session["character_id"]))
            if c_found:
                player_char = dict(c_found)
        except Exception:
            player_char = {}

    char_id = int(player_char.get("id") or session.get("character_id") or 0)
    raw_stats = player_char.get("stats") if isinstance(player_char.get("stats"), dict) else {}
    top_non_cha = _resolve_top_non_cha_stat(raw_stats)
    has_gift = any(
        is_gift_item(str(it.get("item_name") or it.get("name") or "") if isinstance(it, dict) else str(it))
        for it in inv_items
    )

    scene_list = current_npcs if current_npcs is not None else (session.get("current_npcs") or [])
    npc_by_low: dict[str, dict[str, Any]] = {
        str(n.get("name") or "").strip().lower(): n
        for n in scene_list
        if isinstance(n, dict) and str(n.get("name") or "").strip()
    }

    contacts_by_canon: dict[str, dict[str, Any]] = {}
    composure_by_canon: dict[str, dict[str, Any]] = {}
    topics_by_canon: dict[str, dict[str, dict[str, Any]]] = {}
    active_events: list[dict[str, Any]] = []

    if sid:
        try:
            for c_row in db.get_contacts(sid, character_id=char_id):
                c_key = db.canon_social_npc_id(c_row.get("npc_id") or c_row.get("name") or "")
                if c_key:
                    contacts_by_canon[c_key] = c_row
        except Exception:
            pass
        try:
            for p_name in clean_partners:
                c_sync = pacing.sync_and_get_composure(
                    sid, p_name, current_day=cur_day, current_minute=cur_min, scenario=scen_key, turn_updated=turn_num
                )
                composure_by_canon[db.canon_social_npc_id(p_name)] = c_sync
        except Exception:
            composure_by_canon = db.get_npc_social_composure_batch(sid, clean_partners)
        try:
            topics_by_canon = db.get_social_topic_states_batch(sid, char_id, clean_partners)
        except Exception:
            topics_by_canon = {}
        try:
            active_events = db.get_world_events(sid, include_hidden=True, statuses=("active", "escalating"))
        except Exception:
            active_events = []

    primary_partner = clean_partners[0]
    primary_canon = db.canon_social_npc_id(primary_partner)
    primary_comp = composure_by_canon.get(primary_canon) or {}

    if protocol is None:
        from mechanics.social.factions.hierarchy import select_protocol_for_partner
        protocol = select_protocol_for_partner(session.get("_active_dialogue_protocols") or [], primary_partner)

    # 1. Cold Shoulder / Focus on Road composure lockouts yield no casual social deck
    if str(primary_comp.get("composure_state") or "") in ("cold_shoulder", "focus_on_road", "walked_away") and int(primary_comp.get("current_composure") if primary_comp.get("current_composure") is not None else 100) <= 0:
        if pacing.is_composure_locked_out(primary_comp, cur_day, cur_min):
            return []

    # 2. Turn 1 Clear-the-Air Gate
    if int(primary_comp.get("clear_the_air_required") or 0) == 1:
        return _build_clear_the_air_seeds(
            npc_name=primary_partner,
            reason=str(primary_comp.get("clear_the_air_reason") or "prior tension"),
            top_non_cha=top_non_cha,
            has_gift_item=has_gift,
            desired_count=desired_count,
            protocol=protocol,
        )

    target_count = max(4, min(6, int(desired_count or 5)))
    seed_pool: list[dict[str, Any]] = []

    # Deterministic per-turn rotation hash so conversations never deal the exact same subtopics in the same order
    rot_hash = int(
        hashlib.sha256(f"{sid}:{cur_day}:{cur_min}:{turn_num}:{venue_leaf}:{','.join(clean_partners)}".encode("utf-8")).hexdigest()[:8],
        16,
    )

    # 3. Ambient World Event / Rumor Gossip candidate (does NOT mutate world_events.is_discovered!)
    if sid and active_events:
        for ev in active_events:
            ev_key = str(ev.get("event_key") or "").strip()
            ev_title = str(ev.get("title") or "").strip()
            if not ev_key or not ev_title:
                continue
            for p_name in clean_partners:
                p_canon = db.canon_social_npc_id(p_name)
                p_npc = npc_by_low.get(p_name.lower()) or contacts_by_canon.get(p_canon) or {}
                if str(ev.get("entity_type") or "") == "minor_event":
                    if str(ev.get("linked_quest_id") or "").upper().startswith("MNR-"):
                        continue
                    aware = is_npc_aware_of_minor_event(sid, ev, p_canon, npc_profile=p_npc, current_location=cur_loc)
                else:
                    if int(ev.get("is_discovered") or 0) == 1 and str(ev.get("linked_quest_id") or "").strip():
                        continue
                    aware = is_npc_aware_of_event(sid, ev_key, p_canon)
                if not aware:
                    continue
                t_id = f"friendly_situational:gossip_{ev_key}"
                p_score = int((contacts_by_canon.get(p_canon) or {}).get("relationship_score") or 0)
                if not pacing.is_topic_available(
                    sid, char_id, p_name, t_id,
                    category="friendly_situational",
                    current_day=cur_day,
                    current_minute=cur_min,
                    venue_leaf=venue_leaf,
                    relationship_score=p_score,
                    preloaded_states=topics_by_canon.get(p_canon),
                ):
                    continue
                dc_mod = _compute_npc_dc_modifiers(contacts_by_canon.get(p_canon), composure_by_canon.get(p_canon), "friendly_situational")
                seed_pool.append(
                    {
                        "topic_id": t_id,
                        "category": "friendly_situational",
                        "subkind": "world_gossip",
                        "event_key": ev_key,
                        "stat": "PER" if (rot_hash % 2 == 0) else "CHA",
                        "dc": _clamp_dc(4 + dc_mod),
                        "target_npc": p_name,
                        "is_direct_reply": False,
                        "prompt_cue": f"Bring up casual local chatter around '{ev_title}' and hear {p_name}'s everyday take on it",
                    }
                )
                break
            if seed_pool:
                break

    # 3b. D6 Mutual-Friend Tie Gossip & D9 Social Sandbox Seeds (Wingman / Mediate / Rivalry / Win Over)
    if sid and clean_partners:
        try:
            from mechanics.social.relationships import relationship_graph as _deck_rg
            from mechanics.world.presence.npc_autonomy import is_npc_romance_shielded as _deck_is_shielded
        except Exception:
            _deck_rg = None
            _deck_is_shielded = None

        if _deck_rg is not None:
            g_partner = clean_partners[rot_hash % len(clean_partners)]
            p_canon = db.canon_social_npc_id(g_partner)
            p_score = int((contacts_by_canon.get(p_canon) or {}).get("relationship_score") or 0)
            p_comp = composure_by_canon.get(p_canon)
            p_contact = contacts_by_canon.get(p_canon)
            dc_mod_fb = _compute_npc_dc_modifiers(p_contact, p_comp, "friendly_situational")
            ties_for_partner = _deck_rg.get_ties(sid, p_canon) or []
            tie_gossip_added = False
            sandbox_added = False

            for _t in ties_for_partner:
                if str(_t.get("status") or "active").lower() != "active":
                    continue
                pa = str(_t.get("person_a_key") or "").strip().lower()
                pb = str(_t.get("person_b_key") or "").strip().lower()
                other_key = pb if pa == p_canon else pa
                if not other_key or other_key in ("player", p_canon):
                    continue
                ttype = str(_t.get("tie_type") or "").strip().lower()
                tvis = str(_t.get("visibility") or "public").strip().lower()
                if tvis not in ("public", "rumored") and ttype not in ("friend", "best_friend", "rival", "enemy", "dating", "engaged", "married"):
                    continue
                other_disp = other_key.replace("_", " ").title()

                if not tie_gossip_added:
                    tg_id = f"friendly_situational:tie_gossip_{other_key}"
                    if pacing.is_topic_available(
                        sid, char_id, g_partner, tg_id, category="friendly_situational",
                        current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
                        relationship_score=p_score, preloaded_states=topics_by_canon.get(p_canon),
                    ):
                        seed_pool.append({
                            "topic_id": tg_id,
                            "category": "friendly_situational",
                            "subkind": "tie_gossip",
                            "subject_npc": other_key,
                            "stat": "CHA",
                            "dc": _clamp_dc(4 + dc_mod_fb),
                            "target_npc": g_partner,
                            "is_direct_reply": False,
                            "prompt_cue": f"Bring up mutual chatter about {g_partner} and {other_disp} and ask how things stand between them",
                        })
                        tie_gossip_added = True

                if not sandbox_added:
                    sub_intent = ""
                    sb_cat = "friendly_situational"
                    sb_cue = ""
                    if ttype in ("rival", "enemy"):
                        sub_intent = "mediate_feud" if (rot_hash % 2 == 0) else "stir_rivalry"
                        sb_cue = (
                            f"Smooth over the friction between {g_partner} and {other_disp}"
                            if sub_intent == "mediate_feud"
                            else f"Subtly stoke {g_partner}'s rivalry against {other_disp}"
                        )
                    elif ttype in ("dating", "engaged", "married"):
                        shielded = bool(_deck_is_shielded and _deck_is_shielded(
                            p_canon,
                            contacts=(p_contact,) if p_contact else (),
                            player_ties=ties_for_partner,
                            npc_row=npc_by_low.get(g_partner.lower()),
                        ))
                        if not shielded and p_score >= 40 and _npc_allows_flirt(g_partner, npc_by_low.get(g_partner.lower()), p_contact, scen_key, session=session, session_id=sid):
                            sub_intent = "win_over_partner"
                            sb_cat = "flirt_chemistry"
                            sb_cue = f"Test whether {g_partner}'s heart is drifting away from {other_disp}"
                    elif ttype in ("acquaintance", "friend", "crush", "secret_crush"):
                        sub_intent = "wingman_matchmake"
                        sb_cue = f"Play wingman for {g_partner} and put in a warm word about {other_disp}"

                    if sub_intent:
                        sb_id = f"{sb_cat}:sandbox_{sub_intent}_{other_key}"
                        _sb_pace = extract_romantic_pacing_context(
                            session, g_partner, composure_row=p_comp, contact_obj=p_contact
                        )
                        if pacing.is_topic_available(
                            sid, char_id, g_partner, sb_id, category=sb_cat,
                            current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
                            relationship_score=p_score, preloaded_states=topics_by_canon.get(p_canon),
                            intimacy_stage=_sb_pace["stage"],
                            partner_drive=_sb_pace["partner_drive"],
                            romantic_engaged=_sb_pace["romantic_engaged"],
                        ):
                            seed_pool.append({
                                "topic_id": sb_id,
                                "category": sb_cat,
                                "intent": "social_sandbox",
                                "sub_intent": sub_intent,
                                "subject_npc": other_key,
                                "stat": "CHA",
                                "dc": _clamp_dc(6 + _compute_npc_dc_modifiers(p_contact, p_comp, sb_cat)),
                                "target_npc": g_partner,
                                "is_direct_reply": False,
                                "prompt_cue": sb_cue,
                            })
                            sandbox_added = True
                if tie_gossip_added and sandbox_added:
                    break

    # 3d. Contextual SFW Calendar / Festival / Weather / Birthday Social Card (<= 1 card)
    try:
        from mechanics.system.calendar_context import resolve_session_festival_context
        from mechanics.world.calendar import normalize_season_length, resolve_current_weather
        from mechanics.social.conversation.locales import get_seasonal_social_deck_cue

        _deck_lang = str(session.get("narration_language") or session.get("language") or "en")
        _deck_fctx = resolve_session_festival_context(sid, session, current_day=cur_day, include_birthdays=True, include_player_birthdays=False, lang=_deck_lang)
        if not _deck_fctx.get("is_temporal_stasis"):
            _cal_partner = clean_partners[rot_hash % len(clean_partners)]
            _cal_p_canon = db.canon_social_npc_id(_cal_partner)
            _cal_p_score = int((contacts_by_canon.get(_cal_p_canon) or {}).get("relationship_score") or 0)
            _bday_hit = ""
            for _bd in _deck_fctx.get("active_birthdays") or ():
                if isinstance(_bd, dict):
                    _bn = str(_bd.get("name") or _bd.get("npc_key") or "").strip()
                    _bk = db.canon_social_npc_id(_bd.get("canon_npc_key") or _bd.get("npc_key") or _bn)
                    if _bn and (_bk == _cal_p_canon or _bn.lower() == _cal_partner.lower()):
                        _bday_hit = _bn
                        break
            _fest_titles = [
                str(_ev.get("title") or "").strip()
                for _ev in ((_deck_fctx.get("festival_bundle") or {}).get("landmarks") or ())
                if isinstance(_ev, dict) and not _ev.get("is_masked_omen") and str(_ev.get("title") or "").strip()
            ]
            _deck_w = resolve_current_weather(
                sid,
                cur_day,
                cur_min,
                season_length=normalize_season_length(session.get("season_length")),
                calendar_state=session.get("calendar_state") or session.get("calendar_state_json"),
                scenario_key=scen_key,
            )
            _deck_arch = str(((_deck_w.get("active") if isinstance(_deck_w.get("active"), dict) else {}) or {}).get("archetype") or "clear").lower()
            _cal_kind = ""
            _cal_tid = ""
            _cal_cue = ""
            if _bday_hit:
                _cal_kind = "birthday"
                _cal_tid = f"friendly_situational:calendar_bday_{cur_day}"
                _cal_cue = get_seasonal_social_deck_cue("birthday", _cal_partner, lang=_deck_lang)
            elif _fest_titles:
                _cal_kind = "festival"
                _cal_tid = f"friendly_situational:calendar_fest_{cur_day}"
                _cal_cue = get_seasonal_social_deck_cue("festival", _cal_partner, festival_title=_fest_titles[0], lang=_deck_lang)
            elif _deck_arch in ("blizzard", "thunderstorm", "heavy_rain", "heavy_snow", "heatwave"):
                _cal_kind = "weather"
                _cal_tid = f"friendly_situational:calendar_weather_{_deck_arch}"
                _cal_cue = get_seasonal_social_deck_cue("weather", _cal_partner, lang=_deck_lang)

            if _cal_kind and (
                not sid
                or pacing.is_topic_available(
                    sid,
                    char_id,
                    _cal_partner,
                    _cal_tid,
                    category="friendly_situational",
                    current_day=cur_day,
                    current_minute=cur_min,
                    venue_leaf=venue_leaf,
                    relationship_score=_cal_p_score,
                    preloaded_states=topics_by_canon.get(_cal_p_canon),
                )
            ):
                _cal_dc_mod = _compute_npc_dc_modifiers(contacts_by_canon.get(_cal_p_canon), composure_by_canon.get(_cal_p_canon), "friendly_situational")
                seed_pool.append({
                    "topic_id": _cal_tid,
                    "category": "friendly_situational",
                    "subkind": f"calendar_{_cal_kind}",
                    "stat": "CHA",
                    "dc": _clamp_dc(4 + _cal_dc_mod),
                    "target_npc": _cal_partner,
                    "is_direct_reply": False,
                    "prompt_cue": _cal_cue,
                })
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass

    # 4. Build candidates across the 6 Sims-style categories, round-robin across present partners
    primary_pace_ctx = extract_romantic_pacing_context(
        session,
        primary_partner,
        composure_row=primary_comp,
        contact_obj=contacts_by_canon.get(primary_canon),
    )
    any_romantic_active = any(
        extract_romantic_pacing_context(
            session,
            pn,
            composure_row=composure_by_canon.get(db.canon_social_npc_id(pn)),
            contact_obj=contacts_by_canon.get(db.canon_social_npc_id(pn)),
        )["romantic_engaged"]
        for pn in clean_partners
    )
    ordered_cat_templates = list(CATEGORY_TEMPLATES)
    if any_romantic_active or primary_pace_ctx["stage"] in ("S1", "S2"):
        ordered_cat_templates.sort(key=lambda cd: (0 if str(cd.get("category")) == "flirt_chemistry" else 1))

    for cat_idx, cat_def in enumerate(ordered_cat_templates):
        cat_name = str(cat_def["category"])
        partner_name = clean_partners[(cat_idx + rot_hash) % len(clean_partners)]
        p_canon = db.canon_social_npc_id(partner_name)
        p_npc = npc_by_low.get(partner_name.lower())
        p_contact = contacts_by_canon.get(p_canon)
        p_comp = composure_by_canon.get(p_canon)
        p_score = int((p_contact or {}).get("relationship_score") or 0)
        p_track = str((p_contact or {}).get("track") or "").strip().lower()
        p_pace_ctx = extract_romantic_pacing_context(
            session, partner_name, composure_row=p_comp, contact_obj=p_contact
        )

        if cat_name == "flirt_chemistry":
            flirt_tier_ok = (
                p_score >= 25
                or p_track == "romantic"
                or p_pace_ctx["stage"] in ("S1", "S2")
                or p_pace_ctx["romantic_engaged"]
                or p_pace_ctx["s0_drive"] == "romantic_spark"
            )
            if not flirt_tier_ok or not _npc_allows_flirt(partner_name, p_npc, p_contact, scen_key, session=session, session_id=sid):
                continue

        subs = list(cat_def["subtopics"])
        start_off = (rot_hash + cat_idx * 3) % len(subs)
        ordered_subs = subs[start_off:] + subs[:start_off]

        picked_sub = None
        for sub_slug, sub_stat, base_dc, cue in ordered_subs:
            if (
                sub_slug in ("playful_tease", "call_bluff")
                and p_score < 15
                and p_track != "romantic"
                and p_pace_ctx["stage"] == "S0"
                and not p_pace_ctx["romantic_engaged"]
            ):
                continue
            t_id = f"{cat_name}:{sub_slug}"
            if sid and not pacing.is_topic_available(
                sid,
                char_id,
                partner_name,
                t_id,
                category=cat_name,
                current_day=cur_day,
                current_minute=cur_min,
                venue_leaf=venue_leaf,
                relationship_score=p_score,
                preloaded_states=topics_by_canon.get(p_canon),
                intimacy_stage=p_pace_ctx["stage"],
                partner_drive=p_pace_ctx["partner_drive"],
                romantic_engaged=p_pace_ctx["romantic_engaged"],
            ):
                continue
            picked_sub = (t_id, sub_stat, base_dc, cue)
            break

        if not picked_sub:
            continue

        t_id, sub_stat, base_dc, cue = picked_sub
        dc_mod = _compute_npc_dc_modifiers(p_contact, p_comp, cat_name)
        seed_pool.append(
            {
                "topic_id": t_id,
                "category": cat_name,
                "stat": sub_stat,
                "dc": _clamp_dc(base_dc + dc_mod),
                "target_npc": partner_name,
                "is_direct_reply": False,
                "prompt_cue": f"{cue} (speaking with {partner_name})",
            }
        )

    # 5. Optional <= 1 Contextual Class/Spell Social Slot in Fantasy / Anomaly / Sci-Fi
    mp_cur = int(player_char.get("mp") or 0)
    if any(tok in scen_key for tok in SUPERNATURAL_OR_TECH_SCENARIOS) and mp_cur >= 2 and len(seed_pool) >= 3:
        ab_partner = clean_partners[rot_hash % len(clean_partners)]
        ab_id = "get_to_know:covert_aura_read"
        ab_canon = db.canon_social_npc_id(ab_partner)
        if not sid or pacing.is_topic_available(
            sid, char_id, ab_partner, ab_id, category="get_to_know",
            current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
            relationship_score=int((contacts_by_canon.get(ab_canon) or {}).get("relationship_score") or 0),
            preloaded_states=topics_by_canon.get(ab_canon),
        ):
            covert_seed = {
                "topic_id": ab_id,
                "category": "get_to_know",
                "stat": "INT" if int(raw_stats.get("INT", 5)) >= int(raw_stats.get("PER", 5)) else "PER",
                "dc": 9,
                "mp_cost": 2,
                "is_covert_ability": True,
                "target_npc": ab_partner,
                "is_direct_reply": False,
                "prompt_cue": f"Subtly attune your senses to read {ab_partner}'s unspoken emotions (risks backlash if noticed)",
            }
            if len(seed_pool) >= target_count:
                seed_pool[target_count - 1] = covert_seed
            else:
                seed_pool.append(covert_seed)

    # Ensure fallback fill if almost all topics were on cooldown
    while len(seed_pool) < target_count:
        idx = len(seed_pool)
        fb_partner = clean_partners[idx % len(clean_partners)]
        fb_stat = SPECIAL_STATS[(rot_hash + idx) % len(SPECIAL_STATS)]
        seed_pool.append(
            {
                "topic_id": f"friendly_situational:open_chat_{idx}",
                "category": "friendly_situational",
                "stat": fb_stat,
                "dc": _clamp_dc(4 + (idx % 3)),
                "target_npc": fb_partner,
                "is_direct_reply": False,
                "prompt_cue": f"Make grounded, situational conversation with {fb_partner} about the moment at hand",
            }
        )

    dealt = seed_pool[:target_count]

    # 6. Guarantee >= 1 group slot per partner when 2+ interlocutors are in the conversation
    if len(clean_partners) >= 2 and len(dealt) >= len(clean_partners):
        present_targets = {s["target_npc"] for s in dealt}
        for p_idx, p_name in enumerate(clean_partners):
            if p_name not in present_targets:
                slot_i = (len(dealt) - 1 - p_idx) % len(dealt)
                old_target = dealt[slot_i]["target_npc"]
                dealt[slot_i] = dict(
                    dealt[slot_i],
                    target_npc=p_name,
                    prompt_cue=str(dealt[slot_i]["prompt_cue"]).replace(old_target, p_name),
                )
                present_targets.add(p_name)

    # 7. Guarantee >= 1 wildcard slot using the player's highest non-CHA SPECIAL stat (without clobbering covert ability, gossip/calendar seeds, or lone flirt_chemistry seed during romantic engagement)
    if not any(s["stat"] == top_non_cha for s in dealt):
        wc_cat, wc_cue = WILDCARD_STAT_ANGLES.get(top_non_cha, ("friendly_situational", "Respond using your natural strengths"))
        flirt_count = sum(1 for s in dealt if s.get("category") == "flirt_chemistry")
        _gossip_or_cal_prefixes = (
            "friendly_situational:gossip_",
            "friendly_situational:tie_gossip_",
            "friendly_situational:calendar_",
        )
        rep_idx = next(
            (
                i
                for i in range(len(dealt) - 1, -1, -1)
                if not dealt[i].get("is_covert_ability")
                and not str(dealt[i].get("topic_id") or "").startswith(_gossip_or_cal_prefixes)
                and not ((any_romantic_active or primary_pace_ctx["stage"] in ("S1", "S2")) and flirt_count <= 1 and dealt[i].get("category") == "flirt_chemistry")
            ),
            None,
        )
        if rep_idx is None:
            rep_idx = next(
                (
                    i
                    for i in range(len(dealt) - 1, -1, -1)
                    if not dealt[i].get("is_covert_ability")
                    and not ((any_romantic_active or primary_pace_ctx["stage"] in ("S1", "S2")) and flirt_count <= 1 and dealt[i].get("category") == "flirt_chemistry")
                ),
                len(dealt) - 1,
            )
        rep_target = dealt[rep_idx]["target_npc"]
        dealt[rep_idx] = dict(
            dealt[rep_idx],
            topic_id=f"{wc_cat}:wildcard_{top_non_cha.lower()}",
            category=wc_cat,
            stat=top_non_cha,
            prompt_cue=f"{wc_cue} (with {rep_target})",
        )

    # 8. Reply-First flow: if NPC ended their turn asking a direct question/challenge, mark 2-3 seeds as direct replies
    if _ends_with_npc_question_or_challenge(last_narrative):
        reply_n = 2 if len(dealt) <= 4 else 3
        for idx in range(min(reply_n, len(dealt))):
            dealt[idx] = dict(
                dealt[idx],
                is_direct_reply=True,
                prompt_cue=(
                    f"DIRECT REPLY FIRST (answer {dealt[idx]['target_npc']}'s question directly in your own style): "
                    f"{dealt[idx]['prompt_cue']}"
                ),
            )

    return dealt
