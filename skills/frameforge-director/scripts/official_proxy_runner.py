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
vr_provider = vr_cfg.get("provider", "colab_acestep_cover")
only_cover = bool(cfg.get("only_cover"))
_CLOUD_COVER_PROVIDERS = ("colab_acestep_cover", "colab_acemusic_flash_cover", "colab_soulx_singer_cover")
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
            subprocess.run([cli, "download", "--sheetsage2"], check=True)
            subprocess.run([cli, "setup", "--sheetsage2"], check=True)
            marker.write_text("ok", encoding="utf-8")
    return cli

try:
    pipe = None
    if acestep_segs or (needs_cover and vr_provider == "colab_acestep_cover"):
        try:
            from acestep.pipeline_ace_step import ACEStepPipeline
        except ImportError:
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "-q", "git+https://github.com/ace-step/ACE-Step.git"],
                check=True,
            )
            from acestep.pipeline_ace_step import ACEStepPipeline
        pipe = ACEStepPipeline(checkpoint_dir="/content/acestep_ckpt", dtype="bfloat16", cpu_offload=False)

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

        state["bgm"][sid] = {"status": "running", "seed": seed, "duration_sec": round(target_dur, 1)}
        save()
        t0 = time.time()
        pipe(
            audio_duration=target_dur,
            prompt=prompt,
            lyrics="[inst]",
            infer_step=27,
            guidance_scale=12.0,
            manual_seeds=[seed],
            save_path=str(dst),
        )
        state["bgm"][sid] = {
            "status": "done",
            "seed": seed,
            "duration_sec": round(target_dur, 1),
            "elapsed_sec": round(time.time() - t0, 1),
            "remote_file": f"content/ff_work/bgm/{sid}.wav",
        }
        save()

    # ---------- ACE-Music-V1-Flash BGM Segments (48kHz Stereo, Qwen3.5-2B Looped Transformer + DiT) ----------
    if flash_segs:
        am_cli = _ensure_acemusic_cli(need_sheetsage2=False)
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

    # ---------- Parody / Cover Vocal Remix (ACE-Step 1.5 OR ACE-Music-V1-Flash + Cloud L4 Demucs) ----------
    if needs_cover:
        AUDIO_OUT = WORK / "audio"
        AUDIO_OUT.mkdir(parents=True, exist_ok=True)
        src_song = AUDIO_OUT / "source_song.wav"
        cover_dst = AUDIO_OUT / "cover_song.wav"
        cover_vocals = AUDIO_OUT / "cover_vocals.wav"
        if not src_song.is_file():
            raise RuntimeError("Vocal remix enabled but /content/ff_work/audio/source_song.wav was not uploaded")

        # Probe source song duration
        pr_dur = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nk=1:nw=1", str(src_song)],
            check=True, capture_output=True, text=True,
        )
        song_dur = max(10.0, min(240.0, float(pr_dur.stdout.strip() or 30.0)))
        c_seed = int(override_seed) if override_seed is not None else (
            int(vr_cfg["seed"]) if int(vr_cfg.get("seed", -1)) >= 0 else random.randint(0, 2**31 - 1)
        )
        ref_strength = float(vr_cfg.get("ref_audio_strength", 0.65))
        style_p = (vr_cfg.get("style_prompt") or "expressive studio lead vocal, crisp diction, well-balanced mix").strip()
        lyrics_txt = (vr_cfg.get("lyrics") or "[inst]").strip()
        r_start = vr_cfg.get("repaint_start")
        r_end = vr_cfg.get("repaint_end")

        state["phase"] = "vocal_remix"
        state["vocal_remix"] = {"status": "running", "engine": vr_provider, "seed": c_seed, "duration_sec": round(song_dur, 1)}
        save()
        t_vr = time.time()

        if vr_provider == "colab_soulx_singer_cover":
            # 1) Separate original song into clean dry vocals + 100% lossless original instrumental via Demucs
            if shutil.which("demucs") is None:
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "demucs"], check=True)
            orig_sep = AUDIO_OUT / "soulx_demucs"
            subprocess.run(
                [sys.executable, "-m", "demucs", "--two-stems=vocals", "-o", str(orig_sep), str(src_song)],
                check=True, capture_output=True,
            )
            orig_vocals = next(iter(orig_sep.rglob("vocals.wav")), None)
            orig_inst = next(iter(orig_sep.rglob("no_vocals.wav")), None)
            if not orig_vocals or not orig_inst:
                raise RuntimeError("SoulX-Singer Demucs stem separation failed to produce vocals.wav / no_vocals.wav")

            # 2) Ensure Soul-AILab/SoulX-Singer repo & HuggingFace weights are present
            sx_repo = Path("/content/SoulX-Singer")
            if not (sx_repo / "cli" / "inference.py").is_file():
                subprocess.run(
                    ["git", "clone", "--depth", "1", "https://github.com/Soul-AILab/SoulX-Singer.git", str(sx_repo)],
                    check=True,
                )
            sx_ckpt = sx_repo / "pretrained_models" / "SoulX-Singer"
            sx_prep = sx_repo / "pretrained_models" / "SoulX-Singer-Preprocess"
            if not (sx_ckpt / "model.pt").is_file() or not sx_prep.is_dir():
                from huggingface_hub import snapshot_download
                snapshot_download("Soul-AILab/SoulX-Singer", local_dir=str(sx_ckpt))
                snapshot_download("Soul-AILab/SoulX-Singer-Preprocess", local_dir=str(sx_prep))

            # 3) Run SoulX-Singer lyric-change synthesis (keep original F0/rhythm, replace lyrics & optional voice timbre)
            sx_work = AUDIO_OUT / "soulx_work"
            sx_work.mkdir(parents=True, exist_ok=True)
            voice_ref = AUDIO_OUT / "voice_ref.wav"
            prompt_audio = voice_ref if voice_ref.is_file() else orig_vocals
            (sx_work / "new_lyrics.txt").write_text(lyrics_txt, encoding="utf-8")
            sx_script = sx_work / "run_soulx.py"
            sx_script.write_text(
                "import json, sys\n"
                "from pathlib import Path\n"
                "sys.path.insert(0, '/content/SoulX-Singer')\n"
                "import torch\n"
                "from cli.inference import build_model, process\n"
                "from soulxsinger.utils.file_utils import load_config\n"
                "from preprocess.pipeline import PreprocessPipeline\n"
                "sx_work = Path(sys.argv[1])\n"
                "orig_voc = sys.argv[2]\n"
                "prompt_aud = sys.argv[3]\n"
                "new_lyr = (sx_work / 'new_lyrics.txt').read_text(encoding='utf-8').strip()\n"
                "device = 'cuda' if torch.cuda.is_available() else 'cpu'\n"
                "prep = PreprocessPipeline(device=device, language='Mandarin', save_dir=str(sx_work / 'prep'), vocal_sep=False)\n"
                "prep.run(audio_path=orig_voc, vocal_sep=False, max_merge_duration=60000, top_db=-40)\n"
                "target_meta = next(iter((sx_work / 'prep').rglob('metadata.json')))\n"
                "meta_obj = json.loads(target_meta.read_text(encoding='utf-8'))\n"
                "clean_chars = [c for c in new_lyr if c.strip() and c not in '[]()（）【】，。！？,.!?;；\\n\\r']\n"
                "if isinstance(meta_obj, list) and clean_chars:\n"
                "    ci = 0\n"
                "    for seg in meta_obj:\n"
                "        if isinstance(seg, dict) and 'text' in seg:\n"
                "            seg_len = max(1, len([ch for ch in str(seg.get('text','')) if ch.strip()]))\n"
                "            seg['text'] = ''.join(clean_chars[ci:ci+seg_len]) or seg['text']\n"
                "            ci += seg_len\n"
                "    target_meta.write_text(json.dumps(meta_obj, ensure_ascii=False, indent=2), encoding='utf-8')\n"
                "prompt_meta = target_meta\n"
                "if Path(prompt_aud).resolve() != Path(orig_voc).resolve():\n"
                "    prep_p = PreprocessPipeline(device=device, language='Mandarin', save_dir=str(sx_work / 'prep_prompt'), vocal_sep=False)\n"
                "    prep_p.run(audio_path=prompt_aud, vocal_sep=False, max_merge_duration=60000, top_db=-40)\n"
                "    prompt_meta = next(iter((sx_work / 'prep_prompt').rglob('metadata.json')))\n"
                "cfg_sx = load_config('/content/SoulX-Singer/pretrained_models/SoulX-Singer/config.yaml')\n"
                "mdl = build_model(cfg_sx, '/content/SoulX-Singer/pretrained_models/SoulX-Singer/model.pt', device=device)\n"
                "out_dir = sx_work / 'out'\n"
                "out_dir.mkdir(parents=True, exist_ok=True)\n"
                "process(model=mdl, prompt_audio=prompt_aud, prompt_meta=str(prompt_meta), target_meta=str(target_meta), output_dir=out_dir, device=device)\n",
                encoding="utf-8",
            )
            subprocess.run([sys.executable, str(sx_script), str(sx_work), str(orig_vocals), str(prompt_audio)], check=True)
            synth_voc = next(iter((sx_work / "out").rglob("*.wav")), None)
            if not synth_voc:
                raise RuntimeError("SoulX-Singer inference finished without producing a .wav vocal track")
            shutil.copy2(str(synth_voc), str(cover_vocals))
            # 4) Mix new dry vocals cleanly back onto 100% lossless original instrumental
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(orig_inst), "-i", str(cover_vocals),
                    "-filter_complex", "[0:a]volume=0.95[inst];[1:a]volume=1.05[voc];[inst][voc]amix=inputs=2:duration=longest:dropout_transition=2[out]",
                    "-map", "[out]", "-ar", "48000", "-ac", "2", str(cover_dst),
                ],
                check=True, capture_output=True,
            )
            vocals_ok = True
        elif vr_provider == "colab_acemusic_flash_cover":
            am_cli = _ensure_acemusic_cli(need_sheetsage2=True)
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
                check=True,
            )
            subprocess.run(["ffmpeg", "-y", "-i", str(tmp_cov), "-ar", "48000", "-ac", "2", str(cover_dst)], check=True, capture_output=True)
        else:
            pipe_kwargs = {
                "audio_duration": song_dur,
                "prompt": style_p,
                "lyrics": lyrics_txt,
                "infer_step": 27,
                "guidance_scale": 12.0,
                "manual_seeds": [c_seed],
                "audio2audio_enable": True,
                "ref_audio_input": str(src_song),
                "ref_audio_strength": ref_strength,
                "save_path": str(cover_dst),
            }
            if r_start is not None and r_end is not None and float(r_end) > float(r_start):
                pipe_kwargs["task"] = "repaint"
                pipe_kwargs["repaint_start"] = float(r_start)
                pipe_kwargs["repaint_end"] = float(r_end)
                pipe_kwargs["src_audio_path"] = str(src_song)
            try:
                pipe(**pipe_kwargs)
            except TypeError:
                # Graceful fallback for ACE-Step pipeline signature variants
                for _drop in ("task", "repaint_start", "repaint_end", "src_audio_path"):
                    pipe_kwargs.pop(_drop, None)
                pipe(**pipe_kwargs)

        # Extract clean vocals stem from the new cover song on L4 GPU (~3-5s) for H3 lip-sync!
        if vr_provider != "colab_soulx_singer_cover":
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
            and _vr.get("provider", "colab_acestep_cover") in ("colab_acestep_cover", "colab_acemusic_flash_cover", "colab_soulx_singer_cover")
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
        if vr_cfg.get("enabled") and vr_cfg.get("provider", "colab_acestep_cover") in ("colab_acestep_cover", "colab_acemusic_flash_cover", "colab_soulx_singer_cover"):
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
