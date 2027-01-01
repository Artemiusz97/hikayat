"""
Hikayat Web API & WebSocket Server Entrypoint.
Routes are modularized into FastAPI APIRouter modules under `api/routes/`.
"""
from __future__ import annotations

import sys
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

if sys.platform.startswith("win"):
    # Windows IOCP Proactor resilience patch:
    # Prevents client disconnections / connection resets (WinError 64 / 10054)
    # from crashing uvicorn's socket accept loop.
    try:
        from asyncio.proactor_events import _ProactorBasePipeTransport, BaseProactorEventLoop

        _orig_call_conn_lost = _ProactorBasePipeTransport._call_connection_lost
        def _safe_call_conn_lost(self, exc):
            try:
                _orig_call_conn_lost(self, exc)
            except (ConnectionResetError, OSError):
                pass
        _ProactorBasePipeTransport._call_connection_lost = _safe_call_conn_lost

        _orig_start_serving = BaseProactorEventLoop._start_serving
        def _resilient_start_serving(self, protocol_factory, sock, sslcontext=None, server=None, backlog=100, ssl_handshake_timeout=None, ssl_shutdown_timeout=None):
            def resilient_loop(f=None):
                try:
                    if f is not None:
                        try:
                            conn, addr = f.result()
                        except OSError:
                            # Client aborted / reset connection before handshake (e.g. WinError 64)
                            if not self.is_closed():
                                f = self._proactor.accept(sock)
                                f.add_done_callback(resilient_loop)
                            return
                        protocol = protocol_factory()
                        if sslcontext is not None:
                            self._make_ssl_transport(conn, protocol, sslcontext, server_side=True, extra={'peername': addr}, server=server, ssl_handshake_timeout=ssl_handshake_timeout, ssl_shutdown_timeout=ssl_shutdown_timeout)
                        else:
                            self._make_socket_transport(conn, protocol, extra={'peername': addr}, server=server)
                    if self.is_closed():
                        return
                    f = self._proactor.accept(sock)
                    f.add_done_callback(resilient_loop)
                except Exception:
                    if not self.is_closed():
                        try:
                            f = self._proactor.accept(sock)
                            f.add_done_callback(resilient_loop)
                        except Exception:
                            pass
            f = self._proactor.accept(sock)
            f.add_done_callback(resilient_loop)
        BaseProactorEventLoop._start_serving = _resilient_start_serving
    except Exception:
        pass


import logging
from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

import config
import db
from mechanics.system.concurrency import LockAcquisitionError

from api.deps import (
    serializable_action,
)
from api.security import ensure_auth_secret_loaded

_serializable_action = serializable_action
from api.routes import (
    auth_characters_router,
    inventory_merchant_router,
    adventure_router,
    codex_phone_router,
    encyclopedia_router,
    settings_ws_router,
    world_events_router,
    realty_router,
    contracts_router,
    fonts_router,
)

import argparse
import asyncio
import getpass
import http.client
import os
import secrets
import socket
import sys
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from typing import Callable, Optional
import llm_client
from bin import tunnel
from services.task_supervisor import task_supervisor

logging.basicConfig(level=logging.INFO)



def _is_no_browser_requested() -> bool:
    if "--no-browser" in sys.argv:
        return True
    return os.getenv("HIKAYAT_NO_BROWSER", "").strip().lower() in ("true", "1", "yes")


def _get_browser_target(host: str, port: int) -> tuple[str, str]:
    """Return (probe_host, browser_url) for a bound server host and port."""
    host_clean = (host or "").strip()
    if host_clean in ("", "0.0.0.0", "localhost"):
        return ("127.0.0.1", f"http://localhost:{port}")
    if host_clean == "::":
        return ("::1", f"http://localhost:{port}")
    if host_clean in ("::1", "[::1]"):
        return ("::1", f"http://[::1]:{port}")
    if ":" in host_clean and not host_clean.startswith("["):
        return (host_clean, f"http://[{host_clean}]:{port}")
    return (host_clean.strip("[]"), f"http://{host_clean}:{port}")


