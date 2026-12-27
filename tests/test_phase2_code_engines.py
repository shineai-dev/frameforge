# -*- coding: utf-8 -*-
"""Unit tests for Phase 2.2 local code-animation & precision overlay engines."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "skills" / "frameforge-director" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import code_engines as ce


class TestPhase2CodeEngines(unittest.TestCase):
    def test_probe_engines_and_blender_scaffolds(self) -> None:
        info = ce.probe_engines()
        self.assertIn("ffmpeg", info)
        self.assertIn("engines", info)
        self.assertIn("blender_3d", info["engines"])

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            p3d = ce.scaffold_blender_script(tdir / "s3d.py", mode="3d", prompt="Rotating hero cube")
            p2d = ce.scaffold_blender_script(tdir / "s2d.py", mode="2d_grease_pencil")
            pprev = ce.scaffold_blender_script(tdir / "sprev.py", mode="previs")
            p3js = ce.scaffold_threejs_previs_html(tdir / "previs.html", {"duration_sec": 6, "prompt": "Walk"}, {"width": 1280, "height": 720})

            self.assertIn("bpy.ops.render.render(animation=True)", p3d.read_text(encoding="utf-8"))
            self.assertIn("grease_pencils", p2d.read_text(encoding="utf-8"))
            self.assertIn("BLENDER_WORKBENCH", pprev.read_text(encoding="utf-8"))
            t3js = p3js.read_text(encoding="utf-8")
            self.assertIn("THREE.PerspectiveCamera", t3js)
            self.assertIn("window.__ffSetTime", t3js)

    def test_render_hyperframes_and_vector_overlays_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "code_demo"
            work.mkdir(parents=True)
            sb = {
                "version": "1.0",
                "work_id": "code-demo",
                "title": "代码动画与矢量标注测试",
                "resolution": {"width": 640, "height": 360, "fps": 12},
                "audio": {"mode": "native_h3", "subtitles": False},
                "shots": [
                    {
                        "id": "shot_01",
                        "title": "标题动效与圈选标注",
                        "duration_sec": 2,
                        "video_provider": "hyperframes",
                        "prompt": "Minimal dark title card",
                        "overlays": [
                            {"type": "circle", "start_sec": 0.2, "end_sec": 1.6, "target": {"x": 0.5, "y": 0.5, "rx": 0.15, "ry": 0.15}, "label": "核心指标"},
                            {"type": "arrow", "start_sec": 0.4, "end_sec": 1.8, "target": {"x": 0.65, "y": 0.45}, "label": "看这里"},
                        ],
                    }
                ],
            }
            (work / "storyboard.json").write_text(json.dumps(sb, ensure_ascii=False), encoding="utf-8")

            res = ce.render_work_local_shots(work)
            self.assertTrue(res["ok"])
            self.assertEqual(res["count"], 1)
            self.assertTrue((work / "shots" / "shot_01" / "scene.html").is_file())
            self.assertTrue((work / "shots" / "shot_01" / "raw.mp4").is_file())
            self.assertGreater((work / "shots" / "shot_01" / "raw.mp4").stat().st_size, 1000)
            self.assertTrue((work / "shots" / "shot_01" / "final.mp4").is_file())
            self.assertGreater((work / "shots" / "shot_01" / "final.mp4").stat().st_size, 1000)

    def test_multi_provider_tts_system_config_and_duration_calibration(self) -> None:
        import base64
        import os
        from unittest.mock import MagicMock, patch
        import tts_engine as te

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            cfg_p = tdir / "config.json"
            cfg_p.write_text(json.dumps({"tts": {"provider": "system_offline"}}), encoding="utf-8")
            work = tdir / "tts_work"
            work.mkdir()
            sb = {
                "version": "1.0",
                "work_id": "tts-work",
                "title": "本地 TTS 配音测试",
                "resolution": {"width": 640, "height": 360, "fps": 12},
                "audio": {"mode": "local_tts", "subtitles": False},
                "cast": [{"id": "narrator", "name": "旁白", "voice_provider": "local_tts", "voice_sample_line": "欢迎来到科普频道。"}],
                "shots": [{"id": "shot_01", "duration_sec": 5, "video_provider": "hyperframes", "dialogue": "大家好，这是一段测试自动反推分镜时长的中文解说词。", "prompt": "card"}],
            }
            (work / "storyboard.json").write_text(json.dumps(sb, ensure_ascii=False), encoding="utf-8")

            old_env = os.environ.get("FRAMEFORGE_CONFIG")
            os.environ["FRAMEFORGE_CONFIG"] = str(cfg_p)
            try:
                res = te.generate_work_tts(work, sync_durations=True)
                self.assertTrue(res["ok"])
                self.assertEqual(res["provider"], "system_offline")
                self.assertTrue((work / "cast" / "narrator_voice.wav").is_file())
                self.assertTrue((work / "shots" / "shot_01" / "tts.wav").is_file())
                updated = json.loads((work / "storyboard.json").read_text(encoding="utf-8"))
                self.assertGreater(updated["shots"][0]["target_duration_sec"], 1.5)

                # Verify Google Gemini TTS L16 PCM -> 24kHz WAV decoding path
                fake_pcm = b"\x00\x00" * 24000  # 1.0s mono 24kHz 16-bit PCM
                fake_resp = MagicMock()
                fake_resp.read.return_value = json.dumps({
                    "candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(fake_pcm).decode("ascii")}}]}}]
                }).encode("utf-8")
                fake_resp.__enter__.return_value = fake_resp
                with patch("urllib.request.urlopen", return_value=fake_resp):
                    g_out = tdir / "gemini_out.wav"
                    g_res = te.synthesize_text(
                        "Hello Gemini TTS",
                        g_out,
                        tts_cfg={"provider": "google_gemini_tts", "google_api_key": "test-key", "google_gemini_voice": "Kore"},
                    )
                self.assertEqual(g_res["provider_used"], "google_gemini_tts:Kore")
                self.assertAlmostEqual(g_res["duration_sec"], 1.0, places=1)
            finally:
                if old_env is None:
                    os.environ.pop("FRAMEFORGE_CONFIG", None)
                else:
                    os.environ["FRAMEFORGE_CONFIG"] = old_env


if __name__ == "__main__":
    unittest.main()
