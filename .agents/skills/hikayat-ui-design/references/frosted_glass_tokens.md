# Hikayat Frosted-Glass Design Tokens & Primitives

Authoritative visual reference for `hikayat-ui-design`, grounded in `web/src/index.css`, `web/tailwind.config.js`, and `web/src/theme/themes.js`.

---

## 1. Frosted-Glass Surface Tiers (`web/src/index.css`)

Use **exactly one** frosted-glass surface per visual stack (outer container only):

| Class | Role | Optical Token Behavior |
| :--- | :--- | :--- |
| `.hk-acrylic` | Sidebars, floating utility panes, standard translucent panels | `oklch(var(--panel) / var(--acrylic-bg-a))`, `--acrylic-blur` (`20px`), `--acrylic-sat` (`1.4`) |
| `.hk-acrylic-reading` | Dense prose/narration surfaces (`StoryFeed`) | Higher opacity `--acrylic-reading-a`, blur `+4px` |
| `.hk-acrylic-pill` | Compact floating HUD pills & chrome chips | Lighter opacity `--acrylic-pill-a`, blur `-4px` |
| `.hk-acrylic.hk-modal-surface` / `.hk-acrylic.hk-popover` | Elevated modals and anchored popovers | High opacity `--acrylic-modal-a`, blur `+6px`; pair modals with `.hk-modal-backdrop` or `.hk-modal-scrim-frame` |

**Never** stack raw Tailwind `backdrop-blur-*` on child cards or inside `.map()` rows rendered inside `.hk-acrylic*`. Extra `backdrop-filter` layers multiply GPU composite cost and muddy text contrast.

---

## 2. Flat Inner Primitives (Zero Box-in-Box Nesting)

Inside any `.hk-acrylic*` shell, divide content with spacing, hairline dividers, and flat rows — **never** stack `bg-black/40` → `bg-black/45` → `bg-slate-950/60` bordered boxes (`.hk-utility-pane` in `web/src/index.css` already has to strip those down):

| Primitive | Purpose |
| :--- | :--- |
| `.hk-flat-section` | Vertical content section (`padding-block: 0.75rem`) for spacious drawers/modals; adjacent siblings automatically receive a `1px` top hairline divider |
| `.hk-flat-row` | Uniform horizontal interactive row (`flex`, `0.625rem` gap, `padding: 0.5rem 0.625rem`, rounded hover tint — no hard border) for drawers/modals (do **not** use inside compact read-only sidebar/status cards) |
| `.hk-divider` | Standalone `1px` horizontal hairline |
| `.hk-hover-reveal` | Reveals secondary row actions on hover/focus-within (auto-visible on touch `@media (hover: none)`) |
| `.hk-card` / `.hk-card-interactive` | Single elevated card tier inside wide pages/grids (not nested inside `.hk-card`) |
| `.hk-btn` / `.hk-btn-primary` / `.hk-btn-ghost` | Action buttons with consistent radius, padding, and focus-visible rings |
| `.hk-icon-btn` | Compact icon button (`2.25rem` min touch target; supports `.is-danger` & `aria-expanded`) |
| `.hk-chip` / `.hk-chip-accent` | Compact pill tag (`min-height: 1.375rem`, `0.75rem` font) |
| `.hk-segmented` | Segmented toggle strip (`aria-selected` / `aria-pressed`) |
| `.hk-input` / `.hk-toggle` | Theme-aware input field and binary toggle switch |

---

## 3. OKLCH Dark + Light Contrast Ladder (`web/src/theme/themes.js`, `web/tailwind.config.js`)

Hikayat's **Light schemes invert the entire neutral and status ramp** so dark-mode classes remain legible:
- `LIGHT_NEUTRAL_L`: `50..500` become deep dark ink (`L = 0.08..0.34`), while `600..950` flip to bright backgrounds (`L = 0.72..0.985`).
- `LIGHT_STATUS_SHADE`: status shades `100..500` deepen automatically (`950..700` equivalents), while `600..950` lighten.
- `[data-backdrop-tone]` automatically tunes `--acrylic-backdrop-contrast` / `--acrylic-backdrop-brightness` for `light`/`medium`/`dark` artwork behind translucent panels.

### Safe Text Ladder on Frosted Glass

| Role | Class | Notes |
| :--- | :--- | :--- |
| Headings & primary values | `text-gray-100` | Maximum legibility in both dark and light schemes |
| Body text & interactive labels | `text-gray-200` | Default for outfit lists, rows, and prose |
| Secondary labels & metadata | `text-gray-300` | **Readable text floor** on `.hk-acrylic*` glass |
| Decorative icons, dividers, placeholders | `text-gray-400` | Never use for critical labels, descriptions, or values |
| **Disallowed for readable text** | `text-gray-500`, `text-gray-600`, `text-slate-500`, `text-zinc-500`, `text-white/40`, `text-white/50`, `opacity-50` on copy | Unreadable over blurred artwork and collapses on Light themes (`gray-600` inverts to `L = 0.72`) |
| **Disallowed colors** | Hardcoded hex (`bg-[#...]`, `text-[#...]`, `border-[#...]`) | Bypasses OKLCH theme variables and breaks Light scheme inversion |

For status cues, use semantic Tailwind hues (`emerald-300`/`400`, `amber-300`/`400`, `red-300`/`400`, `cyan-300`/`400`, `purple-300`/`400`, `rose-300`/`400`) and `fantasy-accent` / `fantasy-border`.

---

## 4. Typography Floor & Performance Budget

- **Readable text floor:** `text-xs` (`12px`) minimum for all body text, row labels, descriptions, and metadata.
- **Compact numeric/badge floor:** `text-[11px]` strictly for tight pill tags, numeric counters, or tab labels.
- **Disallowed sizes:** `<11px` (`text-[10.5px]`, `text-[10px]`, `text-[9.5px]`, `text-[9px]`, `text-[8.5px]`).
- **Compositor-only motion:** Animate only `opacity`, `translate`, and `scale` using `--dur-fast` (`160ms`), `--dur` (`260ms`), `--dur-slow` (`480ms`), `--ease-out`, and `--ease-spring`.
- **Render isolation:** Memoize list/card trees rendered next to live streaming prose (`React.memo`, `useMemo`, `useCallback`) and rely on `content-visibility: auto` for long history feeds.
- **Layout hygiene:** Zero `overflow-x-auto`/`overflow-x-scroll` (ESLint error), zero `truncate` on static labels across all 5 locales (`en`, `pl`, `ms`, `de`, `zh`) + `130%` `--ui-text-scale`, and LIFO `useEscapeLayer.js` on overlays.
- **Compact read-only status cards & shrink-to-fit right rails:**
  - Use `flex items-start gap-2 text-xs leading-snug` with `space-y-1` (`4px` gap) inside `px-3 py-1.5` panels instead of `.hk-flat-section` (`0.75rem` block padding) + `.hk-flat-row` (`0.5rem 0.625rem` padding).
  - Wrap stacked rail cards in `flex-1 min-h-0 flex flex-col justify-start gap-2 pointer-events-none` and put `pointer-events-auto min-h-0 flex-initial` on each card — **never** combine `flex-initial` with percentage `max-h-[..%]` (triggers premature clipping and scrollbars when open viewport space exists).
  - Omit `[scrollbar-gutter:stable]` on compact auto-fit cards so no empty scrollbar track is reserved when content fits without scrolling (keep it only on permanently scrolling feeds).
