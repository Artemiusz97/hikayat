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
    "facewear": ("facewear", "eyewear", "goggles", "glasses", "spectacles", "monocle", "visor", "mask", "respirator"),
    "outerwear": (
        "outerwear", "jacket", "coat", "blazer", "cardigan", "hoodie", "vest",
        "cloak", "duster", "trenchcoat", "shawl", "parka", "tailcoat"
    ),
    "bra": ("bra", "brassiere", "bralette", "lingerie set"),
    "underwear": ("underwear", "panties", "briefs", "boxers", "thong", "boyshorts", "lingerie", "underpants"),

    # 4. Slot Type Fallbacks
    "slot_main_weapon": ("main weapon", "primary weapon", "main hand"),
    "slot_off_hand_weapon": ("off-hand weapon", "offhand weapon", "off-hand", "secondary weapon"),
    "slot_weapon": ("weapon",),
    "slot_shield": ("shield",),
    "slot_head": ("head", "helmet"),
    "slot_face": ("face", "facewear", "eyewear", "mask"),
    "slot_outer_top": ("outer top", "outerwear", "outer layer"),
    "slot_inner_top": ("inner top", "innerwear", "clothing", "undershirt"),
    "slot_bottom": ("bottom",),
    "slot_gloves": ("gloves",),
    "slot_shoes": ("shoes",),
    "slot_top": ("top",),
    "slot_armor": ("armor",),
    "slot_bra": ("bra", "brassiere", "bralette"),
    "slot_underwear": ("underwear", "undergarment", "briefs", "panties"),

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

COMBAT_SIM_STRINGS = {
    "room_name": "Combat Simulation Room",
    "enter_label": "Teleport into Combat Simulation Room",
    "exit_label": "Leave Simulation Room",
    "restore_label": "Restore HP/MP & Cooldowns",
    "restore_notice": "⚡ Vitals Reset Pod activated — HP, MP, status effects, and cooldowns fully restored.",
    "defeat_reset_notice": "⚡ Simulation Terminated — party defeated! Hostiles cleared and vitals restored to full.",
    "spawn_random_1": "Spawn 1 Random Enemy",
    "spawn_weak_1": "Spawn 1 Weak Enemy",
    "spawn_elite_1": "Spawn 1 Elite Enemy",
    "spawn_boss_1": "Spawn 1 Boss",
    "spawn_random_multi": "Spawn Multiple Random Enemies (3–4)",
    "spawn_weak_multi": "Spawn Multiple Weak Enemies (3–4)",
    "spawn_elite_multi": "Spawn Multiple Elite Enemies (2–3)",
    "blocked_travel": "The Combat Simulation Room is sealed. Use Leave Simulation Room to exit.",
    "blocked_commerce": "Shops and real estate transactions are disabled inside the Combat Simulation Room.",
}

