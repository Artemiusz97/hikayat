# Polish (pl) mechanics dictionary for Hikayat
from __future__ import annotations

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
    "facewear": ("okulary", "gogle", "monokl", "przyłbica", "wizjer", "maska", "respirator"),
    "outerwear": (
        "kurtka", "płaszcz", "marynarka", "kardigan", "bluza z kapturem",
        "kamizelka", "peleryna", "prochowiec", "szal", "frak"
    ),
    "bra": ("biustonosz", "stanik", "braletka", "komplet bielizny"),
    "underwear": ("bielizna", "majtki", "figi", "bokserki", "slipy", "stringi", "szorty"),

    # 4. Slot Type Fallbacks
    "slot_main_weapon": ("broń główna", "główna broń", "prawa ręka"),
    "slot_off_hand_weapon": ("broń dodatkowa", "druga broń", "lewa ręka"),
    "slot_weapon": ("broń",),
    "slot_shield": ("tarcza",),
    "slot_head": ("hełm", "głowa"),
    "slot_face": ("twarz", "okulary", "maska"),
    "slot_outer_top": ("okrycie wierzchnie", "wierzchnia góra", "płaszcz"),
    "slot_inner_top": ("góra wewnętrzna", "koszula", "odzież"),
    "slot_bottom": ("dół", "spodnie"),
    "slot_gloves": ("rękawice",),
    "slot_shoes": ("buty",),
    "slot_top": ("góra",),
    "slot_armor": ("zbroja",),
    "slot_bra": ("biustonosz", "stanik"),
    "slot_underwear": ("bielizna", "majtki", "slipy"),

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
    "miecz dwuręczny", "halabarda", "pika", "pollaxe", "łuk", "kusza", "karabin", "strzelba"
)

TWO_HANDED_KEYWORDS = (
    "dwuręczny", "wielki miecz", "pika", "pollaxe", "topór drzewcowy", "łuk", "kusza", "strzelba", "karabin"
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
    "Frostbitten": "Odmrożony",
    "Voltaic": "Woltaiczny",
    "Venom-Gorged": "Przesycony Jadem",
    "Umbral": "Mroczny",
    "Sanctified": "Uświęcony",
    "Mind-Warped": "Skażony Umysłowo",
    "Cinder-Clad": "Odziany w Żar",
    "Aether-Bound": "Związany z Eterem",
    "Berserking": "Szałowy",
    "Armored-Plated": "Opancerzony",
    "Regenerating": "Regenerujący",
    "Thorns-Carapace": "Ciernisty Pancerz",
    "Siphoning": "Wysysający",
    "Iron-Willed": "Żelazna Wola",
    "Chem-Frenzied": "Chemo-Szał",
    "Tactician": "Taktyk",
}

REVERSE_ENEMY_AFFIXES = {v.lower(): k for k, v in ENEMY_AFFIXES.items()}

DIALOGUE_EXIT_PHRASES = (
    "pożegnaj się", "odejdź", "zakończ rozmowę", "odsuń się", "zostaw rozmowę",
    "wróć do swoich zajęć", "żegnaj", "zegnaj", "wymów się", "odejdź od"
)

DIALOGUE_INIT_PREFIXES = (
    "porozmawiaj z towarzyszem: ",
    "porozmawiaj z: ",
    "porozmawiaj z ", "porozmawiaj ze ", "pogadaj z ", "pogadaj ze ", "odezwij się do ",
    "przywitaj się z ", "podejdź do ", "zagadaj do ", "skonsultuj się z "
)

SPEAK_WITH_COMPANION_TEMPLATE = "Porozmawiaj z towarzyszem: {name}"
SPEAK_WITH_NPC_TEMPLATE = "Porozmawiaj z: {name}"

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
    "chapter_bridge_advance_choice": "Podążaj za nowym tropem",
    "chapter_bridge_advance_with_teaser": "Sprawdź trop: {teaser}",
    "chapter_bridge_debrief_choice": "Porozmawiaj z {npc} o tym, co właśnie się stało",
    "prologue_horizon_default": "Odkryj ciche poruszenie narastające tuż za bramą.",
    "bounty_board_locked_prologue": "Ukończ Prolog, aby odblokować Tablicę Zleceń.",
    "heat_label": "Napięcie",
    "heat_tooltip_watchful": "Wzmożona uwaga — plotki i spojrzenia utrzymują się dłużej.",
    "heat_tooltip_tightened": "Zaostrzenie — rosną patrole, kontrola i opór otoczenia.",
    "heat_tooltip_peak": "Szczyt — przeciwnicy są gotowi do kontrataku.",
    "turn_in_objective_prefix": "Oddaj zlecenie",
    "return_to_client": "Wróć do {client}",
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

COMBAT_SIM_STRINGS = {
    "room_name": "Sala Symulacji Bojowej",
    "enter_label": "Teleportuj do Sali Symulacji Bojowej",
    "exit_label": "Opuść Salę Symulacji",
    "restore_label": "Przywróć HP/MP i czasy odnowienia",
    "restore_notice": "⚡ Kapsuła Resetu Parametrów aktywowana — HP, MP, efekty statusu i czasy odnowienia w pełni przywrócone.",
    "defeat_reset_notice": "⚡ Symulacja zakończona — drużyna pokonana! Wrogowie usunięci, a siły witalne w pełni przywrócone.",
    "spawn_random_1": "Przyzwij 1 losowego wroga",
    "spawn_weak_1": "Przyzwij 1 słabego wroga",
    "spawn_elite_1": "Przyzwij 1 elitarnego wroga",
    "spawn_boss_1": "Przyzwij 1 bossa",
    "spawn_random_multi": "Przyzwij grupę losowych wrogów (3–4)",
    "spawn_weak_multi": "Przyzwij grupę słabych wrogów (3–4)",
    "spawn_elite_multi": "Przyzwij grupę elitarnych wrogów (2–3)",
    "blocked_travel": "Sala Symulacji Bojowej jest zapieczętowana. Użyj opcji Opuść Salę Symulacji, aby wyjść.",
    "blocked_commerce": "Sklepy i transakcje nieruchomości są wyłączone w Sali Symulacji Bojowej.",
}

DESIRE_ROOM_STRINGS = {
    "room_name": "Komnata Pragnień",
    "enter_action_label": "Wejdź do Komnaty Pragnień",
    "exit_action_label": "Obudź się i opuść Komnatę Pragnień",
    "room_normal_female": "Pokój dziewczyny",
    "room_normal_male": "Pokój chłopaka",
    "room_normal_neutral": "Przytulna sypialnia",
    "room_succubus": "Legowisko Sukkuba",
    "room_moon": "Eteryczna Komnata Księżycowa",
    "room_japanese": "Japoński apartament tatami",
    "room_lounge": "Aksamitny Salonik",
    "room_alcove": "Prywatna Alkowa",
    "room_lounge_suite": "Aksamitny Salonik i Prywatna Alkowa",
    "count_1": "1 partner (płeć przeciwna)",
    "count_1_same": "1 partner (ta sama płeć)",
    "count_2": "2 partnerów (płeć przeciwna)",
    "count_2_same": "2 partnerów (ta sama płeć)",
    "count_3": "3 partnerów (płeć przeciwna)",
    "count_2_1": "3 partnerów (2 płci przeciwnej + 1 tej samej płci)",
    "summon_contact": "Przyzwij istniejący kontakt z kampanii",
    "back_to_count": "Wróć do wyboru partnerów",
    "jp_half_cat": "Półkot (kocie uszy i ogon)",
    "jp_full_cat": "Pełny koci zwierzoczłek",
    "jp_half_fox": "Półlis (lisie uszy i ogon)",
    "jp_full_fox": "Pełny lisi zwierzoczłek",
    "jump_high_heat": "Przejdź do wysokiego podniecenia (środek zbliżenia)",
    "jump_aftercare": "Przejdź do czułości po zbliżeniu",
    "reset_stamina": "Zresetuj wytrzymałość i okres refrakcji",
    "reset_stamina_notice": "⚡ Wytrzymałość i okres refrakcji wyczyszczone — gotowość na kolejną rundę.",
    "stage_s1_notice": "✨ Przełączono etap na S1 (Delikatny romans) — stroje przywrócone, żar zresetowany.",
    "stage_s2_notice": "✨ Przełączono etap na S2 (Napięcie) — wzrosło napięcie, stroje przywrócone.",
    "stage_s3_notice": "✨ Przełączono etap na S3 (Wczesne zbliżenie) — górne warstwy rozluźnione, podniecenie rośnie.",
    "stage_s4_notice": "✨ Przełączono etap na S4 (Gra wstępna) — ubrania odrzucone w narastającej rozkoszy.",
    "stage_s5_notice": "✨ Przełączono etap na S5 (Szczyt żaru) — tętno pędzi na skraju spełnienia.",
    "stage_s6_notice": "🌙 Przełączono etap na S6 (Czułość po) — błogi odpoczynek i regeneracja aktywne.",
    "venue_lounge_notice": "🍸 Przejście do dyskretnego Aksamitnego Saloniku.",
    "venue_alcove_notice": "🚪 Wejście do zacisznej Prywatnej Alkowy.",
    "bystanders_on_notice": "👀 W pobliżu są goście saloniku (2 osoby postronne).",
    "bystanders_off_notice": "🤫 Aksamitny Salonik pustoszeje w cichej samotności (0 osób postronnych).",
    "reroll_label": "Zmień pokój",
    "reroll_notice": "🎲 Komnata zresetowana — wybierz nowy motyw i układ partnerów.",
    "summon_contact_notice": "✨ {name} wyłania się z aksamitnej mgły do Komnaty Pragnień w pełni oddania.",
    "tune_partner_notice": "🎛️ Zaktualizowano profil postaci {name} w Komnacie Pragnień.",
    "blocked_travel": "Nie możesz opuścić Komnaty Pragnień zwykłą podróżą. Wybierz „Obudź się i opuść Komnatę Pragnień” lub użyj menu Ustawień.",
    "blocked_commerce": "Sklepy i transakcje nieruchomości są niedostępne w Komnacie Pragnień.",
}

