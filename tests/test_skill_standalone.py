# -*- coding: utf-8 -*-
"""Verify skills/frameforge-director works 100% standalone when copied outside the main repo."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_SRC = ROOT / "skills" / "frameforge-director"


class TestSkillStandalone(unittest.TestCase):
    def test_copied_skill_runs_standalone_without_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            copied_skill = tmp_path / "installed_skill"
            shutil.copytree(
                SKILL_SRC,
                copied_skill,
                ignore=shutil.ignore_patterns("__pycache__", "models"),
            )
            work = tmp_path / "my_work"
            work.mkdir(parents=True)
            sb = {
                "version": "1.0",
                "work_id": "standalone-test",
                "title": "Standalone Skill Test",
                "resolution": {"width": 640, "height": 360, "fps": 24},
                "audio": {"mode": "native_h3", "subtitles": True, "subtitle_mode": "single"},
                "shots": [
                    {
                        "id": "shot_01",
                        "duration_sec": 3,
                        "video_provider": "colab_h3",
                        "prompt": "test standalone prompt",
                        "dialogue": "Hello standalone",
                    }
                ],
            }
            sb_path = work / "storyboard.json"
            sb_path.write_text(json.dumps(sb), encoding="utf-8")

            # Run CLI commands from tmp_path (completely outside FrameForge repo)
            subprocess.run(
                [sys.executable, str(copied_skill / "scripts" / "video_md.py"), "validate", "--storyboard", str(sb_path)],
                cwd=str(tmp_path),
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [sys.executable, str(copied_skill / "scripts" / "video_md.py"), "render", "--storyboard", str(sb_path), "--out", str(work / "VIDEO.md")],
                cwd=str(tmp_path),
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [sys.executable, str(copied_skill / "scripts" / "preview.py"), "--work", str(work), "--tab", "design"],
                cwd=str(tmp_path),
                check=True,
                capture_output=True,
            )
            self.assertTrue((work / "VIDEO.md").is_file())
            self.assertTrue((work / "output" / "studio.html").is_file())

            # Verify ComfyClient can load bundled workflow templates standalone
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    f"import sys; sys.path.insert(0, r'{copied_skill / 'scripts'}'); "
                    "from comfy_client import ComfyClient; "
                    "wf, s = ComfyClient('http://127.0.0.1:8188').build_h3_workflow(mode='ref2va', prompt='hi', primary_image='kf.jpg', duration_sec=5, seed=42); "
                    "assert s == 42 and '7' in wf",
                ],
                cwd=str(tmp_path),
                check=True,
                capture_output=True,
            )


if __name__ == "__main__":
    unittest.main()
