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
    "facewear": ("cermin mata", "gogal", "monokel", "visor", "topeng", "penutup muka"),
    "outerwear": (
        "pakaian luar", "jaket", "kot", "blazer", "kardigan", "hoodie",
        "rompi", "jubah luar", "selendang"
    ),
    "bra": ("coli", "bra", "bralet", "set pakaian dalam"),
    "underwear": ("seluar dalam", "pakaian dalam", "bokser"),

    # 4. Slot Type Fallbacks
    "slot_main_weapon": ("senjata utama", "tangan utama"),
    "slot_off_hand_weapon": ("senjata kedua", "senjata sampingan", "tangan kedua"),
    "slot_weapon": ("senjata",),
    "slot_shield": ("perisai",),
    "slot_head": ("kepala", "topi"),
    "slot_face": ("muka", "wajah", "cermin mata", "topeng"),
    "slot_outer_top": ("baju luar", "pakaian luar"),
    "slot_inner_top": ("baju dalam", "lapisan dalam", "baju"),
    "slot_bottom": ("bawah", "seluar"),
    "slot_gloves": ("sarung tangan",),
    "slot_shoes": ("kasut",),
    "slot_top": ("atas", "baju"),
    "slot_armor": ("baju perisai", "baju zirah", "baju besi", "perisai dada"),
    "slot_bra": ("coli", "bra"),
    "slot_underwear": ("seluar dalam", "pakaian dalam"),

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
    "pedang dua tangan", "pedang besar", "lembing", "pollaxe", "busur", "panah silang", "senapang"
)

