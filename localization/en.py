# English (en) mechanics dictionary for Hikayat

ITEM_ICON_KEYWORDS = {
    # 0. Digital Media Items
    "digital_video": ("video", "clip", "recording"),
    "digital_photo": ("photo", "snapshot", "selfie"),
    
    # 1. Accessories
    "accessories": ("ring", "amulet", "bracelet", "necklace", "pendant"),
    "amulet": ("amulet", "necklace", "pendant", "rosary", "locket", "beads"),

    # 2. Weapons & Tools
    "phone": ("phone", "smartphone", "cellphone"),
    "backpack": ("backpack", "pack", "bag", "rucksack", "satchel"),
    "wand": ("wand", "staff", "stave", "rod", "scepter", "sceptre"),
    "grimoire": ("grimoire", "tome", "spellbook"),
    "bow": ("bow", "crossbow"),
    "gun": ("pistol", "rifle", "blaster", "gun", "revolver", "shotgun", "sniper"),
    "dagger": ("dagger", "knife", "blade", "cleaver", "scalpel", "stiletto", "keris", "tanto"),
    "axe": ("axe", "hatchet"),
    "hammer": ("hammer", "mace", "warhammer", "club", "baton"),
    "spear": ("spear", "halberd", "lance", "trident", "pike"),
    "whip": ("whip", "chain"),
    "sword": ("sword", "greatsword", "rapier", "katana", "scimitar", "broadsword"),

    # 3. Clothing / Armor / Headwear
    "crown": ("crown", "coronet", "diadem", "tiara"),
    "glasses": ("glasses", "spectacles", "monocle", "visor", "goggles", "hud"),
    "top_hat": ("top hat", "fedora", "bowler hat", "trilby"),
    "helm": ("helm", "helmet", "cowl", "hood", "gas mask", "respirator", "sallet", "armet", "casque"),
    "cap": ("cap", "beanie", "snapback", "beret"),
    "boots": ("boots", "shoes", "sneakers", "sandals", "loafers", "sabatons", "treads", "footwear", "greaves", "creepers", "sliders"),
    "gloves": ("gloves", "gauntlets", "bracers", "mittens", "cuff", "hand wraps"),
    "pants": ("pants", "trousers", "leggings", "skirt", "slacks", "jeans", "shorts"),
    "armor": (
        "breastplate", "tunic", "robe", "chest", "cuirass", "mail", "chainmail",
        "ringmail", "scalemail", "shirt", "coat", "jacket", "suit", "vest", "blazer",
        "cardigan", "duster", "jumpsuit", "uniform", "windbreaker", "hoodie", "sweater",
        "parka", "cloak", "kimono", "haori", "kebaya", "songket", "baju sikap"
    ),
    "shield": ("shield", "aegis", "buckler"),

    # 4. Slot Type Fallbacks
    "slot_weapon": ("weapon",),
    "slot_shield": ("shield",),
    "slot_head": ("head", "helmet"),
    "slot_bottom": ("bottom",),
    "slot_gloves": ("gloves",),
    "slot_shoes": ("shoes",),
    "slot_top": ("top",),
    "slot_armor": ("armor",),

    # 5. Consumables & Quest Items
    "boba": ("boba", "bubble tea", "milk tea"),
    "coffee": ("coffee", "latte", "espresso", "cappuccino", "cold brew"),
    "tea": ("tea", "matcha", "oolong", "jasmine", "herbal infusion"),
    "wine": ("wine", "chalice"),
    "beer": ("ale", "beer", "cider", "mead"),
    "drink": ("soda", "fizz", "ramune", "smoothie", "juice", "drink", "cocktail", "water", "hydrator", "milk"),
    "food": (
        "bento", "ramen", "roast", "stew", "bread", "cake", "cookie", "tart", "pie",
        "snack", "meal", "omakase", "wagyu", "sandwich", "melon pan", "ration", "food", "feast", "cucumber", "tofu", "aburaage", "offering"
    ),
    "health": ("health", "hp", "heal", "bandage", "salve", "stimpack"),
    "mana": ("mana", "mp", "elixir", "ether"),
    "potion": ("potion", "draught", "phial", "consumable", "kaffir lime", "blessed salt", "incense"),
    "quest": (
        "key", "map", "letter", "tome", "book", "scroll", "signet", "chip", "card",
        "keycard", "deck", "terminal", "clipboard", "relic", "lantern", "quest", "key item", "talisman", "iron charm", "ward",
        "suzu", "serunai", "pusaka", "foxfire", "spirit bell", "bamboo flute"
    ),
}

