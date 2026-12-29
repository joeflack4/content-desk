"""A throwaway Postgres cluster: in a temporary folder, reachable only through a socket in it. Also used by web/e2e-web."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def program(name: str) -> str:
    for found in (shutil.which(name), f"/opt/homebrew/bin/{name}", *map(str, sorted(Path("/usr/lib/postgresql").glob(f"*/bin/{name}"), reverse=True))):
        if found and Path(found).exists():
            return found
    raise RuntimeError(f"{name} isn't there. Install Postgres, or set TEST_DATABASE_URL.")


class Postgres:
    def __enter__(self) -> str:
        self.root = Path(tempfile.mkdtemp(prefix="pg-"))
        data = self.root / "data"
        env = {**os.environ, "LC_ALL": "C"}
        subprocess.run([program("initdb"), "-D", str(data), "-U", "desk", "--auth=trust", "-E", "UTF8", "--no-sync"], check=True, capture_output=True, env=env)
        subprocess.run([program("pg_ctl"), "-D", str(data), "-l", str(self.root / "log"), "-w", "-o", f"-k {self.root} -c listen_addresses='' -c fsync=off", "start"],
                       check=True, capture_output=True, env=env)
        return f"postgresql+psycopg://desk@/postgres?host={self.root}"

    def __exit__(self, *_) -> None:
        subprocess.run([program("pg_ctl"), "-D", str(self.root / "data"), "-m", "immediate", "-w", "stop"], capture_output=True)
        shutil.rmtree(self.root, ignore_errors=True)
