# Polish (pl) mechanics dictionary for Hikayat

ITEM_ICON_KEYWORDS = {
    # 0. Digital Media Items
    "digital_video": ("nagranie", "wideo", "klip"),
    "digital_photo": ("zdjęcie", "fotografia", "selfie"),

    # 1. Accessories
    "accessories": ("pierścień", "pierścionek", "bransoleta"),
    "amulet": ("naszyjnik", "wisiorek", "korale", "medalion"),

    # 2. Weapons & Tools
    "phone": ("telefon",),
    "backpack": ("plecak", "torba"),
    "wand": ("różdżka", "laska"),
    "grimoire": ("grimuar", "księga"),
    "bow": ("łuk", "kusza"),
    "gun": ("strzelba", "karabin", "pistolet"),
    "dagger": ("sztylet", "nóż", "ostrze", "keris", "tanto"),
    "axe": ("topór", "toporek"),
    "hammer": ("młot", "buława", "pałka"),
    "spear": ("włócznia", "halabarda", "trójząb", "pika"),
    "whip": ("bicz", "łańcuch"),
    "sword": ("miecz", "szpada"),

    # 3. Clothing / Armor / Headwear
    "crown": ("korona", "diadem"),
    "glasses": ("okulary",),
    "top_hat": ("cylinder",),
    "helm": ("hełm", "kaptur", "przyłbica", "maska"),
    "cap": ("czapka", "beret"),
    "boots": ("buty", "trzewiki", "sandały", "nagolenniki", "kozaki", "mokasyny"),
    "gloves": ("rękawice", "karwasze", "rękawiczki"),
    "pants": ("spodnie", "spódnica", "legginsy", "bryczesy"),
    "armor": (
        "zbroja", "napierśnik", "kolczuga", "tunika", "szata", "płaszcz", "kurtka",
        "kamizelka", "mundur", "bluza", "kirys", "kimono", "haori", "kebaya", "songket"
    ),
    "shield": ("tarcza", "puklerz", "pawęż"),

    # 4. Slot Type Fallbacks
    "slot_weapon": ("broń",),
    "slot_shield": ("tarcza",),
    "slot_head": ("hełm", "głowa"),
    "slot_bottom": ("dół", "spodnie"),
    "slot_gloves": ("rękawice",),
    "slot_shoes": ("buty",),
    "slot_top": ("góra",),
    "slot_armor": ("zbroja",),

    # 5. Consumables & Quest Items
    "boba": (),
    "coffee": ("kawa",),
    "tea": ("herbata",),
    "wine": ("wino",),
    "beer": ("piwo",),
    "drink": ("woda", "napój"),
    "food": ("jedzenie", "chleb", "pieczeń"),
    "health": ("leczenie", "zdrowie", "opatrunek", "balsam", "maść"),
    "mana": ("mana", "eliksir many"),
    "potion": ("mikstura", "eliksir", "zużywalny", "kadzidło", "święcona sól", "limonka kaffir", "ogórek", "tofu", "talizman", "żelazny amulet"),
    "quest": ("klucz", "mapa", "list", "zwój", "relikwia", "dokument", "suzu", "serunai", "pusaka", "lisi dzwonek", "bambusowy flet"),
}

TWO_HANDED_ARCHETYPES = (
    "miecz dwuręczny", "halabarda", "pika", "łuk", "kusza", "karabin", "strzelba"
)

TWO_HANDED_KEYWORDS = (
    "dwuręczny", "wielki miecz", "pika", "łuk", "kusza", "strzelba", "karabin"
)

