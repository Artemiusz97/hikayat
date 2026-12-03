"""Discord embeds and interactive `discord.ui.View` components for the in-game smartphone hub.

Belongs here: Discord embeds (`embeds.py`) and interactive views/modals (`views.py`) for PeerPulse, DMs, media vault, and realty. Does not belong here: Layer-2 pure branding/messaging/social-graph logic (`mechanics/phone/`) or FastAPI endpoints (`api/routes/codex_phone/`).
"""
from __future__ import annotations

from .embeds import (
    _build_dm_chat_embed,
    _build_gossip_feed_embed,
    _build_media_item_detail_embed,
    _build_social_profile_embed,
    build_media_gallery_embed,
    build_phone_home_embed,
)
from .views import (
    DMChatView,
    DMContactSelectView,
    DMCustomMessageModal,
    PhoneMainView,
    PhoneMediaDetailView,
    PhoneMediaGalleryView,
    PhoneOwnerRestrictedView,
    PhoneRealtyView,
    PhoneSpareKeySelectView,
    RealtyView,
    SocialFeedView,
    SocialProfileView,
    SocialSearchModal,
    _build_realty_embed,
    _check_discord_comms_gate,
    _contact_has_spirit_relay,
    _get_session_char_sync,
    _resolve_phone_ui_lang,
)

__all__ = [
    "DMChatView",
    "DMContactSelectView",
    "DMCustomMessageModal",
    "PhoneMainView",
    "PhoneMediaDetailView",
    "PhoneMediaGalleryView",
    "PhoneOwnerRestrictedView",
    "PhoneRealtyView",
    "PhoneSpareKeySelectView",
    "RealtyView",
    "SocialFeedView",
    "SocialProfileView",
    "SocialSearchModal",
    "_build_dm_chat_embed",
    "_build_gossip_feed_embed",
    "_build_media_item_detail_embed",
    "_build_realty_embed",
    "_build_social_profile_embed",
    "_check_discord_comms_gate",
    "_contact_has_spirit_relay",
    "_get_session_char_sync",
    "_resolve_phone_ui_lang",
    "build_media_gallery_embed",
    "build_phone_home_embed",
]
