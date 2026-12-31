from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple

import db
from db import adb
import llm_client
from content import scenario_data
from game_engine.prompts.narration_contract import (
    build_examine_style_directive,
    resolve_style_and_pacing,
)
from mechanics.narrative.scene.examine import build_examine_snapshot, scrub_examine_prose
from mechanics.world.locations.seeds import get_player_anchor_record

log = logging.getLogger(__name__)

_MAX_CACHE_ENTRIES = 256
_MAX_EPOCH_ENTRIES = 4096
_CACHE_TTL_SEC = 1800.0

_CACHE_LOCK = threading.Lock()
_EXAMINE_CACHE: "OrderedDict[Tuple[Any, ...], Tuple[float, str]]" = OrderedDict()
_INFLIGHT_LOCKS: Dict[Tuple[Any, ...], asyncio.Lock] = {}
_INFLIGHT_WAITERS: Dict[Tuple[Any, ...], int] = {}
_SESSION_EPOCHS: "OrderedDict[int, int]" = OrderedDict()


def invalidate_examine_cache(session_id: int) -> None:
    """Purges cached Examine prose for a session when state changes (turn, stealth, rollback)."""
    try:
        sid = int(session_id)
    except (TypeError, ValueError):
        return
    with _CACHE_LOCK:
        _SESSION_EPOCHS[sid] = _SESSION_EPOCHS.get(sid, 0) + 1
        _SESSION_EPOCHS.move_to_end(sid)
        while len(_SESSION_EPOCHS) > _MAX_EPOCH_ENTRIES:
            _SESSION_EPOCHS.popitem(last=False)
        stale_keys = [k for k in list(_EXAMINE_CACHE.keys()) if k and k[0] == sid]
        for k in stale_keys:
            _EXAMINE_CACHE.pop(k, None)
        stale_locks = [
            k for k in list(_INFLIGHT_LOCKS.keys())
            if isinstance(k, tuple) and len(k) == 2 and isinstance(k[1], tuple) and k[1] and k[1][0] == sid
        ]
        for k in stale_locks:
            if _INFLIGHT_WAITERS.get(k, 0) <= 0 and not _INFLIGHT_LOCKS[k].locked():
                _INFLIGHT_LOCKS.pop(k, None)
                _INFLIGHT_WAITERS.pop(k, None)


def _clear_examine_cache_all() -> None:
    """Test helper to clear all cached Examine prose."""
    with _CACHE_LOCK:
        _EXAMINE_CACHE.clear()
        _INFLIGHT_LOCKS.clear()
        _INFLIGHT_WAITERS.clear()
        _SESSION_EPOCHS.clear()


_register_rb_hook = getattr(db, "register_session_rollback_hook", None)
if callable(_register_rb_hook):
    _register_rb_hook(invalidate_examine_cache)

_EXAMINE_PACING_GUIDANCE: Dict[str, str] = {
    "concise": "Write 1 punchy paragraph (60 to 110 words total) as a tight single-beat snapshot.",
    "adaptive": (
        "Write 1 to 2 paragraphs (100 to 170 words total), scaling naturally to room density "
        "— compact for sparse rooms, fuller for crowded or clue-rich rooms."
    ),
    "novelistic": "Write 2 to 3 unhurried paragraphs (150 to 260 words total) of atmospheric observation.",
}

_EXAMINE_PACING_MAX_TOKENS: Dict[str, int] = {
    "concise": 650,
    "adaptive": 800,
    "novelistic": 1000,
}


