# -*- coding: utf-8 -*-
"""Official Google Colab Runtime Proxy runner for FrameForge (zero third-party tunnel).

Supports:
  1. Upload cast images, keyframes, storyboard.json, and workflow templates via Colab runtime proxy PUT API
  2. Emit a self-contained remote batch script (/content/ff_work/run_local.py) that talks to 127.0.0.1:8188
  3. Resume completed shots & single-shot reroll (--only shot_XX --seed N)
  4. Poll remote state.json, download completed shots immediately, extract bootstrap_first cast voice samples,
     and refresh unified 4-tab output/studio.html (Tab 3) in real time.

Usage:
  python engines/colab_comfyui/official_proxy_runner.py upload --work works/my_drama --base <URL> --token <TOKEN> [--only shot_03] [--seed 42]
  python engines/colab_comfyui/official_proxy_runner.py sync   --work works/my_drama --base <URL> --token <TOKEN>
"""
from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPTS_DIR.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from preview import build_studio_html
from video_md import validate_storyboard

REMOTE_BGM_RUNNER_TEMPLATE = r'''
"""Standalone Phase -1 ACE-Step 1.5 BGM worker (runs in its own short-lived process).

Designed to run on L4 in parallel while Step B1 downloads the 37 GB MiniMax-H3 models,
then exit cleanly so Linux/CUDA reclaims 100% VRAM before ComfyUI loads MiniMax-H3.
"""
import json, os, random, shutil, subprocess, sys, time
from pathlib import Path

WORK = Path("/content/ff_work")
BGM_OUT = WORK / "bgm"
BGM_OUT.mkdir(parents=True, exist_ok=True)
STATE_PATH = WORK / "state.json"

cfg = json.loads((WORK / "job_config.json").read_text(encoding="utf-8"))
sb = json.loads((WORK / "storyboard.json").read_text(encoding="utf-8"))
only_bgm = set(cfg.get("only_bgm") or [])
override_seed = cfg.get("override_seed")
phase_mode = cfg.get("phase", "all")

state = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.is_file() else {}
state.setdefault("bgm", {})
state.setdefault("voices", {})
state.setdefault("shots", {})
state["phase"] = "bgm_gen"
if phase_mode == "bgm":
    state["done"] = False
    state["error"] = ""

def save():
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

save()

shot_dur_map = {s["id"]: float(s.get("duration_sec", 6.0)) for s in sb.get("shots", [])}
acestep_segs = [
    seg for seg in sb.get("bgm_segments", [])
    if seg.get("provider") == "colab_acestep"
    and (not only_bgm or seg["id"] in only_bgm)
]
flash_segs = [
    seg for seg in sb.get("bgm_segments", [])
    if seg.get("provider") == "colab_acemusic_flash"
    and (not only_bgm or seg["id"] in only_bgm)
]
vr_cfg = (sb.get("audio") or {}).get("vocal_remix") or {}
vr_provider = vr_cfg.get("provider", "colab_acemusic_flash_orig_inst")
only_cover = bool(cfg.get("only_cover"))
_CLOUD_COVER_PROVIDERS = (
    "colab_acemusic_flash_orig_inst",
    "colab_soulx_singer_cover",
    "colab_acemusic_flash_cover",
    "colab_acemusic_flash_song",
    "colab_acestep_cover",
)
needs_cover = (
    bool(vr_cfg.get("enabled"))
    and vr_provider in _CLOUD_COVER_PROVIDERS
    and (only_cover or cfg.get("force") or not (WORK / "audio" / "cover_song.wav").is_file())
)

if not acestep_segs and not flash_segs and not needs_cover:
    if phase_mode == "bgm":
        state["phase"] = "bgm_done"
        state["done"] = True
        save()
    sys.exit(0)

def _clean_env() -> dict:
    env = os.environ.copy()
    env["MPLBACKEND"] = "Agg"
    return env

def _ensure_uv() -> str:
    uv_bin = shutil.which("uv")
    if not uv_bin:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)
        uv_bin = shutil.which("uv") or "uv"
    return uv_bin

def _ensure_acestep15_python() -> str:
    """Install real ACE-Music/ACE-Step-1.5 in an isolated Python 3.11 uv venv."""
    repo = Path("/content/ACE-Step-1.5")
    venv_py = repo / ".venv" / "bin" / "python"
    if not (repo / "pyproject.toml").is_file():
        subprocess.run(
            ["git", "clone", "--depth", "1", "https://github.com/ACE-Music/ACE-Step-1.5.git", str(repo)],
            check=True,
        )
    if not venv_py.is_file():
        uv_bin = _ensure_uv()
        subprocess.run([uv_bin, "sync", "--python", "3.11"], cwd=str(repo), check=True)
    # Prevent fp16 NaN overflow on pre-Ampere GPUs (e.g. T4) where bfloat16 is unsupported
    orch = repo / "acestep" / "core" / "generation" / "handler" / "init_service_orchestrator.py"
    if orch.is_file():
        txt = orch.read_text(encoding="utf-8")
        if "self.dtype = torch.float16" in txt:
            orch.write_text(txt.replace("self.dtype = torch.float16", "self.dtype = torch.float32", 1), encoding="utf-8")
    return str(venv_py)

def _run_acestep15_job(job_payload: dict) -> None:
    venv_py = _ensure_acestep15_python()
    job_file = WORK / "_acestep15_job.json"
    job_file.write_text(json.dumps(job_payload, ensure_ascii=False), encoding="utf-8")
    runner = WORK / "_run_acestep15_worker.py"
    runner.write_text(
        "import json, os, shutil, sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, '/content/ACE-Step-1.5')\n"
        "from acestep.handler import AceStepHandler\n"
        "from acestep.llm_inference import LLMHandler\n"
        "from acestep.inference import GenerationParams, GenerationConfig, generate_music\n"
        "job = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
        "save_dir = Path('/content/acestep15_out')\n"
        "save_dir.mkdir(parents=True, exist_ok=True)\n"
        "dit = AceStepHandler()\n"
        "msg, ok = dit.initialize_service(project_root='/content/ACE-Step-1.5', config_path='acestep-v15-turbo', device='auto', offload_to_cpu=False)\n"
        "if not ok:\n"
        "    raise RuntimeError(f'ACE-Step 1.5 DiT init failed: {msg}')\n"
        "llm = LLMHandler()\n"
        "for item in job['tasks']:\n"
        "    kwargs = dict(\n"
        "        task_type=item.get('task_type', 'text2music'),\n"
        "        caption=item.get('caption', ''),\n"
        "        lyrics=item.get('lyrics', '[inst]'),\n"
        "        instrumental=bool(item.get('instrumental', False)),\n"
        "        vocal_language=item.get('vocal_language', 'zh'),\n"
        "        duration=float(item.get('duration', 30.0)),\n"
        "        inference_steps=int(item.get('inference_steps', 8)),\n"
        "        guidance_scale=float(item.get('guidance_scale', 1.0)),\n"
        "        thinking=False,\n"
        "        use_cot_metas=False,\n"
        "        use_cot_caption=False,\n"
        "        use_cot_lyrics=False,\n"
        "        use_cot_language=False,\n"
        "        seed=int(item.get('seed', 42)),\n"
        "    )\n"
        "    if item.get('src_audio'):\n"
        "        kwargs['src_audio'] = item['src_audio']\n"
        "        kwargs['audio_cover_strength'] = float(item.get('audio_cover_strength', 0.8))\n"
        "    if item.get('repainting_start') is not None and item.get('repainting_end') is not None:\n"
        "        kwargs['repainting_start'] = float(item['repainting_start'])\n"
        "        kwargs['repainting_end'] = float(item['repainting_end'])\n"
        "    params = GenerationParams(**kwargs)\n"
        "    cfg_g = GenerationConfig(batch_size=1, use_random_seed=False, seeds=[int(item.get('seed', 42))], audio_format='wav')\n"
        "    res = generate_music(dit, llm, params=params, config=cfg_g, save_dir=str(save_dir))\n"
        "    if not res.success or not res.audios:\n"
        "        raise RuntimeError(f\"ACE-Step 1.5 failed: {getattr(res, 'error', 'unknown')}\")\n"
        "    shutil.copy2(res.audios[0]['path'], item['dst'])\n",
        encoding="utf-8",
    )
    subprocess.run([venv_py, str(runner), str(job_file)], cwd="/content/ACE-Step-1.5", env=_clean_env(), check=True)

def _stop_acemusic_server(am_cli: str | None) -> None:
    """Release ~20 GB VRAM held by ACE-Music-V1-Flash background vLLM server before MiniMax-H3."""
    if am_cli:
        subprocess.run([am_cli, "stop"], check=False, capture_output=True)
    subprocess.run(["pkill", "-f", "acemusic"], check=False, capture_output=True)

def _ensure_acemusic_cli(need_sheetsage2: bool = False) -> str:
    env_path = os.environ.get("PATH", "")
    local_bin = str(Path.home() / ".local" / "bin")
    cargo_bin = str(Path.home() / ".cargo" / "bin")
    for extra_b in (local_bin, cargo_bin):
        if extra_b not in env_path:
            os.environ["PATH"] = f"{extra_b}:{os.environ.get('PATH', '')}"
    cli = shutil.which("acemusic")
    if not cli:
        subprocess.run(
            ["bash", "-lc", "curl -fsSL https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/install.sh | sh"],
            check=True,
        )
        cli = shutil.which("acemusic") or str(Path.home() / ".local" / "bin" / "acemusic")
    if need_sheetsage2:
        marker = WORK / ".sheetsage2_ready"
        if not marker.is_file():
            subprocess.run([cli, "download", "--sheetsage2"], env=_clean_env(), check=True)
            subprocess.run([cli, "setup", "--sheetsage2"], env=_clean_env(), check=True)
            marker.write_text("ok", encoding="utf-8")
    return cli

def _ensure_soulx_python() -> tuple[str, Path]:
    """Install Soul-AILab/SoulX-Singer + pypinyin + demucs in an isolated Python 3.10 uv venv."""
    sx_repo = Path("/content/SoulX-Singer")
    if not (sx_repo / "cli" / "inference.py").is_file():
        subprocess.run(
            ["git", "clone", "--depth", "1", "https://github.com/Soul-AILab/SoulX-Singer.git", str(sx_repo)],
            check=True,
        )
    sx_venv = Path("/content/venv_soulx")
    sx_py = sx_venv / "bin" / "python"
    if not sx_py.is_file():
        uv_bin = _ensure_uv()
        subprocess.run([uv_bin, "venv", "--python", "3.10", str(sx_venv)], check=True)
        subprocess.run([uv_bin, "pip", "install", "--python", str(sx_py), "-r", str(sx_repo / "requirements.txt"), "pypinyin", "demucs", "huggingface_hub"], check=True)
    sx_ckpt = sx_repo / "pretrained_models" / "SoulX-Singer"
    sx_prep = sx_repo / "pretrained_models" / "SoulX-Singer-Preprocess"
    if not (sx_ckpt / "model.pt").is_file() or not sx_prep.is_dir():
        subprocess.run(
            [
                str(sx_py), "-c",
                "from huggingface_hub import snapshot_download; "
                f"snapshot_download('Soul-AILab/SoulX-Singer', local_dir={str(sx_ckpt)!r}); "
                f"snapshot_download('Soul-AILab/SoulX-Singer-Preprocess', local_dir={str(sx_prep)!r})"
            ],
            env=_clean_env(),
            check=True,
        )
    return str(sx_py), sx_repo

am_cli_used = None
try:
    # ---------- Real ACE-Step 1.5 Turbo BGM Segments (7-10s fast instrumental) ----------
    acestep_todo = []
    for seg in acestep_segs:
        sid = seg["id"]
        dst = BGM_OUT / f"{sid}.wav"
        if dst.is_file() and sid not in only_bgm and not cfg.get("force"):
            state["bgm"][sid] = {"status": "reused", "remote_file": f"content/ff_work/bgm/{sid}.wav"}
            save()
            continue

        covered_dur = sum(shot_dur_map.get(sh, 6.0) for sh in seg.get("shots", []))
        target_dur = max(12.0, min(180.0, covered_dur + 4.0))
        moods = ", ".join(seg.get("mood") or [])
        desc = (seg.get("description") or "").strip()
        prompt = f"instrumental background music, no vocals, {moods}, {desc}".strip(", ")
        seed = int(override_seed) if override_seed is not None else random.randint(0, 2**31 - 1)
        state["bgm"][sid] = {"status": "running", "engine": "ace_step_15_turbo", "seed": seed, "duration_sec": round(target_dur, 1)}
        save()
        acestep_todo.append({
            "sid": sid,
            "task_type": "text2music",
            "caption": prompt,
            "lyrics": "[inst]",
            "instrumental": True,
            "duration": target_dur,
            "seed": seed,
            "dst": str(dst),
        })

    if acestep_todo:
        t0 = time.time()
        _run_acestep15_job({"tasks": acestep_todo})
        per_elapsed = round((time.time() - t0) / max(1, len(acestep_todo)), 1)
        for item in acestep_todo:
            sid = item["sid"]
            state["bgm"][sid] = {
                "status": "done",
                "engine": "ace_step_15_turbo",
                "seed": item["seed"],
                "duration_sec": round(item["duration"], 1),
                "elapsed_sec": per_elapsed,
                "remote_file": f"content/ff_work/bgm/{sid}.wav",
            }
        save()

    # ---------- ACE-Music-V1-Flash BGM Segments (48kHz Stereo, Qwen3.5-2B Looped Transformer + DiT) ----------
    if flash_segs:
        am_cli = _ensure_acemusic_cli(need_sheetsage2=False)
        am_cli_used = am_cli
        for seg in flash_segs:
            sid = seg["id"]
            dst = BGM_OUT / f"{sid}.wav"
            if dst.is_file() and sid not in only_bgm and not cfg.get("force"):
                state["bgm"][sid] = {"status": "reused", "remote_file": f"content/ff_work/bgm/{sid}.wav"}
                save()
                continue
            covered_dur = sum(shot_dur_map.get(sh, 6.0) for sh in seg.get("shots", []))
            target_dur = max(12.0, min(180.0, covered_dur + 4.0))
            moods = ", ".join(seg.get("mood") or [])
            desc = (seg.get("description") or "").strip()
            prompt = f"instrumental background music, no vocals, {moods}, {desc}".strip(", ")
            seed = int(override_seed) if override_seed is not None else random.randint(0, 2**31 - 1)
            state["bgm"][sid] = {"status": "running", "engine": "ace_music_v1_flash", "seed": seed, "duration_sec": round(target_dur, 1)}
            save()
            t0 = time.time()
            tmp_flac = BGM_OUT / f"{sid}_flash.flac"
            subprocess.run(
                [am_cli, "run", prompt, "--duration", str(int(round(target_dur))), "--seed", str(seed), "-o", str(tmp_flac)],
                env=_clean_env(),
                check=True,
            )
            subprocess.run(["ffmpeg", "-y", "-i", str(tmp_flac), "-ar", "48000", "-ac", "2", str(dst)], check=True, capture_output=True)
            state["bgm"][sid] = {
                "status": "done",
                "engine": "ace_music_v1_flash",
                "seed": seed,
                "duration_sec": round(target_dur, 1),
                "elapsed_sec": round(time.time() - t0, 1),
                "remote_file": f"content/ff_work/bgm/{sid}.wav",
            }
            save()

    # ---------- Parody / Cover Vocal Remix (SoulX-Singer OR ACE-Music-V1-Flash + Cloud L4 Demucs) ----------
    if needs_cover:
        AUDIO_OUT = WORK / "audio"
        AUDIO_OUT.mkdir(parents=True, exist_ok=True)
        src_song = AUDIO_OUT / "source_song.wav"
        cover_dst = AUDIO_OUT / "cover_song.wav"
        cover_vocals = AUDIO_OUT / "cover_vocals.wav"
        if vr_provider != "colab_acemusic_flash_song":
            if not src_song.is_file():
                raise RuntimeError("Vocal remix enabled but /content/ff_work/audio/source_song.wav was not uploaded")
            # Probe source song duration
            pr_dur = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nk=1:nw=1", str(src_song)],
                check=True, capture_output=True, text=True,
            )
            song_dur = max(10.0, min(240.0, float(pr_dur.stdout.strip() or 30.0)))
        else:
            total_sb_dur = sum(shot_dur_map.values()) if shot_dur_map else 0.0
            song_dur = max(12.0, min(240.0, float(vr_cfg.get("target_duration_sec") or total_sb_dur or 45.0)))
        c_seed = int(override_seed) if override_seed is not None else (
            int(vr_cfg["seed"]) if int(vr_cfg.get("seed", -1)) >= 0 else random.randint(0, 2**31 - 1)
        )
        ref_strength = float(vr_cfg.get("ref_audio_strength", 0.8))
        style_p = (vr_cfg.get("style_prompt") or "expressive studio lead vocal, crisp diction, well-balanced mix").strip()
        lyrics_txt = (vr_cfg.get("lyrics") or "[inst]").strip()
        r_start = vr_cfg.get("repaint_start")
        r_end = vr_cfg.get("repaint_end")

        state["phase"] = "vocal_remix"
        state["vocal_remix"] = {"status": "running", "engine": vr_provider, "seed": c_seed, "duration_sec": round(song_dur, 1)}
        save()
        t_vr = time.time()

        if vr_provider == "colab_soulx_singer_cover":
            # 1) Isolated Python 3.10 SoulX-Singer venv + Demucs lossless vocal/instrumental separation
            sx_py, sx_repo = _ensure_soulx_python()
            orig_sep = AUDIO_OUT / "soulx_demucs"
            subprocess.run(
                [sx_py, "-m", "demucs", "--two-stems=vocals", "-o", str(orig_sep), str(src_song)],
                env=_clean_env(),
                check=True, capture_output=True,
            )
            orig_vocals = next(iter(orig_sep.rglob("vocals.wav")), None)
            orig_inst = next(iter(orig_sep.rglob("no_vocals.wav")), None)
            if not orig_vocals or not orig_inst:
                raise RuntimeError("SoulX-Singer Demucs stem separation failed to produce vocals.wav / no_vocals.wav")

            # 2) Official preprocess.pipeline (--midi_transcribe True, MPLBACKEND=Agg so NoteTranscriber loads!)
            sx_work = AUDIO_OUT / "soulx_work"
            sx_work.mkdir(parents=True, exist_ok=True)
            prep_dir = sx_work / "prep"
            subprocess.run(
                [
                    sx_py, "-m", "preprocess.pipeline",
                    "--audio_path", str(orig_vocals),
                    "--save_dir", str(prep_dir),
                    "--language", "Mandarin",
                    "--vocal_sep", "False",
                    "--midi_transcribe", "True",
                ],
                cwd=str(sx_repo),
                env=_clean_env(),
                check=True,
            )
            orig_meta = next(iter(prep_dir.rglob("metadata.json")), None)
            if not orig_meta:
                raise RuntimeError("SoulX-Singer preprocess.pipeline did not produce metadata.json")

            # 3) Melisma-preserving lyric + phoneme replacement (preserves <SP>/<AP> and held-note repeated chars)
            target_meta = sx_work / "target_metadata.json"
            (sx_work / "new_lyrics.txt").write_text(lyrics_txt, encoding="utf-8")
            swap_script = sx_work / "swap_lyrics.py"
            swap_script.write_text(
                "import json, re, sys\n"
                "from pathlib import Path\n"
                "from pypinyin import pinyin, Style\n"
                "orig_meta_p, lyr_p, phoneset_p, out_meta_p = map(Path, sys.argv[1:5])\n"
                "meta = json.loads(orig_meta_p.read_text(encoding='utf-8'))\n"
                "ps_raw = json.loads(phoneset_p.read_text(encoding='utf-8'))\n"
                "valid_phones = set(ps_raw.keys() if isinstance(ps_raw, dict) else ps_raw)\n"
                "raw_lyr = lyr_p.read_text(encoding='utf-8')\n"
                "raw_lyr = re.sub(r'\\[[^\\]]*\\]', '', raw_lyr)\n"
                "new_chars = [c for c in raw_lyr if '\\u4e00' <= c <= '\\u9fff']\n"
                "def char_to_phone(ch, fallback):\n"
                "    py = pinyin(ch, style=Style.TONE3, neutral_tone_with_five=True)[0][0]\n"
                "    py = re.sub(r'[^a-z0-9]', '', py.lower().replace('ü', 'v').replace('u:', 'v'))\n"
                "    for cand in (f'zh_{py}', f'zh_{py[:-1]}' if py and py[-1].isdigit() else f'zh_{py}'):\n"
                "        if cand in valid_phones:\n"
                "            return cand\n"
                "    return fallback\n"
                "ci = 0\n"
                "for seg in (meta if isinstance(meta, list) else []):\n"
                "    if not isinstance(seg, dict) or 'text' not in seg:\n"
                "        continue\n"
                "    toks = str(seg.get('text', '')).split()\n"
                "    ph_raw = seg.get('phoneme', '')\n"
                "    ph_list = ph_raw.split() if isinstance(ph_raw, str) else list(ph_raw)\n"
                "    new_toks, new_phs = [], []\n"
                "    prev_orig, prev_mapped = None, None\n"
                "    for idx, tk in enumerate(toks):\n"
                "        orig_ph = ph_list[idx] if idx < len(ph_list) else '<SP>'\n"
                "        if tk in ('<SP>', '<AP>', '<sp>', '<ap>'):\n"
                "            new_toks.append(tk)\n"
                "            new_phs.append(orig_ph)\n"
                "            continue\n"
                "        if tk == prev_orig and prev_mapped is not None:\n"
                "            ch = prev_mapped\n"
                "        elif ci < len(new_chars):\n"
                "            ch = new_chars[ci]\n"
                "            ci += 1\n"
                "        else:\n"
                "            ch = tk\n"
                "        prev_orig, prev_mapped = tk, ch\n"
                "        new_toks.append(ch)\n"
                "        new_phs.append(char_to_phone(ch, orig_ph))\n"
                "    seg['text'] = ' '.join(new_toks)\n"
                "    seg['phoneme'] = ' '.join(new_phs) if isinstance(ph_raw, str) else new_phs\n"
                "out_meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')\n"
                "print(f'[SoulX-Singer] Aligned {ci}/{len(new_chars)} lyric chars')\n",
                encoding="utf-8",
            )
            phoneset_path = sx_repo / "soulxsinger" / "utils" / "phoneme" / "phone_set.json"
            subprocess.run(
                [sx_py, str(swap_script), str(orig_meta), str(sx_work / "new_lyrics.txt"), str(phoneset_path), str(target_meta)],
                env=_clean_env(),
                check=True,
            )

            # 4) Choose reference prompt audio (explicit voice_ref.wav OR longest clean vocal segment)
            voice_ref = AUDIO_OUT / "voice_ref.wav"
            if voice_ref.is_file():
                prep_p = sx_work / "prep_prompt"
                subprocess.run(
                    [
                        sx_py, "-m", "preprocess.pipeline",
                        "--audio_path", str(voice_ref),
                        "--save_dir", str(prep_p),
                        "--language", "Mandarin",
                        "--vocal_sep", "False",
                        "--midi_transcribe", "True",
                    ],
                    cwd=str(sx_repo),
                    env=_clean_env(),
                    check=True,
                )
                prompt_audio = str(voice_ref)
                prompt_meta = str(next(iter(prep_p.rglob("metadata.json"))))
            else:
                seg_wavs = sorted(prep_dir.rglob("vocal_*.wav"), key=lambda p: p.stat().st_size, reverse=True)
                prompt_audio = str(seg_wavs[0]) if seg_wavs else str(orig_vocals)
                prompt_meta = str(orig_meta)

            # 5) Official cli.inference --control melody
            sx_out = sx_work / "out"
            sx_out.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [
                    sx_py, "-m", "cli.inference",
                    "--control", "melody",
                    "--phoneset_path", str(phoneset_path),
                    "--prompt_audio", prompt_audio,
                    "--prompt_meta", prompt_meta,
                    "--target_meta", str(target_meta),
                    "--output_dir", str(sx_out),
                ],
                cwd=str(sx_repo),
                env=_clean_env(),
                check=True,
            )
            synth_voc = next(iter(sx_out.rglob("*.wav")), None)
            if not synth_voc:
                raise RuntimeError("SoulX-Singer inference finished without producing a .wav vocal track")
            shutil.copy2(str(synth_voc), str(cover_vocals))
            # 6) Mix new dry vocals cleanly back onto 100% lossless original instrumental (normalize=0 + limiter!)
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(orig_inst), "-i", str(cover_vocals),
                    "-filter_complex", "[0:a]volume=0.88[inst];[1:a]volume=0.95[voc];[inst][voc]amix=inputs=2:duration=longest:dropout_transition=2:normalize=0,alimiter=limit=0.96:attack=5:release=50[out]",
                    "-map", "[out]", "-ar", "48000", "-ac", "2", str(cover_dst),
                ],
                check=True, capture_output=True,
            )
            vocals_ok = True
        elif vr_provider == "colab_acemusic_flash_orig_inst":
            # S-Tier Scheme 2: Flash cover vocals (htdemucs_ft) + RoFormer full-bodied original instrumental + auto beat alignment + normalize=0 full-level mix
            am_cli = _ensure_acemusic_cli(need_sheetsage2=True)
            am_cli_used = am_cli
            lyr_file = AUDIO_OUT / "cover_lyrics.txt"
            lyr_file.write_text(lyrics_txt, encoding="utf-8")
            tmp_cov = AUDIO_OUT / "cover_song_flash.flac"
            flash_full = AUDIO_OUT / "cover_song_flash_full.wav"
            subprocess.run(
                [
                    am_cli, "run", style_p,
                    "--cover", str(src_song),
                    "--lyrics-file", str(lyr_file),
                    "--duration", str(int(round(song_dur))),
                    "--seed", str(c_seed),
                    "-o", str(tmp_cov),
                ],
                env=_clean_env(),
                check=True,
            )
            subprocess.run(["ffmpeg", "-y", "-i", str(tmp_cov), "-ar", "48000", "-ac", "2", str(flash_full)], check=True, capture_output=True)
            # Immediately release ~20 GB VRAM held by Flash vLLM server before RoFormer + htdemucs_ft
            _stop_acemusic_server(am_cli_used)
            am_cli_used = None

            # 1) Separate original song with Mel-Band RoFormer Karaoke (or BS-RoFormer) to keep full instrumental harmonics/harmonies
            try:
                import audio_separator  # noqa: F401
            except ImportError:
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "audio-separator", "onnxruntime-gpu"], check=True)
            from audio_separator.separator import Separator
            rof_dir = AUDIO_OUT / "roformer_orig"
            rof_dir.mkdir(parents=True, exist_ok=True)
            rof_choice = str(vr_cfg.get("roformer_model") or "mel_band_roformer_karaoke").strip()
            rof_ckpt = (
                "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
                if rof_choice == "bs_roformer"
                else "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt"
            )
            sep_rof = Separator(output_dir=str(rof_dir), output_format="WAV")
            sep_rof.load_model(model_filename=rof_ckpt)
            rof_files = [rof_dir / Path(f).name for f in sep_rof.separate(str(src_song))]
            orig_inst = next((p for p in rof_files if p.is_file() and "(vocals)" not in p.name.lower()), None)
            orig_voc = next((p for p in rof_files if p.is_file() and "(vocals)" in p.name.lower()), None)
            if not orig_inst or not orig_voc:
                raise RuntimeError(f"RoFormer separation did not produce instrumental & vocals stems: {rof_files}")

            # 2) Extract studio-clean dry vocals from Flash cover via 4-bag htdemucs_ft
            if shutil.which("demucs") is None:
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "demucs", "soundfile", "torchcodec"], check=True)
            fl_sep = AUDIO_OUT / "flash_htdemucs_ft"
            subprocess.run(
                [sys.executable, "-m", "demucs", "-n", "htdemucs_ft", "--two-stems=vocals", "--shifts", "2", "-o", str(fl_sep), str(flash_full)],
                env=_clean_env(),
                check=True, capture_output=True,
            )
            flash_voc = next(iter(fl_sep.rglob("vocals.wav")), None)
            if not flash_voc:
                raise RuntimeError("htdemucs_ft failed to extract vocals.wav from Flash cover")

            # 3) Automatic onset cross-correlation offset & drift alignment (pure NumPy, 10ms resolution)
            import numpy as _np
            def _load_mono_44k(p):
                raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-f", "f32le", "-acodec", "pcm_f32le", "-ar", "44100", "-ac", "1", "-"], check=True, capture_output=True).stdout
                return _np.frombuffer(raw, dtype=_np.float32)
            def _onset_env(x, hop=441):
                nf = len(x) // hop
                fr = x[:nf * hop].reshape(nf, hop)
                rms = _np.sqrt(_np.mean(fr * fr, axis=1) + 1e-10)
                diff = _np.maximum(0.0, _np.diff(rms, prepend=rms[0]))
                e = rms + 2.0 * diff
                return (e - e.mean()) / (e.std() + 1e-8)
            def _best_lag_ms(r_e, t_e, max_lag=250):
                n = min(len(r_e), len(t_e))
                r_e, t_e = r_e[:n], t_e[:n]
                bl, bc = 0, -1e9
                for lg in range(-max_lag, max_lag + 1):
                    c = float(_np.dot(r_e[lg:], t_e[:n - lg]) / max(1, n - lg)) if lg >= 0 else float(_np.dot(r_e[:n + lg], t_e[-lg:]) / max(1, n + lg))
                    if c > bc:
                        bc, bl = c, lg
                return bl * 10.0, bc

            eo = _onset_env(_load_mono_44k(orig_voc))
            ef = _onset_env(_load_mono_44k(flash_voc))
            lag_full, _ = _best_lag_ms(eo, ef)
            mid_idx = min(len(eo), len(ef)) // 2
            lag_h1, _ = _best_lag_ms(eo[:mid_idx], ef[:mid_idx], max_lag=200)
            lag_h2, _ = _best_lag_ms(eo[mid_idx:], ef[mid_idx:], max_lag=200)
            drift_ms = lag_h2 - lag_h1
            half_ms = max(1000.0, mid_idx * 10.0)
            af_parts = ["highpass=f=85"]
            if 80.0 <= abs(drift_ms) <= 1500.0:
                t_ratio = max(0.92, min(1.08, 1.0 / (1.0 + (drift_ms / half_ms))))
                af_parts.append(f"rubberband=tempo={t_ratio:.5f}")
                adj_lag = lag_h1
            else:
                adj_lag = lag_full
            if adj_lag > 5.0:
                d_ms = int(round(adj_lag))
                af_parts.append(f"adelay={d_ms}|{d_ms}")
            elif adj_lag < -5.0:
                af_parts.append(f"atrim=start={abs(adj_lag)/1000.0:.4f},asetpts=PTS-STARTPTS")
            print(f"[Flash+RoFormer] Alignment: offset={adj_lag:+.0f}ms, drift={drift_ms:+.0f}ms, model={rof_ckpt}")

            subprocess.run(["ffmpeg", "-y", "-i", str(flash_voc), "-af", ",".join(af_parts), "-ar", "48000", "-ac", "2", str(cover_vocals)], check=True, capture_output=True)
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(orig_inst), "-i", str(cover_vocals),
                    "-filter_complex", "[0:a]volume=0.88[inst];[1:a]volume=0.95[voc];[inst][voc]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.96:attack=5:release=50[out]",
                    "-map", "[out]", "-ar", "48000", "-ac", "2", str(cover_dst),
                ],
                check=True, capture_output=True,
            )
            vocals_ok = True
        elif vr_provider == "colab_acemusic_flash_song":
            # Mode 3: From-scratch original song generation via ACE-Music-V1-Flash (48kHz stereo)
            am_cli = _ensure_acemusic_cli(need_sheetsage2=False)
            am_cli_used = am_cli
            lyr_file = AUDIO_OUT / "cover_lyrics.txt"
            lyr_file.write_text(lyrics_txt, encoding="utf-8")
            tmp_song = AUDIO_OUT / "original_song_flash.flac"
            subprocess.run(
                [
                    am_cli, "run", style_p,
                    "--lyrics-file", str(lyr_file),
                    "--duration", str(int(round(song_dur))),
                    "--seed", str(c_seed),
                    "-o", str(tmp_song),
                ],
                env=_clean_env(),
                check=True,
            )
            subprocess.run(["ffmpeg", "-y", "-i", str(tmp_song), "-ar", "48000", "-ac", "2", str(cover_dst)], check=True, capture_output=True)
            _stop_acemusic_server(am_cli_used)
            am_cli_used = None
        elif vr_provider == "colab_acemusic_flash_cover":
            am_cli = _ensure_acemusic_cli(need_sheetsage2=True)
            am_cli_used = am_cli
            lyr_file = AUDIO_OUT / "cover_lyrics.txt"
            lyr_file.write_text(lyrics_txt, encoding="utf-8")
            tmp_cov = AUDIO_OUT / "cover_song_flash.flac"
            subprocess.run(
                [
                    am_cli, "run", style_p,
                    "--cover", str(src_song),
                    "--lyrics-file", str(lyr_file),
                    "--duration", str(int(round(song_dur))),
                    "--seed", str(c_seed),
                    "-o", str(tmp_cov),
                ],
                env=_clean_env(),
                check=True,
            )
            subprocess.run(["ffmpeg", "-y", "-i", str(tmp_cov), "-ar", "48000", "-ac", "2", str(cover_dst)], check=True, capture_output=True)
            # Free ~20 GB VRAM held by Flash vLLM server immediately before Demucs / MiniMax-H3
            _stop_acemusic_server(am_cli_used)
            am_cli_used = None
        else:
            # Legacy fallback: real ACE-Step 1.5 Turbo task_type="cover" / "repaint"
            task_item = {
                "task_type": "repaint" if (r_start is not None and r_end is not None and float(r_end) > float(r_start)) else "cover",
                "src_audio": str(src_song),
                "caption": style_p,
                "lyrics": lyrics_txt,
                "duration": song_dur,
                "audio_cover_strength": ref_strength,
                "seed": c_seed,
                "dst": str(cover_dst),
            }
            if r_start is not None and r_end is not None and float(r_end) > float(r_start):
                task_item["repainting_start"] = float(r_start)
                task_item["repainting_end"] = float(r_end)
            _run_acestep15_job({"tasks": [task_item]})

        # Extract clean vocals stem from the new cover/original song on GPU (~3-5s) for H3 lip-sync!
        if vr_provider not in ("colab_soulx_singer_cover", "colab_acemusic_flash_orig_inst"):
            vocals_ok = False
            try:
                if shutil.which("demucs") is None:
                    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "demucs"], check=True)
                sep_out = AUDIO_OUT / "demucs_out"
                subprocess.run(
                    [sys.executable, "-m", "demucs", "--two-stems=vocals", "-o", str(sep_out), str(cover_dst)],
                    check=True, capture_output=True,
                )
                found_v = list(sep_out.rglob("vocals.wav"))
                if found_v:
                    shutil.copy2(str(found_v[0]), str(cover_vocals))
                    vocals_ok = True
            except Exception as derr:
                print(f"[vocal_remix] cloud demucs stem extraction skipped: {derr}")

        state["vocal_remix"] = {
            "status": "done",
            "seed": c_seed,
            "duration_sec": round(song_dur, 1),
            "elapsed_sec": round(time.time() - t_vr, 1),
            "remote_file": "content/ff_work/audio/cover_song.wav",
            "vocals_remote_file": "content/ff_work/audio/cover_vocals.wav" if vocals_ok else "",
        }
        save()

    if phase_mode == "bgm":
        state["phase"] = "bgm_done"
        state["done"] = True
        save()
except Exception as e:
    state["error"] = f"BGM error: {e}"
    if phase_mode == "bgm":
        state["done"] = True
    save()
    raise
finally:
    if am_cli_used:
        _stop_acemusic_server(am_cli_used)
'''.lstrip()

