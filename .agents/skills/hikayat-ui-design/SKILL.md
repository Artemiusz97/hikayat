---
name: hikayat-ui-design
description: "Use when designing, creating, modifying, or reviewing React UI components, modals, sidebars, cards, copy, or CSS in Hikayat's web/src/ to prevent redundant chrome, wordy labels, low contrast on frosted glass, poor space utilization, or render/GPU drag."
---

# Hikayat Minimalist Frosted-Glass UI Design Contract

Every pixel, border, and word must earn its place. Deliver calm frosted-glass hierarchy, crisp dark/light OKLCH contrast, zero duplicate information, and zero filler prose. See `references/frosted_glass_tokens.md` for exact `.hk-*` classes, OKLCH contrast ramps, and GPU budgets.

**Do NOT imitate legacy bloated patterns** found in older files (such as `KnownWardrobeCard.jsx`, `OperativeCombatDossierCard.jsx`, `IntimateDossierPanel.jsx`, or `NpcDossierBody.jsx`) — specifically never copy their pinned cross-tab footers, duplicate `Currently Wearing` banners, nested `bg-black/40` boxes, `<11px` fonts, `text-gray-500` copy, or duplicate summary cards.

---

## 1. Mandatory 5-Point Pre-JSX Design Contract

Verify all 5 points *before* writing or editing JSX/CSS in `web/src/`:

1. **Single-Owner Fact Audit**
   - List each fact the view shows and verify it appears **once** inside the view (header + active tab combined).
   - **Never** add a summary card that mirrors tags/lists already rendered in the same tab (e.g., no `Chemistry & Synergy` box repeating desires/turn-offs/act preferences).
   - **Never** duplicate a matching list row in a separate highlight banner (e.g., mark the active outfit row with one `.hk-chip-accent` `Worn` chip instead of adding a `Currently Wearing` banner above `Main / Duty`).
   - Hide empty optional sections unless the empty state provides an immediate user action.

2. **Strict Tab-Boundary Isolation**
   - In any tabbed panel (`role="tablist"` + `role="tabpanel"`), outer chrome holds **only** the universal identity header + tab bar.
   - Domain sections (`Classification`, `Core Attributes`, `Wardrobe`, `Routine`, `Relations`, `History`, `Intimacy`) render **strictly inside their own tab** — never pinned below the `tabpanel` across unrelated tabs (no `Civilian Classification` or `Known Wardrobe` under `Intimacy`).

3. **Uniform Collection Grammar & Balanced Packing**
   - Every item in a collection shares **one** row/chip component, **one** alignment (**left-aligned** for multi-word text — never right-aligned wrapping prose), and **one** Title Case / localized label formatter (never mix formatted core labels with raw lowercase keys like `sport:` / `swim:` in pill boxes).
   - Pack homogeneous stats into compact balanced grids or a single wrapping strip (e.g., 7 Core Attributes in one compact inline strip or balanced 4+3 grid — **never** 3 stacked headed rows leaving `LUK` alone beside 2 empty grid columns).

4. **Concise Player-Facing Copy Budget**
   - Buttons, tabs, chips, and status tags: **1–3 words**.
   - Section headers: **noun phrase only** — zero explanatory subtitle sentences under self-evident controls.
   - Meaningful character/item descriptions (e.g., concise `Bold Title — short description` trait lines) belong **inline** where the player is reading — never force the user to open a separate `?` popup window for core descriptions. Reserve click/hover disclosure (`AnchoredPopover`, `?` trigger, or `title`) strictly for rarely needed system/unlock rules and mechanical formulas.
   - Player-facing vocabulary only — strip internal engine labels (`Stage 2 • Known`, `Info Level: 3/3`, `Model 1`, `schema`, `Fog-of-War`) from normal UI (render debug indicators only when debug mode is active).

