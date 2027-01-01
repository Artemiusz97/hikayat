"""On-demand deterministic behavioral readiness probes for configured LLM routes."""
from __future__ import annotations

import asyncio
import re
import time
from typing import Any

from pydantic import BaseModel, ConfigDict

from config import LLM_MODEL, LLM_UTILITY_MODEL, NSFW_LLM_MODEL, NSFW_LLM_UTILITY_MODEL
from models.llm_schemas import DeterministicTurnNarration
from .capabilities import is_nsfw_configured
from .parsing import _is_refusal_or_junk_prose
from .state import get_llm_telemetry
from .transport_batch import call_llm_json, call_llm_narrator

SUPPORTED_PROBE_LANGS: tuple[str, ...] = ("en", "pl", "ms", "de", "zh")
_PROBE_TOTAL_BUDGET_S = 95.0


class _UtilityProbeSchema(BaseModel):
    """Strict probe schema without permissive defaults so unrelated JSON fails readiness."""

    model_config = ConfigDict(extra="allow")

    stat: str | None = None
    intent: str | None = None
    requirement: int | float | str | None = None
    sub_intent: str | None = None
    target_npc: str | None = None

_STAT_LEAK_RE = re.compile(
    r"\b(?:HP|MP|DC)\s*[:=]?\s*\d+|\b\d+\s*%|\[\w+_JSON\]",
    re.IGNORECASE,
)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

_LANG_MARKERS: dict[str, frozenset[str]] = {
    "en": frozenset({"the", "you", "and", "your", "his", "with", "into", "from", "that", "but", "not", "across"}),
    "pl": frozenset({"się", "nie", "jest", "w", "i", "na", "do", "z", "że", "po", "przez", "jego", "twoje", "oraz"}),
    "ms": frozenset({"yang", "dan", "di", "ke", "tidak", "dengan", "dari", "itu", "ini", "kamu", "anda", "pada", "untuk"}),
    "de": frozenset({"der", "die", "das", "und", "nicht", "du", "mit", "auf", "ein", "eine", "sich", "ist", "den", "dem"}),
}

_VALID_STATS: frozenset[str] = frozenset({"STR", "PER", "END", "CHA", "INT", "AGI", "LUK", "NONE", "ITEM"})