TWO_HANDED_KEYWORDS = (
    "dua tangan", "pedang besar", "lembing", "pollaxe", "kapak bergalah", "busur", "panah silang", "senapang"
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
    "chapter_bridge_advance_choice": "Ikuti petunjuk yang muncul",
    "chapter_bridge_advance_with_teaser": "Ikuti petunjuk: {teaser}",
    "chapter_bridge_debrief_choice": "Bincang dengan {npc} tentang apa yang baru berlaku",
    "prologue_horizon_default": "Bongkar gangguan senyap yang mula muncul di luar gerbang.",
    "bounty_board_locked_prologue": "Selesaikan Prolog untuk membuka Papan Tugasan.",
    "heat_label": "Tekanan",
    "heat_tooltip_watchful": "Berwaspada — khabar angin dan pandangan mula menumpu.",
    "heat_tooltip_tightened": "Ketat — rondaan, pengawasan, dan halangan sosial meningkat.",
    "heat_tooltip_peak": "Kemuncak — pihak lawan bersedia untuk bertindak balas.",
    "turn_in_objective_prefix": "Serahkan",
    "return_to_client": "Kembali kepada {client}",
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

COMBAT_SIM_STRINGS = {
    "room_name": "Bilik Simulasi Tempur",
    "enter_label": "Teleport ke Bilik Simulasi Tempur",
    "exit_label": "Keluar dari Bilik Simulasi",
    "restore_label": "Pulihkan HP/MP & Tempoh Rehat",
    "restore_notice": "⚡ Pod Tetapan Semula Vital diaktifkan — HP, MP, kesan status, dan tempoh rehat dipulihkan sepenuhnya.",
    "defeat_reset_notice": "⚡ Simulasi Ditamatkan — pasukan tewas! Musuh dikosongkan dan vital dipulihkan sepenuhnya.",
    "spawn_random_1": "Munculkan 1 Musuh Rawak",
    "spawn_weak_1": "Munculkan 1 Musuh Lemah",
    "spawn_elite_1": "Munculkan 1 Musuh Elit",
    "spawn_boss_1": "Munculkan 1 Bos",
    "spawn_random_multi": "Munculkan Beberapa Musuh Rawak (3–4)",
    "spawn_weak_multi": "Munculkan Beberapa Musuh Lemah (3–4)",
    "spawn_elite_multi": "Munculkan Beberapa Musuh Elit (2–3)",
    "blocked_travel": "Bilik Simulasi Tempur terkunci rapat. Gunakan Keluar dari Bilik Simulasi untuk beredar.",
    "blocked_commerce": "Kedai dan transaksi hartanah dilumpuhkan di dalam Bilik Simulasi Tempur.",
}

DESIRE_ROOM_STRINGS = {
    "room_name": "Bilik Keinginan",
    "enter_action_label": "Masuk ke Bilik Keinginan",
    "exit_action_label": "Bangun & Tinggalkan Bilik Keinginan",
    "room_normal_female": "Bilik Tidur Gadis",
    "room_normal_male": "Bilik Tidur Lelaki",
    "room_normal_neutral": "Bilik Tidur Selesa",
    "room_succubus": "Sarang Sukubus",
    "room_moon": "Kamar Cahaya Bulan Eterik",
    "room_japanese": "Suit Tatami Bertema Jepun",
    "room_lounge": "Ruang Istirahat Baldu",
    "room_alcove": "Ruang Sulit Peribadi",
    "room_lounge_suite": "Ruang Istirahat Baldu & Ruang Sulit Peribadi",
    "count_1": "1 Pasangan (Berlainan Jantina)",
    "count_1_same": "1 Pasangan (Sama Jantina)",
    "count_2": "2 Pasangan (Berlainan Jantina)",
    "count_2_same": "2 Pasangan (Sama Jantina)",
    "count_3": "3 Pasangan (Berlainan Jantina)",
    "count_2_1": "3 Pasangan (2 Berlainan Jantina + 1 Jantina Sama)",
    "summon_contact": "Seru Kenalan Kempen Sedia Ada",
    "back_to_count": "Kembali ke Tetapan Pasangan",
    "jp_half_cat": "Separuh Kucing (Telinga & Ekor Kucing)",
    "jp_full_cat": "Kaum Haiwan Kucing Penuh",
    "jp_half_fox": "Separuh Musang (Telinga & Ekor Musang)",
    "jp_full_fox": "Kaum Haiwan Musang Penuh",
    "jump_high_heat": "Lompat ke Kehangatan Tinggi (Pertengahan Intim)",
    "jump_aftercare": "Lompat ke Belaian Selepas Intim",
    "reset_stamina": "Tetapkan Semula Stamina & Kosongkan Tempoh Pulih",
    "reset_stamina_notice": "⚡ Stamina dan tempoh pemulihan telah dikosongkan; bersedia untuk pusingan seterusnya.",
    "stage_s1_notice": "✨ Peringkat ditukar ke S1 (Romantik Lembut) — pakaian dipulihkan dan kehangatan ditetapkan semula.",
    "stage_s2_notice": "✨ Peringkat ditukar ke S2 (Penuh Gelora) — ketegangan meningkat dan pakaian dipulihkan.",
    "stage_s3_notice": "✨ Peringkat ditukar ke S3 (Intimasi Awal) — lapisan atas dilonggarkan dan berahi meningkat.",
    "stage_s4_notice": "✨ Peringkat ditukar ke S4 (Bercumbu) — pakaian ditanggalkan dalam kenikmatan mendalam.",
    "stage_s5_notice": "✨ Peringkat ditukar ke S5 (Puncak Hangat) — nadi berdegup kencang di ambang klimaks.",
    "stage_s6_notice": "🌙 Peringkat ditukar ke S6 (Belaian Selepas) — kehangatan pasca-klimaks dan pemulihan aktif.",
    "venue_lounge_notice": "🍸 Beralih ke Ruang Istirahat Baldu yang tersembunyi.",
    "venue_alcove_notice": "🚪 Melangkah masuk ke Ruang Sulit Peribadi yang tersorok.",
    "bystanders_on_notice": "👀 Tetamu ruang istirahat kini berada berhampiran (2 pemerhati).",
    "bystanders_off_notice": "🤫 Ruang Istirahat Baldu menjadi sunyi sepi (0 pemerhati).",
    "reroll_label": "Tukar Bilik",
    "reroll_notice": "🎲 Bilik ditetapkan semula — pilih tema dan tetapan pasangan baharu.",
    "summon_contact_notice": "✨ {name} melangkah keluar dari kabus baldu ke dalam Bilik Keinginan dengan kesetiaan penuh.",
    "tune_partner_notice": "🎛️ Profil Bilik Keinginan {name} dikemas kini secara langsung.",
    "blocked_travel": "Anda tidak boleh meninggalkan Bilik Keinginan melalui perjalanan biasa. Pilih 'Bangun & Tinggalkan Bilik Keinginan' atau gunakan menu Tetapan.",
    "blocked_commerce": "Kedai, gedung dalam talian dan transaksi hartanah tidak tersedia di dalam Bilik Keinginan.",
}

LIVING_WORLD_MESSAGES = {
    "storm_relocation_dm": "Ribut semakin kuat berhampiran {location} — jom pindahkan perjumpaan kita ke dalam bangunan di {shelter}!",
    "storm_relocation_note": "Cuaca buruk berhampiran {location}: perjumpaan dengan {npc} dipindahkan ke dalam bangunan di {shelter}.",
    "storm_wilderness_headsup_dm": "Amaran ribut menuju ke arah {location} — berhati-hati jika masih mahu ke sana, atau kita tangguhkan dulu.",
    "storm_wilderness_note": "Amaran ribut untuk perjumpaan luar dengan {npc} di {location} (tiada tempat berteduh berhampiran; persediaan rapi atau tangguh).",
    "storm_deadline_raincheck_dm": "Ribut di luar berhampiran {location} terlalu teruk — mari tangguhkan dulu dan berjumpa apabila cuaca reda!",
    "gossip_festival_sighting": "{a} dan {b} kelihatan menikmati {festival} bersama-sama berhampiran {venue}.",
    "gossip_snowed_in": "{a} dan {b} berteduh bersama daripada kesejukan berhampiran {venue}.",
    "gossip_birthday_toast": "Kelihatan {a} dan {b} meraikan hari jadi bersama berhampiran {venue}.",
    "gossip_spotted_default": "{a} dan {b} kelihatan bersama-sama berhampiran {venue}.",
    "gossip_breakup": "Khabarnya {a} dan {b} baru sahaja berpisah selepas pertengkaran tegang.",
    "drama_gossip_dm": "Sudah dengar cerita tentang {a} dan {b}?",
    "hangout_ping_festival": "{festival} sedang meriah hari ini — mahu berjumpa dan merasai suasananya bersama?",
    "hangout_ping_storm": "Cuaca luar agak teruk hari ini — mahu berteduh di tempat yang hangat bersama?",
    "hangout_ping_birthday": "Hari ini hari jadi saya! Sudi singgah dan raikan sebentar?",
    "hangout_ping_shameless": "Jangan biarkan saya menunggu lama—datanglah temani saya?",
    "hangout_ping_bold": "Lapang sekarang? Singgahlah dan hiburkan saya sebentar.",
    "hangout_ping_prude": "Jika awak tidak terlalu sibuk hari ini, sudi berjumpa sebentar?",
    "hangout_ping_default": "Hei, nak singgah dan lepak bersama?",
}

WEATHER_FRONT_LABELS = {
    "front_spring_monsoon_standard": "Monsun Musim Bunga",
    "front_spring_monsoon_post_apoc": "Barisan Asap Asid",
    "front_spring_monsoon_cyberpunk": "Badai Asid Neon",
    "front_spring_monsoon_dark_fantasy": "Abu & Kabus Darah",
    "front_spring_monsoon_sci_fi": "Barisan Ribut Ion",
    "front_spring_petal_gale_standard": "Barisan Badai Musim Bunga",
    "front_spring_petal_gale_post_apoc": "Gelombang Debu Luruhan",
    "front_spring_petal_gale_cyberpunk": "Gelombang Asap Terma",
    "front_spring_petal_gale_dark_fantasy": "Barisan Angin Kosong",
    "front_spring_petal_gale_sci_fi": "Barisan Ricih Jetstream",
    "front_midsummer_heatwave_standard": "Gelombang Haba Pertengahan Panas",
    "front_midsummer_heatwave_post_apoc": "Barisan Bahang Gurun",
    "front_midsummer_heatwave_cyberpunk": "Kubah Haba Grid",
    "front_midsummer_heatwave_dark_fantasy": "Barisan Demam Bencana",
    "front_midsummer_heatwave_sci_fi": "Barisan Suar Suria",
    "front_summer_squall_line_standard": "Barisan Ribut Musim Panas",
    "front_summer_squall_line_post_apoc": "Barisan Ribut Radiasi",
    "front_summer_squall_line_cyberpunk": "Barisan Ribut Lonjakan",
    "front_summer_squall_line_dark_fantasy": "Barisan Taufan Abu",
    "front_summer_squall_line_sci_fi": "Barisan Taufan Ion",
    "front_autumn_typhoon_standard": "Taufan Musim Luruh",
    "front_autumn_typhoon_post_apoc": "Siklon Hujan Hitam",
    "front_autumn_typhoon_cyberpunk": "Taufan Asid Krom",
    "front_autumn_typhoon_dark_fantasy": "Barisan Banjir Gerun",
    "front_autumn_typhoon_sci_fi": "Barisan Siklon Orbit",
    "front_autumn_mist_bank_standard": "Hamparan Kabus Musim Luruh",
    "front_autumn_mist_bank_post_apoc": "Barisan Paya Sulfur",
    "front_autumn_mist_bank_cyberpunk": "Songsangan Asap Neon",
    "front_autumn_mist_bank_dark_fantasy": "Barisan Kabus Kubur",
    "front_autumn_mist_bank_sci_fi": "Barisan Selubung Wap",
    "front_winter_cold_snap_standard": "Gelombang Sejuk Musim Sejuk",
    "front_winter_cold_snap_post_apoc": "Barisan Fros Nuklear",
    "front_winter_cold_snap_cyberpunk": "Barisan Badai Krio",
    "front_winter_cold_snap_dark_fantasy": "Barisan Sejuk Tulang",
    "front_winter_cold_snap_sci_fi": "Barisan Krio Subzero",
    "front_winter_whiteout_drift_standard": "Beku Musim Sejuk Mendalam",
    "front_winter_whiteout_drift_post_apoc": "Hanyutan Salji Abu",
    "front_winter_whiteout_drift_cyberpunk": "Barisan Hujan Ais Kimia",
    "front_winter_whiteout_drift_dark_fantasy": "Barisan Fros Abu",
    "front_winter_whiteout_drift_sci_fi": "Barisan Fros Krio",
    "advisory_2d_metro": "Nasihat Cuaca Metro: {front} diramal melanda rantau ini dalam dua hari lagi. Rancang laluan luar dan kelengkapan pelindung lebih awal.",
    "advisory_2d_student": "Notis Cuaca Kampus: {front} dijangka tiba dalam dua hari lagi — bawa payung atau pakaian berlapis untuk perjalanan luar.",
    "advisory_1d_metro": "Nasihat Cuaca Metro: {front} bakal tiba esok di seluruh daerah. Jangkakan perjalanan luar lebih perlahan dan sediakan kelengkapan sesuai.",
    "advisory_1d_student": "Notis Cuaca Kampus: {front} melanda esok! Sediakan kelengkapan cuaca sebelum keluar merentasi kampus.",
    "advisory_hud_2d": "{front} menghampiri dalam dua hari",
    "advisory_hud_1d": "{front} tiba esok",
    "severity_moderate": "Barisan Sederhana",
    "severity_severe": "Barisan Teruk",
    "travel_delay_badge": "Kelewatan Cuaca",
    "travel_delay_mitigated_badge": "Dilindungi Pakaian",
}

CALENDAR_PASS_C2_LABELS = {
    "player_birthday_toast_title": "Selamat Hari Jadi!",
    "shared_birthday_toast_note": "Hari Jadi Berkongsi dengan {names}!",
    "player_birthday_dm_1": "Selamat hari jadi! Semoga hari ini memberi ruang untuk berehat — beritahu saya kalau mahu meraikannya nanti.",
    "player_birthday_dm_2": "Ucapan terbaik sempena hari jadi anda hari ini! Jangan lupa nikmati hidangan manis untuk meraikannya.",
    "player_birthday_dm_3": "Sengaja mahu jadi antara yang terawal mengucapkan selamat hari jadi! Semoga hari anda indah selalu.",
    "player_birthday_dm_romantic": "Selamat hari jadi, sayang. Bila ada masa tenang hari ini, saya benar-benar mahu luangkannya bersama anda.",
    "player_birthday_dm_household": "Selamat hari jadi! Kami semua teringatkan anda hari ini — singgahlah pulang apabila sempat.",
    "festival_callback_dm_last_year": "Masih teringat sambutan {festival} tahun lepas — mahu cipta kenangan baru lagi hari ini?",
    "festival_callback_dm_prior_year": "Tak sangka {festival} kembali lagi sejak Tahun {year}! Jom berjumpa kalau anda lapang hari ini.",
    "treat_fantasy_name": "Tart Madu Dapur Hangat [Birthday Treat]",
    "treat_fantasy_desc": "Pastri madu-ara hangat percuma daripada dapur kedai — belanja istimewa sempena hari jadi anda.",
    "treat_modern_name": "Kek Lapis Perayaan Artisan [Birthday Treat]",
    "treat_modern_desc": "Sepotong kek pastri berlapis percuma dengan salutan vanila sempena hari jadi anda.",
    "treat_cyberpunk_name": "Parfait Synth-Beri [Birthday Treat]",
    "treat_cyberpunk_desc": "Parfait bercahaya percuma yang ditaja barista kaunter sempena hari jadi anda.",
    "treat_sci_fi_name": "Pastri Hidro-Nektar [Birthday Treat]",
    "treat_sci_fi_desc": "Manisan stesen percuma yang disediakan tanpa caj kredit sempena hari jadi anda.",
    "treat_post_apoc_name": "Kek Madu Catuan [Birthday Treat]",
    "treat_post_apoc_desc": "Roti manis madu terselamat yang jarang ditemui, percuma sempena hari jadi anda.",
    "treat_steampunk_name": "Eclair Karamel Jam [Birthday Treat]",
    "treat_steampunk_desc": "Pastri kafe percuma bertabur gula pintal keemasan untuk meraikan hari jadi anda.",
    "gift_fantasy_name": "Uncang Kenangan Berpita",
    "gift_fantasy_desc": "Uncang jahitan teliti berisi herba harum, kelopak kering, dan nota hari jadi tulisan tangan.",
    "gift_modern_name": "Kotak Cenderahati Berbalut",
    "gift_modern_desc": "Kotak hadiah kecil berbalut kemas dengan kad ucapan hari jadi mesra di bawah reben.",
    "gift_cyberpunk_name": "Pod Hadiah Reben Holo",
    "gift_cyberpunk_desc": "Bekas hadiah matte ringkas bermeterai reben mesej audio peribadi untuk hari jadi anda.",
    "gift_sci_fi_name": "Bekas Token Terukir Krono",
    "gift_sci_fi_desc": "Bekas aloi kenangan bersaiz saku terukir ucapan hari jadi yang mesra.",
    "gift_post_apoc_name": "Tin Kenangan Terikat Tali",
    "gift_post_apoc_desc": "Tin saku berkilat berikat tali rami, berisi manisan terawet jarang dan ucapan hari jadi.",
    "gift_steampunk_name": "Kotak Filigri Kenangan",
    "gift_steampunk_desc": "Peti perhiasan filigri tembaga kecil berikat reben baldu beserta kad hari jadi.",
    "op_classes_suspended": "Kelas Ditangguhkan",
    "op_campus_open_visitors": "Kampus Terbuka kepada Pelawat",
    "op_extended_hours_until": "Waktu Dilanjutkan Hingga {time}",
    "op_storm_shelter_advisory": "Nasihat Perlindungan Ribut",
    "op_weather_front": "Barisan Cuaca: {front}",
    "op_festival_eve_prep": "Persediaan Malam Perayaan",
    "op_morning_after_late_start": "Permulaan Pagi Lewat",
    "op_seasonal_venue_pivot": "Peralihan Penutupan Musim Sejuk",
    "op_sunset_curfew": "Perintah Berkurung Senja ({time})",
    "festival_dm_fallback": "{festival} berlangsung hari ini — semoga anda sempat menikmatinya!",
    "npc_birthday_reminder_dm": "Peringatan ringkas: hari ini hari jadi {name} kalau anda mahu singgah atau bawa hadiah!",
    "npc_birthday_self_dm": "Hai, baru teringat hari ini hari jadi saya — beritahu saya kalau anda lapang untuk berjumpa!",
    "birthday_dropby_visit_label": "Singgah membawa hadiah hari jadi",
    "winter_off_season_label": "Luar Musim Sejuk",
    "winter_off_season_closed_badge": "Ditutup (Luar Musim Sejuk)",
    "winter_off_season_quiet_badge": "Luar Musim (Sunyi)",
    "winter_off_season_seaside_reason": "Gerai Pantai Ditutup (Luar Musim Sejuk)",
    "winter_off_season_pool_reason": "Kemudahan Kolam Renang Ditutup (Luar Musim Sejuk)",
    "winter_off_season_quiet_reason": "Luar Musim Sejuk (Sunyi)",
}

NPC_DRIVE_LABELS = {
    "wants_romance": "Mendambakan Romansa",
    "lustful": "Ghairah",
    "afterglow": "Rona Kepuasan",
}

INTIMACY_STAGE_LABELS = {
    "soft_romance": "Romansa Lembut",
    "charged": "Sarat Nafas Berahi",
    "early_intimacy": "Keintiman Awal",
    "foreplay": "Pemanasan",
    "intercourse": "Persetubuhan",
    "aftercare": "Belaian Selepas",
}

INTIMATE_AXIS_LABELS = {
    "openness": {
        "modest": "Sopan — Batas malu yang tinggi; hanya fokus kepada romansa sehingga kepercayaan peribadi terbina",
        "reserved": "Terpelihara — Menghargai masa peribadi; selesa secara semula jadi apabila kasih sayang berputik",
        "bold": "Berani — Terbuka menggoda dan bersikap bebas tanpa segan, tanpa mengira pengalaman lalu",
        "shameless": "Tiada Batas — Langsung tiada tapisan kata terhadap keinginan; menggoda secara terang dan penuh ghairah",
    },
    "demeanor": {
        "witty": "Jenaka — Gurau senda ringan, senyuman pantas, dan kemesraan ceria di celah sentuhan",
        "tender": "Lembut — Bisikan halus, kehangatan berpanjangan, dan keakraban emosi yang mendalam",
        "composed": "Tenang — Ketenangan penuh kawalan dengan tutur kata rendah dan teratur",
        "ardent": "Berkobar — Ekspresi penuh ghairah yang tercungap-cungap dan luahan berahi tanpa selindung",
        "candid": "Terus Terang — Kejujuran polos yang menyatakan perasaan serta keinginan dengan jelas",
        "bashful": "Pemalu — Jeda yang tulus, mudah tersipu malu, dan keseganan yang menawan",
        "sultry": "Menggoda — Pesona perlahan bersuara serak dengan gaya memikat penuh keyakinan",
    },
    "dynamic": {
        "commanding": "Memimpin — Mengambil langkah fizikal dahulu, memegang kendali, dan menentukan rentak",
        "provocateur": "Pencabar — Menguji batas, membangkitkan debaran, dan mencabar keupayaan anda menyaingi",
        "surrendering": "Menyerah — Mendambakan penyerahan kendali kepada pasangan yakin yang memimpin rentak",
        "voracious": "Rakus — Kelaparan batin yang berterusan mendambakan stamina mendalam dan keintiman berulang",
        "unhurried": "Santai — Menikmati pemanasan perlahan tanpa paksaan, belaian berpanjangan, dan rentak lembut",
        "devoted": "Berbakti — Mekar melalui pemberian penuh perhatian dan mengutamakan kepuasan pasangan",
        "reciprocal": "Timbal Balik — Memberi dan menerima secara seimbang, bersilih ganti memimpin dan menurut",
    },
}

ACADEMIC_STRINGS = {
    "nav_academics": "Akademik",
    "academic_main_badge": "Misi Utama Akademik",
    "academic_year_title": "Tahun Akademik",
    "slot_extra": "Usaha Lebih",
    "slot_attended": "Hadir",
    "slot_daydream": "Mengelamun",
    "slot_excused": "Dikecualikan",
    "slot_skipped": "Ponteng",
    "slot_waived": "Diketepikan",
    "slot_pending": "Menunggu",
    "load_error": "Tidak dapat memuatkan rekod akademik.",
    "loading": "Memuatkan rekod akademik...",
    "unavailable": "Rekod akademik tidak tersedia untuk sesi ini.",
    "morning_slot": "Kelas Pagi",
    "afternoon_slot": "Kelas Petang",
    "exam_paper_n": "Kertas {number}",
    "year_n": "Tahun {year}",
    "term_n": "Penggal {term}",
    "school_break": "Cuti Sekolah",
    "exam_day_now": "Hari Peperiksaan",
    "days_to_exam": "Peperiksaan dlm {days}h",
    "studied_today": "Sudah Mengulang Kaji Hari Ini",
    "not_studied_today": "Belum Mengulang Kaji Hari Ini",
    "excused_passes": "Pas Pengecualian: {count}",
    "att_on_time": "Tepat Masa",
    "att_late": "Lewat",
    "att_excused": "Dikecualikan",
    "att_skipped": "Ponteng",
    "timetable_heading": "Jadual Hari Ini",
    "exam_schedule_badge": "Jadual Peperiksaan",
    "terms_heading": "Penggal Akademik",
    "term_short": "P{term}",
    "active_arc": "Arka Semester Aktif",
    "campus_scars": "Parut Kampus",
    "past_years": "Transkrip Tahun Lalu",
    "leaderboard_heading": "Papan Kedudukan Kelas",
    "student_count": "{count} pelajar",
    "rank_up": "Kedudukan naik",
    "rank_down": "Kedudukan turun",
    "rank_steady": "Kedudukan kekal",
    "you": "Anda",
    "status_suspended": "Digantung",
    "scar_status_active": "Aktif",
    "student_fallback": "Pelajar",
    "snow_closure_notice": "Penutupan Hari Salji — Laluan ke kampus terputus akibat salji tebal dan kelas hari ini dikecualikan.",
    "peerpulse_rank_one": "Kedudukan berubah: {who} baru sahaja mendaki ke tempat #1 dalam kelas! Separuh kelas mahu meminjam nota.",
    "peerpulse_bottom_three": "Minggu yang mencabar di papan kenyataan—khabarnya {who} jatuh ke tiga kedudukan terbawah kelas. Masa untuk mengulang kaji di perpustakaan.",
    "peerpulse_report_card": "Kad laporan Penggal {term}{grade_note} sudah ditampal secara rasmi—pelajar sudah berpusu-pusu di papan kenyataan kelas.",
    "peerpulse_snow_closure": "Salji lebat semalaman menutup laluan pengangkutan tempatan—kelas ditangguhkan sempena cuti salji mengejut!",
    "peerpulse_scar_early_curfew": "Pintu pagar dikunci tepat jam 17:00 di bawah perintah berkurung awal baharu—semua bergegas keluar sebelum rondaan bermula.",
    "peerpulse_scar_condemned_wing": "Mangga dan pita amaran kuning dipasang di seluruh sayap bangunan larangan hari ini. Tiada siapa pasti punca penutupannya.",
    "peerpulse_scar_club_lockout": "Semua bilik kelab dikunci tanpa tempoh selepas kesan buruk semester—presiden kelab kelam-kabut mencari tempat berkumpul.",
    "peerpulse_scar_conduct_crackdown": "Pihak fakulti melancarkan operasi disiplin ketat minggu ini—tiada kompromi untuk kelewatan atau ponteng kelas.",
}

SCHOOL_BANNER_STRINGS = {
    "someone": "Seseorang",
    "conflict_warning": "Bertembung dengan {name} pada {time}",
    "study_button": "Ulang Kaji Penggal ({minutes}m)",
    "study_header": "Ulang Kaji Kendiri",
    "paper_morning": "Kertas Teras Pagi",
    "paper_afternoon": "Kertas Amali Petang",
    "exam_focus": "Fokus",
    "exam_steady": "Tenang",
    "exam_gamble": "Pertaruh",
    "paper_n": "Kertas {number}",
    "final_exam": "Peperiksaan Akhir",
    "late_penalty": "Lewat (-1 mata)",
    "on_time": "Tepat Masa",
    "minutes_left": "{minutes}m lagi",
    "off_campus_rush": "Di luar kampus — Bergegas ke Kampus",
    "extra_effort": "Usaha Lebih",
    "regular_effort": "Usaha Biasa",
    "daydream": "Mengelamun",
    "period_n": "Sesi {slot}",
    "conduct_crackdown": "Kawalan Disiplin Ketat",
    "excused_pass": "Guna Pas Pengecualian",
}

SOCIAL_OVERHAUL_LABELS = {
    "traits": {
        "outgoing": "Peramah",
        "reserved": "Pendiam",
        "easygoing": "Santai",
    },
    "hobbies": {
        "reading": "Membaca",
        "sketching_art": "Melakar & Seni",
        "music_performance": "Muzik & Persembahan",
        "athletics_sparring": "Sukan & Latihan Tarung",
        "cooking_baking": "Memasak & Membakar",
        "tinkering_crafts": "Pertukangan & Kraf",
        "gaming_arcades": "Permainan Video & Arked",
        "stargazing_outdoors": "Mencerap Bintang & Alam Luar",
        "alchemy_brewing": "Alkimia & Bancuhan",
        "coding_netrunning": "Pengkodan & Netrunning",
        "research_mysteries": "Menyelidik Misteri",
        "cafe_hopping": "Meneroka Kafe",
        "meditation_shrine": "Meditasi & Ziarah Kuil",
        "street_exploration": "Meneroka Lorong & Kota",
    },
    "topics": {
        "books_lore": "Buku, Sejarah & Hikayat",
        "food_drink": "Makanan, Masakan & Minuman",
        "art_music": "Seni, Muzik & Persembahan",
        "sports_training": "Sukan, Kecergasan & Latihan Tarung",
        "craft_tech_magic": "Kraf, Teknologi & Teori Arkan",
        "games_hobbies": "Permainan, Teka-Teki & Hobi",
        "local_gossip": "Gosip Tempatan & Cerita Hangat",
        "mysteries_rumors": "Misteri, Rahsia & Khabar Angin Pelik",
        "nature_travel": "Alam, Langit & Kembara",
        "philosophy_duty": "Cita-Cita, Tanggungjawab & Pegangan",
        "romance_relationships": "Romantik, Minat Hati & Perhubungan",
        "rules_politics": "Peraturan, Kuasa & Politik Tempatan",
        "urban_legends_folklore": "Legenda Bandar & Cerita Rakyat",
        "anomalies_occult": "Anomali & Ilmu Ghaib",
        "spirit_folklore_creatures": "Istana Roh & Makhluk Legenda",
    },
    "topic_context_fantasy": {
        "anomalies_occult": "Makhluk Arkan & Hikayat Perjanjian",
    },
    "weather_groups": {
        "sunny_clear": "Cerah & Langit Terang",
        "breeze_mild": "Angin Nyaman & Sederhana",
        "fog_overcast": "Berkabut & Mendung",
        "rain_storms": "Hujan & Ribut",
        "snow_cold": "Salji & Sejuk Nyaman",
    },
    "social_categories": {
        "friendly": "Mesra",
        "funny": "Lucu",
        "deep": "Mendalam",
        "flirty": "Menggoda",
        "lewd": "Nakal",
        "bold": "Berani",
        "quest": "Misi",
        "utility": "Utiliti",
        "exit": "Keluar",
    },
    "energy_bands": {
        "lively": "Cergas",
        "engaged": "Berminat",
        "winding_down": "Mulai Penat",
        "drained": "Lesu",
    },
    "vibe_tiers": {
        "clicking": "Serasi",
        "warm": "Mesra",
        "casual": "Santai",
        "awkward": "Kekok",
    },
    "pills": {
        "hobby_unlocked": "Hobi Ditemui",
        "liked_topic_unlocked": "Topik Digemari Ditemui",
        "disliked_topic_unlocked": "Topik Tidak Digemari Ditemui",
        "seasonal_taste_unlocked": "Cita Rasa Bermusim Ditemui",
        "second_wind": "Tenaga Kedua",
        "milestone_gate_close_friend": "Ikatan Sedia Melangkah",
        "milestone_gate_confidant": "Ikatan Terdalam Menanti",
        "extended_stay_energy_depleted": "Masa Tambahan Tamat",
    },
    "settings": {
        "show_social_meter": "Tunjukkan Meter Sosial & Pemasa Tambahan",
        "show_social_meter_desc": "Paparkan bar Tenaga Sosial dan kiraan detik masa tambahan semasa perbualan",
    },
}

COMBAT_CLASSIFIER_KEYWORDS = {
    "quick": (
        "cepat", "pantas", "tikam", "tusuk", "tumbuk laju", "cergas",
        "kilat", "cucuk",
    ),
    "defend": (
        "elak", "tahan", "perisai", "tunduk", "sembunyi", "di balik",
        "berlindung", "lindung", "pertahan", "tepis", "lindung diri",
    ),
    "heavy": (
        "kuat", "hayun", "hentam", "pukul kuat", "rempuh", "hancur",
        "tebasan berat", "serbu", "sekuat hati", "hentak",
    ),
    "flee": (
        "lari", "cabut", "undur", "melarikan", "berundur", "lepas diri",
        "beredar cepat",
    ),
    "parley": (
        "pujuk", "runding", "bincang", "tenang", "menyerah", "rayu",
        "damai", "ejek", "cakap",
    ),
    "item": (
        "guna", "minum", "baling", "lontar", "sapu", "pembalut",
        "posyen", "eliksir", "botol", "bom",
    ),
}

COMBAT_BRIDGE_LABELS = {
    "mod.weather_active": "Cuaca",
    "mod.wet": "Basah",
    "mod.study_fatigue": "Letih Belajar",
    "mod.mental_burnout": "Kelesuan Mental",
    "mod.refreshed_mind": "Minda Segar",
    "mod.ambush": "Serangan Hendap",
    "mod.combat_vanished": "Menghilang",
    "mod.hidden": "Hendap Tersembunyi",
    "mod.cover": "Perlindungan",
    "mod.cover_light": "Perlindungan Ringan",
    "mod.cover_heavy": "Perlindungan Berat",
    "mod.prone": "Tiarap",
    "mod.restrained": "Terikat",
    "mod.low_light": "Cahaya Malap",
    "mod.acoustic_alert": "Amaran Akustik",
    "mod.brace_take_cover": "Bersiap & Berlindung di balik {prop}",
    "mod.break_free": "Lepaskan Diri",
    "mod.synergy_followup": "Sinergi Dipercayai",
    "mod.guardian_intercept": "Halangan Penjaga",
    "mod.morale_parley": "Tekanan Moral",
    "mod.composure_buffer": "Ketenangan Pasca-Tempur",
    "mod.tactical_intel": "Risikan Taktikal",
    "mod.masked_identity": "Identiti Bertopeng",
    "mod.authority_standing": "Autoriti Faksi",
    "impact.camaraderie": "Semangat Setia Kawan (+{amount})",
    "impact.synergy_followup": "Serangan Susulan Sinergi",
    "impact.guardian_intercept": "Halangan Penjaga Setia",
    "impact.hospital_checkin_dm": "Mesej Tanya Khabar Hospital",
    "impact.composure_buffer": "Penampan Ketenangan Pasca-Tempur",
    "impact.garment_wear": "Kesan Pakaian & Ketenangan",
    "impact.acoustic_alert": "Amaran Bunyi Tercetus",
    "impact.tactical_intel": "Risikan Papan Kes",
    "impact.witness_rumor": "Khabar Angin Saksi Pertempuran",
    "impact.witness_crime": "Laporan Jenayah Saksi",
    "impact.peerpulse_buzz": "Hebahan Tempur PeerPulse",
    "impact.threat_clock_up": "Jam Ancaman Meningkat (+1)",
    "impact.threat_clock_down": "Jam Ancaman Berkurang (-1)",
    "impact.medical_excuse": "Pengecualian Perubatan Sekolah Difailkan",
    "dm.hospital_checkin": "Hai — dengar cerita awak terpaksa dibawa keluar ke {location} selepas pertarungan tadi. Berehatlah dulu dan beritahu saya bila sudah pulih.",
    "peerpulse.combat_notable": "Khabar sekitar {location}: pertarungan sengit baru sahaja berakhir dan orang ramai masih memperkatakannya.",
    "peerpulse.combat_extraction": "Dengar ada seseorang terpaksa dikejarkan ke {location} selepas terkena serangan hebat hari ini — semoga cepat sembuh.",
}

QUALITY_LABELS_BY_GENRE = {
    "fantasy": {
        "gear": {"crude": "Kasar", "standard": "Piawai", "fine": "Halus Buatan", "masterwork": "Adikarya"},
        "clothing": {"crude": "Tenunan Rumah", "standard": "Piawai", "fine": "Tempahan Khas", "masterwork": "Busana Diraja"},
    },
    "modern": {
        "gear": {"crude": "Lebihan Stok", "standard": "Keluaran Kilang", "fine": "Gred Pertandingan", "masterwork": "Binaan Khas"},
        "clothing": {"crude": "Terpakai", "standard": "Harian", "fine": "Butik", "masterwork": "Pertukangan Halus"},
    },
    "high_school": {
        "gear": {"crude": "Lebihan Stok", "standard": "Keluaran Kilang", "fine": "Gred Pertandingan", "masterwork": "Binaan Khas"},
        "clothing": {"crude": "Terpakai", "standard": "Harian", "fine": "Butik", "masterwork": "Pertukangan Halus"},
        "props": {"crude": "Bajet", "standard": "Harian", "fine": "Premium", "masterwork": "Pertukangan Halus"},
    },
    "sci_fi": {
        "gear": {"crude": "Binaan Skrap", "standard": "Spek Tentera", "fine": "Terkalibrasi", "masterwork": "Prototaip Puncak"},
        "clothing": {"crude": "Gred Jalanan", "standard": "Potongan Piawai", "fine": "Barisan Pereka", "masterwork": "Busana Eksklusif"},
    },
    "steampunk": {
        "gear": {"crude": "Tuangan Kasar", "standard": "Gred Bengkel", "fine": "Pacuan Jam", "masterwork": "Mahaguru Rekacipta"},
        "clothing": {"crude": "Tenunan Biasa", "standard": "Kedai Jahit", "fine": "Tempahan Khas", "masterwork": "Busana Salon"},
    },
    "nuclear_post_apocalypse": {
        "gear": {"crude": "Bidan Terjun", "standard": "Diselamatkan", "fine": "Diperkukuh", "masterwork": "Sempurna Pra-Perang"},
        "clothing": {"crude": "Bertampal", "standard": "Dijumpai", "fine": "Dibaiki", "masterwork": "Pusaka Kubu"},
    },
}

ENCHANTMENT_LABELS_BY_GENRE = {
    "fantasy": {
        "none": "Tidak Bersihir",
        "minor": "Sihir Kecil",
        "major": "Sihir Besar",
        "mythic": "Relik Mitos",
    },
    "steampunk": {
        "none": "Tidak Terserap",
        "minor": "Sentuhan Eter",
        "major": "Serapan Eter",
        "mythic": "Adikarya Eter",
    },
    "anomalous": {
        "none": "Biasa",
        "minor": "Gred III — Terpendam",
        "major": "Gred II — Beresonans",
        "mythic": "Gred I — Berdaulat",
    },
    "non_magic": {
        "none": "Biasa",
        "minor": "Biasa",
        "major": "Biasa",
        "mythic": "Biasa",
    },
}

WEAPON_ARCHETYPE_LABELS = {
    "arming_sword": "Pedang Perisai",
    "bastard_sword": "Pedang Sebelah-Setengah",
    "pollaxe": "Kapak Bergalah",
}

EQUIPMENT_UI_LABELS = {
    "stance_versatile_braced": "Genggaman Berkembar Dua Tangan",
    "projectile_base": "Asas Projektil",
    "noise": "Bunyi",
    "concealment": "Penyembunyian",
    "thermal_insulated": "Berpenebat",
    "thermal_breathable": "Bernafas",
    "thermal_rainproof": "Kalis Hujan",
    "thermal_hazard_seal": "Kedap Bahaya",
    "visibility_concealable": "Mudah Disembunyikan",
    "visibility_overt_light": "Ketara (Ringan)",
    "visibility_overt_heavy": "Ketara (Berat)",
    "melee_power": "Kuasa Jarak Dekat",
    "ranged_power": "Kuasa Jarak Jauh",
    "melee_mult": "Pengganda Jarak Dekat",
    "style": "Gaya",
    "carry_bonus": "Bonus Muatan",
    "study_focus": "Fokus Belajar",
}

WORKSHOP_UI_LABELS = {
    "tab": "Bengkel",
    "title": "Bengkel Pertukangan",
    "subtitle": "Tingkatkan mutu pertukangan, selaraskan sihir, atau sucikan sumpahan.",
    "all_eligible": "Semua Layak",
    "equipped": "Dipakai",
    "backpack": "Beg Galas",
    "upgrade_quality": "Tingkat Kualiti",
    "upgrade_enchantment": "Tingkat Sihir",
    "reattune": "Selaras Semula",
    "cleanse_curse": "Sucikan Sumpahan",
    "rename": "Tukar Nama",
    "theme_fire": "Api",
    "theme_ice": "Ais",
    "theme_shock": "Kejutan",
    "theme_poison": "Racun",
    "theme_holy": "Suci",
    "theme_dark": "Gelap",
    "theme_earth": "Tanah",
    "theme_water": "Air",
    "theme_wind": "Angin",
    "theme_arcane": "Arkan",
    "theme_defense": "Pertahanan",
    "theme_agility": "Ketangkasan",
    "theme_electric": "Elektrik",
    "theme_bio": "Bio",
    "theme_aether": "Eter",
    "theme_physical": "Fizikal",
    "before": "Sebelum",
    "after": "Selepas",
    "cost": "Kos",
    "discount": "Diskaun",
    "apply": "Laksanakan",
    "capped": "Had Lokasi",
    "max_reached": "Maksimum Dicapai",
    "locked": "Dikunci",
    "empty": "Tiada peralatan yang layak dalam inventori anda.",
    "no_themes": "Tiada tema sihir tersedia.",
    "rename_placeholder": "Masukkan nama tersuai...",
    "rename_save": "Simpan Nama",
    "rename_unlocked_hint": "Penamaan semula dibuka pada Adikarya (Q4) atau Mitos (E3).",
    "magic_disabled_note": "Peningkatan sihir dinyahdayakan dalam senario ini.",
    "confirm_failed": "Naik taraf bengkel gagal.",
    "success": "Naik taraf bengkel berjaya diterapkan!",
    "curse_cleansed": "Sumpahan telah disucikan!",
    "pact_bound_locked": "Item terikat pakta tidak boleh diubah suai di bengkel.",
    "quest_locked": "Item terkunci misi tidak boleh diubah suai di bengkel.",
    "relic_locked": "Relik cerita rakyat kanonikal mengunci elemen dan tahap sihir.",
    "phone_disabled": "Bengkel hanya tersedia secara bersemuka di lokasi fizikal.",
    "closed_venue": "Bengkel ditutup di luar waktu operasi.",
}


