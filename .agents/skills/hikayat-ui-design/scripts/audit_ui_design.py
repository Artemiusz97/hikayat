#!/usr/bin/env python3
"""Read-only AST/regex hygiene auditor for Hikayat React UI design rules.

Checks `web/src/**/*.{js,jsx}` (without mutating files or running Node) for:
  - `low-contrast-text`: text-gray/slate/zinc/neutral/stone-500/600 or text-white/10..50
  - `micro-font`: font sizes below 11px (e.g., text-[10px], text-[10.5px], text-[9px])
  - `nested-backdrop-blur`: raw Tailwind `backdrop-blur*` classes in JSX (prefer `.hk-acrylic*`)
  - `hardcoded-hex-color`: `bg-[#...]`, `text-[#...]`, or `border-[#...]` bypassing OKLCH themes
  - `pct-max-h-on-flex-initial`: percentage `max-h-[..%]` paired with `flex-initial` (premature scrollbars)

Optionally (`--check-locales`) scans `web/src/locales/en.json` for wordy UI copy (>24 words)
or leaked internal engine jargon inside non-debug keys.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[4]

LINE_COMMENT_RE = re.compile(r"//[^\n]*")
BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)

JSX_RULES: Tuple[Tuple[str, re.Pattern[str], str], ...] = (
    (
        "low-contrast-text",
        re.compile(r"\btext-(?:(?:gray|slate|zinc|neutral|stone)-[56]00|white/[1-5]0)\b"),
        "Use text-gray-100..300 for readable text on frosted glass (text-gray-400 icons/placeholders only).",
    ),
    (
        "micro-font",
        re.compile(r"\btext-\[(?:[1-9]|10)(?:\.\d+)?px\]"),
        "Minimum readable text is text-xs (12px); text-[11px] strictly for compact badges.",
    ),
    (
        "nested-backdrop-blur",
        re.compile(r"(?<![A-Za-z0-9_-])backdrop-blur(?:-[a-z0-9]+)?\b"),
        "Avoid raw backdrop-blur-* in JSX; put .hk-acrylic* / .hk-modal-backdrop on the outer shell only.",
    ),
    (
        "hardcoded-hex-color",
        re.compile(r"\b(?:bg|text|border)-\[#[0-9a-fA-F]{3,8}\]"),
        "Avoid hardcoded hex colors; use OKLCH theme tokens so dark/light schemes stay accurate.",
    ),
    (
        "pct-max-h-on-flex-initial",
        re.compile(
            r"(?<![A-Za-z0-9_-])flex-initial(?![A-Za-z0-9_-])[^\n\"']*(?<![A-Za-z0-9_-])max-h-\[\d+%\](?![A-Za-z0-9_-])"
            r"|(?<![A-Za-z0-9_-])max-h-\[\d+%\](?![A-Za-z0-9_-])[^\n\"']*(?<![A-Za-z0-9_-])flex-initial(?![A-Za-z0-9_-])"
        ),
        "Avoid percentage max-h-[..%] on flex-initial panels; use flex-1 min-h-0 on the parent group and flex-initial min-h-0 on stacked cards so they shrink tightly without premature scrollbars.",
    ),
)

JARGON_RE = re.compile(
    r"\b(?:schema_version|fog-of-war|model\s+1|rollback|endpoint|payload|json_repair)\b",
    re.IGNORECASE,
)
DEBUG_KEY_RE = re.compile(r"(?:^|[._])debug(?:[._]|$)", re.IGNORECASE)
MAX_LOCALE_WORDS = 24


def _strip_js_comments(source: str) -> str:
    """Replace comments with equivalent whitespace/newlines so line numbers stay accurate."""
    def _blank(match: re.Match[str]) -> str:
        return "".join("\n" if ch == "\n" else " " for ch in match.group(0))

    no_block = BLOCK_COMMENT_RE.sub(_blank, source)
    return LINE_COMMENT_RE.sub(_blank, no_block)


def _iter_locale_strings(node: Any, prefix: str = "") -> Iterable[Tuple[str, str]]:
    if isinstance(node, dict):
        for key, value in node.items():
            next_prefix = f"{prefix}.{key}" if prefix else str(key)
            yield from _iter_locale_strings(value, next_prefix)
    elif isinstance(node, str):
        yield prefix, node


def _changed_web_files() -> List[Path]:
    proc = subprocess.run(
        ["git", "status", "--porcelain", "--", "web/src"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []
    files: List[Path] = []
    for line in proc.stdout.splitlines():
        if len(line) < 4:
            continue
        rel = line[3:].strip()
        if " -> " in rel:
            rel = rel.split(" -> ", 1)[1].strip()
        path = (REPO_ROOT / rel).resolve()
        if path.is_file() and path.suffix in {".js", ".jsx"}:
            files.append(path)
    return sorted(set(files))


def _resolve_target_files(target_rel: str, changed_only: bool) -> List[Path]:
    if changed_only:
        return _changed_web_files()
    target = (REPO_ROOT / target_rel).resolve()
    if not target.exists():
        raise FileNotFoundError(f"Path not found: {target_rel}")
    if target.is_file():
        return [target] if target.suffix in {".js", ".jsx"} else []
    return sorted(
        p for p in target.rglob("*") if p.is_file() and p.suffix in {".js", ".jsx"}
    )


def _scan_jsx_file(path: Path) -> List[Dict[str, Any]]:
    rel = path.relative_to(REPO_ROOT).as_posix()
    raw = path.read_text(encoding="utf-8", errors="ignore")
    cleaned = _strip_js_comments(raw)
    findings: List[Dict[str, Any]] = []
    for lineno, line in enumerate(cleaned.splitlines(), start=1):
        for rule_id, pattern, message in JSX_RULES:
            for match in pattern.finditer(line):
                findings.append(
                    {
                        "file": rel,
                        "line": lineno,
                        "rule": rule_id,
                        "token": match.group(0),
                        "message": message,
                    }
                )
    return findings


def _scan_en_locale() -> List[Dict[str, Any]]:
    locale_path = REPO_ROOT / "web" / "src" / "locales" / "en.json"
    if not locale_path.is_file():
        return []
    data = json.loads(locale_path.read_text(encoding="utf-8", errors="ignore"))
    findings: List[Dict[str, Any]] = []
    for key, text in _iter_locale_strings(data):
        if DEBUG_KEY_RE.search(key):
            continue
        words = text.split()
        if len(words) > MAX_LOCALE_WORDS and any(
            hint in key.lower() for hint in ("subtitle", "hint", "help", "desc", "tooltip", "label", "banner")
        ):
            findings.append(
                {
                    "file": "web/src/locales/en.json",
                    "line": 0,
                    "rule": "wordy-ui-copy",
                    "token": f"{key} ({len(words)} words)",
                    "message": "Keep UI copy concise; move long rules/explanations into optional popovers.",
                }
            )
        jargon_match = JARGON_RE.search(text)
        if jargon_match:
            findings.append(
                {
                    "file": "web/src/locales/en.json",
                    "line": 0,
                    "rule": "internal-jargon",
                    "token": f"{key}: {jargon_match.group(0)}",
                    "message": "Use player-facing RPG language rather than internal engine jargon.",
                }
            )
    return findings


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Hikayat web/src/ JSX and locale copy for UI design hygiene."
    )
    parser.add_argument(
        "--path",
        default="web/src",
        help="File or directory relative to repo root to scan (default: web/src).",
    )
    parser.add_argument(
        "--changed",
        action="store_true",
        help="Scan only git-modified/untracked files under web/src.",
    )
    parser.add_argument(
        "--check-locales",
        action="store_true",
        help="Also scan web/src/locales/en.json for wordy helper copy and internal jargon.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero (1) when any finding is reported.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON output.",
    )
    args = parser.parse_args(argv)

    files = _resolve_target_files(args.path, args.changed)
    findings: List[Dict[str, Any]] = []
    for path in files:
        findings.extend(_scan_jsx_file(path))
    if args.check_locales:
        findings.extend(_scan_en_locale())

    by_rule = dict(sorted(Counter(item["rule"] for item in findings).items()))
    payload: Dict[str, Any] = {
        "ok": len(findings) == 0,
        "files_scanned": len(files),
        "finding_count": len(findings),
        "by_rule": by_rule,
        "findings": findings,
    }

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"audit_ui_design: scanned {len(files)} file(s), "
            f"{len(findings)} finding(s) {by_rule}"
        )
        for item in findings[:40]:
            loc = f"{item['file']}:{item['line']}" if item["line"] else item["file"]
            print(f"  [{item['rule']}] {loc} -> {item['token']}")
        if len(findings) > 40:
            print(f"  ... ({len(findings) - 40} more; pass --json for full list)")

    return 1 if (args.strict and findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
