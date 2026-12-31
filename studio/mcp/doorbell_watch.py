# -*- coding: utf-8 -*-
"""Zero-Token Background Doorbell Watcher for FrameForge Agents (pure Python stdlib).

Instead of burning LLM tokens by repeatedly calling MCP wait tools in a loop,
an agent (Director or Specialist Worker) runs this script as a background command:

  Worker example:
    python studio/mcp/doorbell_watch.py --role worker --agent blender-agent --kinds blender_3d,threejs_previs

  Director example:
    python studio/mcp/doorbell_watch.py --role director --work my-work --task task_123

The script blocks locally with 0 LLM tokens (internally slicing 30s server long-polls)
and exits 0 printing the matched task/event JSON ONLY when the server Doorbell rings,
allowing the host agent runtime (Antigravity / Claude Code / Codex) to wake the agent
reactively with zero polling cost.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MCP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = MCP_DIR.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _http_json(url: str, method: str = "GET", body: dict | None = None, timeout: float = 45.0) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Zero-token background Doorbell watcher for FrameForge agents")
    ap.add_argument("--url", default=os.environ.get("FRAMEFORGE_STUDIO_URL", ""), help="Studio base URL (auto-detected if omitted)")
    ap.add_argument("--role", choices=["worker", "director"], default="worker")
    ap.add_argument("--agent", default="", help="Worker agent_name (e.g. blender-agent)")
    ap.add_argument("--kinds", default="", help="Comma-separated task kinds (e.g. blender_3d,threejs_previs)")
    ap.add_argument("--work", "--work-id", dest="work", default="", help="Optional work_id scope")
    ap.add_argument("--task", default="", help="Optional task_id scope")
    ap.add_argument("--listener-id", default="", help="Persistent cursor ID (auto-defaults to worker:<agent> or director:<work>)")
    ap.add_argument("--since-seq", type=int, default=0, help="Initial doorbell sequence number (0 resumes from server cursor)")
    ap.add_argument("--once", action="store_true", help="Exit after first doorbell wakeup (default behavior, accepted for CLI compatibility)")
    ap.add_argument("--no-ack", action="store_true", help="Do not auto-ack cursor on wakeup")
    ap.add_argument("--slice-sec", type=float, default=30.0, help="Internal long-poll slice duration (default 30s)")
    ap.add_argument("--max-wait", type=float, default=0.0, help="Optional max total seconds (0 = wait forever until doorbell rings)")
    ap.add_argument("--no-register", action="store_true", help="Skip auto-registering worker on startup")
    args = ap.parse_args()

    if args.url.strip():
        base_url = args.url.strip().rstrip("/")
    else:
        from launcher import ensure_server_running
        base_url = ensure_server_running()["url"].rstrip("/")
    kinds_list = [k.strip() for k in args.kinds.split(",") if k.strip()]

    if args.role == "worker" and args.agent and not args.no_register:
        try:
            _http_json(
                f"{base_url}/api/workers/register",
                method="POST",
                body={
                    "agent_name": args.agent,
                    "kinds": kinds_list,
                    "work_id": args.work,
                    "transport": "doorbell_watch",
                },
                timeout=10.0,
            )
        except Exception:
            pass

    since_seq = args.since_seq
    listener_id = args.listener_id.strip()
    if not listener_id:
        if args.role == "worker" and args.agent:
            listener_id = f"worker:{args.agent}"
        elif args.role == "director" and args.work:
            listener_id = f"director:{args.work}"
    started = time.monotonic()
    while True:
        if args.max_wait > 0:
            rem = args.max_wait - (time.monotonic() - started)
            if rem <= 0:
                print(json.dumps({"woke": False, "timeout": True, "seq": since_seq, "listener_id": listener_id, "tasks": []}, ensure_ascii=False))
                return 0
            slice_t = min(args.slice_sec, max(0.5, rem))
        else:
            slice_t = args.slice_sec

        params = {
            "role": args.role,
            "timeout": str(slice_t),
            "since_seq": str(since_seq),
        }
        if listener_id:
            params["listener_id"] = listener_id
        if args.agent:
            params["assignee"] = args.agent
        if args.work:
            params["work_id"] = args.work
        if args.task:
            params["task_id"] = args.task
        if kinds_list:
            params["kinds"] = ",".join(kinds_list)

        qs = urllib.parse.urlencode(params)
        try:
            res = _http_json(f"{base_url}/api/tasks/wait?{qs}", timeout=slice_t + 15.0)
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(2.0)
            continue

        since_seq = int(res.get("next_cursor") or res.get("seq") or since_seq)
        if res.get("woke"):
            if listener_id and not args.no_ack:
                try:
                    _http_json(
                        f"{base_url}/api/doorbell/ack",
                        method="POST",
                        body={"listener_id": listener_id, "seq": since_seq, "role": args.role, "work_id": args.work},
                        timeout=5.0,
                    )
                except Exception:
                    pass
            res["listener_id"] = listener_id
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
