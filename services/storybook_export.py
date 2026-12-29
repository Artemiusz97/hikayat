"""Chronicle storybook sanitization and EPUB3 export builder (`services.storybook_export`)."""
from __future__ import annotations

from datetime import datetime, timezone
import html
import io
import json
import mimetypes
from pathlib import Path
import re
from typing import Any, Optional
import uuid
import zipfile

import config
from content.scenario_data import get_scenario_display_name
import db

try:
    from PIL import Image as _PILImage  # type: ignore[import-not-found]
except ImportError:
    _PILImage = None

_ENGINE_TAG_NAMES = (
    "ITEM_JSON",
    "GEAR_JSON",
    "SPELLBOOK_JSON",
    "CONSUMABLE_JSON",
    "STATE_JSON",
    "LOOT_JSON",
    "COMBAT_JSON",
    "DIGITAL_JSON",
    "QUEST_JSON",
)
_ENGINE_TAG_GROUP = "|".join(_ENGINE_TAG_NAMES)

_PAIRED_TAG_RE = re.compile(
    rf"\[({_ENGINE_TAG_GROUP})(?:\b|:)[\s\S]*?\[/\1\]",
    re.IGNORECASE,
)
_UNCLOSED_PAIRED_JSON_RE = re.compile(
    rf"\[(?:{_ENGINE_TAG_GROUP})\]\s*\{{[\s\S]*$",
    re.IGNORECASE,
)
_UNCLOSED_INLINE_JSON_RE = re.compile(
    rf"\[(?:{_ENGINE_TAG_GROUP}):[\s\S]*$",
    re.IGNORECASE,
)
_INLINE_TAG_HEAD_RE = re.compile(
    rf"\[(?:{_ENGINE_TAG_GROUP})(?::|\s|\])",
    re.IGNORECASE,
)
_REF_TAG_RE = re.compile(r"<ref\b[^>]*>([\s\S]*?)</ref>", re.IGNORECASE)
_BR_TAG_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_STRAY_HTML_TAG_RE = re.compile(r"</?[a-z][a-z0-9_-]*(?:[\s/][^>]*)?>", re.IGNORECASE)
_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SAFE_LOCAL_IMAGE_RE = re.compile(r"^/images/([A-Za-z0-9._-]+)$")
_LOC_SEP_RE = re.compile(r"\s*(?:->|→|➔|>)\s*")
_SAFE_SLUG_RE = re.compile(r"[^a-z0-9]+")

_MAX_IMAGE_FILE_BYTES = 20 * 1024 * 1024
_SUPPORTED_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_SUPPORTED_EPUB_LANGS = frozenset({"en", "pl", "ms", "de", "zh"})


def _strip_xml_control_chars(text: str) -> str:
    return _XML_CTRL_RE.sub("", text)


def _xml_escape(value: Any, *, quote: bool = False) -> str:
    return html.escape(_strip_xml_control_chars("" if value is None else str(value)), quote=quote)


def _strip_inline_engine_tags(text: str) -> str:
    out_chars: list[str] = []
    i = 0
    length = len(text)

    while i < length:
        ch = text[i]
        if ch == "[" and _INLINE_TAG_HEAD_RE.match(text[i : i + 28]):
            depth = 0
            in_string = False
            escaped = False
            j = i
            found_end = -1
            while j < length:
                cur = text[j]
                if in_string:
                    if escaped:
                        escaped = False
                    elif cur == "\\":
                        escaped = True
                    elif cur == '"':
                        in_string = False
                elif cur == '"':
                    in_string = True
                elif cur == "[":
                    depth += 1
                elif cur == "]":
                    depth -= 1
                    if depth == 0:
                        found_end = j
                        break
                j += 1

            if found_end != -1:
                has_space_before = bool(out_chars) and out_chars[-1] in (" ", "\t")
                next_char = text[found_end + 1] if (found_end + 1) < length else ""
                has_space_after = next_char in (" ", "\t")
                i = found_end + 1
                if has_space_before and next_char in ".,!?;:)":
                    while out_chars and out_chars[-1] in (" ", "\t"):
                        out_chars.pop()
                elif has_space_after:
                    while i < length and text[i] in (" ", "\t"):
                        i += 1
                continue

        out_chars.append(ch)
        i += 1

    return "".join(out_chars)


