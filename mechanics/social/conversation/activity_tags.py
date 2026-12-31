from __future__ import annotations

"""Venue-aware NPC activity tags, D7 context swaps, F1 telltale gating, and join-activity seeds."""

import hashlib
import re
from typing import Any, Mapping

from mechanics.characters.rosters.anomalous_npc_tags import (
    TAG_ANOMALY_ENTITY,
    TAG_CIVILIAN,
    TAG_FOLKLORE_VILLAGER,
    TAG_SPECIAL_AGENT,
    classify_anomalous_npc_tag,
)
from mechanics.world.presence.calendar_schedule_ctx import (
    is_node_festival_hub_zone,
    is_node_indoor,
    is_npc_birthday_today,
)
from mechanics.world.presence.world_schedule import is_weekend

# Normalized internal activity keys mapped to 5-language display labels.
_ACTIVITY_LOCALES: dict[str, dict[str, str]] = {
    "studying": {"en": "Studying", "pl": "Uczy się", "ms": "Belajar", "de": "Lernt", "zh": "学习中"},
    "taking_notes": {"en": "Taking Notes", "pl": "Robi notatki", "ms": "Mencatat Nota", "de": "Macht Notizen", "zh": "做笔记"},
    "lecturing": {"en": "Lecturing", "pl": "Prowadzi wykład", "ms": "Mengajar", "de": "Hält Vortrag", "zh": "讲课中"},
    "grading": {"en": "Grading Papers", "pl": "Sprawdza prace", "ms": "Menyemak Tugasan", "de": "Korrigiert Arbeiten", "zh": "批改作业"},
    "reading": {"en": "Reading", "pl": "Czyta", "ms": "Membaca", "de": "Liest", "zh": "阅读中"},
    "researching": {"en": "Researching", "pl": "Szuka informacji", "ms": "Menyelidik", "de": "Recherchiert", "zh": "查阅资料"},
    "sparring": {"en": "Training", "pl": "Trenuje", "ms": "Berlatih", "de": "Trainiert", "zh": "训练中"},
    "stretching": {"en": "Warming Up", "pl": "Rozgrzewa się", "ms": "Memanaskan Badan", "de": "Wärmt sich auf", "zh": "热身中"},
    "sketching": {"en": "Sketching", "pl": "Szkicuje", "ms": "Melakar", "de": "Skizziert", "zh": "素描中"},
    "rehearsing": {"en": "Practicing", "pl": "Ćwiczy", "ms": "Berlatih", "de": "Probt", "zh": "排练中"},
    "eating": {"en": "Eating", "pl": "Je posiłek", "ms": "Sedang Makan", "de": "Isst", "zh": "用餐中"},
    "coffee_break": {"en": "Having a Drink", "pl": "Pije napój", "ms": "Minum", "de": "Trinkt etwas", "zh": "小酌休息"},
    "browsing_phone": {"en": "Checking Phone", "pl": "Sprawdza telefon", "ms": "Melihat Telefon", "de": "Schaut aufs Handy", "zh": "看手机"},
    "gazing_out": {"en": "Looking at the Sky", "pl": "Patrzy w dal", "ms": "Meninjau Pemandangan", "de": "Blickt hinaus", "zh": "远眺"},
    "tending_patients": {"en": "Tending Patients", "pl": "Opiekuje się chorymi", "ms": "Merawat Pesakit", "de": "Versorgt Patienten", "zh": "照料伤患"},
    "patrolling": {"en": "On Patrol", "pl": "Patroluje", "ms": "Meronda", "de": "Patrouilliert", "zh": "巡逻中"},
    "tending_bar": {"en": "Tending Counter", "pl": "Obsługuje ladę", "ms": "Menjaga Kaunter", "de": "Bedient den Tresen", "zh": "照看柜台"},
    "tending_stall": {"en": "Minding Stall", "pl": "Pilnuje straganu", "ms": "Menjaga Gerai", "de": "Führt den Stand", "zh": "看守摊位"},
    "praying": {"en": "Praying", "pl": "Modli się", "ms": "Berdoa", "de": "Betet", "zh": "祈祷中"},
    "brewing": {"en": "Brewing", "pl": "Warzy mikstury", "ms": "Membancuh Ramuan", "de": "Braut", "zh": "调配中"},
    "hacking": {"en": "Coding at Terminal", "pl": "Pracuje przy terminalu", "ms": "Menggodam Terminal", "de": "Am Terminal", "zh": "终端操作"},
    "monitoring": {"en": "Monitoring Sensors", "pl": "Monitoruje odczyty", "ms": "Memantau Pengesan", "de": "Überwacht Sensoren", "zh": "监控读数"},
    "tinkering": {"en": "Tinkering", "pl": "Majsterkuje", "ms": "Membaiki Peralatan", "de": "Tüftelt", "zh": "修理器械"},
    "cooking": {"en": "Cooking", "pl": "Gotuje", "ms": "Memasak", "de": "Kocht", "zh": "烹饪中"},
    "resting": {"en": "Relaxing", "pl": "Odpoczywa", "ms": "Berehat", "de": "Ruht sich aus", "zh": "休息中"},
    "hanging_out": {"en": "Hanging Out", "pl": "Spędza czas", "ms": "Melepak", "de": "Verbringt Zeit", "zh": "闲聊聚会"},
    "chatting": {"en": "Chatting", "pl": "Rozmawia", "ms": "Berbual", "de": "Plaudert", "zh": "交谈中"},
    "talking": {"en": "Talking", "pl": "Rozmawia", "ms": "Bercakap", "de": "Spricht", "zh": "交谈中"},
    "packing_up": {"en": "Packing Up", "pl": "Pakuje rzeczy", "ms": "Mengemas Barang", "de": "Packt ein", "zh": "收拾物品"},
    "waiting_for_you": {"en": "Waiting for You", "pl": "Czeka na ciebie", "ms": "Menunggu Anda", "de": "Wartet auf dich", "zh": "在等你"},
    "checking_time": {"en": "Checking Time", "pl": "Sprawdza czas", "ms": "Melihat Masa", "de": "Schaut auf die Uhr", "zh": "查看时间"},
    "bracing_for_threat": {"en": "Bracing for Threat", "pl": "Gotowy na zagrożenie", "ms": "Bersedia Hadapi Ancaman", "de": "Macht sich gefechtsbereit", "zh": "戒备迎敌"},
    "taking_cover": {"en": "Taking Cover", "pl": "Kryje się", "ms": "Berlindung", "de": "Geht in Deckung", "zh": "寻找掩护"},
    "scanning_anomaly": {"en": "Scanning Anomaly", "pl": "Skanuje anomalię", "ms": "Mengimbas Anomali", "de": "Scannt Anomalie", "zh": "扫描异常"},
    "on_high_alert": {"en": "On High Alert", "pl": "W pełnej gotowości", "ms": "Berwaspada Tinggi", "de": "In höchster Alarmbereitschaft", "zh": "高度戒备"},
    "coordinating": {"en": "Coordinating", "pl": "Koordynuje działania", "ms": "Menyelaras Tindakan", "de": "Koordiniert", "zh": "协调行动"},
    "keeping_watch": {"en": "Keeping Watch", "pl": "Stoi na straży", "ms": "Berkawal", "de": "Hält Wache", "zh": "放哨警戒"},
    "investigating": {"en": "Investigating", "pl": "Bada sprawę", "ms": "Menyiasat", "de": "Ermittelt", "zh": "调查中"},
    "commuting": {"en": "In Transit", "pl": "W drodze", "ms": "Dalam Perjalanan", "de": "Unterwegs", "zh": "通勤途中"},
    "festival_celebration": {"en": "Enjoying Festival", "pl": "Świętuje festiwal", "ms": "Menyertai Perayaan", "de": "Feiert das Fest", "zh": "欢度节庆"},
    "festival_eve_prep": {"en": "Prepping for Festival", "pl": "Przygotowania do festiwalu", "ms": "Bersiap untuk Perayaan", "de": "Bereitet Fest vor", "zh": "筹备节庆"},
    "storm_sheltering": {"en": "Sheltering from Storm", "pl": "Chroni się przed burzą", "ms": "Berteduh daripada Ribut", "de": "Sucht Schutz vor Sturm", "zh": "避雨躲避暴风"},
    "birthday_celebration": {"en": "Celebrating Birthday", "pl": "Obchodzi urodziny", "ms": "Meraikan Hari Jadi", "de": "Feiert Geburtstag", "zh": "庆祝生日"},
    "telltale_unblinking": {"en": "Unblinking Watch", "pl": "Patrzy bez mrugnięcia", "ms": "Renungan Kaku", "de": "Starrt reglos", "zh": "一动不动地凝视"},
    "telltale_earpiece": {"en": "Checking Earpiece", "pl": "Poprawia słuchawkę", "ms": "Memeriksa Alat Telinga", "de": "Prüft Ohrhörer", "zh": "轻触隐蔽耳麦"},
    "telltale_shadow": {"en": "Shadow Out of Step", "pl": "Nieswój cień", "ms": "Bayang Ganjil", "de": "Seltsamer Schatten", "zh": "影子微微错位"},
    "telltale_disheveled": {"en": "Flustered & Disheveled", "pl": "Zmieszanie i nieład", "ms": "Gugup & Kusut", "de": "Zerzaust & Verlegen", "zh": "衣衫微乱"},
    "telltale_ward_scent": {"en": "Faint Incense & Ward Chalk", "pl": "Woń kadzidła i kredy ochronnej", "ms": "Bau Kemenyan & Kapur Pelindung", "de": "Leiser Weihrauch & Bannkreide", "zh": "隐约焚香与护符粉笔痕"},
    "telltale_amber_sparks": {"en": "Static Amber Glint", "pl": "Bursztynowe iskry w dłoniach", "ms": "Kilauan Bara Halus", "de": "Leises Bernsteinknistern", "zh": "指尖微弱琥珀星火"},
    "telltale_syndicate_ink": {"en": "Concealed Cipher Ink", "pl": "Ukryty atrament szyfrowy", "ms": "Dakwat Rahsia Sindiket", "de": "Verdeckte Chiffriertinte", "zh": "袖口隐蔽密文墨迹"},
    "telltale_whispering_aura": {"en": "Humming Relic Resonance", "pl": "Cichy rezonans reliktu", "ms": "Getaran Aneh Relik", "de": "Flüsternde Reliktresonanz", "zh": "隐隐嗡鸣的遗物共鸣"},
    "telltale_cursed_trinket": {"en": "Restless Silver Trinket", "pl": "Niespokojny srebrny talizman", "ms": "Loket Perak Bergetar", "de": "Unruhiges Silberamulett", "zh": "微微震颤的银质饰物"},
    "telltale_micro_telltale": {"en": "Rehearsed Guarded Habit", "pl": "Wyuczony ostrożny odruch", "ms": "Tabiat Berhati-Hati", "de": "Einstudierte Wachsamkeit", "zh": "刻意收敛的小动作"},
}

