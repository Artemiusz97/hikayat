# Malay (ms) mechanics dictionary for Hikayat
from __future__ import annotations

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
    "Frostbitten": "Membeku",
    "Voltaic": "Voltaik",
    "Venom-Gorged": "Bisa Meluap",
    "Umbral": "Bayangan Kelam",
    "Sanctified": "Tersuci",
    "Mind-Warped": "Minda Terherot",
    "Cinder-Clad": "Bersalut Bara",
    "Aether-Bound": "Terikat Eter",
    "Berserking": "Mengamuk",
    "Armored-Plated": "Berplat Perisai",
    "Regenerating": "Memulih Diri",
    "Thorns-Carapace": "Karapas Berduri",
    "Siphoning": "Menyedut",
    "Iron-Willed": "Bertekad Besi",
    "Chem-Frenzied": "Gila Bahan Kimia",
    "Tactician": "Ahli Taktik",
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
SPEAK_WITH_NPC_TEMPLATE = "Bercakap dengan {name}"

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
    "magic": (
        "lontar sihir", "sihir", "jampi", "mantera", "seru", "bola api",
        "panah bayang", "serpihan ais", "sembuh", "sumpahan",
        "jampi pantas", "lontar pantas", "sihir pantas", "cepat sihir",
        "jampi lampau", "sihir lampau", "kuasa penuh", "terlampau",
        "tusukan minda", "percikan suci", "damak bisa",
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
    "purified_relic": "Relik Disucikan",
    "cursed_relic": "Relik Disumpah",
    "signature_passive": "Pasif Utama",
    "anomalous_passives": "Pasif Anomali",
    "granted_spell": "Sihir Diberikan",
    "mod_slots": "Mod {used}/{max}",
    "installed_mods": "Mod Dipasang",
    "grouped_wards": "Perisai Kumpulan",
    "elemental_resistances": "Ketahanan Elemen",
    "wards_passives_title": "Perisai, Ketahanan & Pasif Peralatan",
    "grouped_wards_label": "Perisai Kumpulan",
    "elemental_resistances_label": "Ketahanan Elemen",
    "regen_label": "Pemulihan",
    "status_resistances_label": "Ketahanan Status",
    "active_passives_label": "Pasif Peralatan Aktif",
    "cursed_warnings_label": "Amaran Relik Disumpah",
    "no_wards_or_passives": "Tiada perisai, ketahanan atau pasif peralatan aktif.",
    "buildcraft_stats_label": "Statistik Tempur Binaan",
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
    "reforge_affix": "Tempa Semula Afiks",
    "switch_passive": "Tukar Pasif",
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
    "theme_psychic": "Psikik",
    "install_mod": "Pasang Mod",
    "remove_mod": "Tanggalkan Mod",
    "mods_will_be_stripped": "Membangkitkan item ini menanggalkan mod yang dipasang dan mengkreditkan 50% kos mod yang dibayar.",
    "mod_refund_exceeds_fee": "Kredit pulangan mod melebihi yuran kebangkitan; kos naik taraf dihadkan kepada 0.",
    "legacy_affixes_will_reroll": "Afiks sihir lama akan dijana semula sepenuhnya semasa penyelarasan semula.",
    "mods_title": "Mod & Aksesori Taktikal",
    "mod_slots": "Mod {used}/{max}",
    "no_mods_installed": "Tiada mod dipasang.",
    "no_compatible_mods": "Tiada mod serasi tersedia.",
    "mod_refund_preview": "Pulangan: +{amount}",
    "mod_group_occupied": "Kumpulan lekapan sudah terisi",
    "conversion_mod_conflict": "Hanya satu mod tukaran elemen dibenarkan",
    "added_affixes": "Afiks Ditambah",
    "removed_affixes": "Afiks Dibuang",
    "signature_passive_preview": "Pratonton Pasif Utama",
    "mod_installed": "Mod dipasang!",
    "mod_removed": "Mod ditanggalkan!",
    "choose_affix": "Pilih Afiks",
    "choose_passive": "Pilih Cabang Pasif",
    "replace_affix": "Afiks untuk Diganti",
    "passive_switched": "Pasif utama ditukar!",
    "affix_reforged": "Afiks ditempa semula!",
    "current_branch": "Cabang Semasa",
    "branch_a": "Cabang A",
    "branch_b": "Cabang B",
    "coexists_note": "Mod dan sihir wujud bersama pada item ini (maks. 1 sumber tukaran elemen).",
    "legacy_reforge_hint": "Selaraskan semula item lama ini sekali untuk memindahkan afiksnya bagi penempaan semula",
}

ELEMENT_LABELS = {
    "physical": "Fizikal",
    "ballistic": "Balistik",
    "explosive": "Letupan",
    "energy": "Tenaga",
    "fire": "Api",
    "water": "Air",
    "wind": "Angin",
    "earth": "Tanah",
    "ice": "Ais",
    "electric": "Elektrik",
    "bio": "Bio",
    "arcane": "Arkan",
    "holy": "Suci",
    "dark": "Gelap",
    "psychic": "Psikik",
    "lightning": "Kilat",
    "arc_emp": "Arka / EMP",
    "poison": "Racun",
    "toxin": "Toksin",
    "aether": "Eter",
    "cognito": "Kognito",
    "neural": "Neural",
    "frost": "Fros",
    "cryo": "Krio",
}

