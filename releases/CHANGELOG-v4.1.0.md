# Hikayat Release Changelog — v4.1.0

**Release Date:** 2026-12-06  
**Type:** Minor Release — Wave 1 Web-Native UX, Living Prose, Save Freedom & Audio/PWA  
**Schema Version:** `user_version = 66` *(Zero SQLite migrations; zero new npm or pip dependencies)*

---

## 🌟 Overview

Hikayat **v4.1.0** delivers **Wave 1** of the post-Discord web-native expansion across four sequential phases, removing legacy character/slot limits designed around Discord UI constraints while keeping core turn resolution deterministic, backwards-compatible with v4.0.0 databases, and strictly isolated behind auth/privacy boundaries.

---

## 🚀 Key Enhancements & Hardening

### Phase 1 — Keyboard Ergonomics, `Ctrl+K` Command Palette, Action Lenses & Zen Focus
- **Global Hotkeys (`web/src/hooks/useGameHotkeys.js`, `HotkeysCheatSheetModal.jsx`, `GameView.jsx`)**: Immediate `1–9` choice triggers, `/` to expand and focus Custom Action, `Shift+R` retry confirmation, `M`/`E`/`P`/`I`/`C`/`H` panel toggles, `F` Zen Focus toggle, and `?` cheat-sheet dialog—all respecting input focus, `useEscapeLayer`, and `waitingForParty`.
- **4-Section `Ctrl+K` Omnibar (`CommandPaletteModal.jsx`, `fuzzySearch.js`)**: Fuzzy search across current choices, modal/navigation actions, live entities (NPCs, locations, items, spells), and quick audio/visual toggles.
- **Action Lenses, Hover Odds & Zen Focus (`actionLens.js`, `OddsBreakdownBadge.jsx`, `ActionPanel.jsx`, `useCustomActionDraft.js`)**: Optional `All` / `Quest` / `Social` / `Room & Props` / `Travel` filter pills when `>= 6` non-combat choices exist, hover/focus odds popovers, `hikayat_draft_v1_${session.id}` draft auto-persistence with 15-entry Up-Arrow recall, and desktop Zen Focus hiding side rails with an exit pill.
- **Choice Pipeline Cap Lift (`game_engine/choices_cleaner/{pipeline,ordering,hybrid,stems}.py`, `api/deps.py`)**: Raised choice cap from `25`/`22` to `40` (preserving essential quest/NPC/room options) and label cap from `190` to `320` characters with word-boundary ellipsis.

### Phase 2 — Living Hypertext Prose, Skill-Check Breakdown & History Filters
- **Interactive Skill-Check Breakdown (`mechanics/system/skill_check.py`, `services/turn/prepare.py`, `api/deps.py`, `CheckBreakdownPopover.jsx`, `HistoryCard.jsx`)**: Clickable check outcome badges display `base_stat` + deterministic bonuses vs. DC along a 0–100% Crit Fail / Fail / Success / Crit Success strip with optional sweep-needle reveal (`prefers-reduced-motion` and `show_percentages` aware) and legacy history fallback.
- **CJK-Safe Discovery-Gated Hypertext Links (`proseEntityLinker.js`, `EntityQuickPeekPopover.jsx`, `HistoryCard.jsx`)**: Preserves interactive `<ref>` links and auto-links first entity occurrences per paragraph (Unicode boundaries for Latin, substring matching for CJK), opening a strictly read-only, discovery-gated `EntityQuickPeekPopover` with 1-click panel jumps.
- **Turn History Filters (`TurnHistoryModal.jsx`)**: Added `All` / `Skill Checks` / `Crits` / `Failures` filter chips and matched-query text highlighting.