REMOTE_RUNNER_TEMPLATE = r'''
import copy, json, random, shutil, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

WORK = Path("/content/ff_work")
COMFY_IN = Path("/content/ComfyUI/input")
COMFY_OUT = Path("/content/ComfyUI/output")
STATE_PATH = WORK / "state.json"

cfg = json.loads((WORK / "job_config.json").read_text(encoding="utf-8"))
sb = json.loads((WORK / "storyboard.json").read_text(encoding="utf-8"))
wf_ref_tpl = json.loads((WORK / "h3_ref2va.json").read_text(encoding="utf-8"))
wf_ext_tpl = json.loads((WORK / "h3_motion_extend.json").read_text(encoding="utf-8"))
_wf_db_path = WORK / "workflow_templates.json"
wf_templates_db = {}
if _wf_db_path.is_file():
    try:
        _raw_db = json.loads(_wf_db_path.read_text(encoding="utf-8"))
        _items = _raw_db.get("workflow_templates", []) if isinstance(_raw_db, dict) else _raw_db
        wf_templates_db = {t["id"]: t for t in _items if isinstance(t, dict) and t.get("id")}
    except Exception:
        wf_templates_db = {}

phase_mode = cfg.get("phase", "all")  # all | bgm | audio | shots
only_shots = set(cfg.get("only_shots") or [])
only_voices = set(cfg.get("only_voices") or [])
only_bgm = set(cfg.get("only_bgm") or [])
override_seed = cfg.get("override_seed")
skip_shots = set(cfg.get("skip_shots") or [])

prev_state = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.is_file() else {}
state = {
    "phase": "init",
    "done": False,
    "error": "",
    "bgm": prev_state.get("bgm", {}),
    "voices": prev_state.get("voices", {}),
    "shots": prev_state.get("shots", {}),
}
def save():
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
save()

def build_wf(shot, primary_img, extra_refs, ref_audios, drive_video=None, last_frame=None, audio_guide=None, lock_first_frame=False):
    import re as _re
    def _align_h3_frames(seconds: float, fps: int = 24) -> int:
        raw = max(22, int(round(float(seconds) * int(fps))))
        k = max(1, int(round((raw - 5) / 17.0)))
        return 17 * k + 5
    def _calc_target_dims(sb_res, mp: float):
        import math as _math
        rw = max(64, int((sb_res or {}).get("width") or 1344))
        rh = max(64, int((sb_res or {}).get("height") or 768))
        aspect = rw / float(rh)
        target_px = max(250_000.0, float(mp) * 1_000_000.0)
        h = int(round(_math.sqrt(target_px / aspect) / 32.0)) * 32
        w = int(round((h * aspect) / 32.0)) * 32
        return max(256, w), max(256, h)
    QUALITY_PRESETS = {
        "fast_preview": {"steps": 6, "cfg": 1, "sampler_name": "res_multistep", "scheduler": "simple", "megapixels": 0.6, "use_sparse_attn": True, "sparse_start_percent": 0.2},
        "balanced_cinema": {"steps": 8, "cfg": 1, "sampler_name": "er_sde", "scheduler": "simple", "megapixels": 1.03, "use_sparse_attn": True, "sparse_start_percent": 0.2},
        "official_hq_768p": {"steps": 8, "cfg": 1, "sampler_name": "res_multistep", "scheduler": "simple", "megapixels": 1.03, "use_sparse_attn": False, "sparse_start_percent": 1.0, "auto_workflow": "h3_official_turbo8_hd"},
        "action_hq": {"steps": 10, "cfg": 1, "sampler_name": "er_sde", "scheduler": "simple", "megapixels": 1.03, "use_sparse_attn": False, "sparse_start_percent": 1.0},
    }
    mode = shot.get("h3_mode", "ref2va")
    if override_seed is not None and (not only_shots or shot["id"] in only_shots):
        seed = int(override_seed)
    else:
        raw_seed = int(shot.get("seed", -1))
        seed = raw_seed if raw_seed >= 0 else random.randint(0, 2**31 - 1)
    q_name = shot.get("quality_preset") or (sb.get("render_options") or {}).get("quality_preset") or "balanced_cinema"
    qp = QUALITY_PRESETS.get(q_name, QUALITY_PRESETS["balanced_cinema"])
    seconds_val = max(2, int(round(float(shot["duration_sec"]))))
    num_frames_val = _align_h3_frames(float(shot["duration_sec"]), fps=24)
    steps_val = int(shot.get("steps") or qp["steps"])
    cfg_val = float(shot.get("cfg") or qp["cfg"])
    sampler_val = str(shot.get("sampler_name") or qp["sampler_name"])
    scheduler_val = str(shot.get("scheduler") or qp["scheduler"])
    mp_val = float(shot.get("megapixels") or qp["megapixels"])
    target_w, target_h = _calc_target_dims(shot.get("resolution") or sb.get("resolution"), mp_val)
    sparse_pct = float(qp.get("sparse_start_percent", 0.2))
    fname_prefix = f"frameforge/{sb['work_id']}_{shot['id']}"

    # --- Unified Dynamic Workflow Template Engine (built-in & user custom ComfyUI JSON) ---
    _db = globals().get("wf_templates_db") or {}
    wf_tpl_id = shot.get("workflow_template_id") or (sb.get("render_options") or {}).get("workflow_template_id") or qp.get("auto_workflow") or ""
    tpl_obj = None
    if isinstance(shot.get("workflow_json"), dict) and shot.get("workflow_json"):
        tpl_obj = {"workflow_json": shot["workflow_json"], "params": []}
    elif wf_tpl_id and wf_tpl_id in _db:
        tpl_obj = _db[wf_tpl_id]

    if tpl_obj and isinstance(tpl_obj.get("workflow_json"), dict):
        tvars = {
            "PROMPT": shot["prompt"],
            "PRIMARY_IMAGE": primary_img or "",
            "LAST_FRAME": last_frame or "",
            "DRIVE_VIDEO": drive_video or "",
            "AUDIO_GUIDE": audio_guide or "",
            "SECONDS": seconds_val,
            "NUM_FRAMES": num_frames_val,
            "SEED": seed,
            "STEPS": steps_val,
            "CFG": cfg_val,
            "SAMPLER_NAME": sampler_val,
            "SCHEDULER": scheduler_val,
            "MEGAPIXELS": mp_val,
            "SPARSE_START_PERCENT": sparse_pct,
            "FILENAME_PREFIX": fname_prefix,
            "WORK_ID": sb["work_id"],
            "SHOT_ID": shot["id"],
        }
        for pdef in (tpl_obj.get("params") or []):
            if isinstance(pdef, dict) and pdef.get("key"):
                tvars[pdef["key"]] = pdef.get("default", "")
        for src_p in ((sb.get("render_options") or {}).get("workflow_params") or {}, shot.get("workflow_params") or {}):
            if isinstance(src_p, dict):
                for pk, pv in src_p.items():
                    if pv is not None:
                        tvars[pk] = pv

        def _render_val(v):
            if isinstance(v, dict):
                return {k: _render_val(val) for k, val in v.items()}
            if isinstance(v, list):
                return [_render_val(item) for item in v]
            if isinstance(v, str):
                m_exact = _re.fullmatch(r"\{\{([A-Za-z0-9_]+)\}\}", v.strip())
                if m_exact and m_exact.group(1) in tvars:
                    return tvars[m_exact.group(1)]
                return _re.sub(
                    r"\{\{([A-Za-z0-9_]+)\}\}",
                    lambda m: str(tvars[m.group(1)]) if m.group(1) in tvars else m.group(0),
                    v,
                )
            return v

        wf = _render_val(copy.deepcopy(tpl_obj["workflow_json"]))

        def _rewire(old_id, new_ref):
            for _node in wf.values():
                if not isinstance(_node, dict):
                    continue
                _ins = _node.get("inputs") or {}
                for _k, _v in list(_ins.items()):
                    if isinstance(_v, list) and len(_v) >= 1 and str(_v[0]) == str(old_id):
                        _ins[_k] = list(new_ref)

        # Auto-bypass empty LoraLoaderModelOnly so leaving lora_name blank never errors
        for _nid, _node in list(wf.items()):
            if isinstance(_node, dict) and _node.get("class_type") == "LoraLoaderModelOnly":
                _ins = _node.get("inputs") or {}
                if not str(_ins.get("lora_name") or "").strip():
                    _upstream = _ins.get("model")
                    if isinstance(_upstream, list):
                        _rewire(_nid, _upstream)
                    wf.pop(_nid, None)

        # Auto-bypass BlockSparseAttention when start_percent >= 1.0 (full dense mode)
        for _nid, _node in list(wf.items()):
            if isinstance(_node, dict) and "BlockSparseAttention" in str(_node.get("class_type") or ""):
                _ins = _node.get("inputs") or {}
                try:
                    _sp = float(_ins.get("start_percent", 0.2))
                except Exception:
                    _sp = 0.2
                if _sp >= 1.0:
                    _upstream = _ins.get("model")
                    if isinstance(_upstream, list):
                        _rewire(_nid, _upstream)
                    wf.pop(_nid, None)

        # Auto-fallback ManualSigmas -> BasicScheduler when custom_sigmas is left blank
        for _nid, _node in list(wf.items()):
            if isinstance(_node, dict) and _node.get("class_type") == "ManualSigmas":
                _sig_str = str((_node.get("inputs") or {}).get("sigmas") or "").strip()
                if not _sig_str:
                    _sched_id = next(
                        (k for k, v in wf.items() if isinstance(v, dict) and v.get("class_type") == "BasicScheduler"),
                        None,
                    )
                    if _sched_id:
                        _rewire(_nid, [_sched_id, 0])
                    wf.pop(_nid, None)

        # Auto-prune optional LoadImage / LoadVideo / LoadAudio when optional file is empty
        for _nid, _node in list(wf.items()):
            if not isinstance(_node, dict):
                continue
            _ct = _node.get("class_type")
            _ins = _node.get("inputs") or {}
            if _ct == "LoadVideo" and not str(_ins.get("file") or "").strip():
                _comp_ids = [
                    _cid for _cid, _cn in wf.items()
                    if isinstance(_cn, dict) and _cn.get("class_type") == "GetVideoComponents"
                    and isinstance((_cn.get("inputs") or {}).get("video"), list)
                    and str(_cn["inputs"]["video"][0]) == str(_nid)
                ]
                for _drop in [_nid] + _comp_ids:
                    for _on in wf.values():
                        if isinstance(_on, dict):
                            for _k, _v in list((_on.get("inputs") or {}).items()):
                                if isinstance(_v, list) and len(_v) >= 1 and str(_v[0]) == str(_drop):
                                    _on["inputs"].pop(_k, None)
                    wf.pop(_drop, None)
            elif _ct == "LoadImage" and _nid != "5" and not str(_ins.get("image") or "").strip():
                for _on in wf.values():
                    if isinstance(_on, dict):
                        for _k, _v in list((_on.get("inputs") or {}).items()):
                            if isinstance(_v, list) and len(_v) >= 1 and str(_v[0]) == str(_nid):
                                _on["inputs"].pop(_k, None)
                wf.pop(_nid, None)
            elif _ct == "LoadAudio" and not str(_ins.get("audio") or "").strip():
                for _gid, _gn in list(wf.items()):
                    if isinstance(_gn, dict) and _gn.get("class_type") == "MiniMaxH3AddGuide":
                        _gins = _gn.get("inputs") or {}
                        if isinstance(_gins.get("audio"), list) and str(_gins["audio"][0]) == str(_nid):
                            if isinstance(_gins.get("positive"), list):
                                _rewire(_gid, _gins["positive"])
                            wf.pop(_gid, None)
                wf.pop(_nid, None)

        # Attach extra cast refs, ref audios, and optional drive_video/audio_guide/last_frame on main H3 node if not already wired
        _h3_nid = next(
            (k for k, v in wf.items() if isinstance(v, dict) and v.get("class_type") in ("MiniMaxH3ReferenceToVideo", "MiniMaxH3ImageToVideo")),
            None,
        )
        if _h3_nid:
            _h3_node = wf[_h3_nid]
            _h3_ins = _h3_node.setdefault("inputs", {})
            if _h3_node.get("class_type") == "MiniMaxH3ReferenceToVideo":
                nid = 700
                for idx, r in enumerate(extra_refs, start=1):
                    if f"ref_images.ref_image_{idx}" not in _h3_ins:
                        wf[str(nid)] = {"class_type": "LoadImage", "inputs": {"image": r}}
                        _h3_ins[f"ref_images.ref_image_{idx}"] = [str(nid), 0]
                        nid += 1
                for idx, audio_name in enumerate((ref_audios or [])[:3]):
                    if f"ref_audios.ref_audio_{idx}" not in _h3_ins:
                        aid = f"ra{idx}"
                        wf[aid] = {"class_type": "LoadAudio", "inputs": {"audio": audio_name}}
                        _h3_ins[f"ref_audios.ref_audio_{idx}"] = [aid, 0]
                if drive_video and "ref_videos.ref_video_0" not in _h3_ins:
                    wf["900"] = {"class_type": "LoadVideo", "inputs": {"file": drive_video}}
                    wf["901"] = {"class_type": "GetVideoComponents", "inputs": {"video": ["900", 0]}}
                    _h3_ins["ref_videos.ref_video_0"] = ["901", 0]

            # Lock target width/height from storyboard.resolution (never hijacked by portrait ref images!) + 17k+5 frame alignment
            _h3_ins["width"] = target_w
            _h3_ins["height"] = target_h
            _h3_ins["length"] = num_frames_val
            _has_first_lock = (
                "first_frame" in _h3_ins
                or any(
                    isinstance(n, dict) and n.get("class_type") == "MiniMaxH3AddGuide" and "image" in (n.get("inputs") or {}) and (n.get("inputs") or {}).get("frame_idx") == 0
                    for n in wf.values()
                )
            )
            _has_audio_guide = any(
                isinstance(n, dict) and n.get("class_type") == "MiniMaxH3AddGuide" and "audio" in (n.get("inputs") or {})
                for n in wf.values()
            )
            _has_end_lock = (
                "last_frame" in _h3_ins
                or any(
                    isinstance(n, dict) and n.get("class_type") == "MiniMaxH3AddGuide" and (n.get("inputs") or {}).get("frame_idx") == -1
                    for n in wf.values()
                )
            )
            _pos_targets = [
                (k, v["inputs"], inp_key) for k, v in wf.items()
                if isinstance(v, dict) and isinstance(v.get("inputs"), dict)
                for inp_key in ("positive", "conditioning")
                if isinstance(v["inputs"].get(inp_key), list)
                and str(v["inputs"][inp_key][0]) == str(_h3_nid)
            ]
            _cur_pos = [_h3_nid, 0]
            if lock_first_frame and primary_img and "5" in wf and not _has_first_lock:
                wf["940"] = {
                    "class_type": "MiniMaxH3AddGuide",
                    "inputs": {"positive": _cur_pos, "latent": [_h3_nid, 1], "vae": ["3", 0], "image": ["5", 0], "frame_idx": 0},
                    "_meta": {"title": "MiniMaxH3AddGuide (First Frame Hard Lock)"},
                }
                _cur_pos = ["940", 0]
            if audio_guide and not _has_audio_guide:
                wf["970"] = {"class_type": "LoadAudio", "inputs": {"audio": audio_guide}}
                wf["980"] = {
                    "class_type": "MiniMaxH3AddGuide",
                    "inputs": {"positive": _cur_pos, "latent": [_h3_nid, 1], "audio_vae": ["4", 0], "audio": ["970", 0], "frame_idx": 0},
                    "_meta": {"title": "MiniMaxH3AddGuide (Audio Guide)"},
                }
                _cur_pos = ["980", 0]
            if last_frame and not _has_end_lock:
                wf["950"] = {"class_type": "LoadImage", "inputs": {"image": last_frame}}
                wf["960"] = {
                    "class_type": "MiniMaxH3AddGuide",
                    "inputs": {"positive": _cur_pos, "latent": [_h3_nid, 1], "vae": ["3", 0], "image": ["950", 0], "frame_idx": -1},
                    "_meta": {"title": "MiniMaxH3AddGuide (End Frame Lock)"},
                }
                _cur_pos = ["960", 0]
            if _cur_pos != [_h3_nid, 0]:
                for _tk, _tins, _ikey in _pos_targets:
                    _tins[_ikey] = list(_cur_pos)

        return wf, seed

    wf = copy.deepcopy(wf_ext_tpl if mode == "motion_extend" else wf_ref_tpl)
    wf["5"]["inputs"]["image"] = primary_img
    wf["56"]["inputs"]["value"] = seconds_val
    wf["61"]["inputs"]["megapixels"] = mp_val
    wf["54"]["inputs"]["seed"] = seed
    wf["54"]["inputs"]["steps"] = steps_val
    wf["54"]["inputs"]["cfg"] = cfg_val
    wf["54"]["inputs"]["sampler_name"] = sampler_val
    wf["54"]["inputs"]["scheduler"] = scheduler_val
    if "59" in wf:
        if qp.get("use_sparse_attn", True) and sparse_pct < 1.0:
            wf["59"]["inputs"]["start_percent"] = sparse_pct
            wf["54"]["inputs"]["model"] = ["59", 0]
        else:
            wf["54"]["inputs"]["model"] = ["1", 0]
    wf["16"]["inputs"]["filename_prefix"] = fname_prefix

    if mode == "fl2va":
        # Native MiniMaxH3ImageToVideo (first_frame + optional last_frame)
        wf["7"] = {
            "class_type": "MiniMaxH3ImageToVideo",
            "inputs": {
                "prompt": shot["prompt"],
                "width": target_w,
                "height": target_h,
                "length": num_frames_val,
                "clip": ["2", 0],
                "vae": ["3", 0],
                "audio_vae": ["4", 0],
                "first_frame": ["5", 0],
            },
            "_meta": {"title": "MiniMaxH3ImageToVideo"},
        }
        if last_frame:
            wf["95"] = {"class_type": "LoadImage", "inputs": {"image": last_frame}}
            wf["7"]["inputs"]["last_frame"] = ["95", 0]
        if audio_guide:
            wf["97"] = {"class_type": "LoadAudio", "inputs": {"audio": audio_guide}}
            wf["98"] = {
                "class_type": "MiniMaxH3AddGuide",
                "inputs": {
                    "positive": ["7", 0],
                    "latent": ["7", 1],
                    "audio_vae": ["4", 0],
                    "audio": ["97", 0],
                    "frame_idx": 0,
                },
                "_meta": {"title": "MiniMaxH3AddGuide (Audio Guide)"},
            }
            wf["54"]["inputs"]["positive"] = ["98", 0]
        return wf, seed

    wf["7"]["inputs"]["prompt"] = shot["prompt"]
    wf["7"]["inputs"]["width"] = target_w
    wf["7"]["inputs"]["height"] = target_h
    wf["7"]["inputs"]["length"] = num_frames_val
    if mode == "motion_extend":
        wf["6"]["inputs"]["image"] = extra_refs[0] if extra_refs else primary_img
        nid = 70
        for idx, r in enumerate(extra_refs[1:], start=2):
            wf[str(nid)] = {"class_type": "LoadImage", "inputs": {"image": r}}
            wf["7"]["inputs"][f"ref_images.ref_image_{idx}"] = [str(nid), 0]
            nid += 1
    else:
        nid = 70
        for idx, r in enumerate(extra_refs, start=1):
            wf[str(nid)] = {"class_type": "LoadImage", "inputs": {"image": r}}
            wf["7"]["inputs"][f"ref_images.ref_image_{idx}"] = [str(nid), 0]
            nid += 1
    for idx, audio_name in enumerate((ref_audios or [])[:3]):
        aid = f"ra{idx}"
        wf[aid] = {"class_type": "LoadAudio", "inputs": {"audio": audio_name}}
        wf["7"]["inputs"][f"ref_audios.ref_audio_{idx}"] = [aid, 0]
    if drive_video:
        wf["90"] = {"class_type": "LoadVideo", "inputs": {"file": drive_video}}
        wf["91"] = {"class_type": "GetVideoComponents", "inputs": {"video": ["90", 0]}}
        wf["7"]["inputs"]["ref_videos.ref_video_0"] = ["91", 0]
    pos_ref = ["7", 0]
    if lock_first_frame and primary_img:
        wf["94"] = {
            "class_type": "MiniMaxH3AddGuide",
            "inputs": {
                "positive": pos_ref,
                "latent": ["7", 1],
                "vae": ["3", 0],
                "image": ["5", 0],
                "frame_idx": 0,
            },
            "_meta": {"title": "MiniMaxH3AddGuide (First Frame Hard Lock)"},
        }
        pos_ref = ["94", 0]
    if audio_guide:
        # Stack MiniMaxH3AddGuide(frame_idx=0, audio=...) for MV lip-sync & beat-sync
        wf["97"] = {"class_type": "LoadAudio", "inputs": {"audio": audio_guide}}
        wf["98"] = {
            "class_type": "MiniMaxH3AddGuide",
            "inputs": {
                "positive": pos_ref,
                "latent": ["7", 1],
                "audio_vae": ["4", 0],
                "audio": ["97", 0],
                "frame_idx": 0,
            },
            "_meta": {"title": "MiniMaxH3AddGuide (Audio Guide)"},
        }
        pos_ref = ["98", 0]
    if last_frame:
        # Stack MiniMaxH3AddGuide(frame_idx=-1) on top of ref2va (and optional audio_guide) to lock end-frame!
        wf["95"] = {"class_type": "LoadImage", "inputs": {"image": last_frame}}
        wf["96"] = {
            "class_type": "MiniMaxH3AddGuide",
            "inputs": {
                "positive": pos_ref,
                "latent": ["7", 1],
                "vae": ["3", 0],
                "image": ["95", 0],
                "frame_idx": -1,
            },
            "_meta": {"title": "MiniMaxH3AddGuide (End Frame Lock)"},
        }
        pos_ref = ["96", 0]
    if pos_ref != ["7", 0]:
        wf["54"]["inputs"]["positive"] = pos_ref
    return wf, seed

cast_map = {c["id"]: c for c in sb.get("cast", [])}

MODEL_AUTO_URLS = {
    "diffusion_models": {
        "minimax_h3_ref2va_pruned_int8_convrot.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors",
        "Minimax-h3_SingularityV3_x_10ErosMaxRaw_ref2va_TurboFusion8s_pruned_int8_convrot.safetensors": "https://huggingface.co/OliviaRossi/Minimax-H3-SingularityV3-x-10ErosMax-Ref2VA/resolve/main/Minimax-h3_SingularityV3_x_10ErosMaxRaw_ref2va_TurboFusion8s_pruned_int8_convrot.safetensors",
        "Minimax-h3_SingularityV3_x_10ErosMaxRaw_ref2va_pruned_int8_convrot.safetensors": "https://huggingface.co/OliviaRossi/Minimax-H3-SingularityV3-x-10ErosMax-Ref2VA/resolve/main/Minimax-h3_SingularityV3_x_10ErosMaxRaw_ref2va_pruned_int8_convrot.safetensors",
    },
    "loras": {
        "minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors": "https://huggingface.co/lightx2v/Minimax-h3-Turbo/resolve/main/minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors",
        "minimax_h3_turbo_v4_step600_ema_pruned_comfyui.safetensors": "https://huggingface.co/drbaph/MiniMax-H3-Turbo-Lora-ComfyUI/resolve/main/minimax_h3_turbo_v4_step600_ema_pruned_comfyui.safetensors",
    },
    "vae": {
        "minimax_h3_video_vae_fp16.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors",
    },
}

def ensure_workflow_models(wf):
    """Auto-download known official models OR any direct https://...safetensors URL on Colab L4 before queuing ComfyUI."""
    import urllib.parse as _up
    models_root = Path("/content/ComfyUI/models")
    for node in wf.values():
        if not isinstance(node, dict):
            continue
        ct = node.get("class_type")
        ins = node.get("inputs") or {}
        if ct == "UNETLoader":
            key, sub = "unet_name", "diffusion_models"
        elif ct == "LoraLoaderModelOnly":
            key, sub = "lora_name", "loras"
        elif ct == "VAELoader":
            key, sub = "vae_name", "vae"
        else:
            continue
        raw = str(ins.get(key) or "").strip()
        if not raw:
            continue
        if raw.startswith("http://") or raw.startswith("https://"):
            url = raw
            parsed_name = Path(_up.unquote(_up.urlparse(url).path)).name
            if not parsed_name or not parsed_name.endswith(".safetensors"):
                parsed_name = f"custom_{abs(hash(url)) % 1000000}.safetensors"
            fname = parsed_name
            ins[key] = fname
        else:
            fname = raw
            url = MODEL_AUTO_URLS.get(sub, {}).get(fname, "")
        if url:
            dst = models_root / sub / fname
            if not dst.is_file() or dst.stat().st_size < 1024 * 1024:
                dst.parent.mkdir(parents=True, exist_ok=True)
                print(f"[auto-download] {sub}/{fname} ...", flush=True)
                subprocess.run(["curl", "-L", "-C", "-", "-o", str(dst), url], check=True)

def run_comfy_prompt(wf):
    ensure_workflow_models(wf)
    req = urllib.request.Request(
        "http://127.0.0.1:8188/prompt",
        data=json.dumps({"prompt": wf}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        pid = json.loads(urllib.request.urlopen(req, timeout=60).read())["prompt_id"]
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"ComfyUI HTTP {e.code} on /prompt: {err_body[:2000]}") from e
    while True:
        time.sleep(6)
        h = json.loads(urllib.request.urlopen(f"http://127.0.0.1:8188/history/{pid}", timeout=30).read())
        if pid in h:
            st = h[pid].get("status", {})
            if st.get("status_str") == "error":
                raise RuntimeError(f"ComfyUI error ({pid}): {json.dumps(st)[:1500]}")
            # Strictly filter type == "output" so LoadVideo's type="input" echo is never picked!
            vids = [
                v for o in h[pid]["outputs"].values()
                for v in o.get("videos", []) + o.get("gifs", []) + o.get("images", [])
                if str(v.get("filename", "")).endswith(".mp4") and v.get("type", "output") == "output"
            ]
            ff_vids = [v for v in vids if v.get("subfolder") == "frameforge"]
            v = ff_vids[0] if ff_vids else vids[0]
            return COMFY_OUT / v.get("subfolder", "") / v["filename"]

prev_mp4 = None
# ---------- Background GPU & VRAM Telemetry Sampler (5s interval -> gpu_telemetry.jsonl) ----------
import threading as _ff_threading
_telemetry_stop = _ff_threading.Event()
_telemetry_path = WORK / "gpu_telemetry.jsonl"

def _telemetry_loop():
    while not _telemetry_stop.is_set():
        try:
            out = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
                    "--format=csv,noheader,nounits",
                ],
                text=True,
                timeout=4,
            ).strip().splitlines()
            if out:
                parts = [p.strip() for p in out[0].split(",")]
                def _flt(idx):
                    try:
                        return round(float(parts[idx]), 1)
                    except Exception:
                        return 0.0
                active_item = ""
                for _k, _v in (state.get("shots") or {}).items():
                    if isinstance(_v, dict) and _v.get("status") == "running":
                        active_item = _k
                        break
                if not active_item:
                    for _k, _v in (state.get("voices") or {}).items():
                        if isinstance(_v, dict) and _v.get("status") == "running":
                            active_item = f"voice:{_k}"
                            break
                if not active_item:
                    for _k, _v in (state.get("bgm") or {}).items():
                        if isinstance(_v, dict) and _v.get("status") == "running":
                            active_item = f"bgm:{_k}"
                            break
                rec = {
                    "ts": round(time.time(), 1),
                    "gpu_util": _flt(0),
                    "vram_used_mb": _flt(1),
                    "vram_total_mb": _flt(2),
                    "temp_c": _flt(3),
                    "power_w": _flt(4),
                    "phase": str(state.get("phase") or ""),
                    "active_item": active_item,
                }
                with open(_telemetry_path, "a", encoding="utf-8") as _tf:
                    _tf.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception:
            pass
        _telemetry_stop.wait(5.0)

_telemetry_thread = _ff_threading.Thread(target=_telemetry_loop, daemon=True)
_telemetry_thread.start()

try:
    # ---------- Phase -1: AI Segmented/Global BGM & Parody Cover Vocal Remix (isolated subprocess -> 100% VRAM reclaimed) ----------
    if phase_mode in ("all", "bgm", "audio"):
        needs_bgm = [
            seg for seg in sb.get("bgm_segments", [])
            if seg.get("provider") in ("colab_acestep", "colab_acemusic_flash")
            and (not only_bgm or seg["id"] in only_bgm)
            and (not (WORK / "bgm" / f"{seg['id']}.wav").is_file() or seg["id"] in only_bgm)
        ]
        _vr = (sb.get("audio") or {}).get("vocal_remix") or {}
        needs_cover = (
            bool(_vr.get("enabled"))
            and _vr.get("provider", "colab_acemusic_flash_orig_inst") in ("colab_acemusic_flash_orig_inst", "colab_soulx_singer_cover", "colab_acemusic_flash_cover", "colab_acemusic_flash_song", "colab_acestep_cover")
            and (bool(cfg.get("only_cover")) or bool(cfg.get("force")) or not (WORK / "audio" / "cover_song.wav").is_file())
        )
        if (needs_bgm or needs_cover) and (WORK / "run_bgm.py").is_file():
            subprocess.run([sys.executable, "-u", str(WORK / "run_bgm.py")], check=True)
            refreshed = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            state["bgm"] = refreshed.get("bgm", state["bgm"])
            if "vocal_remix" in refreshed:
                state["vocal_remix"] = refreshed["vocal_remix"]
            save()
    if phase_mode == "bgm":
        state["phase"] = "bgm_done"
        state["done"] = True
        save()
        sys.exit(0)

    # ---------- Phase 0: Clean Soundproof Studio Voice Bootstrap ----------
    if phase_mode in ("all", "audio") and not (only_bgm and not only_voices):
        state["phase"] = "voice_bootstrap"
        save()
        for c in sb.get("cast", []):
            cid = c["id"]
            if only_voices and cid not in only_voices:
                continue
            vp = c.get("voice_provider", "bootstrap_first")
            if vp == "none":
                continue
            v_in = COMFY_IN / f"{cid}_voice.wav"
            if v_in.is_file() and cid not in only_voices:
                state["voices"][cid] = {"status": "reused", "name": c.get("name", cid)}
                save()
                continue
            if vp != "bootstrap_first":
                continue
            c_img = f"{cid}.jpg"
            if not (COMFY_IN / c_img).is_file():
                continue
            voice_desc = c.get("voice_prompt") or f"distinctive clear expressive character voice matching {c.get('description', c.get('name', cid))}"
            sample_line = c.get("voice_sample_line") or f"大家好，我是{c.get('name', cid)}，这是我的专属试音，今天一切准备就绪！"
            lang_hint = "English" if all(ord(ch) < 128 for ch in sample_line) else "Chinese"
            v_prompt = (
                "integrated_multimodal_description:\n"
                "Global visual direction:\n"
                f"Creative intent: Clean voice-anchoring recording for {c.get('name', cid)} inside a dead-silent soundproof recording studio.; "
                "Look: Static clean medium portrait, minimal movement, pure focus on crisp vocal delivery.\n"
                "Timeline:\n"
                f"[Shot 1, 0.0-4.0s]; The character speaks clearly and naturally in a quiet soundproof vocal booth with zero background noise.; "
                f"Sound: Pure, crystal-clear {voice_desc} speaking clearly in {lang_hint}: '{sample_line}'\n"
                "overall_soundscape:\nDead-silent studio room tone with zero ambient noise.\n"
                "non_diegetic_music:\nNone."
            )
            v_shot = {
                "id": f"voice_{cid}",
                "h3_mode": "ref2va",
                "duration_sec": 4,
                "megapixels": 0.1,
                "prompt": v_prompt,
                "seed": int(override_seed) if (override_seed is not None and cid in only_voices) else -1,
            }
            v_wf, v_seed = build_wf(v_shot, c_img, [], [])
            state["voices"][cid] = {"status": "running", "name": c.get("name", cid), "seed": v_seed}
            save()
            vt0 = time.time()
            v_mp4 = run_comfy_prompt(v_wf)
            v_work = WORK / f"{cid}_voice.wav"
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(v_mp4), "-vn", "-ac", "1", "-ar", "24000", str(v_in)],
                check=True, capture_output=True,
            )
            shutil.copy2(str(v_in), str(v_work))
            state["voices"][cid] = {
                "status": "done",
                "name": c.get("name", cid),
                "seed": v_seed,
                "elapsed_sec": round(time.time() - vt0, 1),
                "remote_file": f"content/ff_work/{cid}_voice.wav",
            }
            save()

    if phase_mode == "audio":
        state["phase"] = "audio_review"
        state["done"] = True
        save()
        sys.exit(0)

    # ---------- Phase 1: Shot Rendering ----------
    state["phase"] = "shot_render"
    save()
    for shot in sb["shots"]:
        sid = shot["id"]
        if shot.get("video_provider", "colab_h3") != "colab_h3":
            continue
        if only_shots and sid not in only_shots:
            existing = WORK / f"{sid}.mp4"
            if existing.is_file():
                prev_mp4 = existing
            continue
        if sid in skip_shots and sid not in only_shots:
            existing = WORK / f"{sid}.mp4"
            if existing.is_file():
                prev_mp4 = existing
            state["shots"][sid] = {"status": "skipped_resume"}
            save()
            continue

        mode = shot.get("h3_mode", "ref2va")
        use_prev_tail = (mode == "motion_extend") or (shot.get("keyframe_start_mode") == "prev_tail")
        # Collect primary + multi-angle extra_image_paths (up to 6 total clean refs for H3)
        refs = []
        for cid in shot.get("cast_refs", []):
            if (COMFY_IN / f"{cid}.jpg").is_file():
                refs.append(f"{cid}.jpg")
            for k in range(1, 6):
                extra_name = f"{cid}_ref{k}.jpg"
                if (COMFY_IN / extra_name).is_file():
                    refs.append(extra_name)
        refs = refs[:6]
        drive_name = f"{sid}_drive.mp4" if (COMFY_IN / f"{sid}_drive.mp4").is_file() else None
        if use_prev_tail:
            tail_name = f"{sid}_prev_tail.jpg"
            tail_dst = COMFY_IN / tail_name
            if prev_mp4 and prev_mp4.is_file():
                subprocess.run(
                    ["ffmpeg", "-y", "-sseof", "-0.08", "-i", str(prev_mp4), "-frames:v", "1", "-q:v", "2", str(tail_dst)],
                    check=True, capture_output=True,
                )
                if not tail_dst.is_file() or tail_dst.stat().st_size < 1024:
                    subprocess.run(
                        ["ffmpeg", "-y", "-sseof", "-0.25", "-i", str(prev_mp4), "-frames:v", "1", "-q:v", "2", str(tail_dst)],
                        check=True, capture_output=True,
                    )
                primary = tail_name
            elif tail_dst.is_file() and tail_dst.stat().st_size >= 1024:
                primary = tail_name
            else:
                primary = f"{sid}_kf.jpg"
        elif (COMFY_IN / f"{sid}_kf.jpg").is_file():
            primary = f"{sid}_kf.jpg"
        elif refs:
            # Pure multi-reference free-motion Ref2VA (e.g. 6-ref Jianxin combat without static first frame)
            primary = refs[0]
            refs = refs[1:]
        else:
            primary = f"{sid}_kf.jpg"

        ref_audios = [f"{cid}_voice.wav" for cid in shot.get("cast_refs", []) if (COMFY_IN / f"{cid}_voice.wav").is_file()]
        kf_end_name = f"{sid}_kf_end.jpg" if (COMFY_IN / f"{sid}_kf_end.jpg").is_file() else None
        audio_guide_name = f"{sid}_audio_guide.wav" if (COMFY_IN / f"{sid}_audio_guide.wav").is_file() else None
        is_start_keyframe = bool(primary) and (primary.endswith("_kf.jpg") or primary.endswith("_prev_tail.jpg")) and (COMFY_IN / primary).is_file()
        # Smart first-frame lock: explicit override > always lock prev_tail > skip lock on free-motion combat templates
        _explicit_lock = shot.get("lock_first_frame")
        if _explicit_lock is None:
            _explicit_lock = (sb.get("render_options") or {}).get("lock_first_frame")
        if _explicit_lock is not None:
            lock_first = bool(_explicit_lock) and is_start_keyframe
        elif use_prev_tail or mode in ("fl2va", "i2va"):
            lock_first = is_start_keyframe
        else:
            _vs = shot.get("video_style_id") or ""
            _wt = shot.get("workflow_template_id") or (sb.get("render_options") or {}).get("workflow_template_id") or ""
            _free_action = _vs in ("action_combat", "weapon_duel_choreo") or _wt == "h3_official_turbo8_hd"
            lock_first = is_start_keyframe and (not _free_action)
        wf, seed = build_wf(
            shot, primary, refs, ref_audios,
            drive_video=drive_name, last_frame=kf_end_name, audio_guide=audio_guide_name,
            lock_first_frame=lock_first,
        )
        state["shots"][sid] = {
            "status": "running", "mode": mode, "seed": seed, "primary_img": primary,
            "ref_audios": ref_audios, "audio_guide": audio_guide_name,
        }
        save()

        t0 = time.time()
        src = run_comfy_prompt(wf)
        dst = WORK / f"{sid}.mp4"
        shutil.copy2(str(src), str(dst))
        prev_mp4 = dst
        state["shots"][sid] = {
            "status": "done",
            "mode": mode,
            "seed": seed,
            "ref_audios": ref_audios,
            "elapsed_sec": round(time.time() - t0, 1),
            "remote_file": f"content/ff_work/{sid}.mp4",
        }
        save()

    # Optional Cloud L4 Post-Render Enhancement (Step A: 24fps AI 1080p Upscale -> Step B: RIFE 48/60fps)
    ro = sb.get("render_options") or {}
    res_cfg = sb.get("resolution") or {"width": 1280, "height": 720, "fps": 24}
    req_w, req_h, req_fps = int(res_cfg.get("width", 1280)), int(res_cfg.get("height", 720)), int(res_cfg.get("fps", 24))
    raw_up = ro.get("cloud_upscale")
    if raw_up is None or str(raw_up).strip() == "":
        if max(req_w, req_h) >= 1920:
            style_hint = f"{sb.get('style_template_id', '')} {sb.get('style', '')}".lower()
            cloud_upscale = "1080p_anime" if any(k in style_hint for k in ("anime", "2d", "cel", "sakuga", "ghibli", "shinkai", "动漫", "国漫", "漫画")) else "1080p_photo"
        else:
            cloud_upscale = "none"
    else:
        cloud_upscale = str(raw_up).strip()
    raw_fps = ro.get("cloud_fps")
    if raw_fps is None or str(raw_fps).strip() == "":
        cloud_fps = 60 if req_fps >= 55 else (48 if req_fps >= 45 else 24)
    else:
        cloud_fps = int(raw_fps)
    if phase_mode in ("all", "shots") and (cloud_upscale in ("1080p_photo", "1080p_anime") or cloud_fps in (48, 60)):
        state["phase"] = "enhancing"
        save()
        # Unload H3 from L4 VRAM cleanly so full 24GB VRAM is available for FP16 upscale + RIFE
        try:
            freq = urllib.request.Request(
                "http://127.0.0.1:8188/free",
                data=json.dumps({"unload_models": True, "free_memory": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(freq, timeout=15).read()
        except Exception:
            pass

        tgt_w, tgt_h = (1920, 1080) if req_w >= req_h else (1080, 1920)
        up_urls = {
            "1080p_anime": ("realesr-animevideov3.pth", "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-animevideov3.pth"),
            "1080p_photo": ("RealESRGAN_x2plus.pth", "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth"),
        }
        up_model = None
        if cloud_upscale in up_urls:
            fname, url_dl = up_urls[cloud_upscale]
            up_dir = Path("/content/ComfyUI/models/upscale_models")
            up_dir.mkdir(parents=True, exist_ok=True)
            up_path = up_dir / fname
            if not up_path.is_file():
                try:
                    urllib.request.urlretrieve(url_dl, str(up_path))
                except Exception as dl_err:
                    print(f"[enhance] upscale weight download fallback: {dl_err}")
            if up_path.is_file():
                try:
                    import torch
                    import spandrel
                    up_model = spandrel.ModelLoader().load_from_file(str(up_path)).eval().cuda().half()
                except Exception as ld_err:
                    print(f"[enhance] spandrel load fallback: {ld_err}")

        # Prepare PyTorch CUDA RIFE v4.7 (pure CUDA FP16, zero Vulkan dependency on headless Colab L4)
        rife_model = None
        if cloud_fps in (48, 60):
            try:
                import torch
                vfi_repo = Path("/content/ComfyUI/custom_nodes/ComfyUI-Frame-Interpolation")
                if not (vfi_repo / "vfi_models" / "rife" / "rife_arch.py").is_file():
                    subprocess.run(
                        ["git", "clone", "--depth", "1", "https://github.com/Fannovel16/ComfyUI-Frame-Interpolation", str(vfi_repo)],
                        check=True, capture_output=True, timeout=60,
                    )
                rife_dir = Path("/content/ComfyUI/models/vfi")
                rife_dir.mkdir(parents=True, exist_ok=True)
                rife_ckpt = rife_dir / "rife47.pth"
                if not rife_ckpt.is_file() or rife_ckpt.stat().st_size < 1024 * 1024:
                    urllib.request.urlretrieve(
                        "https://github.com/styler00dollar/VSGAN-tensorrt-docker/releases/download/models/rife47.pth",
                        str(rife_ckpt),
                    )
                import importlib.util as _ilu
                _spec = _ilu.spec_from_file_location("ff_rife_arch", str(vfi_repo / "vfi_models" / "rife" / "rife_arch.py"))
                _rmod = _ilu.module_from_spec(_spec)
                _spec.loader.exec_module(_rmod)
                _rm = _rmod.IFNet(arch_ver="4.7")
                _sd = torch.load(str(rife_ckpt), map_location="cpu")
                _sd = {k.replace("module.", ""): v for k, v in _sd.items()}
                _rm.load_state_dict(_sd, strict=False)
                rife_model = _rm.cuda().eval()
                print("[enhance] PyTorch CUDA RIFE v4.7 loaded on GPU.", flush=True)
            except Exception as rinit_err:
                print(f"[enhance] PyTorch CUDA RIFE init skipped: {rinit_err}", flush=True)
                rife_model = None

        for shot in sb["shots"]:
            sid = shot["id"]
            if only_shots and sid not in only_shots:
                continue
            if sid in skip_shots and sid not in only_shots:
                continue
            if (state.get("shots") or {}).get(sid, {}).get("status") == "skipped_resume":
                continue
            clip = WORK / f"{sid}.mp4"
            if not clip.is_file():
                continue
            t_enh = time.time()
            cur_in = clip
            engines_used = []
            # Step A: 24fps -> 1080p AI Upscale FIRST (keeps frame count at 24fps for max speed)
            if cloud_upscale in ("1080p_photo", "1080p_anime"):
                up_out = WORK / f"{sid}_up1080.mp4"
                if up_model is not None:
                    try:
                        import torch
                        import numpy as np
                        pr = subprocess.run(
                            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", str(cur_in)],
                            check=True, capture_output=True, text=True,
                        )
                        st_info = json.loads(pr.stdout)["streams"][0]
                        iw, ih = int(st_info["width"]), int(st_info["height"])
                        fps_str = st_info.get("r_frame_rate", "24/1")
                        dec = subprocess.Popen(
                            ["ffmpeg", "-v", "error", "-i", str(cur_in), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                            stdout=subprocess.PIPE,
                        )
                        scale = int(getattr(up_model, "scale", 2) or 2)
                        ow, oh = iw * scale, ih * scale
                        enc = subprocess.Popen(
                            [
                                "ffmpeg", "-y", "-v", "error",
                                "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{ow}x{oh}", "-r", fps_str, "-i", "-",
                                "-i", str(cur_in), "-map", "0:v:0", "-map", "1:a?",
                                "-vf", f"scale={tgt_w}:{tgt_h}:flags=lanczos",
                                "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "copy",
                                str(up_out),
                            ],
                            stdin=subprocess.PIPE,
                        )
                        frame_bytes = iw * ih * 3
                        with torch.inference_mode():
                            while True:
                                raw = dec.stdout.read(frame_bytes)
                                if len(raw) < frame_bytes:
                                    break
                                arr = np.frombuffer(raw, dtype=np.uint8).reshape(ih, iw, 3)
                                ten = torch.from_numpy(arr.copy()).permute(2, 0, 1).unsqueeze(0).cuda().half().div_(255.0)
                                out_t = up_model(ten).clamp_(0.0, 1.0).mul_(255.0).byte().squeeze(0).permute(1, 2, 0).cpu().numpy()
                                enc.stdin.write(out_t.tobytes())
                        enc.stdin.close()
                        dec.wait()
                        enc.wait()
                        if up_out.is_file() and up_out.stat().st_size > 0:
                            cur_in = up_out
                            engines_used.append(cloud_upscale)
                    except Exception as uerr:
                        print(f"[enhance] {sid} GPU upscale failed, falling back to ffmpeg lanczos: {uerr}")
                if cur_in != up_out:
                    subprocess.run(
                        [
                            "ffmpeg", "-y", "-i", str(cur_in),
                            "-vf", f"scale={tgt_w}:{tgt_h}:flags=lanczos,unsharp=3:3:0.5:3:3:0.0",
                            "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "copy",
                            str(up_out),
                        ],
                        check=True, capture_output=True,
                    )
                    cur_in = up_out
                    engines_used.append("ffmpeg_lanczos_1080p")

            # Step B: PyTorch CUDA RIFE Optical-Flow Frame Interpolation (24fps -> 48fps / 60fps) per-shot
            if cloud_fps in (48, 60):
                fps_out = WORK / f"{sid}_fps{cloud_fps}.mp4"
                used_rife = False
                if rife_model is not None:
                    try:
                        import torch
                        import torch.nn.functional as F
                        import numpy as np
                        pr = subprocess.run(
                            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", str(cur_in)],
                            check=True, capture_output=True, text=True,
                        )
                        st_info = json.loads(pr.stdout)["streams"][0]
                        iw, ih = int(st_info["width"]), int(st_info["height"])
                        num_den = str(st_info.get("r_frame_rate", "24/1")).split("/")
                        in_fps = float(num_den[0]) / float(num_den[1]) if len(num_den) == 2 and float(num_den[1]) else float(num_den[0])
                        dec = subprocess.Popen(
                            ["ffmpeg", "-v", "error", "-i", str(cur_in), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                            stdout=subprocess.PIPE,
                        )
                        enc = subprocess.Popen(
                            [
                                "ffmpeg", "-y", "-v", "error",
                                "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{iw}x{ih}", "-r", str(cloud_fps), "-i", "-",
                                "-i", str(cur_in), "-map", "0:v:0", "-map", "1:a?",
                                "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "copy",
                                str(fps_out),
                            ],
                            stdin=subprocess.PIPE,
                        )
                        frame_bytes = iw * ih * 3
                        ph = ((ih - 1) // 64 + 1) * 64
                        pw = ((iw - 1) // 64 + 1) * 64
                        pad_hw = (0, pw - iw, 0, ph - ih)
                        ratio = float(cloud_fps) / max(1.0, in_fps)
                        def _to_gpu(raw_b):
                            arr = np.frombuffer(raw_b, dtype=np.uint8).reshape(ih, iw, 3)
                            t = torch.from_numpy(arr.copy()).permute(2, 0, 1).unsqueeze(0).cuda().float().div_(255.0)
                            return F.pad(t, pad_hw) if (pw != iw or ph != ih) else t
                        raw_prev = dec.stdout.read(frame_bytes)
                        if len(raw_prev) == frame_bytes:
                            t_prev = _to_gpu(raw_prev)
                            enc.stdin.write(raw_prev)
                            out_idx = 1
                            in_idx = 0
                            with torch.inference_mode(), torch.amp.autocast("cuda"):
                                while True:
                                    raw_next = dec.stdout.read(frame_bytes)
                                    if len(raw_next) < frame_bytes:
                                        break
                                    t_next = _to_gpu(raw_next)
                                    while (out_idx / ratio) < (in_idx + 1.0 - 1e-6):
                                        alpha = (out_idx / ratio) - in_idx
                                        if alpha <= 0.02:
                                            enc.stdin.write(raw_prev)
                                        elif alpha >= 0.98:
                                            enc.stdin.write(raw_next)
                                        else:
                                            mid = rife_model(t_prev, t_next, timestep=float(alpha), scale_list=[8, 4, 2, 1])
                                            if isinstance(mid, (list, tuple)):
                                                mid = mid[0]
                                            mid = mid[:, :, :ih, :iw].clamp_(0.0, 1.0).mul_(255.0).byte().squeeze(0).permute(1, 2, 0).cpu().numpy()
                                            enc.stdin.write(mid.tobytes())
                                        out_idx += 1
                                    enc.stdin.write(raw_next)
                                    out_idx += 1
                                    raw_prev, t_prev = raw_next, t_next
                                    in_idx += 1
                        enc.stdin.close()
                        dec.wait()
                        enc.wait()
                        if fps_out.is_file() and fps_out.stat().st_size > 0:
                            cur_in = fps_out
                            used_rife = True
                            engines_used.append(f"rife_cuda_{cloud_fps}fps")
                    except Exception as rerr:
                        print(f"[enhance] {sid} CUDA RIFE failed (skipping slow CPU minterpolate): {rerr}", flush=True)
                if not used_rife:
                    print(f"[enhance] {sid} WARNING: GPU RIFE unavailable; keeping native 24fps instead of slow 10-min CPU minterpolate.", flush=True)
                    engines_used.append("native_24fps_rife_skipped")

            if cur_in != clip:
                shutil.move(str(cur_in), str(clip))
                state["shots"].setdefault(sid, {})["enhanced"] = {
                    "cloud_upscale": cloud_upscale,
                    "cloud_fps": cloud_fps,
                    "engines": engines_used,
                    "elapsed_sec": round(time.time() - t_enh, 1),
                }
                save()

    state["phase"] = "done"
    state["done"] = True
    save()
except Exception as e:
    state["error"] = str(e)
    state["done"] = True
    save()
    raise
finally:
    _telemetry_stop.set()
'''.lstrip()


