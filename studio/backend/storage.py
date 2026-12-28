# -*- coding: utf-8 -*-
"""Pluggable storage adapter & global configuration for FrameForge Studio.

Supports storing works & process artifacts in:
  - local  : Local filesystem directory (default: <repo>/works)
  - nas    : LAN NAS share / mounted volume (optional local hot-cache + archive sync)
  - gdrive : Google Drive desktop sync folder or rclone remote
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILTIN_RECIPES_DIR = REPO_ROOT / "skills" / "frameforge-director" / "references" / "recipes"


def get_config_path() -> Path:
    env_p = os.environ.get("FRAMEFORGE_CONFIG")
    if env_p:
        return Path(env_p)
    return Path.home() / ".frameforge" / "config.json"


def _is_virtual_or_loopback_ip(ip: str) -> bool:
    if not ip or ip.startswith("127.") or ip.startswith("169.254."):
        return True
    # Filter common VPN / proxy TUN fake-IP ranges (e.g. Clash/Mihomo 198.18.0.0/15, Tailscale/CGNAT 100.64.0.0/10)
    if ip.startswith("198.18.") or ip.startswith("198.19."):
        return True
    parts = ip.split(".")
    if len(parts) == 4 and parts[0] == "100":
        try:
            if 64 <= int(parts[1]) <= 127:
                return True
        except ValueError:
            pass
    return False


def detect_lan_ip() -> str:
    """Best-effort physical LAN IPv4 address (skipping loopback & VPN/proxy TUN ranges like 198.18.x.x)."""
    # 1. Try default route first if it is not a proxy TUN virtual IP
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if not _is_virtual_or_loopback_ip(ip):
                return ip
    except Exception:
        pass
    # 2. Enumerate all local IPv4 addresses bound to hostname and prefer RFC1918 LAN ranges
    candidates: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not _is_virtual_or_loopback_ip(ip) and ip not in candidates:
                candidates.append(ip)
    except Exception:
        pass
    for prefix in ("192.168.", "10.", "172."):
        for ip in candidates:
            if ip.startswith(prefix):
                return ip
    return candidates[0] if candidates else "127.0.0.1"


def default_config() -> dict[str, Any]:
    return {
        "server": {
            "host": "0.0.0.0",
            "port": 8765,
        },
        "storage": {
            "mode": "local",  # local | nas | gdrive
            "local_works_dir": str(REPO_ROOT / "data" / "works"),
            "nas_path": "",
            "nas_use_hot_cache": True,
            "hot_cache_dir": str(Path.home() / ".frameforge" / "hot_cache"),
            "gdrive_sync_dir": "",
            "gdrive_rclone_remote": "",
        },
        "tts": {
            "provider": "edge_tts",  # edge_tts | google_gemini_tts | google_cloud_tts | openai_compat | system_offline
            "voice": "zh-CN-XiaoxiaoNeural",
            "rate": "+0%",
            "google_api_key": "",
            "google_gemini_model": "gemini-2.5-flash-preview-tts",
            "google_gemini_voice": "Kore",
            "google_cloud_voice": "cmn-CN-Wavenet-A",
            "openai_base_url": "https://api.openai.com/v1",
            "openai_api_key": "",
            "openai_model": "tts-1",
            "openai_voice": "alloy",
        },
    }


def load_config() -> dict[str, Any]:
    cfg = default_config()
    cp = get_config_path()
    if cp.is_file():
        try:
            saved = json.loads(cp.read_text(encoding="utf-8"))
            if isinstance(saved.get("server"), dict):
                cfg["server"].update(saved["server"])
            if isinstance(saved.get("storage"), dict):
                cfg["storage"].update(saved["storage"])
            if isinstance(saved.get("tts"), dict):
                cfg["tts"].update(saved["tts"])
        except Exception:
            pass
    return cfg


def save_config(partial: dict[str, Any]) -> dict[str, Any]:
    cfg = load_config()
    if isinstance(partial.get("server"), dict):
        cfg["server"].update(partial["server"])
    if isinstance(partial.get("storage"), dict):
        cfg["storage"].update(partial["storage"])
    if isinstance(partial.get("tts"), dict):
        cfg["tts"].update(partial["tts"])
    cp = get_config_path()
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return cfg


def get_works_root(cfg: dict[str, Any] | None = None) -> Path:
    """Return active working directory where works/<work_id> are read/written."""
    c = cfg or load_config()
    st = c["storage"]
    mode = st.get("mode", "local")
    if mode == "nas":
        if st.get("nas_use_hot_cache", True) and st.get("hot_cache_dir"):
            root = Path(st["hot_cache_dir"])
        elif st.get("nas_path"):
            root = Path(st["nas_path"]) / "works"
        else:
            root = Path(st.get("local_works_dir") or (REPO_ROOT / "works"))
    elif mode == "gdrive":
        if st.get("gdrive_sync_dir"):
            root = Path(st["gdrive_sync_dir"]) / "works"
        else:
            root = Path(st.get("local_works_dir") or (REPO_ROOT / "works"))
    else:
        root = Path(st.get("local_works_dir") or (REPO_ROOT / "works"))
    root.mkdir(parents=True, exist_ok=True)
    return root


def get_user_recipes_dir(cfg: dict[str, Any] | None = None) -> Path:
    works_root = get_works_root(cfg)
    rdir = works_root.parent / "user_recipes"
    rdir.mkdir(parents=True, exist_ok=True)
    return rdir


def get_work_dir(work_id: str, cfg: dict[str, Any] | None = None) -> Path:
    safe_id = Path(work_id).name
    if not safe_id or safe_id in (".", ".."):
        raise ValueError(f"Invalid work_id: {work_id!r}")
    return get_works_root(cfg) / safe_id


def get_series_root(cfg: dict[str, Any] | None = None) -> Path:
    works_root = get_works_root(cfg)
    sdir = works_root.parent / "series"
    sdir.mkdir(parents=True, exist_ok=True)
    return sdir


def get_series_dir(series_id: str, cfg: dict[str, Any] | None = None) -> Path:
    safe_id = Path(series_id).name
    if not safe_id or safe_id in (".", ".."):
        raise ValueError(f"Invalid series_id: {series_id!r}")
    return get_series_root(cfg) / safe_id


def archive_work(work_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Sync/archive a work folder to configured NAS or Google Drive target."""
    c = cfg or load_config()
    st = c["storage"]
    mode = st.get("mode", "local")
    src = get_work_dir(work_id, c)
    if not src.is_dir():
        raise FileNotFoundError(f"Work directory not found: {src}")

    if mode == "nas":
        nas_base = (st.get("nas_path") or "").strip()
        if not nas_base:
            return {"ok": False, "mode": mode, "message": "nas_path is not configured"}
        dst = Path(nas_base) / "works" / src.name
        if src.resolve() == dst.resolve():
            return {"ok": True, "mode": mode, "target": str(dst), "message": "Already writing directly to NAS"}
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst, dirs_exist_ok=True)
        return {"ok": True, "mode": mode, "target": str(dst), "message": f"Archived to NAS: {dst}"}

    if mode == "gdrive":
        rclone_remote = (st.get("gdrive_rclone_remote") or "").strip()
        if rclone_remote:
            rclone_bin = shutil.which("rclone")
            if not rclone_bin:
                return {"ok": False, "mode": mode, "message": "rclone not found in PATH"}
            target = f"{rclone_remote.rstrip('/')}/works/{src.name}"
            subprocess.run([rclone_bin, "copy", str(src), target], check=True, capture_output=True)
            return {"ok": True, "mode": mode, "target": target, "message": f"Synced via rclone to {target}"}
        sync_dir = (st.get("gdrive_sync_dir") or "").strip()
        if sync_dir:
            dst = Path(sync_dir) / "works" / src.name
            if src.resolve() == dst.resolve():
                return {"ok": True, "mode": mode, "target": str(dst), "message": "Already inside Google Drive sync folder"}
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dst, dirs_exist_ok=True)
            return {"ok": True, "mode": mode, "target": str(dst), "message": f"Copied to Google Drive sync folder: {dst}"}
        return {"ok": False, "mode": mode, "message": "Configure gdrive_sync_dir or gdrive_rclone_remote first"}

    return {"ok": True, "mode": "local", "target": str(src), "message": "Local storage mode — no external archive needed"}


