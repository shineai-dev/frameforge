# -*- coding: utf-8 -*-
"""FrameForge FFmpeg post-processor: transitions, segmented BGM with crossfade & ducking, and SRT subtitles.

Usage:
  python pipeline/postprocess.py --work works/my_drama
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from bgm_matcher import resolve_bgm_segments
from subtitle_aligner import align_shot_cues, is_available as whisper_available


def probe_media(path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type",
        "-of",
        "json",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    streams = data.get("streams", [])
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    duration = float(data.get("format", {}).get("duration", 0.0))
    return {"duration": duration, "has_audio": has_audio}


def normalize_shot(
    src: Path,
    dst: Path,
    width: int,
    height: int,
    fps: int,
    target_duration_sec: float | None = None,
    trim_start_sec: float | None = None,
    trim_end_sec: float | None = None,
) -> float:
    """Normalize a shot clip to uniform resolution, fps, pixel format, and 48kHz stereo audio.

    Supports optional in/out trimming (trim_start_sec / trim_end_sec) and optional beat-accurate
    setpts/atempo scaling (target_duration_sec).
    """
    info = probe_media(src)
    raw_dur = max(0.1, info["duration"])
    t_start = max(0.0, float(trim_start_sec)) if trim_start_sec is not None else 0.0
    t_end = min(raw_dur, float(trim_end_sec)) if (trim_end_sec is not None and float(trim_end_sec) > t_start + 0.1) else raw_dur
    actual_dur = max(0.1, t_end - t_start)

    trim_in_args: list[str] = []
    if t_start > 0.005:
        trim_in_args += ["-ss", f"{t_start:.4f}"]
    if t_end < raw_dur - 0.005:
        trim_in_args += ["-t", f"{actual_dur:.4f}"]

    pts_prefix = ""
    atempo_prefix = ""
    extra_t: list[str] = []
    if target_duration_sec is not None and target_duration_sec > 0.1 and abs(actual_dur - target_duration_sec) > 0.02:
        pts_factor = target_duration_sec / actual_dur
        atempo = max(0.5, min(2.0, actual_dur / target_duration_sec))
        pts_prefix = f"setpts={pts_factor:.6f}*PTS,"
        atempo_prefix = f"atempo={atempo:.6f},"
        extra_t = ["-t", f"{target_duration_sec:.4f}"]

    vf = (
        f"{pts_prefix}scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps={fps},format=yuv420p"
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    if info["has_audio"]:
        cmd = [
            "ffmpeg", "-y", *trim_in_args, "-i", str(src),
            "-vf", vf,
            "-af", f"{atempo_prefix}aresample=48000,aformat=channel_layouts=stereo",
            *extra_t,
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            str(dst),
        ]
    else:
        cmd = [
            "ffmpeg", "-y", *trim_in_args, "-i", str(src),
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-vf", vf,
            "-map", "0:v:0", "-map", "1:a:0", "-shortest",
            *extra_t,
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            str(dst),
        ]
    subprocess.run(cmd, check=True, capture_output=True)
    return probe_media(dst)["duration"]


def format_srt_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_ass_time(seconds: float) -> str:
    cs = max(0, int(round(seconds * 100)))
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6_000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def resolve_subtitle_mode(sb: dict[str, Any], override: str | None = None) -> str:
    if override in {"bilingual", "single", "none"}:
        return override
    audio = sb.get("audio", {})
    mode = audio.get("subtitle_mode")
    if mode in {"bilingual", "single", "none"}:
        return mode
    return "bilingual" if audio.get("subtitles", True) else "none"


def _normalize_subtitle_text(text: str) -> str:
    """Normalize literal ASS/escaped line breaks (\\N, \\n) and CRLF into clean real newlines."""
    if not text:
        return ""
    s = text.replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace(r"\N", "\n").replace(r"\n", "\n")
    lines = [ln.strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def _ass_escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", r"\N")


def build_subtitle_cues(
    timeline: list[dict[str, Any]],
    shots: list[dict[str, Any]],
    mode: str,
    shot_clips: dict[str, Path] | None = None,
    align_mode: str = "script",
    whisper_model: str = "small",
    source_audio_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Build absolute-timed subtitle cues from shot-level timed arrays or single-string subtitles.

    When align_mode == 'whisper' and source_audio_path is provided (audio.mode == 'source_audio', e.g. MV),
    aligns all cues in a single pass against the full source audio track rather than silent/SFX-only shot clips.
    """
    if mode == "none":
        return []
    shot_map = {s["id"]: s for s in shots}
    use_whisper = align_mode == "whisper" and whisper_available()
    use_full_source_whisper = bool(use_whisper and source_audio_path and source_audio_path.is_file())
    cues: list[dict[str, Any]] = []
    for item in timeline:
        sid = item["id"]
        sdef = shot_map.get(sid, {})
        t0 = float(item["start_sec"])
        t1 = float(item["end_sec"])
        shot_dur = max(0.1, t1 - t0)
        shot_cues: list[dict[str, Any]] = []
        timed = sdef.get("subtitles")
        if isinstance(timed, list) and timed:
            for c in timed:
                c_start = t0 + max(0.0, float(c.get("start", 0.0)))
                c_end = t0 + min(shot_dur, float(c.get("end", shot_dur)))
                if c_end <= c_start + 0.05:
                    continue
                en = _normalize_subtitle_text(c.get("en") or "")
                zh = _normalize_subtitle_text(c.get("zh") or "")
                txt = _normalize_subtitle_text(c.get("text") or "")
                style = "Emphasis" if c.get("style") == "emphasis" else "Default"
                if mode == "bilingual":
                    top = en if (en and zh) else ""
                    bottom = zh or txt or en
                else:
                    top = ""
                    bottom = zh or txt or en
                if bottom or top:
                    shot_cues.append({"start": c_start, "end": c_end, "top": top, "bottom": bottom, "style": style})
        else:
            raw = (item.get("subtitle") or item.get("dialogue") or "").strip()
            if raw:
                lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
                if mode == "bilingual" and len(lines) >= 2:
                    top, bottom = lines[0], " ".join(lines[1:])
                elif mode == "single" and len(lines) >= 2:
                    zh_lines = [ln for ln in lines if any("\u4e00" <= ch <= "\u9fff" for ch in ln)]
                    top, bottom = "", (zh_lines[0] if zh_lines else lines[0])
                else:
                    top, bottom = "", lines[0]
                shot_cues.append({"start": t0, "end": t1, "top": top, "bottom": bottom, "style": "Default"})

        if use_whisper and not use_full_source_whisper and shot_cues and shot_clips and sid in shot_clips:
            shot_cues = align_shot_cues(
                shot_clips[sid],
                shot_start=t0,
                shot_dur=shot_dur,
                shot_cues=shot_cues,
                model_size=whisper_model,
            )
        cues.extend(shot_cues)

    if use_full_source_whisper and cues and source_audio_path:
        total_dur = max(float(item["end_sec"]) for item in timeline) if timeline else 0.1
        cues = align_shot_cues(
            source_audio_path,
            shot_start=0.0,
            shot_dur=max(0.1, total_dur),
            shot_cues=cues,
            model_size=whisper_model,
        )
    return cues


