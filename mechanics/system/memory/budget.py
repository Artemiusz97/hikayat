from __future__ import annotations
"""
mechanics/memory/budget.py — Dynamic Context Token Budget Manager
=================================================================
Classifies the current scene mode and distributes prompt token allowances
across context sections elastically, so high-priority sections get more
room while irrelevant sections are collapsed.

KEY PRINCIPLE:
  - Input budget governs the *prompt* sent to the LLM (context stuffed in).
  - Output capacity (max_tokens) is NEVER reduced — the model can always
    generate full narratives, long dialogue, etc.
  - This module only controls how many characters / tokens each *input*
    section may contribute to the user prompt.

Usage (in game_engine/prompts/context.py or turn.py)::

    from mechanics.system.memory.budget import DynamicTokenBudget, SceneMode
    budget = DynamicTokenBudget.from_session(session, party, actions)
    lore_limit = budget.chars_for("lore")
    history_limit = budget.chars_for("history")
"""

import enum
import ipaddress
import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping
from urllib.parse import urlparse

import config

# ---------------------------------------------------------------------------
# Scene Mode Classifier
# ---------------------------------------------------------------------------

class SceneMode(str, enum.Enum):
    COMBAT        = "combat"
    DIALOGUE      = "dialogue"
    EXPLORATION   = "exploration"
    NSFW_INTIMATE = "nsfw_intimate"


# ---------------------------------------------------------------------------
# Prompt Profile Resolution & Global Ceiling Constants
# ---------------------------------------------------------------------------

COMPACT_MAX_CHARS_EN = 22000
COMPACT_MAX_CHARS_NON_EN = 14500
SHED_PRIORITY_ORDER: tuple[str, ...] = (
    "lore",
    "digest",
    "seasonal",
    "caseboard",
    "quest",
    "dialogue",
    "history",
)
_NON_EN_BUDGET_LANGS = frozenset({"ms", "pl", "de", "id", "ru", "ja", "zh", "ko"})
_LOCALHOST_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "host.docker.internal"})
_GEMMA_COMPACT_RE = re.compile(r"(?<![a-z0-9])gemma[-_\s]?[234](?![a-z0-9])")
_SPECIAL_COMPACT_SIZE_RE = re.compile(r"(?<![a-z0-9])(?:e2b|e4b|26b[-_]?a4b)(?![a-z0-9])")
_PARAM_SIZE_RE = re.compile(r"(?<![a-z0-9])(\d+(?:\.\d+)?)b(?![a-z0-9])")
_31B_RE = re.compile(r"(?<![a-z0-9])31b(?![a-z0-9])")
_LOCAL_QUANT_MARKERS = ("local", "gguf", "ollama", "mlx", "exl2", "awq", "gptq", "q4", "q5", "q6", "q8")
_TURN_START_RE = re.compile(
    r"^\s*(?:[-•*]\s+\[|(?:[-•*]\s*)?(?:\[?Turn\s+\d+\b|T\d+\s*[:\-\]]))",
    re.IGNORECASE,
)


