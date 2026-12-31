# -*- coding: utf-8 -*-
"""Cross-agent stdio MCP server for FrameForge Studio (pure Python stdlib, JSON-RPC 2.0).

Compatible with Antigravity, Claude Code, Cursor, Codex, and any standard MCP client.
Automatically ensures the singleton Core Backend Daemon is running and proxies all
management operations over HTTP, returning clickable Studio deep-link URLs for users.
"""
from __future__ import annotations

import json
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
        "name": "studio_get_url",
        "description": "Ensure the FrameForge Studio local backend is running and return a clickable Web UI URL (optionally deep-linked to a specific work and tab).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "work_id": {"type": "string", "description": "Optional work ID to deep-link to."},
                "tab": {"type": "string", "enum": ["design", "storyboard", "progress", "final"], "description": "Optional target tab."},
            },
        },
    },
    {
        "name": "studio_list_recipes",
        "description": "List all built-in and user-created FrameForge video recipe templates.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "studio_get_recipe",
        "description": "Fetch full details of a recipe template (defaults, rhythm_template, prompt_rules, lessons).",
        "inputSchema": {
            "type": "object",
            "required": ["name"],
            "properties": {"name": {"type": "string"}},
        },
    },
    {
        "name": "studio_save_recipe",
        "description": "Create or update a reusable user recipe template in FrameForge Studio.",
        "inputSchema": {
            "type": "object",
            "required": ["recipe"],
            "properties": {"recipe": {"type": "object"}},
        },
    },
    {
        "name": "studio_append_recipe_lesson",
        "description": "Append a validated production lesson to an existing recipe template.",
        "inputSchema": {
            "type": "object",
            "required": ["name", "lesson"],
            "properties": {
                "name": {"type": "string"},
                "lesson": {"type": "string"},
            },
        },
    },
    {
        "name": "studio_list_works",
        "description": "List all video works in the active storage backend (local / NAS / Google Drive).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "studio_get_work",
        "description": "Fetch full latest work detail (storyboard.json edited by user, state.json, remake.rea_dir, reference snapshot, assets, and pending feedback).",
        "inputSchema": {
            "type": "object",
            "required": ["work_id"],
            "properties": {"work_id": {"type": "string"}},
        },
    },
    {
        "name": "studio_reset_item",
        "description": "Mark a specific shot, cast voice, or BGM segment as pending regeneration after changing provider or prompt.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id", "kind", "id"],
            "properties": {
                "work_id": {"type": "string"},
                "kind": {"type": "string", "enum": ["shots", "voices", "bgm"]},
                "id": {"type": "string"},
            },
        },
    },
    {
        "name": "studio_create_work",
        "description": "Create a new video work (optionally seeded from a recipe or rea-video output directory) and return its clickable Studio URL.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id", "title"],
            "properties": {
                "work_id": {"type": "string"},
                "title": {"type": "string"},
                "recipe": {"type": "string"},
                "logline": {"type": "string"},
                "style": {"type": "string"},
                "rea_dir": {"type": "string", "description": "Optional path to rea-video output directory for remake."},
                "source_video": {"type": "string", "description": "Optional path to original reference MP4."},
                "remake_notes": {"type": "string", "description": "Optional adaptation instructions."},
                "storyboard": {"type": "object"},
            },
        },
    },
    {
        "name": "studio_update_storyboard",
        "description": "Validate and save storyboard.json for a work, recompile VIDEO.md, push live SSE refresh, and return the clickable Studio URL.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id", "storyboard"],
            "properties": {
                "work_id": {"type": "string"},
                "storyboard": {"type": "object"},
                "tab": {"type": "string", "enum": ["design", "storyboard", "progress", "final"]},
            },
        },
    },
    {
        "name": "studio_report_progress",
        "description": "Update live Phase -1 BGM / Phase 0 Voice / Phase 1 Shot progress on the backend (pushes SSE to Web UI) and return the clickable Tab 3 URL.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id"],
            "properties": {
                "work_id": {"type": "string"},
                "phase": {"type": "string"},
                "bgm": {"type": "object"},
                "voices": {"type": "object"},
                "shots": {"type": "object"},
            },
        },
    },
    {
        "name": "studio_get_pending_feedback",
        "description": "Read unresolved user review comments / revision items submitted in the Web Studio UI.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id"],
            "properties": {"work_id": {"type": "string"}},
        },
    },
    {
        "name": "studio_start_review",
        "description": "Start a Studio review gate with instant Doorbell wakeup. Use duration_sec=0 for cold gates (Gate 1 / 2A / 2B, 0 CU, no countdown timer — waits until user clicks Submit Revisions or Approve & Proceed) or duration_sec=120 (max 300s) for warm Colab GPU gates (Gate 3.2 / 3.3 / 3.5).",
        "inputSchema": {
            "type": "object",
            "required": ["work_id", "gate"],
            "properties": {
                "work_id": {"type": "string"},
                "gate": {"type": "string", "description": "e.g. gate_1_design | gate_2a_cast | gate_2b_keyframes | gate_3_2_audio | gate_3_3_rep | gate_3_5_shots"},
                "duration_sec": {"type": "integer", "default": 120, "description": "0 for cold review (no timer, 0 CU); 30-300 for warm GPU hot review."},
            },
        },
    },
    {
        "name": "studio_check_review",
        "description": "Poll the current review session & revision round when timer fires. Returns decision: 'wait_more' (user added new items or extended, sleep remaining_sec), 'execute_revisions' (apply all pending_items), 'shutdown_and_pause' (user chose to shut down GPU now and edit slowly), or 'proceed_next' (no pending items & review ended/timed out).",
        "inputSchema": {
            "type": "object",
            "required": ["work_id"],
            "properties": {"work_id": {"type": "string"}},
        },
    },
    {
        "name": "studio_complete_revision_round",
        "description": "Mark all items in the current revision round as resolved/applied and advance to the next revision round.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id"],
            "properties": {"work_id": {"type": "string"}},
        },
    },
    {
        "name": "studio_end_review",
        "description": "End the active review stage on FrameForge Studio before moving to the next pipeline gate.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id"],
            "properties": {"work_id": {"type": "string"}},
        },
    },
    {
        "name": "studio_storage_info",
        "description": "Get active storage configuration (local / nas / gdrive) or archive a completed work to NAS / Google Drive.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "archive_work_id": {"type": "string", "description": "If set, archive this work to configured NAS / Google Drive."},
            },
        },
    },
    {
        "name": "studio_list_series",
        "description": "List all episodic Series projects in FrameForge Studio (with episode counts, shared asset counts, and clickable URL).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "studio_create_series",
        "description": "Create a new episodic Series project (Series Bible + Shared Asset Library + Episode Outline Tree, optionally splitting a pasted novel/outline).",
        "inputSchema": {
            "type": "object",
            "required": ["title"],
            "properties": {
                "series_id": {"type": "string"},
                "title": {"type": "string"},
                "logline": {"type": "string"},
                "worldview": {"type": "string"},
                "outline_text": {"type": "string", "description": "Optional multi-episode outline or novel text to auto-split into episodes."},
                "recipe": {"type": "string"},
            },
        },
    },
    {
        "name": "studio_promote_work_to_series",
        "description": "Promote an existing standalone FrameForge Work into a new multi-episode Series/Project and extract its cast portraits, voices, scenes, props, and style into the Shared Asset Library. Supports mode='episode_1' (work becomes Episode 1) or mode='pilot' (work becomes Pilot/Reference Sample while formal episodes start at Episode 1).",
        "inputSchema": {
            "type": "object",
            "required": ["work_id"],
            "properties": {
                "work_id": {"type": "string"},
                "series_id": {"type": "string"},
                "title": {"type": "string"},
                "mode": {"type": "string", "enum": ["episode_1", "pilot"], "default": "episode_1"},
            },
        },
    },
    {
        "name": "studio_get_series",
        "description": "Fetch full Series detail (Series Bible, Shared Asset Library, Continuity Ledger, Episode directory with sync status, and clickable URL).",
        "inputSchema": {
            "type": "object",
            "required": ["series_id"],
            "properties": {"series_id": {"type": "string"}},
        },
    },
    {
        "name": "studio_create_next_episode",
        "description": "Create the next Episode Work under a Series, automatically inheriting shared cast portraits, locked voices, scenes, props, and frozen style anchor.",
        "inputSchema": {
            "type": "object",
            "required": ["series_id"],
            "properties": {
                "series_id": {"type": "string"},
                "episode_number": {"type": "integer"},
                "title": {"type": "string"},
                "outline": {"type": "string"},
            },
        },
    },
    {
        "name": "studio_sync_series_assets",
        "description": "Sync the latest shared assets (cast/voices/scenes/props/style_anchor) from a parent Series into an Episode Work.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id"],
            "properties": {
                "work_id": {"type": "string"},
                "overwrite_local": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "studio_generate_tts",
        "description": "Generate local_tts cast voice anchors and per-shot narrations using the TTS provider configured in Studio System Settings (Edge TTS, Google Gemini TTS, Google Cloud TTS, OpenAI-compatible, or offline fallback), optionally auto-calibrating shot durations.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id"],
            "properties": {
                "work_id": {"type": "string"},
                "provider": {"type": "string", "description": "Optional override; omit to use the system-configured TTS provider."},
                "sync_durations": {"type": "boolean", "default": True},
                "only_shots": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    {
        "name": "studio_create_task",
        "description": "Dispatch a specialist collaboration task (e.g. threejs_previs, blender_3d, keyframe, overlay) to the FrameForge Task Queue and immediately ring the Worker Doorbell so listening subagents wake up.",
        "inputSchema": {
            "type": "object",
            "required": ["work_id", "kind", "brief"],
            "properties": {
                "work_id": {"type": "string"},
                "kind": {"type": "string", "enum": ["threejs_previs", "blender_3d"], "description": "White-model previs task kind (currently supported: threejs_previs, blender_3d)."},
                "brief": {"type": "string", "description": "Clear instructions & output path requirements for the specialist agent."},
                "title": {"type": "string"},
                "group_id": {"type": "string", "description": "Optional Shot Group ID (e.g. grp_oner_01) to dispatch a whole continuous multi-shot white-model previs as one task."},
                "shot_id": {"type": "string"},
                "acceptance_criteria": {"type": "string"},
            },
        },
    },
    {
        "name": "studio_list_tasks",
        "description": "List collaboration tasks across all works or for a specific work, including current status, round count, assignee, submitted artifacts, and doorbell seq.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "work_id": {"type": "string"},
                "status": {"type": "string", "enum": ["open", "in_progress", "in_review", "changes_requested", "approved"]},
                "kind": {"type": "string"},
            },
        },
    },
    {
        "name": "studio_review_task",
        "description": "Approve a submitted worker task or send it back with concrete revision feedback (increments round and immediately rings the Worker Doorbell).",
        "inputSchema": {
            "type": "object",
            "required": ["work_id", "task_id", "decision"],
            "properties": {
                "work_id": {"type": "string"},
                "task_id": {"type": "string"},
                "decision": {"type": "string", "enum": ["approve", "request_changes"]},
                "feedback": {"type": "string", "description": "Required when decision is request_changes."},
            },
        },
    },
    {
        "name": "studio_wait_task_update",
        "description": "Director Doorbell long-poll: block with zero busy-polling until a specialist worker submits results for review (or timeout expires). Pass since_seq from studio_create_task or previous call.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "work_id": {"type": "string"},
                "task_id": {"type": "string"},
                "listener_id": {"type": "string", "description": "Optional persistent cursor ID (defaults to director:<work_id>) so missed events are never lost."},
                "since_seq": {"type": "integer", "default": 0},
                "timeout": {"type": "number", "default": 60, "description": "Max wait seconds (0.2 to 120)."},
            },
        },
    },
    {
        "name": "studio_list_templates",
        "description": "Search/list templates as compact token-saving summaries (strips bulky workflow_json & long prompts by default). For external community repos (BSAI / BeatAPI), ONLY user-favorited (⭐) templates are listed by default to keep context clean! Pass `id` (e.g. `bsai:vfx_official_explosion` or `h3_official_turbo8_hd`) to fetch full detail of one template.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": ["image_styles", "video_styles", "workflow_templates", "quality_presets", "community_favorites"],
                    "description": "Optional filter for one template category.",
                },
                "query": {"type": "string", "description": "Optional keyword filter (matches id, name, category, description)."},
                "id": {"type": "string", "description": "Optional single template ID to fetch full detail (supports `bsai:<id>` / `beatapi:<slug>`)."},
                "include_json": {"type": "boolean", "default": False, "description": "Only used with `id`: include raw workflow_json."},
                "include_unfavorited": {"type": "boolean", "default": False, "description": "Set true ONLY when user explicitly asks to search un-favorited community templates (capped at 15 matches)."},
            },
        },
    },
    {
        "name": "studio_list_assets",
        "description": "Search/list standalone Global Asset Library items (cast, voice, bgm, scene, prop) as compact summaries to save context tokens.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": ["cast", "voice", "bgm", "scene", "prop"],
                    "description": "Optional asset category filter.",
                },
                "query": {"type": "string", "description": "Optional keyword filter (matches name, id, description)."},
                "limit": {"type": "integer", "default": 30, "description": "Max items to return (default 30, max 100)."},
            },
        },
    },
    {
        "name": "studio_attach_asset",
        "description": "Attach a Global Asset Library item (by asset_id) directly into a work's storyboard (stamping asset_id, copying media & bound cast voice automatically).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "work_id": {"type": "string"},
                "asset_id": {"type": "string", "description": "Global asset ID from studio_list_assets (e.g. ast_cast_xxxx)."},
            },
            "required": ["work_id", "asset_id"],
        },
    },
    {
        "name": "studio_import_work_assets",
        "description": "Extract cast/voice/bgm/scene/prop items from a work into the Global Asset Library (copy-only or copy+link; supports with_voice on cast to auto-import & bind voice).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "work_id": {"type": "string"},
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "kind": {"type": "string", "enum": ["cast", "voice", "bgm", "scene", "prop"]},
                            "item_id": {"type": "string"},
                            "with_voice": {"type": "boolean"},
                        },
                        "required": ["kind", "item_id"],
                    },
                },
                "link": {"type": "boolean", "description": "If true, stamp asset_id onto the source work to link them; false = independent copy."},
            },
            "required": ["work_id", "items"],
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