def write_srt(cues: list[dict[str, Any]], srt_path: Path) -> bool:
    blocks: list[str] = []
    for idx, c in enumerate(cues, start=1):
        top = _normalize_subtitle_text(c.get("top") or "")
        bottom = _normalize_subtitle_text(c.get("bottom") or "")
        text = f"{top}\n{bottom}" if top else bottom
        if not text.strip():
            continue
        blocks.append(f"{idx}\n{format_srt_time(c['start'])} --> {format_srt_time(c['end'])}\n{text}\n")
    if not blocks:
        return False
    srt_path.write_text("\n".join(blocks), encoding="utf-8")
    return True


def _char_visual_units(ch: str) -> float:
    """Approximate visual width in em units: 1.0 for CJK/full-width, 0.55 for ASCII/Latin."""
    code = ord(ch)
    if (
        0x2E80 <= code <= 0x9FFF
        or 0xAC00 <= code <= 0xD7AF
        or 0xF900 <= code <= 0xFAFF
        or 0xFE30 <= code <= 0xFE6F
        or 0xFF00 <= code <= 0xFFEF
    ):
        return 1.0
    if ch.isspace():
        return 0.35
    return 0.55


def _wrap_single_paragraph(paragraph: str, max_units: float) -> list[str]:
    s = paragraph.strip()
    if not s:
        return []
    if sum(_char_visual_units(c) for c in s) <= max_units:
        return [s]

    punct = set("，。！？；：、,.!?;:—–-")
    lines: list[str] = []
    rem = s
    while rem:
        if sum(_char_visual_units(c) for c in rem) <= max_units:
            lines.append(rem.strip())
            break
        # Find the best split index within max_units (prefer punctuation or whitespace in the second half)
        acc = 0.0
        limit_idx = len(rem)
        for i, ch in enumerate(rem):
            acc += _char_visual_units(ch)
            if acc > max_units:
                limit_idx = max(1, i)
                break
        split_at = -1
        min_pref = max(1, int(limit_idx * 0.45))
        for i in range(limit_idx, min_pref - 1, -1):
            if i < len(rem) and (rem[i - 1] in punct or rem[i - 1].isspace()):
                split_at = i
                break
        if split_at <= 0:
            split_at = limit_idx
        lines.append(rem[:split_at].strip())
        rem = rem[split_at:].strip()
    return [ln for ln in lines if ln]


