# -*- coding: utf-8 -*-
"""FrameForge batch shot runner for Colab ComfyUI (supports resume & single-shot reroll).

Usage:
  python engines/colab_comfyui/runner.py --work works/my_drama --url https://xxx.trycloudflare.com
  python engines/colab_comfyui/runner.py --work works/my_drama --url https://xxx.trycloudflare.com --only shot_03 --seed 12345
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from comfy_client import ComfyClient
from preview import build_studio_html
from video_md import validate_storyboard


def extract_last_frame(video_path: Path, out_jpg: Path) -> Path:
    """Extract the last frame of a shot video using ffmpeg for seamless continuation."""
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-sseof",
        "-0.15",
        "-i",
        str(video_path),
        "-update",
        "1",
        "-q:v",
        "2",
        str(out_jpg),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return out_jpg


def load_state(state_path: Path) -> dict[str, Any]:
    if state_path.is_file():
        return json.loads(state_path.read_text(encoding="utf-8"))
    return {"shots": {}}


def save_state(state_path: Path, state: dict[str, Any]) -> None:
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def resolve_work_path(work_dir: Path, rel_or_abs: str | None) -> Path | None:
    if not rel_or_abs:
        return None
    p = Path(rel_or_abs)
    return p if p.is_absolute() else (work_dir / p)


def run_work(
    work_dir: Path,
    comfy_url: str,
    only_shots: set[str] | None = None,
    force: bool = False,
    override_seed: int | None = None,
) -> dict[str, Any]:
    sb_path = work_dir / "storyboard.json"
    sb = json.loads(sb_path.read_text(encoding="utf-8"))
    errs = validate_storyboard(sb)
    if errs:
        raise ValueError("Invalid storyboard.json:\n- " + "\n- ".join(errs))

    client = ComfyClient(comfy_url)
    stats = client.health_check()
    dev = (stats.get("devices") or [{}])[0]
    print(f"[OK] Connected ComfyUI: {dev.get('name', 'unknown')} ({dev.get('vram_total', 0) / 2**30:.1f} GiB)")

    cast_map = {c["id"]: c for c in sb.get("cast", [])}
    state_path = work_dir / "state.json"
    state = load_state(state_path)
    uploaded_cache: dict[str, str] = {}

    def upload_once(local_file: Path) -> str:
        key = str(local_file.resolve())
        if key not in uploaded_cache:
            uploaded_cache[key] = client.upload_image(local_file)
        return uploaded_cache[key]

    prev_raw_mp4: Path | None = None
    for shot in sb["shots"]:
        sid = shot["id"]
        shot_dir = work_dir / "shots" / sid
        shot_dir.mkdir(parents=True, exist_ok=True)
        raw_mp4 = shot_dir / "raw.mp4"

        if shot.get("video_provider", "colab_h3") != "colab_h3":
            print(f"[SKIP] {sid}: video_provider={shot.get('video_provider')} (not colab_h3)")
            if raw_mp4.is_file():
                prev_raw_mp4 = raw_mp4
            continue

        if only_shots and sid not in only_shots:
            if raw_mp4.is_file():
                prev_raw_mp4 = raw_mp4
            continue

        shot_state = state["shots"].get(sid, {})
        if not force and shot_state.get("status") == "done" and raw_mp4.is_file() and raw_mp4.stat().st_size > 0:
            print(f"[RESUME] {sid}: already done ({raw_mp4.name}), skipping.")
            prev_raw_mp4 = raw_mp4
            continue

        h3_mode = shot.get("h3_mode", "ref2va")
        use_prev_tail = (h3_mode == "motion_extend") or (shot.get("keyframe_start_mode") == "prev_tail")
        if use_prev_tail and prev_raw_mp4 and prev_raw_mp4.is_file():
            tail_jpg = extract_last_frame(prev_raw_mp4, shot_dir / "prev_tail.jpg")
            primary_remote = upload_once(tail_jpg)
        else:
            kf = resolve_work_path(work_dir, shot.get("keyframe_start"))
            if not kf or not kf.is_file():
                raise FileNotFoundError(f"{sid}: keyframe_start missing: {kf}")
            primary_remote = upload_once(kf)

        extra_refs: list[str] = []
        for cid in shot.get("cast_refs", []):
            cast_item = cast_map.get(cid)
            if cast_item and cast_item.get("image_path"):
                cp = resolve_work_path(work_dir, cast_item["image_path"])
                if cp and cp.is_file():
                    extra_refs.append(upload_once(cp))

        seed_val = override_seed if override_seed is not None else int(shot.get("seed", -1))
        wf, used_seed = client.build_h3_workflow(
            mode=h3_mode,
            prompt=shot["prompt"],
            primary_image=primary_remote,
            duration_sec=float(shot["duration_sec"]),
            megapixels=float(shot.get("megapixels", 0.4)),
            seed=seed_val,
            extra_ref_images=extra_refs,
            filename_prefix=f"frameforge/{sb['work_id']}_{sid}",
        )

        print(f"[RUN] {sid} ({h3_mode}, {shot['duration_sec']}s, seed={used_seed})...")
        state["shots"][sid] = {"status": "running", "mode": h3_mode, "seed": used_seed}
        save_state(state_path, state)
        try:
            build_studio_html(work_dir, default_tab="progress")
        except Exception:
            pass
        t0 = time.time()
        try:
            client.queue_and_download(wf, raw_mp4)
            elapsed = round(time.time() - t0, 1)
            state["shots"][sid] = {
                "status": "done",
                "mode": h3_mode,
                "seed": used_seed,
                "elapsed_sec": elapsed,
                "raw_mp4": str(raw_mp4.relative_to(work_dir)).replace("\\", "/"),
            }
            save_state(state_path, state)
            try:
                build_studio_html(work_dir, default_tab="progress")
            except Exception:
                pass
            prev_raw_mp4 = raw_mp4
            print(f"[DONE] {sid} -> {raw_mp4.name} ({elapsed}s)")
        except Exception as e:
            state["shots"][sid] = {"status": "failed", "error": str(e), "seed": used_seed}
            save_state(state_path, state)
            try:
                build_studio_html(work_dir, default_tab="progress")
            except Exception:
                pass
            raise

    return state


def main() -> int:
    ap = argparse.ArgumentParser(description="FrameForge Colab ComfyUI batch shot runner")
    ap.add_argument("--work", required=True, help="Path to works/<work_id>")
    ap.add_argument("--url", required=True, help="ComfyUI base URL (e.g. https://xxxx.trycloudflare.com)")
    ap.add_argument("--only", nargs="*", help="Only run specific shot IDs (for single-shot reroll)")
    ap.add_argument("--force", action="store_true", help="Re-render even if already done")
    ap.add_argument("--seed", type=int, default=None, help="Override seed for reroll")
    args = ap.parse_args()

    only_set = set(args.only) if args.only else None
    run_work(
        work_dir=Path(args.work),
        comfy_url=args.url,
        only_shots=only_set,
        force=args.force or bool(only_set),
        override_seed=args.seed,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
