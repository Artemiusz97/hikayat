from __future__ import annotations
from typing import Any
from .constants import *
import asyncio
import re
import discord
from .base import SessionRestrictedView
from .locations import PrimarySelectView
import db
from db import adb
import game_engine
from catalogs.character_data import (
    STAT_EMOJI,
)
from db import STAT_COLUMN
from mechanics.system.skill_check import success_chance
from mechanics.world import evaluate_shop_staff_availability, resolve_scene_merchant_ui_state
from mechanics.economy.merchant import (  # pylint: disable=no-name-in-module  # resolved lazily via mechanics.economy.merchant.__getattr__ (PEP 562)
    handle_talk_to_merchant as _handle_talk_to_merchant,
)
from mechanics.world.locations import is_location_engine_enabled, is_hub_location
from mechanics.system.concurrency import distributed_adventure_lock
from ..embeds import *
from ..embeds import (
    _build_bounty_board_embed,
    _get_choice_quest_icon,
    _get_choice_skill_emoji,
    _strip_leading_emojis,
)

class CustomActionModal(discord.ui.Modal, title="Do Something Else"):
    action = discord.ui.TextInput(
        label="What do you do?", style=discord.TextStyle.paragraph,
        placeholder="Describe your action in the scene...", max_length=300,
    )

    def __init__(self, cog: "AdventureCog", session_id: int, sync: bool):
        super().__init__()
        self.cog = cog
        self.session_id = session_id
        self.sync = sync

    async def on_submit(self, interaction: discord.Interaction):
        if not interaction.response.is_done():
            try:
                await interaction.response.defer()
            except (discord.NotFound, discord.HTTPException):
                pass

        if self.sync:
            await self.cog.handle_sync_pick(interaction, self.session_id, custom_text=str(self.action))
        else:
            await self.cog.handle_action(interaction, self.session_id, custom_text=str(self.action))

_UNSET = object()


def _preload_choice_view_data(
    session_id: int,
    *,
    turn_user_id: int | None = None,
    actor_char: dict | None = None,
    is_sync: bool = False,
    session: dict | None = None,
    actor_settings: dict | None = None,
    actor_inv: list | None = None,
) -> dict[str, Any]:
    sess = session if session is not None else ((db.get_session(session_id) if session_id else {}) or {})
    actor_uid = turn_user_id or ((actor_char.get("user_id") or actor_char.get("id")) if actor_char else None)
    settings_uid = actor_uid or ((sess.get("host_user_id") if isinstance(sess, dict) else None) if is_sync else None)
    resolved_settings = (
        actor_settings
        if actor_settings is not None
        else ((db.get_settings(int(settings_uid)) or {}) if settings_uid else {})
    )
    resolved_inv = actor_inv
    if resolved_inv is None and actor_uid and sess and not is_sync:
        try:
            resolved_inv = db.get_inventory(actor_uid, char=actor_char) or []
        except Exception:
            resolved_inv = []

    from mechanics.combat import is_in_combat
    in_combat = is_in_combat(sess)
    current_loc = sess.get("current_location", "") if sess else ""
    scen_key = sess.get("scenario", "fantasy") if sess else "fantasy"
    faction = db.get_faction_by_hq(session_id, current_loc) if (session_id and not in_combat) else None

    shop_availability: dict | None = None
    if sess and not in_combat:
        shop_availability = evaluate_shop_staff_availability(
            session_id,
            location_str=current_loc,
            merchant_type="",
            is_phone_shop=False,
            scen_key=scen_key,
            current_day=sess.get("current_day"),
            current_minute=sess.get("current_minute"),
            turn_number=int(sess.get("turn_count") or 0),
            session=sess,
        )

    contacts: list | None = None
    if not in_combat:
        from catalogs.scenario_data import is_mechanic_enabled
        if is_mechanic_enabled(scen_key, "contact_list") or is_mechanic_enabled(scen_key, "relationship_meter"):
            from mechanics.world.venues.mobility import get_session_dialogue_partners
            dialogue_partners = get_session_dialogue_partners(sess)
            if dialogue_partners:
                if is_sync:
                    contacts = db.get_contacts(session_id) or []
                else:
                    char_id = actor_char.get("id", 0) if actor_char else 0
                    contacts = db.get_contacts(session_id, character_id=char_id) or []

    return {
        "session": sess,
        "actor_settings": resolved_settings,
        "actor_inv": resolved_inv,
        "faction": faction,
        "contacts": contacts,
        "shop_availability": shop_availability,
    }


class ChoiceDropdown(discord.ui.Select):
    def __init__(
        self,
        cog: "AdventureCog",
        session_id: int,
        choices: list,
        actor_char: dict = None,
        is_sync: bool = False,
        turn_user_id: int = None,
        party: list = None,
        *,
        session: dict | None = None,
        actor_settings: dict | None = None,
        actor_inv: list | None = None,
    ):
        self.cog = cog
        self.session_id = session_id
        self.is_sync = is_sync
        self.turn_user_id = turn_user_id
        self.party = party
        self.choices = list(choices or [])
        
        options = []
        session = session if session is not None else ((db.get_session(session_id) if session_id else {}) or {})
        actor_uid = (actor_char.get("user_id") or actor_char.get("id")) if actor_char else None
        if actor_settings is None:
            actor_settings = (db.get_settings(actor_uid) if actor_uid else {}) or {}
        show_percentages = bool(actor_settings.get("show_percentages", session.get("show_percentages", 1))) if actor_char else bool(session.get("show_percentages", 1))
        from mechanics.stealth import compute_choice_stealth_odds
        if actor_inv is None and actor_uid and session and not is_sync:
            try:
                actor_inv = db.get_inventory(actor_uid, char=actor_char) or []
            except Exception:
                actor_inv = None

        for idx, choice in enumerate(choices[:24]):
            raw_text = choice.get("label", "")
            stat = choice.get("stat", "AGI")
            
            # --- CODE-DRIVEN PRE-FORMATTED CHOICE HANDLING ---
            if "%" in raw_text:
                full_label = raw_text.strip()
                first_char = full_label[0] if full_label else ""
                opt_emoji = None
                if ord(first_char) > 255:
                    opt_emoji = first_char
                    full_label = full_label[1:].strip()
                else:
                    opt_emoji = STAT_EMOJI.get(stat, "❔")
                    
                if not show_percentages:
                    full_label = re.sub(r'\b\d+%\s*', '', full_label).strip()

                desc = ""
                if len(full_label) > 42:
                    split_idx = full_label.rfind(" ", 0, 42)
                    if split_idx == -1:
                        split_idx = 42
                    desc = "..." + full_label[split_idx:].strip()
                    full_label = full_label[:split_idx] + "..."
                if desc and len(desc) > 100:
                    desc = desc[:97] + "..."

                options.append(discord.SelectOption(
                    label=full_label[:100],
                    value=str(idx),
                    description=desc if desc else None,
                    emoji=opt_emoji
                ))
                continue

            # --- STANDARD NON-COMBAT / EXPLORATION CHOICE HANDLING ---
            raw_lower = raw_text.lower()
            is_free = (stat in ("NONE", "FREE", "ITEM") or choice.get("requirement", 0) <= 0)
            
            quest_icon = _get_choice_quest_icon(choice)
            skill_emoji = _get_choice_skill_emoji(choice)
            opt_emoji = quest_icon or skill_emoji
            
            if is_sync and party:
                if is_free:
                    chance_str = "100%"
                else:
                    stat_col = STAT_COLUMN.get(stat, "agi_")
                    parts_pct = []
                    for char, inv in party:
                        c_uid = char.get("user_id") or char.get("id")
                        st_pct = compute_choice_stealth_odds(session, char, choice, equipped_items=inv, user_id=c_uid) if session else None
                        pct_val = st_pct if st_pct is not None else success_chance(char.get(stat_col, 5), choice["requirement"])
                        parts_pct.append(f"{char['name']} {pct_val}%")
                    chance_str = "/".join(parts_pct)
            else:
                if is_free:
                    chance_str = "100%"
                else:
                    check_mode = (actor_settings or {}).get("debug_check_mode", "off")
                    stat_col = STAT_COLUMN.get(stat, "agi_")
                    st_pct = (
                        compute_choice_stealth_odds(
                            session,
                            actor_char,
                            choice,
                            equipped_items=actor_inv,
                            user_id=actor_uid,
                        )
                        if (actor_char and session and check_mode in ("off", "", None))
                        else None
                    )
                    if st_pct is not None:
                        chance = int(st_pct)
                    else:
                        chance = success_chance(actor_char.get(stat_col, 5), choice["requirement"], check_mode=check_mode) if actor_char else 50
                    chance_str = f"{chance}%"
                
            prefix = f"{chance_str} " if show_percentages else ""
            
            mp_cost = choice.get("mp_cost", 0)
            mp_str = f" 💙 {mp_cost} MP" if mp_cost > 0 else ""
            
            clean_raw_text = _strip_leading_emojis(raw_text)
            if quest_icon and not is_free:
                full_label = f"{prefix}{skill_emoji} [{stat}] {clean_raw_text}"
            elif quest_icon and is_free and skill_emoji == "🚶":
                full_label = f"{prefix}{skill_emoji} {clean_raw_text}"
            elif not is_free:
                full_label = f"{prefix}[{stat}] {clean_raw_text}"
            else:
                full_label = f"{prefix}{clean_raw_text}"

            desc = ""
            if len(full_label) > 42:
                split_idx = full_label.rfind(" ", 0, 42)
                if split_idx == -1:
                    split_idx = 42
                desc = "..." + full_label[split_idx:].strip()
                if mp_str:
                    desc = f"{desc}{mp_str}"
                full_label = full_label[:split_idx] + "..."
            elif mp_cost > 0:
                desc = mp_str.strip()
                
            if desc and len(desc) > 100:
                desc = desc[:97] + "..."
                
            options.append(discord.SelectOption(
                label=full_label[:100],
                value=str(idx),
                description=desc if desc else None,
                emoji=opt_emoji
            ))

        if not options:
            options.append(discord.SelectOption(
                label="Proceed forward",
                value="0",
                description="Continue your adventure"
            ))

        super().__init__(placeholder="Choose your action...", min_values=1, max_values=1, options=options)
        
    async def callback(self, interaction: discord.Interaction):
        idx = int(self.values[0])
        if self.is_sync:
            chosen = self.choices[idx] if getattr(self, "choices", None) and 0 <= idx < len(self.choices) else None
            await self.cog.handle_sync_pick(interaction, self.session_id, choice_index=idx, direct_choice=chosen)
        else:
            if interaction.user.id != self.turn_user_id:
                await interaction.response.send_message(f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True)
                return
            await self.cog.handle_action(interaction, self.session_id, choice_index=idx)