LIVING_WORLD_MESSAGES = {
    "storm_relocation_dm": "Pogoda przy {location} się psuje — przenieśmy nasze spotkanie pod dach do {shelter}!",
    "storm_relocation_note": "Zła pogoda w pobliżu {location}: spotkanie z {npc} przeniesiono pod dach do {shelter}.",
    "storm_wilderness_headsup_dm": "Nad {location} nadciąga burza — uważaj na siebie, jeśli mimo wszystko ruszysz, albo przełóżmy to na spokojniejszy czas.",
    "storm_wilderness_note": "Ostrzeżenie burzowe dla spotkania z {npc} przy {location} (brak schronienia w pobliżu; bezpieczny powrót lub przełożenie bez kary).",
    "storm_deadline_raincheck_dm": "Burza przy {location} stała się zbyt gwałtowna — przełóżmy spotkanie i zobaczmy się, gdy pogoda się poprawi!",
    "gossip_festival_sighting": "Widziano {a} i {b}, jak razem bawili się na wydarzeniu {festival} w pobliżu {venue}.",
    "gossip_snowed_in": "{a} i {b} schronili się razem przed zimnem w pobliżu {venue}.",
    "gossip_birthday_toast": "Widziano {a} i {b} wznoszących urodzinowy toast w pobliżu {venue}.",
    "gossip_spotted_default": "{a} i {b} widziano razem w pobliżu {venue}.",
    "gossip_breakup": "Chodzą słuchy, że {a} i {b} właśnie zerwali po ostrej kłótni.",
    "drama_gossip_dm": "Słyszałeś o {a} i {b}?",
    "hangout_ping_festival": "{festival} trwa w najlepsze — spotkamy się dziś i zajrzymy tam?",
    "hangout_ping_storm": "Dzisiaj straszna pogoda na zewnątrz — wyskoczymy gdzieś pod dach, gdzie jest ciepło?",
    "hangout_ping_birthday": "Mam dziś urodziny! Wpadniesz poświętować przez chwilę?",
    "hangout_ping_shameless": "Nie każ mi czekać — wpadnij i dotrzymaj mi towarzystwa.",
    "hangout_ping_bold": "Masz teraz wolną chwilę? Wpadnij i trochę mnie rozerwij.",
    "hangout_ping_prude": "Jeśli nie jesteś dziś zbyt zajęty, może chciałbyś się spotkać?",
    "hangout_ping_default": "Hej, chcesz wpaść i trochę posiedzieć razem?",
}

WEATHER_FRONT_LABELS = {
    "front_spring_monsoon_standard": "Wiosenny Monsun",
    "front_spring_monsoon_post_apoc": "Front Kwaśnego Smogu",
    "front_spring_monsoon_cyberpunk": "Neonowa Kwaśna Nawałnica",
    "front_spring_monsoon_dark_fantasy": "Popiół i Krwawa Mgła",
    "front_spring_monsoon_sci_fi": "Front Burzy Jonowej",
    "front_spring_petal_gale_standard": "Wiosenny Front Wichur",
    "front_spring_petal_gale_post_apoc": "Fala Pyłu Radioaktywnego",
    "front_spring_petal_gale_cyberpunk": "Fala Termicznego Smogu",
    "front_spring_petal_gale_dark_fantasy": "Front Pustego Wiatru",
    "front_spring_petal_gale_sci_fi": "Front Uskoku Prądu Strumieniowego",
    "front_midsummer_heatwave_standard": "Fala Upałów Lata",
    "front_midsummer_heatwave_post_apoc": "Front Pustynnego Żaru",
    "front_midsummer_heatwave_cyberpunk": "Miejska Kopuła Upału",
    "front_midsummer_heatwave_dark_fantasy": "Front Zarazowego Skwaru",
    "front_midsummer_heatwave_sci_fi": "Front Rozbłysku Słonecznego",
    "front_summer_squall_line_standard": "Letni Front Burzowy",
    "front_summer_squall_line_post_apoc": "Front Burzy Radiacyjnej",
    "front_summer_squall_line_cyberpunk": "Front Burzy Przepięciowej",
    "front_summer_squall_line_dark_fantasy": "Front Popielnej Nawałnicy",
    "front_summer_squall_line_sci_fi": "Front Nawałnicy Jonowej",
    "front_autumn_typhoon_standard": "Jesienny Tajfun",
    "front_autumn_typhoon_post_apoc": "Cyklon Czarnego Deszczu",
    "front_autumn_typhoon_cyberpunk": "Chromowany Kwaśny Tajfun",
    "front_autumn_typhoon_dark_fantasy": "Front Ponurego Potopu",
    "front_autumn_typhoon_sci_fi": "Orbitalny Front Cyklonowy",
    "front_autumn_mist_bank_standard": "Jesienna Ławica Mgły",
    "front_autumn_mist_bank_post_apoc": "Front Siarkowego Bagna",
    "front_autumn_mist_bank_cyberpunk": "Inwersja Neonowego Smogu",
    "front_autumn_mist_bank_dark_fantasy": "Front Grobowej Mgły",
    "front_autumn_mist_bank_sci_fi": "Front Zasłony Pary",
    "front_winter_cold_snap_standard": "Zimowa Fala Mrozów",
    "front_winter_cold_snap_post_apoc": "Front Nuklearnego Szronu",
    "front_winter_cold_snap_cyberpunk": "Front Kriogenicznej Wichury",
    "front_winter_cold_snap_dark_fantasy": "Front Przejmującego Chłodu",
    "front_winter_cold_snap_sci_fi": "Podzerowy Front Kriogeniczny",
    "front_winter_whiteout_drift_standard": "Głęboki Zimowy Mróz",
    "front_winter_whiteout_drift_post_apoc": "Zaspy Popiołowego Śniegu",
    "front_winter_whiteout_drift_cyberpunk": "Front Chemicznej Śnieżycy",
    "front_winter_whiteout_drift_dark_fantasy": "Front Popielnego Szronu",
    "front_winter_whiteout_drift_sci_fi": "Front Krio-Szronu",
    "advisory_2d_metro": "Komunikat Metropolii: za dwa dni nadciągnie {front}. Zaplanuj trasy na zewnątrz i odpowiedni ekwipunek.",
    "advisory_2d_student": "Ogłoszenie Kampusowe: za dwa dni nadejdzie {front} — zabierz parasol lub cieplejsze warstwy na drogę.",
    "advisory_1d_metro": "Komunikat Metropolii: jutro nad dzielnice nadciągnie {front}. Spodziewaj się wolniejszej podróży na zewnątrz.",
    "advisory_1d_student": "Ogłoszenie Kampusowe: jutro uderza {front}! Spakuj odpowiedni strój przed wyjściem na kampus.",
    "advisory_hud_2d": "{front} nadciąga za dwa dni",
    "advisory_hud_1d": "{front} nadciąga jutro",
    "severity_moderate": "Umiarkowany front",
    "severity_severe": "Gwałtowny front",
    "travel_delay_badge": "Opóźnienie pogodowe",
    "travel_delay_mitigated_badge": "Złagodzone strojem",
}

CALENDAR_PASS_C2_LABELS = {
    "player_birthday_toast_title": "Wszystkiego najlepszego z okazji urodzin!",
    "shared_birthday_toast_note": "Wspólne urodziny z: {names}!",
    "player_birthday_dm_1": "Wszystkiego najlepszego z okazji urodzin! Mam nadzieję, że znajdziesz dziś chwilę na odpoczynek — daj znać, jeśli chcesz to później uczcić.",
    "player_birthday_dm_2": "Sto lat i samych wspaniałości w dniu Twoich urodzin! Nie zapomnij dziś sprawić sobie czegoś słodkiego.",
    "player_birthday_dm_3": "Chciałem być jedną z pierwszych osób, które złożą Ci życzenia urodzinowe! Spędź dziś niesamowity dzień.",
    "player_birthday_dm_romantic": "Wszystkiego najlepszego, kochanie. Gdy tylko znajdziesz dziś spokojną chwilę, bardzo chciałbym spędzić ją z Tobą.",
    "player_birthday_dm_household": "Sto lat! Wszyscy o Tobie dziś pamiętamy — zajrzyj do domu, kiedy tylko będziesz mieć czas.",
    "festival_callback_dm_last_year": "Wciąż wspominam zeszłoroczne święto {festival} — masz ochotę stworzyć dziś kolejne dobre wspomnienia?",
    "festival_callback_dm_prior_year": "Trudno uwierzyć, że {festival} znów wraca od Roku {year}! Spotkajmy się, jeśli masz dziś wolną chwilę.",
    "treat_fantasy_name": "Miodowa Tarta Paleniska [Birthday Treat]",
    "treat_fantasy_desc": "Ciepły, darmowy wypiek z miodem i figami prosto z pieca karczmy — prezent na koszt lokalu z okazji urodzin.",
    "treat_modern_name": "Rzemieślniczy Kawałek Tortu [Birthday Treat]",
    "treat_modern_desc": "Darmowy kawałek warstwowego tortu cukierniczego z polewą waniliową w prezencie z okazji Twoich urodzin.",
    "treat_cyberpunk_name": "Synt-Jagodowy Parfait [Birthday Treat]",
    "treat_cyberpunk_desc": "Darmowy bioluminescencyjny deser ufundowany przez baristę przy ladzie z okazji Twoich urodzin.",
    "treat_sci_fi_name": "Hydro-Nektarowe Ciastko [Birthday Treat]",
    "treat_sci_fi_desc": "Darmowy słodki specjał stacji wydany bez opłaty kredytowej z okazji Twoich urodzin.",
    "treat_post_apoc_name": "Miodowe Ciasto Racyjne [Birthday Treat]",
    "treat_post_apoc_desc": "Rzadki, darmowy słodki wypiek z ocalałego miodu na Twoje urodziny.",
    "treat_steampunk_name": "Karmelowa Eklerka Zegarmistrza [Birthday Treat]",
    "treat_steampunk_desc": "Darmowe ciastko kawiarniane oprószone przędzonym cukrem z okazji Twoich urodzin.",
    "gift_fantasy_name": "Sakiewka ze Wstążką",
    "gift_fantasy_desc": "Starannie uszyty woreczek pamiątkowy z aromatycznymi ziołami, płatkami i ręcznie pisaną kartką urodzinową.",
    "gift_modern_name": "Zapakowane Pudełeczko Pamiątkowe",
    "gift_modern_desc": "Elegancko zapakowany drobiazg z ciepłą, ręcznie wypisaną kartką urodzinową pod wstążką.",
    "gift_cyberpunk_name": "Pudełko Holo-Wstążkowe",
    "gift_cyberpunk_desc": "Kompaktowe matowe etui z migoczącą wstążką i osobistym nagraniem życzeń urodzinowych.",
    "gift_sci_fi_name": "Grawerowane Etui Pamiątkowe",
    "gift_sci_fi_desc": "Kieszonkowe etui ze stopu pamiątkowego z wygrawerowanymi ciepłymi życzeniami urodzinowymi.",
    "gift_post_apoc_name": "Przewiązana Puszka Pamiątkowa",
    "gift_post_apoc_desc": "Wypolerowana puszka przewiązana sznurkiem, kryjąca rzadki smakołyk i życzenia urodzinowe.",
    "gift_steampunk_name": "Filigranowe Puzderko Pamiątkowe",
    "gift_steampunk_desc": "Małe mosiężne puzderko przewiązane aksamitną wstążką wraz z kartką urodzinową.",
    "op_classes_suspended": "Lekcje zawieszone",
    "op_campus_open_visitors": "Kampus otwarty dla gości",
    "op_extended_hours_until": "Wydłużone godziny do {time}",
    "op_storm_shelter_advisory": "Ostrzeżenie o schronieniu burzowym",
    "op_weather_front": "Front pogodowy: {front}",
    "op_festival_eve_prep": "Przygotowania w przeddzień święta",
    "op_morning_after_late_start": "Późniejszy poranny start",
    "op_seasonal_venue_pivot": "Zimowe przeniesienie lokali",
    "op_sunset_curfew": "Godzina policyjna o zmierzchu ({time})",
    "festival_dm_fallback": "Dziś odbywa się {festival} — mam nadzieję, że znajdziesz chwilę, by się tym nacieszyć!",
    "npc_birthday_reminder_dm": "Małe przypomnienie: dziś są urodziny {name}, jeśli chcesz wpaść lub przynieść prezent!",
    "npc_birthday_self_dm": "Hej, właśnie uświadomiłem sobie, że mam dziś urodziny — daj znać, jeśli masz czas się spotkać!",
    "birthday_dropby_visit_label": "Wpadam z prezentem urodzinowym",
    "winter_off_season_label": "Zimowa przerwa sezonowa",
    "winter_off_season_closed_badge": "Zamknięte (Zimowa przerwa sezonowa)",
    "winter_off_season_quiet_badge": "Poza sezonem (Cicho)",
    "winter_off_season_seaside_reason": "Nadmorska Chatka Zamknięta (Zimowa przerwa sezonowa)",
    "winter_off_season_pool_reason": "Basen Zamknięty (Zimowa przerwa sezonowa)",
    "winter_off_season_quiet_reason": "Zimowa przerwa sezonowa (Cicho)",
}

