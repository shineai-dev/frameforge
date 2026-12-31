# -*- coding: utf-8 -*-
"""Generate a standardized full cost & production report (cu_report.json) for a FrameForge work.

Usage:
  python pipeline/cu_report.py --work works/my_drama --runtime runtimes/r-xxx --start-cu 197.36 --end-cu 196.26 --bootstrap-sec 180
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from preview import build_studio_html


def write_cost_report(
    work_dir: Path,
    *,
    runtime: str,
    start_cu: float,
    end_cu: float,
    accelerator: str = "L4 (SHAPE_STANDARD)",
    bootstrap_sec: float = 0.0,
    local_images_generated: int = 0,
    active_runtimes_after_release: int = 0,
    hourly_rate_after_release: float = 0.0,
    offline_html: bool = False,
) -> dict[str, Any]:
    sb = json.loads((work_dir / "storyboard.json").read_text(encoding="utf-8"))
    state = json.loads((work_dir / "state.json").read_text(encoding="utf-8")) if (work_dir / "state.json").is_file() else {"shots": {}}
    post_rep_path = work_dir / "output" / "postprocess_report.json"
    post_rep = json.loads(post_rep_path.read_text(encoding="utf-8")) if post_rep_path.is_file() else {}
    final_mp4 = work_dir / "output" / "final.mp4"

    done_shots = [s for s in state.get("shots", {}).values() if s.get("status") == "done"]
    total_render_sec = round(sum(float(s.get("elapsed_sec", 0.0)) for s in done_shots), 1)
    consumed_cu = round(max(0.0, float(start_cu) - float(end_cu)), 4)
    cu_per_shot = round(consumed_cu / len(done_shots), 4) if done_shots else 0.0

    report = {
        "work_id": sb["work_id"],
        "runtime": runtime,
        "accelerator": accelerator,
        "start_cu": round(float(start_cu), 4),
        "end_cu": round(float(end_cu), 4),
        "consumed_cu": consumed_cu,
        "cu_per_shot_avg": cu_per_shot,
        "active_runtimes_after_release": int(active_runtimes_after_release),
        "hourly_rate_after_release": float(hourly_rate_after_release),
        "bootstrap_sec": round(float(bootstrap_sec), 1),
        "total_shot_render_sec": total_render_sec,
        "shots_rendered": len(done_shots),
        "shots_planned": len(sb.get("shots", [])),
        "local_images_generated": int(local_images_generated),
        "final_duration_sec": post_rep.get("total_duration_sec", 0.0),
        "final_size_mb": round(final_mp4.stat().st_size / 2**20, 2) if final_mp4.is_file() else 0.0,
        "completed_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    out_path = work_dir / "cu_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if offline_html:
        build_studio_html(work_dir, default_tab="final")
    print(
        f"[OK] Cost report written: {out_path} "
        f"(consumed={consumed_cu} CU, shots={len(done_shots)}/{len(sb.get('shots', []))}, active={active_runtimes_after_release})"
    )
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="FrameForge standardized CU & cost report builder")
    ap.add_argument("--work", required=True)
    ap.add_argument("--runtime", required=True)
    ap.add_argument("--start-cu", type=float, required=True)
    ap.add_argument("--end-cu", type=float, required=True)
    ap.add_argument("--accelerator", default="L4 (SHAPE_STANDARD)")
    ap.add_argument("--bootstrap-sec", type=float, default=0.0)
    ap.add_argument("--local-images", type=int, default=0)
    ap.add_argument("--active-after", type=int, default=0)
    ap.add_argument("--rate-after", type=float, default=0.0)
    ap.add_argument("--offline-html", action="store_true", help="Also generate legacy static output/studio.html")
    args = ap.parse_args()

    write_cost_report(
        Path(args.work),
        runtime=args.runtime,
        start_cu=args.start_cu,
        end_cu=args.end_cu,
        accelerator=args.accelerator,
        bootstrap_sec=args.bootstrap_sec,
        local_images_generated=args.local_images,
        active_runtimes_after_release=args.active_after,
        hourly_rate_after_release=args.rate_after,
        offline_html=args.offline_html,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
