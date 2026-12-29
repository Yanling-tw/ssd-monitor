"""Windows 系統呼叫（全部只讀，不需要系統管理員權限）。"""
import ctypes
import ctypes.wintypes as w
import mmap
import os
import struct
import threading
import time
import winreg

k = ctypes.WinDLL("kernel32", use_last_error=True)
nt = ctypes.WinDLL("ntdll")
shell = ctypes.WinDLL("shell32")
_P, _D = ctypes.c_void_p, w.DWORD
k.CreateFileW.restype = w.HANDLE
k.CreateFileW.argtypes = [w.LPCWSTR, _D, _D, _P, _D, _D, w.HANDLE]
k.DeviceIoControl.argtypes = [w.HANDLE, _D, _P, _D, _P, _D, ctypes.POINTER(_D), _P]
k.CloseHandle.argtypes = [w.HANDLE]
k.ReadDirectoryChangesExW.argtypes = [w.HANDLE, _P, _D, w.BOOL, _D, ctypes.POINTER(_D), _P, _P, ctypes.c_int]
k.CreateEventW.restype = k.CreateMutexW.restype = w.HANDLE
k.CreateEventW.argtypes = [_P, w.BOOL, w.BOOL, w.LPCWSTR]
k.CreateMutexW.argtypes = [_P, w.BOOL, w.LPCWSTR]
k.SetEvent.argtypes = k.ResetEvent.argtypes = [w.HANDLE]
k.WaitForSingleObject.argtypes = [w.HANDLE, _D]
k.WaitForMultipleObjects.argtypes = [_D, _P, w.BOOL, _D]
k.GetCurrentProcess.restype = w.HANDLE
k.SetPriorityClass.argtypes = [w.HANDLE, _D]
k.GetProcessIoCounters.argtypes = [w.HANDLE, _P]
k.GetTickCount64.restype = ctypes.c_ulonglong
nt.NtQueryInformationFile.argtypes = [w.HANDLE, _P, _P, w.ULONG, ctypes.c_int]
nt.NtQuerySystemInformation.argtypes = [ctypes.c_int, _P, w.ULONG, ctypes.POINTER(w.ULONG)]
k.OpenFileById.restype = w.HANDLE
k.OpenFileById.argtypes = [w.HANDLE, _P, _D, _D, _P, _D]
k.GetFinalPathNameByHandleW.argtypes = [w.HANDLE, w.LPWSTR, _D, _D]
k.GetFileSizeEx.argtypes = [w.HANDLE, ctypes.POINTER(ctypes.c_longlong)]
k.GetDriveTypeW.argtypes = [w.LPCWSTR]
k.GetVolumeInformationW.argtypes = [w.LPCWSTR, _P, _D, _P, _P, _P, w.LPWSTR, _D]
BAD = w.HANDLE(-1).value
EPOCH = 11644473600
PREFIX = "Local\\ssdmon-" + os.environ.get("SSDMON_TEST", "")  # 測試時換名字，才不會動到正在執行的監測


def _open(path, access=0, flags=0):
    h = k.CreateFileW(path, access, 7, None, 3, flags, None)
    if h == BAD:
        raise ctypes.WinError(ctypes.get_last_error())
    return h


