# -*- coding: utf-8 -*-
"""FrameForge Phase 2.6: Episodic Series Bible, Shared Asset Library & Cross-Episode Sync.

Pure Python stdlib. Manages:
  - series/<series_id>/series.json  (Series Bible + Episode Directory + Shared Asset Definitions)
  - series/<series_id>/ledger.json  (Continuity Ledger + Anti-Repetition Log)
  - series/<series_id>/assets/      (Shared Cast Portraits, Deluxe Sheets, Variations, Voices, Scenes, Props, Style Anchor)
  - series/<series_id>/output/full_series.mp4 (Merged multi-episode feature video)
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storage import get_series_dir, get_series_root, get_work_dir, get_works_root


def _read_json(p: Path, default: Any = None) -> Any:
    if not p.is_file():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(p: Path, data: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _slugify(text: str, fallback: str = "series") -> str:
    s = re.sub(r"[^a-z0-9-_]+", "-", (text or "").lower()).strip("-_")
    if len(s) < 2:
        s = fallback
    return s[:48]


def _copy_if_exists(src: Path, dst: Path) -> bool:
    if not src.is_file():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.resolve() != dst.resolve():
        shutil.copy2(str(src), str(dst))
    return True


def _default_ledger() -> dict[str, Any]:
    return {
        "entries": [],  # [{episode_number, work_id, title, summary, character_states, unresolved_hooks, used_gags, tail_frame}]
        "unresolved_hooks": [],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def split_outline_into_episodes(raw_text: str, max_episodes: int = 12) -> list[dict[str, Any]]:
    """Deterministically split novel/outline text into draft episode outlines by headings or paragraphs."""
    txt = (raw_text or "").strip()
    if not txt:
        return [{"episode_number": 1, "title": "第 1 集", "outline": "", "work_id": ""}]

    # Try explicit chapter/episode headers first (第1集 / 第1章 / Episode 1)
    pat = re.compile(r"(?m)^(?=(?:第\s*[0-9一二三四五六七八九十百]+\s*[集章话回]|Episode\s*\d+|EP\s*\d+))")
    chunks = [c.strip() for c in pat.split(txt) if c.strip()]
    if len(chunks) <= 1:
        # Fallback: split by blank lines and group paragraphs
        paras = [p.strip() for p in re.split(r"\n\s*\n", txt) if p.strip()]
        if len(paras) > 1:
            chunks = paras[:max_episodes]
        else:
            chunks = [txt]

    episodes: list[dict[str, Any]] = []
    for idx, ch in enumerate(chunks[:max_episodes], start=1):
        first_line = ch.splitlines()[0].strip()[:48]
        title = first_line if len(first_line) >= 2 else f"第 {idx} 集"
        episodes.append({
            "episode_number": idx,
            "title": title,
            "outline": ch[:1200],
            "work_id": "",
        })
    return episodes


def _series_assets_map(sdir: Path, series_data: dict[str, Any]) -> dict[str, Any]:
    assets: dict[str, Any] = {
        "style_anchor_image": "",
        "cast_lineup_image": "",
        "cast_images": {},
        "cast_sheets": {},
        "cast_voices": {},
        "scene_images": {},
        "prop_images": {},
        "has_merged": (sdir / "output" / "full_series.mp4").is_file(),
    }
    sa = (series_data.get("style_anchor") or {}).get("image_path") or ""
    if sa and (sdir / sa).is_file():
        assets["style_anchor_image"] = sa
    lu = series_data.get("cast_lineup_path") or ""
    if lu and (sdir / lu).is_file():
        assets["cast_lineup_image"] = lu
    for c in series_data.get("cast", []) or []:
        cid = c.get("id")
        if not cid:
            continue
        if c.get("image_path") and (sdir / c["image_path"]).is_file():
            assets["cast_images"][cid] = c["image_path"]
        if c.get("sheet_path") and (sdir / c["sheet_path"]).is_file():
            assets["cast_sheets"][cid] = c["sheet_path"]
        if c.get("voice_path") and (sdir / c["voice_path"]).is_file():
            assets["cast_voices"][cid] = c["voice_path"]
    for sc in series_data.get("scenes", []) or []:
        sc_id = sc.get("id")
        if sc_id and sc.get("image_path") and (sdir / sc["image_path"]).is_file():
            assets["scene_images"][sc_id] = sc["image_path"]
    for pr in series_data.get("props", []) or []:
        pr_id = pr.get("id")
        if pr_id and pr.get("image_path") and (sdir / pr["image_path"]).is_file():
            assets["prop_images"][pr_id] = pr["image_path"]
    return assets


def _summarize_episode_work(ep: dict[str, Any], series_asset_ver: int) -> dict[str, Any]:
    wid = ep.get("work_id") or ""
    out = dict(ep)
    out.update({
        "exists": False,
        "shot_count": 0,
        "done_shots": 0,
        "has_final": False,
        "final_url": "",
        "cover": "",
        "sync_status": "not_started",
        "work_asset_version": 0,
    })
    if not wid:
        return out
    wdir = get_work_dir(wid)
    sb = _read_json(wdir / "storyboard.json")
    if not isinstance(sb, dict):
        return out
    st = _read_json(wdir / "state.json", {"shots": {}}) or {}
    shots = sb.get("shots") or []
    done_shots = sum(
        1 for s in shots
        if (wdir / "shots" / s["id"] / "raw.mp4").is_file()
        or st.get("shots", {}).get(s["id"], {}).get("status") in ("done", "skipped_resume")
    )
    has_final = (wdir / "output" / "final.mp4").is_file()
    cover = ""
    for cand in [
        wdir / "shots" / "shot_01" / "keyframe_start.jpg",
        *(wdir / c["image_path"] for c in sb.get("cast", []) if c.get("image_path")),
    ]:
        if cand.is_file():
            try:
                cover = cand.relative_to(wdir).as_posix()
                break
            except ValueError:
                pass
    w_ver = int(sb.get("asset_version") or 0)
    sync_status = "synced" if w_ver >= series_asset_ver else "outdated"
    out.update({
        "exists": True,
        "title": sb.get("title") or ep.get("title") or wid,
        "shot_count": len(shots),
        "done_shots": done_shots,
        "has_final": has_final,
        "final_url": f"/api/works/{wid}/files/output/final.mp4" if has_final else "",
        "cover": f"/api/works/{wid}/files/{cover}" if cover else "",
        "sync_status": sync_status,
        "work_asset_version": w_ver,
    })
    return out


def list_all_series() -> list[dict[str, Any]]:
    root = get_series_root()
    items: list[dict[str, Any]] = []
    if not root.is_dir():
        return items
    for sub in root.iterdir():
        if not sub.is_dir():
            continue
        sd = _read_json(sub / "series.json")
        if not isinstance(sd, dict):
            continue
        asset_ver = int(sd.get("asset_version") or 1)
        eps = [_summarize_episode_work(ep, asset_ver) for ep in (sd.get("episodes") or [])]
        assets = _series_assets_map(sub, sd)
        pilot_wid = str(sd.get("pilot_work_id") or "").strip()
        pilot_sum = _summarize_episode_work({"episode_number": 0, "title": "样片", "work_id": pilot_wid}, asset_ver) if pilot_wid else None
        cover = ""
        if assets["style_anchor_image"]:
            cover = f"/api/series/{sub.name}/files/{assets['style_anchor_image']}"
        elif assets["cast_lineup_image"]:
            cover = f"/api/series/{sub.name}/files/{assets['cast_lineup_image']}"
        elif assets["cast_images"]:
            first_img = next(iter(assets["cast_images"].values()))
            cover = f"/api/series/{sub.name}/files/{first_img}"
        elif eps and eps[0].get("cover"):
            cover = eps[0]["cover"]
        elif pilot_sum and pilot_sum.get("cover"):
            cover = pilot_sum["cover"]

        items.append({
            "series_id": sub.name,
            "title": sd.get("title") or sub.name,
            "logline": sd.get("logline") or "",
            "worldview": sd.get("worldview") or "",
            "pilot_work_id": pilot_wid,
            "has_pilot": bool(pilot_wid),
            "episode_count": len(eps),
            "done_episodes": sum(1 for e in eps if e["has_final"]),
            "cast_count": len(sd.get("cast") or []),
            "scene_count": len(sd.get("scenes") or []),
            "prop_count": len(sd.get("props") or []),
            "asset_version": asset_ver,
            "has_merged": assets["has_merged"],
            "cover": cover,
            "updated_at": datetime.fromtimestamp(sub.stat().st_mtime, tz=timezone.utc).isoformat(),
        })
    items.sort(key=lambda x: x["updated_at"], reverse=True)
    return items


def get_series_detail(series_id: str) -> dict[str, Any] | None:
    sdir = get_series_dir(series_id)
    sd = _read_json(sdir / "series.json")
    if not isinstance(sd, dict):
        return None
    ledger = _read_json(sdir / "ledger.json") or _default_ledger()
    asset_ver = int(sd.get("asset_version") or 1)
    episodes = [_summarize_episode_work(ep, asset_ver) for ep in (sd.get("episodes") or [])]
    pilot_wid = str(sd.get("pilot_work_id") or "").strip()
    pilot_summary = (
        _summarize_episode_work({"episode_number": 0, "title": "先导样片（Pilot）", "work_id": pilot_wid}, asset_ver)
        if pilot_wid
        else None
    )
    assets = _series_assets_map(sdir, sd)
    return {
        "series_id": series_id,
        "series_dir": str(sdir),
        "series": sd,
        "ledger": ledger,
        "pilot": pilot_summary,
        "episodes": episodes,
        "assets": assets,
    }


def create_series(payload: dict[str, Any]) -> dict[str, Any]:
    raw_id = str(payload.get("series_id") or "").strip()
    title = str(payload.get("title") or raw_id or "未命名连续剧").strip()
    sid = raw_id if re.match(r"^[a-z0-9][a-z0-9-_]{1,63}$", raw_id) else _slugify(title, fallback=f"series-{int(datetime.now().timestamp()) % 100000}")
    if not re.match(r"^[a-z0-9][a-z0-9-_]{1,63}$", sid):
        raise ValueError(f"Invalid series_id: {sid!r}")

    sdir = get_series_dir(sid)
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "assets").mkdir(parents=True, exist_ok=True)

    raw_outline = str(payload.get("outline_text") or "").strip()
    episodes = payload.get("episodes")
    if not isinstance(episodes, list) or not episodes:
        episodes = split_outline_into_episodes(raw_outline) if raw_outline else [
            {"episode_number": 1, "title": "第 1 集", "outline": str(payload.get("logline") or ""), "work_id": ""}
        ]

    now = datetime.now(timezone.utc).isoformat()
    sd: dict[str, Any] = {
        "version": "1.0",
        "series_id": sid,
        "title": title,
        "logline": str(payload.get("logline") or "").strip(),
        "worldview": str(payload.get("worldview") or "").strip(),
        "recipe": str(payload.get("recipe") or "comedy-short-drama"),
        "resolution": payload.get("resolution") or {"width": 720, "height": 1280, "fps": 24},
        "audio": payload.get("audio") or {"mode": "native_h3", "subtitles": True, "subtitle_mode": "bilingual", "subtitle_align": "whisper"},
        "style_anchor": payload.get("style_anchor") or {"description": str(payload.get("style") or ""), "description_zh": "", "image_path": ""},
        "cast_lineup_path": "",
        "cast": payload.get("cast") or [],
        "scenes": payload.get("scenes") or [],
        "props": payload.get("props") or [],
        "episodes": episodes,
        "asset_version": 1,
        "created_at": now,
        "updated_at": now,
    }
    _write_json(sdir / "series.json", sd)
    if not (sdir / "ledger.json").is_file():
        _write_json(sdir / "ledger.json", _default_ledger())
    return get_series_detail(sid) or {"series_id": sid, "series": sd}


def update_series(series_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    sdir = get_series_dir(series_id)
    prev = _read_json(sdir / "series.json")
    if not isinstance(prev, dict):
        raise FileNotFoundError(f"Series not found: {series_id}")

    nxt = dict(prev)
    asset_keys = ("cast", "scenes", "props", "style_anchor", "cast_lineup_path")
    asset_changed = any(k in payload and payload[k] != prev.get(k) for k in asset_keys)
    for k, v in payload.items():
        if k not in ("series_id", "version", "created_at"):
            nxt[k] = v
    nxt["series_id"] = series_id
    if asset_changed:
        nxt["asset_version"] = int(prev.get("asset_version") or 1) + 1
    nxt["updated_at"] = datetime.now(timezone.utc).isoformat()
    _write_json(sdir / "series.json", nxt)
    return get_series_detail(series_id) or {"series_id": series_id, "series": nxt}


def update_series_ledger(series_id: str, ledger_payload: dict[str, Any]) -> dict[str, Any]:
    sdir = get_series_dir(series_id)
    if not (sdir / "series.json").is_file():
        raise FileNotFoundError(f"Series not found: {series_id}")
    cur = _read_json(sdir / "ledger.json") or _default_ledger()
    cur.update(ledger_payload)
    cur["updated_at"] = datetime.now(timezone.utc).isoformat()
    _write_json(sdir / "ledger.json", cur)
    return cur


def promote_work_to_series(
    work_id: str,
    series_id: str | None = None,
    title: str | None = None,
    mode: str = "episode_1",
) -> dict[str, Any]:
    """Promote an existing standalone Work into a new Series & extract its shared assets.

    mode:
      - 'episode_1' (default): bind this work as Episode 1 of the new Series.
      - 'pilot': attach this work as the Series Pilot / Reference Sample (pilot_work_id),
        extracting all cast/voice/scene/prop/style assets while leaving Episode 1 open for formal production.
    """
    norm_mode = str(mode or "episode_1").strip().lower()
    if norm_mode not in ("episode_1", "pilot"):
        raise ValueError("mode must be 'episode_1' or 'pilot'")
    wdir = get_work_dir(work_id)
    sb = _read_json(wdir / "storyboard.json")
    if not isinstance(sb, dict):
        raise FileNotFoundError(f"Work not found: {work_id}")

    sid = (series_id or "").strip() or f"{work_id}-series"
    if not re.match(r"^[a-z0-9][a-z0-9-_]{1,63}$", sid):
        sid = _slugify(sid, fallback="series-01")
    sdir = get_series_dir(sid)
    sdir.mkdir(parents=True, exist_ok=True)
    adir = sdir / "assets"
    adir.mkdir(parents=True, exist_ok=True)

    # Copy style anchor & lineup
    style_anchor = dict(sb.get("style_anchor") or {"description": sb.get("style", ""), "description_zh": ""})
    if style_anchor.get("image_path"):
        src = wdir / style_anchor["image_path"]
        dst_rel = f"assets/style_anchor{src.suffix or '.jpg'}"
        if _copy_if_exists(src, sdir / dst_rel):
            style_anchor["image_path"] = dst_rel
    cast_lineup_rel = ""
    if sb.get("cast_lineup_path"):
        src = wdir / sb["cast_lineup_path"]
        dst_rel = f"assets/cast_lineup{src.suffix or '.jpg'}"
        if _copy_if_exists(src, sdir / dst_rel):
            cast_lineup_rel = dst_rel

    # Copy Cast (images, deluxe sheets, variations, locked voices)
    shared_cast: list[dict[str, Any]] = []
    for c in sb.get("cast", []) or []:
        cid = c["id"]
        nc = dict(c)
        if c.get("image_path"):
            src = wdir / c["image_path"]
            dst_rel = f"assets/cast/{cid}{src.suffix or '.jpg'}"
            if _copy_if_exists(src, sdir / dst_rel):
                nc["image_path"] = dst_rel
        if c.get("sheet_path"):
            src = wdir / c["sheet_path"]
            dst_rel = f"assets/cast/{cid}_sheet{src.suffix or '.jpg'}"
            if _copy_if_exists(src, sdir / dst_rel):
                nc["sheet_path"] = dst_rel
        v_src = wdir / (c.get("voice_path") or f"cast/{cid}_voice.wav")
        if v_src.is_file():
            v_rel = f"assets/cast/{cid}_voice{v_src.suffix or '.wav'}"
            if _copy_if_exists(v_src, sdir / v_rel):
                nc["voice_path"] = v_rel
                nc["voice_provider"] = "local_file"
        new_vars = []
        for v in c.get("variations") or []:
            nv = dict(v)
            if v.get("image_path"):
                src = wdir / v["image_path"]
                dst_rel = f"assets/cast/{cid}_var_{v.get('id', 'v1')}{src.suffix or '.jpg'}"
                if _copy_if_exists(src, sdir / dst_rel):
                    nv["image_path"] = dst_rel
            new_vars.append(nv)
        if new_vars:
            nc["variations"] = new_vars
        shared_cast.append(nc)

    # Copy Scenes & Props
    shared_scenes: list[dict[str, Any]] = []
    for sc in sb.get("scenes", []) or []:
        nsc = dict(sc)
        if sc.get("image_path"):
            src = wdir / sc["image_path"]
            dst_rel = f"assets/scenes/{sc['id']}{src.suffix or '.jpg'}"
            if _copy_if_exists(src, sdir / dst_rel):
                nsc["image_path"] = dst_rel
        shared_scenes.append(nsc)

    shared_props: list[dict[str, Any]] = []
    for pr in sb.get("props", []) or []:
        npr = dict(pr)
        if pr.get("image_path"):
            src = wdir / pr["image_path"]
            dst_rel = f"assets/props/{pr['id']}{src.suffix or '.jpg'}"
            if _copy_if_exists(src, sdir / dst_rel):
                npr["image_path"] = dst_rel
        shared_props.append(npr)

    now = datetime.now(timezone.utc).isoformat()
    is_pilot = norm_mode == "pilot"
    sd: dict[str, Any] = {
        "version": "1.0",
        "series_id": sid,
        "title": (title or f"{sb.get('title', work_id)}（项目）").strip(),
        "logline": sb.get("logline") or "",
        "worldview": "",
        "recipe": sb.get("recipe") or "comedy-short-drama",
        "resolution": sb.get("resolution") or {"width": 720, "height": 1280, "fps": 24},
        "audio": sb.get("audio") or {"mode": "native_h3", "subtitles": True, "subtitle_mode": "bilingual"},
        "style_anchor": style_anchor,
        "cast_lineup_path": cast_lineup_rel,
        "cast": shared_cast,
        "scenes": shared_scenes,
        "props": shared_props,
        "pilot_work_id": work_id if is_pilot else "",
        "episodes": [] if is_pilot else [
            {
                "episode_number": 1,
                "title": sb.get("title") or "第 1 集",
                "outline": sb.get("logline") or "",
                "work_id": work_id,
            }
        ],
        "asset_version": 1,
        "created_at": now,
        "updated_at": now,
    }
    _write_json(sdir / "series.json", sd)

    ledger = _default_ledger()
    ledger["entries"].append({
        "episode_number": 0 if is_pilot else 1,
        "work_id": work_id,
        "title": f"样片：{sb.get('title') or work_id}" if is_pilot else (sb.get("title") or "第 1 集"),
        "summary": sb.get("logline") or "",
        "character_states": ", ".join(c.get("name", c.get("id", "")) for c in shared_cast),
        "unresolved_hooks": "",
        "used_gags": "",
    })
    _write_json(sdir / "ledger.json", ledger)

    # Link work back to series (one-way upgrade: either Episode 1 or Pilot reference)
    sb["series_id"] = sid
    sb["episode_number"] = 0 if is_pilot else 1
    sb["episode_role"] = "pilot" if is_pilot else "episode"
    sb["asset_version"] = 1
    _write_json(wdir / "storyboard.json", sb)

    return get_series_detail(sid) or {"series_id": sid, "series": sd}


def _copy_series_assets_into_work(sdir: Path, sd: dict[str, Any], wdir: Path) -> dict[str, Any]:
    """Copy shared series assets into a work directory and return work-relative asset lists."""
    style_anchor = dict(sd.get("style_anchor") or {})
    if style_anchor.get("image_path"):
        src = sdir / style_anchor["image_path"]
        dst_rel = f"style/anchor{src.suffix or '.jpg'}"
        if _copy_if_exists(src, wdir / dst_rel):
            style_anchor["image_path"] = dst_rel
    cast_lineup_rel = ""
    if sd.get("cast_lineup_path"):
        src = sdir / sd["cast_lineup_path"]
        dst_rel = f"cast/lineup{src.suffix or '.jpg'}"
        if _copy_if_exists(src, wdir / dst_rel):
            cast_lineup_rel = dst_rel

    work_cast: list[dict[str, Any]] = []
    for c in sd.get("cast", []) or []:
        cid = c["id"]
        nc = dict(c)
        nc["series_asset_ref"] = cid
        if c.get("image_path"):
            src = sdir / c["image_path"]
            dst_rel = f"cast/{cid}{src.suffix or '.jpg'}"
            if _copy_if_exists(src, wdir / dst_rel):
                nc["image_path"] = dst_rel
                nc["image_provider"] = "local_file"
        if c.get("sheet_path"):
            src = sdir / c["sheet_path"]
            dst_rel = f"cast/{cid}_sheet{src.suffix or '.jpg'}"
            if _copy_if_exists(src, wdir / dst_rel):
                nc["sheet_path"] = dst_rel
        if c.get("voice_path"):
            src = sdir / c["voice_path"]
            dst_rel = f"cast/{cid}_voice{src.suffix or '.wav'}"
            if _copy_if_exists(src, wdir / dst_rel):
                nc["voice_path"] = dst_rel
                nc["voice_provider"] = "local_file"
        if c.get("variations"):
            nvars = []
            for v in c["variations"]:
                nv = dict(v)
                if v.get("image_path"):
                    src = sdir / v["image_path"]
                    dst_rel = f"cast/{cid}_var_{v.get('id', 'v1')}{src.suffix or '.jpg'}"
                    if _copy_if_exists(src, wdir / dst_rel):
                        nv["image_path"] = dst_rel
                nvars.append(nv)
            nc["variations"] = nvars
        work_cast.append(nc)

    work_scenes: list[dict[str, Any]] = []
    for sc in sd.get("scenes", []) or []:
        nsc = dict(sc)
        nsc["series_asset_ref"] = sc["id"]
        if sc.get("image_path"):
            src = sdir / sc["image_path"]
            dst_rel = f"scenes/{sc['id']}{src.suffix or '.jpg'}"
            if _copy_if_exists(src, wdir / dst_rel):
                nsc["image_path"] = dst_rel
        work_scenes.append(nsc)

    work_props: list[dict[str, Any]] = []
    for pr in sd.get("props", []) or []:
        npr = dict(pr)
        npr["series_asset_ref"] = pr["id"]
        if pr.get("image_path"):
            src = sdir / pr["image_path"]
            dst_rel = f"props/{pr['id']}{src.suffix or '.jpg'}"
            if _copy_if_exists(src, wdir / dst_rel):
                npr["image_path"] = dst_rel
        work_props.append(npr)

    return {
        "style_anchor": style_anchor,
        "cast_lineup_path": cast_lineup_rel,
        "cast": work_cast,
        "scenes": work_scenes,
        "props": work_props,
    }


def create_next_episode(
    series_id: str,
    episode_number: int | None = None,
    title: str | None = None,
    outline: str | None = None,
) -> dict[str, Any]:
    """Create a new Episode Work under works/ inheriting all shared assets from the parent Series."""
    sdir = get_series_dir(series_id)
    sd = _read_json(sdir / "series.json")
    if not isinstance(sd, dict):
        raise FileNotFoundError(f"Series not found: {series_id}")

    eps = list(sd.get("episodes") or [])
    target_ep = None
    if episode_number is not None:
        target_ep = next((e for e in eps if int(e.get("episode_number", 0)) == int(episode_number)), None)
        ep_num = int(episode_number)
    else:
        # Pick first unstarted episode slot or append next number
        target_ep = next((e for e in eps if not e.get("work_id")), None)
        ep_num = int(target_ep["episode_number"]) if target_ep else (max((int(e.get("episode_number", 0)) for e in eps), default=0) + 1)

    wid = f"{series_id}-ep{ep_num:02d}"
    wdir = get_work_dir(wid)
    if (wdir / "storyboard.json").is_file():
        wid = f"{series_id}-ep{ep_num:02d}-{int(datetime.now().timestamp()) % 1000}"
        wdir = get_work_dir(wid)
    wdir.mkdir(parents=True, exist_ok=True)

    inherited = _copy_series_assets_into_work(sdir, sd, wdir)
    ep_title = (title or (target_ep or {}).get("title") or f"{sd.get('title', series_id)} 第 {ep_num} 集").strip()
    ep_outline = (outline or (target_ep or {}).get("outline") or "").strip()

    asset_ver = int(sd.get("asset_version") or 1)
    sb: dict[str, Any] = {
        "version": "1.0",
        "work_id": wid,
        "series_id": series_id,
        "episode_number": ep_num,
        "asset_version": asset_ver,
        "title": ep_title,
        "recipe": sd.get("recipe") or "comedy-short-drama",
        "logline": ep_outline or f"{sd.get('title', series_id)} 第 {ep_num} 集剧情大纲（待导演 Agent 展开）",
        "style": inherited["style_anchor"].get("description") or "",
        "style_anchor": inherited["style_anchor"],
        "cast_lineup_path": inherited["cast_lineup_path"],
        "resolution": sd.get("resolution") or {"width": 720, "height": 1280, "fps": 24},
        "audio": sd.get("audio") or {"mode": "native_h3", "subtitles": True, "subtitle_mode": "bilingual", "subtitle_align": "whisper"},
        "render_options": {"representative_gate": True},
        "cast": inherited["cast"],
        "scenes": inherited["scenes"],
        "props": inherited["props"],
        "bgm_segments": [],
        "shots": [
            {
                "id": "shot_01",
                "title": f"第 {ep_num} 集开场镜头（待导演 Agent 展开）",
                "duration_sec": 6,
                "video_provider": "colab_h3",
                "h3_mode": "ref2va",
                "cast_refs": [c["id"] for c in inherited["cast"][:2]],
                "prompt": ep_outline or "Draft opening shot continuing from previous episode.",
                "prompt_zh": ep_outline or "承接上一集的开场镜头（待导演 Agent 细化）",
                "transition_out": "cut",
                "representative": True,
            }
        ],
    }
    _write_json(wdir / "storyboard.json", sb)

    if target_ep is not None:
        target_ep["work_id"] = wid
        if title:
            target_ep["title"] = ep_title
        if outline:
            target_ep["outline"] = ep_outline
    else:
        eps.append({
            "episode_number": ep_num,
            "title": ep_title,
            "outline": ep_outline,
            "work_id": wid,
        })
    eps.sort(key=lambda e: int(e.get("episode_number", 0)))
    sd["episodes"] = eps
    sd["updated_at"] = datetime.now(timezone.utc).isoformat()
    _write_json(sdir / "series.json", sd)

    return {
        "ok": True,
        "series_id": series_id,
        "episode_number": ep_num,
        "work_id": wid,
        "work_dir": str(wdir),
        "inherited_cast": len(inherited["cast"]),
        "inherited_scenes": len(inherited["scenes"]),
        "inherited_props": len(inherited["props"]),
    }


def sync_work_from_series(work_id: str, overwrite_local: bool = False) -> dict[str, Any]:
    """Pull latest shared assets from parent Series into an Episode Work."""
    wdir = get_work_dir(work_id)
    sb = _read_json(wdir / "storyboard.json")
    if not isinstance(sb, dict):
        raise FileNotFoundError(f"Work not found: {work_id}")
    sid = sb.get("series_id")
    if not sid:
        raise ValueError(f"Work {work_id} is not linked to a Series.")
    sdir = get_series_dir(sid)
    sd = _read_json(sdir / "series.json")
    if not isinstance(sd, dict):
        raise FileNotFoundError(f"Parent series not found: {sid}")

    inherited = _copy_series_assets_into_work(sdir, sd, wdir)
    if overwrite_local:
        sb["cast"] = inherited["cast"]
        sb["scenes"] = inherited["scenes"]
        sb["props"] = inherited["props"]
    else:
        # Merge by ID: update existing matching IDs, keep work-only local items, append new series items
        for key in ("cast", "scenes", "props"):
            cur_list = list(sb.get(key) or [])
            by_id = {item["id"]: idx for idx, item in enumerate(cur_list) if isinstance(item, dict) and item.get("id")}
            for s_item in inherited[key]:
                iid = s_item["id"]
                if iid in by_id:
                    cur_list[by_id[iid]] = {**cur_list[by_id[iid]], **s_item}
                else:
                    cur_list.append(s_item)
            sb[key] = cur_list

    if inherited["style_anchor"].get("description"):
        sb["style_anchor"] = inherited["style_anchor"]
        sb["style"] = inherited["style_anchor"]["description"]
    if inherited["cast_lineup_path"]:
        sb["cast_lineup_path"] = inherited["cast_lineup_path"]

    sb["asset_version"] = int(sd.get("asset_version") or 1)
    _write_json(wdir / "storyboard.json", sb)
    return {
        "ok": True,
        "work_id": work_id,
        "series_id": sid,
        "asset_version": sb["asset_version"],
        "cast_count": len(sb.get("cast") or []),
        "scene_count": len(sb.get("scenes") or []),
        "prop_count": len(sb.get("props") or []),
    }


def merge_series_episodes(series_id: str) -> dict[str, Any]:
    """Concatenate all completed episodes' output/final.mp4 into series/<sid>/output/full_series.mp4."""
    sdir = get_series_dir(series_id)
    sd = _read_json(sdir / "series.json")
    if not isinstance(sd, dict):
        raise FileNotFoundError(f"Series not found: {series_id}")

    clips: list[Path] = []
    ep_ids: list[str] = []
    for ep in sorted(sd.get("episodes") or [], key=lambda e: int(e.get("episode_number", 0))):
        wid = ep.get("work_id")
        if not wid:
            continue
        fp = get_work_dir(wid) / "output" / "final.mp4"
        if fp.is_file():
            clips.append(fp.resolve())
            ep_ids.append(wid)

    if not clips:
        raise FileNotFoundError("No completed episode output/final.mp4 found to merge.")

    out_dir = sdir / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = out_dir / "full_series.mp4"
    if len(clips) == 1:
        shutil.copy2(str(clips[0]), str(out_mp4))
    else:
        concat_list = out_dir / "concat_list.txt"
        lines = [f"file '{str(c).replace(chr(92), '/')}'" for c in clips]
        concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(out_mp4)],
            check=True,
            capture_output=True,
        )
    return {
        "ok": True,
        "series_id": series_id,
        "merged_episodes": ep_ids,
        "output_path": str(out_mp4),
        "output_url": f"/api/series/{series_id}/files/output/full_series.mp4",
    }