SCANDAL_STRINGS = {
    "scandal_kin_exposed": "{witness} baru sahaja nampak {player} dan {partner} terlalu rapat di {location} — semua orang terkejut adik-beradik sanggup melampaui batas!",
    "scandal_authority_exposed": "Berita tersebar pantas: {witness} menangkap {player} berasmara secara tidak wajar dengan {partner} di {location}. Pihak atasan sangat berang.",
    "scandal_rival_exposed": "Khabar angin pengkhianatan tersebar selepas {witness} ternampak {player} berjumpa {partner} secara rahsia di {location} — puak lawan menuduh pembelotan!",
    "scandal_infidelity_exposed": "Skandal besar: {witness} menangkap {player} berselindung dengan {partner} di {location} di belakang pasangan sendiri!",
    "hush_secret_label": "Diamkan {witness} tentang anda dan {partner} (Sumpah Rahsia)",
}

GROUPED_WARD_LABELS = {
    "thermal_ward": "Perisai Termal",
    "storm_ward": "Perisai Ribut",
    "terra_ward": "Perisai Tanah",
    "hazard_ward": "Perisai Bahaya",
    "astral_ward": "Perisai Astral",
}

AFFIX_LABELS = {
    "atk_pct": "Serangan %",
    "matk_pct": "Ser. Sihir %",
    "acc": "Ketepatan",
    "macc": "Ketepatan Sihir",
    "crit": "Peluang Krit.",
    "crit_damage": "Kerosakan Krit.",
    "execute_bonus": "Bonus Penamat",
    "bleed_chance": "Peluang Berdarah",
    "first_strike_crit": "Krit Serangan Pertama",
    "spell_crit_bonus": "Krit Sihir",
    "fire_convert": "Tukaran Api",
    "water_convert": "Tukaran Air",
    "wind_convert": "Tukaran Angin",
    "earth_convert": "Tukaran Tanah",
    "ice_convert": "Tukaran Ais",
    "electric_convert": "Tukaran Elektrik",
    "bio_convert": "Tukaran Bio",
    "arcane_convert": "Tukaran Arkan",
    "holy_convert": "Tukaran Suci",
    "dark_convert": "Tukaran Gelap",
    "psychic_convert": "Tukaran Psikik",
    "armor_penetration": "Tembusan Perisai",
    "poise_shred": "Hancur Imbangan",
    "lifesteal": "Sedut Nyawa",
    "ambush_bonus": "Bonus Serkap",
    "elemental_amp": "Penguat Elemen",
    "init_mod": "Inisiatif",
    "stun_res": "Kebal Pening",
    "knockdown_res": "Kebal Tumbang",
    "hazard_res": "Kebal Bahaya",
    "dt_bonus": "DT Fizikal",
    "magic_dt": "DT Sihir",
    "eva": "Elakan",
    "block_chance": "Peluang Sekat",
    "counter_thorns": "Balas Duri",
    "riposte_chance": "Peluang Tangkis Balas",
    "guard_bonus": "Bonus Pengadang",
    "status_duration": "Tempoh Status",
    "thermal_ward": "Perisai Termal",
    "storm_ward": "Perisai Ribut",
    "terra_ward": "Perisai Tanah",
    "hazard_ward": "Perisai Bahaya",
    "astral_ward": "Perisai Astral",
    "physical_res": "Kebal Fizikal",
    "omni_res": "Kebal Menyeluruh",
    "max_hp": "HP Maks.",
    "max_mp": "MP Maks.",
    "hp_regen": "Pulih HP",
    "mp_regen": "Pulih MP",
    "mp_on_hit": "MP bila Kena",
    "hp_on_kill": "HP bila Bunuh",
    "mp_on_kill": "MP bila Bunuh",
    "stealth": "Sembunyi",
    "thermal_comfort": "Keselesaan Termal",
    "cha": "Karisma",
    "per": "Persepsi",
    "carry_bonus": "Kapasiti Muatan",
}

