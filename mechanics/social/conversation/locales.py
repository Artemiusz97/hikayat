from __future__ import annotations

"""5-language localization catalog for Hikayat's Dynamic Social Engine (en, pl, ms, de, zh)."""

from typing import Any

SUPPORTED_SOCIAL_LOCALES: tuple[str, ...] = ("en", "pl", "ms", "de", "zh")

MOOD_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "Engaged": "Engaged",
        "Guarded": "Guarded",
        "Drained": "Drained",
        "Upset": "Upset",
    },
    "pl": {
        "Engaged": "Zaangażowany",
        "Guarded": "Zdystansowany",
        "Drained": "Wyczerpany",
        "Upset": "Urażony",
    },
    "ms": {
        "Engaged": "Berminat",
        "Guarded": "Berhati-hati",
        "Drained": "Lesu",
        "Upset": "Tersinggung",
    },
    "de": {
        "Engaged": "Aufgeschlossen",
        "Guarded": "Reserviert",
        "Drained": "Erschöpft",
        "Upset": "Verärgert",
    },
    "zh": {
        "Engaged": "投入",
        "Guarded": "戒备",
        "Drained": "疲惫",
        "Upset": "不悦",
    },
}

PILL_TEMPLATES: dict[str, dict[str, tuple[str, str]]] = {
    "en": {
        "trait_unlocked": ("Unlocked Trait", "Unlocked Trait: {detail}"),
        "like_unlocked": ("Unlocked Like", "Unlocked Like: {detail}"),
        "dislike_unlocked": ("Unlocked Dislike", "Unlocked Dislike: {detail}"),
        "schedule_unlocked": ("Unlocked Routine", "Unlocked Routine: {detail}"),
        "intimate_unlocked": ("Unlocked Intimate Detail", "Unlocked Intimate Detail: {detail}"),
        "bond_settling": ("Bond Settling Today", "Bond Settling ({detail})"),
        "topic_locked": ("Topic Cooling Down", "Topic Cooling Down: {detail}"),
        "clear_the_air": ("Tension — Clear the Air", "Clear the Air: {detail}"),
        "rival_sparked": ("Rivalry Sparked", "Rivalry Sparked: {detail}"),
        "cold_shoulder": ("Cold Shoulder", "Cold Shoulder: {detail}"),
        "focus_on_road": ("Focused on the Road", "Focused on the Road: {detail}"),
        "sensitive_spot_unlocked": ("Sensitive Spot Discovered", "Sensitive Spot: {detail}"),
        "desire_unlocked": ("Desire Discovered", "Desire Discovered: {detail}"),
        "kink_unlocked": ("Active Kink Discovered", "Active Kink: {detail}"),
        "turn_off_unlocked": ("Turn-Off Discovered", "Turn-Off: {detail}"),
        "act_pref_unlocked": ("Act Preference Discovered", "Act Preference: {detail}"),
        "undergarment_unlocked": ("Undergarment Revealed", "Undergarment: {detail}"),
        "openness_unlocked": ("Openness Discovered", "Openness: {detail}"),
        "intimate_insights_bundle": ("Intimate Insights", "Discovered Intimate Insights: {detail}"),
    },
    "pl": {
        "trait_unlocked": ("Odkryto cechę", "Odkryto cechę: {detail}"),
        "like_unlocked": ("Odkryto upodobanie", "Odkryto upodobanie: {detail}"),
        "dislike_unlocked": ("Odkryto niechęć", "Odkryto niechęć: {detail}"),
        "schedule_unlocked": ("Odkryto plan dnia", "Odkryto plan dnia: {detail}"),
        "intimate_unlocked": ("Odkryto sekret intymny", "Odkryto sekret intymny: {detail}"),
        "bond_settling": ("Więź utrwala się na dziś", "Więź utrwala się ({detail})"),
        "topic_locked": ("Temat wyczerpany", "Temat wyczerpany: {detail}"),
        "clear_the_air": ("Napięcie — wyjaśnij sytuację", "Wyjaśnij sytuację: {detail}"),
        "rival_sparked": ("Iskra rywalizacji", "Iskra rywalizacji: {detail}"),
        "cold_shoulder": ("Chłodny dystans", "Chłodny dystans: {detail}"),
        "focus_on_road": ("Skupienie na drodze", "Skupienie na drodze: {detail}"),
        "sensitive_spot_unlocked": ("Odkryto wrażliwe miejsce", "Wrażliwe miejsce: {detail}"),
        "desire_unlocked": ("Odkryto pragnienie", "Odkryto pragnienie: {detail}"),
        "kink_unlocked": ("Odkryto aktywny fetysz", "Aktywny fetysz: {detail}"),
        "turn_off_unlocked": ("Odkryto czynnik zniechęcający", "Zniechęcenie: {detail}"),
        "act_pref_unlocked": ("Odkryto preferencję aktu", "Preferencja aktu: {detail}"),
        "undergarment_unlocked": ("Odkryto bieliznę", "Bielizna: {detail}"),
        "openness_unlocked": ("Odkryto otwartość", "Otwartość: {detail}"),
        "intimate_insights_bundle": ("Intymne odkrycia", "Odkryto intymne szczegóły: {detail}"),
    },
    "ms": {
        "trait_unlocked": ("Sifat Ditemui", "Sifat Ditemui: {detail}"),
        "like_unlocked": ("Kegemaran Ditemui", "Kegemaran Ditemui: {detail}"),
        "dislike_unlocked": ("Pantang Ditemui", "Pantang Ditemui: {detail}"),
        "schedule_unlocked": ("Jadual Ditemui", "Jadual Ditemui: {detail}"),
        "intimate_unlocked": ("Butiran Peribadi Ditemui", "Butiran Peribadi Ditemui: {detail}"),
        "bond_settling": ("Ikatan Sedang Serasi", "Ikatan Sedang Serasi ({detail})"),
        "topic_locked": ("Topik Ditangguhkan", "Topik Ditangguhkan: {detail}"),
        "clear_the_air": ("Ketegangan — Jernihkan Suasana", "Jernihkan Suasana: {detail}"),
        "rival_sparked": ("Persaingan Tercetus", "Persaingan Tercetus: {detail}"),
        "cold_shoulder": ("Layanan Dingin", "Layanan Dingin: {detail}"),
        "focus_on_road": ("Fokus Pada Perjalanan", "Fokus Pada Perjalanan: {detail}"),
        "sensitive_spot_unlocked": ("Titik Sensitif Ditemui", "Titik Sensitif: {detail}"),
        "desire_unlocked": ("Keinginan Ditemui", "Keinginan: {detail}"),
        "kink_unlocked": ("Kink Aktif Ditemui", "Kink Aktif: {detail}"),
        "turn_off_unlocked": ("Pantang Ditemui", "Pantang: {detail}"),
        "act_pref_unlocked": ("Keutamaan Aksi Ditemui", "Keutamaan Aksi: {detail}"),
        "undergarment_unlocked": ("Pakaian Dalam Ditemui", "Pakaian Dalam: {detail}"),
        "openness_unlocked": ("Keterbukaan Ditemui", "Keterbukaan: {detail}"),
        "intimate_insights_bundle": ("Penemuan Peribadi", "Butiran Peribadi Ditemui: {detail}"),
    },
    "de": {
        "trait_unlocked": ("Eigenschaft entdeckt", "Eigenschaft entdeckt: {detail}"),
        "like_unlocked": ("Vorliebe entdeckt", "Vorliebe entdeckt: {detail}"),
        "dislike_unlocked": ("Abneigung entdeckt", "Abneigung entdeckt: {detail}"),
        "schedule_unlocked": ("Tagesablauf entdeckt", "Tagesablauf entdeckt: {detail}"),
        "intimate_unlocked": ("Intimes Detail entdeckt", "Intimes Detail entdeckt: {detail}"),
        "bond_settling": ("Bindung festigt sich heute", "Bindung festigt sich ({detail})"),
        "topic_locked": ("Thema vorerst erschöpft", "Thema erschöpft: {detail}"),
        "clear_the_air": ("Spannung — Aussprache nötig", "Aussprache nötig: {detail}"),
        "rival_sparked": ("Rivalität entfacht", "Rivalität entfacht: {detail}"),
        "cold_shoulder": ("Kalte Schulter", "Kalte Schulter: {detail}"),
        "focus_on_road": ("Fokus auf den Weg", "Fokus auf den Weg: {detail}"),
        "sensitive_spot_unlocked": ("Empfindliche Stelle entdeckt", "Empfindliche Stelle: {detail}"),
        "desire_unlocked": ("Verlangen entdeckt", "Verlangen entdeckt: {detail}"),
        "kink_unlocked": ("Aktiver Fetisch entdeckt", "Aktiver Fetisch: {detail}"),
        "turn_off_unlocked": ("Abturner entdeckt", "Abturner: {detail}"),
        "act_pref_unlocked": ("Akt-Vorliebe entdeckt", "Akt-Vorliebe: {detail}"),
        "undergarment_unlocked": ("Unterwäsche entdeckt", "Unterwäsche: {detail}"),
        "openness_unlocked": ("Offenheit entdeckt", "Offenheit: {detail}"),
        "intimate_insights_bundle": ("Intime Erkenntnisse", "Intime Erkenntnisse entdeckt: {detail}"),
    },
    "zh": {
        "trait_unlocked": ("解锁特质", "解锁特质：{detail}"),
        "like_unlocked": ("解锁喜好", "解锁喜好：{detail}"),
        "dislike_unlocked": ("解锁厌恶", "解锁厌恶：{detail}"),
        "schedule_unlocked": ("解锁作息", "解锁作息：{detail}"),
        "intimate_unlocked": ("解锁私密档案", "解锁私密档案：{detail}"),
        "bond_settling": ("今日羁绊沉淀中", "羁绊沉淀中（{detail}）"),
        "topic_locked": ("话题暂时冷却", "话题冷却：{detail}"),
        "clear_the_air": ("气氛紧绷——需要化解心结", "化解心结：{detail}"),
        "rival_sparked": ("激起竞争之心", "激起竞争：{detail}"),
        "cold_shoulder": ("冷淡对待", "冷淡对待：{detail}"),
        "focus_on_road": ("专心赶路", "专心赶路：{detail}"),
        "sensitive_spot_unlocked": ("发现敏感部位", "敏感部位：{detail}"),
        "desire_unlocked": ("发现偏好", "偏好：{detail}"),
        "kink_unlocked": ("发现核心癖好", "核心癖好：{detail}"),
        "turn_off_unlocked": ("发现雷区", "雷区：{detail}"),
        "act_pref_unlocked": ("发现互动偏好", "互动偏好：{detail}"),
        "undergarment_unlocked": ("发现贴身衣物", "贴身衣物：{detail}"),
        "openness_unlocked": ("发现开放度", "开放度：{detail}"),
        "intimate_insights_bundle": ("解锁多项私密情报", "发现私密情报：{detail}"),
    },
}

