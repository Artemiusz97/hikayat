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
        "curious_fulfilled": ("First Shared Curiosity", "Curious First: {detail}"),
        "undergarment_unlocked": ("Undergarment Revealed", "Undergarment: {detail}"),
        "openness_unlocked": ("Openness Discovered", "Openness: {detail}"),
        "intimate_insights_bundle": ("Intimate Insights", "Discovered Intimate Insights: {detail}"),
        "hobby_unlocked": ("Unlocked Hobby", "Unlocked Hobby: {detail}"),
        "liked_topic_unlocked": ("Unlocked Liked Topic", "Liked Topic: {detail}"),
        "disliked_topic_unlocked": ("Unlocked Disliked Topic", "Disliked Topic: {detail}"),
        "seasonal_taste_unlocked": ("Seasonal Taste Discovered", "Seasonal Taste: {detail}"),
        "second_wind": ("Second Wind", "Second Wind: {detail}"),
        "milestone_gate_close_friend": ("Bond Ready for Next Step", "Deeper Moment Needed: {detail}"),
        "milestone_gate_confidant": ("Deepest Bond Awaits", "Milestone Needed: {detail}"),
        "extended_stay_energy_depleted": ("Borrowed Time Ended", "Out of Energy: {detail}"),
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
        "curious_fulfilled": ("Pierwsza spełniona ciekawość", "Pierwszy raz z ciekawości: {detail}"),
        "undergarment_unlocked": ("Odkryto bieliznę", "Bielizna: {detail}"),
        "openness_unlocked": ("Odkryto otwartość", "Otwartość: {detail}"),
        "intimate_insights_bundle": ("Intymne odkrycia", "Odkryto intymne szczegóły: {detail}"),
        "hobby_unlocked": ("Odkryto hobby", "Odkryto hobby: {detail}"),
        "liked_topic_unlocked": ("Odkryto ulubiony temat", "Ulubiony temat: {detail}"),
        "disliked_topic_unlocked": ("Odkryto niechciany temat", "Niechciany temat: {detail}"),
        "seasonal_taste_unlocked": ("Odkryto upodobanie sezonowe", "Upodobanie sezonowe: {detail}"),
        "second_wind": ("Drugi oddech", "Drugi oddech: {detail}"),
        "milestone_gate_close_friend": ("Więź gotowa na kolejny krok", "Potrzebna głębsza chwila: {detail}"),
        "milestone_gate_confidant": ("Najgłębsza więź czeka", "Wymagany kamień milowy: {detail}"),
        "extended_stay_energy_depleted": ("Dodatkowy czas dobiegł końca", "Brak sił na rozmowę: {detail}"),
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
        "curious_fulfilled": ("Rasa Ingin Tahu Pertama", "Cubaan Pertama: {detail}"),
        "undergarment_unlocked": ("Pakaian Dalam Ditemui", "Pakaian Dalam: {detail}"),
        "openness_unlocked": ("Keterbukaan Ditemui", "Keterbukaan: {detail}"),
        "intimate_insights_bundle": ("Penemuan Peribadi", "Butiran Peribadi Ditemui: {detail}"),
        "hobby_unlocked": ("Hobi Ditemui", "Hobi Ditemui: {detail}"),
        "liked_topic_unlocked": ("Topik Digemari Ditemui", "Topik Digemari: {detail}"),
        "disliked_topic_unlocked": ("Topik Tidak Digemari Ditemui", "Topik Tidak Digemari: {detail}"),
        "seasonal_taste_unlocked": ("Cita Rasa Bermusim Ditemui", "Cita Rasa Bermusim: {detail}"),
        "second_wind": ("Tenaga Kedua", "Tenaga Kedua: {detail}"),
        "milestone_gate_close_friend": ("Ikatan Sedia Melangkah", "Momen Lebih Bermakna Diperlukan: {detail}"),
        "milestone_gate_confidant": ("Ikatan Terdalam Menanti", "Pencapaian Penting Diperlukan: {detail}"),
        "extended_stay_energy_depleted": ("Masa Tambahan Tamat", "Kehabisan Tenaga: {detail}"),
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
        "curious_fulfilled": ("Erste erfüllte Neugier", "Erstes Mal aus Neugier: {detail}"),
        "undergarment_unlocked": ("Unterwäsche entdeckt", "Unterwäsche: {detail}"),
        "openness_unlocked": ("Offenheit entdeckt", "Offenheit: {detail}"),
        "intimate_insights_bundle": ("Intime Erkenntnisse", "Intime Erkenntnisse entdeckt: {detail}"),
        "hobby_unlocked": ("Hobby entdeckt", "Hobby entdeckt: {detail}"),
        "liked_topic_unlocked": ("Lieblingsthema entdeckt", "Lieblingsthema: {detail}"),
        "disliked_topic_unlocked": ("Ungemochtes Thema entdeckt", "Ungemochtes Thema: {detail}"),
        "seasonal_taste_unlocked": ("Saisonale Vorliebe entdeckt", "Saisonale Vorliebe: {detail}"),
        "second_wind": ("Zweiter Atem", "Zweiter Atem: {detail}"),
        "milestone_gate_close_friend": ("Bereit für den nächsten Schritt", "Tieferer Moment nötig: {detail}"),
        "milestone_gate_confidant": ("Tiefste Bindung wartet", "Meilenstein nötig: {detail}"),
        "extended_stay_energy_depleted": ("Verlängerte Zeit vorbei", "Energie erschöpft: {detail}"),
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
        "curious_fulfilled": ("初次好奇解锁", "初次尝试：{detail}"),
        "undergarment_unlocked": ("发现贴身衣物", "贴身衣物：{detail}"),
        "openness_unlocked": ("发现开放度", "开放度：{detail}"),
        "intimate_insights_bundle": ("解锁多项私密情报", "发现私密情报：{detail}"),
        "hobby_unlocked": ("解锁爱好", "解锁爱好：{detail}"),
        "liked_topic_unlocked": ("发现喜爱话题", "喜爱话题：{detail}"),
        "disliked_topic_unlocked": ("发现讨厌话题", "讨厌话题：{detail}"),
        "seasonal_taste_unlocked": ("发现季节偏好", "季节偏好：{detail}"),
        "second_wind": ("重振精神", "重振精神：{detail}"),
        "milestone_gate_close_friend": ("羁绊待更进一步", "需要更深的契机：{detail}"),
        "milestone_gate_confidant": ("至交羁绊待启", "需要重要里程碑：{detail}"),
        "extended_stay_energy_depleted": ("挽留时间耗尽", "精力耗尽，不得不告别：{detail}"),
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