def _ioctl(path, code, data, size):
    h = _open(path)
    try:
        buf, n = ctypes.create_string_buffer(size), _D()
        if not k.DeviceIoControl(h, code, data or None, len(data), buf, size, ctypes.byref(n), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return buf.raw[: n.value]
    finally:
        k.CloseHandle(h)


def disk_written(vol):
    """磁碟機代號（例 'C'）自開機以來的實際寫入位元組數。"""
    return struct.unpack_from("<q", _ioctl(f"\\\\.\\{vol}:", 0x70020, b"", 88), 8)[0]


def boot_id():
    """這是第幾次開機。Windows 放在每個程式都看得到的唯讀記憶體，不受調整時鐘影響。"""
    return ctypes.c_uint32.from_address(0x7FFE02C4).value


def drive_number(vol):
    return struct.unpack_from("<I", _ioctl(f"\\\\.\\{vol}:", 0x2D1080, b"", 12), 4)[0]


def volumes():
    """這台電腦可以監測的磁碟，系統槽排第一。略過隨身碟、網路與雲端虛擬磁碟。

    ssd：True／False／None（問不到）。drive：第幾顆實體硬碟；C、D 可能只是同一顆切成兩塊。
    """
    system, out = os.environ.get("SystemDrive", "C:")[0].upper(), []
    for v in map(chr, range(65, 91)):
        fs = ctypes.create_unicode_buffer(32)
        if k.GetDriveTypeW(v + ":\\") != 3 or not k.GetVolumeInformationW(v + ":\\", None, 0, None, None, None, fs, 32):
            continue
        if fs.value not in ("NTFS", "ReFS"):
            continue
        try:
            disk_written(v)
        except OSError:
            continue
        try:
            r = _ioctl(f"\\\\.\\{v}:", 0x2D1400, struct.pack("<III", 7, 0, 0), 12)
            ssd = not r[8] if len(r) >= 9 else None
        except OSError:
            ssd = None
        try:
            drive = drive_number(v)
            model, total = drive_info(drive)
        except OSError:
            drive, model, total = None, "", 0
        out.append(dict(vol=v, ssd=ssd, system=v == system, drive=drive, model=model, size=total))
    return sorted(out, key=lambda d: not d["system"])


def drive_info(drive):
    """實體硬碟的 (型號, 容量)。"""
    path = f"\\\\.\\PhysicalDrive{drive}"
    r = _ioctl(path, 0x2D1400, struct.pack("<III", 0, 0, 0), 1024)
    names = [r[o:].split(b"\0")[0].decode("ascii", "replace").strip() if 0 < o < len(r) else "" for o in struct.unpack_from("<II", r, 12)]
    return " ".join(filter(None, names)), struct.unpack_from("<q", _ioctl(path, 0x700A0, b"", 256), 24)[0]


def pagefile_volume():
    """分頁檔放在哪個磁碟；有好幾個就回傳 None，因為計數器分不出各寫多少。"""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management") as key:
            files = winreg.QueryValueEx(key, "ExistingPageFiles")[0]
    except OSError:
        return None
    return files[0][4].upper() if len(files) == 1 and files[0].startswith("\\??\\") else None


def smart(vol):
    """NVMe 健康資料；不是 NVMe 就回傳 None。"""
    q = struct.pack("<II10I", 50, 0, 3, 2, 2, 0, 40, 512, 0, 0, 0, 0) + bytes(512)
    try:
        r = _ioctl(f"\\\\.\\PhysicalDrive{drive_number(vol)}", 0x2D1400, q, 560)
    except OSError:
        return None
    if len(r) < 560:
        return None
    g = r[48:]
    if not any(g[:200]):
        return None                              # 有回應但全是空的，等於讀不到

    def big(o):
        return int.from_bytes(g[o:o + 16], "little")

    kelvin = int.from_bytes(g[1:3], "little")
    return dict(warning=g[0], temp=kelvin - 273 if kelvin else None, spare=g[3], spare_min=g[4], used=g[5],
                written=big(48) * 512000, read=big(32) * 512000, hours=big(128), errors=big(160))


def boot_time():
    return time.time() - k.GetTickCount64() / 1000


def _sysinfo(cls, size):
    buf, n = ctypes.create_string_buffer(size), w.ULONG()
    if nt.NtQuerySystemInformation(cls, buf, size, ctypes.byref(n)):
        raise OSError("NtQuerySystemInformation")
    return buf


def pagefile_pages():
    """自開機以來寫進分頁檔的頁數（32 位元，會繞回）。每頁 4096 位元組。"""
    return struct.unpack_from("<I", _sysinfo(2, 1024), 96)[0]


def processes():
    """{(pid, 建立時間): (程式名, 累計 IO 輸出量, 記憶體)}。輸出量包含網路與程式間傳送。"""
    size = 1 << 20
    while True:
        try:
            b = _sysinfo(5, size)
            break
        except OSError:
            size *= 2
            if size > 1 << 25:
                raise
    out, o = {}, 0
    while True:
        nxt = struct.unpack_from("<I", b, o)[0]
        ln, ptr = struct.unpack_from("<H6xQ", b, o + 56)
        pid = struct.unpack_from("<Q", b, o + 80)[0]
        out[pid, struct.unpack_from("<q", b, o + 32)[0]] = (
            ctypes.wstring_at(ptr, ln // 2) if ptr else "Idle",
            struct.unpack_from("<Q", b, o + 240)[0], struct.unpack_from("<Q", b, o + 144)[0])
        if not nxt:
            return out
        o += nxt


def pids_using(path):
    """現在正開著這個檔的程式 pid。只要求讀屬性，立刻關閉，不影響別的程式。"""
    try:
        h = _open(path, 0x80)
    except OSError:
        return []
    try:
        buf, io = ctypes.create_string_buffer(8192), ctypes.create_string_buffer(16)
        if nt.NtQueryInformationFile(h, io, buf, 8192, 47):
            return []
        n = min(struct.unpack_from("<I", buf)[0], 1000)
        return list(struct.unpack_from(f"<{n}Q", buf, 8))
    finally:
        k.CloseHandle(h)


def find_file(vol, fid):
    """用檔案代號找檔案現在在哪（只要求讀屬性）。回傳 (路徑, 大小)；已不存在 False；問不到 None。"""
    try:
        root = _open(vol + ":\\", 0x80, 0x02000000)
    except OSError:
        return None
    try:
        h = k.OpenFileById(root, struct.pack("<IIq8x", 24, 0, fid), 0x80, 7, None, 0x02000000)
        if h == BAD:
            return False if ctypes.get_last_error() in (2, 87, 303) else None
        try:
            buf, size = ctypes.create_unicode_buffer(33000), ctypes.c_longlong()
            if not k.GetFinalPathNameByHandleW(h, buf, 33000, 0) or not k.GetFileSizeEx(h, ctypes.byref(size)):
                return None
            return buf.value.removeprefix("\\\\?\\"), size.value
        finally:
            k.CloseHandle(h)
    finally:
        k.CloseHandle(root)


def file_id(path):
    try:
        return os.stat(path).st_ino
    except OSError:
        return None


def still_there(vol, fid):
    return bool(find_file(vol, fid))


def locate(vol, fid, path):
    """大檔現在的狀況 → (狀態, 現在的位置, 大小)。here 還在、trash 回收桶、moved 移走、replaced 換成新檔、deleted 已刪除。"""
    try:
        st = os.stat(path)
        if not fid or st.st_ino == fid:
            return "here", path, st.st_size
        other = "replaced"
    except (FileNotFoundError, NotADirectoryError):
        other = "deleted"
    except OSError:
        return None
    got = find_file(vol, fid) if fid else False
    if got:
        return ("trash" if "\\$recycle.bin\\" in got[0].lower() else "moved"), got[0], got[1]
    return other, "", None


def self_written():
    """本工具自己這次啟動以來的寫入位元組數。"""
    b = ctypes.create_string_buffer(48)
    k.GetProcessIoCounters(k.GetCurrentProcess(), b)
    return struct.unpack_from("<Q", b, 32)[0]


def busy():
    """使用者正在全螢幕（遊戲、影片、簡報）或鎖定螢幕，不適合跳通知。"""
    state = ctypes.c_int()
    return not shell.SHQueryUserNotificationState(ctypes.byref(state)) and state.value in (1, 2, 3, 4)


def low_priority():
    k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)


RETRY = (5, 15, 60)                              # 監看中斷後幾秒再試；最後一個一直重複


def watch(vol, handler, on_overflow, on_error, on_back=lambda vol: None, sleep=time.sleep):
    """開一條執行緒接收整個磁碟機的檔案變動通知；平常完全不耗處理器。中斷時自己重試，直到恢復。"""
    def run():
        size, tries = 1 << 20, 0
        buf, n = ctypes.create_string_buffer(size), _D()
        while True:
            h = None
            try:
                h = _open(vol + ":\\", 1, 0x02000000)
                if tries:
                    on_back(vol)
                while True:
                    if not k.ReadDirectoryChangesExW(h, buf, size, True, 0x19, ctypes.byref(n), None, None, 2):
                        code = ctypes.get_last_error()
                        if code != 1022:         # 1022：變動太多，系統來不及記，跟下面一樣是漏接
                            raise ctypes.WinError(code)
                        n.value = 0
                    if not n.value:
                        on_overflow(vol)
                        continue
                    handler(vol, parse(ctypes.string_at(buf, n.value)))
                    tries = 0
            except Exception as e:  # noqa: BLE001 - 不管什麼原因停掉，都要記下來並重試
                on_error(vol, e)
            finally:
                if h:
                    k.CloseHandle(h)
            sleep(RETRY[min(tries, len(RETRY) - 1)])
            tries += 1

    t = threading.Thread(target=run, daemon=True, name="watch-" + vol)
    t.start()
    return t


_REC = struct.Struct("<IIq24xqqI4xq8xI")


def parse(d):
    """拆解 FILE_NOTIFY_EXTENDED_INFORMATION，只取檔案（略過資料夾）。"""
    out, o = [], 0
    while True:
        nxt, act, created, alloc, size, attr, fid, ln = _REC.unpack_from(d, o)
        if not attr & 0x10:
            if attr & 0xA00:  # 稀疏或壓縮檔：以實際占用量計算
                size = min(size, alloc)
            out.append((act, d[o + 84:o + 84 + ln].decode("utf-16-le", "replace"), size, fid, created / 1e7 - EPOCH))
        if not nxt:
            return out
        o += nxt


class Live:
    """監測程式把最新數字放在記憶體裡給畫面看，不用存檔，所以畫面一直開著也不會多寫硬碟。"""
    SIZE = 4 << 20

    def __init__(self):
        self.m = mmap.mmap(-1, self.SIZE, tagname=PREFIX + "live")

    def put(self, text):
        data = text.encode("utf-8")
        if len(data) > self.SIZE - 8:
            data = b""
        self.m[:8] = struct.pack("<Q", 0)
        self.m[8:8 + len(data)] = data
        self.m[:8] = struct.pack("<Q", len(data))

    def get(self):
        size = struct.unpack("<Q", self.m[:8])[0]
        return self.m[8:8 + size].decode("utf-8") if 0 < size <= self.SIZE - 8 else None

    def close(self):
        self.m.close()


class Event:
    """跨程式的喚醒訊號（不碰硬碟）。"""

    def __init__(self, name):
        self.h = k.CreateEventW(None, False, False, PREFIX + name)

    def set(self):
        k.SetEvent(self.h)

    def reset(self):
        k.ResetEvent(self.h)

    def wait(self, sec):
        return k.WaitForSingleObject(self.h, int(sec * 1000)) == 0


def wait_any(events, sec):
    """回傳被觸發的事件序號；時間到則回傳 None。"""
    r = k.WaitForMultipleObjects(len(events), (w.HANDLE * len(events))(*[e.h for e in events]), False,
                                 max(0, int(sec * 1000)))
    return r if 0 <= r < len(events) else None


def single_instance(name="monitor"):
    """搶到唯一執行權就回傳控制代碼，否則回傳 None。"""
    h = k.CreateMutexW(None, False, PREFIX + name)
    if ctypes.get_last_error() == 183:
        k.CloseHandle(h)
        return None
    return h