### Phase 3 — Save Freedom, Auto-Checkpoints, Portable `.hikayat.json` & Illustrated Storybooks
- **50 Manual Slots + 10 Rolling Auto-Checkpoints (`db/sessions/saves.py`, `services/turn/resolve.py`, `api/routes/adventure/routes_session.py`, `SavesModal.jsx`)**: Raised manual cap from `6` to `50` slots alongside a separate FIFO ring of `10` host-only `autosave:<trigger>_t<turn>` slots (`chapter`, `boss`, `realm`, `periodic` opt-in), with idempotent overwrite on `retry_narration` and search/tab UI in `SavesModal.jsx`.
- **Portable `.hikayat.json` Export & Hardened Import (`db/sessions/saves.py`, `api/routes/adventure/routes_session.py`)**: Stream-capped `15 MB` export/import supporting same-character slot import or new-character creation with strict child-table whitelisting, `/images/` containment checks, integer bounds & boolean rejection, vitals clamping on load, `_origin_session_ids` scrubbing, and scenario-mismatch protection.
- **Illustrated HTML & Zero-Dependency EPUB3 Storybooks (`services/storybook_export.py`, `web/src/utils/chronicleExport.js`)**: Upgraded client exports (Markdown, `@media print` Illustrated HTML with `<canvas>` scene art downscaling and Chronicle Tapestry slides) and added stdlib-zipfile backend EPUB3 generation with optional image embedding (`?include_images=1|0`), XML 1.0 control-char stripping, and prose tag sanitization.

### Phase 4 — Tactile Audio SFX, Sentence-Chunked Web TTS, Docked Phone & Offline PWA
- **Web Audio SFX & Web Speech TTS (`audioEngine.js`, `speechNarrator.js`, `SettingsModal.jsx`)**: Zero-dependency procedural SFX engine with lazy suspended-context resume and mute/volume controls; sentence-chunked Web Speech API narrator with 5-language voice matching and `"Play All from Here"` continuous queue.
- **Docked Split-Screen Phone & Live Notifications (`PhoneModal.jsx`, `PhoneNotificationToast.jsx`, `GameView.jsx`, `ActionPanel.jsx`)**: Docked phone mode on desktop/ultrawide keeps `ActionPanel` unlocked except during DM sends, locks DM sends while turns stream/process, and surfaces DM/gossip toast notifications with 1-click navigation.
- **Offline PWA, Share-Mode Fail-Closed Store & Privacy-Safe Web Notifications (`web/public/sw.js`, `server.py`, `web/vite.config.js`, `offlineChronicleStore.js`, `OfflineChronicleModal.jsx`, `useAuth.js`, `App.jsx`, `webNotifications.js`, `useTabTurnNotification.js`)**: Explicit FastAPI `/sw.js` route with network-first static caching (bypassing `/api/*` and `/ws/*`), `user_id`-keyed IndexedDB Offline Chronicle Reader (fail-closed until `/api/auth/config` resolves, disabled/purged in Share Mode, cleared on logout and 401/403/404 boot revocation), and privacy-safe background tab notifications with `2,362` verified 5-locale keys.

---

## 🔒 Audit Hardening Summary
- Enforced pre-stream actor token checks on `POST /api/saves/import`, strict bounded integer & non-boolean validation before DB writes, `load_adventure_slot` vital clamping against `max_hp`/`max_mp`, and explicit-session character matching in `save_auto_checkpoint`.
- Stripped illegal XML 1.0 control bytes from EPUB3 XML/XHTML documents and hardened stray HTML/JSON tag removal (`<svg/onload=...>`, `[DIGITAL_JSON]`, `[QUEST_JSON]`).
- Resolved frontend concurrency and UI edge cases: fail-closed `authConfigLoaded` Share Mode gate, IndexedDB wipe on expired-token boot 401/403/404, non-bursting suspended `AudioContext` SFX handling, active `'canceled'`/`'interrupted'` TTS state cleanup, failed/cancelled turn replay suppression, `isStreaming` guards on `Shift+R`/Retry, toast timer cleanup on session switch, `rightRailTab`-aware DM toast suppression, and clean `zen-exit-pill` docked phone restoration.

---

## 📦 Distribution Notes
- **Schema Compatibility:** `user_version` remains `66`; upgrades cleanly over `v4.0.0` databases with zero schema alterations.
- **Clean Release Target:** Built with `npm run build` (`web/dist/`), verified against `static_check.py`, `run_release_gate.py --strict-auth` (`GO`), and `package_release.py --dry-run` (`hikayat-v4.1.0-clean.zip`).
