#!/usr/bin/env python3
"""Stands in for the `claude` command. The question holds what to do, one JSON list per line: ["say", text], ["edit", path, old, new]..."""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

args, prompt, here = sys.argv[1:], sys.stdin.read(), Path(__file__).parent
with open(here / "calls.jsonl", "a") as f:
    f.write(json.dumps({"args": args, "prompt": prompt, "cwd": os.getcwd(), "env": sorted(os.environ)}) + "\n")
out = lambda **e: print(json.dumps({"session_id": "s-1", **e}), flush=True)
after = lambda flag: args[args.index(flag) + 1]
if "--resume" in args and (here / "forgotten").exists():
    print("No conversation found with session ID: s-1")
    sys.exit(1)
repo, n = Path(after("--add-dir")), 0
out(type="system", subtype="init")


def use(name, given, work):
    global n
    n += 1
    out(type="assistant", message={"content": [{"type": "tool_use", "id": f"t{n}", "name": name, "input": given}]})
    try:
        result, bad = work(), False
    except Exception as e:
        result, bad = repr(e), True
    out(type="user", message={"content": [{"type": "tool_result", "tool_use_id": f"t{n}", "content": str(result), "is_error": bad}]})
    return result


def tool(name, given):
    url = json.loads(after("--mcp-config"))["mcpServers"]["desk"]["url"]
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": given}}).encode()
    with urllib.request.urlopen(urllib.request.Request(url, body, {"Content-Type": "application/json"})) as r:
        return json.load(r)["result"]["content"][0]["text"]


for row in prompt.splitlines():
    if not row.startswith('["'):
        continue
    do, *a = json.loads(row)
    if do == "say":
        out(type="stream_event", event={"type": "message_start"})
        for word in a[0].split(" "):
            out(type="stream_event", event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": word + " "}})
    elif do == "edit":
        p = repo / a[0]
        use("Edit", {"file_path": str(p)}, lambda: p.write_text(p.read_text().replace(a[1], a[2], 1)))
    elif do == "write":
        p = repo / a[0]
        use("Write", {"file_path": str(p)}, lambda: p.write_text(a[1]))
    elif do == "tool":
        use(f"mcp__desk__{a[0]}", a[1], lambda: tool(*a))
    elif do == "wait":                     # until the test makes this file
        while not (here / a[0]).exists():
            time.sleep(0.02)
    elif do == "fail":
        out(type="result", subtype="success", is_error=True, result=a[0])
        sys.exit(1)
out(type="result", subtype="success", is_error=False, result="done")