def _notify_startup_ready() -> None:
    """Signal the parent launcher process once lifespan startup completes."""
    port_raw = os.getenv("_HIKAYAT_READY_PORT", "").strip()
    token = os.getenv("_HIKAYAT_READY_TOKEN", "").strip()
    if not (port_raw and token and port_raw.isdigit()):
        return
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.sendto(token.encode("ascii"), ("127.0.0.1", int(port_raw)))
    except Exception:
        pass


def _wait_for_http_ready(
    probe_host: str,
    port: int,
    stop_event: threading.Event,
    timeout: float = 10.0,
) -> bool:
    """Poll the local HTTP server directly (bypassing proxies) until ready or stopped."""
    deadline = time.monotonic() + timeout
    while not stop_event.is_set() and time.monotonic() < deadline:
        conn: http.client.HTTPConnection | None = None
        try:
            conn = http.client.HTTPConnection(probe_host, port, timeout=1.0)
            conn.request("GET", "/api/server/public-url")
            resp = conn.getresponse()
            resp.read()
            if resp.status < 500:
                return not stop_event.is_set()
        except (OSError, http.client.HTTPException):
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        if stop_event.wait(0.1):
            return False
    return False


def _start_browser_auto_open(
    host: str,
    port: int,
    *,
    settle_delay: float = 0.15,
    ready_timeout: float = 120.0,
    http_timeout: float = 10.0,
) -> tuple[threading.Event, threading.Thread, socket.socket]:
    """Wait for the first lifespan-ready signal and open the default browser once."""
    ready_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    ready_sock.bind(("127.0.0.1", 0))
    ready_sock.settimeout(0.25)
    ready_port = ready_sock.getsockname()[1]
    ready_token = secrets.token_hex(16)
    os.environ["_HIKAYAT_READY_PORT"] = str(ready_port)
    os.environ["_HIKAYAT_READY_TOKEN"] = ready_token

    stop_event = threading.Event()

    def _watch_and_open() -> None:
        got_ready = False
        deadline = time.monotonic() + ready_timeout
        try:
            while not stop_event.is_set() and time.monotonic() < deadline:
                try:
                    payload, _addr = ready_sock.recvfrom(256)
                except socket.timeout:
                    continue
                except OSError:
                    return
                if payload.decode("ascii", errors="ignore") == ready_token:
                    got_ready = True
                    break
        finally:
            try:
                ready_sock.close()
            except OSError:
                pass

        if not got_ready or stop_event.is_set():
            return
        if stop_event.wait(settle_delay):
            return

        probe_host, browser_url = _get_browser_target(host, port)
        if _wait_for_http_ready(probe_host, port, stop_event, timeout=http_timeout) and not stop_event.is_set():
            try:
                opened = webbrowser.open(browser_url)
                if opened:
                    print(f"[Web UI] Opened browser at {browser_url}")
                else:
                    print(f"[Web UI] Auto-open browser did not report success; open {browser_url} manually.")
            except Exception as e:
                print(f"[Web UI] Could not automatically open browser ({e}); open {browser_url} manually.")

    thread = threading.Thread(target=_watch_and_open, name="hikayat-browser-open", daemon=True)
    thread.start()
    return (stop_event, thread, ready_sock)


def _is_share_requested() -> bool:
    if "--share" in sys.argv:
        return True
    return os.getenv("HIKAYAT_SHARE", "").lower() in ("true", "1", "yes") or os.getenv("SHARE", "").lower() in ("true", "1", "yes")


def _get_share_provider() -> str:
    for i, arg in enumerate(sys.argv):
        if arg == "--share-provider" and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
        if arg.startswith("--share-provider="):
            return arg.split("=", 1)[1]
    return os.getenv("HIKAYAT_SHARE_PROVIDER") or os.getenv("SHARE_PROVIDER") or "cloudflare"


