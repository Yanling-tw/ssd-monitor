"""「硬碟監測」視窗。畫面由 Windows 內建的 WebView2 顯示，關掉視窗就全部結束，背景監測不受影響。

只接受本機、而且帶有這次隨機通行碼的連線；不連外部網路。
"""
import base64
import ctypes
import ctypes.wintypes as w
import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import ctl
import glass
import lang
import popup
import report
import win
from monitor import AI, BACK, DISKS, FIELDS, LANG, MOTION, load_config, save_config
from run import HERE, ROOT

TITLE = "硬碟監測"
PICTURE = ROOT / "data" / "background.jpg"  # 使用者自己選的背景，已在畫面上縮小並重新存成 JPEG
BROWSERS = [Path(os.environ.get(v, "")) / p for p in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe")
            for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]


def state():
    live = ctl.running()
    cfg = load_config()
    disks = [dict(d, on=d["system"] or not cfg[DISKS] or d["vol"] in cfg[DISKS]) for d in win.volumes()]
    return dict(live=live, autostart=ctl.autostart(), ai=cfg[AI], motion=cfg[MOTION], lang=cfg[LANG], back=cfg[BACK], picture=PICTURE.is_file(), disks=disks, report=report.collect(ROOT, ctl.peek if live else False), clock=time.strftime("%H:%M"),
                version=VERSION,
                fields=[dict(key=k, value=cfg[k], default=f[0], min=f[1], max=f[2], step=f[3], unit=f[4], title=f[5], note=f[6])
                        for k, f in FIELDS.items()])


def program(body):
    """點開一個程式看明細。"""
    return dict(program=report.program(str(body.get("name")), body.get("span"), ROOT, ctl.peek if ctl.running() else False))


VERSION = (HERE / "VERSION" if (HERE / "VERSION").is_file() else HERE.parent / "VERSION").read_text("utf-8").strip()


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


def set_motion(body):
    save_config({MOTION: body.get("on") is True})


def set_lang(body):
    """換語言。右下角圖示也要跟著換，所以請監測程式重讀設定。"""
    save_config({LANG: body.get("to")})
    if ctl.running():
        win.Event("reload").set()


def page():
    """網頁內容，附上狀態動畫和目前語言；英文才附對照表。"""
    en = lang.english(load_config()[LANG])
    words = json.dumps(lang.table(), ensure_ascii=False).replace("<", "\\u003c") if en else "null"
    html = (HERE / "app.html").read_text("utf-8").replace("/*EN*/null", words, 1)
    return html.replace("/*COSMOS*/", (HERE / "cosmos.js").read_text("utf-8"), 1).encode("utf-8")


def set_back(body):
    """換背景。有附圖片就先存起來；只收 JPEG。"""
    if body.get("picture"):
        data = base64.b64decode(body["picture"], validate=True)
        if not data.startswith(b"\xff\xd8\xff"):
            raise ValueError("這張圖片不能用")
        PICTURE.parent.mkdir(exist_ok=True)
        PICTURE.write_bytes(data)
    if body.get("kind") == "圖片" and not PICTURE.is_file():
        raise ValueError("還沒選圖片")
    save_config({BACK: body.get("kind")})


def clear(body):
    """清掉監測紀錄重新開始。只刪這個工具自己的紀錄檔，設定、背景圖片和其他檔案都不動。"""
    if body.get("sure") is not True:
        raise ValueError("沒有確認")
    live = ctl.running()
    if live and not ctl.stop():
        raise ValueError("監測停不下來，紀錄沒有清除")
    try:
        for name in ("monitor.db-journal", "monitor.db", "error.log"):
            (ROOT / "data" / name).unlink(missing_ok=True)
    except PermissionError:
        raise ValueError("紀錄正在被其他程式使用，沒有清除，請稍後再試") from None
    finally:
        if live:
            ctl.start()


def notice(body):
    """讓使用者看看通知長什麼樣子。"""
    popup.show([dict(title="通知會長這樣", body="有警報時會出現在這裡。\n停留多久可以在「設定」調整。")], report=False,
               seconds=int(load_config()["通知停留_秒"]))


