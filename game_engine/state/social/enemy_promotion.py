"""Atomic lazy promotion of eligible `npc_capable` enemies into persistent NPCs.

Belongs here: Layer-3 transactional persistence into `contacts`, `social_persons`,
`actor_physical_states`, `actor_garments`, and `lorebook`, plus on-screen handoff
from `session["nearby_enemies"]` into `session["current_npcs"]`.
Does not belong here: pure Layer-2 eligibility/payload logic (`mechanics/enemies/npc_bridge.py`).
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Mapping

import db
from mechanics.enemies.npc_bridge import build_npc_promotion_payload

_SLUG_RE: re.Pattern[str] = re.compile(r"[^a-z0-9]+")


def _slugify_actor_key(name: str) -> str:
    return _SLUG_RE.sub("_", str(name or "").strip().lower()).strip("_") or "promoted_enemy"


def _sync_promoted_enemy_physical_garments(
    conn: Any,
    session_id: int,
    actor_name: str,
    outfit_summary: str,
    holding: str,
    *,
    is_beast: bool = False,
) -> None:
    """Persist compact `actor_physical_states` and `actor_garments` (zero 18-slot bloat)."""
    from mechanics.characters.physical_state import (
        ALL_GARMENT_SLOTS,
        COMPOSURE_COMPOSED,
        SLOT_BOTTOM,
        SLOT_FOOTWEAR,
        SLOT_LAYER_DEPTHS,
        SLOT_OUTERWEAR,
        SLOT_TOP,
        SLOT_UNDER_BOTTOM,
        SLOT_UNDER_TOP,
        STATE_NONE,
        STATE_WORN,
    )

    now = time.time()
    canon_key = _slugify_actor_key(actor_name)
    if is_beast:
        canon_outfit = {slot: STATE_NONE for slot in ALL_GARMENT_SLOTS}
        posture = "Crouched warily after yielding"
    else:
        canon_outfit = {
            SLOT_OUTERWEAR: outfit_summary,
            SLOT_TOP: outfit_summary,
            SLOT_BOTTOM: "Field-worn trousers",
            SLOT_UNDER_TOP: "Worn",
            SLOT_UNDER_BOTTOM: "Worn",
            SLOT_FOOTWEAR: "Worn boots",
        }
        posture = "Standing down in a guarded, yielded posture"

    conn.execute(
        """INSERT INTO actor_physical_states
           (session_id, actor_name, canonical_key, actor_type, posture, holding, stance, composure, canonical_outfit_json, created_at, updated_at)
           VALUES (?, ?, ?, 'npc', ?, ?, 'Guarded', ?, ?, ?, ?)
           ON CONFLICT(session_id, canonical_key) DO UPDATE SET
               actor_name = excluded.actor_name,
               posture = excluded.posture,
               holding = excluded.holding,
               stance = excluded.stance,
               canonical_outfit_json = excluded.canonical_outfit_json,
               updated_at = excluded.updated_at""",
        (
            session_id,
            actor_name,
            canon_key,
            posture,
            holding or "Lowered weapon",
            COMPOSURE_COMPOSED,
            json.dumps(canon_outfit),
            now,
            now,
        ),
    )

    for slot in ALL_GARMENT_SLOTS:
        g_state = STATE_NONE if is_beast else STATE_WORN
        g_item = "" if is_beast else str(canon_outfit.get(slot) or "")
        depth = int(SLOT_LAYER_DEPTHS.get(slot, 2))
        conn.execute(
            """INSERT INTO actor_garments (session_id, actor_key, slot, state, item_name, layer_depth, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(session_id, actor_key, slot) DO UPDATE SET
                   state = excluded.state,
                   item_name = excluded.item_name,
                   updated_at = excluded.updated_at""",
            (session_id, canon_key, slot, g_state, g_item, depth, now),
        )


def _upsert_contact_row(
    conn: Any,
    session_id: int,
    payload: Mapping[str, Any],
    emotional_tone: str,
) -> None:
    now = time.time()
    npc_id = str(payload["npc_id"])
    name = str(payload["name"])
    race = str(payload["race"])
    gender = str(payload["gender"])
    init_score = int(payload["initial_score"])
    basic_info = dict(payload["basic_info"])
    traits = list(payload["personality_traits"])
    appearance = {"outfit_summary": str(payload["outfit_summary"])}

    existing = conn.execute(
        """SELECT id, relationship_score, basic_info_json, appearance_json
           FROM contacts
           WHERE session_id = ? AND (npc_id = ? OR lower(name) = ?)""",
        (session_id, npc_id, name.lower()),
    ).fetchone()

    if existing:
        cur_score = max(int(existing["relationship_score"] or 0), init_score)
        try:
            old_bi = json.loads(existing["basic_info_json"] or "{}")
        except (TypeError, ValueError):
            old_bi = {}
        try:
            old_app = json.loads(existing["appearance_json"] or "{}")
        except (TypeError, ValueError):
            old_app = {}
        merged_bi = {**(old_bi if isinstance(old_bi, dict) else {}), **basic_info}
        merged_app = {**(old_app if isinstance(old_app, dict) else {}), **appearance}
        conn.execute(
            """UPDATE contacts
               SET npc_id = ?, race = ?, gender = ?, relationship_score = ?,
                   basic_info_json = ?, appearance_json = ?, emotional_tone = ?, updated_at = ?
               WHERE id = ?""",
            (
                npc_id,
                race,
                gender,
                cur_score,
                json.dumps(merged_bi),
                json.dumps(merged_app),
                emotional_tone,
                now,
                existing["id"],
            ),
        )
    else:
        conn.execute(
            """INSERT INTO contacts
               (session_id, character_id, npc_id, name, basic_info_json, relationship_score, track,
                unlocked_traits_json, preferences_json, race, gender, appearance_json, relations_json,
                intimate_profile_json, emotional_tone, open_thread, created_at, updated_at)
               VALUES (?, 0, ?, ?, ?, ?, 'platonic', ?, '[]', ?, ?, ?, '{}', '{}', ?, '', ?, ?)""",
            (
                session_id,
                npc_id,
                name,
                json.dumps(basic_info),
                init_score,
                json.dumps(traits),
                race,
                gender,
                json.dumps(appearance),
                emotional_tone,
                now,
                now,
            ),
        )


def _upsert_lorebook_row(
    conn: Any,
    session_id: int,
    payload: Mapping[str, Any],
) -> None:
    """Persist verbatim promoted enemy name directly in `lorebook` inside the active UoW.

    Note: `lorebook` has no UNIQUE constraint on `(session_id, entity_type, name)`
    (see `db/core/schema.py:216-234`), so we do a parameterized SELECT + INSERT/UPDATE
    instead of `ON CONFLICT` and intentionally bypass `content.namegen` rewriting.
    """
    now = time.time()
    name = str(payload["name"])
    description = f"{payload['role']} — {payload['motivation']}".strip(" —")
    disposition = str(payload["disposition"])
    faction = str(payload["faction"])
    incoming_traits = [str(t).strip() for t in (payload["personality_traits"] or ()) if str(t).strip()]
    motivation = str(payload["motivation"])
    mannerisms = str(payload["mannerism"])
    gender = str(payload["gender"])
    race = str(payload["race"])
    incoming_app = {"outfit_summary": str(payload["outfit_summary"])}

    existing = conn.execute(
        """SELECT id, status, traits, appearance_json
           FROM lorebook
           WHERE session_id = ? AND lower(entity_type) = 'person' AND lower(name) = ?
           LIMIT 1""",
        (session_id, name.lower()),
    ).fetchone()

    if existing:
        try:
            old_traits = json.loads(existing["traits"] or "[]")
            if not isinstance(old_traits, list):
                old_traits = []
        except (TypeError, ValueError):
            old_traits = []
        merged_traits: list[str] = []
        seen_t: set[str] = set()
        for src in (old_traits, incoming_traits):
            for item in src:
                text = str(item or "").strip()
                if text and text.lower() not in seen_t:
                    seen_t.add(text.lower())
                    merged_traits.append(text)
        try:
            old_app = json.loads(existing["appearance_json"] or "{}")
            if not isinstance(old_app, dict):
                old_app = {}
        except (TypeError, ValueError):
            old_app = {}
        merged_app = {**old_app, **incoming_app}
        final_status = "deceased" if existing["status"] == "deceased" else "active"
        conn.execute(
            """UPDATE lorebook
               SET name = ?,
                   description = COALESCE(NULLIF(?, ''), description),
                   disposition = ?,
                   faction = COALESCE(NULLIF(?, ''), faction),
                   traits = ?,
                   motivation = COALESCE(NULLIF(?, ''), motivation),
                   mannerisms = COALESCE(NULLIF(?, ''), mannerisms),
                   gender = COALESCE(NULLIF(?, ''), gender),
                   race = ?,
                   appearance_json = ?,
                   status = ?,
                   updated_at = ?
               WHERE id = ?""",
            (
                name,
                description,
                disposition,
                faction,
                json.dumps(merged_traits),
                motivation,
                mannerisms,
                gender,
                race,
                json.dumps(merged_app),
                final_status,
                now,
                existing["id"],
            ),
        )
    else:
        conn.execute(
            """INSERT INTO lorebook
               (session_id, entity_type, name, description, disposition, faction, traits,
                motivation, mannerisms, gender, race, appearance_json, status, updated_at)
               VALUES (?, 'person', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)""",
            (
                session_id,
                name,
                description,
                disposition,
                faction,
                json.dumps(incoming_traits),
                motivation,
                mannerisms,
                gender,
                race,
                json.dumps(incoming_app),
                now,
            ),
        )


def _handoff_enemy_to_scene_npcs(
    session: dict[str, Any],
    payload: Mapping[str, Any],
    *,
    pending: bool = False,
    pending_enemy_snapshot: Mapping[str, Any] | None = None,
) -> None:
    name_low = str(payload["name"]).strip().lower()
    orig_low = str(payload.get("original_enemy_name") or "").strip().lower()
    npc_id = str(payload["npc_id"])

    nearby = session.get("nearby_enemies")
    if isinstance(nearby, list):
        session["nearby_enemies"] = [
            e for e in nearby
            if not (
                isinstance(e, Mapping)
                and (
                    str(e.get("name") or e.get("display_name") or "").strip().lower() in {name_low, orig_low}
                    or (
                        isinstance(e.get("npc_identity"), Mapping)
                        and str(e["npc_identity"].get("npc_id") or "") == npc_id
                    )
                )
            )
        ]

    current_npcs = session.setdefault("current_npcs", [])
    scene_npc = dict(payload["scene_npc"])
    if pending:
        scene_npc["pending_enemy_promotion"] = True
        scene_npc["status"] = "yielded"
        if isinstance(pending_enemy_snapshot, Mapping):
            snap = dict(pending_enemy_snapshot)
            snap["name"] = str(payload["name"])
            snap["display_name"] = str(payload["name"])
            snap["is_proper_named"] = True
            if payload.get("previous_enemy_title"):
                snap["previous_enemy_title"] = str(payload["previous_enemy_title"])
            if payload.get("original_enemy_name"):
                snap["original_enemy_name"] = str(payload["original_enemy_name"])
            if payload.get("role"):
                snap["role_label"] = str(payload["role"])
            snap.setdefault("npc_identity", {})
            if isinstance(snap["npc_identity"], Mapping):
                snap["npc_identity"] = {**dict(snap["npc_identity"]), "npc_id": npc_id}
            scene_npc["_pending_promotion_enemy"] = snap
    else:
        scene_npc.pop("pending_enemy_promotion", None)
        scene_npc.pop("_pending_promotion_enemy", None)

    if isinstance(current_npcs, list):
        replaced = False
        for idx, existing in enumerate(current_npcs):
            if isinstance(existing, Mapping) and (
                str(existing.get("name") or "").strip().lower() in {name_low, orig_low}
                or str(existing.get("npc_id") or "") == npc_id
            ):
                merged_npc = {**dict(existing), **scene_npc}
                if not pending:
                    merged_npc.pop("pending_enemy_promotion", None)
                    merged_npc.pop("_pending_promotion_enemy", None)
                current_npcs[idx] = merged_npc
                replaced = True
                break
        if not replaced:
            current_npcs.append(scene_npc)

    notices = session.setdefault("system_notices", [])
    notice = (
        f"🏳️ {payload['name']} ({payload['role']}) stood down — speak with them to spare, question, or recruit."
        if pending
        else str(payload["notice"])
    )
    if isinstance(notices, list) and notice not in notices:
        notices.append(notice)


def stage_surrendered_enemy_as_neutral_npc(
    session_id: int,
    enemy: Mapping[str, Any],
    session: dict[str, Any],
    *,
    outcome_kind: str = "surrendered",
    turn_number: int = 0,
) -> dict[str, Any] | None:
    """Move an eligible surrendered `npc_capable` foe into `current_npcs` as a temporary neutral NPC.

    Writes ZERO rows to `lorebook`, `contacts`, `social_persons`, or `actor_physical_states`;
    persistence occurs later via `promote_enemy_to_npc` only if the player engages them socially.
    """
    _ = session_id
    payload = build_npc_promotion_payload(
        enemy,
        outcome_kind=outcome_kind,
        scenario=str((session or {}).get("scenario") or ""),
    )
    if payload is None:
        return None
    _handoff_enemy_to_scene_npcs(session, payload, pending=True, pending_enemy_snapshot=enemy)
    notice = f"🏳️ {payload['name']} ({payload['role']}) stood down — speak with them to spare, question, or recruit."
    return {
        "npc_id": str(payload["npc_id"]),
        "name": str(payload["name"]),
        "original_enemy_name": str(payload.get("original_enemy_name") or payload["name"]),
        "role": str(payload["role"]),
        "disposition": str(payload["disposition"]),
        "outcome_kind": str(payload["outcome_kind"]),
        "turn_number": int(turn_number or 0),
        "pending_enemy_promotion": True,
        "scene_npc": dict(payload["scene_npc"]),
        "notice": notice,
    }


def promote_enemy_to_npc(
    session_id: int,
    enemy: Mapping[str, Any],
    session: dict[str, Any],
    *,
    outcome_kind: str = "spared",
    turn_number: int = 0,
    add_to_contacts: bool = False,
) -> dict[str, Any] | None:
    """Atomically promote an eligible `npc_capable` enemy into Known Characters (Lorebook), Social Graph, and Physical State.

    Persists to `contacts` (Phone Contacts) only when `add_to_contacts=True`, keeping Known Characters
    and Phone Contacts cleanly separated by default.
    """
    payload = build_npc_promotion_payload(
        enemy,
        outcome_kind=outcome_kind,
        scenario=str((session or {}).get("scenario") or ""),
    )
    if payload is None:
        return None

    import mechanics.social.relationships.relationship_graph as rg

    name = str(payload["name"])
    npc_id = str(payload["npc_id"])
    disposition = str(payload["disposition"])
    emotional_tone = (
        "cautiously respectful after standing down"
        if disposition == "respectful"
        else "wary and guarded after yielding"
    )
    visible_gear = payload["visible_gear"]
    holding = str(visible_gear.get("weapon") or "Lowered weapon")
    eff_turn = int(turn_number or 0)

    with db.UnitOfWork() as conn:
        if not eff_turn:
            eff_turn = int(db.get_effective_session_turn(session_id) or 0)
        if add_to_contacts:
            _upsert_contact_row(conn, session_id, payload, emotional_tone)
        person_key = rg.get_or_create_person(
            session_id,
            name,
            gender=str(payload["gender"]),
            role=str(payload["role"]),
            age_group=str(payload["age_group"]),
            origin="enemy_promotion",
            contact_npc_id=npc_id if add_to_contacts else "",
            conn=conn,
        )
        rg.get_or_create_person(session_id, "Player", person_key="player", origin="player", conn=conn)
        _sync_promoted_enemy_physical_garments(
            conn,
            session_id,
            name,
            str(payload["outfit_summary"]),
            holding,
            is_beast=bool(payload["is_beast"]),
        )
        _upsert_lorebook_row(conn, session_id, payload)

    _handoff_enemy_to_scene_npcs(session, payload, pending=False)
    _ret_notice = str(payload["notice"])
    if not add_to_contacts:
        _ret_notice = f"{name} is now recorded in your Codex archive (not added to contacts)."
    return {
        "npc_id": npc_id,
        "person_key": person_key,
        "name": name,
        "original_enemy_name": str(payload.get("original_enemy_name") or name),
        "disposition": disposition,
        "outcome_kind": str(payload["outcome_kind"]),
        "turn_number": eff_turn,
        "contact": db.get_contact(session_id, npc_id) if add_to_contacts else None,
        "scene_npc": dict(payload["scene_npc"]),
        "notice": _ret_notice,
    }


__all__ = ["promote_enemy_to_npc", "stage_surrendered_enemy_as_neutral_npc"]
