---
name: hikayat-web-ui
description: "Use this skill whenever developing, styling, or debugging Hikayat's React 18 Web SPA (web/) or FastAPI REST & WebSocket backend (server.py, api/)."
---

# Hikayat Web UI (React SPA & FastAPI)

Hikayat delivers its gameplay through a React 18 Web SPA (`web/`) and FastAPI REST & WebSocket backend (`server.py`, `api/`), backed by headless `services/turn_service.py`.

**REQUIRED COMPANION SKILL:** Read `hikayat-ui-design` before designing, adding, or restyling any JSX/CSS in `web/src/` (minimalism, anti-redundancy, frosted-glass primitives, OKLCH contrast, and render/GPU perf).

---

## 1. Real HTTP + WebSocket Turn Protocol (`web/src/hooks/useGameSession.js`, `web/src/hooks/session/{useSessionSocket,useTurnTransport,useSceneImagePoll}.js`)

Do **not** send turn actions over WebSockets. Hikayat separates HTTP command submission (`useTurnTransport.js`) from WebSocket real-time streaming (`useSessionSocket.js`) and deferred image polling (`useSceneImagePoll.js`):

1. **Action Submission (HTTP POST)**:
   - `submitAction()` / `runTurnRequest()` (`useTurnTransport.js`) sends `POST /api/adventure/action` (240s client timeout via `web/src/api/client.js`) with `{ session_id, user_id, choice_index, custom_action_text, direct_choice, combat_target, intent, skip_minutes, sleep_mode, is_stealth, stance, action, async_ws }` guarded by `AbortController` and session-epoch checks so late responses never overwrite a switched session.
   - When the WebSocket is open, `async_ws: true` returns `202 Accepted` immediately and resolves via WebSocket events (`STREAM_THINKING`, `STREAM_START`, `STREAM_CHUNK`, `STREAM_END`, `STREAM_ERROR`, `TURN_CANCELLED`); REST callers omitting `async_ws` retain synchronous `200`/`503`/`500` semantics.
   - `cancelTurn()` calls `POST /api/adventure/cancel` to abort an in-flight background turn task and roll back partial turn state; `GET /api/adventure/active-session/{user_id}` attaches `in_flight_turn` metadata so page refreshes restore active processing/thinking state.
   - On HTTP timeout/network error, `submitAction()` automatically recovers state via `GET /api/adventure/active-session/{user_id}`.
   - If `image_gen_enabled` is active and `scene_image_url` is not yet ready, `pollForSceneImage()` (`useSceneImagePoll.js`) polls `GET /api/adventure/session-image/{sessionId}`.

2. **Real-Time Server Push (`/ws/session/{sessionId}?user_id={userId}`)**:
   - **Client -> Server**: Only `{ type: "PING" }` (15s keepalive). Auto-reconnects after 2s on close (`useSessionSocket.js`).
   - **Server -> Client Events**:
     - `STREAM_THINKING` / `STREAM_START` / `STREAM_CHUNK` (`field`: `"outcome_narrative"` or `"next_narrative"`) / `STREAM_END` / `STREAM_RESET` / `STREAM_ERROR` / `TURN_CANCELLED`
     - `NEW_SCENE` / `UPDATE_SCENE` / `SESSION_UPDATED` / `SCENE_IMAGE` / `PHONE_MEDIA_IMAGE`
     - `STEALTH_STATE_UPDATED` (`stealth_state`, `stealth_badge`)
     - `WORLD_PULSE_SYNC` / `REALTY_STATE_SYNC` / `CONTRACTS_STATE_SYNC` / `ACCOUNT_DELETED` / `HEARTBEAT`

---

## 2. FastAPI Routers (`server.py`, `api/`)

