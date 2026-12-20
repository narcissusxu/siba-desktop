"""Black-box motion capture: drive ONLY the copied v1.0.2 exe with real mouse clicks."""
from __future__ import annotations
import ctypes, ctypes.wintypes as wt, os, sqlite3, subprocess, sys, time
from pathlib import Path
from PIL import ImageGrab
import validate_exe_v102 as v

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SetForegroundWindow.argtypes = [wt.HWND]; user32.SetForegroundWindow.restype = wt.BOOL
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]; user32.ShowWindow.restype = wt.BOOL
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]; user32.ClientToScreen.restype = wt.BOOL
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]; user32.SetCursorPos.restype = wt.BOOL
user32.mouse_event.argtypes = [wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_void_p]
user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]; user32.GetClientRect.restype = wt.BOOL

OUT = v.OUT
PROFILE = OUT / "profile_standalone_motion_v102"
SHOTS = OUT / "v102_motion_shots"
SHOTS.mkdir(parents=True, exist_ok=True)

def pump(sec):
    time.sleep(sec)

def click(hwnd, x, y):
    pt = wt.POINT(x, y)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    user32.SetCursorPos(pt.x, pt.y)
    time.sleep(0.05)
    user32.mouse_event(0x0002, 0, 0, 0, None)
    time.sleep(0.055)
    user32.mouse_event(0x0004, 0, 0, 0, None)

def grab(hwnd, name, delay=0.0):
    if delay:
        pump(delay)
    path = SHOTS / name
    im = ImageGrab.grab(window=hwnd)
    im.save(path)
    print("SHOT", name, im.size, flush=True)
    return im

def db_counts():
    p = PROFILE / "siba_news.db"
    if not p.exists(): return (0, 0)
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    try:
        return tuple(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("news", "photos"))
    finally:
        con.close()

def main():
    if PROFILE.exists():
        raise SystemExit(f"refusing to reuse profile {PROFILE}")
    env = {k: val for k, val in os.environ.items() if not k.upper().startswith(("PYTHON", "CONDA", "VIRTUAL_ENV", "PIP_", "QT_", "QML"))}
    env["PATH"] = r"C:\Windows\System32;C:\Windows"
    env["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
    env["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"
    proc = subprocess.Popen([str(v.EXE)], cwd=str(v.PORTABLE), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    window = None
    try:
        deadline = time.perf_counter() + 30
        while time.perf_counter() < deadline:
            pids = {int(p["ProcessId"]) for p in v.processes_json()}
            mine = [w for w in v.visible_windows() if w["pid"] in pids and w["title"] and w["rect"][2] - w["rect"][0] > 400]
            if mine:
                window = max(mine, key=lambda w: (w["rect"][2] - w["rect"][0]) * (w["rect"][3] - w["rect"][1]))
                break
            time.sleep(0.15)
        if not window: raise RuntimeError("own window not found")
        hwnd = window["hwnd"]
        rc = wt.RECT(); user32.GetClientRect(hwnd, ctypes.byref(rc))
        print("WINDOW", window["title"], "outer", window["rect"], "client", (rc.right, rc.bottom), flush=True)
        user32.ShowWindow(hwnd, 9)
        user32.SetForegroundWindow(hwnd)
        pump(0.9)
        grab(hwnd, "00_packaged_home_light.png")
        # Real click on 成员百科. Capture while the page veil is live.
        click(hwnd, 84, 270)
        grab(hwnd, "01_packaged_page_loading.png", 0.105)
        grab(hwnd, "02_packaged_members_settled.png", 1.05)
        # Real click on the bottom-left theme switch.
        click(hwnd, 91, 846)
        grab(hwnd, "03_packaged_theme_switching.png", 0.20)
        grab(hwnd, "04_packaged_theme_dark_settled.png", 2.60)
        # Real click on the sync CTA in the members page; capture live HUD twice.
        click(hwnd, 1337, 51)
        grab(hwnd, "05_packaged_collect_hud_early.png", 0.55)
        grab(hwnd, "06_packaged_collect_hud_progress.png", 2.1)
        # Let the real collection progress; it writes to this isolated profile only.
        before = db_counts()
        deadline = time.perf_counter() + 48
        while time.perf_counter() < deadline:
            pump(0.65)
            now = db_counts()
            if now[0] > before[0]:
                pump(1.8)
                break
        grab(hwnd, "07_packaged_after_live_sync.png", 0.15)
        print("DB before/after", before, db_counts(), flush=True)
        # Close only this validation instance.
        v.user32.PostMessageW(hwnd, 0x0010, 0, 0)
        end = time.perf_counter() + 18
        while time.perf_counter() < end and (proc.poll() is None or v.processes_json()):
            time.sleep(0.2)
        print("CLOSED", proc.poll() is not None and not v.processes_json(), flush=True)
    finally:
        if window and (proc.poll() is None or v.processes_json()):
            v.user32.PostMessageW(window["hwnd"], 0x0010, 0, 0)
            try: proc.wait(10)
            except Exception: pass
    log = PROFILE / "logs" / "app.log"
    if log.exists():
        text = log.read_text(encoding="utf-8", errors="replace")
        print("LOG_CRASHES", [ln for ln in text.splitlines() if "ERROR" in ln or "Traceback" in ln][-8:], flush=True)
        print("LOG_TAIL", "\n".join(text.splitlines()[-8:]), flush=True)
if __name__ == "__main__":
    main()
