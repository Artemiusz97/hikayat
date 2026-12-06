# Hikayat Release Changelog — v4.0.0

**Release Date:** 2026-12-06  
**Type:** Major Release — Web-Only Architecture Milestone  
**Milestone:** Complete Discord Bot Removal, SQLite Migration 66 & In-Process Concurrency Locks, Web-Native Local Accounts (`scrypt` + `token_version` + CLI Recovery), Public / Invite-Only Co-op (`?join=<code>` + Host Controls), Multi-Tab Sync, Mobile PWA, Tab Turn Notifications & Chronicle `.md` Export

---

## 🌟 Overview

Hikayat **v4.0.0** marks a major architectural shift from dual-channel (Discord + Web) delivery to a streamlined, self-hosted **Web-only** tabletop RPG application. Removing the legacy Discord bot (`cogs/`, `bot.py`, `run_bot.bat`, `discord.py`) eliminated `~24,280` lines of delivery coupling while introducing full Web-native local accounts (`scrypt` password hashing, guest conversion, monotonic `token_version` revocation, admin remote-debug gating, and offline CLI administration), **SQLite Schema Migration 66**, lock-free in-process turn mutual exclusion (`db/core/locks.py`), one-click `?join=<code>` co-op invite links with Host/Public lobby controls, cross-tab authentication sync, a Mobile PWA manifest, background-tab turn notifications, and 1-click Chronicle `.md` story export across all 5 languages.

> **Preserved Legacy Milestone:** **v3.11.0** remains preserved intact on branches `release/v3.11.0` and `backup/v3.11.0`, annotated tag `v3.11.0-full`, and archive `releases/hikayat-v3.11.0-clean.zip` as the final dual-channel (**Discord + Web**) baseline.

---

## 🚀 Key Enhancements & Fixes

### 1. Discord Bot Removal, Dead-Code Pruning & Modernization (`cogs/`, `bot.py`, `config.py`, `game_engine/`, `mechanics/`, `localization/`)
- **Discord Delivery Removal (`db9826f`)**: Deleted `cogs/` (37 files), `bot.py`, and `run_bot.bat`, removed `discord.py>=2.4.0` from `requirements.txt`, removed `DISCORD_TOKEN` / `_parse_channel_ids` / `ALLOWED_CHANNEL_IDS` / `DISALLOWED_CHANNEL_IDS` / `is_channel_allowed` / `require_discord` from `config.py` and `server.py`, documented `HIKAYAT_AUTH_SECRET` and `HIKAYAT_INVITE_CODE` in `.env.example`, and cleaned Discord references from `scripts/static_check.py`, `scripts/package_release.py`, `README.md`, `DIRECTORY_MAP.md`, and `.agents/` skills.
- **Dead Embed, Prompt & Locale Pruning (`game_engine/prompts/`, `mechanics/intimacy/`, `localization/`)**: Simplified `game_engine/prompts/system_prompts.py` and `game_engine/prompts/context.py` by removing `CHOICES_STYLE_INSTRUCTIONS` and Discord embed framing, removed dead helpers `format_persona_embed_fields` and `format_compact_discord_meter` while preserving non-Discord intimacy helpers, and pruned `cogs/`-only keys cleanly across all 5 Python locales (`en`, `pl`, `ms`, `zh`, `de`).

### 2. SQLite Migration 66 & In-Process Concurrency Locks (`db/`, `mechanics/system/concurrency.py`)
- **Migration 66 (`web_only_v4_accounts_and_cleanup_v66` in `db/core/schema.py`, `migrations.py`, `migrations_backfills.py`, `registry.py`)**:
  - Added global tables `users` (with case-insensitive unique `username`, `display_name`, `password_hash`, `is_guest`, `is_admin`, `token_version`) and `server_meta`.
  - Appended `invite_code` and `is_public` (with `idx_sessions_invite_code`) to `sessions`.
  - Executed `_migrate_web_only_v4_cleanup_v66(conn)` to drop `discord_users` and `session_locks` and remove obsolete columns (`sessions.{channel_id,choices_style,combat_ui_style}` and `user_settings.{choices_style,combat_ui_style}`) via `PRAGMA table_info`-guarded `ALTER TABLE ... DROP COLUMN`, while preserving `result_display` and full backwards compatibility when loading legacy save slots in `db/sessions/saves.py`.
  - Updated declarative registry parity to `53` `SCHEMA` tables, `44` `SessionTableSpec` tables, and `11` `GLOBAL_TABLES`.