def _is_localhost_url(base_url: str = "") -> bool:
    """Return True only when *base_url* targets a loopback or Docker-host inference endpoint."""
    raw = str(base_url or "").strip().lower()
    if not raw:
        return False
    parsed = urlparse(raw if "://" in raw else f"http://{raw}")
    host = (parsed.hostname or "").strip("[]").lower()
    if not host:
        return False
    if host in _LOCALHOST_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _split_history_blocks(val: str) -> tuple[str | None, list[str], list[str]]:
    """Split recent-history text into (optional header, turn blocks, trailing epistemic guards)."""
    raw_lines = val.splitlines()
    while raw_lines and not raw_lines[0].strip():
        raw_lines.pop(0)
    while raw_lines and not raw_lines[-1].strip():
        raw_lines.pop()
    if not raw_lines:
        return None, [], []

    header: str | None = None
    if raw_lines[0].startswith("[RECENT TURNS"):
        header = raw_lines.pop(0)
        while raw_lines and not raw_lines[0].strip():
            raw_lines.pop(0)

    guards_rev: list[str] = []
    while raw_lines and raw_lines[-1].startswith("[EPISTEMIC GUARD"):
        guards_rev.append(raw_lines.pop())
        while raw_lines and not raw_lines[-1].strip():
            raw_lines.pop()
    trailing_guards = list(reversed(guards_rev))

    if not raw_lines:
        return header, [], trailing_guards

    if any(_TURN_START_RE.match(ln) for ln in raw_lines if ln.strip()):
        blocks: list[str] = []
        curr: list[str] = []
        for ln in raw_lines:
            if not ln.strip():
                if curr:
                    curr.append("")
                continue
            if _TURN_START_RE.match(ln):
                if curr:
                    blocks.append("\n".join(curr).strip())
                curr = [ln]
            else:
                curr.append(ln)
        if curr:
            blocks.append("\n".join(curr).strip())
        return header, [b for b in blocks if b], trailing_guards

    body_text = "\n".join(raw_lines)
    para_blocks = [b.strip() for b in re.split(r"\n\s*\n", body_text) if b.strip()]
    if len(para_blocks) >= 2:
        return header, para_blocks, trailing_guards

    line_blocks = [ln for ln in raw_lines if ln.strip()]
    return header, line_blocks, trailing_guards


def _has_active_enemies(data: Mapping[str, Any] | None) -> bool:
    """Return True if *data* contains any active (HP > 0 or unspecified) enemies."""
    if not data or not isinstance(data, Mapping):
        return False
    enemies = data.get("nearby_enemies") or data.get("nearby_enemies_json") or []
    if isinstance(enemies, str):
        stripped = enemies.strip()
        if not stripped or stripped.lower() in ("[]", "none", "null"):
            return False
        try:
            enemies = json.loads(stripped)
        except Exception:
            return True
    if not isinstance(enemies, list):
        return False
    for e in enemies:
        if isinstance(e, dict):
            hp = e.get("hp")
            if hp is not None:
                try:
                    if int(hp) <= 0:
                        continue
                except (ValueError, TypeError):
                    pass
            return True
        if isinstance(e, str) and e.strip() and e.strip().lower() not in ("none", "null", "[]"):
            return True
    return False


def resolve_prompt_profile(
    model_name: str = "",
    base_url: str = "",
    explicit_profile: str | None = None,
) -> Literal["compact", "standard"]:
    """Resolve whether to use the ``compact`` (~5,500-token) or ``standard`` prompt profile."""
    raw_prof = explicit_profile if explicit_profile is not None else getattr(config, "LLM_PROMPT_PROFILE", "auto")
    prof = str(raw_prof or "auto").strip().lower()
    if prof == "compact":
        return "compact"
    if prof == "standard":
        return "standard"

    eff_model = str(model_name or getattr(config, "LLM_MODEL", "") or "").strip().lower()
    eff_url = str(base_url or getattr(config, "LLM_BASE_URL", "") or "").strip().lower()

    if eff_url and _is_localhost_url(eff_url):
        return "compact"

    if eff_model:
        if (
            _GEMMA_COMPACT_RE.search(eff_model)
            or any(tag in eff_model for tag in ("gemma-4", "gemma4", "gemma-3", "gemma3", "gemma-2", "gemma2"))
        ):
            return "compact"
        if _SPECIAL_COMPACT_SIZE_RE.search(eff_model):
            return "compact"
        for m in _PARAM_SIZE_RE.finditer(eff_model):
            try:
                if 0.5 <= float(m.group(1)) <= 27.0:
                    return "compact"
            except (TypeError, ValueError):
                continue
        if _31B_RE.search(eff_model) and any(tok in eff_model for tok in _LOCAL_QUANT_MARKERS):
            return "compact"

    return "standard"


