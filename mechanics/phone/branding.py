"""Layer-2 pure smartphone/cyberdeck branding, availability, and local digital media path helpers.

Belongs here: scenario branding tables, localization helpers, smartphone availability checks, and path resolution for saved phone media. Does not belong here: FastAPI endpoints (`api/routes/codex_phone/`) or SQLite storage (`db/`).
"""
from __future__ import annotations

import os
from typing import Any

import config


PHONE_BRANDING: dict[str, dict[str, Any]] = {
    "high_school_drama": {
        "device_key": "smartphone",
        "device_name": "📱 Smartphone",
        "os_name": "SmartOS v4.2",
        "feed_app_name": "PeerPulse",
        "feed_emoji": "📶",
        "dm_app_name": "Line Messenger",
        "contacts_app_name": "Student Directory",
        "gallery_app_name": "Photo Vault",
        "gallery_emoji": "📸",
        "bounty_app_name": "Campus Requests",
        "bounty_subtitle": "Student Bulletin",
        "shop_app_name": "QuickMart",
        "school_shop_app_name": "SchoolMart",
        "school_bounty_app_name": "Campus Requests",
        "people_tab_label": "PeerPulse Graph",
        "show_school_shop": True,
        "show_school_bounties": True,
        "show_general_bounties": False,
        "emoji": "📱",
        "color": 0x1ABC9C,
    },
    "anomalous_student": {
        "device_key": "smartphone",
        "device_name": "📱 Smartphone",
        "os_name": "SmartOS v4.2",
        "feed_app_name": "PeerPulse",
        "feed_emoji": "📶",
        "dm_app_name": "Messages",
        "contacts_app_name": "Contacts",
        "gallery_app_name": "Photo Vault",
        "gallery_emoji": "📸",
        "bounty_app_name": "Hunter",
        "bounty_subtitle": "Hunter Commissions",
        "shop_app_name": "MetroMart",
        "school_shop_app_name": "SchoolMart",
        "school_bounty_app_name": "Campus Requests",
        "people_tab_label": "PeerPulse Graph",
        "show_school_shop": True,
        "show_school_bounties": True,
        "show_general_bounties": True,
        "emoji": "📱",
        "color": 0x1ABC9C,
    },
    "anomalous_adult": {
        "device_key": "smartphone",
        "device_name": "📱 Smartphone",
        "os_name": "BureauOS v5.1",
        "feed_app_name": "MetroPulse",
        "feed_emoji": "📡",
        "dm_app_name": "Messages",
        "contacts_app_name": "Field Directory",
        "gallery_app_name": "Photo Vault",
        "gallery_emoji": "📸",
        "bounty_app_name": "Hunter",
        "bounty_subtitle": "Field Commissions",
        "shop_app_name": "MetroMart",
        "school_shop_app_name": "SchoolMart",
        "school_bounty_app_name": "Campus Requests",
        "people_tab_label": "Network",
        "show_school_shop": False,
        "show_school_bounties": False,
        "show_general_bounties": True,
        "emoji": "📱",
        "color": 0x1ABC9C,
    },
    "cyberpunk": {
        "device_key": "cyberdeck",
        "device_name": "📟 Cyberdeck",
        "os_name": "NeuroDeck OS v9",
        "feed_app_name": "NetWire",
        "feed_emoji": "🌐",
        "dm_app_name": "Encrypted Comm",
        "contacts_app_name": "Net Directory",
        "gallery_app_name": "Holovault",
        "gallery_emoji": "💾",
        "bounty_app_name": "FixerNet Gigs",
        "bounty_subtitle": "Client Gigs",
        "shop_app_name": "DarkNet Market",
        "school_shop_app_name": "SchoolMart",
        "school_bounty_app_name": "Campus Requests",
        "people_tab_label": "Network",
        "show_school_shop": False,
        "show_school_bounties": False,
        "show_general_bounties": True,
        "emoji": "📟",
        "color": 0x9B59B6,
    },
    "sci_fi": {
        "device_key": "comms_pad",
        "device_name": "📡 Comms Pad",
        "os_name": "StellarComm Link",
        "feed_app_name": "GalactiNet",
        "feed_emoji": "📡",
        "dm_app_name": "Subspace Link",
        "contacts_app_name": "Personnel Log",
        "gallery_app_name": "Media Archive",
        "gallery_emoji": "🎞️",
        "bounty_app_name": "Dispatch Net",
        "bounty_subtitle": "Contract Missions",
        "shop_app_name": "Orbital Supplies",
        "school_shop_app_name": "SchoolMart",
        "school_bounty_app_name": "Campus Requests",
        "people_tab_label": "Network",
        "show_school_shop": False,
        "show_school_bounties": False,
        "show_general_bounties": True,
        "emoji": "📡",
        "color": 0x3498DB,
    },
    "steampunk": {
        "device_key": "telegraph_pad",
        "device_name": "⚙️ Telegraph Pad",
        "os_name": "Aetheric Dispatch",
        "feed_app_name": "The Aether Club",
        "feed_emoji": "⚙️",
        "dm_app_name": "Telegraph Relay",
        "contacts_app_name": "Address Ledger",
        "gallery_app_name": "Daguerreotype Album",
        "gallery_emoji": "📷",
        "bounty_app_name": "Dispatch Ledger",
        "bounty_subtitle": "Errands & Gigs",
        "shop_app_name": "Mail-Order Ledger",
        "school_shop_app_name": "SchoolMart",
        "school_bounty_app_name": "Campus Requests",
        "people_tab_label": "Network",
        "show_school_shop": False,
        "show_school_bounties": False,
        "show_general_bounties": True,
        "emoji": "⚙️",
        "color": 0xC27C0E,
    },
    "general_modern": {
        "device_key": "smartphone",
        "device_name": "📱 Smartphone",
        "os_name": "Mobile OS",
        "feed_app_name": "EchoFeed",
        "feed_emoji": "📱",
        "dm_app_name": "Messenger",
        "contacts_app_name": "Contacts",
        "gallery_app_name": "Gallery",
        "gallery_emoji": "🖼️",
        "bounty_app_name": "GigBoard",
        "bounty_subtitle": "Local Tasks",
        "shop_app_name": "QuickDelivery Store",
        "school_shop_app_name": "SchoolMart",
        "school_bounty_app_name": "Campus Requests",
        "people_tab_label": "Network",
        "show_school_shop": False,
        "show_school_bounties": False,
        "show_general_bounties": True,
        "emoji": "📱",
        "color": 0x1ABC9C,
    },
    "fantasy": {
        "device_key": "arcane_slate",
        "device_name": "🔮 Arcane Slate",
        "os_name": "Aether RuneOS",
        "feed_app_name": "Scrying Pool",
        "feed_emoji": "🔮",
        "dm_app_name": "Whisper Runes",
        "contacts_app_name": "Tome Directory",
        "gallery_app_name": "Memory Crystals",
        "gallery_emoji": "💎",
        "bounty_app_name": "Notice Board",
        "bounty_subtitle": "Guild Postings",
        "shop_app_name": "Courier Merchant",
        "school_shop_app_name": "SchoolMart",
        "school_bounty_app_name": "Campus Requests",
        "people_tab_label": "Network",
        "show_school_shop": False,
        "show_school_bounties": False,
        "show_general_bounties": True,
        "emoji": "🔮",
        "color": 0x1ABC9C,
    },
}


