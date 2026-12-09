from __future__ import annotations

from collections import OrderedDict, deque
import hashlib
import hmac
import ipaddress
import math
import os
import secrets
import sys
import threading
import time
from typing import Any, Deque, Dict, List, Optional, Tuple

from fastapi import HTTPException, Request, WebSocket

from bin import tunnel
import db
from db import adb

_PROCESS_AUTH_SECRET: str = secrets.token_hex(32)
_AUTH_SECRET_LOCK = threading.Lock()
_CACHED_DB_AUTH_SECRET: Optional[Tuple[str, str]] = None

_AUTH_RATE_LOCK = threading.Lock()
_AUTH_RATE_MAX_BUCKETS = 4096
_AUTH_RATE_BUCKETS: "OrderedDict[Tuple[str, str], Deque[float]]" = OrderedDict()

_LLM_RATE_LOCK = threading.Lock()
_LLM_RATE_MAX_BUCKETS = 2048
_LLM_RATE_BUCKETS: "OrderedDict[Tuple[Any, ...], Tuple[float, float, float, float]]" = OrderedDict()

_TRUSTED_LOCAL_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})
_TAILSCALE_IPV4_NET = ipaddress.ip_network("100.64.0.0/10")
_TAILSCALE_IPV6_NET = ipaddress.ip_network("fd7a:115c:a1e0::/48")


def reset_auth_secret_cache() -> None:
    """Clear the cached DB-persisted HMAC secret (used on DB isolation switches)."""
    global _CACHED_DB_AUTH_SECRET
    with _AUTH_SECRET_LOCK:
        _CACHED_DB_AUTH_SECRET = None


def _get_auth_secret() -> bytes:
    global _CACHED_DB_AUTH_SECRET
    env_raw = (os.getenv("HIKAYAT_AUTH_SECRET") or "").strip()
    if env_raw:
        return env_raw.encode("utf-8")

    if os.getenv("HIKAYAT_TEST_MODE", "").strip().lower() in ("1", "true", "yes"):
        return _PROCESS_AUTH_SECRET.encode("utf-8")

    abs_path = os.path.abspath(str(getattr(db, "DB_PATH", "") or ""))
    with _AUTH_SECRET_LOCK:
        cached = _CACHED_DB_AUTH_SECRET
        if cached is not None and cached[0] == abs_path and cached[1]:
            return cached[1].encode("utf-8")

    try:
        secret_val = db.get_server_meta("auth_secret")
        if not secret_val:
            secret_val = db.set_server_meta("auth_secret", secrets.token_hex(32), only_if_absent=True)
        if secret_val:
            with _AUTH_SECRET_LOCK:
                _CACHED_DB_AUTH_SECRET = (abs_path, secret_val)
            return secret_val.encode("utf-8")
    except Exception:
        pass
    return _PROCESS_AUTH_SECRET.encode("utf-8")


def ensure_auth_secret_loaded() -> None:
    """Warm/persist the HMAC signing secret in `server_meta` during server startup."""
    _get_auth_secret()