- **In-Process Lock Registry (`db/core/locks.py`, `db/core/connection.py`, `mechanics/system/concurrency.py`)**: Replaced SQLite `session_locks` table polling with a thread-safe in-process lock registry (`acquire_distributed_lock`, `release_distributed_lock`, `reset_in_process_locks`), preserving `distributed_session_lock`, `distributed_user_lock`, `distributed_adventure_lock`, `acquire_background_session_lock`, and HTTP 409 `LockAcquisitionError` semantics with zero SQLite lock writes and zero executor thread hops.

### 3. Web-Native Local Accounts, `token_version` Security, Admin Access & CLI Recovery (`db/characters/users_repo.py`, `api/security.py`, `api/routes/auth_characters.py`, `server.py`)
- **Account Persistence & `scrypt` Credentials (`db/characters/users_repo.py`)**: Added stdlib `hashlib.scrypt` password hashing (unique 16-byte random salt, constant-time `hmac.compare_digest` verification), case-insensitive unique username enforcement, seamless guest-to-registered account conversion retaining all characters and saves, `is_admin` privilege helpers, `server_meta` persistence, and monotonic `token_version` session revocation.
- **Stateless Revocable HMAC Tokens & Admin Debug Gate (`api/security.py`)**: Upgraded actor tokens to `uid.ts.ver.sig` HMAC-SHA256 tokens signed with `HIKAYAT_AUTH_SECRET`, validating `token_version` against the database on HTTP and WebSocket authentication so password changes/resets and account deletions immediately revoke prior sessions, and restricting remote debug/telemetry endpoints to localhost or authenticated `is_admin == 1` users.
- **Web Auth REST API (`api/routes/auth_characters.py`)**: Replaced `/api/auth/discord` with `GET /api/auth/config`, `POST /api/auth/register` (enforcing optional `HIKAYAT_INVITE_CODE`), `POST /api/auth/login`, `POST /api/auth/guest`, `GET /api/auth/me`, `POST /api/auth/upgrade-guest`, `PATCH /api/auth/profile`, `POST /api/auth/change-password`, and `DELETE /api/auth/account`.
- **Offline Account Administration CLI (`server.py` `run_admin_cli`)**: Added `--reset-password <username>` (with `--new-password <password>` or interactive `getpass` confirmation prompt, automatically incrementing `token_version`), `--set-admin <username>`, and `--revoke-admin <username>`.

### 4. Public / Invite-Only Co-op, `?join=<code>` Links & Host Controls (`api/routes/adventure/routes_session.py`, `web/src/`)
- **Co-op Host & Member Endpoints (`api/routes/adventure/routes_session.py`)**: Added `is_public` lobby filtering (defaulting co-op runs to Invite-Only), solo capacity enforcement (`capacity: 1` for solo vs. `4` for co-op; `isCoopSession()` in `web/src/utils/session.js`), `POST /api/adventure/{session_id}/invite/regenerate`, `POST /api/adventure/{session_id}/kick`, and `POST /api/adventure/{session_id}/leave`.
- **One-Click `?join=<code>` Invite Flow (`web/src/utils/pendingJoin.js`, `App.jsx`, `AuthView.jsx`, `DashboardView.jsx`)**: Captures `?join=<code>` into `sessionStorage['hikayat_pending_join']` on mount and strips the query parameter cleanly via `history.replaceState`, carrying pending joins seamlessly through sign-in/guest auth and auto-opened character creation with React 18 StrictMode guard and localized full/expired/invalid feedback.
- **Embarks, Lobby Discovery & Party Controls (`EmbarkationModal.jsx`, `MainMenuSubModals.jsx`, `PartyWidget.jsx`, `useSessionSocket.js`, `useGameSession.js`, `GameViewModals.jsx`)**:
  - Added Invite-Only vs. Public Lobby toggle (`is_public`) for co-op embarkations and switched public lobby joins in `MultiplayerSubModal` to `lobby.invite_code || lobby.id` (compatible with `--share` tunnels) alongside `{member_count}/{capacity}` chips.
  - Upgraded `PartyWidget.jsx` with visibility indicator, `?join=` Copy Invite Link button, Host Crown badge, Host Regenerate Invite Link, Host Kick Player, and Member Leave Co-op (all gated by `ConfirmDialog`, hiding `End Adventure` for non-host co-op players).
  - Added WebSocket terminal handling for `KICKED`, `LEFT_SESSION`, `ACCOUNT_DELETED`, and close code `4003` (preventing reconnect loops) plus automatic presence member-set refresh.

