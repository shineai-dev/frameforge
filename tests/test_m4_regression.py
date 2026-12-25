# -*- coding: utf-8 -*-
"""M4 regression test suite: resume skips, single-shot reroll config, cost report, studio 4-tab HTML, and skill check."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / "frameforge-director"
sys.path.insert(0, str(SKILL_DIR / "scripts"))

from bgm_matcher import resolve_bgm_segments
from comfy_client import ComfyClient
from official_proxy_runner import compute_resume_skips
from cu_report import write_cost_report
from postprocess import build_subtitle_cues, write_ass, write_srt
from preview import build_studio_html
from video_md import validate_storyboard


class TestM4Regression(unittest.TestCase):
    def test_director_skill_exists_with_frontmatter(self) -> None:
        skill = SKILL_DIR / "SKILL.md"
        self.assertTrue(skill.is_file())
        txt = skill.read_text(encoding="utf-8")
        self.assertTrue(txt.startswith("---\nname: frameforge-director\n"))
        self.assertIn("Gate 0", txt)
        self.assertIn("Gate 2A", txt)
        self.assertIn("Gate 3.2", txt)
        self.assertIn("Gate 3.5", txt)
        self.assertIn("run_bgm.py", txt)
        self.assertIn("official_proxy_runner.py", txt)
        skills_json = json.loads((ROOT / ".agents" / "skills.json").read_text(encoding="utf-8"))
        self.assertEqual(skills_json.get("entries"), [{"path": "skills"}])

    def test_phase_minus1_acestep_bgm_resolution_and_tab3_preview(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "bgm_work"
            (work / "bgm").mkdir(parents=True)
            (work / "bgm" / "bgm_01.wav").write_bytes(b"RIFF0000WAVE")
            sb = {
                "version": "1.0",
                "work_id": "bgm-work",
                "title": "Phase -1 BGM 测试",
                "resolution": {"width": 720, "height": 1280, "fps": 24},
                "audio": {"mode": "native_h3", "subtitles": True},
                "bgm_segments": [
                    {
                        "id": "bgm_01",
                        "shots": ["shot_01"],
                        "provider": "colab_acestep",
                        "mood": ["upbeat", "comedy"],
                        "description": "playful orchestral brass",
                    }
                ],
                "shots": [
                    {"id": "shot_01", "duration_sec": 6, "video_provider": "colab_h3", "prompt": "p1"}
                ],
            }
            (work / "storyboard.json").write_text(json.dumps(sb), encoding="utf-8")
            (work / "state.json").write_text(
                json.dumps({"phase": "audio_review", "bgm": {"bgm_01": {"status": "done", "elapsed_sec": 9.4}}}),
                encoding="utf-8",
            )
            resolved = resolve_bgm_segments(sb, work)
            self.assertEqual(resolved[0]["status"], "ready")
            self.assertTrue(resolved[0]["resolved_path"].endswith("bgm_01.wav"))

            # Also verify agent_audio provider (e.g. Google Flow MCP generating .mp3) is valid & discovered
            (work / "bgm" / "bgm_02.mp3").write_bytes(b"ID3fake-mp3")
            sb["bgm_segments"].append({
                "id": "bgm_02",
                "shots": ["shot_01"],
                "provider": "agent_audio",
                "mood": ["epic"],
                "description": "Google Flow generated theme",
            })
            self.assertEqual(validate_storyboard(sb), [])
            (work / "storyboard.json").write_text(json.dumps(sb), encoding="utf-8")
            resolved2 = resolve_bgm_segments(sb, work)
            self.assertEqual(resolved2[1]["status"], "ready")
            self.assertTrue(resolved2[1]["resolved_path"].endswith("bgm_02.mp3"))

            studio = build_studio_html(work, default_tab="progress")
            html_txt = studio.read_text(encoding="utf-8")
            self.assertIn("Phase -1", html_txt)
            self.assertIn("../bgm/bgm_01.wav", html_txt)
            self.assertIn("../bgm/bgm_02.mp3", html_txt)
            self.assertIn("9.4s", html_txt)

    def test_vertical_9x16_ass_sizing_and_cjk_wrapping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ass_path = Path(tmp) / "vertical.ass"
            cues = [
                {
                    "start": 0.0,
                    "end": 4.0,
                    "top": "",
                    "bottom": "妈妈刚推开门看见客厅里一片狼藉，顿时愣在原地完全不敢相信自己的眼睛！",
                    "style": "Default",
                }
            ]
            ok = write_ass(cues, ass_path, width=720, height=1280)
            self.assertTrue(ok)
            txt = ass_path.read_text(encoding="utf-8")
            # Short-edge 720 * 0.050 = 36px (NOT 1280 * 0.048 = 61px)
            self.assertIn("Style: Default,Microsoft YaHei,36,", txt)
            # Long CJK line must be explicitly wrapped with \N
            dlg = [ln for ln in txt.splitlines() if ln.startswith("Dialogue:")][0]
            self.assertIn(r"\N", dlg)

            # Explicit literal \N, real \n, and long CJK lines must not produce escaped \\N or duplicate breaks
            timeline = [{"id": "shot_01", "start_sec": 0.0, "end_sec": 10.0}]
            shots = [
                {
                    "id": "shot_01",
                    "subtitles": [
                        {"start": 0.4, "end": 3.6, "zh": r"圣诞夜还加班，真想准时下班，\N老板火气太大了……", "style": "default"},
                        {"start": 4.0, "end": 6.8, "zh": "小林！我的年终汇报\n怎么变成全员放假通知了？！", "style": "emphasis"},
                        {"start": 7.0, "end": 9.8, "zh": "这是一句没有任何手动换行符号但是长度远远超过竖屏单行安全宽度的超长中文台词测试！", "style": "default"},
                    ],
                }
            ]
            built = build_subtitle_cues(timeline, shots, mode="single")
            self.assertEqual(len(built), 3)

            ass_norm_path = Path(tmp) / "normalized.ass"
            srt_norm_path = Path(tmp) / "normalized.srt"
            self.assertTrue(write_ass(built, ass_norm_path, width=720, height=1280))
            self.assertTrue(write_srt(built, srt_norm_path))

            ass_txt = ass_norm_path.read_text(encoding="utf-8")
            srt_txt = srt_norm_path.read_text(encoding="utf-8")
            self.assertNotIn(r"\\N", ass_txt)
            self.assertNotIn(r"\N\N", ass_txt)
            self.assertIn(r"圣诞夜还加班，真想准时下班，\N老板火气太大了……", ass_txt)
            self.assertIn(r"小林！我的年终汇报\N怎么变成全员放假通知了？！", ass_txt)
            self.assertNotIn(r"\N", srt_txt)
            self.assertIn("圣诞夜还加班，真想准时下班，\n老板火气太大了……", srt_txt)

    def test_hyperframes_and_voice_bible_validation(self) -> None:
        sb = {
            "version": "1.0",
            "work_id": "m4-test",
            "title": "M4 回归测试",
            "resolution": {"width": 720, "height": 1280, "fps": 24},
            "audio": {"mode": "native_h3", "subtitles": True},
            "cast": [
                {
                    "id": "host",
                    "name": "主播",
                    "image_provider": "local_file",
                    "image_path": "cast/host.jpg",
                    "voice_provider": "bootstrap_first",
                    "voice_path": "cast/host_voice.wav",
                }
            ],
            "shots": [
                {
                    "id": "shot_01",
                    "duration_sec": 5,
                    "video_provider": "hyperframes",
                    "prompt": "HTML/CSS title card",
                },
                {
                    "id": "shot_02",
                    "duration_sec": 6,
                    "video_provider": "colab_h3",
                    "h3_mode": "ref2va",
                    "cast_refs": ["host"],
                    "prompt": "Host speaking",
                    "dialogue": "你好世界",
                },
            ],
        }
        self.assertEqual(validate_storyboard(sb), [])

    def test_resume_skips_and_cost_report_and_4tab_studio(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "m4_work"
            (work / "shots" / "shot_01").mkdir(parents=True)
            (work / "shots" / "shot_02").mkdir(parents=True)
            (work / "cast").mkdir(parents=True)
            (work / "output").mkdir(parents=True)

            (work / "shots" / "shot_01" / "raw.mp4").write_bytes(b"fake-mp4-bytes")
            (work / "cast" / "host_voice.wav").write_bytes(b"RIFF0000WAVE")
            (work / "output" / "final.mp4").write_bytes(b"fake-final-mp4-bytes")
            (work / "output" / "postprocess_report.json").write_text(
                json.dumps({"total_duration_sec": 11.0}), encoding="utf-8"
            )

            sb = {
                "version": "1.0",
                "work_id": "m4-work",
                "title": "M4 断点续传与账单测试",
                "resolution": {"width": 720, "height": 1280, "fps": 24},
                "audio": {"mode": "native_h3", "subtitles": True},
                "cast": [
                    {
                        "id": "host",
                        "name": "主播",
                        "voice_provider": "bootstrap_first",
                        "voice_path": "cast/host_voice.wav",
                    }
                ],
                "shots": [
                    {"id": "shot_01", "duration_sec": 5, "video_provider": "colab_h3", "prompt": "p1"},
                    {"id": "shot_02", "duration_sec": 6, "video_provider": "colab_h3", "prompt": "p2"},
                ],
            }
            (work / "storyboard.json").write_text(json.dumps(sb), encoding="utf-8")
            (work / "state.json").write_text(
                json.dumps({
                    "shots": {
                        "shot_01": {"status": "done", "elapsed_sec": 120.5, "seed": 111},
                        "shot_02": {"status": "running", "seed": 222},
                    }
                }),
                encoding="utf-8",
            )

            # Resume should skip shot_01 (done + non-empty file) and keep shot_02
            self.assertEqual(compute_resume_skips(work, sb, force=False), ["shot_01"])
            self.assertEqual(compute_resume_skips(work, sb, force=True), [])

            rep = write_cost_report(
                work,
                runtime="runtimes/r-test",
                start_cu=196.26,
                end_cu=195.01,
                bootstrap_sec=180.0,
                local_images_generated=2,
            )
            self.assertAlmostEqual(rep["consumed_cu"], 1.25, places=3)
            self.assertEqual(rep["shots_rendered"], 1)
            self.assertEqual(rep["shots_planned"], 2)

            studio = build_studio_html(work, default_tab="final")
            html_txt = studio.read_text(encoding="utf-8")
            self.assertIn("1. 设计拍板", html_txt)
            self.assertIn("2. 定妆与关键帧", html_txt)
            self.assertIn("3. 制作进度", html_txt)
            self.assertIn("4. 成片与账单", html_txt)
            self.assertIn("host_voice.wav", html_txt)
            self.assertIn("Phase 0｜角色定音进度与实时试听", html_txt)
            self.assertIn("1.25 CU", html_txt)

    def test_cross_scene_ref_audio_injection(self) -> None:
        client = ComfyClient("http://127.0.0.1:8188")
        wf, _ = client.build_h3_workflow(
            mode="ref2va",
            prompt="cross scene voice lock test",
            primary_image="shot_02_kf.jpg",
            duration_sec=5,
            extra_ref_images=["naiwa.jpg"],
            ref_audios=["naiwa_voice.wav", "niulai_voice.wav"],
        )
        self.assertEqual(wf["ra0"]["class_type"], "LoadAudio")
        self.assertEqual(wf["ra0"]["inputs"]["audio"], "naiwa_voice.wav")
        self.assertEqual(wf["7"]["inputs"]["ref_audios.ref_audio_0"], ["ra0", 0])
        self.assertEqual(wf["ra1"]["inputs"]["audio"], "niulai_voice.wav")
        self.assertEqual(wf["7"]["inputs"]["ref_audios.ref_audio_1"], ["ra1", 0])


if __name__ == "__main__":
    unittest.main()