def sanitize_prose_for_storybook(raw_text: Any) -> str:
    """Strip internal `<ref>` markup, engine JSON tags, and stray HTML from narrative prose."""
    if raw_text is None:
        return ""
    text = _strip_xml_control_chars(str(raw_text)).replace("\r\n", "\n").replace("\r", "\n")
    text = _REF_TAG_RE.sub(r"\1", text)
    text = _PAIRED_TAG_RE.sub("", text)
    text = _UNCLOSED_PAIRED_JSON_RE.sub("", text)
    text = _strip_inline_engine_tags(text)
    text = _UNCLOSED_INLINE_JSON_RE.sub("", text)
    text = _BR_TAG_RE.sub("\n", text)
    text = _STRAY_HTML_TAG_RE.sub("", text)
    lines = [line.rstrip(" \t") for line in text.split("\n")]
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return cleaned


def _clean_location_label(raw_loc: Any) -> str:
    raw = sanitize_prose_for_storybook(raw_loc)
    if not raw:
        return ""
    parts = [p.strip() for p in _LOC_SEP_RE.split(raw) if p and p.strip()]
    if not parts:
        return raw
    if len(parts) >= 2:
        return " · ".join(parts[-2:])
    return parts[0]


def _format_clock_24h(raw_minute: Any) -> str:
    try:
        m = int(480 if raw_minute is None else raw_minute)
    except (TypeError, ValueError):
        m = 480
    m = m % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def _sanitize_local_image_url(url: Any) -> Optional[str]:
    if not isinstance(url, str):
        return None
    val = url.strip()
    m = _SAFE_LOCAL_IMAGE_RE.match(val)
    if not m or ".." in val or "\\" in val:
        return None
    return f"/images/{m.group(1)}"


def _resolve_safe_image_path(url: Any, images_dir: Path) -> Optional[Path]:
    clean_url = _sanitize_local_image_url(url)
    if not clean_url:
        return None
    filename = clean_url[len("/images/") :]
    if not filename or filename in (".", ".."):
        return None
    try:
        root = images_dir.resolve()
        candidate = (root / filename).resolve()
        if not candidate.is_relative_to(root):
            return None
        if candidate.suffix.lower() not in _SUPPORTED_IMAGE_EXTS:
            return None
        if not candidate.is_file():
            return None
        return candidate
    except OSError:
        return None


def _load_and_optimize_image(path: Path) -> Optional[tuple[bytes, str, str]]:
    """Load local art safely, downscaling via Pillow if available or returning raw bytes."""
    try:
        stat = path.stat()
        if stat.st_size <= 0 or stat.st_size > _MAX_IMAGE_FILE_BYTES:
            return None
    except OSError:
        return None

    if _PILImage is not None:
        try:
            with _PILImage.open(path) as im:
                if im.mode not in ("RGB", "L"):
                    im = im.convert("RGB")
                elif im.mode == "L":
                    im = im.convert("RGB")
                max_w = 1024
                if im.width > max_w:
                    new_h = max(1, round(im.height * (max_w / float(im.width))))
                    resampling = getattr(_PILImage, "Resampling", _PILImage).LANCZOS
                    im = im.resize((max_w, new_h), resampling)
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=82, optimize=True)
                data = buf.getvalue()
                if data:
                    return (data, "image/jpeg", ".jpg")
        except Exception:
            pass

    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if not raw:
        return None
    ext = path.suffix.lower()
    mime, _ = mimetypes.guess_type(path.name)
    if ext == ".webp":
        mime = "image/webp"
    elif ext in (".jpg", ".jpeg"):
        mime = "image/jpeg"
    elif ext == ".png":
        mime = "image/png"
    return (raw, mime or "application/octet-stream", ext or ".png")


def _parse_json_list_or_obj(val: Any, default: Any) -> Any:
    if isinstance(val, type(default)):
        return val
    if isinstance(val, str):
        try:
            parsed = json.loads(val or ("[]" if isinstance(default, list) else "{}"))
            if isinstance(parsed, type(default)):
                return parsed
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
    return default