ITEM_LEMMAS = {
    "weapons": [
        "miecz", "miecz dwuręczny", "szpada", "katana", "sztylet", "nóż", "ostrze",
        "topór", "toporek", "młot", "buława", "pałka", "włócznia", "halabarda",
        "trójząb", "pika", "łuk", "kusza", "różdżka", "laska", "pistolet", "strzelba", "karabin"
    ],
    "shields": [
        "tarcza", "puklerz", "pawęż"
    ],
    "head": [
        "hełm", "czapka", "kaptur", "korona", "diadem", "okulary", "maska", "przyłbica"
    ],
    "armor": [
        "zbroja", "napierśnik", "kolczuga", "tunika", "szata", "płaszcz", "kurtka",
        "kamizelka", "mundur", "bluza", "kirys", "kimono", "haori", "kebaya", "songket"
    ],
    "pants": [
        "spodnie", "spódnica", "legginsy", "bryczesy"
    ],
    "gloves": [
        "rękawice", "karwasze", "naramienniki", "rękawiczki"
    ],
    "shoes": [
        "buty", "trzewiki", "sandały", "nagolenniki", "kozaki", "mokasyny"
    ],
    "accessories": [
        "pierścień", "pierścionek", "amulet", "naszyjnik", "wisiorek", "bransoleta", "korale", "medalion"
    ],
    "usables": [
        "mikstura", "eliksir", "napój", "balsam", "opatrunek", "maść", "jedzenie",
        "chleb", "pieczeń", "herbata", "kawa", "wino", "piwo"
    ],
    "tomes_and_quests": [
        "zwój", "księga", "grimuar", "klucz", "mapa", "list", "dokument", "relikwia"
    ],
}

ENEMY_AFFIXES = {
    "Volatile": "Niestabilny",
    "Overclocked": "Podkręcony",
    "Vampiric": "Wampiryczny",
    "Phasing": "Fazujący",
    "Corrosive": "Żrący",
    "Grounded": "Uziemiony",
    "Hydro-Shielded": "Hydro-Tarcza",
    "Tempest-Wreathed": "Spowity Burzą",
}

REVERSE_ENEMY_AFFIXES = {v.lower(): k for k, v in ENEMY_AFFIXES.items()}

DIALOGUE_EXIT_PHRASES = (
    "pożegnaj się", "odejdź", "zakończ rozmowę", "odsuń się", "zostaw rozmowę",
    "wróć do swoich zajęć", "żegnaj", "zegnaj", "wymów się", "odejdź od"
)

DIALOGUE_INIT_PREFIXES = (
    "porozmawiaj z towarzyszem: ",
    "porozmawiaj z ", "porozmawiaj ze ", "pogadaj z ", "pogadaj ze ", "odezwij się do ",
    "przywitaj się z ", "podejdź do ", "zagadaj do ", "skonsultuj się z "
)

SPEAK_WITH_COMPANION_TEMPLATE = "Porozmawiaj z towarzyszem: {name}"

MOVEMENT_PREFIXES = (
    "udaj się do ", "idź do ", "podróżuj do ", "kieruj się do ", "wejdź do ",
    "wejdź w ", "przejdź do ", "przejdź przez ", "zejdź do ", "wkrocz do ", "odwiedź "
)


FOLKLORE_SANCTUARY_LABELS = {
    "kitsune_spirit_merchant": "Duchowa Apteka Inari",
    "bunian_pusaka_merchant": "Rzemieślnik Dziedzictwa Balai Pusaka",
    "ranger_station_outfitter": "Kwatermistrz Szlaku Rezerwatu",
    "spirit_relay_badge": "Duchowy Przekaźnik",
    "veil_unattuned_badge": "Zwyczajny Próg",
    "veil_attuned_badge": "Zasłona Duchów Dostrojona",
    "twilight_veil_badge": "Przerzedzenie Zasłony o Zmierzchu",
    "leyline_passage_badge": "Duchowe Przejście Linii Mocy",
    "sanctuary_pact_warning": "Pakt o Nieagresji Sanktuarium złamany — złóż świętą ofiarę 100g u zewnętrznego progu.",
}


QUEST_UI_LABELS = {
    "quest_travel_to": "Udaj się do {dest}",
    "quest_wrap_up_and_head_to": "Zakończ rozmowę z {npc} i udaj się do {dest}",
}

ANOMALOUS_SITE_UI_LABELS = {
    "unreconnoitered_badge": "[NIEZBADANE — Stopień {grade}]",
    "unreconnoitered_summary": "Wejdź do strefy kwarantanny, aby rozpoznać Zasadę Domeny, żywioł i kotwice stabilizacji.",
    "milestone_10_title": "Odzyskanie Kordonu Zewnętrznego (10 Stref)",
    "milestone_10_reward": "+15 Rep. Awansu Frakcji i Dotacja +250G",
    "milestone_22_title": "Stabilizacja Sieci Metropolitalnej (22 Strefy)",
    "milestone_22_reward": "Ulepszenie Rezonatora Polowego (4 Ładunki/Dzień)",
    "milestone_36_title": "Odznaczenie Strażnika Metropolii (36/36 Stref)",
    "milestone_36_reward": "+30 Rep., 5 Ładunków/Dzień i Relikwia Chronometru Eteru"
}

