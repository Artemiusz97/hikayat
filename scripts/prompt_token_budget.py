#!/usr/bin/env python3
"""Read-only prompt zone token-budget diagnostic CLI for Hikayat.

Measures exact character counts and estimated token shares across Z0a, Z0b,
Z1 sub-blocks, and representative Z1b/Z2/Z3 slices purely in memory without
opening SQLite or making outbound network requests.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import game_engine
import llm_client
from game_engine.prompts import prompt_layout

DEFAULT_COMPARE_SCENARIOS: tuple[str, ...] = (
    "fantasy",
    "cyberpunk",
    "high_school_drama",
    "anomalous_incursions",
    "nsfw_furry_high_school_drama",
)

_SAMPLE_Z1B = (
    "KNOWN WORLD - CANON (stable reference: established places, factions & canon rules):\n"
    "Places: Iron Harbor (Central Quay, Lantern Row, Harbor Gatehouse), Salt Market.\n"
    "Factions: Dockmasters Guild (neutral), Night Watch (lawful)."
)
_SAMPLE_Z2 = (
    "PROTAGONIST CHARACTER SHEET:\n"
    "Name: Eldon | Class: Scout | Gear: Iron Shortsword, Oilskin Cloak.\n"
    "PRESENT CHARACTERS IN IMMEDIATE SCENE:\n"
    "Bram Holloway (dock watchman, gruff, observant).\n"
    "TIME: Day 3, 21:15 (Rainy Autumn)."
)
_SAMPLE_Z3 = (
    "ACTIVE QUESTS:\n"
    "- Inspect the forged berth transfer ledger.\n"
    "RECENT HISTORY:\n"
    "- Turn 2: You slipped past the brazier toward the gatehouse.\n"
    "[PRE-TURN CHECK]: Perception check succeeded (Pyrrhic cost: witness noticed your shadow).\n"
    "<player_action>Flip the ledger open under the lantern.</player_action>"
)


def estimate_tokens(text: str, lang: str = "en") -> int:
    """Estimate token count deterministically from character mix."""
    if not text:
        return 0
    cjk_chars = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other_chars = len(text) - cjk_chars
    ratio = 3.4 if lang in ("pl", "ms", "de") else 4.0
    return int(math.ceil(cjk_chars * 1.15 + other_chars / ratio))


def measure_prompt_budget(
    scenario: str,
    *,
    lang: str = "en",
    mode: prompt_layout.Mode = "narrative",
    kind: prompt_layout.Kind = "turn",
    style: str = "normal",
    pacing: str = "adaptive",
    dialogue_mode: str = "natural",
) -> dict[str, Any]:
    """Build in-memory prompt blocks and return char/token breakdown."""
    session = {
        "scenario": scenario,
        "narration_language": lang,
        "language": lang,
        "verbosity": style,
        "narrative_pacing": pacing,
        "dialogue_mode": dialogue_mode,
    }
    z0_full = prompt_layout.build_static_core(mode, kind)
    z0a = llm_client.GM_SHARED_RULES
    z0b = z0_full[len(z0a) :].lstrip() if z0_full.startswith(z0a) else z0_full

    z1_scenario = game_engine._scenario_block(session) or ""
    z1_style = game_engine._style_block(session, kind=kind) or ""
    z1_genre = prompt_layout.build_scenario_genre_zone_rules(session, kind=kind) or ""
    z1_anomalous = prompt_layout.build_anomalous_resonance_directive(session) or ""
    z1_lang = prompt_layout.build_language_directive(session, kind=kind) or ""

    blocks: list[tuple[str, str]] = [
        ("Z0a: GM_SHARED_RULES", z0a),
        ("Z0b: mode/output/schema", z0b),
        ("Z1: scenario", z1_scenario),
        ("Z1: style_contract", z1_style),
        ("Z1: genre_zone_rules", z1_genre),
        ("Z1: anomalous_resonance", z1_anomalous),
        ("Z1: language_directive", z1_lang),
        ("Z1b: canon (sample)", _SAMPLE_Z1B),
        ("Z2: sheet/scene/clock (sample)", _SAMPLE_Z2),
        ("Z3: turn/history (sample)", _SAMPLE_Z3),
    ]

    total_chars = sum(len(txt) for _, txt in blocks)
    total_tokens = sum(estimate_tokens(txt, lang=lang) for _, txt in blocks)
    rows: list[dict[str, Any]] = []
    for name, txt in blocks:
        chars = len(txt)
        tokens = estimate_tokens(txt, lang=lang)
        share_pct = round((tokens / total_tokens) * 100.0, 1) if total_tokens > 0 else 0.0
        rows.append(
            {
                "block": name,
                "chars": chars,
                "est_tokens": tokens,
                "share_pct": share_pct,
            }
        )

    static_tokens = sum(
        row["est_tokens"] for row in rows if row["block"].startswith(("Z0", "Z1:"))
    )
    return {
        "scenario": scenario,
        "lang": lang,
        "mode": mode,
        "kind": kind,
        "total_chars": total_chars,
        "total_est_tokens": total_tokens,
        "static_prefix_est_tokens": static_tokens,
        "blocks": rows,
    }


def _print_report(report: dict[str, Any]) -> None:
    print(
        f"\n=== Prompt Token Budget: scenario={report['scenario']} "
        f"lang={report['lang']} mode={report['mode']} kind={report['kind']} ==="
    )
    print(f"{'Block':<32} {'Chars':>8} {'Est.Tok':>8} {'Share':>7}")
    print("-" * 59)
    for row in report["blocks"]:
        print(
            f"{row['block']:<32} {row['chars']:>8} {row['est_tokens']:>8} {row['share_pct']:>6.1f}%"
        )
    print("-" * 59)
    print(
        f"{'TOTAL':<32} {report['total_chars']:>8} {report['total_est_tokens']:>8} {'100.0%':>7}"
    )
    print(f"Static cacheable prefix (Z0+Z1): ~{report['static_prefix_est_tokens']} tokens")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Hikayat prompt token budgets in memory.")
    parser.add_argument("--scenario", default="fantasy", help="Scenario key to inspect.")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Compare representative scenarios (fantasy, cyberpunk, high_school_drama, anomalous_incursions, nsfw_furry_high_school_drama).",
    )
    parser.add_argument("--lang", default="en", choices=("en", "pl", "ms", "de", "zh"))
    parser.add_argument("--mode", default="narrative", choices=("narrative", "combat"))
    parser.add_argument("--kind", default="turn", choices=("turn", "opening"))
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    scenarios = list(DEFAULT_COMPARE_SCENARIOS) if args.all else [args.scenario]
    reports = [
        measure_prompt_budget(s, lang=args.lang, mode=args.mode, kind=args.kind)
        for s in scenarios
    ]
    if args.json:
        print(json.dumps(reports if args.all else reports[0], indent=2))
    else:
        for rep in reports:
            _print_report(rep)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
