# -*- coding: utf-8 -*-
"""Google Colab CLI driver for FrameForge (non-panel / cross-agent cloud backend).

Provides parity with agy-colab-panel for users running googlecolab/google-colab-cli
(Linux / macOS / WSL2, compatible with Antigravity, Claude Code, Cursor, Codex, etc.):
  1. probe         - Check if `colab` CLI is installed and authenticated
  2. usage         - Parse `colab usage` for exact CU balance, burn rate, and active runtimes
  3. snipe         - Queue & retry `colab new --gpu <ACCEL>` until GPU capacity is acquired
  4. keepalive     - Background 4-minute heartbeat (`_ff_keepalive = 1`) matching agy-colab-panel
  5. stop          - Stop keep-alive daemon, terminate Colab session, and verify 0 CU/h

Usage:
  python colab_cli_driver.py probe
  python colab_cli_driver.py usage
  python colab_cli_driver.py snipe --gpu L4 --session ff-job --interval 30 --max-attempts 60
  python colab_cli_driver.py keepalive --session ff-job --interval 240 --pid-file keepalive.pid
  python colab_cli_driver.py stop --session ff-job --pid-file keepalive.pid
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

AUTH_ERROR_PATTERNS = (
    "unauthorized",
    "unauthenticated",
    "not logged in",
    "login required",
    "colab auth",
    "invalid_grant",
    "token expired",
    "401",
)

TRANSIENT_SNIPE_PATTERNS = (
    "failed_precondition",
    "resource_exhausted",
    "capacity",
    "no available",
    "unavailable",
    "busy",
    "quota",
    "try again",
    "503",
    "429",
    "rate limit",
    "timeout",
    "timed out",
)

RunFn = Callable[[list[str], str | None, int], subprocess.CompletedProcess[str]]


def _default_run(cmd: list[str], stdin_text: str | None = None, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def find_colab_bin() -> str | None:
    return shutil.which("colab")


def parse_usage_output(raw: str) -> dict[str, Any]:
    """Parse `colab usage` stdout/stderr into structured CU metrics."""
    text = raw or ""
    balance: float | None = None
    hourly_rate: float | None = None
    active_runtimes: int | None = None

    m_bal = re.search(r"(?:balance|compute\s+units?|cu\s+balance)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)", text, re.I)
    if not m_bal:
        m_bal = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:CU|compute\s+units?)\b", text, re.I)
    if m_bal:
        balance = float(m_bal.group(1))

    m_rate = re.search(r"(?:rate|burn|usage\s+rate)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:CU/h|cu/hr|/h)?", text, re.I)
    if not m_rate:
        m_rate = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*CU\s*/\s*(?:h|hr|hour)", text, re.I)
    if m_rate:
        hourly_rate = float(m_rate.group(1))

    m_act = re.search(r"(?:active|assignments?|runtimes?|sessions?)\s*[:=]?\s*([0-9]+)", text, re.I)
    if m_act:
        active_runtimes = int(m_act.group(1))

    return {
        "balance": balance,
        "hourly_rate": hourly_rate,
        "active_runtimes": active_runtimes,
        "raw": text.strip(),
    }


def _looks_like_auth_error(text: str) -> bool:
    low = (text or "").lower()
    return any(p in low for p in AUTH_ERROR_PATTERNS)


def _looks_like_transient_error(text: str) -> bool:
    low = (text or "").lower()
    return any(p in low for p in TRANSIENT_SNIPE_PATTERNS)


def probe_colab_cli(run_fn: RunFn = _default_run, colab_bin: str | None = None) -> dict[str, Any]:
    """Check whether google-colab-cli is installed and authenticated."""
    exe = colab_bin if colab_bin is not None else find_colab_bin()
    if not exe:
        return {
            "installed": False,
            "authenticated": False,
            "executable": None,
            "balance": None,
            "hourly_rate": None,
            "active_runtimes": None,
            "error": "colab CLI not found in PATH",
        }
    try:
        proc = run_fn([exe, "usage"], None, 30)
    except Exception as exc:
        return {
            "installed": True,
            "authenticated": False,
            "executable": exe,
            "balance": None,
            "hourly_rate": None,
            "active_runtimes": None,
            "error": str(exc),
        }
    combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    if proc.returncode != 0 or _looks_like_auth_error(combined):
        return {
            "installed": True,
            "authenticated": False,
            "executable": exe,
            "balance": None,
            "hourly_rate": None,
            "active_runtimes": None,
            "error": combined.strip() or f"colab usage exited {proc.returncode}",
        }
    parsed = parse_usage_output(combined)
    return {
        "installed": True,
        "authenticated": True,
        "executable": exe,
        **parsed,
        "error": "",
    }


def _write_state(state_file: Path | None, data: dict[str, Any]) -> None:
    if not state_file:
        return
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def snipe_gpu(
    gpu: str = "L4",
    session_name: str = "frameforge",
    interval_sec: int = 30,
    max_attempts: int = 60,
    state_file: Path | None = None,
    run_fn: RunFn = _default_run,
    sleep_fn: Callable[[float], None] = time.sleep,
    colab_bin: str | None = None,
) -> dict[str, Any]:
    """Queue and poll `colab new --gpu <gpu>` until GPU runtime is acquired (panel-free sniper)."""
    exe = colab_bin if colab_bin is not None else find_colab_bin()
    if not exe:
        raise RuntimeError("colab CLI not found in PATH. Install google-colab-cli first.")

    interval = max(10, int(interval_sec))
    attempts = 0
    last_error = ""
    t0 = time.time()

    while attempts < max(1, int(max_attempts)):
        attempts += 1
        cmd = [exe, "new", "--gpu", gpu]
        if session_name:
            cmd += ["-s", session_name]

        state = {
            "status": "sniping",
            "gpu": gpu,
            "session": session_name,
            "attempts": attempts,
            "max_attempts": max_attempts,
            "interval_sec": interval,
            "last_error": last_error,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        _write_state(state_file, state)

        try:
            proc = run_fn(cmd, None, 180)
            combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            if proc.returncode == 0:
                res = {
                    "ok": True,
                    "status": "acquired",
                    "gpu": gpu,
                    "session": session_name,
                    "attempts": attempts,
                    "elapsed_sec": round(time.time() - t0, 1),
                    "output": combined,
                    "acquired_at": datetime.now(timezone.utc).isoformat(),
                }
                _write_state(state_file, res)
                return res
            last_error = combined or f"exit code {proc.returncode}"
        except Exception as exc:
            last_error = str(exc)

        if _looks_like_auth_error(last_error):
            res = {
                "ok": False,
                "status": "auth_error",
                "gpu": gpu,
                "session": session_name,
                "attempts": attempts,
                "elapsed_sec": round(time.time() - t0, 1),
                "last_error": last_error,
            }
            _write_state(state_file, res)
            raise RuntimeError(f"Colab authentication failed: {last_error}. Run `colab auth` first.")

        if not _looks_like_transient_error(last_error) and attempts >= 3:
            res = {
                "ok": False,
                "status": "failed",
                "gpu": gpu,
                "session": session_name,
                "attempts": attempts,
                "elapsed_sec": round(time.time() - t0, 1),
                "last_error": last_error,
            }
            _write_state(state_file, res)
            raise RuntimeError(f"colab new failed after {attempts} attempts: {last_error}")

        print(f"[Sniper] Attempt {attempts}/{max_attempts} ({gpu}) unavailable: {last_error[:160]} — retrying in {interval}s", flush=True)
        if attempts < max_attempts:
            sleep_fn(interval)

    res = {
        "ok": False,
        "status": "timeout",
        "gpu": gpu,
        "session": session_name,
        "attempts": attempts,
        "elapsed_sec": round(time.time() - t0, 1),
        "last_error": last_error,
    }
    _write_state(state_file, res)
    raise TimeoutError(f"Failed to acquire {gpu} after {attempts} attempts. Last error: {last_error}")


def keepalive_tick(
    session_name: str,
    run_fn: RunFn = _default_run,
    colab_bin: str | None = None,
) -> tuple[bool, str]:
    """Execute one lightweight heartbeat (`_ff_keepalive = 1`) on the active Colab session."""
    exe = colab_bin if colab_bin is not None else find_colab_bin()
    if not exe:
        return False, "colab CLI not found"
    cmd = [exe, "exec"]
    if session_name:
        cmd += ["-s", session_name]
    try:
        proc = run_fn(cmd, "_ff_keepalive = 1\n", 45)
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode == 0, out
    except Exception as exc:
        return False, str(exc)


def run_keepalive_loop(
    session_name: str,
    interval_sec: int = 240,
    max_ticks: int = 0,
    pid_file: Path | None = None,
    state_file: Path | None = None,
    run_fn: RunFn = _default_run,
    sleep_fn: Callable[[float], None] = time.sleep,
    colab_bin: str | None = None,
) -> dict[str, Any]:
    """Background 4-minute keep-alive loop (mirrors agy-colab-panel's 240s heartbeat)."""
    if pid_file:
        pid_file.parent.mkdir(parents=True, exist_ok=True)
        pid_file.write_text(str(os.getpid()), encoding="utf-8")

    interval = max(30, int(interval_sec))
    ticks = 0
    ok_ticks = 0
    consecutive_failures = 0
    last_error = ""

    try:
        while max_ticks <= 0 or ticks < max_ticks:
            ticks += 1
            ok, msg = keepalive_tick(session_name, run_fn=run_fn, colab_bin=colab_bin)
            if ok:
                ok_ticks += 1
                consecutive_failures = 0
                last_error = ""
            else:
                consecutive_failures += 1
                last_error = msg
            _write_state(
                state_file,
                {
                    "session": session_name,
                    "pid": os.getpid(),
                    "interval_sec": interval,
                    "ticks": ticks,
                    "ok_ticks": ok_ticks,
                    "consecutive_failures": consecutive_failures,
                    "last_error": last_error,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            if consecutive_failures >= 3:
                print(f"[KeepAlive] Stopping after 3 consecutive failures: {last_error}", flush=True)
                break
            if max_ticks > 0 and ticks >= max_ticks:
                break
            sleep_fn(interval)
    finally:
        if pid_file and pid_file.is_file():
            try:
                pid_file.unlink()
            except OSError:
                pass

    return {
        "session": session_name,
        "ticks": ticks,
        "ok_ticks": ok_ticks,
        "consecutive_failures": consecutive_failures,
        "last_error": last_error,
    }


def stop_keepalive_pid(pid_file: Path | None) -> bool:
    if not pid_file or not pid_file.is_file():
        return False
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
        os.kill(pid, signal.SIGTERM)
        stopped = True
    except Exception:
        stopped = False
    try:
        pid_file.unlink()
    except OSError:
        pass
    return stopped


def stop_session_and_verify(
    session_name: str,
    pid_file: Path | None = None,
    run_fn: RunFn = _default_run,
    colab_bin: str | None = None,
) -> dict[str, Any]:
    """Terminate keep-alive, stop Colab session, and verify 0 CU/h via `colab usage`."""
    ka_stopped = stop_keepalive_pid(pid_file)
    exe = colab_bin if colab_bin is not None else find_colab_bin()
    if not exe:
        raise RuntimeError("colab CLI not found in PATH.")

    cmd = [exe, "stop"]
    if session_name:
        cmd += ["-s", session_name]
    stop_proc = run_fn(cmd, None, 60)
    usage_info = probe_colab_cli(run_fn=run_fn, colab_bin=exe)
    return {
        "session": session_name,
        "keepalive_stopped": ka_stopped,
        "stop_exit_code": stop_proc.returncode,
        "stop_output": ((stop_proc.stdout or "") + "\n" + (stop_proc.stderr or "")).strip(),
        "usage_after_stop": usage_info,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="FrameForge Google Colab CLI driver (sniper + keep-alive + usage)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("probe", help="Check if colab CLI is installed and authenticated")
    sub.add_parser("usage", help="Query and parse CU balance and burn rate via `colab usage`")

    p_snipe = sub.add_parser("snipe", help="Queue and acquire a Colab GPU via `colab new`")
    p_snipe.add_argument("--gpu", default="L4", help="Accelerator (L4, A100, T4, H100)")
    p_snipe.add_argument("--session", default="frameforge", help="Colab CLI session name")
    p_snipe.add_argument("--interval", type=int, default=30, help="Retry interval in seconds (default 30)")
    p_snipe.add_argument("--max-attempts", type=int, default=60, help="Max queue attempts")
    p_snipe.add_argument("--state-file", default=None, help="Optional JSON state file path")

    p_ka = sub.add_parser("keepalive", help="Run 4-minute background keep-alive heartbeat loop")
    p_ka.add_argument("--session", default="frameforge", help="Colab CLI session name")
    p_ka.add_argument("--interval", type=int, default=240, help="Heartbeat interval in seconds (default 240)")
    p_ka.add_argument("--max-ticks", type=int, default=0, help="Optional max heartbeat count (0 = infinite)")
    p_ka.add_argument("--pid-file", default=None, help="PID file path for clean shutdown")
    p_ka.add_argument("--state-file", default=None, help="Optional JSON heartbeat state file")

    p_stop = sub.add_parser("stop", help="Stop keep-alive, terminate Colab session, and verify CU usage")
    p_stop.add_argument("--session", default="frameforge", help="Colab CLI session name")
    p_stop.add_argument("--pid-file", default=None, help="Optional keep-alive PID file to terminate")

    args = ap.parse_args()
    if args.cmd in {"probe", "usage"}:
        res = probe_colab_cli()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("authenticated") else 1

    if args.cmd == "snipe":
        res = snipe_gpu(
            gpu=args.gpu,
            session_name=args.session,
            interval_sec=args.interval,
            max_attempts=args.max_attempts,
            state_file=Path(args.state_file) if args.state_file else None,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "keepalive":
        res = run_keepalive_loop(
            session_name=args.session,
            interval_sec=args.interval,
            max_ticks=args.max_ticks,
            pid_file=Path(args.pid_file) if args.pid_file else None,
            state_file=Path(args.state_file) if args.state_file else None,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "stop":
        res = stop_session_and_verify(
            session_name=args.session,
            pid_file=Path(args.pid_file) if args.pid_file else None,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