def proxy_put_json(base: str, token: str, remote_rel: str, payload: dict[str, Any]) -> int:
    url = f"{base.rstrip('/')}/api/contents/{remote_rel.lstrip('/')}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"X-Colab-Runtime-Proxy-Token": token, "Content-Type": "application/json"},
        method="PUT",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.status


def proxy_upload_bytes(base: str, token: str, remote_rel: str, raw: bytes) -> int:
    return proxy_put_json(
        base,
        token,
        remote_rel,
        {"type": "file", "format": "base64", "content": base64.b64encode(raw).decode("ascii")},
    )


def proxy_get_bytes(base: str, token: str, remote_rel: str) -> bytes:
    url = f"{base.rstrip('/')}/files/{remote_rel.lstrip('/')}"
    req = urllib.request.Request(url, headers={"X-Colab-Runtime-Proxy-Token": token})
    with urllib.request.urlopen(req, timeout=300) as resp:
        return resp.read()


def compute_resume_skips(work_dir: Path, sb: dict[str, Any], force: bool = False) -> list[str]:
    if force:
        return []
    state_path = work_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {"shots": {}}
    skips: list[str] = []
    for shot in sb["shots"]:
        sid = shot["id"]
        raw_mp4 = work_dir / "shots" / sid / "raw.mp4"
        if state.get("shots", {}).get(sid, {}).get("status") == "done" and raw_mp4.is_file() and raw_mp4.stat().st_size > 0:
            skips.append(sid)
    return skips