NPC_DRIVE_LABELS = {
    "wants_romance": "Pragnie romansu",
    "lustful": "Rozpalone pożądanie",
    "afterglow": "Błoga poświata",
}

INTIMACY_STAGE_LABELS = {
    "soft_romance": "Delikatny romans",
    "charged": "Napięcie zmysłowe",
    "early_intimacy": "Początek zbliżenia",
    "foreplay": "Gra wstępna",
    "intercourse": "Stosunek",
    "aftercare": "Czułość po zbliżeniu",
}

INTIMATE_AXIS_LABELS = {
    "openness": {
        "modest": "Skromność — Wysoka bariera wstydu; wyłącznie romantyczna więź do czasu głębokiego zaufania",
        "reserved": "Powściągliwość — Ceni odpowiedni moment na osobności; swobodna, gdy rozkwitnie wzajemne uczucie",
        "bold": "Śmiałość — Otwarcie flirtuje i nie kryje swobody w podejściu, niezależnie od przeszłych doświadczeń",
        "shameless": "Bezwstydność — Brak jakichkolwiek hamulców w słowach; prowokująca, bezpośrednia i spragniona",
    },
    "demeanor": {
        "witty": "Dowcipna — Lekkie przekomarzanie, szybkie uśmiechy i ciepły humor między dotykami",
        "tender": "Czuła — Ciche szepty, kojące ciepło i głęboka bliskość emocjonalna",
        "composed": "Opanowana — Spokojna, pewna siebie powściągliwość i wyważony, niski ton głosu",
        "ardent": "Żarliwa — Bez tchu, pełna ekspresji i nieukrywanej namiętności w głosie",
        "candid": "Szczera — Prosta, bezpośrednia otwartość nazywająca wprost uczucia i pragnienia",
        "bashful": "Nieśmiała — Ujmująca, łatwo się płoszy i z wdziękiem milknie przed wyznaniem",
        "sultry": "Zmysłowa — Powolny, ochrypły urok i magnetyczna pewność siebie spod przymrużonych powiek",
    },
    "dynamic": {
        "commanding": "Dominująca — Przejmuje fizyczną inicjatywę, obejmuje kontrolę i narzuca rytm",
        "provocateur": "Prowokująca — Przekracza granice, podsyca napięcie i sprawdza, czy dotrzymasz jej kroku",
        "surrendering": "Uległa — Pragnie oddać kontrolę pewnemu siebie partnerowi, który poprowadzi tempo",
        "voracious": "Nienasycona — Niesłabnący głód w zaciszu, pragnący długiej wytrzymałości i kolejnych zbliżeń",
        "unhurried": "Niespieszna — Delektuje się powolnym budowaniem napięcia, czułością i łagodnym tempem",
        "devoted": "Oddana — Rozkwita w uważnym dawaniu i stawianiu rozkoszy partnera na pierwszym miejscu",
        "reciprocal": "Wzajemna — Zharmonizowana wymiana, płynnie przechodząca między prowadzeniem a poddawaniem się",
    },
}

ACADEMIC_STRINGS = {
    "nav_academics": "Nauka",
    "academic_main_badge": "Główny Wątek Szkolny",
    "academic_year_title": "Rok Szkolny",
    "slot_extra": "Dodatkowy wysiłek",
    "slot_attended": "Obecność",
    "slot_daydream": "Rozkojarzenie",
    "slot_excused": "Usprawiedliwione",
    "slot_skipped": "Opuszczone",
    "slot_waived": "Zwolnione",
    "slot_pending": "Oczekujące",
    "load_error": "Nie udało się wczytać dziennika ocen.",
    "loading": "Wczytywanie akt szkolnych...",
    "unavailable": "Akta szkolne są niedostępne w tej sesji.",
    "morning_slot": "Poranne zajęcia",
    "afternoon_slot": "Popołudniowe zajęcia",
    "exam_paper_n": "Arkusz {number}",
    "year_n": "Rok {year}",
    "term_n": "Semestr {term}",
    "school_break": "Przerwa szkolna",
    "exam_day_now": "Dzień egzaminu",
    "days_to_exam": "Egzamin za {days} dn.",
    "studied_today": "Dzisiaj powtarzano materiał",
    "not_studied_today": "Brak nauki dzisiaj",
    "excused_passes": "Zwolnienia: {count}",
    "att_on_time": "Na czas",
    "att_late": "Spóźnienia",
    "att_excused": "Usprawiedl.",
    "att_skipped": "Wagary",
    "timetable_heading": "Dzisiejszy plan zajęć",
    "exam_schedule_badge": "Harmonogram egzaminów",
    "terms_heading": "Semestry",
    "term_short": "S{term}",
    "active_arc": "Aktywny wątek semestru",
    "campus_scars": "Piętna kampusu",
    "past_years": "Świadectwa z ubiegłych lat",
    "leaderboard_heading": "Ranking klasy wychowawczej",
    "student_count": "{count} uczniów",
    "rank_up": "Awans w rankingu",
    "rank_down": "Spadek w rankingu",
    "rank_steady": "Bez zmian w rankingu",
    "you": "Ty",
    "status_suspended": "Zawieszenie",
    "scar_status_active": "Aktywne",
    "student_fallback": "Uczeń",
    "snow_closure_notice": "Zamknięcie z powodu śnieżycy — komunikacja stoi w zaspach, dzisiejsze zajęcia zostały odwołane.",
    "peerpulse_rank_one": "Przewrót w tabeli: {who} trafia właśnie na 1. miejsce w klasie! Połowa klasy chce pożyczyć notatki.",
    "peerpulse_bottom_three": "Ciężki tydzień na tablicy wyników — mówi się, że {who} ląduje w ostatniej trójce klasy. Pora na zakuwanie w bibliotece.",
    "peerpulse_report_card": "Wykazy ocen za semestr {term}{grade_note} zostały wywieszone — tłum już tłoczy się przed tablicą.",
    "peerpulse_snow_closure": "Obfite nocne opady śniegu sparaliżowały lokalną komunikację — lekcje odwołane z powodu nagłego dnia śnieżnego!",
    "peerpulse_scar_early_curfew": "Bramy zamykają się punktualnie o 17:00 w ramach nowej godziny policyjnej — wszyscy wybiegają przed rozpoczęciem patroli.",
    "peerpulse_scar_condemned_wing": "Na zamkniętym skrzydle szkoły zawisły dziś kłódki i żółta taśma. Nikt nie zgadza się co do przyczyny.",
    "peerpulse_scar_club_lockout": "Wszystkie sale kółek zostały bezterminowo zamknięte po kryzysie semestralnym — przewodniczący szukają nowego miejsca spotkań.",
    "peerpulse_scar_conduct_crackdown": "Grono pedagogiczne rozpoczęło w tym tygodniu ostre kontrole dyscyplinarne — zero tolerancji dla spóźnień i wagarów.",
}

SCHOOL_BANNER_STRINGS = {
    "someone": "Ktoś",
    "conflict_warning": "Koliduje ze spotkaniem z {name} o {time}",
    "study_button": "Nauka do semestru ({minutes}m)",
    "study_header": "Samodzielna nauka",
    "paper_morning": "Poranny arkusz główny",
    "paper_afternoon": "Popołudniowy arkusz praktyczny",
    "exam_focus": "Skupienie",
    "exam_steady": "Spokojne tempo",
    "exam_gamble": "Ryzyko",
    "paper_n": "Arkusz {number}",
    "final_exam": "Egzamin końcowy",
    "late_penalty": "Spóźnienie (-1 pkt)",
    "on_time": "Na czas",
    "minutes_left": "Zostało {minutes}m",
    "off_campus_rush": "Poza kampusem — pędź na teren szkoły",
    "extra_effort": "Dodatkowy wysiłek",
    "regular_effort": "Zwykłe zaangażowanie",
    "daydream": "Bujanie w obłokach",
    "period_n": "Blok {slot}",
    "conduct_crackdown": "Zaostrzona dyscyplina",
    "excused_pass": "Użyj zwolnienia",
}

SOCIAL_OVERHAUL_LABELS = {
    "traits": {
        "outgoing": "Towarzyski",
        "reserved": "Powściągliwy",
        "easygoing": "Wyluzowany",
    },
    "hobbies": {
        "reading": "Czytanie",
        "sketching_art": "Szkicowanie i sztuka",
        "music_performance": "Muzyka i występy",
        "athletics_sparring": "Sport i sparingi",
        "cooking_baking": "Gotowanie i pieczenie",
        "tinkering_crafts": "Majsterkowanie i rzemiosło",
        "gaming_arcades": "Gry i automaty",
        "stargazing_outdoors": "Obserwacja gwiazd i plener",
        "alchemy_brewing": "Alchemia i warzenie",
        "coding_netrunning": "Programowanie i netrunning",
        "research_mysteries": "Badanie tajemnic",
        "cafe_hopping": "Odwiedzanie kawiarni",
        "meditation_shrine": "Medytacja i wizyty w chramie",
        "street_exploration": "Odkrywanie miasta",
    },
    "topics": {
        "books_lore": "Książki, historia i lore",
        "food_drink": "Jedzenie, gotowanie i napoje",
        "art_music": "Sztuka, muzyka i występy",
        "sports_training": "Sport, kondycja i sparingi",
        "craft_tech_magic": "Rzemiosło, technologia i teoria magii",
        "games_hobbies": "Gry, łamigłówki i rozrywka",
        "local_gossip": "Lokalne plotki i nowinki",
        "mysteries_rumors": "Tajemnice, sekrety i dziwne plotki",
        "nature_travel": "Natura, niebo i podróże",
        "philosophy_duty": "Ambicje, obowiązek i ideały",
        "romance_relationships": "Romans, zauroczenia i relacje",
        "rules_politics": "Zasady, władza i lokalna polityka",
        "urban_legends_folklore": "Miejskie legendy i folklor",
        "anomalies_occult": "Anomalie i okultyzm",
        "spirit_folklore_creatures": "Dwory duchów i istoty z legend",
    },
    "topic_context_fantasy": {
        "anomalies_occult": "Istoty arkany i wiedza o paktach",
    },
    "weather_groups": {
        "sunny_clear": "Słoneczna i czysta pogoda",
        "breeze_mild": "Łagodna, wietrzna aura",
        "fog_overcast": "Mgła i zachmurzenie",
        "rain_storms": "Deszcz i burze",
        "snow_cold": "Śnieg i rześki mróz",
    },
    "social_categories": {
        "friendly": "Przyjaźnie",
        "funny": "Zabawnie",
        "deep": "Głęboko",
        "flirty": "Zalotnie",
        "lewd": "Frywolnie",
        "bold": "Śmiało",
        "quest": "Zadanie",
        "utility": "Praktyczne",
        "exit": "Pożegnanie",
    },
    "energy_bands": {
        "lively": "Żywiołowy",
        "engaged": "Zaangażowany",
        "winding_down": "Wyciszający się",
        "drained": "Wyczerpany",
    },
    "vibe_tiers": {
        "clicking": "Świetna chemia",
        "warm": "Ciepła atmosfera",
        "casual": "Swobodnie",
        "awkward": "Niezręcznie",
    },
    "pills": {
        "hobby_unlocked": "Odkryto hobby",
        "liked_topic_unlocked": "Odkryto ulubiony temat",
        "disliked_topic_unlocked": "Odkryto niechciany temat",
        "seasonal_taste_unlocked": "Odkryto upodobanie sezonowe",
        "second_wind": "Drugi oddech",
        "milestone_gate_close_friend": "Więź gotowa na kolejny krok",
        "milestone_gate_confidant": "Najgłębsza więź czeka",
        "extended_stay_energy_depleted": "Dodatkowy czas dobiegł końca",
    },
    "settings": {
        "show_social_meter": "Pokaż pasek energii towarzyskiej i licznik czasu",
        "show_social_meter_desc": "Wyświetlaj pasek energii towarzyskiej i odliczanie dodatkowego czasu podczas rozmów",
    },
}