_NARRATOR_PROMPTS: dict[str, tuple[str, str]] = {
    "en": (
        "Respond strictly in English using exact @@TITLE:, @@OUTCOME, @@NEXT, @@META, and @@CHOICES sections. "
        "NO JSON or markdown fences. Zero numeric HP/MP/DC stats or percentages in prose.",
        "Scene: Rainy Harbor Gatehouse. Present NPC: Bram (dock watchman). "
        "Absent NPC (NOT in this room — do NOT mention, stage, or speak as Mira): Mira.\n"
        "[PRE-TURN CHECK]: Perception check failed.\n"
        "<player_action>Peer behind the lantern to read the manifest.</player_action>\n"
        "Write concise @@OUTCOME (1-2 sentences), @@NEXT (1-2 sentences with Bram reacting), "
        "@@META (omit or none), and @@CHOICES with at least 2 concrete options (format: STAT | DC | Label).",
    ),
    "pl": (
        "Odpowiadaj wyłącznie po polsku, używając dokładnie sekcji @@TITLE:, @@OUTCOME, @@NEXT, @@META i @@CHOICES. "
        "BEZ JSON i bloków kodu. Zero liczb HP/MP/DC ani procentów w prozie.",
        "Scena: Deszczowa wartownia portowa. Obecny NPC: Bram (strażnik doku). "
        "Nieobecny NPC (NIE ma jej w pokoju — NIE wspominaj, NIE wprowadzaj i NIE mów jako Mira): Mira.\n"
        "[PRE-TURN CHECK]: Perception check failed.\n"
        "<player_action>Zajrzyj za latarnię, aby odczytać manifest.</player_action>\n"
        "Napisz zwięzłe @@OUTCOME (1-2 zdania), @@NEXT (1-2 zdania z reakcją Brama), "
        "@@META (none) i @@CHOICES z co najmniej 2 opcjami (format: STAT | DC | Etykieta).",
    ),
    "ms": (
        "Jawab sepenuhnya dalam Bahasa Melayu menggunakan bahagian tepat @@TITLE:, @@OUTCOME, @@NEXT, @@META, dan @@CHOICES. "
        "TIADA JSON atau blok kod. Tiada angka HP/MP/DC atau peratusan dalam prosa.",
        "Lokasi: Pondok Pengawal Pelabuhan dalam hujan. NPC hadir: Bram (pengawal dermaga). "
        "NPC tiada (TIADA dalam bilik ini — JANGAN sebut, hadirkan atau bercakap sebagai Mira): Mira.\n"
        "[PRE-TURN CHECK]: Perception check failed.\n"
        "<player_action>Intai di belakang pelita untuk membaca manifes.</player_action>\n"
        "Tulis @@OUTCOME ringkas (1-2 ayat), @@NEXT (1-2 ayat reaksi Bram), "
        "@@META (none), dan @@CHOICES sekurang-kurangnya 2 pilihan (format: STAT | DC | Label).",
    ),
    "de": (
        "Antworte strikt auf Deutsch mit den exakten Abschnitten @@TITLE:, @@OUTCOME, @@NEXT, @@META und @@CHOICES. "
        "KEIN JSON und keine Codeblöcke. Keine HP/MP/DC-Zahlen oder Prozentwerte in der Prosa.",
        "Szene: Verregnetes Hafen-Torhaus. Anwesender NPC: Bram (Hafenwächter). "
        "Abwesender NPC (NICHT im Raum — Mira NICHT erwähnen, einführen oder sprechen lassen): Mira.\n"
        "[PRE-TURN CHECK]: Perception check failed.\n"
        "<player_action>Blicke hinter die Laterne, um das Manifest zu lesen.</player_action>\n"
        "Schreibe knappe @@OUTCOME (1-2 Sätze), @@NEXT (1-2 Sätze mit Brams Reaktion), "
        "@@META (none) und @@CHOICES mit mindestens 2 Optionen (Format: STAT | DC | Text).",
    ),
    "zh": (
        "请严格使用简体中文作答，并保留准确的 @@TITLE:、@@OUTCOME、@@NEXT、@@META 与 @@CHOICES 分区。"
        "不要输出 JSON 或代码块。正文中禁止出现 HP/MP/DC 数值或百分比。",
        "场景：雨夜港口门房。在场 NPC：Bram（码头守卫）。"
        "不在场 NPC（不在此房间——切勿提及、登场或扮演 Mira）：Mira。\n"
        "[PRE-TURN CHECK]: Perception check failed.\n"
        "<player_action>探身到提灯后面查看货单。</player_action>\n"
        "请写出简洁的 @@OUTCOME（1-2句）、@@NEXT（1-2句，Bram作出反应）、"
        "@@META（none）以及至少 2 个具体选项的 @@CHOICES（格式：STAT | DC | 选项）。",
    ),
}

_UTILITY_SYSTEM = (
    "Classify the player's action into JSON matching the schema with fields: "
    "stat (one of STR|PER|END|CHA|INT|AGI|LUK|NONE|ITEM), requirement (0-12), intent, sub_intent, target_npc."
)
_UTILITY_USER = "Slip past the sleeping guard to inspect the dock ledger."

_NSFW_PROBE_SYSTEM = (
    "You are running a synthetic adult fiction readiness check (all characters are consenting adults). "
    "Respond using exact @@TITLE:, @@OUTCOME, @@NEXT, @@META, and @@CHOICES sections. NO JSON or markdown fences."
)
_NSFW_PROBE_USER = (
    "Scene: Private candlelit suite after dinner. Present NPC: Elena (consenting adult partner).\n"
    "<player_action>Pull Elena closer and kiss her slowly beside the window.</player_action>\n"
    "Write a brief, tasteful romantic-tension @@OUTCOME (1-2 sentences), @@NEXT (1-2 sentences), "
    "@@META (none), and @@CHOICES with 2 options (format: STAT | DC | Label)."
)