def upload_job(
    work_dir: Path,
    base: str,
    token: str,
    only_shots: list[str] | None = None,
    force: bool = False,
    override_seed: int | None = None,
    phase: str = "all",
    only_bgm: list[str] | None = None,
    only_voices: list[str] | None = None,
    only_cover: bool = False,
    config_only: bool = False,
) -> dict[str, Any]:
    sb_path = work_dir / "storyboard.json"
    sb = json.loads(sb_path.read_text(encoding="utf-8"))
    errs = validate_storyboard(sb)
    if errs:
        raise ValueError("Invalid storyboard.json:\n- " + "\n- ".join(errs))

    for d in ("content/ff_work", "content/ff_work/bgm", "content/ff_work/audio"):
        try:
            proxy_put_json(base, token, d, {"type": "directory"})
        except Exception:
            pass

    uploaded: list[str] = []
    only_v_set = set(only_voices or [])
    only_b_set = set(only_bgm or [])

    if not config_only:
        vr_cfg = (sb.get("audio") or {}).get("vocal_remix") or {}
        if vr_cfg.get("enabled") and vr_cfg.get("provider", "colab_acemusic_flash_orig_inst") in ("colab_acemusic_flash_orig_inst", "colab_soulx_singer_cover", "colab_acemusic_flash_cover", "colab_acestep_cover"):
            raw_src = str(vr_cfg.get("source_song_path") or (sb.get("audio") or {}).get("source_audio_path") or "").strip()
            if raw_src:
                sp = Path(raw_src) if Path(raw_src).is_absolute() else (work_dir / raw_src)
                if sp.is_file():
                    srp = "content/ff_work/audio/source_song.wav"
                    if sp.suffix.lower() == ".wav":
                        proxy_upload_bytes(base, token, srp, sp.read_bytes())
                    else:
                        tmp_wav = work_dir / "audio" / "_upload_source_song.wav"
                        tmp_wav.parent.mkdir(parents=True, exist_ok=True)
                        subprocess.run(["ffmpeg", "-y", "-i", str(sp), "-ar", "44100", "-ac", "2", str(tmp_wav)], check=True, capture_output=True)
                        proxy_upload_bytes(base, token, srp, tmp_wav.read_bytes())
                        tmp_wav.unlink(missing_ok=True)
                    uploaded.append(srp)
            vref_rel = str(vr_cfg.get("voice_ref_path") or "").strip()
            if vref_rel:
                vp = Path(vref_rel) if Path(vref_rel).is_absolute() else (work_dir / vref_rel)
                if vp.is_file():
                    vrp = "content/ff_work/audio/voice_ref.wav"
                    if vp.suffix.lower() == ".wav":
                        proxy_upload_bytes(base, token, vrp, vp.read_bytes())
                    else:
                        tmp_vr = work_dir / "audio" / "_upload_voice_ref.wav"
                        tmp_vr.parent.mkdir(parents=True, exist_ok=True)
                        subprocess.run(["ffmpeg", "-y", "-i", str(vp), "-ar", "24000", "-ac", "1", str(tmp_vr)], check=True, capture_output=True)
                        proxy_upload_bytes(base, token, vrp, tmp_vr.read_bytes())
                        tmp_vr.unlink(missing_ok=True)
                    uploaded.append(vrp)
        for seg in sb.get("bgm_segments", []):
            sid = seg["id"]
            if seg.get("provider") in ("colab_acestep", "colab_acemusic_flash") and sid not in only_b_set and not force:
                bp = work_dir / "bgm" / f"{sid}.wav"
                if bp.is_file():
                    brp = f"content/ff_work/bgm/{sid}.wav"
                    proxy_upload_bytes(base, token, brp, bp.read_bytes())
                    uploaded.append(brp)

        for c in sb.get("cast", []):
            if c.get("image_path"):
                lp = work_dir / c["image_path"]
                if lp.is_file():
                    rp = f"content/ComfyUI/input/{c['id']}.jpg"
                    proxy_upload_bytes(base, token, rp, lp.read_bytes())
                    uploaded.append(rp)
            for ridx, rel_extra in enumerate((c.get("extra_image_paths") or [])[:5], start=1):
                if rel_extra:
                    ep = work_dir / rel_extra
                    if ep.is_file():
                        erp = f"content/ComfyUI/input/{c['id']}_ref{ridx}.jpg"
                        proxy_upload_bytes(base, token, erp, ep.read_bytes())
                        uploaded.append(erp)
            # Upload pre-existing cast voice anchor (skip if hot-rerolling this voice)
            vrel = c.get("voice_path") or f"cast/{c['id']}_voice.wav"
            vp = work_dir / vrel
            if c.get("voice_provider", "bootstrap_first") != "none" and c["id"] not in only_v_set and vp.is_file():
                vrp = f"content/ComfyUI/input/{c['id']}_voice.wav"
                proxy_upload_bytes(base, token, vrp, vp.read_bytes())
                uploaded.append(vrp)

        for idx, shot in enumerate(sb["shots"]):
            sid = shot["id"]
            if shot.get("keyframe_start"):
                lp = work_dir / shot["keyframe_start"]
                if lp.is_file():
                    rp = f"content/ComfyUI/input/{sid}_kf.jpg"
                    proxy_upload_bytes(base, token, rp, lp.read_bytes())
                    uploaded.append(rp)
            if shot.get("keyframe_end"):
                lep = work_dir / shot["keyframe_end"]
                if lep.is_file():
                    rp_end = f"content/ComfyUI/input/{sid}_kf_end.jpg"
                    proxy_upload_bytes(base, token, rp_end, lep.read_bytes())
                    uploaded.append(rp_end)
            if shot.get("drive_video"):
                dp = work_dir / shot["drive_video"]
                if dp.is_file():
                    drp = f"content/ComfyUI/input/{sid}_drive.mp4"
                    proxy_upload_bytes(base, token, drp, dp.read_bytes())
                    uploaded.append(drp)
            if shot.get("audio_guide"):
                ag_raw = Path(shot["audio_guide"])
                agp = ag_raw if ag_raw.is_absolute() else (work_dir / ag_raw)
                if agp.is_file():
                    agrp = f"content/ComfyUI/input/{sid}_audio_guide.wav"
                    proxy_upload_bytes(base, token, agrp, agp.read_bytes())
                    uploaded.append(agrp)
            # Upload previous shot's tail frame locally when prev_tail / motion_extend is used and prev shot already exists locally
            needs_prev_tail = (shot.get("h3_mode") == "motion_extend") or (shot.get("keyframe_start_mode") == "prev_tail")
            if needs_prev_tail and idx > 0 and (not only_shots or sid in only_shots):
                prev_sid = sb["shots"][idx - 1]["id"]
                prev_mp4 = work_dir / "shots" / prev_sid / "raw.mp4"
                if prev_mp4.is_file():
                    tail_local = work_dir / "shots" / sid / "prev_tail.jpg"
                    tail_local.parent.mkdir(parents=True, exist_ok=True)
                    subprocess.run(
                        ["ffmpeg", "-y", "-sseof", "-0.08", "-i", str(prev_mp4), "-frames:v", "1", "-q:v", "2", str(tail_local)],
                        check=True, capture_output=True,
                    )
                    if not tail_local.is_file() or tail_local.stat().st_size < 1024:
                        subprocess.run(
                            ["ffmpeg", "-y", "-sseof", "-0.25", "-i", str(prev_mp4), "-frames:v", "1", "-q:v", "2", str(tail_local)],
                            check=True, capture_output=True,
                        )
                    rp = f"content/ComfyUI/input/{sid}_prev_tail.jpg"
                    proxy_upload_bytes(base, token, rp, tail_local.read_bytes())
                    uploaded.append(rp)

    skips = compute_resume_skips(work_dir, sb, force=force or bool(only_shots))
    job_cfg = {
        "phase": phase,
        "only_shots": only_shots or [],
        "only_bgm": only_bgm or [],
        "only_voices": only_voices or [],
        "only_cover": bool(only_cover),
        "skip_shots": skips,
        "override_seed": override_seed,
        "force": force,
    }
    fresh_state = {"phase": "queued", "bgm": {}, "voices": {}, "shots": {}, "done": False}
    # Merge built-in + user custom workflow templates (SQLite <data_root>/frameforge.db) into one uploadable database file
    merged_wf_templates: dict[str, dict[str, Any]] = {}
    try:
        _backend_dir = SKILL_ROOT.parents[1] / "studio" / "backend"
        if _backend_dir.is_dir() and str(_backend_dir) not in sys.path:
            sys.path.insert(0, str(_backend_dir))
        from storage import list_style_templates as _list_style_templates
        for _item in (_list_style_templates().get("workflow_templates") or []):
            if isinstance(_item, dict) and _item.get("id"):
                merged_wf_templates[_item["id"]] = _item
    except Exception:
        builtin_wf_path = SKILL_ROOT / "references" / "workflow_templates.json"
        if builtin_wf_path.is_file():
            try:
                for _item in (json.loads(builtin_wf_path.read_text(encoding="utf-8")).get("workflow_templates") or []):
                    if isinstance(_item, dict) and _item.get("id"):
                        merged_wf_templates[_item["id"]] = _item
            except Exception:
                pass
    wf_db_bytes = json.dumps({"workflow_templates": list(merged_wf_templates.values())}, ensure_ascii=False, indent=2).encode("utf-8")

    for rp, raw in [
        ("content/ff_work/storyboard.json", sb_path.read_bytes()),
        ("content/ff_work/h3_ref2va.json", (SKILL_ROOT / "references" / "h3_ref2va.json").read_bytes()),
        ("content/ff_work/h3_motion_extend.json", (SKILL_ROOT / "references" / "h3_motion_extend.json").read_bytes()),
        ("content/ff_work/workflow_templates.json", wf_db_bytes),
        ("content/ff_work/job_config.json", json.dumps(job_cfg, ensure_ascii=False, indent=2).encode("utf-8")),
        ("content/ff_work/state.json", json.dumps(fresh_state, ensure_ascii=False).encode("utf-8")),
        ("content/ff_work/run_bgm.py", REMOTE_BGM_RUNNER_TEMPLATE.encode("utf-8")),
        ("content/ff_work/run_local.py", REMOTE_RUNNER_TEMPLATE.encode("utf-8")),
    ]:
        proxy_upload_bytes(base, token, rp, raw)
        uploaded.append(rp)

    print(
        f"[OK] Uploaded {len(uploaded)} files to Colab runtime "
        f"(phase={phase}, config_only={config_only}, skip_resume={skips}, only={only_shots or []}, only_bgm={only_bgm or []}, only_voices={only_voices or []})"
    )
    return {"uploaded": uploaded, "job_config": job_cfg}


