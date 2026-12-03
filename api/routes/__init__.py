"""FastAPI domain router package for Hikayat Web API endpoints.

Belongs here: FastAPI APIRouter modules under `api/routes/` (and `adventure/` / `codex_phone/` subpackages) wired into `server.py`. Does not belong here: shared FastAPI auth/deps helpers (`api/deps.py`, `api/security.py`), deterministic game logic (`services/`, `game_engine/`, `mechanics/`), or raw SQLite queries (`db/`).
"""
from __future__ import annotations

from .adventure import router as adventure_router
from .auth_characters import router as auth_characters_router
from .codex_phone import router as codex_phone_router
from .contracts import router as contracts_router
from .encyclopedia import router as encyclopedia_router
from .fonts import router as fonts_router
from .inventory_merchant import router as inventory_merchant_router
from .realty import router as realty_router
from .settings_ws import router as settings_ws_router
from .world_events import router as world_events_router

__all__ = [
    "adventure_router",
    "auth_characters_router",
    "codex_phone_router",
    "contracts_router",
    "encyclopedia_router",
    "fonts_router",
    "inventory_merchant_router",
    "realty_router",
    "settings_ws_router",
    "world_events_router",
]