ACTIVITY_DEFAULT_POSTURES: dict[str, str] = {
    "studying": "Seated at desk",
    "taking_notes": "Seated at desk",
    "lecturing": "Standing at podium",
    "grading": "Seated at desk",
    "reading": "Seated comfortably",
    "researching": "Leaning over table",
    "sparring": "Athletic stance",
    "stretching": "Standing",
    "sketching": "Seated",
    "rehearsing": "Standing",
    "eating": "Seated at table",
    "coffee_break": "Seated relaxed",
    "browsing_phone": "Leaning relaxed",
    "gazing_out": "Leaning on railing",
    "tending_patients": "Standing alert",
    "patrolling": "Standing alert",
    "tending_bar": "Standing behind counter",
    "tending_stall": "Standing behind stall",
    "praying": "Kneeling",
    "brewing": "Standing at bench",
    "hacking": "Seated at terminal",
    "monitoring": "Standing at console",
    "tinkering": "Leaning over workbench",
    "cooking": "Standing at counter",
    "resting": "Seated relaxed",
    "hanging_out": "Standing relaxed",
    "chatting": "Standing relaxed",
    "talking": "Facing you",
    "packing_up": "Standing",
    "waiting_for_you": "Standing",
    "checking_time": "Standing",
    "bracing_for_threat": "Defensive stance",
    "taking_cover": "Crouching in cover",
    "scanning_anomaly": "Standing alert",
    "on_high_alert": "Alert stance",
    "coordinating": "Standing",
    "keeping_watch": "Standing alert",
    "investigating": "Crouching close",
    "commuting": "Standing",
}


def get_default_posture_for_activity(activity_key: str) -> str:
    """Return a clean default posture label matching an NPC's venue-aware activity tag."""
    return ACTIVITY_DEFAULT_POSTURES.get(str(activity_key or "").strip().lower(), "Standing")


_DEEP_FOCUS_KEYS = frozenset({
    "studying", "taking_notes", "lecturing", "grading", "reading",
    "researching", "sparring", "sketching", "rehearsing",
    "tending_patients", "brewing", "hacking", "monitoring", "tinkering", "praying",
})

