"""Discord UI views for Faction HQ and Club operations.

Belongs here: interactive `FactionHQView` menu for HQ rest, enlistment, quartermaster, bounty board, and promotion trials. Does not belong here: Layer-2 faction reputation math (`mechanics/social/factions/`) or REST endpoints (`api/routes/codex_phone/factions.py`).
"""
from __future__ import annotations

import discord

import db


class FactionHQView(discord.ui.View):
    def __init__(self, cog, session_id: int, member_ids: list, faction: dict, *, session: dict | None = None):
        super().__init__(timeout=1800)
        self.cog = cog
        self.session_id = session_id
        self.member_ids = [int(m) for m in (member_ids or []) if m is not None]
        self.faction = faction
        self._initial_session = session
        self.build_buttons(None)

    def _in_party(self, user_id: int) -> bool:
        return int(user_id) in self.member_ids

    async def _resolve_allowed_party_ids(self) -> set[int]:
        if self.member_ids:
            return set(self.member_ids)
        if not self.session_id:
            return set()

        def _fetch_party_ids(sid: int) -> set[int]:
            ids: set[int] = set()
            for m in (db.get_session_members(sid) or []):
                if m is not None:
                    ids.add(int(m))
            sess = db.get_session(sid)
            if sess:
                if sess.get("host_user_id") is not None:
                    ids.add(int(sess["host_user_id"]))
                for u in (sess.get("turn_order") or []):
                    if u is not None:
                        ids.add(int(u))
            return ids

        resolved = await db.adb(_fetch_party_ids, int(self.session_id))
        if resolved:
            self.member_ids = sorted(resolved)
        return resolved

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        uid = int(interaction.user.id)
        allowed = await self._resolve_allowed_party_ids()
        if not allowed or uid not in allowed:
            if interaction.response.is_done() is not True:
                await interaction.response.send_message("You're not in this session.", ephemeral=True)
            return False
        return True

    def build_buttons(self, user_id: int = None):
        self.clear_items()
        is_spirit_court = (
            str(self.faction.get("category") or "").strip().lower() == "spirit_court"
            or self.faction.get("is_joinable") == 0
            or self.faction.get("joinable") is False
        )
        if not is_spirit_court:
            btn = discord.ui.Button(label="Apply to Join", style=discord.ButtonStyle.success, emoji="📝")
            btn.callback = self._on_apply
            self.add_item(btn)

        btn = discord.ui.Button(label="Rest at HQ", style=discord.ButtonStyle.primary, emoji="🏕️")
        btn.callback = self._on_rest
        self.add_item(btn)

        if not is_spirit_court:
            btn = discord.ui.Button(label="Quartermaster", style=discord.ButtonStyle.success, emoji="🛍️")
            btn.callback = self._on_quartermaster
            self.add_item(btn)

        btn = discord.ui.Button(label="Bounty Board", style=discord.ButtonStyle.secondary, emoji="📋")
        btn.callback = self._on_bounty
        self.add_item(btn)

        if not is_spirit_court:
            btn = discord.ui.Button(label="Promotion Trial", style=discord.ButtonStyle.danger, emoji="⚔️")
            btn.callback = self._on_promotion
            self.add_item(btn)

        try:
            from catalogs import scenario_data as _sd_fhq

            sess_fhq = self._initial_session or (db.get_session(self.session_id) if self.session_id else None)
            if not is_spirit_court and sess_fhq and _sd_fhq.is_anomalous_incursions_scenario(sess_fhq.get("scenario", "")):
                cal_btn = discord.ui.Button(label="Telemetry Calibration", style=discord.ButtonStyle.primary, emoji="🧬")
                cal_btn.callback = self._on_calibrate
                self.add_item(cal_btn)
        except Exception:
            pass

        if not is_spirit_court:
            leave = discord.ui.Button(label="Leave HQ", style=discord.ButtonStyle.secondary, emoji="🚪")
            leave.callback = self._on_leave
            self.add_item(leave)

    async def _on_apply(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_apply(interaction, self.session_id, interaction.user.id, self.faction)

    async def _on_rest(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_rest(interaction, self.session_id, interaction.user.id, self.faction)

    async def _on_quartermaster(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_quartermaster(interaction, self.session_id, interaction.user.id, self.faction)

    async def _on_bounty(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_bounty(interaction, self.session_id, interaction.user.id, self.faction)

    async def _on_promotion(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_promotion(interaction, self.session_id, interaction.user.id, self.faction)

    async def _on_calibrate(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        from .loadout import TelemetryCalibrationView

        cur_3axis = (await db.adb(db.get_character_3axis, interaction.user.id)) or {}
        view = TelemetryCalibrationView(
            self.cog,
            interaction.user.id,
            self.session_id,
            str(self.faction.get("faction_id") or ""),
            current_3axis=cur_3axis,
        )
        await interaction.response.send_message(
            "🧬 **HQ Telemetry Calibration** (Requires **Tier 4+ Senior Rank**, **500G**, **1x Hume Core**, max **1 per chapter/arc**):\n"
            "Select your recalibrated **Attribute**, **Combat Archetype**, and **Ability Medium** below:",
            view=view,
            ephemeral=True,
        )

    async def _on_leave(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_leave(interaction, self.session_id, interaction.user.id)
