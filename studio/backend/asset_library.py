# -*- coding: utf-8 -*-
"""Independent Global Asset Library backed by SQLite (<data_root>/frameforge.db) & <data_root>/assets/.

Supports 5 asset dimensions:
  - cast  : Character appearance (portrait / sheet / description)
  - voice : Character voice / timbre (audio sample + voice_prompt)
  - bgm   : Background music / soundtrack (audio file + mood/description)
  - scene : Empty background scene (image + time_of_day + prompt)
  - prop  : Key prop (image + prompt)

Key design:
  - Assets are standalone entities independent of works.
  - Importing from a work supports two modes:
      * link=False (Copy): copies files & metadata into Global Assets; work remains independent.
      * link=True  (Copy & Link): copies into Global Assets AND stamps `asset_id` on the work item.
  - Deleting an asset checks live references across all works & series; if referenced, raises
    AssetInUseError (HTTP 409) listing the referencing works.
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storage import get_data_root, get_db_path, get_series_root, get_work_dir, get_works_root

VALID_ASSET_KINDS = ("cast", "voice", "bgm", "scene", "prop")


class AssetInUseError(RuntimeError):
    """Raised when attempting to delete a global asset still referenced by one or more works."""

    def __init__(self, asset_id: str, references: list[dict[str, Any]]) -> None:
        self.asset_id = asset_id
        self.references = references
        names = "、".join(f"《{r.get('title') or r.get('work_id')}》" for r in references[:5])
        suffix = f" 等 {len(references)} 处" if len(references) > 5 else ""
        super().__init__(f"无法删除：该资产正被 {names}{suffix} 引用，请先在对应作品中解除关联。")


def get_assets_media_root(cfg: dict[str, Any] | None = None) -> Path:
    root = get_data_root(cfg) / "assets"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _open_db(cfg: dict[str, Any] | None = None) -> sqlite3.Connection:
    db_path = get_db_path(cfg)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS assets (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            description_zh TEXT DEFAULT '',
            prompt TEXT DEFAULT '',
            prompt_zh TEXT DEFAULT '',
            media_rel TEXT DEFAULT '',
            voice_rel TEXT DEFAULT '',
            extra_json TEXT DEFAULT '{}',
            source_work_id TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    return conn


def _read_json(path: Path) -> Any:
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _new_asset_id(kind: str) -> str:
    return f"ast_{kind}_{uuid.uuid4().hex[:8]}"


def _save_base64_file(asset_dir: Path, filename: str, data_b64: str) -> str:
    if "," in data_b64 and data_b64.strip().startswith("data:"):
        data_b64 = data_b64.split(",", 1)[1]
    raw = base64.b64decode(data_b64)
    orig = Path(filename or "media.bin").name
    ext = Path(orig).suffix.lower() or ".bin"
    stem = re.sub(r"[^A-Za-z0-9_\-]+", "_", Path(orig).stem).strip("_")[:40] or "media"
    safe = f"{stem}{ext}"
    asset_dir.mkdir(parents=True, exist_ok=True)
    (asset_dir / safe).write_bytes(raw)
    return safe


def find_asset_references(cfg: dict[str, Any] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Scan all works (and series) for items referencing global asset IDs."""
    refs: dict[str, list[dict[str, Any]]] = {}

    def _add(aid: str, rec: dict[str, Any]) -> None:
        if not aid:
            return
        lst = refs.setdefault(aid, [])
        if not any(x["work_id"] == rec["work_id"] and x["item_id"] == rec["item_id"] and x["kind"] == rec["kind"] for x in lst):
            lst.append(rec)

    wroot = get_works_root(cfg)
    if wroot.is_dir():
        for wdir in sorted(wroot.iterdir()):
            if not wdir.is_dir() or wdir.name.startswith("_"):
                continue
            sb = _read_json(wdir / "storyboard.json")
            if not isinstance(sb, dict):
                continue
            wid = sb.get("work_id") or wdir.name
            title = sb.get("title") or wid
            for c in (sb.get("cast") or []):
                if c.get("asset_id"):
                    _add(str(c["asset_id"]), {"work_id": wid, "title": title, "kind": "cast", "item_id": c.get("id", ""), "source_kind": "work"})
                if c.get("voice_asset_id"):
                    _add(str(c["voice_asset_id"]), {"work_id": wid, "title": title, "kind": "voice", "item_id": c.get("id", ""), "source_kind": "work"})
            for sc in (sb.get("scenes") or []):
                if sc.get("asset_id"):
                    _add(str(sc["asset_id"]), {"work_id": wid, "title": title, "kind": "scene", "item_id": sc.get("id", ""), "source_kind": "work"})
            for pr in (sb.get("props") or []):
                if pr.get("asset_id"):
                    _add(str(pr["asset_id"]), {"work_id": wid, "title": title, "kind": "prop", "item_id": pr.get("id", ""), "source_kind": "work"})
            for bgm in (sb.get("bgm_segments") or []):
                if bgm.get("asset_id"):
                    _add(str(bgm["asset_id"]), {"work_id": wid, "title": title, "kind": "bgm", "item_id": bgm.get("id", ""), "source_kind": "work"})
            aud = sb.get("audio") or {}
            if aud.get("source_bgm_asset_id"):
                _add(str(aud["source_bgm_asset_id"]), {"work_id": wid, "title": title, "kind": "bgm", "item_id": "global_audio", "source_kind": "work"})

    sroot = get_series_root(cfg)
    if sroot.is_dir():
        for sdir in sorted(sroot.iterdir()):
            if not sdir.is_dir():
                continue
            sd = _read_json(sdir / "series.json")
            if not isinstance(sd, dict):
                continue
            sid = sd.get("series_id") or sdir.name
            title = sd.get("title") or sid
            for key, kind in (("cast", "cast"), ("scenes", "scene"), ("props", "prop")):
                for item in (sd.get(key) or []):
                    if item.get("asset_id"):
                        _add(str(item["asset_id"]), {"work_id": sid, "title": title, "kind": kind, "item_id": item.get("id", ""), "source_kind": "series"})

    # Also check cast -> voice bindings inside the assets table itself
    try:
        conn = _open_db(cfg)
        try:
            for row in conn.execute("SELECT id, name, extra_json FROM assets WHERE kind = 'cast'"):
                try:
                    ex = json.loads(row["extra_json"] or "{}")
                except Exception:
                    ex = {}
                vaid = str(ex.get("voice_asset_id") or "").strip()
                if vaid:
                    _add(vaid, {"work_id": row["id"], "title": f"角色「{row['name']}」", "kind": "cast", "item_id": row["id"], "source_kind": "asset"})
        finally:
            conn.close()
    except Exception:
        pass

    return refs