DESIRE_ROOM_STRINGS = {
    "room_name": "Room of Desires",
    "enter_action_label": "Enter the Room of Desires",
    "exit_action_label": "Wake Up & Leave Room of Desires",
    "room_normal_female": "A Girl's Bedroom",
    "room_normal_male": "A Boy's Bedroom",
    "room_normal_neutral": "A Cozy Bedroom",
    "room_succubus": "Succubus's Den",
    "room_moon": "Ethereal Moonlit Chamber",
    "room_japanese": "Japanese-Themed Tatami Suite",
    "room_lounge": "Velvet Lounge",
    "room_alcove": "Private Alcove",
    "room_lounge_suite": "Velvet Lounge & Private Alcove",
    "count_1": "1 Partner (Opposite Gender)",
    "count_1_same": "1 Partner (Same Gender)",
    "count_2": "2 Partners (Opposite Gender)",
    "count_2_same": "2 Partners (Same Gender)",
    "count_3": "3 Partners (Opposite Gender)",
    "count_2_1": "3 Partners (2 Opposite Gender + 1 Same Gender)",
    "summon_contact": "Summon Existing Campaign Contact",
    "back_to_count": "Back to Partner Setup",
    "jp_half_cat": "Cat Half-Beast (Cat Ears & Tail)",
    "jp_full_cat": "Full Cat Beastfolk",
    "jp_half_fox": "Fox Half-Beast (Fox Ears & Tail)",
    "jp_full_fox": "Full Fox Beastfolk",
    "jump_high_heat": "Skip to High Heat (Mid-Intimacy)",
    "jump_aftercare": "Jump to Post-Intimate Aftercare",
    "reset_stamina": "Reset Stamina & Clear Refractory",
    "reset_stamina_notice": "⚡ Stamina and refractory cooldowns cleared; ready for another round.",
    "stage_s1_notice": "✨ Stage switched to S1 (Soft Romance) — outfits restored and warmth reset.",
    "stage_s2_notice": "✨ Stage switched to S2 (Charged) — tension heightened and outfits restored.",
    "stage_s3_notice": "✨ Stage switched to S3 (Early Intimacy) — upper layers loosened and arousal building.",
    "stage_s4_notice": "✨ Stage switched to S4 (Foreplay) — garments cast aside in deepening pleasure.",
    "stage_s5_notice": "✨ Stage switched to S5 (High Heat) — pulses racing on the brink of climax.",
    "stage_s6_notice": "🌙 Stage switched to S6 (Aftercare) — post-climax afterglow and recovery active.",
    "venue_lounge_notice": "🍸 Shifted to the discreet Velvet Lounge.",
    "venue_alcove_notice": "🚪 Stepped into the secluded Private Alcove.",
    "bystanders_on_notice": "👀 Ambient lounge patrons are now nearby (2 bystanders).",
    "bystanders_off_notice": "🤫 The Velvet Lounge empties into quiet solitude (0 bystanders).",
    "reroll_label": "Switch Room",
    "reroll_notice": "🎲 Room reset — choose a fresh theme and partner setup.",
    "summon_contact_notice": "✨ {name} stepped out of the velvet haze into the Room of Desires at peak devotion.",
    "tune_partner_notice": "🎛️ Updated {name}'s live Room of Desires profile.",
    "blocked_travel": "You cannot leave the Room of Desires by normal travel. Choose 'Wake Up & Leave Room of Desires' or use the Settings menu.",
    "blocked_commerce": "Shops, stores, and realty transactions are unavailable inside the Room of Desires.",
}

LIVING_WORLD_MESSAGES = {
    "storm_relocation_dm": "Storm is picking up near {location} — let's move our meetup indoors to {shelter}!",
    "storm_relocation_note": "Severe weather near {location}: meetup with {npc} shifted indoors to {shelter}.",
    "storm_wilderness_headsup_dm": "Storm warning out toward {location} — stay safe if you still want to brave it, or we can take a raincheck.",
    "storm_wilderness_note": "Storm warning for outdoor meetup with {npc} at {location} (no indoor shelter nearby; prepared travel or raincheck).",
    "storm_deadline_raincheck_dm": "The storm outside near {location} got brutal — let's take a raincheck and meet up when the weather clears!",
    "gossip_festival_sighting": "{a} and {b} were spotted enjoying {festival} together near {venue}.",
    "gossip_snowed_in": "{a} and {b} ducked out of the cold together near {venue}.",
    "gossip_birthday_toast": "Spotted {a} and {b} raising a birthday toast near {venue}.",
    "gossip_spotted_default": "{a} and {b} were spotted together near {venue}.",
    "gossip_breakup": "Word is {a} and {b} just called it quits after a tense fallout.",
    "drama_gossip_dm": "Did you hear about {a} and {b}?",
    "hangout_ping_festival": "{festival} is in full swing today — want to meet up and check it out?",
    "hangout_ping_storm": "Wild weather outside today — want to grab shelter somewhere warm together?",
    "hangout_ping_birthday": "It's my birthday today! Want to swing by and celebrate for a bit?",
    "hangout_ping_shameless": "Don't leave me waiting—come keep me company?",
    "hangout_ping_bold": "Free right now? Come swing by and distract me.",
    "hangout_ping_prude": "If you aren't too busy today, would you like to meet up?",
    "hangout_ping_default": "Hey, want to swing by and hang out?",
}

