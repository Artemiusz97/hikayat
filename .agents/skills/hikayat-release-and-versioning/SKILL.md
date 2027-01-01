---
name: hikayat-release-and-versioning
description: "Use this skill whenever cutting a Hikayat release, bumping APP_VERSION/package version, writing or updating releases/CHANGELOG*.md, refreshing the OpenAPI snapshot, bumping the PWA service-worker cache, rebuilding web/dist, or running scripts/package_release.py and the pre-release gate."
---

# Hikayat Release, Versioning & Changelog Runbook

Follow this checklist whenever Hikayat ships a version (`v4.7.0` -> `v4.7.1`, `v4.8.0`, `v5.0.0`, ...). Release work spans Python config, npm manifests, docs, SQLite schema parity, the PWA shell, `web/dist/`, and the clean zip archive.

---

## 1. Choose the Version Bump (`releases/CHANGELOG.md`)

Hikayat uses **pre-1.0 Semantic Versioning (`0.Y.Z`)** starting from `v0.5.1` (treating legacy `v5.0.0` as the `0.5.0` baseline; historical `v1.0.0`–`v5.0.0` releases remain preserved in `releases/CHANGELOG.md`):

- **`1.0.0` (Feature-Complete)**: reserved exclusively for when Hikayat is considered feature-complete (standard `MAJOR.MINOR.PATCH` SemVer applies from `1.0.0` onward).
- **`0.Y.0` (Pre-1.0 Milestone)**: major simulation/gameplay paradigm shifts, architectural overhauls, breaking API/save/interface changes, or multi-pillar feature eras prior to `1.0.0`.
- **`0.Y.Z` (Pre-1.0 Iterative)**: new gameplay systems within the current era, targeted overhauls, content/localization expansions, UI/UX refinements, perf/concurrency hardening, and bug fixes.

## 2. Synchronize Version Strings

Update every location together:

1. `config.py` -> `APP_VERSION = "X.Y.Z"` (also feeds `server.py` FastAPI `version=config.APP_VERSION` and `scripts/package_release.py`).
2. `web/package.json` -> `"version": "X.Y.Z"`.
3. `web/package-lock.json` -> root `"version"` and `packages[""].version` (two places).
4. `README.md` -> title `# Hikayat (vX.Y.Z)` and the version badge link to `releases/CHANGELOG-vX.Y.Z.md`.
5. `releases/CHANGELOG-vX.Y.Z.md` -> new detailed release note.
6. `releases/CHANGELOG.md` -> add a row at the top of the Version History Summary table and a `### [vX.Y.Z] - YYYY-MM-DD` block under Release Details, linking to the new file.

Keep the date consistent across both changelog files.

## 3. Schema & API Contract Refresh

- **SQLite schema (`user_version`)**: if any table/column/index changed, bump `SCHEMA_MIGRATIONS` in `db/core/migrations.py` (append `(N, "migration_name", [...])`; `CURRENT_SCHEMA_VERSION` derives from the last tuple), keep `SCHEMA` in `db/core/schema.py` in exact parity with the migrated result, and follow `hikayat-db-lifecycle-checklist`.
- **OpenAPI snapshot**: if any route/request/response schema changed, refresh `tests/fixtures/openapi_snapshot.json` (local-only fixture) from the repo venv:
  ```bash
  HIKAYAT_UPDATE_OPENAPI=1 python scripts/run_tests.py agent tests/contracts/test_openapi_contract.py
  ```
  PowerShell: `$env:HIKAYAT_UPDATE_OPENAPI="1"; python scripts/run_tests.py agent tests/contracts/test_openapi_contract.py`. Never refresh blindly: review the diff for breaking removals before committing.
- **PWA shell cache**: if shipping new/changed shell assets, bump `CACHE_NAME = "hikayat-shell-v4.1"` in `web/public/sw.js` and update the assertion in `tests/api/test_wave1_phase4_pwa.py` (local-only).

