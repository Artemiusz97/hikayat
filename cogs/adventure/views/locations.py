from __future__ import annotations
from .base import SessionRestrictedView
from .constants import *
import asyncio
import discord
import db
from db import adb
from catalogs.character_data import (
    get_item_icon,
)
from mechanics.combat.items import parse_item_effect
from ..embeds import *

class ZoneSelectDropdown(discord.ui.Select):
    def __init__(self, cog: "AdventureCog", session_id: int, scen_key: str, zones_summary: list, current_loc: str = "", char_name: str = "", sync: bool = False, user_id: int | None = None):
        self.cog = cog
        self.session_id = session_id
        self.scen_key = scen_key
        self.zones_summary = zones_summary
        self.current_loc = current_loc
        self.char_name = char_name
        self.sync = sync
        self.user_id = user_id

        options = []
        for z in zones_summary[:25]:
            z_name = z["zone_name"]
            desc_parts = [f"{z.get('places_count', 0)} places"]
            if z.get("is_current"):
                desc_parts.append("Here")
            elif z.get("travel_tag"):
                desc_parts.append(z["travel_tag"])
            if z.get("theme"):
                desc_parts.append(z["theme"])
            elif z.get("active_tags"):
                desc_parts.append(z["active_tags"][0])
            emoji = "🧭" if z.get("is_current") else z.get("emoji", "📍")
            options.append(discord.SelectOption(
                label=z_name[:100],
                value=z_name[:100],
                description=" | ".join(desc_parts)[:100],
                emoji=emoji
            ))
        if not options:
            options.append(discord.SelectOption(label="Current Area", value="Local Area", emoji="📍"))

        super().__init__(
            placeholder="🗺️ Select a region to explore...",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        selected_zone = self.values[0]
        view = PrimarySelectView(
            cog=self.cog,
            session_id=self.session_id,
            scen_key=self.scen_key,
            zone_name=selected_zone,
            zones_summary=self.zones_summary,
            current_loc=self.current_loc,
            char_name=self.char_name,
            sync=self.sync,
            user_id=self.user_id,
        )
        embed = await adb(
            build_zone_places_embed,
            self.session_id,
            selected_zone,
            self.scen_key,
            current_loc=self.current_loc,
            char_name=self.char_name,
        )
        await interaction.response.edit_message(embed=embed, view=view)


def _load_zone_select_summary(
    session_id: int,
    scen_key: str,
    current_loc: str = "",
    char_name: str = "",
) -> list[dict]:
    from mechanics.world.locations import (
        get_node_realm_id,
        get_zone_summary_tree,
        process_llm_location_update,
        sanitize_location_target,
    )
    sess = db.get_session(session_id) or {}
    curr_nid = str(sess.get("current_node_id") or "").strip()
    curr_realm_id = get_node_realm_id(session_id, curr_nid) if curr_nid else ""
    # Auto-discover only active quest targets belonging to the current realm (Rule 2)
    active_wps = db.get_all_session_active_waypoints(session_id)
    pending_targets: list[str] = []
    for wp in active_wps:
        target_loc = wp.get("target_location", "").strip()
        if target_loc:
            if curr_realm_id:
                cand_nid = str(wp.get("target_node_id") or "").strip() or (
                    db.resolve_node_id_from_location(session_id, target_loc, prefer_facility=False) or ""
                )
                if cand_nid:
                    wp_realm = get_node_realm_id(session_id, cand_nid)
                    if wp_realm and wp_realm != curr_realm_id:
                        continue
            clean_target = sanitize_location_target(
                target_loc, session_id=session_id, scen_key=scen_key, char_name=char_name
            )
            if clean_target:
                pending_targets.append(clean_target)
    if pending_targets and not db.is_in_readonly_uow():
        with db.UnitOfWork():
            for clean_target in pending_targets:
                process_llm_location_update(
                    session_id, clean_target, scen_key, char_name=char_name, preferred_realm_id=curr_realm_id
                )
    return get_zone_summary_tree(
        session_id,
        scen_key,
        current_loc=current_loc,
        char_name=char_name,
        realm_id=curr_realm_id or None,
    )


class RealmGatewayButton(discord.ui.Button):
    def __init__(self, cog: "AdventureCog", session_id: int, gateway: dict, sync: bool = False):
        icon = str(gateway.get("icon") or "🌀")
        can_cross = bool(gateway.get("can_cross_now"))
        ap_name = str(gateway.get("access_point_name") or "Access Point")
        t_realm = str(gateway.get("target_realm_name") or "Realm")
        if can_cross:
            lbl = str(gateway.get("label") or f"Cross to {t_realm}")
            style = discord.ButtonStyle.primary
        else:
            lbl = f"Go to {ap_name} ({t_realm})"
            style = discord.ButtonStyle.secondary
        super().__init__(
            label=f"{icon} {lbl}"[:80],
            style=style,
        )
        self.cog = cog
        self.session_id = session_id
        self.gateway = dict(gateway)
        self.sync = sync
        self.can_cross = can_cross

    async def callback(self, interaction: discord.Interaction):
        if self.can_cross:
            dc = {
                "label": str(self.gateway.get("label") or "Cross Portal"),
                "intent": "movement",
                "sub_intent": str(self.gateway.get("action_kind") or "portal_cross"),
                "target_node_id": str(self.gateway.get("target_node_id") or ""),
                "target_realm_id": str(self.gateway.get("target_realm_id") or ""),
                "vessel_realm_id": str(self.gateway.get("vessel_realm_id") or ""),
                "portal_edge_type": str(self.gateway.get("edge_type") or ""),
            }
        else:
            ap_name = str(self.gateway.get("access_point_name") or "Access Point")
            ap_nid = str(self.gateway.get("access_point_node_id") or "")
            dc = {
                "label": f"Travel to {ap_name}",
                "intent": "fast_travel",
                "target_node_id": ap_nid,
                "target_location": str(self.gateway.get("access_point_location") or ""),
            }
        if self.sync:
            await self.cog.handle_sync_pick(interaction, self.session_id, direct_choice=dc)
        else:
            await self.cog.handle_action(interaction, self.session_id, direct_choice=dc)


class ZoneSelectView(SessionRestrictedView):
    def __init__(
        self,
        cog: "AdventureCog",
        session_id: int,
        scen_key: str,
        current_loc: str = "",
        char_name: str = "",
        sync: bool = False,
        zones_summary: list = None,
        user_id: int | None = None,
        realm_summary: dict | None = None,
    ):
        super().__init__(session_id=session_id, timeout=180, owner_user_id=user_id)
        self.user_id = user_id
        if zones_summary is None:
            zones_summary = _load_zone_select_summary(
                session_id, scen_key, current_loc=current_loc, char_name=char_name
            )

        self.add_item(ZoneSelectDropdown(cog, session_id, scen_key, zones_summary, current_loc=current_loc, char_name=char_name, sync=sync, user_id=user_id))
        if isinstance(realm_summary, dict):
            all_gws = list(realm_summary.get("realm_gateways") or [])
            crossable = [gw for gw in all_gws if isinstance(gw, dict) and gw.get("can_cross_now")][:2]
            non_local = [gw for gw in all_gws if isinstance(gw, dict) and not gw.get("can_cross_now")][:2]
            for gw in crossable + non_local:
                self.add_item(RealmGatewayButton(cog, session_id, gw, sync=sync))


def _load_realm_summary(session_id: int) -> dict:
    """Loads realm gateways/summary for ZoneSelectView via adb() off the asyncio event loop."""
    if not session_id:
        return {}
    from mechanics.world.locations import build_session_realm_summary
    with db.ReadUnitOfWork():
        sess = db.get_session(session_id) or {}
        return build_session_realm_summary(session_id, sess.get("current_node_id")) or {}

class PrimarySelectDropdown(discord.ui.Select):
    def __init__(
        self,
        cog: "AdventureCog",
        session_id: int,
        options_list: list,
        sync: bool = False,
        parent_view: "PrimarySelectView" = None,
    ):
        super().__init__(
            placeholder="📍 Select facility / destination...",
            min_values=1,
            max_values=1,
            options=options_list
        )
        self.cog = cog
        self.session_id = session_id
        self.sync = sync
        self.parent_view = parent_view

    async def callback(self, interaction: discord.Interaction):
        selected_location = self.values[0]
        if self.parent_view:
            p_item = self.parent_view.primary_by_value.get(selected_location)
            if p_item:
                room_details = p_item.get("sub_location_details") or []
                raw_subs = [s for s in (p_item.get("sub_locations") or []) if s and s != "Main Area"]
                if len(room_details) >= 2 or len(raw_subs) >= 2:
                    sub_view = SubLocationSelectView(
                        cog=self.cog,
                        session_id=self.session_id,
                        scen_key=self.parent_view.scen_key,
                        zone_name=self.parent_view.zone_name,
                        primary_item=p_item,
                        zones_summary=self.parent_view.zones_summary,
                        current_loc=self.parent_view.current_loc,
                        char_name=self.parent_view.char_name,
                        sync=self.sync,
                        user_id=self.parent_view.user_id,
                    )
                    embed = build_facility_rooms_embed(self.parent_view.zone_name, p_item)
                    await interaction.response.edit_message(embed=embed, view=sub_view)
                    return

        action_text = f"I travel to {selected_location}."
        if self.sync:
            await self.cog.handle_sync_pick(interaction, self.session_id, custom_text=action_text)
        else:
            await self.cog.handle_action(interaction, self.session_id, custom_text=action_text)


class PrimarySelectView(SessionRestrictedView):
    def __init__(self, cog: "AdventureCog", session_id: int, scen_key: str, zone_name: str, zones_summary: list, current_loc: str = "", char_name: str = "", sync: bool = False, user_id: int | None = None):
        super().__init__(session_id=session_id, timeout=180, owner_user_id=user_id)
        self.cog = cog
        self.session_id = session_id
        self.scen_key = scen_key
        self.zone_name = zone_name
        self.zones_summary = zones_summary
        self.current_loc = current_loc
        self.char_name = char_name
        self.sync = sync
        self.user_id = user_id
        self.primary_by_value: dict[str, dict] = {}

        target_zone = next((z for z in zones_summary if z["zone_name"].lower() == zone_name.lower()), None)
        primary_items = target_zone.get("primary_locations", []) if target_zone else []

        from mechanics.world.locations import parse_tiered_location
        curr_z, _, _ = parse_tiered_location(current_loc, scen_key, session_id=session_id, char_name=char_name) if current_loc else ("", "", "")

        options = []
        for p in primary_items[:25]:
            p_name = p["name"]
            val_str = p["value"][:100]
            self.primary_by_value[val_str] = p
            emoji = p.get("archetype_emoji") or p.get("emoji") or "📍"
            is_same_zone = bool(curr_z and curr_z.lower() == zone_name.lower())
            travel_tag = p.get("travel_tag") or ("~4m walk" if is_same_zone else "~15m transit")
            arch_label = p.get("archetype") or "Area"
            room_cnt = len(p.get("sub_location_details") or p.get("sub_locations") or [])
            rooms_hint = f" • {room_cnt} rooms" if room_cnt >= 2 else ""
            badges = p.get("badges", "")
            if badges:
                desc = f"[{travel_tag}] {arch_label}{rooms_hint} {badges}"
            else:
                desc = f"[{travel_tag}] {arch_label}{rooms_hint}"
            options.append(discord.SelectOption(
                label=p_name[:100],
                description=desc[:100],
                value=val_str,
                emoji=emoji
            ))

        if not options:
            from mechanics.world.locations.hierarchy import resolve_default_sublocation
            def_sub = resolve_default_sublocation(zone_name, zone_name, session_id=session_id, scenario_key=scen_key, char_name=char_name)
            options.append(discord.SelectOption(label=f"{zone_name} ({def_sub})"[:100], value=f"{zone_name} ➔ {def_sub}"[:100], emoji="📍"))

        self.add_item(PrimarySelectDropdown(cog, session_id, options, sync=sync, parent_view=self))

        # Back button to return to World Map view
        back_btn = discord.ui.Button(label="World Map", emoji="🗺️", style=discord.ButtonStyle.secondary)
        back_btn.callback = self._on_back
        self.add_item(back_btn)

    async def _on_back(self, interaction: discord.Interaction):
        zones_summary, realm_summary = await asyncio.gather(
            adb(
                _load_zone_select_summary,
                self.session_id,
                self.scen_key,
                self.current_loc,
                self.char_name,
            ),
            adb(_load_realm_summary, self.session_id),
        )
        embed = await adb(
            build_world_map_embed,
            self.session_id,
            self.scen_key,
            self.current_loc,
            self.char_name,
            zones_summary,
        )
        view = ZoneSelectView(
            self.cog,
            self.session_id,
            self.scen_key,
            current_loc=self.current_loc,
            char_name=self.char_name,
            sync=self.sync,
            zones_summary=zones_summary,
            user_id=self.user_id,
            realm_summary=realm_summary,
        )
        await interaction.response.edit_message(embed=embed, view=view)


class SubLocationSelectDropdown(discord.ui.Select):
    def __init__(self, cog: "AdventureCog", session_id: int, options_list: list, target_map: dict[str, str], sync: bool = False):
        super().__init__(
            placeholder="🚪 Select a specific room or wing...",
            min_values=1,
            max_values=1,
            options=options_list,
        )
        self.cog = cog
        self.session_id = session_id
        self.target_map = target_map
        self.sync = sync

    async def callback(self, interaction: discord.Interaction):
        key = self.values[0]
        full_dest = self.target_map.get(key, key)
        action_text = f"I travel to {full_dest}."
        if self.sync:
            await self.cog.handle_sync_pick(interaction, self.session_id, custom_text=action_text)
        else:
            await self.cog.handle_action(interaction, self.session_id, custom_text=action_text)


class SubLocationSelectView(SessionRestrictedView):
    def __init__(
        self,
        cog: "AdventureCog",
        session_id: int,
        scen_key: str,
        zone_name: str,
        primary_item: dict,
        zones_summary: list,
        current_loc: str = "",
        char_name: str = "",
        sync: bool = False,
        user_id: int | None = None,
    ):
        super().__init__(session_id=session_id, timeout=180, owner_user_id=user_id)
        self.cog = cog
        self.session_id = session_id
        self.scen_key = scen_key
        self.zone_name = zone_name
        self.primary_item = primary_item
        self.zones_summary = zones_summary
        self.current_loc = current_loc
        self.char_name = char_name
        self.sync = sync
        self.user_id = user_id

        p_name = primary_item.get("name", "Facility")
        room_details = primary_item.get("sub_location_details") or []
        raw_subs = primary_item.get("sub_locations") or []

        options = []
        target_map: dict[str, str] = {}
        if room_details:
            for idx, rd in enumerate(room_details[:25]):
                r_name = rd.get("name", "")
                if not r_name:
                    continue
                val_key = str(idx)
                target_map[val_key] = f"{zone_name} ➔ {p_name} ➔ {r_name}"
                r_eta = rd.get("travel_tag") or "~1m walk"
                r_badge = rd.get("access_badge") or "Open"
                r_locked = (not rd.get("is_unlocked")) and (
                    "Closed" in r_badge or "Locked" in r_badge or r_badge in ("Restricted", "Private")
                )
                emoji = "📍" if rd.get("is_current_room") else ("🔒" if r_locked else "🚪")
                props = rd.get("props") or []
                room_badges = [b for b in (rd.get("badges") or []) if b]
                desc_bits = [f"[{r_eta}]"]
                if room_badges:
                    desc_bits.insert(0, " ".join(room_badges))
                if r_locked:
                    desc_bits.append(r_badge)
                if props:
                    desc_bits.append(", ".join(props[:3]))
                options.append(discord.SelectOption(
                    label=r_name[:100],
                    value=val_key,
                    description=" • ".join(desc_bits)[:100],
                    emoji=emoji,
                ))
        else:
            for idx, s_name in enumerate(raw_subs[:25]):
                if not s_name:
                    continue
                val_key = str(idx)
                target_map[val_key] = f"{zone_name} ➔ {p_name} ➔ {s_name}"
                options.append(discord.SelectOption(
                    label=str(s_name)[:100],
                    value=val_key,
                    description=f"Room inside {p_name}"[:100],
                    emoji="🚪",
                ))

        if options:
            self.add_item(SubLocationSelectDropdown(cog, session_id, options, target_map, sync=sync))

        enter_btn = discord.ui.Button(label="Enter Main Entrance", emoji="🚶", style=discord.ButtonStyle.success)
        enter_btn.callback = self._on_enter_main
        self.add_item(enter_btn)

        back_zone_btn = discord.ui.Button(label=f"Back to {zone_name[:50]}", emoji="⬅️", style=discord.ButtonStyle.secondary)
        back_zone_btn.callback = self._on_back_zone
        self.add_item(back_zone_btn)

        map_btn = discord.ui.Button(label="World Map", emoji="🗺️", style=discord.ButtonStyle.secondary)
        map_btn.callback = self._on_world_map
        self.add_item(map_btn)

    async def _on_enter_main(self, interaction: discord.Interaction):
        dest = self.primary_item.get("value") or f"{self.zone_name} ➔ {self.primary_item.get('name', 'Facility')}"
        action_text = f"I travel to {dest}."
        if self.sync:
            await self.cog.handle_sync_pick(interaction, self.session_id, custom_text=action_text)
        else:
            await self.cog.handle_action(interaction, self.session_id, custom_text=action_text)

    async def _on_back_zone(self, interaction: discord.Interaction):
        view = PrimarySelectView(
            cog=self.cog,
            session_id=self.session_id,
            scen_key=self.scen_key,
            zone_name=self.zone_name,
            zones_summary=self.zones_summary,
            current_loc=self.current_loc,
            char_name=self.char_name,
            sync=self.sync,
            user_id=self.user_id,
        )
        embed = await adb(
            build_zone_places_embed,
            self.session_id,
            self.zone_name,
            self.scen_key,
            current_loc=self.current_loc,
            char_name=self.char_name,
        )
        await interaction.response.edit_message(embed=embed, view=view)

    async def _on_world_map(self, interaction: discord.Interaction):
        zones_summary, realm_summary = await asyncio.gather(
            adb(
                _load_zone_select_summary,
                self.session_id,
                self.scen_key,
                self.current_loc,
                self.char_name,
            ),
            adb(_load_realm_summary, self.session_id),
        )
        embed = await adb(
            build_world_map_embed,
            self.session_id,
            self.scen_key,
            self.current_loc,
            self.char_name,
            zones_summary,
        )
        view = ZoneSelectView(
            self.cog,
            self.session_id,
            self.scen_key,
            current_loc=self.current_loc,
            char_name=self.char_name,
            sync=self.sync,
            zones_summary=zones_summary,
            user_id=self.user_id,
            realm_summary=realm_summary,
        )
        await interaction.response.edit_message(embed=embed, view=view)

class SceneItemSelectDropdown(discord.ui.Select):
    def __init__(self, cog: "AdventureCog", session_id: int, user_id: int, items: list[dict], sync: bool = False):
        self.cog = cog
        self.session_id = session_id
        self.user_id = user_id
        self.sync = sync
        self.items = items

        from mechanics.combat.items import format_clean_item_summary
        options = []
        seen = set()
        for item in items[:25]:
            name = item["name"]
            if name in seen:
                continue
            seen.add(name)
            icon = get_item_icon(name, item.get("item_type", ""), item.get("effect", ""))
            desc = format_clean_item_summary(item, fallback=f"Type: {item.get('item_type', 'Item')}")
            options.append(discord.SelectOption(
                label=f"{name}"[:100],
                value=str(item["id"]),
                description=desc[:100],
                emoji=icon
            ))
        super().__init__(placeholder="Choose an item from your bag...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        item_id = int(self.values[0])
        inv, session = await asyncio.gather(
            adb(db.get_inventory, self.user_id),
            adb(db.get_session, self.session_id),
        )
        selected_item = next((i for i in (inv or []) if i["id"] == item_id), None)
        if not selected_item:
            await interaction.response.send_message("❌ Item no longer in inventory.", ephemeral=True)
            return

        if not session:
            await interaction.response.send_message("❌ Session not found.", ephemeral=True)
            return

        targets = [{"label": "🧑 Yourself (Self)", "name": "Yourself", "type": "self"}]

        # Friendly Companions in scene
        for npc in (session.get("current_npcs") or []):
            if isinstance(npc, dict) and npc.get("name"):
                disp = str(npc.get("disposition", "")).lower()
                is_comp = npc.get("hp") is not None or disp in ("friendly", "companion", "ally")
                prefix = "⭐" if is_comp else "👤"
                role_tag = "Companion" if is_comp else "NPC"
                targets.append({
                    "label": f"{prefix} {npc['name']} ({role_tag})",
                    "name": npc["name"],
                    "type": "companion" if is_comp else "npc"
                })

        # Other party members (multiplayer)
        other_uids = [int(uid) for uid in (session.get("turn_order") or []) if uid is not None and int(uid) != int(self.user_id)]
        if other_uids:
            party_chars = await adb(db.get_session_characters, self.session_id)
            chars_by_uid = {int(pc["user_id"]): pc for pc in (party_chars or []) if isinstance(pc, dict) and pc.get("user_id") is not None}
            for uid in other_uids:
                p_char = chars_by_uid.get(uid) or await adb(db.get_character, uid)
                if p_char:
                    targets.append({
                        "label": f"🛡️ {p_char['name']} (Party Member)",
                        "name": p_char["name"],
                        "type": "player"
                    })

        # Hostile Enemies in scene
        for m in (session.get("nearby_enemies", [])):
            if isinstance(m, dict) and m.get("name"):
                targets.append({
                    "label": f"👹 {m['name']} (Enemy - ❤️ {m.get('hp', '?')})",
                    "name": m["name"],
                    "type": "enemy"
                })

        # Environment
        targets.append({
            "label": "💥 The Ground / Surrounding Area",
            "name": "the surrounding ground/environment",
            "type": "environment"
        })

        view = SceneUniversalTargetSelectView(self.cog, self.session_id, self.user_id, selected_item, targets, self.sync)
        await interaction.response.edit_message(
            content=f"🎯 Choose who or what to use **{selected_item['name']}** on:",
            view=view
        )

class SceneItemSelectView(SessionRestrictedView):
    def __init__(self, cog: "AdventureCog", session_id: int, user_id: int, items: list[dict], sync: bool = False):
        super().__init__(session_id=session_id, timeout=120, owner_user_id=user_id)
        self.add_item(SceneItemSelectDropdown(cog, session_id, user_id, items, sync=sync))

class SceneUniversalTargetSelectDropdown(discord.ui.Select):
    def __init__(self, cog: "AdventureCog", session_id: int, user_id: int, item: dict, targets: list[dict], sync: bool = False):
        self.cog = cog
        self.session_id = session_id
        self.user_id = user_id
        self.item = item
        self.targets = targets
        self.sync = sync

        options = []
        for idx, t in enumerate(targets[:25]):
            options.append(discord.SelectOption(
                label=t["label"][:100],
                value=str(idx),
                description=f"Use {item['name']} on {t['name']}"[:100]
            ))
        super().__init__(placeholder="Select target in the scene...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        idx = int(self.values[0])
        target = self.targets[idx]
        target_name = target["name"]
        item_name = self.item["name"]
        from mechanics.combat.items import is_giftable_item
        parsed_category = parse_item_effect(self.item).get("category", "utility")
        if parsed_category == "throwable" and target["type"] in ("enemy", "monster", "npc", "environment"):
            action_text = f"Throw {item_name} at {target_name}."
        elif target["type"] == "self":
            action_text = f"Use {item_name} on myself."
        elif target["type"] in ("companion", "npc", "player") and is_giftable_item(self.item):
            action_text = f"Give {item_name} as a gift to {target_name}."
        else:
            action_text = f"Use {item_name} on {target_name}."

        await interaction.response.edit_message(content=f"🎒 Action locked in: *{action_text}*", view=None)

        if self.sync:
            await self.cog.handle_sync_pick(
                interaction, self.session_id,
                custom_text=action_text,
                is_item_action=True,
                item_name=item_name,
                target_name=target_name
            )
        else:
            await self.cog.handle_action(
                interaction, self.session_id,
                custom_text=action_text,
                is_item_action=True,
                item_name=item_name,
                target_name=target_name
            )

class SceneUniversalTargetSelectView(SessionRestrictedView):
    def __init__(self, cog: "AdventureCog", session_id: int, user_id: int, item: dict, targets: list[dict], sync: bool = False):
        super().__init__(session_id=session_id, timeout=120, owner_user_id=user_id)
        self.add_item(SceneUniversalTargetSelectDropdown(cog, session_id, user_id, item, targets, sync=sync))

