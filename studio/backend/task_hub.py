# -*- coding: utf-8 -*-
"""FrameForge Multi-Agent Task Handoff Queue & Persistent Doorbell Hub (stdlib only).

Implements:
- A2A-compatible Task state machine:
    open -> in_progress -> in_review -> changes_requested -> in_progress -> in_review -> approved
- Specialist Worker Registry strictly scoped to currently supported white-model previs kinds:
    ("threejs_previs", "blender_3d")
- Persistent Doorbell event log (`_doorbell_log.json`) + per-listener cursor checkpoints
  (`_doorbell_cursors.json`) so NO task or user-review event is ever lost across offline gaps
  or Studio restarts.
- Unified bidirectional notifications for both Specialist Tasks AND User Review Gates
  (`review_submit_round`, `review_finish_review`, `review_shutdown_and_pause`, `review_ended`).
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storage import get_work_dir, get_works_root

SUPPORTED_WORKER_KINDS: tuple[str, ...] = ("threejs_previs", "blender_3d")
_KIND_ALIASES: dict[str, str] = {"white_model_previs": "threejs_previs", "white_model": "threejs_previs"}


def normalize_worker_kind(kind: str) -> str:
    k = (kind or "").strip()
    k = _KIND_ALIASES.get(k, k)
    if k not in SUPPORTED_WORKER_KINDS:
        raise ValueError(
            f"Unsupported specialist task kind '{kind}'. Currently supported white-model kinds: {', '.join(SUPPORTED_WORKER_KINDS)}"
        )
    return k


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _workers_path() -> Path:
    return get_works_root() / "_workers.json"


def _log_path() -> Path:
    return get_works_root() / "_doorbell_log.json"


def _cursors_path() -> Path:
    return get_works_root() / "_doorbell_cursors.json"


def _read_json_file(p: Path, default: Any) -> Any:
    if not p.is_file():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json_file(p: Path, data: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _read_tasks(wdir: Path) -> list[dict[str, Any]]:
    data = _read_json_file(wdir / "tasks.json", [])
    return data if isinstance(data, list) else []


def _write_tasks(wdir: Path, tasks: list[dict[str, Any]]) -> None:
    _write_json_file(wdir / "tasks.json", tasks)


def _read_workers() -> dict[str, dict[str, Any]]:
    data = _read_json_file(_workers_path(), {})
    return data if isinstance(data, dict) else {}


def _write_workers(workers: dict[str, dict[str, Any]]) -> None:
    _write_json_file(_workers_path(), workers)


def _read_log() -> dict[str, Any]:
    data = _read_json_file(_log_path(), {"seq": 0, "events": []})
    if not isinstance(data, dict):
        return {"seq": 0, "events": []}
    return {"seq": int(data.get("seq") or 0), "events": list(data.get("events") or [])}


def _write_log(log: dict[str, Any]) -> None:
    _write_json_file(_log_path(), log)


def _read_cursors() -> dict[str, dict[str, Any]]:
    data = _read_json_file(_cursors_path(), {})
    return data if isinstance(data, dict) else {}


def _write_cursors(cursors: dict[str, dict[str, Any]]) -> None:
    _write_json_file(_cursors_path(), cursors)


_LOCK = threading.Lock()


def _fire_webhook_async(agent_name: str, callback_url: str, payload: dict[str, Any]) -> None:
    def _send() -> None:
        status = "ok"
        try:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                callback_url,
                data=data,
                method="POST",
                headers={"Content-Type": "application/json", "User-Agent": "FrameForge-Doorbell/1.0"},
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                status = f"http_{resp.status}"
        except Exception as exc:
            status = f"error:{exc}"
        with _LOCK:
            workers = _read_workers()
            if agent_name in workers:
                workers[agent_name]["last_push_status"] = status
                workers[agent_name]["last_push_at"] = _now_iso()
                _write_workers(workers)

    threading.Thread(target=_send, daemon=True).start()


def register_worker(
    agent_name: str,
    kinds: list[str] | None = None,
    work_id: str = "",
    callback_url: str = "",
    transport: str = "doorbell_watch",
    description: str = "",
) -> dict[str, Any]:
    name = (agent_name or "").strip()
    if not name:
        raise ValueError("agent_name is required")
    raw_kinds = [str(k).strip() for k in (kinds or []) if str(k).strip()]
    clean_kinds = [normalize_worker_kind(k) for k in raw_kinds] if raw_kinds else list(SUPPORTED_WORKER_KINDS)
    clean_kinds = list(dict.fromkeys(clean_kinds))
    wid = (work_id or "").strip()
    now = _now_iso()
    with _LOCK:
        workers = _read_workers()
        existing = workers.get(name) or {}
        cb = (callback_url or "").strip()
        rec: dict[str, Any] = {
            "agent_name": name,
            "kinds": clean_kinds,
            "work_id": wid,
            "scope": "work" if wid else "global",
            "callback_url": cb,
            "transport": (transport or ("webhook" if cb else "doorbell_watch")).strip(),
            "description": (description or "").strip(),
            "doorbell_state": "listening" if cb else existing.get("doorbell_state", "idle"),
            "active_task_id": existing.get("active_task_id", ""),
            "last_push_status": existing.get("last_push_status", ""),
            "registered_at": existing.get("registered_at", now),
            "last_seen_at": now,
        }
        workers[name] = rec
        _write_workers(workers)
    return {"ok": True, "worker": rec, "seq": DOORBELL.seq}


def unregister_worker(agent_name: str) -> dict[str, Any]:
    name = (agent_name or "").strip()
    with _LOCK:
        workers = _read_workers()
        removed = workers.pop(name, None)
        _write_workers(workers)
    return {"ok": True, "removed": bool(removed), "agent_name": name}


def list_workers() -> list[dict[str, Any]]:
    with _LOCK:
        workers = _read_workers()
        out = list(workers.values())
    out.sort(key=lambda w: w.get("last_seen_at", ""), reverse=True)
    return out


def _update_worker_state(agent_name: str, state: str, active_task_id: str | None = None) -> None:
    if not agent_name:
        return
    with _LOCK:
        workers = _read_workers()
        w = workers.get(agent_name)
        if not w:
            return
        w["doorbell_state"] = state
        w["last_seen_at"] = _now_iso()
        if active_task_id is not None:
            w["active_task_id"] = active_task_id
        _write_workers(workers)


def _ring_registered_workers(event_type: str, work_id: str, task: dict[str, Any], seq: int) -> list[str]:
    kind = task.get("kind", "")
    assignee = task.get("assignee", "")
    pushed: list[str] = []
    webhooks: list[tuple[str, str]] = []
    with _LOCK:
        workers = _read_workers()
        changed = False
        for name, w in workers.items():
            w_kinds = w.get("kinds") or []
            kind_match = (not w_kinds) or (kind in w_kinds)
            w_wid = str(w.get("work_id") or "").strip()
            if w_wid and w_wid != work_id:
                continue
            if task.get("status") == "changes_requested" and assignee and name != assignee:
                continue
            if not kind_match:
                continue
            w["doorbell_state"] = "ringing"
            w["last_seen_at"] = _now_iso()
            changed = True
            pushed.append(name)
            if w.get("callback_url"):
                webhooks.append((name, w["callback_url"]))
        if changed:
            _write_workers(workers)
    payload = {"event": event_type, "seq": seq, "work_id": work_id, "task": task}
    for name, cb_url in webhooks:
        _fire_webhook_async(name, cb_url, payload)
    return pushed


class TaskDoorbell:
    """Persistent monotonic event hub with per-listener cursor checkpoints."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._active_listeners: dict[str, dict[str, Any]] = {}

    @property
    def seq(self) -> int:
        with self._cond:
            return _read_log()["seq"]

    def ring_event(
        self,
        event_type: str,
        work_id: str,
        *,
        task_id: str = "",
        kind: str = "",
        status: str = "",
        assignee: str = "",
        payload: dict[str, Any] | None = None,
    ) -> int:
        with self._cond:
            log = _read_log()
            new_seq = int(log["seq"]) + 1
            ev = {
                "seq": new_seq,
                "event": event_type,
                "work_id": work_id,
                "task_id": task_id,
                "kind": kind,
                "status": status,
                "assignee": assignee,
                "payload": payload or {},
                "timestamp": _now_iso(),
            }
            events = log["events"]
            events.append(ev)
            if len(events) > 500:
                events = events[-500:]
            _write_log({"seq": new_seq, "events": events})
            self._cond.notify_all()
            return new_seq

    def ring(self, event_type: str, work_id: str, task: dict[str, Any]) -> int:
        return self.ring_event(
            event_type,
            work_id,
            task_id=task.get("id", ""),
            kind=task.get("kind", ""),
            status=task.get("status", ""),
            assignee=task.get("assignee", ""),
        )

    def ack_cursor(self, listener_id: str, seq: int, role: str = "", work_id: str = "") -> dict[str, Any]:
        lid = (listener_id or "").strip()
        if not lid:
            raise ValueError("listener_id is required")
        with self._cond:
            cursors = _read_cursors()
            prev = cursors.get(lid) or {}
            next_seq = max(int(prev.get("cursor_seq") or 0), int(seq or 0))
            cursors[lid] = {
                "listener_id": lid,
                "role": role or prev.get("role", ""),
                "work_id": work_id or prev.get("work_id", ""),
                "cursor_seq": next_seq,
                "updated_at": _now_iso(),
            }
            _write_cursors(cursors)
            return {"ok": True, "listener_id": lid, "cursor_seq": next_seq}

    def get_cursor(self, listener_id: str) -> int:
        lid = (listener_id or "").strip()
        if not lid:
            return 0
        with self._cond:
            cursors = _read_cursors()
            return int((cursors.get(lid) or {}).get("cursor_seq") or 0)

    def wait(
        self,
        *,
        role: str = "worker",
        work_id: str = "",
        task_id: str = "",
        kinds: list[str] | None = None,
        assignee: str = "",
        listener_id: str = "",
        since_seq: int = 0,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        """Block until a matching event/task occurs or timeout expires.

        If `listener_id` is provided and `since_seq` is 0, automatically resumes from the
        persisted cursor for `listener_id` so offline/reconnecting agents never miss events.
        """
        timeout = max(0.2, min(120.0, float(timeout)))
        kind_set = {k.strip() for k in (kinds or []) if k.strip()}
        lid = (listener_id or "").strip()
        effective_since = int(since_seq or 0)
        if lid and effective_since <= 0:
            effective_since = self.get_cursor(lid)
        deadline = time.monotonic() + timeout

        def _find_ready_tasks() -> list[dict[str, Any]]:
            all_t = list_tasks(work_id=work_id or None)
            matched: list[dict[str, Any]] = []
            for t in all_t:
                if task_id and t.get("id") != task_id:
                    continue
                if kind_set and t.get("kind") not in kind_set:
                    continue
                st = t.get("status")
                if role == "worker":
                    if st == "open":
                        matched.append(t)
                    elif st == "changes_requested" and (not assignee or not t.get("assignee") or t.get("assignee") == assignee):
                        matched.append(t)
                else:
                    if st in ("in_review", "approved", "failed"):
                        matched.append(t)
            return matched

        def _has_new_matching_event(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
            out = []
            for ev in events:
                if int(ev.get("seq") or 0) <= effective_since:
                    continue
                if work_id and ev.get("work_id") != work_id:
                    continue
                if task_id and ev.get("task_id") and ev.get("task_id") != task_id:
                    continue
                if kind_set and ev.get("kind") and ev.get("kind") not in kind_set:
                    continue
                ev_type = str(ev.get("event") or "")
                ev_status = str(ev.get("status") or "")
                if role == "worker":
                    if ev_status in ("open", "changes_requested"):
                        if ev_status == "changes_requested" and assignee and ev.get("assignee") and ev.get("assignee") != assignee:
                            continue
                        out.append(ev)
                else:
                    # director wakes on worker submission OR user review actions (exclude self-emitted review_ended)
                    if ev_status in ("in_review", "approved", "failed") or (ev_type.startswith("review_") and ev_type != "review_ended"):
                        out.append(ev)
            return out

        if role == "worker" and assignee:
            _update_worker_state(assignee, "listening")
        if lid:
            with self._cond:
                self._active_listeners[lid] = {
                    "listener_id": lid,
                    "role": role,
                    "work_id": work_id,
                    "assignee": assignee,
                    "connected_at": _now_iso(),
                }
        try:
            with self._cond:
                while True:
                    log = _read_log()
                    cur_seq = int(log["seq"])
                    ready = _find_ready_tasks()
                    new_evs = _has_new_matching_event(log["events"])
                    if new_evs or (effective_since == 0 and ready):
                        next_cursor = max([effective_since] + [int(e["seq"]) for e in new_evs]) if new_evs else cur_seq
                        return {
                            "woke": True,
                            "timeout": False,
                            "seq": cur_seq,
                            "next_cursor": next_cursor,
                            "missed_count": len(new_evs),
                            "events": new_evs,
                            "tasks": ready,
                        }
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return {
                            "woke": False,
                            "timeout": True,
                            "seq": cur_seq,
                            "next_cursor": effective_since,
                            "missed_count": 0,
                            "events": [],
                            "tasks": ready,
                        }
                    self._cond.wait(timeout=min(remaining, 1.0))
        finally:
            if lid:
                with self._cond:
                    self._active_listeners.pop(lid, None)
            if role == "worker" and assignee:
                with _LOCK:
                    workers = _read_workers()
                    w = workers.get(assignee)
                    if w and w.get("doorbell_state") == "listening":
                        w["doorbell_state"] = "idle"
                        w["last_seen_at"] = _now_iso()
                        _write_workers(workers)

    def overview(self, work_id: str | None = None) -> dict[str, Any]:
        with self._cond:
            log = _read_log()
            latest_seq = int(log["seq"])
            events = log["events"]
            cursors = _read_cursors()
            active = dict(self._active_listeners)

        directors: list[dict[str, Any]] = []
        seen_dir: set[str] = set()
        for lid, info in active.items():
            if info.get("role") == "director":
                if work_id and info.get("work_id") and info.get("work_id") != work_id:
                    continue
                c_seq = int((cursors.get(lid) or {}).get("cursor_seq") or 0)
                unread = sum(1 for e in events if int(e["seq"]) > c_seq and (not info.get("work_id") or e.get("work_id") == info.get("work_id")) and ((str(e.get("event", "")).startswith("review_") and e.get("event") != "review_ended") or e.get("status") in ("in_review", "approved", "failed")))
                directors.append({
                    "listener_id": lid,
                    "work_id": info.get("work_id", ""),
                    "doorbell_state": "listening",
                    "cursor_seq": c_seq,
                    "unread_count": unread,
                    "connected_at": info.get("connected_at", ""),
                })
                seen_dir.add(lid)
        for lid, c in cursors.items():
            if lid in seen_dir:
                continue
            if c.get("role") == "director" or lid.startswith("director:"):
                wid = c.get("work_id") or lid.split(":", 1)[1] if ":" in lid else ""
                if work_id and wid and wid != work_id:
                    continue
                c_seq = int(c.get("cursor_seq") or 0)
                unread = sum(1 for e in events if int(e["seq"]) > c_seq and (not wid or e.get("work_id") == wid) and ((str(e.get("event", "")).startswith("review_") and e.get("event") != "review_ended") or e.get("status") in ("in_review", "approved", "failed")))
                directors.append({
                    "listener_id": lid,
                    "work_id": wid,
                    "doorbell_state": "ringing" if unread > 0 else "idle",
                    "cursor_seq": c_seq,
                    "unread_count": unread,
                    "updated_at": c.get("updated_at", ""),
                })

        workers_out = []
        for w in list_workers():
            w_wid = str(w.get("work_id") or "").strip()
            if work_id and w_wid and w_wid != work_id:
                continue
            lid = f"worker:{w['agent_name']}"
            c_seq = int((cursors.get(lid) or {}).get("cursor_seq") or 0)
            w_kinds = set(w.get("kinds") or [])
            unread = sum(
                1 for e in events
                if int(e["seq"]) > c_seq
                and e.get("status") in ("open", "changes_requested")
                and (not w_kinds or e.get("kind") in w_kinds)
                and (not w_wid or e.get("work_id") == w_wid)
            )
            workers_out.append({
                **w,
                "work_id": w_wid,
                "scope": "work" if w_wid else "global",
                "listener_id": lid,
                "cursor_seq": c_seq,
                "unread_count": unread,
            })

        return {
            "latest_seq": latest_seq,
            "supported_worker_kinds": list(SUPPORTED_WORKER_KINDS),
            "directors": directors,
            "workers": workers_out,
        }


DOORBELL = TaskDoorbell()


def ring_review_event(work_id: str, action: str, detail: dict[str, Any] | None = None) -> int:
    """Ring Director Doorbell immediately on user review actions in Studio UI."""
    return DOORBELL.ring_event(
        f"review_{action}",
        work_id,
        status="review_action",
        payload=detail or {},
    )


def list_tasks(work_id: str | None = None, status: str | None = None, kind: str | None = None) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    if work_id:
        wdirs = [get_work_dir(work_id)]
    else:
        root = get_works_root()
        wdirs = [p for p in sorted(root.iterdir()) if p.is_dir()] if root.is_dir() else []
    for wd in wdirs:
        for t in _read_tasks(wd):
            if status and t.get("status") != status:
                continue
            if kind and t.get("kind") != kind:
                continue
            tasks.append(t)
    tasks.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return tasks


def create_task(work_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    kind = normalize_worker_kind(str(payload.get("kind") or "threejs_previs"))
    with _LOCK:
        wdir = get_work_dir(work_id)
        tasks = _read_tasks(wdir)
        now = _now_iso()
        tid = f"task_{int(time.time() * 1000)}_{len(tasks) + 1}"
        task: dict[str, Any] = {
            "id": tid,
            "work_id": work_id,
            "group_id": str(payload.get("group_id") or "").strip(),
            "shot_id": str(payload.get("shot_id") or "").strip(),
            "kind": kind,
            "title": str(payload.get("title") or f"{kind} ({payload.get('group_id') or payload.get('shot_id') or 'work'})").strip(),
            "brief": str(payload.get("brief") or "").strip(),
            "acceptance_criteria": str(payload.get("acceptance_criteria") or "").strip(),
            "status": "open",
            "assignee": "",
            "round": 1,
            "artifacts": [],
            "latest_summary": "",
            "latest_feedback": "",
            "history": [{"round": 1, "event": "created", "at": now, "note": str(payload.get("brief") or "")[:200]}],
            "created_at": now,
            "updated_at": now,
        }
        tasks.append(task)
        _write_tasks(wdir, tasks)
    seq = DOORBELL.ring("task_created", work_id, task)
    notified = _ring_registered_workers("task_created", work_id, task, seq)
    return {"ok": True, "task": task, "seq": seq, "notified_workers": notified}


def claim_task(work_id: str, task_id: str, agent_name: str = "worker") -> dict[str, Any]:
    with _LOCK:
        wdir = get_work_dir(work_id)
        tasks = _read_tasks(wdir)
        hit = next((t for t in tasks if t.get("id") == task_id), None)
        if not hit:
            raise FileNotFoundError(f"Task not found: {task_id}")
        if hit["status"] not in ("open", "changes_requested"):
            raise ValueError(f"Task {task_id} is {hit['status']} and cannot be claimed right now.")
        now = _now_iso()
        hit["status"] = "in_progress"
        hit["assignee"] = agent_name or "worker"
        hit["updated_at"] = now
        hit.setdefault("history", []).append({"round": hit.get("round", 1), "event": "claimed", "by": hit["assignee"], "at": now})
        _write_tasks(wdir, tasks)
    _update_worker_state(hit["assignee"], "busy", active_task_id=task_id)
    seq = DOORBELL.ring("task_claimed", work_id, hit)
    return {"ok": True, "task": hit, "seq": seq}


def submit_task_result(
    work_id: str,
    task_id: str,
    artifacts: list[str] | None = None,
    summary: str = "",
    agent_name: str = "",
) -> dict[str, Any]:
    with _LOCK:
        wdir = get_work_dir(work_id)
        tasks = _read_tasks(wdir)
        hit = next((t for t in tasks if t.get("id") == task_id), None)
        if not hit:
            raise FileNotFoundError(f"Task not found: {task_id}")
        now = _now_iso()
        hit["status"] = "in_review"
        if agent_name:
            hit["assignee"] = agent_name
        hit["artifacts"] = list(artifacts or [])
        hit["latest_summary"] = (summary or "").strip()
        hit["updated_at"] = now
        hit.setdefault("history", []).append({
            "round": hit.get("round", 1),
            "event": "submitted",
            "by": hit.get("assignee") or "worker",
            "artifacts": hit["artifacts"],
            "summary": hit["latest_summary"],
            "at": now,
        })
        _write_tasks(wdir, tasks)
    _update_worker_state(hit.get("assignee") or "", "idle", active_task_id="")
    seq = DOORBELL.ring("task_submitted", work_id, hit)
    return {"ok": True, "task": hit, "seq": seq}


def review_task(
    work_id: str,
    task_id: str,
    decision: str,
    feedback: str = "",
    reviewer: str = "director",
) -> dict[str, Any]:
    if decision not in ("approve", "request_changes"):
        raise ValueError("decision must be 'approve' or 'request_changes'")
    with _LOCK:
        wdir = get_work_dir(work_id)
        tasks = _read_tasks(wdir)
        hit = next((t for t in tasks if t.get("id") == task_id), None)
        if not hit:
            raise FileNotFoundError(f"Task not found: {task_id}")
        now = _now_iso()
        if decision == "approve":
            hit["status"] = "approved"
        else:
            hit["status"] = "changes_requested"
            hit["round"] = int(hit.get("round") or 1) + 1
        hit["latest_feedback"] = (feedback or "").strip()
        hit["updated_at"] = now
        hit.setdefault("history", []).append({
            "round": hit.get("round", 1),
            "event": "approved" if decision == "approve" else "changes_requested",
            "by": reviewer,
            "feedback": hit["latest_feedback"],
            "at": now,
        })
        _write_tasks(wdir, tasks)
    seq = DOORBELL.ring("task_reviewed", work_id, hit)
    notified = _ring_registered_workers("task_reviewed", work_id, hit, seq) if decision == "request_changes" else []
    return {"ok": True, "task": hit, "seq": seq, "notified_workers": notified}