MASKED_PLACEHOLDERS: dict[str, dict[str, str]] = {
    "en": {"slot": "???", "fact": "???", "schedule": "??? (Routine Unknown)", "intimate": "??? (Private)"},
    "pl": {"slot": "???", "fact": "???", "schedule": "??? (Plan nieznany)", "intimate": "??? (Prywatne)"},
    "ms": {"slot": "???", "fact": "???", "schedule": "??? (Jadual Belum Diketahui)", "intimate": "??? (Peribadi)"},
    "de": {"slot": "???", "fact": "???", "schedule": "??? (Ablauf unbekannt)", "intimate": "??? (Privat)"},
    "zh": {"slot": "???", "fact": "???", "schedule": "???（作息未知）", "intimate": "???（私密）"},
}

WARDROBE_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "header": "Known Wardrobe",
        "currently_wearing": "Currently Wearing",
        "duty": "Main / Duty",
        "casual": "Casual",
        "sleepwear": "Sleepwear",
        "gifted": "Gifted",
        "hint": "Meet them at work, off-duty, or at home to witness their outfits.",
    },
    "pl": {
        "header": "Znana Garderoba",
        "currently_wearing": "Obecnie nosi",
        "duty": "Strój główny",
        "casual": "Codzienny",
        "sleepwear": "Strój nocny",
        "gifted": "Podarowane",
        "hint": "Spotkaj postać w pracy, po godzinach lub w domu, aby poznać jej garderobę.",
    },
    "ms": {
        "header": "Koleksi Pakaian Diketahui",
        "currently_wearing": "Sedang Dipakai",
        "duty": "Utama / Tugas",
        "casual": "Kasual",
        "sleepwear": "Pakaian Tidur",
        "gifted": "Hadiah",
        "hint": "Temui mereka di tempat kerja, waktu santai, atau di rumah untuk melihat pakaian mereka.",
    },
    "de": {
        "header": "Bekannte Garderobe",
        "currently_wearing": "Trägt aktuell",
        "duty": "Alltag / Dienst",
        "casual": "Freizeit",
        "sleepwear": "Schlafkleidung",
        "gifted": "Geschenkt",
        "hint": "Triff sie bei der Arbeit, in der Freizeit oder zu Hause, um ihre Kleidung zu sehen.",
    },
    "zh": {
        "header": "已知着装档案",
        "currently_wearing": "当前穿着",
        "duty": "主服 / 制服",
        "casual": "日常便服",
        "sleepwear": "睡衣",
        "gifted": "赠礼服饰",
        "hint": "在工作场所、休闲时段或居家时见面即可解锁对方完整着装。",
    },
}