### FastAPI Backend (`api/`, `api/routes/`)
- `api/routes/adventure/` (`routes_session.py`, `routes_turn.py`, `locations.py`, `routes_academics.py`, `desire_room.py`, `enrichment.py`, `in_flight.py`): Session lifecycle (`/api/adventure/start`, `/action`, `/end`, `/active-session/{uid}`, `/session-image/{sid}`), High School Academics, interactive Desire Room sandbox, turn enrichment (`active_dialogue_social`, `player_excitement`, `intimate_micro_state`), and in-flight turn recovery.
- `api/routes/codex_phone/` (`common.py`, `party.py`, `lorebook.py`, `contacts.py`, `factions.py`, `quests.py`, `phone.py`): Contacts dossier (`/api/contacts/{sid}`), lorebook & commitments (`/api/lorebook/{sid}`), quests/bounties/clue deduction (`/api/quests/{sid}/...`), factions HQ (`/api/factions/{sid}/...`), and Smartphone/PeerPulse (`/api/phone/{sid}/...`).
- `api/routes/inventory_merchant.py`: Inventory inspector (`vs_equipped` deltas, `[GEAR_JSON]`/`[CONSUMABLE_JSON]` stripping, Key Item drop protection, `POST /api/inventory/swap-hands`, `POST /api/inventory/quick-belt/pin`, `POST /api/inventory/use`, mid-combat HTTP 400 armor lock), spatially gated merchant shop/buy/sell/sell-bulk/buyback/Pyrrhic haggle/Read-Only Closed Mode (deprecated rumor 410), and workshops (`GET /api/merchant/{session_id}/workshop`, `POST /api/merchant/workshop/upgrade`, `POST /api/merchant/workshop/spellcraft`).
- `api/routes/encyclopedia.py`: `GET /api/codex/encyclopedia` (operator-gated folklore debug + Model 1 Fog-of-War) and `GET /api/codex/bestiary` (all-scenario dual-layer bestiary + Model 1 archive toggle).
- Additional domain routers: `api/routes/contracts.py`, `api/routes/fonts.py`, `api/routes/realty.py`, and `api/routes/world_events.py`.
- `api/routes/auth_characters.py`: Local accounts, guest auth, account management, character creation, session-scoped `GET /api/character/{user_id}?session_id=`, `POST /api/character/allocate`, `POST /api/character/respec`, `POST /api/character/{user_id}/spells/pin`, `POST /api/character/{user_id}/awakening/reattune`, starter gear regeneration, switching, and deletion.
- `api/routes/settings_ws.py` & `api/deps.py`: User settings, debug sandbox (`GET/POST /api/debug/{uid}`, `/api/settings/debug/telemetry`), WebSocket endpoint, and `ConnectionManager`.
- **Auth & Scope Rule (`api/security.py`)**: Session-scoped routes must verify `verify_session_participant`, user-scoped routes must verify `verify_user_access`, and privileged/debug endpoints must gate on `is_strict_auth_context(request)` (never `is_share_mode_active()`). Keep handler docstrings as the **first** statement before auth checks. Audit routes with `python .agents/skills/hikayat-web-ui/scripts/audit_route_auth.py`.
- **Serialization Rule**: Always convert `CheckResult` objects via `api/deps.py` (`serializable_action()`; `server._serializable_action` compatibility alias) before returning JSON or calling `ws.send_json()`.

---

## 3. React SPA Structure, Styling & i18n (`web/`)

**REQUIRED COMPANION SKILL:** Read `hikayat-ui-design` for visual hierarchy, anti-redundancy, tab-boundary isolation, frosted-glass `.hk-*` primitives, dark/light contrast, and font/GPU budgets before editing `web/src/` JSX/CSS.