def _deep_link(base_url: str, work_id: str | None = None, tab: str | None = None) -> str:
    if not work_id:
        return f"{base_url}/"
    q = f"?tab={tab}" if tab else ""
    return f"{base_url}/#/works/{work_id}{q}"


def handle_tool_call(name: str, args: dict[str, Any], base_url: str | None = None) -> dict[str, Any]:
    if base_url:
        url = base_url
        lan_base = base_url
    else:
        srv_info = ensure_server_running()
        url = srv_info["url"]
        lan_base = srv_info.get("lan_url") or url

    if name == "studio_get_url":
        return {
            "ok": True,
            "studio_url": _deep_link(url, args.get("work_id"), args.get("tab")),
            "lan_url": _deep_link(lan_base, args.get("work_id"), args.get("tab")),
        }
    if name == "studio_list_recipes":
        return _http_json(url, "GET", "/api/recipes")
    if name == "studio_get_recipe":
        return _http_json(url, "GET", f"/api/recipes/{args['name']}")
    if name == "studio_save_recipe":
        return _http_json(url, "POST", "/api/recipes", args["recipe"])
    if name == "studio_append_recipe_lesson":
        return _http_json(url, "POST", f"/api/recipes/{args['name']}/lessons", {"lesson": args["lesson"]})
    if name == "studio_list_works":
        res = _http_json(url, "GET", "/api/works")
        res["studio_url"] = f"{url}/"
        return res
    if name == "studio_get_work":
        wid = args["work_id"]
        res = _http_json(url, "GET", f"/api/works/{wid}")
        res["studio_url"] = _deep_link(url, wid, "design")
        return res
    if name == "studio_reset_item":
        wid = args["work_id"]
        return _http_json(url, "POST", f"/api/works/{wid}/reset-state", {"kind": args["kind"], "id": args["id"]})
    if name == "studio_create_work":
        res = _http_json(url, "POST", "/api/works", args)
        res["studio_url"] = _deep_link(url, args["work_id"], "design")
        return res
    if name == "studio_update_storyboard":
        wid = args["work_id"]
        res = _http_json(url, "PUT", f"/api/works/{wid}/storyboard", args["storyboard"])
        res["studio_url"] = _deep_link(url, wid, args.get("tab") or "storyboard")
        return res
    if name == "studio_report_progress":
        wid = args["work_id"]
        payload = {k: args[k] for k in ("phase", "bgm", "voices", "shots") if k in args}
        res = _http_json(url, "POST", f"/api/works/{wid}/progress", payload)
        res["studio_url"] = _deep_link(url, wid, "progress")
        return res
    if name == "studio_get_pending_feedback":
        wid = args["work_id"]
        res = _http_json(url, "GET", f"/api/works/{wid}/feedback")
        rev = _http_json(url, "GET", f"/api/works/{wid}/revisions")
        pending = [f for f in res.get("feedback", []) if f.get("status") != "resolved"]
        rs = rev.get("review_session") or {}
        return {
            "work_id": wid,
            "pending": pending,
            "revision_round": rs.get("round", 1),
            "revision_items": rs.get("pending_items", []),
            "review_decision": rs.get("decision", "proceed_next"),
            "total": len(pending) + len(rs.get("pending_items", [])),
        }
    if name == "studio_start_review":
        wid = args["work_id"]
        gate = str(args.get("gate") or "hot_review")
        raw_dur = args.get("duration_sec")
        dur = 120 if raw_dur is None else int(raw_dur)
        res = _http_json(url, "POST", f"/api/works/{wid}/review/start", {
            "gate": gate,
            "duration_sec": dur,
        })
        db_seq = 0
        try:
            db_st = _http_json(url, "GET", "/api/doorbell/status")
            db_seq = int(db_st.get("seq") or 0)
        except Exception:
            db_seq = 0
        watcher_script = str(Path(__file__).resolve().parent / "doorbell_watch.py")
        res["doorbell_seq"] = db_seq
        res["doorbell_watch_cmd"] = (
            f'python "{watcher_script}" --url {url} --work {wid} --role director --listener-id director:{wid} --since-seq {db_seq} --once'
        )
        if dur <= 0:
            res["doorbell_note"] = (
                "COLD REVIEW (0 CU, no countdown): Launch doorbell_watch_cmd in the background "
                "(WaitMsBeforeAsync=500, IsDaemon=false; on Windows sandbox pass BypassSandbox=true so localhost loopback works) "
                "and stop calling tools. Clicking '提交修订并唤醒 Agent' or '无意见，确认通过进入下一步' in Studio wakes you immediately!"
            )
        else:
            res["doorbell_note"] = (
                f"HOT REVIEW ({dur}s GPU countdown): Launch doorbell_watch_cmd in the background "
                "(WaitMsBeforeAsync=500, IsDaemon=false; on Windows sandbox pass BypassSandbox=true so localhost loopback works) "
                f"AND call schedule(DurationSeconds={dur}, TimerCondition='any') so clicking Submit/Approve/Shutdown in Studio wakes you immediately!"
            )
        gl = gate.lower()
        if gl.startswith("gate_1") or "design" in gl or "story" in gl:
            tab = "design"
        elif gl.startswith("gate_2") or "asset" in gl or "cast" in gl or "keyframe" in gl:
            tab = "assets"
        elif gl.startswith("gate_4") or "deliver" in gl:
            tab = "deliver"
        else:
            tab = "progress"
        res["studio_url"] = _deep_link(url, wid, tab)
        res["lan_url"] = _deep_link(lan_base, wid, tab)
        return res
    if name == "studio_check_review":
        wid = args["work_id"]
        rev = _http_json(url, "GET", f"/api/works/{wid}/revisions")
        return {"work_id": wid, **(rev.get("review_session") or {})}
    if name == "studio_complete_revision_round":
        wid = args["work_id"]
        return _http_json(url, "POST", f"/api/works/{wid}/review/complete-round", {})
    if name == "studio_end_review":
        wid = args["work_id"]
        return _http_json(url, "POST", f"/api/works/{wid}/review/end", {})
    if name == "studio_storage_info":
        if args.get("archive_work_id"):
            return _http_json(url, "POST", f"/api/works/{args['archive_work_id']}/archive", {})
        return _http_json(url, "GET", "/api/config")
    if name == "studio_list_series":
        res = _http_json(url, "GET", "/api/series")
        res["studio_url"] = f"{url}/#/series"
        return res
    if name == "studio_create_series":
        res = _http_json(url, "POST", "/api/series", args)
        res["studio_url"] = f"{url}/#/series/{res['series_id']}"
        return res
    if name == "studio_promote_work_to_series":
        wid = args["work_id"]
        res = _http_json(url, "POST", f"/api/works/{wid}/promote-to-series", {
            k: args[k] for k in ("series_id", "title", "mode") if k in args
        })
        res["studio_url"] = f"{url}/#/series/{res['series_id']}"
        return res
    if name == "studio_get_series":
        sid = args["series_id"]
        res = _http_json(url, "GET", f"/api/series/{sid}")
        res["studio_url"] = f"{url}/#/series/{sid}"
        return res
    if name == "studio_create_next_episode":
        sid = args["series_id"]
        res = _http_json(url, "POST", f"/api/series/{sid}/episodes", {
            k: args[k] for k in ("episode_number", "title", "outline") if k in args
        })
        res["studio_url"] = _deep_link(url, res["work_id"], "design")
        return res
    if name == "studio_sync_series_assets":
        wid = args["work_id"]
        res = _http_json(url, "POST", f"/api/works/{wid}/sync-series-assets", {
            "overwrite_local": bool(args.get("overwrite_local")),
        })
        res["studio_url"] = _deep_link(url, wid, "design")
        return res
    if name == "studio_generate_tts":
        wid = args["work_id"]
        payload: dict[str, Any] = {"sync_durations": bool(args.get("sync_durations", True))}
        if args.get("provider"):
            payload["provider"] = args["provider"]
        if args.get("only_shots"):
            payload["only_shots"] = args["only_shots"]
        res = _http_json(url, "POST", f"/api/works/{wid}/generate-tts", payload)
        res["studio_url"] = _deep_link(url, wid, "storyboard")
        return res
    if name == "studio_create_task":
        wid = args["work_id"]
        payload = {k: args[k] for k in ("kind", "title", "group_id", "shot_id", "brief", "acceptance_criteria") if k in args}
        res = _http_json(url, "POST", f"/api/works/{wid}/tasks", payload)
        res["studio_url"] = _deep_link(url, wid, "progress")
        return res
    if name == "studio_list_tasks":
        params = {k: str(args[k]) for k in ("work_id", "status", "kind") if args.get(k)}
        qs = f"?{urllib.parse.urlencode(params)}" if params else ""
        return _http_json(url, "GET", f"/api/tasks{qs}")
    if name == "studio_review_task":
        wid = args["work_id"]
        tid = args["task_id"]
        res = _http_json(url, "POST", f"/api/works/{wid}/tasks/{tid}/review", {
            "decision": args["decision"],
            "feedback": str(args.get("feedback") or ""),
        })
        res["studio_url"] = _deep_link(url, wid, "progress")
        return res
    if name == "studio_list_templates":
        k = args.get("kind")
        tid = str(args.get("id") or "").strip()
        q = str(args.get("query") or "").strip().lower()
        include_json = bool(args.get("include_json", False))
        include_unfav = bool(args.get("include_unfavorited", False))

        # Direct lookup of a community template by `source:template_id`
        if tid and ":" in tid:
            src_id, sub_tid = tid.split(":", 1)
            c_one = _http_json(url, "GET", f"/api/community-templates/{urllib.parse.quote(src_id, safe='')}/{urllib.parse.quote(sub_tid, safe='')}")
            return {"kind": "community_favorites", "template": c_one.get("template")}

        res = _http_json(url, "GET", "/api/style-templates")
        kinds = [k] if (k and k in res) else (["image_styles", "video_styles", "workflow_templates", "quality_presets"] if k != "community_favorites" else [])

        if tid:
            for kk in kinds:
                for it in (res.get(kk) or []):
                    if it.get("id") == tid:
                        out_it = dict(it)
                        if not include_json and "workflow_json" in out_it:
                            out_it["workflow_json_omitted"] = f"{len(out_it['workflow_json'])} nodes (pass include_json=true to inspect)"
                            out_it.pop("workflow_json", None)
                        return {"kind": kk, "template": out_it}
            return {"error": f"Template not found: {tid}"}

        def _match(it: dict[str, Any]) -> bool:
            if not q:
                return True
            hay = " ".join(str(it.get(f) or "") for f in ("id", "name", "category", "description", "recommended_for", "tips")).lower()
            return q in hay

        def _compact(kk: str, it: dict[str, Any]) -> dict[str, Any]:
            if kk == "image_styles":
                return {"id": it.get("id"), "name": it.get("name"), "category": it.get("category"), "recommended_for": it.get("recommended_for", ""), "source": it.get("source")}
            if kk == "video_styles":
                return {
                    "id": it.get("id"),
                    "name": it.get("name"),
                    "category": it.get("category"),
                    "default_workflow_id": it.get("default_workflow_id", "h3_standard_ref2va"),
                    "recommended_quality": it.get("recommended_quality", "balanced_cinema"),
                    "source": it.get("source"),
                }
            if kk == "workflow_templates":
                return {
                    "id": it.get("id"),
                    "name": it.get("name"),
                    "category": it.get("category"),
                    "recommended_quality": it.get("recommended_quality", "balanced_cinema"),
                    "params": [{"key": p.get("key"), "default": p.get("default"), "label": p.get("label")} for p in (it.get("params") or [])],
                    "node_count": len(it.get("workflow_json") or {}),
                    "source": it.get("source"),
                }
            return {
                "id": it.get("id"),
                "name": it.get("name"),
                "steps": it.get("steps"),
                "sampler_name": it.get("sampler_name"),
                "megapixels": it.get("megapixels"),
                "est_cu_per_shot": it.get("est_cu_per_shot"),
            }

        out: dict[str, Any] = {}
        for kk in kinds:
            out[kk] = [_compact(kk, it) for it in (res.get(kk) or []) if _match(it)]
        # Include ONLY favorited (⭐) community templates by default (or capped search if include_unfavorited=true)
        if not k or k == "community_favorites":
            c_qs = f"favorites_only={'0' if include_unfav else '1'}&page_size={15 if include_unfav else 60}"
            if q:
                c_qs += f"&q={urllib.parse.quote(q)}"
            try:
                cres = _http_json(url, "GET", f"/api/community-templates?{c_qs}")
                out["community_favorites"] = [
                    {
                        "id": it.get("id"),
                        "name": it.get("name"),
                        "category": it.get("category_label") or it.get("category"),
                        "mode": it.get("mode"),
                        "duration": it.get("duration"),
                        "recommended_workflow_id": it.get("recommended_workflow_id"),
                        "is_favorite": it.get("is_favorite"),
                    }
                    for it in (cres.get("items") or [])
                ]
            except Exception:
                out["community_favorites"] = []
        if k and k in out:
            out["kind"] = k
        return out

    if name == "studio_list_assets":
        k = args.get("kind")
        q = str(args.get("query") or "").strip().lower()
        limit = max(1, min(100, int(args.get("limit") or 30)))
        qs = f"?{urllib.parse.urlencode({'kind': k})}" if k else ""
        res = _http_json(url, "GET", f"/api/assets{qs}")
        raw_assets = res.get("assets") or []
        if q:
            raw_assets = [
                a for a in raw_assets
                if q in " ".join(str(a.get(f) or "") for f in ("id", "name", "kind", "description_zh", "description", "source_work_id")).lower()
            ]
        compact = []
        for a in raw_assets[:limit]:
            desc = (a.get("description_zh") or a.get("description") or "").strip()
            bv = a.get("bound_voice") or {}
            compact.append({
                "id": a.get("id"),
                "kind": a.get("kind"),
                "name": a.get("name"),
                "summary": (desc[:90] + "…") if len(desc) > 90 else desc,
                "has_media": bool(a.get("media_url")),
                "bound_voice_id": bv.get("id", ""),
                "bound_voice_name": bv.get("name", ""),
                "ref_count": a.get("ref_count", 0),
                "source_work_id": a.get("source_work_id", ""),
            })
        return {
            "total": len(raw_assets),
            "returned": len(compact),
            "counts": res.get("counts") or {},
            "assets": compact,
        }
    if name == "studio_attach_asset":
        wid = args["work_id"]
        res = _http_json(url, "POST", f"/api/works/{wid}/attach-asset", {"asset_id": args["asset_id"]})
        res["studio_url"] = _deep_link(url, wid, "design")
        return res
    if name == "studio_import_work_assets":
        res = _http_json(url, "POST", "/api/assets/import-from-work", {
            "work_id": args["work_id"],
            "items": args.get("items") or [],
            "link": bool(args.get("link", False)),
        })
        res["studio_url"] = f"{url}/#/assets"
        return res
    if name == "studio_wait_task_update":
        wait_timeout = float(args.get("timeout") or 60.0)
        params = {
            "role": "director",
            "timeout": str(wait_timeout),
            "since_seq": str(int(args.get("since_seq") or 0)),
        }
        if args.get("work_id"):
            params["work_id"] = str(args["work_id"])
        lid = str(args.get("listener_id") or (f"director:{args['work_id']}" if args.get("work_id") else "")).strip()
        if lid:
            params["listener_id"] = lid
        if args.get("task_id"):
            params["task_id"] = str(args["task_id"])
        qs = urllib.parse.urlencode(params)
        return _http_json(url, "GET", f"/api/tasks/wait?{qs}", timeout=max(30.0, wait_timeout + 15.0))

    raise ValueError(f"Unknown tool: {name}")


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
                    "serverInfo": {"name": "frameforge-studio", "version": "1.0.0"},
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
