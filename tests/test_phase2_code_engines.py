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

            self.assertIn("bpy.ops.render.render(animation=True)", p3d.read_text(encoding="utf-8"))
            self.assertIn("grease_pencils", p2d.read_text(encoding="utf-8"))
            self.assertIn("BLENDER_WORKBENCH", pprev.read_text(encoding="utf-8"))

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


if __name__ == "__main__":
    unittest.main()