- **Views (`web/src/views/`)**: `AuthView.jsx`, `DashboardView.jsx`, `GameView.jsx` (decomposed with `GameViewModals.jsx`, `GameLeftDrawerContent.jsx`, `GameTopLeftControls.jsx`).
- **Key Components (`web/src/components/`)** — representative, not exhaustive; list the directory for the current set:
  - `Sidebar/`: `WorldOutcomeSidebar.jsx`, `TacticalActionDock.jsx`, `academics/` (`AcademicsTab.jsx`), `outcome/` (`LatestOutcomeCard.jsx`, `PlayerExcitementCard.jsx`, `PresentNpcsCard.jsx`), `codex/` (`CodexPanel.jsx`, `Codex{Characters,Factions,Agenda,Lore}Tab.jsx`, `BestiarySubTab.jsx`, `EncyclopediaSubTab.jsx`, `WorldPulseLoreSubTab.jsx`), `contacts/` (`ContactsPanel.jsx`, `NpcDossierBody.jsx`, `NpcProfileSideCard.jsx`), `quests/` (`QuestLogPanel.jsx`), `character/` (`CharacterSheet.jsx`, `CoreAttributeModals.jsx`, `CharacterGrimoireSection.jsx`, `InventoryPanel.jsx`, `BackpackTab.jsx`, `EquipmentTab.jsx`, `EquipmentSlotTile.jsx`, `EquippableTray.jsx`, `EquipmentExpandedModal.jsx`, `PartyWidget.jsx`).
  - `ActionPanel/` (`ActionPanel.jsx`, `ActionChoiceCard.jsx`, `ChoiceList.jsx` with color-coded social categories & dialogue filter chips, `CombatDeckGrid.jsx`, `EnemyTacticalCard.jsx`, `DesireRoomControlBar.jsx`, `DesireRoomTunePopover.jsx`, `IntimateMicroStateStrip.jsx`, `OddsBreakdownBadge.jsx` incl. amber Pyrrhic success tier & 5-segment check strip, `SchoolClassBanner.jsx`), `Common/` (shared chrome, `BackdropSwitcher.jsx`, `ScenarioBackdrop.jsx`, theme/language switchers, `MotionPrimitives.jsx`, `ConfirmDialog.jsx`), & `StoryFeed/` (`StoryFeed.jsx`, `HistoryCard.jsx`, `ChapterDividerBanner.jsx`, `CheckBreakdownPopover.jsx`, `CombatInitiativeRail.jsx`, `CombatModifiersStrip.jsx`, `CombatReportCard.jsx`, `SceneImageCard.jsx`).
  - `Modals/` (`EmbarkationModal.jsx` + `embarkation/StartingHookPicker.jsx` 2-step wizard, `CharacterCreatorModal.jsx`, `MainMenuSubModals.jsx`, `MerchantModal.jsx` + `merchant/{MerchantHeader,MerchantBuyTab,MerchantSellTab,MerchantBuybackTab,NearbyDistrictFooter,merchantUtils}`, `WorkshopPanel.jsx` + `workshop/{WorkshopEnchantSection,WorkshopReforgePanel,WorkshopSpellcraftSection}.jsx`, `QuickBeltPopover.jsx`, `SavesModal.jsx`, `SettingsModal.jsx` + `settings/SettingsNarrationTab.jsx` with `normal`/`adaptive`/`natural` defaults, `WorldMapModal.jsx`, `TimeSkipModal.jsx`, etc.), `Phone/PhoneModal.jsx` (`usePhone{Social,Commerce}Controllers.js`, `PhonePhotoLightbox.jsx`).
  - **Shared UI Hooks & Utilities**: `web/src/hooks/useEscapeLayer.js` for LIFO Escape dismissal on modals/lightboxes, and `web/src/utils/{equipmentLabels,magicLabels}.js`.
- **Tailwind Theme (`web/tailwind.config.js`)** — values below are a snapshot; confirm in the config before relying on exact hex codes:
  - Surfaces & Borders: `bg-fantasy-dark` (`#0f0f13`), `bg-fantasy-panel` (`#1a1a24`), `border-fantasy-border` (`#2d2d3f`).
  - Accents & Vitals: `text-fantasy-accent` (`#c9a25e`), `hover:text-fantasy-accent-hover` (`#e3b86b`), `health` (`#e53935`), `mana` (`#1e88e5`), `stamina` (`#43a047`).
  - Fonts & Icons: `font-rpg` (`Cinzel`), `font-sans` (`Inter`), icons from `lucide-react`.
