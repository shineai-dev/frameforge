# -*- coding: utf-8 -*-
"""FrameForge Phase 2.1 Video Remake helper: continuous 4-9s drive slicing & rea-video importer.

Hybrid strategy:
  1. Deterministic script handles exact millisecond cut points, 4-9s H3 silent drive slicing,
     audio stem wiring (stems/music.wav -> audio.mode=source_audio), and storyboard.json skeleton.
  2. Director Agent then reads rea_out/VIDEO.md + embedded `_rea_source_notes` to author the
     semantic character/style/weapon swap prompts & cast Bible.

Usage:
  python video_remake.py slice-drive --source ref.mp4 --out works/my_remake [--trim-start 0] [--trim-end 67.58] [--breakdown rea_out/breakdown.json]
  python video_remake.py import-rea  --rea-dir rea_out --work works/my_remake --work-id my-remake --title "My Remake" [--source ref.mp4] [--trim-end 67.58]
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from video_md import render_video_md, validate_storyboard


def probe_video_info(video_path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate:format=duration",
        "-of", "json",
        str(video_path),
    ]
    data = json.loads(subprocess.check_output(cmd, text=True))
    st = (data.get("streams") or [{}])[0]
    fps_raw = str(st.get("r_frame_rate", "24/1"))
    if "/" in fps_raw:
        n, d = fps_raw.split("/", 1)
        fps = int(round(float(n) / max(1.0, float(d))))
    else:
        fps = int(round(float(fps_raw)))
    return {
        "width": int(st.get("width", 1280)),
        "height": int(st.get("height", 720)),
        "fps": max(12, min(60, fps)),
        "duration": float(data.get("format", {}).get("duration", 0.0)),
    }


def extract_cut_points(breakdown_path: Path | None, trim_start: float, trim_end: float) -> list[float]:
    """Read shot boundary timestamps from rea-video breakdown.json within [trim_start, trim_end]."""
    if not breakdown_path or not breakdown_path.is_file():
        return []
    data = json.loads(breakdown_path.read_text(encoding="utf-8"))
    cuts: set[float] = set()
    for sh in data.get("shots", []):
        for key in ("start", "start_sec", "end", "end_sec"):
            val = sh.get(key)
            if isinstance(val, (int, float)) and trim_start < float(val) < trim_end:
                cuts.add(round(float(val), 3))
    return sorted(cuts)


def plan_continuous_segments(
    trim_start: float,
    trim_end: float,
    cut_points: list[float] | None = None,
    min_sec: float = 4.0,
    prefer_sec: float = 7.0,
    max_sec: float = 9.0,
) -> list[tuple[float, float]]:
    """Partition [trim_start, trim_end] into continuous 4-9s H3 sweet-spot segments snapped to natural cuts."""
    total = max(0.0, trim_end - trim_start)
    if total <= 0.1:
        return []
    if total <= max_sec:
        return [(round(trim_start, 3), round(trim_end, 3))]

    cuts = sorted(c for c in (cut_points or []) if trim_start < c < trim_end)
    segs: list[tuple[float, float]] = []
    cur = trim_start
    while trim_end - cur > max_sec:
        rem = trim_end - cur
        if rem <= max_sec:
            break
        # Avoid leaving a tiny tail < min_sec
        upper = min(cur + max_sec, trim_end - min_sec)
        lower = min(cur + min_sec, upper)
        ideal = min(cur + prefer_sec, upper)
        cands = [c for c in cuts if lower <= c <= upper]
        if cands:
            nxt = min(cands, key=lambda c: abs(c - ideal))
        else:
            nxt = ideal
        segs.append((round(cur, 3), round(nxt, 3)))
        cur = nxt
    if trim_end - cur > 0.1:
        segs.append((round(cur, 3), round(trim_end, 3)))
    return segs


def slice_drive_clips(
    source_video: Path,
    work_dir: Path,
    *,
    trim_start: float = 0.0,
    trim_end: float | None = None,
    breakdown_path: Path | None = None,
    min_sec: float = 4.0,
    prefer_sec: float = 7.0,
    max_sec: float = 9.0,
) -> dict[str, Any]:
    """Slice source video into continuous silent 24fps 4-9s drive clips + first-frame previews."""
    info = probe_video_info(source_video)
    end_s = min(info["duration"], trim_end) if trim_end is not None else info["duration"]
    start_s = max(0.0, min(trim_start, end_s))
    cuts = extract_cut_points(breakdown_path, start_s, end_s)
    spans = plan_continuous_segments(start_s, end_s, cuts, min_sec=min_sec, prefer_sec=prefer_sec, max_sec=max_sec)

    drive_dir = work_dir / "drive"
    drive_dir.mkdir(parents=True, exist_ok=True)
    segments: list[dict[str, Any]] = []

    for idx, (st, ed) in enumerate(spans, start=1):
        sid = f"shot_{idx:02d}"
        dur = round(ed - st, 3)
        clip_path = drive_dir / f"seg_{idx:02d}.mp4"
        first_path = drive_dir / f"seg_{idx:02d}_first.jpg"
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-ss", f"{st:.3f}", "-to", f"{ed:.3f}",
                "-i", str(source_video),
                "-an", "-r", "24",
                "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
                str(clip_path), "-loglevel", "error",
            ],
            check=True,
        )
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-i", str(clip_path),
                "-frames:v", "1", "-q:v", "2",
                str(first_path), "-loglevel", "error",
            ],
            check=True,
        )
        segments.append({
            "shot_id": sid,
            "seg_id": f"seg_{idx:02d}",
            "start_sec": st,
            "end_sec": ed,
            "target_duration_sec": dur,
            "h3_duration_sec": max(2, int(round(dur))),
            "drive_video": f"drive/seg_{idx:02d}.mp4",
            "first_frame": f"drive/seg_{idx:02d}_first.jpg",
        })

    manifest = {
        "source_video": str(source_video.resolve()),
        "width": info["width"],
        "height": info["height"],
        "fps": 24,
        "trim_start_sec": round(start_s, 3),
        "trim_end_sec": round(end_s, 3),
        "segments": segments,
    }
    (drive_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Sliced {len(segments)} drive clip(s) into {drive_dir} ({start_s:.2f}s–{end_s:.2f}s)")
    return manifest


def import_rea_to_storyboard(
    rea_dir: Path,
    work_dir: Path,
    *,
    work_id: str,
    title: str,
    source_video: Path | None = None,
    trim_start: float = 0.0,
    trim_end: float | None = None,
    min_sec: float = 4.0,
    prefer_sec: float = 7.0,
    max_sec: float = 9.0,
) -> Path:
    """Deterministically compile rea-video outputs + 4-9s drive clips into a FrameForge storyboard.json skeleton."""
    work_dir.mkdir(parents=True, exist_ok=True)
    breakdown_path = rea_dir / "breakdown.json"
    breakdown = json.loads(breakdown_path.read_text(encoding="utf-8")) if breakdown_path.is_file() else {}

    src_vid = source_video
    if src_vid is None and breakdown.get("video"):
        cand = Path(breakdown["video"])
        if cand.is_file():
            src_vid = cand
    if src_vid is None or not src_vid.is_file():
        raise FileNotFoundError("Reference source video not found; pass --source <path/to/source.mp4>.")

    # Copy source video & music stem into work_dir for self-contained execution
    local_source = work_dir / "source.mp4"
    if src_vid.resolve() != local_source.resolve():
        shutil.copy2(str(src_vid), str(local_source))

    manifest = slice_drive_clips(
        local_source,
        work_dir,
        trim_start=trim_start,
        trim_end=trim_end,
        breakdown_path=breakdown_path if breakdown_path.is_file() else None,
        min_sec=min_sec,
        prefer_sec=prefer_sec,
        max_sec=max_sec,
    )

    music_stem = rea_dir / "stems" / "music.wav"
    audio_mode = "source_audio" if music_stem.is_file() else "native_h3"
    source_audio_rel = ""
    if music_stem.is_file():
        bgm_dir = work_dir / "bgm"
        bgm_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(music_stem), str(bgm_dir / "source_music.wav"))
        source_audio_rel = "bgm/source_music.wav"

    # Group rea-video shot notes into each 4-9s segment so the Director Agent has rich semantic context
    rea_shots = breakdown.get("shots", [])
    shots_out: list[dict[str, Any]] = []
    for idx, seg in enumerate(manifest["segments"]):
        st, ed = seg["start_sec"], seg["end_sec"]
        covered = [
            sh for sh in rea_shots
            if float(sh.get("end", sh.get("end_sec", 0.0))) > st + 0.05
            and float(sh.get("start", sh.get("start_sec", 0.0))) < ed - 0.05
        ]
        notes = [
            f"[{sh.get('id', sh.get('index', '?'))} {sh.get('start', '')}-{sh.get('end', '')}s] "
            f"{sh.get('summary') or sh.get('description') or sh.get('made_by') or ''}".strip()
            for sh in covered
        ]
        shots_out.append({
            "id": seg["shot_id"],
            "title": f"重制段 {idx + 1} ({st:.2f}s–{ed:.2f}s)",
            "duration_sec": seg["h3_duration_sec"],
            "target_duration_sec": seg["target_duration_sec"],
            "video_provider": "colab_h3",
            "h3_mode": "video_drive",
            "image_provider": "none",
            "drive_video": seg["drive_video"],
            "cast_refs": [],
            "representative": idx == 0,
            "camera": "Fully preserved from <Video 1> driving reference clip.",
            "continuity": "Replace original subjects with new cast Bible while keeping exact motion, cuts, and impact frames.",
            "prompt": (
                "subject_definitions:\n"
                "<Video 1>: Driving reference video segment.\n\n"
                "summary:\n"
                "[reference generation + motion transfer] Recreate the exact camera motion, timing, cuts, and impact frames of <Video 1> "
                "with the new cast and visual style. Remove all original UI overlays and watermarks.\n\n"
                "detailed_description:\n"
                + (" | ".join(notes) if notes else "Follow exact action trajectory and timing of <Video 1>.")
                + "\n\noverall_soundscape: Punchy battle/action sound effects matching <Video 1>.\n"
                "non_diegetic_music: N/A"
            ),
            "transition_out": "cut",
            "megapixels": 0.4,
            "seed": -1,
        })

    sb = {
        "version": "1.0",
        "work_id": work_id,
        "title": title,
        "recipe": "video-drive-remake",
        "logline": f"基于 {src_vid.name} 的 rea-video 高保真视频锁动作重制（共 {len(shots_out)} 段 4–9s 驱动切片）。",
        "style": "Fill in target visual style (e.g. crisp 2D Japanese sakuga battle anime, full-bleed, no UI overlays).",
        "resolution": {
            "width": manifest["width"],
            "height": manifest["height"],
            "fps": 24,
        },
        "rhythm": {
            "pacing": "Locked to reference video cuts & rhythm via video_drive + setpts alignment",
            "shot_length_curve": " - ".join(f"{s['target_duration_sec']}s" for s in shots_out),
            "notes": f"Imported from rea-video ({len(rea_shots)} raw shots aggregated into {len(shots_out)} H3 drive segments).",
        },
        "remake": {
            "mode": "rea_high_fidelity",
            "source_video": "source.mp4",
            "rea_dir": str(rea_dir),
            "trim_start_sec": manifest["trim_start_sec"],
            "trim_end_sec": manifest["trim_end_sec"],
        },
        "audio": {
            "mode": audio_mode,
            "source_file": source_audio_rel,
            "source_sfx_volume": 0.35,
            "subtitles": False,
            "subtitle_mode": "none",
            "subtitle_align": "script",
        },
        "cast": [],
        "bgm_segments": [],
        "shots": shots_out,
    }
    errs = validate_storyboard(sb)
    if errs:
        raise ValueError("Generated storyboard invalid: " + "; ".join(errs))

    sb_path = work_dir / "storyboard.json"
    sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (work_dir / "VIDEO.md").write_text(render_video_md(sb), encoding="utf-8")
    print(f"[OK] Imported rea-video -> {sb_path} ({len(shots_out)} video_drive shots, audio.mode={audio_mode})")
    return sb_path


def _resolve_work_path(work_dir: Path, rel_or_abs: str | None) -> Path | None:
    if not rel_or_abs:
        return None
    p = Path(rel_or_abs)
    return p if p.is_absolute() else (work_dir / p)


def slice_audio_guides(
    work_dir: Path,
    audio_path: Path | None = None,
    force_all: bool = False,
) -> dict[str, Any]:
    """Slice full song / vocal stem into per-shot 24kHz WAV audio guides for H3 lip-sync & beat-sync.

    Writes `shots/<sid>/audio_guide.wav` and updates `shots[].audio_guide` in storyboard.json.
    """
    sb_path = work_dir / "storyboard.json"
    if not sb_path.is_file():
        raise FileNotFoundError(f"storyboard.json not found in {work_dir}")
    sb = json.loads(sb_path.read_text(encoding="utf-8"))

    audio_cfg = sb.get("audio") or {}
    default_audio = audio_path if audio_path else _resolve_work_path(work_dir, audio_cfg.get("source_file"))
    if default_audio and not default_audio.is_file():
        default_audio = None

    vocals_candidates = [
        work_dir / "stems" / "vocals.wav",
        work_dir / "audio" / "vocals.wav",
    ]
    vocals_audio = next((p for p in vocals_candidates if p.is_file()), None)

    sliced: list[dict[str, Any]] = []
    skipped: list[str] = []
    cursor = 0.0

    for shot in sb.get("shots", []):
        sid = shot["id"]
        dur = float(shot.get("target_duration_sec") or shot.get("duration_sec", 5.0))
        start_sec = round(cursor, 3)
        end_sec = round(cursor + dur, 3)
        cursor = end_sec

        mode = shot.get("audio_guide_mode") or "none"
        if mode == "none" and not force_all:
            skipped.append(sid)
            continue

        if mode == "local_file" and not force_all:
            local_p = _resolve_work_path(work_dir, shot.get("audio_guide"))
            if local_p and local_p.is_file():
                sliced.append({"shot_id": sid, "mode": "local_file", "path": shot.get("audio_guide"), "start_sec": start_sec, "end_sec": end_sec})
            else:
                skipped.append(sid)
            continue

        if mode == "slice_vocals" and vocals_audio:
            src = vocals_audio
            used_mode = "slice_vocals"
        elif default_audio:
            src = default_audio
            used_mode = "slice_source_audio" if mode in ("none", "slice_source_audio") else mode
        elif vocals_audio:
            src = vocals_audio
            used_mode = "slice_vocals"
        else:
            raise FileNotFoundError(
                "No source audio found. Set audio.source_file in storyboard.json, place stems/vocals.wav, or pass --audio."
            )

        out_wav = work_dir / "shots" / sid / "audio_guide.wav"
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-ss", f"{start_sec:.3f}",
                "-t", f"{dur:.3f}",
                "-i", str(src),
                "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le",
                str(out_wav),
            ],
            check=True,
            capture_output=True,
        )
        rel_out = f"shots/{sid}/audio_guide.wav"
        shot["audio_guide"] = rel_out
        if force_all and (shot.get("audio_guide_mode") in (None, "", "none")):
            shot["audio_guide_mode"] = used_mode
        sliced.append({
            "shot_id": sid,
            "mode": shot.get("audio_guide_mode", used_mode),
            "source": src.name,
            "path": rel_out,
            "start_sec": start_sec,
            "end_sec": end_sec,
            "duration_sec": round(dur, 3),
        })

    sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Sliced {len(sliced)} audio_guide clips (skipped {len(skipped)}) -> {work_dir}")
    return {
        "ok": True,
        "sliced": sliced,
        "skipped": skipped,
        "source_audio": str(default_audio) if default_audio else "",
        "vocals_audio": str(vocals_audio) if vocals_audio else "",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="FrameForge video remake slicer & rea-video importer")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_sl = sub.add_parser("slice-drive", help="Slice source video into 4-9s silent H3 driving clips")
    p_sl.add_argument("--source", required=True)
    p_sl.add_argument("--out", required=True, help="Target works/<work_id> directory")
    p_sl.add_argument("--trim-start", type=float, default=0.0)
    p_sl.add_argument("--trim-end", type=float, default=None)
    p_sl.add_argument("--breakdown", default=None, help="Optional rea_out/breakdown.json")
    p_sl.add_argument("--min-sec", type=float, default=4.0)
    p_sl.add_argument("--prefer-sec", type=float, default=7.0)
    p_sl.add_argument("--max-sec", type=float, default=9.0)

    p_imp = sub.add_parser("import-rea", help="Import rea-video output into FrameForge storyboard.json")
    p_imp.add_argument("--rea-dir", required=True)
    p_imp.add_argument("--work", required=True)
    p_imp.add_argument("--work-id", required=True)
    p_imp.add_argument("--title", required=True)
    p_imp.add_argument("--source", default=None)
    p_imp.add_argument("--trim-start", type=float, default=0.0)
    p_imp.add_argument("--trim-end", type=float, default=None)
    p_imp.add_argument("--min-sec", type=float, default=4.0)
    p_imp.add_argument("--prefer-sec", type=float, default=7.0)
    p_imp.add_argument("--max-sec", type=float, default=9.0)

    p_ag = sub.add_parser("slice-audio-guides", help="Slice song/vocals into per-shot 24kHz WAV audio guides for H3 lip-sync")
    p_ag.add_argument("--work", required=True, help="Target works/<work_id> directory")
    p_ag.add_argument("--audio", default=None, help="Optional override audio file path")
    p_ag.add_argument("--all", action="store_true", help="Slice for all shots even if audio_guide_mode is none")

    args = ap.parse_args()
    if args.cmd == "slice-drive":
        slice_drive_clips(
            Path(args.source),
            Path(args.out),
            trim_start=args.trim_start,
            trim_end=args.trim_end,
            breakdown_path=Path(args.breakdown) if args.breakdown else None,
            min_sec=args.min_sec,
            prefer_sec=args.prefer_sec,
            max_sec=args.max_sec,
        )
        return 0
    if args.cmd == "import-rea":
        import_rea_to_storyboard(
            Path(args.rea_dir),
            Path(args.work),
            work_id=args.work_id,
            title=args.title,
            source_video=Path(args.source) if args.source else None,
            trim_start=args.trim_start,
            trim_end=args.trim_end,
            min_sec=args.min_sec,
            prefer_sec=args.prefer_sec,
            max_sec=args.max_sec,
        )
        return 0
    if args.cmd == "slice-audio-guides":
        slice_audio_guides(
            Path(args.work),
            audio_path=Path(args.audio) if args.audio else None,
            force_all=bool(args.all),
        )
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
