# German (de) mechanics dictionary for Hikayat
from __future__ import annotations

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
    "facewear": ("brille", "*brille", "schutzbrille", "monokel", "visier", "maske", "*maske", "atemmaske"),
    "outerwear": (
        "oberbekleidung", "jacke", "*jacke", "mantel", "*mantel", "blazer",
        "strickjacke", "kapuzenpullover", "weste", "umhang", "frack"
    ),
    "bra": ("bh", "büstenhalter", "bralette", "dessous-set"),
    "underwear": ("unterwäsche", "unterhose", "slip", "boxershorts", "höschen", "string"),

    # 4. Slot Type Fallbacks
    "slot_main_weapon": ("hauptwaffe", "primärwaffe", "haupthand"),
    "slot_off_hand_weapon": ("nebenhandwaffe", "nebenwaffe", "zweitwaffe"),
    "slot_weapon": ("waffe",),
    "slot_shield": ("schild",),
    "slot_head": ("helm", "kopf"),
    "slot_face": ("gesicht", "brille", "maske"),
    "slot_outer_top": ("oberteil außen", "überbekleidung", "jacke"),
    "slot_inner_top": ("oberteil innen", "unteroberteil", "kleidung"),
    "slot_bottom": ("unterteil", "hose"),
    "slot_gloves": ("handschuhe",),
    "slot_shoes": ("schuhe", "stiefel"),
    "slot_top": ("oberteil",),
    "slot_armor": ("rüstung", "harnisch"),
    "slot_bra": ("bh", "büstenhalter"),
    "slot_underwear": ("unterwäsche", "unterhose"),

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
    "zweihänder", "großschwert", "hellebarde", "lanze", "mordaxt", "pollaxe", "langbogen", "armbrust", "gewehr"
)

