# -*- coding: utf-8 -*-
"""Unit tests for colab_cli_driver.py (probe, usage parsing, GPU sniper retry, keep-alive, stop)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "frameforge-director" / "scripts"))

from colab_cli_driver import (
    parse_usage_output,
    probe_colab_cli,
    run_keepalive_loop,
    snipe_gpu,
    stop_session_and_verify,
)


def _cp(code: int, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=["colab"], returncode=code, stdout=stdout, stderr=stderr)


class TestColabCliDriver(unittest.TestCase):
    def test_parse_usage_output(self) -> None:
        raw = "Compute Units Balance: 195.02 CU\nUsage Rate: 1.96 CU/h\nActive Assignments: 1\n"
        parsed = parse_usage_output(raw)
        self.assertAlmostEqual(parsed["balance"], 195.02, places=2)
        self.assertAlmostEqual(parsed["hourly_rate"], 1.96, places=2)
        self.assertEqual(parsed["active_runtimes"], 1)

    def test_probe_states(self) -> None:
        # Missing binary
        res_missing = probe_colab_cli(colab_bin="")
        self.assertFalse(res_missing["installed"])
        self.assertFalse(res_missing["authenticated"])

        # Installed but unauthorized
        res_unauth = probe_colab_cli(
            run_fn=lambda cmd, inp, t: _cp(1, stderr="Unauthorized: please run colab auth"),
            colab_bin="colab",
        )
        self.assertTrue(res_unauth["installed"])
        self.assertFalse(res_unauth["authenticated"])

        # Installed and authenticated
        res_ok = probe_colab_cli(
            run_fn=lambda cmd, inp, t: _cp(0, stdout="Balance: 180.5 CU\nRate: 0.0 CU/h\nActive: 0"),
            colab_bin="colab",
        )
        self.assertTrue(res_ok["installed"])
        self.assertTrue(res_ok["authenticated"])
        self.assertAlmostEqual(res_ok["balance"], 180.5, places=1)
        self.assertEqual(res_ok["active_runtimes"], 0)

    def test_snipe_retries_transient_then_acquires(self) -> None:
        calls: list[list[str]] = []

        def fake_run(cmd: list[str], inp: str | None, timeout: int) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            if len(calls) < 3:
                return _cp(1, stderr="FAILED_PRECONDITION: no available L4 capacity right now")
            return _cp(0, stdout="Created session ff-test (L4)")

        with tempfile.TemporaryDirectory() as tmp:
            sf = Path(tmp) / "sniper.json"
            res = snipe_gpu(
                gpu="L4",
                session_name="ff-test",
                interval_sec=10,
                max_attempts=5,
                state_file=sf,
                run_fn=fake_run,
                sleep_fn=lambda _: None,
                colab_bin="colab",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["attempts"], 3)
            self.assertEqual(json.loads(sf.read_text(encoding="utf-8"))["status"], "acquired")

    def test_snipe_fails_fast_on_auth_error(self) -> None:
        with self.assertRaises(RuntimeError):
            snipe_gpu(
                gpu="L4",
                max_attempts=5,
                run_fn=lambda cmd, inp, t: _cp(1, stderr="401 Unauthorized: run colab auth"),
                sleep_fn=lambda _: None,
                colab_bin="colab",
            )

    def test_keepalive_loop_and_stop(self) -> None:
        heartbeats: list[str] = []

        def fake_run(cmd: list[str], inp: str | None, timeout: int) -> subprocess.CompletedProcess[str]:
            if "exec" in cmd:
                heartbeats.append(inp or "")
                return _cp(0, stdout="ok")
            if "stop" in cmd:
                return _cp(0, stdout="stopped")
            return _cp(0, stdout="Balance: 194.0 CU\nRate: 0.0 CU/h\nActive: 0")

        with tempfile.TemporaryDirectory() as tmp:
            sf = Path(tmp) / "ka.json"
            ka_res = run_keepalive_loop(
                session_name="ff-test",
                interval_sec=30,
                max_ticks=2,
                state_file=sf,
                run_fn=fake_run,
                sleep_fn=lambda _: None,
                colab_bin="colab",
            )
            self.assertEqual(ka_res["ok_ticks"], 2)
            self.assertEqual(len(heartbeats), 2)
            self.assertIn("_ff_keepalive = 1", heartbeats[0])

            stop_res = stop_session_and_verify("ff-test", run_fn=fake_run, colab_bin="colab")
            self.assertEqual(stop_res["stop_exit_code"], 0)
            self.assertEqual(stop_res["usage_after_stop"]["active_runtimes"], 0)


if __name__ == "__main__":
    unittest.main()