def _wrap_subtitle_line(text: str, max_width_px: float, font_size: int) -> str:
    """Normalize explicit \\N/\\n breaks, then wrap each paragraph cleanly so libass never clips 9:16 video."""
    norm = _normalize_subtitle_text(text)
    if not norm or font_size <= 0:
        return norm
    max_units = max(6.0, (max_width_px / float(font_size)) * 0.92)
    out_lines: list[str] = []
    for para in norm.split("\n"):
        out_lines.extend(_wrap_single_paragraph(para, max_units))
    return "\n".join(out_lines)


def write_ass(cues: list[dict[str, Any]], ass_path: Path, width: int, height: int) -> bool:
    if not cues:
        return False
    # Scale font size by the SHORT edge so 9:16 vertical (720x1280) and 16:9 horizontal (1280x720)
    # get consistent, readable sizing without horizontal clipping.
    short_edge = min(width, height)
    base_fs = max(24, int(round(short_edge * 0.050)))
    sub_fs = max(18, int(round(base_fs * 0.72)))
    emph_fs = int(round(base_fs * 1.24))
    margin_v = max(28, int(round(height * 0.050)))
    margin_lr = max(32, int(round(width * 0.055)))
    usable_w = max(200, width - 2 * margin_lr)

    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,Microsoft YaHei,{base_fs},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,2.6,1.4,2,{margin_lr},{margin_lr},{margin_v},1",
        f"Style: Emphasis,Microsoft YaHei,{emph_fs},&H0038D9FF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,3.4,1.8,2,{margin_lr},{margin_lr},{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    events: list[str] = []
    for c in cues:
        st = format_ass_time(c["start"])
        ed = format_ass_time(c["end"])
        style = c.get("style", "Default")
        active_fs = emph_fs if style == "Emphasis" else base_fs
        bot_wrapped = _wrap_subtitle_line(c["bottom"], usable_w, active_fs)
        if c.get("top"):
            top_wrapped = _wrap_subtitle_line(c["top"], usable_w, sub_fs)
            top_esc = _ass_escape(top_wrapped)
            bot_esc = _ass_escape(bot_wrapped)
            line_txt = f"{{\\fs{sub_fs}\\b0\\c&H00E2E8F0&}}{top_esc}\\N{{\\r}}{bot_esc}"
        else:
            line_txt = _ass_escape(bot_wrapped)
        events.append(f"Dialogue: 0,{st},{ed},{style},,0,0,0,,{line_txt}")

    ass_path.write_text("\n".join(header + events) + "\n", encoding="utf-8")
    return True


