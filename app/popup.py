"""警報通知：右下角的毛玻璃方框。平常不存在，有警報時才開，按了就結束。內容由標準輸入的 JSON 提供。

直接用 Windows 的繪圖功能（GDI+）畫，不開瀏覽器，所以很省記憶體。不會搶走正在打字的視窗。
"""
import ctypes
import ctypes.wintypes as w
import json
import subprocess
import sys
import time

import glass
import lang
from glass import P, WNDCLASS, WNDPROC, g, k, u
from run import HERE, command

WIDTH, PAD, RADIUS, SHOWN, LINES = 392, 18, 24, 3, 5   # 一次最多列 3 則，每則內文最多 5 行；只有一則時放寬到 10 行，看得到建議
gp = ctypes.WinDLL("gdiplus", winmode=0x800)
F = ctypes.c_float


class RECTF(ctypes.Structure):
    _fields_ = [("x", F), ("y", F), ("w", F), ("h", F)]


class POINTF(ctypes.Structure):
    _fields_ = [("x", F), ("y", F)]


class PAINT(ctypes.Structure):
    _fields_ = [("hdc", w.HDC), ("erase", w.BOOL), ("rect", w.RECT), ("a", w.BOOL), ("b", w.BOOL), ("c", ctypes.c_byte * 32)]


class TRACK(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD), ("hwnd", w.HWND), ("time", w.DWORD)]


for _f, _res, _args in (
        (u.TrackMouseEvent, w.BOOL, [P]), (u.SetCursor, w.HANDLE, [w.HANDLE]),
        (g.CreateCompatibleDC, w.HDC, [w.HDC]), (g.DeleteDC, w.BOOL, [w.HDC]), (g.SelectObject, w.HANDLE, [w.HDC, w.HANDLE]),
        (g.DeleteObject, w.BOOL, [w.HANDLE]), (g.CreateDIBSection, w.HANDLE, [w.HDC, P, w.UINT, P, w.HANDLE, w.DWORD]),
        (u.UpdateLayeredWindow, w.BOOL, [w.HWND, w.HDC, P, P, w.HDC, P, w.DWORD, ctypes.c_char_p, w.DWORD]), (u.IsWindowVisible, w.BOOL, [w.HWND]),
        (g.BitBlt, w.BOOL, [w.HDC] + [ctypes.c_int] * 4 + [w.HDC, ctypes.c_int, ctypes.c_int, w.DWORD])):
    _f.restype, _f.argtypes = _res, _args


