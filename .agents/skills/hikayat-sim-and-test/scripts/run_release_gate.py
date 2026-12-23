#!/usr/bin/env python3
"""One-shot read-only release and hygiene gate for Hikayat.

Runs the full Definition-of-Done verification matrix in a single command without
mutating workspace files, staging git changes, or touching live `hikayat.db`:
  1. `scripts/static_check.py` (0 new, 0 baselined in `scripts/static_baseline.json`)
  2. `scripts/package_release.py --dry-run` (0 personal path leaks)
  3. Bundled skill checkers: `check_locale_parity.py`, `check_table_wiring.py`,
     `audit_prompt_hygiene.py`, and diagnostic `audit_route_auth.py --json`
  4. Core contract tests including `test_openapi_contract.py` (`HIKAYAT_STRICT=1`,
     unless `--skip-tests`), `web` ESLint (`npm run lint` + `npm run lint:tests`),
     and optional local `web/tests/` Vitest smoke suite when present
  5. Git hygiene (no tracked local-only gitignored files, `web/src/` vs `web/dist/` sync)
  6. Live `hikayat.db` mtime/size guard (must remain completely untouched)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[4]
LOCAL_ONLY_TRACKED_PREFIXES: Tuple[str, ...] = (
    "tests/",
    "web/tests/",
    "pytest.ini",
    "run_tests.bat",
    "launchers/run_tests.bat",
    "requirements-dev.txt",
    "scripts/run_tests.py",
    "scripts/simulate_",
    "scripts/playthrough_bot.py",
    "scripts/run_e2e_server.py",
    "web/e2e/",
    "web/playwright.config.js",
    "web/playwright-report/",
    "web/test-results/",
    "crash_reports/",
    ".desloppify/",
)
SECURITY_ROUTE_CHECKS: Tuple[str, ...] = (
    "missing-session-auth",
    "missing-user-auth",
    "weak-debug-gate",
)


def _db_fingerprint() -> Dict[str, Tuple[int, int]]:
    candidates: List[Path] = [
        REPO_ROOT / "hikayat.db",
        REPO_ROOT / "data" / "hikayat.db",
    ]
    env_db = (os.getenv("DB_PATH") or "").strip()
    if env_db:
        p = Path(env_db)
        candidates.append(p if p.is_absolute() else (REPO_ROOT / p))

    seen: set[Path] = set()
    fingerprints: Dict[str, Tuple[int, int]] = {}
    for base in candidates:
        resolved = base.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        for suffix in ("", "-wal", "-shm"):
            db_file = Path(f"{resolved}{suffix}") if suffix else resolved
            if db_file.is_file():
                st = db_file.stat()
                fingerprints[str(db_file)] = (st.st_size, st.st_mtime_ns)
    return fingerprints


def _run_cmd(
    cmd: List[str],
    env_extra: Dict[str, str] | None = None,
    timeout: int = 180,
    cwd: Path | str | None = None,
) -> Dict[str, Any]:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd or REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": -1, "summary": f"Timed out after {timeout}s"}
    combined = (proc.stdout or "").strip()
    if not combined and proc.stderr:
        combined = proc.stderr.strip()
    first_lines = [ln.strip() for ln in combined.splitlines() if ln.strip()][:3]
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "summary": " | ".join(first_lines) if first_lines else f"exit={proc.returncode}",
        "stdout": proc.stdout or "",
    }


def _run_web_lint() -> Dict[str, Any]:
    web_dir = REPO_ROOT / "web"
    npm_bin = (
        (shutil.which("npm.cmd") or shutil.which("npm"))
        if os.name == "nt"
        else shutil.which("npm")
    )
    if not npm_bin or not (web_dir / "node_modules").is_dir():
        return {"ok": True, "summary": "skipped (npm or web/node_modules missing)"}

    cmds: List[Tuple[str, List[str]]] = [("lint", [npm_bin, "run", "lint"])]
    pkg_json_path = web_dir / "package.json"
    if (web_dir / "tests").is_dir() and pkg_json_path.is_file():
        try:
            pkg_data = json.loads(pkg_json_path.read_text(encoding="utf-8"))
            if isinstance(pkg_data, dict) and "lint:tests" in (pkg_data.get("scripts") or {}):
                cmds.append(("lint:tests", [npm_bin, "run", "lint:tests"]))
        except Exception:
            pass

    summaries: List[str] = []
    all_ok = True
    for label, cmd in cmds:
        res = _run_cmd(cmd, cwd=web_dir, timeout=120)
        if res["ok"]:
            summaries.append(f"{label}=ok")
        else:
            all_ok = False
            summaries.append(f"{label}=fail ({res['summary']})")
    return {"ok": all_ok, "summary": ", ".join(summaries)}


def _run_web_tests() -> Dict[str, Any]:
    web_dir = REPO_ROOT / "web"
    web_tests_dir = web_dir / "tests"
    if not web_tests_dir.is_dir():
        return {"ok": True, "summary": "skipped (web/tests/ not present)"}
    npm_bin = (
        (shutil.which("npm.cmd") or shutil.which("npm"))
        if os.name == "nt"
        else shutil.which("npm")
    )
    if not npm_bin or not (web_dir / "node_modules").is_dir():
        return {"ok": False, "summary": "web/tests/ present but npm or web/node_modules missing"}

    pkg_json_path = web_dir / "package.json"
    web_cmd = [npm_bin, "test"]
    if pkg_json_path.is_file():
        try:
            pkg_data = json.loads(pkg_json_path.read_text(encoding="utf-8"))
            if isinstance(pkg_data, dict) and "test:agent" in (pkg_data.get("scripts") or {}):
                web_cmd = [npm_bin, "run", "test:agent"]
        except Exception:
            pass

    res = _run_cmd(web_cmd, cwd=web_dir, timeout=120)
    clean_out = re.sub(r"\x1b\[[0-9;]*m", "", res.get("stdout") or "")
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in clean_out.splitlines() if ln.strip()]
    vitest_summary = [
        ln for ln in lines if ln.startswith("Test Files ") or ln.startswith("Tests ")
    ]
    return {
        "ok": res["ok"],
        "returncode": res.get("returncode", -1),
        "summary": " | ".join(vitest_summary) if vitest_summary else res["summary"],
        "stdout": res.get("stdout", ""),
    }


def _check_baseline_empty() -> Dict[str, Any]:
    baseline = REPO_ROOT / "scripts" / "static_baseline.json"
    if not baseline.is_file():
        return {"ok": True, "summary": "No baseline file (0 baselined)."}
    try:
        data = json.loads(baseline.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "summary": f"Unreadable baseline JSON: {exc}"}
    findings = data.get("findings", data) if isinstance(data, dict) else data
    count = len(findings) if isinstance(findings, (dict, list)) else 0
    return {"ok": count == 0, "summary": f"{count} baselined finding(s) in scripts/static_baseline.json."}


def _latest_git_commit_ts(path_spec: str) -> int | None:
    res = _run_cmd(["git", "log", "-1", "--format=%ct", "--", path_spec], timeout=15)
    raw = (res.get("stdout") or "").strip()
    if res.get("ok") and raw.isdigit():
        return int(raw)
    return None


def _latest_dir_mtime_ns(dir_path: Path) -> int | None:
    if not dir_path.is_dir():
        return None
    latest: int | None = None
    for entry in dir_path.rglob("*"):
        if entry.is_file():
            mt = entry.stat().st_mtime_ns
            if latest is None or mt > latest:
                latest = mt
    return latest


def _check_git_and_dist_hygiene(require_clean: bool = False) -> Dict[str, Any]:
    tracked = _run_cmd(["git", "ls-files"], timeout=30)
    tracked_lines = [ln.strip() for ln in tracked.get("stdout", "").splitlines() if ln.strip()]
    forbidden_tracked = [
        fp
        for fp in tracked_lines
        if any(fp == pref or fp.startswith(pref) for pref in LOCAL_ONLY_TRACKED_PREFIXES)
    ]

    status = _run_cmd(["git", "status", "--short"], timeout=30)
    dirty_lines = [ln for ln in status.get("stdout", "").splitlines() if ln.strip()]
    changed_web_src = any("web/src/" in ln for ln in dirty_lines)
    changed_web_dist = any("web/dist/" in ln for ln in dirty_lines)
    dist_index = REPO_ROOT / "web" / "dist" / "index.html"
    max_src_mtime = _latest_dir_mtime_ns(REPO_ROOT / "web" / "src")
    dist_fresh_vs_src = (
        dist_index.is_file()
        and (max_src_mtime is None or dist_index.stat().st_mtime_ns >= max_src_mtime)
    )
    byte_identical_rebuild = False

    stale_dist = False
    stale_reason = ""
    if not dist_index.is_file():
        stale_dist = True
        stale_reason = "web/dist/index.html is missing (run npm run build)"
    elif changed_web_src and not dist_fresh_vs_src:
        stale_dist = True
        stale_reason = (
            "web/src/ edited after last web/dist/ build (run npm run build)"
            if changed_web_dist
            else "web/src/ modified without web/dist/ rebuild"
        )
    elif changed_web_src and not changed_web_dist:
        # Pure structural/import-only refactors can emit byte-identical Vite bundles;
        # dist_fresh_vs_src confirms npm run build ran after the latest web/src/ edit.
        byte_identical_rebuild = True
    elif not changed_web_dist:
        src_ts = _latest_git_commit_ts("web/src")
        dist_ts = _latest_git_commit_ts("web/dist")
        if src_ts is not None and dist_ts is not None and src_ts > dist_ts:
            if dist_fresh_vs_src:
                byte_identical_rebuild = True
            else:
                stale_dist = True
                stale_reason = "committed web/src/ is newer than web/dist/ (rebuild web/dist)"

    dirty_blocked = require_clean and bool(dirty_lines)
    ok = not forbidden_tracked and not stale_dist and not dirty_blocked
    notes: List[str] = [f"dirty_entries={len(dirty_lines)}"]
    if forbidden_tracked:
        notes.append(f"tracked_local_only={forbidden_tracked[:5]}")
    if byte_identical_rebuild:
        notes.append("web/dist/ verified up-to-date (byte-identical rebuild)")
    if stale_dist:
        notes.append(stale_reason)
    if dirty_blocked:
        notes.append("--require-clean blocked on dirty working tree")
    return {
        "ok": ok,
        "dirty_count": len(dirty_lines),
        "tracked_local_only": forbidden_tracked,
        "stale_web_dist": stale_dist,
        "summary": ", ".join(notes),
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Hikayat's read-only release and hygiene gate.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON scorecard.")
    parser.add_argument("--skip-tests", action="store_true", help="Skip pytest contract suite (fast static checks only).")
    parser.add_argument("--strict-auth", action="store_true", help="Fail gate if audit_route_auth.py reports any findings (including advisory docstrings).")
    parser.add_argument("--require-clean", action="store_true", help="Fail gate if working tree has uncommitted entries.")
    args = parser.parse_args(argv)

    py = sys.executable
    db_before = _db_fingerprint()
    checks: Dict[str, Dict[str, Any]] = {}

    checks["static_check"] = _run_cmd([py, "scripts/static_check.py"], timeout=180)
    checks["static_baseline_zero"] = _check_baseline_empty()
    checks["package_release_dry_run"] = _run_cmd([py, "scripts/package_release.py", "--dry-run"], timeout=60)
    checks["locale_parity"] = _run_cmd(
        [py, ".agents/skills/hikayat-scenario-and-content/scripts/check_locale_parity.py"],
        timeout=60,
    )
    checks["table_wiring"] = _run_cmd(
        [py, ".agents/skills/hikayat-db-lifecycle-checklist/scripts/check_table_wiring.py"],
        timeout=60,
    )
    checks["prompt_hygiene"] = _run_cmd(
        [py, ".agents/skills/hikayat-llm-prose-and-prompts/scripts/audit_prompt_hygiene.py"],
        timeout=60,
    )

    auth_cmd = [py, ".agents/skills/hikayat-web-ui/scripts/audit_route_auth.py", "--json"]
    if args.strict_auth:
        auth_cmd.append("--strict")
    auth_res = _run_cmd(auth_cmd, timeout=60)
    auth_count = 0
    security_count = 0
    parsed_auth = False
    try:
        auth_data = json.loads(auth_res.get("stdout") or "{}")
        if isinstance(auth_data, dict) and "findings" in auth_data:
            parsed_auth = True
            findings = auth_data.get("findings") or []
            auth_count = int(auth_data.get("finding_count", len(findings)))
            security_count = sum(1 for item in findings if item.get("check") in SECURITY_ROUTE_CHECKS)
    except Exception:
        parsed_auth = False
    advisory_count = max(0, auth_count - security_count)
    auth_ok = parsed_auth and security_count == 0 and (not args.strict_auth or auth_count == 0)
    checks["route_auth_audit"] = {
        "ok": auth_ok,
        "finding_count": auth_count,
        "security_count": security_count,
        "advisory_count": advisory_count,
        "summary": (
            f"{security_count} security, {advisory_count} advisory finding(s)"
            + (" [strict]" if args.strict_auth else "")
            if parsed_auth
            else "Failed to parse audit_route_auth.py --json output"
        ),
    }

    if not args.skip_tests:
        contract_targets = [
            "tests/contracts/test_codebase_contracts.py",
            "tests/contracts/test_agent_docs_contracts.py",
            "tests/contracts/test_five_normalized_models_cutover.py",
        ]
        openapi_test = REPO_ROOT / "tests" / "contracts" / "test_openapi_contract.py"
        if openapi_test.is_file():
            contract_targets.append("tests/contracts/test_openapi_contract.py")
        checks["contract_tests"] = _run_cmd(
            [
                py,
                "scripts/run_tests.py",
                "agent",
                *contract_targets,
            ],
            env_extra={"HIKAYAT_STRICT": "1"},
            timeout=240,
        )
        hot_path_test = REPO_ROOT / "tests" / "contracts" / "test_hot_path_budgets.py"
        if hot_path_test.is_file():
            checks["hot_path_budgets"] = _run_cmd(
                [
                    py,
                    "scripts/run_tests.py",
                    "agent",
                    "tests/contracts/test_hot_path_budgets.py",
                ],
                env_extra={"HIKAYAT_STRICT": "1"},
                timeout=120,
            )
        checks["web_lint"] = _run_web_lint()
        checks["web_tests"] = _run_web_tests()

    checks["git_and_dist_hygiene"] = _check_git_and_dist_hygiene(require_clean=args.require_clean)

    db_after = _db_fingerprint()
    db_untouched = db_before == db_after
    checks["live_db_untouched"] = {
        "ok": db_untouched,
        "summary": (
            f"live DB files untouched ({len(db_after)} tracked)"
            if db_untouched
            else f"MODIFIED: before={db_before}, after={db_after}"
        ),
    }

    # Strip bulky stdout before output.
    compact_checks: Dict[str, Dict[str, Any]] = {
        k: {key: val for key, val in v.items() if key != "stdout"}
        for k, v in checks.items()
    }
    go = all(bool(item.get("ok")) for item in compact_checks.values())
    verdict = "GO" if go else "NO-GO"
    payload = {"verdict": verdict, "ok": go, "checks": compact_checks}

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"=== Hikayat Release Gate: {verdict} ===")
        for name, item in compact_checks.items():
            mark = "PASS" if item.get("ok") else "FAIL"
            print(f"  [{mark}] {name}: {item.get('summary', '')}")

    return 0 if go else 1


if __name__ == "__main__":
    raise SystemExit(main())
