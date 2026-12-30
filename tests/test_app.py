"""視窗後端測試：只驗證連線保護，不改動真實設定。"""
import base64
import ctypes
import json
import sys
import tempfile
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

    def test_program_detail_and_version(self):
        with mock.patch.object(app.report, "program", return_value={"name": "a.exe"}) as f, mock.patch.object(app.ctl, "running", return_value=False):
            code, body = self.ask("/api/program", self.token, json.dumps(dict(name="a.exe", span="今天")).encode())
        self.assertEqual((code, json.loads(body)["program"]["name"], f.call_args[0][:2]), (200, "a.exe", ("a.exe", "今天")))
        self.assertEqual(self.ask("/api/program", None, b"{}")[0], 404)
        self.assertEqual(app.VERSION, (Path(app.HERE).parent / "VERSION").read_text("utf-8").strip())

    def test_animation_can_be_turned_off(self):
        import monitor
        for given, want in (({}, True), ({app.MOTION: False}, False), ({app.MOTION: "壞掉"}, True)):
            self.assertIs(monitor.clean_config(given)[app.MOTION], want)
        with mock.patch.object(app, "save_config") as save:
            app.set_motion({"on": False})
            app.set_motion({"on": True})
        self.assertEqual([c[0][0] for c in save.call_args_list], [{app.MOTION: False}, {app.MOTION: True}])

    def test_animation_is_inside_the_page(self):
        page, code = app.page().decode("utf-8"), (app.HERE / "cosmos.js").read_text("utf-8")
        self.assertIn(code, page)
        self.assertNotIn("/*COSMOS*/", page)
        for wrong in ("http:", "https:", "fetch(", "localStorage", "</script"):    # 動畫不連網、不寫硬碟
            self.assertNotIn(wrong, code)
        self.assertIn("cosmos.js", (app.HERE.parent / "pack" / "硬碟監測.spec").read_text("utf-8"))

    def test_page_refreshes_by_itself(self):
        page = (app.HERE / "app.html").read_text("utf-8")
        for need in ("setInterval(due", "document.hidden", 'id="again"', "立即更新"):
            self.assertIn(need, page)
        for wrong in ("原地改寫或系統紀錄，這個版本", "使用中的程式", "輸出量（輔助參考）"):   # 會讓人誤判的舊說法
            self.assertNotIn(wrong, page)

    def test_clear_only_removes_own_records(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d, mock.patch.object(app, "ROOT", Path(d)), \
                mock.patch.object(app.ctl, "running", return_value=True), mock.patch.object(app.ctl, "stop", return_value=False) as stop, \
                mock.patch.object(app.ctl, "start") as start:
            data = Path(d) / "data"
            data.mkdir()
            for n in ("monitor.db", "monitor.db-journal", "error.log", "background.jpg", "別的.txt"):
                (data / n).write_text("x")
            for body in ({}, {"sure": True}):             # 沒確認、監測停不下來：都不能刪
                with self.assertRaises(ValueError):
                    app.clear(body)
            self.assertEqual(len(list(data.iterdir())), 5)
            stop.return_value = True
            app.clear({"sure": True})
            self.assertEqual({f.name for f in data.iterdir()}, {"background.jpg", "別的.txt"})
            start.assert_called_once()

    def test_old_and_new_windows_effects(self):
        used = []
        with mock.patch.object(app.glass.u, "SetWindowCompositionAttribute",
                               side_effect=lambda h, a: used.append(ctypes.cast(a._obj.data, ctypes.POINTER(app.glass.ACCENT))[0].state)), \
                mock.patch.object(app.glass, "_personalize", return_value=1):
            for build in (16299, 19045, 26100):
                with mock.patch.object(app.glass, "BUILD", build):
                    app.glass.frost(None, 0)
                    app.glass.frost(None, 0, moving=True)
        self.assertEqual(used, [3, 3, 4, 3, 4, 4])

    def test_background_only_accepts_jpeg(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d, mock.patch.object(app, "PICTURE", Path(d) / "b.jpg"), \
                mock.patch.object(app, "save_config") as save:
            for bad in (b"<html>", b"MZ\x90"):
                with self.assertRaises(ValueError):
                    app.set_back({"kind": "圖片", "picture": base64.b64encode(bad).decode()})
            with self.assertRaises(ValueError):
                app.set_back({"kind": "圖片"})
            save.assert_not_called()
            app.set_back({"kind": "圖片", "picture": base64.b64encode(b"\xff\xd8\xff\xe0").decode()})
            save.assert_called_once()

    def test_falls_back_to_browser(self):
        """沒有 WebView2 的電腦要改用瀏覽器開。"""
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d, mock.patch.object(app, "ROOT", Path(d)), \
                mock.patch.object(app.win, "single_instance", return_value=1), mock.patch.object(app.glass, "dpi_aware"), \
                mock.patch.object(app.glass, "_runtime", side_effect=OSError("沒有 WebView2")), mock.patch.object(app, "browser") as opened, \
                mock.patch.object(app, "serve", return_value=(mock.Mock(), "http://127.0.0.1:1/?x")), \
                mock.patch.dict(app.os.environ, {"SSDMON_TEST": ""}):
            app.main()
        opened.assert_called_once()
        self.assertTrue(opened.call_args.args[0].startswith("http://127.0.0.1:"))

    def test_page_cannot_reach_outside(self):
        with urllib.request.urlopen(self.url, timeout=5) as f:
            self.assertIn("default-src 'none'", f.headers["Content-Security-Policy"])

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