def issue_actor_token(user_id: int, token_version: int = 1) -> str:
    """Issue a signed HMAC actor token carrying `uid.ts.ver.sig`."""
    uid = int(user_id)
    ver = max(1, int(token_version or 1))
    ts = int(time.time())
    payload = f"{uid}.{ts}.{ver}"
    sig = hmac.new(_get_auth_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def extract_verified_token_claims(
    token: Optional[str],
    max_age_seconds: int = 86400 * 30,
) -> Optional[Tuple[int, int]]:
    """Verify signature & expiry of `uid.ts.ver.sig` and return `(user_id, token_version)`."""
    if not token or not isinstance(token, str):
        return None
    parts = token.strip().split(".")
    if len(parts) != 4:
        return None
    uid_str, ts_str, ver_str, provided_sig = parts
    try:
        tok_uid = int(uid_str)
        tok_ts = int(ts_str)
        tok_ver = int(ver_str)
    except ValueError:
        return None
    if tok_ver < 1:
        return None
    now = int(time.time())
    if tok_ts > now + 300 or (max_age_seconds > 0 and (now - tok_ts) > max_age_seconds):
        return None
    payload = f"{tok_uid}.{tok_ts}.{tok_ver}"
    expected_sig = hmac.new(_get_auth_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        return None
    return (tok_uid, tok_ver)


def verify_actor_token(
    token: Optional[str],
    expected_user_id: int,
    max_age_seconds: int = 86400 * 30,
    expected_token_version: Optional[int] = None,
) -> bool:
    """Validate an actor token against expected `user_id` and optional `token_version`."""
    claims = extract_verified_token_claims(token, max_age_seconds=max_age_seconds)
    if claims is None:
        return False
    tok_uid, tok_ver = claims
    if tok_uid != int(expected_user_id):
        return False
    if expected_token_version is not None and tok_ver != int(expected_token_version):
        return False
    return True


def extract_verified_token_uid(
    token: Optional[str],
    max_age_seconds: int = 86400 * 30,
) -> Optional[int]:
    """Return the verified `user_id` embedded in an actor token, or None."""
    claims = extract_verified_token_claims(token, max_age_seconds=max_age_seconds)
    return claims[0] if claims is not None else None


def is_share_mode_active() -> bool:
    if "--share" in sys.argv:
        return True
    return (
        os.getenv("HIKAYAT_SHARE", "").strip().lower() in ("true", "1", "yes")
        or os.getenv("SHARE", "").strip().lower() in ("true", "1", "yes")
    )


def is_strict_auth_context(request_or_ws: Request | WebSocket | None) -> bool:
    if is_share_mode_active():
        return True
    if os.getenv("HIKAYAT_ENFORCE_AUTH", "").strip().lower() in ("true", "1", "yes"):
        return True
    if request_or_ws is None:
        return False
    headers = getattr(request_or_ws, "headers", None) or {}
    if any(headers.get(h) for h in ("cf-connecting-ip", "x-forwarded-for", "x-real-ip")):
        return True
    client = getattr(request_or_ws, "client", None)
    host = str(getattr(client, "host", "") or "").strip().lower()
    if host and host not in _TRUSTED_LOCAL_HOSTS:
        return True
    return False


def _is_tailscale_mode_enabled() -> bool:
    if os.getenv("HIKAYAT_TRUST_TAILSCALE", "").strip().lower() in ("true", "1", "yes"):
        return True
    active_provider = (tunnel.get_active_provider() or "").strip().lower()
    if active_provider:
        return active_provider == "tailscale"
    configured = (
        os.getenv("HIKAYAT_SHARE_PROVIDER")
        or os.getenv("SHARE_PROVIDER")
        or ""
    ).strip().lower()
    return configured == "tailscale"


def _header_value(headers: Any, name: str) -> str:
    if not headers:
        return ""
    val = headers.get(name) if hasattr(headers, "get") else None
    if val is None and hasattr(headers, "get"):
        val = headers.get(name.lower())
    if val is None and isinstance(headers, dict):
        target = name.lower()
        for k, v in headers.items():
            if str(k).lower() == target:
                val = v
                break
    return str(val or "").strip()


def _is_tailscale_ip(host: str) -> bool:
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (
        (isinstance(ip, ipaddress.IPv4Address) and ip in _TAILSCALE_IPV4_NET)
        or (isinstance(ip, ipaddress.IPv6Address) and ip in _TAILSCALE_IPV6_NET)
    )


def is_trusted_tailscale_request(request_or_ws: Request | WebSocket | None) -> bool:
    if request_or_ws is None or not _is_tailscale_mode_enabled():
        return False
    headers = getattr(request_or_ws, "headers", None) or {}
    if _header_value(headers, "cf-connecting-ip") or _header_value(headers, "tailscale-funnel-request"):
        return False
    client = getattr(request_or_ws, "client", None)
    host = str(getattr(client, "host", "") or "").strip().lower()
    is_ts_ip = _is_tailscale_ip(host)
    xff = _header_value(headers, "x-forwarded-for")
    xri = _header_value(headers, "x-real-ip")
    # Path A: Tailscale Serve reverse-proxied from loopback or Uvicorn ProxyHeadersMiddleware.
    if xff or xri:
        hops = [h.strip() for h in xff.split(",") if h.strip()] + ([xri] if xri else [])
        if not hops or not all(_is_tailscale_ip(h) for h in hops):
            return False
        return bool(
            (host in _TRUSTED_LOCAL_HOSTS or is_ts_ip)
            and _header_value(headers, "tailscale-user-login")
        )
    # Path B: Direct connection over the tailnet without a reverse proxy.
    if is_ts_ip:
        return True
    return False


def is_direct_localhost_origin(request_or_ws: Request | WebSocket | None) -> bool:
    """Return True strictly for direct loopback requests without proxy/tunnel headers."""
    return not is_strict_auth_context(request_or_ws)


def is_local_or_tailscale_origin(request_or_ws: Request | WebSocket | None) -> bool:
    """Return True for localhost (non-strict) contexts or verified Tailscale tailnet peers."""
    if not is_strict_auth_context(request_or_ws):
        return True
    return is_trusted_tailscale_request(request_or_ws)


def extract_client_ip(request: Request | None) -> str:
    """Resolve client IP from socket peer or forwarded headers on trusted local proxies."""
    if request is None:
        return "local"
    client = getattr(request, "client", None)
    peer_host = str(getattr(client, "host", "") or "").strip()
    headers = getattr(request, "headers", None) or {}
    if peer_host in _TRUSTED_LOCAL_HOSTS:
        active_provider = (tunnel.get_active_provider() or "").strip().lower()
        configured_provider = (
            os.getenv("HIKAYAT_SHARE_PROVIDER")
            or os.getenv("SHARE_PROVIDER")
            or ""
        ).strip().lower()
        eff_provider = active_provider or configured_provider
        if eff_provider == "cloudflare" or (is_share_mode_active() and not eff_provider):
            cf_ip = _header_value(headers, "cf-connecting-ip")
            if cf_ip:
                return cf_ip
        xff = _header_value(headers, "x-forwarded-for")
        if xff:
            hops = [h.strip() for h in xff.split(",") if h.strip()]
            if hops:
                return hops[-1]
        xri = _header_value(headers, "x-real-ip")
        if xri:
            return xri
    return peer_host or "unknown"


def check_auth_rate_limit(
    request: Request | None,
    *,
    bucket: str = "auth",
    limit: int = 15,
    window_seconds: float = 60.0,
) -> None:
    """Enforce a thread-safe bounded per-IP sliding-window rate limit on auth/join endpoints."""
    ip = extract_client_ip(request)
    key = (str(bucket or "auth"), ip)
    now = time.monotonic()
    cutoff = now - max(1.0, float(window_seconds))
    max_hits = max(1, int(limit))
    with _AUTH_RATE_LOCK:
        dq = _AUTH_RATE_BUCKETS.get(key)
        if dq is not None:
            _AUTH_RATE_BUCKETS.move_to_end(key)
        else:
            if len(_AUTH_RATE_BUCKETS) >= _AUTH_RATE_MAX_BUCKETS:
                stale_keys = [
                    k for k, q in _AUTH_RATE_BUCKETS.items() if not q or q[-1] <= cutoff
                ]
                for sk in stale_keys:
                    _AUTH_RATE_BUCKETS.pop(sk, None)
                while len(_AUTH_RATE_BUCKETS) >= _AUTH_RATE_MAX_BUCKETS:
                    _AUTH_RATE_BUCKETS.popitem(last=False)
            dq = deque()
            _AUTH_RATE_BUCKETS[key] = dq
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= max_hits:
            raise HTTPException(
                status_code=429,
                detail="Too many authentication attempts. Please try again later.",
            )
        dq.append(now)


def reset_auth_rate_limits() -> None:
    """Clear all in-memory auth rate limit buckets (used in test isolation)."""
    with _AUTH_RATE_LOCK:
        _AUTH_RATE_BUCKETS.clear()


def _evict_one_llm_bucket_locked(now: float) -> None:
    """Evict the oldest fully refilled bucket, or else the highest-ratio bucket (never dropping empty limits first)."""
    if not _LLM_RATE_BUCKETS:
        return
    best_key: Optional[Tuple[Any, ...]] = None
    best_ratio = -1.0
    for b_key, (b_tok, b_ts, b_cap, b_rate) in _LLM_RATE_BUCKETS.items():
        cap_safe = max(1.0, float(b_cap))
        refilled = min(cap_safe, float(b_tok) + max(0.0, now - float(b_ts)) * max(1e-6, float(b_rate)))
        if refilled >= cap_safe - 1e-6:
            _LLM_RATE_BUCKETS.pop(b_key, None)
            return
        ratio = refilled / cap_safe
        if best_key is None or ratio > best_ratio:
            best_key = b_key
            best_ratio = ratio
    if best_key is not None:
        _LLM_RATE_BUCKETS.pop(best_key, None)
    else:
        _LLM_RATE_BUCKETS.popitem(last=False)


def _consume_llm_buckets_locked(
    specs: List[Tuple[Tuple[Any, ...], float, float, str]],
    now: float,
) -> None:
    """Evaluate all rate buckets atomically; only deduct when every bucket has >= 1.0 token."""
    evaluated: List[Tuple[Tuple[Any, ...], float, float, float, str]] = []
    for key, cap, rate, label in specs:
        state = _LLM_RATE_BUCKETS.get(key)
        if state is not None:
            prev_tokens, prev_ts, _, _ = state
            tokens = min(cap, float(prev_tokens) + max(0.0, now - float(prev_ts)) * rate)
        else:
            tokens = cap
        evaluated.append((key, cap, rate, tokens, label))

    for key, cap, rate, tokens, label in evaluated:
        if tokens < 1.0:
            if key not in _LLM_RATE_BUCKETS and len(_LLM_RATE_BUCKETS) >= _LLM_RATE_MAX_BUCKETS:
                _evict_one_llm_bucket_locked(now)
            _LLM_RATE_BUCKETS[key] = (tokens, now, cap, rate)
            _LLM_RATE_BUCKETS.move_to_end(key)
            retry_after_sec = max(1, int(math.ceil((1.0 - tokens) / rate)))
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded for {label}. Please wait {retry_after_sec}s before retrying.",
                headers={"Retry-After": str(retry_after_sec)},
            )

    for key, cap, rate, tokens, _ in evaluated:
        if key not in _LLM_RATE_BUCKETS and len(_LLM_RATE_BUCKETS) >= _LLM_RATE_MAX_BUCKETS:
            _evict_one_llm_bucket_locked(now)
        _LLM_RATE_BUCKETS[key] = (tokens - 1.0, now, cap, rate)
        _LLM_RATE_BUCKETS.move_to_end(key)


def check_llm_rate_limit(
    request: Request | None,
    user_id: int,
    *,
    bucket: str,
    capacity: float,
    refill_per_sec: float,
) -> None:
    """Enforce per-user (+ secondary per-IP in strict/Share Mode) token-bucket rate limits."""
    force_limit = os.getenv("HIKAYAT_LLM_RATE_LIMIT", "").strip().lower() in ("1", "true", "yes")
    strict_ctx = is_strict_auth_context(request)
    if not force_limit and not strict_ctx:
        return
    try:
        raw_uid = int(user_id)
    except (TypeError, ValueError):
        raw_uid = 0
    canon_uid = int(db.resolve_canonical_user_id(raw_uid) or raw_uid) if raw_uid > 0 else raw_uid
    bucket_name = str(bucket or "turn").strip() or "turn"
    cap = max(1.0, float(capacity))
    rate = max(1e-6, float(refill_per_sec))
    specs: List[Tuple[Tuple[Any, ...], float, float, str]] = [
        (("user", bucket_name, canon_uid), cap, rate, bucket_name),
    ]
    if strict_ctx:
        client_ip = extract_client_ip(request)
        if client_ip and client_ip not in ("local", "unknown"):
            specs.append(
                (("ip", bucket_name, client_ip), max(cap * 4.0, 20.0), rate * 4.0, f"{bucket_name} (network)"),
            )
    now = time.monotonic()

    with _LLM_RATE_LOCK:
        _consume_llm_buckets_locked(specs, now)


def reset_llm_rate_limits() -> None:
    """Clear all in-memory LLM/image token-bucket states (used in test isolation)."""
    with _LLM_RATE_LOCK:
        _LLM_RATE_BUCKETS.clear()


def extract_actor_token(request_or_ws: Request | WebSocket | None) -> Optional[str]:
    if request_or_ws is None:
        return None
    headers = getattr(request_or_ws, "headers", None) or {}
    tok = headers.get("x-hikayat-token")
    if tok and str(tok).strip():
        return str(tok).strip()
    auth_hdr = headers.get("authorization") or ""
    if isinstance(auth_hdr, str) and auth_hdr.lower().startswith("bearer "):
        b_tok = auth_hdr[7:].strip()
        if b_tok:
            return b_tok
    q_params = getattr(request_or_ws, "query_params", None)
    if q_params is not None:
        q_tok = q_params.get("token")
        if q_tok and str(q_tok).strip():
            return str(q_tok).strip()
    return None


async def verify_user_access(request_or_ws: Request | WebSocket | None, user_id: int) -> int:
    uid = int(user_id)
    canonical_id = int(db.resolve_canonical_user_id(uid) or uid)
    token = extract_actor_token(request_or_ws)
    strict = is_strict_auth_context(request_or_ws)

    user_row = await adb(db.get_user_by_id, canonical_id)
    if user_row is not None:
        tok_ver = int(user_row.get("token_version") or 1)
        valid = verify_actor_token(token, uid, expected_token_version=tok_ver) or (
            canonical_id != uid and verify_actor_token(token, canonical_id, expected_token_version=tok_ver)
        )
        if not valid:
            raise HTTPException(
                status_code=401,
                detail="Authentication required or invalid actor token.",
            )
        return canonical_id

    if token is not None:
        if await adb(db.is_user_id_revoked, canonical_id):
            raise HTTPException(
                status_code=401,
                detail="Authentication required or invalid actor token.",
            )
        valid = verify_actor_token(token, uid) or (
            canonical_id != uid and verify_actor_token(token, canonical_id)
        )
        if not valid:
            raise HTTPException(
                status_code=401,
                detail="Authentication required or invalid actor token.",
            )
    elif strict:
        raise HTTPException(
            status_code=401,
            detail="Authentication required or invalid actor token.",
        )
    return canonical_id


async def require_authenticated_user(request: Request | WebSocket | None) -> Dict[str, Any]:
    """Require a valid non-revoked bearer/actor token backed by an active `users` row."""
    token = extract_actor_token(request)
    claims = extract_verified_token_claims(token)
    if claims is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required or invalid actor token.",
        )
    tok_uid, tok_ver = claims
    user_row = await adb(db.get_user_by_id, tok_uid)
    if user_row is None or int(user_row.get("token_version") or 1) != tok_ver:
        raise HTTPException(
            status_code=401,
            detail="Authentication required or invalid actor token.",
        )
    return user_row


