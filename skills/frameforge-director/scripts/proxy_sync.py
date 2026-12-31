# -*- coding: utf-8 -*-
"""Sync rendered shots & live studio.html directly over Google official Colab runtime proxy."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from preview import build_studio_html


def fetch_bytes(base: str, token: str, remote_rel: str) -> bytes:
    req = urllib.request.Request(
        f"{base.rstrip('/')}/files/{remote_rel.lstrip('/')}",
        headers={"X-Colab-Runtime-Proxy-Token": token},
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--token", required=True)
    ap.add_argument("--remote-state", default="content/ff_work/state.json")
    ap.add_argument("--poll-sec", type=int, default=15)
    args = ap.parse_args()

    work = Path(args.work)
    downloaded: set[str] = set()
    last_sig = ""

    while True:
        time.sleep(args.poll_sec)
        try:
            st = json.loads(fetch_bytes(args.base, args.token, args.remote_state).decode("utf-8"))
        except Exception as e:
            print("[POLL_WARN]", e, flush=True)
            continue

        local_state: dict = {"shots": {}}
        for sid, info in st.get("shots", {}).items():
            local_state["shots"][sid] = dict(info)
            if info.get("status") == "done" and sid not in downloaded:
                dst = work / "shots" / sid / "raw.mp4"
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(fetch_bytes(args.base, args.token, info["remote_file"]))
                downloaded.add(sid)
                el = info.get("elapsed_sec")
                print(f"[DOWNLOADED] {sid} -> {dst.name} ({el}s)", flush=True)
                if sid == "shot_01":
                    subprocess.run(
                        ["ffmpeg", "-y", "-i", str(dst), "-vn", "-ac", "1", "-ar", "24000", str(work / "cast/naiwa_voice.wav")],
                        check=False,
                        capture_output=True,
                    )
                elif sid == "shot_04":
                    subprocess.run(
                        ["ffmpeg", "-y", "-i", str(dst), "-vn", "-ac", "1", "-ar", "24000", str(work / "cast/niulai_voice.wav")],
                        check=False,
                        capture_output=True,
                    )

        sig = json.dumps(local_state, sort_keys=True)
        if sig != last_sig:
            (work / "state.json").write_text(json.dumps(local_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if getattr(args, "offline_html", False):
                build_studio_html(work, default_tab="progress")
            last_sig = sig

        if st.get("done"):
            if st.get("error"):
                print("[REMOTE_ERROR]", st["error"], flush=True)
                return 1
            print(f"[ALL_DONE] {len(downloaded)} shots downloaded.", flush=True)
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