TWO_HANDED_ARCHETYPES = (
    "greatsword", "polearm", "warhammer", "staff", "bow", "crossbow",
    "rifle", "shotgun", "machinegun", "explosive", "longsword", "halberd", "pike"
)

TWO_HANDED_KEYWORDS = (
    "greatsword", "halberd", "pike", "warhammer", "staff", "bow", "crossbow",
    "rifle", "shotgun", "machine gun", "cannon", "rocket", "two-handed", "2h"
)

ENEMY_AFFIXES = {
    "Volatile": "Volatile",
    "Overclocked": "Overclocked",
    "Vampiric": "Vampiric",
    "Phasing": "Phasing",
    "Corrosive": "Corrosive",
    "Grounded": "Grounded",
    "Hydro-Shielded": "Hydro-Shielded",
    "Tempest-Wreathed": "Tempest-Wreathed",
}

DIALOGUE_EXIT_PHRASES = (
    "say goodbye", "take your leave", "part ways", "excuse your", "excuse yourself",
    "leave the conversation", "end the conversation", "wrap up the chat", "step away",
    "bid farewell", "head back to class", "return to what you were doing",
    "walk away", "exit conversation", "farewell"
)

DIALOGUE_INIT_PREFIXES = (
    "speak with companion: ",
    "speak with ", "speak to ", "talk to ", "talk with ", "consult the ", "consult with ",
    "address the ", "converse with ", "greet ", "chat with ",
    "strike up a conversation with ", "approach and speak with ", "approach and talk to ",
    "approach and greet ", "say hello to ", "say hi to ", "say hello", "say hi",
    "wave to ", "wave at ", "wave towards ", "wave toward ", "call over "
)

SPEAK_WITH_COMPANION_TEMPLATE = "Speak with companion: {name}"

MOVEMENT_PREFIXES = (
    "travel to ", "travel toward ", "travel towards ", "travel through ", "travel into ",
    "head to ", "head toward ", "head towards ", "head into ", "head through ",
    "walk to ", "walk toward ", "walk towards ", "walk into ", "walk through ",
    "journey to ", "journey toward ", "journey towards ", "depart toward ",
    "step into ", "step through ", "enter the ", "enter ", "visit the ", "visit ",
    "descend into ", "descend the ", "cross into ", "venture into ",
    "go to ", "move to ", "move into ", "return to ", "leave for ", "make our way to ",
    "make your way to ", "make my way to ", "slip into ", "slip to "
)


FOLKLORE_SANCTUARY_LABELS = {
    "kitsune_spirit_merchant": "Inari Spirit Apothecary",
    "bunian_pusaka_merchant": "Balai Pusaka Heirloom Artisan",
    "ranger_station_outfitter": "Reserve Trail Outfitter",
    "spirit_relay_badge": "Spirit-Relay Messenger",
    "veil_unattuned_badge": "Mundane Threshold",
    "veil_attuned_badge": "Spirit Veil Attuned",
    "twilight_veil_badge": "Twilight Veil Thinning",
    "leyline_passage_badge": "Leyline Spirit Passage",
    "sanctuary_pact_warning": "Sanctuary Non-Aggression Pact broken — offer 100g sacred atonement at the outer threshold.",
}


QUEST_UI_LABELS = {
    "quest_travel_to": "Travel to {dest}",
    "quest_wrap_up_and_head_to": "Wrap up with {npc} and head to {dest}",
}