ENERGY_BAND_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "lively": "Lively",
        "engaged": "Engaged",
        "winding_down": "Winding Down",
        "drained": "Drained",
    },
    "pl": {
        "lively": "Żywiołowy",
        "engaged": "Zaangażowany",
        "winding_down": "Wyciszający się",
        "drained": "Wyczerpany",
    },
    "ms": {
        "lively": "Cergas",
        "engaged": "Berminat",
        "winding_down": "Mulai Penat",
        "drained": "Lesu",
    },
    "de": {
        "lively": "Lebhaft",
        "engaged": "Aufgeschlossen",
        "winding_down": "Lässt nach",
        "drained": "Erschöpft",
    },
    "zh": {
        "lively": "精力充沛",
        "engaged": "兴致勃勃",
        "winding_down": "渐感疲倦",
        "drained": "精力耗尽",
    },
}

VIBE_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "clicking": "Clicking",
        "warm": "Warm",
        "casual": "Casual",
        "awkward": "Awkward",
    },
    "pl": {
        "clicking": "Świetna chemia",
        "warm": "Ciepła atmosfera",
        "casual": "Swobodnie",
        "awkward": "Niezręcznie",
    },
    "ms": {
        "clicking": "Serasi",
        "warm": "Mesra",
        "casual": "Santai",
        "awkward": "Kekok",
    },
    "de": {
        "clicking": "Beste Chemie",
        "warm": "Warmherzig",
        "casual": "Locker",
        "awkward": "Unangenehm",
    },
    "zh": {
        "clicking": "十分投缘",
        "warm": "融洽温暖",
        "casual": "轻松随意",
        "awkward": "略显尴尬",
    },
}