def _sanitize_tapestry_for_chronicle(raw_tapestry: Any) -> Optional[dict[str, Any]]:
    tap = _parse_json_list_or_obj(raw_tapestry, {})
    if not isinstance(tap, dict):
        return None
    raw_slides = tap.get("slides")
    if not isinstance(raw_slides, list) or not raw_slides:
        return None
    clean_slides: list[dict[str, str]] = []
    for sl in raw_slides:
        if not isinstance(sl, dict):
            continue
        heading = sanitize_prose_for_storybook(sl.get("heading") or sl.get("title") or "")
        body = sanitize_prose_for_storybook(sl.get("text") or sl.get("body") or "")
        if heading or body:
            clean_slides.append(
                {
                    "id": str(sl.get("slide_id") or sl.get("id") or f"slide_{len(clean_slides) + 1}"),
                    "heading": heading or f"Act {len(clean_slides) + 1}",
                    "body": body,
                }
            )
    if not clean_slides:
        return None
    return {
        "ending_title": sanitize_prose_for_storybook(tap.get("ending_title") or ""),
        "earned_title": sanitize_prose_for_storybook(tap.get("earned_title") or ""),
        "is_fallen_world": bool(tap.get("is_fallen_world") or str(tap.get("ending_id") or "") == "fallen_world"),
        "slides": clean_slides,
    }


def build_chronicle_payload_from_session(
    session: dict[str, Any],
    character: Optional[dict[str, Any]] = None,
    tapestry: Any = None,
) -> dict[str, Any]:
    """Build a sanitized, stat-leak-free chronicle payload ready for EPUB/Markdown/HTML export."""
    sess = session if isinstance(session, dict) else {}
    scen_key = str(sess.get("scenario") or (character or {}).get("scenario") or "fantasy").strip() or "fantasy"
    scen_display = str(sess.get("scenario_display_name") or get_scenario_display_name(scen_key) or scen_key)

    raw_hist = sess.get("history")
    if raw_hist is None:
        raw_hist = _parse_json_list_or_obj(sess.get("history_json"), [])
    elif isinstance(raw_hist, str):
        raw_hist = _parse_json_list_or_obj(raw_hist, [])
    if not isinstance(raw_hist, list):
        raw_hist = []

    sanitized_history: list[dict[str, Any]] = []
    for entry in raw_hist:
        if isinstance(entry, str):
            clean_txt = sanitize_prose_for_storybook(entry)
            if clean_txt:
                sanitized_history.append(
                    {
                        "type": "scene",
                        "scene_title": "",
                        "narrative": clean_txt,
                    }
                )
            continue
        if not isinstance(entry, dict):
            continue
        if entry.get("is_combat_sim") or entry.get("is_desire_room"):
            continue

        entry_type = str(entry.get("type") or "action").strip().lower()
        outcome_raw = entry.get("outcome")
        outcome_obj = outcome_raw if isinstance(outcome_raw, dict) else (
            {"narrative": outcome_raw} if isinstance(outcome_raw, str) else {}
        )
        scene_title = sanitize_prose_for_storybook(entry.get("scene_title") or outcome_obj.get("scene_title") or "")
        location_label = _clean_location_label(entry.get("location") or entry.get("current_location") or "")
        img_url = _sanitize_local_image_url(entry.get("scene_image_url"))

        if entry_type == "scene":
            body = sanitize_prose_for_storybook(entry.get("next_narrative") or entry.get("narrative") or "")
            sanitized_history.append(
                {
                    "type": "scene",
                    "scene_title": scene_title,
                    "location": location_label,
                    "current_day": entry.get("current_day") or entry.get("day"),
                    "formatted_time": entry.get("formatted_time") or "",
                    "next_narrative": body,
                    "narrative": body,
                    "scene_image_url": img_url,
                }
            )
            continue

        raw_action = entry.get("label") or entry.get("summary") or entry.get("custom_action_text") or entry.get("action_text") or ""
        action_label = sanitize_prose_for_storybook(raw_action).replace("\n", " ").strip()
        actor_name = sanitize_prose_for_storybook(entry.get("actor_name") or entry.get("player_name") or "").strip()

        raw_outcome = (
            entry.get("outcome_narrative")
            or outcome_obj.get("outcome_narrative")
            or ("" if entry.get("next_narrative") else (outcome_obj.get("narrative") or entry.get("narrative") or ""))
        )
        outcome_nar = sanitize_prose_for_storybook(raw_outcome)
        next_nar = sanitize_prose_for_storybook(entry.get("next_narrative") or outcome_obj.get("next_narrative") or "")
        if next_nar == outcome_nar:
            next_nar = ""

        # Explicitly omit raw roll/chance/requirement/check_breakdown/stat integers.
        sanitized_history.append(
            {
                "type": "action",
                "scene_title": scene_title,
                "location": location_label,
                "current_day": entry.get("current_day") or entry.get("day"),
                "formatted_time": entry.get("formatted_time") or "",
                "actor_name": actor_name,
                "label": action_label,
                "outcome_narrative": outcome_nar,
                "next_narrative": next_nar,
                "scene_image_url": img_url,
            }
        )

    try:
        turn_count = int(sess.get("turn_count")) if sess.get("turn_count") is not None else sum(
            1 for h in sanitized_history if h.get("type") != "scene"
        )
    except (TypeError, ValueError):
        turn_count = sum(1 for h in sanitized_history if h.get("type") != "scene")

    try:
        current_day = max(1, int(sess.get("current_day") or 1))
    except (TypeError, ValueError):
        current_day = 1
    try:
        current_minute = int(480 if sess.get("current_minute") is None else sess.get("current_minute")) % 1440
    except (TypeError, ValueError):
        current_minute = 480

    lang_code = str(sess.get("narration_language") or sess.get("language") or "en").strip().lower()[:2]
    if lang_code not in _SUPPORTED_EPUB_LANGS:
        lang_code = "en"

    clean_char: Optional[dict[str, Any]] = None
    if isinstance(character, dict) and character.get("name"):
        clean_char = {
            "name": sanitize_prose_for_storybook(character.get("name")),
            "char_class": sanitize_prose_for_storybook(character.get("char_class") or ""),
            "level": max(1, int(character.get("level") or 1)),
            "race": sanitize_prose_for_storybook(character.get("race") or ""),
        }

    eff_tapestry = _sanitize_tapestry_for_chronicle(
        tapestry if tapestry is not None else sess.get("chronicle_tapestry")
    )

    clean_title = sanitize_prose_for_storybook(
        sess.get("scene_title") or scen_display or "Hikayat Chronicle"
    ) or "Hikayat Chronicle"
    clean_nar = sanitize_prose_for_storybook(sess.get("narrative") or "")
    clean_loc = _clean_location_label(sess.get("current_location") or "")

    extra_raw = sess.get("extra")
    if isinstance(extra_raw, dict):
        extra_map = extra_raw
    else:
        extra_map = _parse_json_list_or_obj(sess.get("extra_json"), {})
    origin_hook = extra_map.get("origin_hook_meta") if isinstance(extra_map, dict) else None
    if origin_hook is None:
        origin_hook = sess.get("origin_hook_meta")
    if not isinstance(origin_hook, dict):
        origin_hook = None

    return {
        "title": scen_display or clean_title,
        "scenario": scen_key,
        "scenario_display_name": scen_display,
        "language": lang_code,
        "current_day": current_day,
        "current_minute": current_minute,
        "formatted_time": _format_clock_24h(current_minute),
        "current_location": clean_loc,
        "turn_count": max(0, turn_count),
        "scene_title": clean_title,
        "narrative": clean_nar,
        "scene_image_url": _sanitize_local_image_url(sess.get("scene_image_url")),
        "character": clean_char,
        "history": sanitized_history,
        "tapestry": eff_tapestry,
        "origin_hook": origin_hook,
    }


