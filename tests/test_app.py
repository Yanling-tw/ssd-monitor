"""視窗後端測試：只驗證連線保護，不改動真實設定。"""
import json
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import app  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
