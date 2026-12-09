"""In-game smartphone branding, DM simulation, PeerPulse social graph, gossip feed, and phone media engine.

Belongs here: pure phone branding/availability, DM grounding/outcomes, feed generation, and digital photo prompts. Does not belong here: Web REST phone routes (`api/routes/codex_phone/`) or core SQLite tables (`db/social/`).
"""
from __future__ import annotations

from llm_client import call_llm_json
from .branding import *
from .branding import _localize_phone_branding
from .festival_reactivity import dispatch_festival_phone_reactivity
from .gossip_feed import *
from .social_graph import *
from .messaging import *
from .media_gen import (
    is_media_item_in_flight,
    is_session_image_gen_enabled,
    generate_phone_media_image,
    spawn_phone_media_image_task,
    drain_phone_media_tasks,
)
