"""The web server for these tests, on a throwaway Postgres with made-up accounts: one without an email service, and one
on the next port with it, whose mails go to a list and nowhere else."""
import json
import signal
import sys
import threading
from pathlib import Path

import httpx
import uvicorn
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from desk.web import mail                       # noqa: E402
from desk.web.admin import make_account      # noqa: E402
from desk.web.app import create_app          # noqa: E402
from desk.web.config import Config           # noqa: E402
from tests.web.postgres import Postgres      # noqa: E402

PASSWORD = "correct horse battery"


def main(port: int) -> None:
    # The server raises the signal again when it has shut down: this lets the database be stopped after it.
    signal.signal(signal.SIGTERM, lambda *_: None)
    with Postgres() as url:
        app = create_app(Config(url, f"http://127.0.0.1:{port}", "made-up-secret-for-the-tests-only-0000", min_seconds=0))
        for name, team in (("Sam", "Gardeners"), ("Kim", "Cooks"), ("Lee", "Painters")):
            make_account(app.state.engine, f"{name.lower()}@example.com", PASSWORD, team, name)
        with_mail = create_app(Config(url, f"http://127.0.0.1:{port + 1}", "made-up-secret-for-the-tests-only-0000", "no-real-key", "Content Desk <content-desk@example.com>", min_seconds=0))
        sent: list[dict] = []
        mail.TRANSPORT = httpx.MockTransport(lambda r: sent.append(json.loads(r.content)) or httpx.Response(200, json={}))
        with_mail.router.routes.insert(0, APIRoute("/test/outbox", lambda: JSONResponse(sent)))
        second = uvicorn.Server(uvicorn.Config(with_mail, host="127.0.0.1", port=port + 1, log_level="warning", timeout_graceful_shutdown=2))
        thread = threading.Thread(target=second.run, daemon=True)
        thread.start()
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", timeout_graceful_shutdown=2)
        second.should_exit = True
        thread.join(5)
        app.state.engine.dispose()
        with_mail.state.engine.dispose()


if __name__ == "__main__":
    main(int(sys.argv[1]))