class Canvas:
    """GDI+ 的薄包裝：圓角方塊、漸層、文字，都保留透明度。"""

    def __init__(self, scale):
        self.scale, token = scale, ctypes.c_size_t()
        gp.GdiplusStartup(ctypes.byref(token), ctypes.c_char_p(b"\1" + bytes(23)), None)
        self.fonts, self.g = {}, P()
        family = P()
        for name in ("Microsoft JhengHei UI", "Segoe UI"):
            if not gp.GdipCreateFontFamilyFromName(ctypes.c_wchar_p(name), None, ctypes.byref(family)):
                break
        else:
            gp.GdipGetGenericFontFamilySansSerif(ctypes.byref(family))
        self.family = family
        self.formats = []
        for align in (0, 1, 2):
            f = P()
            gp.GdipCreateStringFormat(0x2000, 0, ctypes.byref(f))   # 放不下的整行不畫，不會只露出半行
            gp.GdipSetStringFormatAlign(f, align)
            gp.GdipSetStringFormatTrimming(f, 3)
            gp.GdipSetStringFormatLineAlign(f, 1 if align == 1 else 0)
            self.formats.append(f)

    def begin(self, hdc):
        self.g = P()
        gp.GdipCreateFromHDC(P(hdc), ctypes.byref(self.g))
        gp.GdipSetSmoothingMode(self.g, 4)
        gp.GdipSetTextRenderingHint(self.g, 4)

    def end(self):
        gp.GdipDeleteGraphics(self.g)

    def offscreen(self, hdc, wide, high, draw, use):
        """先畫在有透明度的記憶體上再拿去用，文字和圓角邊緣才不會有黑邊。"""
        info = (ctypes.c_byte * 40).from_buffer_copy(b"".join(v.to_bytes(n, "little", signed=True) for v, n in
                                                              ((40, 4), (wide, 4), (-high, 4), (1, 2), (32, 2), (0, 4), (0, 4), (0, 4), (0, 4), (0, 4), (0, 4))))
        dc, bits, image = g.CreateCompatibleDC(hdc), P(), P()
        bmp = g.CreateDIBSection(hdc, info, 0, ctypes.byref(bits), None, 0)
        old = g.SelectObject(dc, bmp)
        gp.GdipCreateBitmapFromScan0(wide, high, wide * 4, 0xE200B, bits, ctypes.byref(image))
        self.g = P()
        gp.GdipGetImageGraphicsContext(image, ctypes.byref(self.g))
        gp.GdipSetSmoothingMode(self.g, 4)
        gp.GdipSetTextRenderingHint(self.g, 4)
        draw(self)
        self.end()
        gp.GdipDisposeImage(image)
        use(dc)
        g.SelectObject(dc, old)
        g.DeleteObject(bmp)
        g.DeleteDC(dc)

    def font(self, size, bold=False):
        if (size, bold) not in self.fonts:
            f = P()
            gp.GdipCreateFont(self.family, F(size * self.scale), int(bold), 2, ctypes.byref(f))
            self.fonts[size, bold] = f
        return self.fonts[size, bold]

    def measure(self, text, width, size, bold=False):
        s, out = self.scale, RECTF()
        gp.GdipMeasureString(self.g, ctypes.c_wchar_p(text), len(text), self.font(size, bold), ctypes.byref(RECTF(0, 0, width * s, 9999)),
                             self.formats[0], ctypes.byref(out), None, None)
        return out.h / s

    def text(self, text, x, y, width, height, size, color, bold=False, align=0):
        s, brush = self.scale, P()
        gp.GdipCreateSolidFill(ctypes.c_uint32(color), ctypes.byref(brush))
        gp.GdipDrawString(self.g, ctypes.c_wchar_p(text), len(text), self.font(size, bold), ctypes.byref(RECTF(x * s, y * s, width * s, height * s)),
                          self.formats[align], brush)
        gp.GdipDeleteBrush(brush)

    def path(self, x, y, wide, high, r):
        s, p = self.scale, P()
        x, y, wide, high, d = x * s, y * s, wide * s, high * s, 2 * r * s
        gp.GdipCreatePath(0, ctypes.byref(p))
        for ax, ay, start in ((x, y, 180), (x + wide - d, y, 270), (x + wide - d, y + high - d, 0), (x, y + high - d, 90)):
            gp.GdipAddPathArc(p, F(ax), F(ay), F(d), F(d), F(start), F(90))
        gp.GdipClosePathFigure(p)
        return p

    def box(self, x, y, wide, high, r, top, bottom=None, line=None):
        """圓角方塊。top→bottom 是漸層；line 有給就只畫外框。"""
        p, brush, s = self.path(x, y, wide, high, r), P(), self.scale
        a, b = POINTF(x * s, y * s - 1), POINTF((x + (wide if line is None else wide * .35)) * s, (y + high) * s + 1)
        gp.GdipCreateLineBrush(ctypes.byref(a), ctypes.byref(b), ctypes.c_uint32(top), ctypes.c_uint32(top if bottom is None else bottom), 3, ctypes.byref(brush))
        if line:
            pen = P()
            gp.GdipCreatePen2(brush, F(line * s), 2, ctypes.byref(pen))
            gp.GdipDrawPath(self.g, pen, p)
            gp.GdipDeletePen(pen)
        else:
            gp.GdipFillPath(self.g, brush, p)
        gp.GdipDeleteBrush(brush)
        gp.GdipDeletePath(p)


class Ring:
    """疊在毛玻璃視窗上的一圈亮邊，滑鼠會穿過去。裁切出來的圓角是鋸齒狀，用這圈平滑的邊蓋住。"""

    def __init__(self, owner, radius):
        self.owner, self.radius, self.size = owner, radius, None
        # 分層、滑鼠穿透、不進工作列、不搶焦點
        self.hwnd = u.CreateWindowExW(0x080800A0, "Static", "", 0x80000000, 0, 0, 1, 1, owner, None, k.GetModuleHandleW(None), None)

    def follow(self, scale, show=True):
        r = w.RECT()
        u.GetWindowRect(self.owner, ctypes.byref(r))
        size = (r.right - r.left, r.bottom - r.top)
        if show and size != self.size:
            self.size = size
            self._draw(r.left, r.top, *size, scale)
        u.SetWindowPos(self.hwnd, None, r.left, r.top, 0, 0, 0x15 | (0x40 if show and u.IsWindowVisible(self.owner) else 0x80))

    def _draw(self, x, y, wide, high, scale):
        c = Canvas(scale)

        def draw(c):
            c.box(1, 1, wide / scale - 2, high / scale - 2, self.radius - 1, 0xFF8C94A3 if glass.dark() else 0xFFFFFFFF,
                  0xFF4A505C if glass.dark() else 0xFFD5DAE4, line=2)

        def use(dc):
            size, zero, at = w.SIZE(wide, high), w.POINT(0, 0), w.POINT(x, y)
            u.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(at), ctypes.byref(size), dc, ctypes.byref(zero), 0, bytes((0, 0, 255, 1)), 2)
        c.offscreen(None, wide, high, draw, use)


