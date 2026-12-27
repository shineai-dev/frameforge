# -*- coding: utf-8 -*-
"""FrameForge Multi-Agent Task Handoff Queue & Doorbell Wakeup Hub (stdlib only).

Implements an A2A-compatible Task state machine for Director <-> Specialist Worker Agent collaboration:
  open -> in_progress -> in_review -> changes_requested -> in_progress -> in_review -> approved

Includes a zero-polling threading.Condition Doorbell (`wait_for_event`) so both
Director Agents and standalone Worker Agents (e.g. Blender/Three.js/Keyframe MCP agents)
wake up instantaneously when tasks are dispatched, submitted, or sent back for revision.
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


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _workers_path() -> Path:
    return get_works_root() / "_workers.json"


def _read_workers() -> dict[str, dict[str, Any]]:
    p = _workers_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_workers(workers: dict[str, dict[str, Any]]) -> None:
    p = _workers_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(workers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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
    callback_url: str = "",
    transport: str = "doorbell_watch",
    description: str = "",
) -> dict[str, Any]:
    name = (agent_name or "").strip()
    if not name:
        raise ValueError("agent_name is required")
    clean_kinds = [str(k).strip() for k in (kinds or []) if str(k).strip()]
    now = _now_iso()
    with _LOCK:
        workers = _read_workers()
        existing = workers.get(name) or {}
        cb = (callback_url or "").strip()
        rec: dict[str, Any] = {
            "agent_name": name,
            "kinds": clean_kinds,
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


def _read_tasks(wdir: Path) -> list[dict[str, Any]]:
    p = wdir / "tasks.json"
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_tasks(wdir: Path, tasks: list[dict[str, Any]]) -> None:
    wdir.mkdir(parents=True, exist_ok=True)
    (wdir / "tasks.json").write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class TaskDoorbell:
    """Thread-safe monotonic event hub enabling instant long-poll wakeup (Doorbell)."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._seq = 0
        self._events: list[dict[str, Any]] = []

    @property
    def seq(self) -> int:
        with self._cond:
            return self._seq

    def ring(self, event_type: str, work_id: str, task: dict[str, Any]) -> int:
        with self._cond:
            self._seq += 1
            ev = {
                "seq": self._seq,
                "event": event_type,
                "work_id": work_id,
                "task_id": task.get("id", ""),
                "kind": task.get("kind", ""),
                "status": task.get("status", ""),
                "assignee": task.get("assignee", ""),
                "timestamp": _now_iso(),
            }
            self._events.append(ev)
            if len(self._events) > 200:
                self._events = self._events[-200:]
            self._cond.notify_all()
            return self._seq

    def wait(
        self,
        *,
        role: str = "worker",
        work_id: str = "",
        task_id: str = "",
        kinds: list[str] | None = None,
        assignee: str = "",
        since_seq: int = 0,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        """Block until a matching task state/event occurs or timeout expires."""
        timeout = max(0.2, min(120.0, float(timeout)))
        kind_set = {k.strip() for k in (kinds or []) if k.strip()}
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
                    # director role wakes up on in_review / approved / failed
                    if st in ("in_review", "approved", "failed"):
                        matched.append(t)
            return matched

        def _has_new_matching_event() -> list[dict[str, Any]]:
            out = []
            for ev in self._events:
                if ev["seq"] <= since_seq:
                    continue
                if work_id and ev["work_id"] != work_id:
                    continue
                if task_id and ev["task_id"] != task_id:
                    continue
                if kind_set and ev["kind"] not in kind_set:
                    continue
                if role == "worker" and ev["status"] in ("open", "changes_requested"):
                    out.append(ev)
                elif role == "director" and ev["status"] in ("in_review", "approved", "failed"):
                    out.append(ev)
            return out

        if role == "worker" and assignee:
            _update_worker_state(assignee, "listening")
        try:
            with self._cond:
                while True:
                    ready = _find_ready_tasks()
                    new_evs = _has_new_matching_event()
                    if new_evs or (since_seq == 0 and ready):
                        return {
                            "woke": True,
                            "timeout": False,
                            "seq": self._seq,
                            "events": new_evs,
                            "tasks": ready,
                        }
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return {
                            "woke": False,
                            "timeout": True,
                            "seq": self._seq,
                            "events": [],
                            "tasks": ready,
                        }
                    self._cond.wait(timeout=min(remaining, 1.0))
        finally:
            if role == "worker" and assignee:
                with _LOCK:
                    workers = _read_workers()
                    w = workers.get(assignee)
                    if w and w.get("doorbell_state") == "listening":
                        w["doorbell_state"] = "idle"
                        w["last_seen_at"] = _now_iso()
                        _write_workers(workers)


DOORBELL = TaskDoorbell()
_LOCK = threading.Lock()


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
    with _LOCK:
        wdir = get_work_dir(work_id)
        tasks = _read_tasks(wdir)
        now = _now_iso()
        tid = f"task_{int(time.time() * 1000)}_{len(tasks) + 1}"
        task: dict[str, Any] = {
            "id": tid,
            "work_id": work_id,
            "shot_id": str(payload.get("shot_id") or "").strip(),
            "kind": str(payload.get("kind") or "threejs_previs").strip(),
            "title": str(payload.get("title") or f"{payload.get('kind', 'task')} ({payload.get('shot_id') or 'work'})").strip(),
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