SOCIAL_CATEGORY_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "friendly": "Friendly",
        "funny": "Funny",
        "deep": "Deep",
        "flirty": "Flirty",
        "lewd": "Lewd",
        "bold": "Bold",
        "quest": "Quest",
        "utility": "Utility",
        "exit": "Exit",
    },
    "pl": {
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
    "ms": {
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
    "de": {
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
    "zh": {
        "friendly": "友善",
        "funny": "风趣",
        "deep": "深入",
        "flirty": "暧昧",
        "lewd": "露骨",
        "bold": "大胆",
        "quest": "任务",
        "utility": "实用",
        "exit": "告别",
    },
}

TRAIT_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "outgoing": "Outgoing",
        "reserved": "Reserved",
        "easygoing": "Easygoing",
    },
    "pl": {
        "outgoing": "Towarzyski",
        "reserved": "Powściągliwy",
        "easygoing": "Wyluzowany",
    },
    "ms": {
        "outgoing": "Peramah",
        "reserved": "Pendiam",
        "easygoing": "Santai",
    },
    "de": {
        "outgoing": "Kontaktfreudig",
        "reserved": "Zurückhaltend",
        "easygoing": "Unkompliziert",
    },
    "zh": {
        "outgoing": "外向开朗",
        "reserved": "内敛沉静",
        "easygoing": "随和淡然",
    },
}