WEATHER_FRONT_LABELS = {
    "front_spring_monsoon_standard": "Spring Monsoon",
    "front_spring_monsoon_post_apoc": "Acid Smog Front",
    "front_spring_monsoon_cyberpunk": "Neon Acid Squall",
    "front_spring_monsoon_dark_fantasy": "Ash & Blood-Mist",
    "front_spring_monsoon_sci_fi": "Ion Storm Front",
    "front_spring_petal_gale_standard": "Vernal Gale Front",
    "front_spring_petal_gale_post_apoc": "Fallout Dust Surge",
    "front_spring_petal_gale_cyberpunk": "Thermal Smog Surge",
    "front_spring_petal_gale_dark_fantasy": "Hollow Wind Front",
    "front_spring_petal_gale_sci_fi": "Jetstream Shear Front",
    "front_midsummer_heatwave_standard": "Midsummer Heatwave",
    "front_midsummer_heatwave_post_apoc": "Wasteland Scorch Front",
    "front_midsummer_heatwave_cyberpunk": "Grid Heat Dome",
    "front_midsummer_heatwave_dark_fantasy": "Blighted Fever Front",
    "front_midsummer_heatwave_sci_fi": "Solar Flare Front",
    "front_summer_squall_line_standard": "Summer Storm Front",
    "front_summer_squall_line_post_apoc": "Rad-Storm Front",
    "front_summer_squall_line_cyberpunk": "Surge-Storm Front",
    "front_summer_squall_line_dark_fantasy": "Ashen Tempest Front",
    "front_summer_squall_line_sci_fi": "Ion Tempest Front",
    "front_autumn_typhoon_standard": "Autumn Typhoon",
    "front_autumn_typhoon_post_apoc": "Black Rain Cyclone",
    "front_autumn_typhoon_cyberpunk": "Chrome Acid Typhoon",
    "front_autumn_typhoon_dark_fantasy": "Dread Deluge Front",
    "front_autumn_typhoon_sci_fi": "Orbital Cyclonic Front",
    "front_autumn_mist_bank_standard": "Autumn Mist Bank",
    "front_autumn_mist_bank_post_apoc": "Sulfur Mire Front",
    "front_autumn_mist_bank_cyberpunk": "Neon Smog Inversion",
    "front_autumn_mist_bank_dark_fantasy": "Grave-Fog Front",
    "front_autumn_mist_bank_sci_fi": "Condenser Veil Front",
    "front_winter_cold_snap_standard": "Winter Cold Snap",
    "front_winter_cold_snap_post_apoc": "Nuclear Frost Front",
    "front_winter_cold_snap_cyberpunk": "Cryo-Gale Front",
    "front_winter_cold_snap_dark_fantasy": "Bone-Chill Front",
    "front_winter_cold_snap_sci_fi": "Subzero Cryo Front",
    "front_winter_whiteout_drift_standard": "Deep Winter Freeze",
    "front_winter_whiteout_drift_post_apoc": "Ash-Snow Drift",
    "front_winter_whiteout_drift_cyberpunk": "Chemical Sleet Front",
    "front_winter_whiteout_drift_dark_fantasy": "Ashen Frost Front",
    "front_winter_whiteout_drift_sci_fi": "Cryo-Frost Front",
    "advisory_2d_metro": "Metro Weather Advisory: {front} is forecast to sweep across the region in two days. Plan outdoor routes and protective gear ahead.",
    "advisory_2d_student": "Campus Weather Notice: {front} is expected to roll in two days from now — remember your umbrella or outer layers for the walk.",
    "advisory_1d_metro": "Metro Weather Advisory: {front} arrives tomorrow across major districts. Expect slower outdoor transit and prepare appropriate gear.",
    "advisory_1d_student": "Campus Weather Notice: {front} hits tomorrow! Pack extra weather gear before heading across campus.",
    "advisory_hud_2d": "{front} approaching in two days",
    "advisory_hud_1d": "{front} arriving tomorrow",
    "severity_moderate": "Moderate Front",
    "severity_severe": "Severe Front",
    "travel_delay_badge": "Weather Delay",
    "travel_delay_mitigated_badge": "Gear Mitigated",
}

