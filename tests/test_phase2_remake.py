# -*- coding: utf-8 -*-
"""Phase 2.1 E2E test suite (0 CU): video_drive workflow, video_remake, setpts/source_audio/compare.mp4, QA, recipes."""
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
from postprocess import postprocess_work, probe_media
from preview import build_studio_html
from video_md import render_video_md, validate_storyboard
from video_remake import import_rea_to_storyboard, plan_continuous_segments


def _make_clip(path: Path, color: str, freq: int, dur: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"color=c={color}:s=640x360:d={dur}:r=24",
            "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={dur}",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            str(path), "-loglevel", "error",
        ],
        check=True,
    )


def _make_wav(path: Path, freq: int, dur: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={dur}",
            "-c:a", "pcm_s16le",
            str(path), "-loglevel", "error",
        ],
        check=True,
    )


class TestPhase2Remake(unittest.TestCase):
    def test_starter_recipes_valid(self) -> None:
        recipes_dir = SKILL_DIR / "references" / "recipes"
        for name in ("comedy-short-drama", "video-drive-remake"):
            rp = recipes_dir / name / "recipe.json"
            self.assertTrue(rp.is_file(), f"Missing recipe: {rp}")
            data = json.loads(rp.read_text(encoding="utf-8"))
            self.assertEqual(data["name"], name)
            self.assertIn("defaults", data)
            self.assertIn("prompt_rules", data)
            self.assertIn("lessons", data)

    def test_video_drive_workflow_builder(self) -> None:
        client = ComfyClient("http://127.0.0.1:8188")
        wf, seed = client.build_h3_workflow(
            mode="video_drive",
            prompt="motion transfer prompt",
            primary_image="cast_a.jpg",
            duration_sec=6,
            seed=777,
            extra_ref_images=["cast_b.jpg"],
            drive_video="shot_01_drive.mp4",
        )
        self.assertEqual(seed, 777)
        self.assertEqual(wf["90"]["class_type"], "LoadVideo")
        self.assertEqual(wf["90"]["inputs"]["file"], "shot_01_drive.mp4")
        self.assertEqual(wf["91"]["class_type"], "GetVideoComponents")
        self.assertEqual(wf["91"]["inputs"]["video"], ["90", 0])
        self.assertEqual(wf["7"]["inputs"]["ref_videos.ref_video_0"], ["91", 0])
        self.assertEqual(wf["7"]["inputs"]["ref_images.ref_image_1"], ["70", 0])

    def test_plan_continuous_segments_snaps_to_cuts(self) -> None:
        spans = plan_continuous_segments(0.0, 14.0, cut_points=[6.25, 10.1], min_sec=4.0, prefer_sec=6.5, max_sec=9.0)
        self.assertEqual(len(spans), 2)
        self.assertAlmostEqual(spans[0][1], 6.25, places=2)
        self.assertAlmostEqual(spans[1][0], 6.25, places=2)
        self.assertAlmostEqual(spans[1][1], 14.0, places=2)

    def test_import_rea_and_postprocess_source_audio_compare_and_qa(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_vid = tmp_path / "ref_source.mp4"
            _make_clip(src_vid, "navy", 220, dur=10.0)

            rea_dir = tmp_path / "rea_out"
            (rea_dir / "stems").mkdir(parents=True)
            _make_wav(rea_dir / "stems" / "music.wav", 330, dur=10.5)
            (rea_dir / "breakdown.json").write_text(
                json.dumps({
                    "video": str(src_vid),
                    "shots": [
                        {"id": 1, "start": 0.0, "end": 5.0, "summary": "Opening punch"},
                        {"id": 2, "start": 5.0, "end": 10.0, "summary": "Final clash"},
                    ],
                }),
                encoding="utf-8",
            )

            work = tmp_path / "remake_work"
            sb_path = import_rea_to_storyboard(
                rea_dir,
                work,
                work_id="remake-e2e",
                title="Phase 2.1 Remake E2E",
                source_video=src_vid,
                min_sec=4.0,
                prefer_sec=5.0,
                max_sec=6.0,
            )
            sb = json.loads(sb_path.read_text(encoding="utf-8"))
            self.assertEqual(validate_storyboard(sb), [])
            self.assertEqual(sb["recipe"], "video-drive-remake")
            self.assertEqual(sb["audio"]["mode"], "source_audio")
            self.assertEqual(len(sb["shots"]), 2)
            self.assertEqual(sb["shots"][0]["h3_mode"], "video_drive")
            self.assertTrue(sb["shots"][0]["representative"])
            self.assertTrue((work / sb["shots"][0]["drive_video"]).is_file())

            # Simulate rendered clips slightly longer than target_duration_sec to verify setpts alignment
            _make_clip(work / "shots" / "shot_01" / "raw.mp4", "crimson", 440, dur=5.6)
            _make_clip(work / "shots" / "shot_02" / "raw.mp4", "darkgreen", 520, dur=5.4)

            rep = postprocess_work(work)
            self.assertTrue(rep["source_audio_mixed"])
            self.assertIsNotNone(rep["compare_mp4"])
            self.assertTrue(Path(rep["compare_mp4"]).is_file())
            self.assertTrue(rep["qa"]["passed"], f"QA failed: {rep['qa']}")
            self.assertLessEqual(rep["qa"]["av_drift_ms"], 80.0)
            # Total duration should be aligned close to 10.0s via setpts
            self.assertAlmostEqual(probe_media(Path(rep["final_mp4"]))["duration"], 10.0, delta=0.25)

            studio = build_studio_html(work, default_tab="final")
            html_txt = studio.read_text(encoding="utf-8")
            self.assertIn("compare.mp4", html_txt)
            self.assertIn("Side-by-Side Compare", html_txt)

            # Verify director-grade VIDEO.md rendering
            md = render_video_md(sb)
            self.assertIn("video-drive-remake", md)
            self.assertIn("代表性先验镜", md)


if __name__ == "__main__":
    unittest.main()
