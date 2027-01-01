# -*- coding: utf-8 -*-
"""FrameForge Studio Core Backend Daemon (Python stdlib HTTP + SSE + Byte-Range Media + SPA hosting).

Zero third-party Python dependencies. Serves:
  - /api/* : REST API for recipes, works, progress, CU reports, feedback queue, postprocess, and storage settings
  - /api/events : Server-Sent Events (SSE) real-time push to connected Web UI clients
  - /api/works/<id>/files/<path> : HTTP 206 byte-range streaming for MP4/WAV/MP3/JPG playback
  - / : Built React + Vite static frontend (studio/web/dist/)
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_DIR.parents[1]
SKILL_SCRIPTS = REPO_ROOT / "skills" / "frameforge-director" / "scripts"
WEB_DIST_DIR = REPO_ROOT / "studio" / "web" / "dist"

sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(SKILL_SCRIPTS))

from storage import (
    BUILTIN_RECIPES_DIR,
    archive_work,
    delete_style_template,
    detect_lan_ip,
    get_data_root,
    get_db_path,
    get_series_dir,
    get_template_media_dir,
    get_user_recipes_dir,
    get_work_dir,
    get_works_root,
    list_style_templates,
    load_config,
    save_config,
    save_style_template,
    save_template_media,
)
from series_manager import (
    create_next_episode,
    create_series,
    get_series_detail,
    list_all_series,
    list_global_assets,
    merge_series_episodes,
    promote_work_to_series,
    sync_work_from_series,
    update_series,
    update_series_ledger,
)
from video_md import lint_storyboard, render_video_md, validate_storyboard
from video_remake import analyze_audio_for_mv, separate_audio_stems, slice_audio_guides
from code_engines import probe_engines, render_work_local_shots
from tts_engine import generate_work_tts
from task_hub import (
    DOORBELL,
    claim_task,
    create_task,
    list_tasks,
    list_workers,
    register_worker,
    review_task,
    ring_review_event,
    submit_task_result,
    unregister_worker,
)
from asset_library import (
    AssetInUseError,
    attach_asset_to_work,
    create_asset,
    delete_asset,
    get_assets_media_root,
    import_from_work,
    list_assets,
    list_importable_from_work,
    unlink_asset_from_work,
    update_asset,
)
from community_templates import (
    get_community_template,
    list_community_templates,
    list_template_sources,
    resolve_community_media_path,
    set_template_favorite,
    sync_template_source,
)


class EventBus:
    """Thread-safe pub/sub bus for SSE real-time UI updates."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: list[queue.Queue[str]] = []

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=100)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def publish(self, event: str, payload: dict[str, Any]) -> None:
        msg = f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        with self._lock:
            dead: list[queue.Queue[str]] = []
            for q in self._subs:
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._subs.remove(q)


BUS = EventBus()


def _read_json(path: Path, default: Any = None) -> Any:
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default
    return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def list_all_recipes() -> list[dict[str, Any]]:
    recipes: dict[str, dict[str, Any]] = {}
    for source_tag, rdir in (("builtin", BUILTIN_RECIPES_DIR), ("user", get_user_recipes_dir())):
        if not rdir.is_dir():
            continue
        for sub in sorted(rdir.iterdir()):
            rp = sub / "recipe.json"
            if rp.is_file():
                data = _read_json(rp)
                if isinstance(data, dict) and data.get("name"):
                    data["_source"] = source_tag
                    recipes[data["name"]] = data
    return list(recipes.values())


def get_recipe(name: str) -> dict[str, Any] | None:
    safe = Path(name).name
    for source_tag, rdir in (("user", get_user_recipes_dir()), ("builtin", BUILTIN_RECIPES_DIR)):
        rp = rdir / safe / "recipe.json"
        if rp.is_file():
            data = _read_json(rp)
            if isinstance(data, dict):
                data["_source"] = source_tag
                return data
    return None


def save_recipe(data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not re.match(r"^[a-z0-9][a-z0-9-_]{1,63}$", name):
        raise ValueError("recipe name must match ^[a-z0-9][a-z0-9-_]{1,63}$")
    clean = {k: v for k, v in data.items() if not k.startswith("_")}
    rp = get_user_recipes_dir() / name / "recipe.json"
    _write_json(rp, clean)
    clean["_source"] = "user"
    BUS.publish("recipe_updated", {"name": name})
    return clean


def summarize_work(wdir: Path) -> dict[str, Any] | None:
    sb = _read_json(wdir / "storyboard.json")
    if not isinstance(sb, dict):
        return None
    st = _read_json(wdir / "state.json", {}) or {}
    cu = _read_json(wdir / "cu_report.json")
    post = _read_json(wdir / "output" / "postprocess_report.json")
    fb = _read_json(wdir / "feedback.json", []) or []
    shots = sb.get("shots") or []
    done_shots = sum(1 for s in (st.get("shots") or {}).values() if s.get("status") == "done")
    has_final = (wdir / "output" / "final.mp4").is_file()
    has_compare = (wdir / "output" / "compare.mp4").is_file()

    # Pick a cover thumbnail
    cover = ""
    for cand in [
        *[wdir / (s.get("keyframe_start") or "") for s in shots if s.get("keyframe_start")],
        *[wdir / (c.get("image_path") or "") for c in sb.get("cast", []) if c.get("image_path")],
        wdir / "drive" / "seg_01_first.jpg",
    ]:
        if cand.is_file():
            try:
                cover = cand.relative_to(wdir).as_posix()
                break
            except ValueError:
                pass

    ro = sb.get("render_options") or {}
    shot_styles = list(dict.fromkeys(s.get("video_style_id") for s in shots if s.get("video_style_id") and s.get("video_style_id") != "none"))
    shot_workflows = list(dict.fromkeys(s.get("workflow_template_id") for s in shots if s.get("workflow_template_id")))

    return {
        "work_id": wdir.name,
        "title": sb.get("title", wdir.name),
        "series_id": sb.get("series_id") or "",
        "episode_number": sb.get("episode_number"),
        "episode_role": sb.get("episode_role") or ("pilot" if sb.get("series_id") and int(sb.get("episode_number") or 0) == 0 else ""),
        "recipe": sb.get("recipe", "custom"),
        "style_template_id": sb.get("style_template_id") or "",
        "workflow_template_id": ro.get("workflow_template_id") or "",
        "quality_preset": ro.get("quality_preset") or "",
        "shot_styles": shot_styles,
        "shot_workflows": shot_workflows,
        "logline": sb.get("logline", ""),
        "resolution": sb.get("resolution", {}),
        "shot_count": len(shots),
        "done_shots": done_shots,
        "phase": "done" if has_final else (st.get("phase") or "draft"),
        "has_final": has_final,
        "has_compare": has_compare,
        "consumed_cu": cu.get("consumed_cu") if isinstance(cu, dict) else None,
        "total_duration_sec": post.get("total_duration_sec") if isinstance(post, dict) else sum(float(s.get("duration_sec", 0)) for s in shots),
        "pending_feedback_count": sum(1 for item in fb if item.get("status") != "resolved"),
        "cover": cover,
        "updated_at": datetime.fromtimestamp(wdir.stat().st_mtime, tz=timezone.utc).isoformat(),
    }


def list_all_works() -> list[dict[str, Any]]:
    root = get_works_root()
    items: list[dict[str, Any]] = []
    if root.is_dir():
        for sub in root.iterdir():
            if sub.is_dir():
                s = summarize_work(sub)
                if s:
                    items.append(s)
    items.sort(key=lambda x: x["updated_at"], reverse=True)
    return items


def _snapshot_rea_reference(wdir: Path, rea_dir_str: str) -> dict[str, Any]:
    """Snapshot lightweight rea-video breakdown files & up to 24 reference frames into work/reference/."""
    rea_dir = Path(rea_dir_str).expanduser()
    if not rea_dir.is_dir():
        return {"ok": False, "rea_dir": rea_dir_str, "error": "rea_dir not found"}
    ref_dir = wdir / "reference"
    ref_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "ok": True,
        "rea_dir": str(rea_dir),
        "video_md": "",
        "rhythm_md": "",
        "frames": [],
    }
    for fname, key in (("VIDEO.md", "video_md"), ("rhythm.md", "rhythm_md")):
        src = rea_dir / fname
        if src.is_file():
            dst = ref_dir / fname
            shutil.copy2(str(src), str(dst))
            manifest[key] = f"reference/{fname}"
    frames_dst = ref_dir / "frames"
    frames_dst.mkdir(parents=True, exist_ok=True)
    # Collect representative frame thumbnails from common rea-video folders
    found_imgs: list[Path] = []
    for sub in ("frames", "shots", "keyframes", "."):
        base = rea_dir / sub if sub != "." else rea_dir
        if base.is_dir():
            for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp"):
                found_imgs.extend(sorted(base.rglob(ext)))
        if found_imgs:
            break
    seen: set[Path] = set()
    unique_imgs: list[Path] = []
    for p in found_imgs:
        rp = p.resolve()
        if rp not in seen:
            seen.add(rp)
            unique_imgs.append(p)
    # Sample up to 24 evenly spaced frames
    if len(unique_imgs) > 24:
        step = len(unique_imgs) / 24.0
        unique_imgs = [unique_imgs[int(i * step)] for i in range(24)]
    for idx, img in enumerate(unique_imgs, start=1):
        out_name = f"ref_{idx:02d}{img.suffix.lower()}"
        shutil.copy2(str(img), str(frames_dst / out_name))
        manifest["frames"].append({"label": img.stem, "path": f"reference/frames/{out_name}"})
    _write_json(ref_dir / "manifest.json", manifest)
    return manifest


def _load_revisions(wdir: Path) -> dict[str, Any]:
    data = _read_json(wdir / "revisions.json")
    if isinstance(data, dict) and isinstance(data.get("rounds"), list) and data["rounds"]:
        return data
    now = datetime.now(timezone.utc).isoformat()
    return {
        "current_round": 1,
        "rounds": [
            {
                "round": 1,
                "status": "collecting",
                "items": [],
                "created_at": now,
            }
        ],
    }


def _save_revisions(wdir: Path, data: dict[str, Any]) -> None:
    _write_json(wdir / "revisions.json", data)