def _build_examine_embed(payload: dict) -> discord.Embed:
    """Formats a zero-turn Examine / Intel snapshot into an ephemeral Discord embed."""
    scene_mode = str(payload.get("scene_mode") or "exploration")
    title = "🔍 Tactical Intel (0 Turns)" if scene_mode == "combat" else "👁️ Examine Surroundings (0 Turns)"
    color = discord.Color.red() if scene_mode == "combat" else discord.Color.teal()

    prose = str(payload.get("narrative_prose") or payload.get("fallback_prose") or "").strip()
    embed = discord.Embed(title=title, description=prose[:3900], color=color)

    env = payload.get("environment") or {}
    loc = str(env.get("location") or "Unknown Location").strip()
    sub = str(env.get("sub_location") or "").strip()
    loc_display = f"{loc} · {sub}" if (sub and sub.lower() not in loc.lower()) else loc
    day_name = str(env.get("day_name") or f"Day {env.get('current_day') or 1}")
    tod = str(env.get("time_of_day") or "")
    privacy = str(env.get("privacy_level") or "public").replace("_", " ").title()
    per_tier = str(payload.get("per_tier") or "standard").upper()

    st_ep = payload.get("stealth_and_epistemic") or {}
    st_line = (
        f"🥷 Hidden (Alert: {st_ep.get('alert_level', 'unaware')})"
        if st_ep.get("is_hidden")
        else f"Privacy: {privacy} • Bystanders: {st_ep.get('bystander_count', 0)}"
    )
    embed.add_field(
        name="📍 Surroundings & Awareness",
        value=f"**{loc_display}**\n{day_name} ({tod}) • PER: {per_tier}\n{st_line}"[:1024],
        inline=False,
    )

    combat_intel = payload.get("combat_intel") or []
    show_hp = bool(payload.get("show_enemy_hp", True))
    if scene_mode == "combat" and combat_intel:
        lines = []
        for en in combat_intel[:6]:
            hp_part = (
                f"{en['hp']}/{en['max_hp']} HP · "
                if (show_hp and en.get("hp") is not None and en.get("max_hp") is not None)
                else ""
            )
            cond = en.get("condition_label") or "Hostile"
            extras = []
            if en.get("intent"):
                extras.append(f"Intent: {en['intent']}")
            if en.get("weaknesses"):
                extras.append(f"Weak: {', '.join(en['weaknesses'][:3])}")
            if en.get("resistances"):
                extras.append(f"Res: {', '.join(en['resistances'][:3])}")
            if en.get("status_effects"):
                extras.append(f"Status: {', '.join(en['status_effects'][:3])}")
            suffix = f" ({' | '.join(extras)})" if extras else ""
            lines.append(f"• **{en.get('name', 'Enemy')}** — {hp_part}{cond}{suffix}")
        embed.add_field(name="⚔️ Hostile Threats", value="\n".join(lines)[:1024], inline=False)

    npcs = payload.get("present_npcs") or []
    if npcs:
        npc_lines = []
        for n in npcs[:8]:
            bits = [f"**{n.get('name', 'NPC')}** [{n.get('relationship_tier', 'Stranger')}]"]
            if n.get("activity"):
                bits.append(str(n["activity"]))
            if n.get("clothing_summary"):
                bits.append(f"Wearing: {n['clothing_summary']}")
            if n.get("holding"):
                bits.append(f"Holding: {n['holding']}")
            if n.get("subtle_tell"):
                bits.append(f"_{n['subtle_tell']}_")
            npc_lines.append("• " + " — ".join(bits[:4]))
        embed.add_field(name=f"👥 People Present ({len(npcs)})", value="\n".join(npc_lines)[:1024], inline=False)

    objects = payload.get("objects") or []
    clues = payload.get("clues") or []
    if objects or clues:
        obj_lines = []
        for o in objects[:6]:
            tag = " *(Pick up)*" if o.get("pickupable") else ""
            desc = f": {o['description']}" if o.get("description") else ""
            obj_lines.append(f"• **{o.get('display_name', 'Object')}**{tag}{desc}")
        for c in clues[:4]:
            lead = f" — {c['lead_text']}" if c.get("lead_text") else ""
            obj_lines.append(f"• 🔍 **{c.get('title', 'Lead')}**{lead}")
        embed.add_field(name="📦 Notable Objects & Leads", value="\n".join(obj_lines)[:1024], inline=False)

    room_props = payload.get("room_props") or []
    if room_props:
        from localization import get_room_anchor_label

        ex_lang = str(payload.get("language") or "en").strip().lower()
        rp_lines = []
        for rp in room_props[:6]:
            if not isinstance(rp, dict) or not rp.get("name"):
                continue
            badges = []
            if rp.get("cover_active"):
                badges.append(f"🛡️ {get_room_anchor_label('in_cover', ex_lang)}")
            elif rp.get("cover_tier") == "heavy":
                badges.append(f"🛡️ {get_room_anchor_label('cover_heavy', ex_lang)}")
            elif rp.get("cover_tier") == "light":
                badges.append(f"🛡️ {get_room_anchor_label('cover_light', ex_lang)}")
            if rp.get("is_hiding_spot"):
                badges.append(f"🕶️ {get_room_anchor_label('hiding_spot', ex_lang)}")
            if rp.get("is_searched"):
                badges.append(f"🔍 {get_room_anchor_label('searched', ex_lang)}")
            if rp.get("is_looted"):
                badges.append(f"📦 {get_room_anchor_label('looted', ex_lang)}")
            if rp.get("disturbed"):
                badges.append(f"⚠️ {get_room_anchor_label('disturbed', ex_lang)}")
            anchored = [str(a) for a in (rp.get("anchored_npcs") or []) if a]
            if anchored:
                badges.append(f"👥 {', '.join(anchored[:3])}")
            badge_str = f" — {' · '.join(badges)}" if badges else ""
            rp_lines.append(f"• **{rp['name']}**{badge_str}")
        if rp_lines:
            embed.add_field(
                name=f"🛋️ {get_room_anchor_label('room_anchors', ex_lang)}",
                value="\n".join(rp_lines)[:1024],
                inline=False,
            )

    exits = env.get("exits") or []
    if exits:
        embed.add_field(name="🧭 Visible Exits", value=", ".join(exits[:6])[:1024], inline=False)

    return embed


async def _send_ephemeral_examine(session_id: int, interaction: discord.Interaction) -> None:
    """Shared zero-turn ephemeral Examine handler for ChoiceView and SyncChoiceView."""
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=True)
    from services.examine_service import get_examine_payload
    try:
        payload = await get_examine_payload(session_id, interaction.user.id, include_prose=True)
    except LookupError:
        await interaction.followup.send("Session not found.", ephemeral=True)
        return
    embed = _build_examine_embed(payload)
    await interaction.followup.send(embed=embed, ephemeral=True)