def load_session_chronicle_payload(session_id: int, user_id: int) -> dict[str, Any]:
    """Load and sanitize chronicle data for a live session inside ReadUnitOfWork."""
    with db.ReadUnitOfWork():
        sess = db.get_session(int(session_id))
        if not isinstance(sess, dict):
            raise ValueError(f"Adventure session {session_id} not found.")
        char = db.get_character(int(user_id), session_id=int(session_id)) or db.get_character(int(user_id))
        spine = db.get_campaign_spine(int(session_id))
        tap = (spine or {}).get("chronicle_tapestry") or sess.get("chronicle_tapestry")
        return build_chronicle_payload_from_session(sess, character=char, tapestry=tap)


def load_save_slot_chronicle_payload(user_id: int, slot_name: str) -> dict[str, Any]:
    """Load and sanitize chronicle data from a stored adventure save slot inside ReadUnitOfWork."""
    clean_slot = (slot_name or "").strip()
    if not clean_slot:
        raise ValueError("Save slot name is required.")
    with db.ReadUnitOfWork() as conn:
        char = db.get_character(int(user_id))
        if not char:
            raise ValueError("No active character found.")
        row = conn.execute(
            "SELECT snapshot_data, scenario, scene_title FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) = LOWER(?)",
            (int(char["id"]), clean_slot),
        ).fetchone()
        if not row:
            raise ValueError(f"Save slot '{clean_slot}' not found.")
        snap = json.loads(row["snapshot_data"])
        sess = dict(snap.get("session") or {}) if isinstance(snap, dict) else {}
        if row["scenario"] and not sess.get("scenario"):
            sess["scenario"] = row["scenario"]
        if row["scene_title"] and not sess.get("scene_title"):
            sess["scene_title"] = row["scene_title"]
        child_tables = (snap.get("child_tables") or {}) if isinstance(snap, dict) else {}
        spines = child_tables.get("campaign_spines") if isinstance(child_tables, dict) else None
        tap = None
        if isinstance(spines, list) and spines:
            last_spine = spines[-1]
            if isinstance(last_spine, dict):
                tap = last_spine.get("chronicle_tapestry_json") or last_spine.get("chronicle_tapestry")
        return build_chronicle_payload_from_session(sess, character=char, tapestry=tap)