COMBAT_CLASSIFIER_KEYWORDS = {
    "quick": (
        "szybki", "szybko", "pchnięcie", "szybkie cięcie", "błyskawicz",
        "krótki cios", "zwinny", "żądło", "dźgnięcie",
    ),
    "defend": (
        "schowaj", "ukryj", "osłoń", "osłona", "osłoną", "blok", "blokuj",
        "unik", "unikaj", "garda", "obrona", "broń się", "schyl",
        "za ladą", "za osłoną", "zasłona", "tarcza", "paruj",
    ),
    "heavy": (
        "potężny", "potężnie", "zamach", "zmiażdż", "uderzenie z góry",
        "rozłup", "szarża", "ciężki", "ciężko", "z całej siły", "gruchoczący",
    ),
    "flee": (
        "uciekaj", "uciec", "uciekam", "ucieczka", "odwrót", "wycofaj",
        "wycofuję", "wiej", "zmykam",
    ),
    "magic": (
        "rzuć czar", "rzucam czar", "czar", "zaklęcie", "magia", "ognista strzała",
        "ognista kula", "pocisk cienia", "lodowy odłamek", "uzdrowienie", "klątwa",
        "szybkie rzucenie", "błyskawiczny czar", "rzut szybki", "natychmiastowy czar",
        "przeciążenie", "przeładowanie", "wzmożony czar", "potężne rzucenie",
        "kolec umysłu", "iskra blasku", "jadowita strzałka",
    ),
    "parley": (
        "rozmawiaj", "negocjuj", "uspokój", "pertraktuj", "poddaj",
        "przekonaj", "rozmowa", "rozejm", "zaczep", "prowokuj",
    ),
    "item": (
        "użyj", "wypij", "rzuć", "zastosuj", "nałóż", "bandaż",
        "mikstura", "eliksir", "flakon", "granat",
    ),
}

COMBAT_BRIDGE_LABELS = {
    "mod.weather_active": "Pogoda",
    "mod.wet": "Przemoczony",
    "mod.study_fatigue": "Zmęczenie nauką",
    "mod.mental_burnout": "Wypalenie umysłowe",
    "mod.refreshed_mind": "Wypoczęty umysł",
    "mod.ambush": "Zaskoczenie zasadzką",
    "mod.combat_vanished": "Zniknięcie",
    "mod.hidden": "Ukryta zasadzka",
    "mod.cover": "Osłona",
    "mod.cover_light": "Lekka osłona",
    "mod.cover_heavy": "Ciężka osłona",
    "mod.prone": "Powalony",
    "mod.restrained": "Unieruchomiony",
    "mod.low_light": "Słabe oświetlenie",
    "mod.acoustic_alert": "Alarm akustyczny",
    "mod.brace_take_cover": "Zaprzyj się i skryj za: {prop}",
    "mod.break_free": "Wyrwij się",
    "mod.synergy_followup": "Zaufana synergia",
    "mod.guardian_intercept": "Przechwycenie strażnika",
    "mod.morale_parley": "Przewaga moralna",
    "mod.composure_buffer": "Opanowanie po walce",
    "mod.tactical_intel": "Rozpoznanie taktyczne",
    "mod.masked_identity": "Zamaskowana tożsamość",
    "mod.authority_standing": "Autorytet frakcji",
    "impact.camaraderie": "Braterstwo drużyny (+{amount})",
    "impact.synergy_followup": "Atak synergii zaufanego towarzysza",
    "impact.guardian_intercept": "Oddane przechwycenie strażnika",
    "impact.hospital_checkin_dm": "Wiadomość kontrolna ze szpitala",
    "impact.composure_buffer": "Chwila wytchnienia po walce",
    "impact.garment_wear": "Stan ubioru i opanowania",
    "impact.acoustic_alert": "Podniesiono alarm akustyczny",
    "impact.tactical_intel": "Dane wywiadowcze z tablicy spraw",
    "impact.witness_rumor": "Świadkowie roznieśli pogłoski o walce",
    "impact.witness_crime": "Świadkowie zgłosili przestępstwo",
    "impact.peerpulse_buzz": "Echa starcia na PeerPulse",
    "impact.threat_clock_up": "Zegar zagrożenia przyspieszył (+1)",
    "impact.threat_clock_down": "Zegar zagrożenia cofnięty (-1)",
    "impact.medical_excuse": "Złożono szkolne zwolnienie lekarskie",
    "dm.hospital_checkin": "Hej — słyszałem, że wyciągnięto cię z tamtej walki i trafiłeś na oddział w: {location}. Odpocznij i daj znać, jak staniesz na nogi.",
    "peerpulse.combat_notable": "Wieści z {location}: właśnie zakończyło się głośne starcie i wszyscy wciąż komentują jego przebieg.",
    "peerpulse.combat_extraction": "Podobno ktoś musiał dziś pilnie trafić do {location} po ciężkim starciu — oby szybko wrócił do sił.",
}

QUALITY_LABELS_BY_GENRE = {
    "fantasy": {
        "gear": {"crude": "Prymitywny", "standard": "Standardowy", "fine": "Kunsztowny", "masterwork": "Mistrzowski"},
        "clothing": {"crude": "Samodziałowy", "standard": "Standardowy", "fine": "Krawiecki", "masterwork": "Królewski krój"},
    },
    "modern": {
        "gear": {"crude": "Z demobilu", "standard": "Fabryczny", "fine": "Wyczynowy", "masterwork": "Na zamówienie"},
        "clothing": {"crude": "Z drugiej ręki", "standard": "Codzienny", "fine": "Butikowy", "masterwork": "Rzemieślniczy"},
    },
    "high_school": {
        "gear": {"crude": "Z demobilu", "standard": "Fabryczny", "fine": "Wyczynowy", "masterwork": "Na zamówienie"},
        "clothing": {"crude": "Z drugiej ręki", "standard": "Codzienny", "fine": "Butikowy", "masterwork": "Rzemieślniczy"},
        "props": {"crude": "Budżetowy", "standard": "Codzienny", "fine": "Premium", "masterwork": "Rzemieślniczy"},
    },
    "sci_fi": {
        "gear": {"crude": "Złożony ze złomu", "standard": "Wojskowy", "fine": "Skalibrowany", "masterwork": "Prototyp Apex"},
        "clothing": {"crude": "Uliczny", "standard": "Zwykły krój", "fine": "Linia projektanta", "masterwork": "Sygnowana kolekcja"},
    },
    "steampunk": {
        "gear": {"crude": "Zgrubny odlew", "standard": "Warsztatowy", "fine": "Zegarowy", "masterwork": "Arcymistrza"},
        "clothing": {"crude": "Zwykły splot", "standard": "Pasmanteryjny", "fine": "Szyty na miarę", "masterwork": "Salonowy"},
    },
    "nuclear_post_apocalypse": {
        "gear": {"crude": "Prowizoryczny", "standard": "Odzyskany", "fine": "Wzmocniony", "masterwork": "Przedwojenny ideał"},
        "clothing": {"crude": "Łatany", "standard": "Znaleziony", "fine": "Naprawiony", "masterwork": "Skarb Krypty"},
    },
}

ENCHANTMENT_LABELS_BY_GENRE = {
    "fantasy": {
        "none": "Niezaklęty",
        "minor": "Pomniejsze zaklęcie",
        "major": "Potężne zaklęcie",
        "mythic": "Mityczny relikt",
    },
    "steampunk": {
        "none": "Nienasycony",
        "minor": "Muśnięty eterem",
        "major": "Nasycony eterem",
        "mythic": "Eteryczne arcydzieło",
    },
    "anomalous": {
        "none": "Zwykły",
        "minor": "Stopień III — Utajony",
        "major": "Stopień II — Rezonujący",
        "mythic": "Stopień I — Suwerenny",
    },
    "non_magic": {
        "none": "Zwykły",
        "minor": "Zwykły",
        "major": "Zwykły",
        "mythic": "Zwykły",
    },
}

WEAPON_ARCHETYPE_LABELS = {
    "arming_sword": "Miecz jednoręczny",
    "bastard_sword": "Miecz półtoraręczny",
    "pollaxe": "Topór drzewcowy",
}

EQUIPMENT_UI_LABELS = {
    "stance_versatile_braced": "Chwyt oburącz podparty",
    "projectile_base": "Baza pocisku",
    "noise": "Hałas",
    "concealment": "Ukrycie",
    "thermal_insulated": "Ocieplane",
    "thermal_breathable": "Przewiewne",
    "thermal_rainproof": "Przeciwdeszczowe",
    "thermal_hazard_seal": "Uszczelnione",
    "visibility_concealable": "Łatwe do ukrycia",
    "visibility_overt_light": "Widoczne (Lekkie)",
    "visibility_overt_heavy": "Widoczne (Ciężkie)",
    "melee_power": "Siła wręcz",
    "ranged_power": "Siła dystansowa",
    "melee_mult": "Mnożnik wręcz",
    "style": "Styl",
    "carry_bonus": "Premia udźwigu",
    "study_focus": "Skupienie w nauce",
    "purified_relic": "Oczyszczony relikt",
    "cursed_relic": "Przeklęty relikt",
    "signature_passive": "Efekt sygnaturowy",
    "anomalous_passives": "Pasywy anomalii",
    "granted_spell": "Przyznane zaklęcie",
    "mod_slots": "Mody {used}/{max}",
    "installed_mods": "Zamontowane modyfikacje",
    "grouped_wards": "Osłony grupowe",
    "elemental_resistances": "Odporności na żywioły",
    "wards_passives_title": "Osłony, odporności i pasywy",
    "grouped_wards_label": "Osłony grupowe",
    "elemental_resistances_label": "Odporności na żywioły",
    "regen_label": "Regeneracja",
    "status_resistances_label": "Odporności na statusy",
    "active_passives_label": "Aktywne pasywy ekwipunku",
    "cursed_warnings_label": "Ostrzeżenia o przeklętych reliktach",
    "no_wards_or_passives": "Brak aktywnych osłon, odporności ani pasywów ekwipunku.",
    "buildcraft_stats_label": "Statystyki bojowe buildcraftu",
}