ACTIONS = {"notice": notice, "clear": clear, "back": set_back, "disks": set_disks, "ai": set_ai, "motion": set_motion, "lang": set_lang, "start": lambda b: ctl.start(), "stop": lambda b: ctl.stop(), "config": configure,
           "autostart": lambda b: ctl.set_autostart(b.get("on") is True)}


class Handler(BaseHTTPRequestHandler):
    token = ""

    def log_message(self, *a):
        pass

    def reply(self, code, body=b"", kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind if kind.startswith("image/") else kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        # 畫面只能用自己的程式、只能連回本機；不能載入或送出任何外部內容，也不能被別的網頁嵌入
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "img-src data: blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self, given):
        host = f"127.0.0.1:{self.server.server_address[1]}"
        return self.headers.get("Host") == host and hmac.compare_digest(given.encode(), self.token.encode())

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/" and self.allowed(query):
            return self.reply(200, page(), "text/html")
        if path == "/api/state" and self.allowed(self.headers.get("X-Token", "")):
            return self.run(lambda: state())
        if path == "/api/picture" and PICTURE.is_file() and self.allowed(self.headers.get("X-Token", "")):
            return self.reply(200, PICTURE.read_bytes(), "image/jpeg")
        self.reply(404)

    def do_POST(self):
        name = self.path.removeprefix("/api/")
        size = int(self.headers.get("Content-Length") or 0)
        if name not in (*ACTIONS, "program") or not 0 <= size <= (4_000_000 if name == "back" else 10000) or not self.allowed(self.headers.get("X-Token", "")):
            self.rfile.read(max(0, min(size, 10000)))    # 先收完再拒絕，對方才收得到回覆
            return self.reply(404)

        def act():
            body = json.loads(self.rfile.read(size) or b"{}")
            body = body if isinstance(body, dict) else {}
            if name == "program":
                return program(body)
            ok = ACTIONS[name](body)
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
    h = u.FindWindowW(glass.Window.CLASS, None) or next(
        filter(None, (u.FindWindowW("Chrome_WidgetWin_1", lang.tr(TITLE, en)) for en in (False, True))), None)
    if h:
        if u.IsIconic(w.HWND(h)):
            u.ShowWindow(h, 9)
        u.SetForegroundWindow(h)


def main():
    lock = win.single_instance("app")
    if not lock:
        return bring_to_front()
    profile = ROOT / "data" / "window"  # 視窗自己的暫存跟紀錄放一起
    profile.mkdir(parents=True, exist_ok=True)
    srv, url = serve()
    if os.environ.get("SSDMON_TEST"):      # 只有自動測試時才會留下網址
        (ROOT / "data" / "url.txt").write_text(url, "utf-8")
    try:
        glass.dpi_aware()
        en = lang.english(load_config()[LANG])
        glass.Window(lang.tr(TITLE, en), (1120, 880), url, profile / "glass", HERE / "icon.ico", lang.tr("開啟中…", en)).run()
    except (OSError, AttributeError) as e:  # 沒有 WebView2 就用瀏覽器開，外觀不同但功能一樣
        print("改用瀏覽器：", e, file=sys.stderr)
        browser(url, profile)
    srv.shutdown()


def browser(url, profile):
    exe = next((b for b in BROWSERS if b.is_file()), None)
    if not exe:
        return popup.show([dict(title="打不開畫面", body="找不到 Edge 或 Chrome。背景監測不受影響。")], report=False)
    subprocess.run([str(exe), f"--app={url}", f"--user-data-dir={profile}", f"--disk-cache-dir={profile / 'cache'}",
                    "--disk-cache-size=1000000", "--window-size=1120,880", "--no-first-run", "--no-default-browser-check",
                    "--disable-extensions", "--disable-sync", "--disable-background-networking", "--disable-background-mode",
                    "--disable-component-update", "--no-service-autorun", "--disable-breakpad"], cwd=profile)


if __name__ == "__main__":
    sys.exit(main() and None)