def _current_round_obj(rev: dict[str, Any]) -> dict[str, Any]:
    cur_num = int(rev.get("current_round") or 1)
    for r in rev.get("rounds", []):
        if int(r.get("round", 0)) == cur_num:
            return r
    obj = {
        "round": cur_num,
        "status": "collecting",
        "items": [],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    rev.setdefault("rounds", []).append(obj)
    return obj


def _parse_iso_ts(val: str | None) -> float:
    if not val:
        return 0.0
    try:
        return datetime.fromisoformat(val.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def _compute_review_state(wdir: Path) -> dict[str, Any]:
    st = _read_json(wdir / "state.json", {"bgm": {}, "voices": {}, "shots": {}}) or {}
    rs = dict(st.get("review_session") or {})
    rev = _load_revisions(wdir)
    cur_r = _current_round_obj(rev)
    pending_items = [it for it in cur_r.get("items", []) if it.get("status") != "resolved"]

    now_ts = time.time()
    cold_review = bool(rs.get("cold_review")) or (bool(rs.get("active")) and not rs.get("deadline_at"))
    deadline_ts = _parse_iso_ts(rs.get("deadline_at"))
    remaining_sec = 0 if cold_review else (max(0, int(round(deadline_ts - now_ts))) if (rs.get("active") and deadline_ts > 0) else 0)
    user_action = rs.get("user_action") or ""

    if user_action == "shutdown_and_pause":
        decision = "shutdown_and_pause"
    elif user_action == "submit_round" and pending_items:
        decision = "execute_revisions"
    elif user_action == "submit_round" and not pending_items:
        decision = "proceed_next"
    elif user_action == "finish_review":
        decision = "proceed_next"
    elif cold_review and rs.get("active"):
        decision = "wait_more"
    elif pending_items:
        decision = "wait_more" if (rs.get("active") and remaining_sec > 0) else "execute_revisions"
    else:
        decision = "wait_more" if (rs.get("active") and remaining_sec > 0) else "proceed_next"

    return {
        "active": bool(rs.get("active", False)),
        "cold_review": cold_review,
        "gate": rs.get("gate", ""),
        "round": int(cur_r.get("round", 1)),
        "round_status": cur_r.get("status", "collecting"),
        "started_at": rs.get("started_at", ""),
        "deadline_at": rs.get("deadline_at", ""),
        "last_revision_at": rs.get("last_revision_at", ""),
        "user_action": user_action,
        "remaining_sec": remaining_sec,
        "pending_count": len(pending_items),
        "pending_items": pending_items,
        "decision": decision,
    }


def _save_storyboard_snapshot(wdir: Path, reason: str = "edit") -> str | None:
    sb_path = wdir / "storyboard.json"
    if not sb_path.is_file():
        return None
    cur = _read_json(sb_path)
    if not isinstance(cur, dict):
        return None
    hdir = wdir / ".history"
    hdir.mkdir(parents=True, exist_ok=True)
    snap_id = f"v{int(time.time() * 1000)}"
    payload = {
        "id": snap_id,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "reason": reason,
        "title": cur.get("title", ""),
        "shot_count": len(cur.get("shots") or []),
        "storyboard": cur,
    }
    _write_json(hdir / f"{snap_id}.json", payload)
    # Prune beyond latest 20 snapshots
    snaps = sorted(hdir.glob("v*.json"), reverse=True)
    for old in snaps[20:]:
        try:
            old.unlink()
        except OSError:
            pass
    return snap_id


def _summarize_gpu_telemetry(wdir: Path) -> dict[str, Any] | None:
    p = wdir / "gpu_telemetry.jsonl"
    if not p.is_file():
        return None
    rows: list[dict[str, Any]] = []
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
            if isinstance(d, dict) and "ts" in d:
                rows.append(d)
        except Exception:
            continue
    if not rows:
        return None
    rows.sort(key=lambda r: float(r.get("ts") or 0.0))
    t0 = float(rows[0]["ts"])
    t1 = float(rows[-1]["ts"])
    n = len(rows)
    gpu_vals = [float(r.get("gpu_util") or 0.0) for r in rows]
    vram_vals = [float(r.get("vram_used_mb") or 0.0) for r in rows]
    vram_tot = max((float(r.get("vram_total_mb") or 0.0) for r in rows), default=0.0)

    idle_samples = sum(1 for g in gpu_vals if g < 10.0)
    idle_sec = 0.0
    stage_acc: dict[str, dict[str, Any]] = {}
    stage_order: list[str] = []
    for i, r in enumerate(rows):
        dt = 5.0
        if i + 1 < n:
            dt = max(1.0, min(30.0, float(rows[i + 1]["ts"]) - float(r["ts"])))
        g = gpu_vals[i]
        v = vram_vals[i]
        if g < 10.0:
            idle_sec += dt
        ph = str(r.get("phase") or "unknown")
        if ph not in stage_acc:
            stage_acc[ph] = {"phase": ph, "samples": 0, "duration_sec": 0.0, "gpu_sum": 0.0, "vram_sum": 0.0, "idle_samples": 0}
            stage_order.append(ph)
        sa = stage_acc[ph]
        sa["samples"] += 1
        sa["duration_sec"] += dt
        sa["gpu_sum"] += g
        sa["vram_sum"] += v
        if g < 10.0:
            sa["idle_samples"] += 1

    by_stage = []
    for ph in stage_order:
        sa = stage_acc[ph]
        cnt = max(1, sa["samples"])
        by_stage.append({
            "phase": ph,
            "samples": sa["samples"],
            "duration_sec": round(sa["duration_sec"], 1),
            "avg_gpu_util": round(sa["gpu_sum"] / cnt, 1),
            "avg_vram_mb": round(sa["vram_sum"] / cnt, 1),
            "idle_pct": round(sa["idle_samples"] / cnt * 100.0, 1),
        })

    # Downsample to <= 240 points for crisp SVG rendering
    max_pts = 240
    if n <= max_pts:
        sampled = rows
    else:
        step = (n - 1) / (max_pts - 1)
        sampled = [rows[int(round(i * step))] for i in range(max_pts)]

    points = []
    for r in sampled:
        v_used = float(r.get("vram_used_mb") or 0.0)
        v_pct = round((v_used / vram_tot) * 100.0, 1) if vram_tot > 0 else 0.0
        points.append({
            "t_sec": round(float(r["ts"]) - t0, 1),
            "gpu_util": round(float(r.get("gpu_util") or 0.0), 1),
            "vram_used_mb": round(v_used, 1),
            "vram_pct": v_pct,
            "phase": str(r.get("phase") or ""),
            "active_item": str(r.get("active_item") or ""),
        })

    avg_vram = sum(vram_vals) / n
    peak_vram = max(vram_vals)
    return {
        "sample_count": n,
        "duration_sec": round(max(t1 - t0, 5.0), 1),
        "avg_gpu_util": round(sum(gpu_vals) / n, 1),
        "max_gpu_util": round(max(gpu_vals), 1),
        "avg_vram_mb": round(avg_vram, 1),
        "peak_vram_mb": round(peak_vram, 1),
        "vram_total_mb": round(vram_tot, 1),
        "avg_vram_pct": round((avg_vram / vram_tot) * 100.0, 1) if vram_tot > 0 else 0.0,
        "peak_vram_pct": round((peak_vram / vram_tot) * 100.0, 1) if vram_tot > 0 else 0.0,
        "idle_sec": round(idle_sec, 1),
        "idle_pct": round(idle_samples / n * 100.0, 1),
        "by_stage": by_stage,
        "points": points,
    }


def _list_storyboard_snapshots(wdir: Path, limit: int = 20) -> list[dict[str, Any]]:
    hdir = wdir / ".history"
    if not hdir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(hdir.glob("v*.json"), reverse=True)[:limit]:
        d = _read_json(p)
        if isinstance(d, dict) and isinstance(d.get("storyboard"), dict):
            out.append(d)
    return out


def get_work_detail(work_id: str) -> dict[str, Any] | None:
    wdir = get_work_dir(work_id)
    sb = _read_json(wdir / "storyboard.json")
    if not isinstance(sb, dict):
        return None
    st = _read_json(wdir / "state.json", {"bgm": {}, "voices": {}, "shots": {}}) or {}
    cu = _read_json(wdir / "cu_report.json")
    post = _read_json(wdir / "output" / "postprocess_report.json")
    fb = _read_json(wdir / "feedback.json", []) or []

    # Enrich file existence flags for UI players
    assets: dict[str, Any] = {
        "has_final": (wdir / "output" / "final.mp4").is_file(),
        "has_clean": (wdir / "output" / "final_clean.mp4").is_file(),
        "has_compare": (wdir / "output" / "compare.mp4").is_file(),
        "has_source_audio": False,
        "style_anchor_image": "",
        "cast_lineup_image": "",
        "cast_images": {},
        "cast_sheets": {},
        "cast_variation_images": {},
        "cast_voices": {},
        "scene_images": {},
        "prop_images": {},
        "bgm_files": {},
        "shot_keyframes": {},
        "shot_keyframes_end": {},
        "shot_audio_guides": {},
        "shot_videos": {},
        "group_previs_videos": {},
    }
    sa_img = (sb.get("style_anchor") or {}).get("image_path") or ""
    if sa_img and (wdir / sa_img).is_file():
        assets["style_anchor_image"] = sa_img
    lineup_img = sb.get("cast_lineup_path") or ""
    if lineup_img and (wdir / lineup_img).is_file():
        assets["cast_lineup_image"] = lineup_img
    else:
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            if (wdir / "cast" / f"lineup{ext}").is_file():
                assets["cast_lineup_image"] = f"cast/lineup{ext}"
                break
    audio_cfg = sb.get("audio") or {}
    if audio_cfg.get("mode") == "source_audio" and (audio_cfg.get("source_file") or audio_cfg.get("source_audio_path")):
        sa = Path(audio_cfg.get("source_file") or audio_cfg.get("source_audio_path"))
        if not sa.is_absolute():
            sa = wdir / sa
        if sa.is_file():
            assets["has_source_audio"] = True
    vr_cfg = audio_cfg.get("vocal_remix") or {}
    raw_orig = str(vr_cfg.get("source_song_path") or "").strip()
    if raw_orig:
        op = Path(raw_orig)
        if not op.is_absolute() and (wdir / op).is_file():
            assets["original_song"] = raw_orig
    if (wdir / "audio" / "cover_song.wav").is_file():
        assets["cover_song"] = "audio/cover_song.wav"
    if (wdir / "audio" / "cover_vocals.wav").is_file():
        assets["cover_vocals"] = "audio/cover_vocals.wav"
    if (wdir / "audio" / "stems" / "vocals.wav").is_file():
        assets["stems_vocals"] = "audio/stems/vocals.wav"
    if (wdir / "audio" / "stems" / "instrumental.wav").is_file():
        assets["stems_instrumental"] = "audio/stems/instrumental.wav"
    for c in sb.get("cast", []):
        cid = c["id"]
        if c.get("image_path") and (wdir / c["image_path"]).is_file():
            assets["cast_images"][cid] = c["image_path"]
        if c.get("sheet_path") and (wdir / c["sheet_path"]).is_file():
            assets["cast_sheets"][cid] = c["sheet_path"]
        else:
            for ext in (".jpg", ".jpeg", ".png", ".webp"):
                if (wdir / "cast" / f"{cid}_sheet{ext}").is_file():
                    assets["cast_sheets"][cid] = f"cast/{cid}_sheet{ext}"
                    break
        for v in c.get("variations") or []:
            vid = v.get("id")
            if vid and v.get("image_path") and (wdir / v["image_path"]).is_file():
                assets["cast_variation_images"][f"{cid}:{vid}"] = v["image_path"]
        vrel = c.get("voice_path") or f"cast/{cid}_voice.wav"
        if (wdir / vrel).is_file():
            assets["cast_voices"][cid] = vrel
    for sc in sb.get("scenes") or []:
        sc_id = sc.get("id")
        if sc_id and sc.get("image_path") and (wdir / sc["image_path"]).is_file():
            assets["scene_images"][sc_id] = sc["image_path"]
    for pr in sb.get("props") or []:
        pr_id = pr.get("id")
        if pr_id and pr.get("image_path") and (wdir / pr["image_path"]).is_file():
            assets["prop_images"][pr_id] = pr["image_path"]
    for g in sb.get("shot_groups") or []:
        gid = g.get("id")
        mp = str(g.get("previs_master_video") or "").strip()
        if gid and mp and (wdir / mp).is_file():
            assets["group_previs_videos"][gid] = mp
    for b in sb.get("bgm_segments", []):
        bid = b["id"]
        for ext in (".wav", ".mp3", ".m4a", ".flac", ".ogg"):
            if (wdir / "bgm" / f"{bid}{ext}").is_file():
                assets["bgm_files"][bid] = f"bgm/{bid}{ext}"
                break
    for s in sb.get("shots", []):
        sid = s["id"]
        if s.get("keyframe_start") and (wdir / s["keyframe_start"]).is_file():
            assets["shot_keyframes"][sid] = s["keyframe_start"]
        if s.get("keyframe_end") and (wdir / s["keyframe_end"]).is_file():
            assets["shot_keyframes_end"][sid] = s["keyframe_end"]
        ag_raw = s.get("audio_guide") or f"shots/{sid}/audio_guide.wav"
        ag_p = Path(ag_raw) if Path(ag_raw).is_absolute() else (wdir / ag_raw)
        if ag_p.is_file():
            assets["shot_audio_guides"][sid] = ag_raw
        if (wdir / "shots" / sid / "final.mp4").is_file():
            assets["shot_videos"][sid] = f"shots/{sid}/final.mp4"
        elif (wdir / "shots" / sid / "raw.mp4").is_file():
            assets["shot_videos"][sid] = f"shots/{sid}/raw.mp4"

    ref_manifest = _read_json(wdir / "reference" / "manifest.json")
    ref_info: dict[str, Any] | None = None
    if isinstance(ref_manifest, dict):
        ref_info = dict(ref_manifest)
        vmd_p = wdir / "reference" / "VIDEO.md"
        if vmd_p.is_file():
            ref_info["video_md_preview"] = vmd_p.read_text(encoding="utf-8", errors="ignore")[:8000]
        rmd_p = wdir / "reference" / "rhythm.md"
        if rmd_p.is_file():
            ref_info["rhythm_md_preview"] = rmd_p.read_text(encoding="utf-8", errors="ignore")[:4000]

    series_sync: dict[str, Any] | None = None
    if sb.get("series_id"):
        parent_s = get_series_detail(sb["series_id"])
        if parent_s:
            s_ver = int(parent_s["series"].get("asset_version") or 1)
            w_ver = int(sb.get("asset_version") or 0)
            series_sync = {
                "series_id": sb["series_id"],
                "series_title": parent_s["series"].get("title", sb["series_id"]),
                "episode_number": sb.get("episode_number") or 1,
                "series_asset_version": s_ver,
                "work_asset_version": w_ver,
                "status": "synced" if w_ver >= s_ver else "outdated",
            }

    if assets.get("has_final") and isinstance(st, dict) and st.get("phase") != "done":
        st = {**st, "phase": "done", "done": True}

    return {
        "work_id": work_id,
        "work_dir": str(wdir),
        "storyboard": sb,
        "state": st,
        "cu_report": cu,
        "postprocess": post,
        "feedback": fb,
        "revisions": _load_revisions(wdir),
        "review_session": _compute_review_state(wdir),
        "series_sync": series_sync,
        "tasks": list_tasks(work_id=work_id),
        "lint_warnings": lint_storyboard(sb),
        "audio_analysis": _read_json(wdir / "audio_analysis.json"),
        "gpu_telemetry": _summarize_gpu_telemetry(wdir),
        "assets": assets,
        "reference": ref_info,
    }


class StudioHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        if os.environ.get("FRAMEFORGE_DEBUG"):
            super().log_message(fmt, *args)

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_body_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8")) if raw else {}

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _serve_file_with_range(self, file_path: Path) -> None:
        if not file_path.is_file():
            self._send_json({"error": "File not found"}, 404)
            return
        size = file_path.stat().st_size
        ctype, _ = mimetypes.guess_type(str(file_path))
        ctype = ctype or "application/octet-stream"
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                start = int(m.group(1)) if m.group(1) else 0
                end = int(m.group(2)) if m.group(2) else (size - 1)
                start = max(0, min(start, size - 1))
                end = max(start, min(end, size - 1))
                length = end - start + 1
                self.send_response(206)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length", str(length))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                with file_path.open("rb") as f:
                    f.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = f.read(min(65536, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                return

        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(size))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        with file_path.open("rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def _serve_sse(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        q = BUS.subscribe()
        try:
            self.wfile.write(b"event: connected\ndata: {\"ok\": true}\n\n")
            self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=20.0)
                    self.wfile.write(msg.encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            BUS.unsubscribe(q)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path == "/api/health":
            cfg = load_config()
            port = self.server.server_port
            bind_host = self.server.server_address[0]
            lan_url = f"http://{detect_lan_ip()}:{port}" if bind_host in ("0.0.0.0", "::", "") else f"http://{bind_host}:{port}"
            self._send_json({
                "ok": True,
                "pid": os.getpid(),
                "bind_host": bind_host,
                "port": port,
                "lan_url": lan_url,
                "storage_mode": cfg["storage"]["mode"],
                "works_root": str(get_works_root(cfg)),
            })
            return

        if path == "/api/events":
            self._serve_sse()
            return

        if path == "/api/config":
            cfg = load_config()
            port = self.server.server_port
            bind_host = self.server.server_address[0]
            lan_url = f"http://{detect_lan_ip()}:{port}" if bind_host in ("0.0.0.0", "::", "") else f"http://{bind_host}:{port}"
            self._send_json({
                **cfg,
                "resolved_works_root": str(get_works_root(cfg)),
                "resolved_data_root": str(get_data_root(cfg)),
                "resolved_db_path": str(get_db_path(cfg)),
                "lan_url": lan_url,
            })
            return

        if path == "/api/recipes":
            self._send_json({"recipes": list_all_recipes()})
            return

        if path == "/api/style-templates":
            self._send_json(list_style_templates())
            return

        if path == "/api/models":
            reg_path = REPO_ROOT / "skills" / "frameforge-director" / "references" / "model_registry.json"
            if reg_path.is_file():
                self._send_json(json.loads(reg_path.read_text(encoding="utf-8")))
            else:
                self._send_json({"categories": [], "models": []})
            return

        if path == "/api/template-sources":
            self._send_json({"sources": list_template_sources()})
            return

        if path == "/api/community-templates":
            qs = urllib.parse.parse_qs(parsed.query)
            res = list_community_templates(
                source_id=(qs.get("source") or [""])[0],
                category=(qs.get("category") or [""])[0],
                query=(qs.get("q") or [""])[0],
                favorites_only=(qs.get("favorites_only") or ["0"])[0] in ("1", "true", "yes"),
                page=int((qs.get("page") or ["1"])[0] or 1),
                page_size=int((qs.get("page_size") or ["24"])[0] or 24),
            )
            self._send_json(res)
            return

        m_ct_one = re.match(r"^/api/community-templates/([^/]+)/(.+)$", path)
        if m_ct_one:
            item = get_community_template(m_ct_one.group(1), m_ct_one.group(2))
            if not item:
                self._send_json({"error": "Community template not found"}, 404)
            else:
                self._send_json({"template": item})
            return

        m_cm = re.match(r"^/api/community-media/([^/]+)/([^/]+)$", path)
        if m_cm:
            fpath = resolve_community_media_path(m_cm.group(1), m_cm.group(2))
            if not fpath or not fpath.is_file():
                self._send_json({"error": "Community media not found"}, 404)
            else:
                self._serve_file_with_range(fpath)
            return

        m_tm = re.match(r"^/api/template-media/([^/]+)$", path)
        if m_tm:
            fname = Path(m_tm.group(1)).name
            fpath = get_template_media_dir() / fname
            if not fpath.is_file():
                self._send_json({"error": "Template media not found"}, 404)
            else:
                self._serve_file_with_range(fpath)
            return

        m_rec = re.match(r"^/api/recipes/([^/]+)$", path)
        if m_rec:
            rec = get_recipe(m_rec.group(1))
            if not rec:
                self._send_json({"error": "Recipe not found"}, 404)
            else:
                self._send_json(rec)
            return

        if path == "/api/works":
            self._send_json({"works": list_all_works()})
            return

        if path == "/api/global-assets":
            self._send_json(list_global_assets())
            return

        if path == "/api/assets":
            q_params = urllib.parse.parse_qs(parsed.query)
            kind = (q_params.get("kind") or [""])[0] or None
            self._send_json(list_assets(kind=kind))
            return

        m_ast_imp = re.match(r"^/api/assets/importable/([^/]+)$", path)
        if m_ast_imp:
            try:
                self._send_json(list_importable_from_work(m_ast_imp.group(1)))
            except FileNotFoundError as exc:
                self._send_json({"error": str(exc)}, 404)
            return

        m_ast_med = re.match(r"^/api/assets/([^/]+)/media/([^/]+)$", path)
        if m_ast_med:
            aid = Path(m_ast_med.group(1)).name
            fname = Path(m_ast_med.group(2)).name
            fpath = get_assets_media_root() / aid / fname
            if not fpath.is_file():
                self._send_json({"error": "Asset media not found"}, 404)
            else:
                self._serve_file_with_range(fpath)
            return

        if path == "/api/engines/probe":
            self._send_json(probe_engines())
            return

        if path == "/api/workers":
            self._send_json({"workers": list_workers(), "seq": DOORBELL.seq})
            return

        if path == "/api/doorbell/status":
            qs = urllib.parse.parse_qs(parsed.query)
            self._send_json(DOORBELL.overview(work_id=(qs.get("work_id") or [None])[0]))
            return

        if path == "/api/tasks":
            qs = urllib.parse.parse_qs(parsed.query)
            self._send_json({
                "tasks": list_tasks(
                    work_id=(qs.get("work_id") or [None])[0],
                    status=(qs.get("status") or [None])[0],
                    kind=(qs.get("kind") or [None])[0],
                ),
                "seq": DOORBELL.seq,
            })
            return

        if path == "/api/tasks/wait":
            qs = urllib.parse.parse_qs(parsed.query)
            kinds_raw = (qs.get("kinds") or [""])[0]
            kinds = [k for k in kinds_raw.split(",") if k.strip()] if kinds_raw else None
            res = DOORBELL.wait(
                role=(qs.get("role") or ["worker"])[0],
                work_id=(qs.get("work_id") or [""])[0],
                task_id=(qs.get("task_id") or [""])[0],
                kinds=kinds,
                assignee=(qs.get("assignee") or [""])[0],
                listener_id=(qs.get("listener_id") or [""])[0],
                since_seq=int((qs.get("since_seq") or ["0"])[0] or "0"),
                timeout=float((qs.get("timeout") or ["30"])[0] or "30"),
            )
            self._send_json(res)
            return

        m_wt = re.match(r"^/api/works/([^/]+)/tasks$", path)
        if m_wt:
            self._send_json({"tasks": list_tasks(work_id=m_wt.group(1)), "seq": DOORBELL.seq})
            return

        if path == "/api/series":
            self._send_json({"series": list_all_series()})
            return

        m_sf = re.match(r"^/api/series/([^/]+)/files/(.+)$", path)
        if m_sf:
            sdir = get_series_dir(m_sf.group(1)).resolve()
            target = (sdir / m_sf.group(2)).resolve()
            if sdir not in target.parents and target != sdir:
                self._send_json({"error": "Forbidden path"}, 403)
                return
            self._serve_file_with_range(target)
            return

        m_ser = re.match(r"^/api/series/([^/]+)$", path)
        if m_ser:
            detail = get_series_detail(m_ser.group(1))
            if not detail:
                self._send_json({"error": "Series not found"}, 404)
            else:
                self._send_json(detail)
            return

        m_wf = re.match(r"^/api/works/([^/]+)/files/(.+)$", path)
        if m_wf:
            wdir = get_work_dir(m_wf.group(1)).resolve()
            target = (wdir / m_wf.group(2)).resolve()
            if wdir not in target.parents and target != wdir:
                self._send_json({"error": "Forbidden path"}, 403)
                return
            self._serve_file_with_range(target)
            return

        m_sa = re.match(r"^/api/works/([^/]+)/source-audio$", path)
        if m_sa:
            wid = m_sa.group(1)
            wdir = get_work_dir(wid)
            sb = _read_json(wdir / "storyboard.json") or {}
            sf = (sb.get("audio") or {}).get("source_file") or ""
            if not sf:
                self._send_json({"error": "No source_audio configured"}, 404)
                return
            sa_path = Path(sf)
            if not sa_path.is_absolute():
                sa_path = wdir / sa_path
            self._serve_file_with_range(sa_path.resolve())
            return

        m_sag = re.match(r"^/api/works/([^/]+)/shot-audio-guide/([^/]+)$", path)
        if m_sag:
            wid, sid = m_sag.group(1), m_sag.group(2)
            wdir = get_work_dir(wid)
            sb = _read_json(wdir / "storyboard.json") or {}
            shot = next((s for s in sb.get("shots", []) if s.get("id") == sid), None)
            ag_raw = (shot or {}).get("audio_guide") or f"shots/{sid}/audio_guide.wav"
            ag_path = Path(ag_raw)
            if not ag_path.is_absolute():
                ag_path = wdir / ag_path
            self._serve_file_with_range(ag_path.resolve())
            return

        m_exp = re.match(r"^/api/works/([^/]+)/export\.md$", path)
        if m_exp:
            wid = m_exp.group(1)
            wdir = get_work_dir(wid)
            sb = _read_json(wdir / "storyboard.json")
            if not isinstance(sb, dict):
                self._send_json({"error": "Work not found"}, 404)
                return
            md_bytes = render_video_md(sb).encode("utf-8")
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Type", "text/markdown; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{wid}.md"')
            self.send_header("Content-Length", str(len(md_bytes)))
            self.end_headers()
            self.wfile.write(md_bytes)
            return

        m_rev = re.match(r"^/api/works/([^/]+)/revisions$", path)
        if m_rev:
            wdir = get_work_dir(m_rev.group(1))
            self._send_json({
                "revisions": _load_revisions(wdir),
                "review_session": _compute_review_state(wdir),
            })
            return

        m_hist = re.match(r"^/api/works/([^/]+)/history$", path)
        if m_hist:
            wdir = get_work_dir(m_hist.group(1))
            self._send_json({"snapshots": _list_storyboard_snapshots(wdir)})
            return

        m_gpu = re.match(r"^/api/works/([^/]+)/gpu-telemetry$", path)
        if m_gpu:
            wdir = get_work_dir(m_gpu.group(1))
            self._send_json({"gpu_telemetry": _summarize_gpu_telemetry(wdir)})
            return

        m_fb = re.match(r"^/api/works/([^/]+)/feedback$", path)
        if m_fb:
            wdir = get_work_dir(m_fb.group(1))
            self._send_json({"feedback": _read_json(wdir / "feedback.json", []) or []})
            return

        m_wk = re.match(r"^/api/works/([^/]+)$", path)
        if m_wk:
            detail = get_work_detail(m_wk.group(1))
            if not detail:
                self._send_json({"error": "Work not found"}, 404)
            else:
                self._send_json(detail)
            return

        # Serve static React/Vite build (studio/web/dist)
        if WEB_DIST_DIR.is_dir():
            rel = path.lstrip("/") or "index.html"
            cand = (WEB_DIST_DIR / rel).resolve()
            if WEB_DIST_DIR.resolve() in cand.parents and cand.is_file():
                self._serve_file_with_range(cand)
                return
            index_html = WEB_DIST_DIR / "index.html"
            if index_html.is_file():
                self._serve_file_with_range(index_html)
                return

        self._send_json({"error": "Frontend dist not built yet. Run npm run build inside studio/web."}, 404)

    def do_PUT(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        try:
            body = self._read_body_json()
            if path == "/api/config":
                cfg = save_config(body)
                BUS.publish("config_updated", {"storage_mode": cfg["storage"]["mode"]})
                self._send_json({**cfg, "resolved_works_root": str(get_works_root(cfg))})
                return

            m_sb = re.match(r"^/api/works/([^/]+)/storyboard$", path)
            if m_sb:
                wid = m_sb.group(1)
                errs = validate_storyboard(body)
                if errs:
                    self._send_json({"error": "Invalid storyboard", "details": errs}, 400)
                    return
                wdir = get_work_dir(wid)
                wdir.mkdir(parents=True, exist_ok=True)
                _save_storyboard_snapshot(wdir, reason="storyboard_put")
                _write_json(wdir / "storyboard.json", body)
                rea_dir = ((body.get("remake") or {}).get("rea_dir") or "").strip()
                if rea_dir and not (wdir / "reference" / "manifest.json").is_file():
                    _snapshot_rea_reference(wdir, rea_dir)
                BUS.publish("storyboard_updated", {"work_id": wid})
                self._send_json({"ok": True, "work_id": wid})
                return

            m_st_del = re.match(r"^/api/style-templates/([^/]+)/([^/]+)$", path)
            if m_st_del:
                res = delete_style_template(m_st_del.group(1), m_st_del.group(2))
                BUS.publish("recipe_updated", {"kind": m_st_del.group(1), "deleted_id": m_st_del.group(2)})
                self._send_json(res)
                return

            m_wk_del = re.match(r"^/api/workers/([^/]+)$", path)
            if m_wk_del:
                res = unregister_worker(m_wk_del.group(1))
                BUS.publish("workers_updated", {"agent_name": m_wk_del.group(1), "removed": res["removed"]})
                self._send_json(res)
                return

            m_ri = re.match(r"^/api/works/([^/]+)/revisions/items/([^/]+)$", path)
            if m_ri:
                wid, item_id = m_ri.group(1), m_ri.group(2)
                wdir = get_work_dir(wid)
                rev = _load_revisions(wdir)
                updated = None
                for rnd in rev.get("rounds", []):
                    for it in rnd.get("items", []):
                        if it.get("id") == item_id:
                            for fld in ("prompt", "comment", "provider_override", "status", "mode"):
                                if fld in body:
                                    it[fld] = body[fld]
                            updated = it
                            break
                if not updated:
                    self._send_json({"error": "Revision item not found"}, 404)
                    return
                _save_revisions(wdir, rev)
                BUS.publish("revisions_updated", {"work_id": wid, "item_id": item_id})
                self._send_json({"ok": True, "item": updated, "revisions": rev})
                return

            m_ser_put = re.match(r"^/api/series/([^/]+)$", path)
            if m_ser_put:
                sid = m_ser_put.group(1)
                detail = update_series(sid, body)
                BUS.publish("series_updated", {"series_id": sid})
                self._send_json(detail)
                return

            m_ast_put = re.match(r"^/api/assets/([^/]+)$", path)
            if m_ast_put:
                aid = m_ast_put.group(1)
                res = update_asset(aid, body)
                BUS.publish("assets_updated", {"asset_id": aid})
                self._send_json(res)
                return

            m_led_put = re.match(r"^/api/series/([^/]+)/ledger$", path)
            if m_led_put:
                sid = m_led_put.group(1)
                led = update_series_ledger(sid, body)
                BUS.publish("series_updated", {"series_id": sid, "ledger": True})
                self._send_json({"ok": True, "ledger": led})
                return

            self._send_json({"error": "Not found"}, 404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, 400)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        try:
            m_st_del = re.match(r"^/api/style-templates/([^/]+)/([^/]+)$", path)
            if m_st_del:
                res = delete_style_template(m_st_del.group(1), m_st_del.group(2))
                BUS.publish("recipe_updated", {"kind": m_st_del.group(1), "deleted_id": m_st_del.group(2)})
                self._send_json(res)
                return

            m_ast_del = re.match(r"^/api/assets/([^/]+)$", path)
            if m_ast_del:
                aid = m_ast_del.group(1)
                try:
                    res = delete_asset(aid)
                except AssetInUseError as exc:
                    self._send_json({"error": str(exc), "code": "ASSET_IN_USE", "referenced_by": exc.references}, 409)
                    return
                BUS.publish("assets_updated", {"deleted_id": aid})
                self._send_json(res)
                return

            m_wk_del = re.match(r"^/api/workers/([^/]+)$", path)
            if m_wk_del:
                res = unregister_worker(m_wk_del.group(1))
                BUS.publish("workers_updated", {"agent_name": m_wk_del.group(1), "removed": res["removed"]})
                self._send_json(res)
                return

            m_ri = re.match(r"^/api/works/([^/]+)/revisions/items/([^/]+)$", path)
            if m_ri:
                wid, item_id = m_ri.group(1), m_ri.group(2)
                wdir = get_work_dir(wid)
                rev = _load_revisions(wdir)
                cur_r = _current_round_obj(rev)
                before = len(cur_r.get("items", []))
                cur_r["items"] = [it for it in cur_r.get("items", []) if it.get("id") != item_id]
                if len(cur_r["items"]) == before:
                    self._send_json({"error": "Revision item not found in current round"}, 404)
                    return
                _save_revisions(wdir, rev)
                BUS.publish("revisions_updated", {"work_id": wid, "deleted_id": item_id})
                self._send_json({"ok": True, "revisions": rev, "review_session": _compute_review_state(wdir)})
                return

            m_work_del = re.match(r"^/api/works/([^/]+)$", path)
            if m_work_del:
                wid = m_work_del.group(1)
                wdir = get_work_dir(wid)
                if not wdir.exists():
                    self._send_json({"error": f"作品不存在: {wid}"}, 404)
                    return
                linked_sid = ""
                sb_file = wdir / "storyboard.json"
                if sb_file.is_file():
                    try:
                        sb_data = json.loads(sb_file.read_text(encoding="utf-8"))
                        linked_sid = str(sb_data.get("series_id") or "").strip()
                    except Exception:
                        pass
                if linked_sid:
                    sdir = get_series_dir(linked_sid)
                    sf = sdir / "series.json"
                    if sf.is_file():
                        try:
                            sdata = json.loads(sf.read_text(encoding="utf-8"))
                            sdata["episodes"] = [e for e in (sdata.get("episodes") or []) if e.get("work_id") != wid]
                            if sdata.get("pilot_work_id") == wid:
                                sdata["pilot_work_id"] = ""
                            sf.write_text(json.dumps(sdata, ensure_ascii=False, indent=2), encoding="utf-8")
                            BUS.publish("series_updated", {"series_id": linked_sid, "removed_work_id": wid})
                        except Exception:
                            pass
                shutil.rmtree(wdir)
                BUS.publish("works_updated", {"deleted_id": wid})
                self._send_json({"ok": True, "deleted_id": wid})
                return

            m_ser_del = re.match(r"^/api/series/([^/]+)$", path)
            if m_ser_del:
                sid = m_ser_del.group(1)
                sdir = get_series_dir(sid)
                if not sdir.exists():
                    self._send_json({"error": f"项目不存在: {sid}"}, 404)
                    return
                preserved: list[str] = []
                wroot = get_works_root()
                if wroot.is_dir():
                    for wsub in wroot.iterdir():
                        sf = wsub / "storyboard.json"
                        if not sf.is_file():
                            continue
                        try:
                            sb_data = json.loads(sf.read_text(encoding="utf-8"))
                            if str(sb_data.get("series_id") or "") == sid:
                                sb_data.pop("series_id", None)
                                sb_data.pop("episode_number", None)
                                sf.write_text(json.dumps(sb_data, ensure_ascii=False, indent=2), encoding="utf-8")
                                preserved.append(wsub.name)
                        except Exception:
                            pass
                shutil.rmtree(sdir)
                BUS.publish("series_updated", {"deleted_id": sid})
                if preserved:
                    BUS.publish("works_updated", {"series_unlinked": sid, "preserved_episodes": preserved})
                self._send_json({"ok": True, "deleted_id": sid, "preserved_episodes": preserved})
                return

            m_rec_del = re.match(r"^/api/recipes/([^/]+)$", path)
            if m_rec_del:
                rname = m_rec_del.group(1)
                udir = get_user_recipes_dir()
                r_dir = udir / rname
                r_file = udir / f"{rname}.json"
                if r_dir.is_dir():
                    shutil.rmtree(r_dir)
                elif r_file.is_file():
                    r_file.unlink()
                else:
                    self._send_json({"error": f"仅支持删除自定义配方（内置配方 {rname} 不可删除）"}, 400)
                    return
                BUS.publish("recipe_updated", {"deleted_name": rname})
                self._send_json({"ok": True, "deleted_name": rname})
                return
            self._send_json({"error": "Not found"}, 404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, 400)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        try:
            body = self._read_body_json()

            if path == "/api/assets":
                res = create_asset(body)
                BUS.publish("assets_updated", {"asset_id": res["asset"]["id"]})
                self._send_json(res, 201)
                return

            m_src_sync = re.match(r"^/api/template-sources/([^/]+)/sync$", path)
            if m_src_sync:
                sid = m_src_sync.group(1)
                res = sync_template_source(
                    sid,
                    git_pull=bool(body.get("git_pull", False)),
                    force=bool(body.get("force", False)),
                )
                BUS.publish("recipe_updated", {"source_synced": sid})
                self._send_json(res)
                return

            if path == "/api/community-templates/favorite":
                sid = str(body.get("source_id") or "").strip()
                tid = str(body.get("template_id") or "").strip()
                fav = bool(body.get("favorite", True))
                res = set_template_favorite(sid, tid, fav)
                BUS.publish("recipe_updated", {"favorite_toggled": f"{sid}:{tid}", "is_favorite": fav})
                self._send_json(res)
                return

            if path == "/api/assets/import-from-work":
                wid = str(body.get("work_id") or "").strip()
                sel_items = body.get("items") or []
                link = bool(body.get("link", False))
                res = import_from_work(wid, sel_items, link=link)
                BUS.publish("assets_updated", {"imported_from": wid, "count": len(res["imported"])})
                if link:
                    BUS.publish("storyboard_updated", {"work_id": wid})
                self._send_json(res, 201)
                return

            m_att = re.match(r"^/api/works/([^/]+)/attach-asset$", path)
            if m_att:
                wid = m_att.group(1)
                aid = str(body.get("asset_id") or "").strip()
                res = attach_asset_to_work(wid, aid)
                BUS.publish("storyboard_updated", {"work_id": wid})
                BUS.publish("assets_updated", {"attached_id": aid, "work_id": wid})
                self._send_json(res)
                return

            m_unl = re.match(r"^/api/works/([^/]+)/unlink-asset$", path)
            if m_unl:
                wid = m_unl.group(1)
                aid = str(body.get("asset_id") or "").strip()
                res = unlink_asset_from_work(wid, aid)
                BUS.publish("storyboard_updated", {"work_id": wid})
                BUS.publish("assets_updated", {"unlinked_id": aid, "work_id": wid})
                self._send_json(res)
                return

            if path == "/api/recipes":
                saved = save_recipe(body)
                self._send_json(saved, 201)
                return

            if path == "/api/template-media":
                fname = str(body.get("filename") or "sample.png")
                b64 = str(body.get("data_base64") or "")
                if "," in b64 and b64.strip().startswith("data:"):
                    b64 = b64.split(",", 1)[1]
                if not b64:
                    self._send_json({"error": "data_base64 is required"}, 400)
                    return
                raw = base64.b64decode(b64)
                if len(raw) > 40 * 1024 * 1024:
                    self._send_json({"error": "File too large (max 40MB)"}, 413)
                    return
                res = save_template_media(fname, raw)
                self._send_json(res, 201)
                return

            m_st_save = re.match(r"^/api/style-templates/([^/]+)$", path)
            if m_st_save:
                res = save_style_template(m_st_save.group(1), body)
                BUS.publish("recipe_updated", {"kind": m_st_save.group(1), "id": res["item"]["id"]})
                self._send_json(res, 201)
                return

            m_les = re.match(r"^/api/recipes/([^/]+)/lessons$", path)
            if m_les:
                name = m_les.group(1)
                rec = get_recipe(name)
                if not rec:
                    self._send_json({"error": "Recipe not found"}, 404)
                    return
                lesson = str(body.get("lesson") or "").strip()
                if not lesson:
                    self._send_json({"error": "lesson is required"}, 400)
                    return
                rec.setdefault("lessons", [])
                if lesson not in rec["lessons"]:
                    rec["lessons"].append(lesson)
                saved = save_recipe(rec)
                self._send_json(saved)
                return

            if path == "/api/series":
                detail = create_series(body)
                BUS.publish("series_updated", {"series_id": detail["series_id"], "created": True})
                self._send_json(detail, 201)
                return

            m_ser_ep = re.match(r"^/api/series/([^/]+)/episodes$", path)
            if m_ser_ep:
                sid = m_ser_ep.group(1)
                res = create_next_episode(
                    sid,
                    episode_number=body.get("episode_number"),
                    title=body.get("title"),
                    outline=body.get("outline"),
                )
                BUS.publish("series_updated", {"series_id": sid, "work_id": res["work_id"]})
                BUS.publish("work_created", {"work_id": res["work_id"]})
                self._send_json(res, 201)
                return

            m_ser_mrg = re.match(r"^/api/series/([^/]+)/merge$", path)
            if m_ser_mrg:
                sid = m_ser_mrg.group(1)
                res = merge_series_episodes(sid)
                BUS.publish("series_updated", {"series_id": sid, "merged": True})
                self._send_json(res)
                return

            m_grp_slice = re.match(r"^/api/works/([^/]+)/groups/([^/]+)/slice-previs$", path)
            if m_grp_slice:
                wid, gid = m_grp_slice.group(1), m_grp_slice.group(2)
                wdir = get_work_dir(wid)
                sb = _read_json(wdir / "storyboard.json")
                if not isinstance(sb, dict):
                    self._send_json({"error": "Work not found"}, 404)
                    return
                grp = next((g for g in (sb.get("shot_groups") or []) if g.get("id") == gid), None)
                if not grp:
                    self._send_json({"error": f"Shot group not found: {gid}"}, 404)
                    return
                master_rel = str(body.get("previs_master_video") or grp.get("previs_master_video") or "").strip()
                if not master_rel:
                    self._send_json({"error": "previs_master_video is required on this shot group"}, 400)
                    return
                master_p = Path(master_rel) if Path(master_rel).is_absolute() else (wdir / master_rel)
                if not master_p.is_file():
                    self._send_json({"error": f"Master previs video not found: {master_p}"}, 404)
                    return
                members = [s for s in (sb.get("shots") or []) if s.get("group_id") == gid]
                if not members:
                    self._send_json({"error": f"No shots assigned to group {gid}"}, 400)
                    return
                _save_storyboard_snapshot(wdir, reason=f"before_slice_group_{gid}")
                auto_chain = grp.get("auto_chain_continuity", True)
                cursor_sec = 0.0
                sliced = []
                for idx_m, s in enumerate(members):
                    dur = max(0.5, float(s.get("duration_sec") or 5.0))
                    out_rel = f"shots/{s['id']}/drive.mp4"
                    out_p = wdir / out_rel
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    subprocess.run(
                        [
                            "ffmpeg", "-y",
                            "-ss", f"{cursor_sec:.3f}",
                            "-t", f"{dur:.3f}",
                            "-i", str(master_p),
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                            "-pix_fmt", "yuv420p", "-an",
                            str(out_p),
                        ],
                        check=True,
                        capture_output=True,
                    )
                    s["drive_video"] = out_rel
                    s["h3_mode"] = "video_drive"
                    if auto_chain:
                        if idx_m > 0:
                            s["keyframe_start_mode"] = "prev_tail"
                        if idx_m < len(members) - 1:
                            s["transition_out"] = "continue"
                    sliced.append({"shot_id": s["id"], "start_sec": round(cursor_sec, 3), "duration_sec": dur, "drive_video": out_rel})
                    cursor_sec += dur
                grp["previs_master_video"] = master_rel
                _write_json(wdir / "storyboard.json", sb)
                (wdir / "VIDEO.md").write_text(render_video_md(sb), encoding="utf-8")
                BUS.publish("storyboard_updated", {"work_id": wid, "group_id": gid})
                self._send_json({"ok": True, "group_id": gid, "sliced": sliced, "storyboard": sb})
                return

            m_prom = re.match(r"^/api/works/([^/]+)/promote-to-series$", path)
            if m_prom:
                wid = m_prom.group(1)
                detail = promote_work_to_series(
                    wid,
                    series_id=body.get("series_id"),
                    title=body.get("title"),
                    mode=str(body.get("mode") or "episode_1"),
                )
                BUS.publish("series_updated", {"series_id": detail["series_id"], "promoted_from": wid, "mode": body.get("mode") or "episode_1"})
                BUS.publish("storyboard_updated", {"work_id": wid})
                self._send_json(detail, 201)
                return

            m_sync_ser = re.match(r"^/api/works/([^/]+)/sync-series-assets$", path)
            if m_sync_ser:
                wid = m_sync_ser.group(1)
                _save_storyboard_snapshot(get_work_dir(wid), reason="before_series_sync")
                res = sync_work_from_series(wid, overwrite_local=bool(body.get("overwrite_local")))
                BUS.publish("storyboard_updated", {"work_id": wid, "synced_series": res["series_id"]})
                self._send_json(res)
                return

            if path == "/api/works":
                wid = str(body.get("work_id") or "").strip()
                title = str(body.get("title") or wid).strip()
                if not re.match(r"^[a-z0-9][a-z0-9-_]{1,63}$", wid):
                    self._send_json({"error": "work_id must match ^[a-z0-9][a-z0-9-_]{1,63}$"}, 400)
                    return
                recipe_name = body.get("recipe") or "comedy-short-drama"
                rec = get_recipe(recipe_name) or {}
                defs = rec.get("defaults") or {}
                r_inputs = body.get("recipe_inputs") if isinstance(body.get("recipe_inputs"), dict) else {}
                rea_dir = str(body.get("rea_dir") or ((body.get("storyboard") or {}).get("remake") or {}).get("rea_dir") or "").strip()
                source_video = str(body.get("source_video") or ((body.get("storyboard") or {}).get("remake") or {}).get("source_video") or "").strip()
                remake_notes = str(body.get("remake_notes") or "").strip()

                if body.get("storyboard"):
                    sb = body["storyboard"]
                else:
                    import copy as _copy
                    res_obj = _copy.deepcopy(defs.get("resolution") or {"width": 1280, "height": 720, "fps": 24})
                    aud_obj = _copy.deepcopy(defs.get("audio") or {"mode": "native_h3", "subtitles": True, "subtitle_mode": "bilingual"})
                    ro_obj = _copy.deepcopy(defs.get("render_options") or {"representative_gate": True})
                    v_prov = str(r_inputs.get("code_engine") or defs.get("video_provider") or "colab_h3")
                    h3_m = "video_drive" if rea_dir else str(defs.get("h3_mode") or "ref2va")
                    style_tpl = str(body.get("style_template_id") or defs.get("style_template_id") or "")

                    # Apply dynamic recipe_inputs overrides (user can still edit everything in Gate 1)
                    rp_map = {
                        "16x9_720p_24": (1280, 720, 24, "none", 24),
                        "9x16_720p_24": (720, 1280, 24, "none", 24),
                        "16x9_1080p_24": (1920, 1080, 24, "1080p_photo", 24),
                        "9x16_1080p_24": (1080, 1920, 24, "1080p_photo", 24),
                        "16x9_1080p_30": (1920, 1080, 30, "none", 24),
                        "9x16_1080p_30": (1080, 1920, 30, "none", 24),
                        "16x9_1080p_60": (1920, 1080, 60, "1080p_photo", 60),
                        "9x16_1080p_60": (1080, 1920, 60, "1080p_photo", 60),
                    }
                    if r_inputs.get("resolution_preset") in rp_map:
                        rw, rh, rfps, rcup, rcfps = rp_map[r_inputs["resolution_preset"]]
                        res_obj = {"width": rw, "height": rh, "fps": rfps}
                        if v_prov == "colab_h3":
                            ro_obj["cloud_upscale"] = rcup
                            ro_obj["cloud_fps"] = rcfps
                    if r_inputs.get("quality_preset"):
                        ro_obj["quality_preset"] = str(r_inputs["quality_preset"])
                    if r_inputs.get("action_workflow"):
                        ro_obj["workflow_template_id"] = str(r_inputs["action_workflow"])
                    if r_inputs.get("subtitle_mode"):
                        sm = str(r_inputs["subtitle_mode"])
                        aud_obj["subtitle_mode"] = sm
                        aud_obj["subtitles"] = sm != "none"
                    if "enable_vocal_remix" in r_inputs:
                        aud_obj.setdefault("vocal_remix", {})["enabled"] = bool(r_inputs["enable_vocal_remix"])
                    if r_inputs.get("source_song_path"):
                        ssp = str(r_inputs["source_song_path"]).strip()
                        aud_obj["source_audio_path"] = ssp
                        aud_obj.setdefault("vocal_remix", {})["source_song_path"] = ssp
                    if r_inputs.get("separator_mode"):
                        aud_obj.setdefault("vocal_remix", {})["separator"] = str(r_inputs["separator_mode"])
                    if r_inputs.get("remix_lyrics_theme"):
                        aud_obj.setdefault("vocal_remix", {})["lyrics"] = str(r_inputs["remix_lyrics_theme"])

                    first_shot: dict[str, Any] = {
                        "id": "shot_01",
                        "title": "开场镜头（待导演 Agent 展开）",
                        "duration_sec": 6,
                        "video_provider": v_prov,
                        "h3_mode": h3_m,
                        "prompt": body.get("logline") or remake_notes or "Draft shot prompt",
                        "transition_out": "cut",
                        "representative": True,
                    }
                    if defs.get("video_style_id"):
                        first_shot["video_style_id"] = defs["video_style_id"]
                    if ro_obj.get("workflow_template_id"):
                        first_shot["workflow_template_id"] = ro_obj["workflow_template_id"]
                    if ro_obj.get("quality_preset"):
                        first_shot["quality_preset"] = ro_obj["quality_preset"]

                    sb = {
                        "version": "1.0",
                        "work_id": wid,
                        "title": title,
                        "recipe": recipe_name,
                        "logline": body.get("logline", ""),
                        "style": body.get("style", ""),
                        "resolution": res_obj,
                        "audio": aud_obj,
                        "render_options": ro_obj,
                        "cast": [],
                        "bgm_segments": [],
                        "shots": [first_shot],
                    }
                    if style_tpl:
                        sb["style_template_id"] = style_tpl
                    if r_inputs:
                        sb["recipe_inputs"] = r_inputs
                    if r_inputs.get("use_white_model"):
                        sb["shot_groups"] = [{
                            "id": "grp_01",
                            "title": "一镜到底白模预演组 1",
                            "mode": "continuous_oner",
                            "previs_engine": "threejs_previs",
                            "previs_master_video": "groups/grp_01/master_previs.mp4",
                            "auto_chain_continuity": True,
                        }]
                        first_shot["group_id"] = "grp_01"
                if rea_dir or source_video or remake_notes:
                    rm = dict(sb.get("remake") or {})
                    if rea_dir:
                        rm["rea_dir"] = rea_dir
                        rm.setdefault("mode", "rea_high_fidelity")
                    if source_video:
                        rm["source_video"] = source_video
                    if remake_notes:
                        rm["notes"] = remake_notes
                    sb["remake"] = rm
                errs = validate_storyboard(sb)
                if errs:
                    self._send_json({"error": "Invalid storyboard", "details": errs}, 400)
                    return
                wdir = get_work_dir(wid)
                wdir.mkdir(parents=True, exist_ok=True)
                _write_json(wdir / "storyboard.json", sb)
                ref_snap = _snapshot_rea_reference(wdir, rea_dir) if rea_dir else None
                if rea_dir and not body.get("storyboard"):
                    _write_json(wdir / "state.json", {"phase": "awaiting_rea_import", "bgm": {}, "voices": {}, "shots": {}})
                BUS.publish("work_created", {"work_id": wid})
                self._send_json({"ok": True, "work_id": wid, "work_dir": str(wdir), "reference": ref_snap}, 201)
                return

            m_rst = re.match(r"^/api/works/([^/]+)/reset-state$", path)
            if m_rst:
                wid = m_rst.group(1)
                wdir = get_work_dir(wid)
                kind = str(body.get("kind") or "shots")  # shots | voices | bgm | vocal_remix
                item_id = str(body.get("id") or "").strip()
                if kind == "vocal_remix":
                    st = _read_json(wdir / "state.json", {"bgm": {}, "voices": {}, "shots": {}}) or {}
                    st["vocal_remix"] = {"status": "pending", "reset_at": datetime.now(timezone.utc).isoformat()}
                    _write_json(wdir / "state.json", st)
                    BUS.publish("progress_updated", {"work_id": wid, "reset": {"vocal_remix": "cover"}})
                    self._send_json({"ok": True, "state": st})
                    return
                if kind not in ("shots", "voices", "bgm") or not item_id:
                    self._send_json({"error": "kind (shots|voices|bgm|vocal_remix) and id are required"}, 400)
                    return
                st = _read_json(wdir / "state.json", {"bgm": {}, "voices": {}, "shots": {}}) or {}
                st.setdefault(kind, {})[item_id] = {"status": "pending", "reset_at": datetime.now(timezone.utc).isoformat()}
                _write_json(wdir / "state.json", st)
                BUS.publish("progress_updated", {"work_id": wid, "reset": {kind: item_id}})
                self._send_json({"ok": True, "state": st})
                return

            m_ntf = re.match(r"^/api/works/([^/]+)/notify$", path)
            if m_ntf:
                wid = m_ntf.group(1)
                BUS.publish("progress_updated", {"work_id": wid, "source": "cli_sync"})
                self._send_json({"ok": True})
                return

            m_sag_post = re.match(r"^/api/works/([^/]+)/slice-audio-guides$", path)
            if m_sag_post:
                wid = m_sag_post.group(1)
                wdir = get_work_dir(wid)
                audio_override = Path(body["audio_path"]) if body.get("audio_path") else None
                res = slice_audio_guides(wdir, audio_path=audio_override, force_all=bool(body.get("force_all")))
                BUS.publish("storyboard_updated", {"work_id": wid, "audio_guides_sliced": len(res.get("sliced") or [])})
                self._send_json(res)
                return

            m_sep_post = re.match(r"^/api/works/([^/]+)/separate-audio$", path)
            if m_sep_post:
                wid = m_sep_post.group(1)
                wdir = get_work_dir(wid)
                mode = str(body.get("mode") or "local_onnx").strip()
                res = separate_audio_stems(wdir, mode=mode)
                BUS.publish("storyboard_updated", {"work_id": wid, "audio_separated": mode})
                self._send_json(res)
                return

            m_aa_post = re.match(r"^/api/works/([^/]+)/analyze-audio$", path)
            if m_aa_post:
                wid = m_aa_post.group(1)
                wdir = get_work_dir(wid)
                audio_override = Path(body["audio_path"]) if body.get("audio_path") else None
                if body.get("apply"):
                    _save_storyboard_snapshot(wdir, reason="before_analyze_audio_apply")
                res = analyze_audio_for_mv(
                    wdir,
                    audio_path=audio_override,
                    min_sec=float(body.get("min_sec") or 4.0),
                    prefer_sec=float(body.get("prefer_sec") or 7.0),
                    max_sec=float(body.get("max_sec") or 9.0),
                    apply_to_storyboard=bool(body.get("apply")),
                )
                BUS.publish("storyboard_updated", {"work_id": wid, "audio_analyzed": True})
                self._send_json(res)
                return

            m_rl_post = re.match(r"^/api/works/([^/]+)/render-local$", path)
            if m_rl_post:
                wid = m_rl_post.group(1)
                wdir = get_work_dir(wid)
                res = render_work_local_shots(wdir, only_shots=body.get("only_shots"))
                BUS.publish("progress_updated", {"work_id": wid, "local_rendered": res.get("count", 0)})
                self._send_json(res)
                return

            m_tts_post = re.match(r"^/api/works/([^/]+)/generate-tts$", path)
            if m_tts_post:
                wid = m_tts_post.group(1)
                wdir = get_work_dir(wid)
                if body.get("sync_durations", True):
                    _save_storyboard_snapshot(wdir, reason="before_generate_tts")
                res = generate_work_tts(
                    wdir,
                    provider_override=body.get("provider"),
                    sync_durations=bool(body.get("sync_durations", True)),
                    only_shots=body.get("only_shots"),
                )
                BUS.publish("storyboard_updated", {"work_id": wid, "tts_generated": True})
                BUS.publish("progress_updated", {"work_id": wid, "tts_generated": True})
                self._send_json(res)
                return

            if path == "/api/doorbell/ack":
                res = DOORBELL.ack_cursor(
                    listener_id=str(body.get("listener_id") or ""),
                    seq=int(body.get("seq") or 0),
                    role=str(body.get("role") or ""),
                    work_id=str(body.get("work_id") or ""),
                )
                BUS.publish("workers_updated", {"listener_id": res["listener_id"], "cursor_seq": res["cursor_seq"]})
                self._send_json(res)
                return

            if path == "/api/workers/register":
                res = register_worker(
                    agent_name=str(body.get("agent_name") or ""),
                    kinds=body.get("kinds") or [],
                    work_id=str(body.get("work_id") or ""),
                    callback_url=str(body.get("callback_url") or ""),
                    transport=str(body.get("transport") or "doorbell_watch"),
                    description=str(body.get("description") or ""),
                )
                BUS.publish("workers_updated", {"agent_name": res["worker"]["agent_name"], "state": res["worker"]["doorbell_state"]})
                self._send_json(res, 201)
                return

            m_tk_new = re.match(r"^/api/works/([^/]+)/tasks$", path)
            if m_tk_new:
                wid = m_tk_new.group(1)
                res = create_task(wid, body)
                BUS.publish("tasks_updated", {"work_id": wid, "task_id": res["task"]["id"], "status": "open"})
                BUS.publish("workers_updated", {"work_id": wid, "notified": res.get("notified_workers") or []})
                self._send_json(res, 201)
                return

            m_tk_clm = re.match(r"^/api/works/([^/]+)/tasks/([^/]+)/claim$", path)
            if m_tk_clm:
                wid, tid = m_tk_clm.group(1), m_tk_clm.group(2)
                res = claim_task(wid, tid, agent_name=str(body.get("agent_name") or "worker"))
                BUS.publish("tasks_updated", {"work_id": wid, "task_id": tid, "status": "in_progress"})
                BUS.publish("workers_updated", {"agent_name": res["task"].get("assignee") or ""})
                self._send_json(res)
                return

            m_tk_sub = re.match(r"^/api/works/([^/]+)/tasks/([^/]+)/submit$", path)
            if m_tk_sub:
                wid, tid = m_tk_sub.group(1), m_tk_sub.group(2)
                res = submit_task_result(
                    wid,
                    tid,
                    artifacts=body.get("artifacts") or [],
                    summary=str(body.get("summary") or ""),
                    agent_name=str(body.get("agent_name") or ""),
                )
                BUS.publish("tasks_updated", {"work_id": wid, "task_id": tid, "status": "in_review"})
                BUS.publish("workers_updated", {"agent_name": res["task"].get("assignee") or ""})
                self._send_json(res)
                return

            m_tk_rev = re.match(r"^/api/works/([^/]+)/tasks/([^/]+)/review$", path)
            if m_tk_rev:
                wid, tid = m_tk_rev.group(1), m_tk_rev.group(2)
                res = review_task(
                    wid,
                    tid,
                    decision=str(body.get("decision") or "approve"),
                    feedback=str(body.get("feedback") or ""),
                    reviewer=str(body.get("reviewer") or "director"),
                )
                BUS.publish("tasks_updated", {"work_id": wid, "task_id": tid, "status": res["task"]["status"]})
                BUS.publish("workers_updated", {"work_id": wid, "notified": res.get("notified_workers") or []})
                self._send_json(res)
                return

            m_rst_snap = re.match(r"^/api/works/([^/]+)/restore$", path)
            if m_rst_snap:
                wid = m_rst_snap.group(1)
                wdir = get_work_dir(wid)
                snap_id = str(body.get("snapshot_id") or "").strip()
                snap_path = (wdir / ".history" / f"{snap_id}.json").resolve()
                hdir = (wdir / ".history").resolve()
                if not snap_id or hdir not in snap_path.parents or not snap_path.is_file():
                    self._send_json({"error": "Snapshot not found"}, 404)
                    return
                snap_data = _read_json(snap_path)
                restored_sb = (snap_data or {}).get("storyboard")
                if not isinstance(restored_sb, dict):
                    self._send_json({"error": "Corrupt snapshot"}, 400)
                    return
                _save_storyboard_snapshot(wdir, reason=f"before_restore_{snap_id}")
                _write_json(wdir / "storyboard.json", restored_sb)
                BUS.publish("storyboard_updated", {"work_id": wid, "restored": snap_id})
                self._send_json({"ok": True, "restored_id": snap_id, "storyboard": restored_sb})
                return

            m_prog = re.match(r"^/api/works/([^/]+)/progress$", path)
            if m_prog:
                wid = m_prog.group(1)
                wdir = get_work_dir(wid)
                st = _read_json(wdir / "state.json", {"bgm": {}, "voices": {}, "shots": {}}) or {}
                if "phase" in body:
                    st["phase"] = body["phase"]
                for k in ("bgm", "voices", "shots"):
                    if isinstance(body.get(k), dict):
                        st.setdefault(k, {}).update(body[k])
                _write_json(wdir / "state.json", st)
                BUS.publish("progress_updated", {"work_id": wid, "phase": st.get("phase", "")})
                self._send_json({"ok": True, "state": st})
                return

            m_cu = re.match(r"^/api/works/([^/]+)/cu-report$", path)
            if m_cu:
                wid = m_cu.group(1)
                wdir = get_work_dir(wid)
                _write_json(wdir / "cu_report.json", body)
                BUS.publish("progress_updated", {"work_id": wid, "cu_updated": True})
                self._send_json({"ok": True})
                return

            m_ri_add = re.match(r"^/api/works/([^/]+)/revisions/items$", path)
            if m_ri_add:
                wid = m_ri_add.group(1)
                wdir = get_work_dir(wid)
                rev = _load_revisions(wdir)
                cur_r = _current_round_obj(rev)
                if cur_r.get("status") == "done":
                    next_num = int(rev.get("current_round") or 1) + 1
                    rev["current_round"] = next_num
                    cur_r = _current_round_obj(rev)
                now_dt = datetime.now(timezone.utc)
                item = {
                    "id": f"rev_{int(time.time() * 1000)}_{len(cur_r['items']) + 1}",
                    "target_type": str(body.get("target_type") or "general"),
                    "target_id": str(body.get("target_id") or "general"),
                    "target_label": str(body.get("target_label") or body.get("target_id") or "整片剧本"),
                    "mode": str(body.get("mode") or "regenerate"),
                    "prompt": str(body.get("prompt") or "").strip(),
                    "comment": str(body.get("comment") or "").strip(),
                    "provider_override": str(body.get("provider_override") or "").strip(),
                    "status": "pending",
                    "created_at": now_dt.isoformat(),
                }
                cur_r.setdefault("items", []).append(item)
                cur_r["status"] = "collecting"
                _save_revisions(wdir, rev)

                st = _read_json(wdir / "state.json", {"bgm": {}, "voices": {}, "shots": {}}) or {}
                rs = st.get("review_session") or {}
                if rs.get("active") and rs.get("user_action") != "shutdown_and_pause":
                    if not rs.get("cold_review"):
                        rs["deadline_at"] = (now_dt + timedelta(seconds=120)).isoformat()
                    rs["last_revision_at"] = now_dt.isoformat()
                    if rs.get("user_action") in ("finish_review", "submit_round"):
                        rs["user_action"] = ""
                    st["review_session"] = rs
                if body.get("mark_pending"):
                    kind_map = {"shot_video": "shots", "cast_voice": "voices", "bgm": "bgm"}
                    sk = kind_map.get(item["target_type"])
                    if sk and item["target_id"]:
                        st.setdefault(sk, {})[item["target_id"]] = {"status": "pending", "reset_at": now_dt.isoformat()}
                _write_json(wdir / "state.json", st)
                BUS.publish("revisions_updated", {"work_id": wid, "item": item})
                self._send_json({"ok": True, "item": item, "revisions": rev, "review_session": _compute_review_state(wdir)}, 201)
                return

            m_rev_start = re.match(r"^/api/works/([^/]+)/review/start$", path)
            if m_rev_start:
                wid = m_rev_start.group(1)
                wdir = get_work_dir(wid)
                raw_dur = body.get("duration_sec")
                if raw_dur is None:
                    dur = 120
                else:
                    dur = int(raw_dur)
                    dur = max(30, min(300, dur)) if dur > 0 else 0
                cold_review = (dur == 0)
                now_dt = datetime.now(timezone.utc)
                rev = _load_revisions(wdir)
                cur_r = _current_round_obj(rev)
                if cur_r.get("status") == "done":
                    rev["current_round"] = int(rev.get("current_round") or 1) + 1
                    cur_r = _current_round_obj(rev)
                    _save_revisions(wdir, rev)
                st = _read_json(wdir / "state.json", {"bgm": {}, "voices": {}, "shots": {}}) or {}
                st["review_session"] = {
                    "active": True,
                    "cold_review": cold_review,
                    "gate": str(body.get("gate") or ("cold_review" if cold_review else "hot_review")),
                    "round": int(cur_r["round"]),
                    "started_at": now_dt.isoformat(),
                    "deadline_at": (now_dt + timedelta(seconds=dur)).isoformat() if dur > 0 else "",
                    "last_revision_at": "",
                    "user_action": "",
                }
                _write_json(wdir / "state.json", st)
                rs_out = _compute_review_state(wdir)
                BUS.publish("review_updated", {"work_id": wid, "review_session": rs_out})
                self._send_json({"ok": True, "review_session": rs_out})
                return

            m_rev_ext = re.match(r"^/api/works/([^/]+)/review/extend$", path)
            if m_rev_ext:
                wid = m_rev_ext.group(1)
                wdir = get_work_dir(wid)
                mins = max(1, min(5, int(body.get("minutes") or 2)))
                st = _read_json(wdir / "state.json", {"bgm": {}, "voices": {}, "shots": {}}) or {}
                rs = dict(st.get("review_session") or {})
                now_ts = time.time()
                base_ts = max(now_ts, _parse_iso_ts(rs.get("deadline_at")))
                new_ts = min(now_ts + 300.0, base_ts + mins * 60.0)
                rs["active"] = True
                rs["user_action"] = ""
                rs["deadline_at"] = datetime.fromtimestamp(new_ts, tz=timezone.utc).isoformat()
                st["review_session"] = rs
                _write_json(wdir / "state.json", st)
                rs_out = _compute_review_state(wdir)
                BUS.publish("review_updated", {"work_id": wid, "review_session": rs_out})
                self._send_json({"ok": True, "review_session": rs_out})
                return

            m_rev_act = re.match(r"^/api/works/([^/]+)/review/action$", path)
            if m_rev_act:
                wid = m_rev_act.group(1)
                wdir = get_work_dir(wid)
                action = str(body.get("action") or "").strip()
                if action not in ("submit_round", "finish_review", "shutdown_and_pause"):
                    self._send_json({"error": "action must be submit_round | finish_review | shutdown_and_pause"}, 400)
                    return
                now_dt = datetime.now(timezone.utc)
                st = _read_json(wdir / "state.json", {"bgm": {}, "voices": {}, "shots": {}}) or {}
                rs = dict(st.get("review_session") or {})
                rs["user_action"] = action
                if action in ("submit_round", "finish_review"):
                    rs["deadline_at"] = now_dt.isoformat()
                elif action == "shutdown_and_pause":
                    rs["active"] = False
                    rs["deadline_at"] = ""
                st["review_session"] = rs
                _write_json(wdir / "state.json", st)
                if action == "submit_round":
                    rev = _load_revisions(wdir)
                    cur_r = _current_round_obj(rev)
                    cur_r["status"] = "submitted"
                    cur_r["submitted_at"] = now_dt.isoformat()
                    _save_revisions(wdir, rev)
                rs_out = _compute_review_state(wdir)
                seq = ring_review_event(wid, action, {"review_session": rs_out})
                BUS.publish("review_updated", {"work_id": wid, "review_session": rs_out, "doorbell_seq": seq})
                BUS.publish("workers_updated", {"work_id": wid, "doorbell_seq": seq})
                self._send_json({"ok": True, "review_session": rs_out, "doorbell_seq": seq})
                return

            m_rev_done = re.match(r"^/api/works/([^/]+)/review/complete-round$", path)
            if m_rev_done:
                wid = m_rev_done.group(1)
                wdir = get_work_dir(wid)
                rev = _load_revisions(wdir)
                cur_r = _current_round_obj(rev)
                now_iso = datetime.now(timezone.utc).isoformat()
                for it in cur_r.get("items", []):
                    it["status"] = "resolved"
                cur_r["status"] = "done"
                cur_r["completed_at"] = now_iso
                next_num = int(cur_r["round"]) + 1
                rev["current_round"] = next_num
                _current_round_obj(rev)
                _save_revisions(wdir, rev)
                try:
                    cur_seq = int(DOORBELL.status().get("seq") or 0)
                    DOORBELL.ack_cursor(f"director:{wid}", cur_seq, role="director", work_id=wid)
                except Exception:
                    pass
                BUS.publish("revisions_updated", {"work_id": wid, "completed_round": cur_r["round"]})
                BUS.publish("workers_updated", {"work_id": wid})
                self._send_json({"ok": True, "revisions": rev, "review_session": _compute_review_state(wdir)})
                return

            m_rev_end = re.match(r"^/api/works/([^/]+)/review/end$", path)
            if m_rev_end:
                wid = m_rev_end.group(1)
                wdir = get_work_dir(wid)
                st = _read_json(wdir / "state.json", {"bgm": {}, "voices": {}, "shots": {}}) or {}
                rs = dict(st.get("review_session") or {})
                rs["active"] = False
                rs["deadline_at"] = ""
                rs["user_action"] = "ended"
                st["review_session"] = rs
                _write_json(wdir / "state.json", st)
                rs_out = _compute_review_state(wdir)
                try:
                    cur_seq = int(DOORBELL.status().get("seq") or 0)
                    DOORBELL.ack_cursor(f"director:{wid}", cur_seq, role="director", work_id=wid)
                except Exception:
                    cur_seq = 0
                BUS.publish("review_updated", {"work_id": wid, "review_session": rs_out, "doorbell_seq": cur_seq})
                BUS.publish("workers_updated", {"work_id": wid, "doorbell_seq": cur_seq})
                self._send_json({"ok": True, "review_session": rs_out, "doorbell_seq": cur_seq})
                return

            m_fb = re.match(r"^/api/works/([^/]+)/feedback$", path)
            if m_fb:
                wid = m_fb.group(1)
                wdir = get_work_dir(wid)
                items = _read_json(wdir / "feedback.json", []) or []
                entry = {
                    "id": f"fb_{int(time.time() * 1000)}",
                    "target": body.get("target", "general"),  # shot_03 | bgm_01 | boss | general
                    "action": body.get("action", "revise"),   # approve | reroll | revise | extend_wait
                    "comment": str(body.get("comment") or "").strip(),
                    "status": "pending",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
                items.append(entry)
                _write_json(wdir / "feedback.json", items)
                BUS.publish("feedback_updated", {"work_id": wid, "feedback": entry})
                self._send_json(entry, 201)
                return

            m_fbr = re.match(r"^/api/works/([^/]+)/feedback/([^/]+)/resolve$", path)
            if m_fbr:
                wid, fid = m_fbr.group(1), m_fbr.group(2)
                wdir = get_work_dir(wid)
                items = _read_json(wdir / "feedback.json", []) or []
                for item in items:
                    if item.get("id") == fid:
                        item["status"] = "resolved"
                _write_json(wdir / "feedback.json", items)
                BUS.publish("feedback_updated", {"work_id": wid, "resolved_id": fid})
                self._send_json({"ok": True})
                return

            m_pp = re.match(r"^/api/works/([^/]+)/postprocess$", path)
            if m_pp:
                wid = m_pp.group(1)
                wdir = get_work_dir(wid)
                cmd = [sys.executable, str(SKILL_SCRIPTS / "postprocess.py"), "--work", str(wdir)]
                if body.get("subtitle_mode") in ("bilingual", "single", "none"):
                    cmd += ["--subtitle-mode", body["subtitle_mode"]]
                if body.get("align") in ("script", "whisper"):
                    cmd += ["--align", body["align"]]

                def _run_bg() -> None:
                    res = subprocess.run(cmd, capture_output=True, text=True)
                    BUS.publish(
                        "postprocess_done",
                        {"work_id": wid, "ok": res.returncode == 0, "output": (res.stdout or res.stderr)[-400:]},
                    )

                threading.Thread(target=_run_bg, daemon=True).start()
                self._send_json({"ok": True, "status": "started", "work_id": wid}, 202)
                return

            m_arch = re.match(r"^/api/works/([^/]+)/archive$", path)
            if m_arch:
                res = archive_work(m_arch.group(1))
                self._send_json(res, 200 if res.get("ok") else 400)
                return

            self._send_json({"error": "Not found"}, 404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, 400)


class QuietThreadingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer that suppresses harmless browser keep-alive/media-range abort tracebacks."""

    allow_reuse_address = True
    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        _, exc_value, _ = sys.exc_info()
        if isinstance(exc_value, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def run_server(host: str = "0.0.0.0", port: int = 8765) -> None:
    srv = QuietThreadingHTTPServer((host, port), StudioHandler)
    lan_ip = detect_lan_ip()
    print(f"[FrameForge Studio] Listening on http://{host}:{port} (local: http://127.0.0.1:{port} | LAN: http://{lan_ip}:{port} | pid={os.getpid()})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def main() -> int:
    cfg = load_config()
    ap = argparse.ArgumentParser(description="FrameForge Studio Core Backend Daemon")
    ap.add_argument("--host", default=cfg["server"].get("host", "0.0.0.0"))
    ap.add_argument("--port", type=int, default=int(cfg["server"].get("port", 8765)))
    args = ap.parse_args()
    run_server(args.host, args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