def _resolve_examine_style_and_pacing(
    session: Optional[Dict[str, Any]],
    user_settings: Optional[Dict[str, Any]],
) -> Tuple[str, str]:
    """Resolve effective (style, pacing) for Examine with user_settings overriding session."""
    u_set = user_settings if isinstance(user_settings, dict) else {}
    sess = session if isinstance(session, dict) else {}
    raw_style = (
        u_set.get("verbosity")
        or u_set.get("narrative_style")
        or sess.get("verbosity")
        or sess.get("narrative_style")
    )
    raw_pacing = (
        u_set.get("narrative_pacing")
        or u_set.get("pacing")
        or sess.get("narrative_pacing")
        or sess.get("pacing")
    )
    raw_dialogue = u_set.get("dialogue_mode") or sess.get("dialogue_mode")
    eff_style, eff_pacing, _ = resolve_style_and_pacing(
        verbosity=str(raw_style) if raw_style is not None else None,
        narrative_pacing=str(raw_pacing) if raw_pacing is not None else None,
        dialogue_mode=str(raw_dialogue) if raw_dialogue is not None else None,
    )
    return eff_style, eff_pacing


def _normalize_examine_pacing(
    session: Optional[Dict[str, Any]],
    user_settings: Optional[Dict[str, Any]],
) -> str:
    """Resolve effective examine pacing ('concise' | 'adaptive' | 'novelistic') from settings or session."""
    _, eff_pacing = _resolve_examine_style_and_pacing(session, user_settings)
    return eff_pacing


def _make_examine_cache_key(
    session: Dict[str, Any],
    snapshot: Dict[str, Any],
    user_id: int,
    user_settings: Optional[Dict[str, Any]],
    *,
    raw_props_state: Optional[Dict[str, Any]] = None,
) -> Tuple[Any, ...]:
    sid = int(session.get("id") or snapshot.get("session_id") or 0)
    turn_num = int(session.get("turn_count") or len(session.get("history") or []) or 0)
    env = snapshot.get("environment") or {}
    loc = str(env.get("location") or "")
    sub_loc = str(env.get("sub_location") or "")
    anchor_rec = get_player_anchor_record(session, user_id=user_id)
    focal_point = (
        str(env.get("focal_point") or ""),
        str(session.get("focal_point") or ""),
        str(anchor_rec.get("focal_point") or ""),
        str(anchor_rec.get("anchor_prop_slug") or ""),
        bool(anchor_rec.get("cover_active")),
    )
    node_id = str(session.get("current_node_id") or "")
    lang = str(
        (user_settings or {}).get("narration_language")
        or (user_settings or {}).get("language")
        or session.get("narration_language")
        or session.get("language")
        or "en"
    ).strip().lower()
    eff_style, pacing = _resolve_examine_style_and_pacing(session, user_settings)
    st_blk = snapshot.get("stealth_and_epistemic") or {}
    stealth_sig = (
        bool(st_blk.get("is_hidden")),
        str(st_blk.get("alert_level") or ""),
        int(st_blk.get("detection_meter") or 0),
    )
    enemies_sig = tuple(
        (
            str(e.get("name") or ""),
            str(e.get("condition_label") or ""),
            tuple(e.get("status_effects") or ()),
            str(e.get("intent") or ""),
            tuple(e.get("weaknesses") or ()),
            tuple(e.get("resistances") or ()),
            tuple(e.get("immunities") or ()),
        )
        for e in (snapshot.get("combat_intel") or [])
    )
    npcs_sig = tuple(
        (
            str(n.get("name") or ""),
            str(n.get("activity") or ""),
            str(n.get("posture") or ""),
            str(n.get("holding") or ""),
        )
        for n in (snapshot.get("present_npcs") or [])
    )
    objects_sig = tuple(
        (
            str(o.get("display_name") or ""),
            str(o.get("description") or ""),
            str(o.get("kind") or ""),
        )
        for o in (snapshot.get("objects") or [])
    )
    clues_sig = tuple(
        (
            str(c.get("title") or ""),
            str(c.get("lead_text") or ""),
            str(c.get("category") or ""),
        )
        for c in (snapshot.get("clues") or [])
    )
    room_props_sig = tuple(
        (
            str(rp.get("slug") or ""),
            bool(rp.get("is_searched")),
            bool(rp.get("is_looted")),
            bool(rp.get("cover_active")),
            bool(rp.get("disturbed")),
            tuple(rp.get("anchored_npcs") or ()),
        )
        for rp in (snapshot.get("room_props") or [])
        if isinstance(rp, dict)
    )
    if raw_props_state is None:
        raw_props_state = {}
        in_running_loop = False
        try:
            asyncio.get_running_loop()
            in_running_loop = True
        except RuntimeError:
            in_running_loop = False
        if sid and node_id and not in_running_loop:
            try:
                raw_props_state = db.get_world_node_props_state(sid, node_id) or {}
            except Exception:
                raw_props_state = {}
    raw_props_sig = json.dumps(raw_props_state, sort_keys=True, default=str) if raw_props_state else ""
    return (
        sid,
        turn_num,
        loc,
        sub_loc,
        focal_point,
        node_id,
        int(user_id),
        str(snapshot.get("per_tier") or "medium"),
        str(snapshot.get("scene_mode") or "exploration"),
        lang,
        eff_style,
        pacing,
        bool(snapshot.get("show_enemy_hp", True)),
        bool(snapshot.get("show_enemy_intent", True)),
        stealth_sig,
        enemies_sig,
        npcs_sig,
        objects_sig,
        clues_sig,
        room_props_sig,
        raw_props_sig,
    )


