#!/usr/bin/env python3
"""
Hikayat Release Packaging Utility
Creates a clean, portable zip archive of the application inside the releases/ directory.

Excludes:
- Virtual environments (venv, env, .venv)
- Compiled bytecode & caches (__pycache__, *.pyc, .pytest_cache)
- Dependency caches & binaries (node_modules, bin/cloudflared.exe)
- Runtime databases (*.db, *.db-wal, *.db-shm, etc.)
- Process locks (*.pid, *.lock) and secrets (.env)
- Temporary/scratch files and existing zip archives

Output is saved exclusively to:
  releases/hikayat-v{APP_VERSION}-clean.zip
"""
import os
import sys
import zipfile
import re

# Add project root to sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from config import APP_VERSION

EXCLUDE_DIRS = {
    'venv', 'env', 'ENV', '.venv',
    '__pycache__', '.pytest_cache',
    'node_modules', '.git', '.idea', '.vscode',
    'scratch', 'releases', 'docs', 'icon', 'backups', 'tests', 'generated_images', 'custom_fonts', '_norton_', 'reports',
    'crash_reports', 'htmlcov', '.local', 'logs', 'e2e', 'playwright-report', 'test-results'
}

EXCLUDE_EXTS = {
    '.pyc', '.pyo', '.pyd',
    '.db', '.db-wal', '.db-shm', '.db-journal', '.sqlite', '.sqlite3',
    '.zip', '.lock', '.pid', '.tmp', '.bak', '.log', '.exe',
}

EXCLUDE_EXACT_FILES = {
    '.git', '.env', '.DS_Store', 'Thumbs.db',
    'pytest.ini', 'vitest.config.js', 'run_tests.bat', 'requirements-dev.txt',
    'AGENTS.md', 'GEMINI.md', '.testmon', '.testmondata',
    'run_tests.py', 'package_release.py', 'playthrough_bot.py',
    'static_check.py', 'static_baseline.json', '.coverage',
    'playwright.config.js', 'run_e2e_server.py', 'jsconfig.json',
}


def collect_release_files(base_dir: str = BASE_DIR) -> tuple[list[tuple[str, str]], list[tuple[str, int]]]:
    files_to_pack: list[tuple[str, str]] = []
    _p_tokens = [
        bytes([97, 105, 109, 97, 110]).decode('ascii'),
        bytes([99, 58, 92, 117, 115, 101, 114, 115]).decode('ascii'),
        bytes([99, 58, 47, 117, 115, 101, 114, 115]).decode('ascii'),
    ]
    personal_info_pattern = re.compile('|'.join(re.escape(t) for t in _p_tokens), re.IGNORECASE)
    secret_or_lan_pattern = re.compile(r"(?:192\.168\.\d+\.\d+|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,})")
    violations: list[tuple[str, int]] = []

    for root, dirs, files in os.walk(base_dir):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS and not d.startswith('.')]
        for file in files:
            if file in EXCLUDE_EXACT_FILES:
                continue
            ext = os.path.splitext(file)[1].lower()
            if ext in EXCLUDE_EXTS:
                continue
            if file.startswith('.env') and file != '.env.example':
                continue
            if 'hikayat.db' in file:
                continue
            if file.startswith(('simulate_', '.testmon', 'probe_')):
                continue

            filepath = os.path.join(root, file)
            arcname = os.path.relpath(filepath, base_dir).replace(os.sep, '/')

            # Check for personal path leaks or credentials in text files
            if not file.lower().endswith(('.png', '.jpg', '.jpeg', '.webp', '.ico', '.exe', '.woff', '.woff2', '.ttf', '.otf')):
                try:
                    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                        for line_idx, line in enumerate(f, 1):
                            if personal_info_pattern.search(line) or secret_or_lan_pattern.search(line):
                                violations.append((arcname, line_idx))
                except Exception:
                    pass

            files_to_pack.append((filepath, arcname))

    return files_to_pack, violations


def package_release(dry_run: bool = False) -> str:
    releases_dir = os.path.join(BASE_DIR, "releases")
    target_zip = os.path.join(releases_dir, f"hikayat-v{APP_VERSION}-clean.zip")

    files_to_pack, violations = collect_release_files(BASE_DIR)

    if violations:
        print("[ERROR] Found potential personal info leaks in candidate files:")
        for v in violations:
            print(f"  {v[0]}:{v[1]}")
        sys.exit(1)

    print(f"[Hikayat] Identified {len(files_to_pack)} clean files for release v{APP_VERSION}.")

    if dry_run:
        print(f"[DRY-RUN] Target: {target_zip}")
        return target_zip

    os.makedirs(releases_dir, exist_ok=True)
    if os.path.exists(target_zip):
        os.remove(target_zip)

    with zipfile.ZipFile(target_zip, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for fpath, arcname in files_to_pack:
            zf.write(fpath, arcname)

    size_mb = os.path.getsize(target_zip) / (1024 * 1024)
    print(f"[SUCCESS] Packaged: {target_zip} ({size_mb:.2f} MB)")
    return target_zip


if __name__ == "__main__":
    is_dry = "--dry-run" in sys.argv
    package_release(dry_run=is_dry)
