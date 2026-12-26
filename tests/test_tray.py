"""右下角圖示測試：真的放上圖示、送出點擊訊息、收掉。不會打開視窗，也不會停止監測。"""
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import tray  # noqa: E402


class TrayTest(unittest.TestCase):
    def setUp(self):
        self.got, self.errors, self.hit = [], [], threading.Event()
        self.t = tray.Tray(lambda: self.note("open"), lambda: self.note("stop"), self.errors.append)
        self.assertTrue(self.t.ready.wait(5))

    def tearDown(self):
        self.t.close()
        self.assertFalse(self.t.thread.is_alive())
        self.assertEqual(self.errors, [])

    def note(self, what):
        self.got.append(what)
        self.hit.set()

    def test_shows_and_left_click_opens(self):
        self.assertTrue(self.t.shown)
        tray.u.PostMessageW(self.t.hwnd, tray.CLICK, 1, 0x202)
        self.assertTrue(self.hit.wait(3))
        self.assertEqual(self.got, ["open"])

    def test_menu_choices(self):
        for pick, want in ((tray.STOP, ["stop"]), (0, ["stop"])):  # 0：點旁邊取消，不做事
            self.t._menu = lambda: pick
            tray.u.PostMessageW(self.t.hwnd, tray.CLICK, 1, 0x205)
            time.sleep(0.3)
            self.assertEqual(self.got, want)

    def test_text_update_and_taskbar_restart(self):
        calls, real = [], self.t._notify
        self.t._notify = lambda what: calls.append((what, self.t.text)) or real(what)
        self.t.say("a\nb")
        self.t.say("a\nb")
        time.sleep(0.3)
        self.assertEqual(calls, [(1, "a\nb")])
        self.t._notify = lambda what: False            # 工作列還沒準備好
        tray.u.PostMessageW(self.t.hwnd, self.t.taskbar, 0, 0)
        time.sleep(0.3)
        self.assertFalse(self.t.shown)
        self.t._notify = real
        tray.u.PostMessageW(self.t.hwnd, 0x113, 1, 0)  # 再試一次
        time.sleep(0.3)
        self.assertTrue(self.t.shown)


if __name__ == "__main__":
    unittest.main()