def burn_ass_subtitles(src_video: Path, ass_path: Path, dst_video: Path) -> None:
    """Burn ASS subtitles into video using cwd=ass_path.parent to avoid Windows path-escaping bugs."""
    cmd = [
        "ffmpeg", "-y",
        "-i", str(src_video.resolve()),
        "-vf", f"ass={ass_path.name}",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-c:a", "copy",
        str(dst_video.resolve()),
    ]
    subprocess.run(cmd, cwd=str(ass_path.parent), check=True, capture_output=True)


def concat_with_transitions(
    norm_clips: list[Path],
    durations: list[float],
    shots: list[dict[str, Any]],
    out_video: Path,
) -> list[dict[str, Any]]:
    """Concatenate normalized clips with optional xfade / acrossfade transitions."""
    n = len(norm_clips)
    if n == 1:
        subprocess.run(["ffmpeg", "-y", "-i", str(norm_clips[0]), "-c", "copy", str(out_video)], check=True, capture_output=True)
        return [{
            "id": shots[0]["id"],
            "start_sec": 0.0,
            "end_sec": durations[0],
            "dialogue": shots[0].get("dialogue", ""),
            "subtitle": shots[0].get("subtitle", ""),
        }]

    xfade_modes = {"dissolve", "crossfade", "fade_black", "flash_white", "l_cut"}
    has_xfade = any(shots[i].get("transition_out", "cut") in xfade_modes for i in range(n - 1))
    timeline: list[dict[str, Any]] = []

    if not has_xfade:
        # Zero-drift hard-cut concat: pad/trim each audio track to exact video duration
        # with 25ms in-place edge micro-fades to eliminate clicks without shifting A/V sync.
        cmd = ["ffmpeg", "-y"]
        for p in norm_clips:
            cmd += ["-i", str(p)]
        filters_sync: list[str] = []
        concat_inputs: list[str] = []
        for i, d in enumerate(durations):
            fade_d = min(0.025, d * 0.1)
            fade_out_st = max(0.0, d - fade_d)
            filters_sync.append(
                f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,"
                f"apad,atrim=0:{d:.6f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d={fade_d:.3f},"
                f"afade=t=out:st={fade_out_st:.6f}:d={fade_d:.3f}[a{i}]"
            )
            concat_inputs.append(f"[{i}:v][a{i}]")
        fc = ";".join(filters_sync + [f"{''.join(concat_inputs)}concat=n={n}:v=1:a=1[vout][aout]"])
        cmd += [
            "-filter_complex", fc,
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            str(out_video),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        cursor = 0.0
        for s, d in zip(shots, durations):
            timeline.append({
                "id": s["id"],
                "start_sec": cursor,
                "end_sec": cursor + d,
                "dialogue": s.get("dialogue", ""),
                "subtitle": s.get("subtitle", ""),
            })
            cursor += d
        return timeline

    cmd = ["ffmpeg", "-y"]
    for p in norm_clips:
        cmd += ["-i", str(p)]

    v_filters: list[str] = []
    a_filters: list[str] = []
    cur_v = "[0:v]"
    cur_a = "[0:a]"
    total_so_far = durations[0]
    timeline.append({
        "id": shots[0]["id"],
        "start_sec": 0.0,
        "end_sec": durations[0],
        "dialogue": shots[0].get("dialogue", ""),
        "subtitle": shots[0].get("subtitle", ""),
    })

    for i in range(1, n):
        tr = shots[i - 1].get("transition_out", "cut")
        tr_sec = float(shots[i - 1].get("transition_sec", 0.35))
        if tr not in xfade_modes:
            tr_sec = 0.05  # minimal seam blend when mixing xfade graph
            xf_name = "fade"
        elif tr == "l_cut":
            # Crisp visual cut with gentle 0.25s audio tail overhang to soften seam
            tr_sec = min(0.25, durations[i - 1] * 0.25, durations[i] * 0.25)
            xf_name = "fade"
        else:
            tr_sec = min(tr_sec, durations[i - 1] * 0.4, durations[i] * 0.4)
            if tr == "fade_black":
                xf_name = "fadeblack"
            elif tr == "flash_white":
                xf_name = "fadewhite"
            else:
                xf_name = "fade"

        offset = max(0.0, total_so_far - tr_sec)
        next_v = f"[v{i}]"
        next_a = f"[a{i}]"
        v_filters.append(f"{cur_v}[{i}:v]xfade=transition={xf_name}:duration={tr_sec:.3f}:offset={offset:.3f}{next_v}")
        a_filters.append(f"{cur_a}[{i}:a]acrossfade=d={tr_sec:.3f}:c1=tri:c2=tri{next_a}")
        cur_v, cur_a = next_v, next_a
        start_i = offset
        total_so_far = offset + durations[i]
        timeline.append({
            "id": shots[i]["id"],
            "start_sec": start_i,
            "end_sec": total_so_far,
            "dialogue": shots[i].get("dialogue", ""),
            "subtitle": shots[i].get("subtitle", ""),
        })

    fc = ";".join(v_filters + a_filters)
    cmd += [
        "-filter_complex", fc,
        "-map", cur_v, "-map", cur_a,
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k",
        str(out_video),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return timeline


def mix_segmented_bgm(
    base_video: Path,
    timeline: list[dict[str, Any]],
    bgm_segments: list[dict[str, Any]],
    out_video: Path,
) -> bool:
    """Build segmented BGM track with per-segment fades & voice ducking, then mux onto base_video."""
    shot_map = {t["id"]: t for t in timeline}
    active_segs: list[dict[str, Any]] = []
    for seg in bgm_segments:
        rp = seg.get("resolved_path")
        if not rp or not Path(rp).is_file():
            continue
        if seg.get("start_sec") is not None and seg.get("end_sec") is not None:
            start_s = max(0.0, float(seg["start_sec"]))
            end_s = max(start_s + 0.2, float(seg["end_sec"]))
        else:
            covered = [shot_map[sid] for sid in seg.get("shots", []) if sid in shot_map]
            if not covered:
                continue
            start_s = min(c["start_sec"] for c in covered)
            end_s = max(c["end_sec"] for c in covered)
        dur_s = max(0.2, end_s - start_s)
        active_segs.append({**seg, "start_sec": start_s, "duration_sec": dur_s})

    if not active_segs:
        subprocess.run(["ffmpeg", "-y", "-i", str(base_video), "-c", "copy", str(out_video)], check=True, capture_output=True)
        return False

    cmd = ["ffmpeg", "-y", "-i", str(base_video)]
    for seg in active_segs:
        cmd += ["-stream_loop", "-1", "-i", seg["resolved_path"]]

    filters: list[str] = []
    bgm_labels: list[str] = []
    use_ducking = any(seg.get("ducking", True) for seg in active_segs)

    for idx, seg in enumerate(active_segs, start=1):
        dur = seg["duration_sec"]
        vol = float(seg.get("volume", 0.18))
        fi = min(float(seg.get("fade_in", 1.0)), dur * 0.4)
        fo = min(float(seg.get("fade_out", 1.2)), dur * 0.4)
        fo_st = max(0.0, dur - fo)
        delay_ms = int(round(seg["start_sec"] * 1000))
        lbl = f"[bgm{idx}]"
        filters.append(
            f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,"
            f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={fi:.3f},afade=t=out:st={fo_st:.3f}:d={fo:.3f},"
            f"volume={vol:.3f},adelay={delay_ms}|{delay_ms}{lbl}"
        )
        bgm_labels.append(lbl)

    if len(bgm_labels) == 1:
        filters.append(f"{bgm_labels[0]}anull[bgm_all]")
    else:
        filters.append(f"{''.join(bgm_labels)}amix=inputs={len(bgm_labels)}:normalize=0:duration=longest[bgm_all]")

    if use_ducking:
        filters.append("[0:a]asplit=2[voice_main][voice_sc]")
        filters.append(
            "[bgm_all][voice_sc]sidechaincompress=threshold=0.03:ratio=4:attack=25:release=300[bgm_ducked]"
        )
        filters.append("[voice_main][bgm_ducked]amix=inputs=2:duration=first:normalize=0[aout]")
    else:
        filters.append("[0:a][bgm_all]amix=inputs=2:duration=first:normalize=0[aout]")

    cmd += [
        "-filter_complex", ";".join(filters),
        "-map", "0:v:0", "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k",
        str(out_video),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return True


def mix_source_audio(
    base_video: Path,
    source_audio: Path,
    total_dur: float,
    sfx_volume: float,
    out_video: Path,
) -> bool:
    """Layer original reference BGM/stem (1.0) over rendered native SFX (sfx_volume) for remakes."""
    if not source_audio.is_file():
        return False
    cmd = [
        "ffmpeg", "-y",
        "-i", str(base_video),
        "-i", str(source_audio),
        "-filter_complex",
        (
            f"[0:a]volume={sfx_volume:.3f}[sfx];"
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,volume=1.0[bgm];"
            "[sfx][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
        ),
        "-map", "0:v:0", "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k", "-shortest",
        str(out_video),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return True


def build_compare_video(
    source_video: Path,
    final_video: Path,
    compare_out: Path,
    trim_start: float = 0.0,
    total_dur: float | None = None,
) -> bool:
    """Create side-by-side comparison video (left = original reference, right = remake)."""
    if not source_video.is_file() or not final_video.is_file():
        return False
    dur = total_dur if total_dur is not None else probe_media(final_video)["duration"]
    cmd = [
        "ffmpeg", "-y",
        "-ss", f"{max(0.0, trim_start):.3f}", "-t", f"{dur:.3f}", "-i", str(source_video),
        "-i", str(final_video),
        "-filter_complex",
        "[0:v]scale=720:406:force_original_aspect_ratio=decrease,pad=720:406:(ow-iw)/2:(oh-ih)/2:black,setsar=1[l];"
        "[1:v]scale=720:406:force_original_aspect_ratio=decrease,pad=720:406:(ow-iw)/2:(oh-ih)/2:black,setsar=1[r];"
        "[l][r]hstack=inputs=2[v]",
        "-map", "[v]", "-map", "1:a",
        "-c:v", "libx264", "-crf", "18", "-preset", "fast",
        "-c:a", "copy", "-shortest",
        str(compare_out),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return True


def run_release_qa(final_mp4: Path) -> dict[str, Any]:
    """Run lightweight technical Release QA checks on final output (A/V sync drift, streams, size)."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "stream=codec_type,duration:format=duration",
        "-of", "json",
        str(final_mp4),
    ]
    data = json.loads(subprocess.check_output(cmd, text=True))
    sd = {s["codec_type"]: float(s.get("duration", 0.0)) for s in data.get("streams", []) if s.get("codec_type")}
    v_dur = sd.get("video", 0.0)
    a_dur = sd.get("audio", 0.0)
    drift_ms = round(abs(v_dur - a_dur) * 1000.0, 1)
    size_bytes = final_mp4.stat().st_size if final_mp4.is_file() else 0
    issues: list[str] = []
    if v_dur <= 0.1:
        issues.append("missing_or_empty_video_stream")
    if a_dur <= 0.1:
        issues.append("missing_or_empty_audio_stream")
    if drift_ms > 80.0:
        issues.append(f"av_sync_drift_too_high:{drift_ms}ms")
    if size_bytes <= 0:
        issues.append("empty_output_file")
    return {
        "passed": len(issues) == 0,
        "video_duration_sec": round(v_dur, 3),
        "audio_duration_sec": round(a_dur, 3),
        "av_drift_ms": drift_ms,
        "size_bytes": size_bytes,
        "issues": issues,
    }


def postprocess_work(
    work_dir: Path,
    catalog_path: Path | None = None,
    subtitle_mode_override: str | None = None,
    align_override: str | None = None,
    whisper_model_override: str | None = None,
) -> dict[str, Any]:
    sb = json.loads((work_dir / "storyboard.json").read_text(encoding="utf-8"))
    res = sb["resolution"]
    width, height, fps = int(res["width"]), int(res["height"]), int(res["fps"])
    ro = sb.get("render_options") or {}
    cloud_upscale = str(ro.get("cloud_upscale") or "none").strip()
    if cloud_upscale in ("1080p_photo", "1080p_anime"):
        if width >= height:
            width, height = max(width, 1920), max(height, 1080)
        else:
            width, height = max(width, 1080), max(height, 1920)
    cloud_fps = int(ro.get("cloud_fps") or 0)
    if cloud_fps in (48, 60):
        fps = cloud_fps
    out_dir = work_dir / "output"
    tmp_dir = out_dir / "_tmp"
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    norm_clips: list[Path] = []
    durations: list[float] = []
    shot_clips: dict[str, Path] = {}
    for shot in sb["shots"]:
        sid = shot["id"]
        shot_dir = work_dir / "shots" / sid
        src = shot_dir / "final.mp4" if (shot_dir / "final.mp4").is_file() else (shot_dir / "raw.mp4")
        if not src.is_file():
            raise FileNotFoundError(f"Missing rendered video for {sid}: {src}")
        norm_dst = tmp_dir / f"{sid}_norm.mp4"
        t_dur = float(shot["target_duration_sec"]) if shot.get("target_duration_sec") is not None else None
        t_in = float(shot["trim_start_sec"]) if shot.get("trim_start_sec") is not None else None
        t_out = float(shot["trim_end_sec"]) if shot.get("trim_end_sec") is not None else None
        dur = normalize_shot(
            src, norm_dst, width, height, fps,
            target_duration_sec=t_dur,
            trim_start_sec=t_in,
            trim_end_sec=t_out,
        )
        tts_wav = shot_dir / "tts.wav"
        if (sb.get("audio") or {}).get("mode") == "local_tts" and tts_wav.is_file():
            mux_dst = tmp_dir / f"{sid}_tts.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(norm_dst), "-i", str(tts_wav),
                    "-filter_complex", f"[1:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{dur:.6f}[at]",
                    "-map", "0:v:0", "-map", "[at]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    str(mux_dst),
                ],
                check=True,
                capture_output=True,
            )
            norm_dst = mux_dst
        norm_clips.append(norm_dst)
        durations.append(dur)
        shot_clips[sid] = norm_dst

    stitched = tmp_dir / "stitched.mp4"
    timeline = concat_with_transitions(norm_clips, durations, sb["shots"], stitched)

    bgm_resolved = resolve_bgm_segments(sb, work_dir, catalog_path) if catalog_path else resolve_bgm_segments(sb, work_dir)
    audio_cfg = sb.get("audio", {})
    sub_mode = resolve_subtitle_mode(sb, subtitle_mode_override)
    align_mode = align_override or audio_cfg.get("subtitle_align", "script")
    w_model = whisper_model_override or audio_cfg.get("whisper_model", "small")
    source_audio_path: Path | None = None
    if audio_cfg.get("mode") == "source_audio" and audio_cfg.get("source_file"):
        cand_src = Path(audio_cfg["source_file"])
        if not cand_src.is_absolute():
            cand_src = work_dir / cand_src
        if cand_src.is_file():
            source_audio_path = cand_src

    cues = build_subtitle_cues(
        timeline,
        sb["shots"],
        sub_mode,
        shot_clips=shot_clips,
        align_mode=align_mode,
        whisper_model=w_model,
        source_audio_path=source_audio_path,
    )

    final_mp4 = out_dir / "final.mp4"
    clean_mp4 = out_dir / "final_clean.mp4"
    srt_path = out_dir / "subtitles.srt"
    ass_path = out_dir / "subtitles.ass"

    srt_written = False
    ass_written = False
    subtitles_burned = False
    audio_dst = clean_mp4 if (sub_mode != "none" and cues) else final_mp4

    # Mix source_audio stem (for video remakes) OR segmented BGM
    source_audio_mixed = False
    if audio_cfg.get("mode") == "source_audio" and audio_cfg.get("source_file"):
        sp = Path(audio_cfg["source_file"])
        src_aud_path = sp if sp.is_absolute() else (work_dir / sp)
        stitched_dur = probe_media(stitched)["duration"]
        sfx_vol = float(audio_cfg.get("source_sfx_volume", 0.35))
        source_audio_mixed = mix_source_audio(stitched, src_aud_path, stitched_dur, sfx_vol, audio_dst)
        bgm_mixed = source_audio_mixed
        if not source_audio_mixed:
            bgm_mixed = mix_segmented_bgm(stitched, timeline, bgm_resolved, audio_dst)
    else:
        bgm_mixed = mix_segmented_bgm(stitched, timeline, bgm_resolved, audio_dst)

    if sub_mode != "none" and cues:
        srt_written = write_srt(cues, srt_path)
        ass_written = write_ass(cues, ass_path, width, height)
        if ass_written:
            burn_ass_subtitles(clean_mp4, ass_path, final_mp4)
            subtitles_burned = True
        else:
            subprocess.run(["ffmpeg", "-y", "-i", str(clean_mp4), "-c", "copy", str(final_mp4)], check=True, capture_output=True)
    else:
        for p in (srt_path, ass_path):
            if p.is_file():
                p.unlink()

    # Optional side-by-side comparison video for remakes
    compare_mp4 = out_dir / "compare.mp4"
    compare_built = False
    remake_cfg = sb.get("remake") or {}
    if remake_cfg.get("source_video"):
        sv = Path(remake_cfg["source_video"])
        src_vid_path = sv if sv.is_absolute() else (work_dir / sv)
        compare_built = build_compare_video(
            src_vid_path,
            final_mp4,
            compare_mp4,
            trim_start=float(remake_cfg.get("trim_start_sec", 0.0)),
        )

    qa = run_release_qa(final_mp4)
    summary = {
        "final_mp4": str(final_mp4),
        "clean_mp4": str(clean_mp4) if clean_mp4.is_file() else None,
        "compare_mp4": str(compare_mp4) if compare_built else None,
        "total_duration_sec": round(probe_media(final_mp4)["duration"], 3),
        "shot_count": len(timeline),
        "bgm_mixed": bgm_mixed,
        "source_audio_mixed": source_audio_mixed,
        "bgm_segments": bgm_resolved,
        "subtitle_mode": sub_mode,
        "subtitle_align": align_mode if (align_mode != "whisper" or whisper_available()) else "script_fallback",
        "qa": qa,
        "subtitles_burned": subtitles_burned,
        "srt_written": srt_written,
        "ass_written": ass_written,
        "cues": cues,
        "timeline": timeline,
    }
    (out_dir / "postprocess_report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # Mark work state.json as done once final.mp4 is delivered
    state_p = work_dir / "state.json"
    try:
        st_data = json.loads(state_p.read_text(encoding="utf-8")) if state_p.is_file() else {}
        if isinstance(st_data, dict):
            st_data["phase"] = "done"
            st_data["done"] = True
            state_p.write_text(json.dumps(st_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass
    print(
        f"[OK] Built {final_mp4} ({summary['total_duration_sec']}s, "
        f"bgm_mixed={bgm_mixed}, subtitle_mode={sub_mode}, align={summary['subtitle_align']}, burned={subtitles_burned})"
    )
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="FrameForge FFmpeg post-processor")
    ap.add_argument("--work", required=True, help="Path to works/<work_id>")
    ap.add_argument("--catalog", default=None, help="Optional path to BGM catalog.json")
    ap.add_argument(
        "--subtitle-mode",
        choices=["bilingual", "single", "none"],
        default=None,
        help="Override audio.subtitle_mode in storyboard.json",
    )
    ap.add_argument(
        "--align",
        choices=["script", "whisper"],
        default=None,
        help="Subtitle timing aligner (script or local faster-whisper)",
    )
    ap.add_argument(
        "--whisper-model",
        default=None,
        help="faster-whisper model size (base / small / large-v3-turbo)",
    )
    args = ap.parse_args()
    postprocess_work(
        Path(args.work),
        Path(args.catalog) if args.catalog else None,
        args.subtitle_mode,
        args.align,
        args.whisper_model,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
