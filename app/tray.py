"""右下角通知區的圖示。平常完全休眠，點了才醒；只用記憶體，不寫硬碟。"""
import ctypes
import ctypes.wintypes as w
import threading

from lang import tr
from run import HERE

ICON = HERE / "icon.ico"
CLASS = "ssdmon-tray"
CLICK, REFRESH = 0x8001, 0x8002          # 自訂訊息：圖示被點、文字要更新
OPEN, STOP = 1, 2                        # 選單項目
RETRY_MS = 5000

_P = ctypes.c_void_p
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("proc", WNDPROC), ("cls_extra", ctypes.c_int), ("wnd_extra", ctypes.c_int),
                ("instance", w.HINSTANCE), ("icon", w.HANDLE), ("cursor", w.HANDLE), ("brush", w.HANDLE),
                ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class NOTIFYICON(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("hwnd", w.HWND), ("id", w.UINT), ("flags", w.UINT), ("message", w.UINT),
                ("icon", w.HANDLE), ("tip", w.WCHAR * 128), ("state", w.DWORD), ("state_mask", w.DWORD),
                ("info", w.WCHAR * 256), ("version", w.UINT), ("title", w.WCHAR * 64), ("info_flags", w.DWORD),
                ("guid", ctypes.c_byte * 16), ("balloon", w.HANDLE)]


u = ctypes.WinDLL("user32", use_last_error=True)
shell = ctypes.WinDLL("shell32", use_last_error=True)
_k = ctypes.WinDLL("kernel32", use_last_error=True)
_k.GetModuleHandleW.restype = w.HINSTANCE
_k.GetModuleHandleW.argtypes = [w.LPCWSTR]
shell.Shell_NotifyIconW.argtypes = [w.DWORD, ctypes.POINTER(NOTIFYICON)]
u.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASS)]
u.CreateWindowExW.restype = w.HWND
u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [w.HWND, w.HANDLE, w.HINSTANCE, _P]
u.DefWindowProcW.restype = LRESULT
u.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
u.UnregisterClassW.argtypes = [w.LPCWSTR, w.HINSTANCE]
u.DestroyWindow.argtypes = [w.HWND]
u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
u.GetMessageW.argtypes = [_P, w.HWND, w.UINT, w.UINT]
u.TranslateMessage.argtypes = u.DispatchMessageW.argtypes = [_P]
u.RegisterWindowMessageW.argtypes = [w.LPCWSTR]
u.LoadImageW.restype = w.HANDLE
u.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
u.DestroyIcon.argtypes = [w.HANDLE]
u.SetTimer.argtypes = [w.HWND, ctypes.c_size_t, w.UINT, _P]
u.KillTimer.argtypes = [w.HWND, ctypes.c_size_t]
u.CreatePopupMenu.restype = w.HANDLE
u.AppendMenuW.argtypes = [w.HANDLE, w.UINT, ctypes.c_size_t, w.LPCWSTR]
u.SetMenuDefaultItem.argtypes = [w.HANDLE, w.UINT, w.UINT]
u.TrackPopupMenu.argtypes = [w.HANDLE, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, _P]
u.DestroyMenu.argtypes = [w.HANDLE]
u.SetForegroundWindow.argtypes = [w.HWND]
u.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]