async def verify_optional_strict_actor(request: Request | None) -> Optional[int]:
    """Enforce valid token & `token_version` when a token is provided or strict auth is active."""
    token = extract_actor_token(request)
    strict = is_strict_auth_context(request)
    if token is None and not strict:
        return None
    claims = extract_verified_token_claims(token)
    if claims is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required or invalid actor token.",
        )
    tok_uid, _ = claims
    await verify_user_access(request, tok_uid)
    return tok_uid


async def verify_debug_access(request: Request | None) -> Optional[Dict[str, Any]]:
    """Allow debug/telemetry endpoints on localhost or for authenticated `is_admin == 1` users."""
    if not is_strict_auth_context(request):
        return None
    token = extract_actor_token(request)
    claims = extract_verified_token_claims(token)
    if claims is None:
        raise HTTPException(
            status_code=403,
            detail="Debug endpoints require localhost access or an administrator account.",
        )
    tok_uid, tok_ver = claims
    user_row = await adb(db.get_user_by_id, tok_uid)
    if (
        user_row is None
        or int(user_row.get("is_guest") or 0) != 0
        or int(user_row.get("is_admin") or 0) != 1
        or int(user_row.get("token_version") or 1) != tok_ver
    ):
        raise HTTPException(
            status_code=403,
            detail="Debug endpoints require localhost access or an administrator account.",
        )
    return user_row


