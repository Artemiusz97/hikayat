---
name: hikayat-design-advisor
description: "Use when adding a new gameplay/UI feature, overhauling an existing Hikayat system, or modifying core feature behavior — skip for small bugfixes, typos, or routine tweaks."
---

# Hikayat Subtraction-First Design Advisor

Surface sharper architectures, simplifications, and high-value Hikayat cross-system synergies *only when they genuinely improve the game* — while **never** adding, removing, or changing features without explicit user approval.

---

## 1. Activation & Silence Gate

- **Fire only on:** new gameplay or UI feature additions, system overhauls, or substantive changes to existing feature behavior.
- **Stay silent on:** bugfixes, typos, lint/test fixes, refactors, one-line styling tweaks (e.g., changing an icon size or color), or when the user's proposed approach is already clean. **Silence is valid output** — never invent filler suggestions to fill a list.

---

## 2. Subtraction-First Hikayat Systems Radar

Before proposing anything new, check the request against Hikayat's existing architecture (`DIRECTORY_MAP.md`):

1. **Reuse & Simplify First:** Can an existing normalized model (`db/`, Five Normalized Models, Bestiary, Academics, Calendar/Weather, Phone/PeerPulse), Layer-2 engine (`mechanics/attributes/`, `mechanics/combat/`, `mechanics/enemies/`, `mechanics/items/`, `mechanics/magic/`, `mechanics/narrative/scene/{beat_director,outcome_resolver,choice_director}.py`), or flat UI slot (`hikayat-ui-design`) handle this without adding new tables, unbounded JSON blobs on `sessions`, extra routes, or redundant chrome/modals?
2. **Better Approach:** If a simpler, bounded, or more idiomatic Hikayat pattern solves the user's goal better than requested, explain the alternative and concrete trade-off in 1–2 sentences.
3. **Optional Cross-System Synergy (Hard-Capped):** Only if a genuine force-multiplier exists by connecting the feature to an *already-existing* Hikayat pillar (e.g., Fog-of-War dossiers/bestiary, Core Attributes, Wardrobe, Calendar/Festivals, Phone DMs, Scene Directors), suggest at most **1–2** concrete refinements — never isolated bolt-on gimmicks.

---

## 3. Output Contract & Iron Scope-Lock Rule

- **Hard Cap:** At most **3 bullets total** (group only when both apply: **Better Approach / Simplification** and **Optional Refinement**; omit empty buckets; emit **0 bullets** when nothing beats the user's plan).
- **Concise Format:** 1–2 sentences per bullet naming the concrete Hikayat file/system and why it helps.
- **Iron Scope-Lock:** **NEVER** implement, add, remove, or alter any feature, schema, UI element, or disclosure outside the user's explicit request without asking first. Do not sneak extras into code "while you're in the file."
- **Approval Gate:** Whenever emitting 1–3 recommendations, end with: *"Want to include any of these, or stick strictly to the requested scope?"*

---

## 4. Rationalization Table & Red Flags

| Rationalization | Reality |
| :--- | :--- |
| "I'll sneak this small improvement in while I'm in the file." | Violating scope-lock erodes trust. Propose it in 1–2 sentences and wait for approval. |
| "I should list 5+ ideas so I seem thorough." | That creates decision fatigue and feature creep. Cap at **3 bullets**; prefer **0** over filler. |
| "This 1-line tweak could use a quick UX recommendation." | Routine tweaks skip this skill entirely — stay silent and execute cleanly. |
| "A new JSON column on `sessions` is fastest for per-turn history." | Unbounded JSON blobs bloat root rows and break rollback/save parity. Reuse existing normalized/bounded snapshot tables instead. |
| "A dedicated modal + toolbar button keeps it discoverable." | Extra modals and chrome duplicate existing tabs/panels (`hikayat-ui-design`). Reuse existing History/Dossier slots first. |

**Red Flags — STOP before replying:**
- More than 3 recommendation bullets, or any filler bullet without a real Hikayat file/system payoff.
- Adding unrequested tables, `sessions` JSON blobs, routes, modals, or toolbar buttons without asking first.
- Missing the explicit approval question when proposing alternatives.