WORKSHOP_UI_LABELS = {
    "tab": "Warsztat",
    "title": "Warsztat Rzemieślniczy",
    "subtitle": "Doskonal kunszt, nastrajaj zaklęcia lub oczyszczaj klątwy.",
    "all_eligible": "Wszystkie kwalifikujące",
    "equipped": "Założone",
    "backpack": "Plecak",
    "upgrade_quality": "Ulepsz jakość",
    "upgrade_enchantment": "Ulepsz zaklęcie",
    "reattune": "Przenastrój",
    "reforge_affix": "Przekuj afiks",
    "switch_passive": "Zmień pasyw",
    "cleanse_curse": "Oczyść klątwę",
    "rename": "Zmień nazwę",
    "theme_fire": "Ogień",
    "theme_ice": "Lód",
    "theme_shock": "Porażenie",
    "theme_poison": "Trucizna",
    "theme_holy": "Świętość",
    "theme_dark": "Mrok",
    "theme_earth": "Ziemia",
    "theme_water": "Woda",
    "theme_wind": "Wiatr",
    "theme_arcane": "Arkana",
    "theme_defense": "Obrona",
    "theme_agility": "Zwinność",
    "theme_electric": "Elektryczność",
    "theme_bio": "Bio",
    "theme_aether": "Eter",
    "theme_physical": "Fizyczny",
    "before": "Przed",
    "after": "Po",
    "cost": "Koszt",
    "discount": "Zniżka",
    "apply": "Zastosuj",
    "capped": "Limit miejsca",
    "max_reached": "Osiągnięto maksimum",
    "locked": "Zablokowane",
    "empty": "Brak kwalifikującego się ekwipunku w ekwipunku.",
    "no_themes": "Brak dostępnych motywów zaklęć.",
    "rename_placeholder": "Wpisz własną nazwę...",
    "rename_save": "Zapisz nazwę",
    "rename_unlocked_hint": "Zmiana nazwy odblokowana od jakości Mistrzowskiej (Q4) lub Mitycznej (E3).",
    "magic_disabled_note": "Magiczne ulepszenia są wyłączone w tym scenariuszu.",
    "confirm_failed": "Ulepszenie w warsztacie nie powiodło się.",
    "success": "Ulepszenie warsztatowe zastosowane!",
    "curse_cleansed": "Klątwa oczyszczona!",
    "pact_bound_locked": "Przedmioty związane paktem nie mogą być modyfikowane w warsztacie.",
    "quest_locked": "Przedmioty fabularne nie mogą być modyfikowane w warsztacie.",
    "relic_locked": "Kanoniczne relikty folkloru blokują żywioł i poziom zaklęcia.",
    "phone_disabled": "Warsztaty są dostępne wyłącznie osobiście w fizycznych lokacjach.",
    "closed_venue": "Warsztat jest zamknięty poza godzinami otwarcia.",
    "theme_psychic": "Psychika",
    "install_mod": "Zamontuj modyfikację",
    "remove_mod": "Zdejmij modyfikację",
    "mods_will_be_stripped": "Przebudzenie przedmiotu usuwa zamontowane modyfikacje i zalicza 50% zapłaconego kosztu.",
    "mod_refund_exceeds_fee": "Zwrot za modyfikacje przekracza opłatę; koszt ulepszenia jest ograniczony do 0.",
    "legacy_affixes_will_reroll": "Starsze afiksy zaklęcia zostaną ponownie wylosowane przy przenastrojeniu.",
    "mods_title": "Modyfikacje i dodatki",
    "mod_slots": "Mody {used}/{max}",
    "no_mods_installed": "Brak zamontowanych modyfikacji.",
    "no_compatible_mods": "Brak kompatybilnych modyfikacji.",
    "mod_refund_preview": "Zwrot: +{amount}",
    "mod_group_occupied": "Grupa montażowa zajęta",
    "conversion_mod_conflict": "Dozwolona tylko jedna modyfikacja konwersji żywiołu",
    "added_affixes": "Dodane afiksy",
    "removed_affixes": "Usunięte afiksy",
    "signature_passive_preview": "Podgląd efektu sygnaturowego",
    "mod_installed": "Modyfikacja zamontowana!",
    "mod_removed": "Modyfikacja zdjęta!",
    "choose_affix": "Wybierz afiks",
    "choose_passive": "Wybierz ścieżkę pasywu",
    "replace_affix": "Afiks do zastąpienia",
    "passive_switched": "Przełączono efekt sygnaturowy!",
    "affix_reforged": "Przekuto afiks!",
    "current_branch": "Obecna ścieżka",
    "branch_a": "Ścieżka A",
    "branch_b": "Ścieżka B",
    "coexists_note": "Modyfikacje i zaklęcia współistnieją na tym przedmiocie (maks. 1 źródło konwersji żywiołu).",
    "legacy_reforge_hint": "Przenastrój ten starszy przedmiot raz, aby zmigrować jego afiksy do przekucia",
}

ELEMENT_LABELS = {
    "physical": "Fizyczny",
    "ballistic": "Balistyczny",
    "explosive": "Wybuchowy",
    "energy": "Energia",
    "fire": "Ogień",
    "water": "Woda",
    "wind": "Wiatr",
    "earth": "Ziemia",
    "ice": "Lód",
    "electric": "Elektryczność",
    "bio": "Bio",
    "arcane": "Arkana",
    "holy": "Świętość",
    "dark": "Mrok",
    "psychic": "Psychika",
    "lightning": "Błyskawica",
    "arc_emp": "Łuk / EMP",
    "poison": "Trucizna",
    "toxin": "Toksyna",
    "aether": "Eter",
    "cognito": "Kognito",
    "neural": "Neuronowy",
    "frost": "Mróz",
    "cryo": "Krio",
}

SCANDAL_STRINGS = {
    "scandal_kin_exposed": "{witness} właśnie widział(a) {player} i {partner} zdecydowanie za blisko w {location} — wszyscy są wstrząśnięci, że rodzeństwo przekroczyło tę granicę!",
    "scandal_authority_exposed": "Wieść szybko się rozchodzi: {witness} przyłapał(a) {player} na niestosownym romansie z {partner} w {location}. Przełożeni są wściekli.",
    "scandal_rival_exposed": "Plotki o zdradzie wybuchły po tym, jak {witness} dostrzegł(a) {player} na potajemnym spotkaniu z {partner} w {location} — rywalizujące frakcje mówią o zdradzie!",
    "scandal_infidelity_exposed": "Wielka afera: {witness} przyłapał(a) {player} na potajemnych schadzkach z {partner} w {location} za plecami obecnego partnera!",
    "hush_secret_label": "Ucisz {witness} w sprawie ciebie i {partner} (Przysięga milczenia)",
}

GROUPED_WARD_LABELS = {
    "thermal_ward": "Osłona termiczna",
    "storm_ward": "Osłona burzowa",
    "terra_ward": "Osłona ziemi",
    "hazard_ward": "Osłona skażeniowa",
    "astral_ward": "Osłona astralna",
}

AFFIX_LABELS = {
    "atk_pct": "Atak %",
    "matk_pct": "Mag. atak %",
    "acc": "Celność",
    "macc": "Celność zaklęć",
    "crit": "Szansa kryt.",
    "crit_damage": "Obrażenia kryt.",
    "execute_bonus": "Premia egzekucji",
    "bleed_chance": "Szansa krwawienia",
    "first_strike_crit": "Kryt pierwszego uderzenia",
    "spell_crit_bonus": "Kryt zaklęć",
    "fire_convert": "Konwersja ognia",
    "water_convert": "Konwersja wody",
    "wind_convert": "Konwersja wiatru",
    "earth_convert": "Konwersja ziemi",
    "ice_convert": "Konwersja lodu",
    "electric_convert": "Konwersja elektryczna",
    "bio_convert": "Konwersja bio",
    "arcane_convert": "Konwersja arkanów",
    "holy_convert": "Konwersja święta",
    "dark_convert": "Konwersja mroku",
    "psychic_convert": "Konwersja psychiczna",
    "armor_penetration": "Przebicie pancerza",
    "poise_shred": "Rozbicie równowagi",
    "lifesteal": "Kradzież życia",
    "ambush_bonus": "Premia zasadzki",
    "elemental_amp": "Wzmocnienie żywiołu",
    "init_mod": "Inicjatywa",
    "stun_res": "Odporność na ogłuszenie",
    "knockdown_res": "Odporność na powalenie",
    "hazard_res": "Odporność na skażenie",
    "dt_bonus": "Fizyczne DT",
    "magic_dt": "Magiczne DT",
    "eva": "Unik",
    "block_chance": "Szansa bloku",
    "counter_thorns": "Kontra cierni",
    "riposte_chance": "Szansa riposty",
    "guard_bonus": "Premia gardy",
    "status_duration": "Czas trwania statusu",
    "thermal_ward": "Osłona termiczna",
    "storm_ward": "Osłona burzowa",
    "terra_ward": "Osłona ziemi",
    "hazard_ward": "Osłona skażeniowa",
    "astral_ward": "Osłona astralna",
    "physical_res": "Odporność fizyczna",
    "omni_res": "Pełna odporność",
    "max_hp": "Maks. PŻ",
    "max_mp": "Maks. PM",
    "hp_regen": "Regeneracja PŻ",
    "mp_regen": "Regeneracja PM",
    "mp_on_hit": "PM przy trafieniu",
    "hp_on_kill": "PŻ za zabicie",
    "mp_on_kill": "PM za zabicie",
    "stealth": "Skradanie",
    "thermal_comfort": "Komfort termiczny",
    "cha": "Charyzma",
    "per": "Percepcja",
    "carry_bonus": "Udźwig",
}

