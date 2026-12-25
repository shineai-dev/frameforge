# -*- coding: utf-8 -*-
"""Zero-dependency ComfyUI HTTP API client for FrameForge (stdlib only)."""
from __future__ import annotations

import copy
import json
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

WORKFLOWS_DIR = Path(__file__).resolve().parents[1] / "references"


class ComfyClient:
    def __init__(self, base_url: str, headers: dict[str, str] | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = dict(headers or {})

    def _request(self, method: str, path: str, data: bytes | None = None, content_type: str | None = None, timeout: int = 60) -> bytes:
        hdrs = dict(self.headers)
        if content_type:
            hdrs["Content-Type"] = content_type
        req = urllib.request.Request(self.base_url + path, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")[:2000]
            raise RuntimeError(f"ComfyUI HTTP {e.code} on {method} {path}: {body}") from e

    def health_check(self) -> dict[str, Any]:
        raw = self._request("GET", "/system_stats", timeout=20)
        return json.loads(raw.decode("utf-8"))

    def upload_image(self, local_path: str | Path, overwrite: bool = True) -> str:
        p = Path(local_path)
        if not p.is_file():
            raise FileNotFoundError(f"Image not found: {p}")
        boundary = uuid.uuid4().hex
        ow = "true" if overwrite else "false"
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\n{ow}\r\n'.encode(),
            f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{p.name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode(),
            p.read_bytes(),
            f"\r\n--{boundary}--\r\n".encode(),
        ]
        raw = self._request(
            "POST",
            "/upload/image",
            data=b"".join(parts),
            content_type=f"multipart/form-data; boundary={boundary}",
            timeout=120,
        )
        up = json.loads(raw.decode("utf-8"))
        return f"{up['subfolder']}/{up['name']}" if up.get("subfolder") else up["name"]

    def build_h3_workflow(
        self,
        *,
        mode: str,
        prompt: str,
        primary_image: str,
        duration_sec: float,
        megapixels: float = 0.4,
        seed: int = -1,
        extra_ref_images: list[str] | None = None,
        ref_audios: list[str] | None = None,
        drive_video: str | None = None,
        filename_prefix: str = "frameforge/shot",
    ) -> tuple[dict[str, Any], int]:
        tpl_name = "h3_motion_extend.json" if mode == "motion_extend" else "h3_ref2va.json"
        wf = copy.deepcopy(json.loads((WORKFLOWS_DIR / tpl_name).read_text(encoding="utf-8")))

        resolved_seed = seed if seed >= 0 else random.randint(0, 2**31 - 1)
        wf["5"]["inputs"]["image"] = primary_image
        wf["7"]["inputs"]["prompt"] = prompt
        wf["56"]["inputs"]["value"] = max(2, int(round(duration_sec)))
        wf["61"]["inputs"]["megapixels"] = float(megapixels)
        wf["54"]["inputs"]["seed"] = resolved_seed
        wf["16"]["inputs"]["filename_prefix"] = filename_prefix

        refs = [r for r in (extra_ref_images or []) if r]
        if mode == "motion_extend":
            if refs:
                wf["6"]["inputs"]["image"] = refs[0]
                next_node_id = 70
                for idx, ref_img in enumerate(refs[1:], start=2):
                    nid = str(next_node_id)
                    next_node_id += 1
                    wf[nid] = {
                        "class_type": "LoadImage",
                        "inputs": {"image": ref_img},
                        "_meta": {"title": f"LoadImage (Extra Cast Ref {idx})"},
                    }
                    wf["7"]["inputs"][f"ref_images.ref_image_{idx}"] = [nid, 0]
            else:
                # No separate cast anchor supplied; reuse primary tail frame cleanly
                wf["6"]["inputs"]["image"] = primary_image
        else:
            # Dynamically attach extra cast/scene reference images into ref_image_1..N
            next_node_id = 70
            for idx, ref_img in enumerate(refs, start=1):
                nid = str(next_node_id)
                next_node_id += 1
                wf[nid] = {
                    "class_type": "LoadImage",
                    "inputs": {"image": ref_img},
                    "_meta": {"title": f"LoadImage (Extra Ref {idx})"},
                }
                wf["7"]["inputs"][f"ref_images.ref_image_{idx}"] = [nid, 0]

        audios = [a for a in (ref_audios or []) if a][:3]
        for idx, audio_name in enumerate(audios):
            aid = f"ra{idx}"
            wf[aid] = {
                "class_type": "LoadAudio",
                "inputs": {"audio": audio_name},
                "_meta": {"title": f"LoadAudio (Cast Voice Ref {idx})"},
            }
            wf["7"]["inputs"][f"ref_audios.ref_audio_{idx}"] = [aid, 0]

        if drive_video:
            wf["90"] = {
                "class_type": "LoadVideo",
                "inputs": {"file": drive_video},
                "_meta": {"title": "LoadVideo (Driving Reference Video)"},
            }
            wf["91"] = {
                "class_type": "GetVideoComponents",
                "inputs": {"video": ["90", 0]},
                "_meta": {"title": "GetVideoComponents (Extract Frame Batch)"},
            }
            wf["7"]["inputs"]["ref_videos.ref_video_0"] = ["91", 0]

        return wf, resolved_seed

    def queue_and_download(
        self,
        workflow: dict[str, Any],
        out_path: str | Path,
        poll_interval_sec: int = 10,
        timeout_min: int = 30,
    ) -> Path:
        payload = json.dumps({"prompt": workflow}, ensure_ascii=False).encode("utf-8")
        res = json.loads(self._request("POST", "/prompt", data=payload, content_type="application/json", timeout=60))
        pid = res["prompt_id"]

        t0 = time.time()
        entry: dict[str, Any] | None = None
        while True:
            time.sleep(poll_interval_sec)
            hist = json.loads(self._request("GET", f"/history/{pid}", timeout=30))
            if pid in hist:
                entry = hist[pid]
                st = entry.get("status", {})
                if st.get("status_str") == "error":
                    raise RuntimeError(f"ComfyUI execution error ({pid}): {json.dumps(st, ensure_ascii=False)[:2000]}")
                break
            if time.time() - t0 > timeout_min * 60:
                raise TimeoutError(f"Timed out waiting for ComfyUI prompt {pid} after {timeout_min} min")

        vids = [
            v
            for out_node in (entry or {}).get("outputs", {}).values()
            for v in out_node.get("images", []) + out_node.get("videos", [])
            if str(v.get("filename", "")).endswith(".mp4")
        ]
        if not vids:
            raise RuntimeError(f"No .mp4 output found in ComfyUI history for {pid}")

        v = vids[0]
        q = urllib.parse.urlencode(
            {"filename": v["filename"], "subfolder": v.get("subfolder", ""), "type": v.get("type", "output")}
        )
        data = self._request("GET", f"/view?{q}", timeout=300)
        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return dest
