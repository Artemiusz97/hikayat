"""FastAPI delivery layer root package exposing shared dependencies, auth guards, and domain routers.

Belongs here: shared request schemas/WebSocket manager (`deps.py`), auth boundary guards (`security.py`), and router re-exports from `api.routes`. Does not belong here: route handler bodies (`api/routes/`) or deterministic game logic (`services/`, `game_engine/`).
"""
from __future__ import annotations

from .deps import (
    ConnectionManager,
    manager,
    serializable_action,
    enrich_choices_with_odds,
    enrich_session_party_members,
)

_serializable_action = serializable_action
from .routes import (
    adventure_router,
    auth_characters_router,
    codex_phone_router,
    contracts_router,
    encyclopedia_router,
    fonts_router,
    inventory_merchant_router,
    realty_router,
    settings_ws_router,
    world_events_router,
)

__all__ = [
    "ConnectionManager",
    "manager",
    "_serializable_action",
    "enrich_choices_with_odds",
    "enrich_session_party_members",
    "auth_characters_router",
    "inventory_merchant_router",
    "adventure_router",
    "codex_phone_router",
    "encyclopedia_router",
    "settings_ws_router",
    "world_events_router",
    "realty_router",
    "contracts_router",
    "fonts_router",
]