def scenario_has_smartphone(scen_key: str) -> bool:
    """Checks if the scenario supports smartphone or cyberdeck hub devices via modular mechanics."""
    if not scen_key:
        return False
    from content.scenario_data import is_mechanic_enabled

    return is_mechanic_enabled(scen_key, "smartphone_hub")


def scenario_supports_contact_exchange(scen_key: str) -> bool:
    """Checks if the scenario supports explicit Contact addition (phone, correspondence, or spirit relay)."""
    if not scen_key:
        return False
    if scenario_has_smartphone(scen_key):
        return True
    from content.scenario_data import is_mechanic_enabled

    return is_mechanic_enabled(scen_key, "contact_list")


def resolve_contact_exchange_mode(
    scen_key: str,
    *,
    partner_record: dict[str, Any] | None = None,
    session: dict[str, Any] | None = None,
) -> str:
    """Resolves explicit contact-addition mode: 'spirit_relay', 'phone', or 'correspondence'."""
    rec = partner_record if isinstance(partner_record, dict) else {}
    b_info = rec.get("basic_info") if isinstance(rec.get("basic_info"), dict) else {}
    is_folklore = bool(
        rec.get("is_folklore_villager")
        or rec.get("is_crossroads_npc")
        or rec.get("folklore_village")
        or b_info.get("is_folklore_villager")
        or b_info.get("is_crossroads_npc")
        or b_info.get("folklore_village")
    )
    if not is_folklore and isinstance(session, dict):
        curr_nid = str(session.get("current_node_id") or session.get("effective_node_id") or "").strip()
        sess_id = int(session.get("id") or 0)
        if curr_nid:
            try:
                from mechanics.world.locations.spirit_realm.folklore_spirit_realm import (
                    is_node_in_spirit_realm,
                )

                if is_node_in_spirit_realm(sess_id, curr_nid):
                    is_folklore = True
            except Exception:
                pass
    if is_folklore:
        return "spirit_relay"
    if scenario_has_smartphone(scen_key):
        return "phone"
    return "correspondence"