def _group_chronicle_chapters(chronicle: dict[str, Any]) -> list[dict[str, Any]]:
    history = chronicle.get("history") if isinstance(chronicle.get("history"), list) else []
    chapters: list[dict[str, Any]] = []
    last_scene_title = ""

    def _ensure_chapter(title_text: str, subline: str = "", image_url: Optional[str] = None) -> dict[str, Any]:
        nonlocal last_scene_title
        if not chapters or (title_text and title_text != last_scene_title):
            if title_text:
                last_scene_title = title_text
            chap = {
                "title": title_text,
                "subline": subline,
                "image_urls": [image_url] if image_url else [],
                "blocks": [],
            }
            chapters.append(chap)
            return chap
        chap = chapters[-1]
        if image_url and image_url not in chap["image_urls"]:
            chap["image_urls"].append(image_url)
        return chap

    for entry in history:
        if not isinstance(entry, dict):
            continue
        if entry.get("is_combat_sim") or entry.get("is_desire_room"):
            continue
        s_title = str(entry.get("scene_title") or "").strip()
        sub_parts: list[str] = []
        if entry.get("current_day"):
            sub_parts.append(f"Day {entry['current_day']}")
        if entry.get("formatted_time"):
            sub_parts.append(str(entry["formatted_time"]))
        if entry.get("location"):
            sub_parts.append(str(entry["location"]))
        subline = " · ".join(sub_parts)
        img_url = _sanitize_local_image_url(entry.get("scene_image_url"))
        chap = _ensure_chapter(s_title, subline=subline, image_url=img_url)

        if entry.get("label"):
            prefix = f"{entry['actor_name']} — " if entry.get("actor_name") else ""
            chap["blocks"].append({"kind": "action", "text": f"{prefix}{entry['label']}"})
        if entry.get("outcome_narrative"):
            for para in str(entry["outcome_narrative"]).split("\n\n"):
                p_clean = para.strip()
                if p_clean:
                    chap["blocks"].append({"kind": "prose", "text": p_clean})
        if entry.get("next_narrative"):
            for para in str(entry["next_narrative"]).split("\n\n"):
                p_clean = para.strip()
                if p_clean:
                    chap["blocks"].append({"kind": "prose", "text": p_clean})

    cur_nar = str(chronicle.get("narrative") or "").strip()
    if cur_nar:
        last_hist = history[-1] if history and isinstance(history[-1], dict) else None
        last_next = str((last_hist or {}).get("next_narrative") or (last_hist or {}).get("narrative") or "").strip()
        last_out = str((last_hist or {}).get("outcome_narrative") or "").strip()
        if cur_nar != last_next and cur_nar != last_out:
            cur_sub_parts = [
                f"Day {chronicle.get('current_day') or 1}",
                str(chronicle.get("formatted_time") or "08:00"),
            ]
            if chronicle.get("current_location"):
                cur_sub_parts.append(str(chronicle["current_location"]))
            chap = _ensure_chapter(
                str(chronicle.get("scene_title") or ""),
                subline=" · ".join(cur_sub_parts),
                image_url=_sanitize_local_image_url(chronicle.get("scene_image_url")),
            )
            for para in cur_nar.split("\n\n"):
                p_clean = para.strip()
                if p_clean:
                    chap["blocks"].append({"kind": "prose", "text": p_clean})
    elif chronicle.get("scene_image_url") and chapters:
        active_img = _sanitize_local_image_url(chronicle.get("scene_image_url"))
        if active_img and active_img not in chapters[-1]["image_urls"]:
            chapters[-1]["image_urls"].append(active_img)

    return chapters


