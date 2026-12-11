# German (de) mechanics dictionary for Hikayat

ITEM_ICON_KEYWORDS = {
    # 0. Digital Media Items
    "digital_video": ("video", "videoclip", "aufnahme", "clip"),
    "digital_photo": ("foto", "aufnahme", "selfie", "schnappschuss"),

    # 1. Accessories
    "accessories": ("ring", "armreif", "armband"),
    "amulet": ("amulett", "halskette", "medaillon", "kette", "talisman"),

    # 2. Weapons & Tools
    "phone": ("telefon", "smartphone", "handy"),
    "backpack": ("rucksack", "tasche", "beutel", "ranzen"),
    "wand": ("zauberstab", "stab", "*stab", "szepter"),
    "grimoire": ("grimoire", "zauberbuch", "*buch", "tome", "magiebuch"),
    "bow": ("bogen", "*bogen", "langbogen", "kurzbogen", "armbrust", "*armbrust"),
    "gun": ("pistole", "gewehr", "*gewehr", "flinte", "muskete", "blaster"),
    "dagger": ("dolch", "*dolch", "messer", "*messer", "klinge", "*klinge", "keris", "tanto"),
    "axe": ("axt", "*axt", "streitaxt", "beil"),
    "hammer": ("hammer", "*hammer", "kriegshammer", "streitkolben", "keule"),
    "spear": ("speer", "*speer", "lanze", "*lanze", "hellebarde", "*hellebarde", "spieß", "*spieß", "dreizack"),
    "whip": ("peitsche", "kette"),
    "sword": ("schwert", "*schwert", "großschwert", "zweihänder", "*zweihänder", "degen", "krummsäbel", "katana", "langschwert"),

    # 3. Clothing / Armor / Headwear
    "crown": ("krone", "diadem", "tiara"),
    "glasses": ("brille", "monokel", "visier"),
    "top_hat": ("zylinder", "melone", "hut"),
    "helm": ("helm", "*helm", "haube", "visierhelm", "maske", "kapuze"),
    "cap": ("mütze", "kappe", "barett"),
    "boots": ("stiefel", "*stiefel", "schuhe", "*schuhe", "sandalen", "beinschienen", "treter"),
    "gloves": ("handschuhe", "*handschuhe", "panzerhandschuhe", "armschienen"),
    "pants": ("hose", "*hose", "beinkleid", "rock", "gamaschen"),
    "armor": (
        "harnisch", "*harnisch", "rüstung", "*rüstung", "brustplatte", "kettenhemd", "*panzer", "schuppenpanzer", "gewand", "robe",
        "tunika", "mantel", "jacke", "wams", "weste", "panzer", "kimono", "haori", "kebaya", "songket"
    ),
    "shield": ("schild", "*schild", "rundschild", "buckler", "turmschild"),

    # 4. Slot Type Fallbacks
    "slot_weapon": ("waffe",),
    "slot_shield": ("schild",),
    "slot_head": ("helm", "kopf"),
    "slot_bottom": ("unterteil", "hose"),
    "slot_gloves": ("handschuhe",),
    "slot_shoes": ("schuhe", "stiefel"),
    "slot_top": ("oberteil",),
    "slot_armor": ("rüstung", "harnisch"),

    # 5. Consumables & Quest Items
    "boba": ("bubble tea",),
    "coffee": ("kaffee", "espresso"),
    "tea": ("tee", "kräutertee"),
    "wine": ("wein", "rotwein"),
    "beer": ("bier", "ale", "met"),
    "drink": ("getränk", "wasser", "trank"),
    "food": ("essen", "proviant", "brot", "fleisch"),
    "health": ("heilung", "gesundheit", "lebenselixier", "verband", "salbe", "heiltrank", "*heiltrank"),
    "mana": ("mana", "manatrank", "*manatrank"),
    "potion": ("trank", "*trank", "elixier", "*elixier", "phiole", "mixtur", "heiltrank", "räucherwerk", "geweihtes salz", "kaffir-limette", "gurke", "tofu", "talisman", "eisenamulett"),
    "quest": ("schlüssel", "karte", "brief", "schriftrolle", "dokument", "relikt", "suzu", "serunai", "pusaka", "fuchsfeuer-glocke", "bambusflöte"),
}

