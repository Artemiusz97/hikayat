# Malay (ms) mechanics dictionary for Hikayat

ITEM_ICON_KEYWORDS = {
    # 0. Digital Media Items
    "digital_video": ("video", "klip", "rakaman"),
    "digital_photo": ("foto", "gambar", "swafoto"),

    # 1. Accessories
    "accessories": ("cincin", "tangkal", "loket", "rantai", "gelang", "subang"),
    "amulet": ("tangkal", "loket", "rantai"),

    # 2. Weapons & Tools
    "phone": ("telefon", "telefon pintar"),
    "backpack": ("beg", "galas", "beg sandang"),
    "wand": ("tongkat sakti", "tongkat"),
    "grimoire": ("kitab", "buku sihir"),
    "bow": ("busur", "panah", "panah silang"),
    "gun": ("senapang", "pistol"),
    "dagger": ("keris", "parang", "pisau", "belati"),
    "axe": ("kapak",),
    "hammer": ("tukul", "gada"),
    "spear": ("tombak", "lembing"),
    "whip": ("cemeti", "rantai"),
    "sword": ("pedang", "pedang panjang"),

    # 3. Clothing / Armor / Headwear
    "crown": ("mahkota", "tiara"),
    "glasses": ("cermin mata",),
    "top_hat": ("topi tinggi",),
    "helm": ("topi keledar", "topeng", "serban"),
    "cap": ("topi", "songkok", "kopiah"),
    "boots": ("kasut", "but", "sandal", "terompah", "pelindung kaki"),
    "gloves": ("sarung tangan", "pelindung lengan"),
    "pants": ("seluar", "kain", "sarung", "seluar panjang"),
    "armor": (
        "baju perisai", "perisai dada", "baju besi", "baju zirah", "jubah", "baju", "jaket", "kot",
        "pakaian seragam", "rompi", "kebaya", "songket", "baju sikap", "kimono", "haori"
    ),
    "shield": ("perisai", "perisai bulat", "perisai kayu"),

    # 4. Slot Type Fallbacks
    "slot_weapon": ("senjata",),
    "slot_shield": ("perisai",),
    "slot_head": ("kepala", "topi"),
    "slot_bottom": ("bawah", "seluar"),
    "slot_gloves": ("sarung tangan",),
    "slot_shoes": ("kasut",),
    "slot_top": ("atas", "baju"),
    "slot_armor": ("baju perisai", "baju zirah", "baju besi", "perisai dada"),

    # 5. Consumables & Quest Items
    "boba": (),
    "coffee": ("kopi",),
    "tea": ("teh",),
    "wine": ("wain",),
    "beer": ("bir",),
    "drink": ("air", "minuman"),
    "food": ("makanan", "roti", "daging"),
    "health": ("nyawa", "kesihatan", "pemulihan", "penawar", "ubat"),
    "mana": ("mana", "ramuan mana"),
    "potion": ("ramuan", "penawar", "ubat", "limau purut", "garam berkat", "kemenyan", "timun", "tauhu", "tangkal", "azimat besi"),
    "quest": ("kunci", "peta", "surat", "artifak", "manuskrip", "suzu", "serunai", "pusaka", "loceng musang", "api musang"),
}

TWO_HANDED_ARCHETYPES = (
    "pedang dua tangan", "pedang besar", "lembing", "busur", "panah silang", "senapang"
)

TWO_HANDED_KEYWORDS = (
    "dua tangan", "pedang besar", "lembing", "busur", "panah silang", "senapang"
)

