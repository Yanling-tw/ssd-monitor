"""AI 查詢介面測試：用暫存資料夾，不碰真實紀錄和設定。"""
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))
import mcp_server as mcp  # noqa: E402
import monitor as mon  # noqa: E402
from store import Store, hour_start  # noqa: E402

META = {mcp.META + "protocolVersion": mcp.MODERN, mcp.META + "clientCapabilities": {}}


class McpTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.root, self.saves, now = Path(self.dir.name), [], int(time.time())
        (self.root / "data").mkdir()
        st = Store(self.root / "data" / "monitor.db")
        st.flush({hour_start(now): dict(vols={"C": (900, 500, 60)}, src=[("C", 0, "Chrome", None, "C:\\x", 500, 2, "C:\\x\\y", "chrome.exe", 300, 400, None)], proc={})},
                 kv=dict(state=dict(time=now), status={}), alerts=[(now, "big", "標題", "內容")],
                 bigs=[("C:\\big.bin", "C", 3 * 10**9, now, "", now, 5)], big_news=[("deleted", "", 3 * 10**9, now, 5, "C:\\big.bin")])
        st.close()
        self.s = mcp.Server(self.root, lambda: True, lambda: self.saves.append(1))
        mon.save_config({mon.AI: True}, self.root)

    def tearDown(self): self.dir.cleanup()

    def test_version_matches(self):
        self.assertEqual(mcp.INFO["version"], (APP.parent / "VERSION").read_text("utf-8").strip())

    def ask(self, method, **p): return self.s.handle(dict(jsonrpc="2.0", id=1, method=method, params=p))

    def call(self, name, **a):
        r = self.ask("tools/call", name=name, arguments=a)["result"]
        text = r["content"][0]["text"]
        return text if r["isError"] else json.loads(text)

    def test_off_by_default_and_when_switched_off(self):
        mon.save_config({mon.AI: False}, self.root)
        for t in mcp.TOOLS:
            text = self.call(t["name"])
            self.assertIn("沒有允許", text)
            self.assertNotIn("big.bin", text)
        self.assertEqual(self.saves, [])

    def test_queries(self):
        self.assertEqual(self.call("get_overview")["today_written_bytes"], 900)
        w = self.call("get_top_writers", span="7d")["rows"][0]
        self.assertEqual((w["estimated_bytes"], w["confidence"], w["deleted_bytes"], w["program"]), (400, "guess", 300, "chrome.exe"))
        self.assertEqual(self.call("get_write_history", period="week", volume="C")["rows"][-1]["measured_bytes"], 900)
        self.assertEqual(self.call("get_alerts")[0]["title"], "標題")
        self.assertEqual(self.call("get_big_files")[0]["state"], "deleted")
        self.assertTrue(self.saves)                             # 數字向監測程式即時要，不是叫它存檔
        self.assertEqual(self.call("get_top_writers", span="7d")["unknown_bytes"], 500)
        self.assertIn("沒有監測 Z", self.call("get_top_writers", volume="Z"))
        self.assertIn("參數不對", self.call("get_top_writers", span="x"))

    def test_only_reads(self):
        cfg = (self.root / "設定.json").read_bytes()
        for t in mcp.TOOLS:
            self.assertTrue(t["annotations"]["readOnlyHint"])
            self.call(t["name"])
        self.assertEqual((self.root / "設定.json").read_bytes(), cfg)
        self.assertEqual({p.name for p in self.root.rglob("*")} - {"monitor.db-journal"}, {"data", "monitor.db", "設定.json"})

    def test_protocol(self):
        r = self.ask("server/discover", _meta=META)["result"]
        self.assertEqual((r["supportedVersions"], r["resultType"]), ([mcp.MODERN], "complete"))
        bad = self.ask("tools/list", _meta={mcp.META + "protocolVersion": "1900-01-01"})["error"]
        self.assertEqual((bad["code"], bad["data"]["supported"]), (-32022, [mcp.MODERN]))
        self.assertEqual(self.ask("initialize", protocolVersion="2025-06-18")["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(self.ask("initialize", protocolVersion="9999")["result"]["protocolVersion"], "2025-11-25")
        self.assertIsNone(self.s.handle(dict(jsonrpc="2.0", method="notifications/initialized")))
        self.assertEqual(self.ask("tools/call", name="delete_file")["error"]["code"], -32602)
        self.assertEqual(self.ask("nope")["error"]["code"], -32601)
        self.assertEqual(self.s.handle([1])["error"]["code"], -32600)

    def test_real_process(self):
        """真的開一個程式：輸出每行一則、中文正確、輸入關閉就結束。"""
        lines = [dict(jsonrpc="2.0", id=1, method="initialize", params=dict(protocolVersion="2025-11-25")),
                 dict(jsonrpc="2.0", method="notifications/initialized"), dict(jsonrpc="2.0", id=2, method="tools/list")]
        p = subprocess.run([sys.executable, "-B", str(APP / "mcp_server.py")], capture_output=True, timeout=20,
                           input=b"\n".join(json.dumps(x).encode() for x in lines) + b"\nbroken\n")
        out = [json.loads(x) for x in p.stdout.splitlines()]
        self.assertEqual([x["id"] for x in out], [1, 2, None])
        self.assertEqual(out[1]["result"]["tools"][0]["title"], "硬碟總覽")
        self.assertEqual((p.returncode, out[2]["error"]["code"]), (0, -32700))


if __name__ == "__main__":
    unittest.main()