def resolve_session_prompt_profile(
    session: Mapping[str, Any] | None = None,
    *,
    explicit_profile: str | None = None,
) -> Literal["compact", "standard"]:
    """Resolve the active prompt profile for *session*, honoring NSFW endpoint overrides."""
    if explicit_profile is not None:
        norm_exp = str(explicit_profile).strip().lower()
        if norm_exp in ("compact", "standard"):
            return norm_exp  # type: ignore[return-value]
    from content import scenario_data

    eff_model = getattr(config, "LLM_MODEL", "")
    eff_url = getattr(config, "LLM_BASE_URL", "")
    if isinstance(session, Mapping) and scenario_data.uses_nsfw_model(session.get("scenario")):
        nsfw_model = str(getattr(config, "NSFW_LLM_MODEL", "") or "").strip()
        if nsfw_model:
            eff_model = nsfw_model
            eff_url = str(getattr(config, "NSFW_LLM_BASE_URL", "") or "").strip() or eff_url
    return resolve_prompt_profile(
        model_name=str(eff_model or ""),
        base_url=str(eff_url or ""),
        explicit_profile=explicit_profile,
    )


# ---------------------------------------------------------------------------
# Per-mode character-count budgets for each prompt section
# (characters, not strict tokens — approximation: 1 token ≈ 4 chars)
# ---------------------------------------------------------------------------

#: Default budget allocations by scene mode ("standard" profile).
#: Each value is max *characters* allowed in that prompt section.
_MODE_BUDGETS: dict[SceneMode, dict[str, int]] = {
    SceneMode.COMBAT: {
        "lore":          800,   # brief world anchoring
        "history":      2000,   # recent ~3 combat turns
        "dialogue":        0,   # no dialogue dossier during combat
        "commitments":     0,
        "quest":        1600,   # active objective + waypoints
        "digest":       1200,   # past arc summary still useful
        "caseboard":     600,
        "seasonal":      250,
    },
    SceneMode.DIALOGUE: {
        "lore":         1000,   # place + NPC world context
        "history":      1600,   # last 3 raw turns
        "dialogue":    20000,   # rich dossier + commitments - biggest budget
        "commitments":   800,
        "quest":         800,   # active quest kept short in dialogue
        "digest":       1200,   # past arc bullets
        "caseboard":     400,
        "seasonal":      550,
    },
    SceneMode.EXPLORATION: {
        "lore":         2400,   # spatial + factions important here
        "history":      2000,   # recent traversal history
        "dialogue":        0,
        "commitments":   400,   # any outstanding pacts worth remembering
        "quest":        2000,   # waypoints + clues front-and-centre
        "digest":       1600,   # past arc context
        "caseboard":     800,
        "seasonal":      700,
    },
    SceneMode.NSFW_INTIMATE: {
        "lore":          600,
        "history":      1600,
        "dialogue":    20000,   # partner dossier is critical for continuity
        "commitments":  1200,
        "quest":         400,
        "digest":       1000,
        "caseboard":       0,
        "seasonal":      250,
    },
}

_COMPACT_MODE_BUDGETS: dict[SceneMode, dict[str, int]] = {
    SceneMode.COMBAT: {
        "lore":          600,
        "history":      1100,
        "dialogue":        0,
        "commitments":     0,
        "quest":        1000,
        "digest":        600,
        "caseboard":     300,
        "seasonal":      200,
    },
    SceneMode.DIALOGUE: {
        "lore":          700,
        "history":      1000,
        "dialogue":     4500,
        "commitments":   400,
        "quest":         600,
        "digest":        600,
        "caseboard":     250,
        "seasonal":      400,
    },
    SceneMode.EXPLORATION: {
        "lore":         1200,
        "history":      1200,
        "dialogue":        0,
        "commitments":   300,
        "quest":        1200,
        "digest":        800,
        "caseboard":     450,
        "seasonal":      500,
    },
    SceneMode.NSFW_INTIMATE: {
        "lore":          450,
        "history":      1000,
        "dialogue":     4500,
        "commitments":   500,
        "quest":         300,
        "digest":        500,
        "caseboard":       0,
        "seasonal":      200,
    },
}

# Fallback if scene mode cannot be determined
_DEFAULT_BUDGET = _MODE_BUDGETS[SceneMode.EXPLORATION]
_DEFAULT_COMPACT_BUDGET = _COMPACT_MODE_BUDGETS[SceneMode.EXPLORATION]