ITEM_LEMMAS = {
    "weapons": [
        "pedang", "pedang panjang", "keris", "parang", "pisau", "belati", "kapak",
        "tukul", "gada", "tombak", "lembing", "busur", "panah", "tongkat sakti",
        "senapang", "pistol", "panah silang"
    ],
    "shields": [
        "perisai", "perisai bulat", "perisai kayu"
    ],
    "head": [
        "topi keledar", "topi", "tudung", "mahkota", "serban", "cermin mata", "topeng"
    ],
    "armor": [
        "baju perisai", "baju besi", "perisai dada", "baju zirah", "jubah", "baju", "jaket", "kot",
        "pakaian seragam", "rompi", "kebaya", "songket", "baju sikap", "kimono", "haori"
    ],
    "pants": [
        "seluar", "kain", "sarung", "seluar panjang"
    ],
    "gloves": [
        "sarung tangan", "pelindung lengan"
    ],
    "shoes": [
        "kasut", "but", "sandal", "terompah", "pelindung kaki"
    ],
    "accessories": [
        "cincin", "tangkal", "loket", "rantai", "gelang", "subang"
    ],
    "usables": [
        "ramuan", "penawar", "ubat", "minuman", "air", "makanan", "roti",
        "daging", "teh", "kopi"
    ],
    "tomes_and_quests": [
        "kitab", "manuskrip", "surat", "kunci", "peta", "buku sihir", "artifak"
    ],
}

ENEMY_AFFIXES = {
    "Volatile": "Meruap",
    "Overclocked": "Terlebih Pacu",
    "Vampiric": "Vampirik",
    "Phasing": "Memfasa",
    "Corrosive": "Mengkakis",
    "Grounded": "Terbumi",
    "Hydro-Shielded": "Berperisai-Air",
    "Tempest-Wreathed": "Dibalut Ribut",
}

REVERSE_ENEMY_AFFIXES = {v.lower(): k for k, v in ENEMY_AFFIXES.items()}

DIALOGUE_EXIT_PHRASES = (
    "ucapkan selamat tinggal", "beredar", "tinggalkan perbualan", "tamatkan perbualan",
    "undur diri", "selamat tinggal", "minta diri", "berlalu pergi"
)

DIALOGUE_INIT_PREFIXES = (
    "bercakap dengan rakan: ",
    "bercakap dengan ", "berbual dengan ", "sapa ", "tegur ", "hampiri dan bercakap dengan ",
    "berbincang dengan ", "temui "
)

SPEAK_WITH_COMPANION_TEMPLATE = "Bercakap dengan rakan: {name}"

MOVEMENT_PREFIXES = (
    "pergi ke ", "menuju ke ", "berjalan ke ", "masuk ke ", "melangkah ke ",
    "turun ke ", "melintas ke ", "lawati ", "kembali ke "
)


FOLKLORE_SANCTUARY_LABELS = {
    "kitsune_spirit_merchant": "Apotekari Roh Inari",
    "bunian_pusaka_merchant": "Tukang Warisan Balai Pusaka",
    "ranger_station_outfitter": "Pembekal Denai Hutan Simpan",
    "spirit_relay_badge": "Utusan Geganti Roh",
    "veil_unattuned_badge": "Ambang Zahir Biasa",
    "veil_attuned_badge": "Hijab Alam Ghaib Terbuka",
    "twilight_veil_badge": "Hijab Senja Menipis",
    "leyline_passage_badge": "Laluan Roh Garis Ley",
    "sanctuary_pact_warning": "Perjanjian Damai Tempat Suci dilanggar — persembahkan tebusan suci 100g di ambang luar.",
}


QUEST_UI_LABELS = {
    "quest_travel_to": "Pergi ke {dest}",
    "quest_wrap_up_and_head_to": "Tamatkan perbualan dengan {npc} dan menuju ke {dest}",
}

ANOMALOUS_SITE_UI_LABELS = {
    "unreconnoitered_badge": "[BELUM DITEROKAI — Gred {grade}]",
    "unreconnoitered_summary": "Masuki zon kuarantin ini untuk meninjau Peraturan Domain, unsur teras, dan sauh penstabilan.",
    "milestone_10_title": "Pemulihan Kordon Luar (10 Tapak)",
    "milestone_10_reward": "+15 Rep. Kenaikan Pangkat & Geran Bahaya +250G",
    "milestone_22_title": "Penstabilan Grid Metropolitan (22 Tapak)",
    "milestone_22_reward": "Naik Taraf Resonator Medan (4 Caj Harian)",
    "milestone_36_title": "Pujian Penjaga Metropolitan (36/36 Tapak)",
    "milestone_36_reward": "+30 Rep., 5 Caj Harian & Relik Kronometer Aether Warden"
}

