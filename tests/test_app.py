"""視窗後端測試：只驗證連線保護，不改動真實設定。"""
import json
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import app  # noqa: E402
import ctl  # noqa: E402
import run as launch  # noqa: E402


class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv, cls.url = app.serve()
        cls.base, cls.token = cls.url.split("/?")
        cls.called = []
        app.ACTIONS = {"config": lambda b: cls.called.append(b)}
        app.state = lambda: {"x": 1}

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def ask(self, path, token=None, data=None, host=None):
        r = urllib.request.Request(self.base + path, data=data)
        if token:
            r.add_header("X-Token", token)
        if host:
            r.add_header("Host", host)
        try:
            with urllib.request.urlopen(r, timeout=5) as f:
                return f.status, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_only_loopback(self):
        self.assertTrue(self.base.startswith("http://127.0.0.1:"))

    def test_needs_token_and_host(self):
        self.assertEqual(self.ask("/")[0], 404)
        self.assertEqual(self.ask("/api/state")[0], 404)
        self.assertEqual(self.ask("/api/state", "wrong")[0], 404)
        self.assertEqual(self.ask("/api/state", self.token, host="evil.example")[0], 404)
        self.assertEqual(self.ask("/api/config", None, b"{}")[0], 404)
        self.assertEqual(self.ask("/api/other", self.token, b"{}")[0], 404)
        self.assertEqual(self.called, [])

    def test_works_with_token(self):
        self.assertEqual(self.ask("/?" + self.token)[0], 200)
        code, body = self.ask("/api/config", self.token, b'{"a":1}')
        self.assertEqual((code, json.loads(body)["ok"], self.called.pop()), (200, True, {"a": 1}))

    def test_start_when_group_forbids_leaving(self):
        """所在的程式群組不准脫離時（存取被拒），監測還是要啟動。"""
        with mock.patch.object(ctl, "running", return_value=False), mock.patch.object(ctl, "_until", return_value=True), \
                mock.patch.object(ctl.subprocess, "Popen", side_effect=[PermissionError(13, "x"), None]) as run:
            self.assertTrue(ctl.start())
        self.assertEqual([c.kwargs["creationflags"] for c in run.call_args_list], [0x01000008, 0x00000008])

    def test_commands_for_both_editions(self):
        """修改版用 Python 開 .py；打包版開自己，用參數分辨。"""
        cmd = launch.command("monitor", quiet=True)
        self.assertEqual((Path(cmd[0]).name, cmd[1], cmd[2]), ("pythonw.exe", "-B", str(launch.HERE / "monitor.py")))
        self.assertEqual(ctl._command(), f'"{cmd[0]}" -B "{cmd[2]}"')
        with mock.patch.object(launch, "PACKED", True), mock.patch.object(launch.sys, "executable", r"D:\a b\硬碟監測.exe"):
            self.assertEqual(launch.command("app"), [r"D:\a b\硬碟監測.exe"])
            self.assertEqual(ctl._command(), r'"D:\a b\硬碟監測.exe" --monitor')


if __name__ == "__main__":
    unittest.main()
