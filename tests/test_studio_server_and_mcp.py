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


if __name__ == "__main__":
    unittest.main()