STATURE_LABELS = {
    "miniature": "Kerdil",
    "short": "Rendah",
    "below_average": "Agak Rendah",
    "average": "Sederhana",
    "tall": "Tinggi",
    "towering": "Sangat Tinggi",
}

PHYSIQUE_LABELS = {
    "slim": "Langsing",
    "average": "Sederhana",
    "athletic": "Atletik",
    "muscular": "Berotot",
    "voluptuous": "Montok",
    "stocky": "Tegap",
    "chubby": "Tembam",
}

ASSET_TEXTURE_LABELS = {
    "perky": "Mekar",
    "firm": "Pejal",
    "supple": "Anjal",
    "teardrop": "Titisan",
    "plush": "Gebus",
    "pillowy": "Empuk",
    "bouncy": "Lantun",
    "delicate": "Halus",
    "sensitive": "Peka",
    "veined": "Berurat",
    "smooth": "Licin",
    "thick": "Tebal",
    "heavy": "Padat",
    "curved": "Melengkung",
    "tapered": "Tirus",
}

SPECIES_SURFACE_LABELS = {
    "furred": "Bulu Halus",
    "scaled": "Sisik Halus",
    "feathered": "Bulu Pelepah Lembut",
    "aquatic": "Kulit Berkilau",
    "fever_warm": "Kulit Hangat Membara",
    "porcelain_silky": "Kulit Halus Bak Sutera",
    "bio_synthetic": "Kulit Bio-Sintetik",
}

REAR_SIZE_LABELS = {
    "flat": "Rata",
    "small": "Kemas",
    "average": "Membulat",
    "large": "Montok",
    "huge": "Sarat",
}

REAR_TEXTURE_LABELS = {
    "firm": "Pejal",
    "taut": "Tegang",
    "supple": "Anjal",
    "rounded": "Bundar",
    "plush": "Gebus",
    "jiggly": "Bergoyang",
}

BODY_PREFERENCE_LABELS = {
    "smaller_bb": "Dada Lebih Kecil",
    "bigger_bb": "Dada Lebih Besar",
    "smaller_ass": "Punggung Lebih Kecil",
    "bigger_ass": "Punggung Lebih Besar",
    "taller_partner": "Pasangan Lebih Tinggi",
    "shorter_partner": "Pasangan Lebih Rendah",
}

SPIRIT_COURT_LABELS = {
    "badge_human_world": "🏙️ Dunia Manusia",
    "badge_veiled_realm": "⛩️ Alam Berhijab",
    "sworn_ally_active_header": "Sekutu Bersumpah — Pakatan Istana 90+",
    "sworn_ally_summon_ready": "Seruan Tempur 3 Giliran Aktif",
    "sworn_ally_stat_bonus": "Aura Stat Pasif",
    "autonomous_spirit_court_badge": "Istana Roh Berautonomi",
    "spirit_court_non_joinable_note": "Istana Roh Bebas — raih reputasi melalui jasa, latihan tempur & komisen.",
    "ghoul_track_dark_crime": "Jenayah Gelap (Reputasi Pantas)",
    "ghoul_track_grey_neutral": "Kelabu-Neutral (Tanpa Percikan)",
    "spirit_relay_neon_static_note": "⚡ Lonjakan Statik Neon: isyarat Geganti Roh berdesir dengan gangguan astral.",
    "spirit_relay_ghoul_channel": "🦴 Geganti Tulang Rumah Mayat Aktif",
    "pale_wake_toll_waived": "🕯️ Malam Jaga Pucat — tol masuk Rumah Tulang dikecualikan",
    "lantern_tide_ferry_waived": "🏮 Pasang Surut Tanglung Hanyut — tol Pendayung dikecualikan",
    "event_crisis_commission_badge": "Krisis Alam Segera",
}

