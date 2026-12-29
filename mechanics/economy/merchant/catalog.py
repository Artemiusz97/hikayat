"""Merchant archetype registry, schemas, prompt notes, and catalogue restock persistence.

Belongs here: archetype definitions, Lantern-Tide helpers, store keys, and catalogue cache helpers. Does not belong here: faction pricing formulas or LLM/procedural stock generation.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

import localization


def merchant_prompt_note(triggered: bool = False, scen_key: str = None) -> str:
    """Format GM prompt note for merchant presence."""
    from mechanics.world.locations import is_school_scenario
    if is_school_scenario(scen_key):
        return ("\nMERCHANTS: In modern high school settings, DO NOT generate wandering roadside merchants. "
                "Shopping is strictly handled at designated campus/commercial stores and via the smartphone delivery app.\n")
    return ("\nMERCHANTS: Do not force a merchant encounter, and NEVER invent spontaneous unnamed roadside merchants, "
            "peddlers, or caravans out of thin air. Set `merchant_encounter.present: true` ONLY when the scene naturally "
            "takes place at a legitimate staffed market/shop venue during operating hours or when a scheduled traveling "
            "merchant from the existing cast is already on-site. A dedicated UI button will handle opening the shop, "
            "so DO NOT generate skill-check choices for basic browsing/buying/selling.\n")


MERCHANT_ENCOUNTER_FIELD = """{"present": boolean, "name": "string (token if new)", "description": "short flavor sentence"}"""

MERCHANT_STOCK_ITEM_FIELD = ('{"name": "string", "item_type": "Main Weapon|Off-Hand Weapon|Shield|Armor|Head|Face|Outer Top|Inner Top|Bottom|Gloves|Shoes|Bra|Underwear|Accessory|Clothing|Facewear|'
                             'Consumable|Item|Gift|Novelty|Potion|Food|Spellbook", "description": "short flavor sentence", "price": integer, "quantity": integer 1-5}')

MERCHANT_SHOP_SCHEMA = f"""{{
  "intro_narrative": "string, 1-2 immersive sentences introducing the merchant and their wares, in the moment",
  "stock": [{MERCHANT_STOCK_ITEM_FIELD}],
  "rumors": ["string", "string", "string"]
}}"""


# -----------------------------------------------------------------------------
# MERCHANT ARCHETYPES REGISTRY
# -----------------------------------------------------------------------------
MERCHANT_ARCHETYPES: dict[str, dict] = {
    # Standard & Combat Archetypes
    "weapon_merchant": {
        "title": "Weaponsmith & Armorer",
        "emoji": "⚔️",
        "intro_template": "The heat of the forge greets you. Looking for finely balanced steel, ranged arms, or heavy shields?",
        "instruction": "Exclusively generate weapons (main-hand swords, axes, bows, firearms, staves; off-hand daggers, parrying blades, light sidearms) and shields. Include Tier 2 (Superior/Enchanted) and Tier 1 (Masterwork) items with balanced pricing.",
        "allowed_types": ["Main Weapon", "Off-Hand Weapon", "Shield"],
        "tier_focus": [2, 1, 2, 3],
    },
    "armor_merchant": {
        "title": "Aegis Armory & Outfitter",
        "emoji": "🛡️",
        "intro_template": "Suits of polished armor and reinforced gear line the walls. Looking for sturdy protection?",
        "instruction": "Exclusively generate wearable protective equipment (Armor, Headwear/Helmets, Facewear/Masks, Outer Tops, Inner Tops, Bottoms, Gloves, Shoes, Cloaks, and defensive Accessories). Include Tier 2 and Tier 1 gear.",
        "allowed_types": ["Armor", "Head", "Face", "Outer Top", "Inner Top", "Bottom", "Gloves", "Shoes", "Accessory"],
        "tier_focus": [2, 2, 1, 3],
    },
    "potion_merchant": {
        "title": "Apothecary & Alchemist",
        "emoji": "🧪",
        "intro_template": "Bubbling flasks and fragrant herbs fill the air. Need healing draughts, battle elixirs, or remedies?",
        "instruction": "Exclusively generate 3-tier potions: Healing Draughts (T3 Lesser, T2 Potent, T1 Supreme), Mana Tonics, Battle Elixirs (Iron Skin, Haste, Berserker), Antidotes/Panaceas, and Throwable Flasks (Fire, Acid, Toxin).",
        "allowed_types": ["Consumable", "Potion"],
        "tier_focus": [3, 2, 2, 1],
    },
    "magic_merchant": {
        "title": "Mystic Emporium",
        "emoji": "🔮",
        "intro_template": "Arcane energy hums softly in the chamber. Browse enchanted relics, wands, and magical talismans.",
        "instruction": "Generate magic-infused gear, staves, wands, enchanted amulets, elemental rings, and arcane cloaks with magical flavor.",
        "allowed_types": ["Main Weapon", "Off-Hand Weapon", "Accessory", "Outer Top", "Inner Top", "Item"],
        "tier_focus": [2, 1, 2, 2],
    },
    "spellbook_merchant": {
        "title": "Arcane Scribe & Library",
        "emoji": "📖",
        "intro_template": "Shelves of ancient grimoires and illuminated manuscripts beckon. Study new spells and lost rites.",
        "instruction": "Exclusively generate learnable spellbooks, tomes, and grimoires across Basic, Adept, and Master tiers.",
        "allowed_types": ["Spellbook"],
        "tier_focus": [3, 2, 1],
    },
    "food_merchant": {
        "title": "Bakery & Provisions",
        "emoji": "🍞",
        "intro_template": "The aroma of freshly baked bread, roasted meats, and hearty stews warms the room.",
        "instruction": "Exclusively generate 3-tier food items: Snacks/Rations (T3), Hearty Meals/Roasts/Bentos (T2), and Gourmet Banquets/Ambrosia (T1).",
        "allowed_types": ["Food", "Consumable"],
        "tier_focus": [3, 2, 2, 1],
    },
    "tavern_merchant": {
        "title": "Tavern, Inn & Izakaya Taproom",
        "emoji": "🍺",
        "intro_template": "Warm hearth-fire and clinking tankards greet you. Pull up a stool for hot tavern fare, spiced stews, and house brews.",
        "instruction": "Exclusively generate hearty tavern meals, spiced pub dishes, warm comfort drinks, and 18+ tavern ales, ciders, and spirits.",
        "allowed_types": ["Food", "Drink", "Consumable"],
        "tier_focus": [3, 2, 2, 1],
    },
    "general_merchant": {
        "title": "General Trading Post",
        "emoji": "🎒",
        "intro_template": "A bit of everything for travelers on the road.",
        "instruction": "Generate a balanced mix of basic tools, torches, bandages, plain daggers, trail bread, and minor potions (mostly Tier 3).",
        "allowed_types": ["Main Weapon", "Consumable", "Food", "Item", "Outer Top", "Inner Top"],
        "tier_focus": [3, 3, 3, 2],
    },
    "adult_store_merchant": {
        "title": "Velvet Curtain Adult Boutique",
        "emoji": "🔞",
        "intro_template": "Dim velvet lighting and alluring scents greet you. Looking for sensual lingerie, discreet accessories, or intimate novelties?",
        "instruction": "Generate adult NSFW items: sensual lace two-piece bra & panty sets, silk corsets, garter belts, satin cuffs/collars, massage oils, and adult novelties suitable for intimate roleplay.",
        "allowed_types": ["Bra", "Underwear", "Outer Top", "Inner Top", "Bottom", "Accessory", "Consumable", "Main Weapon", "Novelty"],
        "tier_focus": [2, 2, 1, 3],
    },
    # Non-Combat / High School Archetypes
    "school_merchant": {
        "title": "Campus Co-op & Bookshop",
        "emoji": "🏫",
        "intro_template": "Welcome to the school store! Grab your stationery, notebooks, replacement uniform ties, and student passes.",
        "instruction": "Generate school supplies, notebooks, fountain pens, uniform accessories, lunch vouchers, and study aids for high school drama.",
        "allowed_types": ["Item", "Accessory"],
        "tier_focus": [3, 3, 2],
    },
    "cafe_merchant": {
        "title": "Local Café & Bakery",
        "emoji": "☕",
        "intro_template": "Welcome! Would you like a warm matcha latte, fresh croissant, or artisanal dessert parfait?",
        "instruction": "Exclusively generate cafe beverages (coffees, matcha lattes, teas, boba, smoothies), bakery pastries (croissants, melon pan, scones), artisanal cakes/desserts, and light cafe snacks. Keep heavy hot restaurant entrees for the diner.",
        "allowed_types": ["Food", "Consumable"],
        "tier_focus": [3, 2, 2, 1],
    },
    "restaurant_merchant": {
        "title": "Downtown Diner & Family Restaurant",
        "emoji": "🍽️",
        "intro_template": "Welcome to a booth! Can we start you off with sizzling hamburger steak, omurice, tonkotsu ramen, or an ice-cold melon float?",
        "instruction": "Exclusively generate hearty hot restaurant meals, savory diner entrees (omurice, ramen, curry rice, steak platters, pasta, burgers), and soft drinks/floats across Tiers 3, 2, and 1.",
        "allowed_types": ["Food", "Consumable"],
        "tier_focus": [3, 2, 2, 1],
    },
    "convenience_merchant": {
        "title": "24-Hour Convenience Store",
        "emoji": "🏪",
        "intro_template": "Fluorescent konbini aisles hum quietly—fresh onigiri, warm steamed buns, chilled sodas, and everyday sundries line the shelves.",
        "instruction": "Generate convenience store items: onigiri rice balls, konbini bentos, instant noodles, canned coffee, sodas, vinyl umbrellas, and daily sundries (Tier 3 and Tier 2).",
        "allowed_types": ["Food", "Consumable", "Item"],
        "tier_focus": [3, 3, 2],
    },
    "clothes_merchant": {
        "title": "Streetwear & Casual Apparel",
        "emoji": "👕",
        "intro_template": "Welcome in! Browse everyday streetwear, hoodies, casual blouses, pleated skirts, slacks, and sneakers.",
        "instruction": "Generate everyday casual clothes and streetwear (Tier 3 Standard and Tier 2 Stylish): hoodies, graphic tees, blouses, sweaters, jeans, skirts, slacks, and casual sneakers.",
        "allowed_types": ["Outer Top", "Inner Top", "Bottom", "Shoes", "Clothing"],
        "tier_focus": [3, 3, 2, 2],
    },
    "brand_clothes_merchant": {
        "title": "Luxury Designer Boutique",
        "emoji": "✨",
        "intro_template": "Polished marble floors and spotlighted mannequins welcome you. Allow our stylist to present this season's high-fashion collection.",
        "instruction": "Exclusively generate high-tier luxury designer fashion (Tier 2 Stylish and Tier 1 Masterwork Haute Couture): tailored cashmere coats, silk blouses, runway dresses, bespoke slacks, and designer footwear.",
        "allowed_types": ["Outer Top", "Inner Top", "Bottom", "Shoes", "Accessory", "Clothing"],
        "tier_focus": [2, 1, 2, 1],
    },
    "accessories_merchant": {
        "title": "Accessories & Bijoux Emporium",
        "emoji": "💍",
        "intro_template": "Glass display cases gleam with silver lockets, delicate charm bracelets, wristwatches, silk ribbons, and designer eyewear.",
        "instruction": "Exclusively generate wearable accessories and jewelry across Tiers 3, 2, and 1: silver lockets, pendant necklaces, rings, charm bracelets, wristwatches, hairpins, silk ribbons, scarves, and stylish glasses.",
        "allowed_types": ["Accessory", "Face", "Gift"],
        "tier_focus": [3, 2, 1, 2],
    },
    "gift_merchant": {
        "title": "Curio & Gift Shop",
        "emoji": "🎁",
        "intro_template": "Looking for the perfect present? Check out our plushies, music boxes, scented candles, and keepsake charms.",
        "instruction": "Generate giftable items: plush toys, music boxes, lucky shrine amulets, scented candles, souvenir keychains, pressed-flower frames, and idol merch.",
        "allowed_types": ["Gift", "Accessory", "Item"],
        "tier_focus": [3, 2, 1, 2],
    },
    "night_market_merchant": {
        "title": "Lantern Night Market Bazaar",
        "emoji": "🏮",
        "intro_template": "String lanterns glow overhead while smoky grills sizzle! Grab hot street skewers, candied fruit, and handmade festival trinkets!",
        "instruction": "Generate vibrant night market street food (yakitori skewers, takoyaki, taiyaki, candied strawberries, ramune) alongside artisanal bazaar charms, hairpins, and trinkets.",
        "allowed_types": ["Food", "Consumable", "Gift", "Accessory"],
        "tier_focus": [3, 2, 2, 1],
    },
    "festival_stall": {
        "title": "Seasonal & Festival Stall",
        "emoji": "🏮",
        "intro_template": "Lanterns sway above wooden crates of seasonal essentials, warm street treats, lucky charms, and limited festival keepsakes!",
        "instruction": "Stock seasonal essentials, festival keepsakes, festive attire, lucky slips, and seasonal confections.",
        "allowed_types": ["Consumable", "Food", "Gift", "Clothing", "Accessory", "Item"],
        "tier_focus": [3, 2, 2],
    },
    "nightclub_merchant": {
        "title": "Neon Pulse VIP Lounge Bar",
        "emoji": "🍸",
        "intro_template": "Bass reverberates beneath neon strobes as the bartender slides a frosted menu across the glowing counter.",
        "instruction": "Generate nightclub lounge beverages and upscale bar bites: glowing house cocktails, sparkling mocktails, energy mixers, VIP bottle service, and lounge tapas.",
        "allowed_types": ["Consumable", "Food"],
        "tier_focus": [2, 2, 1, 3],
    },
    "student_merchant": {
        "title": "Student Dealer",
        "emoji": "🤫",
        "intro_template": "Psst... over here. Keep it quiet. What do you need?",
        "instruction": "Generate contraband and school secrets: exam cheat sheets, forged hall passes, smuggled sodas, locker gossip notes, and lockpick hairpins.",
        "allowed_types": ["Item", "Novelty"],
        "tier_focus": [2, 2, 3],
    },
    "club_merchant": {
        "title": "Club & Delinquent Hangout",
        "emoji": "🥊",
        "intro_template": "You stepped into the hangout. Here's what we have for members.",
        "instruction": "Generate club-specific gear, custom armbands, spray paint cans, sports tape, team badges, and locker tools.",
        "allowed_types": ["Accessory", "Item"],
        "tier_focus": [3, 2, 2],
    },
    "online_merchant": {
        "title": "Online Delivery Store",
        "emoji": "📱",
        "intro_template": "Order food, drinks, meds, gifts, apparel, and tactical supplies for fast doorstep delivery.",
        "instruction": "Generate categorized delivery stock across Food, Drinks, Meds, Gifts, Clothing, Accessories, and scenario-appropriate tactical or adult tabs.",
        "allowed_types": ["Item", "Food", "Drink", "Consumable", "Potion", "Gift", "Clothing", "Outer Top", "Inner Top", "Face", "Accessory", "Main Weapon", "Off-Hand Weapon", "Armor", "Bra", "Underwear"],
        "tier_focus": [3, 3, 2],
    },
    "school_mart": {
        "title": "SchoolMart Campus Store",
        "emoji": "🎒",
        "intro_template": "Welcome to SchoolMart! Verified student discounts (-20%) applied across snacks, study supplies, and campus essentials.",
        "instruction": "Exclusively generate SFW campus snacks, drinks, stationery, school apparel, gifts, and first-aid items (Tier 3 and Tier 2 only).",
        "allowed_types": ["Food", "Drink", "Item", "Clothing", "Outer Top", "Inner Top", "Face", "Accessory", "Gift", "Consumable", "Potion"],
        "tier_focus": [3, 3, 2],
    },
}


MERCHANT_ARCHETYPES.update({
    "kitsune_spirit_merchant": {
        "title": "Fox-Fire Apothecary & Spirit Curios",
        "emoji": "🦊",
        "intro_template": "Azure fox-fire lanterns sway above shelves of star-anise tonics, spirit-silk talismans, and lacquer curios.",
        "instruction": "Exclusively generate Kitsune folklore spirit tonics, illusion-weaving talismans, shrine charms, and enchanted fox-fire accessories. In-person sanctuary trade only.",
        "allowed_types": ["Consumable", "Potion", "Accessory", "Main Weapon", "Outer Top", "Inner Top", "Gift"],
        "tier_focus": [3, 2, 2, 1],
        "in_person_only": True,
    },
    "bunian_pusaka_merchant": {
        "title": "Balai Pusaka & Kayangan Artisans",
        "emoji": "🌺",
        "intro_template": "Cempaka incense drifts past woven gold songket, star-iron keris blades, and porcelain vials of Kayangan spring dew.",
        "instruction": "Exclusively generate Orang Bunian royal Nusantara heirlooms (keris, songket vestments, cempaka hairpins) and Kayangan restorative dews. In-person sanctuary trade only.",
        "allowed_types": ["Main Weapon", "Outer Top", "Inner Top", "Accessory", "Consumable", "Potion", "Gift"],
        "tier_focus": [3, 2, 2, 1],
        "in_person_only": True,
    },
    "ranger_station_outfitter": {
        "title": "Wilderness Ranger Outpost & Trail Permits",
        "emoji": "🏕️",
        "intro_template": "Topographic reserve maps, brass trail instruments, emergency flares, and mountain rations line the timber counter.",
        "instruction": "Generate wilderness reserve trail provisions, emergency first-aid kits, weatherproof field gear, and brass trail instruments.",
        "allowed_types": ["Consumable", "Food", "Item", "Accessory", "Outer Top", "Inner Top"],
        "tier_focus": [3, 3, 2],
    },
    "crossroads_bazaar_merchant": {
        "title": "Tok Dalang Pelita's Dual-Realm Curios",
        "emoji": "🏮",
        "intro_template": "Dual rows of Japanese kitsunebi lanterns and Nusantara oil pelita illuminate stacked spice-lacquer wares, silk travel cloaks, and frontier talismans.",
        "instruction": "Generate Spirit Crossroads twilight bazaar supplies, dual-realm travel cloaks, boundary ward charms, and lantern oil.",
        "allowed_types": ["Consumable", "Food", "Accessory", "Outer Top", "Inner Top", "Item"],
        "tier_focus": [3, 2, 2, 1],
        "in_person_only": True,
        "is_night_market_stall": True,
    },
    "ghoul_ossuary_merchant": {
        "title": "Formalin & Bone-Relic Apothecary",
        "emoji": "🕯️",
        "intro_template": "Frost-edged slate shelves display cold myrrh tonics, silver funerary cane-sabres, and dark-tailored obsidian greatcoats.",
        "instruction": "Generate Pale Ossuary Al-Ghul apothecary remedies, dark-tailored mourning coats, and blackened-silver duelist blades.",
        "allowed_types": ["Consumable", "Main Weapon", "Outer Top", "Inner Top", "Accessory", "Item"],
        "tier_focus": [3, 2, 2, 1],
        "in_person_only": True,
        "home_spirit_court": "ghoul",
    },
    "bazaar_foxfire_tea_stall": {
        "title": "Foxfire Tea & Aburaage Stall",
        "emoji": "🍵",
        "intro_template": "Steaming cast-iron kettles and glazed ceramic bowls perfume the Lotus-Canal promenade with roasted matcha and honeyed aburaage.",
        "instruction": "Generate Kitsune twilight canal tea-house delicacies, gyokuro flasks, and spirit-clarity refreshments.",
        "allowed_types": ["Consumable", "Food", "Drink", "Accessory"],
        "tier_focus": [3, 2, 1],
        "in_person_only": True,
        "home_spirit_court": "kitsune",
        "is_night_market_stall": True,
    },
    "bazaar_cempaka_kuih_stall": {
        "title": "Cempaka Kuih & Jamuan Stall",
        "emoji": "🍡",
        "intro_template": "Bamboo steamers vent fragrant pandan mist and warm clove-spiced jamuan tonics beside glowing pelita oil lamps.",
        "instruction": "Generate Bunian canal-promenade kuih delicacies, bunga telang rice parcels, and royal jamu tonics.",
        "allowed_types": ["Consumable", "Food", "Drink", "Accessory"],
        "tier_focus": [3, 2, 1],
        "in_person_only": True,
        "home_spirit_court": "bunian",
        "is_night_market_stall": True,
    },
    "bazaar_kagura_mask_stall": {
        "title": "Kagura Mask & Lacquer Stall",
        "emoji": "🎭",
        "intro_template": "Hand-carved urushi fox masks and braided cinnabar kagura cords gleam beneath strings of azure fox-fire chochin.",
        "instruction": "Generate Kitsune lacquer theatre masks, urushi mantles, and ceremonial kagura accessories.",
        "allowed_types": ["Accessory", "Armor", "Face", "Outer Top", "Inner Top"],
        "tier_focus": [3, 2, 1],
        "in_person_only": True,
        "home_spirit_court": "kitsune",
        "is_night_market_stall": True,
    },
    "bazaar_inari_ofuda_stall": {
        "title": "Inari Ofuda & Scroll Stall",
        "emoji": "📜",
        "intro_template": "Stacks of cinnabar-inked cypress ofuda and gilded shrine binding scrolls line a quiet cedar folding counter.",
        "instruction": "Generate Kitsune consecrated ofuda charms, purification scrolls, and calligraphy seal ribbons.",
        "allowed_types": ["Consumable", "Accessory", "Item"],
        "tier_focus": [3, 2, 1],
        "in_person_only": True,
        "home_spirit_court": "kitsune",
        "is_night_market_stall": True,
    },
    "bazaar_songket_silk_stall": {
        "title": "Songket & Kebaya Silk Stall",
        "emoji": "🪡",
        "intro_template": "Bolts of gold-threaded Nusantara songket and mist-light kebaya coats catch the warm canal lanternlight.",
        "instruction": "Generate Bunian royal songket garments, pendekar sashes, and refined ceremonial silk accessories.",
        "allowed_types": ["Armor", "Outer Top", "Inner Top", "Accessory"],
        "tier_focus": [3, 2, 1],
        "in_person_only": True,
        "home_spirit_court": "bunian",
        "is_night_market_stall": True,
    },
    "bazaar_empu_pusaka_stall": {
        "title": "Empu Pusaka & Brassware Stall",
        "emoji": "🗡️",
        "intro_template": "Hand-hammered Nusantara brassware bowls and pattern-welded pamur blades rest on indigo velvet.",
        "instruction": "Generate Bunian empu pusaka knives, meteoric-iron spearheads, and engraved brass curio tools.",
        "allowed_types": ["Main Weapon", "Accessory", "Item"],
        "tier_focus": [3, 2, 1],
        "in_person_only": True,
        "home_spirit_court": "bunian",
        "is_night_market_stall": True,
    },
    "bazaar_ghoul_curio_stall": {
        "title": "Ghoul Bone-Charm, Myrrh & Embalming Blade Stall",
        "emoji": "🦴",
        "intro_template": "Behind cold camphor glass, a poised Al-Ghul purveyor arranges silver-edged lancets, carved onyx bone-charms, and myrrh vials open to all Dusk Confluence travelers.",
        "instruction": "Generate Al-Ghul bone-charms, cold myrrh balms, and silver surgical embalming blades.",
        "allowed_types": ["Consumable", "Main Weapon", "Accessory"],
        "tier_focus": [3, 2, 1],
        "in_person_only": True,
        "home_spirit_court": "ghoul",
        "is_night_market_stall": True,
        "open_while_distrusted": True,
    },
})


SPIRIT_COURT_MERCHANT_HOME_COURT: Dict[str, str] = {
    "kitsune_spirit_merchant": "kitsune",
    "bunian_pusaka_merchant": "bunian",
    "ghoul_ossuary_merchant": "ghoul",
    "bazaar_foxfire_tea_stall": "kitsune",
    "bazaar_kagura_mask_stall": "kitsune",
    "bazaar_inari_ofuda_stall": "kitsune",
    "bazaar_cempaka_kuih_stall": "bunian",
    "bazaar_songket_silk_stall": "bunian",
    "bazaar_empu_pusaka_stall": "bunian",
    "bazaar_ghoul_curio_stall": "ghoul",
}


FOLKLORE_CATALOG_MERCHANT_TYPES: frozenset[str] = frozenset({
    *SPIRIT_COURT_MERCHANT_HOME_COURT.keys(),
    "ranger_station_outfitter",
    "crossroads_bazaar_merchant",
})


def is_lantern_tide(current_minute: Optional[int]) -> bool:
    """Returns True during Lantern-Tide (18:00-05:59) when enclave master-artisans commute to the Night Market."""
    if current_minute is None:
        return False
    m = int(current_minute) % 1440
    return m >= 1080 or m < 360


def get_store_key(
    merchant: dict,
    is_phone_shop: bool = False,
    merchant_type: str = "general_merchant",
    location: str = "",
    store_mode: str = "",
) -> str:
    """Return a unique, stable key for a store instance."""
    if is_phone_shop or merchant_type in ("online_merchant", "school_mart"):
        if str(store_mode or "").strip().lower() == "school_mart" or merchant_type == "school_mart":
            return "phone_school_mart"
        return "phone_shop"
    if merchant.get("is_faction_quartermaster") or merchant_type == "faction_quartermaster":
        return f"faction_{location or 'hq'}"
    name = merchant.get("flavor_name") or merchant_type
    return f"{location or 'local'}:{merchant_type}:{name}"


_CONSUMABLE_STOCK_TYPES: frozenset[str] = frozenset({
    "consumable",
    "potion",
    "food",
    "drink",
    "remedy",
    "elixir",
    "coating",
    "throwable",
    "tactical",
})


def is_legacy_v1_merchant_stock(stock: list[dict] | None) -> bool:
    """Return True if any consumable entry in a cached physical shop stock lacks `schema_version: 2`."""
    if not stock or not isinstance(stock, list):
        return False
    for entry in stock:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        itype_low = str(entry.get("item_type") or entry.get("type") or "").strip().lower()
        meta = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
        if itype_low not in _CONSUMABLE_STOCK_TYPES and not meta.get("consumable_role") and not entry.get("consumable_role"):
            continue
        sv = entry.get("schema_version")
        if sv is None:
            sv = meta.get("schema_version")
        if sv is None:
            eff = str(entry.get("effect") or "")
            if eff.startswith("[CONSUMABLE_JSON]"):
                try:
                    loaded = json.loads(eff[len("[CONSUMABLE_JSON]"):])
                    if isinstance(loaded, dict):
                        sv = loaded.get("schema_version")
                except Exception:
                    sv = None
        try:
            if int(sv or 0) < 2:
                return True
        except (TypeError, ValueError):
            return True
    return False


def should_restock_merchant(
    catalogue: dict | None,
    current_day: int,
    current_minute: int,
    *,
    festival_shop_sig: str = "",
) -> bool:
    """Determine if a merchant's inventory should be restocked/regenerated.
    Restocks on missing/empty stock, legacy v1 consumable stock lacking schema_version=2,
    signature mismatch (festival/season change or cache bust),
    new in-game day (`current_day > restock_day`), 24h elapsed, or clock rollback.
    """
    if not catalogue or "stock" not in catalogue or not catalogue.get("stock"):
        return True

    if is_legacy_v1_merchant_stock(catalogue.get("stock")):
        return True

    if festival_shop_sig and str(catalogue.get("festival_shop_sig") or "") != str(festival_shop_sig):
        return True

    last_day = int(catalogue.get("restock_day", 0))
    last_min = int(catalogue.get("restock_minute", 0))

    if last_day <= 0:
        return True

    # 1. New in-game day has started
    if current_day > last_day:
        return True

    # 2. 24 in-game hours (1440 minutes) elapsed
    curr_total = (current_day - 1) * 1440 + current_minute
    last_total = (last_day - 1) * 1440 + last_min
    if (curr_total - last_total) >= 1440:
        return True

    # 3. Guard against clock rollbacks
    if current_day < last_day:
        return True

    return False


def get_or_create_merchant_catalogue(
    merchant: dict,
    store_key: str,
    current_day: int,
    current_minute: int,
    *,
    festival_shop_sig: str = "",
) -> tuple[dict | None, bool]:
    """Retrieve existing catalogue if still valid, or return (None, True) if it needs restocking."""
    catalogues = merchant.setdefault("catalogues", {})
    if not isinstance(catalogues, dict):
        catalogues = {}
        merchant["catalogues"] = catalogues

    existing = catalogues.get(store_key)
    if existing and not should_restock_merchant(
        existing,
        current_day,
        current_minute,
        festival_shop_sig=festival_shop_sig,
    ):
        return existing, False
    return None, True


def update_merchant_catalogue(
    merchant: dict,
    store_key: str,
    shop_data: dict,
    current_day: int,
    current_minute: int,
    *,
    festival_shop_sig: str = "",
) -> dict:
    """Store fresh shop stock and reset daily haggle/discount counters."""
    catalogues = merchant.setdefault("catalogues", {})
    if not isinstance(catalogues, dict):
        catalogues = {}
        merchant["catalogues"] = catalogues

    eff_sig = str(festival_shop_sig or shop_data.get("festival_shop_sig") or "")
    cat_entry = {
        "store_key": store_key,
        "restock_day": current_day,
        "restock_minute": current_minute,
        "festival_shop_sig": eff_sig,
        "intro_narrative": shop_data.get("intro_narrative", ""),
        "stock": shop_data.get("stock", []),
        "rumors": shop_data.get("rumors", []),
        "haggle_attempts": 0,
        "discount_pct": shop_data.get("faction_discount_pct", shop_data.get("discount_pct", 0)),
        "is_festival_discounted_shop": bool(shop_data.get("is_festival_discounted_shop")),
        "festival_discount_multiplier": float(shop_data.get("festival_discount_multiplier") or 1.0),
        "is_friend_discounted_shop": bool(shop_data.get("is_friend_discounted_shop")),
        "friend_clerk_multiplier": float(shop_data.get("friend_clerk_multiplier") or 1.0),
        "unbaked_pricing": bool(shop_data.get("unbaked_pricing")),
    }
    catalogues[store_key] = cat_entry
    return cat_entry


PRIVATE_MERCHANT_LOCATION_KEYWORDS: tuple[str, ...] = (
    "bedroom",
    "bathroom",
    "residence",
    "home",
    "dorm",
    "classroom",
)


def is_private_merchant_location(location_str: str) -> bool:
    """Return True when a location denotes a private interior where pop-up festival stalls cannot operate."""
    loc_low = str(location_str or "").lower()
    return any(k in loc_low for k in PRIVATE_MERCHANT_LOCATION_KEYWORDS)


def evaluate_festival_stall_availability(
    location_str: str,
    lang: str = "en",
    *,
    facility_node_id: str = "",
) -> dict[str, Any] | None:
    """Return canonical festival_stall availability metadata for non-private locations, else None."""
    if is_private_merchant_location(location_str):
        return None
    return {
        "available": True,
        "reason": "festival_stall",
        "reason_message": localization.get_seasonal_ui_label("festival_stall_open_msg", lang),
        "staff_npc": {"name": localization.get_seasonal_ui_label("festival_stall_keeper", lang)},
        "facility_node_id": str(facility_node_id or ""),
    }


def build_festival_stall_store_entry(location_str: str) -> dict[str, Any] | None:
    """Return canonical merchant-tab entry for `festival_stall` in non-private locations."""
    if is_private_merchant_location(location_str) or "festival_stall" not in MERCHANT_ARCHETYPES:
        return None
    fs_arch = MERCHANT_ARCHETYPES["festival_stall"]
    return {
        "type": "festival_stall",
        "title": fs_arch.get("title", "Seasonal & Festival Stall"),
        "emoji": fs_arch.get("emoji", "🏮"),
        "description": fs_arch.get("intro_template", ""),
    }
