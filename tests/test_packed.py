"""打包版實測：從壓縮檔解開後真的執行 exe。先跑 pack.py。會短暫開出畫面和警報視窗；不碰正在執行的監測和開機項目。"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ["SSDMON_TEST"] = "packed-"
sys.path.insert(0, str(HERE.parent / "app"))
import ctl  # noqa: E402
import win  # noqa: E402

DIR = HERE / "tmp packed 測試"
EXE = DIR / "硬碟監測" / "硬碟監測.exe"
# 模擬沒有安裝 Python 的電腦
ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")} | {"PATH": r"C:\Windows\System32;C:\Windows"}


class Packed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        shutil.rmtree(DIR, ignore_errors=True)
        with zipfile.ZipFile(max((HERE.parent / "dist").glob("*.zip"), key=lambda p: p.stat().st_mtime)) as z:
            names = z.namelist()
            assert not [n for n in names if "/data/" in n or n.endswith((".db", ".log", ".json"))], "壓縮檔裡有個人紀錄"
            z.extractall(DIR)

    @classmethod
    def tearDownClass(cls):
        ctl.stop()
        time.sleep(1)
        shutil.rmtree(DIR, ignore_errors=True)

    def pids(self):
        return [p for (p, _), v in win.processes().items() if v[0] == EXE.name]

    def test_all(self):
        # 畫面 → 按開始監測 → 換磁碟 → 警報視窗 → AI 查詢 → 停止
        view = subprocess.Popen([str(EXE)], env=ENV, cwd=DIR)
        try:
            url = None
            for _ in range(60):
                time.sleep(0.5)
                out = subprocess.run(["wmic", "process", "where", "name='msedge.exe'", "get", "commandline"], capture_output=True).stdout
                m = [u for u in re.findall(rb"--app=(http://127\.0\.0\.1:\d+/\?[\w-]+)[^\r\n]*", out) if DIR.name.encode("cp950") in out]
                if m:
                    url = m[-1].decode()
                    break
            self.assertIsNotNone(url, "畫面沒有打開")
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

            p = subprocess.Popen([str(EXE), "--popup"], stdin=subprocess.PIPE, env=ENV)
            p.communicate(json.dumps(dict(items=[dict(title="測試視窗", body="兩秒後自動關閉")], seconds=2), ensure_ascii=False).encode("utf-8"), timeout=20)
            self.assertEqual(p.returncode, 0)

            time.sleep(65)  # 跨過一次每分鐘的工作
            r = api("state")
            self.assertTrue(r["live"])
            print("監測自己的用量：", json.dumps(r["report"]["own"][0], ensure_ascii=False), "狀態：", r["report"]["status"])
            r = api("stop", {"x": 1})
            self.assertTrue(r["ok"] and not r["live"])
            self.assertFalse((EXE.parent / "data" / "error.log").exists())
        finally:
            ps = subprocess.run(["wmic", "process", "where", "name='msedge.exe'", "get", "processid,commandline", "/format:csv"], capture_output=True).stdout
            for line in ps.splitlines():
                if DIR.name.encode("cp950") in line and b"--type=" not in line:
                    subprocess.run(["taskkill", "/pid", line.rsplit(b",", 1)[1].decode().strip()], capture_output=True)
            view.wait(20)
        time.sleep(1)
        self.assertEqual(self.pids(), [])


if __name__ == "__main__":
    unittest.main()