## 4. Rebuild the Frontend Bundle

`server.py` serves the committed `web/dist/` bundle directly. After any `web/src/` edit (and always before a release):

```bash
cd web
npm run lint
npm run lint:tests
npm test
npm run build
```

- Commit the rebuilt `web/dist/` together with `web/src/` changes.
- `web/vite.config.js` sets `copyPublicDir: false`: `web/public/{backgrounds,phone-wallpapers,patterns}` are mounted directly by `server.py` and must stay out of `web/dist/` (package contracts assert zero `.webp` files in `web/dist/assets/`).
- Run the local-only Playwright suite when UI flows changed (`hikayat-e2e-playwright`).

## 5. Pre-Release Gate & Packaging

Use the repo venv (`venv/Scripts/python.exe` on Windows, `venv/bin/python` on POSIX) and keep `HIKAYAT_STRICT=1`:

```bash
python .agents/skills/hikayat-sim-and-test/scripts/run_release_gate.py --json
python scripts/static_check.py
python scripts/run_tests.py agent tests/contracts/test_codebase_contracts.py tests/contracts/test_agent_docs_contracts.py
python scripts/package_release.py --dry-run
```

- `run_release_gate.py` is read-only; it checks static findings, `scripts/static_baseline.json` zero-baseline, package dry-run, locale parity, table wiring, prompt hygiene, route auth, contract suites (including `tests/contracts/test_openapi_contract.py`), optional hot-path budgets, `web` ESLint (`npm run lint` + `npm run lint:tests`), Vitest, git/local-only hygiene, `web/dist/` freshness, and live DB fingerprint. Flags: `--json`, `--skip-tests`, `--strict-auth`, `--require-clean`.

### Adversarial Diff Audit (`[MoA:AUDIT]`) Before Pushing / Opening the Release PR

`run_release_gate.py` verifies deterministic contracts, lint, and tests, whereas cross-file behavioral bugs, presence/auth bypasses, save/load remapping gaps, and UI race conditions are caught by an adversarial **`[MoA:AUDIT]`** pass before opening the release PR. Suggest running one with a tailored copy-paste prompt:

- **Pre-release / PR branch audit** (replace `<prev-release-or-main>` with the target base branch):
  > `[MoA:AUDIT] Audit my branch diff against <prev-release-or-main> (mode="diff", base_ref="<prev-release-or-main>", depth="deep", include_coderabbit=true). Check Python mechanics, DB save/load & rollback parity, FastAPI auth boundaries, React state/a11y, and 5-locale consistency.`
- **Per-feature cadence:** For large releases spanning many features, recommend running `[MoA:AUDIT]` (`depth="standard"`) on uncommitted changes after each feature before committing so diffs stay within shard limits.

- Then build the clean archive:
  ```bash
  python scripts/package_release.py
  ```
  Output: `releases/hikayat-vX.Y.Z-clean.zip` (gitignored). The packager aborts on personal paths/usernames/LAN IPs/secrets and excludes `tests/`, `web/tests/`, `.agents`, `scripts/run_tests.py`, `web/e2e/`, `.exe`, DBs, and dev configs.

## 6. Common Mistakes & Red Flags

- Forgetting `web/package-lock.json`, the README badge/changelog link, or the `releases/CHANGELOG.md` summary row.
- Editing `web/src/` without `npm run build`; the gate fails on stale `web/dist/`.
- Changing `db/core/schema.py` without a matching `SCHEMA_MIGRATIONS` tuple (fresh vs migrated schema parity contract).
- Refreshing `tests/fixtures/openapi_snapshot.json` without inspecting breaking path/schema removals.
- Hardcoding a personal home path or username in any tracked file, changelog, or skill.
- `git add -f` on local-only gitignored tooling (`tests/`, `web/tests/`, `web/e2e/`, `scripts/run_tests.py`).
