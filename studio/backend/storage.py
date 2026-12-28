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
import shutil
import socket
import subprocess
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
            "local_works_dir": str(REPO_ROOT / "works"),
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


def _user_style_templates_path() -> Path:
    return get_config_path().parent / "user_style_templates.json"


def list_style_templates() -> dict[str, list[dict[str, Any]]]:
    """Return merged built-in + user-custom image styles, video shot styles, quality presets, and ComfyUI workflow templates."""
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

    user_data: dict[str, Any] = {}
    up = _user_style_templates_path()
    if up.is_file():
        try:
            loaded = json.loads(up.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                user_data = loaded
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
        out[kind] = merged
    return out


def save_style_template(kind: str, item: dict[str, Any]) -> dict[str, Any]:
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
    up = _user_style_templates_path()
    up.parent.mkdir(parents=True, exist_ok=True)
    user_data: dict[str, list[dict[str, Any]]] = {}
    if up.is_file():
        try:
            loaded = json.loads(up.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                user_data = loaded
        except Exception:
            pass
    lst = [x for x in (user_data.get(kind) or []) if x.get("id") != tid]
    lst.append(clean)
    user_data[kind] = lst
    up.write_text(json.dumps(user_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "kind": kind, "item": {**clean, "source": "user"}, "templates": list_style_templates()}


def delete_style_template(kind: str, item_id: str) -> dict[str, Any]:
    if kind not in VALID_STYLE_TEMPLATE_KINDS:
        raise ValueError(f"kind must be one of {VALID_STYLE_TEMPLATE_KINDS}")
    up = _user_style_templates_path()
    user_data: dict[str, list[dict[str, Any]]] = {}
    if up.is_file():
        try:
            loaded = json.loads(up.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                user_data = loaded
        except Exception:
            pass
    before = len(user_data.get(kind) or [])
    user_data[kind] = [x for x in (user_data.get(kind) or []) if x.get("id") != item_id]
    up.parent.mkdir(parents=True, exist_ok=True)
    up.write_text(json.dumps(user_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "removed": len(user_data[kind]) < before, "templates": list_style_templates()}