def _get_port() -> int:
    for i, arg in enumerate(sys.argv):
        if arg in ("--port", "-p") and i + 1 < len(sys.argv):
            try:
                return int(sys.argv[i + 1])
            except ValueError:
                pass
        if arg.startswith("--port="):
            try:
                return int(arg.split("=", 1)[1])
            except ValueError:
                pass
    return int(os.getenv("PORT", "8000"))


def _launch_tunnel_sync(port: int, provider: str):
    try:
        pub_url = tunnel.start_tunnel(port=port, provider=provider)
        if provider.lower().strip() == "tailscale":
            print("\n" + "=" * 72)
            print(f"  * Hikayat Local URL:     http://localhost:{port}")
            print(f"  * Hikayat Tailscale URL: {pub_url}")
            print("=" * 72)
            print("  Private to your Tailscale network! Open this URL on any phone,")
            print("  tablet, or laptop signed into your Tailscale account.\n")
        else:
            print("\n" + "=" * 72)
            print(f"  * Hikayat Local URL:   http://localhost:{port}")
            print(f"  * Hikayat Public URL:  {pub_url}")
            print("=" * 72)
            print("  Share this public link with anyone! They can join from any phone,")
            print("  PC, or network without needing to be on the same Wi-Fi.\n")
    except Exception as e:
        print(f"\n[WARNING] Failed to establish public tunnel: {e}\n")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if task_supervisor.is_shutting_down:
        task_supervisor.reset()
    is_test_mode = os.getenv("HIKAYAT_TEST_MODE", "").strip().lower() in ("1", "true", "yes")
    if not is_test_mode:
        config.validate_runtime_config()
    await db.adb(db.init_db)
    if not is_test_mode:
        try:
            await db.adb(ensure_auth_secret_loaded)
        except Exception as e:
            print(f"[Auth] Failed to warm auth secret (non-fatal): {e}")
        try:
            pruned_guests = await db.adb(db.prune_abandoned_guests, 7)
            if pruned_guests:
                print(f"[Auth] Pruned {pruned_guests} abandoned guest account(s).")
        except Exception as e:
            print(f"[Auth] Failed to prune abandoned guests (non-fatal): {e}")
        try:
            snapshot_path = await db.adb(db.create_database_snapshot, tag="server_startup")
            print(f"[Database Snapshot] Automatic backup created at: {snapshot_path}")
        except Exception as e:
            print(f"[Database Snapshot] Failed to create startup snapshot (non-fatal): {e}")
    if _is_share_requested():
        port = _get_port()
        provider = _get_share_provider()
        loop = asyncio.get_running_loop()
        loop.run_in_executor(None, _launch_tunnel_sync, port, provider)

    # Pre-warm LLM model capability cache in background so turns have zero parameter mismatches
    if not is_test_mode:
        task_supervisor.spawn(
            llm_client.probe_all_configured_models(),
            name="probe_llm_models",
            drain_on_shutdown=False,
        )
        _notify_startup_ready()

    yield

    tunnel.stop_tunnel()
    stats = await task_supervisor.shutdown(drain_timeout=5.0, cancel_timeout=3.0)
    if not is_test_mode:
        await llm_client.close_llm_clients()
    timed_out = int((stats or {}).get("timed_out") or 0) if isinstance(stats, dict) else 0
    if timed_out > 0:
        logging.getLogger("hikayat-server").warning(
            "TaskSupervisor shutdown had %d timed-out background task(s); running PASSIVE WAL checkpoint.",
            timed_out,
        )
        await db.adb(db.shutdown_checkpoint, 2000, passive_only=True)
    else:
        await db.adb(db.shutdown_checkpoint, 2000)


app = FastAPI(title="Hikayat Web API", version=config.APP_VERSION, lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.exception_handler(LockAcquisitionError)
async def _lock_acquisition_exception_handler(
    request: Request,
    exc: LockAcquisitionError,
) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc)})

