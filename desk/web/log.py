"""One JSON line for each request and event, as Google Cloud Logging reads it. Only ids: no address, token, name or text."""
from __future__ import annotations

import json
import os
import sys
import traceback


def write(message: str, severity: str = "INFO", trace: str = "", **fields) -> None:
    line = {"severity": severity, "message": message, **fields}
    if trace := trace.split("/")[0].strip():
        project = os.environ.get("GOOGLE_CLOUD_PROJECT")
        if trace.isalnum():
            line["logging.googleapis.com/trace"] = f"projects/{project}/traces/{trace}" if project else trace
    print(json.dumps(line), file=sys.stdout, flush=True)


def request(method: str, path: str, status: int, seconds: float, trace: str = "", **ids) -> None:
    write(f"{method} {path} {status}", "ERROR" if status >= 500 else "INFO", trace,
          httpRequest={"requestMethod": method, "requestUrl": path, "status": status, "latency": f"{seconds:.3f}s"}, **ids)


def failure(e: BaseException, trace: str = "") -> None:
    """Where it broke, without the error's own words: those can hold what somebody typed."""
    where = [f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in traceback.extract_tb(e.__traceback__)][-8:]
    write(f"Failed: {type(e).__name__}", "ERROR", trace, where=where)
