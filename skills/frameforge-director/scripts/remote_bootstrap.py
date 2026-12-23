# -*- coding: utf-8 -*-
"""Remote Colab L4 bootstrap script for FrameForge (executed via official Colab MCP execute_code).

Sets up:
  1. GPU capability (>= 8.0) & driver (>= 580) preflight check
  2. ComfyUI + CUDA 13 PyTorch + huggingface_hub + hf_xet
  3. ComfyUI-H3-Motion-Context custom node
  4. MiniMax-H3 L4 quantized 4-piece model pack (~37 GB)
  5. Headless ComfyUI server on 127.0.0.1:8188
  6. Optional cloudflared tunnel (logs to file, never PIPE) for local runner.py access
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

COMFY_DIR = Path("/content/ComfyUI")
LOG_COMFY = Path("/content/comfyui.log")
LOG_TUNNEL = Path("/content/cloudflared.log")
STATE_FILE = Path("/content/frameforge_bootstrap_state.json")

H3_L4_MODELS = [
    (
        "OliviaRossi/Minimax-h3_Singularity-x-10Eros-Max_PRISM",
        "Minimax-h3_Singularity_x_10Eros-Max_PRISM_int8.safetensors",
        "diffusion_models",
    ),
    (
        "Comfy-Org/MiniMax-H3",
        "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
        "text_encoders",
    ),
    (
        "Comfy-Org/MiniMax-H3",
        "vae/minimax_h3_video_vae_int8_convrot.safetensors",
        "vae",
    ),
    (
        "Comfy-Org/MiniMax-H3",
        "vae/minimax_h3_audio_vae_fp32.safetensors",
        "vae",
    ),
]


def preflight_check() -> dict:
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("No CUDA GPU detected. Please provision an L4 or A100 runtime.")
    cap = torch.cuda.get_device_capability(0)
    gpu_name = torch.cuda.get_device_name(0)
    vram_gib = round(torch.cuda.get_device_properties(0).total_memory / 2**30, 1)
    drv = subprocess.run(
        ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    free_gib = round(shutil.disk_usage("/content").free / 2**30, 1)
    info = {
        "gpu": gpu_name,
        "capability": list(cap),
        "vram_gib": vram_gib,
        "driver": drv,
        "free_disk_gib": free_gib,
    }
    print("[Preflight]", json.dumps(info, ensure_ascii=False))
    if cap < (8, 0):
        raise RuntimeError(f"GPU compute capability {cap} < (8, 0); int8 ConvRot requires L4/A100+.")
    if int(drv.split(".")[0]) < 580:
        raise RuntimeError(f"NVIDIA driver {drv} < 580; CUDA 13 PyTorch requires driver >= 580.")
    if free_gib < 48:
        raise RuntimeError(f"Insufficient disk space ({free_gib} GiB free); need >= 48 GiB.")
    return info


def install_comfyui() -> None:
    import torch

    if not COMFY_DIR.exists():
        subprocess.run(
            ["git", "clone", "--depth", "1", "https://github.com/Comfy-Org/ComfyUI.git", str(COMFY_DIR)],
            check=True,
        )
    if not (torch.version.cuda or "").startswith("13"):
        print("[Install] Upgrading PyTorch to CUDA 13 (cu130)...")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "-q",
                "torch",
                "torchvision",
                "torchaudio",
                "--index-url",
                "https://download.pytorch.org/whl/cu130",
            ],
            check=True,
        )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "-q",
            "-r",
            str(COMFY_DIR / "requirements.txt"),
            "huggingface_hub",
            "hf_xet",
        ],
        check=True,
    )
    mc_dir = COMFY_DIR / "custom_nodes" / "ComfyUI-H3-Motion-Context"
    if not mc_dir.exists():
        subprocess.run(
            [
                "git",
                "clone",
                "--depth",
                "1",
                "https://github.com/NikoDemon80/ComfyUI-H3-Motion-Context.git",
                str(mc_dir),
            ],
            check=True,
        )
    print("[Install] ComfyUI + Motion Context node ready.")


def download_models() -> None:
    from huggingface_hub import hf_hub_download

    t0 = time.time()
    for repo, filename, folder in H3_L4_MODELS:
        target = COMFY_DIR / "models" / folder / Path(filename).name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file():
            got = Path(hf_hub_download(repo_id=repo, filename=filename, local_dir="/content/hf"))
            shutil.move(str(got), str(target))
        print(f"[Model] {folder}/{target.name} ({target.stat().st_size / 2**30:.1f} GiB)")
    print(f"[Model] All models ready in {time.time() - t0:.1f}s.")


def start_comfyui() -> None:
    try:
        urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=2)
        print("[ComfyUI] Already running on 127.0.0.1:8188")
        return
    except Exception:
        pass

    log_fh = open(LOG_COMFY, "w", encoding="utf-8")
    subprocess.Popen(
        [
            sys.executable,
            "main.py",
            "--listen",
            "127.0.0.1",
            "--port",
            "8188",
            "--enable-cors-header",
            "--enable-compress-response-body",
        ],
        cwd=str(COMFY_DIR),
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    for _ in range(180):
        try:
            urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=2)
            print("[ComfyUI] Started on 127.0.0.1:8188")
            return
        except Exception:
            time.sleep(2)
    tail = LOG_COMFY.read_text(encoding="utf-8", errors="ignore")[-3000:]
    raise RuntimeError(f"ComfyUI failed to start:\n{tail}")


def start_tunnel() -> str:
    bin_path = Path("/content/cloudflared")
    if not bin_path.exists():
        subprocess.run(
            [
                "wget",
                "-q",
                "-O",
                str(bin_path),
                "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64",
            ],
            check=True,
        )
        subprocess.run(["chmod", "+x", str(bin_path)], check=True)

    # Always log to file, never subprocess.PIPE, to prevent buffer-full stalls
    LOG_TUNNEL.write_text("", encoding="utf-8")
    log_fh = open(LOG_TUNNEL, "a", encoding="utf-8")
    subprocess.Popen(
        [str(bin_path), "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:8188"],
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    for _ in range(60):
        time.sleep(1)
        m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", LOG_TUNNEL.read_text(encoding="utf-8", errors="ignore"))
        if m:
            url = m.group(0)
            print("[Tunnel]", url)
            return url
    raise RuntimeError("cloudflared tunnel failed to produce a trycloudflare URL.")


def bootstrap(enable_tunnel: bool = True, hf_token: str | None = None) -> dict:
    if hf_token:
        os.environ["HF_TOKEN"] = hf_token
    info = preflight_check()
    install_comfyui()
    download_models()
    start_comfyui()
    tunnel_url = start_tunnel() if enable_tunnel else ""
    result = {
        "ok": True,
        "local_url": "http://127.0.0.1:8188",
        "tunnel_url": tunnel_url,
        "hardware": info,
    }
    STATE_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[READY]", json.dumps(result, ensure_ascii=False))
    return result


if __name__ == "__main__":
    enable_tun = os.environ.get("FRAMEFORGE_TUNNEL", "1") != "0"
    bootstrap(enable_tunnel=enable_tun, hf_token=os.environ.get("HF_TOKEN"))
