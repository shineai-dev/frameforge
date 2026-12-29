# -*- coding: utf-8 -*-
"""End-to-end tests for FrameForge Studio Backend Daemon, Storage Adapter, and Cross-Agent Stdio MCP."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio" / "backend"))

import server as studio_server
import storage as studio_storage


def _load_mcp_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("ff_studio_mcp", str(ROOT / "studio" / "mcp" / "server.py"))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _load_worker_mcp_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("ff_worker_mcp", str(ROOT / "studio" / "mcp" / "worker_server.py"))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


class TestStudioBackendAndMcp(unittest.TestCase):
    def test_storage_adapter_nas_hot_cache_and_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "config.json"
            old_env = os.environ.get("FRAMEFORGE_CONFIG")
            os.environ["FRAMEFORGE_CONFIG"] = str(cfg_path)
            try:
                hot = tmp_path / "hot_cache"
                nas = tmp_path / "nas_share"
                studio_storage.save_config({
                    "storage": {
                        "mode": "nas",
                        "nas_path": str(nas),
                        "nas_use_hot_cache": True,
                        "hot_cache_dir": str(hot),
                    }
                })
                wdir = studio_storage.get_work_dir("nas-demo")
                self.assertEqual(wdir, hot / "nas-demo")
                wdir.mkdir(parents=True)
                (wdir / "storyboard.json").write_text('{"version":"1.0"}', encoding="utf-8")

                arch = studio_storage.archive_work("nas-demo")
                self.assertTrue(arch["ok"])
                self.assertTrue((nas / "works" / "nas-demo" / "storyboard.json").is_file())
            finally:
                if old_env is None:
                    os.environ.pop("FRAMEFORGE_CONFIG", None)
                else:
                    os.environ["FRAMEFORGE_CONFIG"] = old_env

    def test_backend_http_api_and_mcp_tools(self) -> None:
        mcp_srv = _load_mcp_module()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "config.json"
            works_dir = tmp_path / "works"
            old_env = os.environ.get("FRAMEFORGE_CONFIG")
            os.environ["FRAMEFORGE_CONFIG"] = str(cfg_path)
            try:
                studio_storage.save_config({
                    "storage": {
                        "mode": "local",
                        "local_works_dir": str(works_dir),
                    }
                })
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), studio_server.StudioHandler)
                port = httpd.server_port
                base_url = f"http://127.0.0.1:{port}"
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    # 1. Health check
                    with urllib.request.urlopen(f"{base_url}/api/health", timeout=5) as resp:
                        h = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(h["ok"])
                    self.assertEqual(h["storage_mode"], "local")

                    # 2. MCP tools: list recipes -> create work -> report progress -> feedback
                    recs = mcp_srv.handle_tool_call("studio_list_recipes", {}, base_url=base_url)
                    names = [r["name"] for r in recs["recipes"]]
                    self.assertIn("comedy-short-drama", names)
                    self.assertIn("video-drive-remake", names)

                    created = mcp_srv.handle_tool_call(
                        "studio_create_work",
                        {"work_id": "mcp-test-work", "title": "MCP 测试作品", "recipe": "comedy-short-drama", "logline": "测试"},
                        base_url=base_url,
                    )
                    self.assertTrue(created["ok"])
                    self.assertEqual(created["studio_url"], f"{base_url}/#/works/mcp-test-work?tab=design")

                    prog = mcp_srv.handle_tool_call(
                        "studio_report_progress",
                        {"work_id": "mcp-test-work", "phase": "shot_render", "shots": {"shot_01": {"status": "done", "elapsed_sec": 42.0}}},
                        base_url=base_url,
                    )
                    self.assertTrue(prog["ok"])
                    self.assertEqual(prog["studio_url"], f"{base_url}/#/works/mcp-test-work?tab=progress")

                    # User posts review feedback via Web UI HTTP API -> Agent reads via MCP
                    req = urllib.request.Request(
                        f"{base_url}/api/works/mcp-test-work/feedback",
                        data=json.dumps({"target": "shot_01", "action": "reroll", "comment": "笑声再夸张一点"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        self.assertEqual(resp.status, 201)

                    fb = mcp_srv.handle_tool_call("studio_get_pending_feedback", {"work_id": "mcp-test-work"}, base_url=base_url)
                    self.assertEqual(len(fb["pending"]), 1)
                    self.assertEqual(fb["pending"][0]["target"], "shot_01")

                    # Verify VIDEO.md is NOT auto-written on disk, but on-demand export.md works
                    self.assertFalse((works_dir / "mcp-test-work" / "VIDEO.md").exists())
                    with urllib.request.urlopen(f"{base_url}/api/works/mcp-test-work/export.md", timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                        self.assertIn("attachment", resp.headers.get("Content-Disposition", ""))
                        md_text = resp.read().decode("utf-8")
                        self.assertIn("MCP 测试作品", md_text)
                        self.assertIn("shot_01", md_text)

                    # Verify studio_get_work, studio_reset_item, and rea-video reference snapshot
                    detail = mcp_srv.handle_tool_call("studio_get_work", {"work_id": "mcp-test-work"}, base_url=base_url)
                    self.assertEqual(detail["storyboard"]["title"], "MCP 测试作品")
                    rst = mcp_srv.handle_tool_call(
                        "studio_reset_item",
                        {"work_id": "mcp-test-work", "kind": "shots", "id": "shot_01"},
                        base_url=base_url,
                    )
                    self.assertTrue(rst["ok"])
                    self.assertEqual(rst["state"]["shots"]["shot_01"]["status"], "pending")

                    rea_src = tmp_path / "sample_rea_out"
                    rea_src.mkdir()
                    (rea_src / "VIDEO.md").write_text("# Sample rea-video\nShot 1", encoding="utf-8")
                    remake_res = mcp_srv.handle_tool_call(
                        "studio_create_work",
                        {"work_id": "rea-snap-work", "title": "重制测试", "rea_dir": str(rea_src), "remake_notes": "换主角"},
                        base_url=base_url,
                    )
                    self.assertTrue(remake_res["ok"])
                    remake_detail = mcp_srv.handle_tool_call("studio_get_work", {"work_id": "rea-snap-work"}, base_url=base_url)
                    self.assertEqual(remake_detail["state"]["phase"], "awaiting_rea_import")
                    self.assertIn("Sample rea-video", remake_detail["reference"]["video_md_preview"])

                    # Verify revision rounds, sliding 2-min review window, 5-min cap, and shutdown_and_pause
                    rs0 = mcp_srv.handle_tool_call(
                        "studio_start_review",
                        {"work_id": "mcp-test-work", "gate": "gate_3_5_shots", "duration_sec": 120},
                        base_url=base_url,
                    )
                    self.assertTrue(rs0["ok"])
                    self.assertEqual(rs0["review_session"]["decision"], "wait_more")

                    # User adds a revision item via HTTP -> auto-slides deadline & shows in studio_check_review
                    req_add = urllib.request.Request(
                        f"{base_url}/api/works/mcp-test-work/revisions/items",
                        data=json.dumps({
                            "target_type": "shot_video",
                            "target_id": "shot_01",
                            "target_label": "shot_01",
                            "mode": "regenerate",
                            "comment": "镜头拉远一点",
                            "prompt": "Wide shot of the hero",
                            "mark_pending": True,
                        }).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_add, timeout=5) as resp:
                        self.assertEqual(resp.status, 201)

                    # Extend by 5 minutes -> must cap total remaining at <= 300s
                    req_ext = urllib.request.Request(
                        f"{base_url}/api/works/mcp-test-work/review/extend",
                        data=json.dumps({"minutes": 5}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_ext, timeout=5) as resp:
                        ext_data = json.loads(resp.read().decode("utf-8"))
                        self.assertLessEqual(ext_data["review_session"]["remaining_sec"], 300)

                    # User clicks submit_round -> studio_check_review immediately returns execute_revisions
                    req_sub = urllib.request.Request(
                        f"{base_url}/api/works/mcp-test-work/review/action",
                        data=json.dumps({"action": "submit_round"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_sub, timeout=5) as resp:
                        self.assertEqual(resp.status, 200)

                    chk = mcp_srv.handle_tool_call("studio_check_review", {"work_id": "mcp-test-work"}, base_url=base_url)
                    self.assertEqual(chk["decision"], "execute_revisions")
                    self.assertEqual(chk["pending_count"], 1)

                    # Agent completes round 1 -> advances to round 2
                    comp = mcp_srv.handle_tool_call("studio_complete_revision_round", {"work_id": "mcp-test-work"}, base_url=base_url)
                    self.assertEqual(comp["revisions"]["current_round"], 2)

                    # User clicks shutdown_and_pause -> decision becomes shutdown_and_pause with active=False
                    req_sd = urllib.request.Request(
                        f"{base_url}/api/works/mcp-test-work/review/action",
                        data=json.dumps({"action": "shutdown_and_pause"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_sd, timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                    chk_sd = mcp_srv.handle_tool_call("studio_check_review", {"work_id": "mcp-test-work"}, base_url=base_url)
                    self.assertEqual(chk_sd["decision"], "shutdown_and_pause")
                    self.assertFalse(chk_sd["active"])

                    end_res = mcp_srv.handle_tool_call("studio_end_review", {"work_id": "mcp-test-work"}, base_url=base_url)
                    self.assertTrue(end_res["ok"])

                    # 2.5. Verify Phase 2.6 Episodic Series: promote work -> Ep 1, create Ep 2 inheriting assets, update asset -> outdated -> sync
                    ep1_dir = works_dir / "mcp-test-work"
                    (ep1_dir / "cast").mkdir(exist_ok=True)
                    (ep1_dir / "cast" / "hero.jpg").write_bytes(b"fake-jpg")
                    (ep1_dir / "cast" / "hero_voice.wav").write_bytes(b"RIFF0000WAVE")
                    sb_ep1 = json.loads((ep1_dir / "storyboard.json").read_text(encoding="utf-8"))
                    sb_ep1["cast"] = [{"id": "hero", "name": "主角", "image_path": "cast/hero.jpg", "voice_path": "cast/hero_voice.wav", "voice_provider": "local_file"}]
                    sb_ep1["scenes"] = [{"id": "office", "name": "办公室", "time_of_day": "夜晚"}]
                    (ep1_dir / "storyboard.json").write_text(json.dumps(sb_ep1, ensure_ascii=False), encoding="utf-8")

                    prom = mcp_srv.handle_tool_call(
                        "studio_promote_work_to_series",
                        {"work_id": "mcp-test-work", "series_id": "hero-series", "title": "主角连续剧"},
                        base_url=base_url,
                    )
                    self.assertEqual(prom["series_id"], "hero-series")
                    self.assertEqual(len(prom["episodes"]), 1)
                    self.assertEqual(len(prom["series"]["cast"]), 1)

                    ep2 = mcp_srv.handle_tool_call(
                        "studio_create_next_episode",
                        {"series_id": "hero-series", "title": "第二集：新危机", "outline": "主角回到办公室"},
                        base_url=base_url,
                    )
                    self.assertTrue(ep2["ok"])
                    self.assertEqual(ep2["episode_number"], 2)
                    self.assertEqual(ep2["inherited_cast"], 1)
                    self.assertEqual(ep2["inherited_scenes"], 1)
                    self.assertTrue((works_dir / ep2["work_id"] / "cast" / "hero.jpg").is_file())
                    self.assertTrue((works_dir / ep2["work_id"] / "cast" / "hero_voice.wav").is_file())

                    # Update series shared assets -> bumps asset_version to 2 -> ep2 becomes outdated -> sync restores synced
                    s_cur = mcp_srv.handle_tool_call("studio_get_series", {"series_id": "hero-series"}, base_url=base_url)["series"]
                    s_cur["props"] = [{"id": "keycard", "name": "门禁卡"}]
                    req_sput = urllib.request.Request(
                        f"{base_url}/api/series/hero-series",
                        data=json.dumps(s_cur).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="PUT",
                    )
                    with urllib.request.urlopen(req_sput, timeout=5) as resp:
                        self.assertEqual(resp.status, 200)

                    ep2_det = mcp_srv.handle_tool_call("studio_get_work", {"work_id": ep2["work_id"]}, base_url=base_url)
                    self.assertEqual(ep2_det["series_sync"]["status"], "outdated")
                    sync_res = mcp_srv.handle_tool_call("studio_sync_series_assets", {"work_id": ep2["work_id"]}, base_url=base_url)
                    self.assertEqual(sync_res["prop_count"], 1)
                    ep2_after = mcp_srv.handle_tool_call("studio_get_work", {"work_id": ep2["work_id"]}, base_url=base_url)
                    self.assertEqual(ep2_after["series_sync"]["status"], "synced")

                    # Global assets endpoint returns aggregated characters & props
                    with urllib.request.urlopen(f"{base_url}/api/global-assets", timeout=5) as resp:
                        ga = json.loads(resp.read().decode("utf-8"))
                        self.assertGreaterEqual(len(ga["characters"]), 1)
                        self.assertGreaterEqual(len(ga["props"]), 1)

                    # 3. Verify stdio JSON-RPC 2.0 handshake works cleanly
                    rpc_in = (
                        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n"
                        + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}) + "\n"
                    )
                    proc = subprocess.run(
                        [sys.executable, str(ROOT / "studio" / "mcp" / "server.py")],
                        input=rpc_in,
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=True,
                    )
                    lines = [json.loads(ln) for ln in proc.stdout.strip().splitlines() if ln.strip()]
                    self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "frameforge-studio")
                    self.assertGreaterEqual(len(lines[1]["result"]["tools"]), 10)
                finally:
                    httpd.shutdown()
                    httpd.server_close()
            finally:
                if old_env is None:
                    os.environ.pop("FRAMEFORGE_CONFIG", None)
                else:
                    os.environ["FRAMEFORGE_CONFIG"] = old_env

    def test_multi_agent_task_doorbell_and_worker_mcp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "config.json"
            works_dir = tmp_path / "works"
            old_env = os.environ.get("FRAMEFORGE_CONFIG")
            os.environ["FRAMEFORGE_CONFIG"] = str(cfg_path)
            try:
                studio_storage.save_config({"storage": {"mode": "local", "local_works_dir": str(works_dir)}})
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), studio_server.StudioHandler)
                port = httpd.server_address[1]
                base_url = f"http://127.0.0.1:{port}"
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    director_mcp = _load_mcp_module()
                    worker_mcp = _load_worker_mcp_module()

                    director_mcp.handle_tool_call(
                        "studio_create_work",
                        {"work_id": "relay-demo", "title": "白模接力演示", "recipe": "scifi_short"},
                        base_url=base_url,
                    )

                    # 1. Start Worker Doorbell wait in background thread BEFORE Director creates task
                    init_seq = worker_mcp.handle_tool_call("worker_list_tasks", {"work_id": "relay-demo"}, base_url=base_url)["seq"]
                    worker_wake: dict = {}

                    def _worker_listen() -> None:
                        worker_wake["res"] = worker_mcp.handle_tool_call(
                            "worker_wait_for_task",
                            {"agent_name": "threejs-agent", "kinds": ["threejs_previs"], "work_id": "relay-demo", "since_seq": init_seq, "timeout": 5},
                            base_url=base_url,
                        )

                    wt = threading.Thread(target=_worker_listen, daemon=True)
                    wt.start()

                    # Give worker wait a brief moment to enter Condition.wait
                    import time
                    time.sleep(0.15)
                    created = director_mcp.handle_tool_call(
                        "studio_create_task",
                        {
                            "work_id": "relay-demo",
                            "kind": "threejs_previs",
                            "shot_id": "shot_01",
                            "title": "第 1 镜 3D 白模预演",
                            "brief": "渲染 5 秒 3D 白模一镜到底机位轨迹",
                            "acceptance_criteria": "输出 shots/shot_01/previs.mp4",
                        },
                        base_url=base_url,
                    )
                    wt.join(timeout=4)
                    self.assertTrue(worker_wake["res"]["woke"])
                    self.assertFalse(worker_wake["res"]["timeout"])
                    tid = created["task"]["id"]
                    seq_after_create = created["seq"]

                    # 2. Worker claims task and fetches concise brief
                    claimed = worker_mcp.handle_tool_call(
                        "worker_claim_task",
                        {"work_id": "relay-demo", "task_id": tid, "agent_name": "threejs-agent"},
                        base_url=base_url,
                    )
                    self.assertEqual(claimed["task"]["status"], "in_progress")
                    brief = worker_mcp.handle_tool_call(
                        "worker_get_brief",
                        {"work_id": "relay-demo", "shot_id": "shot_01"},
                        base_url=base_url,
                    )
                    self.assertEqual(brief["work_id"], "relay-demo")
                    self.assertTrue(brief["work_dir"])

                    # 3. Director waits on Doorbell; Worker submits -> Director wakes immediately
                    director_wake: dict = {}

                    def _director_listen() -> None:
                        director_wake["res"] = director_mcp.handle_tool_call(
                            "studio_wait_task_update",
                            {"work_id": "relay-demo", "task_id": tid, "since_seq": seq_after_create, "timeout": 5},
                            base_url=base_url,
                        )

                    dt = threading.Thread(target=_director_listen, daemon=True)
                    dt.start()
                    time.sleep(0.15)
                    sub1 = worker_mcp.handle_tool_call(
                        "worker_submit_task",
                        {
                            "work_id": "relay-demo",
                            "task_id": tid,
                            "artifacts": ["shots/shot_01/previs.mp4"],
                            "summary": "已完成初版白模轨道渲染",
                            "agent_name": "threejs-agent",
                        },
                        base_url=base_url,
                    )
                    dt.join(timeout=4)
                    self.assertTrue(director_wake["res"]["woke"])
                    self.assertEqual(sub1["task"]["status"], "in_review")

                    # 4. Director requests changes -> round bumps to 2 -> Worker re-submits -> Director approves
                    rev1 = director_mcp.handle_tool_call(
                        "studio_review_task",
                        {"work_id": "relay-demo", "task_id": tid, "decision": "request_changes", "feedback": "镜头再推近 20%"},
                        base_url=base_url,
                    )
                    self.assertEqual(rev1["task"]["status"], "changes_requested")
                    self.assertEqual(rev1["task"]["round"], 2)

                    worker_mcp.handle_tool_call(
                        "worker_submit_task",
                        {
                            "work_id": "relay-demo",
                            "task_id": tid,
                            "artifacts": ["shots/shot_01/previs_v2.mp4"],
                            "summary": "已按意见推近 20%",
                            "agent_name": "threejs-agent",
                        },
                        base_url=base_url,
                    )
                    rev2 = director_mcp.handle_tool_call(
                        "studio_review_task",
                        {"work_id": "relay-demo", "task_id": tid, "decision": "approve"},
                        base_url=base_url,
                    )
                    self.assertEqual(rev2["task"]["status"], "approved")

                    # 5. Verify standalone worker_server.py stdio JSON-RPC exposes ONLY the 6 worker tools
                    rpc_in = (
                        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n"
                        + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}) + "\n"
                    )
                    proc = subprocess.run(
                        [sys.executable, str(ROOT / "studio" / "mcp" / "worker_server.py")],
                        input=rpc_in,
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=True,
                    )
                    lines = [json.loads(ln) for ln in proc.stdout.strip().splitlines() if ln.strip()]
                    self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "frameforge-worker")
                    tool_names = [tool["name"] for tool in lines[1]["result"]["tools"]]
                    self.assertEqual(
                        tool_names,
                        [
                            "worker_register",
                            "worker_list_tasks",
                            "worker_claim_task",
                            "worker_submit_task",
                            "worker_wait_for_task",
                            "worker_get_brief",
                        ],
                    )

                    # 6. Verify Worker Registration, Server Webhook Push, Doorbell State Transitions, and 0-token doorbell_watch.py
                    from http.server import BaseHTTPRequestHandler
                    webhook_hits: list[dict] = []
                    wh_event = threading.Event()

                    class _WebhookHandler(BaseHTTPRequestHandler):
                        def do_POST(self) -> None:
                            n = int(self.headers.get("Content-Length") or 0)
                            raw = self.rfile.read(n).decode("utf-8") if n > 0 else "{}"
                            webhook_hits.append(json.loads(raw))
                            wh_event.set()
                            self.send_response(200)
                            self.end_headers()
                            self.wfile.write(b'{"ok":true}')

                        def log_message(self, fmt: str, *args) -> None:
                            return

                    wh_srv = ThreadingHTTPServer(("127.0.0.1", 0), _WebhookHandler)
                    wh_url = f"http://127.0.0.1:{wh_srv.server_address[1]}/hook"
                    threading.Thread(target=wh_srv.serve_forever, daemon=True).start()
                    try:
                        reg = worker_mcp.handle_tool_call(
                            "worker_register",
                            {
                                "agent_name": "blender-webhook-agent",
                                "kinds": ["blender_3d"],
                                "callback_url": wh_url,
                                "transport": "webhook",
                            },
                            base_url=base_url,
                        )
                        self.assertTrue(reg["ok"])
                        self.assertIn("doorbell_watch.py", reg["zero_token_watch_cmd"])

                        # Launch zero-token doorbell_watch.py subprocess waiting for blender_3d
                        seq_before_wh = reg["seq"]
                        watcher = subprocess.Popen(
                            [
                                sys.executable,
                                str(ROOT / "studio" / "mcp" / "doorbell_watch.py"),
                                "--url", base_url,
                                "--role", "worker",
                                "--agent", "blender-cli-watcher",
                                "--kinds", "blender_3d",
                                "--since-seq", str(seq_before_wh),
                                "--max-wait", "8",
                            ],
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            text=True,
                        )
                        time.sleep(0.35)
                        t_bl = director_mcp.handle_tool_call(
                            "studio_create_task",
                            {
                                "work_id": "relay-demo",
                                "kind": "blender_3d",
                                "shot_id": "shot_02",
                                "brief": "生成 Blender 3D 白模预演",
                            },
                            base_url=base_url,
                        )
                        self.assertTrue(wh_event.wait(timeout=4.0))
                        self.assertEqual(webhook_hits[0]["event"], "task_created")
                        self.assertEqual(webhook_hits[0]["task"]["id"], t_bl["task"]["id"])

                        out_watch, _ = watcher.communicate(timeout=6)
                        self.assertEqual(watcher.returncode, 0)
                        watch_json = json.loads(out_watch)
                        self.assertTrue(watch_json["woke"])

                        with urllib.request.urlopen(f"{base_url}/api/workers", timeout=5) as resp:
                            wlist = json.loads(resp.read().decode("utf-8"))["workers"]
                            by_name = {w["agent_name"]: w for w in wlist}
                            self.assertIn("blender-webhook-agent", by_name)
                            self.assertEqual(by_name["blender-webhook-agent"]["doorbell_state"], "ringing")

                        # 7. Verify white-model-only kind restriction, persistent Doorbell cursor recovery across missed review events, and cast sheet auto-scan
                        with self.assertRaises(RuntimeError):
                            director_mcp.handle_tool_call(
                                "studio_create_task",
                                {"work_id": "relay-demo", "kind": "tts", "brief": "unsupported kind"},
                                base_url=base_url,
                            )

                        # Director acks current seq, closes watcher, user clicks finish_review -> Director reconnects with listener_id & since_seq=0 -> replays missed event!
                        with urllib.request.urlopen(f"{base_url}/api/doorbell/status?work_id=relay-demo", timeout=5) as resp:
                            db_st = json.loads(resp.read().decode("utf-8"))
                            self.assertEqual(db_st["supported_worker_kinds"], ["threejs_previs", "blender_3d"])
                            cur_seq = db_st["latest_seq"]

                        req_ack = urllib.request.Request(
                            f"{base_url}/api/doorbell/ack",
                            data=json.dumps({"listener_id": "director:relay-demo", "seq": cur_seq, "role": "director", "work_id": "relay-demo"}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(req_ack, timeout=5) as resp:
                            self.assertEqual(resp.status, 200)

                        # User clicks finish_review while Director is offline
                        req_rev = urllib.request.Request(
                            f"{base_url}/api/works/relay-demo/review/action",
                            data=json.dumps({"action": "finish_review"}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(req_rev, timeout=5) as resp:
                            rev_res = json.loads(resp.read().decode("utf-8"))
                            self.assertGreater(rev_res["doorbell_seq"], cur_seq)

                        # Director reconnects using only listener_id (since_seq=0) -> immediately recovers missed review_finish_review event!
                        replayed = director_mcp.handle_tool_call(
                            "studio_wait_task_update",
                            {"work_id": "relay-demo", "listener_id": "director:relay-demo", "since_seq": 0, "timeout": 2},
                            base_url=base_url,
                        )
                        self.assertTrue(replayed["woke"])
                        self.assertTrue(any(e["event"] == "review_finish_review" for e in replayed["events"]))

                        # Auto-scan cast/<cid>_sheet.jpg and cast/lineup.jpg even without explicit storyboard paths
                        det0 = director_mcp.handle_tool_call("studio_get_work", {"work_id": "relay-demo"}, base_url=base_url)
                        w_cast = Path(det0["work_dir"]) / "cast"
                        w_cast.mkdir(parents=True, exist_ok=True)
                        (w_cast / "lineup.jpg").write_bytes(b"fake-lineup")
                        det = director_mcp.handle_tool_call("studio_get_work", {"work_id": "relay-demo"}, base_url=base_url)
                        self.assertEqual(det["assets"]["cast_lineup_image"], "cast/lineup.jpg")

                        # 8. Verify promote-to-series mode="pilot": extracts assets, sets pilot_work_id, formal episodes start at EP 1
                        pilot_sb = det["storyboard"]
                        pilot_sb["cast"] = [{"id": "hero", "name": "主角", "image_path": "cast/hero.jpg"}]
                        (w_cast / "hero.jpg").write_bytes(b"pilot-hero")
                        director_mcp.handle_tool_call("studio_update_storyboard", {"work_id": "relay-demo", "storyboard": pilot_sb}, base_url=base_url)

                        prom_pilot = director_mcp.handle_tool_call(
                            "studio_promote_work_to_series",
                            {"work_id": "relay-demo", "series_id": "pilot-proj", "title": "样片孵化项目", "mode": "pilot"},
                            base_url=base_url,
                        )
                        self.assertEqual(prom_pilot["series"]["pilot_work_id"], "relay-demo")
                        self.assertEqual(prom_pilot["episodes"], [])
                        self.assertEqual(prom_pilot["pilot"]["work_id"], "relay-demo")
                        self.assertEqual(len(prom_pilot["series"]["cast"]), 1)

                        ep1 = director_mcp.handle_tool_call(
                            "studio_create_next_episode",
                            {"series_id": "pilot-proj", "title": "正片第一集"},
                            base_url=base_url,
                        )
                        self.assertEqual(ep1["episode_number"], 1)
                        self.assertEqual(ep1["inherited_cast"], 1)

                        # 9. Verify summarize_work returns series_id & episode_role, and Shot Groups slice-previs slices master video & locks continuity
                        w_list = director_mcp.handle_tool_call("studio_list_works", {}, base_url=base_url)["works"]
                        relay_sum = next(w for w in w_list if w["work_id"] == "relay-demo")
                        self.assertEqual(relay_sum["series_id"], "pilot-proj")
                        self.assertEqual(relay_sum["episode_role"], "pilot")

                        grp_wdir = Path(ep1["work_dir"]) if ep1.get("work_dir") else Path(director_mcp.handle_tool_call("studio_get_work", {"work_id": ep1["work_id"]}, base_url=base_url)["work_dir"])
                        (grp_wdir / "groups" / "grp_01").mkdir(parents=True, exist_ok=True)
                        master_mp4 = grp_wdir / "groups" / "grp_01" / "master_previs.mp4"
                        subprocess.run(
                            ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=gray:s=320x180:d=4.0", "-pix_fmt", "yuv420p", str(master_mp4)],
                            check=True, capture_output=True,
                        )
                        ep1_sb = director_mcp.handle_tool_call("studio_get_work", {"work_id": ep1["work_id"]}, base_url=base_url)["storyboard"]
                        ep1_sb["shot_groups"] = [{
                            "id": "grp_01",
                            "title": "一镜到底测试组",
                            "mode": "continuous_oner",
                            "previs_master_video": "groups/grp_01/master_previs.mp4",
                            "auto_chain_continuity": True,
                        }]
                        ep1_sb["shots"] = [
                            {"id": "shot_01", "group_id": "grp_01", "duration_sec": 2, "video_provider": "colab_h3", "h3_mode": "ref2va", "prompt": "s1"},
                            {"id": "shot_02", "group_id": "grp_01", "duration_sec": 2, "video_provider": "colab_h3", "h3_mode": "ref2va", "prompt": "s2"},
                        ]
                        director_mcp.handle_tool_call("studio_update_storyboard", {"work_id": ep1["work_id"], "storyboard": ep1_sb}, base_url=base_url)

                        req_sl = urllib.request.Request(
                            f"{base_url}/api/works/{ep1['work_id']}/groups/grp_01/slice-previs",
                            data=b"{}",
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(req_sl, timeout=15) as resp:
                            sl_res = json.loads(resp.read().decode("utf-8"))
                            self.assertTrue(sl_res["ok"])
                            self.assertEqual(len(sl_res["sliced"]), 2)
                            shots_after = sl_res["storyboard"]["shots"]
                            self.assertEqual(shots_after[0]["h3_mode"], "video_drive")
                            self.assertEqual(shots_after[0]["transition_out"], "continue")
                            self.assertEqual(shots_after[1]["keyframe_start_mode"], "prev_tail")
                            self.assertTrue((grp_wdir / "shots" / "shot_01" / "drive.mp4").is_file())
                            self.assertTrue((grp_wdir / "shots" / "shot_02" / "drive.mp4").is_file())

                        # 10. Verify work-scoped vs global worker subscription isolation
                        worker_mcp.handle_tool_call(
                            "worker_register",
                            {"agent_name": "other-work-agent", "kinds": ["threejs_previs"], "work_id": "other-work"},
                            base_url=base_url,
                        )
                        worker_mcp.handle_tool_call(
                            "worker_register",
                            {"agent_name": "global-pool-agent", "kinds": ["threejs_previs"]},
                            base_url=base_url,
                        )
                        scoped_task = director_mcp.handle_tool_call(
                            "studio_create_task",
                            {"work_id": "relay-demo", "kind": "threejs_previs", "brief": "scope isolation test"},
                            base_url=base_url,
                        )
                        self.assertIn("global-pool-agent", scoped_task["notified_workers"])
                        self.assertNotIn("other-work-agent", scoped_task["notified_workers"])

                        # 11. Verify built-in & custom style + workflow templates API (image_styles, video_styles, quality_presets, workflow_templates)
                        with urllib.request.urlopen(f"{base_url}/api/style-templates", timeout=5) as resp:
                            tpls = json.loads(resp.read().decode("utf-8"))
                            self.assertGreaterEqual(len(tpls["image_styles"]), 16)
                            self.assertGreaterEqual(len(tpls["video_styles"]), 10)
                            self.assertGreaterEqual(len(tpls["quality_presets"]), 4)
                            self.assertGreaterEqual(len(tpls["workflow_templates"]), 5)
                            wf_ids = {x["id"] for x in tpls["workflow_templates"]}
                            self.assertTrue({
                                "h3_standard_ref2va",
                                "h3_two_pass_latent_upscale",
                                "h3_action_lora_sigmas",
                                "h3_rv2v_motion_transfer",
                                "h3_fl2va_morph_transition",
                                "h3_digital_human_lipsync",
                            }.issubset(wf_ids))

                        # Test dynamic workflow_templates CRUD + validation
                        req_wf = urllib.request.Request(
                            f"{base_url}/api/style-templates/workflow_templates",
                            data=json.dumps({
                                "id": "my_custom_wf",
                                "name": "自定义节点图测试",
                                "category": "自定义",
                                "params": [{"key": "my_steps", "label": "步数", "type": "number", "default": 12}],
                                "workflow_json": {"1": {"class_type": "KSampler", "inputs": {"steps": "{{my_steps}}", "seed": "{{SEED}}"}}},
                            }).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(req_wf, timeout=5) as resp:
                            wf_res = json.loads(resp.read().decode("utf-8"))
                            self.assertTrue(wf_res["ok"])
                            self.assertTrue(any(x["id"] == "my_custom_wf" for x in wf_res["templates"]["workflow_templates"]))

                        req_wf_del = urllib.request.Request(f"{base_url}/api/style-templates/workflow_templates/my_custom_wf", method="DELETE")
                        with urllib.request.urlopen(req_wf_del, timeout=5) as resp:
                            wf_del = json.loads(resp.read().decode("utf-8"))
                            self.assertTrue(wf_del["removed"])

                        # Test official_proxy_runner build_wf dynamic template JSON rendering (two-pass, LoRA auto-bypass & injection, RV2V, FL2V)
                        import copy as _copy
                        import random as _random
                        _repo_root = Path(__file__).resolve().parents[1]
                        sys.path.insert(0, str(_repo_root / "skills" / "frameforge-director" / "scripts"))
                        import official_proxy_runner as opr
                        tpl_code = opr.REMOTE_RUNNER_TEMPLATE
                        start_idx = tpl_code.index("def build_wf(")
                        end_idx = tpl_code.index("\ncast_map = ")
                        ns = {
                            "copy": _copy,
                            "random": _random,
                            "override_seed": None,
                            "only_shots": set(),
                            "sb": {"work_id": "wf-unit", "render_options": {}},
                            "wf_ref_tpl": json.loads((_repo_root / "skills" / "frameforge-director" / "references" / "h3_ref2va.json").read_text(encoding="utf-8")),
                            "wf_ext_tpl": json.loads((_repo_root / "skills" / "frameforge-director" / "references" / "h3_motion_extend.json").read_text(encoding="utf-8")),
                            "wf_templates_db": {x["id"]: x for x in tpls["workflow_templates"]},
                        }
                        exec(tpl_code[start_idx:end_idx], ns)
                        _build_wf = ns["build_wf"]

                        # (a) Two-Pass Latent Upscale renders typed dynamic params
                        wf_2p, _ = _build_wf(
                            {"id": "shot_01", "duration_sec": 6, "prompt": "sword clash", "seed": 77,
                             "workflow_template_id": "h3_two_pass_latent_upscale",
                             "workflow_params": {"upscale_factor": 1.45, "pass2_denoise": 0.3, "pass2_steps": 5}},
                            "s1.jpg", ["hero.jpg"], ["hero_voice.wav"],
                        )
                        self.assertEqual(wf_2p["62"]["inputs"]["scale_by"], 1.45)
                        self.assertEqual(wf_2p["63"]["inputs"]["denoise"], 0.3)
                        self.assertEqual(wf_2p["63"]["inputs"]["steps"], 5)
                        self.assertEqual(wf_2p["54"]["inputs"]["seed"], 77)
                        self.assertIn("ref_images.ref_image_1", wf_2p["7"]["inputs"])
                        self.assertIn("ref_audios.ref_audio_0", wf_2p["7"]["inputs"])

                        # (b) Action LoRA with empty lora_name auto-bypasses LoraLoaderModelOnly cleanly
                        wf_nolora, _ = _build_wf(
                            {"id": "shot_02", "duration_sec": 5, "prompt": "kung fu kick", "seed": 88,
                             "workflow_template_id": "h3_action_lora_sigmas",
                             "workflow_params": {"lora_name": "", "action_steps": 12}},
                            "s2.jpg", [], [],
                        )
                        self.assertNotIn("10", wf_nolora)
                        self.assertEqual(wf_nolora["72"]["inputs"]["model"], ["1", 0])
                        self.assertEqual(wf_nolora["74"]["inputs"]["steps"], 12)

                        # (c) Action LoRA with non-empty lora_name keeps LoraLoaderModelOnly wired
                        wf_lora, _ = _build_wf(
                            {"id": "shot_02b", "duration_sec": 5, "prompt": "kung fu kick", "seed": 89,
                             "workflow_template_id": "h3_action_lora_sigmas",
                             "workflow_params": {"lora_name": "wushu_v1.safetensors", "lora_strength": 0.85}},
                            "s2.jpg", [], [],
                        )
                        self.assertEqual(wf_lora["10"]["inputs"]["lora_name"], "wushu_v1.safetensors")
                        self.assertEqual(wf_lora["10"]["inputs"]["strength_model"], 0.85)
                        self.assertEqual(wf_lora["72"]["inputs"]["model"], ["10", 0])

                        # (d) RV2V Motion Transfer binds drive_video + character image
                        wf_rv2v, _ = _build_wf(
                            {"id": "shot_03", "duration_sec": 6, "prompt": "dance transfer", "seed": 90,
                             "workflow_template_id": "h3_rv2v_motion_transfer"},
                            "hero.jpg", [], [], drive_video="shot_03_drive.mp4",
                        )
                        self.assertEqual(wf_rv2v["90"]["inputs"]["file"], "shot_03_drive.mp4")
                        self.assertEqual(wf_rv2v["7"]["inputs"]["ref_videos.ref_video_0"], ["91", 0])

                        # (e) FL2V Morph binds first_frame + last_frame
                        wf_fl2v, _ = _build_wf(
                            {"id": "shot_04", "duration_sec": 6, "prompt": "suit to armor morph", "seed": 91,
                             "workflow_template_id": "h3_fl2va_morph_transition"},
                            "s4_start.jpg", [], [], last_frame="s4_end.jpg",
                        )
                        self.assertEqual(wf_fl2v["7"]["class_type"], "MiniMaxH3ImageToVideo")
                        self.assertEqual(wf_fl2v["95"]["inputs"]["image"], "s4_end.jpg")

                        req_st = urllib.request.Request(
                            f"{base_url}/api/style-templates/image_styles",
                            data=json.dumps({"id": "my_custom_noir", "name": "自定义黑白电影", "category": "自定义", "style_anchor_en": "noir"}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(req_st, timeout=5) as resp:
                            st_res = json.loads(resp.read().decode("utf-8"))
                            self.assertTrue(st_res["ok"])
                            self.assertTrue(any(x["id"] == "my_custom_noir" for x in st_res["templates"]["image_styles"]))

                        req_del = urllib.request.Request(f"{base_url}/api/style-templates/image_styles/my_custom_noir", method="DELETE")
                        with urllib.request.urlopen(req_del, timeout=5) as resp:
                            del_res = json.loads(resp.read().decode("utf-8"))
                            self.assertTrue(del_res["removed"])

                        # 12. Verify Independent Global Asset Library (import copy vs copy+link, edit, 409 delete guard, unlink, delete)
                        with urllib.request.urlopen(f"{base_url}/api/assets/importable/relay-demo", timeout=5) as resp:
                            imp_list = json.loads(resp.read().decode("utf-8"))
                            self.assertEqual(len(imp_list["items"]["cast"]), 1)

                        # Import as copy + link=True
                        req_imp = urllib.request.Request(
                            f"{base_url}/api/assets/import-from-work",
                            data=json.dumps({"work_id": "relay-demo", "items": [{"kind": "cast", "item_id": "hero"}], "link": True}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(req_imp, timeout=5) as resp:
                            imp_res = json.loads(resp.read().decode("utf-8"))
                            self.assertEqual(len(imp_res["imported"]), 1)
                            linked_aid = imp_res["imported"][0]["id"]

                        # Edit asset name
                        req_upd = urllib.request.Request(
                            f"{base_url}/api/assets/{linked_aid}",
                            data=json.dumps({"name": "主角（已改名）"}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="PUT",
                        )
                        with urllib.request.urlopen(req_upd, timeout=5) as resp:
                            upd_res = json.loads(resp.read().decode("utf-8"))
                            self.assertEqual(upd_res["asset"]["name"], "主角（已改名）")
                            self.assertEqual(upd_res["asset"]["ref_count"], 1)

                        # Attempting to delete while referenced MUST fail with HTTP 409
                        req_del_inuse = urllib.request.Request(f"{base_url}/api/assets/{linked_aid}", method="DELETE")
                        with self.assertRaises(urllib.error.HTTPError) as ctx_409:
                            urllib.request.urlopen(req_del_inuse, timeout=5)
                        self.assertEqual(ctx_409.exception.code, 409)

                        # Unlink from work -> now delete succeeds!
                        req_unl = urllib.request.Request(
                            f"{base_url}/api/works/relay-demo/unlink-asset",
                            data=json.dumps({"asset_id": linked_aid}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(req_unl, timeout=5) as resp:
                            self.assertGreaterEqual(json.loads(resp.read().decode("utf-8"))["unlinked_count"], 1)

                        req_del_ok = urllib.request.Request(f"{base_url}/api/assets/{linked_aid}", method="DELETE")
                        with urllib.request.urlopen(req_del_ok, timeout=5) as resp:
                            self.assertTrue(json.loads(resp.read().decode("utf-8"))["ok"])

                        # 13. Verify new MCP tools: studio_list_templates, studio_import_work_assets, studio_list_assets, studio_attach_asset
                        mcp_tpls = director_mcp.handle_tool_call("studio_list_templates", {"kind": "workflow_templates"}, base_url=base_url)
                        self.assertGreaterEqual(len(mcp_tpls["workflow_templates"]), 5)

                        mcp_imp = director_mcp.handle_tool_call(
                            "studio_import_work_assets",
                            {"work_id": "relay-demo", "items": [{"kind": "cast", "item_id": "hero", "with_voice": True}], "link": False},
                            base_url=base_url,
                        )
                        self.assertGreaterEqual(len(mcp_imp["imported"]), 1)
                        cast_aid_mcp = next(x["id"] for x in mcp_imp["imported"] if x["kind"] == "cast")

                        mcp_assets = director_mcp.handle_tool_call("studio_list_assets", {"kind": "cast"}, base_url=base_url)
                        self.assertTrue(any(x["id"] == cast_aid_mcp for x in mcp_assets["assets"]))

                        mcp_att = director_mcp.handle_tool_call(
                            "studio_attach_asset",
                            {"work_id": ep1["work_id"], "asset_id": cast_aid_mcp},
                            base_url=base_url,
                        )
                        self.assertTrue(mcp_att["ok"])

                        # 14. Verify Parody Cover MV separate-audio (cloud_demucs + local_onnx) & vocal_remix reset-state
                        req_sep_cloud = urllib.request.Request(
                            f"{base_url}/api/works/relay-demo/separate-audio",
                            data=json.dumps({"mode": "cloud_demucs"}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(req_sep_cloud, timeout=5) as resp:
                            sep_c = json.loads(resp.read().decode("utf-8"))
                            self.assertTrue(sep_c["ok"])
                            self.assertTrue(sep_c["deferred_to_cloud"])

                        req_vr_rst = urllib.request.Request(
                            f"{base_url}/api/works/relay-demo/reset-state",
                            data=json.dumps({"kind": "vocal_remix", "id": "cover"}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(req_vr_rst, timeout=5) as resp:
                            rst_vr = json.loads(resp.read().decode("utf-8"))
                            self.assertTrue(rst_vr["ok"])
                            self.assertEqual(rst_vr["state"]["vocal_remix"]["status"], "pending")
                    finally:
                        wh_srv.shutdown()
                        wh_srv.server_close()
                finally:
                    httpd.shutdown()
                    httpd.server_close()
            finally:
                if old_env is None:
                    os.environ.pop("FRAMEFORGE_CONFIG", None)
                else:
                    os.environ["FRAMEFORGE_CONFIG"] = old_env


if __name__ == "__main__":
    unittest.main()