def _row_to_dict(row: sqlite3.Row, refs_map: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    aid = row["id"]
    extra = {}
    try:
        extra = json.loads(row["extra_json"] or "{}")
    except Exception:
        extra = {}
    media_rel = row["media_rel"] or ""
    voice_rel = row["voice_rel"] or ""
    extra_media_rels = [str(x) for x in (extra.get("extra_media_rels") or []) if x]
    sheet_rel = str(extra.get("sheet_rel") or "")
    ref_list = refs_map.get(aid, [])
    return {
        "id": aid,
        "kind": row["kind"],
        "name": row["name"],
        "description": row["description"] or "",
        "description_zh": row["description_zh"] or "",
        "prompt": row["prompt"] or "",
        "prompt_zh": row["prompt_zh"] or "",
        "media_rel": media_rel,
        "media_url": f"/api/assets/{aid}/media/{media_rel}" if media_rel else "",
        "extra_media_rels": extra_media_rels,
        "extra_media_urls": [f"/api/assets/{aid}/media/{fn}" for fn in extra_media_rels],
        "sheet_rel": sheet_rel,
        "sheet_url": f"/api/assets/{aid}/media/{sheet_rel}" if sheet_rel else "",
        "voice_rel": voice_rel,
        "voice_url": f"/api/assets/{aid}/media/{voice_rel}" if voice_rel else "",
        "extra": extra,
        "source_work_id": row["source_work_id"] or "",
        "referenced_by": ref_list,
        "ref_count": len(ref_list),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_assets(kind: str | None = None, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    refs_map = find_asset_references(cfg)
    conn = _open_db(cfg)
    try:
        if kind and kind in VALID_ASSET_KINDS:
            rows = conn.execute("SELECT * FROM assets WHERE kind = ? ORDER BY updated_at DESC", (kind,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM assets ORDER BY updated_at DESC").fetchall()
    finally:
        conn.close()

    items = [_row_to_dict(r, refs_map) for r in rows]
    # Enrich cast assets with bound_voice info when extra.voice_asset_id is set
    voice_map: dict[str, dict[str, Any]] = {}
    if any(it["kind"] == "cast" and (it.get("extra") or {}).get("voice_asset_id") for it in items):
        conn2 = _open_db(cfg)
        try:
            for vr in conn2.execute("SELECT * FROM assets WHERE kind = 'voice'"):
                vd = _row_to_dict(vr, refs_map)
                voice_map[vd["id"]] = {"id": vd["id"], "name": vd["name"], "media_url": vd["media_url"], "prompt": vd["prompt"]}
        finally:
            conn2.close()
        for it in items:
            if it["kind"] == "cast":
                vaid = str((it.get("extra") or {}).get("voice_asset_id") or "").strip()
                it["bound_voice"] = voice_map.get(vaid) if vaid else None

    by_kind: dict[str, list[dict[str, Any]]] = {k: [] for k in VALID_ASSET_KINDS}
    for it in items:
        if it["kind"] in by_kind:
            by_kind[it["kind"]].append(it)
    return {
        "assets": items,
        "by_kind": by_kind,
        "counts": {k: len(v) for k, v in by_kind.items()},
    }


def get_asset(asset_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
    refs_map = find_asset_references(cfg)
    conn = _open_db(cfg)
    try:
        row = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
    finally:
        conn.close()
    return _row_to_dict(row, refs_map) if row else None


def create_asset(payload: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    kind = str(payload.get("kind") or "").strip().lower()
    if kind not in VALID_ASSET_KINDS:
        raise ValueError(f"kind must be one of {VALID_ASSET_KINDS}")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("Asset name is required")

    aid = str(payload.get("id") or "").strip() or _new_asset_id(kind)
    if not re.match(r"^[A-Za-z0-9_\-]{3,64}$", aid):
        aid = _new_asset_id(kind)

    adir = get_assets_media_root(cfg) / aid
    media_rel = ""
    voice_rel = ""
    if payload.get("media_base64"):
        media_rel = _save_base64_file(adir, str(payload.get("media_filename") or "media.png"), str(payload["media_base64"]))
    if payload.get("voice_base64"):
        voice_rel = _save_base64_file(adir, str(payload.get("voice_filename") or "voice.wav"), str(payload["voice_base64"]))

    extra = payload.get("extra") if isinstance(payload.get("extra"), dict) else {}
    now = datetime.now(timezone.utc).isoformat()
    conn = _open_db(cfg)
    try:
        conn.execute(
            """
            INSERT INTO assets (id, kind, name, description, description_zh, prompt, prompt_zh, media_rel, voice_rel, extra_json, source_work_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                aid,
                kind,
                name,
                str(payload.get("description") or ""),
                str(payload.get("description_zh") or ""),
                str(payload.get("prompt") or ""),
                str(payload.get("prompt_zh") or ""),
                media_rel,
                voice_rel,
                json.dumps(extra, ensure_ascii=False),
                str(payload.get("source_work_id") or ""),
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "asset": get_asset(aid, cfg)}


def update_asset(asset_id: str, payload: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cur = get_asset(asset_id, cfg)
    if not cur:
        raise FileNotFoundError(f"Asset not found: {asset_id}")
    adir = get_assets_media_root(cfg) / asset_id
    media_rel = cur["media_rel"]
    voice_rel = cur["voice_rel"]
    if payload.get("media_base64"):
        media_rel = _save_base64_file(adir, str(payload.get("media_filename") or "media.png"), str(payload["media_base64"]))
    if payload.get("voice_base64"):
        voice_rel = _save_base64_file(adir, str(payload.get("voice_filename") or "voice.wav"), str(payload["voice_base64"]))

    extra = cur["extra"]
    if isinstance(payload.get("extra"), dict):
        extra = {**extra, **payload["extra"]}
    now = datetime.now(timezone.utc).isoformat()
    conn = _open_db(cfg)
    try:
        conn.execute(
            """
            UPDATE assets
               SET name = ?, description = ?, description_zh = ?, prompt = ?, prompt_zh = ?,
                   media_rel = ?, voice_rel = ?, extra_json = ?, updated_at = ?
             WHERE id = ?
            """,
            (
                str(payload.get("name") if payload.get("name") is not None else cur["name"]).strip() or cur["name"],
                str(payload.get("description") if payload.get("description") is not None else cur["description"]),
                str(payload.get("description_zh") if payload.get("description_zh") is not None else cur["description_zh"]),
                str(payload.get("prompt") if payload.get("prompt") is not None else cur["prompt"]),
                str(payload.get("prompt_zh") if payload.get("prompt_zh") is not None else cur["prompt_zh"]),
                media_rel,
                voice_rel,
                json.dumps(extra, ensure_ascii=False),
                now,
                asset_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "asset": get_asset(asset_id, cfg)}


def delete_asset(asset_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cur = get_asset(asset_id, cfg)
    if not cur:
        raise FileNotFoundError(f"Asset not found: {asset_id}")
    refs = cur.get("referenced_by") or []
    if refs:
        raise AssetInUseError(asset_id, refs)
    conn = _open_db(cfg)
    try:
        conn.execute("DELETE FROM assets WHERE id = ?", (asset_id,))
        conn.commit()
    finally:
        conn.close()
    adir = get_assets_media_root(cfg) / asset_id
    if adir.is_dir():
        shutil.rmtree(adir, ignore_errors=True)
    return {"ok": True, "deleted": asset_id}


def list_importable_from_work(work_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return all extractable cast, voice, bgm, scene, prop items from a work."""
    wdir = get_work_dir(work_id, cfg)
    sb = _read_json(wdir / "storyboard.json")
    if not isinstance(sb, dict):
        raise FileNotFoundError(f"Work not found: {work_id}")
    wid = sb.get("work_id") or work_id

    def _furl(rel: str) -> str:
        if not rel:
            return ""
        return f"/api/works/{wid}/files/{rel}"

    items: dict[str, list[dict[str, Any]]] = {k: [] for k in VALID_ASSET_KINDS}

    for c in (sb.get("cast") or []):
        cid = c.get("id") or ""
        img_rel = c.get("image_path") or c.get("sheet_path") or ""
        if img_rel and not (wdir / img_rel).is_file():
            img_rel = c.get("sheet_path") or c.get("image_path") or ""
        extra_imgs = [ep for ep in (c.get("extra_image_paths") or []) if ep and (wdir / ep).is_file()]
        vrel = c.get("voice_path") or f"cast/{cid}_voice.wav"
        has_voice_file = bool(vrel and (wdir / vrel).is_file())
        has_voice = bool(has_voice_file or c.get("voice_prompt"))
        items["cast"].append({
            "kind": "cast",
            "item_id": cid,
            "name": c.get("name") or cid,
            "description": c.get("description_zh") or c.get("description") or c.get("appearance") or "",
            "preview_url": _furl(img_rel) if (img_rel and (wdir / img_rel).is_file()) else "",
            "extra_image_count": len(extra_imgs),
            "total_image_count": (1 if (img_rel and (wdir / img_rel).is_file()) else 0) + len(extra_imgs),
            "linked_asset_id": c.get("asset_id") or "",
            "has_voice": has_voice,
        })
        if has_voice:
            items["voice"].append({
                "kind": "voice",
                "item_id": cid,
                "name": f"{c.get('name') or cid} 音色",
                "description": c.get("voice_prompt_zh") or c.get("voice_prompt") or c.get("voice_sample_line") or "",
                "preview_url": _furl(vrel) if has_voice_file else "",
                "linked_asset_id": c.get("voice_asset_id") or "",
            })

    for sc in (sb.get("scenes") or []):
        sid = sc.get("id") or ""
        irel = sc.get("image_path") or ""
        items["scene"].append({
            "kind": "scene",
            "item_id": sid,
            "name": f"{sc.get('name') or sid} ({sc.get('time_of_day') or '上午'})",
            "description": sc.get("prompt_zh") or sc.get("prompt") or "",
            "preview_url": _furl(irel) if (irel and (wdir / irel).is_file()) else "",
            "linked_asset_id": sc.get("asset_id") or "",
        })

    for pr in (sb.get("props") or []):
        pid = pr.get("id") or ""
        irel = pr.get("image_path") or ""
        items["prop"].append({
            "kind": "prop",
            "item_id": pid,
            "name": pr.get("name") or pid,
            "description": pr.get("prompt_zh") or pr.get("prompt") or "",
            "preview_url": _furl(irel) if (irel and (wdir / irel).is_file()) else "",
            "linked_asset_id": pr.get("asset_id") or "",
        })

    for seg in (sb.get("bgm_segments") or []):
        bid = seg.get("id") or ""
        brel = seg.get("file_path") or f"bgm/{bid}.wav"
        has_bgm = bool(brel and (wdir / brel).is_file())
        items["bgm"].append({
            "kind": "bgm",
            "item_id": bid,
            "name": seg.get("title") or bid,
            "description": seg.get("description_zh") or seg.get("description") or ", ".join(seg.get("mood") or []),
            "preview_url": _furl(brel) if has_bgm else "",
            "linked_asset_id": seg.get("asset_id") or "",
        })

    aud = sb.get("audio") or {}
    g_src = aud.get("source_audio_path") or ""
    if g_src:
        gp = Path(g_src) if Path(g_src).is_absolute() else (wdir / g_src)
        if gp.is_file():
            items["bgm"].append({
                "kind": "bgm",
                "item_id": "global_audio",
                "name": f"{sb.get('title') or wid} 全局音轨",
                "description": f"全局外部音轨 ({gp.name})",
                "preview_url": _furl(g_src) if not Path(g_src).is_absolute() else "",
                "linked_asset_id": aud.get("source_bgm_asset_id") or "",
            })

    return {"work_id": wid, "title": sb.get("title") or wid, "items": items}


def import_from_work(
    work_id: str,
    selected_items: list[dict[str, str]],
    link: bool = False,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Import selected items from a work into the Global Asset Library (copy or copy+link)."""
    wdir = get_work_dir(work_id, cfg)
    sb_path = wdir / "storyboard.json"
    sb = _read_json(sb_path)
    if not isinstance(sb, dict):
        raise FileNotFoundError(f"Work not found: {work_id}")
    wid = sb.get("work_id") or work_id
    media_root = get_assets_media_root(cfg)
    now = datetime.now(timezone.utc).isoformat()
    imported: list[dict[str, Any]] = []
    sb_dirty = False

    def _copy_if_exists(src_path: Path | None, adir: Path, prefix: str) -> str:
        if not src_path or not src_path.is_file():
            return ""
        adir.mkdir(parents=True, exist_ok=True)
        dst_name = f"{prefix}{src_path.suffix.lower() or '.bin'}"
        shutil.copy2(str(src_path), str(adir / dst_name))
        return dst_name

    conn = _open_db(cfg)
    try:
        # Normalize selection: create voices before casts so cast+voice for the same item_id
        # are deduplicated and automatically bound together!
        voice_ids_to_create: set[str] = set()
        cast_bind_voice: set[str] = set()
        ordered_non_voice: list[dict[str, Any]] = []
        for sel in selected_items:
            kind = str(sel.get("kind") or "").strip().lower()
            item_id = str(sel.get("item_id") or "").strip()
            if kind not in VALID_ASSET_KINDS or not item_id:
                continue
            if kind == "voice":
                voice_ids_to_create.add(item_id)
            else:
                if kind == "cast" and sel.get("with_voice"):
                    voice_ids_to_create.add(item_id)
                    cast_bind_voice.add(item_id)
                ordered_non_voice.append({"kind": kind, "item_id": item_id})

        # Also auto-bind if user selected BOTH cast and voice for the same item_id
        selected_cast_ids = {x["item_id"] for x in ordered_non_voice if x["kind"] == "cast"}
        cast_bind_voice.update(selected_cast_ids & voice_ids_to_create)

        created_voice_by_item: dict[str, str] = {}
        for item_id in sorted(voice_ids_to_create):
            obj = next((c for c in (sb.get("cast") or []) if c.get("id") == item_id), None)
            if not obj:
                continue
            vaid = _new_asset_id("voice")
            vdir = media_root / vaid
            vname = f"{obj.get('name') or item_id} 音色"
            vdesc = obj.get("voice_prompt") or ""
            vdesc_zh = obj.get("voice_prompt_zh") or obj.get("voice_sample_line") or ""
            vrel = obj.get("voice_path") or f"cast/{item_id}_voice.wav"
            vmedia = _copy_if_exists(wdir / vrel, vdir, "voice")
            vextra = {
                "voice_provider": obj.get("voice_provider", "bootstrap_first"),
                "voice_sample_line": obj.get("voice_sample_line", ""),
            }
            if link:
                obj["voice_asset_id"] = vaid
                sb_dirty = True
            conn.execute(
                """
                INSERT INTO assets (id, kind, name, description, description_zh, prompt, prompt_zh, media_rel, voice_rel, extra_json, source_work_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (vaid, "voice", vname, vdesc, vdesc_zh, vdesc, obj.get("voice_prompt_zh") or "", vmedia, "", json.dumps(vextra, ensure_ascii=False), wid, now, now),
            )
            created_voice_by_item[item_id] = vaid
            imported.append({"id": vaid, "kind": "voice", "name": vname, "linked": bool(link)})

        for sel in ordered_non_voice:
            kind = sel["kind"]
            item_id = sel["item_id"]
            aid = _new_asset_id(kind)
            adir = media_root / aid
            name = item_id
            desc = desc_zh = prompt = prompt_zh = media_rel = voice_rel = ""
            extra: dict[str, Any] = {}

            if kind == "cast":
                obj = next((c for c in (sb.get("cast") or []) if c.get("id") == item_id), None)
                if not obj:
                    continue
                name = obj.get("name") or item_id
                desc = obj.get("description") or obj.get("appearance") or ""
                desc_zh = obj.get("description_zh") or obj.get("appearance") or ""
                prompt = obj.get("description") or obj.get("appearance") or ""
                prompt_zh = obj.get("description_zh") or obj.get("appearance") or ""
                # Prefer clean primary portrait as media_rel; preserve sheet & all extra_image_paths in extra
                primary_rel = obj.get("image_path") or obj.get("sheet_path") or ""
                src_img = (wdir / primary_rel) if primary_rel else None
                if (not src_img or not src_img.is_file()) and obj.get("sheet_path"):
                    src_img = wdir / obj["sheet_path"]
                media_rel = _copy_if_exists(src_img, adir, "cast")
                sheet_copied = ""
                if obj.get("sheet_path") and obj.get("sheet_path") != primary_rel:
                    sheet_copied = _copy_if_exists(wdir / obj["sheet_path"], adir, "cast_sheet")
                extra_media_rels: list[str] = []
                for eidx, ep in enumerate((obj.get("extra_image_paths") or []), start=1):
                    if ep:
                        copied = _copy_if_exists(wdir / ep, adir, f"cast_ref{eidx}")
                        if copied:
                            extra_media_rels.append(copied)
                extra = {
                    "voice_provider": obj.get("voice_provider", "bootstrap_first"),
                    "voice_prompt": obj.get("voice_prompt", ""),
                    "voice_sample_line": obj.get("voice_sample_line", ""),
                }
                if extra_media_rels:
                    extra["extra_media_rels"] = extra_media_rels
                if sheet_copied:
                    extra["sheet_rel"] = sheet_copied
                if item_id in cast_bind_voice and item_id in created_voice_by_item:
                    extra["voice_asset_id"] = created_voice_by_item[item_id]
                if link:
                    obj["asset_id"] = aid
                    sb_dirty = True

            elif kind == "scene":
                obj = next((s for s in (sb.get("scenes") or []) if s.get("id") == item_id), None)
                if not obj:
                    continue
                name = obj.get("name") or item_id
                prompt = obj.get("prompt") or ""
                prompt_zh = obj.get("prompt_zh") or ""
                desc = prompt
                desc_zh = prompt_zh
                media_rel = _copy_if_exists((wdir / obj["image_path"]) if obj.get("image_path") else None, adir, "scene")
                extra = {"time_of_day": obj.get("time_of_day", "上午")}
                if link:
                    obj["asset_id"] = aid
                    sb_dirty = True

            elif kind == "prop":
                obj = next((p for p in (sb.get("props") or []) if p.get("id") == item_id), None)
                if not obj:
                    continue
                name = obj.get("name") or item_id
                prompt = obj.get("prompt") or ""
                prompt_zh = obj.get("prompt_zh") or ""
                desc = prompt
                desc_zh = prompt_zh
                media_rel = _copy_if_exists((wdir / obj["image_path"]) if obj.get("image_path") else None, adir, "prop")
                if link:
                    obj["asset_id"] = aid
                    sb_dirty = True

            elif kind == "bgm":
                if item_id == "global_audio":
                    aud = sb.setdefault("audio", {})
                    g_src = aud.get("source_audio_path") or ""
                    gp = (Path(g_src) if Path(g_src).is_absolute() else (wdir / g_src)) if g_src else None
                    name = f"{sb.get('title') or wid} 全局配乐"
                    desc_zh = f"提取自《{sb.get('title') or wid}》全局音轨"
                    media_rel = _copy_if_exists(gp, adir, "bgm")
                    extra = {"mood": ["global"], "provider": "local_file"}
                    if link:
                        aud["source_bgm_asset_id"] = aid
                        sb_dirty = True
                else:
                    obj = next((b for b in (sb.get("bgm_segments") or []) if b.get("id") == item_id), None)
                    if not obj:
                        continue
                    name = obj.get("title") or item_id
                    desc = obj.get("description") or ""
                    desc_zh = obj.get("description_zh") or ""
                    prompt = desc
                    prompt_zh = desc_zh
                    brel = obj.get("file_path") or f"bgm/{item_id}.wav"
                    media_rel = _copy_if_exists(wdir / brel, adir, "bgm")
                    extra = {"mood": obj.get("mood") or [], "provider": obj.get("provider", "local_catalog")}
                    if link:
                        obj["asset_id"] = aid
                        sb_dirty = True

            conn.execute(
                """
                INSERT INTO assets (id, kind, name, description, description_zh, prompt, prompt_zh, media_rel, voice_rel, extra_json, source_work_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (aid, kind, name, desc, desc_zh, prompt, prompt_zh, media_rel, voice_rel, json.dumps(extra, ensure_ascii=False), wid, now, now),
            )
            imported.append({"id": aid, "kind": kind, "name": name, "linked": bool(link)})

        conn.commit()
    finally:
        conn.close()

    if sb_dirty:
        _write_json(sb_path, sb)

    return {"ok": True, "imported": imported, "linked": bool(link)}


def attach_asset_to_work(work_id: str, asset_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Reference a global asset inside a work (stamping `asset_id` and copying media for rendering)."""
    asset = get_asset(asset_id, cfg)
    if not asset:
        raise FileNotFoundError(f"Asset not found: {asset_id}")
    wdir = get_work_dir(work_id, cfg)
    sb_path = wdir / "storyboard.json"
    sb = _read_json(sb_path)
    if not isinstance(sb, dict):
        raise FileNotFoundError(f"Work not found: {work_id}")

    kind = asset["kind"]
    adir = get_assets_media_root(cfg) / asset_id
    src_media = (adir / asset["media_rel"]) if asset.get("media_rel") else None
    src_voice = (adir / asset["voice_rel"]) if asset.get("voice_rel") else None
    slug = re.sub(r"[^a-z0-9_]+", "_", asset_id.lower()).strip("_")[:24]

    if kind == "cast":
        cast_list = sb.setdefault("cast", [])
        existing = next((c for c in cast_list if c.get("asset_id") == asset_id), None)
        if existing:
            return {"ok": True, "already_attached": True, "item": existing, "storyboard": sb}
        cid = slug
        img_rel = ""
        if src_media and src_media.is_file():
            (wdir / "cast").mkdir(parents=True, exist_ok=True)
            img_rel = f"cast/{cid}{src_media.suffix.lower() or '.jpg'}"
            shutil.copy2(str(src_media), str(wdir / img_rel))
        extra_img_paths: list[str] = []
        for eidx, erel in enumerate((asset.get("extra_media_rels") or []), start=1):
            esrc = adir / erel
            if esrc.is_file():
                (wdir / "cast").mkdir(parents=True, exist_ok=True)
                edst_rel = f"cast/{cid}_ref{eidx}{esrc.suffix.lower() or '.jpg'}"
                shutil.copy2(str(esrc), str(wdir / edst_rel))
                extra_img_paths.append(edst_rel)
        sheet_dst_rel = ""
        if asset.get("sheet_rel"):
            ssrc = adir / asset["sheet_rel"]
            if ssrc.is_file():
                (wdir / "cast").mkdir(parents=True, exist_ok=True)
                sheet_dst_rel = f"cast/{cid}_sheet{ssrc.suffix.lower() or '.jpg'}"
                shutil.copy2(str(ssrc), str(wdir / sheet_dst_rel))
        v_rel = ""
        bound_vaid = str((asset.get("extra") or {}).get("voice_asset_id") or "").strip()
        if bound_vaid:
            bv = get_asset(bound_vaid, cfg)
            if bv and bv.get("media_rel"):
                bv_src = get_assets_media_root(cfg) / bound_vaid / bv["media_rel"]
                if bv_src.is_file():
                    (wdir / "cast").mkdir(parents=True, exist_ok=True)
                    v_rel = f"cast/{cid}_voice{bv_src.suffix.lower() or '.wav'}"
                    shutil.copy2(str(bv_src), str(wdir / v_rel))
        if not v_rel and src_voice and src_voice.is_file():
            (wdir / "cast").mkdir(parents=True, exist_ok=True)
            v_rel = f"cast/{cid}_voice{src_voice.suffix.lower() or '.wav'}"
            shutil.copy2(str(src_voice), str(wdir / v_rel))
        entry = {
            "id": cid,
            "asset_id": asset_id,
            "name": asset["name"],
            "description": asset["description"] or asset["prompt"],
            "description_zh": asset["description_zh"] or asset["prompt_zh"],
            "image_path": img_rel,
            "voice_provider": (asset.get("extra") or {}).get("voice_provider", "bootstrap_first"),
            "voice_prompt": (asset.get("extra") or {}).get("voice_prompt", ""),
            "voice_sample_line": (asset.get("extra") or {}).get("voice_sample_line", ""),
        }
        if extra_img_paths:
            entry["extra_image_paths"] = extra_img_paths
        if sheet_dst_rel:
            entry["sheet_path"] = sheet_dst_rel
        if bound_vaid:
            entry["voice_asset_id"] = bound_vaid
        if v_rel:
            entry["voice_path"] = v_rel
        cast_list.append(entry)

    elif kind == "voice":
        # Attach as a voice_asset_id on the first cast without voice_asset_id, or return voice info
        cast_list = sb.setdefault("cast", [])
        target = next((c for c in cast_list if not c.get("voice_asset_id")), None)
        if not target:
            raise ValueError("当前作品暂无可绑定音色的角色，请先添加角色")
        target["voice_asset_id"] = asset_id
        if asset["prompt"]:
            target["voice_prompt"] = asset["prompt"]
        if src_media and src_media.is_file():
            (wdir / "cast").mkdir(parents=True, exist_ok=True)
            v_rel = f"cast/{target['id']}_voice{src_media.suffix.lower() or '.wav'}"
            shutil.copy2(str(src_media), str(wdir / v_rel))
            target["voice_path"] = v_rel
        entry = target

    elif kind == "scene":
        sc_list = sb.setdefault("scenes", [])
        existing = next((s for s in sc_list if s.get("asset_id") == asset_id), None)
        if existing:
            return {"ok": True, "already_attached": True, "item": existing, "storyboard": sb}
        sid = slug
        img_rel = ""
        if src_media and src_media.is_file():
            (wdir / "scenes").mkdir(parents=True, exist_ok=True)
            img_rel = f"scenes/{sid}{src_media.suffix.lower() or '.jpg'}"
            shutil.copy2(str(src_media), str(wdir / img_rel))
        entry = {
            "id": sid,
            "asset_id": asset_id,
            "name": asset["name"],
            "time_of_day": (asset.get("extra") or {}).get("time_of_day", "上午"),
            "prompt": asset["prompt"] or asset["description"],
            "prompt_zh": asset["prompt_zh"] or asset["description_zh"],
            "image_path": img_rel,
        }
        sc_list.append(entry)

    elif kind == "prop":
        pr_list = sb.setdefault("props", [])
        existing = next((p for p in pr_list if p.get("asset_id") == asset_id), None)
        if existing:
            return {"ok": True, "already_attached": True, "item": existing, "storyboard": sb}
        pid = slug
        img_rel = ""
        if src_media and src_media.is_file():
            (wdir / "props").mkdir(parents=True, exist_ok=True)
            img_rel = f"props/{pid}{src_media.suffix.lower() or '.jpg'}"
            shutil.copy2(str(src_media), str(wdir / img_rel))
        entry = {
            "id": pid,
            "asset_id": asset_id,
            "name": asset["name"],
            "prompt": asset["prompt"] or asset["description"],
            "prompt_zh": asset["prompt_zh"] or asset["description_zh"],
            "image_path": img_rel,
        }
        pr_list.append(entry)

    elif kind == "bgm":
        bgm_list = sb.setdefault("bgm_segments", [])
        existing = next((b for b in bgm_list if b.get("asset_id") == asset_id), None)
        if existing:
            return {"ok": True, "already_attached": True, "item": existing, "storyboard": sb}
        bid = slug
        f_rel = ""
        if src_media and src_media.is_file():
            (wdir / "bgm").mkdir(parents=True, exist_ok=True)
            f_rel = f"bgm/{bid}{src_media.suffix.lower() or '.wav'}"
            shutil.copy2(str(src_media), str(wdir / f_rel))
        shot_ids = [s["id"] for s in (sb.get("shots") or []) if s.get("id")]
        entry = {
            "id": bid,
            "asset_id": asset_id,
            "title": asset["name"],
            "provider": "local_file" if f_rel else (asset.get("extra") or {}).get("provider", "local_catalog"),
            "file_path": f_rel,
            "mood": (asset.get("extra") or {}).get("mood") or ["cinematic"],
            "description": asset["description"] or asset["prompt"],
            "description_zh": asset["description_zh"] or asset["prompt_zh"],
            "shots": shot_ids[:1] if shot_ids else [],
        }
        bgm_list.append(entry)

    _write_json(sb_path, sb)
    return {"ok": True, "already_attached": False, "item": entry, "storyboard": sb}


def unlink_asset_from_work(work_id: str, asset_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Remove global asset_id reference from a work (converting the item into an independent local copy)."""
    wdir = get_work_dir(work_id, cfg)
    sb_path = wdir / "storyboard.json"
    sb = _read_json(sb_path)
    if not isinstance(sb, dict):
        raise FileNotFoundError(f"Work not found: {work_id}")
    changed = 0
    for c in (sb.get("cast") or []):
        if c.get("asset_id") == asset_id:
            c.pop("asset_id", None)
            changed += 1
        if c.get("voice_asset_id") == asset_id:
            c.pop("voice_asset_id", None)
            changed += 1
    for key in ("scenes", "props", "bgm_segments"):
        for item in (sb.get(key) or []):
            if item.get("asset_id") == asset_id:
                item.pop("asset_id", None)
                changed += 1
    aud = sb.get("audio") or {}
    if aud.get("source_bgm_asset_id") == asset_id:
        aud.pop("source_bgm_asset_id", None)
        changed += 1
    if changed:
        _write_json(sb_path, sb)
    return {"ok": True, "unlinked_count": changed, "storyboard": sb}