# Stat + bounded DC (5..8) + SDXL pose tags per activity key.
_ACTIVITY_SPECS: dict[str, tuple[str, int, tuple[str, ...]]] = {
    "studying": ("INT", 6, ("sitting at desk", "open textbook", "focused expression")),
    "taking_notes": ("INT", 5, ("sitting", "holding pen", "writing in notebook")),
    "lecturing": ("INT", 7, ("standing at podium", "gesturing", "holding chalk")),
    "grading": ("INT", 7, ("sitting at desk", "stack of papers", "red pen")),
    "reading": ("INT", 5, ("holding open book", "quiet posture")),
    "researching": ("PER", 6, ("leaning over table", "examining documents")),
    "sparring": ("STR", 7, ("athletic stance", "towel around neck", "training")),
    "stretching": ("AGI", 5, ("stretching arms", "sportswear", "warm up")),
    "sketching": ("PER", 5, ("holding sketchbook", "pencil in hand")),
    "rehearsing": ("CHA", 6, ("practicing posture", "focused expression")),
    "eating": ("CHA", 5, ("sitting at table", "meal tray")),
    "coffee_break": ("CHA", 5, ("holding mug", "relaxed posture")),
    "browsing_phone": ("PER", 5, ("looking at smartphone", "relaxed leaning")),
    "gazing_out": ("PER", 5, ("leaning on railing", "wind in hair")),
    "tending_patients": ("INT", 7, ("checking medical chart", "attending desk")),
    "patrolling": ("PER", 7, ("standing alert", "scanning area")),
    "tending_bar": ("CHA", 6, ("behind counter", "wiping glass")),
    "tending_stall": ("CHA", 5, ("behind merchant stall", "arranging wares")),
    "praying": ("PER", 6, ("hands clasped", "serene expression")),
    "brewing": ("INT", 7, ("tending vials", "careful pouring")),
    "hacking": ("INT", 7, ("typing at glowing console", "focused gaze")),
    "monitoring": ("PER", 7, ("watching telemetry screens", "standing at console")),
    "tinkering": ("END", 6, ("holding wrench", "workbench tools")),
    "cooking": ("END", 5, ("at kitchen counter", "preparing food")),
    "resting": ("CHA", 5, ("lounging comfortably", "relaxed shoulders")),
    "hanging_out": ("CHA", 5, ("casual stance", "warm smile")),
    "chatting": ("CHA", 5, ("animated conversation", "facing companion")),
    "talking": ("CHA", 5, ("engaged in conversation", "eye contact")),
    "packing_up": ("AGI", 5, ("gathering bag", "putting away items")),
    "waiting_for_you": ("CHA", 5, ("looking toward entrance", "expectant smile")),
    "checking_time": ("PER", 6, ("glancing at watch", "tapping foot")),
    "bracing_for_threat": ("STR", 7, ("tense defensive stance", "ready for threat")),
    "taking_cover": ("AGI", 6, ("crouching low behind cover", "shielded posture")),
    "scanning_anomaly": ("PER", 7, ("scanning surroundings intently", "raised sensor device")),
    "on_high_alert": ("PER", 7, ("vigilant watchful posture", "hand near weapon")),
    "coordinating": ("INT", 6, ("consulting notes", "coordinating tactics")),
    "keeping_watch": ("PER", 6, ("watching perimeter", "alert posture")),
    "investigating": ("PER", 6, ("examining clues closely", "focused expression")),
    "commuting": ("PER", 5, ("standing in transit concourse", "carrying bag")),
    "festival_celebration": ("CHA", 5, ("festive atmosphere", "smiling brightly")),
    "festival_eve_prep": ("CHA", 5, ("hanging festival banners", "bustling preparation")),
    "storm_sheltering": ("CHA", 5, ("resting indoors", "cozy shelter")),
    "birthday_celebration": ("CHA", 5, ("happy smile", "warm celebration")),
    "telltale_unblinking": ("PER", 8, ("unnaturally still posture", "intense stare")),
    "telltale_earpiece": ("PER", 8, ("hand near ear", "scanning room calmly")),
    "telltale_shadow": ("PER", 8, ("dim lighting", "subtle uncanny stillness")),
    "telltale_disheveled": ("PER", 8, ("slightly disheveled attire", "flushed composure")),
    "telltale_ward_scent": ("PER", 8, ("subtle smudge of ward chalk", "calm observant posture")),
    "telltale_amber_sparks": ("PER", 8, ("warm ember shimmer", "composed stance")),
    "telltale_syndicate_ink": ("PER", 8, ("stained cuff", "guarded glance")),
    "telltale_whispering_aura": ("PER", 8, ("hand clutching concealed charm", "uneasy glance")),
    "telltale_cursed_trinket": ("PER", 8, ("cold silver trinket", "distracted posture")),
    "telltale_micro_telltale": ("PER", 8, ("subtle guarded habit", "measured gaze")),
}

_VENUE_CATALOGS: dict[str, dict[str, tuple[str, ...]]] = {
    "campus": {
        "classroom": ("studying", "taking_notes", "reading"),
        "library": ("reading", "researching", "studying"),
        "gym": ("sparring", "stretching", "resting"),
        "club_room": ("rehearsing", "sketching", "hanging_out"),
        "rooftop": ("gazing_out", "resting", "browsing_phone"),
        "cafeteria": ("eating", "coffee_break", "chatting"),
        "infirmary": ("resting", "reading", "tending_patients"),
        "residence": ("cooking", "resting", "hanging_out", "reading"),
        "transit": ("commuting", "checking_time", "browsing_phone", "keeping_watch"),
        "street": ("keeping_watch", "checking_time", "browsing_phone", "chatting"),
        "general": ("chatting", "browsing_phone", "hanging_out"),
    },
    "fantasy": {
        "tavern": ("coffee_break", "eating", "chatting"),
        "guildhall": ("researching", "sparring", "chatting"),
        "shrine": ("praying", "reading", "resting"),
        "barracks": ("sparring", "patrolling", "tinkering"),
        "market": ("tending_stall", "chatting", "browsing_phone"),
        "alchemy_lab": ("brewing", "researching", "reading"),
        "infirmary": ("tending_patients", "brewing", "resting"),
        "residence": ("cooking", "resting", "reading", "hanging_out"),
        "general": ("patrolling", "chatting", "resting"),
    },
    "cyberpunk": {
        "nightclub": ("coffee_break", "hanging_out", "chatting"),
        "clinic": ("tending_patients", "monitoring", "tinkering"),
        "net_den": ("hacking", "monitoring", "coffee_break"),
        "market": ("tending_stall", "tinkering", "browsing_phone"),
        "residence": ("hacking", "cooking", "resting", "hanging_out"),
        "general": ("browsing_phone", "patrolling", "chatting"),
    },
    "sci_fi": {
        "lab": ("monitoring", "researching", "hacking"),
        "mess_deck": ("eating", "coffee_break", "chatting"),
        "bridge": ("monitoring", "patrolling", "researching"),
        "hangar": ("tinkering", "monitoring", "stretching"),
        "clinic": ("tending_patients", "monitoring", "resting"),
        "residence": ("resting", "reading", "hanging_out"),
        "general": ("monitoring", "patrolling", "resting"),
    },
    "anomalous": {
        "bureau": ("researching", "monitoring", "coffee_break"),
        "containment": ("monitoring", "patrolling", "tinkering"),
        "investigation_hub": ("researching", "hacking", "chatting"),
        "infirmary": ("tending_patients", "resting", "monitoring"),
        "market": ("tending_stall", "chatting", "browsing_phone", "coffee_break"),
        "cafeteria": ("coffee_break", "eating", "chatting", "browsing_phone"),
        "tavern": ("tending_bar", "coffee_break", "chatting", "resting"),
        "shrine": ("praying", "resting", "gazing_out"),
        "library": ("reading", "researching", "taking_notes"),
        "rooftop": ("gazing_out", "browsing_phone", "resting"),
        "residence": ("cooking", "resting", "researching", "hanging_out"),
        "transit": ("commuting", "checking_time", "browsing_phone", "keeping_watch"),
        "street": ("keeping_watch", "checking_time", "browsing_phone", "investigating"),
        "general": ("browsing_phone", "chatting", "coffee_break", "checking_time", "resting"),
    },
    "folklore": {
        "shrine": ("praying", "tending_stall", "resting"),
        "tavern": ("coffee_break", "eating", "chatting"),
        "market": ("tending_stall", "chatting", "sketching"),
        "residence": ("cooking", "resting", "hanging_out"),
        "general": ("praying", "chatting", "tending_stall"),
    },
}