CALENDAR_PASS_C2_LABELS = {
    "player_birthday_toast_title": "Happy Birthday!",
    "shared_birthday_toast_note": "Shared Birthday with {names}!",
    "player_birthday_dm_1": "Happy Birthday! Hope today brings you a moment to unwind — let me know if you want to celebrate later.",
    "player_birthday_dm_2": "Wishing you the very best on your birthday today! Don't forget to grab something sweet to celebrate.",
    "player_birthday_dm_3": "Just wanted to make sure I was one of the first to wish you a happy birthday! Have an amazing day.",
    "player_birthday_dm_romantic": "Happy birthday, love. Whenever you have a quiet minute today, I'd really like to spend it with you.",
    "player_birthday_dm_household": "Happy birthday! We're all thinking of you today — swing by home when you get a chance.",
    "festival_callback_dm_last_year": "Still thinking back to {festival} last year — want to make a few new memories again today?",
    "festival_callback_dm_prior_year": "Hard to believe {festival} is back again since Year {year}! Let's catch up if you're free today.",
    "treat_fantasy_name": "Honeyed Hearth Tart [Birthday Treat]",
    "treat_fantasy_desc": "A warm, complimentary glazed honey-fig pastry from the tavern hearth — on the house for your birthday.",
    "treat_modern_name": "Artisan Celebration Slice [Birthday Treat]",
    "treat_modern_desc": "A complimentary slice of layered patisserie cake topped with a spark of vanilla glaze for your birthday.",
    "treat_cyberpunk_name": "Synth-Berry Parfait [Birthday Treat]",
    "treat_cyberpunk_desc": "A complimentary bioluminescent parfait comped by the counter barista in honor of your birthday.",
    "treat_sci_fi_name": "Hydro-Nectar Pastry [Birthday Treat]",
    "treat_sci_fi_desc": "A complimentary sweet station confection dispensed at zero credit cost for your birthday.",
    "treat_post_apoc_name": "Ration-Honey Cake [Birthday Treat]",
    "treat_post_apoc_desc": "A rare complimentary sweetened loaf baked from salvaged honeycomb for your birthday.",
    "treat_steampunk_name": "Clockwork Caramel Éclair [Birthday Treat]",
    "treat_steampunk_desc": "A complimentary café pastry dusted with spun brass-sugar to celebrate your birthday.",
    "gift_fantasy_name": "Ribboned Charm Pouch",
    "gift_fantasy_desc": "A thoughtful stitched keepsake pouch tucked with aromatic herbs, pressed petals, and a handwritten birthday note.",
    "gift_modern_name": "Wrapped Keepsake Box",
    "gift_modern_desc": "A neatly wrapped small gift box with a warm handwritten birthday card tucked beneath the ribbon.",
    "gift_cyberpunk_name": "Holo-Ribbon Gift Pod",
    "gift_cyberpunk_desc": "A compact matte gift case sealed with a shimmering personal audio-message ribbon for your birthday.",
    "gift_sci_fi_name": "Chrono-Engraved Token Case",
    "gift_sci_fi_desc": "A pocket-sized commemorative alloy case inscribed with a warm birthday greeting.",
    "gift_post_apoc_name": "Tied Salvage Keepsake Tin",
    "gift_post_apoc_desc": "A polished pocket tin wrapped in twine, holding a rare preserved confection and birthday wish.",
    "gift_steampunk_name": "Filigree Pocket Keepsake",
    "gift_steampunk_desc": "A small brass-filigree trinket box tied with velvet ribbon and a birthday card.",
    "op_classes_suspended": "Classes Suspended",
    "op_campus_open_visitors": "Campus Open to Visitors",
    "op_extended_hours_until": "Extended Hours Until {time}",
    "op_storm_shelter_advisory": "Storm Shelter Advisory",
    "op_weather_front": "Weather Front: {front}",
    "op_festival_eve_prep": "Festival Eve Prep",
    "op_morning_after_late_start": "Late Start Morning",
    "op_seasonal_venue_pivot": "Winter Venue Closure Pivot",
    "op_sunset_curfew": "Dusk Curfew ({time})",
    "festival_dm_fallback": "{festival} is happening today — hope you get to enjoy some of it!",
    "npc_birthday_reminder_dm": "Quick reminder: today is {name}'s birthday if you want to drop by or bring a gift!",
    "npc_birthday_self_dm": "Hey, just realized it's my birthday today — let me know if you're free to hang out!",
    "birthday_dropby_visit_label": "Stopping by with a birthday gift",
    "winter_off_season_label": "Winter Off-Season",
    "winter_off_season_closed_badge": "Closed (Winter Off-Season)",
    "winter_off_season_quiet_badge": "Off-Season (Quiet)",
    "winter_off_season_seaside_reason": "Seaside Beach Shack Closed (Winter Off-Season)",
    "winter_off_season_pool_reason": "Swimming Pool Facility Closed (Winter Off-Season)",
    "winter_off_season_quiet_reason": "Winter Off-Season (Quiet)",
}