async def is_debug_operator(request: Request | None) -> bool:
    """Return True when the caller satisfies `verify_debug_access` (localhost or strict-auth admin)."""
    try:
        await verify_debug_access(request)
        return True
    except HTTPException:
        return False


async def resolve_debug_reveal_all(
    request: Request | None,
    settings: Optional[Dict[str, Any]],
) -> bool:
    """Return True only when `debug_reveal_all_info` is enabled AND caller is a debug operator."""
    if not bool(int((settings or {}).get("debug_reveal_all_info") or 0)):
        return False
    return await is_debug_operator(request)


async def resolve_actor_debug_reveal_all(
    request: Request | None,
    user_id: int | None,
    settings: Optional[Dict[str, Any]] = None,
) -> bool:
    """Return True only when the caller is a verified debug operator and `debug_reveal_all_info` is enabled."""
    if not await is_debug_operator(request):
        return False
    eff_settings = settings
    if eff_settings is None and user_id:
        eff_settings = await adb(db.get_settings, int(user_id))
    return bool(int((eff_settings or {}).get("debug_reveal_all_info") or 0))


def _coerce_optional_int(value: Any) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, (str, bytes)):
        text = (value.decode("utf-8", errors="ignore") if isinstance(value, bytes) else value).strip()
        if text and text.lstrip("-").isdigit():
            return int(text)
    return None