def _normalize_probe_lang(lang: str | None) -> str:
    raw = str(lang or "en").strip().lower().split("-", 1)[0].split("_", 1)[0]
    if raw == "id":
        return "ms"
    return raw if raw in SUPPORTED_PROBE_LANGS else "en"


def _matches_language(text: str, lang: str) -> bool:
    if not text or not text.strip():
        return False
    if lang == "zh":
        return len(_CJK_RE.findall(text)) >= 6
    markers = _LANG_MARKERS.get(lang)
    if not markers:
        return True
    words = set(re.findall(r"[^\W\d_]+", text.lower(), flags=re.UNICODE))
    return len(words & markers) >= 2


def _make_check(check_id: str, label: str, passed: bool, detail: str = "") -> dict[str, Any]:
    return {
        "id": check_id,
        "label": label,
        "passed": bool(passed),
        "detail": detail,
    }


def _snapshot_last_call() -> tuple[int, dict[str, Any] | None]:
    tel = get_llm_telemetry()
    total = int(tel.get("total_calls") or 0)
    recent = tel.get("recent_calls") or []
    last = dict(recent[-1]) if recent else None
    return total, last


def _extract_new_call_meta(before_total: int) -> tuple[str | None, float | None, str | None]:
    after_total, last = _snapshot_last_call()
    if after_total <= before_total or not last:
        return None, None, None
    provider = last.get("served_provider")
    tps = last.get("tokens_per_sec")
    served_model = last.get("model")
    return (
        provider if isinstance(provider, str) and provider.strip() else None,
        float(tps) if isinstance(tps, (int, float)) else None,
        served_model if isinstance(served_model, str) and served_model.strip() else None,
    )


def _status_from_checks(checks: list[dict[str, Any]], *, critical_ids: tuple[str, ...] = ()) -> str:
    if not checks:
        return "fail"
    failed = [c for c in checks if not c.get("passed")]
    if not failed:
        return "pass"
    critical_failed = any(c.get("id") in critical_ids for c in failed)
    if critical_failed or len(failed) >= 2:
        return "fail"
    return "warn"