TELLTALE_PER_DC = 13


def _norm_lang(lang: str) -> str:
    code = str(lang or "en").strip().lower()[:2]
    return code if code in ("en", "pl", "ms", "de", "zh") else "en"


def localize_activity_key(activity_key: str, lang: str = "en") -> str:
    """Returns the localized display label for an internal activity key."""
    key = str(activity_key or "").strip().lower()
    if not key:
        return ""
    entry = _ACTIVITY_LOCALES.get(key)
    if not entry:
        return key.replace("_", " ").title()
    l_code = _norm_lang(lang)
    return entry.get(l_code) or entry.get("en") or ""


_ON_CAMPUS_TOKENS = (
    "campus",
    "school",
    "academy",
    "classroom",
    "homeroom",
    "dorm",
    "quad",
    "courtyard",
    "locker",
    "cafeteria",
    "student council",
    "art room",
    "music room",
    "club room",
    "gymnasium",
    "athletic track",
    "principal",
    "faculty lounge",
)

_OFF_CAMPUS_ANOMALOUS_TOKENS = (
    "transit",
    "metro",
    "subway",
    "terminal",
    "station",
    "concourse",
    "cordon",
    "market street",
    "city center",
    "downtown",
    "brookside",
    "convenience",
    "bureau",
    "agency",
    "containment",
    "hospital",
    "residential district",
)


def _resolve_genre_bucket(scen_key: str, *, location: str = "", node_type: str = "") -> str:
    sk = str(scen_key or "").strip().lower()
    probe = f"{node_type} {location}".lower()
    if "anomalous" in sk and ("high_school" in sk or "academy" in sk or "campus" in sk):
        if any(tok in probe for tok in _OFF_CAMPUS_ANOMALOUS_TOKENS):
            return "anomalous"
        if probe.strip() and not any(tok in probe for tok in _ON_CAMPUS_TOKENS):
            return "anomalous"
        return "campus"
    if "high_school" in sk or "academy" in sk or "campus" in sk:
        return "campus"
    if "cyberpunk" in sk:
        return "cyberpunk"
    if "sci_fi" in sk or "space" in sk:
        return "sci_fi"
    if "anomalous" in sk or "bureau" in sk:
        return "anomalous"
    if "folklore" in sk:
        return "folklore"
    if "slice_of_life" in sk:
        return "campus"
    return "fantasy"


_RESIDENCE_RE = re.compile(
    r"(?<![a-z])(?:residence|home|apartment|bedroom|dorm|living_room|kitchen|cottage)(?![a-z])",
    re.IGNORECASE,
)


def _resolve_venue_key(location: str, node_type: str) -> str:
    probe = f"{node_type} {location}".lower()
    if any(k in probe for k in ("classroom", "homeroom", "lecture", "class 1-", "class 2-", "class 3-", "class 4-")):
        return "classroom"
    if _RESIDENCE_RE.search(probe):
        return "residence"
    if any(k in probe for k in ("library", "archive", "bookstore", "study hall")):
        return "library"
    if any(k in probe for k in ("gym", "track", "field", "pool", "dojo", "court", "training")):
        return "gym"
    if any(k in probe for k in ("club", "art room", "music room", "student council")):
        return "club_room"
    if any(k in probe for k in ("rooftop", "balcony", "overlook", "terrace")):
        return "rooftop"
    if any(k in probe for k in ("cafeteria", "dining", "mess", "canteen", "cafe", "bakery")):
        return "cafeteria"
    if any(k in probe for k in ("infirmary", "clinic", "hospital", "medical", "triage")):
        return "infirmary"
    if any(k in probe for k in ("tavern", "inn", "pub", "bar", "lounge", "nightclub")):
        return "tavern"
    if any(k in probe for k in ("guild", "hall")):
        return "guildhall"
    if any(k in probe for k in ("shrine", "temple", "chapel", "sanctuary")):
        return "shrine"
    if any(k in probe for k in ("transit", "metro", "subway", "terminal", "station", "concourse", "platform", "turnstile", "train", "rail", "airport")):
        return "transit"
    if any(k in probe for k in ("cordon", "street", "alley", "sidewalk", "plaza", "crosswalk", "road", "boulevard", "avenue", "junction", "checkpoint", "chain-link", "chainlink")):
        return "street"
    if any(k in probe for k in ("lobby", "reception", "security hub", "gatehouse", "atrium", "bureau", "office", "headquarters", "command", "bridge")):
        return "bureau"
    if any(k in probe for k in ("barrack", "fortress", "garrison", "watchtower")) or (
        "gate" in probe and any(tok in probe for tok in ("guard", "watch", "fort", "castle", "camp"))
    ):
        return "barracks"
    if "gate" in probe:
        return "street"
    if any(k in probe for k in ("market", "shop", "bazaar", "mall", "stall", "commercial", "convenience", "store")):
        return "market"
    if any(k in probe for k in ("alchemy", "apothecary", "potion")):
        return "alchemy_lab"
    if any(k in probe for k in ("net", "server", "cyber", "terminal")):
        return "net_den"
    if any(k in probe for k in ("containment", "vault", "rift", "anomaly")):
        return "containment"
    if any(k in probe for k in ("lab", "workshop", "forge", "hangar")):
        return "lab"
    return "general"


def _npc_role_probe(npc: Mapping[str, Any]) -> str:
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    return " ".join(
        str(x or "").lower()
        for x in (
            npc.get("role"),
            npc.get("occupation"),
            npc.get("archetype"),
            basic.get("role"),
            basic.get("occupation"),
            npc.get("faction"),
        )
    )


def _is_eligible_for_studying(npc: Mapping[str, Any], venue: str) -> bool:
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    age_group = str(npc.get("age_group") or basic.get("age_group") or "").strip().lower()
    role_probe = _npc_role_probe(npc)
    non_student_toks = (
        "journalist", "reporter", "correspondent", "writer", "investigator",
        "detective", "agent", "operative", "handler", "inspector",
        "informant", "fixer", "broker", "guard", "officer", "security",
        "clerk", "merchant", "shopkeeper", "vendor", "cashier", "bartender",
        "barista", "innkeeper", "doctor", "medic", "nurse", "healer",
        "engineer", "technician", "teacher", "professor", "instructor",
        "librarian", "archivist",
    )
    if any(tok in role_probe for tok in non_student_toks):
        return False
    if age_group in ("adult", "middle_aged", "elder", "senior"):
        return False
    is_explicit_student = any(
        tok in role_probe
        for tok in ("student", "freshman", "sophomore", "junior", "senior", "classmate", "pupil", "scholar", "apprentice")
    )
    if is_explicit_student:
        return True
    return venue in ("classroom", "library")


