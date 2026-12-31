from __future__ import annotations
"""
Deterministic Social Affinity Engine for Hikayat.

Calculates grounded affinity gains and losses for every player action in dialogue and social interactions.
Enforces a mathematical base (+1 on check success, -1 on check failure, 0 on neutral ambient dialogue)
with additive modifiers derived from the 5 core character dimensions:
1. Traits (Personality alignment/clash)
2. Preferences (Social Stances Likes & Dislikes, tangible gifts)
3. Intimate Demeanor & Dynamics Alignment
4. Turn-ons & Turn-offs
5. Intimate Preferences & Erotic Openness
"""

import functools
import re
import logging
from typing import Dict, Any, List, Mapping, Optional, Sequence, Tuple

from mechanics.narrative.scene.intent import (
    IntentCategory,
    resolve_action_intent,
)
from mechanics.characters.traits.data import (
    SOCIAL_STANCES_LIKES,
    SOCIAL_STANCES_DISLIKES,
)
from mechanics.characters.traits.core import is_gift_item, get_trait
from game_engine.text.matching import matches_keyword_boundary

logger = logging.getLogger("hikayat.mechanics.social.relationships.affinity_engine")

_DEMEANOR_RESONANCE: Dict[str, Tuple[Tuple[str, ...], str]] = {
    "witty": (
        ("playfully", "challenge", "tease", "banter", "laugh", "witty", "wink", "humor", "joke"),
        "Resonates with Witty demeanor (+1)",
    ),
    "composed": (
        ("articulate", "composed", "polite", "courteous", "respectful", "poised", "calm"),
        "Resonates with Composed demeanor (+1)",
    ),
    "candid": (
        ("direct", "honest", "candid", "straightforward", "banter", "tease", "casual", "plainspoken"),
        "Resonates with Candid demeanor (+1)",
    ),
    "tender": (
        ("tender", "gentle", "praise", "warm", "loving", "sincere", "comfort", "whisper"),
        "Resonates with Tender demeanor (+1)",
    ),
    "ardent": (
        ("passionate", "intense", "fervent", "ardent", "whisper", "vocal", "breathless", "eager"),
        "Resonates with Ardent demeanor (+1)",
    ),
    "sultry": (
        ("sultry", "seductive", "linger", "draw close", "eye contact", "murmur", "husky", "alluring", "lean in", "tease"),
        "Resonates with Sultry demeanor (+1)",
    ),
}

_DYNAMIC_RESONANCE: Dict[str, Tuple[Tuple[str, ...], str]] = {
    "surrendering": (
        ("take charge", "guide", "confident", "lead", "firm", "assertive", "lean in close", "command"),
        "Matches dynamic: appreciates partner taking charge (+1)",
    ),
    "voracious": (
        ("intense", "fervent", "deepen", "eager", "hungry", "embrace tightly", "voracious", "relentless"),
        "Matches dynamic: matches voracious drive (+1)",
    ),
    "unhurried": (
        ("gentle", "tender", "soft", "slow", "caress", "hold", "unhurried", "linger"),
        "Matches dynamic: appreciates gentle care (+1)",
    ),
    "devoted": (
        ("relax", "receive", "enjoy", "let her pamper", "let him pamper", "praise devotion", "comfort", "devoted", "appreciate"),
        "Matches dynamic: accepts attentive devotion (+1)",
    ),
    "provocateur": (
        ("counter", "challenge", "play along", "tease back", "wrestle", "pin playfully", "dare", "provoke"),
        "Matches dynamic: engages with provocateur energy (+1)",
    ),
    "reciprocal": (
        ("mutual", "together", "alternate", "mirror", "share", "give and take", "match", "take turns", "play along", "tease back"),
        "Matches dynamic: thrives on reciprocal give-and-take (+1)",
    ),
}

# Keywords for classifying free/ambient dialogue tone when no check was rolled
WARM_DIALOGUE_KEYWORDS = (
    "compliment", "praise", "thank", "smile", "warmly", "gentle", "reassure",
    "comfort", "agree", "support", "help", "kindly", "admire", "appreciate",
    "laugh softly", "laugh with", "nod with", "friendly"
)

HOSTILE_DIALOGUE_KEYWORDS = (
    "insult", "mock", "sneer", "belittle", "shout", "scoff", "threaten",
    "slap", "shove", "punch", "strike", "attack", "curse", "intimidate",
    "glare", "rudely", "hostile", "humiliate", "make fun", "ridicule",
    "taunt", "disparage", "scorn", "tease cruelly", "laugh at"
)

PRYING_INQUIRY_KEYWORDS = (
    "past experience", "past relationship", "personal history", "dating history",
    "secrets", "virgin", "intimate details", "sexual", "sleep with", "body count",
    "lovers", "who have you", "private matter", "interrogate", "force confession",
    "demand secrets", "push boundary", "challenge her about past", "challenge him about past",
    "details about her past", "details about his past", "experienced are you",
    "how experienced", "who are you dating", "your boyfriend", "your girlfriend"
)


@functools.lru_cache(maxsize=512)
def _compiled_word_pattern(tr_low: str) -> re.Pattern[str]:
    return re.compile(r"\b" + re.escape(tr_low) + r"\b", re.IGNORECASE)


