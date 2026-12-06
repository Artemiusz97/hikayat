# Hikayat Release Changelog — v4.1.1

**Release Date:** 2026-12-07  
**Type:** Patch Release — Seasonal Themes, Interactive Canvas Effects, Settings Reorganization, Layout Hygiene & Documentation Refresh  
**Schema Version:** `user_version = 66` *(Zero SQLite migrations; zero new runtime pip/npm dependencies)*

---

## 🌟 Overview

Hikayat **v4.1.1** refines the Web SPA introduced in v4.1.0 with two new interactive seasonal themes (**Halloween** and **Chinese New Year**), a grouped **15-theme** selector, viewport-locked surface pattern synchronization, cleaner Settings tabs (**Audio**, **Shortcuts**, **Others**), enforced zero-horizontal-scrollbar / untruncated layout hygiene across all 5 languages, and refreshed `v4.1.1` documentation with zero legacy Discord references.

---

## 🚀 Key Enhancements & Polish

### Seasonal Themes & Grouped Theme Switcher (`web/src/theme/themes.js`, `ThemeSwitcher.jsx`, `web/src/index.css`)
- **Halloween & Chinese New Year (`halloween`, `cny`)**: Added two dark `manualOnly` OKLCH seasonal themes featuring atmospheric multi-stop glows, etched SVG surface motifs (jack-o'-lantern/candy/ghost accents for Halloween; firecracker/angpao/lantern motifs and shimmering 24K gold typography accents for Chinese New Year), and `prefers-reduced-motion` safeguards.
- **3-Category Theme Organization (`THEME_GROUPS`)**: Grouped all **15 OKLCH themes** cleanly under **Scenarios** (`8`), **Signature** (`3`: *Liquid Crystal*, *Obsidian Fluid*, *Pimped Out*), and **Seasonal** (`4`: *Sakura*, *Halloween*, *Christmas*, *Chinese New Year*) in `ThemeSwitcher.jsx` with localized group headers.

### Interactive Hybrid Canvas Particle Effects (`themeParticleEffects.js`, `ThemeParticlesOverlay.jsx`, `App.jsx`)
- **Ambient + Pointer-Interactive Effects (`INTERACTIVE_VARIANTS`)**: Extended `ThemeParticlesOverlay.jsx` (`z-30`, `pointer-events-none`) with ambient Halloween bats/wisps + pointer-move spectral trails & bursts, and Chinese New Year floating sky lanterns/gold dust + firework spark trails & click bursts (`MAX_INTERACTIVE_PARTICLES = 72`), center reading-band dimming, `prefers-reduced-motion` opt-out, and `visibilitychange` pause/reset.
- **Unified Variant Map (`PARTICLE_THEME_VARIANTS`)**: Centralized theme-to-particle mapping in `App.jsx` across `christmas`, `sakura`, `midas`, `halloween`, and `cny`.

### Viewport-Locked Pattern Sync & Modal Scrim Readability (`viewportPatternSync.js`, `ThemeProvider.jsx`, `MotionPrimitives.jsx`, `web/src/index.css`)
- **Seamless Viewport Pattern Grid**: Added registered `@property --hk-pattern-x` / `--hk-pattern-y` CSS lengths and `startViewportPatternSync()` (batched DOM reads/writes via rAF + `ResizeObserver`) so patterned acrylic panels, reading panes, pills, and popovers stay aligned to the global viewport grid during scrolling and resizing; scaled Sakura, Christmas, Halloween, and CNY pattern tiles to `960px 336px`.
- **Consistent Modal & Scrim Polish**: Introduced `--modal-backdrop-bg`, `--modal-backdrop-blur`, `--acrylic-modal-a`, `.hk-modal-backdrop-blur`, `.hk-modal-scrim-frame`, `.hk-modal-surface`, and `.hk-modal-backdrop-deep` across `MotionPrimitives.jsx`, `ChronicleTapestryModal.jsx`, `EntityContractsModal.jsx`, `WorldMapModal.jsx`, `PhoneModal.jsx`, `SceneImageCard.jsx`, and `GameView.jsx` drawers/sheets.

### Settings Modal Reorganization & Hotkey Toggle (`SettingsModal.jsx`, `SettingsAudioTab.jsx`, `SettingsShortcutsTab.jsx`, `SettingsOthersTab.jsx`, `SettingsInterfaceTab.jsx`, `HotkeysCheatSheetModal.jsx`, `UiPreferencesProvider.jsx`, `GameMenu.jsx`, `GameView.jsx`, `GameViewModals.jsx`, `DashboardView.jsx`)
- **Focused Audio, Shortcuts & Others Tabs**: Replaced `SettingsAudioTtsSection.jsx` and streamlined `SettingsInterfaceTab.jsx` by promoting **`Audio`** (`SettingsAudioTab.jsx`), **`Shortcuts`** (`SettingsShortcutsTab.jsx` sharing `ShortcutsReferenceGrid` with `HotkeysCheatSheetModal.jsx` plus persisted `hotkeysEnabled` toggle), and **`Others`** (`SettingsOthersTab.jsx` consolidating Chronicle Markdown, Illustrated HTML, EPUB3, and `.hikayat.json` portable save exports, background web alerts, and IndexedDB offline cache clearing) into dedicated Settings tabs.
- **Accessibility & Clean Navigation**: Added `role="tabpanel"` and `aria-labelledby="settings-tab-<id>"` bindings in `SettingsModal.jsx`, wrapped tabs cleanly via `flex-wrap`, passed `session`, `character`, `tapestry`, and `onOpenSaves` from `GameViewModals.jsx` / `DashboardView.jsx`, decluttered `GameMenu.jsx`, and routed shortcut help (`?` / Command Palette) directly to Settings ➔ Shortcuts.

### UI Layout Hygiene, 5-Locale Parity & Documentation Refresh (`web/eslint.config.js`, `AGENTS.md`, `README.md`, `web/src/locales/{en,pl,ms,de,zh}.json`)
- **Zero Horizontal Scrollbars & Untruncated Controls**: Added `no-restricted-syntax` ESLint rules in `web/eslint.config.js` prohibiting `overflow-x-auto` and `overflow-x-scroll` inside `web/src/` JSX, and removed `truncate` from static headers and menu buttons so UI text wraps cleanly across all 5 locales and up to `130%` `--ui-text-scale`.
- **5-Language Sync (`2,403` keys)**: Added `19` synchronized translation keys across `en`, `pl`, `ms`, `de`, and `zh` covering seasonal themes, theme groups, hotkey toggles, and the new Settings tabs/export descriptions.
- **Documentation Refresh (`README.md`)**: Updated `README.md` to `v4.1.1` with current engine capabilities (in-process locks, FTS5 archive search, `Idempotency-Key`, `TaskSupervisor`, `StreamingContext`, local accounts/co-op invites, Wave 1 features, Offline PWA, 15 themes, offline admin CLI recovery) and verified zero Discord references.

---

## 📦 Distribution Notes
- **Schema Compatibility:** `user_version` remains `66`; upgrades cleanly over `v4.0.0` / `v4.1.0` databases with zero schema changes.
- **Clean Production Archive:** Built with fresh `npm run build` (`web/dist/`), verified against `static_check.py`, `run_release_gate.py --strict-auth` (`GO`), Vitest, ESLint, `tsc --noEmit`, `pytest -m "unit or contract"`, UI contract checks, and packaged as `releases/hikayat-v4.1.1-clean.zip` (zero tests, zero E2E/dev runners, zero icons, zero generated images, zero custom fonts, zero `.exe` binaries, zero databases, and zero secrets or personal path leaks).
- **Full Development Backup:** Branch `backup/v4.1.1` & Tag `v4.1.1-full` (mirrored to GitHub alongside local full test/dev backup archive `data/backups/hikayat-v4.1.1-tests-backup.zip`).