TWO_HANDED_ARCHETYPES = (
    "zweihänder", "großschwert", "hellebarde", "lanze", "langbogen", "armbrust", "kriegshammer", "gewehr"
)

TWO_HANDED_KEYWORDS = (
    "zweihändig", "zweihänder", "großschwert", "hellebarde", "langbogen", "armbrust", "kriegshammer"
)

ITEM_LEMMAS = {
    "weapons": [
        "schwert", "großschwert", "zweihänder", "dolch", "messer", "axt", "streitaxt", "hammer",
        "kriegshammer", "speer", "lanze", "hellebarde", "bogen", "armbrust", "zauberstab", "stab",
        "pistole", "gewehr"
    ],
    "shields": [
        "schild", "rundschild", "buckler", "turmschild"
    ],
    "head": [
        "helm", "mütze", "kapuze", "krone", "diadem", "brille", "maske"
    ],
    "armor": [
        "harnisch", "rüstung", "brustplatte", "kettenhemd", "panzer", "gewand", "robe", "tunika",
        "mantel", "jacke", "wams"
    ],
    "pants": [
        "hose", "beinkleid", "rock", "gamaschen"
    ],
    "gloves": [
        "handschuhe", "panzerhandschuhe", "armschienen"
    ],
    "shoes": [
        "stiefel", "schuhe", "sandalen", "beinschienen"
    ],
    "accessories": [
        "ring", "amulett", "halskette", "medaillon", "armreif", "armband", "talisman"
    ],
    "usables": [
        "trank", "elixier", "heiltrank", "manatrank", "brot", "fleisch", "wasser", "tee", "wein", "bier"
    ],
    "tomes_and_quests": [
        "schriftrolle", "buch", "zauberbuch", "grimoire", "schlüssel", "karte", "brief", "dokument", "relikt"
    ],
}

ENEMY_AFFIXES = {
    "Volatile": "Flüchtig",
    "Overclocked": "Übertaktet",
    "Vampiric": "Vampirisch",
    "Phasing": "Phasend",
    "Corrosive": "Ätzend",
    "Grounded": "Geerdet",
    "Hydro-Shielded": "Wassergeschirmt",
    "Tempest-Wreathed": "Sturmgewoben",
}

REVERSE_ENEMY_AFFIXES = {v.lower(): k for k, v in ENEMY_AFFIXES.items()}

DIALOGUE_EXIT_PHRASES = (
    "verabschieden", "gehen", "gespräch beenden", "weggehen", "sich verabschieden",
    "lebe wohl", "abwenden", "verlassen"
)

DIALOGUE_INIT_PREFIXES = (
    "sprich mit gefährte: ",
    "sprich mit ", "spreche mit ", "rede mit ", "grüße ", "ansprechen ", "nähere dich "
)

SPEAK_WITH_COMPANION_TEMPLATE = "Sprich mit Gefährte: {name}"

MOVEMENT_PREFIXES = (
    "gehe zu ", "gehe nach ", "gehe durch ", "schreite durch ", "reise nach ", "reise zu ",
    "betrete ", "begib dich zu ", "begib dich nach ", "steige hinab in ", "zurückkehren nach "
)


FOLKLORE_SANCTUARY_LABELS = {
    "kitsune_spirit_merchant": "Inari-Geisterapotheke",
    "bunian_pusaka_merchant": "Balai-Pusaka-Erbstückschmiede",
    "ranger_station_outfitter": "Waldpfad-Ausrüster",
    "spirit_relay_badge": "Geister-Relais-Bote",
    "veil_unattuned_badge": "Weltliche Schwelle",
    "veil_attuned_badge": "Geisterschleier Eingestimmt",
    "twilight_veil_badge": "Dämmerungs-Schleierlichtung",
    "leyline_passage_badge": "Leylinien-Geisterpfad",
    "sanctuary_pact_warning": "Nichtangriffspakt des Heiligtums gebrochen — bringe 100g heilige Sühneopfer an der äußeren Schwelle dar.",
}


QUEST_UI_LABELS = {
    "quest_travel_to": "Begib dich zu {dest}",
    "quest_wrap_up_and_head_to": "Verabschiede dich von {npc} und begib dich zu {dest}",
}

