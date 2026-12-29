#!/usr/bin/env python3
"""Community Template Sources, Commit-Tracked Incremental Sync & Reference-Only Favorites.

Backed by SQLite (`data/frameforge.db`) with three clean tables:
- `template_sources`: tracks builtin + external GitHub repos (`bsai`, `beatapi`),
  their local paths, synced git commit SHAs, item counts, and sync timestamps.
- `community_templates`: indexed metadata + prompts + preview/video URLs for external repos.
- `template_favorites`: reference-only `(source_id, template_id)` bookmarks; MCP
  `studio_list_templates` only exposes builtin/user templates + favorited community templates
  by default so 1,300+ uncurated prompts never flood agent context.
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storage import get_db_path

REPO_ROOT = Path(__file__).resolve().parents[2]
PROJECTS_ROOT = REPO_ROOT.parent

DEFAULT_SOURCES: list[dict[str, str]] = [
    {
        "source_id": "builtin",
        "name": "FrameForge 自带模板库",
        "description": "系统内置节点工作流、生图风格、单镜拍法、画质预设与用户自定义模板（默认全部对 MCP 可用）。",
        "repo_url": "local://frameforge",
        "local_path": str(REPO_ROOT),
    },
    {
        "source_id": "bsai",
        "name": "BSAI-MiniMAX-H3-Prompt",
        "description": "750+ 中英双语标准三段式 H3 模板（36 分类：官方特效、模式锁定武打、转场、变装、PV）+ WebP 预览图。",
        "repo_url": "https://github.com/xm6018924/BSAI-MiniMAX-H3-Prompt",
        "local_path": str(PROJECTS_ROOT / "BSAI-MiniMAX-H3-Prompt"),
    },
    {
        "source_id": "beatapi",
        "name": "awesome-minimax-h3-prompts",
        "description": "550+ 全网实测原帖核验 H3 提示词（电影动作、武侠、3D 皮克斯、动漫、广告）+ 可播 WebM 成品视频。",
        "repo_url": "https://github.com/BeatAPI/awesome-minimax-h3-prompts",
        "local_path": str(PROJECTS_ROOT / "awesome-minimax-h3-prompts"),
    },
]

BSAI_CATEGORY_LABELS: dict[str, str] = {
    "vfx_official": "官方特效大片",
    "combat": "高速武打格斗",
    "shaolin_kungfu": "少林功夫招式",
    "shaw_brothers_style": "邵氏武侠风",
    "cinematic": "电影叙事运镜",
    "cinematic_prompts": "电影分镜精选",
    "cinematic_color_grading": "电影调色影调",
    "vfx_multiview": "VFX 多视角特效",
    "pv": "PV 宣传片",
    "wardrobe_change": "丝滑变装",
    "wardrobe_transition": "变装转场",
    "character_transform": "角色变形变身",
    "cross_dimension": "破次元交互",
    "expression": "人物表情表演",
    "style_transfer": "风格迁移",
    "ref2va": "Ref2VA 全参考",
    "i2va": "I2VA 首帧驱动",
    "fl2va": "FL2VA 首尾帧",
    "t2va": "T2VA 纯文生",
    "storyboard": "多镜分镜",
    "music": "音乐 MV",
    "festival_greeting_video": "节日贺卡视频",
    "web_inspiration": "全网灵感精选",
    "material_morph": "材质变形",
    "growth": "生长演化",
    "timelapse": "延时摄影",
    "mg_intro": "MG 动效片头",
    "xray_scan": "透视扫描",
    "transition_classic": "经典转场",
    "transition_film": "胶片转场",
    "transition_glitch": "故障风转场",
    "transition_light": "光效转场",
    "transition_mg": "MG 几何转场",
    "transition_nature": "自然元素转场",
    "transition_particle": "粒子转场",
    "transition_shape": "遮罩形状转场",
}


def _open_db(cfg: dict[str, Any] | None = None) -> sqlite3.Connection:
    db_path = get_db_path(cfg)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS template_sources (
            source_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            repo_url TEXT DEFAULT '',
            local_path TEXT DEFAULT '',
            last_commit TEXT DEFAULT '',
            last_commit_short TEXT DEFAULT '',
            last_commit_msg TEXT DEFAULT '',
            last_synced_at TEXT DEFAULT '',
            total_count INTEGER DEFAULT 0,
            status TEXT DEFAULT 'pending',
            last_error TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS community_templates (
            source_id TEXT NOT NULL,
            template_id TEXT NOT NULL,
            name TEXT NOT NULL,
            name_en TEXT DEFAULT '',
            category TEXT DEFAULT '',
            category_label TEXT DEFAULT '',
            mode TEXT DEFAULT '',
            duration TEXT DEFAULT '',
            aspect_ratio TEXT DEFAULT '',
            description_zh TEXT DEFAULT '',
            description_en TEXT DEFAULT '',
            prompt TEXT DEFAULT '',
            prompt_zh TEXT DEFAULT '',
            preview_url TEXT DEFAULT '',
            video_url TEXT DEFAULT '',
            recommended_workflow_id TEXT DEFAULT 'h3_standard_ref2va',
            tags_json TEXT DEFAULT '[]',
            source_url TEXT DEFAULT '',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (source_id, template_id)
        );
        CREATE TABLE IF NOT EXISTS template_favorites (
            source_id TEXT NOT NULL,
            template_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (source_id, template_id)
        );
        CREATE INDEX IF NOT EXISTS idx_ct_source_cat ON community_templates (source_id, category);
        CREATE INDEX IF NOT EXISTS idx_tf_source ON template_favorites (source_id);
        """
    )
    for src in DEFAULT_SOURCES:
        conn.execute(
            """
            INSERT OR IGNORE INTO template_sources (source_id, name, description, repo_url, local_path, status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                src["source_id"],
                src["name"],
                src["description"],
                src["repo_url"],
                src["local_path"],
                "builtin" if src["source_id"] == "builtin" else "not_synced",
            ),
        )
    conn.commit()
    return conn


def _git_info(repo_dir: Path) -> tuple[str, str, str]:
    """Read current git HEAD commit SHA cleanly in pure Python (never hangs in detached Windows daemons)."""
    if not repo_dir.is_dir():
        return "", "", ""
    git_dir = repo_dir / ".git"
    head_file = git_dir / "HEAD"
    if not head_file.is_file():
        return "", "", ""
    try:
        head_txt = head_file.read_text(encoding="utf-8", errors="ignore").strip()
        sha = ""
        if head_txt.startswith("ref:"):
            ref_rel = head_txt.split(":", 1)[1].strip()
            ref_file = git_dir / ref_rel
            if ref_file.is_file():
                sha = ref_file.read_text(encoding="utf-8", errors="ignore").strip()
            else:
                packed = git_dir / "packed-refs"
                if packed.is_file():
                    for ln in packed.read_text(encoding="utf-8", errors="ignore").splitlines():
                        if ln and not ln.startswith("#") and ln.endswith(ref_rel):
                            sha = ln.split()[0].strip()
                            break
        else:
            sha = head_txt
        msg = ""
        log_head = git_dir / "logs" / "HEAD"
        if log_head.is_file():
            lines = [ln for ln in log_head.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
            if lines:
                last_ln = lines[-1]
                msg = last_ln.split("\t", 1)[1].strip() if "\t" in last_ln else ""
        return sha, sha[:8], msg
    except Exception:
        return "", "", ""


def _recommend_workflow(mode: str, category: str) -> str:
    m = (mode or "").lower()
    c = (category or "").lower()
    if "fl2v" in m or "first" in m and "last" in m:
        return "h3_fl2va_morph_transition"
    if any(k in c for k in ("combat", "kungfu", "shaw_brothers", "action", "wuxia")):
        return "h3_official_turbo8_hd"
    if "anime" in c:
        return "h3_lora_anime_sakuga"
    return "h3_standard_ref2va"


def _parse_bsai_repo(repo_dir: Path) -> list[dict[str, Any]]:
    tpl_dir = repo_dir / "web" / "templates"
    if not tpl_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for jf in sorted(tpl_dir.glob("*.json")):
        cat_id = jf.stem
        cat_label = BSAI_CATEGORY_LABELS.get(cat_id, cat_id)
        try:
            raw = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            continue
        subs = raw.get("subcategories") if isinstance(raw, dict) else []
        for sub in (subs or []):
            for t in (sub.get("templates") or []):
                tid = str(t.get("id") or "").strip()
                if not tid or tid in seen:
                    continue
                seen.add(tid)
                preview_file = str(t.get("preview") or "").strip()
                preview_url = f"/api/community-media/bsai/{preview_file}" if preview_file else ""
                mode = str(t.get("generation_mode") or "Ref2VA").strip()
                dur = str(t.get("duration") or "")
                if dur and dur.isdigit():
                    dur = f"{dur}s"
                tags = list(t.get("tags") or []) + list(t.get("tags_en") or [])
                out.append({
                    "template_id": tid,
                    "name": str(t.get("name") or tid).strip(),
                    "name_en": str(t.get("name_en") or "").strip(),
                    "category": cat_id,
                    "category_label": cat_label,
                    "mode": mode,
                    "duration": dur,
                    "aspect_ratio": "16:9",
                    "description_zh": str(t.get("description_zh") or t.get("description") or "").strip(),
                    "description_en": str(t.get("description_en") or "").strip(),
                    "prompt": str(t.get("prompt") or "").strip(),
                    "prompt_zh": str(t.get("prompt_zh") or "").strip(),
                    "preview_url": preview_url,
                    "video_url": "",
                    "recommended_workflow_id": _recommend_workflow(mode, cat_id),
                    "tags": tags[:12],
                    "source_url": "https://github.com/xm6018924/BSAI-MiniMAX-H3-Prompt",
                })
    return out


def _parse_beatapi_repo(repo_dir: Path) -> list[dict[str, Any]]:
    pdir = repo_dir / "prompts"
    if not pdir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for jf in sorted(pdir.glob("*.json")):
        try:
            t = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            continue
        tid = str(t.get("slug") or jf.stem).strip()
        if not tid:
            continue
        title = t.get("title") if isinstance(t.get("title"), dict) else {}
        desc = t.get("description") if isinstance(t.get("description"), dict) else {}
        cat = str(t.get("category") or "general").strip()
        mode = str(t.get("mode") or "text-to-video").strip()
        src_obj = t.get("source") if isinstance(t.get("source"), dict) else {}
        tags = list(t.get("ingredients") or [])
        out.append({
            "template_id": tid,
            "name": str(title.get("zh") or title.get("en") or tid).strip(),
            "name_en": str(title.get("en") or "").strip(),
            "category": cat,
            "category_label": cat,
            "mode": mode,
            "duration": str(t.get("duration") or "").strip(),
            "aspect_ratio": str(t.get("aspectRatio") or "16:9").strip(),
            "description_zh": str(desc.get("zh") or "").strip(),
            "description_en": str(desc.get("en") or "").strip(),
            "prompt": str(t.get("prompt") or "").strip(),
            "prompt_zh": "",
            "preview_url": str(t.get("thumbnail") or "").strip(),
            "video_url": str(t.get("video") or "").strip(),
            "recommended_workflow_id": _recommend_workflow(mode, cat),
            "tags": tags[:12],
            "source_url": str(src_obj.get("url") or "https://github.com/BeatAPI/awesome-minimax-h3-prompts").strip(),
        })
    return out


def list_template_sources(cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    conn = _open_db(cfg)
    try:
        rows = conn.execute("SELECT * FROM template_sources ORDER BY CASE source_id WHEN 'builtin' THEN 0 WHEN 'bsai' THEN 1 WHEN 'beatapi' THEN 2 ELSE 9 END").fetchall()
        fav_counts = {
            r["source_id"]: r["cnt"]
            for r in conn.execute("SELECT source_id, COUNT(*) AS cnt FROM template_favorites GROUP BY source_id").fetchall()
        }
        out = []
        for r in rows:
            d = dict(r)
            d["favorite_count"] = int(fav_counts.get(d["source_id"], 0))
            local_p = Path(d["local_path"]) if d.get("local_path") else None
            d["local_exists"] = bool(local_p and local_p.is_dir())
            if d["source_id"] != "builtin" and local_p and local_p.is_dir():
                head_sha, head_short, _ = _git_info(local_p)
                d["head_commit"] = head_sha
                d["head_commit_short"] = head_short
                d["has_new_commit"] = bool(head_sha and head_sha != d.get("last_commit"))
            else:
                d["head_commit"] = d.get("last_commit", "")
                d["head_commit_short"] = d.get("last_commit_short", "")
                d["has_new_commit"] = False
            out.append(d)
        return out
    finally:
        conn.close()


def sync_template_source(
    source_id: str,
    *,
    git_pull: bool = False,
    force: bool = False,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Incrementally sync an external template repository into SQLite without touching favorites."""
    sid = str(source_id or "").strip().lower()
    if sid == "builtin":
        return {"ok": True, "source_id": "builtin", "skipped": True, "reason": "builtin_always_live"}

    conn = _open_db(cfg)
    try:
        row = conn.execute("SELECT * FROM template_sources WHERE source_id = ?", (sid,)).fetchone()
        if not row:
            raise ValueError(f"Unknown template source: {sid}")
        repo_dir = Path(row["local_path"])
        if not repo_dir.is_dir():
            conn.execute(
                "UPDATE template_sources SET status = 'missing', last_error = ? WHERE source_id = ?",
                (f"本地目录不存在: {repo_dir}", sid),
            )
            conn.commit()
            raise FileNotFoundError(f"本地仓库目录不存在: {repo_dir}")

        pull_note = ""
        if git_pull:
            try:
                p = subprocess.run(
                    ["git", "-C", str(repo_dir), "pull", "--ff-only"],
                    capture_output=True, text=True, timeout=60,
                )
                pull_note = (p.stdout or p.stderr or "").strip()[:300]
            except Exception as exc:
                pull_note = f"git pull skipped: {exc}"

        sha, short_sha, commit_msg = _git_info(repo_dir)
        existing_cnt = int(conn.execute("SELECT COUNT(*) FROM community_templates WHERE source_id = ?", (sid,)).fetchone()[0])
        if not force and sha and sha == (row["last_commit"] or "") and existing_cnt > 0:
            return {
                "ok": True,
                "source_id": sid,
                "skipped": True,
                "reason": "commit_unchanged",
                "last_commit": sha,
                "last_commit_short": short_sha,
                "total_count": existing_cnt,
                "pull_note": pull_note,
            }

        if sid == "bsai":
            parsed = _parse_bsai_repo(repo_dir)
        elif sid == "beatapi":
            parsed = _parse_beatapi_repo(repo_dir)
        else:
            parsed = []

        now = datetime.now(timezone.utc).isoformat()
        existing_ids = {
            r[0] for r in conn.execute("SELECT template_id FROM community_templates WHERE source_id = ?", (sid,)).fetchall()
        }
        new_ids: set[str] = set()
        added = 0
        updated = 0
        for item in parsed:
            tid = item["template_id"]
            new_ids.add(tid)
            if tid in existing_ids:
                updated += 1
            else:
                added += 1
            conn.execute(
                """
                INSERT INTO community_templates (
                    source_id, template_id, name, name_en, category, category_label, mode,
                    duration, aspect_ratio, description_zh, description_en, prompt, prompt_zh,
                    preview_url, video_url, recommended_workflow_id, tags_json, source_url, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_id, template_id) DO UPDATE SET
                    name = excluded.name,
                    name_en = excluded.name_en,
                    category = excluded.category,
                    category_label = excluded.category_label,
                    mode = excluded.mode,
                    duration = excluded.duration,
                    aspect_ratio = excluded.aspect_ratio,
                    description_zh = excluded.description_zh,
                    description_en = excluded.description_en,
                    prompt = excluded.prompt,
                    prompt_zh = excluded.prompt_zh,
                    preview_url = excluded.preview_url,
                    video_url = excluded.video_url,
                    recommended_workflow_id = excluded.recommended_workflow_id,
                    tags_json = excluded.tags_json,
                    source_url = excluded.source_url,
                    updated_at = excluded.updated_at
                """,
                (
                    sid, tid, item["name"], item["name_en"], item["category"], item["category_label"],
                    item["mode"], item["duration"], item["aspect_ratio"], item["description_zh"],
                    item["description_en"], item["prompt"], item["prompt_zh"], item["preview_url"],
                    item["video_url"], item["recommended_workflow_id"],
                    json.dumps(item["tags"], ensure_ascii=False), item["source_url"], now,
                ),
            )
        removed_ids = existing_ids - new_ids
        for rid in removed_ids:
            conn.execute("DELETE FROM community_templates WHERE source_id = ? AND template_id = ?", (sid, rid))

        conn.execute(
            """
            UPDATE template_sources
               SET last_commit = ?, last_commit_short = ?, last_commit_msg = ?,
                   last_synced_at = ?, total_count = ?, status = 'synced', last_error = ''
             WHERE source_id = ?
            """,
            (sha, short_sha, commit_msg, now, len(parsed), sid),
        )
        conn.commit()
        return {
            "ok": True,
            "source_id": sid,
            "skipped": False,
            "last_commit": sha,
            "last_commit_short": short_sha,
            "last_commit_msg": commit_msg,
            "total_count": len(parsed),
            "added": added,
            "updated": updated,
            "removed": len(removed_ids),
            "pull_note": pull_note,
        }
    finally:
        conn.close()


def _row_to_item(r: sqlite3.Row) -> dict[str, Any]:
    try:
        tags = json.loads(r["tags_json"] or "[]")
    except Exception:
        tags = []
    return {
        "source_id": r["source_id"],
        "template_id": r["template_id"],
        "id": f"{r['source_id']}:{r['template_id']}",
        "name": r["name"],
        "name_en": r["name_en"] or "",
        "category": r["category"] or "",
        "category_label": r["category_label"] or r["category"] or "",
        "mode": r["mode"] or "",
        "duration": r["duration"] or "",
        "aspect_ratio": r["aspect_ratio"] or "",
        "description_zh": r["description_zh"] or "",
        "description_en": r["description_en"] or "",
        "prompt": r["prompt"] or "",
        "prompt_zh": r["prompt_zh"] or "",
        "preview_url": r["preview_url"] or "",
        "video_url": r["video_url"] or "",
        "recommended_workflow_id": r["recommended_workflow_id"] or "h3_standard_ref2va",
        "tags": tags,
        "source_url": r["source_url"] or "",
        "is_favorite": bool(r["is_favorite"]),
        "updated_at": r["updated_at"],
    }


def list_community_templates(
    *,
    source_id: str = "",
    category: str = "",
    query: str = "",
    favorites_only: bool = False,
    page: int = 1,
    page_size: int = 24,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    conn = _open_db(cfg)
    try:
        where = ["1=1"]
        params: list[Any] = []
        if source_id and source_id != "all":
            where.append("c.source_id = ?")
            params.append(source_id)
        if category and category != "all":
            where.append("c.category = ?")
            params.append(category)
        if favorites_only:
            where.append("f.template_id IS NOT NULL")
        q = (query or "").strip().lower()
        if q:
            like = f"%{q}%"
            where.append(
                "(LOWER(c.name) LIKE ? OR LOWER(c.name_en) LIKE ? OR LOWER(c.template_id) LIKE ? "
                "OR LOWER(c.category_label) LIKE ? OR LOWER(c.description_zh) LIKE ? OR LOWER(c.tags_json) LIKE ?)"
            )
            params.extend([like, like, like, like, like, like])

        where_sql = " AND ".join(where)
        total = int(
            conn.execute(
                f"""
                SELECT COUNT(*) FROM community_templates c
                LEFT JOIN template_favorites f
                  ON f.source_id = c.source_id AND f.template_id = c.template_id
                WHERE {where_sql}
                """,
                params,
            ).fetchone()[0]
        )

        p = max(1, int(page))
        ps = max(1, min(100, int(page_size)))
        offset = (p - 1) * ps
        rows = conn.execute(
            f"""
            SELECT c.*, CASE WHEN f.template_id IS NOT NULL THEN 1 ELSE 0 END AS is_favorite
              FROM community_templates c
              LEFT JOIN template_favorites f
                ON f.source_id = c.source_id AND f.template_id = c.template_id
             WHERE {where_sql}
             ORDER BY is_favorite DESC, c.source_id ASC, c.category ASC, c.name ASC
             LIMIT ? OFFSET ?
            """,
            params + [ps, offset],
        ).fetchall()

        cat_where = "WHERE source_id = ?" if (source_id and source_id != "all") else ""
        cat_params = [source_id] if (source_id and source_id != "all") else []
        cat_rows = conn.execute(
            f"""
            SELECT category, category_label, COUNT(*) AS cnt
              FROM community_templates
              {cat_where}
             GROUP BY category, category_label
             ORDER BY cnt DESC, category ASC
            """,
            cat_params,
        ).fetchall()
        categories = [{"id": cr["category"], "label": cr["category_label"] or cr["category"], "count": cr["cnt"]} for cr in cat_rows]
        fav_total = int(conn.execute("SELECT COUNT(*) FROM template_favorites").fetchone()[0])
        items_out = [_row_to_item(r) for r in rows]
    finally:
        conn.close()

    return {
        "items": items_out,
        "total": total,
        "page": p,
        "page_size": ps,
        "categories": categories,
        "favorite_count": fav_total,
        "sources": list_template_sources(cfg),
    }


def get_community_template(source_id: str, template_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
    conn = _open_db(cfg)
    try:
        row = conn.execute(
            """
            SELECT c.*, CASE WHEN f.template_id IS NOT NULL THEN 1 ELSE 0 END AS is_favorite
              FROM community_templates c
              LEFT JOIN template_favorites f
                ON f.source_id = c.source_id AND f.template_id = c.template_id
             WHERE c.source_id = ? AND c.template_id = ?
            """,
            (source_id, template_id),
        ).fetchone()
        return _row_to_item(row) if row else None
    finally:
        conn.close()


def set_template_favorite(
    source_id: str,
    template_id: str,
    favorite: bool,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Reference-only bookmark toggle (stores only `(source_id, template_id)`)."""
    conn = _open_db(cfg)
    try:
        exists = conn.execute(
            "SELECT 1 FROM community_templates WHERE source_id = ? AND template_id = ?",
            (source_id, template_id),
        ).fetchone()
        if not exists:
            raise FileNotFoundError(f"Community template not found: {source_id}:{template_id}")
        if favorite:
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT OR IGNORE INTO template_favorites (source_id, template_id, created_at) VALUES (?, ?, ?)",
                (source_id, template_id, now),
            )
        else:
            conn.execute(
                "DELETE FROM template_favorites WHERE source_id = ? AND template_id = ?",
                (source_id, template_id),
            )
        conn.commit()
        fav_total = int(conn.execute("SELECT COUNT(*) FROM template_favorites").fetchone()[0])
        return {"ok": True, "source_id": source_id, "template_id": template_id, "is_favorite": bool(favorite), "favorite_count": fav_total}
    finally:
        conn.close()


def resolve_community_media_path(source_id: str, filename: str, cfg: dict[str, Any] | None = None) -> Path | None:
    """Resolve local preview media (e.g. BSAI web/previews/*.webp) safely."""
    safe_name = Path(filename).name
    if not safe_name or safe_name != filename:
        return None
    conn = _open_db(cfg)
    try:
        row = conn.execute("SELECT local_path FROM template_sources WHERE source_id = ?", (source_id,)).fetchone()
        if not row or not row["local_path"]:
            return None
        base = Path(row["local_path"])
        if source_id == "bsai":
            cand = base / "web" / "previews" / safe_name
            if cand.is_file():
                return cand
        return None
    finally:
        conn.close()