def _pick_hobby_activity_decision(
    npc: Mapping[str, Any],
    *,
    scen_key: str,
    venue: str,
    digest: str,
    allowed_choices: tuple[str, ...] = (),
    weight_pct: int = 65,
) -> tuple[str, set[str]]:
    """Return `(chosen_hobby_activity_or_empty, all_matching_hobby_activities)` for free-time venues."""
    try:
        from mechanics.characters.traits.hobbies_topics import (
            HOBBY_CATALOG,
            derive_npc_hobbies_and_topics,
            extract_persisted_hobbies,
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return "", set()

    persisted_hobbies = extract_persisted_hobbies(npc)
    hobbies = persisted_hobbies or list(
        derive_npc_hobbies_and_topics(npc, scenario=scen_key or "fantasy").get("hobbies") or ()
    )
    restrict_to_venue_choices = bool(not persisted_hobbies and venue == "residence" and allowed_choices)
    allowed_set = {str(c).strip().lower() for c in allowed_choices}

    matching_acts: list[str] = []
    seen: set[str] = set()
    for hid in hobbies:
        spec = HOBBY_CATALOG.get(hid)
        if not spec:
            continue
        if venue in ("general", "residence") or venue in (spec.get("venues") or ()):
            for act_key in (spec.get("activity_keys") or ()):
                ak = str(act_key or "").strip().lower()
                if restrict_to_venue_choices and ak not in allowed_set:
                    continue
                if ak and ak not in seen:
                    seen.add(ak)
                    matching_acts.append(ak)

    if not matching_acts:
        return "", set()

    roll_pct = int(digest[8:16], 16) % 100
    if roll_pct < weight_pct:
        return matching_acts[int(digest[16:24], 16) % len(matching_acts)], seen
    return "", seen


def _select_role_or_venue_key(
    npc: Mapping[str, Any],
    *,
    genre: str,
    venue: str,
    time_block: str,
    paired_with: str,
    session_id: int,
    day: int,
    scen_key: str = "",
    is_on_shift: bool = False,
    allow_hobby_bias: bool = True,
) -> tuple[str, str]:
    """Return `(base_activity_key, optional_hobby_biased_key)` for the NPC's venue/role."""
    role_probe = _npc_role_probe(npc)
    can_study = _is_eligible_for_studying(npc, venue)
    eligible_for_hobby = False
    if venue == "residence":
        choices = _VENUE_CATALOGS[genre].get("residence", ("cooking", "resting", "hanging_out"))
        eligible_for_hobby = not is_on_shift
    elif any(k in role_probe for k in ("teacher", "professor", "instructor")) and venue == "classroom":
        return "lecturing" if time_block in ("morning", "afternoon") else "grading", ""
    elif any(k in role_probe for k in ("nurse", "doctor", "medic", "healer")) and venue in ("infirmary", "clinic"):
        return "tending_patients", ""
    elif any(k in role_probe for k in ("librarian", "archivist")) and venue == "library":
        return "researching", ""
    elif any(k in role_probe for k in ("bartender", "barkeep", "innkeeper", "barista")) and venue in ("tavern", "nightclub", "cafeteria"):
        return "tending_bar", ""
    elif any(k in role_probe for k in ("merchant", "shopkeeper", "vendor", "clerk")) and venue == "market":
        return "tending_stall", ""
    elif any(k in role_probe for k in ("journalist", "reporter", "correspondent", "writer")) and venue not in ("residence", "tavern", "cafeteria"):
        choices = ("taking_notes", "investigating", "browsing_phone")
    elif any(k in role_probe for k in ("investigator", "detective", "agent", "operative", "handler", "inspector")) and venue not in ("residence", "tavern", "cafeteria"):
        choices = ("investigating", "keeping_watch", "monitoring") if genre == "anomalous" else ("investigating", "keeping_watch", "taking_notes")
    elif any(k in role_probe for k in ("informant", "fixer", "broker")) and venue not in ("residence", "tavern"):
        choices = ("keeping_watch", "checking_time", "browsing_phone")
    elif any(k in role_probe for k in ("guard", "watch", "security", "officer")) and time_block != "night":
        return ("keeping_watch" if venue in ("transit", "street") else "patrolling"), ""
    elif paired_with:
        return "chatting", ""
    else:
        eligible_for_hobby = not is_on_shift
        cat = _VENUE_CATALOGS.get(genre, _VENUE_CATALOGS["fantasy"])
        if genre in ("cyberpunk",) and venue == "tavern":
            venue = "nightclub"
        elif genre in ("sci_fi",) and venue == "cafeteria":
            venue = "mess_deck"
        elif genre in ("sci_fi",) and venue == "bureau":
            venue = "bridge"
        elif genre in ("anomalous",) and venue == "library":
            tag_chk = classify_anomalous_npc_tag(npc)
            venue = "bureau" if tag_chk == TAG_SPECIAL_AGENT else "library"
        choices = cat.get(venue)
        if choices is None and genre == "campus":
            choices = _VENUE_CATALOGS["anomalous"].get(venue)
        if not choices:
            choices = cat.get("general") or ("chatting", "resting")
        if genre == "anomalous" and classify_anomalous_npc_tag(npc) == TAG_CIVILIAN and venue == "bureau":
            choices = ("browsing_phone", "chatting", "checking_time", "coffee_break")
            eligible_for_hobby = False

    if not can_study and "studying" in choices:
        filtered = tuple(c for c in choices if c != "studying")
        choices = filtered or ("investigating", "taking_notes", "reading", "checking_time")

    npc_ident = str(npc.get("npc_id") or npc.get("person_key") or npc.get("name") or "npc").strip().lower()
    digest = hashlib.sha256(f"{session_id}:{day}:{time_block}:{venue}:{npc_ident}".encode("utf-8")).hexdigest()
    base_pick = choices[int(digest[:8], 16) % len(choices)]

    hobby_pick = ""
    if allow_hobby_bias and eligible_for_hobby:
        h_chosen, h_matched = _pick_hobby_activity_decision(
            npc,
            scen_key=scen_key or genre,
            venue=venue,
            digest=digest,
            allowed_choices=choices,
            weight_pct=65,
        )
        if h_chosen:
            hobby_pick = h_chosen
        elif h_matched:
            non_hobby_choices = tuple(c for c in choices if c not in h_matched)
            if non_hobby_choices:
                hobby_pick = non_hobby_choices[int(digest[:8], 16) % len(non_hobby_choices)]
    return base_pick, hobby_pick


_SECRET_TELLTALE_MAP: dict[str, str] = {
    "ward_scent": "telltale_ward_scent",
    "amber_sparks": "telltale_amber_sparks",
    "syndicate_ink": "telltale_syndicate_ink",
    "whispering_aura": "telltale_whispering_aura",
    "cursed_trinket": "telltale_cursed_trinket",
    "micro_telltale": "telltale_micro_telltale",
}


def _detect_disguised_telltale_key(
    npc: Mapping[str, Any],
    *,
    actor_physical_state: Mapping[str, Any] | None = None,
    location: str = "",
    venue: str = "",
) -> str:
    """Returns a telltale activity key for hidden disguises/secrets/anomalies or non-locker dishevelment."""
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    raw_secret_tt = str(npc.get("hidden_secret_telltale") or basic.get("hidden_secret_telltale") or "").strip().lower()
    if raw_secret_tt and (npc.get("hidden_secret") or basic.get("hidden_secret") or raw_secret_tt in _SECRET_TELLTALE_MAP):
        return _SECRET_TELLTALE_MAP.get(raw_secret_tt, "telltale_micro_telltale")
    flags = " ".join(
        str(x or "").lower()
        for x in (
            npc.get("secret"),
            npc.get("hidden_trait"),
            basic.get("secret"),
            basic.get("disguise"),
            basic.get("anomalous_tag"),
        )
    )
    tag = classify_anomalous_npc_tag(npc)
    is_disguised = bool(
        npc.get("is_disguised")
        or basic.get("is_disguised")
        or any(k in flags for k in ("stalker", "undercover", "impostor", "mimic", "glamour", "disguised", "shapeshifter"))
    )
    if tag == TAG_SPECIAL_AGENT and (is_disguised or "undercover" in _npc_role_probe(npc) or "civilian" in flags):
        return "telltale_earpiece"
    if tag == TAG_ANOMALY_ENTITY and is_disguised:
        return "telltale_unblinking"
    if tag == TAG_FOLKLORE_VILLAGER and ("glamour" in flags or is_disguised):
        return "telltale_shadow"
    if "stalker" in flags:
        return "telltale_unblinking"
    if isinstance(actor_physical_state, Mapping):
        comp = str(actor_physical_state.get("composure") or "").strip().lower()
        loc_low = str(location or "").strip().lower()
        if (
            comp == "disheveled"
            and venue != "gym"
            and not any(tok in loc_low for tok in ("shower", "locker", "bath", "onsen", "jacuzzi", "pool"))
        ):
            return "telltale_disheveled"
    return ""


def resolve_actor_activity_bundle(
    npc: Mapping[str, Any],
    *,
    location: str = "",
    node_type: str = "",
    scen_key: str = "fantasy",
    time_block: str = "afternoon",
    stage_role: str = "room_bystander",
    is_dialogue_partner: bool = False,
    is_joined_activity: bool = False,
    is_combat: bool = False,
    is_erotic: bool = False,
    is_stealth: bool = False,
    paired_with: str = "",
    rendezvous_state: str = "",
    minutes_to_bell: int = 60,
    max_party_per: int = 10,
    lang: str = "en",
    session_id: int = 0,
    day: int = 1,
    actor_physical_state: Mapping[str, Any] | None = None,
    is_birthday: bool = False,
    is_festival: bool = False,
    is_storm_sheltering: bool = False,
    calendar_ctx: Any = None,
    current_node: Mapping[str, Any] | None = None,
    is_on_shift: bool = False,
    schedule_override_reason: str = "",
    suspend_school_classes: bool = False,
    has_active_breach: bool = False,
    has_nearby_hostiles: bool = False,
    is_high_tension: bool = False,
    is_companion: bool = False,
) -> dict[str, Any]:
    """Computes server-evaluated actor activity tag, focus DC modifier, SDXL poses, and F1 telltale gating."""
    if is_combat or is_erotic:
        return {
            "activity_key": "",
            "activity_tag": "",
            "secondary_tag": "",
            "focus_dc_mod": 0,
            "sdxl_pose_tags": (),
            "join_activity_seed": None,
            "telltale_spotted": False,
            "activity_mode": "combat_suppressed",
            "activity_is_telltale": False,
            "telltale_revealed": False,
            "visible_tell_text": "",
        }

    genre = _resolve_genre_bucket(scen_key, location=location, node_type=node_type)
    venue = _resolve_venue_key(location, node_type)
    l_code = _norm_lang(lang)

    # D10 rendezvous overrides background idling.
    rv = str(rendezvous_state or "").strip().lower()
    hobby_biased_key = ""
    if rv == "waiting":
        base_key = "waiting_for_you"
    elif rv in ("checking_time", "late"):
        base_key = "checking_time"
    else:
        allow_hobby = not (
            is_on_shift
            or is_birthday
            or is_festival
            or is_storm_sheltering
            or has_active_breach
            or has_nearby_hostiles
            or is_high_tension
        )
        base_key, hobby_biased_key = _select_role_or_venue_key(
            npc,
            genre=genre,
            venue=venue,
            time_block=str(time_block or "afternoon").lower(),
            paired_with=str(paired_with or ""),
            session_id=int(session_id or 0),
            day=int(day or 1),
            scen_key=scen_key,
            is_on_shift=bool(is_on_shift),
            allow_hobby_bias=allow_hobby,
        )

    eff_break = bool(
        suspend_school_classes
        or (
            calendar_ctx is not None
            and not getattr(calendar_ctx, "is_temporal_stasis", False)
            and getattr(calendar_ctx, "campus_classes_suspended", False)
            and not getattr(calendar_ctx, "unlock_campus_weekend", False)
        )
    )
    eff_weekend = is_weekend(int(day or 1))
    cur_blk_low = str(time_block or "").lower()

    # D7: Bell countdown swaps schoolwork/idling to Packing Up (< 15 min) when not talking.
    is_school_hours = (
        genre == "campus"
        and venue != "residence"
        and cur_blk_low in ("morning", "lunch", "afternoon")
        and not eff_weekend
        and not eff_break
        and not is_on_shift
    )
    if is_school_hours and int(minutes_to_bell) < 15 and not is_dialogue_partner and not rv:
        base_key = "packing_up"

    in_class = bool(
        genre == "campus"
        and venue in ("classroom", "campus")
        and cur_blk_low in ("morning", "class_afternoon", "afternoon")
        and not eff_weekend
        and not eff_break
        and not is_on_shift
        and base_key in ("studying", "taking_notes", "lecturing", "grading")
    )
    cur_nid = str((current_node or {}).get("node_id") or "").strip()
    is_priv_res = (venue == "residence") or (
        isinstance(current_node, Mapping)
        and str(current_node.get("privacy_level") or "").strip().lower() == "private"
    )

    # Calendar seasonal overlay: birthday anywhere outside combat/erotic/waiting/sleeping;
    # landmark festival & indoor storm sheltering respect active shift/class obligations.
    calendar_override_applied = False
    if not rv and base_key != "sleeping":
        eff_bday = bool(is_birthday)
        eff_fest = bool(is_festival)
        eff_storm = bool(is_storm_sheltering)
        if calendar_ctx is not None:
            if not getattr(calendar_ctx, "is_temporal_stasis", False):
                if not eff_bday:
                    eff_bday = bool(is_npc_birthday_today(calendar_ctx, npc))
                if schedule_override_reason == "storm_shelter":
                    eff_storm = True
                elif (
                    getattr(calendar_ctx, "is_extreme_storm", False)
                    and not is_on_shift
                    and not in_class
                    and not is_priv_res
                    and is_node_indoor(calendar_ctx, cur_nid, location)
                ):
                    eff_storm = True
                if schedule_override_reason == "festival_hub":
                    eff_fest = True
                elif (
                    not is_on_shift
                    and not in_class
                    and (
                        is_node_festival_hub_zone(calendar_ctx, cur_nid, location)
                        or (
                            bool(getattr(calendar_ctx, "hub_festivals", ()))
                            and venue in ("plaza", "park", "waterfront", "festival")
                        )
                    )
                ):
                    eff_fest = True
        elif session_id and not (eff_bday or eff_fest or eff_storm):
            try:
                from mechanics.system.calendar_context import resolve_session_festival_context
                from mechanics.world.calendar import (
                    is_scene_sheltered_or_indoor,
                    normalize_season_length,
                    resolve_current_weather,
                )

                f_ctx = resolve_session_festival_context(
                    int(session_id),
                    current_day=int(day or 1),
                    include_birthdays=True,
                )
                if not f_ctx.get("is_temporal_stasis"):
                    npc_nm_l = str(npc.get("name") or npc.get("npc_key") or "").strip().lower()
                    for bd in f_ctx.get("active_birthdays") or ():
                        if isinstance(bd, Mapping) and npc_nm_l and npc_nm_l in (
                            str(bd.get("name") or "").strip().lower(),
                            str(bd.get("npc_key") or "").strip().lower(),
                            str(bd.get("canon_npc_key") or "").strip().lower(),
                        ):
                            eff_bday = True
                            break
                    if not eff_bday and not is_on_shift and not in_class and any(
                        isinstance(ev, Mapping) and not ev.get("is_masked_omen")
                        for ev in ((f_ctx.get("festival_bundle") or {}).get("landmarks") or ())
                    ):
                        eff_fest = True
                    if (
                        not eff_bday
                        and not eff_fest
                        and not is_on_shift
                        and not in_class
                        and not is_priv_res
                        and location
                        and is_scene_sheltered_or_indoor(None, current_node=current_node, location=location)
                    ):
                        import db as _at_db
                        _s_meta = _at_db.get_session_meta(int(session_id)) or {}
                        _w_res = resolve_current_weather(
                            int(session_id),
                            int(day or 1),
                            int(480 if _s_meta.get("current_minute") is None else _s_meta.get("current_minute")),
                            season_length=normalize_season_length(_s_meta.get("season_length")),
                            calendar_state=_s_meta.get("calendar_state") or _s_meta.get("calendar_state_json"),
                            scenario_key=scen_key,
                        )
                        _w_arch = str(((_w_res.get("active") if isinstance(_w_res.get("active"), dict) else {}) or {}).get("archetype") or "").lower()
                        if _w_arch in ("blizzard", "thunderstorm"):
                            eff_storm = True
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                pass
        if eff_bday:
            base_key = "birthday_celebration"
            calendar_override_applied = True
        elif base_key not in _DEEP_FOCUS_KEYS and base_key != "packing_up":
            if schedule_override_reason == "storm_shelter" or (eff_storm and not eff_fest):
                base_key = "storm_sheltering"
                calendar_override_applied = True
            elif eff_fest:
                base_key = "festival_celebration"
                calendar_override_applied = True
            elif calendar_ctx is not None and not getattr(calendar_ctx, "is_temporal_stasis", False) and getattr(calendar_ctx, "is_festival_eve", False):
                role_eve_low = str(npc.get("role") or (npc.get("basic_info") or {}).get("role") or "").strip().lower()
                is_merch_eve = bool(
                    base_key in ("tending_stall", "tending_bar")
                    or any(tok in role_eve_low for tok in ("merchant", "vendor", "shop", "clerk", "barista", "chef", "proprietor", "baker"))
                )
                loc_eve_low = f"{cur_nid} {location}".lower()
                is_plaza_eve = bool(
                    venue == "market"
                    or any(tok in loc_eve_low for tok in ("square", "plaza", "market", "bazaar", "courtyard", "arcade", "promenade", "auditorium", "stage"))
                )
                if schedule_override_reason == "festival_eve_prep" or (
                    (is_merch_eve or is_plaza_eve) and not in_class and not is_priv_res
                ):
                    base_key = "festival_eve_prep"
                    calendar_override_applied = True

    if (
        hobby_biased_key
        and not rv
        and not calendar_override_applied
        and base_key != "packing_up"
        and base_key != "sleeping"
    ):
        base_key = hobby_biased_key

    # F1: Strict server-side PER telltale check (NEVER leak telltale_tag / cover_tag keys).
    telltale_key = _detect_disguised_telltale_key(
        npc,
        actor_physical_state=actor_physical_state,
        location=location,
        venue=venue,
    )
    telltale_spotted = bool(telltale_key and int(max_party_per) >= TELLTALE_PER_DC)
    effective_key = telltale_key if telltale_spotted else base_key

    # Crisis / threat / dialogue situational priority overrides (purely deterministic)
    role_probe_now = _npc_role_probe(npc)
    is_combat_capable = bool(
        is_companion
        or "companion" in str(stage_role or "").lower()
        or classify_anomalous_npc_tag(npc) == TAG_SPECIAL_AGENT
        or any(
            tok in role_probe_now
            for tok in (
                "agent", "operative", "handler", "investigator", "detective",
                "guard", "officer", "security", "hunter", "mercenary", "soldier",
                "knight", "fighter", "paladin", "ranger", "mage",
            )
        )
    )
    crisis_override = False
    if has_nearby_hostiles or has_active_breach:
        crisis_override = True
        if is_dialogue_partner:
            effective_key = "coordinating"
        elif is_combat_capable:
            effective_key = "scanning_anomaly" if (has_active_breach and not has_nearby_hostiles) else "bracing_for_threat"
        else:
            effective_key = "taking_cover"
    elif is_high_tension and not telltale_spotted:
        crisis_override = True
        if is_dialogue_partner:
            effective_key = "coordinating"
        elif is_combat_capable:
            effective_key = "on_high_alert" if venue in ("transit", "street", "containment", "barracks") else "keeping_watch"
        else:
            effective_key = "on_high_alert"

    if crisis_override:
        display_tag = localize_activity_key(effective_key, l_code)
        secondary_tag = ""
        pose_key = effective_key
    # D7: Dialogue swaps cleanly so NPCs aren't listed as "Studying" mid-conversation unless joined.
    elif is_dialogue_partner:
        talk_lbl = localize_activity_key("talking", l_code)
        base_lbl = localize_activity_key(effective_key, l_code)
        if is_joined_activity and effective_key not in ("talking", "chatting"):
            display_tag = f"{talk_lbl} • {base_lbl}"
            secondary_tag = base_lbl
        else:
            display_tag = talk_lbl
            secondary_tag = ""
        pose_key = effective_key if is_joined_activity else "talking"
    else:
        display_tag = localize_activity_key(effective_key, l_code)
        secondary_tag = ""
        pose_key = effective_key

    stat, dc, poses = _ACTIVITY_SPECS.get(pose_key, ("CHA", 6, ("casual posture",)))
    bounded_dc = max(5, min(8, int(dc)))
    focus_dc_mod = 1 if (not is_dialogue_partner and effective_key in _DEEP_FOCUS_KEYS) else 0

    join_seed: dict[str, Any] | None = None
    if not is_stealth and not is_joined_activity and not crisis_override and stage_role in (
        "room_bystander",
        "room_companion",
        "dialogue_partner",
        "ambient_patron",
    ):
        join_seed = {
            "stat": stat,
            "dc": bounded_dc,
            "activity_key": effective_key,
            "activity_tag": localize_activity_key(effective_key, l_code),
        }

    if crisis_override:
        activity_mode = "crisis"
    elif is_dialogue_partner and is_joined_activity:
        activity_mode = "joined"
    elif is_dialogue_partner:
        activity_mode = "talking"
    elif telltale_spotted:
        activity_mode = "telltale"
    elif effective_key == "packing_up":
        activity_mode = "packing_up"
    elif rv in ("waiting", "checking_time", "late"):
        activity_mode = "waiting"
    else:
        activity_mode = "bystander"

    visible_tell_text = localize_activity_key(telltale_key, l_code) if (telltale_spotted and not crisis_override) else ""

    return {
        "activity_key": (
            effective_key
            if crisis_override
            else ("talking" if (is_dialogue_partner and not is_joined_activity) else effective_key)
        ),
        "activity_tag": display_tag,
        "secondary_tag": secondary_tag,
        "focus_dc_mod": focus_dc_mod,
        "sdxl_pose_tags": poses,
        "join_activity_seed": join_seed,
        "telltale_spotted": bool(telltale_spotted and not crisis_override),
        "activity_mode": activity_mode,
        "activity_is_telltale": bool(telltale_spotted and not crisis_override),
        "telltale_revealed": bool(telltale_spotted and not crisis_override),
        "visible_tell_text": visible_tell_text,
    }


def detect_scene_crisis_flags(
    session: Mapping[str, Any] | None,
    *,
    location: str = "",
    node_id: str = "",
    extra_enemies: Any = None,
) -> tuple[bool, bool, bool]:
    """Detects live (has_active_breach, has_nearby_hostiles, is_high_tension) deterministically from session."""
    sess = session if isinstance(session, Mapping) else {}
    raw_enemies = list(extra_enemies or []) if extra_enemies else []
    raw_enemies.extend(list(sess.get("nearby_enemies") or []))
    enemies = [
        e for e in raw_enemies
        if isinstance(e, Mapping) and int(e.get("hp", 1) or 0) > 0
    ]
    has_nearby_hostiles = bool(enemies)
    has_active_breach = any(
        bool(e.get("is_anomalous_manifestation") or e.get("is_breached") or e.get("incursion_id"))
        for e in enemies
    )
    if not has_active_breach and sess.get("id") and (location or node_id):
        try:
            from mechanics.world.events.anomalous import get_active_incursion_at_location

            inc = get_active_incursion_at_location(
                int(sess["id"]),
                location_str=str(location or ""),
                node_id=str(node_id or ""),
            )
            if isinstance(inc, Mapping) and inc.get("status", "active") in ("active", "manifested", "breached", "escalated", "ongoing", ""):
                has_active_breach = True
        except Exception:
            pass
    stage_st = sess.get("scene_stage_state") if isinstance(sess.get("scene_stage_state"), Mapping) else {}
    is_high_tension = bool(
        sess.get("active_alert")
        or sess.get("stealth_alert_level")
        or stage_st.get("active_threshold_barrier")
        or ("stealth" in str(sess.get("player_stance") or "").lower())
    )
    return has_active_breach, has_nearby_hostiles, is_high_tension


def sync_scene_npc_activities(
    npcs: list | None,
    *,
    session: Mapping[str, Any] | None = None,
    dialogue_partners: Any = None,
    location: str = "",
    node_id: str = "",
    node_type: str = "",
    scenario: str = "",
    language: str = "",
    has_active_breach: bool | None = None,
    has_nearby_hostiles: bool | None = None,
    is_high_tension: bool | None = None,
    extra_enemies: Any = None,
) -> list:
    """Deterministically refreshes live activity metadata on all present NPC dicts in place."""
    if not isinstance(npcs, list) or not npcs:
        return npcs if isinstance(npcs, list) else []

    sess = session if isinstance(session, Mapping) else {}
    eff_loc = str(location or sess.get("current_location") or "")
    eff_nid = str(node_id or sess.get("current_node_id") or "")
    eff_scen = str(scenario or sess.get("scenario") or "fantasy")
    eff_lang = _norm_lang(str(language or sess.get("narration_language") or sess.get("language") or "en"))
    eff_sid = int(sess.get("id") or 0) if str(sess.get("id") or "").isdigit() else 0
    eff_day = int(sess.get("current_day") or 1)
    eff_min = int(480 if sess.get("current_minute") is None else sess.get("current_minute"))

    try:
        from mechanics.social.conversation.pacing import resolve_schedule_block
        eff_block = str(sess.get("time_slot") or resolve_schedule_block(eff_min, current_day=eff_day, scenario=eff_scen))
    except Exception:
        eff_block = str(sess.get("time_slot") or "afternoon")

    raw_dps = (
        dialogue_partners
        if dialogue_partners is not None
        else (sess.get("dialogue_partners") or ([sess["dialogue_partner"]] if sess.get("dialogue_partner") else []))
    )
    dp_lows: set[str] = set()
    if isinstance(raw_dps, str):
        if raw_dps.strip():
            dp_lows.add(raw_dps.strip().lower())
    elif isinstance(raw_dps, (list, tuple, set)):
        for p in raw_dps:
            ps = str(p or "").strip().lower()
            if ps:
                dp_lows.add(ps)

    comp_lows: set[str] = {
        str(c.get("name") if isinstance(c, Mapping) else c).strip().lower()
        for c in (list(sess.get("party_npcs") or []) + list(sess.get("temporary_companions") or []))
        if c
    }

    det_breach, det_hostiles, det_tension = detect_scene_crisis_flags(
        sess, location=eff_loc, node_id=eff_nid, extra_enemies=extra_enemies
    )
    eff_breach = det_breach if has_active_breach is None else bool(has_active_breach)
    eff_hostiles = det_hostiles if has_nearby_hostiles is None else bool(has_nearby_hostiles)
    eff_tension = det_tension if is_high_tension is None else bool(is_high_tension)
    in_combat = bool(sess.get("in_combat"))
    in_erotic = bool(sess.get("in_erotic_scene"))

    for entry in npcs:
        if not isinstance(entry, dict):
            continue
        nm = str(entry.get("name") or "").strip()
        if not nm:
            continue
        nm_low = nm.lower()
        bundle = resolve_actor_activity_bundle(
            entry,
            location=eff_loc,
            node_type=node_type,
            scen_key=eff_scen,
            time_block=eff_block,
            stage_role=str(entry.get("stage_role") or "room_bystander"),
            is_dialogue_partner=(nm_low in dp_lows),
            is_combat=in_combat,
            is_erotic=in_erotic,
            lang=eff_lang,
            session_id=eff_sid,
            day=eff_day,
            is_on_shift=bool(entry.get("is_on_active_shift")),
            schedule_override_reason=str(entry.get("schedule_override_reason") or ""),
            has_active_breach=eff_breach,
            has_nearby_hostiles=eff_hostiles,
            is_high_tension=eff_tension,
            is_companion=(nm_low in comp_lows or str(entry.get("stage_role") or "") == "party_companion"),
        )
        entry.update(bundle)
    return npcs


def get_activity_situational_dc_mod(
    npc: Mapping[str, Any],
    intent: str,
    action_text: str = "",
) -> int:
    """Returns +1 when interrupting deep focus/work, -1 when joining/aligning, or 0 neutral."""
    act_key = str(npc.get("activity_key") or "").strip().lower()
    in_norm = str(intent or "").strip().lower()
    txt_low = str(action_text or "").strip().lower()

    if in_norm == "join_activity" or any(
        tok in txt_low for tok in ("join ", "study together", "help with", "train together", "sit beside", "cook together", "share a drink")
    ):
        return -1

    if act_key in _DEEP_FOCUS_KEYS and in_norm in ("dialogue_init", "disclosure_inquiry", "social_invite", "romantic_confession", "affection_touch"):
        return 1

    return 0