ANOMALOUS_SITE_UI_LABELS = {
    "unreconnoitered_badge": "[UNERKUNDET — Grad {grade}]",
    "unreconnoitered_summary": "Betritt diese Quarantänezone, um Domänenregel, Elementsignatur und Stabilisierungsanker zu erkunden.",
    "milestone_10_title": "Rückeroberung des Außenkordons (10 Stätten)",
    "milestone_10_reward": "+15 Fraktions-Beförderungsruf & +250G Gefahrenzulage",
    "milestone_22_title": "Stabilisierung des Stadtnetzes (22 Stätten)",
    "milestone_22_reward": "Feldresonator-Upgrade (4 tägliche Ladungen)",
    "milestone_36_title": "Auszeichnung des Stadtwächters (36/36 Stätten)",
    "milestone_36_reward": "+30 Ruf, 5 tägliche Ladungen & Äther-Chronometer-Relikt"
}

STATURE_LABELS = {
    "miniature": "Winzig",
    "short": "Klein",
    "below_average": "Unterdurchschnittlich",
    "average": "Durchschnittlich",
    "tall": "Groß",
    "towering": "Hünenhaft",
}

PHYSIQUE_LABELS = {
    "slim": "Schlank",
    "average": "Durchschnittlich",
    "athletic": "Athletisch",
    "muscular": "Muskulös",
    "voluptuous": "Üppig",
    "stocky": "Stämmig",
    "chubby": "Mollig",
}

ASSET_TEXTURE_LABELS = {
    "perky": "Straff",
    "firm": "Fest",
    "supple": "Geschmeidig",
    "teardrop": "Tropfenförmig",
    "plush": "Üppig-weich",
    "pillowy": "Kissenweich",
    "bouncy": "Schwungvoll",
    "delicate": "Zart",
    "sensitive": "Empfindsam",
    "veined": "Aderig",
    "smooth": "Glatt",
    "thick": "Kräftig",
    "heavy": "Schwer",
    "curved": "Geschwungen",
    "tapered": "Verjüngt",
}

SPECIES_SURFACE_LABELS = {
    "furred": "Flaumiges Fell",
    "scaled": "Mikroschuppen",
    "feathered": "Daunengefieder",
    "aquatic": "Schimmernde Haut",
    "fever_warm": "Fieberwarme Haut",
    "porcelain_silky": "Porzellanseidene Haut",
    "bio_synthetic": "Biosynthetische Haut",
}

REAR_SIZE_LABELS = {
    "flat": "Flach",
    "small": "Kompakt",
    "average": "Wohlgeformt",
    "large": "Üppig",
    "huge": "Prall",
}

REAR_TEXTURE_LABELS = {
    "firm": "Fest",
    "taut": "Straff",
    "supple": "Geschmeidig",
    "rounded": "Rundlich",
    "plush": "Üppig-weich",
    "jiggly": "Wippend",
}

BODY_PREFERENCE_LABELS = {
    "smaller_bb": "Kleinere Brüste",
    "bigger_bb": "Größere Brüste",
    "smaller_ass": "Kleineres Gesäß",
    "bigger_ass": "Größeres Gesäß",
    "taller_partner": "Größere Partner",
    "shorter_partner": "Kleinere Partner",
}

SPIRIT_COURT_LABELS = {
    "badge_human_world": "🏙️ Menschenwelt",
    "badge_veiled_realm": "⛩️ Verschleiertes Reich",
    "sworn_ally_active_header": "Geschworener Verbündeter — Hofpakt 90+",
    "sworn_ally_summon_ready": "3-Runden-Kampfbeschwörung aktiv",
    "sworn_ally_stat_bonus": "Passive Status-Aura",
    "autonomous_spirit_court_badge": "Autonomer Geisterhof",
    "spirit_court_non_joinable_note": "Unabhängiger Geisterhof — Ansehen wird durch Taten, Sparring & Aufträge verdient.",
    "ghoul_track_dark_crime": "Dunkler Auftrag (Schnelles Ansehen)",
    "ghoul_track_grey_neutral": "Grau-Neutral (Ohne Nebeneffekt)",
    "spirit_relay_neon_static_note": "⚡ Neon-Statik-Leylinienstoß: Das Geister-Relay knistert vor astraler Störung.",
    "spirit_relay_ghoul_channel": "🦴 Gebeinhaus-Knochenrelay aktiv",
    "pale_wake_toll_waived": "🕯️ Nacht der Bleichen Totenwache — Eintrittszoll erlassen",
    "lantern_tide_ferry_waived": "🏮 Gezeit der Treibenden Laternen — Fährmannszoll erlassen",
    "event_crisis_commission_badge": "Dringende Reichskrise",
}