def _trim_text_head(text: str, limit: int) -> str:
    """Trim *text* down to *limit* chars, preserving the leading text up to a sentence boundary."""
    if not text or limit <= 0 or len(text) <= limit:
        return text
    cut = text[:limit]
    last_punct = max(
        cut.rfind("."),
        cut.rfind("!"),
        cut.rfind("?"),
        cut.rfind("。"),
        cut.rfind("！"),
        cut.rfind("？"),
        cut.rfind("\n"),
    )
    if last_punct > limit // 2:
        return cut[: last_punct + 1].rstrip()
    return cut.rstrip() + "…"


def _trim_text_tail(text: str, limit: int) -> str:
    """Trim *text* down to *limit* chars, preserving the trailing newest content."""
    if not text or limit <= 0 or len(text) <= limit:
        return text
    tail = text[-limit:]
    first_nl = tail.find("\n")
    if 0 <= first_nl < limit // 2:
        return tail[first_nl + 1 :].lstrip()
    candidates: list[tuple[int, int]] = []
    for token, step in ((". ", 2), ("! ", 2), ("? ", 2), ("。", 1), ("！", 1), ("？", 1)):
        pos = tail.find(token)
        if 0 <= pos < limit // 2:
            candidates.append((pos, step))
    if candidates:
        best_pos, best_step = min(candidates, key=lambda item: item[0])
        return tail[best_pos + best_step :].lstrip()
    return "…" + tail.lstrip()