TWO_HANDED_KEYWORDS = (
    "zweihändig", "zweihänder", "großschwert", "hellebarde", "mordaxt", "pollaxe", "langbogen", "armbrust"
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
    "Frostbitten": "Frostgezeichnet",
    "Voltaic": "Voltaisch",
    "Venom-Gorged": "Giftgetränkt",
    "Umbral": "Schattenhaft",
    "Sanctified": "Geheiligt",
    "Mind-Warped": "Geistverzerrt",
    "Cinder-Clad": "Glimmend",
    "Aether-Bound": "Äthergebunden",
    "Berserking": "Rasend",
    "Armored-Plated": "Plattengepanzert",
    "Regenerating": "Regenerierend",
    "Thorns-Carapace": "Dornenpanzer",
    "Siphoning": "Aussaugend",
    "Iron-Willed": "Eiserner Wille",
    "Chem-Frenzied": "Chem-Rasend",
    "Tactician": "Taktiker",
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
SPEAK_WITH_NPC_TEMPLATE = "Sprich mit {name}"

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
    "chapter_bridge_advance_choice": "Der neuen Spur folgen",
    "chapter_bridge_advance_with_teaser": "Spur folgen: {teaser}",
    "chapter_bridge_debrief_choice": "Sprich mit {npc} über das gerade Geschehene",
    "prologue_horizon_default": "Enthülle die stille Unruhe, die sich jenseits des Tors regt.",
    "bounty_board_locked_prologue": "Schließe den Prolog ab, um das Auftragsbrett freizuschalten.",
    "heat_label": "Druck",
    "heat_tooltip_watchful": "Wachsam — Gerüchte und Blicke verweilen etwas länger.",
    "heat_tooltip_tightened": "Verschärft — Patrouillen, Kontrolle und Widerstand nehmen zu.",
    "heat_tooltip_peak": "Höchststand — die Gegenseite ist bereit zurückzuschlagen.",
    "turn_in_objective_prefix": "Abgeben",
    "return_to_client": "Zu {client} zurückkehren",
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

COMBAT_SIM_STRINGS = {
    "room_name": "Kampfsimulationsraum",
    "enter_label": "In den Kampfsimulationsraum teleportieren",
    "exit_label": "Simulationsraum verlassen",
    "restore_label": "HP/MP & Abklingzeiten wiederherstellen",
    "restore_notice": "⚡ Vital-Reset-Kapsel aktiviert — HP, MP, Statuseffekte und Abklingzeiten vollständig wiederhergestellt.",
    "defeat_reset_notice": "⚡ Simulation beendet — Gruppe besiegt! Gegner entfernt und Vitalwerte vollständig wiederhergestellt.",
    "spawn_random_1": "1 zufälligen Gegner beschwören",
    "spawn_weak_1": "1 schwachen Gegner beschwören",
    "spawn_elite_1": "1 Elite-Gegner beschwören",
    "spawn_boss_1": "1 Boss beschwören",
    "spawn_random_multi": "Mehrere zufällige Gegner beschwören (3–4)",
    "spawn_weak_multi": "Mehrere schwache Gegner beschwören (3–4)",
    "spawn_elite_multi": "Mehrere Elite-Gegner beschwören (2–3)",
    "blocked_travel": "Der Kampfsimulationsraum ist versiegelt. Nutze „Simulationsraum verlassen“, um ihn zu verlassen.",
    "blocked_commerce": "Läden und Immobilientransaktionen sind im Kampfsimulationsraum deaktiviert.",
}

DESIRE_ROOM_STRINGS = {
    "room_name": "Kammer der Begierden",
    "enter_action_label": "Kammer der Begierden betreten",
    "exit_action_label": "Aufwachen & Kammer der Begierden verlassen",
    "room_normal_female": "Das Zimmer eines Mädchens",
    "room_normal_male": "Das Zimmer eines Jungen",
    "room_normal_neutral": "Ein gemütliches Schlafzimmer",
    "room_succubus": "Bau des Sukkubus",
    "room_moon": "Ätherisches Mondgemach",
    "room_japanese": "Japanische Tatami-Suite",
    "room_lounge": "Samt-Lounge",
    "room_alcove": "Privater Alkoven",
    "room_lounge_suite": "Samt-Lounge & Privater Alkoven",
    "count_1": "1 Partner (anderes Geschlecht)",
    "count_1_same": "1 Partner (gleiches Geschlecht)",
    "count_2": "2 Partner (anderes Geschlecht)",
    "count_2_same": "2 Partner (gleiches Geschlecht)",
    "count_3": "3 Partner (anderes Geschlecht)",
    "count_2_1": "3 Partner (2 anderes Geschlecht + 1 gleiches Geschlecht)",
    "summon_contact": "Bestehenden Kampagnenkontakt beschwören",
    "back_to_count": "Zurück zur Partnerauswahl",
    "jp_half_cat": "Katzen-Halbwesen (Katzenohren & -schwanz)",
    "jp_full_cat": "Vollständiges Katzen-Tiermensch-Wesen",
    "jp_half_fox": "Fuchs-Halbwesen (Fuchsohren & -schwanz)",
    "jp_full_fox": "Vollständiges Fuchs-Tiermensch-Wesen",
    "jump_high_heat": "Zu hoher Erregung vorspringen (Mitten in der Intimität)",
    "jump_aftercare": "Zur Nachsorge nach dem Höhepunkt springen",
    "reset_stamina": "Ausdauer zurücksetzen & Refraktärzeit löschen",
    "reset_stamina_notice": "⚡ Ausdauer und Refraktär-Abklingzeiten zurückgesetzt; bereit für eine weitere Runde.",
    "stage_s1_notice": "✨ Phase auf S1 (Sanfte Romantik) gewechselt — Kleidung wiederhergestellt und Wärme zurückgesetzt.",
    "stage_s2_notice": "✨ Phase auf S2 (Knistern) gewechselt — Spannung gesteigert und Kleidung wiederhergestellt.",
    "stage_s3_notice": "✨ Phase auf S3 (Frühe Intimität) gewechselt — Oberbekleidung gelockert und Erregung steigt.",
    "stage_s4_notice": "✨ Phase auf S4 (Vorspiel) gewechselt — Kleidung abgelegt in tiefer Lust.",
    "stage_s5_notice": "✨ Phase auf S5 (Hohe Hitze) gewechselt — der Puls rast kurz vor dem Höhepunkt.",
    "stage_s6_notice": "🌙 Phase auf S6 (Nachsorge) gewechselt — Nachglühen und Erholung aktiv.",
    "venue_lounge_notice": "🍸 In die diskrete Samt-Lounge gewechselt.",
    "venue_alcove_notice": "🚪 In den abgeschirmten Privaten Alkoven getreten.",
    "bystanders_on_notice": "👀 Umgebende Lounge-Gäste sind jetzt in der Nähe (2 Anwesende).",
    "bystanders_off_notice": "🤫 Die Samt-Lounge leert sich zu stiller Abgeschiedenheit (0 Anwesende).",
    "reroll_label": "Raum wechseln",
    "reroll_notice": "🎲 Raum zurückgesetzt — wähle ein neues Thema und Partner-Setup.",
    "summon_contact_notice": "✨ {name} tritt aus dem Samtnebel in die Kammer der Begierden voller Hingabe.",
    "tune_partner_notice": "🎛️ Live-Profil von {name} in der Kammer der Begierden aktualisiert.",
    "blocked_travel": "Du kannst die Kammer der Begierden nicht durch normales Reisen verlassen. Wähle „Aufwachen & Kammer der Begierden verlassen“ oder nutze das Einstellungsmenü.",
    "blocked_commerce": "Läden und Immobilientransaktionen sind in der Kammer der Begierden deaktiviert.",
}

LIVING_WORLD_MESSAGES = {
    "storm_relocation_dm": "Bei {location} zieht ein Unwetter auf — verlegen wir unser Treffen nach drinnen nach {shelter}!",
    "storm_relocation_note": "Unwetter bei {location}: Treffen mit {npc} nach drinnen verlegt ({shelter}).",
    "storm_wilderness_headsup_dm": "Sturmwarnung draußen Richtung {location} — pass auf dich auf, falls du trotzdem losziehst, oder wir verschieben es.",
    "storm_wilderness_note": "Sturmwarnung für das Treffen mit {npc} bei {location} (keine Schutzhütte in der Nähe; vorbereitet reisen oder verschieben).",
    "storm_deadline_raincheck_dm": "Der Sturm draußen bei {location} ist zu heftig geworden — lass uns das Treffen verschieben, bis sich das Wetter beruhigt!",
    "gossip_festival_sighting": "{a} und {b} wurden zusammen bei {festival} in der Nähe von {venue} gesehen.",
    "gossip_snowed_in": "{a} und {b} haben bei {venue} gemeinsam Schutz vor der Kälte gesucht.",
    "gossip_birthday_toast": "{a} und {b} wurden bei einem Geburtstagstrunk nahe {venue} gesehen.",
    "gossip_spotted_default": "{a} und {b} wurden zusammen in der Nähe von {venue} gesehen.",
    "gossip_breakup": "Man hört, {a} und {b} haben nach einem heftigen Streit Schluss gemacht.",
    "drama_gossip_dm": "Hast du schon das Neueste über {a} und {b} gehört?",
    "hangout_ping_festival": "{festival} ist heute in vollem Gange — Lust, uns dort zu treffen?",
    "hangout_ping_storm": "Heftiges Wetter draußen heute — sollen wir zusammen an einem warmen Ort Schutz suchen?",
    "hangout_ping_birthday": "Heute ist mein Geburtstag! Hast du Lust, kurz vorbeizukommen und mitzufeiern?",
    "hangout_ping_shameless": "Lass mich nicht warten — komm und leiste mir Gesellschaft?",
    "hangout_ping_bold": "Gerade Zeit? Komm vorbei und lenk mich ein bisschen ab.",
    "hangout_ping_prude": "Falls du heute nicht zu beschäftigt bist, möchtest du dich vielleicht treffen?",
    "hangout_ping_default": "Hey, Lust vorbeizuschauen und etwas abzuhängen?",
}

WEATHER_FRONT_LABELS = {
    "front_spring_monsoon_standard": "Frühlingsmonsun",
    "front_spring_monsoon_post_apoc": "Säuresmog-Front",
    "front_spring_monsoon_cyberpunk": "Neon-Säureböe",
    "front_spring_monsoon_dark_fantasy": "Asche- & Blutnebel",
    "front_spring_monsoon_sci_fi": "Ionensturmfront",
    "front_spring_petal_gale_standard": "Frühlingssturmfront",
    "front_spring_petal_gale_post_apoc": "Fallout-Staubwelle",
    "front_spring_petal_gale_cyberpunk": "Thermosmog-Welle",
    "front_spring_petal_gale_dark_fantasy": "Hohlwind-Front",
    "front_spring_petal_gale_sci_fi": "Jetstream-Scherfront",
    "front_midsummer_heatwave_standard": "Hochsommer-Hitzewelle",
    "front_midsummer_heatwave_post_apoc": "Ödland-Gluthitze-Front",
    "front_midsummer_heatwave_cyberpunk": "Netz-Hitzekuppel",
    "front_midsummer_heatwave_dark_fantasy": "Siechtum-Fieberfront",
    "front_midsummer_heatwave_sci_fi": "Sonneneruptions-Front",
    "front_summer_squall_line_standard": "Sommersturmfront",
    "front_summer_squall_line_post_apoc": "Rad-Sturmfront",
    "front_summer_squall_line_cyberpunk": "Überspannungs-Sturmfront",
    "front_summer_squall_line_dark_fantasy": "Aschen-Unwetterfront",
    "front_summer_squall_line_sci_fi": "Ionen-Unwetterfront",
    "front_autumn_typhoon_standard": "Herbsttaifun",
    "front_autumn_typhoon_post_apoc": "Schwarzregen-Zyklon",
    "front_autumn_typhoon_cyberpunk": "Chrom-Säuretaifun",
    "front_autumn_typhoon_dark_fantasy": "Schreckensflut-Front",
    "front_autumn_typhoon_sci_fi": "Orbitale Zyklonfront",
    "front_autumn_mist_bank_standard": "Herbstnebelbank",
    "front_autumn_mist_bank_post_apoc": "Schwefelsumpf-Front",
    "front_autumn_mist_bank_cyberpunk": "Neonsmog-Inversion",
    "front_autumn_mist_bank_dark_fantasy": "Grabnebel-Front",
    "front_autumn_mist_bank_sci_fi": "Kondensat-Schleierfront",
    "front_winter_cold_snap_standard": "Winterlicher Kälteeinbruch",
    "front_winter_cold_snap_post_apoc": "Nuklearfrost-Front",
    "front_winter_cold_snap_cyberpunk": "Kryo-Orkanfront",
    "front_winter_cold_snap_dark_fantasy": "Knochenkälte-Front",
    "front_winter_cold_snap_sci_fi": "Subzero-Kryofront",
    "front_winter_whiteout_drift_standard": "Tiefe Winterkälte",
    "front_winter_whiteout_drift_post_apoc": "Ascheschnee-Drift",
    "front_winter_whiteout_drift_cyberpunk": "Chemiegraupel-Front",
    "front_winter_whiteout_drift_dark_fantasy": "Aschenfrost-Front",
    "front_winter_whiteout_drift_sci_fi": "Kryofrost-Front",
    "advisory_2d_metro": "Metro-Wetterhinweis: In zwei Tagen zieht {front} über die Region hinweg. Plane Außenwege und Schutzkleidung rechtzeitig ein.",
    "advisory_2d_student": "Campus-Wetterhinweis: In zwei Tagen wird {front} erwartet — denke für den Weg an einen Schirm oder passende Kleidung.",
    "advisory_1d_metro": "Metro-Wetterhinweis: Morgen erreicht {front} die Bezirke. Rechne draußen mit langsamerem Vorankommen und bereite Ausrüstung vor.",
    "advisory_1d_student": "Campus-Wetterhinweis: Morgen trifft {front} ein! Packe wetterfeste Kleidung für den Weg über den Campus ein.",
    "advisory_hud_2d": "{front} in zwei Tagen erwartet",
    "advisory_hud_1d": "{front} morgen erwartet",
    "severity_moderate": "Mäßige Front",
    "severity_severe": "Heftige Front",
    "travel_delay_badge": "Wetterverzögerung",
    "travel_delay_mitigated_badge": "Durch Ausrüstung gemildert",
}

CALENDAR_PASS_C2_LABELS = {
    "player_birthday_toast_title": "Alles Gute zum Geburtstag!",
    "shared_birthday_toast_note": "Gemeinsamer Geburtstag mit {names}!",
    "player_birthday_dm_1": "Alles Gute zum Geburtstag! Ich hoffe, du findest heute etwas Zeit zum Entspannen — sag Bescheid, wenn wir später feiern wollen.",
    "player_birthday_dm_2": "Die besten Wünsche zu deinem Geburtstag heute! Gönn dir zur Feier unbedingt etwas Süßes.",
    "player_birthday_dm_3": "Ich wollte sichergehen, zu den Ersten zu gehören, die dir zum Geburtstag gratulieren! Hab einen wunderbaren Tag.",
    "player_birthday_dm_romantic": "Alles Gute zum Geburtstag, Liebling. Wann immer du heute eine ruhige Minute hast, würde ich sie gern mit dir verbringen.",
    "player_birthday_dm_household": "Alles Gute zum Geburtstag! Wir denken heute alle an dich — schau zu Hause vorbei, wenn du Zeit hast.",
    "festival_callback_dm_last_year": "Ich denke immer noch an {festival} letztes Jahr — Lust, heute wieder ein paar schöne Erinnerungen zu sammeln?",
    "festival_callback_dm_prior_year": "Kaum zu glauben, dass {festival} seit Jahr {year} wieder da ist! Lass uns treffen, falls du heute frei hast.",
    "treat_fantasy_name": "Honig-Herd-Törtchen [Birthday Treat]",
    "treat_fantasy_desc": "Ein warmes, kostenloses Honig-Feigen-Gebäck aus dem Tavernenofen — aufs Haus zu deinem Geburtstag.",
    "treat_modern_name": "Handwerkliches Festtagsstück [Birthday Treat]",
    "treat_modern_desc": "Ein kostenloses Stück geschichteter Konditortorte mit Vanilleglasur zu deinem Geburtstag.",
    "treat_cyberpunk_name": "Synth-Beeren-Parfait [Birthday Treat]",
    "treat_cyberpunk_desc": "Ein kostenloses biolumineszentes Parfait, spendiert vom Theken-Barista zu deinem Geburtstag.",
    "treat_sci_fi_name": "Hydro-Nektar-Gebäck [Birthday Treat]",
    "treat_sci_fi_desc": "Eine kostenlose süße Stationsspezialität ohne Credit-Kosten zu deinem Geburtstag.",
    "treat_post_apoc_name": "Rations-Honigkuchen [Birthday Treat]",
    "treat_post_apoc_desc": "Ein seltenes kostenloses süßes Gebäck aus geborgenem Honig zu deinem Geburtstag.",
    "treat_steampunk_name": "Uhrwerk-Karamell-Éclair [Birthday Treat]",
    "treat_steampunk_desc": "Ein kostenloses Café-Gebäck mit fein gesponnenem Zucker zu deinem Geburtstag.",
    "gift_fantasy_name": "Bändchen-Andenkenbeutel",
    "gift_fantasy_desc": "Ein liebevoll genähtes Beutelchen mit duftenden Kräutern, gepressten Blüten und handgeschriebener Geburtstagskarte.",
    "gift_modern_name": "Verpacktes Erinnerungskästchen",
    "gift_modern_desc": "Ein sauber verpacktes kleines Geschenk mit einer herzlichen handgeschriebenen Geburtstagskarte unter dem Band.",
    "gift_cyberpunk_name": "Holo-Band-Geschenkkapsel",
    "gift_cyberpunk_desc": "Ein kompaktes mattes Etui mit schimmerndem Band und persönlicher Sprachnachricht zum Geburtstag.",
    "gift_sci_fi_name": "Chrono-Graviertes Token-Etui",
    "gift_sci_fi_desc": "Ein taschengroßes Andenken-Etui aus Metalllegierung mit eingraviertem Geburtstagsgruß.",
    "gift_post_apoc_name": "Verschnürte Andenkendose",
    "gift_post_apoc_desc": "Eine polierte Taschendose mit Kordel, gefüllt mit einer seltenen Süßigkeit und einem Geburtstagswunsch.",
    "gift_steampunk_name": "Filigranes Andenkenkästchen",
    "gift_steampunk_desc": "Ein kleines Messing-Filigrandöschen mit Samtband und einer Geburtstagskarte.",
    "op_classes_suspended": "Unterricht entfällt",
    "op_campus_open_visitors": "Campus für Besucher offen",
    "op_extended_hours_until": "Verlängerte Öffnung bis {time}",
    "op_storm_shelter_advisory": "Sturmschutz-Hinweis",
    "op_weather_front": "Wetterfront: {front}",
    "op_festival_eve_prep": "Vorabend-Festvorbereitung",
    "op_morning_after_late_start": "Späterer Morgenbeginn",
    "op_seasonal_venue_pivot": "Winterliche Lokal-Umleitung",
    "op_sunset_curfew": "Dämmerungssperrstunde ({time})",
    "festival_dm_fallback": "Heute findet {festival} statt — ich hoffe, du kannst ein wenig davon genießen!",
    "npc_birthday_reminder_dm": "Kurze Erinnerung: Heute hat {name} Geburtstag, falls du vorbeischauen oder ein Geschenk mitbringen möchtest!",
    "npc_birthday_self_dm": "Hey, mir ist gerade aufgefallen, dass ich heute Geburtstag habe — sag Bescheid, falls du Zeit zum Treffen hast!",
    "birthday_dropby_visit_label": "Schaut mit einem Geburtstagsgeschenk vorbei",
    "winter_off_season_label": "Winter-Nebensaison",
    "winter_off_season_closed_badge": "Geschlossen (Winter-Nebensaison)",
    "winter_off_season_quiet_badge": "Nebensaison (Ruhig)",
    "winter_off_season_seaside_reason": "Strandbude geschlossen (Winter-Nebensaison)",
    "winter_off_season_pool_reason": "Schwimmbad geschlossen (Winter-Nebensaison)",
    "winter_off_season_quiet_reason": "Winter-Nebensaison (Ruhig)",
}

NPC_DRIVE_LABELS = {
    "wants_romance": "Sehnt sich nach Romantik",
    "lustful": "Lustvoll",
    "afterglow": "Nachglühen",
}

INTIMACY_STAGE_LABELS = {
    "soft_romance": "Zarte Romantik",
    "charged": "Geladene Spannung",
    "early_intimacy": "Frühe Intimität",
    "foreplay": "Vorspiel",
    "intercourse": "Geschlechtsverkehr",
    "aftercare": "Nachsorge",
}

INTIMATE_AXIS_LABELS = {
    "openness": {
        "modest": "Zurückhaltend — Hohe Schamgrenze; rein romantisch geprägt, bis tiefes Vertrauen im Privaten entsteht",
        "reserved": "Diskret — Schätzt den richtigen privaten Moment; taut natürlich auf, sobald gegenseitige Zuneigung wächst",
        "bold": "Kühn — Offen flirtend und ungehemmt in der Haltung, unabhängig von früherer Erfahrung",
        "shameless": "Schamlos — Keinerlei verbaler Filter bei Verlangen; unverblümt provokant und begierig",
    },
    "demeanor": {
        "witty": "Geistreich — Unbeschwertes Geplänkel, schnelle Lächeln und warmer Humor zwischen Berührungen",
        "tender": "Zärtlich — Sanftes Flüstern, bleibende Wärme und tiefe emotionale Nähe",
        "composed": "Gefasst — Ruhige, souveräne Beherrschung mit bedachter, tiefer Stimme",
        "ardent": "Inbrünstig — Atemlose, ausdrucksstarke Glut und ungezügelte Leidenschaft in der Stimme",
        "candid": "Unverblümt — Direkte, klare Ehrlichkeit, die Gefühle und Wünsche beim Namen nennt",
        "bashful": "Verschämt — Aufrichtige, leicht verlegene Pausen und liebenswerte Schüchternheit",
        "sultry": "Schwül — Langsame, rauchige Verführung mit schwerem Blick und magnetischer Ausstrahlung",
    },
    "dynamic": {
        "commanding": "Bestimmend — Ergreift körperlich die Initiative, übernimmt die Führung und gibt den Takt vor",
        "provocateur": "Provokant — Reizt Grenzen aus, schürt Spannung und testet, ob du mithalten kannst",
        "surrendering": "Hingebungsvoll — Sehnt sich danach, einem selbstsicheren Partner die Führung zu überlassen",
        "voracious": "Unersättlich — Unermüdlicher privater Hunger nach tiefer Ausdauer und wiederholter Nähe",
        "unhurried": "Gemächlich — Genießt langsamen, ungezwungenen Aufbau, anhaltende Zärtlichkeit und sanftes Tempo",
        "devoted": "Aufopfernd — Blüht im aufmerksamen Verwöhnen auf und stellt die Lust des Partners in den Mittelpunkt",
        "reciprocal": "Ausgewogen — Harmonisches Geben und Nehmen, das fließend zwischen Führen und Nachgeben wechselt",
    },
}

ACADEMIC_STRINGS = {
    "nav_academics": "Akademisches",
    "academic_main_badge": "Akademische Hauptquest",
    "academic_year_title": "Schuljahr",
    "slot_extra": "Voller Einsatz",
    "slot_attended": "Teilgenommen",
    "slot_daydream": "Geträumt",
    "slot_excused": "Entschuldigt",
    "slot_skipped": "Geschwänzt",
    "slot_waived": "Entfallen",
    "slot_pending": "Ausstehend",
    "load_error": "Schulakte konnte nicht geladen werden.",
    "loading": "Schulakte wird geladen...",
    "unavailable": "Schulakte ist für diese Sitzung nicht verfügbar.",
    "morning_slot": "Vormittagsunterricht",
    "afternoon_slot": "Nachmittagsunterricht",
    "exam_paper_n": "Prüfungsteil {number}",
    "year_n": "Jahr {year}",
    "term_n": "Trimester {term}",
    "school_break": "Schulferien",
    "exam_day_now": "Prüfungstag",
    "days_to_exam": "Prüfung in {days}T",
    "studied_today": "Heute gelernt",
    "not_studied_today": "Heute nicht gelernt",
    "excused_passes": "Entschuldigungen: {count}",
    "att_on_time": "Pünktlich",
    "att_late": "Verspätet",
    "att_excused": "Entschuldigt",
    "att_skipped": "Geschwänzt",
    "timetable_heading": "Heutiger Stundenplan",
    "exam_schedule_badge": "Prüfungsplan",
    "terms_heading": "Schulabschnitte",
    "term_short": "T{term}",
    "active_arc": "Aktiver Semester-Bogen",
    "campus_scars": "Campus-Narben",
    "past_years": "Zeugnisse früherer Jahre",
    "leaderboard_heading": "Klassen-Bestenliste",
    "student_count": "{count} Schüler",
    "rank_up": "Aufgestiegen",
    "rank_down": "Abgestiegen",
    "rank_steady": "Unverändert",
    "you": "Du",
    "status_suspended": "Suspendiert",
    "scar_status_active": "Aktiv",
    "student_fallback": "Schüler",
    "snow_closure_notice": "Schneefrei — Der Campusverkehr liegt im Schnee lahm und der heutige Unterricht entfällt.",
    "peerpulse_rank_one": "Bewegung in der Rangliste: {who} ist gerade auf Platz #1 der Klasse geklettert! Die halbe Klasse will sich die Notizen leihen.",
    "peerpulse_bottom_three": "Harte Woche am Schwarzen Brett — es heißt, {who} ist unter die letzten drei der Klasse abgerutscht. Zeit für eine Lernsession in der Bibliothek.",
    "peerpulse_report_card": "Die Zeugnisse für Trimester {term}{grade_note} hängen offiziell aus — vor der Klassentafel drängen sich bereits alle.",
    "peerpulse_snow_closure": "Heftiger Schneefall über Nacht hat den Nahverkehr lahmgelegt — der Unterricht fällt heute schneebedingt aus!",
    "peerpulse_scar_early_curfew": "Die Tore schließen unter der neuen Ausgangssperre punkt 17:00 Uhr — alle eilen hinaus, bevor die Patrouillen starten.",
    "peerpulse_scar_condemned_wing": "Am gesperrten Gebäudeflügel hängen heute Vorhängeschlösser und gelbes Absperrband. Niemand weiß genau, was die Schließung erzwungen hat.",
    "peerpulse_scar_club_lockout": "Alle Klubräume bleiben nach den Vorfällen dieses Semesters auf unbestimmte Zeit geschlossen — die Klubleitungen suchen händeringend nach Ausweichorten.",
    "peerpulse_scar_conduct_crackdown": "Die Lehrerschaft führt diese Woche strenge Disziplinarkontrollen durch — null Toleranz für Zuspätkommen oder Schwänzen.",
}

SCHOOL_BANNER_STRINGS = {
    "someone": "Jemand",
    "conflict_warning": "Überschneidet sich mit {name} um {time}",
    "study_button": "Für Trimester lernen ({minutes}m)",
    "study_header": "Selbststudium",
    "paper_morning": "Vormittags-Kernprüfung",
    "paper_afternoon": "Nachmittags-Praxisprüfung",
    "exam_focus": "Fokus",
    "exam_steady": "Ruhig",
    "exam_gamble": "Risiko",
    "paper_n": "Prüfungsteil {number}",
    "final_exam": "Abschlussprüfung",
    "late_penalty": "Verspätet (-1 Pkt.)",
    "on_time": "Pünktlich",
    "minutes_left": "Noch {minutes}m",
    "off_campus_rush": "Außerhalb des Campus — Schnell zum Campus",
    "extra_effort": "Voller Einsatz",
    "regular_effort": "Normaler Einsatz",
    "daydream": "Tagträumen",
    "period_n": "Stunde {slot}",
    "conduct_crackdown": "Strenge Disziplinarkontrolle",
    "excused_pass": "Entschuldigungspass nutzen",
}

SOCIAL_OVERHAUL_LABELS = {
    "traits": {
        "outgoing": "Kontaktfreudig",
        "reserved": "Zurückhaltend",
        "easygoing": "Unkompliziert",
    },
    "hobbies": {
        "reading": "Lesen",
        "sketching_art": "Skizzieren & Kunst",
        "music_performance": "Musik & Auftritte",
        "athletics_sparring": "Sport & Sparring",
        "cooking_baking": "Kochen & Backen",
        "tinkering_crafts": "Tüfteln & Handwerk",
        "gaming_arcades": "Gaming & Arcade",
        "stargazing_outdoors": "Sternegucken & Natur",
        "alchemy_brewing": "Alchemie & Braukunst",
        "coding_netrunning": "Coden & Netrunning",
        "research_mysteries": "Rätsel erforschen",
        "cafe_hopping": "Café-Touren",
        "meditation_shrine": "Meditation & Schreinbesuche",
        "street_exploration": "Stadtstreifzüge",
    },
    "topics": {
        "books_lore": "Bücher, Geschichte & Überlieferung",
        "food_drink": "Essen, Kochen & Getränke",
        "art_music": "Kunst, Musik & Auftritte",
        "sports_training": "Sport, Fitness & Sparring",
        "craft_tech_magic": "Handwerk, Technik & Arkantheorie",
        "games_hobbies": "Spiele, Rätsel & Zeitvertreib",
        "local_gossip": "Lokaler Klatsch & Neuigkeiten",
        "mysteries_rumors": "Geheimnisse, Rätsel & seltsame Gerüchte",
        "nature_travel": "Natur, Himmel & Reisen",
        "philosophy_duty": "Ambitionen, Pflicht & Ideale",
        "romance_relationships": "Romantik, Schwärmereien & Beziehungen",
        "rules_politics": "Regeln, Autorität & Lokalpolitik",
        "urban_legends_folklore": "Urbane Legenden & Folklore",
        "anomalies_occult": "Anomalien & Okkultismus",
        "spirit_folklore_creatures": "Geisterhöfe & Sagengeschöpfe",
    },
    "topic_context_fantasy": {
        "anomalies_occult": "Arkane Wesen & Paktkunde",
    },
    "weather_groups": {
        "sunny_clear": "Sonnig & klarer Himmel",
        "breeze_mild": "Mild & leicht windig",
        "fog_overcast": "Nebel & bedeckter Himmel",
        "rain_storms": "Regen & Gewitter",
        "snow_cold": "Schnee & klirrende Kälte",
    },
    "social_categories": {
        "friendly": "Freundlich",
        "funny": "Lustig",
        "deep": "Tiefgründig",
        "flirty": "Flirtend",
        "lewd": "Anzüglich",
        "bold": "Gewagt",
        "quest": "Quest",
        "utility": "Nutzen",
        "exit": "Beenden",
    },
    "energy_bands": {
        "lively": "Lebhaft",
        "engaged": "Aufgeschlossen",
        "winding_down": "Lässt nach",
        "drained": "Erschöpft",
    },
    "vibe_tiers": {
        "clicking": "Beste Chemie",
        "warm": "Warmherzig",
        "casual": "Locker",
        "awkward": "Unangenehm",
    },
    "pills": {
        "hobby_unlocked": "Hobby entdeckt",
        "liked_topic_unlocked": "Lieblingsthema entdeckt",
        "disliked_topic_unlocked": "Ungemochtes Thema entdeckt",
        "seasonal_taste_unlocked": "Saisonale Vorliebe entdeckt",
        "second_wind": "Zweiter Atem",
        "milestone_gate_close_friend": "Bereit für den nächsten Schritt",
        "milestone_gate_confidant": "Tiefste Bindung wartet",
        "extended_stay_energy_depleted": "Verlängerte Zeit vorbei",
    },
    "settings": {
        "show_social_meter": "Sozialenergie-Leiste & Bleibe-Timer anzeigen",
        "show_social_meter_desc": "Zeigt die visuelle Sozialenergie-Leiste und den Countdown für geliehene Zeit in Gesprächen an",
    },
}

COMBAT_CLASSIFIER_KEYWORDS = {
    "quick": (
        "schnell", "rasch", "blitz", "stich", "flink", "stoß", "kurzer",
        "zustoßen", "leichter schlag",
    ),
    "defend": (
        "hinter", "ducken", "ducke", "schutz", "deckung", "abwehr", "abwehren",
        "parier", "blocken", "blocke", "schild", "ausweich", "versteck",
        "verteidig", "in deckung",
    ),
    "heavy": (
        "wuchtig", "schwer", "schmetter", "niederschmetter", "überkopf",
        "hieb", "zerschmetter", "stürm", "voller wucht", "brutal",
    ),
    "flee": (
        "fliehen", "fliehe", "flucht", "rückzug", "weglaufen", "laufe weg",
        "entkommen", "zurückziehen", "absetzen",
    ),
    "magic": (
        "wirke", "zauber", "zaubere", "spruch", "magie", "feuerblitz",
        "schattenblitz", "eissplitter", "heilung", "fluch",
        "schnellzauber", "kurzzauber", "sofortzauber", "blitzzauber",
        "überladen", "überladung", "überzauber", "verstärkt wirken",
        "gedankenstich", "strahlenfunken", "giftpfeil",
    ),
    "parley": (
        "verhandel", "rede", "beruhig", "aufgeb", "überred", "waffenstillstand",
        "spotten", "ablenken", "besänftig",
    ),
    "item": (
        "benutze", "nutze", "trinke", "werfe", "auftragen", "verband",
        "trank", "elixier", "flasche", "granate",
    ),
}

COMBAT_BRIDGE_LABELS = {
    "mod.weather_active": "Wetter",
    "mod.wet": "Durchnässt",
    "mod.study_fatigue": "Lernmüdigkeit",
    "mod.mental_burnout": "Mentale Erschöpfung",
    "mod.refreshed_mind": "Erfrischter Geist",
    "mod.ambush": "Hinterhalt-Überraschung",
    "mod.combat_vanished": "Verschwunden",
    "mod.hidden": "Verborgener Hinterhalt",
    "mod.cover": "Deckung",
    "mod.cover_light": "Leichte Deckung",
    "mod.cover_heavy": "Schwere Deckung",
    "mod.prone": "Liegend",
    "mod.restrained": "Gefesselt",
    "mod.low_light": "Schwaches Licht",
    "mod.acoustic_alert": "Akustik-Alarm",
    "mod.brace_take_cover": "Deckung hinter {prop} suchen",
    "mod.break_free": "Befreien",
    "mod.synergy_followup": "Vertraute Synergie",
    "mod.guardian_intercept": "Wächter-Eingriff",
    "mod.morale_parley": "Moralischer Druck",
    "mod.composure_buffer": "Kampf-Nachruhe",
    "mod.tactical_intel": "Taktische Aufklärung",
    "mod.masked_identity": "Maskierte Identität",
    "mod.authority_standing": "Fraktionsautorität",
    "impact.camaraderie": "Kameradschaft der Gruppe (+{amount})",
    "impact.synergy_followup": "Vertrauter Synergie-Nachstoß",
    "impact.guardian_intercept": "Ergebener Wächter-Eingriff",
    "impact.hospital_checkin_dm": "Nachfrage aus dem Krankenhaus",
    "impact.composure_buffer": "Ruhepuffer nach dem Kampf",
    "impact.garment_wear": "Kleidungszustand & Fassung",
    "impact.acoustic_alert": "Akustischer Alarm ausgelöst",
    "impact.tactical_intel": "Taktische Ermittlungsdaten",
    "impact.witness_rumor": "Kampfgerücht durch Zeugen",
    "impact.witness_crime": "Verbrechen durch Zeugen gemeldet",
    "impact.peerpulse_buzz": "PeerPulse-Kampfgespräch",
    "impact.threat_clock_up": "Bedrohungsuhr vorgerückt (+1)",
    "impact.threat_clock_down": "Bedrohungsuhr zurückgedreht (-1)",
    "impact.medical_excuse": "Schul-Attest eingereicht",
    "dm.hospital_checkin": "Hey — habe gehört, dass du nach dem Kampf evakuiert und in {location} versorgt wurdest. Ruh dich aus und sag Bescheid, wenn du wieder fit bist.",
    "peerpulse.combat_notable": "Gerüchte rund um {location}: Ein heftiges Gefecht ist gerade zu Ende gegangen und alle reden darüber.",
    "peerpulse.combat_extraction": "Anscheinend musste heute jemand nach einem harten Treffer eilig nach {location} gebracht werden — gute Besserung!",
}

QUALITY_LABELS_BY_GENRE = {
    "fantasy": {
        "gear": {"crude": "Grob", "standard": "Standard", "fine": "Fein geschmiedet", "masterwork": "Meisterwerk"},
        "clothing": {"crude": "Hausgesponnen", "standard": "Standard", "fine": "Maßgeschneidert", "masterwork": "Königliche Robe"},
    },
    "modern": {
        "gear": {"crude": "Überschussware", "standard": "Werksausgabe", "fine": "Match-Qualität", "masterwork": "Sonderanfertigung"},
        "clothing": {"crude": "Secondhand", "standard": "Alltag", "fine": "Boutique", "masterwork": "Kunsthandwerk"},
    },
    "high_school": {
        "gear": {"crude": "Überschussware", "standard": "Werksausgabe", "fine": "Match-Qualität", "masterwork": "Sonderanfertigung"},
        "clothing": {"crude": "Secondhand", "standard": "Alltag", "fine": "Boutique", "masterwork": "Kunsthandwerk"},
        "props": {"crude": "Günstig", "standard": "Alltag", "fine": "Premium", "masterwork": "Kunsthandwerk"},
    },
    "sci_fi": {
        "gear": {"crude": "Schrottbau", "standard": "Militärstandard", "fine": "Kalibriert", "masterwork": "Apex-Prototyp"},
        "clothing": {"crude": "Straßenware", "standard": "Standardschnitt", "fine": "Designer-Linie", "masterwork": "Signature Couture"},
    },
    "steampunk": {
        "gear": {"crude": "Rohguss", "standard": "Werkstattware", "fine": "Uhrwerk-präzise", "masterwork": "Großkonstrukteur"},
        "clothing": {"crude": "Schlichtgewebe", "standard": "Kurzwarenladen", "fine": "Maßgefertigt", "masterwork": "Salon-Couture"},
    },
    "nuclear_post_apocalypse": {
        "gear": {"crude": "Behelfsmäßig", "standard": "Geborgen", "fine": "Verstärkt", "masterwork": "Vorkriegs-Neuzustand"},
        "clothing": {"crude": "Geflickt", "standard": "Geplündert", "fine": "Ausgebessert", "masterwork": "Bunker-Erbstück"},
    },
}

ENCHANTMENT_LABELS_BY_GENRE = {
    "fantasy": {
        "none": "Unverzaubert",
        "minor": "Geringe Verzauberung",
        "major": "Große Verzauberung",
        "mythic": "Mythisches Relikt",
    },
    "steampunk": {
        "none": "Uninfundiert",
        "minor": "Ätherberührt",
        "major": "Ätherinfundiert",
        "mythic": "Ätherisches Meisterwerk",
    },
    "anomalous": {
        "none": "Profan",
        "minor": "Grad III — Latent",
        "major": "Grad II — Resonant",
        "mythic": "Grad I — Souverän",
    },
    "non_magic": {
        "none": "Profan",
        "minor": "Profan",
        "major": "Profan",
        "mythic": "Profan",
    },
}

WEAPON_ARCHETYPE_LABELS = {
    "arming_sword": "Einhandschwert",
    "bastard_sword": "Bastardschwert",
    "pollaxe": "Mordaxt",
}

EQUIPMENT_UI_LABELS = {
    "stance_versatile_braced": "Beidhändiger Stützgriff",
    "projectile_base": "Projektil-Basis",
    "noise": "Lärm",
    "concealment": "Tarnung",
    "thermal_insulated": "Isoliert",
    "thermal_breathable": "Atmungsaktiv",
    "thermal_rainproof": "Regendicht",
    "thermal_hazard_seal": "Gefahrstoffdicht",
    "visibility_concealable": "Verdeckt tragbar",
    "visibility_overt_light": "Offen (Leicht)",
    "visibility_overt_heavy": "Offen (Schwer)",
    "melee_power": "Nahkampfkraft",
    "ranged_power": "Fernkampfkraft",
    "melee_mult": "Nahkampf-Multiplikator",
    "style": "Stil",
    "carry_bonus": "Tragebonus",
    "study_focus": "Lernfokus",
    "purified_relic": "Geläutertes Relikt",
    "cursed_relic": "Verfluchtes Relikt",
    "signature_passive": "Signatur-Passiv",
    "anomalous_passives": "Anomale Passive",
    "granted_spell": "Gewährter Zauber",
    "mod_slots": "Mods {used}/{max}",
    "installed_mods": "Eingebaute Mods",
    "grouped_wards": "Gruppierte Schutzeffekte",
    "elemental_resistances": "Elementarresistenzen",
    "wards_passives_title": "Schutz, Resistenzen & Passiva",
    "grouped_wards_label": "Gruppierte Schutzeffekte",
    "elemental_resistances_label": "Elementarresistenzen",
    "regen_label": "Regeneration",
    "status_resistances_label": "Statusresistenzen",
    "active_passives_label": "Aktive Ausrüstungspassiva",
    "cursed_warnings_label": "Warnungen vor verfluchten Relikten",
    "no_wards_or_passives": "Keine aktiven Schutzzauber, Resistenzen oder Ausrüstungspassiva.",
    "buildcraft_stats_label": "Buildcraft-Kampfwerte",
}

WORKSHOP_UI_LABELS = {
    "tab": "Werkstatt",
    "title": "Handwerkswerkstatt",
    "subtitle": "Veredle Handwerkskunst, stimme Verzauberungen ab oder läutere Flüche.",
    "all_eligible": "Alle Geeigneten",
    "equipped": "Ausgerüstet",
    "backpack": "Rucksack",
    "upgrade_quality": "Qualität verbessern",
    "upgrade_enchantment": "Verzauberung verbessern",
    "reattune": "Neu abstimmen",
    "reforge_affix": "Affix umschmieden",
    "switch_passive": "Passiv wechseln",
    "cleanse_curse": "Fluch läutern",
    "rename": "Umbenennen",
    "theme_fire": "Feuer",
    "theme_ice": "Eis",
    "theme_shock": "Schock",
    "theme_poison": "Gift",
    "theme_holy": "Heilig",
    "theme_dark": "Dunkel",
    "theme_earth": "Erde",
    "theme_water": "Wasser",
    "theme_wind": "Wind",
    "theme_arcane": "Arkan",
    "theme_defense": "Verteidigung",
    "theme_agility": "Gewandtheit",
    "theme_electric": "Elektrik",
    "theme_bio": "Bio",
    "theme_aether": "Äther",
    "theme_physical": "Physisch",
    "before": "Vorher",
    "after": "Nachher",
    "cost": "Kosten",
    "discount": "Rabatt",
    "apply": "Anwenden",
    "capped": "Standort-Limit",
    "max_reached": "Maximum erreicht",
    "locked": "Gesperrt",
    "empty": "Keine geeignete Ausrüstung im Inventar.",
    "no_themes": "Keine Verzauberungsthemen verfügbar.",
    "rename_placeholder": "Eigenen Namen eingeben...",
    "rename_save": "Namen speichern",
    "rename_unlocked_hint": "Umbenennen ab Meisterwerk (Q4) oder Mythisch (E3) freigeschaltet.",
    "magic_disabled_note": "Magische Verstärkungen sind in diesem Szenario deaktiviert.",
    "confirm_failed": "Werkstatt-Verbesserung fehlgeschlagen.",
    "success": "Werkstatt-Verbesserung angewendet!",
    "curse_cleansed": "Fluch geläutert!",
    "pact_bound_locked": "Paktgebundene Gegenstände können in einer Werkstatt nicht verändert werden.",
    "quest_locked": "Quest-gebundene Gegenstände können in einer Werkstatt nicht verändert werden.",
    "relic_locked": "Kanonische Folklore-Relikte sperren Element und Verzauberungsstufe.",
    "phone_disabled": "Werkstätten sind nur persönlich an physischen Orten verfügbar.",
    "closed_venue": "Die Werkstatt ist außerhalb der Öffnungszeiten geschlossen.",
    "theme_psychic": "Psychisch",
    "install_mod": "Mod einbauen",
    "remove_mod": "Mod entfernen",
    "mods_will_be_stripped": "Beim Erwecken werden eingebaute Mods entfernt und 50 % der bezahlten Mod-Kosten angerechnet.",
    "mod_refund_exceeds_fee": "Die Mod-Gutschrift übersteigt die Gebühr; die Verbesserungskosten werden auf 0 begrenzt.",
    "legacy_affixes_will_reroll": "Ältere Verzauberungsaffixe werden beim Neuabstimmen sauber neu ausgewürfelt.",
    "mods_title": "Mods & Aufsätze",
    "mod_slots": "Mods {used}/{max}",
    "no_mods_installed": "Keine Mods eingebaut.",
    "no_compatible_mods": "Keine kompatiblen Mods verfügbar.",
    "mod_refund_preview": "Erstattung: +{amount}",
    "mod_group_occupied": "Montagegruppe belegt",
    "conversion_mod_conflict": "Nur ein Elementarwandlungs-Mod erlaubt",
    "added_affixes": "Hinzugefügte Affixe",
    "removed_affixes": "Entfernte Affixe",
    "signature_passive_preview": "Vorschau Signatur-Passiv",
    "mod_installed": "Mod eingebaut!",
    "mod_removed": "Mod entfernt!",
    "choose_affix": "Affix wählen",
    "choose_passive": "Passiv-Zweig wählen",
    "replace_affix": "Zu ersetzendes Affix",
    "passive_switched": "Signatur-Passiv gewechselt!",
    "affix_reforged": "Affix umgeschmiedet!",
    "current_branch": "Aktueller Zweig",
    "branch_a": "Zweig A",
    "branch_b": "Zweig B",
    "coexists_note": "Mods und Verzauberungen koexistieren auf diesem Gegenstand (max. 1 Elementarwandlungsquelle).",
    "legacy_reforge_hint": "Stimme diesen älteren Gegenstand einmal neu ab, um seine Affixe zum Umschmieden zu migrieren",
}

ELEMENT_LABELS = {
    "physical": "Physisch",
    "ballistic": "Ballistisch",
    "explosive": "Explosiv",
    "energy": "Energie",
    "fire": "Feuer",
    "water": "Wasser",
    "wind": "Wind",
    "earth": "Erde",
    "ice": "Eis",
    "electric": "Elektrik",
    "bio": "Bio",
    "arcane": "Arkan",
    "holy": "Heilig",
    "dark": "Dunkel",
    "psychic": "Psychisch",
    "lightning": "Blitz",
    "arc_emp": "Lichtbogen / EMP",
    "poison": "Gift",
    "toxin": "Toxin",
    "aether": "Äther",
    "cognito": "Kognito",
    "neural": "Neural",
    "frost": "Frost",
    "cryo": "Kryo",
}

SCANDAL_STRINGS = {
    "scandal_kin_exposed": "{witness} hat {player} und {partner} an {location} viel zu vertraut erwischt — alle sind schockiert, dass Geschwister diese Grenze überschreiten!",
    "scandal_authority_exposed": "Es spricht sich rasend schnell herum: {witness} hat {player} an {location} bei einer ungebührlichen Affäre mit {partner} ertappt. Die Führung ist außer sich.",
    "scandal_rival_exposed": "Verratsgerüchte kochen hoch, nachdem {witness} {player} an {location} heimlich mit {partner} gesehen hat — rivalisierende Fraktionen sprechen von Verrat!",
    "scandal_infidelity_exposed": "Großer Skandal: {witness} hat {player} an {location} hinter dem Rücken des eigenen Partners heimlich mit {partner} erwischt!",
    "hush_secret_label": "{witness} wegen dir und {partner} zum Schweigen bringen (Geheimhaltung schwören)",
}

GROUPED_WARD_LABELS = {
    "thermal_ward": "Thermoschutz",
    "storm_ward": "Sturmschutz",
    "terra_ward": "Erdschutz",
    "hazard_ward": "Gefahrenschutz",
    "astral_ward": "Astralschutz",
}

AFFIX_LABELS = {
    "atk_pct": "ANG %",
    "matk_pct": "MANG %",
    "acc": "Präzision",
    "macc": "Zauberpräzision",
    "crit": "Krit-Chance",
    "crit_damage": "Krit-Schaden",
    "execute_bonus": "Hinrichtungsbonus",
    "bleed_chance": "Blutungschance",
    "first_strike_crit": "Erstschlag-Krit",
    "spell_crit_bonus": "Zauber-Krit",
    "fire_convert": "Feuerwandlung",
    "water_convert": "Wasserwandlung",
    "wind_convert": "Windwandlung",
    "earth_convert": "Erdwandlung",
    "ice_convert": "Eiswandlung",
    "electric_convert": "Elektrowandlung",
    "bio_convert": "Biowandlung",
    "arcane_convert": "Arkanwandlung",
    "holy_convert": "Heiligwandlung",
    "dark_convert": "Dunkelwandlung",
    "psychic_convert": "Psychowandlung",
    "armor_penetration": "Rüstungsdurchdringung",
    "poise_shred": "Haltungsbruch",
    "lifesteal": "Lebensraub",
    "ambush_bonus": "Hinterhalt-Bonus",
    "elemental_amp": "Elementarverstärkung",
    "init_mod": "Initiative",
    "stun_res": "Betäubungsresistenz",
    "knockdown_res": "Niederwurfsresistenz",
    "hazard_res": "Gefahrenresistenz",
    "dt_bonus": "Physische SW",
    "magic_dt": "Magische SW",
    "eva": "Ausweichen",
    "block_chance": "Blockchance",
    "counter_thorns": "Dornen-Konter",
    "riposte_chance": "Riposte-Chance",
    "guard_bonus": "Deckungsbonus",
    "status_duration": "Statuseffekt-Dauer",
    "thermal_ward": "Thermoschutz",
    "storm_ward": "Sturmschutz",
    "terra_ward": "Erdschutz",
    "hazard_ward": "Gefahrenschutz",
    "astral_ward": "Astralschutz",
    "physical_res": "Physische Resistenz",
    "omni_res": "Allresistenz",
    "max_hp": "Max. LP",
    "max_mp": "Max. MP",
    "hp_regen": "LP-Regeneration",
    "mp_regen": "MP-Regeneration",
    "mp_on_hit": "MP bei Treffer",
    "hp_on_kill": "LP bei Tötung",
    "mp_on_kill": "MP bei Tötung",
    "stealth": "Schleichen",
    "thermal_comfort": "Wärmekomfort",
    "cha": "Charisma",
    "per": "Wahrnehmung",
    "carry_bonus": "Tragekapazität",
}

MOD_LABELS = {
    "sound_suppressor": "Schalldämpfer",
    "recoil_compensator": "Rückstoßkompensator",
    "rifled_accelerator": "Choke / Drallbeschleuniger",
    "reflex_sight": "Reflexvisier",
    "precision_scope": "Smart- / Präzisionszielfernrohr",
    "thermal_targeter": "Thermozielerfassung",
    "angled_foregrip": "Angewinkelter Vordergriff",
    "stabilizer_bipod": "Zweibein / Stabilisatorstütze",
    "underbarrel_shock_mount": "Unterlauf-Schockmodul",
    "match_grade_receiver": "AP- / Match-Gehäuse",
    "hair_trigger_cycling": "Haarabzug / Schnellzyklus",
    "arc_capacitor_core": "Lichtbogen- / Plasmakondensatorkern",
    "serrated_edge": "Gezahnte / Mikrogeschliffene Klinge",
    "weighted_tungsten_core": "Beschwerter Wolframkern",
    "monomolecular_arc_edge": "Monomolekular- / Lichtbogenklinge",
    "ergonomic_tac_wrap": "Ergonomisches Taktikband",
    "counterweighted_pommel": "Ausgewuchteter Knauf",
    "matte_stealth_finish": "Matte Tarnbeschichtung",
    "bio_edge_treat": "Ätzende / Bio-Klingenbehandlung",
    "ballistic_weave_layer": "Ballistische Gewebeschicht",
    "level_iv_ceramic_insert": "Stufe-IV-Keramikeinlage",
    "anti_puncture_mesh": "Durchstichschutz-Geflecht",
    "ablative_energy_plating": "Ablative Energiepanzerung",
    "thermal_insulation_lining": "Wärmedämmendes Innenfutter",
    "nbc_bio_hazard_seal": "ABC- / Biogefahrendichtung",
    "acoustic_dampening_mesh": "Schalldämpfendes Gewebe",
    "faraday_surge_lining": "Faraday-Schutzfutter",
    "servo_assist_frame": "Servo-Unterstützungsrahmen",
    "biometric_auto_injector": "Biometrischer Auto-Injektor",
    "active_camo_shroud": "Aktiver Tarnschleier",
    "tactical_hud_visor": "Taktisches HUD-Visier",
    "reinforced_breacher_boss": "Verstärkter Brecher-Schildbuckel",
    "flash_hider_shroud": "Mündungsfeuerdämpfer",
    "heavy_muzzle_brake": "Schwere Mündungsbremse",
    "bureau_telemetry_optic": "Büro-Telemetrievisier",
    "brass_vernier_sight": "Messing-Noniusvisier",
    "tactical_laser_module": "Taktisches Lasermodul",
    "bayonet_lug_rig": "Bajonetthalterung",
    "overpressure_chamber": "Überdruckkammer",
    "clockwork_autoloader": "Uhrwerk-Autolader",
    "prismatic_focus_lens": "Prismatische Fokuslinse",
    "cryo_heatsink_shroud": "Kryo-Kühlkörpermantel",
    "overcharge_flux_coil": "Überladungs-Flussspule",
    "cryo_phase_cell": "Kryo-Phasenzelle",
    "thermal_plasma_core": "Thermischer Plasmakern",
    "magnetic_recoil_gyro": "Magnetischer Rückstoßkreisel",
    "composite_recurve_limbs": "Komposit-Recurve-Wurfarme",
    "heavy_winch_drawstring": "Schwere Windensehne",
    "string_silencer_whiskers": "Sehnendämpfer",
    "tension_cam_pulley": "Spannungs-Cam-Rolle",
    "serrated_broadhead_rig": "Gezackter Jagdspitzensatz",
    "weighted_balance_flutes": "Gewichtete Ausgleichsrillen",
    "clockwork_bolt_feeder": "Uhrwerk-Bolzenzuführung",
    "aether_condenser_ring": "Äther-Kondensatorring",
    "voltaic_amplifier_coil": "Voltaische Verstärkerspule",
    "chronometer_focus_array": "Chronometer-Fokusmatrix",
    "insulated_brass_grip": "Isolierter Messinggriff",
    "fullered_executioner_edge": "Hohlgeschliffene Henkersklinge",
    "vibro_oscillator_core": "Vibro-Oszillatorkern",
    "kinetic_siphon_hilt": "Kinetischer Siphon-Griff",
    "blood_grooved_wrap": "Blutrillen-Griffband",
    "thermite_edge_filament": "Thermit-Klingenfilament",
    "hume_etched_ward_polish": "Hume-geätzte Schutzpolitur",
    "duelist_knuckle_guard": "Duellanten-Knöchelschutz",
    "spiked_parry_crossguard": "Stachelige Parierstange",
    "brass_gyro_counterguard": "Messing-Kreiselparierschutz",
    "reactive_thorn_studs": "Reaktive Dornenbeschläge",
    "riveted_boiler_plate": "Genietete Kesselplatte",
    "hume_baffle_laminate": "Hume-Dämmlaminat",
    "kinetic_gel_padding": "Kinetische Gel-Polsterung",
    "aetheric_silk_underweave": "Ätherseiden-Untergewebe",
    "coolant_mesh_liner": "Kühlmittel-Netzfutter",
    "adrenal_kill_stim": "Adrenalin-Tötungsstim",
    "aether_capacitor_pack": "Äther-Kondensatorpaket",
    "auto_polarizing_visor": "Selbstpolarisierendes Visier",
    "rebreather_scrubber_pod": "Atemfilter-Kartusche",
    "magnetic_grip_actuators": "Magnetische Greifaktuatoren",
    "weighted_knuckle_inserts": "Beschwerte Knöcheleinlagen",
    "pneumatic_stride_dampeners": "Pneumatische Schrittdämpfer",
    "mag_lock_anchor_soles": "Mag-Lock-Ankersohlen",
    "shock_bulwark_emitter": "Schock-Bollwerk-Emitter",
}

MOUNT_GROUP_LABELS = {
    "muzzle": "Mündung",
    "optic": "Optik",
    "underbarrel": "Unterlauf",
    "internals": "Innenleben",
    "emitter": "Emitter",
    "limbs_string": "Wurfarme & Sehne",
    "edge_core": "Klinge & Kern",
    "grip": "Griff",
    "coating": "Beschichtung",
    "guard_hilt": "Parierstange & Griff",
    "plating": "Panzerung",
    "lining": "Innenfutter",
    "system": "System",
}

REACTION_LABELS = {
    "conductive_surge": "Leitender Stromstoß",
    "flash_freeze": "Schockfrost",
    "steam_burst": "Dampfstoß",
    "volatile_ignite": "Flüchtige Entzündung",
    "shatter": "Zersplittern",
}

COMBAT_CAST_MODE_KEYWORDS = {
    "snap": ("schnellzauber", "kurzzauber", "sofortzauber", "blitzzauber", "schnellimpuls"),
    "standard": ("standardzauber", "standardtempo"),
    "overcast": ("überladen", "überladung", "überzauber", "verstärkt wirken", "overdrive"),
}

ARCANE_ART_LABELS = {
    "conduit": "Leitung",
    "bastion": "Bastion",
    "bane": "Fluch",
    "noetics": "Noetik",
    "calling": "Beschwörung",
    "flux": "Flux",
    "aetherics": "Ätherik",
    "stabilizer": "Stabilisator",
    "corrosive": "Korrosion",
    "mesmerics": "Mesmerik",
    "automata": "Automata",
    "chrono_steam": "Chrono-Dampf",
    "overload": "Überlast",
    "firewall": "Firewall",
    "malware": "Malware",
    "neural": "Neural",
    "proxies": "Proxies",
    "overclock": "Übertaktung",
}

METAMAGIC_RUNE_LABELS = {
    "vampiric": "Vampirberührung",
    "sundering": "Rüstungsbruch",
    "empowered": "Ermächtigt",
    "quickened": "Beschleunigt",
    "twinned": "Verdoppelt",
    "cleansing": "Läuternd",
    "lingering": "Nachwirkend",
    "warded": "Geschützt",
    "decoy": "Spiegelphantom",
    "catalytic": "Katalytisch",
    "seeking": "Zielsuchend",
}

CAST_MODE_LABELS = {
    "snap": "Schnell",
    "standard": "Standard",
    "overcast": "Überladen",
    "quick_pulse": "Schnellimpuls",
    "overdrive": "Übersteuerung",
    "cast_mode_label": "Zaubermodus",
    "resonance_tempo_label": "Resonanztempo",
    "locked_standard": "Auf Standard gesperrt",
}

OOC_MAGIC_MESSAGES = {
    "not_found": "Zauberdefinition nicht gefunden.",
    "not_learned": "Du hast diesen Zauber nicht erlernt.",
    "ultimate_combat_only": "Signatur-Ultimates erfordern Kampfresonanz und können nicht außerhalb des Kampfes gewirkt werden.",
    "pact_combat_only": "Entitätspakt-Anrufungen sind auf aktive Kampfbegegnungen beschränkt.",
    "basic_combat_only": "Basis-Resonanzschläge sind reine Kampfaktionen.",
    "mp_full": "Deine MP-Reserven sind bereits vollständig gefüllt.",
    "meditation_cooldown": "Arkane Meditation erfordert Erholung vor erneutem Wirken.",
    "scan_already_active": "Resonanz-Scan ist bereits vorbereitet und aktiv.",
    "insufficient_mp": "Nicht genug MP, um diesen Zauber zu wirken.",
    "cast_success": "{spell} gewirkt.",
    "cast_blocked": "Kann derzeit nicht gewirkt werden.",
}

ANOMALOUS_MAGIC_LABELS = {
    "attr_holy": "Geweiht",
    "attr_dark": "Abgründig",
    "attr_psychic": "Kognitiv",
    "break_holy": "Geweihte Läuterung",
    "break_dark": "Abgrund-Finsternis",
    "break_psychic": "Kognitiver Bruch",
    "keystone_holy": "Großes Exorzismus-Siegel",
    "keystone_dark": "Schattenhunger",
    "keystone_psychic": "Kognitiver Kollaps",
    "medium_ordnance_imbued": "Geladen [{turns}R]",
    "medium_somatic_overdrive": "Übersteuerung [{turns}R]",
    "medium_resonance_focus": "Fokus [{stacks}/3]",
    "medium_resonance_scan_active": "Resonanz-Scan Aktiv",
    "scan_revealed": "Resonanz-Scan enthüllte verborgene Schwächen: {weaknesses}.",
    "scan_primed": "Resonanz-Scan für die nächste Anomalie-Begegnung vorbereitet.",
    "reattune_title": "Erweckungs-Neuabstimmung",
    "reattune_button": "Erweckung neu abstimmen",
    "reattune_confirm": "Neuabstimmung bestätigen",
    "reattune_success": "Erweckung neu abgestimmt auf {attribute}.",
    "boss_overcast_telegraph": "Angekündigte Überladung",
    "overcast_interrupted": "Überladung unterbrochen!",
}

CONSUMABLE_VERB_KEYWORDS = {
    "share": (
        "teile", "teilen", "anstoßen", "spendiere",
        "lade auf ein getränk ein", "essen teilen", "trinken teilen",
    ),
    "coat": (
        "bestreiche", "beschichte", "waffe einölen", "klinge vergiften",
        "klinge einreiben", "auftragen",
    ),
    "dose": (
        "mische heimlich", "untermischen", "verabreiche",
        "betäube", "kippe ins glas",
    ),
    "throw": (
        "wirf", "werfe", "schleudere", "zünde", "rauchbombe werfen",
    ),
    "eat_drink": (
        "iss", "esse", "essen", "trinke", "trinken", "nippe",
        "kaue", "beiße", "nasche", "speise", "schlucke", "exen",
    ),
    "use": ("benutze", "verwende", "nimm ein", "injiziere", "schlucke"),
}

CONSUMABLE_SLOT_LABELS = {
    "meal": "Mahlzeit",
    "drink": "Getränk",
    "elixir": "Elixier",
    "coating": "Beschichtung",
    "narrative": "Aura",
    "ooc_prep": "Außerhalb Kampf",
    "quick_belt": "Schnellgürtel",
}

CONSUMABLE_SUBROLE_LABELS = {
    "recovery": "Erholung",
    "hybrid_recovery": "Kombi-Erholung",
    "remedy": "Heilmittel",
    "offense": "Angriff",
    "defense": "Verteidigung",
    "mobility": "Beweglichkeit",
    "precision": "Präzision",
    "barrier": "Barriere",
    "sustain": "Regeneration",
    "ward": "Elementarschutz",
    "mental_ward": "Geistesschutz",
    "stealth": "Heimlichkeit",
    "coating": "Beschichtung",
    "weapon_coating": "Waffenbeschichtung",
    "aoe_damage": "Flächenschaden",
    "single_damage": "Einzelziel",
    "aoe_cc": "Störung",
    "stealth_escape": "Rauchflucht",
    "covert": "Verdeckt",
    "nsfw_narrative": "Intim",
    "vitality": "Deftige Mahlzeit",
    "morale": "Seelentröster",
    "agility": "Leichte Speise",
    "endurance": "Reiseproviant",
    "luxury": "Festmahl",
    "focus": "Wachmacher",
    "calm": "Kräuteraufguss",
    "refresh": "Erfrischung",
    "comfort": "Wärmendes Getränk",
    "alcohol": "Spirituosen",
    "ceremonial": "Zeremonielles Elixier",
}

CONSUMABLE_THERMAL_LABELS = {
    "warming": "Wärmend",
    "cooling": "Kühlend",
    "drying": "Trocknend",
}

CONSUMABLE_STATUS_LABELS = {
    "well_fed": "Gut genährt",
    "refreshed": "Erfrischt",
    "focused": "Fokussiert",
    "tipsy": "Angeheitert",
    "drunk": "Betrunken",
    "drowsy": "Schläfrig",
    "loosened": "Gelöste Zunge",
    "scent_masked": "Duftmaskiert",
    "pheromone_aura": "Pheromon-Aura",
    "relaxed_and_warm": "Entspannt & Warm",
    "aroused": "Erregt",
    "asleep": "Schlafend",
}

CONSUMABLE_FEEDBACK_TEMPLATES = {
    "combat_ooc_only": "Speisen und Getränke können nur außerhalb des Kampfes konsumiert werden.",
    "share_success": "{item} mit {target} geteilt.",
    "share_loved": "{item} mit {target} geteilt — hellauf begeistert!",
    "share_declined": "Du genießt {item}, während {target} höflich ablehnt.",
    "share_cap_reached": "{item} mit {target} geteilt (du fühlst dich erfrischt).",
    "slot_replaced": "{prev} durch {next} ersetzt.",
    "covert_dose_success": "{item} heimlich in {target}s Getränk gemischt.",
    "covert_dose_failed": "{target} hat dich beim Verabreichen von {item} erwischt!",
    "sobered_up": "Ernüchtert und die Sinne wieder geschärft.",
    "study_shield_absorbed": "{drink} hat dich vor Lernmüdigkeit geschützt.",
}

CORE_ATTRIBUTE_LABELS = {
    "core_attributes": "Kernattribute",
    "group_body": "Körper",
    "group_mind": "Geist",
    "group_fate": "Schicksal",
    "STR": "Stärke",
    "AGI": "Geschicklichkeit",
    "END": "Ausdauer",
    "INT": "Intelligenz",
    "PER": "Wahrnehmung",
    "CHA": "Charisma",
    "LUK": "Glück",
    "apex_badge": "APEX",
    "retrain_attributes": "Attribute neu verteilen",
    "threat_gap_formidable": "Gefürchtet",
    "threat_gap_overwhelming": "Überwältigend",
    "level_up_title": "Stufenaufstieg!",
    "apex_eligible": "Stufe-11-Apex verfügbar!"
}

APTITUDE_BUILD_LABELS = {
    "generalist": "Allrounder",
    "vanguard": "Vorhut",
    "duelist": "Duellant",
    "sentinel": "Wächter",
    "warlord": "Kriegsherr",
    "battlemage": "Kampfmagier",
    "brawler": "Raufbold",
    "skirmisher": "Plänkler",
    "scout": "Späher",
    "swashbuckler": "Draufgänger",
    "spellblade": "Zauberklinge",
    "trickster": "Trickser",
    "warden": "Hüter",
    "anchor": "Fels",
    "bastion_scholar": "Bastionsgelehrter",
    "survivor": "Überlebender",
    "strategist": "Stratege",
    "diplomat": "Diplomat",
    "prodigy": "Wunderkind",
    "envoy": "Gesandter",
    "opportunist": "Opportunist",
    "charmer": "Charmeur",
    "apex_str": "Titan",
    "apex_agi": "Phantom",
    "apex_end": "Unbrechbar",
    "apex_int": "Erzgeist",
    "apex_per": "Scharfauge",
    "apex_cha": "Souverän",
    "apex_luk": "Schicksalsgeweiht"
}

ATTRIBUTE_ALLOCATION_MESSAGES = {
    "apex_confirm_required": "Der Stufe-11-Apex-Aufstieg erfordert eine ausdrückliche Bestätigung.",
    "apex_level_locked": "Der Stufe-11-Apex-Aufstieg erfordert Stufe {min_level} oder höher.",
    "apex_insufficient_points": "Der Stufe-11-Apex-Aufstieg erfordert {cost} ungenutzte Attributpunkte.",
    "apex_already_claimed": "Ein anderes Attribut hat bereits den einzigen Stufe-11-Apex dieses Charakters beansprucht.",
    "in_combat_sim": "Attribute können im Kampfsimulator nicht neu verteilt werden.",
    "in_desire_room": "Attribute können im Raum der Begierden nicht neu verteilt werden.",
    "in_combat": "Attribute können im aktiven Kampf nicht neu verteilt werden.",
    "not_in_safe_hub": "Attribute können nur in einem sicheren Zufluchtsort neu verteilt werden (Zuhause, Klinik, Schrein, Dojo oder Fraktions-HQ).",
    "insufficient_gold": "Nicht genug Gold (benötigt {gold}G)."
}

ATTRIBUTE_BREAKPOINT_LABELS = {
    "str_4": {
        "title": "Fester Griff",
        "combat": "+5% Taumelbruch und +5 Trageplätze.",
        "non_combat": "+5 Trageplätze und +1 Vorteil auf Athletik / Sport."
    },
    "str_7": {
        "title": "Zermalmende Kraft",
        "combat": "+10% Schaden schwerer Waffen und +10% Niederschlagsresistenz.",
        "non_combat": "-15% körperliche Erschöpfung und +1 Mutig / Sportklub-Vorteil."
    },
    "str_10": {
        "title": "Koloss",
        "combat": "+10% Rüstungsdurchdringung (Schwer/Waffenlos) und +15% Taumelresistenz.",
        "non_combat": "+10 Plätze, mühelose Arbeit und +1 Physische Präsenz-Vorteil."
    },
    "str_11": {
        "title": "Titan",
        "combat": "+15% Durchdringung, Taumel bei Krit und +2 Einschüchtern/Mutig.",
        "non_combat": "Dominiert physische Proben mit +2 Athletik/Mutig/Einschüchtern."
    },
    "agi_4": {
        "title": "Flinker Schritt",
        "combat": "+6 INIT und +4 Ausw.",
        "non_combat": "-4 Schleichlärm und +1 Flinkes Geplänkel / Timing-Vorteil."
    },
    "agi_7": {
        "title": "Schemen",
        "combat": "8% Nebenhand-Folgeangriff und +10 Schleichen.",
        "non_combat": "+10 Schleichen und +1 Flucht / Sperrstunde-Umgehung-Vorteil."
    },
    "agi_10": {
        "title": "Windschatten",
        "combat": "+12 INIT und +10% Konter-Krit nach erstem Ausweichen.",
        "non_combat": "-10% Sozialenergie für Geplänkel und müheloses Timing."
    },
    "agi_11": {
        "title": "Phantom",
        "combat": "+35 Runde-1-INIT, +10 Ausw., 15% Folgeangriff, +2 Schleichen/Flucht.",
        "non_combat": "Müheloser Rückzug aus peinlichen Szenen (+2 Schleichen/Flucht)."
    },
    "end_4": {
        "title": "Eisenlunge",
        "combat": "+2 Phys. RS und +10% Gefahrenresistenz.",
        "non_combat": "-25% Lernmüdigkeit-Dauer, -6 Strafgrenze, -25% Wetterunbehagen."
    },
    "end_7": {
        "title": "Zweiter Atem",
        "combat": "LP-Regen mind. 4 (+1 je END > 6) und -3% Lernmüdigkeit.",
        "non_combat": "-50% Lernmüdigkeit-Dauer, -4 Grenze, +1 Fassung/Gegenwehr-Vorteil."
    },
    "end_10": {
        "title": "Bastion",
        "combat": "+10% Betäubungs-/Niederschlagsres. und -5% erlittener Schaden.",
        "non_combat": "Immun gegen Lern-Burnout und +15 Sozialenergie."
    },
    "end_11": {
        "title": "Unbrechbar",
        "combat": "Einmal je Kampf Zähigkeit (+6 RS), Wetterimmunität, -50% Lernmüdigkeit.",
        "non_combat": "Immun gegen Wetter & Lernmüdigkeit, +25 Sozialenergie, +2 Fassung."
    },
    "int_4": {
        "title": "Scharfer Fokus",
        "combat": "+1 MP-Regen und +5% Zauber-/Statuseffektstärke.",
        "non_combat": "+10% akademischer Lernfortschritt."
    },
    "int_7": {
        "title": "Scharfsinnig",
        "combat": "-1 Zauber-MP und +1 Hinweis-/Forschungs-/Prüfungsvorteil.",
        "non_combat": "Lerneffizienz-Bonus und +1 Hinweis-/Forschungs-/Prüfungsvorteil."
    },
    "int_10": {
        "title": "Arkaner Gelehrter",
        "combat": "+8% Zauberkrit und +20% Elementarreaktions-Explosion.",
        "non_combat": "+20% Lernfortschritt und zusätzliche Untersuchungseinblicke."
    },
    "int_11": {
        "title": "Erzgeist",
        "combat": "-15% Zauber-MP, +15% Zauberkraft, +10% Magie-DR, +2 Akademik/Hinweis.",
        "non_combat": "Erkennt Widersprüche automatisch, Prüfungsmeisterschaft (+2 Akademik/Debatte)."
    },
    "per_4": {
        "title": "Adlerauge",
        "combat": "+4 Treff. und +5% Krit-Schaden.",
        "non_combat": "+1 Vorteil auf Detail- und Untersuchungsproben."
    },
    "per_7": {
        "title": "Analytischer Blick",
        "combat": "Enthüllt automatisch Dossier-Stufe 1 & 1 Schwäche, +5% Durchdringung.",
        "non_combat": "Enthüllt Dossier-Stufe 1 und +1 Lügendetektor / Bluff-Enttarnung-Vorteil."
    },
    "per_10": {
        "title": "Falkenblick",
        "combat": "+10% Durchdringung, +10% Krit-Schaden, immun gegen Blend-Streifer.",
        "non_combat": "Frühes Erkennen von Stimmungswechseln und +1 Absicht-Lesen-Vorteil."
    },
    "per_11": {
        "title": "Scharfauge",
        "combat": "Scannt alle Schwächen, +15% Krit-Schaden, +10% AP, +2 PER/Lügen.",
        "non_combat": "Passives Erkennen verborgener Statur & Motive (+2 PER/Absicht)."
    },
    "cha_4": {
        "title": "Anfeuernde Stimme",
        "combat": "+5% Gefährten-ATK (oder +4% Solo-Verhandlung).",
        "non_combat": "+1 tägliche Ausflug-Sympathie und 5% Ladenrabatt."
    },
    "cha_7": {
        "title": "Vertraute Führung",
        "combat": "+6 Gefährten-TRE, +10% Synergieschaden (oder +10% Solo-Moralres.).",
        "non_combat": "-10% Sozialenergieverlust und +1 Überreden/Charme/Bluff-Vorteil."
    },
    "cha_10": {
        "title": "Gebietende Präsenz",
        "combat": "-1 Verhandlungs-SG und 8% Ladenrabatt.",
        "non_combat": "8% Ladenrabatt und -1 SG auf Führung / Aussprache."
    },
    "cha_11": {
        "title": "Souverän",
        "combat": "+15% Gefährten-ATK, +1 Synergielimit, max. Verhandlung, 15% Rabatt, +2 Sozial.",
        "non_combat": "15% Rabatt, -20% Sozialverlust, Publikumsnähe, +2 Sozial/Führung."
    },
    "luk_4": {
        "title": "Vom Glück geküsst",
        "combat": "+4% Krit-Chance und +10% ungewöhnliche Beute.",
        "non_combat": "+5% Bonus auf seltene Funde."
    },
    "luk_7": {
        "title": "Fügung",
        "combat": "Einmal je Kampf Fügungs-Rettung.",
        "non_combat": "-15% Krit-Fehlschlag-Risiko außerhalb des Kampfes und +10% Nebenjob-Lohn."
    },
    "luk_10": {
        "title": "Glückspilz",
        "combat": "+6% Krit-Chance und +20% seltene Beute.",
        "non_combat": "+15% seltene Funde und Erholung nach peinlichen Patzern."
    },
    "luk_11": {
        "title": "Schicksalsgeweiht",
        "combat": "Einmal je Kampf Wunder, +25% mythische Beute, +2 LUK/Joker-Vorteil.",
        "non_combat": "Kein Krit-Fehlschlag ab 50% Chance, +25% seltene Funde, +2 LUK."
    }
}

EDGE_HINT_LABELS = {
    "overwhelming_edge": "Klarer Vorteil",
    "overwhelming_edge_tooltip": "Leicht zu lesen — klarer Vorteil",
    "clear_edge": "Günstige Öffnung",
    "clear_edge_tooltip": "Günstige Öffnung",
    "even_match": "Ausgeglichen",
    "even_match_tooltip": "Ausgeglichen",
    "uphill": "Gefasstes Gegenüber",
    "uphill_tooltip": "Gefasstes Gegenüber — Sympathie oder Hebel aufbauen",
    "formidable": "Ehrfurchtgebietende Präsenz",
    "formidable_tooltip": "Ehrfurchtgebietende Präsenz — sehr schwer einzuschätzen",
}

DOSSIER_STAGE_LABELS = {
    "stage_0": "Fremd · Ungelesen",
    "stage_1": "Stufe 1 · Eingeschätzt",
    "stage_2": "Stufe 2 · Bekannt",
    "stature_label": "Auftreten / Format",
    "debug_unmasked_badge": "DEBUG · Demaskiert",
    "stature_untested": "Unerprobt",
    "stature_seasoned": "Erfahren",
    "stature_veteran": "Veteran",
    "stature_formidable": "Ehrfurchtgebietend",
    "stature_legendary": "Legendär",
    "stature_mythic": "Mythisch",
}

MERCHANT_V2_TEXT = {
    "tier_local": "Lokal",
    "tier_town": "Stadt",
    "tier_master": "Meister",
    "rank_newcomer": "Neuling",
    "rank_regular": "Stammgast",
    "rank_valued_patron": "Geschätzter Gönner",
    "rank_vip": "VIP",
    "haggle_crit_success": "Meisterhaft verhandelt! Der Händler gewährt heute einen großzügigen Nachlass.",
    "haggle_success": "Gut argumentiert—der Händler senkt heute die Preise am Tresen.",
    "haggle_pyrrhic": "Ein widerwilliges Zugeständnis—letztes Angebot für heute.",
    "haggle_fail": "Der Händler schüttelt höflich den Kopf und bleibt beim festen Preis.",
    "haggle_crit_fail": "Du hast den Bogen überspannt—Verhandlungen sind hier für heute beendet.",
    "haggle_locked_today": "Verhandeln ist an diesem Tresen für heute gesperrt.",
    "haggle_no_attempts": "Heute sind keine Verhandlungsversuche mehr übrig.",
    "cursed_relic_refused": "Dieser Tresen kauft keine ungereinigten verfluchten Relikte an.",
    "cursed_relic_hint": "Reinige es zuerst in einer Werkstatt oder an einem Schrein oder verkaufe es auf dem Schwarzmarkt, bei Kultisten oder am Geister-Kuriositätenstand.",
    "spellbook_already_learned": "Du kennst diesen Zauber oder Bauplan bereits.",
    "spellbook_known_badge": "✓ Bekannt",
    "closed_off_hours": "Dieser Tresen ist derzeit geschlossen ({hours}).",
    "closed_no_staff": "An diesem Tresen hat gerade niemand Dienst.",
    "closed_read_only_notice": "Tresen geschlossen — Anzeige von Öffnungszeiten und nahen Bezirksläden.",
    "closed_mutating_rejected": "Dieser Ladentresen ist derzeit geschlossen.",
    "rumor_deprecated": "Händlergerüchte erfährst du jetzt direkt im Gespräch mit dem Händler-NSC in der Szene.",
    "best_buyer_weaponsmith": "Waffenschmied",
    "best_buyer_armorer": "Rüstungsschmied",
    "best_buyer_clothier": "Schneider",
    "best_buyer_jeweler": "Juwelier",
    "best_buyer_apothecary": "Apotheker",
    "best_buyer_arcanist": "Arkanist",
    "best_buyer_general": "Gemischtwarenhändler",
    "best_buyer_pays_bonus": "{craft} zahlt dafür mehr",
    "best_buyer_nearby_shop": "Versuche {shop} ({craft})",
    "talk_to_clerk_button": "Mit {clerk} sprechen",
    "talk_to_clerk_prompt": "Mit {clerk} über Waren, Neuigkeiten vor Ort oder aktuelle Geschehnisse sprechen.",
    "social_hint_like": "Trifft {name}s Geschmack",
    "social_hint_outfit_match": "👗 Outfit-Treffer: {name}",
    "tactical_effective_vs": "🎯 Effektiv gegen {species}",
    "back_room_locked": "Erfordert Stammkundschaft: {rank}",
    "greeting_weather_cold": "Komm rein aus der beißenden Kälte—warme Kleidung und heiße Getränke stehen direkt vorn.",
    "greeting_weather_rain": "Schüttel den Sturm an der Tür ab! Trockene Kleidung und Regenschutz liegen ganz vorn bereit.",
    "greeting_weather_heat": "Entkomm der drückenden Hitze draußen—such dir im Schatten kühlende Vorräte aus.",
    "greeting_festival": "Festtagsstimmung liegt in der Luft! Sieh dir unsere saisonalen Besonderheiten an, solange sie da sind.",
    "greeting_world_event": "Unruhige Zeiten im Bezirk—wir halten das Wichtigste griffbereit auf Lager.",
    "greeting_vip": "Willkommen zurück, verehrter Stammgast—unsere feinsten Stücke aus dem Hinterzimmer stehen offen.",
    "greeting_valued_patron": "Immer schön, ein vertrautes Gesicht zu sehen—schau dich frei um und sag Bescheid, falls dir etwas gefällt.",
    "greeting_regular_warm": "Schön, dich wiederzusehen! Alle Regale sind heute frisch sortiert.",
    "greeting_arch_weapons": "Stahl ist geschliffen und aufgereiht—lass dir Zeit, eine Klinge zu finden, die gut in der Hand liegt.",
    "greeting_arch_armor": "Stabile Platten und passender Schutz füllen die Ständer—sorgen wir dafür, dass du heil bleibst.",
    "greeting_arch_potion": "Frische Tränke, Heilmittel und Feldtonika stehen beschriftet am Tresen bereit.",
    "greeting_arch_magic": "Schutzkreise, Talismane und verzauberte Kuriositäten summen leise in den Regalen.",
    "greeting_arch_spellbook": "Ruhige Gänge voller Handbücher, Grimoires und Traktate warten—studiere, was dir noch fehlt.",
    "greeting_arch_food": "Frisch zubereitete Speisen und warmer Proviant kommen direkt aus der Küche.",
    "greeting_arch_cafe": "Nimm Platz—frische Röstungen, aufgebrühte Tees und warmes Gebäck stehen bereit.",
    "greeting_arch_tavern": "Setz dich ans Feuer—heiße Teller und hauseigene Tropfen warten schon.",
    "greeting_arch_clothes": "Neue Schnitte, Alltagskleidung und festes Schuhwerk hängen gebügelt bereit.",
    "greeting_arch_accessories": "Die Vitrinen glänzen—wirf einen näheren Blick auf unsere Anhänger, Brillen und Andenken.",
    "greeting_arch_gift": "Auf der Suche nach etwas Besonderem? Stöbere durch fertig verpackte Geschenke.",
    "greeting_arch_adult": "Samtvorhänge wahren die Diskretion—sieh dich in aller Ruhe in unserer intimen Auswahl um.",
    "greeting_arch_school": "Alles für Unterricht, Klubaktivitäten und den Schulalltag liegt ordentlich bereit.",
    "greeting_arch_convenience": "Die Gänge sind frisch aufgefüllt—schnapp dir jederzeit Snacks, Getränke oder Regenschirme.",
    "greeting_arch_spirit": "Laternenlicht schimmert über geisterberührte Waren—handle respektvoll innerhalb der Enklave.",
    "greeting_arch_quartermaster": "Versorgungsspinde sind für befugte Mitglieder entriegelt—prüfe dein Kontingentregal.",
    "greeting_arch_roamer": "Gerade mit frischen Kisten eingetroffen—schau rein, bevor ich zum nächsten Halt weiterziehe.",
    "greeting_arch_default": "Willkommen—nimm dir Zeit beim Stöbern durch die heutigen Regale.",
}