EXCITEMENT_STATUS_LABELS = {
    "warming_up": "Aufwärmen",
    "arousal_building": "Steigende Erregung",
    "sensual_warmth": "Sinnliche Wärme",
    "deepening_pleasure": "Tiefere Lust",
    "maintaining_rhythm": "Rhythmus halten",
    "on_the_brink": "Kurz vor dem Höhepunkt",
    "climax_reached": "Höhepunkt erreicht!",
    "climaxed_spent": "Höhepunkt (Erschöpft)",
    "climaxed_hypersensitive": "Höhepunkt (Überempfindlich)",
    "aftershocks": "Nachbeben",
    "turned_off_recoiling": "Abgetörnt / Zurückweichend",
    "cooling_down": "Abklingen",
    "cooled_down": "Abgeklungen",
    "lingering_heat": "Nachglühende Hitze",
    "catching_breath": "Atem holen",
    "watching_with_arousal": "Erregtes Beobachten",
    "band_simmering": "Knistern",
    "band_flushed": "Erhitzt",
    "band_breathless": "Atemlos",
    "band_on_the_brink": "Kurz vor dem Höhepunkt",
    "band_peak": "Höhepunkt",
}

ROOM_ANCHOR_LABELS = {
    "focal_point_label": "Position",
    "talking_with": "Im Gespräch mit {names}",
    "anchored_npcs": "In der Nähe",
    "here": "Hier",
    "threshold_barrier": "Verschlossener Zugang",
    "ephemeral_spot": "Improvisierte Position",
    "action_move": "Hierher bewegen",
    "action_search": "Durchsuchen",
    "action_cover": "Deckung suchen",
    "action_step_out": "Hervortreten",
    "action_prefill": "Entwurf",
    "move_to_prop": "Gehe zu {prop}",
    "search_prop": "Durchsuche {prop}",
    "take_cover_prop": "Deckung suchen hinter {prop}",
    "step_out_prop": "Hervortreten von {prop}",
    "prefill_prop": "Bei {prop}, ",
}

PHONE_DEVICE_NAMES = {
    "smartphone": "Smartphone",
    "cyberdeck": "Cyberdeck",
    "comms_pad": "Kommunikationspad",
    "telegraph_pad": "Telegrafenpad",
    "arcane_slate": "Arkane Tafel",
}

SEASONAL_UI_LABELS = {
    "intensity_cozy": "Gemütlich",
    "intensity_balanced": "Ausgewogen",
    "intensity_harsh": "Rau",
    "comfort_sheltered": "Geschützt",
    "comfort_cozy": "Gemütlich",
    "comfort_crisp": "Frisch",
    "comfort_mild": "Mild",
    "comfort_soaked": "Durchnässt",
    "comfort_chilled": "Unterkühlt",
    "comfort_overheated": "Überhitzt",
    "comfort_exposed": "Exponiert",
    "festival_stall": "Saison- & Feststand",
    "festival_limited": "Fest-Limitiert",
    "seasonal_essential": "Saisonal",
    "spirit_bazaar": "Geisterbasar",
    "festival_attire": "Festkleidung",
    "apex_contract_active": "Saisonaler Apex-Auftrag aktiv",
    "folklore_surge": "Folklore-Anomaliewoge",
    "omikuji_blessing": "Omikuji-Segen",
    "omikuji_misfortune": "Omikuji-Unglück",
    "festival_stall_keeper": "Saisonaler Standbetreiber",
    "festival_stall_open_msg": "Saisonale Feststände sind auf dem Platz geöffnet.",
}

CONTACT_EXCHANGE_TEMPLATES = {
    "phone": "📱 Nach {name}s Telefonnummer / Kontaktdaten fragen",
    "correspondence": "📜 {name} zu Kontakten hinzufügen / Korrespondenz austauschen",
    "spirit_relay": "🎐 Geister-Relais mit {name} abstimmen (Kontakt hinzufügen)",
}

CONTACT_EXCHANGE_KEYWORDS = (
    "telefonnummer",
    "kontaktdaten",
    "zu kontakten hinzufügen",
    "kontakt hinzufügen",
    "korrespondenz austauschen",
    "geister-relais abstimmen",
)
