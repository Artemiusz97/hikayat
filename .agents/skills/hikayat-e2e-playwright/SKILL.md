---
name: hikayat-e2e-playwright
description: "Use this skill whenever running or extending Hikayat's local-only Playwright E2E browser specs, Vitest/React Testing Library suites, deterministic E2E server LLM replay, mobile/tablet/desktop layout checks, or PWA/service-worker verification for web/."
---

# Hikayat Playwright E2E, Vitest & Browser Layout Runbook

Use this runbook for real-browser verification of Hikayat's React 18 SPA (`web/`). For REST/WS protocol and component conventions see `hikayat-web-ui`; for 5-locale and route-auth audits see `hikayat-locale-audit`.

The Playwright harness is **local-only/gitignored** (`web/e2e/`, `web/playwright.config.js`, `scripts/run_e2e_server.py`, `web/tests/`). Never `git add -f` those paths. Rebuilt `web/dist/` is tracked and must be committed after `web/src/` edits.

---

## 1. Deterministic E2E Server (`scripts/run_e2e_server.py`)

`web/playwright.config.js` launches the E2E server automatically via the repo venv Python (`venv/Scripts/python.exe` on Windows, `venv/bin/python` on POSIX):

- `testDir: './e2e'`, 1 worker, fully parallel off, `baseURL: 'http://127.0.0.1:18765'`, headless, 1366x860 viewport, webServer readiness `GET /api/auth/config`, `reuseExistingServer: false`.
- Standalone server port override: `scripts/run_e2e_server.py` honors `HIKAYAT_E2E_PORT` (default `18765`), while `web/playwright.config.js` currently hardcodes `18765` for `baseURL` and `webServer.url`.
- The server sets `HIKAYAT_TEST_MODE=1` and `HIKAYAT_STRICT=1`, opens an isolated temp DB via `db.use_temporary_db(...)`, and installs `llm_client.use_llm_handler(_e2e_llm_handler)` so every HTTP/WS scope gets deterministic replies:
  - `OpeningScene`: title `Meridian Watch Wharf`, narrative includes `Astrolabe Observatory lantern`, choices such as `Inspect the brass Astrolabe lantern closely`.
  - Turn narration: title `Astrolabe Observatory Courtyard`, next choices such as `Examine the cipher index beside the dome`.
  - Deterministic embeddings and `ActionClassification`.
- If you change those strings, update the matching assertions in `web/e2e/helpers.js` and the specs in the same change.

## 2. Running the Suites

From `web/`:

```bash
npm run test:e2e
npm run lint
npm run lint:tests
npm run test:agent
npm run build
npm run typecheck
```

- Targeted Playwright spec: `cd web && npx playwright test e2e/04_mobile_tablet_ui.spec.js` (or any spec path under `web/e2e/`).
- `npm run test:agent` runs Vitest (`web/vitest.config.js`, jsdom + threads, setup `web/tests/setup.js`) with compact dot output; `npm test` runs the full reporter.
- Static UI contract script (Node test runner): `node --test tests/frontend/ui_contracts.test.mjs` (local-only; checks JSX/locale/currency/demographics contracts).
- The one-shot release gate also runs `web/tests` via `npm run test:agent` when present: `python .agents/skills/hikayat-sim-and-test/scripts/run_release_gate.py --json`.

## 3. Spec Inventory & Helpers (`web/e2e/`)

- `web/e2e/helpers.js`:
  - `attachPageErrorGuards(page)` collects `pageerror` and `console.error` (ignoring the initial `/api/character/` 404), exposing `assertClean()` and `disallowInitialChar404()`.
  - `embarkFreshGuestSession(page, heroName, guards)` walks Guest sign-in -> character creation -> 3-step Embarkation wizard and waits for `Astrolabe Observatory lantern`.
- Specs:
  - `web/e2e/01_embark_and_turn.spec.js`: guest sign-in, character creation, embark, streamed turn resolution.
  - `web/e2e/02_palette_and_saves.spec.js`: `Ctrl+K` Archive & Chronicle search, Escape dismissal, Saves checkpoint flow.
  - `web/e2e/03_resilience_and_settings.spec.js`: Settings Telemetry KPIs, session survival across reload, Theme dialog groups and ellipsis/overflow checks.
  - `web/e2e/04_mobile_tablet_ui.spec.js`: mobile portrait 360x800 (LanguageSwitcher + SettingsModal across all 5 locales and 130% `--ui-text-scale`), mobile in-game 390x844 scroll/blur/GameMenu, tablet landscape 1024x768 & 1180x820 narration panel, desktop 1366x860 layout preservation.

## 4. Layout, i18n & PWA Rules Under Test

- **No horizontal scrollbars**: `web/eslint.config.js` bans `overflow-x-auto` / `overflow-x-scroll` literals in `web/src/**/*.{js,jsx}`; widen containers or use `flex-wrap` / responsive grids instead.
- **No truncated static labels**: keep tab/menu/button/header labels wrapping cleanly across `en`, `pl`, `ms`, `de`, `zh` and elevated `--ui-text-scale` (tested at 130%). Reserve `truncate` for dynamic user text with a title/secondary reveal.
- **Escape layers**: new modals/lightboxes must use `web/src/hooks/useEscapeLayer.js` (LIFO dismissal), not raw `keydown` listeners.
- **PWA shell**: `server.py` explicitly serves `/sw.js` (no-cache, `Service-Worker-Allowed: /`), `/manifest.webmanifest`, icons, and mounts `/backgrounds`, `/phone-wallpapers`, `/patterns` from `web/public/` (`web/vite.config.js` uses `copyPublicDir: false`). The `web/public/sw.js` `CACHE_NAME` (`hikayat-shell-v4.1`) is asserted by `tests/api/test_wave1_phase4_pwa.py`; bump both when shell assets change.
- After `web/src/` edits, always run `npm run lint && npm test && npm run build` and commit `web/dist/`.

## 5. Common Mistakes & Red Flags

- Running Playwright against a real server or live `data/hikayat.db` instead of the isolated E2E server.
- Asserting new deterministic prose without updating `scripts/run_e2e_server.py` (or vice versa).
- Leaving `attachPageErrorGuards` assertion failures unchecked, or silently accepting new `console.error` noise.
- Adding `overflow-x-auto` or `truncate` to static UI chrome, or only checking English at 100% text scale.
- Forgetting `web/dist/` rebuild after `web/src/` edits (stale bundle served by `server.py`).
- `git add -f` on local-only `web/e2e/`, `web/playwright.config.js`, `scripts/run_e2e_server.py`, or `web/tests/`.