# Register domain routers
app.include_router(auth_characters_router)
app.include_router(inventory_merchant_router)
app.include_router(adventure_router)
app.include_router(codex_phone_router)
app.include_router(encyclopedia_router)
app.include_router(settings_ws_router)
app.include_router(world_events_router)
app.include_router(realty_router)
app.include_router(contracts_router)
app.include_router(fonts_router)


@app.get("/api/server/public-url")
async def get_server_public_url():
    """Returns the active public shareable link if enabled."""
    pub_url = tunnel.get_public_url()
    return {
        "is_shared": bool(pub_url),
        "public_url": pub_url,
    }


from starlette.websockets import WebSocketClose

class SafeStaticFiles(StaticFiles):
    """StaticFiles wrapper that gracefully rejects WebSocket requests instead of raising AssertionError."""
    def __init__(self, *args, default_cache_control: str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.default_cache_control = default_cache_control
    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":
            await WebSocketClose()(scope, receive, send)
            return
        await super().__call__(scope, receive, send)

    async def get_response(self, path: str, scope):
        if self.directory and path and str(path).strip() not in ("", ".", "/"):
            from mechanics.system.path_security import PathSecurityError, resolve_within_dir

            clean_req_path = str(path).lstrip("/")
            if clean_req_path and clean_req_path != ".":
                try:
                    resolve_within_dir(
                        self.directory,
                        clean_req_path,
                        must_exist=False,
                        allow_dir=True,
                        allow_dotfiles=False,
                    )
                except PathSecurityError:
                    return Response(status_code=404)
        response = await super().get_response(path, scope)
        norm = "/" + str(path or "").lstrip("/")
        if norm in ("/", "/.", "/index.html") or norm.endswith(".html"):
            response.headers["Cache-Control"] = "no-cache"
        elif norm.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif norm.startswith(("/backgrounds/", "/phone-wallpapers/", "/patterns/")):
            response.headers["Cache-Control"] = "public, max-age=86400"
        elif self.default_cache_control and response.status_code < 400:
            response.headers["Cache-Control"] = self.default_cache_control
        return response


from pathlib import Path


@app.get("/favicon.ico", include_in_schema=False)
async def favicon_ico():
    for candidate in [
        Path("web/dist/favicon.ico"),
        Path("web/public/favicon.ico"),
        Path("web/dist/favicon.svg"),
        Path("web/public/favicon.svg"),
    ]:
        if candidate.is_file():
            media_type = "image/svg+xml" if candidate.suffix.lower() == ".svg" else "image/x-icon"
            return FileResponse(candidate, media_type=media_type)
    return Response(status_code=204)


@app.get("/favicon.svg", include_in_schema=False)
async def favicon_svg():
    for candidate in [
        Path("web/dist/favicon.svg"),
        Path("web/public/favicon.svg"),
    ]:
        if candidate.is_file():
            return FileResponse(candidate, media_type="image/svg+xml")
    return Response(status_code=204)


@app.get("/manifest.webmanifest", include_in_schema=False)
async def web_manifest():
    """Serve the Web App Manifest explicitly (Vite builds with copyPublicDir=False)."""
    for candidate in [
        Path("web/dist/manifest.webmanifest"),
        Path("web/public/manifest.webmanifest"),
    ]:
        if candidate.is_file():
            return FileResponse(
                candidate,
                media_type="application/manifest+json",
                headers={"Cache-Control": "no-cache"},
            )
    return Response(status_code=404)


@app.get("/sw.js", include_in_schema=False)
async def service_worker_js():
    """Serve the PWA Service Worker explicitly (Vite builds with copyPublicDir=False)."""
    for candidate in [
        Path("web/dist/sw.js"),
        Path("web/public/sw.js"),
    ]:
        if candidate.is_file():
            return FileResponse(
                candidate,
                media_type="application/javascript",
                headers={
                    "Cache-Control": "no-cache",
                    "Service-Worker-Allowed": "/",
                },
            )
    return Response(status_code=404)


@app.get("/icon-192.png", include_in_schema=False)
async def web_icon_192():
    """Serve the 192x192 PNG PWA icon explicitly (Vite builds with copyPublicDir=False)."""
    for candidate in [
        Path("web/dist/icon-192.png"),
        Path("web/public/icon-192.png"),
    ]:
        if candidate.is_file():
            return FileResponse(
                candidate,
                media_type="image/png",
                headers={"Cache-Control": "public, max-age=86400"},
            )
    return Response(status_code=404)


@app.get("/icon-512.png", include_in_schema=False)
async def web_icon_512():
    """Serve the 512x512 PNG PWA icon explicitly (Vite builds with copyPublicDir=False)."""
    for candidate in [
        Path("web/dist/icon-512.png"),
        Path("web/public/icon-512.png"),
    ]:
        if candidate.is_file():
            return FileResponse(
                candidate,
                media_type="image/png",
                headers={"Cache-Control": "public, max-age=86400"},
            )
    return Response(status_code=404)


# Serve locally saved generated scene images
app.mount(
    "/images",
    SafeStaticFiles(
        directory=config.GENERATED_IMAGES_DIR,
        check_dir=False,
        default_cache_control="public, max-age=86400",
    ),
    name="generated_images",
)

# Serve scenario backgrounds, phone wallpapers, and theme patterns directly from web/public
# (Vite uses build.copyPublicDir = false to avoid duplicating WebP assets into web/dist)
app.mount(
    "/backgrounds",
    SafeStaticFiles(
        directory="web/public/backgrounds",
        check_dir=False,
        default_cache_control="public, max-age=86400",
    ),
    name="backgrounds",
)
app.mount(
    "/phone-wallpapers",
    SafeStaticFiles(
        directory="web/public/phone-wallpapers",
        check_dir=False,
        default_cache_control="public, max-age=86400",
    ),
    name="phone_wallpapers",
)
app.mount(
    "/patterns",
    SafeStaticFiles(
        directory="web/public/patterns",
        check_dir=False,
        default_cache_control="public, max-age=86400",
    ),
    name="patterns",
)

# Serve web frontend static bundle
app.mount("/", SafeStaticFiles(directory="web/dist", html=True), name="web")

def run_admin_cli(
    args: argparse.Namespace,
    *,
    prompt_password: Optional[Callable[[str], str]] = None,
) -> Optional[int]:
    """Handle offline account administration CLI flags before starting the web server."""
    reset_username = getattr(args, "reset_password", None)
    set_admin_username = getattr(args, "set_admin", None)
    revoke_admin_username = getattr(args, "revoke_admin", None)
    if not (reset_username or set_admin_username or revoke_admin_username):
        return None

    db.init_db()

    if reset_username:
        user = db.get_user_by_username(str(reset_username).strip())
        if user is None or int(user.get("is_guest") or 0) != 0:
            print(f"[ERROR] Registered user not found: {reset_username}", file=sys.stderr)
            return 1
        new_pw = getattr(args, "new_password", None)
        if new_pw is None:
            ask = prompt_password or getpass.getpass
            pw1 = ask("New password: ")
            pw2 = ask("Confirm new password: ")
            if pw1 != pw2:
                print("[ERROR] Passwords do not match.", file=sys.stderr)
                return 1
            new_pw = pw1
        if not isinstance(new_pw, str) or len(new_pw) < 4 or len(new_pw) > 256:
            print("[ERROR] Password must be between 4 and 256 characters.", file=sys.stderr)
            return 1
        updated = db.update_user_password(int(user["id"]), new_pw)
        if updated is None:
            print(f"[ERROR] Failed to reset password for {reset_username}", file=sys.stderr)
            return 1
        print(
            f"[OK] Password updated for '{updated['username']}' "
            f"(token_version={updated['token_version']}; all prior sessions revoked)."
        )
        return 0

    if set_admin_username:
        user = db.get_user_by_username(str(set_admin_username).strip())
        if user is None or int(user.get("is_guest") or 0) != 0:
            print(f"[ERROR] Registered user not found: {set_admin_username}", file=sys.stderr)
            return 1
        db.set_user_admin(int(user["id"]), True)
        print(f"[OK] Granted admin privileges to '{user['username']}'.")
        return 0

    if revoke_admin_username:
        user = db.get_user_by_username(str(revoke_admin_username).strip())
        if user is None or int(user.get("is_guest") or 0) != 0:
            print(f"[ERROR] Registered user not found: {revoke_admin_username}", file=sys.stderr)
            return 1
        db.set_user_admin(int(user["id"]), False)
        print(f"[OK] Revoked admin privileges from '{user['username']}'.")
        return 0

    return None


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser(description="Hikayat Web RPG Server")
    parser.add_argument("--host", type=str, default=os.getenv("HOST", "0.0.0.0"), help="Host IP to bind to")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")), help="Port number")
    parser.add_argument("--share", action="store_true", help="Generate a public Automatic1111/Forge style link")
    parser.add_argument("--share-provider", type=str, default="cloudflare", choices=["cloudflare", "tailscale", "serveo", "localhost.run", "pinggy"], help="Tunnel provider")
    parser.add_argument("--no-reload", action="store_true", help="Disable auto-reload")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open the web browser on startup")
    parser.add_argument("--reset-password", type=str, default=None, help="Reset password for a registered web username")
    parser.add_argument("--new-password", type=str, default=None, help="New password for --reset-password (skips prompt)")
    parser.add_argument("--set-admin", type=str, default=None, help="Grant admin privileges to a registered web username")
    parser.add_argument("--revoke-admin", type=str, default=None, help="Revoke admin privileges from a registered web username")
    args, _ = parser.parse_known_args()

    cli_rc = run_admin_cli(args)
    if cli_rc is not None:
        raise SystemExit(cli_rc)

    config.validate_runtime_config()

    if args.share:
        os.environ["HIKAYAT_SHARE"] = "true"
        os.environ["HIKAYAT_SHARE_PROVIDER"] = args.share_provider

    browser_stop_event: threading.Event | None = None
    browser_ready_sock: socket.socket | None = None
    if (
        not args.no_browser
        and not _is_no_browser_requested()
        and os.getenv("HIKAYAT_TEST_MODE", "").strip().lower() not in ("1", "true", "yes")
    ):
        browser_stop_event, _browser_thread, browser_ready_sock = _start_browser_auto_open(args.host, args.port)

    reload_flag = not args.no_reload
    print(f"Starting Hikayat server on http://{args.host}:{args.port} (reload={reload_flag})...")
    try:
        run_kwargs = {"host": args.host, "port": args.port, "reload": reload_flag}
        if reload_flag:
            run_kwargs["reload_excludes"] = ["data/*", "web/*", "*.db", "*.db-wal", "*.db-shm"]
        uvicorn.run("server:app", **run_kwargs)
    except OSError as err:
        win_err = getattr(err, "winerror", None)
        err_str = str(err).lower()
        if win_err in (10013, 10048) or "access permissions" in err_str or "already in use" in err_str:
            print("\n" + "=" * 72)
            print(f" [ERROR] Port {args.port} is already in use by an existing process!")
            print(f"   * If Hikayat is already running in the background, open:")
            print(f"     http://localhost:{args.port}")
            print(f"   * To launch on a different port, run:")
            print(f"     python server.py --port {args.port + 1}")
            print("=" * 72 + "\n")
            sys.exit(1)
        raise
    finally:
        if browser_stop_event is not None:
            browser_stop_event.set()
        if browser_ready_sock is not None:
            try:
                browser_ready_sock.close()
            except OSError:
                pass
        os.environ.pop("_HIKAYAT_READY_PORT", None)
        os.environ.pop("_HIKAYAT_READY_TOKEN", None)

