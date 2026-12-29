#!/usr/bin/env python3
"""Registers the GitHub App that teams connect their repo with. Run it once, on the computer of whoever owns the server:

    tools/register_github_app.py <address of the web version> [name of the app]

A page opens with one button. GitHub then asks you to confirm, and hands over the app's keys. They go straight into Secret
Manager (content-desk-github-app): they aren't shown, and no file keeps them. Needs gcloud, signed in, and gh."""
import html
import json
import secrets
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

SECRET = "content-desk-github-app"


def main() -> int:
    if len(sys.argv) < 2 or not sys.argv[1].startswith("https://"):
        sys.exit(__doc__)
    url, name = sys.argv[1].rstrip("/"), sys.argv[2] if len(sys.argv) > 2 else "Content Desk"
    project = subprocess.run(["gh", "variable", "get", "GCP_PROJECT"], capture_output=True, text=True).stdout.strip() or sys.exit("The repo has no variable GCP_PROJECT. Run tools/setup-web.sh first")
    state, result = secrets.token_urlsafe(24), {}

    class Page(BaseHTTPRequestHandler):
        def log_message(self, *_):
            """The address holds the code."""

        def show(self, body: str, status: int = 200):
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"<!doctype html><title>Content Desk</title><body style='font:18px system-ui;max-width:34em;margin:4em auto'>{body}".encode())

        def do_GET(self):
            at, q = urlsplit(self.path), parse_qs(urlsplit(self.path).query)
            if at.path == "/":
                manifest = {"name": name, "url": url, "redirect_url": f"http://localhost:{self.server.server_port}/done", "callback_urls": [f"{url}/?from=github"], "public": True,
                            "hook_attributes": {"url": f"{url}/api/health", "active": False}, "default_permissions": {"contents": "write", "issues": "write", "metadata": "read"}, "default_events": []}
                return self.show(f"<h1>Register the GitHub App</h1><p>It lets a team of Content Desk connect a repo that they choose. It may read and write the files and issues of those repos, and nothing else.</p>"
                                 f"<form action='https://github.com/settings/apps/new?state={state}' method='post'><input type='hidden' name='manifest' value='{html.escape(json.dumps(manifest), quote=True)}'>"
                                 "<button style='font:inherit;padding:.5em 1em'>Go on to GitHub</button></form>")
            if at.path != "/done":
                return self.show("Nothing here", 404)
            if q.get("state") != [state] or not q.get("code", [""])[0].isalnum():
                return self.show("This isn't from the page that you started. Run the command again.", 400)
            try:
                r = urllib.request.Request(f"https://api.github.com/app-manifests/{q['code'][0]}/conversions", method="POST", headers={"Accept": "application/vnd.github+json", "User-Agent": "content-desk"})
                app = json.load(urllib.request.urlopen(r, timeout=30))
                keep = json.dumps({k: app[k] for k in ("id", "slug", "client_id", "client_secret", "pem")})
                subprocess.run(["gcloud", "secrets", "versions", "add", SECRET, "--data-file=-", "--project", project, "--quiet"], input=keep.encode(), check=True, capture_output=True)
                result["slug"] = app["slug"]
                self.show("<h1>Done</h1><p>The app is registered and its keys are stored. You can close this page.</p>")
            except Exception as e:
                result["error"] = type(e).__name__
                self.show("<h1>That didn't work</h1><p>Look at the terminal.</p>", 500)
            threading.Thread(target=self.server.shutdown).start()

    server = HTTPServer(("127.0.0.1", 0), Page)
    here = f"http://localhost:{server.server_port}/"
    print(f"Open {here} and click the button", flush=True)
    webbrowser.open(here)
    server.serve_forever()
    if "error" in result:
        print(f"The app may be registered, but its keys weren't stored ({result['error']}). Delete it at https://github.com/settings/apps and run this again", file=sys.stderr)
        return 1
    print(f"Registered as {result['slug']}. Its keys are in the secret {SECRET}. Next: deploy again")
    return 0


if __name__ == "__main__":
    sys.exit(main())