def _localize_phone_branding(entry: dict, language: str | None = None) -> dict:
    """Returns a copy of a branding entry with localized device_name and localized_device_label."""
    result = dict(entry)
    device_key = str(result.get("device_key") or "smartphone")
    eff_lang = str(language or "").strip().lower()[:2]
    if eff_lang:
        from localization import get_phone_bounty_subtitle, get_phone_device_name

        label = get_phone_device_name(device_key, eff_lang)
        emoji = str(result.get("emoji") or "").strip()
        result["localized_device_label"] = label
        result["device_name"] = f"{emoji} {label}".strip() if emoji else label
        if result.get("bounty_subtitle"):
            result["bounty_subtitle"] = get_phone_bounty_subtitle(str(result["bounty_subtitle"]), eff_lang)
    else:
        raw_name = str(result.get("device_name") or "Smartphone")
        result["localized_device_label"] = raw_name.split(" ", 1)[-1] if " " in raw_name else raw_name
    return result


def get_phone_branding(
    scen_key: str,
    session: dict | None = None,
    *,
    is_student: bool | None = None,
    language: str | None = None,
) -> dict:
    """Returns scenario- and origin-specific UI titles, app names, visibility flags, and emojis for the phone."""
    from content.scenario_data import (
        has_tag,
        is_anomalous_high_school_scenario,
        is_anomalous_incursions_scenario,
        is_school_scenario,
    )

    if is_student is None:
        if isinstance(session, dict):
            from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

            eff_sess = dict(session)
            if scen_key and not eff_sess.get("scenario"):
                eff_sess["scenario"] = scen_key
            is_student = bool(resolve_player_age_profile(eff_sess).get("is_student"))
        else:
            is_student = bool(is_school_scenario(scen_key))

    scen = str(scen_key or "").lower()
    if is_anomalous_high_school_scenario(scen_key):
        chosen = PHONE_BRANDING["anomalous_student" if is_student else "anomalous_adult"]
    elif is_anomalous_incursions_scenario(scen_key):
        chosen = PHONE_BRANDING["anomalous_adult"]
    elif is_school_scenario(scen_key):
        chosen = PHONE_BRANDING["high_school_drama"]
    elif scen in PHONE_BRANDING:
        chosen = PHONE_BRANDING[scen]
    elif has_tag(scen_key, "cyberpunk") or "cyber" in scen:
        chosen = PHONE_BRANDING["cyberpunk"]
    elif has_tag(scen_key, "space") or has_tag(scen_key, "sci_fi") or "space" in scen:
        chosen = PHONE_BRANDING["sci_fi"]
    elif has_tag(scen_key, "steampunk") or "steam" in scen:
        chosen = PHONE_BRANDING["steampunk"]
    elif has_tag(scen_key, "fantasy") or "fantasy" in scen:
        chosen = PHONE_BRANDING["fantasy"]
    else:
        chosen = PHONE_BRANDING["general_modern"]
    return _localize_phone_branding(chosen, language=language)


def resolve_digital_media_local_file(item: dict) -> str | None:
    """Returns the verified local image file path in GENERATED_IMAGES_DIR for a digital media item, if present."""
    if not isinstance(item, dict):
        return None
    from mechanics.items import parse_digital_item_metadata

    d_meta = parse_digital_item_metadata(item) or {}
    image_url = str(d_meta.get("image_url") or item.get("image_url") or "").strip()
    if not image_url.startswith("/images/"):
        return None
    fname = os.path.basename(image_url)
    if not fname:
        return None
    gen_dir = os.path.abspath(config.GENERATED_IMAGES_DIR)
    candidate = os.path.abspath(os.path.join(gen_dir, fname))
    if not candidate.startswith(gen_dir + os.sep):
        return None
    return candidate if os.path.isfile(candidate) else None