def _matches_pattern(trigger: str, text: str) -> bool:
    if not trigger or not text:
        return False
    tr = trigger.strip()
    if not tr:
        return False
    tr_low = tr.lower()
    if tr_low not in text.lower():
        return False
    return bool(_compiled_word_pattern(tr_low).search(text))


def resolve_owned_gift_item_metadata(
    inventory_items: Optional[Sequence[Mapping[str, Any]]],
    action: Optional[Mapping[str, Any]] = None,
    *,
    gift_name: str = "",
) -> Optional[Dict[str, Any]]:
    """Match an action's gift reference against the player's owned inventory (anti-spoofing)."""
    if not inventory_items:
        return None
    from mechanics.items.envelope import extract_item_envelope

    act_map = action if isinstance(action, Mapping) else {}
    target_name = str(gift_name or act_map.get("item_name") or "").strip().lower()
    act_label = str(act_map.get("label") or act_map.get("text") or act_map.get("action") or "").strip().lower()

    best_score = -1
    best_item: Optional[Mapping[str, Any]] = None
    best_meta: Optional[Dict[str, Any]] = None
    for inv_it in inventory_items:
        if not isinstance(inv_it, Mapping):
            continue
        try:
            qty = int(inv_it.get("quantity", 1) if inv_it.get("quantity") is not None else 1)
        except (TypeError, ValueError):
            qty = 1
        if qty <= 0:
            continue
        it_name = str(inv_it.get("name") or "").strip()
        it_low = it_name.lower()
        if not it_low:
            continue

        score = -1
        if target_name and it_low == target_name:
            score = 1000 + len(it_low)
        elif target_name and (it_low in target_name or (len(target_name) >= 4 and target_name in it_low)):
            score = 500 + len(it_low)
        elif act_label and len(it_low) >= 4 and it_low in act_label:
            score = len(it_low)
        if score > best_score:
            best_score = score
            best_item = inv_it
            best_meta = extract_item_envelope(
                inv_it,
                prefixes=("[ITEM_JSON]", "[GEAR_JSON]", "[CONSUMABLE_JSON]", "[SPELLBOOK_JSON]"),
                merge_effect_and_metadata=True,
            )

    if best_item is None or best_meta is None:
        return None
    out = dict(best_meta)
    out.setdefault("name", best_item.get("name") or "")
    if best_item.get("social_affinity_bonus") and not out.get("social_affinity_bonus"):
        out["social_affinity_bonus"] = best_item.get("social_affinity_bonus")
    if best_item.get("festival_gift") and not out.get("festival_gift"):
        out["festival_gift"] = bool(best_item.get("festival_gift"))
    if best_item.get("tags") and not out.get("tags"):
        out["tags"] = best_item.get("tags")
    return out


def _calculate_gift_affinity(
    item_name: str,
    p_clean: str,
    *,
    gifted_item_meta: Optional[Mapping[str, Any]] = None,
) -> Tuple[int, str]:
    """Calculate scaled gift affinity based on rarity/quality."""
    item_low = item_name.lower().strip()
    if isinstance(gifted_item_meta, Mapping):
        meta_name = str(gifted_item_meta.get("name") or "").strip().lower()
        if meta_name and meta_name not in item_low:
            item_low = f"{item_low} {meta_name}".strip()
        meta_tags = " ".join(
            str(t).strip().lower()
            for t in (
                list(gifted_item_meta.get("taste_tags") or ())
                + list(gifted_item_meta.get("tags") or ())
            )
            if str(t).strip()
        )
        if meta_tags:
            item_low = f"{item_low} {meta_tags}".strip()
    p_core = re.sub(
        r'^(likes|dislikes|prefers|loves|enjoys|hates|fears)\s+',
        '',
        p_clean,
        flags=re.IGNORECASE
    ).strip().lower()
    is_dislike = any(p_clean.lower().startswith(kw) for kw in ("dislikes", "hates", "fears"))

    if not p_core or not item_low:
        return 0, ""

    # Strip descriptors like "aged", "cheap", "vintage" to compare core gift nouns
    p_core_base = re.sub(r'\b(aged|cheap|vintage|rare|imported|instant|sweet|fresh|warm|hot|cold)\b', '', p_core).strip()
    item_base = re.sub(r'\b(aged|cheap|vintage|rare|imported|instant|sweet|fresh|warm|hot|cold)\b', '', item_low).strip()

    matches = (
        p_core in item_low or
        item_low in p_core or
        (bool(p_core_base) and p_core_base in item_low) or
        (bool(item_base) and item_base in p_core) or
        _matches_pattern(p_core, item_low) or
        _matches_pattern(item_low, p_core)
    )
    if not matches:
        return 0, ""

    if is_dislike:
        # Disliked gift penalty: scales from -3 to -5
        penalty = -3
        if any(w in item_low for w in ("offensive", "terrible", "stale", "spoiled", "rotten", "cheap")):
            penalty = -5
        return penalty, f"Dislikes gift: {item_name} ({penalty})"

    # Favorite gift bonus: scales with item tier / rarity / craftsmanship
    bonus = 3
    if any(w in item_low for w in ("vintage", "aged", "rare", "imported", "special edition", "elven", "royal", "handcrafted")):
        bonus = 5
    elif any(w in item_low for w in ("masterwork", "artisanal", "fine", "superior", "custom", "pristine")):
        bonus = 4
    elif any(w in item_low for w in ("legendary", "mythic", "ancient", "celestial", "relic", "heirloom")):
        bonus = 7

    return bonus, f"Loves gift: {item_name} (+{bonus})"