def _get_cached_prose(cache_key: Tuple[Any, ...]) -> Optional[str]:
    with _CACHE_LOCK:
        entry = _EXAMINE_CACHE.get(cache_key)
        if not entry:
            return None
        ts, prose = entry
        if (time.monotonic() - ts) > _CACHE_TTL_SEC:
            _EXAMINE_CACHE.pop(cache_key, None)
            return None
        _EXAMINE_CACHE.move_to_end(cache_key)
        return prose


def _store_cached_prose_unlocked(cache_key: Tuple[Any, ...], prose: str) -> None:
    if not prose:
        return
    _EXAMINE_CACHE[cache_key] = (time.monotonic(), prose)
    _EXAMINE_CACHE.move_to_end(cache_key)
    while len(_EXAMINE_CACHE) > _MAX_CACHE_ENTRIES:
        _EXAMINE_CACHE.popitem(last=False)


def _store_cached_prose(cache_key: Tuple[Any, ...], prose: str) -> None:
    if not prose:
        return
    with _CACHE_LOCK:
        _store_cached_prose_unlocked(cache_key, prose)


def _build_examine_prompts(
    session: Dict[str, Any],
    snapshot: Dict[str, Any],
    char: Dict[str, Any],
    user_settings: Optional[Dict[str, Any]],
) -> Tuple[str, str]:
    sess_for_lang = dict(session or {})
    if isinstance(user_settings, dict):
        if user_settings.get("narration_language"):
            sess_for_lang["narration_language"] = user_settings["narration_language"]
        if user_settings.get("language"):
            sess_for_lang.setdefault("language", user_settings["language"])
    if isinstance(char, dict) and char.get("gender"):
        sess_for_lang.setdefault("lead_character_gender", char["gender"])

    eff_style, pacing = _resolve_examine_style_and_pacing(session, user_settings)
    sess_for_lang["verbosity"] = eff_style
    sess_for_lang["narrative_pacing"] = pacing

    lang_block = ""
    try:
        from game_engine.prompts.prompt_layout import build_language_directive
        lang_block = build_language_directive(sess_for_lang, kind="opening")
    except Exception:
        lang_block = ""

    per_tier = str(snapshot.get("per_tier") or "medium")
    per_guidance = {
        "low": "Focus strictly on obvious surface sights, broad layout, and openly visible people or items.",
        "medium": "Note clear spatial details plus subtle posture cues, ambient sounds, and visible mood tells listed in the snapshot.",
        "high": "Highlight fine environmental textures, tactical vantage points, subtle body-language tells, and revealed vulnerabilities.",
        "keen": "Deliver razor-sharp observational clarity across spatial geometry, micro-expressions, sound cues, and tactical angles.",
    }.get(per_tier, "Describe the immediate surroundings accurately.")

    pacing_rule = _EXAMINE_PACING_GUIDANCE[pacing]
    style_directive = build_examine_style_directive(eff_style, pacing)

    system_prompt = (
        "You are an observational narrator describing ONLY what the protagonist perceives right now during a quick look around.\n"
        "Strict Rules:\n"
        f"- {pacing_rule}\n"
        f"- {style_directive}\n"
        "- Ground every single detail strictly in the structured snapshot JSON below. NEVER invent new rooms, doors, loot, enemies, or secrets.\n"
        "- NEVER reveal hidden secrets, unrevealed NPC traits, game-mechanic terms, HP/MP numbers, dice percentages, DC integers, JSON tags, or choice lists.\n"
        "- Do NOT advance time, resolve actions, or add headings like Title/Choices.\n"
        f"- Perception insight guidance: {per_guidance}\n"
    )
    if lang_block:
        system_prompt += (
            f"\n{lang_block}\n"
            "- Output plain narrative prose ONLY (ignore any JSON key / choice formatting mentioned in the language block)."
        )

    safe_payload = {
        "scene_mode": snapshot.get("scene_mode"),
        "environment": snapshot.get("environment"),
        "present_npcs": snapshot.get("present_npcs"),
        "objects": [
            {k: o.get(k) for k in ("display_name", "description", "kind")}
            for o in (snapshot.get("objects") or [])
        ],
        "room_props": [
            {
                k: rp.get(k)
                for k in (
                    "name",
                    "archetype",
                    "is_hiding_spot",
                    "cover_tier",
                    "is_searched",
                    "is_looted",
                    "cover_active",
                    "disturbed",
                    "anchored_npcs",
                )
            }
            for rp in (snapshot.get("room_props") or [])
            if isinstance(rp, dict)
        ],
        "clues": [
            {k: c.get(k) for k in ("title", "lead_text", "category")}
            for c in (snapshot.get("clues") or [])
        ],
        "stealth_and_epistemic": snapshot.get("stealth_and_epistemic"),
        "combat_intel": [
            {k: e.get(k) for k in ("name", "condition_label", "status_effects", "intent", "weaknesses", "resistances", "immunities")}
            for e in (snapshot.get("combat_intel") or [])
        ],
    }
    user_prompt = (
        "Render a grounded sensory observation of this scene from the snapshot below:\n"
        f"{json.dumps(safe_payload, ensure_ascii=False)}"
    )
    return system_prompt, user_prompt