MOD_LABELS = {
    "sound_suppressor": "Peredam Bunyi",
    "recoil_compensator": "Pemampas Anjalan",
    "rifled_accelerator": "Pemecut Berpilin / Pencekik",
    "reflex_sight": "Pejera Refleks",
    "precision_scope": "Skop Pintar / Jitu",
    "thermal_targeter": "Penyasar Termal",
    "angled_foregrip": "Pemegang Depan Bersudut",
    "stabilizer_bipod": "Dwipod / Penstabil",
    "underbarrel_shock_mount": "Lekapan Kejutan Bawah Laras",
    "match_grade_receiver": "Penerima AP / Gred Tanding",
    "hair_trigger_cycling": "Pemicu Pantas / Kitaran Laju",
    "arc_capacitor_core": "Teras Kapasitor Arka / Plasma",
    "serrated_edge": "Mata Bergerigi / Mikro-Asah",
    "weighted_tungsten_core": "Teras Tungsten Berpemberat",
    "monomolecular_arc_edge": "Mata Monomolekul / Arka",
    "ergonomic_tac_wrap": "Balutan Taktikal Ergonomik",
    "counterweighted_pommel": "Hulu Berimbang",
    "matte_stealth_finish": "Kemasan Kusam Sembunyi",
    "bio_edge_treat": "Rawatan Mata Kakisan / Bio",
    "ballistic_weave_layer": "Lapisan Tenunan Balistik",
    "level_iv_ceramic_insert": "Sisipan Seramik Tahap-IV",
    "anti_puncture_mesh": "Jaring Anti-Tusukan",
    "ablative_energy_plating": "Plat Tenaga Ablatif",
    "thermal_insulation_lining": "Lapisan Penebat Termal",
    "nbc_bio_hazard_seal": "Kedap NBC / Bio-Bahaya",
    "acoustic_dampening_mesh": "Jaring Peredam Akustik",
    "faraday_surge_lining": "Lapisan Lonjakan Faraday",
    "servo_assist_frame": "Rangka Bantuan Servo",
    "biometric_auto_injector": "Auto-Suntik Biometrik",
    "active_camo_shroud": "Selubung Penyamaran Aktif",
    "tactical_hud_visor": "Visor HUD Taktikal",
    "reinforced_breacher_boss": "Bonjol Pemecah Diperkukuh",
    "flash_hider_shroud": "Selubung Penyembunyi Kilat",
    "heavy_muzzle_brake": "Brek Muncung Berat",
    "bureau_telemetry_optic": "Optik Telemetri Biro",
    "brass_vernier_sight": "Pejera Vernier Loyang",
    "tactical_laser_module": "Modul Laser Taktikal",
    "bayonet_lug_rig": "Lekapan Pengunci Bayonet",
    "overpressure_chamber": "Kebuk Tekanan Lampau",
    "clockwork_autoloader": "Pemuat Automatik Mekanikal",
    "prismatic_focus_lens": "Kanta Fokus Prismatik",
    "cryo_heatsink_shroud": "Selubung Penyerap Haba Krio",
    "overcharge_flux_coil": "Gegelung Fluks Lebihan Cas",
    "cryo_phase_cell": "Sel Fasa Krio",
    "thermal_plasma_core": "Teras Plasma Termal",
    "magnetic_recoil_gyro": "Giro Anjalan Magnetik",
    "composite_recurve_limbs": "Lengan Busur Komposit",
    "heavy_winch_drawstring": "Tali Tarik Win Berat",
    "string_silencer_whiskers": "Peredam Tali Busur",
    "tension_cam_pulley": "Takal Sesondol Ketegangan",
    "serrated_broadhead_rig": "Mata Panah Bergerigi",
    "weighted_balance_flutes": "Alur Imbangan Berpemberat",
    "clockwork_bolt_feeder": "Penyalur Bolt Mekanikal",
    "aether_condenser_ring": "Gelang Pemeluwap Eter",
    "voltaic_amplifier_coil": "Gegelung Penguat Voltan",
    "chronometer_focus_array": "Susunan Fokus Kronometer",
    "insulated_brass_grip": "Pemegang Loyang Berpenebat",
    "fullered_executioner_edge": "Mata Algojo Beralur",
    "vibro_oscillator_core": "Teras Penggetar Vibro",
    "kinetic_siphon_hilt": "Hulu Sifon Kinetik",
    "blood_grooved_wrap": "Pembalut Alur Darah",
    "thermite_edge_filament": "Filamen Mata Termit",
    "hume_etched_ward_polish": "Gilapan Perisai Ukiran Hume",
    "duelist_knuckle_guard": "Pelindung Buku Jari Penduel",
    "spiked_parry_crossguard": "Palang Tangkis Berduri",
    "brass_gyro_counterguard": "Pelindung Balas Giro Loyang",
    "reactive_thorn_studs": "Paku Duri Reaktif",
    "riveted_boiler_plate": "Plat Dandang Berivet",
    "hume_baffle_laminate": "Laminat Penyekat Hume",
    "kinetic_gel_padding": "Pelapik Gel Kinetik",
    "aetheric_silk_underweave": "Tenunan Dalam Sutera Eterik",
    "coolant_mesh_liner": "Lapisan Jaring Penyejuk",
    "adrenal_kill_stim": "Perangsang Adrenalin Pembunuh",
    "aether_capacitor_pack": "Pek Kapasitor Eter",
    "auto_polarizing_visor": "Visor Pengutuban Auto",
    "rebreather_scrubber_pod": "Pod Penapis Pernafasan",
    "magnetic_grip_actuators": "Penggerak Cengkaman Magnetik",
    "weighted_knuckle_inserts": "Sisipan Buku Jari Berpemberat",
    "pneumatic_stride_dampeners": "Peredam Langkah Pneumatik",
    "mag_lock_anchor_soles": "Tapak Sauh Kunci-Mag",
    "shock_bulwark_emitter": "Pemancar Benteng Kejutan",
}

MOUNT_GROUP_LABELS = {
    "muzzle": "Muncung",
    "optic": "Optik",
    "underbarrel": "Bawah Laras",
    "internals": "Dalaman",
    "emitter": "Pemancar",
    "limbs_string": "Lengan & Tali",
    "edge_core": "Mata & Teras",
    "grip": "Pemegang",
    "coating": "Salutan",
    "guard_hilt": "Pelindung & Hulu",
    "plating": "Plat Perisai",
    "lining": "Lapisan Dalam",
    "system": "Sistem",
}

REACTION_LABELS = {
    "conductive_surge": "Lonjakan Konduktif",
    "flash_freeze": "Beku Kilat",
    "steam_burst": "Letusan Stim",
    "volatile_ignite": "Nyalaan Meruap",
    "shatter": "Berkecai",
}

COMBAT_CAST_MODE_KEYWORDS = {
    "snap": ("jampi pantas", "lontar pantas", "sihir pantas", "cepat sihir", "denyut pantas"),
    "standard": ("jampi piawai", "tempo piawai"),
    "overcast": ("jampi lampau", "sihir lampau", "kuasa penuh", "terlampau", "lampau pacu"),
}

