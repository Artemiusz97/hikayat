import asyncio
import logging
import discord
import db
from db import adb
from mechanics.social.factions.factions_engine import (
    infer_anomalous_faction_archetype,
    is_nsfw_salon_faction,
    is_spirit_court_faction,
    validate_club_quartermaster_hours,
    validate_faction_hq_action_access,
    validate_major_club_subroom_action,
)
from mechanics.system.concurrency import LockAcquisitionError, distributed_adventure_lock
from mechanics.world.locations import reveal_hidden_club_facility

logger = logging.getLogger(__name__)


async def _reply_lock_busy(interaction: discord.Interaction, exc: LockAcquisitionError) -> None:
    msg = f"⏳ {exc}"
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


class FactionMixin:
    """Faction HQ menu, membership application, safehouse rest, quartermaster, bounty, and promotion trial handlers for AdventureCog."""

    async def open_faction_hq_menu(self, interaction: discord.Interaction, session_id: int, user_id: int):
        session = await adb(db.get_session, session_id)
        if not session:
            await interaction.response.send_message("Session not found.", ephemeral=True)
            return
        current_loc = session.get("current_location", "")
        faction, char = await asyncio.gather(
            adb(db.get_faction_by_hq, session_id, current_loc),
            adb(db.get_character, user_id, session_id=session_id),
        )
        if not faction:
            await interaction.response.send_message("No Faction HQ here.", ephemeral=True)
            return
        
        from .views.factions import FactionHQView
        view = FactionHQView(self, session_id, session["turn_order"], faction, session=session)
        embed = discord.Embed(title=f"🏛️ {faction.get('name', 'HQ')} Headquarters",
                              description=faction.get("notes", "A bustling center of faction activity."),
                              color=discord.Color.blurple())
        
        rep = faction.get("reputation_score", 0)
        from mechanics.social.factions.factions_engine import get_faction_tier
        tier = get_faction_tier(rep)
        
        embed.add_field(name="Your Standing", value=f"**{tier['name']}** ({rep:+d})", inline=True)
        if char and char.get("joined_faction_id") == faction["faction_id"]:
            embed.add_field(name="Your Rank", value=f"Rank {char.get('faction_rank', 1)}: {char.get('faction_title', 'Member')}", inline=True)
        else:
            embed.add_field(name="Membership", value="Not a member", inline=True)
            
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    async def faction_apply(self, interaction: discord.Interaction, session_id: int, user_id: int, faction: dict):
        from catalogs import scenario_data

        try:
            async with distributed_adventure_lock(user_id, session_id):
                session = (await adb(db.get_session, session_id)) or {}
                if is_spirit_court_faction(faction):
                    await interaction.response.send_message(
                        f"**{faction.get('name', 'Spirit Court')}** is an autonomous Spirit Court; formal enlistment is not required.",
                        ephemeral=True,
                    )
                    return
                subroom_err = await adb(
                    validate_major_club_subroom_action,
                    session_id,
                    faction,
                    "join",
                    session.get("current_location", ""),
                    session.get("scenario", ""),
                )
                if subroom_err:
                    await interaction.response.send_message(subroom_err, ephemeral=True)
                    return
                if scenario_data.is_anomalous_incursions_scenario(session.get("scenario", "")):
                    from mechanics.social.factions.factions_engine import join_or_transfer_anomalous_faction

                    target_fac = (
                        infer_anomalous_faction_archetype(faction)
                        or faction.get("faction_id")
                        or faction.get("name", "")
                    )
                    res = await adb(join_or_transfer_anomalous_faction, session_id, target_fac, user_id)
                    if not res.get("success"):
                        await interaction.response.send_message(
                            res.get("error") or "Unable to enlist in this faction.",
                            ephemeral=True,
                        )
                        return
                    if is_nsfw_salon_faction(faction):
                        await adb(reveal_hidden_club_facility, session_id, "loc_nsfw_club_facility", int(session.get("turn_count") or 0))
                    await interaction.response.send_message(
                        res.get("message") or f"Welcome to **{faction.get('name', 'the faction')}**!",
                        ephemeral=True,
                    )
                    return

                char = await adb(db.get_character, user_id, session_id=session_id)
                if not char:
                    await interaction.response.send_message("No character found.", ephemeral=True)
                    return
                if char.get("joined_faction_id"):
                    await interaction.response.send_message("You are already pledged to a faction! Defecting carries severe penalties.", ephemeral=True)
                    return

                # Join faction logic
                await adb(db.set_character_faction_membership, char["id"], faction["faction_id"], 1, "Initiate")
                if is_nsfw_salon_faction(faction):
                    await adb(reveal_hidden_club_facility, session_id, "loc_nsfw_club_facility", int(session.get("turn_count") or 0))
                await interaction.response.send_message(f"Welcome to **{faction.get('name', 'the faction')}**! You are now a member.", ephemeral=True)
        except LockAcquisitionError as exc:
            await _reply_lock_busy(interaction, exc)
            return

    async def faction_rest(self, interaction: discord.Interaction, session_id: int, user_id: int, faction: dict):
        try:
            async with distributed_adventure_lock(user_id, session_id):
                session = (await adb(db.get_session, session_id)) or {}
                subroom_err = await adb(
                    validate_major_club_subroom_action,
                    session_id,
                    faction,
                    "rest",
                    session.get("current_location", ""),
                    session.get("scenario", ""),
                )
                if subroom_err:
                    await interaction.response.send_message(subroom_err, ephemeral=True)
                    return
                hq_ok, hq_err, _ = await adb(
                    validate_faction_hq_action_access, session_id, user_id, faction, "rest", session
                )
                if not hq_ok:
                    await interaction.response.send_message(hq_err, ephemeral=True)
                    return

                char = await adb(db.get_character, user_id, session_id=session_id)
                if char:
                    await adb(
                        db.apply_hp_mp_delta,
                        user_id,
                        char["max_hp"],
                        char["max_mp"],
                        0,
                        character_id=char["id"],
                        session_id=session_id,
                    )
                party_npcs_rest = await adb(db.get_session_party_npcs, session_id)
                if party_npcs_rest:
                    rested_companions = []
                    for p_comp in party_npcs_rest:
                        if isinstance(p_comp, dict):
                            p_comp = dict(p_comp)
                            p_comp["hp"] = int(p_comp.get("max_hp", p_comp.get("hp", 100)) or 100)
                            p_comp["mp"] = int(p_comp.get("max_mp", p_comp.get("mp", 0)) or 0)
                            p_comp["status_effects"] = [
                                s for s in (p_comp.get("status_effects") or [])
                                if not any(k in str(s).lower() for k in ("incapacitated", "knocked out", "exhausted", "triage"))
                            ]
                            rested_companions.append(p_comp)
                    await adb(db.set_session_party_npcs, session_id, rested_companions)
                await interaction.response.send_message("You rest at the faction safehouse, recovering all HP and MP safely.", ephemeral=True)
        except LockAcquisitionError as exc:
            await _reply_lock_busy(interaction, exc)
            return

    async def faction_quartermaster(self, interaction: discord.Interaction, session_id: int, user_id: int, faction: dict):
        from catalogs import scenario_data
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True)

        try:
            async with distributed_adventure_lock(user_id, session_id):
                session = (await adb(db.get_session, session_id)) or {}
                current_day, current_minute, _ = await adb(db.get_session_time, session_id)
                subroom_err = await adb(
                    validate_major_club_subroom_action,
                    session_id,
                    faction,
                    "quartermaster",
                    session.get("current_location", ""),
                    session.get("scenario", ""),
                )
                if subroom_err:
                    await interaction.followup.send(subroom_err, ephemeral=True)
                    return
                hq_ok, hq_err, _ = await adb(
                    validate_faction_hq_action_access, session_id, user_id, faction, "quartermaster", session
                )
                if not hq_ok:
                    await interaction.followup.send(hq_err, ephemeral=True)
                    return
                hours_err = validate_club_quartermaster_hours(faction, current_minute)
                if hours_err:
                    await interaction.followup.send(hours_err, ephemeral=True)
                    return
                is_anom = scenario_data.is_anomalous_incursions_scenario(session.get("scenario", ""))
                fac_arch = infer_anomalous_faction_archetype(faction) if is_anom else ""
                merchant = session.setdefault("merchant", {})
                faction_id = faction.get("faction_id") or faction.get("id") or faction.get("name", "default")
                faction_key = (
                    f"faction_{faction_id}:monastic_daily"
                    if (is_anom and fac_arch == "monastic_order")
                    else f"faction_{faction_id}"
                )

                from cogs.adventure.views.merchant import BuySelectView
                from mechanics.economy.merchant import (
                    generate_faction_quartermaster_shop,
                    get_or_create_merchant_catalogue,
                    update_merchant_catalogue,
                    compute_effective_shop_item_price,
                    get_anomalous_shop_faction_context,
                )

                cat_entry, needs_restock = get_or_create_merchant_catalogue(
                    merchant, faction_key, current_day, current_minute
                )
                if needs_restock:
                    shop = await generate_faction_quartermaster_shop(faction, session)
                    cat_entry = update_merchant_catalogue(merchant, faction_key, shop, current_day, current_minute)

                discount = 0 if is_anom else cat_entry.get("discount_pct", 0)
                merchant.update({
                    "active": True,
                    "active_store_key": faction_key,
                    "stock": cat_entry["stock"],
                    "discount_pct": discount,
                    "is_faction_quartermaster": True,
                    "quartermaster_faction_arch": fac_arch if is_anom else (faction.get("archetype_key") or faction.get("category") or ""),
                    "restock_day": cat_entry.get("restock_day", current_day),
                    "restock_minute": cat_entry.get("restock_minute", current_minute),
                })
                await adb(db.save_merchant_state, session_id, merchant)

                stock = [item for item in cat_entry.get("stock", []) if item.get("quantity", 0) > 0]
                if not stock:
                    await interaction.followup.send(
                        f"📦 The quartermaster's stock is sold out for today. Wares will restock on **Day {current_day + 1}**!",
                        ephemeral=True
                    )
                    return

                shop_ctx = await adb(
                    get_anomalous_shop_faction_context,
                    session,
                    session.get("current_location", ""),
                    False,
                    user_id,
                )
                view = BuySelectView(self, session_id, stock, discount, shop_ctx=shop_ctx, user_id=user_id)
                lines = "\n".join(
                    f"**{i['name']}** ({i['item_type']}) — {compute_effective_shop_item_price(i, shop_ctx=shop_ctx, discount_pct=discount)}g "
                    f"x{i['quantity']}\n{i.get('description') or ''}".rstrip()
                    for i in stock)

                intro = cat_entry.get("intro_narrative") or "Exclusive wares available for faction operatives."
                embed = discord.Embed(title="🛍️ Faction Quartermaster", description=intro, color=discord.Color.dark_gold())
                embed.add_field(name="Discount", value=f"{discount}% off", inline=False)
                embed.set_footer(text=f"🕒 Daily Restock: Start of Day {current_day + 1}")
                content = f"**For sale:**\n{lines}"
                if len(content) > 1950:
                    content = content[:1920] + "\n\n*(additional items available in dropdown below)*"
                await interaction.followup.send(content=content, embed=embed, view=view, ephemeral=True)
        except LockAcquisitionError as exc:
            await _reply_lock_busy(interaction, exc)
            return

    async def faction_bounty(self, interaction: discord.Interaction, session_id: int, user_id: int, faction: dict):
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True)

        session = (await adb(db.get_session, session_id)) or {}
        subroom_err = await adb(
            validate_major_club_subroom_action,
            session_id,
            faction,
            "bounty",
            session.get("current_location", ""),
            session.get("scenario", ""),
        )
        if subroom_err:
            await interaction.followup.send(subroom_err, ephemeral=True)
            return
        hq_ok, hq_err, _ = await adb(
            validate_faction_hq_action_access, session_id, user_id, faction, "bounty", session
        )
        if not hq_ok:
            await interaction.followup.send(hq_err, ephemeral=True)
            return
        from mechanics.narrative.quests.bounty import generate_faction_bounty_board, get_faction_rep_reward_from_quest
        from cogs.adventure.views.quests import BountyBoardView
        bounties = await generate_faction_bounty_board(session, faction, force_refresh=False)
        
        if not bounties:
            await interaction.followup.send("No faction bounties are currently available.", ephemeral=True)
            return
            
        embed = discord.Embed(title="📋 Faction Bounty Board", description="Exclusive tasks for members.", color=discord.Color.dark_red())
        for b in bounties[:25]:
            rep_reward = get_faction_rep_reward_from_quest(b)
            req = f"{b['reward_xp']} XP | {b['reward_gold']} Gold | +{rep_reward} Faction Rep"
            if b.get("reward_item"):
                req += f" | {b['reward_item']}"
            f_name = f"[{b['status']}] {b['title']}"[:250]
            f_val = f"{b['objective']}\n**Reward:** {req}"[:1020]
            embed.add_field(name=f_name, value=f_val, inline=False)
            
        avail_bounties = [b for b in bounties if b.get("status") == "Available"]
        view = BountyBoardView(session, avail_bounties) if session else None
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    async def faction_calibrate(
        self,
        interaction: discord.Interaction,
        session_id: int,
        user_id: int,
        faction_id: str,
        attribute: str,
        combat_archetype: str,
        ability_medium: str,
    ):
        from api.routes.codex_phone import faction_hq_action
        from api.deps import FactionHQActionRequest
        from fastapi import HTTPException

        if not interaction.response.is_done():
            await interaction.response.defer()
        try:
            res = await faction_hq_action(
                session_id,
                FactionHQActionRequest(
                    user_id=user_id,
                    faction_id=faction_id,
                    action="calibrate",
                    attribute=attribute,
                    combat_archetype=combat_archetype,
                    ability_medium=ability_medium,
                ),
            )
            await interaction.edit_original_response(
                content=f"🧬 **Telemetry Calibration Complete!** {res.get('message', '')}",
                view=None,
            )
        except HTTPException as exc:
            await interaction.edit_original_response(content=f"❌ Calibration denied: {exc.detail}", view=None)

    async def faction_promotion(self, interaction: discord.Interaction, session_id: int, user_id: int, faction: dict):
        from catalogs import scenario_data

        directive = ""
        try:
            async with distributed_adventure_lock(user_id, session_id):
                session = (await adb(db.get_session, session_id)) or {}
                if is_spirit_court_faction(faction):
                    await interaction.response.send_message(
                        f"**{faction.get('name', 'Spirit Court')}** is an autonomous Spirit Court; formal enlistment is not required.",
                        ephemeral=True,
                    )
                    return
                subroom_err = await adb(
                    validate_major_club_subroom_action,
                    session_id,
                    faction,
                    "promote",
                    session.get("current_location", ""),
                    session.get("scenario", ""),
                )
                if subroom_err:
                    await interaction.response.send_message(subroom_err, ephemeral=True)
                    return
                if scenario_data.is_anomalous_incursions_scenario(session.get("scenario", "")):
                    from mechanics.social.factions.factions_engine import get_anomalous_faction_state

                    a_state = await adb(get_anomalous_faction_state, session_id, user_id)
                    tier = int(a_state.get("promotion_tier", 0) or 0)
                    title = a_state.get("promotion_title") or "Independent Freelancer"
                    rep = int(a_state.get("promotion_rep", 0) or 0)
                    if a_state.get("faction_archetype_key") == "freelancer" or tier <= 0:
                        await interaction.response.send_message(
                            "Independent Freelancers do not hold agency rank. Enlist at a joinable Faction HQ first!",
                            ephemeral=True,
                        )
                        return
                    await interaction.response.send_message(
                        f"🎖️ **Agent Promotion Meter**: **Tier {tier} — {title}** ({rep}/100 Rep).\n"
                        "Promotions in Anomalous Incursions advance automatically at **20 / 45 / 70 / 90 Rep** by completing Daily Mandatory Dispatches and Agency Bounties (no duel trials required).",
                        ephemeral=True,
                    )
                    return

                char = await adb(db.get_character, user_id, session_id=session_id)
                rep = faction.get("reputation_score", 0)
                from mechanics.social.factions.factions_engine import get_eligible_rank, get_rank_title, get_incumbent_at_rank, get_promotion_trial_directive

                template = faction.get("hierarchy_template", "default")
                eligible = get_eligible_rank(template, rep)
                current_rank = char.get("faction_rank", 1)

                if eligible <= current_rank:
                    await interaction.response.send_message("You don't have enough reputation to challenge for the next rank yet.", ephemeral=True)
                    return

                target_rank = current_rank + 1
                roster = faction.get("leadership_roster", [])
                incumbent_name = get_incumbent_at_rank(roster, target_rank)

                if not incumbent_name:
                    # Slot is vacant or already held by a player (edge case), auto-promote
                    new_title = get_rank_title(template, target_rank)
                    from mechanics.social.factions.factions_engine import promote_player_in_roster
                    new_roster = promote_player_in_roster(roster, char["name"], target_rank, template)
                    await adb(db.update_faction_leadership_roster, session_id, faction["faction_id"], new_roster)
                    await adb(db.set_character_faction_membership, char["id"], faction["faction_id"], target_rank, new_title)
                    await interaction.response.send_message(f"You have been promoted to **{new_title}**!", ephemeral=True)
                    return

                # Store pending promotion in session so game_engine can resolve it
                session = (await adb(db.get_session, session_id)) or {}
                if session.get("pending_promotion"):
                    await interaction.response.send_message(
                        "⏳ A promotion trial is already pending resolution. Please wait for it to finish.",
                        ephemeral=True,
                    )
                    return
                scen_key = session.get("scenario", "fantasy")
                session["pending_promotion"] = {
                    "faction_id": faction["faction_id"],
                    "target_rank": target_rank,
                    "player_name": char["name"],
                    "template": template
                }
                await adb(db.update_session, session_id, extra={"pending_promotion": session["pending_promotion"]})

                # Inject the promotion trial directive into the current turn
                directive = get_promotion_trial_directive(current_rank, target_rank, incumbent_name, faction.get("name", "Faction"), template, scen_key)

                embed = discord.Embed(title="⚔️ Promotion Trial Triggered", description=f"You have challenged **{incumbent_name}** for the rank of {get_rank_title(template, target_rank)}! Wait for the GM to respond.", color=discord.Color.red())
                await interaction.response.send_message(embed=embed, ephemeral=False)
        except LockAcquisitionError as exc:
            await _reply_lock_busy(interaction, exc)
            return

        # We manually trigger an LLM turn to resolve the challenge setup (outside lock to avoid re-entry deadlock)
        try:
            await self._trigger_promotion_trial_turn(interaction, session_id, directive)
        except Exception:
            await adb(db.update_session, session_id, extra={"pending_promotion": None})
            raise

    async def _trigger_promotion_trial_turn(self, interaction: discord.Interaction, session_id: int, directive: str):
        # We simulate a turn submission with the directive embedded in the narrative
        def _load_trial_ctx():
            s = db.get_session(session_id)
            ac = db.get_character(interaction.user.id, session_id=session_id)
            return s, ac

        session, actor_char = await adb(_load_trial_ctx)
        
        async def background_task():
            from services.turn_service import TurnService
            user_action = f"Player initiates promotion trial:\n\n{directive}"

            if not interaction.channel:
                return
            await interaction.channel.send("*(The GM is setting up the promotion trial...)*")
            try:
                action = await TurnService.prepare_and_roll_action(
                    session_id=session_id,
                    user_id=interaction.user.id,
                    raw_pick={"direct_choice": {"label": user_action, "stat": "NONE", "requirement": 0, "mp_cost": 0}},
                    session=session,
                    char=dict(actor_char) if actor_char else None,
                    enforce_explicit_mp=False,
                )
                turn_res = await TurnService.resolve_action(session_id, interaction.user.id, action, mode="solo")
                outcome = turn_res.outcome
                
                # Render next turn
                from .embeds import sync_scene_embed, scene_embed
                updated_session = await adb(db.get_session, session_id)
                updated_party = list(await asyncio.gather(
                    *[(asyncio.gather(adb(db.get_character, uid), adb(db.get_inventory, uid)))
                      for uid in updated_session["turn_order"]]
                ))
                
                from cogs.adventure import SyncChoiceView, ChoiceView
                if updated_session["mode"] == "sync":
                    embeds = sync_scene_embed(updated_session, updated_party, updated_session["scene_title"], updated_session["narrative"], updated_session["choices"], updated_session["turn_order"])
                    view = await SyncChoiceView.create(
                        self, session_id, updated_session["turn_order"], updated_session["choices"],
                        updated_party, updated_session["merchant"], session=updated_session,
                    )
                else:
                    turn_uid = db.current_turn_user_id(updated_session)
                    party_by_uid = {
                        (c.get("user_id") or c.get("id")): (c, inv)
                        for c, inv in updated_party
                        if c
                    }
                    if turn_uid in party_by_uid:
                        turn_char, turn_inv = party_by_uid[turn_uid]
                    else:
                        turn_char = await adb(db.get_character, turn_uid)
                        turn_inv = None
                    embeds = scene_embed(updated_session, turn_char, updated_session["scene_title"], updated_session["narrative"], updated_session["choices"])
                    view = await ChoiceView.create(
                        self, session_id, turn_uid, updated_session["choices"],
                        turn_char, updated_session["merchant"], session=updated_session, actor_inv=turn_inv,
                    )
                    
                await interaction.channel.send(embeds=embeds, view=view)
                
            except Exception as e:
                logger.error("Error in promotion trial: %s", e, exc_info=True)
                
        asyncio.create_task(background_task())

    async def faction_leave(self, interaction: discord.Interaction, session_id: int, user_id: int):
        await interaction.response.edit_message(content="You close the faction menu.", view=None, embed=None)

    async def _do_entity_contracts(self, interaction: discord.Interaction) -> None:
        char = await adb(db.get_character, interaction.user.id)
        if not char:
            msg = "You need a character first. Use `/character create`."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
            return

        session_id = await adb(db.get_active_session_id_for_user, interaction.user.id)
        if not session_id:
            msg = "No active adventure. Start one with `/adventure start` or `/adventure custom`."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
            return

        session = await adb(db.get_session, session_id)
        if not session or session.get("status") != "active":
            msg = "No active adventure session found."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
            return

        from mechanics.magic.pacts import is_entity_contracts_scenario, build_contracts_overview_payload
        from .views.contracts import EntityContractsView, build_entity_contracts_embed
        if not is_entity_contracts_scenario(session.get("scenario", "")):
            msg = "Entity Contracts & Devil Pacts are available in Anomalous Incursions & Anomalous High School scenarios."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
            return

        settings = await adb(db.get_settings, interaction.user.id) or {}
        lang = str(settings.get("language") or "en").strip().lower()[:2]
        if lang not in ("en", "pl", "ms", "zh", "de"):
            lang = "en"
        overview = await adb(build_contracts_overview_payload, session_id, interaction.user.id, lang=lang)
        initial_tab = "discover" if (not overview.get("active_pacts") and overview.get("available_patrons")) else "active"
        view = EntityContractsView(self, session_id, interaction.user.id, overview, tab=initial_tab, lang=lang)
        embed = build_entity_contracts_embed(overview, tab=initial_tab, selected_patron_id=view.selected_patron_id, lang=lang)
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
