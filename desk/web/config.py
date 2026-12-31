"""What the server is told by its environment."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass
class Config:
    database_url: str
    app_url: str
    secret_key: str
    resend_key: str = ""
    mail_from: str = ""
    github_app: dict | None = None  # {id, slug, client_id, client_secret, pem}: see github_app.py
    behind_proxy: bool = False      # then the sender's address is the last one in x-forwarded-for
    min_seconds: float = 1.0        # sign up and forgot password take at least this long, account or not
    tasks_queue: str = ""           # projects/…/locations/…/queues/…, for sending in the background: see tasks.py
    tasks_account: str = ""         # the service account that Google signs those calls with

    @property
    def origin(self) -> str:
        u = urlsplit(self.app_url)
        return f"{u.scheme}://{u.netloc}"

    @property
    def host(self) -> str:
        return urlsplit(self.app_url).netloc

    @property
    def secure(self) -> bool:
        return self.app_url.startswith("https://")

    @property
    def cookie(self) -> str:
        return "__Host-session" if self.secure else "session"

    @property
    def background(self) -> bool:
        return bool(self.tasks_queue and self.tasks_account)

    @property
    def email_works(self) -> bool:
        return bool(self.resend_key and self.mail_from)

    def fernet_key(self) -> bytes:
        """Any long secret will do: the key that Fernet wants is made from it."""
        return base64.urlsafe_b64encode(hashlib.sha256(self.secret_key.encode()).digest())


def database_url(given: str) -> str:
    """Hosts hand out postgres:// addresses, which SQLAlchemy would open with another driver."""
    for start in ("postgres://", "postgresql://"):
        if given.startswith(start):
            return "postgresql+psycopg://" + given[len(start):]
    return given


def from_env() -> Config:
    e = os.environ
    secret = e.get("SECRET_KEY", "")
    if len(secret) < 32:
        raise RuntimeError("SECRET_KEY has to be at least 32 characters")
    if not e.get("DATABASE_URL") or not e.get("APP_URL"):
        raise RuntimeError("Set DATABASE_URL and APP_URL")
    return Config(database_url(e["DATABASE_URL"]), e["APP_URL"].rstrip("/"), secret,
                  e.get("RESEND_API_KEY", "").strip(), e.get("MAIL_FROM", "").strip(),
                  github_app=json.loads(e["GITHUB_APP"]) if e.get("GITHUB_APP") else None,
                  behind_proxy=bool(e.get("K_SERVICE") or e.get("BEHIND_PROXY")),
                  tasks_queue=e.get("TASKS_QUEUE", "").strip(), tasks_account=e.get("TASKS_ACCOUNT", "").strip())
