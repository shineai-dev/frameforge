# -*- coding: utf-8 -*-
"""M1 local end-to-end verification test (0 CU, stdlib + local FFmpeg)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / "frameforge-director"
sys.path.insert(0, str(SKILL_DIR / "scripts"))

from comfy_client import ComfyClient
from bgm_matcher import resolve_bgm_segments
from postprocess import postprocess_work, probe_media
from preview import build_preview_html
from video_md import parse_video_md, render_video_md, validate_storyboard


def make_dummy_video(path: Path, color: str, freq: int, dur: float = 2.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=640x360:d={dur}:r=24",
        "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={dur}",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        str(path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def make_dummy_bgm(path: Path, freq: int, dur: float = 4.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={dur}",
        "-c:a", "pcm_s16le",
        str(path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


class TestM1LocalE2E(unittest.TestCase):
    def test_static_json_assets_valid(self) -> None:
        for rel in (
            "references/storyboard.schema.json",
            "references/h3_ref2va.json",
            "references/h3_motion_extend.json",
            "assets/bgm/catalog.json",
        ):
            data = json.loads((SKILL_DIR / rel).read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict)

    def test_comfy_workflow_builder(self) -> None:
        client = ComfyClient("http://127.0.0.1:8188")
        wf_ref, seed_ref = client.build_h3_workflow(
            mode="ref2va",
            prompt="test prompt",
            primary_image="kf1.jpg",
            duration_sec=6,
            megapixels=0.4,
            seed=100,
            extra_ref_images=["cast_a.jpg", "cast_b.jpg"],
        )
        self.assertEqual(seed_ref, 100)
        self.assertEqual(wf_ref["5"]["inputs"]["image"], "kf1.jpg")
        self.assertEqual(wf_ref["7"]["inputs"]["ref_images.ref_image_1"], ["70", 0])
        self.assertEqual(wf_ref["7"]["inputs"]["ref_images.ref_image_2"], ["71", 0])

        wf_ext, _ = client.build_h3_workflow(
            mode="motion_extend",
            prompt="continue prompt",
            primary_image="tail.jpg",
            duration_sec=5,
            extra_ref_images=["cast_a.jpg"],
        )
        self.assertEqual(wf_ext["5"]["inputs"]["image"], "tail.jpg")
        self.assertEqual(wf_ext["6"]["inputs"]["image"], "cast_a.jpg")

    def test_video_md_roundtrip_bgm_postprocess_and_preview(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            work_dir = tmp_path / "demo_drama"
            bgm_dir = tmp_path / "bgm"
            make_dummy_bgm(bgm_dir / "cozy.wav", 260, dur=5.0)
            make_dummy_bgm(bgm_dir / "suspense.wav", 140, dur=5.0)
            catalog_path = bgm_dir / "catalog.json"
            catalog_path.write_text(
                json.dumps({
                    "version": "1.0",
                    "tracks": [
                        {"file": "cozy.wav", "mood": ["cozy", "daily", "lighthearted"]},
                        {"file": "suspense.wav", "mood": ["suspense", "tense", "twist"]},
                    ],
                }),
                encoding="utf-8",
            )

            storyboard = {
                "version": "1.0",
                "work_id": "demo-drama",
                "title": "M1 冒烟测试微短剧",
                "logline": "三镜测试：验证 VIDEO.md 双向解析、分段 BGM 闪避与转场拼片。",
                "style": "3D Pixar cute animation",
                "resolution": {"width": 640, "height": 360, "fps": 24},
                "audio": {"mode": "native_h3", "subtitles": True},
                "cast": [
                    {
                        "id": "hero",
                        "name": "大肥鱼",
                        "image_provider": "agent_image",
                        "image_path": "cast/hero.jpg",
                        "description": "蓝紫色小鲸鱼",
                    }
                ],
                "bgm_segments": [
                    {
                        "id": "bgm_01",
                        "shots": ["shot_01", "shot_02"],
                        "provider": "local_catalog",
                        "mood": ["cozy", "daily"],
                        "description": "轻松日常感",
                        "volume": 0.2,
                        "ducking": True,
                        "fade_in": 0.3,
                        "fade_out": 0.4,
                    },
                    {
                        "id": "bgm_02",
                        "shots": ["shot_03"],
                        "provider": "local_catalog",
                        "mood": ["suspense", "twist"],
                        "description": "悬疑反转",
                        "volume": 0.25,
                        "ducking": True,
                        "fade_in": 0.3,
                        "fade_out": 0.4,
                    },
                ],
                "shots": [
                    {
                        "id": "shot_01",
                        "title": "开场亮相",
                        "duration_sec": 2,
                        "video_provider": "colab_h3",
                        "h3_mode": "ref2va",
                        "cast_refs": ["hero"],
                        "prompt": "Opening shot",
                        "dialogue": "第一镜：大家好，我是大肥鱼！",
                        "transition_out": "cut",
                    },
                    {
                        "id": "shot_02",
                        "title": "连续接力",
                        "duration_sec": 2,
                        "video_provider": "colab_h3",
                        "h3_mode": "motion_extend",
                        "cast_refs": ["hero"],
                        "prompt": "Continue shot",
                        "dialogue": "第二镜：现在无缝切入叠化转场。",
                        "transition_out": "dissolve",
                        "transition_sec": 0.5,
                    },
                    {
                        "id": "shot_03",
                        "title": "反转结尾",
                        "duration_sec": 2,
                        "video_provider": "colab_h3",
                        "h3_mode": "ref2va",
                        "cast_refs": ["hero"],
                        "prompt": "Twist ending",
                        "dialogue": "第三镜：悬疑 BGM 响起来了！",
                        "transition_out": "cut",
                        "edit_prompt": "结尾弹出测试卡片（二期 Remotion 接管示例）",
                    },
                ],
            }

            self.assertEqual(validate_storyboard(storyboard), [])
            md = render_video_md(storyboard)
            parsed = parse_video_md(md)
            self.assertEqual(parsed, storyboard)

            work_dir.mkdir(parents=True, exist_ok=True)
            (work_dir / "VIDEO.md").write_text(md, encoding="utf-8")
            (work_dir / "storyboard.json").write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")

            make_dummy_video(work_dir / "shots" / "shot_01" / "raw.mp4", "blue", 440, dur=2.0)
            make_dummy_video(work_dir / "shots" / "shot_02" / "raw.mp4", "teal", 520, dur=2.0)
            make_dummy_video(work_dir / "shots" / "shot_03" / "raw.mp4", "purple", 330, dur=2.0)

            resolved = resolve_bgm_segments(parsed, work_dir, catalog_path)
            self.assertEqual(Path(resolved[0]["resolved_path"]).name, "cozy.wav")
            self.assertEqual(Path(resolved[1]["resolved_path"]).name, "suspense.wav")

            summary = postprocess_work(work_dir, catalog_path=catalog_path)
            self.assertTrue(summary["bgm_mixed"])
            self.assertTrue(summary["srt_written"])
            self.assertGreater(summary["total_duration_sec"], 5.0)

            final_info = probe_media(work_dir / "output" / "final.mp4")
            self.assertTrue(final_info["has_audio"])

            preview_html = build_preview_html(work_dir)
            self.assertTrue(preview_html.is_file())
            self.assertIn("M1 冒烟测试微短剧", preview_html.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
