"""Reopen the standalone build on its already-populated fresh profile and capture the synced UI."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import time

from PIL import ImageGrab

import validate_exe_v101 as v


def main():
    profile = v.OUT / "profile_standalone_live_v101"
    env = {k: val for k, val in os.environ.items() if not k.upper().startswith(("PYTHON", "CONDA", "VIRTUAL_ENV", "PIP_", "QT_", "QML"))}
    env["PATH"] = r"C:\Windows\System32;C:\Windows"
    env["SIBA_NEWS_DATA_DIR"] = str(profile)
    proc = subprocess.Popen([str(v.EXE)], cwd=str(v.PORTABLE), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    window = None
    try:
        deadline = time.perf_counter() + 25
        while time.perf_counter() < deadline:
            pids = {int(p["ProcessId"]) for p in v.processes_json()}
            mine = [w for w in v.visible_windows() if w["pid"] in pids and w["title"] and w["rect"][2] - w["rect"][0] > 400]
            if mine:
                window = max(mine, key=lambda w: (w["rect"][2] - w["rect"][0]) * (w["rect"][3] - w["rect"][1]))
                break
            time.sleep(0.3)
        if not window:
            raise RuntimeError("window not found")
        time.sleep(8)
        shot = v.OUT / "standalone_live_v101_reopened_synced.png"
        im = ImageGrab.grab(window=window["hwnd"])
        im.save(shot)
        print("window", window["title"], window["rect"], "screenshot", shot, im.size)
        v.user32.PostMessageW(window["hwnd"], 0x0010, 0, 0)
        end = time.perf_counter() + 15
        while time.perf_counter() < end and proc.poll() is None:
            time.sleep(0.2)
        print("closed", proc.poll() is not None)
    finally:
        if window and proc.poll() is None:
            v.user32.PostMessageW(window["hwnd"], 0x0010, 0, 0)
            try:
                proc.wait(8)
            except Exception:
                pass
    log = (profile / "logs" / "app.log").read_text(encoding="utf-8", errors="replace")
    errors = [ln for ln in log.splitlines() if "ERROR" in ln or "Traceback" in ln]
    print("log_errors", errors[-5:])
    print("log_tail", "\n".join(log.splitlines()[-8:]))


if __name__ == "__main__":
    main()
