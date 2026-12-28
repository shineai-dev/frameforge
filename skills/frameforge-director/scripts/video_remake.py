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


def _probe_audio_duration(audio_path: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return float(out) if out else 0.0


def _detect_beats_numpy(audio_path: Path) -> tuple[float, list[float]]:
    """Lightweight zero-PyTorch BPM & strong-beat onset detector using FFmpeg PCM + numpy."""
    try:
        import numpy as np
    except ImportError:
        return 120.0, []

    sr = 22050
    raw = subprocess.check_output(
        [
            "ffmpeg", "-v", "error", "-i", str(audio_path),
            "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-",
        ]
    )
    if not raw:
        return 120.0, []
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    hop = 512  # ~23.2 ms
    n_frames = len(samples) // hop
    if n_frames < 8:
        return 120.0, []
    frames = samples[: n_frames * hop].reshape(n_frames, hop)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
    flux = np.maximum(0.0, np.diff(rms, prepend=rms[0]))

    # Estimate BPM via autocorrelation of onset envelope in [70, 175] BPM
    fps = sr / hop
    min_lag = max(1, int(round(fps * 60.0 / 175.0)))
    max_lag = min(n_frames // 2, int(round(fps * 60.0 / 70.0)))
    bpm = 120.0
    if max_lag > min_lag + 2:
        f_norm = flux - np.mean(flux)
        ac = np.correlate(f_norm, f_norm, mode="full")[n_frames - 1 :]
        seg = ac[min_lag:max_lag]
        if len(seg) > 0 and float(np.max(seg)) > 0:
            best_lag = min_lag + int(np.argmax(seg))
            bpm = round(60.0 * fps / best_lag, 1)

    # Pick local strong onset peaks separated by at least 0.35s
    thresh = float(np.mean(flux) + 0.8 * np.std(flux))
    min_sep = max(1, int(round(0.35 * fps)))
    beats: list[float] = []
    last_i = -min_sep
    for i in range(1, n_frames - 1):
        if i - last_i < min_sep:
            continue
        if flux[i] >= thresh and flux[i] >= flux[i - 1] and flux[i] >= flux[i + 1]:
            beats.append(round(i / fps, 3))
            last_i = i
    return bpm, beats


def _extract_vocal_phrases(audio_path: Path, model_size: str = "small") -> tuple[list[dict[str, Any]], str]:
    """Extract word/phrase timestamps via cached faster-whisper, falling back to FFmpeg silence gaps."""
    try:
        from whisper_align import align_available_model_path, whisper_available
        if whisper_available():
            from faster_whisper import WhisperModel
            model_dir = align_available_model_path(model_size)
            model = WhisperModel(str(model_dir), device="cpu", compute_type="int8")
            segs, _ = model.transcribe(str(audio_path), word_timestamps=True, vad_filter=True)
            phrases: list[dict[str, Any]] = []
            for seg in segs:
                txt = (seg.text or "").strip()
                if not txt:
                    continue
                words = [
                    {"start": round(float(w.start), 3), "end": round(float(w.end), 3), "word": (w.word or "").strip()}
                    for w in (getattr(seg, "words", None) or [])
                    if (w.word or "").strip()
                ]
                phrases.append({
                    "start": round(float(seg.start), 3),
                    "end": round(float(seg.end), 3),
                    "text": txt,
                    "words": words,
                })
            return phrases, "faster_whisper"
    except Exception:
        pass

    # Fallback: FFmpeg silencedetect to identify non-silent vocal/music regions
    proc = subprocess.run(
        [
            "ffmpeg", "-v", "info", "-i", str(audio_path),
            "-af", "silencedetect=noise=-32dB:d=0.25", "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
    )
    import re as _re
    silences: list[tuple[float, float]] = []
    cur_s: float | None = None
    for line in proc.stderr.splitlines():
        m1 = _re.search(r"silence_start:\s*([0-9.]+)", line)
        m2 = _re.search(r"silence_end:\s*([0-9.]+)", line)
        if m1:
            cur_s = float(m1.group(1))
        elif m2 and cur_s is not None:
            silences.append((cur_s, float(m2.group(1))))
            cur_s = None
    total_dur = _probe_audio_duration(audio_path)
    phrases = []
    pos = 0.0
    for s_start, s_end in silences:
        if s_start - pos >= 0.3:
            phrases.append({"start": round(pos, 3), "end": round(s_start, 3), "text": "", "words": []})
        pos = s_end
    if total_dur - pos >= 0.3:
        phrases.append({"start": round(pos, 3), "end": round(total_dur, 3), "text": "", "words": []})
    return phrases, "ffmpeg_silencedetect"


def plan_mv_cuts(
    total_dur: float,
    phrases: list[dict[str, Any]],
    beats: list[float],
    min_sec: float = 4.0,
    prefer_sec: float = 7.0,
    max_sec: float = 9.0,
    beat_snap_ms: float = 150.0,
) -> list[dict[str, Any]]:
    """Plan phrase-safe, beat-snapped MV shot segments covering [0, total_dur]."""
    snap_sec = beat_snap_ms / 1000.0
    # Flatten word intervals (or phrase intervals if word timestamps unavailable)
    word_spans: list[tuple[float, float]] = []
    for ph in phrases:
        ws = ph.get("words") or []
        if ws:
            for w in ws:
                word_spans.append((float(w["start"]), float(w["end"])))
        else:
            word_spans.append((float(ph["start"]), float(ph["end"])))

    def inside_word(t: float) -> bool:
        for a, b in word_spans:
            if a + 0.03 < t < b - 0.03:
                return True
        return False

    # Build clean inter-phrase breathing gap midpoints (primary) and phrase edge points (fallback)
    mid_gaps: list[float] = []
    for i in range(len(phrases) - 1):
        g_start = float(phrases[i]["end"])
        g_end = float(phrases[i + 1]["start"])
        if g_end >= g_start:
            mid_gaps.append(round((g_start + g_end) / 2.0, 3))
    edge_points: list[float] = []
    for ph in phrases:
        edge_points.append(round(float(ph["start"]), 3))
        edge_points.append(round(float(ph["end"]), 3))
    mid_gaps = sorted({t for t in mid_gaps if 0.2 < t < total_dur - 0.2 and not inside_word(t)})
    edge_points = sorted({t for t in edge_points if 0.2 < t < total_dur - 0.2 and not inside_word(t)})

    cuts: list[float] = [0.0]
    cursor = 0.0
    while total_dur - cursor > max_sec + 0.2:
        lo = cursor + min_sec
        hi = min(total_dur - min_sec * 0.6, cursor + max_sec)
        target = cursor + prefer_sec

        cand_gaps = [g for g in mid_gaps if lo <= g <= hi] or [g for g in edge_points if lo <= g <= hi]
        if cand_gaps:
            chosen = min(cand_gaps, key=lambda g: abs(g - target))
            # Beat-snap within ±snap_sec if still safe (not cutting a word)
            near_beats = [b for b in beats if abs(b - chosen) <= snap_sec and lo <= b <= hi and not inside_word(b)]
            if near_beats:
                chosen = min(near_beats, key=lambda b: abs(b - chosen))
        else:
            # Instrumental or long continuous section: snap to strongest beat outside words
            safe_beats = [b for b in beats if lo <= b <= hi and not inside_word(b)]
            if safe_beats:
                chosen = min(safe_beats, key=lambda b: abs(b - target))
            else:
                chosen = min(hi, max(lo, target))

        chosen = round(chosen, 3)
        if chosen <= cursor + 0.5:
            chosen = round(min(total_dur, cursor + prefer_sec), 3)
        cuts.append(chosen)
        cursor = chosen
    cuts.append(round(total_dur, 3))

    segments: list[dict[str, Any]] = []
    for idx in range(len(cuts) - 1):
        s0, s1 = cuts[idx], cuts[idx + 1]
        seg_phrases = [p for p in phrases if float(p["end"]) > s0 + 0.15 and float(p["start"]) < s1 - 0.15]
        lyrics = " ".join(p["text"] for p in seg_phrases if p.get("text")).strip()
        has_vocals = bool(seg_phrases)
        segments.append({
            "index": idx + 1,
            "shot_id": f"shot_{idx + 1:02d}",
            "start_sec": s0,
            "end_sec": s1,
            "duration_sec": round(s1 - s0, 3),
            "has_vocals": has_vocals,
            "recommended_audio_guide_mode": "slice_vocals" if has_vocals else "slice_source_audio",
            "lyrics": lyrics,
        })
    return segments


def analyze_audio_for_mv(
    work_dir: Path,
    audio_path: Path | None = None,
    min_sec: float = 4.0,
    prefer_sec: float = 7.0,
    max_sec: float = 9.0,
    apply_to_storyboard: bool = False,
) -> dict[str, Any]:
    """Analyze a song for MV production: phrase-safe + beat-snapped cuts, optional apply & slice."""
    sb_path = work_dir / "storyboard.json"
    sb = json.loads(sb_path.read_text(encoding="utf-8")) if sb_path.is_file() else None
    src_audio = audio_path
    if not src_audio and sb:
        src_audio = _resolve_work_path(work_dir, (sb.get("audio") or {}).get("source_file"))
    if not src_audio or not src_audio.is_file():
        raise FileNotFoundError("Source audio not found. Pass --audio or set audio.source_file in storyboard.json.")

    vocals_candidates = [work_dir / "stems" / "vocals.wav", work_dir / "audio" / "vocals.wav"]
    vocals_path = next((p for p in vocals_candidates if p.is_file()), None)
    analysis_vocal_src = vocals_path if vocals_path else src_audio

    total_dur = _probe_audio_duration(src_audio)
    bpm, beats = _detect_beats_numpy(src_audio)
    phrases, phrase_engine = _extract_vocal_phrases(analysis_vocal_src)
    segments = plan_mv_cuts(
        total_dur, phrases, beats, min_sec=min_sec, prefer_sec=prefer_sec, max_sec=max_sec
    )

    report: dict[str, Any] = {
        "ok": True,
        "source_audio": str(src_audio),
        "vocals_stem": str(vocals_path) if vocals_path else "",
        "total_duration_sec": round(total_dur, 3),
        "bpm": bpm,
        "beat_count": len(beats),
        "phrase_engine": phrase_engine,
        "segment_count": len(segments),
        "segments": segments,
        "applied_shots": 0,
    }

    if apply_to_storyboard and sb and sb_path.is_file():
        shots = sb.get("shots") or []
        n_apply = min(len(shots), len(segments))
        for i in range(n_apply):
            seg = segments[i]
            shots[i]["duration_sec"] = seg["duration_sec"]
            shots[i]["target_duration_sec"] = seg["duration_sec"]
            if not shots[i].get("audio_guide_mode") or shots[i].get("audio_guide_mode") == "none":
                shots[i]["audio_guide_mode"] = seg["recommended_audio_guide_mode"]
        sb.setdefault("rhythm", {})["bpm"] = bpm
        sb["rhythm"]["shot_length_curve"] = " - ".join(f"{s['duration_sec']:.1f}s" for s in segments)
        sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report["applied_shots"] = n_apply
        report["slice_result"] = slice_audio_guides(work_dir, audio_path=src_audio)

    out_path = work_dir / "audio_analysis.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"[OK] Analyzed {src_audio.name}: {total_dur:.2f}s, BPM={bpm}, {len(segments)} beat-snapped segments "
        f"(engine={phrase_engine}, applied={report['applied_shots']}) -> {out_path}"
    )
    return report


def separate_audio_stems(
    work_dir: Path,
    source_audio: Path | None = None,
    mode: str = "local_onnx",
) -> dict[str, Any]:
    """Separate a song into vocals.wav + instrumental.wav (local_onnx 0-CU or defer to cloud_demucs)."""
    work_dir = Path(work_dir)
    sb_path = work_dir / "storyboard.json"
    sb = json.loads(sb_path.read_text(encoding="utf-8")) if sb_path.is_file() else {}
    aud = sb.setdefault("audio", {})
    vr = aud.setdefault("vocal_remix", {})

    if mode == "cloud_demucs":
        vr["separator"] = "cloud_demucs"
        if sb_path.is_file():
            sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {
            "ok": True,
            "mode": "cloud_demucs",
            "deferred_to_cloud": True,
            "message": "已切换为云端 L4 Demucs 高精分离（Gate 3.2 音频热机阶段自动 3–5 秒分离）",
        }

    src = source_audio
    if src is None:
        raw_p = str(vr.get("source_song_path") or aud.get("source_audio_path") or "").strip()
        if raw_p:
            p = Path(raw_p)
            src = p if p.is_absolute() else (work_dir / p)
    if not src or not src.is_file():
        raise FileNotFoundError("未找到原曲音频文件，请先填写或上传 source_song_path / source_audio_path")

    stems_dir = work_dir / "audio" / "stems"
    stems_dir.mkdir(parents=True, exist_ok=True)
    vocals_wav = stems_dir / "vocals.wav"
    inst_wav = stems_dir / "instrumental.wav"
    engine_used = "ffmpeg_midside_fallback"

    # 1. Prefer local onnxruntime UVR-MDX-NET via audio-separator if installed
    try:
        from audio_separator.separator import Separator  # type: ignore
        sep = Separator(output_dir=str(stems_dir), output_format="WAV")
        sep.load_model("UVR-MDX-NET-Inst_HQ_3.onnx")
        out_files = [stems_dir / Path(f).name for f in sep.separate(str(src))]
        for f in out_files:
            low = f.name.lower()
            if "vocal" in low and f.is_file():
                shutil.copy2(str(f), str(vocals_wav))
            elif ("inst" in low or "no_vocal" in low) and f.is_file():
                shutil.copy2(str(f), str(inst_wav))
        if vocals_wav.is_file() and inst_wav.is_file():
            engine_used = "local_onnx_mdx"
    except Exception:
        pass

    # 2. Zero-dependency offline fallback via FFmpeg stereo center/side + vocal bandpass (0 CU, instant)
    if engine_used != "local_onnx_mdx":
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(src),
                "-af", "pan=mono|c0=0.5*c0+0.5*c1,highpass=f=180,lowpass=f=4500",
                "-ar", "44100", str(vocals_wav),
            ],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(src),
                "-af", "stereotools=mlev=0.15:slev=1.2",
                "-ar", "44100", str(inst_wav),
            ],
            check=True,
            capture_output=True,
        )

    vr["separator"] = "local_onnx"
    vr["stems_vocals_path"] = "audio/stems/vocals.wav"
    vr["stems_instrumental_path"] = "audio/stems/instrumental.wav"
    if not aud.get("vocals_path"):
        aud["vocals_path"] = "audio/stems/vocals.wav"
    if sb_path.is_file():
        sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "mode": "local_onnx",
        "engine": engine_used,
        "vocals_path": "audio/stems/vocals.wav",
        "instrumental_path": "audio/stems/instrumental.wav",
        "message": (
            "本地 ONNX MDX-Net 分离完成"
            if engine_used == "local_onnx_mdx"
            else "已完成本地轻量人声/伴奏分离（建议 Gate 3.2 热机开启云端 L4 Demucs 获取 95 分棚级伴奏）"
        ),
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

    p_aa = sub.add_parser("analyze-audio", help="Analyze MV song BPM, beats, and lyric phrase gaps to plan non-mid-lyric cuts")
    p_aa.add_argument("--work", required=True, help="Target works/<work_id> directory")
    p_aa.add_argument("--audio", default=None, help="Optional override audio file path")
    p_aa.add_argument("--min-sec", type=float, default=4.0)
    p_aa.add_argument("--prefer-sec", type=float, default=7.0)
    p_aa.add_argument("--max-sec", type=float, default=9.0)
    p_aa.add_argument("--apply", action="store_true", help="Write beat-snapped durations to storyboard.json and slice audio guides")

    p_sep = sub.add_parser("separate-audio", help="Separate song into vocals.wav and instrumental.wav (local_onnx or cloud_demucs)")
    p_sep.add_argument("--work", required=True, help="Target works/<work_id> directory")
    p_sep.add_argument("--audio", default=None, help="Optional override source song path")
    p_sep.add_argument("--mode", choices=["local_onnx", "cloud_demucs"], default="local_onnx")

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
    if args.cmd == "analyze-audio":
        analyze_audio_for_mv(
            Path(args.work),
            audio_path=Path(args.audio) if args.audio else None,
            min_sec=args.min_sec,
            prefer_sec=args.prefer_sec,
            max_sec=args.max_sec,
            apply_to_storyboard=bool(args.apply),
        )
        return 0
    if args.cmd == "separate-audio":
        res = separate_audio_stems(
            Path(args.work),
            source_audio=Path(args.audio) if args.audio else None,
            mode=args.mode,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