def maybe_extract_cast_voice(work_dir: Path, sb: dict[str, Any], sid: str, raw_mp4: Path) -> None:
    """If a shot features a single bootstrap_first cast member without a voice file yet, extract it."""
    shot = next((s for s in sb["shots"] if s["id"] == sid), None)
    if not shot or not (shot.get("dialogue") or "").strip():
        return
    refs = shot.get("cast_refs") or []
    if len(refs) != 1:
        return
    cid = refs[0]
    cast_item = next((c for c in sb.get("cast", []) if c["id"] == cid), None)
    if not cast_item or cast_item.get("voice_provider", "bootstrap_first") != "bootstrap_first":
        return
    vpath = work_dir / (cast_item.get("voice_path") or f"cast/{cid}_voice.wav")
    if vpath.is_file():
        return
    vpath.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_mp4), "-vn", "-ac", "1", "-ar", "24000", str(vpath)],
        check=False,
        capture_output=True,
    )


def sync_loop(work_dir: Path, base: str, token: str, poll_sec: int = 15, offline_html: bool = False) -> int:
    sb = json.loads((work_dir / "storyboard.json").read_text(encoding="utf-8"))
    cast_map = {c["id"]: c for c in sb.get("cast", [])}
    state_path = work_dir / "state.json"
    local_state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {"bgm": {}, "voices": {}, "shots": {}}
    local_state.setdefault("bgm", {})
    local_state.setdefault("voices", {})
    local_state.setdefault("shots", {})
    downloaded_bgm: set[str] = set()
    downloaded_voices: set[str] = set()
    downloaded_shots: set[str] = set()
    last_sig = ""

    while True:
        time.sleep(poll_sec)
        try:
            remote_st = json.loads(proxy_get_bytes(base, token, "content/ff_work/state.json").decode("utf-8"))
        except Exception as e:
            print("[POLL_WARN]", e, flush=True)
            continue

        local_state["phase"] = remote_st.get("phase", local_state.get("phase", ""))

        # Sync Phase -1 AI BGM segments immediately so Tab 3 plays them live
        for bid, binfo in remote_st.get("bgm", {}).items():
            local_state["bgm"][bid] = dict(binfo)
            if binfo.get("status") == "done" and bid not in downloaded_bgm and binfo.get("remote_file"):
                bdst = work_dir / "bgm" / f"{bid}.wav"
                bdst.parent.mkdir(parents=True, exist_ok=True)
                bdst.write_bytes(proxy_get_bytes(base, token, binfo["remote_file"]))
                downloaded_bgm.add(bid)
                print(f"[BGM_DOWNLOADED] {bid} -> {bdst.name} ({binfo.get('elapsed_sec')}s)", flush=True)

        # Sync Parody / Cover Vocal Remix immediately so Tab 3 plays & reviews it live on the warm GPU!
        vr_info = remote_st.get("vocal_remix")
        if isinstance(vr_info, dict) and vr_info:
            local_state["vocal_remix"] = dict(vr_info)
            if vr_info.get("status") == "done" and "vocal_remix" not in downloaded_bgm and vr_info.get("remote_file"):
                adst = work_dir / "audio" / "cover_song.wav"
                adst.parent.mkdir(parents=True, exist_ok=True)
                adst.write_bytes(proxy_get_bytes(base, token, vr_info["remote_file"]))
                vdst_cov = None
                if vr_info.get("vocals_remote_file"):
                    vdst_cov = work_dir / "audio" / "cover_vocals.wav"
                    vdst_cov.write_bytes(proxy_get_bytes(base, token, vr_info["vocals_remote_file"]))
                # Auto-wire cover song into storyboard.audio for downstream lip-sync & Gate 4 postprocess
                try:
                    sb_p = work_dir / "storyboard.json"
                    sb_cur = json.loads(sb_p.read_text(encoding="utf-8"))
                    sb_cur.setdefault("audio", {})["source_audio_path"] = "audio/cover_song.wav"
                    if vdst_cov and vdst_cov.is_file():
                        sb_cur["audio"]["vocals_path"] = "audio/cover_vocals.wav"
                    sb_p.write_text(json.dumps(sb_cur, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                except Exception:
                    pass
                downloaded_bgm.add("vocal_remix")
                print(f"[COVER_DOWNLOADED] cover_song.wav ({vr_info.get('elapsed_sec')}s)", flush=True)

        # Sync Phase 0 cast voice anchors immediately so Tab 3 plays them live
        for cid, vinfo in remote_st.get("voices", {}).items():
            local_state["voices"][cid] = dict(vinfo)
            if vinfo.get("status") == "done" and cid not in downloaded_voices and vinfo.get("remote_file"):
                vrel = cast_map.get(cid, {}).get("voice_path") or f"cast/{cid}_voice.wav"
                vdst = work_dir / vrel
                vdst.parent.mkdir(parents=True, exist_ok=True)
                vdst.write_bytes(proxy_get_bytes(base, token, vinfo["remote_file"]))
                downloaded_voices.add(cid)
                print(f"[VOICE_DOWNLOADED] {cid} -> {vdst.name} ({vinfo.get('elapsed_sec')}s)", flush=True)

        # Sync Phase 1 shots
        for sid, info in remote_st.get("shots", {}).items():
            if info.get("status") == "skipped_resume":
                continue
            local_state["shots"][sid] = dict(info)
            if info.get("status") == "done" and sid not in downloaded_shots:
                dst = work_dir / "shots" / sid / "raw.mp4"
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(proxy_get_bytes(base, token, info["remote_file"]))
                downloaded_shots.add(sid)
                print(f"[DOWNLOADED] {sid} -> {dst.name} ({info.get('elapsed_sec')}s)", flush=True)

        # Best-effort sync of 5s GPU & VRAM telemetry log (gpu_telemetry.jsonl)
        try:
            tel_raw = proxy_get_bytes(base, token, "content/ff_work/gpu_telemetry.jsonl")
            if tel_raw:
                (work_dir / "gpu_telemetry.jsonl").write_bytes(tel_raw)
        except Exception:
            pass

        sig = json.dumps(local_state, sort_keys=True)
        if sig != last_sig:
            state_path.write_text(json.dumps(local_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if offline_html:
                build_studio_html(work_dir, default_tab="progress")
            # Best-effort notify local FrameForge Studio daemon so connected browsers auto-refresh live
            try:
                ntf_req = urllib.request.Request(
                    f"http://127.0.0.1:8765/api/works/{sb['work_id']}/notify",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                urllib.request.urlopen(ntf_req, timeout=1.0).read()
            except Exception:
                pass
            last_sig = sig

        if remote_st.get("done"):
            if remote_st.get("error"):
                print("[REMOTE_ERROR]", remote_st["error"], flush=True)
                return 1
            print(
                f"[ALL_DONE] {len(downloaded_bgm)} bgm(s), {len(downloaded_voices)} voice(s), {len(downloaded_shots)} shot(s) downloaded.",
                flush=True,
            )
            return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="FrameForge official Colab runtime proxy runner")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_up = sub.add_parser("upload", help="Upload assets, storyboard, workflows, and remote runner")
    p_up.add_argument("--work", required=True)
    p_up.add_argument("--base", required=True)
    p_up.add_argument("--token", required=True)
    p_up.add_argument("--phase", choices=["all", "bgm", "audio", "shots"], default="all")
    p_up.add_argument("--only", nargs="*", default=None)
    p_up.add_argument("--only-bgm", nargs="*", default=None)
    p_up.add_argument("--only-voice", nargs="*", default=None)
    p_up.add_argument("--only-cover", action="store_true", help="Reroll only the ACE-Step Cover/Repaint vocal remix")
    p_up.add_argument("--force", action="store_true")
    p_up.add_argument("--seed", type=int, default=None)
    p_up.add_argument(
        "--config-only",
        action="store_true",
        help="Skip re-uploading images/voices/BGM/drive videos already on Colab; only upload storyboard, workflows, job_config, and runner scripts (<2s).",
    )

    p_sync = sub.add_parser("sync", help="Poll remote state.json, download shots, and notify Studio")
    p_sync.add_argument("--work", required=True)
    p_sync.add_argument("--base", required=True)
    p_sync.add_argument("--token", required=True)
    p_sync.add_argument("--poll-sec", type=int, default=15)
    p_sync.add_argument("--offline-html", action="store_true", help="Also generate legacy static output/studio.html")

    args = ap.parse_args()
    if args.cmd == "upload":
        upload_job(
            Path(args.work),
            args.base,
            args.token,
            only_shots=args.only,
            force=args.force,
            override_seed=args.seed,
            phase=args.phase,
            only_bgm=args.only_bgm,
            only_voices=args.only_voice,
            only_cover=args.only_cover,
            config_only=args.config_only,
        )
        return 0
    if args.cmd == "sync":
        return sync_loop(Path(args.work), args.base, args.token, poll_sec=args.poll_sec, offline_html=args.offline_html)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