def _resolve_effective_session_uid(
    request_or_ws: Request | WebSocket | None,
    user_id: Optional[int],
    session_data: Dict[str, Any],
) -> Optional[int]:
    eff_uid = _coerce_optional_int(user_id)
    if eff_uid is not None:
        return eff_uid
    raw_tok = extract_actor_token(request_or_ws)
    if raw_tok is not None:
        tok_uid = extract_verified_token_uid(raw_tok)
        if tok_uid is None:
            raise HTTPException(status_code=401, detail="Invalid actor token.")
        return tok_uid
    if is_strict_auth_context(request_or_ws):
        raise HTTPException(status_code=401, detail="user_id and actor token are required.")
    return _coerce_optional_int(session_data.get("host_user_id"))


def _collect_allowed_session_uids(
    members: list[Any],
    session_data: Dict[str, Any],
) -> set[int]:
    allowed_ids = {int(m) for m in members if m is not None}
    for key in ("host_user_id", "turn_user_id"):
        uid_val = _coerce_optional_int(session_data.get(key))
        if uid_val is not None:
            allowed_ids.add(uid_val)
    for t_uid in (session_data.get("turn_order") or []):
        parsed_uid = _coerce_optional_int(t_uid)
        if parsed_uid is not None:
            allowed_ids.add(parsed_uid)
    return allowed_ids


