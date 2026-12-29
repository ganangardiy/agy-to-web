from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Optional

from fastapi import HTTPException, Request, Response, WebSocket, status

from .config import WebConfig

SESSION_COOKIE_NAME = "agy_web_session"
_PBKDF2_ITERATIONS = 200_000


def hash_passcode(passcode: str, salt: Optional[str] = None) -> str:
    """Create a salted PBKDF2-HMAC-SHA256 hash string (`pbkdf2_sha256$<iter>$<salt>$<digest>`)."""
    use_salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        passcode.encode("utf-8"),
        use_salt.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    )
    digest = base64.urlsafe_b64encode(dk).decode("ascii")
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${use_salt}${digest}"


def verify_passcode_hash(passcode: str, stored_hash: str) -> bool:
    try:
        scheme, iter_str, salt, expected = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
    except ValueError:
        return False

    dk = hashlib.pbkdf2_hmac(
        "sha256",
        passcode.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    )
    actual = base64.urlsafe_b64encode(dk).decode("ascii")
    return hmac.compare_digest(actual, expected)


def verify_passcode(passcode: str, config: WebConfig) -> bool:
    if not config.auth_enabled:
        return True
    if config.auth_passcode_hash:
        return verify_passcode_hash(passcode, config.auth_passcode_hash)
    if config.auth_passcode:
        return hmac.compare_digest(passcode, config.auth_passcode)
    return False


def create_session_token(config: WebConfig) -> str:
    exp = int(time.time()) + config.auth_session_days * 86400
    payload = json.dumps({"sub": "owner", "exp": exp}, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(payload).decode("ascii")
    sig = hmac.new(config.auth_secret.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_session_token(token: Optional[str], config: WebConfig) -> bool:
    if not token or "." not in token:
        return False
    b64, sig = token.rsplit(".", 1)
    expected = hmac.new(
        config.auth_secret.encode("utf-8"),
        b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return False
    try:
        payload = json.loads(base64.urlsafe_b64decode(b64.encode("ascii")).decode("utf-8"))
        exp = int(payload.get("exp", 0))
    except Exception:
        return False
    return time.time() < exp


def _is_https_request(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "").lower()
    if forwarded_proto == "https":
        return True
    return request.url.scheme == "https"


def set_session_cookie(response: Response, request: Request, config: WebConfig) -> None:
    token = create_session_token(config)
    max_age = config.auth_session_days * 86400
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def is_request_authenticated(request: Request, config: WebConfig) -> bool:
    if config.setup_required:
        return False
    if not config.auth_enabled:
        return True
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if verify_session_token(cookie_token, config):
        return True
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        candidate = auth_header[7:].strip()
        if verify_session_token(candidate, config) or verify_passcode(candidate, config):
            return True
    return False


def require_auth(request: Request) -> None:
    config: WebConfig = request.app.state.config
    if config.setup_required:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Initial web setup is required.",
        )
    if not is_request_authenticated(request, config):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )


def is_websocket_authenticated(websocket: WebSocket, config: WebConfig) -> bool:
    if config.setup_required:
        return False
    if not config.auth_enabled:
        return True
    cookie_token = websocket.cookies.get(SESSION_COOKIE_NAME)
    if verify_session_token(cookie_token, config):
        return True
    query_token = websocket.query_params.get("token", "").strip()
    if query_token and (verify_session_token(query_token, config) or verify_passcode(query_token, config)):
        return True
    return False
