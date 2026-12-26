"""實機測試：真的監看、真的刪檔與搬檔，核對「現在的狀況」對不對。只動 tests\\live_delete 裡自己建的檔。"""
import ctypes
import ctypes.wintypes as w
import os
import shutil
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "app"))
import monitor as mon  # noqa: E402
import win  # noqa: E402

LIVE = HERE / "live_delete"
assert not LIVE.exists(), "上次的測試資料夾還在，請先確認內容"
LIVE.mkdir()
VOL = str(LIVE)[0]
cfg = dict(mon.DEFAULTS, 大檔警報_GB=0.015, 監測磁碟=[VOL])


def recycle(path):
    class Op(ctypes.Structure):
        _fields_ = [("hwnd", w.HWND), ("func", w.UINT), ("src", w.LPCWSTR), ("dst", w.LPCWSTR), ("flags", w.WORD),
                    ("aborted", w.BOOL), ("map", ctypes.c_void_p), ("title", w.LPCWSTR)]
    op = Op(func=3, src=str(path) + "\0", flags=0x0454)  # 丟回收桶、不問、不顯示
    return ctypes.WinDLL("shell32").SHFileOperationW(ctypes.byref(op))


def make():
    m = mon.Monitor(LIVE, cfg)
    for v in m.vols:
        win.watch(v, m.on_files, m.on_overflow, m.on_error)
    return m


def show(m):
    return {Path(p).name: (s, pl, z, g) for p, s, pl, z, g in m.store.db.execute(
        "SELECT path,state,place,size,gone FROM big WHERE path LIKE ?", (str(LIVE) + "%",))}


def finish(m):
    m.urgent()
    m.tick()
    m.flush()
    return show(m)


try:
    m = make()
    time.sleep(1)
    f = LIVE / "f"
    (f / "sub").mkdir(parents=True)
    (LIVE / "to").mkdir()
    for n in ("deleted", "moved", "trash", "here", "replaced", "linked", "off", "sub/folder"):
        with open(f / (n + ".bin"), "wb") as x:
            x.write(os.urandom(20_000_000))
    time.sleep(2)
    first = finish(m)
    print("偵測到", len(first), {v[0] for v in first.values()})
    time.sleep(1)
    t = time.time()
    (f / "deleted.bin").unlink()
    (f / "moved.bin").rename(LIVE / "to" / "moved.bin")
    print("丟回收桶", recycle(f / "trash.bin"))
    (f / "new").write_bytes(b"small")
    os.replace(f / "new", f / "replaced.bin")
    os.link(f / "linked.bin", LIVE / "to" / "second-name.bin")
    (f / "linked.bin").unlink()
    (f / "sub").rename(LIVE / "to" / "sub2")
    time.sleep(8)
    r = finish(m)
    want = dict(deleted="deleted", moved="moved", trash="trash", here="here", replaced="replaced", linked="moved", off="here", folder="moved")
    ok = True
    for n, s in want.items():
        got = r[n + ".bin"]
        good = got[0] == s and (got[3] is None or abs(got[3] - t) < 5)
        ok &= good
        print("通過" if good else "不對", n, got)
    row = [x for x in m.merged_sources() if x[0] == VOL and "live_delete" in x[3]]
    print("寫入／已刪除", [(x[3], x[4], x[8]) for x in row])
    trash = Path(r["trash.bin"][1])
    m.close()
    (f / "off.bin").unlink()
    m = make()
    print("通過" if show(m)["off.bin"][0] == "off" else "不對", "監測關閉時刪除", show(m)["off.bin"])
    if trash.name.startswith("$R") and trash.stat().st_size == 20_000_000:  # 只清掉自己丟進回收桶的那一個
        trash.unlink()
        trash.with_name("$I" + trash.name[2:]).unlink()
        time.sleep(2)
        r = finish(m)
        print("通過" if r["trash.bin"][0] == "deleted" else "不對", "清空回收桶後", r["trash.bin"])
    m.store.close()
    print("全部通過" if ok else "有不對的")
finally:
    shutil.rmtree(LIVE, ignore_errors=True)
