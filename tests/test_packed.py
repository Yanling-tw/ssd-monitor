"""打包版實測：從壓縮檔解開後真的執行 exe。先跑 pack.py。會短暫開出畫面和警報視窗；不碰正在執行的監測和開機項目。"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ["SSDMON_TEST"] = "packed-"
sys.path.insert(0, str(HERE.parent / "app"))
import ctl  # noqa: E402
import glass  # noqa: E402
import win  # noqa: E402

DIR = HERE / "tmp packed 測試"
EXE = DIR / "硬碟監測" / "硬碟監測.exe"
# 模擬沒有安裝 Python 的電腦
ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")} | {"PATH": r"C:\Windows\System32;C:\Windows"}


BEFORE = {p for (p, _), v in win.processes().items() if v[0] == EXE.name}   # 使用者自己正在用的，不算也不動


def wipe():
    """清掉測試資料夾。畫面的元件要幾秒才會完全結束，所以多試幾次。"""
    for _ in range(40):
        shutil.rmtree(DIR, ignore_errors=True)
        if not DIR.exists():
            return
        time.sleep(0.5)


class Packed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wipe()
        with zipfile.ZipFile(max((HERE.parent / "dist").glob("*.zip"), key=lambda p: p.stat().st_mtime)) as z:
            names = z.namelist()
            assert not [n for n in names if "/data/" in n or n.endswith((".db", ".log", ".json")) and not n.endswith("/_internal/en.json")], "壓縮檔裡有個人紀錄"
            z.extractall(DIR)

    @classmethod
    def tearDownClass(cls):
        ctl.stop()
        time.sleep(1)
        wipe()

    def pids(self):
        return [p for (p, _), v in win.processes().items() if v[0] == EXE.name and p not in BEFORE]

    @staticmethod
    def window(pid, cls=glass.Window.CLASS):
        """這個程式開出來、已經顯示的玻璃視窗。"""
        found, owner = [], glass.w.DWORD()

        def look(h, _):
            name = ctypes.create_unicode_buffer(64)
            glass.u.GetClassNameW(glass.w.HWND(h), name, 64)
            glass.u.GetWindowThreadProcessId(glass.w.HWND(h), ctypes.byref(owner))
            if name.value == cls and owner.value == pid and glass.u.IsWindowVisible(glass.w.HWND(h)):
                found.append(h)
            return True
        glass.u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)(look), 0)
        return found[0] if found else None

    def test_all(self):
        # 畫面 → 按開始監測 → 換磁碟 → 警報視窗 → AI 查詢 → 停止
        view = subprocess.Popen([str(EXE)], env=ENV, cwd=DIR)
        try:
            where = EXE.parent / "data" / "url.txt"
            for _ in range(60):
                time.sleep(0.5)
                if self.window(view.pid):
                    break
            self.assertTrue(self.window(view.pid), "畫面沒有打開")
            url = where.read_text("utf-8")
            base, token = url.split("/?")

            def api(name, body=None):
                r = urllib.request.Request(base + "/api/" + name, data=body and json.dumps(body).encode(), headers={"X-Token": token})
                with urllib.request.urlopen(r, timeout=40) as f:
                    return json.loads(f.read())
            self.assertIn("硬碟監測", urllib.request.urlopen(url, timeout=5).read().decode("utf-8"))
            self.assertFalse(api("state")["live"])
            r = api("start", {"x": 1})
            self.assertTrue(r["ok"] and r["live"])
            system = r["disks"][0]["vol"]
            r = api("disks", {"on": [system]})
            self.assertTrue(r["ok"] and r["live"])
            self.assertEqual([d["vol"] for d in r["disks"] if d["on"]], [system])
            self.assertTrue(api("ai", {"on": True})["ai"])
            self.assertTrue((EXE.parent / "設定.json").exists() and (EXE.parent / "data" / "monitor.db").exists())

            ask = [dict(jsonrpc="2.0", id=1, method="initialize", params=dict(protocolVersion="2025-11-25")),
                   dict(jsonrpc="2.0", id=2, method="tools/call", params=dict(name="get_overview", arguments={}))]
            p = subprocess.run([str(EXE.parent / "ssd-monitor-mcp.exe")], input="\n".join(map(json.dumps, ask)).encode(), capture_output=True,
                               env=ENV, timeout=30)
            a, b = map(json.loads, p.stdout.decode("utf-8").splitlines())
            self.assertEqual(a["result"]["protocolVersion"], "2025-11-25")
            self.assertTrue(json.loads(b["result"]["content"][0]["text"])["monitoring"])

            db = EXE.parent / "data" / "monitor.db"
            before = db.stat().st_ctime_ns
            r = api("clear", {"sure": True})
            self.assertTrue(r["ok"] and r["live"] and r["report"] and r["ai"])   # 重新監測中，設定還在
            self.assertNotEqual(db.stat().st_ctime_ns, before)

            p = subprocess.Popen([str(EXE), "--popup"], stdin=subprocess.PIPE, env=ENV)
            p.stdin.write(json.dumps(dict(items=[dict(title="測試視窗", body="馬上自動關閉")]), ensure_ascii=False).encode("utf-8"))
            p.stdin.close()
            time.sleep(3)
            h = self.window(p.pid, "ssdmon-popup")
            self.assertTrue(h, "通知沒有出現")
            glass.u.PostMessageW(h, 0x10, 0, 0)
            p.wait(10)
            self.assertEqual(p.returncode, 0)

            time.sleep(65)  # 跨過一次每分鐘的工作
            r = api("state")
            self.assertTrue(r["live"])
            print("監測自己的用量：", json.dumps(r["report"]["own"][0], ensure_ascii=False), "狀態：", r["report"]["status"])
            r = api("stop", {"x": 1})
            self.assertTrue(r["ok"] and not r["live"])
            self.assertFalse((EXE.parent / "data" / "error.log").exists())
        finally:
            h = self.window(view.pid)
            if h:
                glass.u.PostMessageW(h, 0x10, 0, 0)  # 關掉畫面
            view.wait(20)
        time.sleep(1)
        self.assertEqual(self.pids(), [])


class Single(unittest.TestCase):
    """單一 exe：第一次解開、之後不再解開、換新版時保留紀錄並接著監測。"""

    def setUp(self):
        wipe()
        DIR.mkdir()
        self.one = DIR / "硬碟監測-新.exe"
        shutil.copy2(max((HERE.parent / "dist").glob("硬碟監測-*.exe"), key=lambda p: p.stat().st_mtime), self.one)

    def tearDown(self):
        ctl.stop()
        time.sleep(1)
        wipe()

    def open(self):
        """打開單一 exe，等畫面出現後關掉。回傳畫面顯示的狀態。"""
        self.assertEqual(subprocess.run([str(self.one)], env=ENV, cwd=DIR, timeout=60).returncode, 0)
        for _ in range(60):
            time.sleep(0.5)
            pids = [p for (p, _), v in win.processes().items() if v[0] == EXE.name and p not in BEFORE]
            shown = [h for h in map(Packed.window, pids) if h]
            if shown:
                break
        self.assertTrue(shown, "畫面沒有打開")
        base, token = (EXE.parent / "data" / "url.txt").read_text("utf-8").split("/?")
        with urllib.request.urlopen(urllib.request.Request(base + "/api/state", headers={"X-Token": token}), timeout=40) as f:
            state = json.loads(f.read())
        glass.u.PostMessageW(shown[0], 0x10, 0, 0)
        for _ in range(40):
            time.sleep(0.5)
            free = win.single_instance("app")            # 搶得到代表畫面真的結束了
            if free:
                win.k.CloseHandle(free)
                break
        self.assertTrue(free, "關掉畫面後程式沒有結束")          # 載入到一半就關，曾經會誤開瀏覽器
        return state

    def test_waits_for_antivirus(self):
        """防毒會占住剛解開的檔案一兩秒：要等它，不能直接說失敗。"""
        held, stop = [], threading.Event()
        k = ctypes.WinDLL("kernel32")
        k.CreateFileW.restype = ctypes.c_void_p
        names = [EXE.parent / "_new" / "ssd-monitor-mcp.exe", EXE.parent / "_new" / "_internal" / "en.json"]

        def hold(path):
            while not stop.is_set():
                h = k.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)       # 不和別人共用
                if h not in (None, ctypes.c_void_p(-1).value):
                    held.append(path.name)
                    time.sleep(2)
                    return k.CloseHandle(ctypes.c_void_p(h))
        jobs = [threading.Thread(target=hold, args=(n,)) for n in names]
        for j in jobs:
            j.start()
        try:
            self.assertFalse(self.open()["live"])
        finally:
            stop.set()
            for j in jobs:
                j.join()
        self.assertTrue(held, "沒有真的占住檔案，這次不算數")
        self.assertFalse((EXE.parent / "_new").exists())

    def test_first_run_reopen_and_update(self):
        s = self.open()
        self.assertFalse(s["live"])
        mark = EXE.parent / "_internal" / "build.txt"
        version, build = mark.read_text("utf-8").split()
        self.assertEqual(version, s["version"])
        before = mark.stat().st_mtime_ns, EXE.stat().st_mtime_ns, EXE.stat().st_ctime_ns
        self.open()
        self.assertEqual(before, (mark.stat().st_mtime_ns, EXE.stat().st_mtime_ns, EXE.stat().st_ctime_ns))   # 第二次沒有重寫

        subprocess.Popen([str(EXE), "--monitor"], env=ENV, cwd=EXE.parent)      # 舊版正在監測
        self.assertTrue(ctl._until(True, 15))
        time.sleep(3)
        (EXE.parent / "設定.json").write_text('{"SSD保固寫入量_TB": 300}', "utf-8")
        (EXE.parent / "data" / "別刪我.txt").write_text("x", "utf-8")
        (EXE.parent / "_internal" / "舊檔.txt").write_text("x", "utf-8")
        mark.write_text("0.9.0 old", "utf-8")
        note = subprocess.Popen([str(EXE), "--popup"], stdin=subprocess.PIPE, env=ENV)          # 有通知開著也要能更新
        note.stdin.write(json.dumps(dict(items=[dict(title="測試視窗", body="馬上自動關閉")]), ensure_ascii=False).encode("utf-8"))
        note.stdin.close()
        time.sleep(3)
        s = self.open()
        note.wait(5)
        self.assertTrue(s["live"], "更新後要接著監測")
        self.assertEqual(s["report"]["tbw"], 300)
        self.assertTrue((EXE.parent / "data" / "別刪我.txt").exists())
        self.assertFalse((EXE.parent / "_internal" / "舊檔.txt").exists())
        self.assertEqual(mark.read_text("utf-8").split(), [version, build])
        self.assertFalse((EXE.parent / "data" / "error.log").exists())

        self.assertTrue(ctl.stop())
        time.sleep(2)
        mark.write_text("99.0.0 newer", "utf-8")                                # 旁邊的比較新：不能降版
        self.open()
        self.assertEqual(mark.read_text("utf-8"), "99.0.0 newer")


if __name__ == "__main__":
    unittest.main()