def get_wardrobe_labels(lang: str = "en") -> dict[str, str]:
    norm_lang = normalize_social_lang(lang)
    return dict(WARDROBE_LABELS.get(norm_lang, WARDROBE_LABELS["en"]))


CONVERSATION_PAUSE_NOTICES: dict[str, str] = {
    "en": "{name} has run out of small talk for now. Come back later in the day, or try something else.",
    "pl": "{name} na razie nie ma ochoty na dalszą pogawędkę. Wróć później w ciągu dnia albo spróbuj czegoś innego.",
    "ms": "{name} sudah kehabisan bual kosong buat masa ini. Datang semula nanti, atau cuba sesuatu yang lain.",
    "de": "{name} ist für den Moment mit dem Smalltalk durch. Komm später am Tag wieder oder versuch etwas anderes.",
    "zh": "{name}暂时没有闲聊的兴致了。稍后再来，或者换个方式试试。",
}


def get_conversation_pause_notice(name: str, lang: str = "en") -> str:
    """Player-facing notice shown when a partner's daily small-talk budget is exhausted."""
    norm_lang = normalize_social_lang(lang)
    tpl = CONVERSATION_PAUSE_NOTICES.get(norm_lang, CONVERSATION_PAUSE_NOTICES["en"])
    return tpl.format(name=str(name or "").strip() or "They")


