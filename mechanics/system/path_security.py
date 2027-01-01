"""Layer-2 centralized path containment and filename sanitization helpers (CWE-22).

Enforces root-directory containment via ``Path.resolve().is_relative_to()``, rejects
null bytes, traversal segments, absolute/drive-letter inputs, dotfiles (optional),
symlink escapes, and Windows reserved device names. Pure Layer 2: stdlib only.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any, Collection

WINDOWS_RESERVED_NAMES: frozenset[str] = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_UNSAFE_COMPONENT_CHARS_RE = re.compile(r"[^A-Za-z0-9._-]+")


class PathSecurityError(ValueError):
    """Raised when a path or filename component violates containment invariants."""


def _is_windows_reserved(segment: str) -> bool:
    stem = segment.split(".", 1)[0].strip().upper()
    return stem in WINDOWS_RESERVED_NAMES


def sanitize_filename_component(
    raw: Any,
    *,
    default: str = "file",
    max_length: int = 80,
) -> str:
    """Sanitize a single untrusted filename component into a portable, safe token."""
    text = str(raw if raw is not None else "").replace("\x00", "")
    text = text.replace("\\", "_").replace("/", "_")
    text = _UNSAFE_COMPONENT_CHARS_RE.sub("_", text)
    text = text.strip(" ._")
    if not text or text in (".", ".."):
        text = default
    if _is_windows_reserved(text):
        text = f"_{text}"
    limit = max(1, int(max_length))
    if len(text) > limit:
        text = text[:limit].rstrip(" ._") or default
        if _is_windows_reserved(text):
            text = f"_{text}"[:limit]
    return text


def _validate_part(
    raw_part: str | Path,
    *,
    allow_dotfiles: bool,
    single_segment_only: bool,
) -> list[str]:
    text = str(raw_part if raw_part is not None else "")
    if not text or "\x00" in text:
        raise PathSecurityError("Path component is empty or contains null byte.")
    if _WINDOWS_DRIVE_RE.match(text) or text.startswith(("\\\\", "//", "/")):
        raise PathSecurityError("Absolute or drive-prefixed paths are not allowed.")
    if os.path.isabs(text):
        raise PathSecurityError("Absolute paths are not allowed.")
    if single_segment_only and ("/" in text or "\\" in text):
        raise PathSecurityError("Expected a single filename segment without separators.")

    norm = text.replace("\\", "/")
    segments: list[str] = []
    for seg in norm.split("/"):
        if not seg or seg == ".":
            continue
        if seg == "..":
            raise PathSecurityError("Parent directory traversal ('..') is not allowed.")
        if _WINDOWS_DRIVE_RE.match(seg):
            raise PathSecurityError("Drive-prefixed path segment is not allowed.")
        if not allow_dotfiles and seg.startswith("."):
            raise PathSecurityError("Dotfile path segments are not allowed.")
        if _is_windows_reserved(seg):
            raise PathSecurityError(f"Reserved device name segment is not allowed: {seg!r}")
        segments.append(seg)
    if not segments:
        raise PathSecurityError("Path resolved to no safe relative segments.")
    return segments


def resolve_within_dir(
    base_dir: str | Path,
    *parts: str | Path,
    must_exist: bool = False,
    allow_dir: bool = False,
    allow_dotfiles: bool = False,
    allowed_extensions: Collection[str] | None = None,
    single_segment_only: bool = False,
) -> Path:
    """Resolve ``parts`` strictly inside ``base_dir`` and reject escapes or unsafe names."""
    if not parts:
        raise PathSecurityError("At least one relative path component is required.")

    safe_segments: list[str] = []
    for part in parts:
        safe_segments.extend(
            _validate_part(
                part,
                allow_dotfiles=allow_dotfiles,
                single_segment_only=single_segment_only,
            )
        )

    try:
        root = Path(base_dir).resolve()
        candidate = root.joinpath(*safe_segments).resolve()
    except (OSError, RuntimeError) as exc:
        raise PathSecurityError(f"Failed to resolve path safely: {exc}") from exc

    if not candidate.is_relative_to(root):
        raise PathSecurityError("Resolved path escapes the allowed base directory.")
    if not allow_dir and candidate == root:
        raise PathSecurityError("Resolved path must refer to a child entry inside base directory.")

    if allowed_extensions is not None:
        norm_exts = {
            ext.lower() if ext.startswith(".") else f".{ext.lower()}"
            for ext in allowed_extensions
            if str(ext).strip()
        }
        if candidate.suffix.lower() not in norm_exts:
            raise PathSecurityError(f"File extension is not permitted: {candidate.suffix!r}")

    if must_exist:
        if allow_dir:
            if not candidate.exists():
                raise PathSecurityError("Resolved path does not exist.")
        elif not candidate.is_file():
            raise PathSecurityError("Resolved path is not an existing file.")
    elif not allow_dir and candidate.exists() and candidate.is_dir():
        raise PathSecurityError("Resolved path unexpectedly refers to a directory.")

    return candidate


def is_within_dir(base_dir: str | Path, candidate: str | Path) -> bool:
    """Return True if ``candidate`` resolves inside ``base_dir`` without raising."""
    try:
        root = Path(base_dir).resolve()
        target = Path(candidate).resolve()
        return target.is_relative_to(root)
    except (OSError, ValueError, RuntimeError):
        return False


__all__ = [
    "PathSecurityError",
    "WINDOWS_RESERVED_NAMES",
    "is_within_dir",
    "resolve_within_dir",
    "sanitize_filename_component",
]
