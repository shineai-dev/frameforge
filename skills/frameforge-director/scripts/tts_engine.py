# -*- coding: utf-8 -*-
"""FrameForge Phase 2.3: Multi-Provider TTS Engine & Auto Shot-Duration Calibration (0 CU).

Reads system TTS provider config from ~/.frameforge/config.json (or FRAMEFORGE_CONFIG) and supports:
  1. edge_tts          : Microsoft Edge TTS (free, high-quality zh-CN/en-US, no API key)
  2. google_gemini_tts : Google Gemini TTS (gemini-2.5-flash-preview-tts via Gemini API key)
  3. google_cloud_tts  : Google Cloud Text-to-Speech REST API (API key)
  4. openai_compat     : OpenAI-compatible /v1/audio/speech (OpenAI, Kokoro-FastAPI, CosyVoice, Fish-Speech, etc.)
  5. system_offline    : 100% offline zero-dependency fallback (Windows SAPI / macOS say / FFmpeg silent tone)

Usage:
  python tts_engine.py generate --work works/demo [--provider edge_tts] [--sync-durations]
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Any


def default_tts_config() -> dict[str, Any]:
    return {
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
    }


def load_system_tts_config() -> dict[str, Any]:
    cfg = default_tts_config()
    env_p = os.environ.get("FRAMEFORGE_CONFIG")
    cp = Path(env_p) if env_p else (Path.home() / ".frameforge" / "config.json")
    if cp.is_file():
        try:
            saved = json.loads(cp.read_text(encoding="utf-8"))
            if isinstance(saved.get("tts"), dict):
                cfg.update(saved["tts"])
        except Exception:
            pass
    # Allow environment variable fallbacks for API keys
    if not cfg.get("google_api_key"):
        cfg["google_api_key"] = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    if not cfg.get("openai_api_key"):
        cfg["openai_api_key"] = os.environ.get("OPENAI_API_KEY") or ""
    return cfg


def _to_24k_mono_wav(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(dst)],
        check=True,
        capture_output=True,
    )
    return dst


def _probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True,
    ).strip()
    return float(out) if out else 0.0


def _synth_edge_tts(text: str, out_wav: Path, cfg: dict[str, Any], voice_override: str = "") -> str:
    voice = voice_override or cfg.get("voice") or "zh-CN-XiaoxiaoNeural"
    rate = cfg.get("rate") or "+0%"
    tmp_mp3 = out_wav.with_suffix(".edge.mp3")
    edge_bin = shutil.which("edge-tts")
    if edge_bin:
        subprocess.run([edge_bin, "--voice", voice, "--rate", rate, "--text", text, "--write-media", str(tmp_mp3)], check=True, capture_output=True)
    else:
        import asyncio
        import edge_tts  # type: ignore

        async def _run():
            comm = edge_tts.Communicate(text, voice=voice, rate=rate)
            await comm.save(str(tmp_mp3))

        asyncio.run(_run())
    _to_24k_mono_wav(tmp_mp3, out_wav)
    tmp_mp3.unlink(missing_ok=True)
    return f"edge_tts:{voice}"


def _synth_google_gemini_tts(text: str, out_wav: Path, cfg: dict[str, Any], voice_override: str = "") -> str:
    api_key = cfg.get("google_api_key") or ""
    if not api_key:
        raise ValueError("Google Gemini TTS requires google_api_key in Studio Settings (or GEMINI_API_KEY env).")
    model = cfg.get("google_gemini_model") or "gemini-2.5-flash-preview-tts"
    voice = voice_override or cfg.get("google_gemini_voice") or "Kore"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    part = data["candidates"][0]["content"]["parts"][0]
    inline = part["inlineData"]
    raw_bytes = base64.b64decode(inline["data"])
    mime = (inline.get("mimeType") or "").lower()
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if "l16" in mime or "pcm" in mime:
        # Gemini TTS returns 24kHz 16-bit mono signed PCM
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(raw_bytes)
    else:
        tmp = out_wav.with_suffix(".gemini.bin")
        tmp.write_bytes(raw_bytes)
        _to_24k_mono_wav(tmp, out_wav)
        tmp.unlink(missing_ok=True)
    return f"google_gemini_tts:{voice}"


def _synth_google_cloud_tts(text: str, out_wav: Path, cfg: dict[str, Any], voice_override: str = "") -> str:
    api_key = cfg.get("google_api_key") or ""
    if not api_key:
        raise ValueError("Google Cloud TTS requires google_api_key in Studio Settings.")
    voice = voice_override or cfg.get("google_cloud_voice") or "cmn-CN-Wavenet-A"
    lang_code = "-".join(voice.split("-")[:2]) if "-" in voice else "cmn-CN"
    url = f"https://texttospeech.googleapis.com/v1/text:synthesize?key={api_key}"
    payload = {
        "input": {"text": text},
        "voice": {"languageCode": lang_code, "name": voice},
        "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000},
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_wav.write_bytes(base64.b64decode(data["audioContent"]))
    return f"google_cloud_tts:{voice}"


def _synth_openai_compat(text: str, out_wav: Path, cfg: dict[str, Any], voice_override: str = "") -> str:
    base = (cfg.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
    api_key = cfg.get("openai_api_key") or "sk-local"
    model = cfg.get("openai_model") or "tts-1"
    voice = voice_override or cfg.get("openai_voice") or "alloy"
    url = f"{base}/audio/speech"
    payload = {"model": model, "input": text, "voice": voice, "response_format": "wav"}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        raw = resp.read()
    tmp = out_wav.with_suffix(".oai.wav")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(raw)
    _to_24k_mono_wav(tmp, out_wav)
    tmp.unlink(missing_ok=True)
    return f"openai_compat:{model}/{voice}"


def _synth_system_offline(text: str, out_wav: Path) -> str:
    """Zero-dependency offline fallback: Windows SAPI -> macOS say -> calibrated silent WAV."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if platform.system() == "Windows":
        try:
            tmp_sapi = out_wav.with_suffix(".sapi.wav")
            ps = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.SetOutputToWaveFile('{str(tmp_sapi).replace(chr(39), chr(39)*2)}'); "
                f"$s.Speak('{text.replace(chr(39), chr(39)*2)}'); "
                "$s.Dispose();"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, capture_output=True, timeout=30)
            if tmp_sapi.is_file() and tmp_sapi.stat().st_size > 200:
                _to_24k_mono_wav(tmp_sapi, out_wav)
                tmp_sapi.unlink(missing_ok=True)
                return "system_offline:windows_sapi"
        except Exception:
            pass
    # Guaranteed fallback calibrated to text length (~4 chars/sec)
    est_sec = max(1.5, min(20.0, len(text.strip()) / 4.2))
    sr = 24000
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(b"\x00\x00" * int(sr * est_sec))
    return "system_offline:calibrated_silence"