def normalize_social_lang(lang: str | None) -> str:
    code = str(lang or "en").strip().lower().split("-")[0].split("_")[0]
    return code if code in SUPPORTED_SOCIAL_LOCALES else "en"


def get_mood_label(mood: str, lang: str = "en") -> str:
    norm_lang = normalize_social_lang(lang)
    raw = str(mood or "Engaged").strip()
    canon = raw.title() if raw.lower() in ("engaged", "guarded", "drained", "upset") else "Engaged"
    return MOOD_LABELS.get(norm_lang, MOOD_LABELS["en"]).get(canon, canon)


def format_feedback_pill(pill_key: str, detail: str = "", lang: str = "en") -> str:
    norm_lang = normalize_social_lang(lang)
    key = str(pill_key or "").strip().lower()
    table = PILL_TEMPLATES.get(norm_lang, PILL_TEMPLATES["en"])
    short_tpl, detail_tpl = table.get(key) or PILL_TEMPLATES["en"].get(key) or (key.replace("_", " ").title(), "{detail}")
    clean_detail = str(detail or "").strip()
    if clean_detail:
        return detail_tpl.format(detail=clean_detail)
    return short_tpl


def get_masked_placeholder(category: str = "fact", lang: str = "en") -> str:
    norm_lang = normalize_social_lang(lang)
    cat = str(category or "fact").strip().lower()
    table = MASKED_PLACEHOLDERS.get(norm_lang, MASKED_PLACEHOLDERS["en"])
    return table.get(cat, "???")