EXCITEMENT_STATUS_LABELS = {
    "warming_up": "Pemanasan Awal",
    "arousal_building": "Berahi Memuncak",
    "sensual_warmth": "Kehangatan Sensual",
    "deepening_pleasure": "Kenikmatan Mendalam",
    "maintaining_rhythm": "Mengekalkan Rentak",
    "on_the_brink": "Di Ambang Kemuncak",
    "climax_reached": "Kemuncak Dicapai!",
    "climaxed_spent": "Klimaks (Kehabisan Tenaga)",
    "climaxed_hypersensitive": "Klimaks (Hipersensitif)",
    "aftershocks": "Menggeletar Pasca-Klimaks",
    "turned_off_recoiling": "Terhenti / Menjauh",
    "cooling_down": "Menurun Perlahan",
    "cooled_down": "Sudah Reda",
    "lingering_heat": "Bahang Berpanjangan",
    "catching_breath": "Menghela Nafas",
    "watching_with_arousal": "Memerhati Dengan Berahi",
    "band_simmering": "Berbara",
    "band_flushed": "Merona Hangat",
    "band_breathless": "Sesak Nafas",
    "band_on_the_brink": "Di Ambang Kemuncak",
    "band_peak": "Kemuncak",
}

ROOM_ANCHOR_LABELS = {
    "focal_point_label": "Kedudukan",
    "talking_with": "Berbual dengan {names}",
    "anchored_npcs": "Berdekatan",
    "here": "Di sini",
    "threshold_barrier": "Laluan Terkunci",
    "ephemeral_spot": "Sudut Sementara",
    "action_move": "Ke sini",
    "action_search": "Periksa",
    "action_cover": "Berlindung",
    "action_step_out": "Keluar",
    "action_prefill": "Draf",
    "move_to_prop": "Bergerak ke {prop}",
    "search_prop": "Periksa {prop}",
    "take_cover_prop": "Berlindung di sebalik {prop}",
    "step_out_prop": "Keluar dari {prop}",
    "prefill_prop": "Di {prop}, ",
}

PHONE_DEVICE_NAMES = {
    "smartphone": "Telefon Pintar",
    "cyberdeck": "Siberdek",
    "comms_pad": "Pad Komunikasi",
    "telegraph_pad": "Pad Telegraf",
    "arcane_slate": "Batu Arkana",
}

SEASONAL_UI_LABELS = {
    "intensity_cozy": "Santai",
    "intensity_balanced": "Seimbang",
    "intensity_harsh": "Keras",
    "comfort_sheltered": "Berteduh",
    "comfort_cozy": "Nyaman",
    "comfort_crisp": "Segar Dingin",
    "comfort_mild": "Sederhana",
    "comfort_soaked": "Basah Lencun",
    "comfort_chilled": "Kesejukan",
    "comfort_overheated": "Kepanasan",
    "comfort_exposed": "Terdedah",
    "festival_stall": "Gerai Bermusim & Perayaan",
    "festival_limited": "Terhad Perayaan",
    "seasonal_essential": "Bermusim",
    "spirit_bazaar": "Bazar Roh",
    "festival_attire": "Busana Perayaan",
    "apex_contract_active": "Kontrak Apeks Bermusim Aktif",
    "folklore_surge": "Lonjakan Anomali Folklor",
    "omikuji_blessing": "Restu Omikuji",
    "omikuji_misfortune": "Nasib Malang Omikuji",
    "festival_stall_keeper": "Peniaga Gerai Bermusim",
    "festival_stall_open_msg": "Gerai perayaan bermusim dibuka di dataran.",
}

CONTACT_EXCHANGE_TEMPLATES = {
    "phone": "📱 Minta Nombor Telefon / Maklumat Hubungan {name}",
    "correspondence": "📜 Tambah {name} ke Kenalan / Tukar Alamat Surat-Menyurat",
    "spirit_relay": "🎐 Selaraskan Perantara Roh dengan {name} (Tambah Kenalan)",
}

CONTACT_EXCHANGE_KEYWORDS = (
    "nombor telefon",
    "maklumat hubungan",
    "ke kenalan",
    "tambah kenalan",
    "alamat surat-menyurat",
    "selaraskan perantara roh",
)