5. **Frosted-Glass Depth, Contrast, Font & Perf Stack**
   - **Depth:** Max **2 surface layers** — outer `.hk-acrylic*` shell → flat `.hk-flat-section` / `.hk-divider` / `.hk-flat-row` items (zero `bg-black/40` → `bg-black/45` → `bg-slate-950/60` box-in-box nesting).
   - **Contrast:** `text-gray-100` (headings/values), `text-gray-200` (body/rows), `text-gray-300` (**readable floor** for secondary labels); `text-gray-400` decorative/icons/placeholders only. **Never** use `text-gray-500`/`600`, `text-white/40`, `opacity-50` on copy, or hardcoded `#hex`.
   - **Font size:** `text-xs` (`12px`) minimum for readable text (`text-[11px]` only for tight numeric/badge tags; **never** `<11px`).
   - **Dynamic Shrink-to-Fit Height:** Floating panels, popovers, and sheets use `max-h-[...]` + `flex-initial min-h-0` (never forced `bottom-0` / `h-full` stretching) so short tabs shrink tightly around their content with zero empty frosted-glass void, while tall tabs clamp at `max-h` and scroll.
   - **Zero Percentage `max-h-[..%]` Inside Auto-Sized / `flex-initial` Wrappers:** Never combine `flex-initial` with `max-h-[..%]` on a stacked panel or place a `max-h-[..%]` panel inside a `flex-initial` parent — CSS clamps the card to a fraction of its own siblings and triggers premature scrollbars even when open viewport space sits below. Use `flex-1 min-h-0 flex flex-col justify-start` (`pointer-events-none`) on the rail group and `flex-initial min-h-0 pointer-events-auto` on each stacked card.
   - **Compact Status Card Packing (No Stacked `.hk-flat-row` Bloat):** Default `.hk-flat-section` (`padding-block: 0.75rem`) + `.hk-flat-row` (`padding: 0.5rem 0.625rem` per row) is for interactive hover-action lists in spacious drawers/modals, **never** for compact read-only status or right-rail cards. Use `flex items-start gap-2 text-xs leading-snug` inside `px-3 py-1.5` panels with `space-y-1` (4px) gaps, and omit `[scrollbar-gutter:stable]` on shrink-to-fit cards (reserve it for permanently scrolling feeds).
   - **Deduplicate Compound Text:** Before joining two strings with `·` (such as `posture` + `focal_point`), check prefix/containment overlap so identical lead words never repeat (e.g., never render `Kneeling · Kneeling by the padlock`).
   - **Perf & Layout:** Max **1** `backdrop-filter` per stack (outer `.hk-acrylic*` only — zero `backdrop-blur-*` inside child cards or `.map()` rows). Animate only `opacity`, `translate`, `scale`. Wrap heavy panels next to streaming prose in `React.memo`/`useMemo`. Keep LIFO `useEscapeLayer.js`, zero `overflow-x-auto`/`scroll`, and zero `truncate` on static labels across all 5 locales + `130%` `--ui-text-scale`.

---

## 2. Before / After Pattern (Wardrobe & Attributes)

```jsx
// ❌ BAD: duplicate banner, right-aligned wrapping prose, mixed lowercase pills, micro-font, box-in-box
<section className="p-2.5 bg-black/45 border border-fantasy-border/50 rounded-lg space-y-2">
  <span className="inline-block text-[10px] px-2 py-0.5 bg-emerald-950/70 text-emerald-300">
    Currently Wearing: {wearing}
  </span>
  <div className="flex justify-between gap-2">
    <span className="text-gray-400">Main / Duty:</span>
    <span className="text-right text-gray-200">{duty}</span>
  </div>
  <span className="text-[10px] px-1.5 py-0.5 bg-slate-900/80 text-slate-300">sport: {sport}</span>
</section>

// ✅ GOOD: flat section, single Worn tag, uniform left-aligned rows, Title Case labels, glass contrast
<section className="hk-flat-section space-y-1.5">
  <h3 className="text-xs font-semibold text-gray-100 uppercase tracking-wider">
    {t('social.wardrobe_header', 'Known Wardrobe')}
  </h3>
  <ul className="space-y-0.5">
    {outfits.map(({ key, label, summary, known, isWorn }) => (
      <li key={key} className="hk-flat-row items-start text-xs">
        <span className="w-20 shrink-0 text-gray-300 font-medium">{label}</span>
        <span className="min-w-0 flex-1 text-gray-200 leading-snug">
          {known ? summary : <span className="text-gray-400 italic">???</span>}
          {isWorn && <span className="hk-chip hk-chip-accent ml-2">{t('social.worn', 'Worn')}</span>}
        </span>
      </li>
    ))}
  </ul>
</section>
```

---

## 3. Automated UI Hygiene Check