STATURE_LABELS = {
    "miniature": "Miniaturowy",
    "short": "Niski",
    "below_average": "Poniżej średniej",
    "average": "Średni",
    "tall": "Wysoki",
    "towering": "Górujący",
}

PHYSIQUE_LABELS = {
    "slim": "Szczupła",
    "average": "Przeciętna",
    "athletic": "Atletyczna",
    "muscular": "Umięśniona",
    "voluptuous": "Zmysłowa",
    "stocky": "Krępa",
    "chubby": "Puszysta",
}

ASSET_TEXTURE_LABELS = {
    "perky": "Kształtny",
    "firm": "Jędrny",
    "supple": "Elastyczny",
    "teardrop": "Łezkowaty",
    "plush": "Pełny",
    "pillowy": "Miękki",
    "bouncy": "Sprężysty",
    "delicate": "Delikatny",
    "sensitive": "Wrażliwy",
    "veined": "Żylasty",
    "smooth": "Gładki",
    "thick": "Gruby",
    "heavy": "Ciężki",
    "curved": "Zakrzywiony",
    "tapered": "Zwężany",
}

SPECIES_SURFACE_LABELS = {
    "furred": "Miękkie futro",
    "scaled": "Mikrołuski",
    "feathered": "Puszyste upierzenie",
    "aquatic": "Lśniąca skóra",
    "fever_warm": "Gorąca skóra",
    "porcelain_silky": "Porcelanowo-jedwabista skóra",
    "bio_synthetic": "Skóra biosyntetyczna",
}

REAR_SIZE_LABELS = {
    "flat": "Płaskie",
    "small": "Zgrabne",
    "average": "Kształtne",
    "large": "Pełne",
    "huge": "Obfite",
}

REAR_TEXTURE_LABELS = {
    "firm": "Jędrne",
    "taut": "Napięte",
    "supple": "Sprężyste",
    "rounded": "Zaokrąglone",
    "plush": "Miękkie",
    "jiggly": "Falujące",
}

BODY_PREFERENCE_LABELS = {
    "smaller_bb": "Mniejszy biust",
    "bigger_bb": "Większy biust",
    "smaller_ass": "Mniejsze pośladki",
    "bigger_ass": "Większe pośladki",
    "taller_partner": "Wyżsi partnerzy",
    "shorter_partner": "Niżsi partnerzy",
}

SPIRIT_COURT_LABELS = {
    "badge_human_world": "🏙️ Świat Ludzi",
    "badge_veiled_realm": "⛩️ Zawoalowana Kraina",
    "sworn_ally_active_header": "Zaprzysiężony Sojusznik — Pakt Dworu 90+",
    "sworn_ally_summon_ready": "Aktywne 3-turowe Przyzwanie Bojowe",
    "sworn_ally_stat_bonus": "Pasywna Aura Statystyk",
    "autonomous_spirit_court_badge": "Autonomiczny Dwór Duchów",
    "spirit_court_non_joinable_note": "Niezależny Dwór Duchów — zdobywaj uznanie poprzez czyny, sparingi i zlecenia.",
    "ghoul_track_dark_crime": "Mroczne Zlecenie (Szybka Reputacja)",
    "ghoul_track_grey_neutral": "Szaro-Neutralne (Bez Rozgłosu)",
    "spirit_relay_neon_static_note": "⚡ Przypływ Statyczny Linii Mocy: sygnały Duchowego Przekaźnika trzeszczą od zakłóceń.",
    "spirit_relay_ghoul_channel": "🦴 Kościany Przekaźnik Nekropolii",
    "pale_wake_toll_waived": "🕯️ Noc Bladego Czuwania — myto wejściowe do Nekropolii zniesione",
    "lantern_tide_ferry_waived": "🏮 Przypływ Płynących Lampionów — opłata Przewoźnika zniesiona",
    "event_crisis_commission_badge": "Pilny Kryzys Krainy",
}