NPC_DRIVE_LABELS = {
    "wants_romance": "Wants Romance",
    "lustful": "Lustful",
    "afterglow": "Afterglow",
}

INTIMACY_STAGE_LABELS = {
    "soft_romance": "Soft Romance",
    "charged": "Charged",
    "early_intimacy": "Early Intimacy",
    "foreplay": "Foreplay",
    "intercourse": "Intercourse",
    "aftercare": "Aftercare",
}

INTIMATE_AXIS_LABELS = {
    "openness": {
        "modest": "Modest — High modesty barrier; strictly romance-focused until deep private trust is earned",
        "reserved": "Reserved — Values private timing; naturally comfortable once mutual romance builds",
        "bold": "Bold — Openly flirtatious and uninhibited in attitude, regardless of past experience",
        "shameless": "Shameless — Zero verbal filter around desire; candidly provocative and eager",
    },
    "demeanor": {
        "witty": "Witty — Lighthearted banter, quick smiles, and warm humor between touches",
        "tender": "Tender — Soft whispers, lingering warmth, and deep emotional closeness",
        "composed": "Composed — Calm, poised restraint with deliberate, low-voiced delivery",
        "ardent": "Ardent — Breathless, expressive fervor and unguarded vocal passion",
        "candid": "Candid — Direct, plainspoken honesty that names what they feel and want",
        "bashful": "Bashful — Earnest, easily flustered pauses and endearing shyness",
        "sultry": "Sultry — Slow, husky allure with heavy-lidded, magnetic poise",
    },
    "dynamic": {
        "commanding": "Commanding — Takes physical initiative, claims control, and sets the rhythm",
        "provocateur": "Provocateur — Challenges boundaries, stirs tension, and tests whether you keep up",
        "surrendering": "Surrendering — Craves yielding control to a confident partner who leads the pace",
        "voracious": "Voracious — Relentless private hunger seeking deep stamina and repeat closeness",
        "unhurried": "Unhurried — Savors slow, unforced buildup, lingering affection, and gentle pacing",
        "devoted": "Devoted — Thrives on attentive giving and centering their partner's pleasure",
        "reciprocal": "Reciprocal — Balanced give-and-take that fluidly alternates leading and yielding",
    },
}