MOD_LABELS = {
    "sound_suppressor": "Tłumik dźwięku",
    "recoil_compensator": "Kompensator odrzutu",
    "rifled_accelerator": "Czok / Akcelerator gwintowany",
    "reflex_sight": "Celownik kolimatorowy",
    "precision_scope": "Luneta precyzyjna / Smart",
    "thermal_targeter": "Celownik termowizyjny",
    "angled_foregrip": "Chwyt kątowy",
    "stabilizer_bipod": "Dwójnóg / Podpora stabilizująca",
    "underbarrel_shock_mount": "Podlufowy moduł wstrząsowy",
    "match_grade_receiver": "Komora zamkowa AP / Wyczynowa",
    "hair_trigger_cycling": "Spust sportowy / Szybki cykl",
    "arc_capacitor_core": "Rdzeń kondensatora łukowego / plazmy",
    "serrated_edge": "Ząbkowane / Mikro-ostrzone ostrze",
    "weighted_tungsten_core": "Obciążony rdzeń wolframowy",
    "monomolecular_arc_edge": "Ostrze monomolekularne / łukowe",
    "ergonomic_tac_wrap": "Ergonomiczna owijka taktyczna",
    "counterweighted_pommel": "Wyważona głowica",
    "matte_stealth_finish": "Matowe wykończenie maskujące",
    "bio_edge_treat": "Żrąca / Biologiczna powłoka ostrza",
    "ballistic_weave_layer": "Warstwa splotu balistycznego",
    "level_iv_ceramic_insert": "Wkład ceramiczny klasy IV",
    "anti_puncture_mesh": "Siatka antyprzebiciowa",
    "ablative_energy_plating": "Ablacyjne płyty energetyczne",
    "thermal_insulation_lining": "Podszewka termoizolacyjna",
    "nbc_bio_hazard_seal": "Uszczelka ABC / Bio-ochrona",
    "acoustic_dampening_mesh": "Siatka tłumiąca dźwięk",
    "faraday_surge_lining": "Podszewka Faradaya",
    "servo_assist_frame": "Rama serwomechanizmowa",
    "biometric_auto_injector": "Biometryczny auto-injektor",
    "active_camo_shroud": "Aktywna osłona kamuflująca",
    "tactical_hud_visor": "Taktyczny wizjer HUD",
    "reinforced_breacher_boss": "Wzmocnione umbo szturmowe",
    "flash_hider_shroud": "Osłona tłumika płomienia",
    "heavy_muzzle_brake": "Ciężki hamulec wylotowy",
    "bureau_telemetry_optic": "Optyka telemetryczna Biura",
    "brass_vernier_sight": "Mosiężny celownik noniuszowy",
    "tactical_laser_module": "Taktyczny moduł laserowy",
    "bayonet_lug_rig": "Zaczep bagnetowy",
    "overpressure_chamber": "Komora nadciśnieniowa",
    "clockwork_autoloader": "Zegarowy automat ładujący",
    "prismatic_focus_lens": "Pryzmatyczna soczewka skupiająca",
    "cryo_heatsink_shroud": "Kriogeniczna osłona radiatora",
    "overcharge_flux_coil": "Cewka przeciążenia strumienia",
    "cryo_phase_cell": "Ogniwo fazy kriogenicznej",
    "thermal_plasma_core": "Termiczny rdzeń plazmowy",
    "magnetic_recoil_gyro": "Magnetyczny żyroskop odrzutu",
    "composite_recurve_limbs": "Kompozytowe ramiona refleksyjne",
    "heavy_winch_drawstring": "Ciężka cięciwa kołowrotowa",
    "string_silencer_whiskers": "Tłumiki drgań cięciwy",
    "tension_cam_pulley": "Krążek napinający krzywki",
    "serrated_broadhead_rig": "Ząbkowany grot myśliwski",
    "weighted_balance_flutes": "Wyważone żłobienia balansowe",
    "clockwork_bolt_feeder": "Zegarowy podajnik bełtów",
    "aether_condenser_ring": "Pierścień kondensatora eteru",
    "voltaic_amplifier_coil": "Cewka wzmacniacza woltaicznego",
    "chronometer_focus_array": "Matryca ogniskująca chronometru",
    "insulated_brass_grip": "Izolowany uchwyt mosiężny",
    "fullered_executioner_edge": "Żłobione ostrze katowskie",
    "vibro_oscillator_core": "Rdzeń wibro-oscylatora",
    "kinetic_siphon_hilt": "Rękojeść syfonu kinetycznego",
    "blood_grooved_wrap": "Owijka ze zbroczem",
    "thermite_edge_filament": "Termitowy żarnik krawędzi",
    "hume_etched_ward_polish": "Poler ochronny trawiony Hume'em",
    "duelist_knuckle_guard": "Kosz ochronny pojedynkowicza",
    "spiked_parry_crossguard": "Kolczasty jelec parujący",
    "brass_gyro_counterguard": "Mosiężny jelec żyroskopowy",
    "reactive_thorn_studs": "Reaktywne kolce cierniowe",
    "riveted_boiler_plate": "Nitowana płyta kotłowa",
    "hume_baffle_laminate": "Laminat przegrody Hume'a",
    "kinetic_gel_padding": "Wyściółka z żelu kinetycznego",
    "aetheric_silk_underweave": "Podkład z eterycznego jedwabiu",
    "coolant_mesh_liner": "Chłodząca podszewka siatkowa",
    "adrenal_kill_stim": "Adrenalinowy stymulator bojowy",
    "aether_capacitor_pack": "Plecak kondensatora eteru",
    "auto_polarizing_visor": "Wizjer samopolaryzujący",
    "rebreather_scrubber_pod": "Moduł oczyszczacza oddechowego",
    "magnetic_grip_actuators": "Magnetyczne siłowniki chwytu",
    "weighted_knuckle_inserts": "Obciążone wkładki kostkowe",
    "pneumatic_stride_dampeners": "Pneumatyczne tłumiki kroku",
    "mag_lock_anchor_soles": "Magnetyczne podeszwy kotwiczące",
    "shock_bulwark_emitter": "Emiter wstrząsowy bastionu",
}

MOUNT_GROUP_LABELS = {
    "muzzle": "Lufa",
    "optic": "Optyka",
    "underbarrel": "Podlufowe",
    "internals": "Mechanizm",
    "emitter": "Emiter",
    "limbs_string": "Ramiona i cięciwa",
    "edge_core": "Ostrze i rdzeń",
    "grip": "Rękojeść",
    "coating": "Powłoka",
    "guard_hilt": "Jelec i rękojeść",
    "plating": "Opancerzenie",
    "lining": "Podszewka",
    "system": "System",
}

REACTION_LABELS = {
    "conductive_surge": "Przepięcie przewodzące",
    "flash_freeze": "Nagłe zamrożenie",
    "steam_burst": "Wybuch pary",
    "volatile_ignite": "Lotny zapłon",
    "shatter": "Roztrzaskanie",
}

COMBAT_CAST_MODE_KEYWORDS = {
    "snap": ("szybkie rzucenie", "błyskawiczny czar", "rzut szybki", "natychmiastowy czar", "szybki impuls"),
    "standard": ("standardowe rzucenie", "standardowe tempo"),
    "overcast": ("przeciążenie", "przeładowanie", "wzmożony czar", "potężne rzucenie", "overdrive"),
}

ARCANE_ART_LABELS = {
    "conduit": "Przewód",
    "bastion": "Bastion",
    "bane": "Klątwa",
    "noetics": "Noetyka",
    "calling": "Przywołanie",
    "flux": "Fluks",
    "aetherics": "Eteryka",
    "stabilizer": "Stabilizator",
    "corrosive": "Korozja",
    "mesmerics": "Mesmeryzm",
    "automata": "Automatyka",
    "chrono_steam": "Chrono-Para",
    "overload": "Przeciążenie",
    "firewall": "Zapora Sieciowa",
    "malware": "Złośliwy Kod",
    "neural": "Sieć Neuronowa",
    "proxies": "Drony Proxy",
    "overclock": "Podkręcenie",
}

METAMAGIC_RUNE_LABELS = {
    "vampiric": "Wampiryczny Dotyk",
    "sundering": "Rozbicie Pancerza",
    "empowered": "Wzmocnienie",
    "quickened": "Przyspieszenie",
    "twinned": "Rozdwojenie",
    "cleansing": "Oczyszczenie",
    "lingering": "Przedłużenie",
    "warded": "Ochronna Bariera",
    "decoy": "Zwierciadlany Fantom",
    "catalytic": "Katalizator",
    "seeking": "Naprowadzenie",
}

CAST_MODE_LABELS = {
    "snap": "Błysk",
    "standard": "Standard",
    "overcast": "Przeciążenie",
    "quick_pulse": "Szybki Impuls",
    "overdrive": "Przeciążenie Rezonansu",
    "cast_mode_label": "Tryb Rzucania",
    "resonance_tempo_label": "Tempo Rezonansu",
    "locked_standard": "Zablokowano na Standard",
}

OOC_MAGIC_MESSAGES = {
    "not_found": "Nie znaleziono definicji zaklęcia.",
    "not_learned": "Nie opanowano jeszcze tego zaklęcia.",
    "ultimate_combat_only": "Sygnaturowe Superumiejętności wymagają rezonansu bojowego i nie działają poza walką.",
    "pact_combat_only": "Przywołania Paktu Bytu są ograniczone do aktywnych starć.",
    "basic_combat_only": "Podstawowe uderzenia rezonansowe są dostępne wyłącznie w walce.",
    "mp_full": "Twoje rezerwy PM są już w pełni naładowane.",
    "meditation_cooldown": "Medytacja arkana wymaga chwili regeneracji przed kolejnym użyciem.",
    "scan_already_active": "Skan Rezonansu jest już uzbrojony i aktywny.",
    "insufficient_mp": "Za mało PM, aby rzucić to zaklęcie.",
    "cast_success": "Rzucono: {spell}.",
    "cast_blocked": "Nie można teraz rzucić zaklęcia.",
}

ANOMALOUS_MAGIC_LABELS = {
    "attr_holy": "Święty",
    "attr_dark": "Otchłanny",
    "attr_psychic": "Kognitywny",
    "break_holy": "Uświęcone Oczyszczenie",
    "break_dark": "Zaćmienie Otchłani",
    "break_psychic": "Pęknięcie Kognitywne",
    "keystone_holy": "Wielka Pieczęć Egzorcyzmu",
    "keystone_dark": "Głód Otchłani",
    "keystone_psychic": "Kognitywna Zapaść",
    "medium_ordnance_imbued": "Nasycono [{turns}t]",
    "medium_somatic_overdrive": "Przeciążenie [{turns}t]",
    "medium_resonance_focus": "Skupienie [{stacks}/3]",
    "medium_resonance_scan_active": "Skan Rezonansu Aktywny",
    "scan_revealed": "Skan Rezonansu ujawnił ukryte słabości: {weaknesses}.",
    "scan_primed": "Skan Rezonansu uzbrojony na następne starcie z anomalią.",
    "reattune_title": "Przenastrojenie Przebudzenia",
    "reattune_button": "Przenastrój Przebudzenie",
    "reattune_confirm": "Potwierdź przenastrojenie",
    "reattune_success": "Przebudzenie przenastrojono na: {attribute}.",
    "boss_overcast_telegraph": "Zapowiedziane Przeciążenie",
    "overcast_interrupted": "Przerwano Przeciążenie!",
}

CONSUMABLE_VERB_KEYWORDS = {
    "share": (
        "podziel się", "podzielić się", "poczęstuj", "poczęstować",
        "wypijmy razem", "zjedzmy razem", "zaproponuj drinka",
        "zaproponuj posiłek", "wznieś toast", "udostępnij posiłek",
    ),
    "coat": (
        "posmaruj", "nałóż powłokę", "natrzyj ostrze", "zatruj ostrze",
        "nasącz broń", "powlecz broń", "olejuj ostrze",
    ),
    "dose": (
        "dosyp", "dolej", "podaj potajemnie", "podrzuć do napoju",
        "zapraw napój", "uśpij",
    ),
    "throw": (
        "rzuć", "rzucam", "ciśnij", "wyrzuć", "zdetonuj",
        "rzuć granat", "rzuć bombę dymną",
    ),
    "eat_drink": (
        "zjedz", "jem", "jedz", "wypij", "piję", "pij",
        "łyknij", "przekąś", "skosztuj", "uczta", "sącz",
    ),
    "use": ("użyj", "używam", "zażyj", "wstrzyknij", "połknij"),
}