def calculate_social_affinity_delta(
    action: dict,
    npc_name: str,
    contact_data: dict,
    scene_npc_data: dict | None = None,
    is_target_npc: bool = True,
    outcome_narrative: str = "",
    social_impression_bonus: int = 0,
    social_impression_reason: str = "",
    gifted_item_meta: Mapping[str, Any] | None = None,
) -> Tuple[int, List[str], Dict[str, Any]]:
    """
    Deterministically calculates the social affinity delta for an action against an NPC.

    Returns:
        (final_delta, list_of_reasons, debug_breakdown)
    """
    reasons: List[str] = []
    breakdown: Dict[str, Any] = {
        "base_delta": 0,
        "traits_delta": 0,
        "preferences_delta": 0,
        "demeanor_dynamic_delta": 0,
        "turn_ons_offs_delta": 0,
        "act_prefs_delta": 0,
        "capped_delta": 0,
    }

    if not is_target_npc:
        # Bystander protection: uninvolved characters never lose affinity
        return 0, ["Bystander (no interaction)"], breakdown

    act_label = str(action.get("label") or action.get("text") or "").strip()
    act_low = act_label.lower()
    check_obj = action.get("check")

    # Determine action category / intent
    action_cat = str(action.get("action_category") or action.get("intent") or "").lower().strip()
    if not action_cat:
        parsed_intent = resolve_action_intent(action)
        action_cat = parsed_intent.category.value

    # Extract structured tone & trait alignment if emitted
    interaction_tone = str(action.get("interaction_tone") or "").strip().lower()
    trait_alignment = str(action.get("trait_alignment") or "").strip().lower()

    # Determine check tier
    tier = ""
    succeeded = True
    if check_obj:
        if isinstance(check_obj, dict):
            tier = str(check_obj.get("tier") or "").lower().strip()
            succeeded = bool(check_obj.get("succeeded", True))
        else:
            tier = str(getattr(check_obj, "tier", "") or "").lower().strip()
            succeeded = bool(getattr(check_obj, "succeeded", True))
    elif action.get("tier"):
        tier = str(action["tier"]).lower().strip()
        succeeded = action.get("success", True)

    stat = str(action.get("stat") or "").upper().strip()
    is_free_action = (not check_obj and not tier) or stat in ("NONE", "FREE") or tier in ("none", "free")

    # -------------------------------------------------------------------------
    # 1. BASELINE DELTA DETERMINATION
    # -------------------------------------------------------------------------
    base_delta = 0
    suggested = action.get("suggested_delta")
    if suggested is None:
        suggested = action.get("delta_score")
    if suggested is not None:
        try:
            suggested = int(suggested)
        except (ValueError, TypeError):
            suggested = None

    if is_free_action:
        # Priority 1-3: Structured LLM tone annotation
        if interaction_tone == "hostile":
            base_delta = -2
            reasons.append("Hostile / abrasive tone (-2)")
        elif interaction_tone in ("warm", "flirtatious"):
            base_delta = 1
            reasons.append("Warm / polite conversation (+1)")
        elif interaction_tone == "neutral":
            base_delta = 0
            reasons.append("Neutral dialogue choice (0)")
        # Priority 4: Fallback heuristic keyword checks with boundary guards
        elif matches_keyword_boundary(act_low, HOSTILE_DIALOGUE_KEYWORDS, allow_negated=False):
            base_delta = -2
            reasons.append("Hostile / abrasive tone (-2)")
        elif suggested is not None and suggested < 0:
            base_delta = max(-5, min(-1, suggested))
            reasons.append(f"Abrasive / displeasing remark ({base_delta})")
        elif matches_keyword_boundary(act_low, WARM_DIALOGUE_KEYWORDS, allow_negated=False):
            base_delta = 1
            reasons.append("Warm / polite conversation (+1)")
        else:
            # User decision: Neutral dialogue choices have 0 affinity gain/loss
            base_delta = 0
            reasons.append("Neutral dialogue choice (0)")
    else:
        rel_score = int((contact_data or {}).get("relationship_score", (contact_data or {}).get("score", 0)) or 0)
        is_meetup = bool(action.get("is_private_meetup") or (contact_data or {}).get("is_private_meetup"))
        if tier in ("crit_success", "critical_success"):
            if rel_score < 100:
                base_delta = 6
                reasons.append("Critical Success (+6)")
            else:
                base_delta = 5
                reasons.append("Critical Success (+5)")
        elif tier in ("success", "partial_success", "mixed_success") or succeeded:
            if rel_score < 50:
                base_delta = 4
                reasons.append("Check Success (+4)")
            elif rel_score < 150:
                base_delta = 3
                reasons.append("Check Success (+3)")
            else:
                base_delta = 2
                reasons.append("Check Success (+2)")
        elif tier in ("crit_fail", "critical_failure"):
            base_delta = -4
            reasons.append("Critical Failure (-4)")
        else:
            base_delta = -2
            reasons.append("Check Failure (-2)")

        if succeeded and is_meetup and is_target_npc:
            base_delta += 1
            reasons.append("Private Meetup / Date chemistry (+1)")

        # Major Social Milestone: Romantic Confession
        is_confession = (
            action_cat == IntentCategory.ROMANTIC_CONFESSION.value or
            str(action.get("intent", "")).lower() == "romantic_confession" or
            matches_keyword_boundary(act_low, ("confess your feelings", "pursue a romantic relationship", "be my girlfriend", "be my boyfriend"), allow_negated=False)
        )
        if is_confession and is_target_npc:
            if succeeded:
                c_bonus = 5 if tier in ("crit_success", "critical_success") else 4
                base_delta += c_bonus
                reasons.append(f"Romantic Confession Milestone (+{c_bonus})")
            else:
                c_penalty = -2
                base_delta += c_penalty
                reasons.append(f"Confession rejection / awkward blunder ({c_penalty})")

    breakdown["base_delta"] = base_delta

    # Extract combined character profile
    contact = contact_data or {}
    scene_npc = scene_npc_data or {}

    traits = (
        contact.get("unlocked_traits") or
        contact.get("traits") or
        scene_npc.get("traits") or
        []
    )
    prefs = (
        contact.get("preferences") or
        scene_npc.get("preferences") or
        []
    )
    appearance = (
        contact.get("appearance") or
        scene_npc.get("appearance") or
        {}
    )
    if not isinstance(appearance, dict):
        appearance = {}

    intimate_demeanor = str(appearance.get("intimate_demeanor") or "").strip()
    intimate_dynamic = str(appearance.get("intimate_dynamic") or appearance.get("dynamic") or "").strip()
    turn_ons = str(appearance.get("turn_ons") or appearance.get("desires_and_kinks") or "").strip()
    sensitive_spots = str(appearance.get("sensitive_spots") or "").strip()
    fetishes = str(appearance.get("fetishes") or "").strip()
    turn_offs = str(appearance.get("turn_offs") or "").strip()
    act_likes = str(appearance.get("act_likes") or "").strip()
    act_dislikes = str(appearance.get("act_dislikes") or "").strip()
    erotic_openness = str(appearance.get("erotic_openness") or appearance.get("openness") or "").strip().lower()

    # -------------------------------------------------------------------------
    # 2. CRITERION A: TRAITS ALIGNMENT
    # -------------------------------------------------------------------------
    traits_delta = 0
    clean_traits = [str(t.get("name") or t.get("trait") or t).lower().strip() if isinstance(t, dict) else str(t).lower().strip() for t in traits if t]

    if trait_alignment == "resonated":
        traits_delta += 1
        reasons.append("Trait alignment resonance (+1)")
    elif trait_alignment == "clashed":
        penalty = -2 if not succeeded else -1
        traits_delta += penalty
        reasons.append(f"Trait alignment clash ({penalty})")
    else:
        for t_name in clean_traits:
            t_def = get_trait(t_name)
            favored = (t_def.get("favored_stances") or []) if t_def else []
            disliked = (t_def.get("disliked_stances") or []) if t_def else []

            # Playful / Mischievous
            if any(kw in t_name for kw in ("playful", "mischievous", "brat")):
                if matches_keyword_boundary(act_low, ("playful", "tease", "challenge", "banter", "joke", "smirk", "wink"), allow_negated=False):
                    bonus = 1 if succeeded else 0
                    if bonus:
                        traits_delta += bonus
                        reasons.append(f"Playful trait resonance (+{bonus})")

            # Sensitive / Shy / Anxious
            elif any(kw in t_name for kw in ("sensitive", "shy", "anxious", "hesitant", "timid")):
                if matches_keyword_boundary(act_low, ("reassure", "gentle", "comfort", "softly", "patient", "safe"), allow_negated=False):
                    traits_delta += 1
                    reasons.append(f"{t_name.title()} favors gentle approach (+1)")
                elif matches_keyword_boundary(act_low, PRYING_INQUIRY_KEYWORDS, allow_negated=False) or matches_keyword_boundary(act_low, ("demand", "force", "blunt"), allow_negated=False):
                    penalty = -2 if not succeeded else -1
                    traits_delta += penalty
                    reasons.append(f"{t_name.title()} clashes with invasive/blunt approach ({penalty})")

            # Diligent / Studious / Scholarly
            elif any(kw in t_name for kw in ("diligent", "studious", "scholarly", "perfectionist")):
                if matches_keyword_boundary(act_low, ("study", "ledger", "archive", "library", "notes", "focus", "research", "work", "duty"), allow_negated=False):
                    traits_delta += 1
                    reasons.append(f"{t_name.title()} appreciates studious focus (+1)")
                elif matches_keyword_boundary(act_low, ("slack", "ditch", "ignore the book", "ignore work", "waste time"), allow_negated=False):
                    traits_delta -= 1
                    reasons.append(f"{t_name.title()} dislikes distractions (-1)")

            # Proud / Independent / Stoic
            elif any(kw in t_name for kw in ("proud", "independent", "stoic")):
                if matches_keyword_boundary(act_low, ("patronize", "baby", "little girl", "order around", "demand obedience", "belittle"), allow_negated=False):
                    traits_delta -= 2
                    reasons.append(f"{t_name.title()} resists patronizing command (-2)")

            # Trait favored/disliked stances from registry
            for fav in favored:
                if matches_keyword_boundary(act_low, fav, allow_negated=False) or _matches_pattern(fav, act_low):
                    if succeeded:
                        traits_delta += 1
                        reasons.append(f"Trait alignment: {t_name.title()} (+1)")
                        break
            for dis in disliked:
                if matches_keyword_boundary(act_low, dis, allow_negated=False) or _matches_pattern(dis, act_low):
                    penalty = -2 if not succeeded else -1
                    traits_delta += penalty
                    reasons.append(f"Trait clash: {t_name.title()} ({penalty})")
                    break

    breakdown["traits_delta"] = traits_delta

    # -------------------------------------------------------------------------
    # 3. CRITERION B: PREFERENCES & SOCIAL STANCES
    # -------------------------------------------------------------------------
    prefs_delta = 0
    gift_name = str(action.get("item_name") or "").strip()
    hit_disliked_gift = False
    disliked_gift_penalty = 0

    for p in prefs:
        p_clean = str(p).strip()
        p_low = p_clean.lower()

        # Physical Gift Evaluation
        if is_gift_item(p_clean) or action_cat == "gift_offer" or gift_name:
            target_gift = gift_name or act_label
            g_delta, g_reason = _calculate_gift_affinity(
                target_gift,
                p_clean,
                gifted_item_meta=gifted_item_meta,
            )
            if g_delta:
                if g_delta < 0:
                    hit_disliked_gift = True
                    disliked_gift_penalty = min(disliked_gift_penalty, g_delta)
                prefs_delta += g_delta
                reasons.append(g_reason)
                continue

        # Behavioral Likes (Stances)
        for s_id, s_data in SOCIAL_STANCES_LIKES.items():
            if s_data["label"].lower() in p_low or s_id in p_low or s_id.replace("_", " ") in p_low:
                triggers = s_data.get("triggers", [])
                if any(_matches_pattern(tr, act_low) for tr in triggers):
                    bonus = s_data.get("bonus", 2)
                    if not succeeded:
                        bonus = 1  # mitigated on failure
                    prefs_delta += bonus
                    reasons.append(f"{s_data['label']} (+{bonus})")
                    break

        # Behavioral Dislikes (Stances)
        for s_id, s_data in SOCIAL_STANCES_DISLIKES.items():
            if s_data["label"].lower() in p_low or s_id in p_low or s_id.replace("_", " ") in p_low or any(w in p_low for w in s_id.split("_") if len(w) >= 6):
                triggers = s_data.get("triggers", [])
                is_prying_stance = "prying" in s_id or "prying" in s_data["label"].lower()

                # Semantic check: disclosure inquiries into past experience trigger prying dislikes
                is_prying_act = (
                    interaction_tone == "prying" or
                    action_cat == IntentCategory.DISCLOSURE_INQUIRY.value or
                    matches_keyword_boundary(act_low, PRYING_INQUIRY_KEYWORDS, allow_negated=False)
                )

                if (is_prying_stance and is_prying_act) or any(_matches_pattern(tr, act_low) for tr in triggers):
                    penalty = s_data.get("penalty", -3)
                    # If check succeeded, soften clash; if failed, apply full sting
                    if succeeded:
                        penalty = max(-2, penalty + 1)
                    prefs_delta += penalty
                    reasons.append(f"{s_data['label']} ({penalty})")
                    break

    if (
        isinstance(gifted_item_meta, Mapping)
        and not hit_disliked_gift
        and (action_cat == "gift_offer" or bool(gift_name))
    ):
        raw_tags = gifted_item_meta.get("tags") or ()
        gift_tags_low = (
            {str(t).strip().lower() for t in raw_tags if str(t).strip()}
            if isinstance(raw_tags, (list, tuple, set))
            else set()
        )
        fest_gift_b = int(gifted_item_meta.get("social_affinity_bonus") or 0)
        if fest_gift_b <= 0 and (
            "festival_gift" in gift_tags_low or bool(gifted_item_meta.get("festival_gift"))
        ):
            fest_gift_b = 2
        fest_gift_b = min(5, max(0, fest_gift_b))
        if fest_gift_b > 0:
            prefs_delta += fest_gift_b
            reasons.append(f"Seasonal festival keepsake bonus (+{fest_gift_b})")

    # Topic & Hobby Alignment (Spec §3.5: +1/+2 on liked topic/hobby match, -2 on disliked clash)
    topic_hobby_delta = 0
    explicit_topic_align = str(action.get("topic_alignment") or "").strip().lower()
    raw_topic_id = str(action.get("social_topic_id") or action.get("topic_id") or "").strip().lower()
    raw_hobbies = action.get("_matched_hobbies") or ()
    matched_hobbies_in = (
        [str(h).strip().lower() for h in raw_hobbies if str(h or "").strip()]
        if isinstance(raw_hobbies, (list, tuple, set))
        else []
    )
    if explicit_topic_align or raw_topic_id or matched_hobbies_in:
        from mechanics.characters.traits import derive_npc_hobbies_and_topics, resolve_topic_id

        derived_ht = derive_npc_hobbies_and_topics(
            {**scene_npc, **contact, "name": npc_name or contact.get("name") or scene_npc.get("name") or ""},
            scenario=str(action.get("scenario") or contact.get("scenario") or scene_npc.get("scenario") or "fantasy"),
        )
        npc_hobbies = set(derived_ht.get("hobbies") or ())
        npc_liked = set(derived_ht.get("liked_topics") or ())
        npc_disliked = set(derived_ht.get("disliked_topics") or ())
        canon_tid = resolve_topic_id(raw_topic_id) if raw_topic_id else ""
        hit_liked_topic = bool(canon_tid and canon_tid in npc_liked)
        hit_disliked_topic = bool(canon_tid and canon_tid in npc_disliked)
        hit_hobby = bool(matched_hobbies_in and (set(matched_hobbies_in) & npc_hobbies))
        if explicit_topic_align in ("disliked", "dislike") or hit_disliked_topic:
            topic_hobby_delta = -2
            prefs_delta += topic_hobby_delta
            reasons.append("Disliked topic clash (-2)")
        elif (
            explicit_topic_align in ("liked", "like", "hobby")
            or hit_liked_topic
            or hit_hobby
        ) and (succeeded or (is_free_action and base_delta >= 0)):
            if tier in ("crit_success", "critical_success") or (hit_liked_topic and hit_hobby):
                topic_hobby_delta = 2
            else:
                topic_hobby_delta = 1
            prefs_delta += topic_hobby_delta
            reasons.append(f"Liked topic/hobby resonance (+{topic_hobby_delta})")

    breakdown["topic_hobby_delta"] = topic_hobby_delta
    breakdown["preferences_delta"] = prefs_delta
    breakdown["hit_disliked_gift"] = bool(hit_disliked_gift)

    from mechanics.intimacy import (
        evaluate_environmental_turn_offs,
        is_turn_off_triggered,
        match_act_preferences,
        match_desires_and_kinks,
        match_sensitive_spots,
        normalize_demeanor_id,
        normalize_dynamic_id,
    )

    # -------------------------------------------------------------------------
    # 4. CRITERION C: INTIMATE DEMEANOR & DYNAMICS ALIGNMENT
    # -------------------------------------------------------------------------
    dem_dyn_delta = 0
    dem_low = intimate_demeanor.lower()
    dyn_low = intimate_dynamic.lower()

    # Demeanor evaluation (canonical 7 IDs with legacy substring fallback)
    dem_id = normalize_demeanor_id(intimate_demeanor, default="")
    if not dem_id and dem_low:
        if "playful" in dem_low or "bantering" in dem_low:
            dem_id = "witty"
        elif "hesitant" in dem_low or "flustered" in dem_low:
            dem_id = "bashful"
        elif "poised" in dem_low or "articulate" in dem_low:
            dem_id = "composed"
        elif "blunt" in dem_low or "direct" in dem_low:
            dem_id = "candid"
        elif "soft" in dem_low or "affectionate" in dem_low:
            dem_id = "tender"
        elif "passionate" in dem_low or "vocal" in dem_low:
            dem_id = "ardent"
        elif any(k in dem_low for k in ("sultry", "seductive", "husky")):
            dem_id = "sultry"

    if dem_id == "bashful":
        if matches_keyword_boundary(act_low, ("reassure", "slowly", "softly", "gently", "patient"), allow_negated=False):
            dem_dyn_delta += 1
            reasons.append("Resonates with Bashful demeanor (+1)")
        elif matches_keyword_boundary(act_low, PRYING_INQUIRY_KEYWORDS, allow_negated=False):
            dem_dyn_delta -= 1
            reasons.append("Pressures Bashful demeanor (-1)")
    elif dem_id in _DEMEANOR_RESONANCE:
        dem_kws, dem_reason = _DEMEANOR_RESONANCE[dem_id]
        if matches_keyword_boundary(act_low, dem_kws, allow_negated=False):
            dem_dyn_delta += 1
            reasons.append(dem_reason)

    # Dynamic evaluation (canonical 7 IDs first so Surrendering never falls through to Unhurried)
    dyn_id = normalize_dynamic_id(intimate_dynamic, default="")
    if not dyn_id and dyn_low:
        if "surrenders control" in dyn_low or "eagerly receptive" in dyn_low:
            dyn_id = "surrendering"
        elif "dominant" in dyn_low or "boldly proactive" in dyn_low:
            dyn_id = "commanding"
        elif "insatiable" in dyn_low or "high-drive" in dyn_low:
            dyn_id = "voracious"
        elif "yielding" in dyn_low or "gentle" in dyn_low:
            dyn_id = "unhurried"
        elif "service" in dyn_low or "pamper" in dyn_low:
            dyn_id = "devoted"
        elif "brat" in dyn_low:
            dyn_id = "provocateur"
        elif "switch" in dyn_low:
            dyn_id = "reciprocal"

    if dyn_id == "commanding":
        if matches_keyword_boundary(act_low, ("yield", "surrender", "receptive", "let her lead", "let him lead", "follow lead", "let them lead"), allow_negated=False):
            if succeeded:
                dem_dyn_delta += 1
                reasons.append("Matches dynamic: receptive to their lead (+1)")
        elif not succeeded and matches_keyword_boundary(act_low, ("command", "force", "overpower"), allow_negated=False):
            dem_dyn_delta -= 1
            reasons.append("Clashes with commanding dynamic on failed check (-1)")
    elif dyn_id in _DYNAMIC_RESONANCE:
        dyn_kws, dyn_reason = _DYNAMIC_RESONANCE[dyn_id]
        if matches_keyword_boundary(act_low, dyn_kws, allow_negated=False):
            if succeeded:
                dem_dyn_delta += 1
                reasons.append(dyn_reason)

    breakdown["demeanor_dynamic_delta"] = dem_dyn_delta

    # -------------------------------------------------------------------------
    # 5. CRITERION D: SENSITIVE SPOTS, DESIRES & KINKS, & TURN-OFFS
    # -------------------------------------------------------------------------
    to_delta = 0

    m_spots = match_sensitive_spots(act_low, sensitive_spots)
    m_desires, m_kinks = match_desires_and_kinks(act_low, turn_ons, fetishes)
    if m_spots or m_desires or m_kinks:
        if m_kinks:
            trig_label = m_kinks[0]
            hit_bonus = 3 if succeeded else 0
        else:
            trig_label = re.sub(r'\([^)]*\)', '', (m_spots or m_desires)[0]).strip()
            hit_bonus = 2 if succeeded else 0
        if hit_bonus:
            to_delta += hit_bonus
            reasons.append(f"Turn-on triggered: {trig_label.title()} (+{hit_bonus})")
        else:
            to_delta -= 1
            reasons.append(f"Turn-on botched on failed check: {trig_label.title()} (-1)")

    # Turn-offs check (action text + context-strict environmental turn-offs)
    hit_turn_off = False
    if turn_offs and turn_offs.lower() not in ("none", "unknown"):
        env_offs = evaluate_environmental_turn_offs(
            turn_offs,
            player_is_bloodied=bool(action.get("player_is_bloodied")),
            has_bystanders=bool(action.get("has_bystanders")),
            intent_category=action_cat,
            is_active_intimacy=bool(action.get("is_active_intimacy")),
            action_text=act_low,
        )
        hit_turn_off = is_turn_off_triggered(act_label, turn_offs, act_likes or turn_ons) or bool(env_offs)
        if hit_turn_off:
            penalty = -4 if not succeeded else -2
            to_delta += penalty
            reasons.append(f"Turn-off triggered: {turn_offs} ({penalty})")

    breakdown["turn_ons_offs_delta"] = to_delta

    # -------------------------------------------------------------------------
    # 6. CRITERION E: INTIMATE PREFERENCES & EROTIC OPENNESS
    # -------------------------------------------------------------------------
    act_delta = 0
    sub_intent_str = str(action.get("sub_intent") or "").strip().lower()
    choice_pref_ids_aff = action.get("pref_ids") or action.get("choice_pref_ids")
    scene_pos_aff = str(action.get("scene_position") or "").strip()
    liked_hits, disliked_hits = match_act_preferences(
        act_low,
        act_likes,
        act_dislikes,
        sub_intent=sub_intent_str,
        scene_position=scene_pos_aff,
        choice_pref_ids=choice_pref_ids_aff,
    )
    for lh in liked_hits:
        bonus = 2 if succeeded else 1
        act_delta += bonus
        reasons.append(f"Favored intimate act: {lh} (+{bonus})")
    for dh in disliked_hits:
        penalty = -2 if not succeeded else -1
        act_delta += penalty
        reasons.append(f"Disliked intimate act: {dh} ({penalty})")

    # Erotic Openness Modesty Guard (canonical tier + With-You Comfort)
    is_intimate_action = action_cat in (
        IntentCategory.INTIMATE_ACT.value,
        IntentCategory.DISCLOSURE_INQUIRY.value
    ) or matches_keyword_boundary(act_low, PRYING_INQUIRY_KEYWORDS, allow_negated=False)

    if is_intimate_action and erotic_openness:
        from mechanics.intimacy import compute_with_you_comfort, normalize_openness_tier

        op_tier = normalize_openness_tier(erotic_openness)
        rel_score_aff = int(contact.get("relationship_score", contact.get("score", 0)) or 0)
        rel_track_aff = str(contact.get("relationship_track") or contact.get("track") or "platonic")
        shared_cnt_aff = int(
            (contact.get("shared_intimacy_stats") or {}).get("shared_encounters")
            or len(contact.get("gameplay_intimate_events") or [])
            or 0
        )
        comfort_aff = compute_with_you_comfort(
            op_tier,
            relationship_score=rel_score_aff,
            relationship_track=rel_track_aff,
            shared_intimate_count=shared_cnt_aff,
            is_hostile=(str(contact.get("disposition") or "").lower() == "hostile"),
        )
        if op_tier == "prude" and comfort_aff["stage"] == "guarded":
            penalty = -2 if not succeeded else -1
            act_delta += penalty
            reasons.append(f"Modest/prude demeanor recoils at premature intimacy ({penalty})")
        elif op_tier in ("bold", "shameless"):
            # Receptive to bold/shameless banter and direct spark, no penalty
            if succeeded and act_delta >= 0:
                act_delta += 1
                reasons.append(f"Matches {op_tier} openness (+1)")

    breakdown["act_prefs_delta"] = act_delta

    # -------------------------------------------------------------------------
    # 7. TOTAL SUM, BOUNDING & CHECK CONSTRAINTS
    # -------------------------------------------------------------------------
    impression_delta = 0
    eff_imp_bonus = int(social_impression_bonus or action.get("social_impression_bonus") or 0)
    eff_imp_reason = str(social_impression_reason or action.get("social_impression_reason") or "").strip()
    if eff_imp_bonus > 0 and succeeded and not hit_turn_off:
        is_positive_social = (
            (base_delta + traits_delta + prefs_delta + dem_dyn_delta + to_delta + act_delta) > 0
            or action_cat in (
                IntentCategory.ROMANTIC_CONFESSION.value,
                IntentCategory.SOCIAL_INVITE.value,
                IntentCategory.AFFECTION_TOUCH.value,
                IntentCategory.INTIMATE_ACT.value,
                IntentCategory.GIFT_OFFER.value,
            )
            or interaction_tone in ("warm", "flirtatious")
        )
        if is_positive_social:
            impression_delta = eff_imp_bonus
            reasons.append(
                f"{eff_imp_reason} (+{impression_delta})"
                if eff_imp_reason
                else f"Stylish outfit / venue impression (+{impression_delta})"
            )
    breakdown["impression_delta"] = impression_delta

    raw_sum = (
        base_delta +
        traits_delta +
        prefs_delta +
        dem_dyn_delta +
        to_delta +
        act_delta +
        impression_delta
    )

    final_delta = raw_sum

    # Trait Multipliers (affinity_gain_mult, affinity_loss_mult)
    gain_mult = 1.0
    loss_mult = 1.0
    for t_name in clean_traits:
        t_def = get_trait(t_name)
        if t_def:
            gain_mult *= t_def.get("affinity_gain_mult", 1.0)
            loss_mult *= t_def.get("affinity_loss_mult", 1.0)

    has_modifiers = bool(traits_delta or prefs_delta or dem_dyn_delta or to_delta or act_delta)
    if has_modifiers:
        if final_delta > 0 and gain_mult != 1.0:
            final_delta = max(1, round(final_delta * gain_mult))
            reasons.append(f"Trait gain multiplier ({gain_mult:.2f}x)")
        elif final_delta < 0 and loss_mult != 1.0:
            final_delta = min(-1, round(final_delta * loss_mult))
            reasons.append(f"Trait loss multiplier ({loss_mult:.2f}x)")

    # Per-category trait affinity multiplier (Spec §5.2)
    raw_social_cat = str(action.get("social_category") or action.get("category") or "").strip().lower()
    cat_aff_mult = 1.0
    if raw_social_cat and final_delta > 0:
        from mechanics.social.conversation.social_profile import LEGACY_TO_SOCIAL_CATEGORY

        canon_cat = LEGACY_TO_SOCIAL_CATEGORY.get(raw_social_cat, raw_social_cat)
        if canon_cat in ("friendly", "funny", "deep", "flirty", "bold", "lewd"):
            for t_name in clean_traits:
                t_def = get_trait(t_name)
                c_mod = ((t_def or {}).get("category_modifiers") or {}).get(canon_cat)
                if isinstance(c_mod, Mapping):
                    cat_aff_mult *= float(c_mod.get("aff_mult", 1.0))
            cat_aff_mult = max(0.70, min(1.45, cat_aff_mult))
            if abs(cat_aff_mult - 1.0) > 1e-6:
                final_delta = max(1, round(final_delta * cat_aff_mult))
                reasons.append(f"Trait {canon_cat} affinity multiplier ({cat_aff_mult:.2f}x)")
    breakdown["category_aff_mult"] = round(cat_aff_mult, 3)

    # Rule 1: Check Failure Hard Ceiling
    # A failed check CANNOT yield positive affinity gain. Capped at <= 0.
    breakdown["cha_fail_cushion"] = 0
    if not is_free_action and not succeeded:
        final_delta = min(0, final_delta)
        is_covert_ab = bool(action.get("is_covert_ability"))
        cha_cushioned = False
        if is_covert_ab:
            backfire_floor = -6 if tier in ("crit_fail", "critical_failure") else -4
            final_delta = min(final_delta, backfire_floor)
            reasons.append(f"Covert ability manipulation detected ({backfire_floor})")
        elif (
            stat == "CHA"
            and tier not in ("crit_fail", "critical_failure")
            and interaction_tone not in ("hostile", "cruel")
            and not action.get("is_cruel")
            and final_delta < 0
        ):
            final_delta = min(0, final_delta + 1)
            cha_cushioned = True
            breakdown["cha_fail_cushion"] = 1
            reasons.append("CHA social poise cushions non-critical failure (+1)")
        # Ensure that a failed check results in an affinity loss (at least -1) unless heavily cushioned
        if final_delta == 0 and not is_free_action and not cha_cushioned:
            final_delta = -1

    # Rule 2: Check Success Floor
    # A successful check guarantees >= +1 affinity gain unless an explicit turn-off was triggered or disliked gift/clash occurred
    if not is_free_action and succeeded:
        if hit_disliked_gift:
            final_delta = min(disliked_gift_penalty, final_delta)
        elif hit_turn_off:
            final_delta = min(0, final_delta)
        elif raw_sum <= 0 and (prefs_delta < 0 or traits_delta < 0):
            final_delta = min(0, final_delta)
        else:
            final_delta = max(1, final_delta)
            cat_low = str(action.get("category") or action.get("social_category") or "").strip().lower()
            if (
                cat_low == "friction_rivalry"
                and not action.get("is_cruel")
                and interaction_tone != "cruel"
                and any(
                    tok in " ".join(clean_traits).lower()
                    for tok in ("proud", "rebellious", "delinquent", "stoic", "competitive", "tsundere", "defiant", "blunt", "stubborn", "bold")
                )
            ):
                final_delta = max(2, final_delta + 1)
                reasons.append("Grudging respect from proud/defiant temperament (+1)")

    # Rule 3: Single-turn clamp [-10, 18]
    final_delta = max(-10, min(18, final_delta))
    breakdown["capped_delta"] = final_delta

    return final_delta, reasons, breakdown