class Tray:
    """圖示放在自己的執行緒。出錯只會沒有圖示，不影響監測。"""

    def __init__(self, on_open, on_stop, on_error=lambda e: None):
        self.on_open, self.on_stop, self.on_error = on_open, on_stop, on_error
        self.text, self.hwnd, self.shown, self.icon = "硬碟監測", None, False, None
        self.en = False                        # 選單用英文
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="tray")
        self.thread.start()

    # ---- 給主程式呼叫 ----
    def say(self, text):
        """滑鼠停在圖示上看到的字。沒變就不動作。"""
        if text != self.text:
            self.text = text
            if self.hwnd:
                u.PostMessageW(self.hwnd, REFRESH, 0, 0)

    def close(self):
        """收掉圖示，避免留下空殼。"""
        self.ready.wait(3)
        if self.hwnd:
            u.PostMessageW(self.hwnd, 0x10, 0, 0)
            self.thread.join(3)

    # ---- 圖示執行緒 ----
    def _run(self):
        try:
            try:
                u.SetThreadDpiAwarenessContext(_P(-4))  # 螢幕放大時圖示和選單不模糊
            except AttributeError:
                pass
            self.taskbar = u.RegisterWindowMessageW("TaskbarCreated")
            self.proc = WNDPROC(self._message)  # 要留著參照，否則會被回收
            inst = _k.GetModuleHandleW(None)
            u.RegisterClassW(ctypes.byref(WNDCLASS(proc=self.proc, instance=inst, name=CLASS)))
            # 隱藏的一般視窗：工作列重新啟動的通知不會送給「純訊息視窗」
            hwnd = u.CreateWindowExW(0, CLASS, "硬碟監測圖示", 0, 0, 0, 0, 0, None, None, inst, None)
            if not hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            side = u.GetSystemMetrics(49)
            self.icon = u.LoadImageW(None, str(ICON), 1, side, side, 0x10)
            if not self.icon:
                raise ctypes.WinError(ctypes.get_last_error())
            self.hwnd = hwnd
            self._add()
            self.ready.set()
            msg = w.MSG()
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                u.TranslateMessage(ctypes.byref(msg))
                u.DispatchMessageW(ctypes.byref(msg))
        except Exception as e:  # noqa: BLE001
            self.on_error(e)
        finally:
            self.hwnd = None
            u.UnregisterClassW(CLASS, _k.GetModuleHandleW(None))
            self.ready.set()

    def _notify(self, what):
        n = NOTIFYICON(size=ctypes.sizeof(NOTIFYICON), hwnd=self.hwnd, id=1, flags=7, message=CLICK,
                       icon=self.icon, tip=self.text[:127])
        return bool(shell.Shell_NotifyIconW(what, ctypes.byref(n)))

    def _add(self):
        """剛開機時工作列可能還沒好：放不上去就每 5 秒再試。"""
        self.shown = self._notify(0) or self._notify(1)
        if self.shown:
            u.KillTimer(self.hwnd, 1)
        else:
            u.SetTimer(self.hwnd, 1, RETRY_MS, None)

    def _message(self, hwnd, msg, wp, lp):
        try:
            if msg == CLICK:
                if lp == 0x202:                    # 左鍵
                    self._do(OPEN)
                elif lp == 0x205:                  # 右鍵
                    self._do(self._menu())
                return 0
            if msg == REFRESH:
                if self.shown:
                    self._notify(1)
                return 0
            if msg == self.taskbar or (msg == 0x113 and wp == 1):  # 工作列重開，或再試一次
                self._add()
                return 0
            if msg == 0x10 and hwnd == self.hwnd:  # 收掉
                self._notify(2)
                u.DestroyWindow(hwnd)
                u.DestroyIcon(self.icon)
                u.PostQuitMessage(0)
                return 0
        except Exception as e:  # noqa: BLE001
            self.on_error(e)
        return u.DefWindowProcW(hwnd, msg, wp, lp)

    def _menu(self):
        m, at = u.CreatePopupMenu(), w.POINT()
        try:
            u.AppendMenuW(m, 0, OPEN, tr("打開硬碟監測", self.en))
            u.SetMenuDefaultItem(m, OPEN, 0)
            u.AppendMenuW(m, 0x800, 0, None)
            for line in self.text.split("\n")[1:]:
                u.AppendMenuW(m, 1, 0, line)
            u.AppendMenuW(m, 0x800, 0, None)
            u.AppendMenuW(m, 0, STOP, tr("停止監測（圖示會消失）", self.en))
            u.GetCursorPos(ctypes.byref(at))
            u.SetForegroundWindow(self.hwnd)       # 不這樣做，點旁邊選單不會收起來
            pick = u.TrackPopupMenu(m, 0x182, at.x, at.y, 0, self.hwnd, None)
            u.PostMessageW(self.hwnd, 0, 0, 0)
            return pick
        finally:
            u.DestroyMenu(m)

    def _do(self, pick):
        if pick == OPEN:
            self.on_open()
        elif pick == STOP:
            self.on_stop()