def build_storybook_filename(chronicle: dict[str, Any], ext: str = ".epub") -> str:
    """Build a safe ASCII filename slug for HTTP Content-Disposition downloads."""
    raw = str(
        chronicle.get("scene_title")
        or chronicle.get("scenario_display_name")
        or chronicle.get("title")
        or "hikayat-chronicle"
    ).lower()
    slug = _SAFE_SLUG_RE.sub("-", raw).strip("-")[:56] or "hikayat-chronicle"
    day_val = chronicle.get("current_day")
    day_suffix = f"-day-{int(day_val)}" if isinstance(day_val, int) and day_val > 0 else ""
    clean_ext = ext if str(ext).startswith(".") else f".{ext}"
    return f"{slug}{day_suffix}{clean_ext}"


_EPUB_CSS = """\
body {
  font-family: Georgia, "Times New Roman", serif;
  line-height: 1.65;
  color: #1f1a14;
  margin: 1.2em;
}
h1, h2, h3 {
  font-family: Georgia, serif;
  color: #3d280f;
  line-height: 1.25;
}
h1.book-title {
  font-size: 1.8em;
  margin-bottom: 0.25em;
  border-bottom: 2px solid #b88b4a;
  padding-bottom: 0.35em;
}
.meta-list {
  list-style: none;
  padding: 0;
  margin: 1em 0;
  color: #4f4335;
  font-size: 0.95em;
}
.meta-list li {
  margin: 0.35em 0;
}
p.chapter-sub {
  font-style: italic;
  color: #6b5a45;
  font-size: 0.9em;
  margin-top: -0.4em;
  margin-bottom: 1.2em;
}
blockquote.action-callout {
  border-left: 3px solid #b88b4a;
  margin: 1em 0;
  padding: 0.35em 0.85em;
  color: #46331b;
  background-color: #f7f2e8;
  font-style: italic;
}
figure.scene-art {
  margin: 1.1em 0;
  text-align: center;
  page-break-inside: avoid;
}
figure.scene-art img {
  max-width: 100%;
  height: auto;
  border-radius: 4px;
}
section.tapestry-slide {
  margin: 1em 0;
  padding: 0.75em 1em;
  border: 1px solid #d9ccb4;
  border-radius: 6px;
}
p.narrative {
  margin: 0.75em 0;
  text-align: justify;
}
"""


def _wrap_xhtml(title: str, lang: str, body_html: str) -> str:
    esc_title = _xml_escape(title, quote=True)
    esc_lang = _xml_escape(lang or "en", quote=True)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE html>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{esc_lang}" lang="{esc_lang}">\n'
        "<head>\n"
        '  <meta charset="UTF-8" />\n'
        f"  <title>{esc_title}</title>\n"
        '  <link rel="stylesheet" type="text/css" href="style.css" />\n'
        "</head>\n"
        "<body>\n"
        f"{body_html}\n"
        "</body>\n"
        "</html>\n"
    )