@dataclass
class DynamicTokenBudget:
    """Resolved budget for a single turn's prompt assembly."""

    mode: SceneMode
    _budgets: dict[str, int] = field(default_factory=dict)
    prompt_profile: Literal["standard", "compact"] = "standard"
    max_prompt_chars: int = 0
    lang: str = "en"

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def from_session(
        cls,
        session: dict,
        party: list | None = None,
        actions: list | None = None,
        *,
        prompt_profile: str | None = None,
        mode_override: SceneMode | str | None = None,
        max_prompt_tokens: int | None = None,
    ) -> "DynamicTokenBudget":
        """Infer the current scene mode from session state and return a profile-aware budget."""
        if mode_override is not None:
            if isinstance(mode_override, SceneMode):
                mode = mode_override
            else:
                raw_m = (
                    mode_override.value if hasattr(mode_override, "value") else str(mode_override)
                ).strip().lower()
                try:
                    mode = SceneMode(raw_m)
                except ValueError:
                    mode = _classify_scene(session, party, actions)
        else:
            mode = _classify_scene(session, party, actions)

        eff_profile = resolve_session_prompt_profile(session, explicit_profile=prompt_profile)
        table = _COMPACT_MODE_BUDGETS if eff_profile == "compact" else _MODE_BUDGETS
        fallback_tbl = _DEFAULT_COMPACT_BUDGET if eff_profile == "compact" else _DEFAULT_BUDGET
        budgets = dict(table.get(mode, fallback_tbl))

        # In non-English languages (e.g. Malay "ms", Polish "pl"), tokenizer token-per-character
        # density is higher. Calibrate character allowances so prompts preserve ample output headroom.
        lang = (
            str((session.get("narration_language") or session.get("language") or "en") if isinstance(session, dict) else "en")
            .lower()
            .strip()
            .split("-")[0]
        )
        is_non_en = lang in _NON_EN_BUDGET_LANGS
        if is_non_en:
            if eff_profile == "compact":
                non_en_compact_caps = {
                    "dialogue": 3200,
                    "history": 850,
                    "lore": 850,
                    "quest": 850,
                    "digest": 500,
                    "caseboard": 300,
                    "seasonal": 350,
                    "commitments": 350,
                }
                for sec_k, cap_v in non_en_compact_caps.items():
                    if sec_k in budgets and budgets[sec_k] > cap_v:
                        budgets[sec_k] = cap_v
            else:
                if "dialogue" in budgets and budgets["dialogue"] > 7000:
                    budgets["dialogue"] = 7000
                if "history" in budgets and budgets["history"] > 1400:
                    budgets["history"] = 1400
                if "lore" in budgets and budgets["lore"] > 1600:
                    budgets["lore"] = 1600
                if "seasonal" in budgets and budgets["seasonal"] > 0:
                    budgets["seasonal"] = int(round(budgets["seasonal"] * 0.7))

        raw_tok = (
            max_prompt_tokens
            if max_prompt_tokens is not None
            else getattr(config, "LLM_MAX_PROMPT_TOKENS", 0)
        )
        # In long late-stage sessions (turn >= 15), tighten prompt section allowances to preserve output headroom
        if isinstance(session, Mapping) and eff_profile == "standard":
            turn_n = int(session.get("turn_count") or 0)
            hist_n = len(session.get("history") or [])
            if turn_n >= 15 or hist_n >= 15:
                late_caps = {
                    "dialogue": 8500,
                    "history": 1200,
                    "lore": 1400,
                    "digest": 900,
                    "quest": 1300,
                    "caseboard": 450,
                }
                for lk, lv in late_caps.items():
                    if lk in budgets and budgets[lk] > lv:
                        budgets[lk] = lv
        try:
            tok_override = max(0, int(raw_tok or 0))
        except (TypeError, ValueError):
            tok_override = 0
        if tok_override > 0:
            max_prompt_chars = int(round(tok_override * (2.64 if is_non_en else 4.0)))
        elif eff_profile == "compact":
            max_prompt_chars = COMPACT_MAX_CHARS_NON_EN if is_non_en else COMPACT_MAX_CHARS_EN
        else:
            max_prompt_chars = 0

        return cls(
            mode=mode,
            _budgets=budgets,
            prompt_profile=eff_profile,
            max_prompt_chars=max_prompt_chars,
            lang=lang,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def chars_for(self, section: str) -> int:
        """Return the character allowance for the named prompt section.

        Falls back to a generous default so callers never get zero unexpectedly
        for unknown section names.
        """
        return self._budgets.get(section, 2000)

    def trim(self, text: str, section: str) -> str:
        """Trim *text* to the character budget for *section*.

        Trims at the nearest sentence boundary where possible, otherwise
        hard-truncates with an ellipsis indicator.  If the text is already
        within budget, returns it unchanged.
        """
        return _trim_text_head(text, self.chars_for(section))

    def trim_keep_tail(self, text: str, section: str) -> str:
        """Trim *text* to the character budget for *section*, preserving newest content at the tail."""
        return _trim_text_tail(text, self.chars_for(section))

    def apply_global_ceiling(
        self,
        sections: Mapping[str, str],
        fixed_chars: int = 0,
    ) -> tuple[dict[str, str], list[str]]:
        """Deterministically shed/trim lowest-priority sections when above ``max_prompt_chars``.

        Priority shed order: ``lore -> digest -> seasonal -> caseboard -> quest -> dialogue -> older history``.
        Sections outside ``SHED_PRIORITY_ORDER`` and the final ``Last Turn`` history entry are never shed.
        """
        out = {str(k): str(v or "") for k, v in sections.items()}
        if self.max_prompt_chars <= 0:
            return out, []

        total = max(0, int(fixed_chars)) + sum(len(v) for v in out.values())
        if total <= self.max_prompt_chars:
            return out, []

        shed_sections: list[str] = []
        for key in SHED_PRIORITY_ORDER:
            if total <= self.max_prompt_chars:
                break
            val = out.get(key, "")
            if not val:
                continue
            excess = total - self.max_prompt_chars
            if key == "history":
                header, blocks, trailing_guards = _split_history_blocks(val)
                changed_hist = False
                if blocks:
                    while len(blocks) > 1 and total > self.max_prompt_chars:
                        blocks.pop(0)
                        changed_hist = True
                        rebuilt = ([header] if header else []) + blocks + trailing_guards
                        new_val = "\n".join(rebuilt)
                        total = max(0, int(fixed_chars)) + sum(
                            len(new_val) if k == "history" else len(v)
                            for k, v in out.items()
                        )
                    if total > self.max_prompt_chars and len(blocks) == 1 and len(blocks[0]) > 1500:
                        cur_excess = total - self.max_prompt_chars
                        target_len = max(1200, len(blocks[0]) - cur_excess)
                        if target_len < len(blocks[0]):
                            trimmed_blk = _trim_text_tail(blocks[0], target_len)
                            if len(trimmed_blk) < len(blocks[0]):
                                blocks[0] = trimmed_blk
                                changed_hist = True
                if changed_hist:
                    rebuilt = ([header] if header else []) + blocks + trailing_guards
                    new_val = "\n".join(rebuilt)
                    total = max(0, int(fixed_chars)) + sum(
                        len(new_val) if k == "history" else len(v)
                        for k, v in out.items()
                    )
                    out["history"] = new_val
                    shed_sections.append("history")
            else:
                if len(val) <= excess or (len(val) - excess) < 120:
                    out[key] = ""
                    total -= len(val)
                    shed_sections.append(key)
                else:
                    new_val = _trim_text_head(val, len(val) - excess)
                    if len(new_val) < len(val):
                        total -= len(val) - len(new_val)
                        out[key] = new_val
                        shed_sections.append(key)

        return out, shed_sections

    def is_combat(self) -> bool:
        return self.mode == SceneMode.COMBAT

    def is_dialogue(self) -> bool:
        return self.mode in (SceneMode.DIALOGUE, SceneMode.NSFW_INTIMATE)

    def is_exploration(self) -> bool:
        return self.mode == SceneMode.EXPLORATION

    def estimate_tokens(self, total_chars: int) -> int:
        """Estimate prompt token count from character length matching the active language density."""
        chars = int(total_chars or 0)
        if chars <= 0:
            return 0
        divisor = 2.64 if self.lang in _NON_EN_BUDGET_LANGS else 4.0
        return max(1, int(round(chars / divisor)))


# ---------------------------------------------------------------------------
# Internal: Scene Mode Classifier
# ---------------------------------------------------------------------------

_INTIMATE_KEYWORDS = frozenset({
    "kiss", "undress", "strip", "bed", "bedroom", "naked", "intimate",
    "oral", "intercourse", "caress", "embrace", "touch sensually",
    "make love", "lie down together", "lie in bed",
})


def _is_intimate_turn(actions: list | None) -> bool:
    """Check whether any action in the turn represents an intimate/NSFW act using the central intent engine."""
    from mechanics.narrative.scene.intent import classify_action_intent, IntentCategory
    for a in (actions or []):
        if isinstance(a, dict) and a.get("is_nsfw"):
            return True
        label = str(a.get("label", "")) if isinstance(a, dict) else str(a)
        label_lower = label.lower()
        if any(kw in label_lower for kw in _INTIMATE_KEYWORDS):
            return True
        intent = classify_action_intent(label)
        if intent.category == IntentCategory.INTIMATE_ACT or intent.metadata.get("is_nsfw"):
            return True
    return False


def _classify_scene(
    session: dict,
    party: list | None,
    actions: list | None,
) -> SceneMode:
    """Determine the dominant scene mode from session state."""
    # Combat: enemies present
    if _has_active_enemies(session):
        return SceneMode.COMBAT

    from mechanics.world.venues.mobility import get_session_dialogue_partners
    has_dialogue_partner = bool(get_session_dialogue_partners(session))

    # NSFW intimate (checked before generic dialogue)
    scenario = str(session.get("scenario", "")).lower()
    if any(kw in scenario for kw in ("nsfw", "adult", "erotic", "intimate")):
        if _is_intimate_turn(actions):
            return SceneMode.NSFW_INTIMATE

    # Dialogue: active dialogue partner set
    if has_dialogue_partner:
        # Even deeper intimate check in dialogue mode
        if _is_intimate_turn(actions):
            return SceneMode.NSFW_INTIMATE
        return SceneMode.DIALOGUE

    # Default: open exploration / hub
    return SceneMode.EXPLORATION