SEASONAL_SOCIAL_DECK_TEXT: dict[str, dict[str, dict[str, str]]] = {
    "en": {
        "birthday": {
            "label": "Birthday Celebration",
            "cue": "Wish {npc} a warm happy birthday and ask how they want to celebrate today",
        },
        "festival": {
            "label": "Festival Atmosphere",
            "cue": "Bring up {festival} and share thoughts on the festivities, stalls, or seasonal traditions with {npc}",
        },
        "weather": {
            "label": "Severe Weather",
            "cue": "Remark on the intense weather outside and see how {npc} is staying comfortable or sheltered",
        },
    },
    "pl": {
        "birthday": {
            "label": "Urodziny",
            "cue": "Złóż {npc} serdeczne życzenia urodzinowe i zapytaj, jak chce dzisiaj świętować",
        },
        "festival": {
            "label": "Atmosfera festiwalu",
            "cue": "Porozmawiaj z {npc} o {festival}, świątecznych straganach i lokalnych tradycjach",
        },
        "weather": {
            "label": "Kapryśna pogoda",
            "cue": "Skomentuj trudną pogodę na zewnątrz i zapytaj, jak {npc} sobie z nią radzi",
        },
    },
    "ms": {
        "birthday": {
            "label": "Sambutan Hari Jadi",
            "cue": "Ucapkan selamat hari jadi kepada {npc} dan tanya cara mereka mahu meraikannya hari ini",
        },
        "festival": {
            "label": "Suasana Perayaan",
            "cue": "Bualkan tentang {festival}, gerai meriah, dan tradisi bermusim bersama {npc}",
        },
        "weather": {
            "label": "Cuaca Buruk",
            "cue": "Tegur keadaan cuaca di luar dan tanya sama ada {npc} kekal selesa atau berteduh",
        },
    },
    "de": {
        "birthday": {
            "label": "Geburtstagsgrüße",
            "cue": "Gratuliere {npc} herzlich zum Geburtstag und frage, wie der Tag gefeiert werden soll",
        },
        "festival": {
            "label": "Feststimmung",
            "cue": "Sprich mit {npc} über {festival}, die Feststände und die besondere Stimmung heute",
        },
        "weather": {
            "label": "Unwetterlage",
            "cue": "Sprich das raue Wetter draußen an und frage, ob {npc} gut geschützt und warm bleibt",
        },
    },
    "zh": {
        "birthday": {
            "label": "生日祝福",
            "cue": "向{npc}送上真挚的生日祝福，并问问对方今天想怎么庆祝",
        },
        "festival": {
            "label": "节日气氛",
            "cue": "与{npc}聊聊{festival}的热闹摊位、节日氛围或应季习俗",
        },
        "weather": {
            "label": "恶劣天气",
            "cue": "聊起外面的恶劣天气，关心{npc}是否暖和或找到地方避风雨",
        },
    },
}


def get_seasonal_social_deck_cue(
    kind: str,
    npc_name: str,
    *,
    festival_title: str = "",
    lang: str = "en",
) -> str:
    norm_lang = normalize_social_lang(lang)
    table = SEASONAL_SOCIAL_DECK_TEXT.get(norm_lang, SEASONAL_SOCIAL_DECK_TEXT["en"])
    entry = table.get(kind) or SEASONAL_SOCIAL_DECK_TEXT["en"].get(kind) or {}
    tpl = str(entry.get("cue") or "")
    return tpl.format(npc=str(npc_name or "them").strip(), festival=str(festival_title or "the festival").strip())


def build_turn_feedback_pill_payload(
    pill_key: str,
    detail: str = "",
    lang: str = "en",
    tone: str = "neutral",
) -> dict[str, Any]:
    return {
        "key": str(pill_key or "").strip().lower(),
        "label": format_feedback_pill(pill_key, detail=detail, lang=lang),
        "detail": str(detail or "").strip(),
        "tone": str(tone or "neutral").strip(),
    }