CONSUMABLE_SLOT_LABELS = {
    "meal": "Posiłek",
    "drink": "Napój",
    "elixir": "Eliksir",
    "coating": "Powłoka",
    "narrative": "Aura",
    "ooc_prep": "Poza walką",
    "quick_belt": "Szybki Pas",
}

CONSUMABLE_SUBROLE_LABELS = {
    "recovery": "Odnowa",
    "hybrid_recovery": "Odnowa mieszana",
    "remedy": "Odtrutka",
    "offense": "Atak",
    "defense": "Obrona",
    "mobility": "Mobilność",
    "precision": "Celność",
    "barrier": "Bariera",
    "sustain": "Regeneracja",
    "ward": "Ochrona Żywiołów",
    "mental_ward": "Ochrona Umysłu",
    "stealth": "Skrytość",
    "coating": "Powłoka",
    "weapon_coating": "Powłoka Broni",
    "aoe_damage": "Wybuch Obszarowy",
    "single_damage": "Uderzenie Celowane",
    "aoe_cc": "Zakłócenie",
    "stealth_escape": "Zasłona Dymna",
    "covert": "Skryte",
    "nsfw_narrative": "Intymne",
    "vitality": "Sycący Posiłek",
    "morale": "Słodkie Pocieszenie",
    "agility": "Lekkie Danie",
    "endurance": "Racja Podróżna",
    "luxury": "Wykwintna Uczta",
    "focus": "Napar Skupienia",
    "calm": "Napar Ziołowy",
    "refresh": "Chłodzący Napój",
    "comfort": "Ciepły Napój",
    "alcohol": "Trunki",
    "ceremonial": "Eliksir Rytualny",
}

CONSUMABLE_THERMAL_LABELS = {
    "warming": "Rozgrzewające",
    "cooling": "Chłodzące",
    "drying": "Osuszające",
}

CONSUMABLE_STATUS_LABELS = {
    "well_fed": "Najedzony",
    "refreshed": "Orzeźwiony",
    "focused": "Skupiony",
    "tipsy": "Podchmielony",
    "drunk": "Pijany",
    "drowsy": "Senny",
    "loosened": "Rozwiązany Język",
    "scent_masked": "Zamaskowany Zapach",
    "pheromone_aura": "Aura Feromonów",
    "relaxed_and_warm": "Odprężony i Rozgrzany",
    "aroused": "Podniecony",
    "asleep": "Uśpiony",
}

CONSUMABLE_FEEDBACK_TEMPLATES = {
    "combat_ooc_only": "Jedzenie i napoje można spożywać wyłącznie poza walką.",
    "share_success": "Podzielono się: {item} z {target}.",
    "share_loved": "Podzielono się: {item} z {target} — zachwyt!",
    "share_declined": "Smakujesz {item}, podczas gdy {target} grzecznie odmawia.",
    "share_cap_reached": "Podzielono się: {item} z {target} (czujesz odświeżenie).",
    "slot_replaced": "Zastąpiono {prev} przez {next}.",
    "covert_dose_success": "Po cichu dolano {item} osobie {target}.",
    "covert_dose_failed": "{target} przyłapał cię na próbie podania {item}!",
    "sobered_up": "Rozwiano upojenie i wyostrzono zmysły.",
    "study_shield_absorbed": "{drink} osłonił cię przed Zmęczeniem Nauką.",
}

CORE_ATTRIBUTE_LABELS = {
    "core_attributes": "Główne Atrybuty",
    "group_body": "Ciało",
    "group_mind": "Umysł",
    "group_fate": "Los",
    "STR": "Siła",
    "AGI": "Zręczność",
    "END": "Wytrzymałość",
    "INT": "Inteligencja",
    "PER": "Percepcja",
    "CHA": "Charyzma",
    "LUK": "Szczęście",
    "apex_badge": "APOGEUM",
    "retrain_attributes": "Przekuj Atrybuty",
    "threat_gap_formidable": "Groźny",
    "threat_gap_overwhelming": "Przytłaczający",
    "level_up_title": "Awans Poziomu!",
    "apex_eligible": "Dostępne Apogeum 11!"
}

APTITUDE_BUILD_LABELS = {
    "generalist": "Wszechstronny",
    "vanguard": "Awangarda",
    "duelist": "Pojedynkowicz",
    "sentinel": "Strażnik",
    "warlord": "Wódz",
    "battlemage": "Mag Bitewny",
    "brawler": "Zawadiaka",
    "skirmisher": "Harcownik",
    "scout": "Zwiadowca",
    "swashbuckler": "Szermierz",
    "spellblade": "Zaklęte Ostrze",
    "trickster": "Szalbierz",
    "warden": "Opiekun",
    "anchor": "Ostoja",
    "bastion_scholar": "Uczony Bastionu",
    "survivor": "Ocalały",
    "strategist": "Strateg",
    "diplomat": "Dyplomata",
    "prodigy": "Cudowne Dziecko",
    "envoy": "Wysłannik",
    "opportunist": "Oportunista",
    "charmer": "Uwodziciel",
    "apex_str": "Tytan",
    "apex_agi": "Fantom",
    "apex_end": "Niezłomny",
    "apex_int": "Arcyumysł",
    "apex_per": "Sokole Oko",
    "apex_cha": "Suweren",
    "apex_luk": "Wybraniec Losu"
}

ATTRIBUTE_ALLOCATION_MESSAGES = {
    "apex_confirm_required": "Wniebowstąpienie Apogeum 11 wymaga wyraźnego potwierdzenia.",
    "apex_level_locked": "Apogeum 11 wymaga poziomu {min_level} lub wyższego.",
    "apex_insufficient_points": "Apogeum 11 wymaga {cost} niewydanych punktów atrybutów.",
    "apex_already_claimed": "Inny atrybut zajął już jedyne miejsce Apogeum 11 tej postaci.",
    "in_combat_sim": "Nie można przekuć atrybutów w Symulatorze Walki.",
    "in_desire_room": "Nie można przekuć atrybutów w Komnacie Pragnień.",
    "in_combat": "Nie można przekuć atrybutów podczas aktywnej walki.",
    "not_in_safe_hub": "Przekucie jest dostępne tylko w bezpiecznym schronieniu (dom, klinika, świątynia, dojo, kwatera).",
    "insufficient_gold": "Za mało złota (wymagane {gold}G)."
}

ATTRIBUTE_BREAKPOINT_LABELS = {
    "str_4": {
        "title": "Pewny Chwyt",
        "combat": "+5% niszczenia równowagi i +5 miejsc w ekwipunku.",
        "non_combat": "+5 miejsc i +1 do testów Atletyki / WF."
    },
    "str_7": {
        "title": "Miażdżąca Siła",
        "combat": "+10% obrażeń ciężkiej broni i +10% odporności na powalenie.",
        "non_combat": "-15% zmęczenia fizycznego i +1 do testów Odważnych / Sportowych."
    },
    "str_10": {
        "title": "Kolos",
        "combat": "+10% przebicia pancerza ciężką bronią/wręcz i +15% odp. na zachwianie.",
        "non_combat": "+10 miejsc, łatwa praca fizyczna i +1 do Obecności Fizycznej."
    },
    "str_11": {
        "title": "Tytan",
        "combat": "+15% przebicia, zachwianie przy kryt. oraz +2 Zastraszanie/Odwaga.",
        "non_combat": "Dominuje próby fizyczne (+2 Atletyka/Odwaga/Zastraszanie)."
    },
    "agi_4": {
        "title": "Szybki Krok",
        "combat": "+6 Inicjatywy i +4 Uniku.",
        "non_combat": "-4 hałasu skradania i +1 do Zręcznej Riposty / Wykorzystania Chwili."
    },
    "agi_7": {
        "title": "Rozmycie",
        "combat": "8% szansy na cios drugą ręką i +10 skradania.",
        "non_combat": "+10 skradania i +1 do Ucieczki / Omijania Godziny Policyjnej."
    },
    "agi_10": {
        "title": "Strumień",
        "combat": "+12 Inicjatywy i +10% kryt. kontry po pierwszym uniku.",
        "non_combat": "-10% kosztu energii towarzyskiej przy przekomarzaniu."
    },
    "agi_11": {
        "title": "Fantom",
        "combat": "+35 Inicjatywy w 1. rundzie, +10 Uniku, 15% ciosu drugą ręką, +2 Skradanie/Ucieczka.",
        "non_combat": "Swobodne wyjście z niezręcznych scen i +2 Skradanie/Ucieczka."
    },
    "end_4": {
        "title": "Żelazne Płuca",
        "combat": "+2 Obr. Fiz. i +10% odporności na zagrożenia.",
        "non_combat": "-25% czasu zmęczenia nauką, limit kary -6, -25% dyskomfortu pogody."
    },
    "end_7": {
        "title": "Drugi Oddech",
        "combat": "Min. 4 regeneracji PŻ (+1 za END pow. 6) i -3% kary nauki.",
        "non_combat": "-50% czasu zmęczenia nauką, limit -4 i +1 do Opanowania."
    },
    "end_10": {
        "title": "Bastion",
        "combat": "+10% odp. na ogłuszenie i powalenie oraz -5% otrzymywanych obrażeń.",
        "non_combat": "Odporność na wypalenie nauką i +15 energii towarzyskiej."
    },
    "end_11": {
        "title": "Niezłomny",
        "combat": "Raz na walkę Hart (+6 Obr.), pełna odp. na pogodę, -50% zmęczenia nauką.",
        "non_combat": "Pełna odp. na pogodę i zmęczenie nauką, +25 energii, +2 Opanowanie."
    },
    "int_4": {
        "title": "Ostre Skupienie",
        "combat": "+1 regen. PM oraz +5% mocy zaklęć i efektów.",
        "non_combat": "+10% postępu nauki akademickiej."
    },
    "int_7": {
        "title": "Przenikliwy",
        "combat": "-1 kosztu PM zaklęć i +1 do Tropów / Badań / Egzaminów.",
        "non_combat": "Premia wydajności nauki i +1 do Tropów / Badań / Egzaminów."
    },
    "int_10": {
        "title": "Mistrz Arkanów",
        "combat": "+8% kryt. zaklęć i +20% wybuchu reakcji żywiołów.",
        "non_combat": "+20% postępu nauki i dodatkowe spostrzeżenia przy badaniu."
    },
    "int_11": {
        "title": "Arcyumysł",
        "combat": "-15% PM, +15% mocy zaklęć, +10% odp. magicznej, +2 Nauka/Tropy.",
        "non_combat": "Automatyczne wykrywanie sprzeczności, mistrzostwo egzaminów (+2 Nauka/Debata)."
    },
    "per_4": {
        "title": "Bystre Oko",
        "combat": "+4 Celności i +5% obrażeń kryt.",
        "non_combat": "+1 do testów Szczegółów i Badania."
    },
    "per_7": {
        "title": "Analityczne Spojrzenie",
        "combat": "Auto-odkrycie 1. etapu akt i 1 słabości, +5% przebicia.",
        "non_combat": "Auto-odkrycie 1. etapu akt i +1 Wykrywanie Kłamstw / Blef."
    },
    "per_10": {
        "title": "Sokoli Wzrok",
        "combat": "+10% przebicia, +10% obr. kryt., brak chybień od oślepienia.",
        "non_combat": "Wczesne wyczucie zmiany nastroju i +1 Czytanie Intencji."
    },
    "per_11": {
        "title": "Sokole Oko",
        "combat": "Skan wszystkich słabości, +15% obr. kryt., +10% przebicia, +2 PER/Kłamstwa.",
        "non_combat": "Pasywny odczyt ukrytej postury i motywów (+2 PER/Intencje)."
    },
    "cha_4": {
        "title": "Budujący Głos",
        "combat": "+5% ataku towarzyszy (lub +4% pertraktacji solo).",
        "non_combat": "+1 sympatii za codzienne wyjście i 5% zniżki w sklepie."
    },
    "cha_7": {
        "title": "Zaufany Lider",
        "combat": "+6 celności towarzyszy, +10% obr. synergii (lub +10% odp. morale solo).",
        "non_combat": "-10% zużycia energii towarzyskiej i +1 Przekonywanie/Urok/Blef."
    },
    "cha_10": {
        "title": "Władcza Prezencja",
        "combat": "-1 ST pertraktacji i 8% zniżki w sklepie.",
        "non_combat": "8% zniżki w sklepie oraz -1 ST Przywództwa i Wyjaśniania Spraw."
    },
    "cha_11": {
        "title": "Suweren",
        "combat": "+15% ataku towarzyszy, +1 limit synergii, maks. pertraktacje, 15% zniżki, +2 Społeczne.",
        "non_combat": "15% zniżki, -20% zużycia energii, swoboda w tłumie, +2 Społeczne/Przywództwo."
    },
    "luk_4": {
        "title": "Szczęśliwy Traf",
        "combat": "+4% szansy na kryt. i +10% wagi rzadszych łupów.",
        "non_combat": "+5% szansy na rzadkie znaleziska."
    },
    "luk_7": {
        "title": "Łut Szczęścia",
        "combat": "Raz na walkę ratunek Szczęśliwego Trafu.",
        "non_combat": "-15% ryzyka kryt. porażki poza walką i +10% wypłaty z pracy."
    },
    "luk_10": {
        "title": "Fartowny",
        "combat": "+6% szansy na kryt. i +20% wagi rzadkich łupów.",
        "non_combat": "+15% na rzadkie znaleziska i wyjście z niezręcznych wpadek."
    },
    "luk_11": {
        "title": "Wybraniec Losu",
        "combat": "Raz na walkę cud Losu, +25% mitycznych łupów, +2 LUK/Dzika Karta.",
        "non_combat": "Brak kryt. porażek przy 50%+ szans, +25% rzadkich znalezisk, +2 LUK."
    }
}