ARCANE_ART_LABELS = {
    "conduit": "Penyalur",
    "bastion": "Benteng",
    "bane": "Sumpahan",
    "noetics": "Noetik",
    "calling": "Seruan",
    "flux": "Fluks",
    "aetherics": "Eterik",
    "stabilizer": "Penstabil",
    "corrosive": "Kakisan",
    "mesmerics": "Mesmerik",
    "automata": "Automata",
    "chrono_steam": "Krono-Stim",
    "overload": "Beban Lampau",
    "firewall": "Tembok Api",
    "malware": "Perisian Hasad",
    "neural": "Neural",
    "proxies": "Proksi",
    "overclock": "Pacu Lampau",
}

METAMAGIC_RUNE_LABELS = {
    "vampiric": "Sentuhan Pontianak",
    "sundering": "Pemecah Perisai",
    "empowered": "Diperkasakan",
    "quickened": "Dipercepat",
    "twinned": "Berganda",
    "cleansing": "Penyucian",
    "lingering": "Berpanjangan",
    "warded": "Berperisai",
    "decoy": "Bayangan Cermin",
    "catalytic": "Pemangkin",
    "seeking": "Penjejak",
}

CAST_MODE_LABELS = {
    "snap": "Pantas",
    "standard": "Piawai",
    "overcast": "Lampau",
    "quick_pulse": "Denyut Pantas",
    "overdrive": "Pacu Lampau",
    "cast_mode_label": "Mod Lontaran",
    "resonance_tempo_label": "Tempo Resonans",
    "locked_standard": "Dikunci ke Piawai",
}

OOC_MAGIC_MESSAGES = {
    "not_found": "Definisi sihir tidak ditemui.",
    "not_learned": "Anda belum mempelajari sihir ini.",
    "ultimate_combat_only": "Kemahiran Muktamad memerlukan resonans pertempuran dan tidak boleh dilontar di luar pertarungan.",
    "pact_combat_only": "Seruan Perjanjian Entiti terhad kepada pertempuran aktif.",
    "basic_combat_only": "Serangan Resonans Asas hanya boleh digunakan dalam pertempuran.",
    "mp_full": "Simpanan MP anda sudah berada pada tahap penuh.",
    "meditation_cooldown": "Meditasi arkanum memerlukan masa pemulihan sebelum disalurkan semula.",
    "scan_already_active": "Imbasan Resonans sudah tersedia dan aktif.",
    "insufficient_mp": "MP tidak mencukupi untuk melontar sihir ini.",
    "cast_success": "Melontar {spell}.",
    "cast_blocked": "Tidak dapat melontar sihir buat masa ini.",
}

ANOMALOUS_MAGIC_LABELS = {
    "attr_holy": "Suci",
    "attr_dark": "Jurang Kelam",
    "attr_psychic": "Kognito",
    "break_holy": "Penyucian Kudus",
    "break_dark": "Gerhana Jurang",
    "break_psychic": "Retakan Kognito",
    "keystone_holy": "Meterai Pengusiran Agung",
    "keystone_dark": "Kelaparan Umbral",
    "keystone_psychic": "Runtuhan Kognito",
    "medium_ordnance_imbued": "Disalut [{turns}t]",
    "medium_somatic_overdrive": "Pacu Lampau [{turns}t]",
    "medium_resonance_focus": "Fokus [{stacks}/3]",
    "medium_resonance_scan_active": "Imbasan Resonans Aktif",
    "scan_revealed": "Imbasan Resonans mendedahkan kelemahan tersembunyi: {weaknesses}.",
    "scan_primed": "Imbasan Resonans disiapkan untuk pertempuran anomali seterusnya.",
    "reattune_title": "Penyelarasan Semula Kebangkitan Lama",
    "reattune_button": "Selaraskan Semula Kebangkitan",
    "reattune_confirm": "Sahkan Penyelarasan Semula",
    "reattune_success": "Kebangkitan diselaraskan semula kepada {attribute}.",
    "boss_overcast_telegraph": "Isyarat Lontaran Lampau",
    "overcast_interrupted": "Lontaran Lampau Diganggu!",
}

CONSUMABLE_VERB_KEYWORDS = {
    "share": (
        "kongsi", "berkongsi", "pelawa makan", "pelawa minum",
        "hidang bersama", "jamu bersama", "angkat gelas",
    ),
    "coat": (
        "salut", "sapu salutan", "sapukan racun", "racuni bilah",
        "lumur senjata", "minyakkan bilah",
    ),
    "dose": (
        "campur diam-diam", "titiskan", "bubuh ubat",
        "masukkan racun", "selitkan dos",
    ),
    "throw": (
        "baling", "lempar", "campak", "letupkan", "lempar bom asap",
    ),
    "eat_drink": (
        "makan", "minum", "hirup", "kunyah", "gigit",
        "jamah", "santap", "teguk", "telan",
    ),
    "use": ("guna", "gunakan", "pakai", "suntik", "telan"),
}

CONSUMABLE_SLOT_LABELS = {
    "meal": "Hidangan",
    "drink": "Minuman",
    "elixir": "Eliksir",
    "coating": "Salutan",
    "narrative": "Aura",
    "ooc_prep": "Luar Tempur",
    "quick_belt": "Tali Pinggang Pantas",
}