- **5-Locale Sync**: Add every new UI string via `useTranslation()` (`react-i18next`) across all 5 files in `web/src/locales/{en,pl,ms,de,zh}.json`.
- **Layout Hygiene (No Horizontal Scrollbars or Truncated Labels)**:
  - Never add `overflow-x-auto` or `overflow-x-scroll` in `web/src/` JSX (enforced by `web/eslint.config.js` `no-restricted-syntax` and layout tests in `web/tests/`). Widen containers (`max-w-4xl`–`max-w-6xl`), use `flex-wrap`, or use responsive grids instead of forcing horizontal scrollbars.
  - Never apply `truncate` / `text-ellipsis` to static UI labels (tabs, buttons, menu items, headers); allow wrapping (`leading-snug`) or size the container so labels fit in full across all 5 languages (`en`, `pl`, `ms`, `de`, `zh`) and elevated `--ui-text-scale` (up to `130%`). Reserve `truncate` strictly for unbounded user/dynamic text paired with a full `title` attribute or secondary reveal.
  - Verify modal tablists and desktop menus in real viewports via `web/e2e/` (`scrollWidth <= clientWidth` and single-row tab alignment).

---

## 4. Build, Dev & Browser Verification

- **Dev Mode**: Run `python server.py` (port `8000`) + `cd web && npm run dev` (Vite port `5173`, proxying `/api` and `/ws` to `8000`).
- **Standalone Production Sync**: `server.py` serves compiled static files from `web/dist`. **Always run `cd web && npm run lint && npm test && npm run build`** (plus `npm run lint:tests` when editing local-only `web/tests/`, configured via `web/vitest.config.js`) after modifying `web/src/` and include rebuilt `web/dist/` so standalone `run_web.bat` reflects your UI changes!
- **Verification**:
  - Frontend smoke suite (Vitest + React Testing Library in local-only `web/tests/`):
    ```bash
    cd web && npm run lint && npm run lint:tests && npm test
    ```
  - Route auth & API contract checks:
    ```bash
    python .agents/skills/hikayat-web-ui/scripts/audit_route_auth.py
    python scripts/run_tests.py agent tests/api/test_web_api.py tests/contracts/test_codebase_contracts.py
    ```
  - Live DOM/CSS/network inspection: Use the `chrome-devtools-mcp` tools (`navigate_page`, `take_snapshot`, `get_css_styles`, `list_console_messages`, `list_network_requests`).

---

## 5. Common Mistakes & Red Flags
- **Missing route/debug auth**: Adding `{session_id}` routes without `verify_session_participant` or gating debug endpoints on `is_share_mode_active()` instead of `is_strict_auth_context(request)`.
- **Displaced handler docstrings**: Placing `await verify_user_access(...)` *before* a FastAPI handler's triple-quoted docstring turns `handler.__doc__` into `None`.
- **`window.location.reload()` or stale races in React**: Never reload the browser in `ActionPanel.jsx` / views; use state updates + `useTurnTransport.js` / `useAuth.js` abort + epoch guards.
- **Skipping `useEscapeLayer.js`**: Building new modals with raw `keydown` listeners instead of `useEscapeLayer.js` breaks stacked Escape dismissal.
- **Forgetting `web/dist/` sync**: Editing `web/src/` without `npm run lint && npm run build` leaves `server.py` serving stale frontend bundles.
- **Horizontal scrollbars or `truncate` on UI chrome**: Adding `overflow-x-auto` or truncating tab/menu labels instead of sizing or wrapping cleanly breaks ESLint (`web/eslint.config.js`), layout tests in `web/tests/`, and non-English (`pl`, `ms`, `de`) UI legibility.
