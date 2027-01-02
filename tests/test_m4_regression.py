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

    def test_remote_runner_add_guide_latent_and_http400_logging(self) -> None:
        import official_proxy_runner as opr

        # Extract build_wf from REMOTE_RUNNER_TEMPLATE and execute it with real templates
        tpl_src = opr.REMOTE_RUNNER_TEMPLATE
        self.assertIn("except urllib.error.HTTPError as e:", tpl_src)
        self.assertIn("ComfyUI HTTP {e.code} on /prompt", tpl_src)

        wf_ref_tpl = json.loads((SKILL_DIR / "references" / "h3_ref2va.json").read_text(encoding="utf-8"))
        wf_ext_tpl = json.loads((SKILL_DIR / "references" / "h3_motion_extend.json").read_text(encoding="utf-8"))
        start_marker = "def build_wf("
        end_marker = "\ncast_map ="
        fn_src = tpl_src[tpl_src.index(start_marker):tpl_src.index(end_marker)]
        ns = {
            "copy": __import__("copy"),
            "random": __import__("random"),
            "wf_ref_tpl": wf_ref_tpl,
            "wf_ext_tpl": wf_ext_tpl,
            "override_seed": 42,
            "only_shots": [],
            "sb": {"work_id": "test-add-guide"},
        }
        exec(fn_src, ns)  # noqa: S102
        shot = {"id": "shot_07", "h3_mode": "ref2va", "duration_sec": 6, "prompt": "end lock test"}
        wf, seed = ns["build_wf"](shot, "shot_07_kf.jpg", ["hero.jpg"], ["hero_voice.wav"], last_frame="shot_07_kf_end.jpg")
        self.assertEqual(seed, 42)
        self.assertIn("96", wf)
        self.assertEqual(wf["96"]["class_type"], "MiniMaxH3AddGuide")
        g_in = wf["96"]["inputs"]
        self.assertEqual(g_in["positive"], ["7", 0])
        self.assertEqual(g_in["latent"], ["7", 1])
        self.assertEqual(g_in["vae"], ["3", 0])
        self.assertEqual(g_in["image"], ["95", 0])
        self.assertEqual(g_in["frame_idx"], -1)
        self.assertEqual(wf["54"]["inputs"]["positive"], ["96", 0])

    def test_upload_job_config_only_skips_media_assets(self) -> None:
        from unittest.mock import patch
        import official_proxy_runner as opr

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "cfg_only_work"
            (work / "cast").mkdir(parents=True)
            (work / "shots" / "shot_01").mkdir(parents=True)
            (work / "cast" / "hero.jpg").write_bytes(b"img")
            (work / "shots" / "shot_01" / "keyframe_start.jpg").write_bytes(b"kf")
            (work / "shots" / "shot_01" / "keyframe_end.jpg").write_bytes(b"kfe")
            sb = {
                "version": "1.0",
                "work_id": "cfg-only-work",
                "title": "Config Only Test",
                "resolution": {"width": 1280, "height": 720, "fps": 24},
                "audio": {"mode": "native_h3"},
                "cast": [{"id": "hero", "name": "Hero", "image_path": "cast/hero.jpg"}],
                "shots": [{
                    "id": "shot_01",
                    "duration_sec": 6,
                    "video_provider": "colab_h3",
                    "keyframe_start": "shots/shot_01/keyframe_start.jpg",
                    "keyframe_end": "shots/shot_01/keyframe_end.jpg",
                    "prompt": "test",
                }],
            }
            (work / "storyboard.json").write_text(json.dumps(sb), encoding="utf-8")

            with patch.object(opr, "proxy_put_json", return_value={}), patch.object(opr, "proxy_upload_bytes", return_value={}) as up_mock:
                res = opr.upload_job(work, "https://example.test", "tok", phase="shots", config_only=True)
            paths = res["uploaded"]
            self.assertEqual(len(paths), 8)
            self.assertEqual(up_mock.call_count, 8)
            self.assertIn("content/ff_work/workflow_templates.json", paths)
            self.assertTrue(all(p.startswith("content/ff_work/") for p in paths))

    def test_source_audio_full_track_whisper_alignment(self) -> None:
        from unittest.mock import patch
        import postprocess as pp

        with tempfile.TemporaryDirectory() as tmp:
            src_song = Path(tmp) / "song.wav"
            src_song.write_bytes(b"RIFF0000WAVE")
            shot1_clip = Path(tmp) / "shot_01.mp4"
            shot1_clip.write_bytes(b"mp4")
            timeline = [
                {"id": "shot_01", "start_sec": 0.0, "end_sec": 5.0},
                {"id": "shot_02", "start_sec": 5.0, "end_sec": 10.0},
            ]
            shots = [
                {"id": "shot_01", "subtitles": [{"start": 0.5, "end": 4.0, "zh": "第一句歌词"}]},
                {"id": "shot_02", "subtitles": [{"start": 0.5, "end": 4.0, "zh": "第二句歌词"}]},
            ]
            called = []

            def fake_align(media_path, shot_start, shot_dur, shot_cues, model_size="small"):
                called.append((media_path, shot_start, shot_dur, len(shot_cues), model_size))
                return shot_cues

            with patch.object(pp, "whisper_available", return_value=True), patch.object(pp, "align_shot_cues", side_effect=fake_align):
                cues = pp.build_subtitle_cues(
                    timeline,
                    shots,
                    mode="single",
                    shot_clips={"shot_01": shot1_clip},
                    align_mode="whisper",
                    whisper_model="small",
                    source_audio_path=src_song,
                )
            self.assertEqual(len(cues), 2)
            # Must invoke Whisper ONCE against the full source_audio_path (0.0 -> 10.0s), NOT per-shot clips!
            self.assertEqual(len(called), 1)
            self.assertEqual(called[0][0], src_song)
            self.assertAlmostEqual(called[0][1], 0.0)
            self.assertAlmostEqual(called[0][2], 10.0)
            self.assertEqual(called[0][3], 2)

    def test_audio_guide_add_guide_chaining_and_upload(self) -> None:
        from unittest.mock import patch
        import official_proxy_runner as opr

        tpl_src = opr.REMOTE_RUNNER_TEMPLATE
        wf_ref_tpl = json.loads((SKILL_DIR / "references" / "h3_ref2va.json").read_text(encoding="utf-8"))
        wf_ext_tpl = json.loads((SKILL_DIR / "references" / "h3_motion_extend.json").read_text(encoding="utf-8"))
        fn_src = tpl_src[tpl_src.index("def build_wf("):tpl_src.index("\ncast_map =")]
        ns = {
            "copy": __import__("copy"),
            "random": __import__("random"),
            "wf_ref_tpl": wf_ref_tpl,
            "wf_ext_tpl": wf_ext_tpl,
            "override_seed": 77,
            "only_shots": [],
            "sb": {"work_id": "test-mv"},
        }
        exec(fn_src, ns)  # noqa: S102

        # 1) audio_guide alone on ref2va
        shot = {"id": "shot_01", "h3_mode": "ref2va", "duration_sec": 6, "prompt": "singer lip-sync"}
        wf1, _ = ns["build_wf"](shot, "shot_01_kf.jpg", [], [], audio_guide="shot_01_audio_guide.wav")
        self.assertEqual(wf1["97"]["class_type"], "LoadAudio")
        self.assertEqual(wf1["97"]["inputs"]["audio"], "shot_01_audio_guide.wav")
        self.assertEqual(wf1["98"]["class_type"], "MiniMaxH3AddGuide")
        self.assertEqual(wf1["98"]["inputs"]["positive"], ["7", 0])
        self.assertEqual(wf1["98"]["inputs"]["latent"], ["7", 1])
        self.assertEqual(wf1["98"]["inputs"]["audio_vae"], ["4", 0])
        self.assertEqual(wf1["98"]["inputs"]["audio"], ["97", 0])
        self.assertEqual(wf1["98"]["inputs"]["frame_idx"], 0)
        self.assertEqual(wf1["54"]["inputs"]["positive"], ["98", 0])
        self.assertNotIn("96", wf1)

        # 2) audio_guide + last_frame chained (7 -> 98 -> 96 -> 54)
        wf2, _ = ns["build_wf"](
            shot, "shot_01_kf.jpg", [], [], last_frame="shot_01_kf_end.jpg", audio_guide="shot_01_audio_guide.wav"
        )
        self.assertEqual(wf2["98"]["inputs"]["positive"], ["7", 0])
        self.assertEqual(wf2["96"]["inputs"]["positive"], ["98", 0])
        self.assertEqual(wf2["96"]["inputs"]["frame_idx"], -1)
        self.assertEqual(wf2["54"]["inputs"]["positive"], ["96", 0])

        # 3) fl2va + audio_guide
        shot_fl = {"id": "shot_02", "h3_mode": "fl2va", "duration_sec": 6, "prompt": "fl2va singer"}
        wf3, _ = ns["build_wf"](
            shot_fl, "shot_02_kf.jpg", [], [], last_frame="shot_02_kf_end.jpg", audio_guide="shot_02_audio_guide.wav"
        )
        self.assertEqual(wf3["7"]["class_type"], "MiniMaxH3ImageToVideo")
        self.assertEqual(wf3["98"]["inputs"]["audio"], ["97", 0])
        self.assertEqual(wf3["54"]["inputs"]["positive"], ["98", 0])

        # 4) upload_job uploads {sid}_audio_guide.wav unless config_only=True
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "mv_work"
            (work / "shots" / "shot_01").mkdir(parents=True)
            (work / "shots" / "shot_01" / "keyframe_start.jpg").write_bytes(b"kf")
            (work / "shots" / "shot_01" / "audio_guide.wav").write_bytes(b"RIFF0000WAVE")
            sb = {
                "version": "1.0",
                "work_id": "mv-work",
                "title": "MV Upload Test",
                "resolution": {"width": 1280, "height": 720, "fps": 24},
                "audio": {"mode": "source_audio"},
                "cast": [],
                "shots": [{
                    "id": "shot_01",
                    "duration_sec": 6,
                    "video_provider": "colab_h3",
                    "keyframe_start": "shots/shot_01/keyframe_start.jpg",
                    "audio_guide_mode": "slice_vocals",
                    "audio_guide": "shots/shot_01/audio_guide.wav",
                    "prompt": "sing",
                }],
            }
            self.assertEqual(validate_storyboard(sb), [])
            (work / "storyboard.json").write_text(json.dumps(sb), encoding="utf-8")
            with patch.object(opr, "proxy_put_json", return_value={}), patch.object(opr, "proxy_upload_bytes", return_value={}):
                res_full = opr.upload_job(work, "https://example.test", "tok", phase="shots", config_only=False)
                res_cfg = opr.upload_job(work, "https://example.test", "tok", phase="shots", config_only=True)
            self.assertIn("content/ComfyUI/input/shot_01_audio_guide.wav", res_full["uploaded"])
            self.assertNotIn("content/ComfyUI/input/shot_01_audio_guide.wav", res_cfg["uploaded"])

    def test_slice_audio_guides_splits_24k_wav_and_updates_storyboard(self) -> None:
        import wave
        import video_remake as vr

        def write_silent_wav(path: Path, seconds: int = 8, sr: int = 24000) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(b"\x00\x00" * (sr * seconds))

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "mv_slice"
            work.mkdir(parents=True)
            write_silent_wav(work / "song.wav", seconds=12)
            write_silent_wav(work / "stems" / "vocals.wav", seconds=12)
            sb = {
                "version": "1.0",
                "work_id": "mv-slice",
                "title": "MV Slice Test",
                "resolution": {"width": 1280, "height": 720, "fps": 24},
                "audio": {"mode": "source_audio", "source_file": "song.wav"},
                "cast": [],
                "shots": [
                    {"id": "shot_01", "duration_sec": 3, "video_provider": "colab_h3", "audio_guide_mode": "none", "prompt": "intro"},
                    {"id": "shot_02", "duration_sec": 4, "video_provider": "colab_h3", "audio_guide_mode": "slice_vocals", "prompt": "sing"},
                    {"id": "shot_03", "duration_sec": 3, "video_provider": "colab_h3", "audio_guide_mode": "slice_source_audio", "prompt": "dance"},
                ],
            }
            (work / "storyboard.json").write_text(json.dumps(sb), encoding="utf-8")

            res = vr.slice_audio_guides(work)
            self.assertTrue(res["ok"])
            self.assertEqual(res["skipped"], ["shot_01"])
            self.assertEqual([x["shot_id"] for x in res["sliced"]], ["shot_02", "shot_03"])
            self.assertEqual(res["sliced"][0]["source"], "vocals.wav")
            self.assertEqual(res["sliced"][1]["source"], "song.wav")
            self.assertTrue((work / "shots" / "shot_02" / "audio_guide.wav").is_file())
            self.assertTrue((work / "shots" / "shot_03" / "audio_guide.wav").is_file())
            updated = json.loads((work / "storyboard.json").read_text(encoding="utf-8"))
            self.assertEqual(validate_storyboard(updated), [])
            self.assertEqual(updated["shots"][1]["audio_guide"], "shots/shot_02/audio_guide.wav")
            self.assertEqual(updated["shots"][2]["audio_guide"], "shots/shot_03/audio_guide.wav")

    def test_v2_assets_bilingual_schema_and_speech_rate_lint(self) -> None:
        from video_md import lint_storyboard

        sb = {
            "version": "1.0",
            "work_id": "v2-assets-test",
            "title": "三维资产与语速质检测试",
            "style_anchor": {"description": "Clean cel-shaded 2D anime", "description_zh": "干净赛璐璐2D动画"},
            "cast_lineup_path": "cast/lineup.jpg",
            "resolution": {"width": 720, "height": 1280, "fps": 24},
            "audio": {"mode": "native_h3"},
            "cast": [
                {
                    "id": "queen",
                    "name": "伊丽莎白",
                    "sheet_mode": "deluxe",
                    "sheet_path": "cast/queen_sheet.jpg",
                    "image_path": "cast/queen.jpg",
                    "description": "Red curly hair, crimson velvet gown",
                    "description_zh": "红卷发、绯红丝绒礼服",
                    "variations": [{"id": "rain", "label": "淋雨版", "change_reason": "雨夜出逃"}],
                }
            ],
            "scenes": [{"id": "hall", "name": "白厅宫殿", "time_of_day": "黄昏", "prompt": "Empty hall", "prompt_zh": "无人空殿"}],
            "props": [{"id": "crown", "name": "红宝石皇冠", "prompt": "Ruby crown", "prompt_zh": "红宝石金冠"}],
            "shots": [
                {
                    "id": "shot_01",
                    "duration_sec": 3,
                    "video_provider": "colab_h3",
                    "cast_refs": ["queen"],
                    "cast_variations": {"queen": "rain"},
                    "scene_ref": "hall",
                    "prop_refs": ["crown"],
                    "dialogue": "伊丽莎白：这一段台词故意写得非常非常长用来测试语速超过每秒五点五个字的报警机制",
                    "prompt": "Medium shot in empty hall",
                    "prompt_zh": "中景镜头，空旷宫殿内",
                }
            ],
        }
        self.assertEqual(validate_storyboard(sb), [])
        warns = lint_storyboard(sb)
        self.assertTrue(any("语速偏快" in w for w in warns))
        self.assertTrue(any("H3-Context-IR" in w for w in warns))

        # Unknown scene_ref should fail hard validation
        bad = json.loads(json.dumps(sb))
        bad["shots"][0]["scene_ref"] = "nonexistent_scene"
        self.assertTrue(any("unknown scene_ref" in e for e in validate_storyboard(bad)))

    def test_plan_mv_cuts_never_splits_words_and_snaps_to_beats(self) -> None:
        import video_remake as vr

        phrases = [
            {"start": 0.5, "end": 3.2, "text": "第一句歌词", "words": [{"start": 0.5, "end": 3.2, "word": "第一句歌词"}]},
            {"start": 3.8, "end": 6.6, "text": "第二句歌词", "words": [{"start": 3.8, "end": 6.6, "word": "第二句歌词"}]},
            {"start": 7.1, "end": 10.5, "text": "第三句歌词", "words": [{"start": 7.1, "end": 10.5, "word": "第三句歌词"}]},
            {"start": 11.2, "end": 14.8, "text": "第四句歌词", "words": [{"start": 11.2, "end": 14.8, "word": "第四句歌词"}]},
        ]
        # Strong beat at 6.90s is within ±150ms of the 6.85s gap midpoint between phrase 2 (6.6) and phrase 3 (7.1)!
        beats = [1.0, 3.5, 6.90, 10.85, 14.9]
        segs = vr.plan_mv_cuts(15.0, phrases, beats, min_sec=4.0, prefer_sec=7.0, max_sec=9.0, beat_snap_ms=150.0)
        self.assertEqual(len(segs), 2)
        self.assertAlmostEqual(segs[0]["end_sec"], 6.90, places=2)
        self.assertAlmostEqual(segs[1]["start_sec"], 6.90, places=2)
        self.assertEqual(segs[0]["recommended_audio_guide_mode"], "slice_vocals")
        self.assertIn("第一句歌词", segs[0]["lyrics"])
        self.assertIn("第三句歌词", segs[1]["lyrics"])

    def test_time_range_bgm_segment_and_audio_guide_intent_validation(self) -> None:
        sb = {
            "version": "1.0",
            "work_id": "time-range-bgm",
            "title": "按时间段配乐与正交音频驱动校验",
            "resolution": {"width": 1280, "height": 720, "fps": 24},
            "audio": {"mode": "native_h3", "default_audio_guide_intent": "beat_sync"},
            "bgm_segments": [
                {"id": "bgm_01", "start_sec": 0.0, "end_sec": 8.5, "provider": "local_catalog", "mood": ["upbeat"]},
            ],
            "shots": [
                {
                    "id": "shot_01",
                    "duration_sec": 6,
                    "video_provider": "colab_h3",
                    "audio_guide_intent": "lip_sync",
                    "audio_guide_mode": "local_file",
                    "audio_guide": "shots/shot_01/audio_guide.wav",
                    "prompt": "singing",
                }
            ],
        }
        self.assertEqual(validate_storyboard(sb), [])
        bad = json.loads(json.dumps(sb))
        bad["bgm_segments"][0]["end_sec"] = 0.0
        self.assertTrue(any("end_sec must be greater than start_sec" in e for e in validate_storyboard(bad)))

    def test_prev_tail_keyframe_start_mode_works_on_ref2va_and_upload(self) -> None:
        import subprocess
        import official_proxy_runner as opr

        # 1. Remote runner script must check keyframe_start_mode == "prev_tail" and quality_preset injection
        self.assertIn('shot.get("keyframe_start_mode") == "prev_tail"', opr.REMOTE_RUNNER_TEMPLATE)
        self.assertIn('"primary_img": primary', opr.REMOTE_RUNNER_TEMPLATE)
        self.assertIn('"action_hq"', opr.REMOTE_RUNNER_TEMPLATE)
        self.assertIn('"er_sde"', opr.REMOTE_RUNNER_TEMPLATE)
        self.assertIn("realesr-animevideov3.pth", opr.REMOTE_RUNNER_TEMPLATE)
        self.assertIn("RealESRGAN_x2plus.pth", opr.REMOTE_RUNNER_TEMPLATE)
        self.assertIn("rife47.pth", opr.REMOTE_RUNNER_TEMPLATE)
        self.assertIn("rife_cuda_", opr.REMOTE_RUNNER_TEMPLATE)
        self.assertNotIn("minterpolate=fps=", opr.REMOTE_RUNNER_TEMPLATE)
        self.assertIn("http://127.0.0.1:8188/free", opr.REMOTE_RUNNER_TEMPLATE)
        self.assertTrue((ROOT / "skills" / "frameforge-director" / "references" / "h3-prompt-spec.md").is_file())

        # 2. Local upload must extract and upload prev_tail.jpg for ref2va + keyframe_start_mode="prev_tail"
        with tempfile.TemporaryDirectory() as tmp:
            wdir = Path(tmp) / "oner_work"
            (wdir / "shots" / "shot_01").mkdir(parents=True)
            (wdir / "shots" / "shot_02").mkdir(parents=True)
            # Generate a tiny valid 0.5s mp4 for shot_01/raw.mp4
            s1_mp4 = wdir / "shots" / "shot_01" / "raw.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x180:d=0.5", "-pix_fmt", "yuv420p", str(s1_mp4)],
                check=True, capture_output=True,
            )
            sb = {
                "version": "1.0",
                "work_id": "oner_work",
                "title": "一镜到底",
                "resolution": {"width": 1280, "height": 720, "fps": 24},
                "audio": {"mode": "native_h3"},
                "shots": [
                    {"id": "shot_01", "duration_sec": 5, "video_provider": "colab_h3", "h3_mode": "ref2va", "prompt": "s1"},
                    {"id": "shot_02", "duration_sec": 5, "video_provider": "colab_h3", "h3_mode": "ref2va", "keyframe_start_mode": "prev_tail", "prompt": "s2"},
                ],
            }
            (wdir / "storyboard.json").write_text(json.dumps(sb), encoding="utf-8")
            uploaded_paths: list[str] = []
            orig_upload = opr.proxy_upload_bytes
            opr.proxy_upload_bytes = lambda base, token, rpath, data: uploaded_paths.append(rpath)
            try:
                opr.upload_job(wdir, "http://proxy", "tok", phase="shots", only_shots=["shot_02"])
            finally:
                opr.proxy_upload_bytes = orig_upload
            self.assertIn("content/ComfyUI/input/shot_02_prev_tail.jpg", uploaded_paths)
            self.assertTrue((wdir / "shots" / "shot_02" / "prev_tail.jpg").is_file())

    def test_remote_templates_ast_parse_and_motion_extend_lock(self) -> None:
        import ast
        import official_proxy_runner as opr

        # 1. Both remote Python templates must parse with zero SyntaxError/IndentationError
        ast.parse(opr.REMOTE_BGM_RUNNER_TEMPLATE)
        ast.parse(opr.REMOTE_RUNNER_TEMPLATE)

        # 1b. Hardened Colab audio pipeline guards (real ACE-Step 1.5, SoulX-Singer CLI, Flash VRAM stop, MPLBACKEND=Agg)
        bgm_tpl = opr.REMOTE_BGM_RUNNER_TEMPLATE
        self.assertIn("ACE-Music/ACE-Step-1.5.git", bgm_tpl)
        self.assertNotIn("ace-step/ACE-Step.git", bgm_tpl)
        self.assertIn('env["MPLBACKEND"] = "Agg"', bgm_tpl)
        self.assertIn("_stop_acemusic_server", bgm_tpl)
        self.assertIn("preprocess.pipeline", bgm_tpl)
        self.assertIn("--midi_transcribe", bgm_tpl)
        self.assertIn("cli.inference", bgm_tpl)
        self.assertIn("pypinyin", bgm_tpl)
        self.assertIn("colab_acemusic_flash_orig_inst", bgm_tpl)
        self.assertIn("colab_acemusic_flash_song", bgm_tpl)
        self.assertIn("mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt", bgm_tpl)
        self.assertIn("normalize=0", bgm_tpl)

        # 2. motion_extend with lock_first_frame=True must mount MiniMaxH3AddGuide(frame_idx=0)
        tpl_src = opr.REMOTE_RUNNER_TEMPLATE
        wf_ref_tpl = json.loads((SKILL_DIR / "references" / "h3_ref2va.json").read_text(encoding="utf-8"))
        wf_ext_tpl = json.loads((SKILL_DIR / "references" / "h3_motion_extend.json").read_text(encoding="utf-8"))
        fn_src = tpl_src[tpl_src.index("def build_wf("):tpl_src.index("\ncast_map =")]
        ns = {
            "copy": __import__("copy"),
            "random": __import__("random"),
            "wf_ref_tpl": wf_ref_tpl,
            "wf_ext_tpl": wf_ext_tpl,
            "override_seed": 77,
            "only_shots": [],
            "sb": {"work_id": "test-prev-tail", "resolution": {"width": 1280, "height": 720, "fps": 24}},
        }
        exec(fn_src, ns)  # noqa: S102
        shot = {"id": "shot_03", "h3_mode": "motion_extend", "duration_sec": 6, "prompt": "continue duel"}
        wf, _ = ns["build_wf"](shot, "shot_03_prev_tail.jpg", ["hero.jpg"], [], lock_first_frame=True)
        self.assertIn("94", wf)
        self.assertEqual(wf["94"]["class_type"], "MiniMaxH3AddGuide")
        self.assertEqual(wf["94"]["inputs"]["frame_idx"], 0)
        self.assertEqual(wf["94"]["inputs"]["image"], ["5", 0])
        self.assertEqual(wf["5"]["inputs"]["image"], "shot_03_prev_tail.jpg")

    def test_gpu_telemetry_summarizer_and_cold_review(self) -> None:
        sys.path.insert(0, str(ROOT / "studio" / "backend"))
        import server as srv

        with tempfile.TemporaryDirectory() as tmp:
            wdir = Path(tmp) / "tel_work"
            wdir.mkdir(parents=True)
            samples = [
                {"ts": 1000.0, "gpu_util": 95.0, "vram_used_mb": 18000.0, "vram_total_mb": 24576.0, "phase": "shots", "active_item": "shot_01"},
                {"ts": 1005.0, "gpu_util": 90.0, "vram_used_mb": 19000.0, "vram_total_mb": 24576.0, "phase": "shots", "active_item": "shot_01"},
                {"ts": 1010.0, "gpu_util": 2.0, "vram_used_mb": 4000.0, "vram_total_mb": 24576.0, "phase": "enhancing", "active_item": ""},
                {"ts": 1015.0, "gpu_util": 85.0, "vram_used_mb": 12000.0, "vram_total_mb": 24576.0, "phase": "enhancing", "active_item": ""},
            ]
            (wdir / "gpu_telemetry.jsonl").write_text("\n".join(json.dumps(s) for s in samples) + "\n", encoding="utf-8")
            rep = srv._summarize_gpu_telemetry(wdir)
            self.assertIsNotNone(rep)
            self.assertEqual(rep["sample_count"], 4)
            self.assertAlmostEqual(rep["avg_gpu_util"], 68.0, places=1)
            self.assertAlmostEqual(rep["peak_vram_mb"], 19000.0, places=1)
            self.assertAlmostEqual(rep["idle_pct"], 25.0, places=1)
            self.assertEqual(len(rep["by_stage"]), 2)

            # Cold review (duration_sec=0) stays wait_more until user acts
            (wdir / "state.json").write_text(
                json.dumps({"review_session": {"active": True, "cold_review": True, "gate": "gate_1_design", "deadline_at": "", "user_action": ""}}),
                encoding="utf-8",
            )
            rs = srv._compute_review_state(wdir)
            self.assertTrue(rs["cold_review"])
            self.assertEqual(rs["decision"], "wait_more")


if __name__ == "__main__":
    unittest.main()
