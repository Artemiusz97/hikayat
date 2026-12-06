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
    "bercakap dengan ", "berbual dengan ", "sapa ", "tegur ", "hampiri dan bercakap dengan ",
    "berbincang dengan ", "temui "
)

MOVEMENT_PREFIXES = (
    "pergi ke ", "menuju ke ", "berjalan ke ", "masuk ke ", "melangkah ke ",
    "turun ke ", "melintas ke ", "lawati ", "kembali ke "
)


REALTY_LABELS = {
    "app_name": "Hartanah & Geran",
    "app_sub": "Rumah Selamat & Kunci",
    "tab_owned": "Kediaman Saya",
    "tab_market": "Senarai Geran",
    "badge_starter": "Kuarters Permulaan",
    "badge_owned": "Kediaman Milikan",
    "badge_for_sale": "Untuk Dijual",
    "primary_home": "Kediaman Utama",
    "set_primary": "Jadikan Utama",
    "buy_deed": "Beli Geran",
    "deed_owned": "Dimiliki",
    "give_spare_key": "Beri Kunci",
    "revoke_key": "Tarik Kunci",
    "spare_keys_label": "Pemegang Kunci Pendua",
    "starter_spare_key_note": "Kuarters faksi berpindah apabila bertukar agensi. Beli geran kekal untuk memberi Kunci Pendua.",
    "no_deeds_owned": "Belum memiliki sebarang geran hartanah kekal.",
    "no_eligible_contacts": "Capai Keakraban 70+ atau hubungan romantis untuk memberi Kunci Pendua.",
    "purchased_ok": "Geran hartanah berjaya dibeli!",
    "purchase_failed": "Pembelian hartanah gagal.",
    "primary_updated": "Kediaman Utama dikemas kini.",
    "key_granted": "Kunci pendua diserahkan!",
    "key_revoked": "Kunci pendua ditarik balik.",
}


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
    "main_objective": "Objektif Utama",
    "optional_routes": "Laluan Taktikal Pilihan",
    "peak_chapter": "Kemuncak Bab",
    "chronicle_tapestry": "Tenunan Hikayat",
    "fallen_world_ch11": "Dunia Tumbang — Epilog Penentangan Bab 11",
    "peak_scar": "Parut Kemuncak",
    "liberation_op": "Operasi Pembebasan",
    "optional_aid": "Bantuan Taktikal",
    "optional_bypass": "Laluan Pintas / Penyusupan",
    "optional_alternative": "Objektif Alternatif",
    "optional_threatened": "Bahaya / Pengekstrakan",
    "optional_effect_aid": "Mudahkan Kemuncak",
    "optional_effect_bypass": "Langkau Tahap Awal",
    "optional_effect_alternative": "Tawaran Saingan",
    "optional_effect_threatened": "Triage Krisis",
    "bonus_claimed": "Bonus Dituntut",
    "failed_route": "Laluan Gagal",
    "locked_out": "Terkunci",
    "fallen_world_epilogue": "Dunia Tumbang — Epilog Penentangan",
    "base_reward_note": "Ganjaran Asas Penyiapan",
    "threat_clock": "Jam Ancaman",
    "threat_paused": "Dijeda (Kemuncak)",
    "threat_dormant": "Pegun sehingga bab dimulakan",
    "threat_reinforced": "Bala Bantuan",
    "threat_pushed_back": "Ancaman Ditunda (-1)",
    "threat_scar_pending": "Risiko Parut Bab",
    "clue_sources": "Sumber Petunjuk",
    "source_open": "Terbuka",
    "source_burned": "Hangus",
    "source_cold": "Terputus",
    "source_claimed": "Diperoleh",
    "source_bonus": "Petunjuk Bonus",
    "stage_short": "Tahap",
    "aid_active": "Bantuan Aktif",
    "shortcut_active": "Pintasan Aktif",
    "bypassed": "Dipintas",
    "quest_travel_to": "Pergi ke {dest}",
    "quest_wrap_up_and_head_to": "Tamatkan perbualan dengan {npc} dan menuju ke {dest}",
}

PACT_UI_LABELS = {
    "title": "Kontrak Entiti & Perjanjian Iblis",
    "subtitle": "Perjanjian Sifar-MP • Lejar Darah & Persembahan",
    "tab_active": "Perjanjian Aktif",
    "tab_discover": "Temui & Nilai",
    "tab_compendium": "Kompendium Penaung",
    "slots_label": "Slot Perjanjian",
    "remote_ready": "Komuni Jarak Jauh Sedia",
    "remote_blocked": "Perlu Tempat Suci / Kuarters di Luar Pertempuran",
    "appraisal_favored": "Diperkenan (Kos 0.65x • Tahap II/III Terbuka)",
    "appraisal_neutral": "Neutral (Syarat Biasa 1.0x)",
    "appraisal_disdained": "Dibenci (Caj 1.50x • Tahap III Terkunci)",
    "sign_btn": "Meterai Perjanjian",
    "upgrade_btn": "Tingkatkan Tahap",
    "feed_btn": "Komuni / Bayar Ufti",
    "sever_scrub_btn": "Pembersihan Klinik / Kuil",
    "sever_exorcism_btn": "Cabar Manifestasi (Eksorsisme)",
    "pact_bound_badge": "[Terikat Perjanjian]",
    "lethal_overdraw": "Hutang Darah Maut",
    "breach_stage_1": "Murka — Hutang Darah Aktif (24j)",
    "breach_stage_2": "Pemutusan Ganas — Parut Jiwa",
    "contracted_badge": "Pernah Diikat",
    "currently_bound": "Terikat",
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

CROWD_DENSITY_LABELS = {
    "quiet": "Tenang",
    "moderate": "Sederhana",
    "bustling": "Sibuk",
    "packed": "Sesak",
    "crowd_label": "Orang Ramai",
    "nearby_bystanders": "Orang Awam Berdekatan"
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
    "night_market_wing_selector": "Pilih gerai Sayap Pasar Malam...",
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

EXCITEMENT_UI_LABELS = {
    "sensitive_spot": "Titik Sensitif",
    "bonus": "bonus!",
    "mutual_climax": "Kemuncak bersama dicapai bersama-sama!",
    "partner_climax": "Pasangan mencapai kemuncak serentak!",
    "shared_climax": "Kemuncak bersama dicapai bersama!",
    "premature_exhaustion": "Keletihan fizikal: Kemuncak dicapai sebelum pasangan terpuaskan!",
    "partner_demand_warning": "Pasangan belum terpuaskan dan menuntut sambungan!",
    "hypersensitive_recoil": "Sentakan hipersensitif!",
    "turn_off_recoil": "Penolakan Pantang: Pasangan berundur daripada sentuhan yang tidak diingini.",
    "turn_off_terminated": "Batas Pantang Dilanggar: Hubungan intim dihentikan.",
}

ROOM_ANCHOR_LABELS = {
    "room_anchors": "Titik Bilik",
    "focal_point_label": "Kedudukan",
    "talking_with": "Berbual dengan {names}",
    "cover_heavy": "Lindungan Berat",
    "cover_light": "Lindungan Ringan",
    "hiding_spot": "Tempat Sembunyi",
    "in_cover": "Berlindung",
    "searched": "Sudah Diperiksa",
    "looted": "Sudah Diambil",
    "disturbed": "Terganggu",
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