BUILTIN_STYLE_TEMPLATES_PATH = REPO_ROOT / "skills" / "frameforge-director" / "references" / "style_templates.json"
BUILTIN_WORKFLOW_TEMPLATES_PATH = REPO_ROOT / "skills" / "frameforge-director" / "references" / "workflow_templates.json"
VALID_STYLE_TEMPLATE_KINDS = ("image_styles", "video_styles", "quality_presets", "workflow_templates")


def get_data_root(cfg: dict[str, Any] | None = None) -> Path:
    """Unified user data root directory (contains works/, series/, user_recipes/, templates/media/, frameforge.db)."""
    works_root = get_works_root(cfg)
    droot = works_root.parent
    droot.mkdir(parents=True, exist_ok=True)
    return droot


def get_db_path(cfg: dict[str, Any] | None = None) -> Path:
    return get_data_root(cfg) / "frameforge.db"


def get_template_media_dir(cfg: dict[str, Any] | None = None) -> Path:
    mdir = get_data_root(cfg) / "templates" / "media"
    mdir.mkdir(parents=True, exist_ok=True)
    return mdir


def save_template_media(filename: str, raw_bytes: bytes, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Save an uploaded template example image/video into <data_root>/templates/media/."""
    orig = Path(filename or "sample.png").name
    ext = Path(orig).suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov"):
        raise ValueError(f"Unsupported template media format: {ext or '(none)'}")
    stem = re.sub(r"[^A-Za-z0-9_\-]+", "_", Path(orig).stem).strip("_")[:48] or "sample"
    safe_name = f"{stem}_{int(time.time() * 1000) % 1000000}{ext}"
    dst = get_template_media_dir(cfg) / safe_name
    dst.write_bytes(raw_bytes)
    return {"ok": True, "filename": safe_name, "url": f"/api/template-media/{safe_name}", "size_bytes": len(raw_bytes)}


def _open_templates_db(cfg: dict[str, Any] | None = None) -> sqlite3.Connection:
    db_path = get_db_path(cfg)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_templates (
            kind TEXT NOT NULL,
            id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (kind, id)
        )
        """
    )
    legacy = get_config_path().parent / "user_style_templates.json"
    if legacy.is_file():
        cnt = conn.execute("SELECT COUNT(*) FROM user_templates").fetchone()[0]
        if cnt == 0:
            try:
                old = json.loads(legacy.read_text(encoding="utf-8"))
                now_iso = datetime.now(timezone.utc).isoformat()
                if isinstance(old, dict):
                    for k in VALID_STYLE_TEMPLATE_KINDS:
                        for item in (old.get(k) or []):
                            if isinstance(item, dict) and item.get("id"):
                                clean = {ik: iv for ik, iv in item.items() if ik != "source"}
                                conn.execute(
                                    "INSERT OR REPLACE INTO user_templates (kind, id, payload_json, updated_at) VALUES (?, ?, ?, ?)",
                                    (k, str(clean["id"]), json.dumps(clean, ensure_ascii=False), now_iso),
                                )
                    conn.commit()
            except Exception:
                pass
    return conn


