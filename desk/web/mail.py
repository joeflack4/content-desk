"""Mail through Resend. A mail that fails is logged without the address, and never breaks the request."""
from __future__ import annotations

import httpx

from . import log
from .config import Config

URL = "https://api.resend.com/emails"
TRANSPORT: httpx.BaseTransport | None = None      # tests put their own here


def send(cfg: Config, to: str, subject: str, body: str) -> bool:
    if not cfg.email_works:
        return False
    try:
        with httpx.Client(transport=TRANSPORT, timeout=10) as client:
            r = client.post(URL, headers={"Authorization": f"Bearer {cfg.resend_key}"}, json={"from": cfg.mail_from, "to": [to], "subject": subject, "text": body})
        if r.is_success:
            return True
        log.write("Mail wasn't sent", "ERROR", status=r.status_code)
    except Exception as e:
        log.failure(e)
    return False


def verify(cfg: Config, to: str, token: str) -> bool:
    return send(cfg, to, "Verify your email for Content Desk", f"Open this link to verify your email address. It works for 3 days.\n\n{cfg.app_url}/#/verify/{token}\n\nIf you didn't sign up, ignore this mail.\n")


def known(cfg: Config, to: str) -> bool:
    return send(cfg, to, "You already have a Content Desk account", f"Somebody, maybe you, tried to sign up with this address. You already have an account.\n\nSign in: {cfg.app_url}/#/signin\nForgot your password? {cfg.app_url}/#/forgot\n\nIf it wasn't you, ignore this mail.\n")


def reset(cfg: Config, to: str, token: str) -> bool:
    return send(cfg, to, "Set a new Content Desk password", f"Open this link to set a new password. It works for 1 hour.\n\n{cfg.app_url}/#/reset/{token}\n\nIf you didn't ask for this, ignore this mail. Your password stays as it is.\n")


def invite(cfg: Config, to: str, team: str, token: str) -> bool:
    return send(cfg, to, "You're invited to a team on Content Desk", f"You're invited to the team \"{team}\". Open this link to join. It works for 7 days.\n\n{cfg.app_url}/#/invite/{token}\n")
