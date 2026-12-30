"""毛玻璃視窗：沒有標題列、圓角、透出後面的桌面。畫面內容由 Windows 內建的 WebView2（Edge 的核心）顯示。

全部用 ctypes 呼叫系統元件，不需要另外安裝東西。這台電腦不支援時會丟出 OSError，由呼叫的人改用別的方式。
"""
import ctypes
import ctypes.wintypes as w
import os
import sys
import uuid
import winreg
from pathlib import Path

P, HR, LRESULT = ctypes.c_void_p, ctypes.c_long, ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
u, g = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32")
k, ole = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("ole32")
CLIENT = r"{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"   # WebView2 在登錄檔裡的代號


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("proc", WNDPROC), ("cls_extra", ctypes.c_int), ("wnd_extra", ctypes.c_int),
                ("instance", w.HINSTANCE), ("icon", w.HANDLE), ("cursor", w.HANDLE), ("brush", w.HANDLE),
                ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


class ACCENT(ctypes.Structure):
    _fields_ = [("state", ctypes.c_int), ("flags", ctypes.c_int), ("color", w.DWORD), ("animation", ctypes.c_int)]


class ATTRIBUTE(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_int), ("data", P), ("size", ctypes.c_size_t)]


class COLOR(ctypes.Structure):
    _fields_ = [("a", w.BYTE), ("r", w.BYTE), ("g", w.BYTE), ("b", w.BYTE)]


class BLUR(ctypes.Structure):
    _fields_ = [("flags", w.DWORD), ("on", w.BOOL), ("region", w.HANDLE), ("maximized", w.BOOL)]


dwm = ctypes.WinDLL("dwmapi", winmode=0x800)   # 只從系統資料夾載入，避免被放在旁邊的假檔案冒充
BUILD = sys.getwindowsversion().build
for _f, _res, _args in (
        (dwm.DwmEnableBlurBehindWindow, HR, [w.HWND, P]), (dwm.DwmSetWindowAttribute, HR, [w.HWND, w.DWORD, P, w.DWORD]), (g.CreateRectRgn, w.HANDLE, [ctypes.c_int] * 4), (g.DeleteObject, w.BOOL, [w.HANDLE]),
        (u.DefWindowProcW, LRESULT, [w.HWND, w.UINT, w.WPARAM, w.LPARAM]),
        (u.CreateWindowExW, w.HWND, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [w.HWND, w.HANDLE, w.HINSTANCE, P]),
        (u.RegisterClassW, w.ATOM, [ctypes.POINTER(WNDCLASS)]), (u.UnregisterClassW, w.BOOL, [w.LPCWSTR, w.HINSTANCE]),
        (u.LoadImageW, w.HANDLE, [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]),
        (u.LoadCursorW, w.HANDLE, [w.HINSTANCE, P]), (u.SendMessageW, LRESULT, [w.HWND, w.UINT, w.WPARAM, w.LPARAM]),
        (u.PostMessageW, w.BOOL, [w.HWND, w.UINT, w.WPARAM, w.LPARAM]), (u.DestroyWindow, w.BOOL, [w.HWND]),
        (u.ShowWindow, w.BOOL, [w.HWND, ctypes.c_int]), (u.IsZoomed, w.BOOL, [w.HWND]), (u.SetForegroundWindow, w.BOOL, [w.HWND]),
        (u.GetClientRect, w.BOOL, [w.HWND, P]), (u.GetWindowRect, w.BOOL, [w.HWND, P]), (u.SetWindowRgn, ctypes.c_int, [w.HWND, w.HANDLE, w.BOOL]),
        (u.SetWindowPos, w.BOOL, [w.HWND, w.HWND] + [ctypes.c_int] * 4 + [w.UINT]), (u.MonitorFromWindow, w.HANDLE, [w.HWND, w.DWORD]),
        (u.MonitorFromPoint, w.HANDLE, [w.POINT, w.DWORD]), (u.GetMonitorInfoW, w.BOOL, [w.HANDLE, P]), (u.FillRect, ctypes.c_int, [w.HDC, P, w.HANDLE]),
        (u.GetMessageW, ctypes.c_int, [P, w.HWND, w.UINT, w.UINT]), (u.TranslateMessage, w.BOOL, [P]), (u.DispatchMessageW, LRESULT, [P]),
        (u.SetTimer, P, [w.HWND, ctypes.c_size_t, w.UINT, P]), (u.KillTimer, w.BOOL, [w.HWND, ctypes.c_size_t]),
        (u.BeginPaint, w.HDC, [w.HWND, P]), (u.EndPaint, w.BOOL, [w.HWND, P]), (u.InvalidateRect, w.BOOL, [w.HWND, P, w.BOOL]),
        (u.UpdateWindow, w.BOOL, [w.HWND]), (u.GetDCEx, w.HDC, [w.HWND, w.HANDLE, w.DWORD]), (u.ReleaseDC, ctypes.c_int, [w.HWND, w.HDC]), (u.GetForegroundWindow, w.HWND, []),
        (u.SetWindowCompositionAttribute, w.BOOL, [w.HWND, P]), (u.FindWindowW, w.HWND, [w.LPCWSTR, w.LPCWSTR]), (u.GetCursorPos, w.BOOL, [P]),
        (g.CreateRoundRectRgn, w.HANDLE, [ctypes.c_int] * 6), (g.GetStockObject, w.HANDLE, [ctypes.c_int]),
        (k.GetModuleHandleW, w.HINSTANCE, [w.LPCWSTR]), (k.GetProcAddress, P, [w.HMODULE, ctypes.c_char_p]), (ole.CoTaskMemFree, None, [P])):
    _f.restype, _f.argtypes = _res, _args