CONSUMABLE_SUBROLE_LABELS = {
    "recovery": "Pemulihan",
    "hybrid_recovery": "Pemulihan Hibrid",
    "remedy": "Penawar",
    "offense": "Serangan",
    "defense": "Pertahanan",
    "mobility": "Ketangkasan",
    "precision": "Ketepatan",
    "barrier": "Perisai",
    "sustain": "Daya Tahan",
    "ward": "Perlindungan Unsur",
    "mental_ward": "Perlindungan Minda",
    "stealth": "Senyap",
    "coating": "Salutan",
    "weapon_coating": "Salutan Senjata",
    "aoe_damage": "Letupan Kawasan",
    "single_damage": "Serangan Sasaran",
    "aoe_cc": "Gangguan",
    "stealth_escape": "Asap Pelarian",
    "covert": "Sulit",
    "nsfw_narrative": "Intim",
    "vitality": "Hidangan Mengenyangkan",
    "morale": "Sajian Penenang",
    "agility": "Hidangan Ringan",
    "endurance": "Bekalan Kembara",
    "luxury": "Jamuan Mewah",
    "focus": "Minuman Fokus",
    "calm": "Teh Herba",
    "refresh": "Minuman Sejuk",
    "comfort": "Minuman Hangat",
    "alcohol": "Minuman Keras",
    "ceremonial": "Eliksir Istiadat",
}

CONSUMABLE_THERMAL_LABELS = {
    "warming": "Menghangatkan",
    "cooling": "Menyejukkan",
    "drying": "Mengeringkan",
}

CONSUMABLE_STATUS_LABELS = {
    "well_fed": "Kenyang",
    "refreshed": "Segar",
    "focused": "Fokus",
    "tipsy": "Pening Sedikit",
    "drunk": "Mabuk",
    "drowsy": "Mengantuk",
    "loosened": "Mulut Terbuka",
    "scent_masked": "Bau Terlindung",
    "pheromone_aura": "Aura Feromon",
    "relaxed_and_warm": "Tenang & Hangat",
    "aroused": "Terangsang",
    "asleep": "Tertidur",
}

CONSUMABLE_FEEDBACK_TEMPLATES = {
    "combat_ooc_only": "Makanan dan minuman hanya boleh diambil di luar pertempuran.",
    "share_success": "Berkongsi {item} dengan {target}.",
    "share_loved": "Berkongsi {item} dengan {target} — mereka sangat menyukainya!",
    "share_declined": "Anda menikmati {item} sementara {target} menolak dengan sopan.",
    "share_cap_reached": "Berkongsi {item} dengan {target} (anda berasa segar).",
    "slot_replaced": "Menggantikan {prev} dengan {next}.",
    "covert_dose_success": "Berjaya menyelitkan {item} kepada {target} secara diam-diam.",
    "covert_dose_failed": "{target} menangkap anda cuba memasukkan {item}!",
    "sobered_up": "Menghilangkan mabuk dan menenangkan deria anda.",
    "study_shield_absorbed": "{drink} melindungi anda daripada Keletihan Belajar.",
}

CORE_ATTRIBUTE_LABELS = {
    "core_attributes": "Atribut Teras",
    "group_body": "Tubuh",
    "group_mind": "Minda",
    "group_fate": "Takdir",
    "STR": "Kekuatan",
    "AGI": "Ketangkasan",
    "END": "Ketahanan",
    "INT": "Kecerdasan",
    "PER": "Persepsi",
    "CHA": "Karisma",
    "LUK": "Tuah",
    "apex_badge": "PUNCAK",
    "retrain_attributes": "Latih Semula Atribut",
    "threat_gap_formidable": "Gerun",
    "threat_gap_overwhelming": "Menggerunkan",
    "level_up_title": "Naik Tahap!",
    "apex_eligible": "Puncak Tahap-11 Tersedia!"
}

APTITUDE_BUILD_LABELS = {
    "generalist": "Serba Boleh",
    "vanguard": "Perintis",
    "duelist": "Pendekar",
    "sentinel": "Pengawal",
    "warlord": "Panglima",
    "battlemage": "Ahli Sihir Tempur",
    "brawler": "Petarung",
    "skirmisher": "Penyerang Ringan",
    "scout": "Peninjau",
    "swashbuckler": "Perwira",
    "spellblade": "Pedang Sihir",
    "trickster": "Licik",
    "warden": "Penjaga",
    "anchor": "Tunjang",
    "bastion_scholar": "Cendekiawan Kubu",
    "survivor": "Pemintas Hayat",
    "strategist": "Ahli Strategi",
    "diplomat": "Diplomat",
    "prodigy": "Anak Ajaib",
    "envoy": "Utusan",
    "opportunist": "Peluang",
    "charmer": "Penawan",
    "apex_str": "Titan",
    "apex_agi": "Bayangan",
    "apex_end": "Kebal",
    "apex_int": "Minda Agung",
    "apex_per": "Mata Helang",
    "apex_cha": "Daulat",
    "apex_luk": "Disentuh Takdir"
}

