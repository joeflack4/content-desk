"""Google's side of sending in the background: makes a Cloud Task, and checks that a call is really from Google.

Off unless TASKS_QUEUE and TASKS_ACCOUNT are set. See docs/web.md, "Sending in the background"."""
from __future__ import annotations

import base64
import threading
import time
from datetime import datetime, timezone

import httpx
import jwt

from . import log
from .config import Config

METADATA = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
API = "https://cloudtasks.googleapis.com/v2/"
CERTS = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]
WINDOW = 30                 # seconds. Changes within one window share a task, due 30 to 60 seconds after each of them
TRANSPORT: httpx.BaseTransport | None = None      # tests put their own here

_lock = threading.Lock()
_token: tuple[str, float] = ("", 0)
_made: dict[tuple[str, int], int] = {}      # {(queue, team): window} that have their task, so that we don't ask again
_keys: dict[str, jwt.PyJWK] = {}            # Google's public keys, by their id
_asked = float("-inf")                      # when they were last asked for


class Unknown(Exception):
    """Google's keys can't be read now, so nothing can be said about a call."""


def client(timeout: float) -> httpx.Client:
    return httpx.Client(transport=TRANSPORT, timeout=timeout)


# ---------- making a task ----------
def access_token() -> str:
    """The server's own, from the computer it runs on. Kept until shortly before it ends."""
    global _token
    with _lock:
        if _token[1] > time.time() + 60:
            return _token[0]
    with client(1) as c:
        d = c.get(METADATA, headers={"Metadata-Flavor": "Google"}).raise_for_status().json()
    with _lock:
        _token = d["access_token"], time.time() + d["expires_in"]
    return d["access_token"]


def enqueue(cfg: Config, team: int) -> bool:
    """Has Google call this server for this team soon. Call it after a change is saved. It never raises: False if it
    couldn't, and then the daily run sends what waits.

    The task's name is the team and the current window, and Google refuses a second one with the same name. It's due at the
    end of the next window, so after every change that shares it. A name is only used during its own window, which is over
    before the task runs: so a change that comes after a run always gets a new one."""
    window = int(time.time() // WINDOW)
    if _made.get((cfg.tasks_queue, team)) == window:
        return True
    task = {"name": f"{cfg.tasks_queue}/tasks/team-{team}-{window}",
            "scheduleTime": datetime.fromtimestamp((window + 2) * WINDOW, timezone.utc).isoformat().replace("+00:00", "Z"),
            "httpRequest": {"url": f"{cfg.app_url}/api/internal/flush/{team}", "httpMethod": "POST",
                            "headers": {"Content-Type": "application/json"}, "body": base64.b64encode(b"{}").decode(),
                            "oidcToken": {"serviceAccountEmail": cfg.tasks_account, "audience": cfg.app_url}}}
    try:
        token = access_token()
        with client(1.5) as c:
            r = c.post(f"{API}{cfg.tasks_queue}/tasks", json={"task": task}, headers={"Authorization": f"Bearer {token}"})
        if r.status_code not in (200, 409):
            log.write("No task made", "WARNING", team=team, status=r.status_code)
            return False
    except Exception as e:
        log.write("No task made", "WARNING", team=team, error=type(e).__name__)
        return False
    _made[cfg.tasks_queue, team] = window
    return True


# ---------- checking a call ----------
def google_key(kid: str) -> jwt.PyJWK | None:
    """Kept for an hour. An id that isn't known asks again, but not more than once a minute."""
    global _asked
    with _lock:
        now = time.monotonic()
        if now - _asked > (3600 if kid in _keys else 60):
            _asked = now
            try:
                with client(10) as c:
                    found = {k["kid"]: jwt.PyJWK(k, algorithm="RS256") for k in c.get(CERTS).raise_for_status().json()["keys"] if k.get("kty") == "RSA"}
                _keys.clear()
                _keys.update(found)
            except (httpx.HTTPError, jwt.PyJWTError, ValueError, KeyError, TypeError) as e:
                log.write("Google's keys can't be read", "WARNING", error=type(e).__name__)
        if not _keys:
            raise Unknown
        return _keys.get(kid)


def from_google(cfg: Config, authorization: str) -> bool:
    """Whether this is a token that Google signed for our caller's account, for this server, and not long ago."""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return False
    try:
        kid = jwt.get_unverified_header(token).get("kid")
        if not isinstance(kid, str) or not (key := google_key(kid)):
            return False
        claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=cfg.app_url, issuer=ISSUERS, leeway=30,
                            options={"require": ["exp", "iat", "iss", "aud"]})
    except jwt.PyJWTError:
        return False
    return claims.get("email_verified") is True and claims.get("email") == cfg.tasks_account