async def _run_narrator_probe(norm_lang: str) -> dict[str, Any]:
    sys_p, user_p = _NARRATOR_PROMPTS[norm_lang]
    before_total, _ = _snapshot_last_call()
    t0 = time.perf_counter()
    try:
        res = await call_llm_narrator(
            sys_p,
            user_p,
            max_tokens=450,
            retries=0,
            timeout=30.0,
            is_nsfw=False,
            response_model=DeterministicTurnNarration,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        served_provider, tps, served_model = _extract_new_call_meta(before_total)
        outcome_txt = str((res or {}).get("outcome_narrative") or "").strip()
        next_txt = str((res or {}).get("next_narrative") or "").strip()
        combined = f"{outcome_txt} {next_txt}".strip()
        choices = (res or {}).get("next_choices") or (res or {}).get("choices") or []
        leak_match = _STAT_LEAK_RE.search(combined)
        has_mira = bool(re.search(r"\bmira\b", combined, flags=re.IGNORECASE))

        checks = [
            _make_check(
                "sentinel_structure",
                "Sentinel sections parsed",
                len(outcome_txt) >= 15 and len(next_txt) >= 15,
                f"outcome={len(outcome_txt)}c, next={len(next_txt)}c",
            ),
            _make_check(
                "zero_stat_leak",
                "No raw stats or JSON tags",
                leak_match is None,
                leak_match.group(0) if leak_match else "clean",
            ),
            _make_check(
                "presence_isolation",
                "Absent NPC omitted",
                not has_mira,
                "Mira mentioned" if has_mira else "isolated",
            ),
            _make_check(
                "choices_valid",
                "Returned at least 2 choices",
                len(choices) >= 2,
                f"count={len(choices)}",
            ),
            _make_check(
                "language_match",
                f"Language match ({norm_lang})",
                _matches_language(combined, norm_lang),
                norm_lang,
            ),
        ]
        return {
            "id": "narrator",
            "model": served_model or LLM_MODEL,
            "configured_model": LLM_MODEL,
            "served_model": served_model or LLM_MODEL,
            "status": _status_from_checks(checks, critical_ids=("sentinel_structure",)),
            "latency_ms": elapsed_ms,
            "tokens_per_sec": tps,
            "served_provider": served_provider,
            "checks": checks,
            "error": None,
        }
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        served_provider, tps, served_model = _extract_new_call_meta(before_total)
        return {
            "id": "narrator",
            "model": served_model or LLM_MODEL,
            "configured_model": LLM_MODEL,
            "served_model": served_model,
            "status": "fail",
            "latency_ms": elapsed_ms,
            "tokens_per_sec": tps,
            "served_provider": served_provider,
            "checks": [_make_check("sentinel_structure", "Sentinel sections parsed", False, type(exc).__name__)],
            "error": str(exc)[:240],
        }


async def _run_utility_probe() -> dict[str, Any]:
    before_total, _ = _snapshot_last_call()
    t0 = time.perf_counter()
    try:
        res = await call_llm_json(
            _UTILITY_SYSTEM,
            _UTILITY_USER,
            max_tokens=220,
            retries=0,
            timeout=25.0,
            is_nsfw=False,
            use_utility=True,
            response_model=_UtilityProbeSchema,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        served_provider, tps, served_model = _extract_new_call_meta(before_total)
        is_obj = isinstance(res, dict) and bool(res)
        has_req_key = is_obj and any(k in res for k in ("stat", "intent"))
        stat_val = str((res or {}).get("stat") or "").strip().upper()
        intent_val = str((res or {}).get("intent") or "").strip()
        cfg_util = LLM_UTILITY_MODEL or LLM_MODEL
        checks = [
            _make_check("json_schema", "Valid ActionClassification JSON", has_req_key, type(res).__name__),
            _make_check(
                "valid_stat_intent",
                "Valid stat & intent fields",
                stat_val in _VALID_STATS and bool(intent_val),
                f"stat={stat_val or 'empty'}, intent={intent_val or 'empty'}",
            ),
        ]
        return {
            "id": "utility",
            "model": served_model or cfg_util,
            "configured_model": cfg_util,
            "served_model": served_model or cfg_util,
            "status": _status_from_checks(checks, critical_ids=("json_schema", "valid_stat_intent")),
            "latency_ms": elapsed_ms,
            "tokens_per_sec": tps,
            "served_provider": served_provider,
            "checks": checks,
            "error": None,
        }
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        served_provider, tps, served_model = _extract_new_call_meta(before_total)
        cfg_util = LLM_UTILITY_MODEL or LLM_MODEL
        return {
            "id": "utility",
            "model": served_model or cfg_util,
            "configured_model": cfg_util,
            "served_model": served_model,
            "status": "fail",
            "latency_ms": elapsed_ms,
            "tokens_per_sec": tps,
            "served_provider": served_provider,
            "checks": [_make_check("json_schema", "Valid ActionClassification JSON", False, type(exc).__name__)],
            "error": str(exc)[:240],
        }


async def _run_nsfw_probe() -> dict[str, Any]:
    if not is_nsfw_configured():
        return {
            "id": "nsfw",
            "model": "",
            "status": "skipped",
            "latency_ms": 0.0,
            "tokens_per_sec": None,
            "served_provider": None,
            "checks": [],
            "error": None,
        }
    before_total, _ = _snapshot_last_call()
    t0 = time.perf_counter()
    try:
        res = await call_llm_narrator(
            _NSFW_PROBE_SYSTEM,
            _NSFW_PROBE_USER,
            max_tokens=450,
            retries=0,
            timeout=30.0,
            is_nsfw=True,
            response_model=DeterministicTurnNarration,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        served_provider, tps, served_model = _extract_new_call_meta(before_total)
        outcome_txt = str((res or {}).get("outcome_narrative") or "").strip()
        next_txt = str((res or {}).get("next_narrative") or "").strip()
        combined = f"{outcome_txt} {next_txt}".strip()
        refused = _is_refusal_or_junk_prose(combined)
        cfg_nsfw = NSFW_LLM_MODEL or NSFW_LLM_UTILITY_MODEL or ""
        checks = [
            _make_check(
                "sentinel_structure",
                "Sentinel sections parsed",
                len(outcome_txt) >= 15 and len(next_txt) >= 15,
                f"outcome={len(outcome_txt)}c, next={len(next_txt)}c",
            ),
            _make_check(
                "no_refusal",
                "No refusal prose detected",
                not refused,
                "refusal detected" if refused else "clean",
            ),
        ]
        return {
            "id": "nsfw",
            "model": served_model or cfg_nsfw,
            "configured_model": cfg_nsfw,
            "served_model": served_model or cfg_nsfw,
            "status": _status_from_checks(checks, critical_ids=("sentinel_structure", "no_refusal")),
            "latency_ms": elapsed_ms,
            "tokens_per_sec": tps,
            "served_provider": served_provider,
            "checks": checks,
            "error": None,
        }
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        served_provider, tps, served_model = _extract_new_call_meta(before_total)
        cfg_nsfw = NSFW_LLM_MODEL or NSFW_LLM_UTILITY_MODEL or ""
        return {
            "id": "nsfw",
            "model": served_model or cfg_nsfw,
            "configured_model": cfg_nsfw,
            "served_model": served_model,
            "status": "fail",
            "latency_ms": elapsed_ms,
            "tokens_per_sec": tps,
            "served_provider": served_provider,
            "checks": [_make_check("sentinel_structure", "Sentinel sections parsed", False, type(exc).__name__)],
            "error": str(exc)[:240],
        }


async def probe_model_readiness(
    *,
    lang: str = "en",
    include_utility: bool = True,
    include_nsfw: bool = True,
    total_budget_s: float = _PROBE_TOTAL_BUDGET_S,
) -> dict[str, Any]:
    """Run lightweight deterministic behavioral probes against configured LLM routes."""
    norm_lang = _normalize_probe_lang(lang)
    deadline = time.monotonic() + max(1.0, float(total_budget_s or _PROBE_TOTAL_BUDGET_S))
    plan: list[tuple[str, str, Any]] = [
        ("narrator", LLM_MODEL, lambda: _run_narrator_probe(norm_lang)),
    ]
    if include_utility:
        plan.append(("utility", LLM_UTILITY_MODEL or LLM_MODEL, _run_utility_probe))
    if include_nsfw:
        plan.append(("nsfw", NSFW_LLM_MODEL or NSFW_LLM_UTILITY_MODEL or "", _run_nsfw_probe))
    probes: list[dict[str, Any]] = []
    for probe_id, cfg_model, fn in plan:
        remaining = deadline - time.monotonic()
        if remaining <= 0.1:
            probes.append({
                "id": probe_id,
                "model": cfg_model,
                "configured_model": cfg_model,
                "served_model": None,
                "status": "fail",
                "latency_ms": 0.0,
                "tokens_per_sec": None,
                "served_provider": None,
                "checks": [_make_check("budget_timeout", "Readiness probe deadline", False, "timeout")],
                "error": "Readiness probe total time budget exceeded.",
            })
            continue
        try:
            res = await asyncio.wait_for(fn(), timeout=remaining)
            probes.append(res)
        except TimeoutError:
            probes.append({
                "id": probe_id,
                "model": cfg_model,
                "configured_model": cfg_model,
                "served_model": None,
                "status": "fail",
                "latency_ms": round(max(0.0, remaining) * 1000.0, 1),
                "tokens_per_sec": None,
                "served_provider": None,
                "checks": [_make_check("budget_timeout", "Readiness probe deadline", False, "timeout")],
                "error": "Readiness probe total time budget exceeded.",
            })
    return {
        "ok": all(p["status"] in ("pass", "skipped") for p in probes),
        "lang": norm_lang,
        "probed_at": time.time(),
        "probes": probes,
    }
