# -*- coding: utf-8 -*-
"""Standalone minimal stdio MCP server for FrameForge Specialist Worker Agents (pure Python stdlib).

Designed to be registered separately for specialist subagents (e.g. Blender 3D MCP agent,
Three.js white-model previs agent, keyframe artist agent, TTS/overlay worker) without exposing
Director or Studio admin tools.

Exposes ONLY 6 focused Worker tools:
  - worker_register        (register capabilities, doorbell mode, or active Webhook URL)
  - worker_list_tasks
  - worker_claim_task
  - worker_submit_task
  - worker_wait_for_task   (short-wait Doorbell long-poll; for idle waiting prefer doorbell_watch.py)
  - worker_get_brief       (concise work/shot brief & asset paths)
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

MCP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = MCP_DIR.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from launcher import ensure_server_running

TOOLS: list[dict[str, Any]] = [
    {
        "name": "worker_register",
        "description": "Register this specialist agent's channel with FrameForge Studio (declaring supported task kinds and optional HTTP Webhook callback_url). Returns live doorbell status and a zero-token background doorbell_watch.py command.",
        "inputSchema": {
            "type": "object",
            "required": ["agent_name", "kinds"],
            "properties": {
                "agent_name": {"type": "string", "description": "Unique specialist name (e.g. blender-agent, threejs-previs-worker)."},
                "kinds": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["threejs_previs", "blender_3d"]},
                    "description": "Supported white-model previs task kinds this worker accepts (currently limited to threejs_previs, blender_3d).",
                },
                "work_id": {"type": "string", "description": "Optional work_id to dedicate this worker to a single work; omit or leave empty to join the global worker pool."},
                "callback_url": {"type": "string", "description": "Optional HTTP POST Webhook URL for server-initiated active push wakeup (zero polling)."},
                "transport": {"type": "string", "enum": ["doorbell_watch", "webhook", "mcp_poll"], "default": "doorbell_watch"},
                "description": {"type": "string", "description": "Optional short description of this specialist's capabilities."},
            },
        },
    },
    {
        "name": "worker_list_tasks",
        "description": "List available or active FrameForge collaboration tasks (filterable by work_id, status, or kind such as threejs_previs / blender_3d / keyframe / overlay / tts).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "work_id": {"type": "string", "description": "Optional work ID filter."},
                "status": {
                    "type": "string",
                    "enum": ["open", "in_progress", "in_review", "changes_requested", "approved"],
                    "description": "Optional task status filter.",
                },
                "kind": {"type": "string", "enum": ["threejs_previs", "blender_3d"], "description": "Optional white-model task kind filter."},
            },
        },
    },
    {
        "name": "worker_claim_task",
        "description": "Claim an open or changes_requested task so the Director and Studio UI know which specialist agent is working on it.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id", "task_id"],
            "properties": {
                "work_id": {"type": "string"},
                "task_id": {"type": "string"},
                "agent_name": {"type": "string", "default": "worker", "description": "Identifier for this specialist agent (e.g. blender-agent, threejs-previs-worker)."},
            },
        },
    },
    {
        "name": "worker_submit_task",
        "description": "Submit produced artifacts (e.g. MP4/PNG/JPG paths relative to work_dir or absolute) and a brief summary for Director review, immediately ringing the Director Doorbell.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id", "task_id", "artifacts", "summary"],
            "properties": {
                "work_id": {"type": "string"},
                "task_id": {"type": "string"},
                "artifacts": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of produced file paths (relative to work_dir preferred, e.g. shots/shot_01/previs.mp4).",
                },
                "summary": {"type": "string", "description": "Concise summary of what was built or revised in this round."},
                "agent_name": {"type": "string", "description": "Optional specialist agent identifier."},
            },
        },
    },
    {
        "name": "worker_wait_for_task",
        "description": "Doorbell long-poll: block with zero busy-polling until a matching open task or changes_requested rework arrives (or timeout expires). Pass since_seq from the previous call to wake only on new events.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "agent_name": {"type": "string", "description": "Optional assignee name to match changes_requested rework assigned to this worker."},
                "kinds": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of task kinds this worker handles (e.g. ['blender_3d', 'threejs_previs']).",
                },
                "work_id": {"type": "string", "description": "Optional work ID scope."},
                "listener_id": {"type": "string", "description": "Optional persistent cursor ID (defaults to worker:<agent_name>) so missed events during offline gaps are replayed."},
                "since_seq": {"type": "integer", "default": 0, "description": "Monotonic doorbell sequence number (0 resumes from persisted listener_id cursor)."},
                "timeout": {"type": "number", "default": 30, "description": "Max wait seconds (0.2 to 120)."},
            },
        },
    },
    {
        "name": "worker_get_brief",
        "description": "Fetch a concise, worker-focused production brief for a work (work_dir, resolution, style_anchor, cast/scene/prop reference paths, target shot spec, and active tasks) without full Director clutter.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id"],
            "properties": {
                "work_id": {"type": "string"},
                "group_id": {"type": "string", "description": "Optional Shot Group ID (e.g. grp_oner_01) to extract group metadata and all member shots."},
                "shot_id": {"type": "string", "description": "Optional shot ID (e.g. shot_01) to extract detailed shot fields."},
            },
        },
    },
]


def _http_json(base_url: str, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 30.0) -> dict[str, Any]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Studio HTTP {exc.code}: {err_body}") from exc


def _resolve_base_url(base_url: str | None = None) -> str:
    if base_url:
        return base_url.rstrip("/")
    env_url = os.environ.get("FRAMEFORGE_STUDIO_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")
    return ensure_server_running()["url"].rstrip("/")


def handle_tool_call(name: str, args: dict[str, Any], base_url: str | None = None) -> dict[str, Any]:
    url = _resolve_base_url(base_url)

    if name == "worker_register":
        kinds = args.get("kinds") or []
        if isinstance(kinds, str):
            kinds = [k.strip() for k in kinds.split(",") if k.strip()]
        wid = str(args.get("work_id") or "").strip()
        res = _http_json(url, "POST", "/api/workers/register", {
            "agent_name": str(args["agent_name"]),
            "kinds": kinds,
            "work_id": wid,
            "callback_url": str(args.get("callback_url") or ""),
            "transport": str(args.get("transport") or ("webhook" if args.get("callback_url") else "doorbell_watch")),
            "description": str(args.get("description") or ""),
        })
        kinds_arg = f" --kinds {','.join(kinds)}" if kinds else ""
        work_arg = f' --work "{wid}"' if wid else ""
        watch_script = MCP_DIR / "doorbell_watch.py"
        res["zero_token_watch_cmd"] = (
            f'python "{watch_script}" --url "{url}" --role worker --agent "{args["agent_name"]}"{kinds_arg}{work_arg} --since-seq {res.get("seq", 0)}'
        )
        return res

    if name == "worker_list_tasks":
        params = {}
        for k in ("work_id", "status", "kind"):
            if args.get(k):
                params[k] = str(args[k])
        qs = f"?{urllib.parse.urlencode(params)}" if params else ""
        return _http_json(url, "GET", f"/api/tasks{qs}")

    if name == "worker_claim_task":
        wid = args["work_id"]
        tid = args["task_id"]
        return _http_json(url, "POST", f"/api/works/{wid}/tasks/{tid}/claim", {
            "agent_name": args.get("agent_name") or "worker",
        })

    if name == "worker_submit_task":
        wid = args["work_id"]
        tid = args["task_id"]
        return _http_json(url, "POST", f"/api/works/{wid}/tasks/{tid}/submit", {
            "artifacts": list(args.get("artifacts") or []),
            "summary": str(args.get("summary") or ""),
            "agent_name": str(args.get("agent_name") or ""),
        })

    if name == "worker_wait_for_task":
        wait_timeout = float(args.get("timeout") or 30.0)
        params: dict[str, str] = {
            "role": "worker",
            "timeout": str(wait_timeout),
            "since_seq": str(int(args.get("since_seq") or 0)),
        }
        if args.get("agent_name"):
            params["assignee"] = str(args["agent_name"])
        lid = str(args.get("listener_id") or (f"worker:{args['agent_name']}" if args.get("agent_name") else "")).strip()
        if lid:
            params["listener_id"] = lid
        if args.get("work_id"):
            params["work_id"] = str(args["work_id"])
        kinds = args.get("kinds") or []
        if isinstance(kinds, list) and kinds:
            params["kinds"] = ",".join(str(k) for k in kinds if str(k).strip())
        elif isinstance(kinds, str) and kinds.strip():
            params["kinds"] = kinds.strip()
        qs = urllib.parse.urlencode(params)
        return _http_json(url, "GET", f"/api/tasks/wait?{qs}", timeout=max(30.0, wait_timeout + 15.0))

    if name == "worker_get_brief":
        wid = args["work_id"]
        group_id = str(args.get("group_id") or "").strip()
        shot_id = str(args.get("shot_id") or "").strip()
        detail = _http_json(url, "GET", f"/api/works/{wid}")
        sb = detail.get("storyboard") or {}
        shots = sb.get("shots") or []
        groups = sb.get("shot_groups") or []
        out: dict[str, Any] = {
            "work_id": wid,
            "work_dir": detail.get("work_dir", ""),
            "title": sb.get("title", ""),
            "logline": sb.get("logline", ""),
            "resolution": sb.get("resolution") or {},
            "style": sb.get("style", ""),
            "style_anchor": sb.get("style_anchor") or {},
            "shot_groups": groups,
            "cast": [
                {
                    "id": c.get("id", ""),
                    "name": c.get("name", ""),
                    "portrait": c.get("portrait", ""),
                    "sheet_path": c.get("sheet_path", ""),
                }
                for c in (sb.get("cast") or [])
            ],
            "scenes": [
                {"id": s.get("id", ""), "name": s.get("name", ""), "image": s.get("image", "")}
                for s in (sb.get("scenes") or [])
            ],
            "props": [
                {"id": p.get("id", ""), "name": p.get("name", ""), "image": p.get("image", "")}
                for p in (sb.get("props") or [])
            ],
            "tasks": detail.get("tasks") or [],
        }
        if group_id:
            out["group"] = next((g for g in groups if g.get("id") == group_id), None)
            out["group_shots"] = [s for s in shots if s.get("group_id") == group_id]
        if shot_id:
            out["shot"] = next((s for s in shots if s.get("id") == shot_id), None)
        elif not group_id:
            out["shots_summary"] = [
                {
                    "id": s.get("id", ""),
                    "group_id": s.get("group_id", ""),
                    "title": s.get("title", ""),
                    "duration_sec": s.get("duration_sec", 0),
                    "engine": s.get("engine", ""),
                    "keyframe_start": s.get("keyframe_start", ""),
                    "keyframe_end": s.get("keyframe_end", ""),
                }
                for s in shots
            ]
        return out

    raise ValueError(f"Unknown worker tool: {name}")


def _write_rpc(msg: dict[str, Any]) -> None:
    payload = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
    sys.stdout.buffer.write(payload)
    sys.stdout.buffer.flush()


def serve_stdio() -> int:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        rid = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "notifications/initialized":
            continue
        if method == "initialize":
            _write_rpc({
                "jsonrpc": "2.0",
                "id": rid,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "frameforge-worker", "version": "1.0.0"},
                },
            })
            continue
        if method == "ping":
            _write_rpc({"jsonrpc": "2.0", "id": rid, "result": {}})
            continue
        if method == "tools/list":
            _write_rpc({"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}})
            continue
        if method == "tools/call":
            tname = params.get("name", "")
            targs = params.get("arguments") or {}
            try:
                out = handle_tool_call(tname, targs)
                _write_rpc({
                    "jsonrpc": "2.0",
                    "id": rid,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}],
                        "isError": False,
                    },
                })
            except Exception as exc:
                _write_rpc({
                    "jsonrpc": "2.0",
                    "id": rid,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                })
            continue

        if rid is not None:
            _write_rpc({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"Method not found: {method}"}})
    return 0


if __name__ == "__main__":
    raise SystemExit(serve_stdio())