# ---- 共用的小工具 ----
def dpi_aware():
    """螢幕放大時維持清晰。要在開任何視窗之前呼叫。"""
    try:
        u.SetProcessDpiAwarenessContext(P(-4))
    except AttributeError:
        pass


def _personalize(name, default):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return default


def dark():
    return not _personalize("AppsUseLightTheme", 1)


def frost(hwnd, tint, moving=False):
    """讓視窗透出後面的東西並模糊。tint 是 0xAABBGGRR。使用者關掉 Windows 透明效果時改成不透明。"""
    # Windows 10 1803 以前沒有毛玻璃，用一般模糊；Windows 10 拖動時也用一般模糊，才不會延遲
    state = 1 if not _personalize("EnableTransparency", 1) else 3 if BUILD < 17134 or moving and BUILD < 22000 else 4
    a = ACCENT(state, 2, tint | 0xFF000000 if state == 1 else tint, 0)
    return bool(u.SetWindowCompositionAttribute(hwnd, ctypes.byref(ATTRIBUTE(19, ctypes.cast(ctypes.byref(a), P), ctypes.sizeof(a)))))


def see_through(hwnd, on):
    """on：視窗照畫面自己的透明度顯示，圓角由畫面畫，邊緣才平滑（不透出模糊的桌面）。"""
    if on:
        a = ACCENT(0, 0, 0, 0)
        u.SetWindowCompositionAttribute(hwnd, ctypes.byref(ATTRIBUTE(19, ctypes.cast(ctypes.byref(a), P), ctypes.sizeof(a))))
    region = g.CreateRectRgn(0, 0, -1, -1)
    dwm.DwmEnableBlurBehindWindow(hwnd, ctypes.byref(BLUR(3, on, region, False)))
    g.DeleteObject(region)


def plain_edge(hwnd):
    """Windows 11 會自己加圓角和框線，關掉才不會跟我們的重疊。Windows 10 沒有這個功能，會直接略過。"""
    for key, value in ((33, 1), (34, 0xFFFFFFFE)):
        dwm.DwmSetWindowAttribute(hwnd, key, ctypes.byref(w.DWORD(value)), 4)


def round_corners(hwnd, radius):
    """把視窗裁成圓角。裁切邊是鋸齒狀，所以往內縮 1 點，由 popup.Ring 畫的亮邊蓋住。"""
    r = w.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    u.SetWindowRgn(hwnd, g.CreateRoundRectRgn(1, 1, r.right - r.left, r.bottom - r.top, 2 * radius - 2, 2 * radius - 2) if radius else None, True)


def work_area(monitor):
    m = MONITORINFO(size=ctypes.sizeof(MONITORINFO))
    u.GetMonitorInfoW(monitor, ctypes.byref(m))
    return m.work


# ---- 呼叫 WebView2 ----
def _call(obj, index, *args, types=()):
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(P))).contents
    hr = ctypes.WINFUNCTYPE(HR, P, *types)(table[index])(obj, *args)
    if hr < 0:
        raise OSError(f"WebView2 沒有回應（{hr & 0xFFFFFFFF:08X}）")


def _get(obj, index):
    out = P()
    _call(obj, index, ctypes.byref(out), types=(P,))
    return out