EDGE_HINT_LABELS = {
    "overwhelming_edge": "Wyraźna przewaga",
    "overwhelming_edge_tooltip": "Łatwy odczyt — wyraźna przewaga",
    "clear_edge": "Korzystne otwarcie",
    "clear_edge_tooltip": "Korzystne otwarcie",
    "even_match": "Wyrównane szanse",
    "even_match_tooltip": "Wyrównane szanse",
    "uphill": "Opanowany rozmówca",
    "uphill_tooltip": "Opanowany rozmówca — zbuduj relację lub przewagę",
    "formidable": "Groźna prezencja",
    "formidable_tooltip": "Groźna prezencja — bardzo trudny odczyt",
}

DOSSIER_STAGE_LABELS = {
    "stage_0": "Nieznajomy · Nieodczytany",
    "stage_1": "Etap 1 · Odczytany",
    "stage_2": "Etap 2 · Poznany",
    "stature_label": "Postura / Prezencja",
    "debug_unmasked_badge": "DEBUG · Odkryty",
    "stature_untested": "Niedoświadczony",
    "stature_seasoned": "Zaprawiony",
    "stature_veteran": "Weteran",
    "stature_formidable": "Groźny",
    "stature_legendary": "Legendarny",
    "stature_mythic": "Mityczny",
}

MERCHANT_V2_TEXT = {
    "tier_local": "Lokalny",
    "tier_town": "Miejski",
    "tier_master": "Mistrzowski",
    "rank_newcomer": "Nowicjusz",
    "rank_regular": "Stały Klient",
    "rank_valued_patron": "Ceniony Patron",
    "rank_vip": "VIP",
    "haggle_crit_success": "Mistrzowskie targi! Sprzedawca zgadza się na hojną obniżkę na dziś.",
    "haggle_success": "Dobre argumenty — sprzedawca obniża dzisiejsze ceny przy ladzie.",
    "haggle_pyrrhic": "Niechętne ustępstwo — ostateczna oferta na dziś.",
    "haggle_fail": "Sprzedawca uprzejmie kręci głową i trzyma się wyjściowej ceny.",
    "haggle_crit_fail": "Przeholowałeś — negocjacje przy tej ladzie są na dziś zamknięte.",
    "haggle_locked_today": "Targowanie się przy tej ladzie jest na dziś zablokowane.",
    "haggle_no_attempts": "Brak pozostałych prób targowania na dziś.",
    "cursed_relic_refused": "Ten sklep nie skupuje nieoczyszczonych przeklętych reliktów.",
    "cursed_relic_hint": "Oczyść relikt w Warsztacie lub Świątyni albo sprzedaj go paserowi na Czarnym Rynku, u Kultystów lub na Targu Duchów.",
    "spellbook_already_learned": "Znasz już to zaklęcie lub schemat.",
    "spellbook_known_badge": "✓ Znane",
    "closed_off_hours": "Ta lada jest obecnie zamknięta ({hours}).",
    "closed_no_staff": "Przy tej ladzie nie ma teraz żadnego sprzedawcy.",
    "closed_read_only_notice": "Sklep zamknięty — podgląd godzin otwarcia i pobliskich stoisk.",
    "closed_mutating_rejected": "Ta lada sklepowa jest teraz zamknięta.",
    "rumor_deprecated": "Plotki kupieckie odkrywa się teraz bezpośrednio przez rozmowę z kupcem w scenie.",
    "best_buyer_weaponsmith": "Kowal Broni",
    "best_buyer_armorer": "Płatnerz",
    "best_buyer_clothier": "Krawiec",
    "best_buyer_jeweler": "Jubiler",
    "best_buyer_apothecary": "Aptekarz",
    "best_buyer_arcanist": "Arkanista",
    "best_buyer_general": "Kupiec Ogólny",
    "best_buyer_pays_bonus": "{craft} zapłaci za to więcej",
    "best_buyer_nearby_shop": "Sprawdź: {shop} ({craft})",
    "talk_to_clerk_button": "Porozmawiaj z: {clerk}",
    "talk_to_clerk_prompt": "Porozmawiaj z {clerk} o towarach, lokalnych wieściach i ostatnich wydarzeniach.",
    "social_hint_like": "Pasuje do gustu: {name}",
    "social_hint_outfit_match": "👗 Pasujący strój: {name}",
    "tactical_effective_vs": "🎯 Skuteczne przeciw: {species}",
    "back_room_locked": "Wymaga Patronatu: {rank}",
    "greeting_weather_cold": "Wejdź z tego mrozu — ciepłe okrycia i rozgrzewające napoje stoją tuż przy wejściu.",
    "greeting_weather_rain": "Otrząśnij się z ulewy w progu! Wyłożyliśmy suche warstwy i sprzęt przeciwdeszczowy na przód.",
    "greeting_weather_heat": "Ucieknij przed tym skwarem — w cieniu czekają chłodzące zapasy na wyciągnięcie ręki.",
    "greeting_festival": "Świąteczny nastrój unosi się w powietrzu! Zobacz sezonowe rarytasy, zanim znikną z półek.",
    "greeting_world_event": "Niespokojne czasy w dzielnicy — trzymamy najpotrzebniejsze zapasy pod ręką.",
    "greeting_vip": "Witamy ponownie, szanowny patronie — najlepsze okazy z zaplecza czekają na obejrzenie.",
    "greeting_valued_patron": "Miło znów widzieć zaufanego klienta — rozejrzyj się spokojnie i daj znać, co wpadnie w oko.",
    "greeting_regular_warm": "Dobrze znów cię widzieć! Wszystkie półki zostały dziś świeżo uporządkowane.",
    "greeting_arch_weapons": "Stal naostrzona i ułożona na stojakach — wybierz broń, która pewnie leży w dłoni.",
    "greeting_arch_armor": "Solidne płyty i dopasowana ochrona czekają — zadbajmy, byś wyszedł stąd w jednym kawałku.",
    "greeting_arch_potion": "Świeże wywary, odtrutki i toniki polowe są opisane i gotowe przy ladzie.",
    "greeting_arch_magic": "Runy, talizmany i zaklęte osobliwości cicho szumią na półkach — oglądaj uważnie.",
    "greeting_arch_spellbook": "Ciche regały ksiąg, grymuarów i traktatów czekają — studiuj to, czego jeszcze nie znasz.",
    "greeting_arch_food": "Świeżo przygotowane dania i ciepły prowiant prosto z kuchni.",
    "greeting_arch_cafe": "Rozsiądź się wygodnie — świeżo palona kawa, herbaty i ciepłe wypieki są gotowe.",
    "greeting_arch_tavern": "Usiądź przy palenisku — gorące talerze i domowe trunki już czekają.",
    "greeting_arch_clothes": "Nowe kroje, codzienne warstwy i wygodne obuwie są wyprasowane i na wystawie.",
    "greeting_arch_accessories": "Gabloty lśnią czystością — przyjrzyj się naszym amuletom, okularom i pamiątkom.",
    "greeting_arch_gift": "Szukasz przemyślanego prezentu? Obejrzyj upominki gotowe do wręczenia.",
    "greeting_arch_adult": "Aksamitne zasłony zapewniają dyskrecję — przeglądaj naszą kolekcję we własnym tempie.",
    "greeting_arch_school": "Wszystko na lekcje, zajęcia klubowe i życie szkolne leży równo na półkach.",
    "greeting_arch_convenience": "Alejki świeżo uzupełnione — bierz przekąski, napoje i drobiazgi na każdą pogodę.",
    "greeting_arch_spirit": "Światło lampionów tańczy na towarach enklawy — handluj z należytym szacunkiem.",
    "greeting_arch_quartermaster": "Szafki zaopatrzeniowe otwarte dla upoważnionych — sprawdź przydziały na półce.",
    "greeting_arch_roamer": "Dopiero zajechałem ze świeżymi skrzyniami — rzuć okiem, zanim ruszę w dalszą drogę.",
    "greeting_arch_default": "Witaj — rozejrzyj się spokojnie po dzisiejszych półkach.",
}
