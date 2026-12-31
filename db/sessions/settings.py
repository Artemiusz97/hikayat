from __future__ import annotations

import db
import json
import sqlite3
from typing import Any, Optional
from ..core import *

_CALENDAR_EXPORTS = frozenset({
    "DEFAULT_SEASONAL_INTENSITY",
    "DEFAULT_SEASON_LENGTH",
    "normalize_season_length",
    "normalize_seasonal_intensity",
    "parse_calendar_state",
    "resize_season_length",
})


def _calendar_mod():
    import mechanics.world.calendar as _cal
    return _cal


def _calendar_attr(name: str):
    override = globals().get(name)
    if override is not None:
        return override
    return getattr(_calendar_mod(), name)


def __getattr__(name: str):
    if name in _CALENDAR_EXPORTS:
        return getattr(_calendar_mod(), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

def _normalize_sdxl_explicitness(value: Any) -> str:
    return "suggestive" if str(value or "").strip().lower() == "suggestive" else "explicit"


def _normalize_sdxl_framing(value: Any) -> str:
    return "duo" if str(value or "").strip().lower() == "duo" else "pov"


_VALID_NARRATIVE_STYLES: tuple[str, ...] = (
    "normal",
    "vivid",
    "noir",
    "witty",
    "shakespearean",
    "brainrot",
)
_VALID_NARRATIVE_PACINGS: tuple[str, ...] = ("concise", "adaptive", "novelistic")
_VALID_DIALOGUE_MODES: tuple[str, ...] = ("off", "natural", "rich", "script")
_VALID_PROTAGONIST_VOICES: tuple[str, ...] = ("silent", "balanced", "voiced")

_STYLE_ALIASES: dict[str, str] = {
    "standard": "normal",
    "satirical": "witty",
}
_PACING_ALIASES: dict[str, str] = {
    "balanced": "adaptive",
    "direct": "concise",
    "default": "adaptive",
    "standard": "adaptive",
}
_DIALOGUE_ALIASES: dict[str, str] = {
    "adaptive": "natural",
    "balanced": "natural",
    "minimal": "natural",
    "default": "natural",
    "concise": "natural",
    "atmospheric": "natural",
}
_PROTAGONIST_VOICE_ALIASES: dict[str, str] = {
    "mute": "silent",
    "quiet": "silent",
    "default": "balanced",
    "standard": "balanced",
    "natural": "balanced",
    "expressive": "voiced",
    "speaking": "voiced",
    "talkative": "voiced",
}


def normalize_narration_style(
    value: Any, *, allow_legacy_concise: bool = False
) -> str:
    """Normalize a narrative style value while optionally preserving legacy concise/direct."""
    raw = str(value or "").strip().lower()
    if not raw:
        return "normal"
    if allow_legacy_concise and raw in ("concise", "direct"):
        return raw
    mapped = _STYLE_ALIASES.get(raw, raw)
    return mapped if mapped in _VALID_NARRATIVE_STYLES else "normal"


def normalize_narrative_pacing(
    value: Any, *, verbosity: Any = None
) -> str:
    """Normalize narrative pacing, inferring 'concise' when unset on legacy concise/direct verbosity."""
    raw = str(value or "").strip().lower()
    if not raw:
        return (
            "concise"
            if str(verbosity or "").strip().lower() in ("concise", "direct")
            else "adaptive"
        )
    mapped = _PACING_ALIASES.get(raw, raw)
    return mapped if mapped in _VALID_NARRATIVE_PACINGS else "adaptive"


def normalize_dialogue_mode(value: Any) -> str:
    """Normalize dialogue mode to the 4 canonical values ('off', 'natural', 'rich', 'script')."""
    raw = str(value or "").strip().lower()
    if not raw:
        return "natural"
    mapped = _DIALOGUE_ALIASES.get(raw, raw)
    return mapped if mapped in _VALID_DIALOGUE_MODES else "natural"


def normalize_protagonist_voice(value: Any) -> str:
    """Normalize protagonist voice to the 3 canonical values ('silent', 'balanced', 'voiced')."""
    raw = str(value or "").strip().lower()
    if not raw:
        return "balanced"
    mapped = _PROTAGONIST_VOICE_ALIASES.get(raw, raw)
    return mapped if mapped in _VALID_PROTAGONIST_VOICES else "balanced"


def get_settings(user_id: int) -> dict:
    cache_key = ("user_settings", int(user_id or 0))
    hit, cached = uow_cache_get(cache_key)
    if hit:
        return uow_fast_copy(cached)
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM user_settings WHERE user_id=?", (user_id,)).fetchone()
        if row:
            d = dict(row)
            raw_verb = d.get("verbosity")
            eff_pacing = normalize_narrative_pacing(d.get("narrative_pacing"), verbosity=raw_verb)
            d["narrative_pacing"] = eff_pacing
            d["verbosity"] = normalize_narration_style(
                raw_verb, allow_legacy_concise=(eff_pacing == "concise")
            )
            d["dialogue_mode"] = normalize_dialogue_mode(d.get("dialogue_mode"))
            d["protagonist_voice"] = normalize_protagonist_voice(d.get("protagonist_voice"))
            d.setdefault("show_percentages", 1)
            d.setdefault("show_enemy_hp", 1)
            d.setdefault("show_enemy_intent", 1)
            d.setdefault("show_social_meter", 0)
            d.setdefault("debug_stat_mode", "off")
            d.setdefault("debug_check_mode", "off")
            d.setdefault("debug_reveal_all_info", 0)
            d.setdefault("stream_narrative", 1)
            d.setdefault("language", "en")
            d.setdefault("ui_language", d.get("language") or "en")
            d.setdefault("narration_language", d.get("language") or "en")
            d["season_length"] = _calendar_attr("normalize_season_length")(d.get("season_length"))
            d["seasonal_mechanics_intensity"] = _calendar_attr("normalize_seasonal_intensity")(
                d.get("seasonal_mechanics_intensity")
            )
            d["sdxl_intimate_explicitness"] = _normalize_sdxl_explicitness(
                d.get("sdxl_intimate_explicitness")
            )
            d["sdxl_intimate_framing"] = _normalize_sdxl_framing(
                d.get("sdxl_intimate_framing")
            )
            uow_cache_set(cache_key, d, copy_value=True)
            return d
        d_default = {
            "user_id": user_id,
            "verbosity": "normal",
            "narrative_pacing": "adaptive",
            "dialogue_mode": "natural",
            "protagonist_voice": "balanced",
            "image_gen_enabled": 0, "image_model": None,
            "show_percentages": 1,
            "show_enemy_hp": 1, "show_enemy_intent": 1,
            "show_social_meter": 0,
            "stream_narrative": 1,
            "debug_stat_mode": "off", "debug_check_mode": "off",
            "debug_reveal_all_info": 0,
            "language": "en",
            "ui_language": "en",
            "narration_language": "en",
            "season_length": _calendar_attr("DEFAULT_SEASON_LENGTH"),
            "seasonal_mechanics_intensity": _calendar_attr("DEFAULT_SEASONAL_INTENSITY"),
            "sdxl_intimate_explicitness": "explicit",
            "sdxl_intimate_framing": "pov",
        }
        uow_cache_set(cache_key, d_default, copy_value=True)
        return d_default

def _maybe_resize_session_season(
    conn: Any,
    session_id: int,
    user_id: int,
    target_season_length: Any,
    existing_cols: set[str],
    *,
    only_if_unset: bool = False,
) -> dict[str, Any]:
    """Build session season resize update fields when solo or session host requests a length change."""
    if "season_length" not in existing_cols:
        return {}
    sess_row = conn.execute(
        "SELECT current_day, season_length, calendar_state_json, host_user_id FROM sessions WHERE id=?",
        (session_id,),
    ).fetchone()
    if not sess_row or (
        sess_row["host_user_id"] is not None
        and int(sess_row["host_user_id"]) != int(user_id)
    ):
        return {}
    if only_if_unset and sess_row["season_length"] is not None:
        return {}
    old_len = _calendar_attr("normalize_season_length")(sess_row["season_length"])
    target_len = _calendar_attr("normalize_season_length")(target_season_length)
    if target_len == old_len and sess_row["season_length"] is not None:
        return {}
    new_len, new_cal_state = _calendar_attr("resize_season_length")(
        int(sess_row["current_day"] or 1),
        old_len,
        target_len,
        sess_row["calendar_state_json"],
    )
    out: dict[str, Any] = {"season_length": new_len}
    if "calendar_state_json" in existing_cols:
        out["calendar_state_json"] = json.dumps(new_cal_state)
    return out


def _maybe_sync_session_seasonal_intensity(
    conn: Any,
    session_id: int,
    user_id: int,
    target_intensity: Any,
    existing_cols: set[str],
    current_cal_state_json: Optional[str] = None,
    *,
    only_if_unset: bool = False,
) -> dict[str, Any]:
    """Mirror normalized seasonal_mechanics_intensity into sessions.calendar_state_json for solo/host."""
    if "calendar_state_json" not in existing_cols:
        return {}
    sess_row = conn.execute(
        "SELECT calendar_state_json, host_user_id FROM sessions WHERE id=?",
        (session_id,),
    ).fetchone()
    if not sess_row or (
        sess_row["host_user_id"] is not None
        and int(sess_row["host_user_id"]) != int(user_id)
    ):
        return {}
    raw_cal = (
        current_cal_state_json
        if current_cal_state_json is not None
        else sess_row["calendar_state_json"]
    )
    cal_state = _calendar_attr("parse_calendar_state")(raw_cal)
    if only_if_unset and str(cal_state.get("seasonal_mechanics_intensity") or "").strip():
        return {}
    norm_intensity = _calendar_attr("normalize_seasonal_intensity")(target_intensity)
    if (
        cal_state.get("seasonal_mechanics_intensity") == norm_intensity
        and current_cal_state_json is None
    ):
        return {}
    cal_state["seasonal_mechanics_intensity"] = norm_intensity
    return {"calendar_state_json": json.dumps(cal_state)}


def get_user_settings(user_id: int) -> dict:
    return db.get_settings(user_id)

def save_user_settings(user_id: int, **fields):
    filtered = {k: v for k, v in fields.items() if v is not None}
    if filtered:
        update_settings(user_id, **filtered)

def update_settings(user_id: int, **fields):
    cur_settings = db.get_settings(user_id)  # load current/default settings
    if "narrative_style" in fields:
        style_val = fields.pop("narrative_style")
        if style_val is not None:
            fields.setdefault("verbosity", style_val)
    if "narrative_pacing" in fields and fields["narrative_pacing"] is None:
        fields.pop("narrative_pacing", None)
    if "narrative_pacing" in fields:
        fields["narrative_pacing"] = normalize_narrative_pacing(fields["narrative_pacing"])
        if "verbosity" in fields:
            if str(fields.get("verbosity") or "").strip().lower() in ("concise", "direct"):
                fields["verbosity"] = "normal"
            else:
                fields["verbosity"] = normalize_narration_style(fields.get("verbosity"))
        elif str(cur_settings.get("verbosity") or "").strip().lower() in ("concise", "direct"):
            fields["verbosity"] = "normal"
    elif "verbosity" in fields:
        raw_verb = str(fields.get("verbosity") or "").strip().lower()
        if raw_verb in ("concise", "direct"):
            fields["verbosity"] = raw_verb
            fields["narrative_pacing"] = "concise"
        else:
            fields["verbosity"] = normalize_narration_style(fields.get("verbosity"))
    if "dialogue_mode" in fields:
        if fields["dialogue_mode"] is None:
            fields.pop("dialogue_mode", None)
        else:
            fields["dialogue_mode"] = normalize_dialogue_mode(fields["dialogue_mode"])
    if "protagonist_voice" in fields:
        if fields["protagonist_voice"] is None:
            fields.pop("protagonist_voice", None)
        else:
            fields["protagonist_voice"] = normalize_protagonist_voice(fields["protagonist_voice"])
    if not fields:
        return
    if "narration_language" in fields and "language" not in fields:
        fields["language"] = fields["narration_language"]
    elif "language" in fields and "narration_language" not in fields:
        fields["narration_language"] = fields["language"]
    if "season_length" in fields:
        if fields["season_length"] is None:
            fields.pop("season_length", None)
        else:
            fields["season_length"] = _calendar_attr("normalize_season_length")(fields["season_length"])
    if "seasonal_mechanics_intensity" in fields:
        if fields["seasonal_mechanics_intensity"] is None:
            fields.pop("seasonal_mechanics_intensity", None)
        else:
            fields["seasonal_mechanics_intensity"] = _calendar_attr("normalize_seasonal_intensity")(
                fields["seasonal_mechanics_intensity"]
            )
    if "sdxl_intimate_explicitness" in fields:
        if fields["sdxl_intimate_explicitness"] is None:
            fields.pop("sdxl_intimate_explicitness", None)
        else:
            fields["sdxl_intimate_explicitness"] = _normalize_sdxl_explicitness(
                fields["sdxl_intimate_explicitness"]
            )
    if "sdxl_intimate_framing" in fields:
        if fields["sdxl_intimate_framing"] is None:
            fields.pop("sdxl_intimate_framing", None)
        else:
            fields["sdxl_intimate_framing"] = _normalize_sdxl_framing(
                fields["sdxl_intimate_framing"]
            )
    if not fields:
        return
    with UnitOfWork() as conn:
        conn.execute("INSERT OR IGNORE INTO user_settings (user_id) VALUES (?)", (user_id,))
        u_cur = conn.execute("PRAGMA table_info(user_settings)")
        user_cols = {row["name"] if isinstance(row, sqlite3.Row) else row[1] for row in u_cur.fetchall()}
        valid_user_fields = {k: v for k, v in fields.items() if k in user_cols}
        if valid_user_fields:
            cols = ", ".join(f"{k}=?" for k in valid_user_fields)
            conn.execute(f"UPDATE user_settings SET {cols} WHERE user_id=?",
                         (*valid_user_fields.values(), user_id))

        session_id = db.get_active_session_id_for_user(user_id)
        if session_id:
            session_fields = {k: v for k, v in valid_user_fields.items() if k in (
                "language", "narration_language", "verbosity", "narrative_pacing", "dialogue_mode",
                "protagonist_voice",
                "image_gen_enabled",
                "show_percentages", "show_enemy_hp", "show_enemy_intent", "show_social_meter"
            )}
            has_season_len_update = "season_length" in valid_user_fields
            has_intensity_update = "seasonal_mechanics_intensity" in valid_user_fields
            if session_fields or has_season_len_update or has_intensity_update:
                cur = conn.execute("PRAGMA table_info(sessions)")
                existing_cols = {row["name"] if isinstance(row, sqlite3.Row) else row[1] for row in cur.fetchall()}
                if has_season_len_update:
                    session_fields.update(
                        _maybe_resize_session_season(
                            conn,
                            session_id,
                            user_id,
                            valid_user_fields["season_length"],
                            existing_cols,
                        )
                    )
                if has_intensity_update:
                    session_fields.update(
                        _maybe_sync_session_seasonal_intensity(
                            conn,
                            session_id,
                            user_id,
                            valid_user_fields["seasonal_mechanics_intensity"],
                            existing_cols,
                            current_cal_state_json=session_fields.get("calendar_state_json"),
                        )
                    )
                valid_fields = {k: v for k, v in session_fields.items() if k in existing_cols}
                if valid_fields:
                    s_cols = ", ".join(f"{k}=?" for k in valid_fields)
                    conn.execute(
                        f"UPDATE sessions SET {s_cols} WHERE id=? AND (host_user_id IS NULL OR host_user_id=?)",
                        (*valid_fields.values(), session_id, user_id),
                    )


def sync_user_settings_to_session(user_id: int, session_id: int) -> None:
    """Synchronizes the user's global user_settings onto a target session when solo or host."""
    if not user_id or not session_id:
        return
    user_cfg = get_settings(user_id)
    sync_keys = (
        "language",
        "narration_language",
        "verbosity",
        "narrative_pacing",
        "dialogue_mode",
        "protagonist_voice",
        "image_gen_enabled",
        "show_percentages",
        "show_enemy_hp",
        "show_enemy_intent",
        "show_social_meter",
    )
    with UnitOfWork() as conn:
        cur = conn.execute("PRAGMA table_info(sessions)")
        sess_cols = {row["name"] if isinstance(row, sqlite3.Row) else row[1] for row in cur.fetchall()}
        payload = {k: user_cfg[k] for k in sync_keys if k in user_cfg and k in sess_cols}
        if "season_length" in user_cfg:
            payload.update(
                _maybe_resize_session_season(
                    conn,
                    session_id,
                    user_id,
                    user_cfg.get("season_length"),
                    sess_cols,
                    only_if_unset=True,
                )
            )
        if "seasonal_mechanics_intensity" in user_cfg:
            payload.update(
                _maybe_sync_session_seasonal_intensity(
                    conn,
                    session_id,
                    user_id,
                    user_cfg.get("seasonal_mechanics_intensity"),
                    sess_cols,
                    current_cal_state_json=payload.get("calendar_state_json"),
                    only_if_unset=True,
                )
            )
        if not payload:
            return
        s_cols = ", ".join(f"{k}=?" for k in payload)
        conn.execute(
            f"UPDATE sessions SET {s_cols} WHERE id=? AND (host_user_id IS NULL OR host_user_id=?)",
            (*payload.values(), session_id, user_id),
        )