HOBBY_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "reading": "Reading",
        "sketching_art": "Sketching & Art",
        "music_performance": "Music & Performance",
        "athletics_sparring": "Athletics & Sparring",
        "cooking_baking": "Cooking & Baking",
        "tinkering_crafts": "Tinkering & Crafts",
        "gaming_arcades": "Gaming & Arcades",
        "stargazing_outdoors": "Stargazing & Outdoors",
        "alchemy_brewing": "Alchemy & Brewing",
        "coding_netrunning": "Coding & Netrunning",
        "research_mysteries": "Researching Mysteries",
        "cafe_hopping": "Cafe Hopping",
        "meditation_shrine": "Meditation & Shrine Visits",
        "street_exploration": "Street Exploration",
    },
    "pl": {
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
    "ms": {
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
    "de": {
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
    "zh": {
        "reading": "阅读",
        "sketching_art": "素描与绘画",
        "music_performance": "音乐与演奏",
        "athletics_sparring": "运动与切磋",
        "cooking_baking": "烹饪与烘焙",
        "tinkering_crafts": "手工与改装",
        "gaming_arcades": "游戏与街机",
        "stargazing_outdoors": "观星与户外",
        "alchemy_brewing": "炼金与调制",
        "coding_netrunning": "编程与网络潜行",
        "research_mysteries": "探索谜团",
        "cafe_hopping": "探访咖啡馆",
        "meditation_shrine": "冥想与参拜神社",
        "street_exploration": "街头探索",
    },
}

TOPIC_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "books_lore": "Books, History & Lore",
        "food_drink": "Food, Cooking & Drinks",
        "art_music": "Art, Music & Performance",
        "sports_training": "Sports, Fitness & Sparring",
        "craft_tech_magic": "Crafts, Tech & Arcane Theory",
        "games_hobbies": "Games, Puzzles & Pastimes",
        "local_gossip": "Local Gossip & Social Buzz",
        "mysteries_rumors": "Mysteries, Secrets & Strange Rumors",
        "nature_travel": "Nature, Skies & Travel",
        "philosophy_duty": "Ambitions, Duty & Ideals",
        "romance_relationships": "Romance, Crushes & Relationships",
        "rules_politics": "Rules, Authority & Local Politics",
        "urban_legends_folklore": "Urban Legends & Folklore",
        "anomalies_occult": "Anomalies & Occult",
        "spirit_folklore_creatures": "Spirit Courts & Folklore Creatures",
    },
    "pl": {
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
    "ms": {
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
    "de": {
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
    "zh": {
        "books_lore": "书籍、历史与典故",
        "food_drink": "美食、烹饪与饮品",
        "art_music": "艺术、音乐与表演",
        "sports_training": "运动、体能与切磋",
        "craft_tech_magic": "工艺、科技与奥术理论",
        "games_hobbies": "游戏、解谜与消遣",
        "local_gossip": "街头八卦与社交趣闻",
        "mysteries_rumors": "谜团、秘密与离奇传闻",
        "nature_travel": "自然、天象与旅行",
        "philosophy_duty": "抱负、责任与理想",
        "romance_relationships": "恋爱、心动与感情",
        "rules_politics": "规矩、权威与地方政治",
        "urban_legends_folklore": "都市传说与民俗",
        "anomalies_occult": "异常现象与神秘学",
        "spirit_folklore_creatures": "灵庭与民俗异兽",
    },
}

TOPIC_CONTEXT_LABELS: dict[str, dict[str, dict[str, str]]] = {
    "en": {"fantasy": {"anomalies_occult": "Arcane Creatures & Pact Lore"}},
    "pl": {"fantasy": {"anomalies_occult": "Istoty arkany i wiedza o paktach"}},
    "ms": {"fantasy": {"anomalies_occult": "Makhluk Arkan & Hikayat Perjanjian"}},
    "de": {"fantasy": {"anomalies_occult": "Arkane Wesen & Paktkunde"}},
    "zh": {"fantasy": {"anomalies_occult": "奥术生灵与契约秘闻"}},
}

WEATHER_GROUP_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "sunny_clear": "Sunny & Clear Skies",
        "breeze_mild": "Mild Breezy Days",
        "fog_overcast": "Fog & Overcast Skies",
        "rain_storms": "Rain & Storms",
        "snow_cold": "Snow & Crisp Cold",
    },
    "pl": {
        "sunny_clear": "Słoneczna i czysta pogoda",
        "breeze_mild": "Łagodna, wietrzna aura",
        "fog_overcast": "Mgła i zachmurzenie",
        "rain_storms": "Deszcz i burze",
        "snow_cold": "Śnieg i rześki mróz",
    },
    "ms": {
        "sunny_clear": "Cerah & Langit Terang",
        "breeze_mild": "Angin Nyaman & Sederhana",
        "fog_overcast": "Berkabut & Mendung",
        "rain_storms": "Hujan & Ribut",
        "snow_cold": "Salji & Sejuk Nyaman",
    },
    "de": {
        "sunny_clear": "Sonnig & klarer Himmel",
        "breeze_mild": "Mild & leicht windig",
        "fog_overcast": "Nebel & bedeckter Himmel",
        "rain_storms": "Regen & Gewitter",
        "snow_cold": "Schnee & klirrende Kälte",
    },
    "zh": {
        "sunny_clear": "晴朗碧空",
        "breeze_mild": "微风和煦",
        "fog_overcast": "雾霭阴天",
        "rain_storms": "风雨雷暴",
        "snow_cold": "瑞雪清寒",
    },
}


def get_energy_band_label(band: str, lang: str = "en") -> str:
    """Return a localized qualitative Social Energy band label across all 5 languages."""
    norm_lang = normalize_social_lang(lang)
    key = str(band or "engaged").strip().lower().replace(" ", "_").replace("-", "_")
    table = ENERGY_BAND_LABELS.get(norm_lang, ENERGY_BAND_LABELS["en"])
    return table.get(key) or ENERGY_BAND_LABELS["en"].get(key) or str(band or "").strip()


def get_vibe_label(vibe_tier: str, lang: str = "en") -> str:
    """Return a localized Conversation Vibe tier label across all 5 languages."""
    norm_lang = normalize_social_lang(lang)
    key = str(vibe_tier or "casual").strip().lower().replace(" ", "_").replace("-", "_")
    table = VIBE_LABELS.get(norm_lang, VIBE_LABELS["en"])
    return table.get(key) or VIBE_LABELS["en"].get(key) or str(vibe_tier or "").strip()


def get_social_category_label(category: str, lang: str = "en") -> str:
    """Return a localized social dialogue category label across all 5 languages."""
    norm_lang = normalize_social_lang(lang)
    key = str(category or "").strip().lower().replace(" ", "_").replace("-", "_")
    table = SOCIAL_CATEGORY_LABELS.get(norm_lang, SOCIAL_CATEGORY_LABELS["en"])
    return table.get(key) or SOCIAL_CATEGORY_LABELS["en"].get(key) or key.replace("_", " ").title()


def get_trait_label(trait_id: str, lang: str = "en") -> str:
    """Return a localized label for the new structured social temperament traits."""
    norm_lang = normalize_social_lang(lang)
    key = str(trait_id or "").strip().lower().replace(" ", "_").replace("-", "_")
    table = TRAIT_LABELS.get(norm_lang, TRAIT_LABELS["en"])
    return table.get(key) or TRAIT_LABELS["en"].get(key) or key.replace("_", " ").title()


def get_hobby_label(hobby_id: str, lang: str = "en") -> str:
    """Return a localized canonical hobby label across all 5 languages."""
    norm_lang = normalize_social_lang(lang)
    key = str(hobby_id or "").strip().lower().replace(" ", "_").replace("-", "_")
    table = HOBBY_LABELS.get(norm_lang, HOBBY_LABELS["en"])
    return table.get(key) or HOBBY_LABELS["en"].get(key) or key.replace("_", " ").title()


def get_topic_label(topic_id: str, lang: str = "en", *, scenario: str = "") -> str:
    """Return a localized topic label, resolving Fantasy aliases (`arcane_creatures` -> `anomalies_occult`)."""
    from mechanics.characters.traits.hobbies_topics import (
        resolve_hobby_genre_family,
        resolve_topic_id,
    )

    norm_lang = normalize_social_lang(lang)
    canon = resolve_topic_id(topic_id)
    if scenario:
        genre = resolve_hobby_genre_family(scenario)
        ctx_tbl = (TOPIC_CONTEXT_LABELS.get(norm_lang) or {}).get(genre) or {}
        if canon in ctx_tbl:
            return ctx_tbl[canon]
        en_ctx_tbl = (TOPIC_CONTEXT_LABELS.get("en") or {}).get(genre) or {}
        if canon in en_ctx_tbl:
            return en_ctx_tbl[canon]
    table = TOPIC_LABELS.get(norm_lang, TOPIC_LABELS["en"])
    return table.get(canon) or TOPIC_LABELS["en"].get(canon) or canon.replace("_", " ").title()


def get_weather_group_label(group_id: str, lang: str = "en") -> str:
    """Return a localized canonical weather group label across all 5 languages."""
    norm_lang = normalize_social_lang(lang)
    key = str(group_id or "").strip().lower().replace(" ", "_").replace("-", "_")
    table = WEATHER_GROUP_LABELS.get(norm_lang, WEATHER_GROUP_LABELS["en"])
    return table.get(key) or WEATHER_GROUP_LABELS["en"].get(key) or key.replace("_", " ").title()


SEASON_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "spring": "Spring",
        "summer": "Summer",
        "autumn": "Autumn",
        "winter": "Winter",
    },
    "pl": {
        "spring": "Wiosna",
        "summer": "Lato",
        "autumn": "Jesień",
        "winter": "Zima",
    },
    "ms": {
        "spring": "Musim Bunga",
        "summer": "Musim Panas",
        "autumn": "Musim Luruh",
        "winter": "Musim Sejuk",
    },
    "de": {
        "spring": "Frühling",
        "summer": "Sommer",
        "autumn": "Herbst",
        "winter": "Winter",
    },
    "zh": {
        "spring": "春季",
        "summer": "夏季",
        "autumn": "秋季",
        "winter": "冬季",
    },
}


def get_season_label(season: str, lang: str = "en") -> str:
    """Return a localized canonical season label across all 5 languages."""
    norm_lang = normalize_social_lang(lang)
    key = str(season or "").strip().lower()
    table = SEASON_LABELS.get(norm_lang, SEASON_LABELS["en"])
    return table.get(key) or SEASON_LABELS["en"].get(key) or key.replace("_", " ").title()
