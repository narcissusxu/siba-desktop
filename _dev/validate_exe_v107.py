"""Black-box validation of the packaged standalone executable.

This script deliberately does NOT import siba_news. It launches ONLY the copied
exe in an isolated folder, with Python/conda variables removed and PATH reduced
to Windows system directories, then checks the real process, its loaded modules,
the window it creates, the rendered screenshot and the SQLite data it seeded.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from PIL import ImageGrab

ROOT = Path(r"D:\code\pythonPlace\pro17SibaNews")
PORTABLE = ROOT / "_dev" / "exe_validation" / "portable_v107"
EXE = PORTABLE / "SibaNewsDesk.exe"
DIST = ROOT / "dist" / "SibaNewsDesk.exe"
OUT = ROOT / "_dev" / "exe_validation"
PROFILE = OUT / "profile_standalone_v107"
REPORT = OUT / "report_standalone_v107.json"
SHOT = OUT / "standalone_v107_home.png"

user32 = ctypes.WinDLL("user32", use_last_error=True)
EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [EnumWindowsProc, wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsWindowVisible.restype = wt.BOOL
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetWindowRect.restype = wt.BOOL
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.PostMessageW.restype = wt.BOOL


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def visible_windows():
    found = []

    @EnumWindowsProc
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buf, 512)
            title = buf.value
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            rect = wt.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            found.append({"hwnd": int(hwnd), "title": title, "pid": int(pid.value), "rect": [rect.left, rect.top, rect.right, rect.bottom]})
        return True

    user32.EnumWindows(cb, 0)
    return found


def run_ps(script: str):
    cp = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    return cp.stdout.strip()


def processes_json():
    raw = run_ps("Get-CimInstance Win32_Process -Filter \"Name='SibaNewsDesk.exe'\" | Select-Object ProcessId,ParentProcessId,ExecutablePath,CommandLine | ConvertTo-Json -Compress")
    if not raw:
        return []
    data = json.loads(raw)
    return data if isinstance(data, list) else [data]


def descendant_processes(root_pid: int, rows=None):
    """Only the process tree launched by this validation run.

    Other SibaNewsDesk instances belong to the user: never match, measure or
    terminate them, even if they were started from dist while validation runs.
    """
    rows = processes_json() if rows is None else rows
    owned = {int(root_pid)}
    changed = True
    while changed:
        changed = False
        for row in rows:
            pid = int(row["ProcessId"])
            if pid not in owned and int(row.get("ParentProcessId") or 0) in owned:
                owned.add(pid)
                changed = True
    return [row for row in rows if int(row["ProcessId"]) in owned]


def module_info(pid: int):
    script = (
        "$ErrorActionPreference='Stop';"
        f"$p=Get-Process -Id {pid};"
        "$p.Modules | ForEach-Object { $_.FileName } | ConvertTo-Json -Compress"
    )
    raw = run_ps(script)
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else [data]


def main() -> int:
    report = {"ok": False, "exe": str(EXE), "dist": str(DIST), "started_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    PORTABLE.mkdir(parents=True, exist_ok=True)
    if not EXE.exists():
        import shutil
        shutil.copy2(DIST, EXE)
    if not EXE.is_file() or not DIST.is_file():
        report["error"] = "copied exe or dist exe missing"
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(report); return 1
    report["hashes_match"] = sha256(EXE) == sha256(DIST)
    report["exe_sha256"] = sha256(EXE)
    report["exe_bytes"] = EXE.stat().st_size
    report["portable_folder_entries"] = sorted(p.name for p in PORTABLE.iterdir())
    if PROFILE.exists():
        report["error"] = f"refusing to reuse existing profile: {PROFILE}"
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(report); return 1

    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "CONDA", "VIRTUAL_ENV", "PIP_", "QT_", "QML"))}
    env["PATH"] = r"C:\Windows\System32;C:\Windows"
    env["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
    env["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"
    report["child_path"] = env["PATH"]
    report["child_profile"] = str(PROFILE)
    report["child_python_env_vars"] = [k for k in env if k.upper().startswith(("PYTHON", "CONDA"))]

    t0 = time.perf_counter()
    proc = subprocess.Popen([str(EXE)], cwd=str(PORTABLE), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    report["parent_pid"] = proc.pid
    window = None
    deadline = t0 + 40
    while time.perf_counter() < deadline:
        if proc.poll() is not None:
            break
        # Ownership is the identity check: only windows belonging to the exe
        # process tree launched above are considered. Never match other apps
        # by title, even if their title happens to contain the product name.
        own_pids = {int(p["ProcessId"]) for p in descendant_processes(proc.pid)}
        if own_pids:
            mine = [w for w in visible_windows() if w["pid"] in own_pids and w["title"] and w["rect"][2] > w["rect"][0] + 100 and w["rect"][3] > w["rect"][1] + 100]
            if mine:
                # Prefer the larger top-level window (Qt may also expose helper windows).
                window = max(mine, key=lambda w: (w["rect"][2] - w["rect"][0]) * (w["rect"][3] - w["rect"][1]))
                report["own_pids_at_window"] = sorted(own_pids)
                break
        time.sleep(0.15)
    report["seconds_to_window"] = round(time.perf_counter() - t0, 2)
    report["parent_poll_after_wait"] = proc.poll()
    report["own_window"] = window
    report["procs_after_window"] = processes_json()
    if not window:
        report["error"] = "main window was not observed before timeout/exit"
        log = PROFILE / "logs" / "app.log"
        report["app_log_tail"] = log.read_text(encoding="utf-8", errors="replace")[-3000:] if log.exists() else ""
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2)); return 2

    report["window"] = window
    time.sleep(2.2)
    # Capture only our own application window through its HWND.
    try:
        im = ImageGrab.grab(window=window["hwnd"])
        im.save(SHOT)
        report["screenshot"] = str(SHOT)
        report["screenshot_size"] = list(im.size)
    except Exception as e:  # pragma: no cover - diagnostic
        report["screenshot_error"] = repr(e)

    pid = window["pid"]
    mods = module_info(pid)
    report["loaded_module_count"] = len(mods)
    interesting = [m for m in mods if any(key.lower() in m.lower() for key in ("python310.dll", "Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "Qt6Svg.dll", "sqlite3.dll", "libssl-3-x64.dll", "libcrypto-3-x64.dll", "qwindows.dll", "qjpeg.dll", "qsvg.dll", "SibaNewsDesk.exe"))]
    report["key_modules"] = interesting
    report["module_paths_from_sd310_or_source"] = [m for m in mods if any(bad in m.lower() for bad in ("sd310", "miniforge", "\\pro17sibanews\\siba_news", "\\siba_news\\"))]
    report["python_runtime_from_temp_extract"] = any("_mei" in m.lower() and m.lower().endswith("python310.dll") for m in interesting)
    report["procs_running"] = descendant_processes(proc.pid)

    log = PROFILE / "logs" / "app.log"
    report["log_exists"] = log.exists()
    if log.exists():
        text = log.read_text(encoding="utf-8", errors="replace")
        report["app_log_excerpt"] = "\n".join(text.splitlines()[:15])
        report["log_mentions_frozen_true"] = "frozen=True" in text
        report["log_crashes"] = [ln for ln in text.splitlines() if "ERROR" in ln or "Traceback" in ln][:8]

    # Gracefully close only the window/process we launched during this validation.
    user32.PostMessageW(window["hwnd"], 0x0010, 0, 0)
    closed = False
    end = time.perf_counter() + 15
    while time.perf_counter() < end:
        if proc.poll() is not None and not descendant_processes(proc.pid):
            closed = True
            break
        time.sleep(0.2)
    report["closed_gracefully"] = closed
    report["parent_exit_code"] = proc.poll()
    if not closed:
        # Only our own validation process remains; terminate it rather than leave it running.
        for p in descendant_processes(proc.pid):
            subprocess.run(["taskkill", "/PID", str(p["ProcessId"]), "/T", "/F"], capture_output=True)
        report["force_terminated_leftover_test_process"] = True

    # Inspect real initialized database in the isolated profile.
    dbpath = PROFILE / "siba_news.db"
    report["db_exists"] = dbpath.exists()
    if dbpath.exists():
        con = sqlite3.connect(f"file:{dbpath}?mode=ro", uri=True)
        try:
            def scalar(sql):
                return con.execute(sql).fetchone()[0]
            report["db"] = {
                "members": scalar("SELECT COUNT(*) FROM members"),
                "visible_members": scalar("SELECT COUNT(*) FROM members WHERE merged_into=0"),
                "merged_postings": scalar("SELECT COUNT(*) FROM members WHERE merged_into<>0"),
                "news": scalar("SELECT COUNT(*) FROM news"),
                "photos": scalar("SELECT COUNT(*) FROM photos"),
                "avatar_refs": scalar("SELECT COUNT(*) FROM photos WHERE cached_path LIKE 'asset://avatars/%'"),
                "seed_news": scalar("SELECT COUNT(*) FROM news WHERE is_seed=1"),
                "initialized": scalar("SELECT value FROM settings WHERE key='initialized'"),
                "theme": scalar("SELECT value FROM settings WHERE key='theme'"),
                "integrity_check": scalar("PRAGMA integrity_check"),
                "tables": [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")],
            }
        finally:
            con.close()

    checks = {
        "hashes_match": report["hashes_match"],
        "isolated_folder_only_exe": report["portable_folder_entries"] == ["SibaNewsDesk.exe"],
        "no_python_or_conda_vars_in_child": report["child_python_env_vars"] == [],
        "window_visible_with_brand_title": "丝芭" in window["title"] and window["rect"][2] > window["rect"][0] + 100,
        "screenshot_saved": SHOT.exists() and SHOT.stat().st_size > 10000,
        "python_from_embedded_temp_extract": report["python_runtime_from_temp_extract"],
        "no_sd310_or_source_modules_loaded": report["module_paths_from_sd310_or_source"] == [],
        "log_frozen_true": report.get("log_mentions_frozen_true", False),
        "no_logged_crashes": report.get("log_crashes", []) == [],
        "closed_cleanly": bool(report.get("closed_gracefully")),
    }
    db = report.get("db", {})
    checks["seeded_771_members"] = db.get("members") == 771
    checks["deduped_753_visible_members"] = db.get("visible_members") == 753
    checks["merged_18_duplicate_postings"] = db.get("merged_postings") == 18
    checks["seeded_54_news"] = db.get("seed_news") == 54
    checks["seeded_avatars_328_unique"] = db.get("avatar_refs") == 328
    checks["seeded_photos_332"] = db.get("photos") == 332
    checks["sqlite_integrity_ok"] = db.get("integrity_check") == "ok"
    checks["initialized_flag"] = db.get("initialized") == "1"
    report["checks"] = checks
    report["ok"] = all(checks.values())
    report["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report.get(k) for k in ("ok", "checks", "seconds_to_window", "screenshot", "exe_bytes", "exe_sha256", "window", "db", "closed_gracefully", "key_modules", "module_paths_from_sd310_or_source", "log_crashes", "error")}, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 3


if __name__ == "__main__":
    sys.exit(main())