def _user_style_templates_path() -> Path:
    return get_db_path()


def list_style_templates(cfg: dict[str, Any] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Return merged built-in (Git repo) + user-custom (<data_root>/frameforge.db SQLite) templates."""
    builtin: dict[str, Any] = {
        "image_styles": [],
        "video_styles": [],
        "quality_presets": [],
        "workflow_templates": [],
    }
    if BUILTIN_STYLE_TEMPLATES_PATH.is_file():
        try:
            loaded = json.loads(BUILTIN_STYLE_TEMPLATES_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                builtin.update(loaded)
        except Exception:
            pass
    if BUILTIN_WORKFLOW_TEMPLATES_PATH.is_file():
        try:
            wf_loaded = json.loads(BUILTIN_WORKFLOW_TEMPLATES_PATH.read_text(encoding="utf-8"))
            if isinstance(wf_loaded, dict) and isinstance(wf_loaded.get("workflow_templates"), list):
                builtin["workflow_templates"] = wf_loaded["workflow_templates"]
        except Exception:
            pass

    user_data: dict[str, list[dict[str, Any]]] = {k: [] for k in VALID_STYLE_TEMPLATE_KINDS}
    try:
        conn = _open_templates_db(cfg)
        try:
            for kind, payload_json in conn.execute("SELECT kind, payload_json FROM user_templates ORDER BY updated_at ASC"):
                if kind in user_data:
                    try:
                        rec = json.loads(payload_json)
                        if isinstance(rec, dict) and rec.get("id"):
                            user_data[kind].append(rec)
                    except Exception:
                        pass
        finally:
            conn.close()
    except Exception:
        pass

    # Scan <data_root>/templates/media/ for convention-matched samples (<template_id>.<ext>)
    # so Git built-in JSONs never contain dead links when media is absent, and light up automatically when present!
    media_by_stem: dict[str, str] = {}
    try:
        mdir = get_template_media_dir(cfg)
        ext_rank = {".mp4": 0, ".webm": 1, ".gif": 2, ".webp": 3, ".png": 4, ".jpg": 5, ".jpeg": 6}
        best_rank: dict[str, int] = {}
        for f in mdir.iterdir():
            if not f.is_file():
                continue
            r = ext_rank.get(f.suffix.lower())
            if r is None:
                continue
            stem = f.stem
            if stem not in best_rank or r < best_rank[stem]:
                best_rank[stem] = r
                media_by_stem[stem] = f"/api/template-media/{f.name}"
    except Exception:
        pass

    out: dict[str, list[dict[str, Any]]] = {}
    for kind in VALID_STYLE_TEMPLATE_KINDS:
        merged: list[dict[str, Any]] = []
        by_id: dict[str, int] = {}
        for item in (builtin.get(kind) or []):
            if not isinstance(item, dict) or not item.get("id"):
                continue
            rec = {**item, "source": "builtin"}
            by_id[rec["id"]] = len(merged)
            merged.append(rec)
        for item in (user_data.get(kind) or []):
            if not isinstance(item, dict) or not item.get("id"):
                continue
            rec = {**item, "source": "user"}
            if rec["id"] in by_id:
                merged[by_id[rec["id"]]] = rec
            else:
                by_id[rec["id"]] = len(merged)
                merged.append(rec)
        for rec in merged:
            auto_url = media_by_stem.get(rec["id"])
            if auto_url:
                ex = dict(rec.get("example") or {})
                if not ex.get("preview_url"):
                    ex["preview_url"] = auto_url
                    rec["example"] = ex
                if kind == "image_styles" and not rec.get("preview_image"):
                    rec["preview_image"] = auto_url
        out[kind] = merged
    return out


def save_style_template(kind: str, item: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    if kind not in VALID_STYLE_TEMPLATE_KINDS:
        raise ValueError(f"kind must be one of {VALID_STYLE_TEMPLATE_KINDS}")
    tid = str(item.get("id") or "").strip()
    if not tid:
        raise ValueError("Template id is required")
    clean = {k: v for k, v in item.items() if k != "source"}
    clean["id"] = tid
    if kind == "workflow_templates":
        wfj = clean.get("workflow_json")
        if isinstance(wfj, str):
            try:
                wfj = json.loads(wfj)
            except Exception as e:
                raise ValueError(f"workflow_json must be valid JSON: {e}") from e
        if not isinstance(wfj, dict) or not wfj:
            raise ValueError("workflow_json must be a non-empty ComfyUI API JSON object")
        clean["workflow_json"] = wfj
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _open_templates_db(cfg)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO user_templates (kind, id, payload_json, updated_at) VALUES (?, ?, ?, ?)",
            (kind, tid, json.dumps(clean, ensure_ascii=False), now_iso),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "kind": kind, "item": {**clean, "source": "user"}, "templates": list_style_templates(cfg)}


def delete_style_template(kind: str, item_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    if kind not in VALID_STYLE_TEMPLATE_KINDS:
        raise ValueError(f"kind must be one of {VALID_STYLE_TEMPLATE_KINDS}")
    conn = _open_templates_db(cfg)
    try:
        cur = conn.execute("DELETE FROM user_templates WHERE kind = ? AND id = ?", (kind, item_id))
        conn.commit()
        removed = cur.rowcount > 0
    finally:
        conn.close()
    return {"ok": True, "removed": removed, "templates": list_style_templates(cfg)}
