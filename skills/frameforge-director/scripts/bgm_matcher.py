# -*- coding: utf-8 -*-
"""Segmented BGM matcher for FrameForge (local catalog + explicit file + AI ACE-Step stub)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CATALOG = ROOT / "assets" / "bgm" / "catalog.json"


def load_catalog(catalog_path: Path = DEFAULT_CATALOG) -> list[dict[str, Any]]:
    if not catalog_path.is_file():
        return []
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    return list(data.get("tracks", []))


def score_track(track: dict[str, Any], desired_moods: list[str], description: str = "") -> float:
    t_moods = {m.lower() for m in track.get("mood", [])}
    d_moods = {m.lower() for m in desired_moods}
    overlap = len(t_moods & d_moods)
    score = overlap * 3.0
    desc_low = (description or "").lower()
    for tag in t_moods:
        if tag and tag in desc_low:
            score += 1.0
    return score


def resolve_bgm_segments(
    storyboard: dict[str, Any],
    work_dir: Path,
    catalog_path: Path = DEFAULT_CATALOG,
) -> list[dict[str, Any]]:
    """Resolve each bgm_segment to an existing local audio file when available."""
    tracks = load_catalog(catalog_path)
    bgm_root = catalog_path.parent
    resolved: list[dict[str, Any]] = []
    last_track_path: str | None = None

    for seg in storyboard.get("bgm_segments", []):
        item = dict(seg)
        provider = seg.get("provider", "local_catalog")
        explicit = seg.get("source", "")
        chosen: Path | None = None

        if explicit:
            p = Path(explicit)
            cand = p if p.is_absolute() else (work_dir / p)
            if cand.is_file():
                chosen = cand
            elif (bgm_root / explicit).is_file():
                chosen = bgm_root / explicit

        # Auto-discover Phase -1 cloud-generated (colab_acestep) or local MCP/Skill-generated (agent_audio) BGM
        if chosen is None and provider in ("colab_acestep", "agent_audio"):
            seg_id = seg.get("id", "")
            for ext in (".wav", ".mp3", ".flac", ".m4a", ".ogg"):
                cand = work_dir / "bgm" / f"{seg_id}{ext}"
                if cand.is_file():
                    chosen = cand
                    break

        if chosen is None and provider == "local_catalog" and tracks:
            ranked = sorted(
                tracks,
                key=lambda t: (
                    score_track(t, seg.get("mood", []), seg.get("description", "")),
                    str(t.get("file", "")) != (last_track_path or ""),
                ),
                reverse=True,
            )
            for cand_track in ranked:
                fpath = bgm_root / cand_track["file"]
                if fpath.is_file():
                    chosen = fpath
                    last_track_path = str(cand_track["file"])
                    break

        item["resolved_path"] = str(chosen) if chosen else ""
        item["status"] = (
            "ready"
            if chosen
            else ("pending_ai_generation" if provider in ("colab_acestep", "agent_audio") else "missing_track")
        )
        resolved.append(item)

    return resolved