def _query(obj, iid):
    out = P()
    _call(obj, 0, uuid.UUID(iid).bytes_le, ctypes.byref(out), types=(ctypes.c_char_p, P))
    return out


class _Handler:
    """給 WebView2 回呼用的物件。"""

    def __init__(self, iid, fn):
        mine = (uuid.UUID(iid).bytes_le, uuid.UUID("00000000-0000-0000-c000-000000000046").bytes_le)

        def query(this, riid, out):
            ok = ctypes.string_at(riid, 16) in mine
            ctypes.cast(out, ctypes.POINTER(P))[0] = this if ok else None
            return 0 if ok else -2147467262

        def invoke(this, a, b):
            fn(a, b)
            return 0
        self.refs = (ctypes.WINFUNCTYPE(HR, P, P, P)(query), ctypes.WINFUNCTYPE(w.ULONG, P)(lambda this: 1),
                     ctypes.WINFUNCTYPE(w.ULONG, P)(lambda this: 1), ctypes.WINFUNCTYPE(HR, P, P, P)(invoke))
        self.table = (P * 4)(*[ctypes.cast(f, P) for f in self.refs])
        self.obj = P(ctypes.addressof(self.table))
        self.ptr = ctypes.byref(self.obj)


def _runtime():
    """WebView2 核心元件的位置。"""
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\ClientState"),
                       (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\EdgeUpdate\ClientState")):
        try:
            with winreg.OpenKey(root, path + "\\" + CLIENT) as key:
                dll = Path(winreg.QueryValueEx(key, "EBWebView")[0]) / r"EBWebView\x64\EmbeddedBrowserWebView.dll"
        except OSError:
            continue
        if dll.is_file():
            return str(dll)
    raise OSError("這台電腦沒有 WebView2")


class Window:
    """一個毛玻璃視窗，顯示一個網頁。run() 會等到視窗關閉。"""
    CLASS, RADIUS, MIN = "ssdmon-glass", 18, (720, 480)
    # 網頁送來的字 → 相當於按住視窗的哪個邊
    EDGES = dict(drag=2, left=10, right=11, top=12, topleft=13, topright=14, bottom=15, bottomleft=16, bottomright=17)

    def __init__(self, title, size, url, profile, icon, wait="開啟中…"):
        self.wait = wait
        self.url, self.profile, self.error, self.web, self.control, self.keep = url, str(profile), None, None, None, []
        self.moving = self.shown = self.solid = False   # solid：網頁有自己的背景，不需要透出桌面
        self.ring, self.closed = None, False            # closed：使用者自己關的，不是打不開
        dll = ctypes.WinDLL(_runtime())
        self.create = ctypes.WINFUNCTYPE(HR, w.BOOL, ctypes.c_int, w.LPCWSTR, P, P)(("CreateWebViewEnvironmentWithOptionsInternal", dll))
        if ole.CoInitializeEx(None, 2) < 0:
            raise OSError("COM")
        inst = k.GetModuleHandleW(None)
        self.proc = WNDPROC(self._message)
        self.icons = [u.LoadImageW(None, str(icon), 1, s, s, 0x10) for s in (u.GetSystemMetrics(11), u.GetSystemMetrics(49))]
        u.RegisterClassW(ctypes.byref(WNDCLASS(proc=self.proc, instance=inst, name=self.CLASS, icon=self.icons[0], cursor=u.LoadCursorW(None, P(32512)))))
        area = work_area(u.MonitorFromPoint(w.POINT(0, 0), 1))
        self.scale = u.GetDpiForSystem() / 96
        ww, hh = (min(int(s * self.scale), m) for s, m in zip(size, (area.right - area.left, area.bottom - area.top)))
        # 保留一般視窗的樣式，縮放、最小化動畫、貼齊螢幕邊緣才會正常；標題列在 WM_NCCALCSIZE 拿掉
        self.hwnd = u.CreateWindowExW(0, self.CLASS, title, 0x02CF0000, area.left + (area.right - area.left - ww) // 2,
                                      area.top + (area.bottom - area.top - hh) // 2, ww, hh, None, None, inst, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        for i, icon in enumerate(self.icons):
            u.SendMessageW(self.hwnd, 0x80, 1 - i, icon)
        plain_edge(self.hwnd)
        self._frost()
        u.ShowWindow(self.hwnd, 1)
        u.SetForegroundWindow(self.hwnd)
        u.UpdateWindow(self.hwnd)
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
            "--disable-background-networking --disable-component-update --disable-sync --disable-breakpad --disk-cache-size=1000000")
        try:
            self._handle("4E8A3389-C9D8-4BD2-B6B5-124FEE6CC14D", self._environment,
                         lambda h: self._check(self.create(True, 0, self.profile, None, h)))
        except OSError as e:                             # 視窗已經出現了，由 run() 收掉並回報
            self.error = e
            u.PostMessageW(self.hwnd, 0x10, 0, 0)

    # ---- 建立 ----
    @staticmethod
    def _check(hr):
        if hr < 0:
            raise OSError(f"WebView2 打不開（{hr & 0xFFFFFFFF:08X}）")

    def _handle(self, iid, fn, use):
        def safe(a, b):
            try:
                fn(a, b)
            except Exception as e:  # noqa: BLE001 - 不能讓錯誤跑進系統元件，記下來後收掉視窗
                self.error = e
                u.PostMessageW(self.hwnd, 0x10, 0, 0)
        h = _Handler(iid, safe)
        self.keep.append(h)
        use(h.ptr)

    def _environment(self, hr, env):
        self._check(ctypes.c_long(hr or 0).value)
        self.env = P(env)
        _call(self.env, 1)
        self._handle("6C4819F3-C9B7-4260-8127-C9F5BDE7F68C", self._controller, lambda h: _call(self.env, 3, self.hwnd, h, types=(w.HWND, P)))

    def _controller(self, hr, control):
        self._check(ctypes.c_long(hr or 0).value)
        self.control = P(control)
        _call(self.control, 1)
        _call(_query(self.control, "C979903E-D4CA-4228-92EB-47EE3FA96EAB"), 27, COLOR(0, 0, 0, 0), types=(COLOR,))  # 網頁背景透明
        self.web = _get(self.control, 25)
        settings, token = _get(self.web, 3), ctypes.c_longlong()
        for index in (10, 12, 14, 18):  # 關掉狀態列、開發工具、右鍵選單、縮放
            _call(settings, index, 0, types=(w.BOOL,))
        self._handle("57213F19-00E6-49FA-8E07-898EA01ECBD2", self._from_page, lambda h: _call(self.web, 34, h, ctypes.byref(token), types=(P, P)))
        self._handle("79E0AEA4-990B-42D9-AA1D-0FCC2E5BC7F1", lambda a, b: u.PostMessageW(self.hwnd, 0x10, 0, 0),
                     lambda h: _call(self.web, 25, h, ctypes.byref(token), types=(P, P)))
        self._handle("D33A35BF-1C49-4F98-93AB-006E0533FE1C", lambda a, b: self._show(),
                     lambda h: _call(self.web, 15, h, ctypes.byref(token), types=(P, P)))
        self._fit()
        _call(self.control, 4, 1, types=(w.BOOL,))
        _call(self.web, 5, self.url, types=(w.LPCWSTR,))

    def _show(self):
        """內容載入好了，收掉「開啟中…」。"""
        if not self.shown:
            self.shown = True
            dc, r = u.GetDCEx(self.hwnd, None, 2), w.RECT()      # 連網頁後面那一塊也擦乾淨
            u.GetClientRect(self.hwnd, ctypes.byref(r))
            u.FillRect(dc, ctypes.byref(r), g.GetStockObject(4))
            u.ReleaseDC(self.hwnd, dc)
            if u.GetForegroundWindow() == self.hwnd:
                _call(self.control, 12, 0, types=(ctypes.c_int,))

    def _waiting(self, hdc):
        """紀錄放在傳統硬碟時，載入可能要幾秒；先讓使用者知道有在開。"""
        from popup import Canvas
        r, c = w.RECT(), Canvas(self.scale)
        u.GetClientRect(self.hwnd, ctypes.byref(r))
        c.begin(hdc)
        c.text(self.wait, 0, 0, r.right / self.scale, r.bottom / self.scale, 17, 0xFFFFFFFF if dark() else 0xFF14161B, align=1)
        c.end()

    def _from_page(self, _, args):
        """網頁上自己畫的標題列和邊框，請視窗做事。只認得固定幾個字。"""
        text = P()
        _call(P(args), 5, ctypes.byref(text), types=(P,))
        what = ctypes.wstring_at(text)
        ole.CoTaskMemFree(text)
        if what in self.EDGES:
            if what == "drag" or not u.IsZoomed(self.hwnd):
                at = w.POINT()
                u.GetCursorPos(ctypes.byref(at))
                u.ReleaseCapture()
                u.PostMessageW(self.hwnd, 0xA1, self.EDGES[what], (at.y & 0xFFFF) << 16 | at.x & 0xFFFF)
        elif what in ("solid", "frost"):
            self.solid = what == "solid"
            see_through(self.hwnd, self.solid)
            self._frost()
            self._edge()
        elif what == "min":
            u.ShowWindow(self.hwnd, 6)
        elif what == "max":
            u.ShowWindow(self.hwnd, 9 if u.IsZoomed(self.hwnd) else 3)
        elif what == "close":
            u.PostMessageW(self.hwnd, 0x10, 0, 0)

    # ---- 視窗 ----
    def _frost(self):
        if not self.solid:
            frost(self.hwnd, 0xB0302822 if dark() else 0xB8F6F1EC, self.moving)

    def _edge(self):
        """圓角。透出桌面時要裁切視窗，再疊一圈平滑的亮邊；放到最大時不要圓角。"""
        plain = self.solid or bool(u.IsZoomed(self.hwnd))
        round_corners(self.hwnd, 0 if plain else int(self.RADIUS * self.scale))
        if not plain and not self.ring:
            from popup import Ring
            self.ring = Ring(self.hwnd, self.RADIUS)
        if self.ring:
            self.ring.follow(self.scale, not plain)

    def _fit(self):
        if self.control:
            r = w.RECT()
            u.GetClientRect(self.hwnd, ctypes.byref(r))
            _call(self.control, 6, r, types=(w.RECT,))

    def _message(self, hwnd, msg, wp, lp):
        try:
            if msg == 0x83 and wp:                       # 不留標題列；放到最大時不要蓋住工作列
                if u.IsZoomed(hwnd):
                    ctypes.memmove(lp, ctypes.byref(work_area(u.MonitorFromWindow(hwnd, 2))), ctypes.sizeof(w.RECT))
                return 0
            if msg == 0x14:                              # 塗成全透明，毛玻璃才看得到
                r = w.RECT()
                u.GetClientRect(hwnd, ctypes.byref(r))
                u.FillRect(wp, ctypes.byref(r), g.GetStockObject(4))
                return 1
            if msg == 0xF and not self.shown:
                ps = (ctypes.c_byte * 72)()
                self._waiting(u.BeginPaint(hwnd, ps))
                u.EndPaint(hwnd, ps)
                return 0
            if msg == 0x85 or msg == 0x86:               # 系統不要自己畫邊框
                return 1
            if msg == 0x5:
                if self.control:                         # 縮到最小時讓網頁休息，不更新畫面
                    _call(self.control, 4, int(wp != 1), types=(w.BOOL,))
                if wp != 1:
                    self._edge()
                    self._fit()
            elif msg == 0x24:                            # 最小尺寸
                for i, v in enumerate(self.MIN):
                    ctypes.cast(lp, ctypes.POINTER(w.POINT))[3].__setattr__("xy"[i], int(v * self.scale))
                return 0
            elif msg == 0x3:
                if self.ring:
                    self.ring.follow(self.scale, not (self.solid or u.IsZoomed(hwnd)))
                if self.control:
                    _call(self.control, 23)
            elif msg in (0x231, 0x232):                  # 開始、結束拖動
                self.moving = msg == 0x231
                self._frost()
            elif msg == 0x1A:                            # 使用者改了深淺色或透明效果
                self._frost()
            elif msg == 0x2E0:                           # 移到放大比例不同的螢幕
                self.scale = (wp & 0xFFFF) / 96
                r = ctypes.cast(lp, ctypes.POINTER(w.RECT))[0]
                u.SetWindowPos(hwnd, None, r.left, r.top, r.right - r.left, r.bottom - r.top, 0x14)
                return 0
            elif msg == 0x7 and self.control:
                _call(self.control, 12, 0, types=(ctypes.c_int,))
            elif msg == 0x10:
                self.closed = self.closed or not self.error
                control, self.control = self.control, None
                if control:
                    _call(control, 24)
                u.DestroyWindow(hwnd)
                return 0
            elif msg == 0x2:
                u.PostQuitMessage(0)
                return 0
        except OSError as e:
            self.error = self.error or e
        return u.DefWindowProcW(hwnd, msg, wp, lp)

    def run(self):
        msg = w.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))
        if self.error and not self.web and not self.closed:  # 還沒顯示過就失敗
            raise OSError(str(self.error))
