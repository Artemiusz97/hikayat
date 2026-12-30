from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Request

import db
from db import adb
from mechanics.enemies.bestiary import BESTIARY_STAGE_RANK, build_bestiary_payload
from mechanics.world.folklore.folklore_codex import build_encyclopedia_payload
from ..security import resolve_actor_debug_reveal_all, verify_session_participant, verify_user_access

router = APIRouter()


def _normalize_archive_mode(raw: Any) -> str:
    if isinstance(raw, str) and raw.strip().lower() == "account":
        return "account"
    return "session"


def _merge_bestiary_str_lists(existing: Any, additions: Any) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for src in (existing, additions):
        if not isinstance(src, (list, tuple, set)):
            continue
        for item in src:
            val = str(item or "").strip()
            key = val.lower()
            if val and key not in seen:
                seen.add(key)
                out.append(val)
    return out


def _merge_bestiary_records_monotonic(
    batch: dict[int, dict[str, dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for user_map in (batch or {}).values():
        if not isinstance(user_map, dict):
            continue
        for species_id, row in user_map.items():
            if not isinstance(row, dict):
                continue
            prev = merged.get(species_id)
            if prev is None:
                merged[species_id] = dict(row)
                continue
            prev_rank = BESTIARY_STAGE_RANK.get(str(prev.get("unlock_stage") or "").strip().lower(), 0)
            row_rank = BESTIARY_STAGE_RANK.get(str(row.get("unlock_stage") or "").strip().lower(), 0)
            if row_rank > prev_rank:
                prev["unlock_stage"] = row.get("unlock_stage")
            prev["times_sighted"] = max(int(prev.get("times_sighted") or 0), int(row.get("times_sighted") or 0))
            prev["times_defeated"] = max(int(prev.get("times_defeated") or 0), int(row.get("times_defeated") or 0))
            prev["times_pacified"] = max(int(prev.get("times_pacified") or 0), int(row.get("times_pacified") or 0))
            prev["highest_tier_seen"] = max(int(prev.get("highest_tier_seen") or 0), int(row.get("highest_tier_seen") or 0))
            for field in (
                "discovered_weaknesses",
                "discovered_resistances",
                "discovered_immunities",
                "discovered_moves",
            ):
                prev[field] = _merge_bestiary_str_lists(prev.get(field), row.get(field))
    return merged


@router.get("/api/codex/encyclopedia")
async def get_codex_encyclopedia(
    session_id: Optional[int] = Query(default=None),
    user_id: Optional[int] = Query(default=None),
    lang: Optional[str] = Query(default=None),
    archive_mode: Literal["session", "account"] = Query(default="session"),
    request: Request = None,
) -> dict[str, Any]:
    """Returns the Folklore Codex in per-session live Fog-of-War or account archive mode."""
    eff_uid = int(user_id) if isinstance(user_id, int) and int(user_id) > 0 else None
    eff_sid = int(session_id) if isinstance(session_id, int) and int(session_id) > 0 else None
    eff_archive_mode = _normalize_archive_mode(archive_mode)

    if eff_uid is not None:
        eff_uid = await verify_user_access(request, eff_uid)

    if eff_sid is not None:
        sess = await adb(db.get_session, eff_sid)
        if not sess or eff_uid is None:
            eff_sid = None
        else:
            _, eff_uid = await verify_session_participant(request, eff_sid, eff_uid, session=sess)

    debug_reveal_all = await resolve_actor_debug_reveal_all(request, eff_uid)

    def _load_encyclopedia() -> dict[str, Any]:
        with db.ReadUnitOfWork():
            return build_encyclopedia_payload(
                session_id=eff_sid,
                user_id=eff_uid,
                lang=lang,
                archive_mode=eff_archive_mode,
                debug_reveal_all=debug_reveal_all,
            )

    payload = await adb(_load_encyclopedia)
    payload["debug_revealed"] = bool(debug_reveal_all)
    return payload


@router.get("/api/codex/bestiary")
async def get_codex_bestiary(
    session_id: Optional[int] = Query(default=None),
    user_id: Optional[int] = Query(default=None),
    lang: Optional[str] = Query(default=None),
    archive_mode: Literal["session", "account"] = Query(default="session"),
    include_all_genres: bool = Query(default=False),
    request: Request = None,
) -> dict[str, Any]:
    """Returns the cross-genre Bestiary in per-session live Fog-of-War or account archive mode."""
    eff_uid = int(user_id) if isinstance(user_id, int) and int(user_id) > 0 else None
    eff_sid = int(session_id) if isinstance(session_id, int) and int(session_id) > 0 else None
    eff_archive_mode = _normalize_archive_mode(archive_mode)
    eff_include_all_genres = include_all_genres if isinstance(include_all_genres, bool) else False

    if eff_uid is not None:
        eff_uid = await verify_user_access(request, eff_uid)

    sess: Optional[dict[str, Any]] = None
    if eff_sid is not None:
        sess = await adb(db.get_session, eff_sid)
        if not sess:
            raise HTTPException(status_code=404, detail="Session not found")
        sess, resolved_uid = await verify_session_participant(request, eff_sid, eff_uid, session=sess)
        eff_uid = resolved_uid if resolved_uid and resolved_uid > 0 else None

    await resolve_actor_debug_reveal_all(request, eff_uid)

    def _load_bestiary() -> dict[str, Any]:
        with db.ReadUnitOfWork() as conn:
            local_sess = sess
            if local_sess is None and eff_sid is not None:
                local_sess = db.get_session(eff_sid)
            settings = db.get_settings(eff_uid) if eff_uid else {}
            eff_scenario = str((local_sess or {}).get("scenario") or "fantasy")
            eff_lang = str(
                lang
                or (settings or {}).get("ui_language")
                or (local_sess or {}).get("narration_language")
                or (local_sess or {}).get("language")
                or "en"
            )
            if eff_archive_mode == "account":
                if eff_sid is not None:
                    part_uids = db.get_session_participant_user_ids(eff_sid, extra_user_id=eff_uid)
                    batch = db.get_users_bestiary_codex_batch(part_uids, conn=conn)
                    records_by_species = _merge_bestiary_records_monotonic(batch)
                elif eff_uid is not None:
                    records_by_species = db.get_user_bestiary_codex(eff_uid, conn=conn)
                else:
                    records_by_species = {}
            else:
                records_by_species = (
                    db.get_session_bestiary_records(eff_sid, conn=conn)
                    if eff_sid is not None
                    else {}
                )
            payload = build_bestiary_payload(
                eff_scenario,
                records_by_species,
                archive_mode=eff_archive_mode,
                include_all_genres=eff_include_all_genres,
                lang=eff_lang,
            )
            payload["debug_revealed"] = False
            return payload

    return await adb(_load_bestiary)