EXCITEMENT_STATUS_LABELS = {
    "warming_up": "Rozgrzewka",
    "arousal_building": "Narastające podniecenie",
    "sensual_warmth": "Zmysłowe ciepło",
    "deepening_pleasure": "Pogłębiająca się rozkosz",
    "maintaining_rhythm": "Utrzymywanie rytmu",
    "on_the_brink": "Na krawędzi",
    "climax_reached": "Osiągnięto orgazm!",
    "climaxed_spent": "Po szczytowaniu (Wyczerpany)",
    "climaxed_hypersensitive": "Po szczytowaniu (Nadwrażliwość)",
    "aftershocks": "Drżenie po orgazmie",
    "turned_off_recoiling": "Zniechęcenie / Wycofanie",
    "cooling_down": "Wyciszanie",
    "cooled_down": "Wyciszenie",
    "lingering_heat": "Tlejący żar",
    "catching_breath": "Łapanie tchu",
    "watching_with_arousal": "Obserwuje z pożądaniem",
    "band_simmering": "Tlące się napięcie",
    "band_flushed": "Rozgrzanie",
    "band_breathless": "Bez tchu",
    "band_on_the_brink": "Na krawędzi",
    "band_peak": "Szczyt",
}

ROOM_ANCHOR_LABELS = {
    "focal_point_label": "Pozycja",
    "talking_with": "Rozmowa z {names}",
    "anchored_npcs": "W pobliżu",
    "here": "Tutaj",
    "threshold_barrier": "Zamknięte przejście",
    "ephemeral_spot": "Prowizoryczne miejsce",
    "action_move": "Podejdź tu",
    "action_search": "Przeszukaj",
    "action_cover": "Ukryj się",
    "action_step_out": "Wyjdź z osłony",
    "action_prefill": "Wstaw do wpisu",
    "move_to_prop": "Podejdź do: {prop}",
    "search_prop": "Przeszukaj: {prop}",
    "take_cover_prop": "Ukryj się za: {prop}",
    "step_out_prop": "Wyjdź zza: {prop}",
    "prefill_prop": "Przy {prop}, ",
}

PHONE_DEVICE_NAMES = {
    "smartphone": "Smartfon",
    "cyberdeck": "Cyberdek",
    "comms_pad": "Komunikator",
    "telegraph_pad": "Panel telegraficzny",
    "arcane_slate": "Tabliczka Arkanów",
}

SEASONAL_UI_LABELS = {
    "intensity_cozy": "Przytulny",
    "intensity_balanced": "Zbalansowany",
    "intensity_harsh": "Surowy",
    "comfort_sheltered": "Pod dachem",
    "comfort_cozy": "Przytulnie",
    "comfort_crisp": "Rześko",
    "comfort_mild": "Łagodnie",
    "comfort_soaked": "Przemoczony",
    "comfort_chilled": "Wychłodzony",
    "comfort_overheated": "Przegrzany",
    "comfort_exposed": "Narażony",
    "festival_stall": "Stoisko sezonowe i festiwalowe",
    "festival_limited": "Edycja festiwalowa",
    "seasonal_essential": "Sezonowe",
    "spirit_bazaar": "Bazar Duchów",
    "festival_attire": "Strój festiwalowy",
    "apex_contract_active": "Aktywny sezonowy Kontrakt Alfa",
    "folklore_surge": "Przypływ anomalii folkloru",
    "omikuji_blessing": "Błogosławieństwo Omikuji",
    "omikuji_misfortune": "Pech Omikuji",
    "festival_stall_keeper": "Sprzedawca sezonowy",
    "festival_stall_open_msg": "Sezonowe stoiska festiwalowe są otwarte na placu.",
}

CONTACT_EXCHANGE_TEMPLATES = {
    "phone": "📱 Poproś {name} o numer telefonu / kontakt",
    "correspondence": "📜 Dodaj {name} do kontaktów / Wymień adres do korespondencji",
    "spirit_relay": "🎐 Zestroj Przekaźnik Duchów z {name} (Dodaj kontakt)",
}

CONTACT_EXCHANGE_KEYWORDS = (
    "numer telefonu",
    "dane kontaktowe",
    "do kontaktów",
    "dodaj kontakt",
    "adres do korespondencji",
    "zestroj przekaźnik duchów",
)