### 5. Web SPA Auth, Account Management, Multi-Tab Sync, PWA & Browser Polish (`web/src/`, `server.py`)
- **Web Auth Screen & Session Synchronization (`web/src/views/AuthView.jsx`, `web/src/hooks/useAuth.js`, `web/src/hooks/useSettings.js`)**:
  - Rebuilt `AuthView.jsx` with keyboard-accessible `Sign In`, `Create Account` (probing `GET /api/auth/config` for optional invite-code gating), and `Guest` tabs, password visibility toggle, and zero Discord branding.
  - Updated `useAuth.js` to verify persisted tokens via `GET /api/auth/me` on mount (clearing invalid/revoked 4xx tokens back to `AuthView` while retaining cached state on 5xx/offline) and synchronize logins, token rotations, and logouts across open browser tabs via `window.addEventListener('storage', ...)`. Removed unused `choices_style` default from `useSettings.js`.
- **Account Settings Tab & Guest Conversion Banner (`AccountSettingsTab.jsx`, `SettingsModal.jsx`, `GuestNudgeBanner.jsx`)**:
  - Added `AccountSettingsTab` inside `SettingsModal` (`initialTab` prop) featuring Guest-to-Account upgrade (with `/api/auth/config` invite check), Display Name editor, Change Password (updating `auth_token` in place), Admin badge, Sign Out, and inline password-confirmed Account Deletion.
  - Added dismissible `GuestNudgeBanner` across `DashboardView` and `GameView` with 1-click navigation straight to the Settings Account tab.
- **Mobile PWA, Background Tab Notifications & Chronicle `.md` Export (`web/public/manifest.webmanifest`, `server.py`, `web/index.html`, `web/vite.config.js`, `useTabTurnNotification.js`, `chronicleExport.js`, `SavesModal.jsx`)**:
  - Added standalone PWA `manifest.webmanifest`, explicit FastAPI `GET /manifest.webmanifest` route (`application/manifest+json`), Vite `preview.proxy` rule, and mobile web app meta tags in `web/index.html`.
  - Added `useTabTurnNotification` updating `document.title` when the browser tab is hidden upon turn completion or co-op turn handoff and restoring automatically on focus/visibility.
  - Added 1-click **Chronicle Markdown Export (`.md`)** in `SavesModal.jsx` and the in-game menu via `web/src/utils/chronicleExport.js`, unwrapping `<ref>` tags, stripping balanced inline engine tags (`[ITEM_JSON]`, `[GEAR_JSON]`, `[SPELLBOOK_JSON]`, `[STATE_JSON]`, `[LOOT_JSON]`, `[COMBAT_JSON]`) with punctuation-spacing cleanup, and deduplicating active narrative against turn history.
- **5-Language Locale Synchronization (`web/src/locales/{en,pl,ms,de,zh}.json`)**: Pruned deleted `auth.discord_*` keys and added synchronized translations across all 5 Web languages (`2,149` verified JSON keys, `0` parity issues) with rebuilt `web/dist/`.

---

## ⚠️ Breaking Changes & Upgrade Notes
- **Discord Bot & Discord OAuth Link Removed**: `cogs/`, `bot.py`, `run_bot.bat`, `discord.py`, `DISCORD_TOKEN` / channel allowlist config vars, and `/api/auth/discord` have been removed. Users requiring the Discord bot should stay on the preserved **v3.11.0** release.
- **Automatic SQLite Migration 66**: Existing v3.x `hikayat.db` databases upgrade automatically on first startup (`db.init_db()`), migrating schema columns and dropping `discord_users` and `session_locks`. Stale v3.11 browser `localStorage['cf_user']` tokens fail `GET /api/auth/me` validation cleanly on page load and return users to the new `AuthView`.
- **Environment Variables (`.env`)**: Set `HIKAYAT_AUTH_SECRET` to preserve login tokens across server restarts, and optionally set `HIKAYAT_INVITE_CODE` to require an invite code on new registrations and guest upgrades.

---

## 📦 Distribution Packages
- **Clean Production Archive**: `releases/hikayat-v4.0.0-clean.zip` (Zero Discord bot files, zero tests, zero icon assets, zero generated images, zero user fonts, zero `.exe` binaries, zero databases, zero secrets or personal path leaks).
- **Full Development Backup**: Branches `release/v4.0.0` & `backup/v4.0.0` and Annotated Tag `v4.0.0-full`. (**v3.11.0** remains preserved on `release/v3.11.0`, `backup/v3.11.0`, and `v3.11.0-full`.)