class Popup:
    CLASS = "ssdmon-popup"

    def __init__(self, data):
        glass.dpi_aware()
        from monitor import LANG, load_config        # 只有通知自己的程式用得到，監測程式不用多載一份
        self.en = lang.english(load_config()[LANG])
        self.items = [{k: self.say(v) for k, v in i.items()} for i in data["items"]]
        self.now = time.strftime("%H:%M")
        self.buttons = [[self.say("知道了"), self.close, None]]
        if data.get("report", True):
            self.buttons.append([self.say("打開硬碟監測"), self.report, None])
        self.hot, self.pressed = None, None
        dark = glass.dark()
        self.ink, self.ink2, self.fill, self.hair = (
            (0xFFFFFFFF, 0xFFD3D8E2, 0x24FFFFFF, 0x26FFFFFF) if dark else (0xFF14161B, 0xFF3F4552, 0x66FFFFFF, 0x1E101830))
        self.tint = 0xB0302822 if dark else 0xB4F6F1EC
        self.scale = u.GetDpiForSystem() / 96
        self.c = Canvas(self.scale)
        self.layout()
        inst, self.proc = k.GetModuleHandleW(None), WNDPROC(self._message)
        self.arrow = u.LoadCursorW(None, P(32512))
        u.RegisterClassW(ctypes.byref(WNDCLASS(proc=self.proc, instance=inst, name=self.CLASS, cursor=self.arrow)))
        area = glass.work_area(u.MonitorFromPoint(w.POINT(0, 0), 1))
        self.wide, self.high = int(WIDTH * self.scale), int(self.height * self.scale)
        self.x, self.y = area.right - self.wide - int(16 * self.scale), area.bottom - self.high - int(16 * self.scale)
        title = self.say("硬碟監測") + ": " + "; ".join(i["title"] for i in self.items)
        # 最上層、不進工作列、不搶焦點
        self.hwnd = u.CreateWindowExW(0x08000088, self.CLASS, title[:200], 0x80000000, self.x, self.y, self.wide, self.high, None, None, inst, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        glass.plain_edge(self.hwnd)
        glass.frost(self.hwnd, self.tint)
        glass.round_corners(self.hwnd, int(RADIUS * self.scale))
        self.ring = Ring(self.hwnd, RADIUS)
        move = w.BOOL(True)
        u.SystemParametersInfoW(0x1042, 0, ctypes.byref(move), 0)  # 使用者有沒有關掉動畫
        self.started = time.perf_counter() if move.value else None
        self._slide()
        u.ShowWindow(self.hwnd, 8)
        self.ring.follow(self.scale)
        if self.started:
            u.SetTimer(self.hwnd, 1, 10, None)
        self.left = data.get("seconds", 0)
        if self.left:
            u.SetTimer(self.hwnd, 2, 200, None)

    def say(self, text):
        return lang.tr(text, self.en)

    def layout(self):
        """先量好每一段文字的高度。"""
        dc = g.CreateCompatibleDC(None)
        self.c.begin(dc)
        left, y, self.blocks = PAD + 50, PAD - 2, []
        line, lines = self.c.measure("字", 100, 13), LINES if len(self.items) > 1 else 2 * LINES
        for it in self.items[-SHOWN:]:
            th = min(self.c.measure(it["title"], WIDTH - left - PAD - 46, 15, True), 48)
            bh = min(self.c.measure(it["body"], WIDTH - left - PAD, 13), line + (lines - 1) * 17.6) if it["body"] else 0
            self.blocks.append((it, y, th, y + th + 1, bh))
            y += max(th + 1 + bh, 40) + 14
        self.more = len(self.items) - len(self.blocks)
        self.more_y, y = y - 6, y + (20 if self.more else 0)
        gap, n = 10, len(self.buttons)
        wide = (WIDTH - 2 * PAD - gap * (n - 1)) / n
        for i, b in enumerate(self.buttons):
            b[2] = (PAD + i * (wide + gap), y, wide, 36)
        self.height = y + 36 + PAD - 2
        self.c.end()
        g.DeleteDC(dc)

    # ---- 畫 ----
    def paint(self, hdc):
        self.c.offscreen(hdc, self.wide, self.high, self.draw, lambda dc: g.BitBlt(hdc, 0, 0, self.wide, self.high, dc, 0, 0, 0xCC0020))

    def draw(self, c):
        high, left = self.height, PAD + 50
        c.box(0, 0, WIDTH, high, RADIUS, 0x3AFFFFFF, 0x0AFFFFFF)                       # 上亮下暗的反光
        c.box(PAD, PAD, 38, 38, 10, 0xFF5AB0FF, 0xFF6A4CE2)
        for x, y in ((8.5, 20), (15, 14), (21.5, 17.5), (28, 10)):
            c.box(PAD + x - 1.7, PAD + y - 1, 3.6, 28 - y, 1.7, 0xFFFFFFFF)
        for i, (it, y, th, by, bh) in enumerate(self.blocks):
            if i:
                c.box(left, y - 8, WIDTH - left - PAD, 1, .5, self.hair)
            c.text(it["title"], left, y, WIDTH - left - PAD - 46, th + 2, 15, self.ink, True)
            if not i:
                c.text(self.now, WIDTH - PAD - 60, y + 2, 60, 20, 12, self.ink2, align=2)
            c.text(it["body"], left, by, WIDTH - left - PAD, bh + 2, 13, self.ink2)
        if self.more:
            c.text(self.say(f"還有 {self.more} 則，在「警報」頁可以看到全部"), left, self.more_y, WIDTH - left - PAD, 20, 12, self.ink2)
        for i, (name, _, (x, y, wide, high)) in enumerate(self.buttons):
            main = i == len(self.buttons) - 1 and i
            top = (0xFF3D8DF2 if self.hot != i else 0xFF559DF6) if main else self.fill + (0x18000000 if self.hot == i else 0)
            c.box(x, y, wide, high, 12, top)
            c.text(name, x, y, wide, high + 1, 13.5, 0xFFFFFFFF if main else self.ink, True, align=1)

    # ---- 動作 ----
    def close(self):
        u.DestroyWindow(self.hwnd)

    def report(self):
        subprocess.Popen(command("app"), creationflags=0x08000000, cwd=HERE)
        self.close()

    def _at(self, lp):
        x, y = ctypes.c_short(lp & 0xFFFF).value / self.scale, ctypes.c_short(lp >> 16 & 0xFFFF).value / self.scale
        return next((i for i, (_, _, (bx, by, bw, bh)) in enumerate(self.buttons) if bx <= x < bx + bw and by <= y < by + bh), None)

    def _slide(self):
        """從右邊滑進來，0.35 秒。"""
        t = min(1, (time.perf_counter() - self.started) / .35) if self.started else 1
        off = int((self.wide + 20) * (1 - t) ** 3)
        u.SetWindowPos(self.hwnd, None, self.x + off, self.y, 0, 0, 0x15)
        self.ring.follow(self.scale)
        if t >= 1:
            u.KillTimer(self.hwnd, 1)

    def _message(self, hwnd, msg, wp, lp):
        if msg == 0xF:
            ps = PAINT()
            self.paint(u.BeginPaint(hwnd, ctypes.byref(ps)))
            u.EndPaint(hwnd, ctypes.byref(ps))
            return 0
        if msg == 0x14:
            return 1
        if msg == 0x200 or msg == 0x2A3:                    # 滑鼠移動、離開
            hot = self._at(lp) if msg == 0x200 else None
            if msg == 0x200:
                u.TrackMouseEvent(ctypes.byref(TRACK(ctypes.sizeof(TRACK), 2, hwnd, 0)))
            if hot != self.hot:
                self.hot = hot
                u.InvalidateRect(hwnd, None, False)
            return 0
        if msg == 0x201:
            self.pressed = self._at(lp)
            return 0
        if msg == 0x202:
            hit, self.pressed = self._at(lp), self.pressed
            if hit is not None and hit == self.pressed:
                self.buttons[hit][1]()
            return 0
        if msg == 0x113:
            if wp == 1:
                self._slide()
            else:
                # 倒數；滑鼠停在上面，或人離開電腦一陣子時暫停，才不會沒看到
                at, r, last = w.POINT(), w.RECT(), (w.DWORD * 2)(8, 0)
                u.GetCursorPos(ctypes.byref(at))
                u.GetWindowRect(hwnd, ctypes.byref(r))
                u.GetLastInputInfo(ctypes.byref(last))
                away = (k.GetTickCount() - last[1] & 0xFFFFFFFF) > 60000
                if not away and not (r.left <= at.x < r.right and r.top <= at.y < r.bottom):
                    self.left -= .2
                    if self.left <= 0:
                        self.close()
            return 0
        if msg == 0x2:
            u.PostQuitMessage(0)
            return 0
        return u.DefWindowProcW(hwnd, msg, wp, lp)

    def run(self):
        msg = w.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))


def main():
    Popup(json.loads(sys.stdin.buffer.read().decode("utf-8"))).run()


def show(items, **kw):
    """由其他模組呼叫：另開程式顯示，不等待。"""
    p = subprocess.Popen(command("popup"), stdin=subprocess.PIPE, creationflags=0x08000000, cwd=HERE)
    p.stdin.write(json.dumps(dict(items=items, **kw), ensure_ascii=False).encode("utf-8"))
    p.stdin.close()
    return p


if __name__ == "__main__":
    main()