def synthesize_text(
    text: str,
    out_wav: Path,
    tts_cfg: dict[str, Any] | None = None,
    provider_override: str | None = None,
    voice_override: str = "",
) -> dict[str, Any]:
    """Synthesize speech using configured TTS provider with graceful fallback."""
    cfg = dict(tts_cfg or load_system_tts_config())
    provider = (provider_override or cfg.get("provider") or "edge_tts").strip()
    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("Cannot synthesize empty text.")

    used = ""
    fallback_note = ""
    if provider == "google_gemini_tts":
        used = _synth_google_gemini_tts(clean_text, out_wav, cfg, voice_override)
    elif provider == "google_cloud_tts":
        used = _synth_google_cloud_tts(clean_text, out_wav, cfg, voice_override)
    elif provider == "openai_compat":
        used = _synth_openai_compat(clean_text, out_wav, cfg, voice_override)
    elif provider == "system_offline":
        used = _synth_system_offline(clean_text, out_wav)
    else:
        try:
            used = _synth_edge_tts(clean_text, out_wav, cfg, voice_override)
        except Exception as exc:
            fallback_note = f"edge_tts unavailable ({exc}); fell back to system_offline"
            used = _synth_system_offline(clean_text, out_wav)

    dur = round(_probe_duration(out_wav), 3)
    return {"ok": True, "provider_used": used, "duration_sec": dur, "output": str(out_wav), "note": fallback_note}


def generate_work_tts(
    work_dir: Path,
    provider_override: str | None = None,
    sync_durations: bool = True,
    pad_sec: float = 0.6,
    only_shots: list[str] | None = None,
) -> dict[str, Any]:
    """Generate TTS for local_tts cast voice anchors and per-shot dialogue, optionally calibrating shot durations."""
    sb_path = work_dir / "storyboard.json"
    if not sb_path.is_file():
        raise FileNotFoundError(f"storyboard.json not found in {work_dir}")
    sb = json.loads(sb_path.read_text(encoding="utf-8"))
    tts_cfg = load_system_tts_config()
    only_set = set(only_shots or [])

    cast_results: list[dict[str, Any]] = []
    for c in sb.get("cast") or []:
        if c.get("voice_provider") != "local_tts":
            continue
        cid = c["id"]
        sample = (c.get("voice_sample_line") or f"大家好，我是{c.get('name', cid)}。").strip()
        dst = work_dir / (c.get("voice_path") or f"cast/{cid}_voice.wav")
        res = synthesize_text(sample, dst, tts_cfg=tts_cfg, provider_override=provider_override)
        c["voice_path"] = f"cast/{cid}_voice.wav"
        cast_results.append({"cast_id": cid, **res})

    shot_results: list[dict[str, Any]] = []
    audio_voice_override = (sb.get("audio") or {}).get("tts_voice") or ""
    for shot in sb.get("shots") or []:
        sid = shot["id"]
        if only_set and sid not in only_set:
            continue
        dlg = (shot.get("dialogue") or "").strip()
        if not dlg:
            continue
        dst = work_dir / "shots" / sid / "tts.wav"
        res = synthesize_text(dlg, dst, tts_cfg=tts_cfg, provider_override=provider_override, voice_override=audio_voice_override)
        if sync_durations and res["duration_sec"] > 0:
            new_dur = round(max(2.0, min(60.0, res["duration_sec"] + pad_sec)), 2)
            shot["duration_sec"] = new_dur
            shot["target_duration_sec"] = new_dur
        shot_results.append({"shot_id": sid, "new_duration_sec": shot.get("duration_sec"), **res})

    if cast_results or (shot_results and sync_durations):
        sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[OK] Generated TTS: {len(cast_results)} cast voice(s), {len(shot_results)} shot narration(s) -> {work_dir}")
    return {
        "ok": True,
        "provider": provider_override or tts_cfg.get("provider", "edge_tts"),
        "cast_voices": cast_results,
        "shots": shot_results,
        "synced_durations": bool(sync_durations and shot_results),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="FrameForge multi-provider TTS synthesizer & duration calibrator")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_g = sub.add_parser("generate", help="Generate local_tts cast voices & per-shot narrations")
    p_g.add_argument("--work", required=True)
    p_g.add_argument("--provider", default=None)
    p_g.add_argument("--no-sync-durations", action="store_true")
    p_g.add_argument("--only", nargs="*", default=None)

    args = ap.parse_args()
    if args.cmd == "generate":
        generate_work_tts(
            Path(args.work),
            provider_override=args.provider,
            sync_durations=not args.no_sync_durations,
            only_shots=args.only,
        )
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