ACADEMIC_STRINGS = {
    "nav_academics": "Academics",
    "academic_main_badge": "Academic Main Quest",
    "academic_year_title": "Academic Year",
    "slot_extra": "Extra Effort",
    "slot_attended": "Attended",
    "slot_daydream": "Daydreamed",
    "slot_excused": "Excused",
    "slot_skipped": "Skipped",
    "slot_waived": "Waived",
    "slot_pending": "Pending",
    "load_error": "Could not load academics dossier.",
    "loading": "Loading academic records...",
    "unavailable": "Academic records are unavailable for this session.",
    "morning_slot": "Morning Class",
    "afternoon_slot": "Afternoon Class",
    "exam_paper_n": "Paper {number}",
    "year_n": "Year {year}",
    "term_n": "Term {term}",
    "school_break": "School Break",
    "exam_day_now": "Exam Day",
    "days_to_exam": "Exam in {days}d",
    "studied_today": "Studied Today",
    "not_studied_today": "Not Studied Today",
    "excused_passes": "Excused Passes: {count}",
    "att_on_time": "On Time",
    "att_late": "Late",
    "att_excused": "Excused",
    "att_skipped": "Skipped",
    "timetable_heading": "Today's Timetable",
    "exam_schedule_badge": "Exam Schedule",
    "terms_heading": "Academic Terms",
    "term_short": "T{term}",
    "active_arc": "Active Semester Arc",
    "campus_scars": "Campus Scars",
    "past_years": "Past Years Transcripts",
    "leaderboard_heading": "Homeroom Leaderboard",
    "student_count": "{count} students",
    "rank_up": "Rank up",
    "rank_down": "Rank down",
    "rank_steady": "Rank unchanged",
    "you": "You",
    "status_suspended": "Suspended",
    "scar_status_active": "Active",
    "student_fallback": "Student",
    "snow_closure_notice": "Snow Day Closure — Campus transit is snowed in and today's classes are waived.",
    "peerpulse_rank_one": "Standings shake-up: {who} just climbed into the #1 homeroom rank! Half the class wants to borrow their notes.",
    "peerpulse_bottom_three": "Rough week on the noticeboard—word is {who} dropped into the bottom three of homeroom. Time for a library cram session.",
    "peerpulse_report_card": "Term {term} report cards{grade_note} are officially posted—crowds are already packed around the homeroom board.",
    "peerpulse_snow_closure": "Heavy overnight snowfall shut down local transit lines—classes are suspended for an impromptu snow day!",
    "peerpulse_scar_early_curfew": "Gates are locking down at 17:00 sharp under the new early curfew—everyone is rushing out before patrol sweeps start.",
    "peerpulse_scar_condemned_wing": "Padlocks and yellow tape went up across the condemned wing today. Nobody agrees on what forced the shutdown.",
    "peerpulse_scar_club_lockout": "All clubrooms are locked indefinitely after the semester fallout—club presidents are scrambling for somewhere to meet.",
    "peerpulse_scar_conduct_crackdown": "Faculty launched strict conduct crackdown sweeps this week—zero tolerance for tardies or skipping homeroom.",
}

SCHOOL_BANNER_STRINGS = {
    "someone": "Someone",
    "conflict_warning": "Conflicts with {name} at {time}",
    "study_button": "Study for Term ({minutes}m)",
    "study_header": "Independent Study",
    "paper_morning": "Morning Core Paper",
    "paper_afternoon": "Afternoon Practical Paper",
    "exam_focus": "Focus",
    "exam_steady": "Steady",
    "exam_gamble": "Gamble",
    "paper_n": "Paper {number}",
    "final_exam": "Final Exam",
    "late_penalty": "Late (-1 pt)",
    "on_time": "On Time",
    "minutes_left": "{minutes}m left",
    "off_campus_rush": "Off campus — Rush to Campus",
    "extra_effort": "Extra Effort",
    "regular_effort": "Regular Effort",
    "daydream": "Daydream",
    "period_n": "Period {slot}",
    "conduct_crackdown": "Conduct Crackdown",
    "excused_pass": "Use Excused Pass",
}