def list_global_assets() -> dict[str, Any]:
    """Aggregate all characters, scenes, and props across all Series and standalone Works."""
    characters: list[dict[str, Any]] = []
    scenes: list[dict[str, Any]] = []
    props: list[dict[str, Any]] = []

    # 1. From Series shared asset libraries
    sroot = get_series_root()
    if sroot.is_dir():
        for sub in sorted(sroot.iterdir()):
            if not sub.is_dir():
                continue
            sd = _read_json(sub / "series.json")
            if not isinstance(sd, dict):
                continue
            sid = sub.name
            stitle = sd.get("title") or sid
            for c in sd.get("cast") or []:
                characters.append({
                    **c,
                    "source_kind": "series",
                    "source_id": sid,
                    "source_title": stitle,
                    "image_url": f"/api/series/{sid}/files/{c['image_path']}" if c.get("image_path") and (sub / c["image_path"]).is_file() else "",
                    "sheet_url": f"/api/series/{sid}/files/{c['sheet_path']}" if c.get("sheet_path") and (sub / c["sheet_path"]).is_file() else "",
                    "voice_url": f"/api/series/{sid}/files/{c['voice_path']}" if c.get("voice_path") and (sub / c["voice_path"]).is_file() else "",
                })
            for sc in sd.get("scenes") or []:
                scenes.append({
                    **sc,
                    "source_kind": "series",
                    "source_id": sid,
                    "source_title": stitle,
                    "image_url": f"/api/series/{sid}/files/{sc['image_path']}" if sc.get("image_path") and (sub / sc["image_path"]).is_file() else "",
                })
            for pr in sd.get("props") or []:
                props.append({
                    **pr,
                    "source_kind": "series",
                    "source_id": sid,
                    "source_title": stitle,
                    "image_url": f"/api/series/{sid}/files/{pr['image_path']}" if pr.get("image_path") and (sub / pr["image_path"]).is_file() else "",
                })

    # 2. From standalone Works (not linked to a series, to avoid duplicates)
    wroot = get_works_root()
    if wroot.is_dir():
        for sub in sorted(wroot.iterdir()):
            if not sub.is_dir():
                continue
            sb = _read_json(sub / "storyboard.json")
            if not isinstance(sb, dict) or sb.get("series_id"):
                continue
            wid = sub.name
            wtitle = sb.get("title") or wid
            for c in sb.get("cast") or []:
                vrel = c.get("voice_path") or f"cast/{c.get('id', '')}_voice.wav"
                characters.append({
                    **c,
                    "source_kind": "work",
                    "source_id": wid,
                    "source_title": wtitle,
                    "image_url": f"/api/works/{wid}/files/{c['image_path']}" if c.get("image_path") and (sub / c["image_path"]).is_file() else "",
                    "sheet_url": f"/api/works/{wid}/files/{c['sheet_path']}" if c.get("sheet_path") and (sub / c["sheet_path"]).is_file() else "",
                    "voice_url": f"/api/works/{wid}/files/{vrel}" if (sub / vrel).is_file() else "",
                })
            for sc in sb.get("scenes") or []:
                scenes.append({
                    **sc,
                    "source_kind": "work",
                    "source_id": wid,
                    "source_title": wtitle,
                    "image_url": f"/api/works/{wid}/files/{sc['image_path']}" if sc.get("image_path") and (sub / sc["image_path"]).is_file() else "",
                })
            for pr in sb.get("props") or []:
                props.append({
                    **pr,
                    "source_kind": "work",
                    "source_id": wid,
                    "source_title": wtitle,
                    "image_url": f"/api/works/{wid}/files/{pr['image_path']}" if pr.get("image_path") and (sub / pr["image_path"]).is_file() else "",
                })

    return {"characters": characters, "scenes": scenes, "props": props}
