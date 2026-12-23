# -*- coding: utf-8 -*-
"""Optional local faster-whisper speech-timing aligner for FrameForge subtitles.

Aligns scripted bilingual/single-language subtitle cues to actual spoken word
timestamps per shot without replacing the scripted text (preserving names,
translations, and comedic onomatopoeia like 'BWAHAHAHAHA!!').
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

_MODEL_CACHE: dict[tuple[str, str, str], Any] = {}
_SKILL_ROOT = Path(__file__).resolve().parents[1]


def _resolve_models_dir() -> Path:
    skill_dir = _SKILL_ROOT / "assets" / "models" / "whisper"
    if skill_dir.exists() and any(skill_dir.iterdir()):
        return skill_dir
    if len(_SKILL_ROOT.parents) >= 2:
        repo_dir = _SKILL_ROOT.parents[1] / "assets" / "models" / "whisper"
        if repo_dir.exists() and any(repo_dir.iterdir()):
            return repo_dir
    return skill_dir


def is_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def _get_model(model_size: str = "small", device: str = "cpu", compute_type: str = "int8") -> Any:
    key = (model_size, device, compute_type)
    if key not in _MODEL_CACHE:
        from faster_whisper import WhisperModel
        models_dir = _resolve_models_dir()
        models_dir.mkdir(parents=True, exist_ok=True)
        try:
            _MODEL_CACHE[key] = WhisperModel(
                model_size,
                device=device,
                compute_type=compute_type,
                download_root=str(models_dir),
                local_files_only=True,
            )
        except Exception:
            _MODEL_CACHE[key] = WhisperModel(
                model_size,
                device=device,
                compute_type=compute_type,
                download_root=str(models_dir),
            )
    return _MODEL_CACHE[key]


def _norm_tokens(text: str) -> list[str]:
    cleaned = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", text.lower()).strip()
    return [t for t in cleaned.split() if t]


def _is_laugh_or_sfx(text: str) -> bool:
    low = text.lower()
    if any(k in low for k in ("haha", "bwaha", "pffft", "哈哈", "呵呵")):
        # If majority of tokens are laugh tokens, treat as non-lexical emphasis cue
        toks = _norm_tokens(low)
        non_laugh = [t for t in toks if not any(k in t for k in ("haha", "bwaha", "pfff", "哈哈"))]
        return len(non_laugh) <= 1
    return False


def _decode_audio_16k(media_path: Path) -> Any:
    """Decode any audio/video file to 16kHz mono float32 numpy array via FFmpeg (avoids PyAV version issues)."""
    import numpy as np

    cmd = [
        "ffmpeg", "-v", "error",
        "-i", str(media_path),
        "-f", "f32le", "-ac", "1", "-ar", "16000",
        "pipe:1",
    ]
    raw = subprocess.run(cmd, check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def _transcribe_words(media_path: Path, model_size: str = "small") -> list[dict[str, Any]]:
    model = _get_model(model_size=model_size)
    audio = _decode_audio_16k(media_path)
    segments, _info = model.transcribe(
        audio,
        vad_filter=True,
        word_timestamps=True,
        beam_size=3,
    )
    words: list[dict[str, Any]] = []
    for seg in segments:
        if getattr(seg, "words", None):
            for w in seg.words:
                tok = (w.word or "").strip()
                if tok:
                    words.append({"start": float(w.start), "end": float(w.end), "word": tok})
        else:
            tok = (seg.text or "").strip()
            if tok:
                words.append({"start": float(seg.start), "end": float(seg.end), "word": tok})
    return words


def align_shot_cues(
    media_path: Path,
    shot_start: float,
    shot_dur: float,
    shot_cues: list[dict[str, Any]],
    model_size: str = "small",
) -> list[dict[str, Any]]:
    """Align one shot's cues (already in absolute timeline seconds) using faster-whisper."""
    if not shot_cues or not media_path.is_file() or not is_available():
        return shot_cues

    words = _transcribe_words(media_path, model_size=model_size)
    if not words:
        return shot_cues

    shot_end = shot_start + shot_dur

    # Case 1: Single cue in this shot -> snap directly to actual spoken span (with tiny readable padding)
    if len(shot_cues) == 1:
        c = dict(shot_cues[0])
        w_start = max(0.0, words[0]["start"] - 0.08)
        w_end = min(shot_dur, words[-1]["end"] + 0.18)
        if w_end - w_start >= 0.4:
            c["start"] = round(shot_start + w_start, 3)
            c["end"] = round(min(shot_end, shot_start + w_end), 3)
        return [c]

    # Case 2: Multi-cue shot -> match lexical cues sequentially against word stream,
    # then place any non-lexical laugh/SFX cue cleanly into the remaining gap.
    word_norms = [_norm_tokens(w["word"])[0] if _norm_tokens(w["word"]) else "" for w in words]
    aligned = [dict(c) for c in shot_cues]
    matched_mask = [False] * len(aligned)
    cursor_idx = 0

    for idx, c in enumerate(aligned):
        probe_text = c.get("top") or c.get("bottom") or ""
        if _is_laugh_or_sfx(probe_text):
            continue
        ctoks = _norm_tokens(probe_text)
        if not ctoks:
            continue
        target_set = set(ctoks)
        best_span: tuple[int, int, int] | None = None  # (score, i0, i1)
        win_max = min(len(words), max(len(ctoks) + 4, 6))
        for i0 in range(cursor_idx, len(words)):
            hits = 0
            for i1 in range(i0, min(len(words), i0 + win_max)):
                if word_norms[i1] and word_norms[i1] in target_set:
                    hits += 1
                if hits > 0 and (best_span is None or hits > best_span[0]):
                    best_span = (hits, i0, i1)
        if best_span and best_span[0] >= max(1, min(2, len(ctoks))):
            _score, i0, i1 = best_span
            w_start = max(0.0, words[i0]["start"] - 0.08)
            w_end = min(shot_dur, words[i1]["end"] + 0.15)
            aligned[idx]["start"] = round(shot_start + w_start, 3)
            aligned[idx]["end"] = round(min(shot_end, shot_start + w_end), 3)
            matched_mask[idx] = True
            cursor_idx = i1 + 1

    # Fit unmatched (e.g., laugh/SFX) cues cleanly between matched neighbors without overlap
    for idx, c in enumerate(aligned):
        if matched_mask[idx]:
            continue
        prev_end = aligned[idx - 1]["end"] + 0.05 if idx > 0 else shot_start + 0.1
        next_start = aligned[idx + 1]["start"] - 0.05 if idx + 1 < len(aligned) else shot_end - 0.05
        if next_start - prev_end >= 0.4:
            c["start"] = round(max(prev_end, min(c["start"], next_start - 0.4)), 3)
            c["end"] = round(min(next_start, max(c["end"], c["start"] + 0.4)), 3)

    # Guarantee strictly non-overlapping monotonic order
    for idx in range(1, len(aligned)):
        if aligned[idx]["start"] < aligned[idx - 1]["end"]:
            mid = round((aligned[idx - 1]["end"] + aligned[idx]["start"]) / 2.0, 3)
            aligned[idx - 1]["end"] = max(aligned[idx - 1]["start"] + 0.2, mid)
            aligned[idx]["start"] = aligned[idx - 1]["end"]
    return aligned