class ChoiceView(SessionRestrictedView):
    """Turn-based (and solo) mode: only the current turn-holder can act."""

    @classmethod
    async def create(
        cls,
        cog: "AdventureCog",
        session_id: int,
        turn_user_id: int,
        choices: list,
        actor_char: dict,
        merchant: dict = None,
        current_menu: str = "root",
        *,
        session: dict | None = None,
        actor_inv: list | None = None,
        actor_settings: dict | None = None,
    ) -> "ChoiceView":
        preloaded = await adb(
            _preload_choice_view_data,
            session_id,
            turn_user_id=turn_user_id,
            actor_char=actor_char,
            is_sync=False,
            session=session,
            actor_settings=actor_settings,
            actor_inv=actor_inv,
        )
        return cls(
            cog,
            session_id,
            turn_user_id,
            choices,
            actor_char,
            merchant=merchant,
            current_menu=current_menu,
            session=preloaded["session"],
            actor_inv=preloaded["actor_inv"],
            actor_settings=preloaded["actor_settings"],
            preloaded_faction=preloaded["faction"],
            preloaded_contacts=preloaded["contacts"],
            preloaded_shop_availability=preloaded["shop_availability"],
        )

    def __init__(
        self,
        cog: "AdventureCog",
        session_id: int,
        turn_user_id: int,
        choices: list,
        actor_char: dict,
        merchant: dict = None,
        current_menu: str = "root",
        *,
        session: dict | None = None,
        actor_inv: list | None = None,
        actor_settings: dict | None = None,
        preloaded_faction: Any = _UNSET,
        preloaded_contacts: list | None = None,
        preloaded_shop_availability: Any = _UNSET,
    ):
        super().__init__(session_id=session_id, timeout=86400)
        self.cog = cog
        self.session_id = session_id
        self.turn_user_id = turn_user_id
        self.choices = choices
        self.actor_char = actor_char
        self.merchant = merchant or {}
        self.current_menu = current_menu

        session = session if session is not None else (db.get_session(session_id) or {})
        self.session = session
        self._actor_inv = actor_inv
        self._actor_settings = actor_settings
        self._preloaded_shop_availability = preloaded_shop_availability
        scen_key = session.get("scenario", "fantasy")
        from mechanics.combat import is_in_combat
        self.in_combat = is_in_combat(session)

        if self.in_combat:
            from mechanics.narrative.scene.choice_generator import generate_categorized_combat_actions
            from mechanics.stealth import is_actor_combat_vanished
            inv = actor_inv if actor_inv is not None else (db.get_inventory(turn_user_id) if turn_user_id else [])
            self._actor_inv = inv
            actor_char_dict = dict(actor_char)
            if is_actor_combat_vanished(session, turn_user_id):
                actor_char_dict["combat_vanished"] = True
            party_loadout = [(actor_char_dict, inv)]
            hostiles = session.get("nearby_enemies", [])
            self.hostiles = [m for m in hostiles if isinstance(m, dict) and m.get("hp", 1) > 0]
            if not hasattr(self, "target_idx") or self.target_idx >= len(self.hostiles):
                self.target_idx = 0
            monster = self.hostiles[self.target_idx] if self.hostiles else (hostiles[0] if hostiles else {"name": "Enemy", "stats": {}})
            current_loc = session.get("current_location", "area") if session else "area"
            self.categorized = generate_categorized_combat_actions(party_loadout, monster, current_loc, scen_key, session=session)

            resolved_settings = actor_settings if actor_settings is not None else ((db.get_settings(turn_user_id) if turn_user_id else {}) or {})
            self._actor_settings = resolved_settings
            combat_style = resolved_settings.get("combat_ui_style", session.get("combat_ui_style", "battle_deck") if session else "battle_deck")

            if combat_style == "multi_dropdown":
                self._build_multi_dropdown_combat()
            else:
                self._prebuild_battle_deck_menus()
                self._build_battle_deck_combat(current_menu)
            return

        from mechanics.social.conversation.conversation_choices import (
            ensure_active_dialogue_exit_choice,
            has_dialogue_exit_choice,
        )
        if not has_dialogue_exit_choice(choices):
            choices = ensure_active_dialogue_exit_choice(choices, session=session)
            self.choices = list(choices or [])

        curr_narr = str(session.get("narrative") or "")
        is_fallback_narr = (
            ("The atmosphere settles around" in curr_narr and "awaiting the party's next move" in curr_narr)
            or ("acts with deliberate intent:" in curr_narr)
            or bool(session.get("is_fallback_generation"))
        )
        is_fb = any(choice.get("is_fallback") for choice in choices) or is_fallback_narr or bool(session.get("is_truncated_generation"))

        self._choices = choices
        self._actor_char = actor_char
        self._choice_dropdown = ChoiceDropdown(
            cog,
            session_id,
            choices,
            actor_char,
            is_sync=False,
            turn_user_id=turn_user_id,
            session=session,
            actor_settings=actor_settings,
            actor_inv=actor_inv,
        )
        self.add_item(self._choice_dropdown)

        if is_fb:
            retry_button = discord.ui.Button(label="Retry generation",
                                              style=discord.ButtonStyle.secondary, emoji="🔄")
            retry_button.callback = self._retry_callback
            self.add_item(retry_button)

        custom_button = discord.ui.Button(label="Do something else...",
                                           style=discord.ButtonStyle.secondary, emoji="✏️")
        custom_button.callback = self._custom_callback
        self.add_item(custom_button)

        use_item_button = discord.ui.Button(label="Use Item",
                                            style=discord.ButtonStyle.secondary, emoji="🎒")
        use_item_button.callback = self._use_item_callback
        self.add_item(use_item_button)

        from mechanics.stealth import is_actor_hidden, get_session_stealth_state
        st_state = get_session_stealth_state(session)
        is_hidden = is_actor_hidden(session, turn_user_id)
        detection = int(st_state.get("detection_meter", 0))
        stealth_label = f"Sneaking ({detection}%)" if is_hidden else "Stealth"
        stealth_style = discord.ButtonStyle.primary if is_hidden else discord.ButtonStyle.secondary
        self.stealth_btn = discord.ui.Button(
            label=stealth_label,
            style=stealth_style,
            emoji="🥷"
        )
        self.stealth_btn.callback = self._stealth_callback
        self.add_item(self.stealth_btn)

        examine_lbl = "Intel" if self.in_combat else "Examine"
        examine_btn = discord.ui.Button(
            label=examine_lbl,
            style=discord.ButtonStyle.secondary,
            emoji="👁️",
        )
        examine_btn.callback = self._examine_callback
        if len(self.children) < 25:
            self.add_item(examine_btn)

        from mechanics.phone import scenario_has_smartphone, get_phone_branding
        if scenario_has_smartphone(scen_key) and not self.in_combat:
            phone_lang = str(
                (self._actor_settings.get("ui_language") if isinstance(self._actor_settings, dict) else "")
                or (self._actor_settings.get("language") if isinstance(self._actor_settings, dict) else "")
                or (session.get("ui_language") if isinstance(session, dict) else "")
                or (session.get("language") if isinstance(session, dict) else "")
                or "en"
            )
            branding = get_phone_branding(scen_key, session, language=phone_lang)
            phone_lbl = branding.get("localized_device_label") or branding["device_name"].split(" ", 1)[-1]
            phone_btn = discord.ui.Button(label=phone_lbl, emoji=branding["emoji"], style=discord.ButtonStyle.secondary)
            phone_btn.callback = self._phone_callback
            self.add_item(phone_btn)

        if is_location_engine_enabled(scen_key) and not self.in_combat:
            move_button = discord.ui.Button(label="Move Location", style=discord.ButtonStyle.secondary, emoji="📍")
            move_button.callback = self._move_location_callback
            self.add_item(move_button)

        from catalogs.scenario_data import is_mechanic_enabled
        party_npcs = (session.get("party_npcs") if session else None) or []
        if party_npcs and not self.in_combat:
            btn_lbl = "Party" if is_mechanic_enabled(scen_key, "tactical_combat") else "Companions"
            party_btn = discord.ui.Button(label=btn_lbl, style=discord.ButtonStyle.secondary, emoji="💬")
            party_btn.callback = self._party_dialogue_callback
            self.add_item(party_btn)

        current_loc = session.get("current_location", "") if session else ""
        from mechanics.world.locations import location_has_bounty_board, get_notice_board_label
        if location_has_bounty_board(current_loc, scen_key=scen_key) and not self.in_combat:
            nb_label, nb_emoji = get_notice_board_label(scen_key)
            notice_button = discord.ui.Button(label=nb_label, style=discord.ButtonStyle.secondary, emoji=nb_emoji)
            notice_button.callback = self._notice_board_callback
            self.add_item(notice_button)

        merch_ui = resolve_scene_merchant_ui_state(
            session,
            session_id=session_id,
            in_combat=bool(self.in_combat),
            preloaded_shop_availability=(None if preloaded_shop_availability is _UNSET else preloaded_shop_availability),
        )
        if merch_ui["available"] and not self.in_combat:
            merchant_button = discord.ui.Button(
                label=str(merch_ui["action_label"] or "Talk to Merchant"),
                style=discord.ButtonStyle.success,
                emoji="🛍️",
            )
            merchant_button.callback = self._talk_to_merchant
            self.add_item(merchant_button)

        faction = db.get_faction_by_hq(session_id, current_loc) if preloaded_faction is _UNSET else preloaded_faction
        if faction and not self.in_combat:
            hq_button = discord.ui.Button(label=f"Enter {faction.get('name', 'HQ')}", style=discord.ButtonStyle.primary, emoji="🏛️")
            hq_button.callback = self._faction_hq_callback
            self.add_item(hq_button)

        # Dynamic Conversant Profile Shortcut Button
        from catalogs.scenario_data import is_mechanic_enabled
        if not self.in_combat and (is_mechanic_enabled(scen_key, "contact_list") or is_mechanic_enabled(scen_key, "relationship_meter")):
            from mechanics.world.venues.mobility import get_session_dialogue_partners
            dialogue_partners = get_session_dialogue_partners(session)
            if dialogue_partners:
                char_id = actor_char.get("id", 0) if actor_char else 0
                contacts = preloaded_contacts if preloaded_contacts is not None else db.get_contacts(session_id, character_id=char_id)
                matching_contacts = []
                for dp in dialogue_partners:
                    for c in contacts:
                        if is_matching_contact_dialogue_partner(c, dp):
                            if not any(mc.get("name") == c.get("name") for mc in matching_contacts):
                                matching_contacts.append(c)
                from catalogs import namegen
                for contact in matching_contacts:
                    if len(self.children) >= 25:
                        break
                    c_name = str(contact.get("name") or "Contact").strip()
                    label_name = namegen.get_display_short_name(c_name, max_len=15)
                    profile_btn = discord.ui.Button(
                        label=f"Profile: {label_name}"[:80],
                        style=discord.ButtonStyle.secondary,
                        emoji="👤"
                    )
                    profile_btn.callback = self._make_contact_profile_callback(contact)
                    self.add_item(profile_btn)

    def _prebuild_battle_deck_menus(self):
        """Option 2: Pre-build ALL menu item sets once at construction time.

        Stores lists of (item_object, callback) tuples keyed by menu name in
        self._menu_items so that _switch_menu can attach them instantly at
        click time with no button-construction work."""
        attacks = self.categorized.get("attacks", [])
        magic = self.categorized.get("magic", [])
        tactics = self.categorized.get("tactics", [])
        weapon_name = self.categorized.get("weapon_name", "Fists")
        player_mp = self.actor_char.get("mp", 0)

        # ── root menu ────────────────────────────────────────────────────────
        root_items = []

        atk_btn = discord.ui.Button(label=f"Attack ({weapon_name})", emoji="⚔️", style=discord.ButtonStyle.primary, row=0)
        atk_btn.callback = self._switch_menu("attacks")
        root_items.append(atk_btn)

        from catalogs.scenario_data import is_anomalous_incursions_scenario
        is_anom_view = is_anomalous_incursions_scenario((self.session or {}).get("scenario", ""))
        if is_anom_view:
            from mechanics.combat.awakened_resonance import get_actor_resonance_pips
            ult_pips = get_actor_resonance_pips(self.session, self.turn_user_id)
        else:
            ult_pips = 0
        if is_anom_view:
            pip_dots = ("●" * ult_pips) + ("○" * (3 - ult_pips))
            magic_style = discord.ButtonStyle.primary if (player_mp >= 6 or ult_pips >= 3) else discord.ButtonStyle.secondary
            magic_btn = discord.ui.Button(
                label=f"Abilities [{pip_dots}] ({player_mp} MP)",
                emoji="🧬",
                style=magic_style,
                row=0,
            )
        else:
            magic_style = discord.ButtonStyle.primary if player_mp >= 6 else discord.ButtonStyle.secondary
            magic_btn = discord.ui.Button(label=f"Magic ({player_mp} MP)", emoji="🔮", style=magic_style, row=0)
        magic_btn.callback = self._switch_menu("magic")
        root_items.append(magic_btn)

        tactics_btn = discord.ui.Button(label="Tactics & Skills", emoji="🧠", style=discord.ButtonStyle.secondary, row=0)
        tactics_btn.callback = self._switch_menu("tactics")
        root_items.append(tactics_btn)

        flee_btn = discord.ui.Button(label="Flee Battle", emoji="🏃", style=discord.ButtonStyle.danger, row=1)
        flee_btn.callback = self._flee_callback
        root_items.append(flee_btn)

        use_item_button = discord.ui.Button(label="Use Item", style=discord.ButtonStyle.secondary, emoji="🎒", row=1)
        use_item_button.callback = self._use_item_callback
        root_items.append(use_item_button)

        custom_button = discord.ui.Button(label="Do something else...", style=discord.ButtonStyle.secondary, emoji="✏️", row=1)
        custom_button.callback = self._custom_callback
        root_items.append(custom_button)

        examine_btn = discord.ui.Button(label="Intel", emoji="👁️", style=discord.ButtonStyle.secondary, row=1)
        examine_btn.callback = self._examine_callback
        root_items.append(examine_btn)

        if hasattr(self, "hostiles") and len(self.hostiles) > 1:
            cur_target = self.hostiles[self.target_idx]
            target_hp = cur_target.get("hp", 100)
            target_max = cur_target.get("max_hp", 100)
            target_btn = discord.ui.Button(
                label=f"Target: {cur_target.get('name', 'Enemy')} ({target_hp}/{target_max})"[:80],
                emoji="🎯",
                style=discord.ButtonStyle.secondary,
                row=2
            )
            target_btn.callback = self._switch_target_callback
            root_items.append(target_btn)

        # ── attacks menu ─────────────────────────────────────────────────────
        attack_items = []
        for idx, atk in enumerate(attacks[:4]):
            btn = discord.ui.Button(label=atk.get("label", "Attack")[:80], style=discord.ButtonStyle.primary, row=idx // 2)
            btn.callback = self._make_direct_choice_callback(atk)
            attack_items.append(btn)
        back_btn = discord.ui.Button(label="Back to Battle Menu", emoji="⬅️", style=discord.ButtonStyle.secondary, row=2)
        back_btn.callback = self._switch_menu("root")
        attack_items.append(back_btn)

        # ── magic / abilities menu ───────────────────────────────────────────
        magic_items = []
        for idx, sp in enumerate(magic[:8]):
            is_ult_sp = bool(sp.get("is_ultimate"))
            if is_ult_sp and is_anom_view:
                can_cast = ult_pips >= int(sp.get("pip_cost", 3) or 3)
                btn_style = discord.ButtonStyle.success if can_cast else discord.ButtonStyle.secondary
            else:
                mp_cost = sp.get("mp_cost", 0)
                can_cast = bool(sp.get("can_afford", player_mp >= mp_cost))
                btn_style = discord.ButtonStyle.primary if can_cast else discord.ButtonStyle.secondary
            btn = discord.ui.Button(
                label=sp.get("label", "Spell")[:80],
                style=btn_style,
                disabled=not can_cast,
                row=min(3, idx // 2)
            )
            btn.callback = self._make_direct_choice_callback(sp)
            magic_items.append(btn)
        back_btn = discord.ui.Button(label="Back to Battle Menu", emoji="⬅️", style=discord.ButtonStyle.secondary, row=4)
        back_btn.callback = self._switch_menu("root")
        magic_items.append(back_btn)

        # ── tactics menu ─────────────────────────────────────────────────────
        tactics_items = []
        for idx, tac in enumerate(tactics[:8]):
            tac_style = discord.ButtonStyle.success if tac.get("subdue_highlighted") else discord.ButtonStyle.secondary
            btn = discord.ui.Button(label=tac.get("label", "Tactic")[:80], style=tac_style, row=min(3, idx // 2))
            btn.callback = self._make_direct_choice_callback(tac)
            tactics_items.append(btn)
        back_btn = discord.ui.Button(label="Back to Battle Menu", emoji="⬅️", style=discord.ButtonStyle.secondary, row=4)
        back_btn.callback = self._switch_menu("root")
        tactics_items.append(back_btn)

        self._menu_items = {
            "root": root_items,
            "attacks": attack_items,
            "magic": magic_items,
            "tactics": tactics_items,
        }

    def _build_battle_deck_combat(self, current_menu: str = "root"):
        """Attach the pre-built item set for current_menu.

        Option 2: all button objects are already constructed in self._menu_items;
        this method just clears the view and re-attaches the cached set — no
        button construction happens at click time."""
        self.clear_items()
        self.current_menu = current_menu
        for item in self._menu_items.get(current_menu, self._menu_items["root"]):
            self.add_item(item)

    def _build_multi_dropdown_combat(self):
        self.clear_items()
        attacks = self.categorized.get("attacks", [])
        magic = self.categorized.get("magic", [])
        tactics = self.categorized.get("tactics", [])
        player_mp = self.actor_char.get("mp", 0)

        if attacks:
            atk_options = [
                discord.SelectOption(label=a.get("label", "Attack")[:100], value=str(i), emoji="⚔️")
                for i, a in enumerate(attacks[:5])
            ]
            atk_select = discord.ui.Select(placeholder="⚔️ Basic Attacks...", options=atk_options, row=0)
            atk_select.callback = self._make_dropdown_action_callback(attacks)
            self.add_item(atk_select)

        if magic:
            from catalogs.scenario_data import is_anomalous_incursions_scenario as _is_anom_dd
            is_anom_dd = _is_anom_dd((self.session or {}).get("scenario", ""))
            if is_anom_dd:
                from mechanics.combat.awakened_resonance import get_actor_resonance_pips as _get_pips_dd
                ult_pips_dd = _get_pips_dd(self.session, self.turn_user_id)
            else:
                ult_pips_dd = 0
            mag_options = [
                discord.SelectOption(
                    label=m.get("label", "Spell")[:100],
                    value=str(i),
                    emoji="🌟" if m.get("is_ultimate") else ("🔮" if m.get("discipline") == "attack" else ("💚" if m.get("discipline") == "support" else "💀")),
                    description=(
                        (None if ult_pips_dd >= int(m.get("pip_cost", 3) or 3) else f"Needs 3 Resonance Pips ({ult_pips_dd}/3)")
                        if (m.get("is_ultimate") and is_anom_dd)
                        else (None if player_mp >= m.get("mp_cost", 0) else f"Needs {m.get('mp_cost')} MP")
                    ),
                )
                for i, m in enumerate(magic[:10])
            ]
            dd_ph = (
                f"🧬 Abilities [{'●' * ult_pips_dd}{'○' * (3 - ult_pips_dd)}] ({player_mp} MP)..."
                if is_anom_dd
                else f"🔮 Magic & Spells ({player_mp} MP)..."
            )
            mag_select = discord.ui.Select(placeholder=dd_ph, options=mag_options, row=1)
            mag_select.callback = self._make_dropdown_action_callback(magic)
            self.add_item(mag_select)

        if tactics:
            tac_options = [
                discord.SelectOption(label=t.get("label", "Tactic")[:100], value=str(i), emoji="🧠")
                for i, t in enumerate(tactics[:10])
            ]
            tac_select = discord.ui.Select(placeholder="🧠 Tactics & Environment...", options=tac_options, row=2)
            tac_select.callback = self._make_dropdown_action_callback(tactics)
            self.add_item(tac_select)

        flee_btn = discord.ui.Button(label="Flee Battle", emoji="🏃", style=discord.ButtonStyle.danger, row=3)
        flee_btn.callback = self._flee_callback
        self.add_item(flee_btn)

        use_item_button = discord.ui.Button(label="Use Item", style=discord.ButtonStyle.secondary, emoji="🎒", row=3)
        use_item_button.callback = self._use_item_callback
        self.add_item(use_item_button)

        custom_button = discord.ui.Button(label="Do something else...", style=discord.ButtonStyle.secondary, emoji="✏️", row=3)
        custom_button.callback = self._custom_callback
        self.add_item(custom_button)

        examine_btn = discord.ui.Button(label="Intel", emoji="👁️", style=discord.ButtonStyle.secondary, row=3)
        examine_btn.callback = self._examine_callback
        if len(self.children) < 25:
            self.add_item(examine_btn)

        if hasattr(self, "hostiles") and len(self.hostiles) > 1:
            cur_target = self.hostiles[self.target_idx]
            target_hp = cur_target.get("hp", 100)
            target_max = cur_target.get("max_hp", 100)
            target_btn = discord.ui.Button(
                label=f"Target: {cur_target.get('name', 'Enemy')} ({target_hp}/{target_max})"[:80],
                emoji="🎯",
                style=discord.ButtonStyle.secondary,
                row=4
            )
            target_btn.callback = self._switch_target_callback
            self.add_item(target_btn)

    async def _switch_target_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.turn_user_id:
            await interaction.response.send_message(f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True)
            return
        # Option 1: acknowledge immediately so Discord un-greys buttons at once.
        await interaction.response.defer()
        if hasattr(self, "hostiles") and len(self.hostiles) > 1:
            self.target_idx = (self.target_idx + 1) % len(self.hostiles)
            monster = self.hostiles[self.target_idx]
            inv = (await adb(db.get_inventory, self.turn_user_id)) if self.turn_user_id else []
            party_loadout = [(self.actor_char, inv)]
            current_loc = self.session.get("current_location", "area") if self.session else "area"
            scen_key = self.session.get("scenario", "fantasy")
            from mechanics.narrative.scene.choice_generator import generate_categorized_combat_actions
            self.categorized = generate_categorized_combat_actions(party_loadout, monster, current_loc, scen_key, session=self.session)

            actor_settings = (await adb(db.get_settings, self.turn_user_id)) if self.turn_user_id else {}
            combat_style = actor_settings.get("combat_ui_style", self.session.get("combat_ui_style", "battle_deck") if self.session else "battle_deck")
            if combat_style == "multi_dropdown":
                self._build_multi_dropdown_combat()
            else:
                # Rebuild the cache for the new target, then swap to current menu.
                self._prebuild_battle_deck_menus()
                self._build_battle_deck_combat(getattr(self, "current_menu", "root"))
            await interaction.edit_original_response(view=self)

    def _switch_menu(self, menu_name: str):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.turn_user_id:
                await interaction.response.send_message(f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True)
                return
            # Option 1: acknowledge immediately — buttons un-grey at once.
            # Option 2: _build_battle_deck_combat just swaps from pre-built cache, no construction work.
            await interaction.response.defer()
            self._build_battle_deck_combat(current_menu=menu_name)
            await interaction.edit_original_response(view=self)
        return callback

    def _make_direct_choice_callback(self, choice_dict: dict):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.turn_user_id:
                await interaction.response.send_message(f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True)
                return
            await self.cog.handle_action(interaction, self.session_id, direct_choice=choice_dict)
        return callback

    def _make_dropdown_action_callback(self, action_list: list):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.turn_user_id:
                await interaction.response.send_message(f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True)
                return
            vals = interaction.data.get("values", [])
            idx = int(vals[0]) if vals else 0
            if 0 <= idx < len(action_list):
                chosen = action_list[idx]
                await self.cog.handle_action(interaction, self.session_id, direct_choice=chosen)
        return callback

    async def _flee_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.turn_user_id:
            await interaction.response.send_message(f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True)
            return
        flee_action = getattr(self, "categorized", {}).get("flee")
        if not flee_action:
            flee_action = {
                "label": "🏃 Disengage & Flee from battle",
                "stat": "AGI",
                "requirement": 6,
                "mp_cost": 0,
                "choice_type": "EVADE_TACTICAL_FLEE",
                "action_category": "flee"
            }
        await self.cog.handle_action(interaction, self.session_id, direct_choice=flee_action)

    def _make_callback(self, idx: int):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.turn_user_id:
                await interaction.response.send_message(
                    f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True)
                return
            await self.cog.handle_action(interaction, self.session_id, choice_index=idx)
        return callback

    async def _custom_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.turn_user_id:
            await interaction.response.send_message(
                f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True)
            return
        await interaction.response.send_modal(CustomActionModal(self.cog, self.session_id, sync=False))

    async def _use_item_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.turn_user_id:
            await interaction.response.send_message(
                f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True)
            return
        inv = await adb(db.get_inventory, interaction.user.id)
        carried = [i for i in (inv or []) if not i.get("equipped")]
        if not carried:
            await interaction.response.send_message("❌ You have no carried items in your inventory.", ephemeral=True)
            return
        view = SceneItemSelectView(self.cog, self.session_id, interaction.user.id, carried, sync=False)
        await interaction.response.send_message("🎒 Select an item from your bag to use:", view=view, ephemeral=True)

    async def _examine_callback(self, interaction: discord.Interaction):
        await _send_ephemeral_examine(self.session_id, interaction)

    async def _stealth_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.turn_user_id:
            await interaction.response.send_message(
                f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True
            )
            return

        from mechanics.system.concurrency import distributed_session_lock, LockAcquisitionError
        from mechanics.stealth import (
            toggle_stealth_stance,
            is_actor_hidden,
            sync_stealth_choices_for_toggle,
        )
        from services.examine_service import invalidate_examine_cache

        try:
            async with distributed_session_lock(self.session_id, raise_http_error=False):
                session = await adb(db.get_session, self.session_id)
                if not session:
                    await interaction.response.send_message("Session not found.", ephemeral=True)
                    return

                new_active = not is_actor_hidden(session, interaction.user.id)
                toggle_stealth_stance(session, new_active, user_id=interaction.user.id)
                updated_choices = sync_stealth_choices_for_toggle(
                    session, interaction.user.id, new_active
                )
                await adb(
                    db.update_session,
                    self.session_id,
                    stealth_state=session["stealth_state"],
                    choices=updated_choices,
                )
                invalidate_examine_cache(self.session_id)
                if getattr(self, "session", None) is not None:
                    self.session["stealth_state"] = session["stealth_state"]
                    self.session["choices"] = updated_choices
                self._choices = updated_choices
        except LockAcquisitionError:
            await interaction.response.send_message(
                "Turn resolution is currently in progress. Please wait a moment.", ephemeral=True
            )
            return

        meter = session["stealth_state"].get("detection_meter", 0)
        self.stealth_btn.label = f"Sneaking ({meter}%)" if new_active else "Stealth"
        self.stealth_btn.style = discord.ButtonStyle.primary if new_active else discord.ButtonStyle.secondary

        try:
            if getattr(self, "_choice_dropdown", None) is not None and getattr(self, "_choices", None) is not None:
                refreshed_dd = await adb(
                    ChoiceDropdown,
                    self.cog,
                    self.session_id,
                    self._choices,
                    self._actor_char,
                    False,
                    self.turn_user_id,
                    session=session,
                    actor_settings=getattr(self, "_actor_settings", None),
                    actor_inv=getattr(self, "_actor_inv", None),
                )
                self._choice_dropdown.options = refreshed_dd.options
        except Exception:
            pass

        status_msg = (
            f"🥷 **Stealth Stance Active**: You melt into the shadows ({meter}% detection). Actions will remain quiet until broken."
            if new_active else
            "🚶 **Stealth Stance Disengaged**: You step out of concealment into plain sight."
        )

        try:
            if not interaction.response.is_done():
                await interaction.response.edit_message(view=self)
                await interaction.followup.send(status_msg, ephemeral=True)
            else:
                await interaction.followup.send(status_msg, ephemeral=True)
        except (discord.NotFound, discord.HTTPException):
            pass

    async def _move_location_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.turn_user_id:
            msg = f"It's not your turn — waiting on <@{self.turn_user_id}>."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
            return

        # Defer immediately to avoid Discord's 3-second interaction timeout & race conditions
        if not interaction.response.is_done():
            try:
                await interaction.response.defer(ephemeral=True)
            except (discord.HTTPException, discord.NotFound):
                pass

        session = await adb(db.get_session, self.session_id)
        from mechanics.combat import is_in_combat
        if is_in_combat(session):
            msg = "❌ **Cannot travel while engaged in combat!** Defeat your enemies or flee first."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
            return

        def _prepare_move_ctx(sid: int, uid: int, sess_obj: dict | None):
            scen = sess_obj.get("scenario", "fantasy") if sess_obj else "fantasy"
            c_loc = sess_obj.get("current_location", "") if sess_obj else ""
            ch = db.get_character(uid)
            c_name = ch.get("name", "") if ch else ""
            from mechanics.world.locations import (
                parse_tiered_location,
                get_zone_summary_tree,
                process_llm_location_update,
                sanitize_location_target,
            )
            for wp in (db.get_all_session_active_waypoints(sid) or []):
                target_loc = wp.get("target_location", "").strip()
                if target_loc:
                    clean_target = sanitize_location_target(target_loc, session_id=sid, scen_key=scen, char_name=c_name)
                    process_llm_location_update(sid, clean_target, scen, char_name=c_name)
            c_z, _, _ = parse_tiered_location(c_loc, scen, session_id=sid, char_name=c_name)
            z_sum = get_zone_summary_tree(sid, scen, current_loc=c_loc, char_name=c_name)
            emb = build_zone_places_embed(sid, c_z, scen, current_loc=c_loc, char_name=c_name)
            return scen, c_loc, c_name, c_z, z_sum, emb

        scen_key, cur_loc, char_name, curr_z, zones_summary, embed = await adb(
            _prepare_move_ctx, self.session_id, interaction.user.id, session
        )
        view = PrimarySelectView(self.cog, self.session_id, scen_key, zone_name=curr_z, zones_summary=zones_summary, current_loc=cur_loc, char_name=char_name, sync=False, user_id=interaction.user.id)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        except discord.HTTPException as e:
            if getattr(e, "code", None) == 40060:
                await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            else:
                raise

    async def _phone_callback(self, interaction: discord.Interaction):
        from mechanics.phone import build_phone_home_embed, PhoneMainView
        embed = await adb(build_phone_home_embed, self.session_id, interaction.user.id)
        view = PhoneMainView(self.cog, self.session_id, interaction.user.id)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        except discord.HTTPException as e:
            if getattr(e, "code", None) == 40060:
                await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            else:
                raise

    def _make_contact_profile_callback(self, contact: dict):
        async def _profile_callback(interaction: discord.Interaction):
            from cogs.contacts.contacts_cog import build_contact_detail_embed, ContactView

            def _load_profile_ctx(sid: int, uid: int):
                sess_obj = db.get_session(sid) or {}
                scen = sess_obj.get("scenario", "fantasy")
                emb = build_contact_detail_embed(contact, scen, user_id=uid)
                ch = db.get_character(uid)
                cid = ch.get("id", 0) if ch else 0
                c_list = db.get_contacts(sid, character_id=cid)
                return scen, emb, c_list

            scen_key, embed, contacts = await adb(_load_profile_ctx, self.session_id, interaction.user.id)
            view = ContactView(
                contacts, scen_key, interaction.user.id,
                active_contact=contact,
                session_id=self.session_id, cog=self.cog
            )
            try:
                if interaction.response.is_done():
                    await interaction.followup.send(embed=embed, view=view, ephemeral=True)
                else:
                    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
            except discord.HTTPException as e:
                if getattr(e, "code", None) == 40060:
                    await interaction.followup.send(embed=embed, view=view, ephemeral=True)
                else:
                    raise
        return _profile_callback

    async def _notice_board_callback(self, interaction: discord.Interaction):
        session = await adb(db.get_session, self.session_id)
        if not session:
            await interaction.response.send_message("Session not found.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        from mechanics.social.factions.factions_engine import resolve_board_club_faction_for_location
        board_club = await adb(
            resolve_board_club_faction_for_location,
            self.session_id,
            str(session.get("current_location") or ""),
            str(session.get("scenario") or ""),
        )
        bounties = (
            await game_engine.generate_faction_bounty_board(session, board_club)
            if board_club
            else await game_engine.generate_bounty_board(session)
        )
        embed = _build_bounty_board_embed(session, bounties)
        view = BountyBoardView(session, bounties)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    async def _retry_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.turn_user_id:
            await interaction.response.send_message(
                f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True)
            return
        if not interaction.response.is_done():
            try:
                await interaction.response.defer()
            except (discord.NotFound, discord.HTTPException):
                pass
        await self.cog.handle_retry(interaction, self.session_id)

    async def _talk_to_merchant(self, interaction: discord.Interaction):
        # Deliberately NOT gated by self.turn_user_id -- see
        # _handle_talk_to_merchant's docstring for why.
        await _handle_talk_to_merchant(self.cog, self.session_id, interaction)

    async def _faction_hq_callback(self, interaction: discord.Interaction):
        # NOT gated by turn order so anyone can open the HQ menu
        await self.cog.open_faction_hq_menu(interaction, self.session_id, interaction.user.id)

    async def _party_dialogue_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.turn_user_id:
            await interaction.response.send_message(
                f"It's not your turn — waiting on <@{self.turn_user_id}>.", ephemeral=True)
            return
        party_npcs = await adb(db.get_session_party_npcs, self.session_id)
        if not party_npcs:
            await interaction.response.send_message("You have no companions in your party.", ephemeral=True)
            return
        embed = discord.Embed(
            title="🤝 Party Companions",
            description="Select a companion to speak with or manage:",
            color=discord.Color.teal()
        )
        view = PartyDialogueSelectView(self.cog, self.session_id, interaction.user.id, sync=False, party_npcs=party_npcs)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class SyncChoiceView(SessionRestrictedView):
    """Synchronized mode: every party member picks independently; nobody
    sees anyone else's pick until everyone has locked one in."""

    @classmethod
    async def create(
        cls,
        cog: "AdventureCog",
        session_id: int,
        member_ids: list,
        choices: list,
        party: list,
        merchant: dict = None,
        *,
        session: dict | None = None,
        actor_settings: dict | None = None,
    ) -> "SyncChoiceView":
        sync_turn_uid = (
            (session.get("host_user_id") if isinstance(session, dict) else None)
            or (member_ids[0] if member_ids else None)
        )
        preloaded = await adb(
            _preload_choice_view_data,
            session_id,
            turn_user_id=sync_turn_uid,
            is_sync=True,
            session=session,
            actor_settings=actor_settings,
        )
        return cls(
            cog,
            session_id,
            member_ids,
            choices,
            party,
            merchant=merchant,
            session=preloaded["session"],
            actor_settings=preloaded["actor_settings"],
            preloaded_faction=preloaded["faction"],
            preloaded_contacts=preloaded["contacts"],
            preloaded_shop_availability=preloaded["shop_availability"],
        )

    def __init__(
        self,
        cog: "AdventureCog",
        session_id: int,
        member_ids: list,
        choices: list,
        party: list,
        merchant: dict = None,
        *,
        session: dict | None = None,
        actor_settings: dict | None = None,
        preloaded_faction: Any = _UNSET,
        preloaded_contacts: list | None = None,
        preloaded_shop_availability: Any = _UNSET,
    ):
        super().__init__(
            session_id=session_id,
            timeout=86400,
            allowed_user_ids=member_ids if member_ids else None,
        )
        self.cog = cog
        self.session_id = session_id
        self.member_ids = member_ids
        self.merchant = merchant or {}
        self.party = party
        self.choices = list(choices or [])
        self._actor_settings = actor_settings

        session = session if session is not None else (db.get_session(session_id) or {})
        self.session = session
        curr_narr = str(session.get("narrative") or "")
        is_fallback_narr = (
            ("The atmosphere settles around" in curr_narr and "awaiting the party's next move" in curr_narr)
            or ("acts with deliberate intent:" in curr_narr)
            or bool(session.get("is_fallback_generation"))
        )
        is_fb = any(choice.get("is_fallback") for choice in choices) or is_fallback_narr or bool(session.get("is_truncated_generation"))
        

        self._choices = choices
        from mechanics.combat import is_in_combat
        self._is_combat = is_in_combat(session)
        if self._is_combat:
            from mechanics.narrative.scene.choice_generator import generate_categorized_combat_actions
            hostiles = session.get("nearby_enemies", [])
            living_hostiles = [m for m in hostiles if isinstance(m, dict) and m.get("hp", 1) > 0]
            target_enemy = living_hostiles[0] if living_hostiles else (hostiles[0] if hostiles else {"name": "Enemy", "stats": {}})
            current_loc = session.get("current_location", "area")
            categorized = generate_categorized_combat_actions(
                party or [], target_enemy, current_loc, scenario=session.get("scenario", "fantasy"), session=session
            )
            combat_choices = []
            if categorized.get("attacks"):
                combat_choices.extend(categorized["attacks"][:3])
            if categorized.get("magic"):
                combat_choices.extend(categorized["magic"][:8])
            if categorized.get("tactics"):
                combat_choices.extend(categorized["tactics"][:4])
            if categorized.get("flee"):
                combat_choices.append(categorized["flee"])
            if combat_choices:
                choices = combat_choices[:24]
                self.choices = list(choices)
        else:
            from mechanics.social.conversation.conversation_choices import (
                ensure_active_dialogue_exit_choice,
                has_dialogue_exit_choice,
            )
            if not has_dialogue_exit_choice(choices):
                choices = ensure_active_dialogue_exit_choice(choices, session=session)
                self.choices = list(choices or [])
        self._choices = choices
        self._choice_dropdown = ChoiceDropdown(cog, session_id, choices, is_sync=True, party=party, session=session)
        self.add_item(self._choice_dropdown)

        if is_fb:
            retry_button = discord.ui.Button(label="Retry generation",
                                              style=discord.ButtonStyle.secondary, emoji="🔄")
            retry_button.callback = self._retry_callback
            self.add_item(retry_button)

        custom_button = discord.ui.Button(label="Do something else...",
                                           style=discord.ButtonStyle.secondary, emoji="✏️")
        custom_button.callback = self._custom_callback
        self.add_item(custom_button)

        use_item_button = discord.ui.Button(label="Use Item",
                                            style=discord.ButtonStyle.secondary, emoji="🎒")
        use_item_button.callback = self._use_item_callback
        self.add_item(use_item_button)

        from mechanics.stealth import any_actor_hidden, get_session_stealth_state
        st_state = get_session_stealth_state(session)
        is_hidden = any_actor_hidden(session)
        detection = int(st_state.get("detection_meter", 0))
        stealth_label = f"Sneaking ({detection}%)" if is_hidden else "Stealth"
        stealth_style = discord.ButtonStyle.primary if is_hidden else discord.ButtonStyle.secondary
        self.stealth_btn = discord.ui.Button(
            label=stealth_label,
            style=stealth_style,
            emoji="🥷"
        )
        self.stealth_btn.callback = self._stealth_callback
        self.add_item(self.stealth_btn)

        examine_lbl = "Intel" if getattr(self, "_is_combat", False) else "Examine"
        examine_btn = discord.ui.Button(
            label=examine_lbl,
            style=discord.ButtonStyle.secondary,
            emoji="👁️",
        )
        examine_btn.callback = self._examine_callback
        if len(self.children) < 25:
            self.add_item(examine_btn)

        scen_key = session.get("scenario", "fantasy")
        in_combat = self._is_combat

        from mechanics.phone import scenario_has_smartphone, get_phone_branding
        if scenario_has_smartphone(scen_key) and not in_combat:
            sync_phone_lang = str(
                (self._actor_settings.get("ui_language") if isinstance(self._actor_settings, dict) else "")
                or (self._actor_settings.get("language") if isinstance(self._actor_settings, dict) else "")
                or (session.get("ui_language") if isinstance(session, dict) else "")
                or (session.get("language") if isinstance(session, dict) else "")
                or "en"
            )
            branding = get_phone_branding(scen_key, session, language=sync_phone_lang)
            phone_lbl = branding.get("localized_device_label") or branding["device_name"].split(" ", 1)[-1]
            phone_btn = discord.ui.Button(label=phone_lbl, emoji=branding["emoji"], style=discord.ButtonStyle.secondary)
            phone_btn.callback = self._phone_callback
            self.add_item(phone_btn)

        if is_location_engine_enabled(scen_key) and not in_combat:
            move_button = discord.ui.Button(label="Move Location", style=discord.ButtonStyle.secondary, emoji="📍")
            move_button.callback = self._move_location_callback
            self.add_item(move_button)

        from catalogs.scenario_data import is_mechanic_enabled
        party_npcs = session.get("party_npcs") or []
        if party_npcs and not in_combat:
            btn_lbl = "Party" if is_mechanic_enabled(scen_key, "tactical_combat") else "Companions"
            party_btn = discord.ui.Button(label=btn_lbl, style=discord.ButtonStyle.secondary, emoji="💬")
            party_btn.callback = self._party_dialogue_callback
            self.add_item(party_btn)

        current_loc = session.get("current_location", "") if session else ""
        is_hub = is_hub_location(current_loc)

        from mechanics.world.locations import location_has_bounty_board, get_notice_board_label
        if location_has_bounty_board(current_loc, scen_key=scen_key) and not in_combat:
            nb_label, nb_emoji = get_notice_board_label(scen_key)
            notice_button = discord.ui.Button(label=nb_label, style=discord.ButtonStyle.secondary, emoji=nb_emoji)
            notice_button.callback = self._notice_board_callback
            self.add_item(notice_button)

        merch_ui = resolve_scene_merchant_ui_state(
            session,
            session_id=session_id,
            in_combat=bool(in_combat),
            preloaded_shop_availability=(None if preloaded_shop_availability is _UNSET else preloaded_shop_availability),
        )
        if merch_ui["available"] and not in_combat:
            merchant_button = discord.ui.Button(
                label=str(merch_ui["action_label"] or "Talk to Merchant"),
                style=discord.ButtonStyle.success,
                emoji="🛍️",
            )
            merchant_button.callback = self._talk_to_merchant
            self.add_item(merchant_button)

        faction = db.get_faction_by_hq(session_id, current_loc) if preloaded_faction is _UNSET else preloaded_faction
        if faction and not in_combat:
            hq_button = discord.ui.Button(label=f"Enter {faction.get('name', 'HQ')}", style=discord.ButtonStyle.primary, emoji="🏛️")
            hq_button.callback = self._faction_hq_callback
            self.add_item(hq_button)

        # Dynamic Conversant Profile Shortcut Button
        from catalogs.scenario_data import is_mechanic_enabled
        if not in_combat and (is_mechanic_enabled(scen_key, "contact_list") or is_mechanic_enabled(scen_key, "relationship_meter")):
            from mechanics.world.venues.mobility import get_session_dialogue_partners
            dialogue_partners = get_session_dialogue_partners(session)
            if dialogue_partners:
                contacts = preloaded_contacts if preloaded_contacts is not None else db.get_contacts(session_id)
                matching_contacts = []
                for dp in dialogue_partners:
                    for c in contacts:
                        if is_matching_contact_dialogue_partner(c, dp):
                            if not any(mc.get("name") == c.get("name") for mc in matching_contacts):
                                matching_contacts.append(c)
                from catalogs import namegen
                for contact in matching_contacts:
                    if len(self.children) >= 25:
                        break
                    c_name = str(contact.get("name") or "Contact").strip()
                    label_name = namegen.get_display_short_name(c_name, max_len=15)
                    profile_btn = discord.ui.Button(
                        label=f"Profile: {label_name}"[:80],
                        style=discord.ButtonStyle.secondary,
                        emoji="👤"
                    )
                    profile_btn.callback = self._make_contact_profile_callback(contact)
                    self.add_item(profile_btn)


    async def _phone_callback(self, interaction: discord.Interaction):
        if self.member_ids and interaction.user.id not in self.member_ids:
            msg = "You're not part of this adventure."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
            return
        from mechanics.phone import build_phone_home_embed, PhoneMainView
        embed = await adb(build_phone_home_embed, self.session_id, interaction.user.id)
        view = PhoneMainView(self.cog, self.session_id, interaction.user.id)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        except discord.HTTPException as e:
            if getattr(e, "code", None) == 40060:
                await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            else:
                raise

    def _make_contact_profile_callback(self, contact: dict):
        async def _profile_callback(interaction: discord.Interaction):
            if self.member_ids and interaction.user.id not in self.member_ids:
                msg = "You're not part of this adventure."
                if interaction.response.is_done():
                    await interaction.followup.send(msg, ephemeral=True)
                else:
                    await interaction.response.send_message(msg, ephemeral=True)
                return
            from cogs.contacts.contacts_cog import build_contact_detail_embed, ContactView

            def _load_profile_ctx(sid: int, uid: int):
                sess_obj = db.get_session(sid) or {}
                scen = sess_obj.get("scenario", "fantasy")
                emb = build_contact_detail_embed(contact, scen, user_id=uid)
                ch = db.get_character(uid)
                cid = ch.get("id", 0) if ch else 0
                c_list = db.get_contacts(sid, character_id=cid)
                return scen, emb, c_list

            scen_key, embed, contacts = await adb(_load_profile_ctx, self.session_id, interaction.user.id)
            view = ContactView(
                contacts, scen_key, interaction.user.id,
                active_contact=contact,
                session_id=self.session_id, cog=self.cog
            )
            try:
                if interaction.response.is_done():
                    await interaction.followup.send(embed=embed, view=view, ephemeral=True)
                else:
                    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
            except discord.HTTPException as e:
                if getattr(e, "code", None) == 40060:
                    await interaction.followup.send(embed=embed, view=view, ephemeral=True)
                else:
                    raise
        return _profile_callback


    async def _examine_callback(self, interaction: discord.Interaction):
        if self.member_ids and interaction.user.id not in self.member_ids:
            await interaction.response.send_message("You're not part of this adventure.", ephemeral=True)
            return
        await _send_ephemeral_examine(self.session_id, interaction)

    async def _stealth_callback(self, interaction: discord.Interaction):
        if self.member_ids and interaction.user.id not in self.member_ids:
            await interaction.response.send_message("You're not part of this adventure.", ephemeral=True)
            return

        from mechanics.system.concurrency import distributed_session_lock, LockAcquisitionError
        from mechanics.stealth import (
            toggle_stealth_stance,
            is_actor_hidden,
            any_actor_hidden,
            sync_stealth_choices_for_toggle,
        )
        from services.examine_service import invalidate_examine_cache

        try:
            async with distributed_session_lock(self.session_id, raise_http_error=False):
                session = await adb(db.get_session, self.session_id)
                if not session:
                    await interaction.response.send_message("Session not found.", ephemeral=True)
                    return

                if str(interaction.user.id) in session.get("pending_picks", {}):
                    await interaction.response.send_message("You've already locked in your action this round.", ephemeral=True)
                    return

                new_active = not is_actor_hidden(session, interaction.user.id)
                toggle_stealth_stance(session, new_active, user_id=interaction.user.id)
                updated_choices = sync_stealth_choices_for_toggle(
                    session, interaction.user.id, new_active
                )
                await adb(
                    db.update_session,
                    self.session_id,
                    stealth_state=session["stealth_state"],
                    choices=updated_choices,
                )
                invalidate_examine_cache(self.session_id)
                self._choices = updated_choices
        except LockAcquisitionError:
            await interaction.response.send_message(
                "Turn resolution is currently in progress. Please wait a moment.", ephemeral=True
            )
            return

        meter = session["stealth_state"].get("detection_meter", 0)
        any_hidden = any_actor_hidden(session)
        self.stealth_btn.label = f"Sneaking ({meter}%)" if any_hidden else "Stealth"
        self.stealth_btn.style = discord.ButtonStyle.primary if any_hidden else discord.ButtonStyle.secondary

        try:
            if getattr(self, "_choice_dropdown", None) is not None and getattr(self, "_choices", None) is not None:
                refreshed_dd = await adb(
                    ChoiceDropdown,
                    self.cog,
                    self.session_id,
                    self._choices,
                    None,
                    True,
                    None,
                    self.party,
                    session=session,
                )
                self._choice_dropdown.options = refreshed_dd.options
        except Exception:
            pass

        status_msg = (
            f"🥷 **Stealth Stance Active**: Moving in concealment ({meter}% detection). Actions will remain quiet until broken."
            if new_active else
            "🚶 **Stealth Stance Disengaged**: Stepped out of concealment into plain sight."
        )

        try:
            if not interaction.response.is_done():
                await interaction.response.edit_message(view=self)
                await interaction.followup.send(status_msg, ephemeral=True)
            else:
                await interaction.followup.send(status_msg, ephemeral=True)
        except (discord.NotFound, discord.HTTPException):
            pass

    async def _move_location_callback(self, interaction: discord.Interaction):
        if self.member_ids and interaction.user.id not in self.member_ids:
            msg = "You're not part of this adventure."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
            return

        # Defer immediately to avoid Discord's 3-second interaction timeout & race conditions
        if not interaction.response.is_done():
            try:
                await interaction.response.defer(ephemeral=True)
            except (discord.HTTPException, discord.NotFound):
                pass

        session = await adb(db.get_session, self.session_id)
        from mechanics.combat import is_in_combat
        if is_in_combat(session):
            msg = "❌ **Cannot travel while engaged in combat!** Defeat your enemies or flee first."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
            return

        def _prepare_move_ctx(sid: int, uid: int, sess_obj: dict | None):
            scen = sess_obj.get("scenario", "fantasy") if sess_obj else "fantasy"
            c_loc = sess_obj.get("current_location", "") if sess_obj else ""
            ch = db.get_character(uid)
            c_name = ch.get("name", "") if ch else ""
            from mechanics.world.locations import (
                parse_tiered_location,
                get_zone_summary_tree,
                process_llm_location_update,
                sanitize_location_target,
            )
            for wp in (db.get_all_session_active_waypoints(sid) or []):
                target_loc = wp.get("target_location", "").strip()
                if target_loc:
                    clean_target = sanitize_location_target(target_loc, session_id=sid, scen_key=scen, char_name=c_name)
                    process_llm_location_update(sid, clean_target, scen, char_name=c_name)
            c_z, _, _ = parse_tiered_location(c_loc, scen, session_id=sid, char_name=c_name)
            z_sum = get_zone_summary_tree(sid, scen, current_loc=c_loc, char_name=c_name)
            emb = build_zone_places_embed(sid, c_z, scen, current_loc=c_loc, char_name=c_name)
            return scen, c_loc, c_name, c_z, z_sum, emb

        scen_key, cur_loc, char_name, curr_z, zones_summary, embed = await adb(
            _prepare_move_ctx, self.session_id, interaction.user.id, session
        )
        view = PrimarySelectView(self.cog, self.session_id, scen_key, zone_name=curr_z, zones_summary=zones_summary, current_loc=cur_loc, char_name=char_name, sync=True, user_id=interaction.user.id)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        except discord.HTTPException as e:
            if getattr(e, "code", None) == 40060:
                await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            else:
                raise

    async def _notice_board_callback(self, interaction: discord.Interaction):
        session = await adb(db.get_session, self.session_id)
        if not session:
            await interaction.response.send_message("Session not found.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        from mechanics.social.factions.factions_engine import resolve_board_club_faction_for_location
        board_club = await adb(
            resolve_board_club_faction_for_location,
            self.session_id,
            str(session.get("current_location") or ""),
            str(session.get("scenario") or ""),
        )
        bounties = (
            await game_engine.generate_faction_bounty_board(session, board_club)
            if board_club
            else await game_engine.generate_bounty_board(session)
        )
        embed = _build_bounty_board_embed(session, bounties)
        view = BountyBoardView(session, bounties)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    async def _party_dialogue_callback(self, interaction: discord.Interaction):
        party_npcs = await adb(db.get_session_party_npcs, self.session_id)
        if not party_npcs:
            await interaction.response.send_message("You have no companions in your party.", ephemeral=True)
            return
        embed = discord.Embed(
            title="🤝 Party Companions",
            description="Select a companion to speak with or manage:",
            color=discord.Color.teal()
        )
        view = PartyDialogueSelectView(self.cog, self.session_id, interaction.user.id, sync=True, party_npcs=party_npcs)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    def _make_callback(self, idx: int):
        async def callback(interaction: discord.Interaction):
            chosen = self.choices[idx] if getattr(self, "choices", None) and 0 <= idx < len(self.choices) else None
            await self.cog.handle_sync_pick(interaction, self.session_id, choice_index=idx, direct_choice=chosen)
        return callback

    async def _custom_callback(self, interaction: discord.Interaction):
        if self.member_ids and interaction.user.id not in self.member_ids:
            await interaction.response.send_message("You're not part of this adventure.", ephemeral=True)
            return
        session = await adb(db.get_session, self.session_id)
        if not session:
            await interaction.response.send_message("Session not found.", ephemeral=True)
            return
        if str(interaction.user.id) in session["pending_picks"]:
            await interaction.response.send_message("You've already locked in your action this round.",
                                                      ephemeral=True)
            return
        await interaction.response.send_modal(CustomActionModal(self.cog, self.session_id, sync=True))

    async def _use_item_callback(self, interaction: discord.Interaction):
        if self.member_ids and interaction.user.id not in self.member_ids:
            await interaction.response.send_message("You're not part of this adventure.", ephemeral=True)
            return
        session, inv = await asyncio.gather(
            adb(db.get_session, self.session_id),
            adb(db.get_inventory, interaction.user.id),
        )
        if not session:
            await interaction.response.send_message("Session not found.", ephemeral=True)
            return
        if str(interaction.user.id) in session["pending_picks"]:
            await interaction.response.send_message("You've already locked in your action this round.", ephemeral=True)
            return
        carried = [i for i in (inv or []) if not i.get("equipped")]
        if not carried:
            await interaction.response.send_message("❌ You have no carried items in your inventory.", ephemeral=True)
            return
        view = SceneItemSelectView(self.cog, self.session_id, interaction.user.id, carried, sync=True)
        await interaction.response.send_message("🎒 Select an item from your bag to use:", view=view, ephemeral=True)

    async def _retry_callback(self, interaction: discord.Interaction):
        if self.member_ids and interaction.user.id not in self.member_ids:
            await interaction.response.send_message("You're not part of this adventure.", ephemeral=True)
            return
        if not interaction.response.is_done():
            try:
                await interaction.response.defer()
            except (discord.NotFound, discord.HTTPException):
                pass
        await self.cog.handle_retry(interaction, self.session_id)

    async def _talk_to_merchant(self, interaction: discord.Interaction):
        # Deliberately does not check/consume pending_picks -- Task 3 treats
        # this as an orthogonal side-channel to the normal pick flow (see
        # _handle_talk_to_merchant's docstring).
        await _handle_talk_to_merchant(self.cog, self.session_id, interaction)

    async def _faction_hq_callback(self, interaction: discord.Interaction):
        if self.member_ids and interaction.user.id not in self.member_ids:
            await interaction.response.send_message("You're not part of this adventure.", ephemeral=True)
            return
        await self.cog.open_faction_hq_menu(interaction, self.session_id, interaction.user.id)


from .quests import BountyBoardView
from .social import PartyDialogueSelectView
from .locations import PrimarySelectView, SceneItemSelectView


class GameOverView(discord.ui.View):
    """View presented upon party defeat or game over, providing interactive reload and restart options."""
    def __init__(self, cog, session_id: int, user_id: int):
        super().__init__(timeout=600)
        self.cog = cog
        self.session_id = session_id
        self.user_id = user_id

    @discord.ui.button(label="Reload Checkpoint", style=discord.ButtonStyle.danger, emoji="🔄")
    async def reload_checkpoint(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Only the session owner can reload.", ephemeral=True)
            return
        await interaction.response.defer()
        saves = await adb(db.list_adventure_saves, self.user_id)
        if not saves:
            await interaction.followup.send("No saved checkpoints found. Please restart with `/adventure start`.", ephemeral=True)
            return
        latest_slot = saves[0]["slot_name"]
        try:
            async with distributed_adventure_lock(self.user_id):
                res = await adb(db.load_adventure_slot, self.user_id, latest_slot)
                new_sid = res.get("id") or res.get("new_session_id")
                await interaction.followup.send(f"🔄 Checkpoint **{latest_slot}** reloaded! Use `/adventure status` or continue in session #{new_sid}.")
        except Exception as e:
            await interaction.followup.send(f"Failed to reload checkpoint: {e}", ephemeral=True)

    @discord.ui.button(label="Restart Campaign", style=discord.ButtonStyle.secondary, emoji="🏠")
    async def restart_campaign(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Only the session owner can restart.", ephemeral=True)
            return
        await interaction.response.send_message("Campaign concluded. You can begin anew at any time with `/adventure start`.")
