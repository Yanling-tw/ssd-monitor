"""「硬碟監測」視窗。用內建的 Edge 當外殼，關掉視窗就全部結束，背景監測不受影響。

只接受本機、而且帶有這次隨機通行碼的連線；不連外部網路。
"""
import ctypes
import ctypes.wintypes as w
import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import ctl
import report
import win
from monitor import AI, DISKS, FIELDS, ROOT, load_config, save_config

HERE = Path(__file__).resolve().parent
TITLE = "硬碟監測"
BROWSERS = [Path(os.environ.get(v, "")) / p for p in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe")
            for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]


def state():
    live = ctl.running()
    if live:
        ctl.save_now()
    cfg = load_config()
    disks = [dict(d, on=d["system"] or not cfg[DISKS] or d["vol"] in cfg[DISKS]) for d in win.volumes()]
    return dict(live=live, autostart=ctl.autostart(), ai=cfg[AI], disks=disks, report=report.collect(ROOT, live),
                fields=[dict(key=k, value=cfg[k], default=f[0], min=f[1], max=f[2], step=f[3], unit=f[4], title=f[5], note=f[6])
                        for k, f in FIELDS.items()])


def configure(body):
    save_config({k: v for k, v in body.items() if k in FIELDS})
    if ctl.running():
        win.Event("reload").set()


def set_disks(body):
    """改監測哪些磁碟；要重新啟動監測才會套用。"""
    save_config({DISKS: body.get("on")})
    return ctl.stop() and ctl.start() if ctl.running() else True


def set_ai(body):
    save_config({AI: body.get("on") is True})


ACTIONS = {"disks": set_disks, "ai": set_ai, "start": lambda b: ctl.start(), "stop": lambda b: ctl.stop(), "config": configure,
           "autostart": lambda b: ctl.set_autostart(b.get("on") is True)}


class Handler(BaseHTTPRequestHandler):
    token = ""

    def log_message(self, *a):
        pass

    def reply(self, code, body=b"", kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self, given):
        host = f"127.0.0.1:{self.server.server_address[1]}"
        return self.headers.get("Host") == host and hmac.compare_digest(given.encode(), self.token.encode())

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/" and self.allowed(query):
            return self.reply(200, (HERE / "app.html").read_bytes(), "text/html")
        if path == "/api/state" and self.allowed(self.headers.get("X-Token", "")):
            return self.run(lambda: state())
        self.reply(404)

    def do_POST(self):
        name = self.path.removeprefix("/api/")
        size = int(self.headers.get("Content-Length") or 0)
        if name not in ACTIONS or size > 10000 or not self.allowed(self.headers.get("X-Token", "")):
            return self.reply(404)

        def act():
            body = json.loads(self.rfile.read(size) or b"{}")
            ok = ACTIONS[name](body if isinstance(body, dict) else {})
            return dict(state(), ok=ok is not False or (name == "autostart" and body.get("on") is not True))
        self.run(act)

    def run(self, fn):
        try:
            self.reply(200, json.dumps(fn(), ensure_ascii=False).encode("utf-8"))
        except Exception as e:  # noqa: BLE001 - 把錯誤顯示在畫面上，不要默默失敗
            self.reply(500, json.dumps(dict(error=str(e)), ensure_ascii=False).encode("utf-8"))


def serve():
    Handler.token = secrets.token_urlsafe(24)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/?{Handler.token}"


def bring_to_front():
    u = ctypes.WinDLL("user32")
    u.FindWindowW.restype = w.HWND
    u.FindWindowW.argtypes = [w.LPCWSTR, w.LPCWSTR]
    u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
    u.SetForegroundWindow.argtypes = [w.HWND]
    h = u.FindWindowW("Chrome_WidgetWin_1", TITLE)
    if h:
        u.ShowWindow(h, 9)
        u.SetForegroundWindow(h)


def main():
    lock = win.single_instance("app")
    if not lock:
        return bring_to_front()
    exe = next((b for b in BROWSERS if b.is_file()), None)
    if not exe:
        from popup import show
        return show([dict(title="打不開畫面", body="找不到 Edge 或 Chrome。背景監測不受影響。")], report=False)
    profile = ROOT / "data" / "window"  # 視窗自己的暫存跟紀錄放一起
    profile.mkdir(parents=True, exist_ok=True)
    srv, url = serve()
    subprocess.run([str(exe), f"--app={url}", f"--user-data-dir={profile}", f"--disk-cache-dir={profile / 'cache'}",
                    "--disk-cache-size=1000000", "--window-size=1120,880", "--no-first-run", "--no-default-browser-check",
                    "--disable-extensions", "--disable-sync", "--disable-background-networking", "--disable-background-mode",
                    "--disable-component-update", "--no-service-autorun", "--disable-breakpad"], cwd=profile)
    srv.shutdown()


if __name__ == "__main__":
    sys.exit(main() and None)
