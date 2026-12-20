"""Second black-box check: let the standalone exe auto-collect from the real network."""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import time
from pathlib import Path

from PIL import ImageGrab

import validate_exe_v101 as v

PROFILE = v.OUT / "profile_standalone_live_v101"
REPORT = v.OUT / "report_standalone_live_v101.json"
SHOT = v.OUT / "standalone_live_v101_after_sync.png"


def db_counts():
    p = PROFILE / "siba_news.db"
    if not p.exists():
        return {}
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=2)
    try:
        counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("news", "members", "photos", "collection_logs")}
        counts["source_status"] = [dict(zip(("source", "state", "count", "message"), r)) for r in con.execute("SELECT source, state, last_count, message FROM source_status ORDER BY source")]
        counts["news_titles_new"] = [r[0] for r in con.execute("SELECT title FROM news WHERE is_seed=0 ORDER BY id DESC LIMIT 5")]
        return counts
    except sqlite3.Error as e:
        return {"db_poll_error": str(e)}
    finally:
        con.close()


def main():
    report = {"live": True, "profile": str(PROFILE)}
    assert not PROFILE.exists(), "live profile already exists; choose a fresh profile"
    env = {k: val for k, val in os.environ.items() if not k.upper().startswith(("PYTHON", "CONDA", "VIRTUAL_ENV", "PIP_", "QT_", "QML"))}
    env["PATH"] = r"C:\Windows\System32;C:\Windows"
    env["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
    t0 = time.perf_counter()
    proc = subprocess.Popen([str(v.EXE)], cwd=str(v.PORTABLE), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    report["parent_pid"] = proc.pid
    window = None
    collected = False
    counts = {}
    deadline = t0 + 55
    with open(v.OUT / "live_poll.log", "w", encoding="utf-8") as pl:
        while time.perf_counter() < deadline:
            if proc.poll() is not None:
                break
            own_pids = {int(p["ProcessId"]) for p in v.processes_json()}
            if own_pids and window is None:
                mine = [w for w in v.visible_windows() if w["pid"] in own_pids and w["title"] and w["rect"][2] > w["rect"][0] + 100 and w["rect"][3] > w["rect"][1] + 100]
                if mine:
                    window = max(mine, key=lambda w: (w["rect"][2] - w["rect"][0]) * (w["rect"][3] - w["rect"][1]))
                    report["window"] = window
                    report["seconds_to_window"] = round(time.perf_counter() - t0, 2)
            counts = db_counts()
            pl.write(f"{time.perf_counter()-t0:5.1f}s news={counts.get('news')} logs={counts.get('collection_logs')} status={[(s['source'],s['state'],s['count']) for s in counts.get('source_status',[]) if isinstance(s,dict)]}\n")
            if counts.get("news", 0) > 54 and counts.get("collection_logs", 0) >= 1:
                collected = True
                break
            time.sleep(0.7)
    report["seconds_to_sync"] = round(time.perf_counter() - t0, 2)
    report["collected"] = collected
    report["counts_after_sync"] = counts
    if window:
        try:
            time.sleep(0.5)
            im = ImageGrab.grab(window=window["hwnd"])
            im.save(SHOT)
            report["screenshot"] = str(SHOT)
            report["screenshot_size"] = list(im.size)
        except Exception as e:
            report["screenshot_error"] = repr(e)
    log = PROFILE / "logs" / "app.log"
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    report["log_tail"] = "\n".join(text.splitlines()[-18:])
    report["log_crashes"] = [ln for ln in text.splitlines() if "ERROR" in ln or "Traceback" in ln][:10]
    if window:
        v.user32.PostMessageW(window["hwnd"], 0x0010, 0, 0)
    closed = False
    end = time.perf_counter() + 15
    while time.perf_counter() < end:
        if proc.poll() is not None and not v.processes_json():
            closed = True
            break
        time.sleep(0.2)
    report["closed_gracefully"] = closed
    if not closed:
        for p in v.processes_json():
            subprocess.run(["taskkill", "/PID", str(p["ProcessId"]), "/T", "/F"], capture_output=True)
        report["force_terminated_leftover_test_process"] = True
    report["final_counts"] = db_counts()
    report["ok"] = bool(collected and window and closed and not report["log_crashes"])
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report.get(k) for k in ("ok", "collected", "seconds_to_window", "seconds_to_sync", "counts_after_sync", "screenshot", "closed_gracefully", "log_crashes", "log_tail")}, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