ANOMALOUS_SITE_UI_LABELS = {
    "unreconnoitered_badge": "[UNRECONNOITERED — Grade {grade}]",
    "unreconnoitered_summary": "Enter this quarantine zone to reconnoiter its Domain Rule, elemental signature, and stabilization anchors.",
    "milestone_10_title": "Outer Cordon Reclamation (10 Sites)",
    "milestone_10_reward": "+15 Faction Promotion Rep & +250G Hazard Grant",
    "milestone_22_title": "Metropolitan Grid Stabilization (22 Sites)",
    "milestone_22_reward": "Field Resonator Upgrade (4 Daily Charges)",
    "milestone_36_title": "Metropolitan Warden Commendation (36/36 Sites)",
    "milestone_36_reward": "+30 Rep, 5 Daily Charges & Warden's Aether Chronometer Relic"
}

STATURE_LABELS = {
    "miniature": "Miniature",
    "short": "Short",
    "below_average": "Below Average",
    "average": "Average",
    "tall": "Tall",
    "towering": "Towering",
}

PHYSIQUE_LABELS = {
    "slim": "Slim",
    "average": "Average",
    "athletic": "Athletic",
    "muscular": "Muscular",
    "voluptuous": "Voluptuous",
    "stocky": "Stocky",
    "chubby": "Chubby",
}

ASSET_TEXTURE_LABELS = {
    "perky": "Perky",
    "firm": "Firm",
    "supple": "Supple",
    "teardrop": "Teardrop",
    "plush": "Plush",
    "pillowy": "Pillowy",
    "bouncy": "Bouncy",
    "delicate": "Delicate",
    "sensitive": "Sensitive",
    "veined": "Veined",
    "smooth": "Smooth",
    "thick": "Thick",
    "heavy": "Heavy",
    "curved": "Curved",
    "tapered": "Tapered",
}

SPECIES_SURFACE_LABELS = {
    "furred": "Downy Fur",
    "scaled": "Micro-Scales",
    "feathered": "Downy Plumage",
    "aquatic": "Glistening Skin",
    "fever_warm": "Fever-Warm Skin",
    "porcelain_silky": "Porcelain-Silky Skin",
    "bio_synthetic": "Bio-Synthetic Skin",
}

REAR_SIZE_LABELS = {
    "flat": "Flat",
    "small": "Compact",
    "average": "Shapely",
    "large": "Plump",
    "huge": "Bountiful",
}

REAR_TEXTURE_LABELS = {
    "firm": "Firm",
    "taut": "Taut",
    "supple": "Supple",
    "rounded": "Rounded",
    "plush": "Plush",
    "jiggly": "Jiggly",
}

BODY_PREFERENCE_LABELS = {
    "smaller_bb": "Smaller Breasts",
    "bigger_bb": "Bigger Breasts",
    "smaller_ass": "Smaller Rear",
    "bigger_ass": "Bigger Rear",
    "taller_partner": "Taller Partners",
    "shorter_partner": "Shorter Partners",
}

SPIRIT_COURT_LABELS = {
    "badge_human_world": "🏙️ Human World",
    "badge_veiled_realm": "⛩️ Veiled Realm",
    "sworn_ally_active_header": "Sworn Ally — 90+ Court Pact",
    "sworn_ally_summon_ready": "3-Turn Combat Summon Active",
    "sworn_ally_stat_bonus": "Passive Stat Aura",
    "autonomous_spirit_court_badge": "Autonomous Spirit Court",
    "spirit_court_non_joinable_note": "Independent Spirit Court — earn standing through deeds, sparring & commissions.",
    "ghoul_track_dark_crime": "Dark Crime (Fast Rep)",
    "ghoul_track_grey_neutral": "Grey-Neutral (Zero Splash)",
    "spirit_relay_neon_static_note": "⚡ Neon-Static Leyline Surge: Spirit Relay signals crackle with astral static.",
    "spirit_relay_ghoul_channel": "🦴 Ossuary Bone-Relay Active",
    "pale_wake_toll_waived": "🕯️ Night of the Pale Wake — Ossuary entry toll waived",
    "lantern_tide_ferry_waived": "🏮 Tide of Drifting Lanterns — Ferryman crossing fee waived",
    "event_crisis_commission_badge": "Urgent Realm Crisis",
}