async def get_examine_payload(
    session_id: int,
    user_id: int,
    *,
    include_prose: bool = False,
) -> Dict[str, Any]:
    """
    Zero-turn inspection entrypoint for FastAPI GET /api/adventure/examine.
    When include_prose=False, returns instant live structured state + cached prose if already warm.
    When include_prose=True, generates and caches concise sensory prose scoped to current turn/state.
    """
    def _hydrate_examine_bundle() -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
        with db.ReadUnitOfWork():
            session_row = db.get_session(int(session_id))
            if not session_row:
                raise LookupError("Session not found")
            sess = dict(session_row)
            u_settings = db.get_settings(int(user_id)) or {}
            char_row = db.get_character(int(user_id), int(session_id), settings=u_settings)
            if not char_row:
                char_row = db.get_character(int(user_id), settings=u_settings)
            ch = dict(char_row) if char_row else {"user_id": int(user_id), "per_": 5}
            snap = build_examine_snapshot(
                sess,
                ch,
                user_settings=u_settings,
                user_id=int(user_id),
            )
            cur_nid = str(sess.get("current_node_id") or "").strip()
            props_st = db.get_world_node_props_state(int(session_id), cur_nid) or {} if cur_nid else {}
            return sess, ch, u_settings, snap, props_st

    sid_int = int(session_id)
    with _CACHE_LOCK:
        start_epoch = _SESSION_EPOCHS.get(sid_int, 0)
    session, char, user_settings, snapshot, props_st = await adb(_hydrate_examine_bundle)

    cache_key = _make_examine_cache_key(
        session,
        snapshot,
        int(user_id),
        user_settings,
        raw_props_state=props_st,
    )
    cached_prose = _get_cached_prose(cache_key)
    if cached_prose:
        snapshot["narrative_prose"] = cached_prose
        snapshot["prose_ready"] = True
        snapshot["prose_cached"] = True
        return snapshot

    if not include_prose:
        snapshot["narrative_prose"] = None
        snapshot["prose_ready"] = False
        snapshot["prose_cached"] = False
        return snapshot

    lock_key = (id(asyncio.get_running_loop()), cache_key)
    with _CACHE_LOCK:
        lock = _INFLIGHT_LOCKS.get(lock_key)
        if lock is None:
            lock = asyncio.Lock()
            _INFLIGHT_LOCKS[lock_key] = lock
        _INFLIGHT_WAITERS[lock_key] = _INFLIGHT_WAITERS.get(lock_key, 0) + 1
    try:
        async with lock:
            cached_after = _get_cached_prose(cache_key)
            if cached_after:
                snapshot["narrative_prose"] = cached_after
                snapshot["prose_ready"] = True
                snapshot["prose_cached"] = True
                return snapshot

            with _CACHE_LOCK:
                is_stale_epoch = _SESSION_EPOCHS.get(sid_int, 0) != start_epoch
            if is_stale_epoch:
                snapshot["narrative_prose"] = snapshot.get("fallback_prose") or ""
                snapshot["prose_ready"] = True
                snapshot["prose_cached"] = False
                return snapshot

            scen_key = str(session.get("scenario") or char.get("scenario") or "fantasy")
            is_nsfw = bool(scenario_data.uses_nsfw_model(scen_key))
            eff_pacing = _normalize_examine_pacing(session, user_settings)
            examine_max_tokens = _EXAMINE_PACING_MAX_TOKENS.get(eff_pacing, 800)
            sys_prompt, usr_prompt = _build_examine_prompts(session, snapshot, char, user_settings)

            prose_text = ""
            try:
                with llm_client.bind_llm_session(sid_int):
                    raw_resp = await llm_client.call_llm_text(
                        sys_prompt,
                        usr_prompt,
                        max_tokens=examine_max_tokens,
                        retries=1,
                        is_nsfw=is_nsfw,
                        use_utility=False,
                        timeout=18.0,
                        suppress_cot=True,
                    )
                prose_text = scrub_examine_prose(raw_resp)
            except Exception as exc:
                log.warning("Examine async prose generation failed (falling back): %s", exc)
                prose_text = ""

            if prose_text:
                with _CACHE_LOCK:
                    if _SESSION_EPOCHS.get(sid_int, 0) == start_epoch:
                        _store_cached_prose_unlocked(cache_key, prose_text)
                snapshot["narrative_prose"] = prose_text
                snapshot["prose_ready"] = True
                snapshot["prose_cached"] = False
            else:
                snapshot["narrative_prose"] = snapshot.get("fallback_prose") or ""
                snapshot["prose_ready"] = True
                snapshot["prose_cached"] = False
            return snapshot
    finally:
        with _CACHE_LOCK:
            remaining = _INFLIGHT_WAITERS.get(lock_key, 0) - 1
            if remaining > 0:
                _INFLIGHT_WAITERS[lock_key] = remaining
            else:
                _INFLIGHT_WAITERS.pop(lock_key, None)
                if _INFLIGHT_LOCKS.get(lock_key) is lock and not lock.locked():
                    _INFLIGHT_LOCKS.pop(lock_key, None)