def build_epub_bytes(
    chronicle: dict[str, Any],
    *,
    include_images: bool = True,
    images_dir: Path | str | None = None,
) -> bytes:
    """Build a valid zero-dependency EPUB3 archive in memory from a sanitized chronicle payload."""
    lang = str(chronicle.get("language") or "en").strip().lower()[:2]
    if lang not in _SUPPORTED_EPUB_LANGS:
        lang = "en"
    book_title = str(chronicle.get("scenario_display_name") or chronicle.get("title") or "Hikayat Chronicle").strip()
    img_root = Path(images_dir) if images_dir is not None else Path(config.GENERATED_IMAGES_DIR)

    chapters = _group_chronicle_chapters(chronicle)
    tapestry = chronicle.get("tapestry") if isinstance(chronicle.get("tapestry"), dict) else None

    embedded_images: dict[str, tuple[str, str, bytes, str]] = {}
    if include_images:
        img_counter = 0
        for chap in chapters:
            for url in chap.get("image_urls") or []:
                if not url or url in embedded_images:
                    continue
                resolved = _resolve_safe_image_path(url, img_root)
                if resolved is None:
                    continue
                loaded = _load_and_optimize_image(resolved)
                if loaded is None:
                    continue
                raw_bytes, mime_type, ext = loaded
                img_counter += 1
                href = f"images/img_{img_counter:03d}{ext}"
                embedded_images[url] = (f"img_{img_counter:03d}", href, raw_bytes, mime_type)

    # 1. Title page XHTML
    char = chronicle.get("character") if isinstance(chronicle.get("character"), dict) else None
    meta_items: list[str] = []
    if char and char.get("name"):
        details = [f"Lv.{char['level']}" if char.get("level") else "", str(char.get("char_class") or "")]
        detail_str = " ".join(d for d in details if d).strip()
        hero_line = f"{char['name']} ({detail_str})" if detail_str else char["name"]
        meta_items.append(f"<li><strong>Hero:</strong> {_xml_escape(hero_line)}</li>")
    if chronicle.get("current_location"):
        meta_items.append(f"<li><strong>Location:</strong> {_xml_escape(str(chronicle['current_location']))}</li>")
    meta_items.append(
        f"<li><strong>Timeline:</strong> Day {int(chronicle.get('current_day') or 1)} · {_xml_escape(str(chronicle.get('formatted_time') or '08:00'))}</li>"
    )
    meta_items.append(f"<li><strong>Turns:</strong> {int(chronicle.get('turn_count') or 0)}</li>")
    exported_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    meta_items.append(f"<li><strong>Exported:</strong> {exported_date}</li>")

    title_body = (
        f'<h1 class="book-title">{_xml_escape(book_title)}</h1>\n'
        f'<p class="chapter-sub">{_xml_escape(str(chronicle.get("scene_title") or ""))}</p>\n'
        f'<ul class="meta-list">{"".join(meta_items)}</ul>'
    )
    title_xhtml = _wrap_xhtml(book_title, lang, title_body)

    # 2. Chapter XHTML pages
    chapter_files: list[tuple[str, str, str, str]] = [("title", "title.xhtml", "Title Page", title_xhtml)]
    for idx, chap in enumerate(chapters, start=1):
        chap_id = f"ch{idx:03d}"
        chap_href = f"{chap_id}.xhtml"
        chap_heading = f"Chapter {idx}: {chap['title']}" if chap.get("title") else f"Chapter {idx}"
        parts: list[str] = [f"<h2>{_xml_escape(chap_heading)}</h2>"]
        if chap.get("subline"):
            parts.append(f'<p class="chapter-sub">{_xml_escape(str(chap["subline"]))}</p>')
        if include_images:
            for img_url in chap.get("image_urls") or []:
                if img_url in embedded_images:
                    _, img_href, _, _ = embedded_images[img_url]
                    parts.append(
                        f'<figure class="scene-art"><img src="{_xml_escape(img_href, quote=True)}" alt="{_xml_escape(chap_heading, quote=True)}" /></figure>'
                    )
        for blk in chap.get("blocks") or []:
            txt = str(blk.get("text") or "").strip()
            if not txt:
                continue
            if blk.get("kind") == "action":
                parts.append(f'<blockquote class="action-callout"><strong>Action:</strong> {_xml_escape(txt)}</blockquote>')
            else:
                parts.append(f'<p class="narrative">{_xml_escape(txt)}</p>')
        if len(parts) == 1:
            parts.append('<p class="narrative"><em>No chronicle prose recorded in this scene yet.</em></p>')
        chapter_files.append((chap_id, chap_href, chap_heading, _wrap_xhtml(chap_heading, lang, "\n".join(parts))))

    if len(chapter_files) == 1:
        empty_html = _wrap_xhtml("Chronicle", lang, '<h2>Chronicle</h2>\n<p class="narrative"><em>No chronicle entries recorded yet.</em></p>')
        chapter_files.append(("ch001", "ch001.xhtml", "Chronicle", empty_html))

    # 3. Optional Chronicle Tapestry Epilogue chapter
    if tapestry and isinstance(tapestry.get("slides"), list) and tapestry["slides"]:
        tap_title = str(tapestry.get("ending_title") or "Chronicle Tapestry").strip() or "Chronicle Tapestry"
        tap_parts: list[str] = [f"<h2>{_xml_escape(tap_title)}</h2>"]
        if tapestry.get("earned_title"):
            tap_parts.append(f'<p class="chapter-sub">Epithet: {_xml_escape(str(tapestry["earned_title"]))}</p>')
        for sl in tapestry["slides"]:
            sl_h = str(sl.get("heading") or "Act").strip()
            sl_b = str(sl.get("body") or "").strip()
            tap_parts.append(
                f'<section class="tapestry-slide"><h3>{_xml_escape(sl_h)}</h3><p class="narrative">{_xml_escape(sl_b)}</p></section>'
            )
        chapter_files.append(("tapestry", "tapestry.xhtml", tap_title, _wrap_xhtml(tap_title, lang, "\n".join(tap_parts))))

    # 4. Navigation XHTML (EPUB3)
    nav_links = "\n".join(
        f'      <li><a href="{_xml_escape(href, quote=True)}">{_xml_escape(label)}</a></li>'
        for _, href, label, _ in chapter_files
    )
    nav_xhtml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE html>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{_xml_escape(lang, quote=True)}" lang="{_xml_escape(lang, quote=True)}">\n'
        "<head>\n"
        '  <meta charset="UTF-8" />\n'
        f"  <title>{_xml_escape(book_title)} — Contents</title>\n"
        '  <link rel="stylesheet" type="text/css" href="style.css" />\n'
        "</head>\n"
        "<body>\n"
        '  <nav epub:type="toc" id="toc">\n'
        "    <h1>Contents</h1>\n"
        "    <ol>\n"
        f"{nav_links}\n"
        "    </ol>\n"
        "  </nav>\n"
        "</body>\n"
        "</html>\n"
    )

    # 5. OPF Package Document
    modified_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    book_uuid = str(uuid.uuid4())
    manifest_items = [
        '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav" />',
        '    <item id="css" href="style.css" media-type="text/css" />',
    ]
    spine_items: list[str] = []
    for cid, chref, _, _ in chapter_files:
        manifest_items.append(
            f'    <item id="{_xml_escape(cid, quote=True)}" href="{_xml_escape(chref, quote=True)}" media-type="application/xhtml+xml" />'
        )
        spine_items.append(f'    <itemref idref="{_xml_escape(cid, quote=True)}" />')
    for img_id, img_href, _, img_mime in embedded_images.values():
        manifest_items.append(
            f'    <item id="{_xml_escape(img_id, quote=True)}" href="{_xml_escape(img_href, quote=True)}" media-type="{_xml_escape(img_mime, quote=True)}" />'
        )

    content_opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="pub-id">\n'
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'    <dc:identifier id="pub-id">urn:uuid:{book_uuid}</dc:identifier>\n'
        f"    <dc:title>{_xml_escape(book_title)}</dc:title>\n"
        f"    <dc:language>{_xml_escape(lang)}</dc:language>\n"
        "    <dc:creator>Hikayat</dc:creator>\n"
        f'    <meta property="dcterms:modified">{modified_iso}</meta>\n'
        "  </metadata>\n"
        "  <manifest>\n"
        + "\n".join(manifest_items)
        + "\n  </manifest>\n"
        "  <spine>\n"
        + "\n".join(spine_items)
        + "\n  </spine>\n"
        "</package>\n"
    )

    container_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        "  <rootfiles>\n"
        '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml" />\n'
        "  </rootfiles>\n"
        "</container>\n"
    )

    out_buf = io.BytesIO()
    with zipfile.ZipFile(out_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # EPUB3 spec requires `mimetype` as first uncompressed entry.
        zf.writestr("mimetype", b"application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", container_xml.encode("utf-8"))
        zf.writestr("OEBPS/style.css", _EPUB_CSS.encode("utf-8"))
        zf.writestr("OEBPS/nav.xhtml", nav_xhtml.encode("utf-8"))
        zf.writestr("OEBPS/content.opf", content_opf.encode("utf-8"))
        for _, chref, _, cxhtml in chapter_files:
            zf.writestr(f"OEBPS/{chref}", cxhtml.encode("utf-8"))
        for _, img_href, raw_bytes, _ in embedded_images.values():
            zf.writestr(f"OEBPS/{img_href}", raw_bytes)

    return out_buf.getvalue()