EXCITEMENT_STATUS_LABELS = {
    "warming_up": "Warming Up",
    "arousal_building": "Arousal Building",
    "sensual_warmth": "Sensual Warmth",
    "deepening_pleasure": "Deepening Pleasure",
    "maintaining_rhythm": "Maintaining Rhythm",
    "on_the_brink": "On the Brink",
    "climax_reached": "Climax Reached!",
    "climaxed_spent": "Climaxed (Spent)",
    "climaxed_hypersensitive": "Climaxed (Hypersensitive)",
    "aftershocks": "Trembling from Aftershocks",
    "turned_off_recoiling": "Turned Off / Recoiling",
    "cooling_down": "Cooling Down",
    "cooled_down": "Cooled Down",
    "lingering_heat": "Lingering Heat",
    "catching_breath": "Catching Breath",
    "watching_with_arousal": "Watching with Arousal",
    "band_simmering": "Simmering",
    "band_flushed": "Flushed",
    "band_breathless": "Breathless",
    "band_on_the_brink": "On the Brink",
    "band_peak": "Peak",
}

ROOM_ANCHOR_LABELS = {
    "focal_point_label": "Position",
    "talking_with": "Talking with {names}",
    "anchored_npcs": "Nearby",
    "here": "Here",
    "threshold_barrier": "Locked Threshold",
    "ephemeral_spot": "Improvised Spot",
    "action_move": "Move here",
    "action_search": "Search",
    "action_cover": "Take cover",
    "action_step_out": "Step out",
    "action_prefill": "Draft",
    "move_to_prop": "Move to {prop}",
    "search_prop": "Search {prop}",
    "take_cover_prop": "Take cover behind {prop}",
    "step_out_prop": "Step out from {prop}",
    "prefill_prop": "At {prop}, ",
}

PHONE_DEVICE_NAMES = {
    "smartphone": "Smartphone",
    "cyberdeck": "Cyberdeck",
    "comms_pad": "Comms Pad",
    "telegraph_pad": "Telegraph Pad",
    "arcane_slate": "Arcane Slate",
}

SEASONAL_UI_LABELS = {
    "intensity_cozy": "Cozy",
    "intensity_balanced": "Balanced",
    "intensity_harsh": "Harsh",
    "comfort_sheltered": "Sheltered",
    "comfort_cozy": "Cozy",
    "comfort_crisp": "Crisp",
    "comfort_mild": "Mild",
    "comfort_soaked": "Soaked",
    "comfort_chilled": "Chilled",
    "comfort_overheated": "Overheated",
    "comfort_exposed": "Exposed",
    "festival_stall": "Seasonal & Festival Stall",
    "festival_limited": "Festival Limited",
    "seasonal_essential": "Seasonal",
    "spirit_bazaar": "Spirit Bazaar",
    "festival_attire": "Festival Attire",
    "apex_contract_active": "Seasonal Apex Contract Active",
    "folklore_surge": "Folklore Anomaly Surge",
    "omikuji_blessing": "Omikuji Blessing",
    "omikuji_misfortune": "Omikuji Misfortune",
    "festival_stall_keeper": "Seasonal Stallholder",
    "festival_stall_open_msg": "Seasonal festival stalls are open in the square.",
}

CONTACT_EXCHANGE_TEMPLATES = {
    "phone": "📱 Ask for {name}'s Phone Number / Contact Info",
    "correspondence": "📜 Add {name} to Contacts / Exchange Correspondence Details",
    "spirit_relay": "🎐 Attune Spirit Relay with {name} (Add Contact)",
}

CONTACT_EXCHANGE_KEYWORDS = (
    "phone number",
    "contact info",
    "line id",
    "exchange contacts",
    "add as contact",
    "add to contacts",
    "correspondence details",
    "attune spirit relay",
    "add contact",
)
