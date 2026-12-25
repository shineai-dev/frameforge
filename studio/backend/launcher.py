# -*- coding: utf-8 -*-
"""Idempotent singleton launcher for FrameForge Studio Core Backend Daemon.

Called automatically by both `studio/mcp/server.py` and manual CLI startups:
if the daemon is already healthy on the configured port, reuses it;
otherwise spawns it detached in the background and waits until `/api/health` is ready.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from storage import detect_lan_ip, get_config_path, load_config


def _lock_path() -> Path:
    return get_config_path().parent / "server.lock"


def check_health(base_url: str, timeout: float = 1.5) -> dict[str, Any] | None:
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/api/health", timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    return None


def ensure_server_running(host: str | None = None, port: int | None = None, wait_sec: float = 8.0) -> dict[str, Any]:
    cfg = load_config()
    h = host or cfg["server"].get("host", "0.0.0.0")
    p = int(port or cfg["server"].get("port", 8765))
    probe_host = "127.0.0.1" if h in ("0.0.0.0", "::", "") else h
    base_url = f"http://{probe_host}:{p}"
    lan_url = f"http://{detect_lan_ip()}:{p}" if h in ("0.0.0.0", "::", "") else base_url

    health = check_health(base_url)
    if health and health.get("ok"):
        return {"ok": True, "url": base_url, "lan_url": lan_url, "bind_host": h, "started": False, "health": health}

    log_dir = get_config_path().parent
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = (log_dir / "studio_server.log").open("a", encoding="utf-8")

    popen_kwargs: dict[str, Any] = {
        "stdout": log_file,
        "stderr": subprocess.STDOUT,
        "env": dict(os.environ),
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(
        [sys.executable, "-u", str(BACKEND_DIR / "server.py"), "--host", h, "--port", str(p)],
        **popen_kwargs,
    )
    deadline = time.time() + wait_sec
    while time.time() < deadline:
        health = check_health(base_url, timeout=1.0)
        if health and health.get("ok"):
            _lock_path().write_text(
                json.dumps({"pid": health.get("pid", proc.pid), "url": base_url, "lan_url": lan_url, "bind_host": h}, indent=2) + "\n",
                encoding="utf-8",
            )
            return {"ok": True, "url": base_url, "lan_url": lan_url, "bind_host": h, "started": True, "health": health}
        time.sleep(0.25)

    raise RuntimeError(f"FrameForge Studio backend failed to start on {base_url} within {wait_sec}s")


def main() -> int:
    res = ensure_server_running()
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