def _is_direct_inproc_call(request_or_ws: Request | WebSocket | None) -> bool:
    return request_or_ws is None and not is_strict_auth_context(request_or_ws)


def _enforce_turn_ownership(
    session_data: Dict[str, Any],
    eff_uid: int,
    canonical_id: int,
) -> None:
    if str(session_data.get("mode") or "").lower() != "turn":
        return
    curr_turn_uid = db.current_turn_user_id(session_data)
    if curr_turn_uid is not None and int(curr_turn_uid) not in (eff_uid, canonical_id):
        raise HTTPException(
            status_code=403,
            detail="It is not currently your turn in this co-op session.",
        )


async def verify_session_participant(
    request_or_ws: Request | WebSocket | None,
    session_id: int,
    user_id: Optional[int] = None,
    require_turn: bool = False,
    session: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], int]:
    sess_row: Optional[Dict[str, Any]] = session if isinstance(session, dict) else await adb(db.get_session, session_id)
    if not sess_row:
        raise HTTPException(status_code=404, detail="Session not found")

    inproc = _is_direct_inproc_call(request_or_ws)
    eff_uid = _resolve_effective_session_uid(request_or_ws, user_id, sess_row)
    if eff_uid is None:
        if inproc:
            return dict(sess_row), 0
        raise HTTPException(status_code=401, detail="Could not resolve session actor.")

    canonical_id = await verify_user_access(request_or_ws, eff_uid)
    members = await adb(db.get_session_members, session_id) or []
    allowed_ids = _collect_allowed_session_uids(members, sess_row)
    if not allowed_ids and inproc:
        allowed_ids.add(eff_uid)

    if not ({eff_uid, canonical_id} & allowed_ids):
        raise HTTPException(
            status_code=403,
            detail="You are not a member of this adventure session.",
        )

    if require_turn:
        _enforce_turn_ownership(sess_row, eff_uid, canonical_id)

    return dict(sess_row), eff_uid