ATTRIBUTE_ALLOCATION_MESSAGES = {
    "apex_confirm_required": "Kenaikan Puncak Tahap-11 memerlukan pengesahan jelas.",
    "apex_level_locked": "Puncak Tahap-11 memerlukan Tahap {min_level} atau lebih tinggi.",
    "apex_insufficient_points": "Puncak Tahap-11 memerlukan {cost} mata atribut belum diagih.",
    "apex_already_claimed": "Atribut lain telah menuntut satu-satunya Puncak Tahap-11 watak ini.",
    "in_combat_sim": "Tidak boleh melatih semula atribut di dalam Bilik Simulasi Tempur.",
    "in_desire_room": "Tidak boleh melatih semula atribut di dalam Bilik Keinginan.",
    "in_combat": "Tidak boleh melatih semula atribut semasa pertempuran aktif.",
    "not_in_safe_hub": "Latihan semula hanya tersedia di hab selamat (rumah, klinik, kuil, dojo, atau markas puak).",
    "insufficient_gold": "Emas tidak mencukupi (memerlukan {gold}G)."
}

ATTRIBUTE_BREAKPOINT_LABELS = {
    "str_4": {
        "title": "Genggaman Kukuh",
        "combat": "+5% hakisan goyah dan +5 slot muatan.",
        "non_combat": "+5 slot muatan dan +1 kelebihan ujian Olahraga / PJK."
    },
    "str_7": {
        "title": "Kuasa Menghancur",
        "combat": "+10% kerosakan senjata berat dan +10% tahan tumbang.",
        "non_combat": "-15% keletihan fizikal dan +1 kelebihan Berani / Kelab Sukan."
    },
    "str_10": {
        "title": "Gergasi Kebal",
        "combat": "+10% penembusan perisai berat/tanpa senjata dan +15% tahan goyah.",
        "non_combat": "+10 slot, kerja berat mudah, dan +1 kelebihan Kehadiran Fizikal."
    },
    "str_11": {
        "title": "Titan",
        "combat": "+15% penembusan, goyah pada krit, dan +2 Ugut/Berani.",
        "non_combat": "Menguasai cabaran fizikal dengan +2 Olahraga/Berani/Ugut."
    },
    "agi_4": {
        "title": "Langkah Pantas",
        "combat": "+6 Inisiatif dan +4 Elak.",
        "non_combat": "-4 bunyi hendap dan +1 kelebihan Gurauan Tangkas / Masa."
    },
    "agi_7": {
        "title": "Kabur Pantas",
        "combat": "8% peluang susulan tangan kiri dan +10 hendap.",
        "non_combat": "+10 hendap dan +1 kelebihan Lolos / Mengelak Perintah Berkurung."
    },
    "agi_10": {
        "title": "Aliran Gelincir",
        "combat": "+12 Inisiatif dan +10% krit balas elakan pertama.",
        "non_combat": "-10% kos tenaga sosial gurauan dan ketepatan masa mudah."
    },
    "agi_11": {
        "title": "Bayangan",
        "combat": "+35 INIT Pusingan-1, +10 Elak, 15% susulan, +2 Hendap/Lari.",
        "non_combat": "Undur diri daripada situasi janggal dengan mudah (+2 Hendap/Lari)."
    },
    "end_4": {
        "title": "Paru-paru Besi",
        "combat": "+2 DT Fizikal dan +10% tahan bahaya.",
        "non_combat": "-25% tempoh letih belajar, had penalti -6, -25% ketidakselesaan cuaca."
    },
    "end_7": {
        "title": "Nafas Kedua",
        "combat": "Pemulihan HP min 4 (+1 setiap END > 6) dan -3% penalti letih belajar.",
        "non_combat": "-50% tempoh letih belajar, had -4, +1 kelebihan Ketenangan."
    },
    "end_10": {
        "title": "Kubu Teguh",
        "combat": "+10% tahan pegun & tumbang serta -5% kerosakan diterima.",
        "non_combat": "Kebal lesu belajar dan +15 tenaga sosial."
    },
    "end_11": {
        "title": "Kebal",
        "combat": "Sekali per tempur Cekal (+6 DT), kebal cuaca, -50% letih belajar.",
        "non_combat": "Kebal cuaca & letih belajar, +25 tenaga sosial, +2 Ketenangan."
    },
    "int_4": {
        "title": "Fokus Tajam",
        "combat": "+1 pemulihan MP dan +5% kuasa sihir & status.",
        "non_combat": "+10% perolehan kajian akademik."
    },
    "int_7": {
        "title": "Berwawasan",
        "combat": "-1 kos MP sihir dan +1 kelebihan Petunjuk / Kajian / Peperiksaan.",
        "non_combat": "Bonus kecekapan belajar dan +1 kelebihan Petunjuk / Kajian / Peperiksaan."
    },
    "int_10": {
        "title": "Sarjana Sihir",
        "combat": "+8% krit sihir dan +20% ledakan tindak balas unsur.",
        "non_combat": "+20% kajian akademik dan wawasan pemeriksaan tambahan."
    },
    "int_11": {
        "title": "Minda Agung",
        "combat": "-15% MP, +15% kuasa sihir, +10% DR sihir, +2 Akademik/Petunjuk.",
        "non_combat": "Kesan percanggahan automatik, penguasaan peperiksaan (+2 Akademik/Debat)."
    },
    "per_4": {
        "title": "Mata Tajam",
        "combat": "+4 Ketepatan dan +5% kerosakan krit.",
        "non_combat": "+1 kelebihan ujian Perincian dan Pemeriksaan."
    },
    "per_7": {
        "title": "Renungan Analitik",
        "combat": "Buka automatik Tahap 1 Dossier & 1 kelemahan, +5% AP.",
        "non_combat": "Buka automatik Tahap 1 Dossier dan +1 kelebihan Kesan Bohong."
    },
    "per_10": {
        "title": "Penglihatan Helang",
        "combat": "+10% AP, +10% rosak krit, kebal silau tergelincir.",
        "non_combat": "Baca perubahan emosi awal dan +1 kelebihan Baca Niat."
    },
    "per_11": {
        "title": "Mata Helang",
        "combat": "Imbas semua kelemahan, +15% rosak krit, +10% AP, +2 PER/Kesan Bohong.",
        "non_combat": "Bacaan pasif bentuk badan tersembunyi & motif (+2 PER/Baca Niat)."
    },
    "cha_4": {
        "title": "Suara Pembangkit",
        "combat": "+5% ATK rakan (atau +4% rundingan solo).",
        "non_combat": "+1 kemesraan keluar harian dan diskaun kedai 5%."
    },
    "cha_7": {
        "title": "Peneraju Dipercayai",
        "combat": "+6 ACC rakan, +10% kerosakan sinergi (atau +10% tahan moral solo).",
        "non_combat": "-10% susut tenaga sosial dan +1 kelebihan Pujuk/Pikat/Tipu."
    },
    "cha_10": {
        "title": "Aura Memerintah",
        "combat": "-1 DC rundingan dan diskaun kedai 8%.",
        "non_combat": "Diskaun kedai 8% dan -1 DC Kepimpinan / Jernihkan Suasana."
    },
    "cha_11": {
        "title": "Daulat",
        "combat": "+15% ATK rakan, +1 had sinergi, rundingan maks, diskaun 15%, +2 Sosial.",
        "non_combat": "Diskaun 15%, -20% susut sosial, mesra khalayak, +2 Sosial/Kepimpinan."
    },
    "luk_4": {
        "title": "Bertuah",
        "combat": "+4% peluang krit dan +10% berat rampasan luar biasa.",
        "non_combat": "+5% bonus penemuan jarang."
    },
    "luk_7": {
        "title": "Kebetulan Indah",
        "combat": "Penyelamat Kebetulan sekali per tempur.",
        "non_combat": "-15% risiko gagal kritikal luar tempur dan +10% gaji sambilan."
    },
    "luk_10": {
        "title": "Beruntung Besar",
        "combat": "+6% peluang krit dan +20% berat rampasan jarang.",
        "non_combat": "+15% penemuan jarang dan pemulihan tersasul janggal."
    },
    "luk_11": {
        "title": "Disentuh Takdir",
        "combat": "Keajaiban sekali per tempur, +25% rampasan mitos, +2 LUK/Liaran.",
        "non_combat": "Sifar gagal kritikal pada peluang 50%+, +25% penemuan jarang, +2 LUK."
    }
}