Run on changed files after editing `web/src/` (add `--strict` to exit `1` on findings, or `--check-locales` to also audit `web/src/locales/en.json` for wordy helper strings and leaked jargon):

```bash
python .agents/skills/hikayat-ui-design/scripts/audit_ui_design.py --changed
python .agents/skills/hikayat-ui-design/scripts/audit_ui_design.py --path web/src/components/Sidebar/contacts/KnownWardrobeCard.jsx --json
python .agents/skills/hikayat-ui-design/scripts/audit_ui_design.py --changed --check-locales --strict
```

Also follow `hikayat-web-ui` for REST/WS contracts, 5-locale sync, ESLint, Vitest, and `web/dist/` rebuilds.

---

## 4. Rationalization Table & Red Flags

| Rationalization | Reality |
| :--- | :--- |
| "Existing dossier cards keep Wardrobe pinned below tabs, so I'll match them." | Legacy cards are the bug. Keep every domain section strictly inside its own tab. |
| "A `Currently Wearing` banner makes the active outfit pop." | It duplicates the `Main / Duty` text verbatim. Put one `Worn` chip on the matching row instead. |
| "A summary card (`Chemistry & Synergy`) helps users scan." | If it repeats tags directly below in the same tab, it IS the clutter. Make the tags scannable instead. |
| "A `grid-cols-3` split for Body / Mind / Fate keeps tiles uniform." | 3+3+1 wastes an entire row on `LUK`. Use one compact 7-stat strip or balanced grid with subtle group labels. |
| "Adding `bg-black/45` inner cards makes text sharper over glass." | Box-in-box dark scrims break Hikayat's calm frosted aesthetic and fight `.hk-utility-pane`. Use `.hk-flat-section` + `.hk-flat-row` + `text-gray-100..300`. |
| "`text-gray-500` and `text-[10px]` look sleek and secondary." | Unreadable over blurred artwork and broken in Light themes (`gray-600` inverts bright). Floor is `text-xs` + `text-gray-300`. |
| "Inline 1-sentence descriptions help players understand rules." | They feel condescending on repeat views when explaining obvious UI or system unlock rules — tuck those behind `?` tooltips. Keep meaningful character/item descriptions inline as concise `Title — short detail` lines rather than hiding them in a separate popup. |
| "Stretching floating panels to `bottom-0` / `h-full` looks aligned." | It leaves huge empty frosted-glass voids on shorter tabs (`Relations`, `History`). Use `max-h-[...]` + `flex-initial min-h-0` so panels shrink cleanly to fit content. |
| "Adding `max-h-[52%]` keeps a right-rail card from growing too tall." | On a `flex-initial` child inside a `flex-initial` wrapper, `max-h-[52%]` clamps the card against its own siblings and forces premature scrollbars even with open space below. Use `flex-1 min-h-0 flex flex-col justify-start` on the group + `flex-initial min-h-0` on each card. |
| "Reusing `.hk-flat-section` + `.hk-flat-row` keeps status cards consistent." | Those classes add `0.75rem` section and `0.5rem` row padding plus hover gutters — wasting ~22px per row in compact sidebars. Use `flex items-start gap-2 text-xs leading-snug` with `px-3 py-1.5` and `space-y-1` for read-only key/value cards. |
| "Adding `backdrop-blur-md` to cards enhances the glass look." | Nested `backdrop-filter` tanks GPU FPS and muddies contrast. `.hk-acrylic*` belongs on the outer shell only. |

**Red Flags — STOP and redesign before writing code:**
- Writing a `Currently Wearing`, `Summary`, or `Overview` block that copies strings rendered elsewhere in the same view.
- Pinning a domain card outside `tabpanel` across unrelated tabs.
- Showing `Stage 2`, `Info Level`, `Model 1`, or a full rule sentence outside a popover/tooltip or debug toggle.
- Mixing `flex justify-between text-right` rows with pill badges inside one dataset.
- Combining `flex-initial` with percentage `max-h-[..%]` on stacked rail panels, or using `[scrollbar-gutter:stable]` on compact shrink-to-fit cards.
- Putting `.hk-flat-section` / `.hk-flat-row` inside compact read-only sidebar/status cards (bloated padding) or joining overlapping phrases with `·` without deduplication.
- Typing `text-[10px]`, `text-gray-500`, `backdrop-blur-`, `bg-[#`, or a 3rd nested bordered box inside `.hk-acrylic`.
