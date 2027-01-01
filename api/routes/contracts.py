from __future__ import annotations

"""
FastAPI router for Entity Contracts & Devil Pacts (`anomalous_incursions`,
`anomalous_high_school`, and all `gore` / `furry` / `nsfw` variants).
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

import db
from db import adb
from mechanics.magic.pacts import build_contracts_overview_payload
from ..deps import serializable_action
from ..security import verify_session_participant

router = APIRouter()


class ContractRitualRequest(BaseModel):
    user_id: Optional[int] = None
    patron_id: str
    tier: int = 1
    use_credits: bool = True
    lang: Optional[str] = None


def _resolve_request_lang(explicit_lang: Optional[str], settings: Optional[Dict[str, Any]]) -> str:
    cand = str(explicit_lang or (settings or {}).get("language") or "en").strip().lower()[:2]
    return cand if cand in ("en", "pl", "ms", "zh", "de") else "en"


@router.get("/api/contracts/{session_id}")
async def get_entity_contracts_overview(
    session_id: int,
    user_id: Optional[int] = Query(None),
    lang: Optional[str] = Query(None),
    request: Request = None,
) -> Dict[str, Any]:
    """Fetches active covenants, upfront tithe/venue status, and Patron Compendium."""
    uid = user_id if isinstance(user_id, int) and not isinstance(user_id, bool) else None
    pre_session, canonical_uid = await verify_session_participant(request, session_id, uid)
    eff_uid = int(canonical_uid or uid or (pre_session or {}).get("host_user_id") or 0)
    settings = await adb(db.get_settings, eff_uid) if eff_uid else {}
    eff_lang = _resolve_request_lang(lang, settings)
    payload = await adb(build_contracts_overview_payload, session_id, eff_uid, lang=eff_lang)
    return serializable_action(payload)


@router.post("/api/contracts/{session_id}/{ritual_action}")
async def perform_entity_contract_ritual(
    session_id: int,
    ritual_action: str,
    req: ContractRitualRequest,
    request: Request = None,
) -> Dict[str, Any]:
    """
    Deprecated direct contract mutation endpoint (HTTP 410 Gone).
    All forming, deepening, severing, and tithe/communion rites run deterministically
    through in-scene turns via `POST /api/adventure/action`.
    """
    act_norm = str(ritual_action or "").strip().lower()
    if act_norm not in ("sign", "upgrade", "feed", "sever"):
        raise HTTPException(status_code=400, detail=f"Unsupported contract action: '{ritual_action}'.")
    await verify_session_participant(request, session_id, req.user_id)
    raise HTTPException(
        status_code=410,
        detail=(
            "Direct contract mutations are deprecated. Converse with Patrons in-world or submit "
            "turn-based Commune/Tithe actions via POST /api/adventure/action."
        ),
    )