EDGE_HINT_LABELS = {
    "overwhelming_edge": "Kelebihan ketara",
    "overwhelming_edge_tooltip": "Mudah dibaca — kelebihan ketara",
    "clear_edge": "Peluang cerah",
    "clear_edge_tooltip": "Peluang cerah",
    "even_match": "Seimbang",
    "even_match_tooltip": "Seimbang",
    "uphill": "Lawan tenang",
    "uphill_tooltip": "Lawan tenang — bina keserasian atau pengaruh",
    "formidable": "Aura menggerunkan",
    "formidable_tooltip": "Aura menggerunkan — amat sukar dibaca",
}

DOSSIER_STAGE_LABELS = {
    "stage_0": "Asing · Belum Dibaca",
    "stage_1": "Tahap 1 · Dibaca",
    "stage_2": "Tahap 2 · Dikenali",
    "stature_label": "Pembawaan / Taraf",
    "debug_unmasked_badge": "DEBUG · Terdedah",
    "stature_untested": "Belum Teruji",
    "stature_seasoned": "Berpengalaman",
    "stature_veteran": "Veteran",
    "stature_formidable": "Menggerunkan",
    "stature_legendary": "Lagenda",
    "stature_mythic": "Mitos",
}

MERCHANT_V2_TEXT = {
    "tier_local": "Tempatan",
    "tier_town": "Bandar",
    "tier_master": "Pakar",
    "rank_newcomer": "Pelawat Baharu",
    "rank_regular": "Pelanggan Tetap",
    "rank_valued_patron": "Pelanggan Dihargai",
    "rank_vip": "VIP",
    "haggle_crit_success": "Tawar-menawar yang hebat! Penjaga kedai bersetuju memberi potongan besar hari ini.",
    "haggle_success": "Hujah yang bernas—penjaga kedai menurunkan harga kaunter hari ini.",
    "haggle_pyrrhic": "Kelulusan terpaksa—ini tawaran terakhir untuk hari ini.",
    "haggle_fail": "Penjaga kedai menggeleng sopan dan mengekalkan harga asal.",
    "haggle_crit_fail": "Anda mendesak terlalu keras—rundingan di kaunter ini ditutup untuk hari ini.",
    "haggle_locked_today": "Tawar-menawar di kaunter ini ditutup untuk baki hari ini.",
    "haggle_no_attempts": "Tiada cubaan tawar-menawar berbaki hari ini.",
    "cursed_relic_refused": "Kaunter ini tidak membeli relik bersumpahan yang belum disucikan.",
    "cursed_relic_hint": "Sucikan di Bengkel atau Kuil terlebih dahulu, atau jual di Pasar Gelap, Kultus, atau gerai Barang Ajaib Roh.",
    "spellbook_already_learned": "Anda sudah mempelajari mantera atau skematik ini.",
    "spellbook_known_badge": "✓ Diketahui",
    "closed_off_hours": "Kaunter ini sedang ditutup ({hours}).",
    "closed_no_staff": "Tiada penjaga bertugas di kaunter ini sekarang.",
    "closed_read_only_notice": "Kaunter ditutup — memaparkan waktu operasi dan kedai daerah berhampiran.",
    "closed_mutating_rejected": "Kaunter kedai ini sedang ditutup sekarang.",
    "rumor_deprecated": "Khabar angin pedagang kini diketahui dengan berbual terus bersama NPC pedagang dalam adegan.",
    "best_buyer_weaponsmith": "Tukang Senjata",
    "best_buyer_armorer": "Tukang Perisai",
    "best_buyer_clothier": "Tukang Jahit",
    "best_buyer_jeweler": "Tukang Permata",
    "best_buyer_apothecary": "Ahli Ubat",
    "best_buyer_arcanist": "Ahli Sihir",
    "best_buyer_general": "Pedagang Am",
    "best_buyer_pays_bonus": "{craft} membayar lebih untuk ini",
    "best_buyer_nearby_shop": "Cuba {shop} ({craft})",
    "talk_to_clerk_button": "Berbual dengan {clerk}",
    "talk_to_clerk_prompt": "Berbual dengan {clerk} tentang barangan mereka, berita tempatan, atau perkembangan terkini.",
    "social_hint_like": "Sesuai dengan cita rasa {name}",
    "social_hint_outfit_match": "👗 Padanan Pakaian: {name}",
    "tactical_effective_vs": "🎯 Berkesan lawan {species}",
    "back_room_locked": "Perlukan Naungan: {rank}",
    "greeting_weather_cold": "Masuklah berteduh daripada sejuk yang menggigit—kelengkapan hangat dan minuman panas sedia di hadapan.",
    "greeting_weather_rain": "Redakan hujan di pintu! Kami telah meletakkan lapisan kering dan kalis hujan di kaunter hadapan.",
    "greeting_weather_heat": "Elakkan bahang terik di luar—masuk berteduh dan lihat bekalan penyejuk kami di hadapan.",
    "greeting_festival": "Suasana perayaan terasa hari ini! Lihat pilihan bermusim kami sebelum kehabisan.",
    "greeting_world_event": "Hari yang sibuk di seluruh daerah—bekalan penting sentiasa sedia untuk apa jua keadaan.",
    "greeting_vip": "Selamat kembali, pelanggan terhormat—koleksi bilik belakang terbaik kami terbuka untuk anda teliti.",
    "greeting_valued_patron": "Sentiasa gembira melihat pelanggan setia—lihat sepuasnya dan beritahu jika ada yang menarik perhatian.",
    "greeting_regular_warm": "Seronok berjumpa lagi! Semua rak telah disusun kemas hari ini.",
    "greeting_arch_weapons": "Bilah telah diasah dan disusun—ambil masa memilih senjata yang serasi dengan genggaman anda.",
    "greeting_arch_armor": "Perisai kukuh dan perlindungan rapi tersusun di rak—pastikan anda melangkah keluar dengan selamat.",
    "greeting_arch_potion": "Ramuan segar, penawar, dan tonik medan berlabel kemas dan sedia di kaunter.",
    "greeting_arch_magic": "Azimat, tangkal, dan barang ajaib bergetar lembut di rak—lihat dengan teliti.",
    "greeting_arch_spellbook": "Lorong tenang penuh manual, kitab sihir, dan risalah menanti—pelajari apa yang belum dikuasai.",
    "greeting_arch_food": "Hidangan segar dan bekalan hangat baru sahaja keluar dari dapur.",
    "greeting_arch_cafe": "Silakan duduk—kopi panggang segar, teh seduhan, dan pastri hangat sudah sedia.",
    "greeting_arch_tavern": "Ambil tempat di tepi unggun—hidangan panas dan minuman rumah menanti.",
    "greeting_arch_clothes": "Potongan baharu, pakaian harian, dan kasut tahan lasak telah diseterika dan dipamerkan.",
    "greeting_arch_accessories": "Peti kaca berkilat—lihat dengan lebih dekat loket, cermin mata, dan cenderamata kami.",
    "greeting_arch_gift": "Mencari sesuatu yang bermakna? Lihat cenderamata berbalut kemas sedia dihadiahkan.",
    "greeting_arch_adult": "Tirai baldu menjaga privasi—lihat koleksi intim kami mengikut keselesaan anda.",
    "greeting_arch_school": "Segalanya untuk kelas, aktiviti kelab, dan kehidupan kampus tersusun kemas di sini.",
    "greeting_arch_convenience": "Lorong baru diisi semula—ambil snek, minuman, atau keperluan hujan bila-bila masa.",
    "greeting_arch_spirit": "Cahaya tanglung berkelip atas barangan alam roh—berdaganglah dengan penuh hormat di enklaf ini.",
    "greeting_arch_quartermaster": "Loker bekalan dibuka untuk ahli bertauliah—periksa rak keperluan anda.",
    "greeting_arch_roamer": "Baru tiba dengan peti baharu—lihatlah dahulu sebelum saya berkemas ke hentian seterusnya.",
    "greeting_arch_default": "Selamat datang—ambil masa melihat barangan di rak hari ini.",
}
