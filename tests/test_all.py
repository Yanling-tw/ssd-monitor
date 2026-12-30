"""測試：全部用假資料和小門檻，不碰真實檔案。執行：python -B tests\\test_all.py"""
import json
import sqlite3
import struct
import sys
import tempfile
import threading
import time
import tracemalloc
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import monitor as mon  # noqa: E402
import report  # noqa: E402
import win  # noqa: E402
import ctl  # noqa: E402
from store import Store, day_start, hour_start  # noqa: E402
from tracker import ADDED, MODIFIED, REMOVED, RENAMED_NEW, RENAMED_OLD, Tracker, classify  # noqa: E402

GB, MB = 10**9, 10**6
ABP = "cfhdojbkjhnklbpkdaibdccddilifddb"
BLOB = rf"Users\u\AppData\Local\Google\Chrome\User Data\Default\IndexedDB\chrome-extension_{ABP}_0.indexeddb.blob\1\ae"
T0 = day_start(time.time()) + 10 * 3600


class FakeApi:
    """假的系統：數字由測試控制。"""

    def __init__(self):
        self.disk = {"C": 100 * GB, "D": 500 * GB}
        self.pages = 2**32 - 1000
        self.boot, self.procs, self.using, self.own = T0 - 86400, {(7, 1): ("chrome.exe", 0, 0)}, [], 0
        self.links, self.where, self.full = set(), {}, False
        self.health = dict(warning=0, temp=35, spare=100, spare_min=5, used=6, written=10 * 10**12, read=0, hours=1, errors=0)

    def disk_written(self, v): return self.disk[v]
    def smart(self, v): return dict(self.health)
    def boot_time(self): return self.boot
    def boot_id(self): return int(self.boot)
    def pagefile_pages(self): return self.pages
    def processes(self): return dict(self.procs)
    def pids_using(self, path): return self.using
    def self_written(self): return self.own
    def volumes(self): return [dict(vol="C", ssd=True, system=True), dict(vol="D", ssd=False, system=False)]
    def pagefile_volume(self): return "C"
    def still_there(self, vol, fid): return fid in self.links
    def file_id(self, path): return 77
    def busy(self): return self.full
    def locate(self, vol, fid, path): return self.where.get(path, ("here", path, None))


class Popups(list):
    def __call__(self, items, seconds=0):
        self.append(items)
        return type("P", (), {"poll": lambda s: 0})()

    @property
    def titles(self): return [i["title"] for p in self for i in p]


class TrackerTest(unittest.TestCase):
    def setUp(self): self.t = Tracker(2 * GB)

    def seen(self): return self.t.visible["C"]

    def test_write_then_delete_is_counted(self):
        """寫完就刪、資料夾總大小不變：舊方法會漏掉的情況。"""
        for i in range(10):
            self.t.event("C", ADDED, rf"{BLOB}\{i:x}", 0, i, T0, T0 + i)
            self.t.event("C", MODIFIED, rf"{BLOB}\{i:x}", 12 * MB, i, T0, T0 + i)
            self.t.event("C", REMOVED, rf"{BLOB}\{i:x}", 12 * MB, i, T0, T0 + i)
        self.assertEqual(self.seen(), 120 * MB)
        (vol, src, ext, _), row = next(iter(self.t.hour.items()))
        self.assertEqual((vol, src, ext, row[0]), ("C", "Chrome", ABP, 120 * MB))
        self.assertEqual(self.t.surges(T0 + 60, 1 * MB), [])  # 已刪掉，不算資料夾變大

    def test_hardlink_move_rename_are_not_writes(self):
        self.t.event("C", ADDED, r"a\new.bin", 0, 1, T0, T0)
        self.t.event("C", MODIFIED, r"a\new.bin", 5 * MB, 1, T0, T0)
        self.t.event("C", ADDED, r"b\link.bin", 5 * MB, 1, T0, T0)
        self.t.event("C", RENAMED_OLD, r"a\new.bin", 5 * MB, 1, T0, T0)
        self.t.event("C", RENAMED_NEW, r"a\x.bin", 5 * MB, 1, T0, T0)
        self.t.event("C", ADDED, r"b\old.iso", 3 * GB, 2, T0 - 9e6, T0)
        self.assertEqual(self.seen(), 5 * MB)
        self.assertEqual(self.t.big_found, [])

    def freed(self, t): return sum(r[5] for r in t.hour.values())

    def test_deleted_amount(self):
        """寫完就刪算「已刪除」；移到別的資料夾、還有硬連結的不算，也不重複計寫入。"""
        t = self.t
        for i in (1, 2, 3):
            t.event("C", ADDED, rf"tmp\{i}", 0, i, T0, T0)
            t.event("C", MODIFIED, rf"tmp\{i}", 60 * MB, i, T0, T0)
        t.event("C", REMOVED, r"tmp\1", 60 * MB, 1, T0, T0 + 1)
        t.event("C", REMOVED, r"tmp\2", 60 * MB, 2, T0, T0 + 1)
        t.event("C", ADDED, r"keep\2", 60 * MB, 2, T0, T0 + 1)      # 搬走
        t.event("C", REMOVED, r"tmp\3", 60 * MB, 3, T0, T0 + 1)     # 另一個名字還在
        t.settle(T0 + 2)
        self.assertEqual(self.freed(t), 0)                          # 太快，先不下結論
        t.settle(T0 + 10, lambda vol, fid: fid == 3)
        self.assertEqual((self.freed(t), self.seen(), len(t.gone)), (60 * MB, 180 * MB, 0))
        self.assertEqual(t.surges(T0 + 60, 50 * MB), [(r"C:\keep", 60 * MB)])
        t.event("C", REMOVED, r"keep\2", 60 * MB, 2, T0, T0 + 20)
        t.settle(T0 + 30)
        self.assertEqual(self.freed(t), 120 * MB)

    def test_append_truncate_and_inplace(self):
        self.t.event("C", MODIFIED, r"log.txt", 100 * MB, 1, T0 - 9e6, T0)      # 既有檔第一次看到：只記大小
        self.t.event("C", MODIFIED, r"log.txt", 101 * MB, 1, T0 - 9e6, T0)      # 附加 1 MB
        self.t.event("C", MODIFIED, r"log.txt", 101 * MB, 1, T0 - 9e6, T0)      # 原地改寫：量不明
        self.t.event("C", MODIFIED, r"log.txt", 0, 1, T0 - 9e6, T0)             # 清空
        self.t.event("C", MODIFIED, r"log.txt", 4 * MB, 1, T0 - 9e6, T0)        # 重寫 4 MB
        self.assertEqual(self.seen(), 5 * MB)
        self.assertEqual(sum(r[1] for r in self.t.hour.values()), 2)  # 第一次看到的改寫也算一次

    def test_big_file_new_and_grown(self):
        self.t.event("D", ADDED, r"dl\a.zip", 0, 1, T0, T0)
        self.t.event("D", MODIFIED, r"dl\a.zip", 1 * GB, 1, T0, T0)
        self.assertEqual(self.t.big_found, [])
        self.t.event("D", MODIFIED, r"dl\a.zip", 2 * GB, 1, T0, T0)
        self.t.event("D", MODIFIED, r"dl\a.zip", 3 * GB, 1, T0, T0)
        self.t.event("D", MODIFIED, r"vm.vhdx", 50 * GB, 2, T0 - 9e6, T0)
        self.t.event("D", MODIFIED, r"vm.vhdx", 53 * GB, 2, T0 - 9e6, T0 + 5)
        self.assertEqual([(b["path"], b["new"]) for b in self.t.big_found], [(r"D:\dl\a.zip", True), (r"D:\vm.vhdx", False)])
        self.assertEqual(self.t.surges(T0 + 60, 1 * GB), [])  # 大檔已單獨警報，不重複

    def test_surge_picks_deepest_folder_and_skips(self):
        for i in range(300):
            self.t.event("D", ADDED, rf"proj\build\{i % 3}\f{i}", 0, i, T0, T0)
            self.t.event("D", MODIFIED, rf"proj\build\{i % 3}\f{i}", 10 * MB, i, T0, T0)
        self.assertEqual(self.t.surges(T0 + 60, 2 * GB), [(r"D:\proj\build", 3 * GB)])
        self.assertEqual(self.t.surges(T0 + 60, 2 * GB, [r"D:\proj\build"]), [])
        self.assertEqual(self.t.surges(T0 + 3700, 2 * GB), [])  # 一小時後不再算

    def test_file_kept_open_is_found_early(self):
        """程式一直開著檔慢慢寫：Windows 不通知，要主動問大小。"""
        asked, size = [], [0]
        self.t.probe = lambda p: "chrome.exe"
        def stat(p):
            asked.append(p)
            return size[0]
        self.t.event("D", ADDED, r"dl\big.part", 0, 1, T0, T0)
        self.t.event("D", ADDED, r"dl\lock", 0, 2, T0, T0)
        self.t.check_open(T0 + 5, stat)
        self.assertEqual(asked, [])
        for i in range(1, 6):
            size[0] = i * GB // 2
            self.t.check_open(T0 + 60 * i, lambda p: stat(p) if "big" in p else 0)
        self.assertEqual([(b["size"], b["prog"]) for b in self.t.big_found], [(2 * GB, "chrome.exe")])
        self.assertEqual(self.t.visible["D"], 2 * GB + GB // 2)
        for i in range(6, 20):
            self.t.check_open(T0 + 60 * i, lambda p: size[0] if "big" in p else 0)
        self.assertEqual(len(self.t.young), 0)  # 不再變大就停止追蹤

    def test_memory_cap(self):
        t = Tracker(2 * GB, max_files=100)
        for i in range(1000):
            t.event("C", ADDED, f"x{i}", 1, i, T0, T0)
        self.assertEqual(len(t.files), 100)

    def test_classify(self):
        self.assertEqual(classify("C:\\" + BLOB)[:2], ("Chrome", ABP))
        r = classify(r"C:\Users\u\AppData\Local\Google\Chrome\User Data\Default\IndexedDB\https_secret.example.com_0.indexeddb.blob")
        self.assertNotIn("secret", "".join(map(str, r)))
        self.assertEqual(classify(r"D:\p\vl-target-g407\debug\deps")[0], "編譯產生的檔案")
        for path, want in ((r"C:\Users\u\AppData\Roaming\Antigravity\Cache", "Antigravity"), (r"C:\Users\u\.gemini\antigravity\x", "Antigravity"),
                           (r"C:\Users\u\AppData\Roaming\Claude\x", "Claude"), (r"C:\Users\u\.codex\x", "Codex")):
            self.assertEqual(classify(path)[0], want)
        self.assertNotEqual(classify(r"D:\work\claude\src")[0], "Claude")    # 只是資料夾剛好同名
        rules = r"C:\Users\u\AppData\Local\Google\Chrome\User Data\Default\DNR Extension Rules\ddkjiahejlhfcafbddmgiahcphecmpfh"
        self.assertEqual(classify(rules)[1], "ddkjiahejlhfcafbddmgiahcphecmpfh")
        self.assertEqual(classify("C:")[0], "C 槽最外層的檔案")

    def test_parse_record(self):
        name = "a\\b.txt".encode("utf-16-le")
        rec = struct.pack("<IIqqqqqqIIqqI", 0, 3, int((T0 + win.EPOCH) * 1e7), 0, 0, 0, 4096, 1234, 0x20, 0, 99, 0, len(name)) + name
        act, path, size, fid, created = win.parse(rec)[0]
        self.assertEqual((act, path, size, fid), (3, "a\\b.txt", 1234, 99))
        self.assertAlmostEqual(created, T0, delta=1)


class MonitorTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.root, self.api, self.pop, self.t = Path(self.dir.name), FakeApi(), Popups(), T0
        self.m = self.make()

    def tearDown(self):
        self.m.store.close()
        self.dir.cleanup()

    def make(self): return mon.Monitor(self.root, dict(mon.DEFAULTS), self.api, self.pop, lambda: self.t)

    def step(self, c=0, d=0, minutes=1):
        for _ in range(minutes):
            self.t += 60
            self.api.disk["C"] += c
            self.api.disk["D"] += d
            self.m.tick()

    def files(self, *ev): self.m.on_files("C", ev)

    def test_hour_and_day_alert(self):
        self.step(c=100 * MB, minutes=60)
        self.assertEqual(self.pop.titles, [])
        self.step(c=1 * GB, minutes=15)
        self.assertEqual(len([t for t in self.pop.titles if "最近一小時" in t]), 1)
        self.step(c=1 * GB, minutes=45)
        self.assertEqual(len([t for t in self.pop.titles if "今天已寫入" in t]), 1)
        self.step(c=1 * GB, minutes=30)
        self.assertEqual(len([t for t in self.pop.titles if "今天已寫入" in t]), 1)  # 一天只提醒一次

    def test_day_total_adds_up_across_hours(self):
        self.step(c=10 * MB, minutes=200)
        self.assertEqual(self.m.today_c(self.t), 2000 * MB)
        self.m.flush()
        self.assertEqual(sum(self.m.store.total("C", day_start(T0), day_start(T0) + 86400)), 2000 * MB)

    def test_big_alert_names_program(self):
        self.api.using = [7]
        self.files((ADDED, r"dl\m.bin", 0, 1, T0), (MODIFIED, r"dl\m.bin", 3 * GB, 1, T0))
        self.m.urgent()
        self.assertIn("C 槽出現新的大檔", self.pop.titles[0])
        self.assertIn("chrome.exe", self.pop[0][0]["body"])
        self.m.flush()
        self.assertEqual(self.m.store.db.execute("SELECT path,prog FROM big").fetchall(), [(r"C:\dl\m.bin", "chrome.exe")])

    def big(self, fid=1, name="m.bin"):
        self.files((ADDED, rf"dl\{name}", 0, fid, T0), (MODIFIED, rf"dl\{name}", 3 * GB, fid, T0))
        self.m.urgent()
        return rf"C:\dl\{name}"

    def rows(self): return self.m.store.db.execute("SELECT state,place,size,gone FROM big").fetchall()

    def test_big_file_fate(self):
        p = self.big()
        self.api.where[p] = ("trash", r"C:\$Recycle.Bin\S-1\$R1.bin", 4 * GB)
        self.step()
        self.m.flush()
        self.assertEqual(self.rows(), [("trash", r"C:\$Recycle.Bin\S-1\$R1.bin", 4 * GB, None)])
        self.api.where[p] = ("deleted", "", None)
        self.files((REMOVED, r"$Recycle.Bin\S-1\$R1.bin", 5 * GB, 1, T0))
        when = int(self.t)
        self.step(minutes=3)
        self.m.flush()
        self.assertEqual(self.rows(), [("deleted", "", 5 * GB, when)])
        self.assertEqual((self.m.bigs, self.m.track.watched), ({}, set()))
        b = report.collect(self.root, True, self.t)["big"][0]
        self.assertEqual((b["state"], b["freed"]), ("deleted", 5 * GB))
        self.big(fid=2)                                             # 同名新檔：重新算「還在」
        self.api.where.clear()
        self.m.flush()
        self.assertEqual(self.rows()[0][0::3], ("here", None))

    def test_big_file_gone_while_off(self):
        for reboot, want in ((False, "off"), (True, "reboot")):
            p = self.big(fid=5 + reboot, name=f"{want}.bin")
            self.m.close()
            self.t += 7200
            if reboot:
                self.api.boot, self.api.disk["C"] = self.t - 600, 0
            self.api.where[p] = ("deleted", "", None)
            self.m = self.make()
            self.assertEqual(self.m.store.db.execute("SELECT state,gone FROM big WHERE path=?", (p,)).fetchone(), (want, int(self.t)))

    def test_old_database_is_upgraded(self):
        self.m.close()
        f = self.root / "data" / "monitor.db"
        f.unlink()
        db = sqlite3.connect(f)
        db.execute("CREATE TABLE src(ts INT, vol TEXT, n INT, name TEXT, ext TEXT, folder TEXT, bytes INT, rewrites INT, top TEXT, prog TEXT, PRIMARY KEY(ts,vol,n)) WITHOUT ROWID")
        db.execute("CREATE TABLE big(path TEXT PRIMARY KEY, vol TEXT, size INT, created INT, prog TEXT, seen INT)")
        db.execute("INSERT INTO big VALUES('D:\\old.iso','D',?,1,'',?)", (3 * GB, int(T0)))
        db.commit()
        db.close()
        self.m = self.make()
        self.m.flush()
        self.assertEqual(self.m.store.db.execute("SELECT size,fid,state FROM big").fetchone(), (3 * GB, 77, "here"))

    def test_disks(self):
        self.m.store.close()
        only_c = dict(mon.DEFAULTS, 監測磁碟=["D"])                   # 系統槽一定會在
        m = mon.Monitor(self.root, only_c, self.api, self.pop, lambda: self.t)
        self.assertEqual(m.vols, ["C", "D"])
        m.store.close()
        self.api.volumes = lambda: [dict(vol="C", ssd=False, system=True)]
        self.api.pagefile_volume = lambda: None
        self.m = self.make()
        self.api.pages += 1000
        self.step(c=70 * GB)
        self.assertEqual(self.m.vols, ["C"])
        self.assertNotIn(mon.PAGEFILE, [k[1] for k in self.m.track.hour])
        self.assertTrue(all("系統碟" in x for x in self.pop.titles) and self.pop)
        self.m.flush()
        self.assertEqual(list(report.collect(self.root, True, self.t)["charts"]), ["C"])

    def test_surge_alert_once_a_day(self):
        self.files(*[e for i in range(250) for e in ((ADDED, rf"tmp\{i}", 0, i, T0), (MODIFIED, rf"tmp\{i}", 10 * MB, i, T0))])
        self.step(minutes=3)
        self.assertEqual(len([t for t in self.pop.titles if "資料夾一小時內變大" in t]), 1)

    def test_restart_same_boot_fills_gap(self):
        self.step(c=10 * MB, minutes=5)
        self.m.close()
        self.t += 600
        self.api.disk["C"] += 700 * MB
        self.m = self.make()
        self.assertEqual(self.m.today_c(self.t), 750 * MB)
        self.step(c=10 * MB)
        self.m.flush()
        self.assertEqual(self.m.store.total("C", hour_start(T0), hour_start(T0) + 3600), (60 * MB, 700 * MB))

    def test_restart_after_reboot_uses_smart(self):
        self.m.close()
        self.t += 7200
        self.api.boot, self.api.disk["C"] = self.t - 600, 5 * MB
        self.api.health["written"] += 2 * GB
        self.m = self.make()
        self.assertEqual(self.m.store.db.execute("SELECT bytes FROM gap WHERE vol='C'").fetchone()[0], 2 * GB)

    def test_restart_keeps_sources(self):
        self.files((ADDED, BLOB + r"\1", 0, 1, T0), (MODIFIED, BLOB + r"\1", 12 * MB, 1, T0))
        self.m.close()
        self.m = self.make()
        self.files((ADDED, BLOB + r"\2", 0, 2, T0), (MODIFIED, BLOB + r"\2", 12 * MB, 2, T0))
        self.m.flush()
        self.assertEqual(self.m.store.db.execute("SELECT SUM(bytes) FROM src").fetchone()[0], 24 * MB)

    def test_pagefile_counted_and_capped(self):
        self.api.pages = 5000                       # 32 位元計數器繞回：共 6000 頁
        self.step(c=100 * MB)
        self.api.pages += 100000                    # 換出 410 MB，但 C 槽只寫 50 MB
        self.step(c=50 * MB)
        rows = {k[1]: v[0] for k, v in self.m.track.hour.items()}
        self.assertEqual(rows[mon.PAGEFILE], 6000 * 4096 + 50 * MB)
        self.assertEqual(self.m.status["page_over"], 1)

    def test_health_alert(self):
        self.api.health.update(temp=80, errors=3)
        self.m.flush()
        self.step(minutes=2)
        self.assertEqual(self.pop.titles, ["SSD 健康度需要注意"])

    def test_popups_wait_while_open(self):
        opened = type("P", (), {"poll": lambda s: None})()
        self.m.pop_proc = opened
        self.m.alert("x", "一", "", self.t)
        self.m.show()
        self.assertEqual(self.pop, [])
        self.m.pop_proc = None
        self.m.show()
        self.assertEqual(self.pop.titles, ["一"])

    def test_popups_wait_for_full_screen_and_survive_failure(self):
        self.api.full = True
        self.m.alert("x", "一", "", self.t)
        self.m.show()
        self.assertEqual(self.pop, [])               # 全螢幕時不跳
        self.api.full, good = False, self.m.popup

        def broken(items, seconds=0):
            raise OSError("被擋")
        self.m.popup = broken
        self.m.show()                                # 開不出來也不能讓監測停掉
        self.m.popup = good
        self.m.show()
        self.assertEqual(self.pop.titles, ["一"])

    def test_locked_database_keeps_data(self):
        """資料庫暫時不能寫：監測不能停，紀錄之後要補上。"""
        real = self.m.store.flush

        def locked(*a, **k):
            raise sqlite3.OperationalError("database is locked")
        self.m.store.flush = locked
        self.step(c=5 * GB, minutes=70)              # 跨過整點和存檔時間
        self.assertGreater(self.m.save_fails, 0)
        self.m.store.flush = real
        self.step(minutes=2)
        self.assertEqual(self.m.save_fails, 0)
        self.m.flush()
        self.assertEqual(self.m.store.db.execute("SELECT SUM(bytes) FROM hour WHERE vol='C'").fetchone()[0], 350 * GB)

    def test_unplugged_disk_does_not_stop_monitoring(self):
        good = self.api.disk_written

        def gone(v):
            if v == "D":
                raise OSError("沒有這個裝置")
            return good(v)
        self.api.disk_written = gone
        self.step(c=3 * MB)
        self.assertEqual((self.m.hour_bytes["C"], self.m.hour_bytes["D"]), (3 * MB, 0))

    def test_web_addresses_are_hidden(self):
        self.assertNotIn("example", mon.mask(r"C:\a\IndexedDB\https_www.example.com_0.indexeddb.blob\1"))

    def test_prune_and_bad_config(self):
        self.step(c=MB, minutes=2)
        self.m.flush()
        self.m.store.prune(self.t + 91 * 86400, 90)
        self.assertEqual(self.m.store.db.execute("SELECT COUNT(*) FROM hour").fetchone()[0], 0)
        (self.root / "設定.json").write_text("{壞掉", "utf-8")
        self.assertEqual(mon.load_config(self.root), mon.DEFAULTS)

    def test_settings_apply_at_once(self):
        saved = mon.save_config({"大檔警報_GB": 1, "C槽一天寫入警報_GB": 99999, "亂寫": 5, "紀錄保留天數": "abc"}, self.root)
        self.assertEqual((saved["大檔警報_GB"], saved["C槽一天寫入警報_GB"], saved["紀錄保留天數"]), (1, 300, 90))
        self.assertNotIn("亂寫", saved)
        self.assertIs(saved[mon.AI], False)                         # AI 查詢預設關閉
        mon.save_config({mon.AI: True, mon.DISKS: ["C", "壞", 3]}, self.root)
        kept = mon.save_config({"大檔警報_GB": 1}, self.root)         # 調其他設定不會動到這兩項
        self.assertEqual((kept[mon.AI], kept[mon.DISKS], kept["C槽一天寫入警報_GB"]), (True, ["C"], 300))
        self.m.reload()
        self.files((ADDED, r"dl\a", 0, 1, T0), (MODIFIED, r"dl\a", 1200 * MB, 1, T0))
        self.m.urgent()
        self.assertEqual(len(self.pop), 1)  # 原本 2 GB 不會警報，改成 1 GB 後就會
        self.assertEqual(self.m.cfg, mon.load_config(self.root))

    def test_ext_name(self):
        d = self.root / "Default/Extensions" / ABP / "4_0"
        (d / "_locales/en").mkdir(parents=True)
        (d / "manifest.json").write_text(json.dumps(dict(name="__MSG_Name__", default_locale="en")), "utf-8")
        (d / "_locales/en/messages.json").write_text(json.dumps(dict(name=dict(message="Adblock Plus"))), "utf-8")
        self.assertEqual(mon.ext_name(ABP, self.root), "Adblock Plus")

    def test_report(self):
        self.files((ADDED, r"a\</script><b>.bin", 0, 1, T0), (MODIFIED, r"a\</script><b>.bin", 9 * MB, 1, T0))
        self.step(c=500 * MB, minutes=70)
        self.m.flush()
        d = report.collect(self.root, True, self.t)
        self.assertEqual(d["today"], 35 * GB)
        self.assertEqual(d["charts"]["C"]["day"][-1]["m"], 35 * GB)
        self.assertEqual(d["charts"]["C"]["week"][-1]["m"], 35 * GB)
        self.assertFalse(d["life"]["ready"])  # 資料太少不亂估
        self.m.store.db.execute("INSERT INTO smart VALUES(?,?,0,0,0,0,0)", (int(self.t - 10 * 86400), 9 * 10**12))
        f = report.collect(self.root, True, self.t)["life"]
        self.assertEqual((f["ready"], f["set"]), (False, False))          # 還沒設定保固值：不猜
        (self.root / "設定.json").write_text(json.dumps({"SSD保固寫入量_TB": 110}), "utf-8")
        f = report.collect(self.root, True, self.t)["life"]
        self.assertAlmostEqual(f["days"], 1000, delta=1)  # 10 天寫 1 TB，剩 100 TB → 1000 天
        self.assertEqual(f["text"], "約 3 年")


    # ---- 資料可不可信 ----
    def real(self, name=None):
        return sum(r[9] for r in self.m.merged_sources() if name is None or r[1] == name)

    def make_file(self, path, size, fid=1, vol="C", created=None):
        self.m.on_files(vol, [(ADDED, path, 0, fid, created or self.t), (MODIFIED, path, size, fid, created or self.t)])

    def test_reserved_space_is_not_a_write(self):
        self.make_file(r"Games\a.bin", 20 * GB)          # 先佔 20 GB，硬碟其實只寫了 1 GB
        self.step(c=1 * GB)
        self.step(minutes=20)
        self.assertEqual(self.real(), 1 * GB)
        self.step(c=5 * GB, minutes=1)                   # 很久以後才寫的，不能回頭算給它
        self.assertEqual(self.real(), 1 * GB)

    def test_big_reservation_does_not_hide_small_writer(self):
        self.make_file(r"Games\a.bin", 20 * GB, 1)
        self.make_file(r"Users\u\AppData\Local\Google\Chrome\x", 30 * MB, 2)
        self.step(c=100 * MB)
        self.assertEqual((self.real("Chrome"), self.real("Games")), (30 * MB, 70 * MB))

    def test_pagefile_growth_is_not_a_write(self):
        self.files((MODIFIED, "pagefile.sys", 6 * GB, 9, T0 - 9e6))
        self.files((MODIFIED, "pagefile.sys", 27 * GB, 9, T0 - 9e6))
        self.step(c=100 * MB)
        self.assertEqual(self.real(), 0)
        self.m.urgent()
        self.assertIn("多佔用了", self.pop.titles[0])
        self.assertIn("不等於寫入了這麼多", self.pop[0][0]["body"])

    def test_same_size_rewrite_stays_unknown(self):
        """資料庫直接改舊內容：檔案大小沒變。硬碟有寫，但不能硬說是誰。"""
        for _ in range(30):
            self.files((MODIFIED, r"Users\u\AppData\Roaming\app\state.db", 50 * MB, 3, T0 - 9e6))
        self.step(c=800 * MB)
        self.m.flush()
        total, known, _ = report.collect(self.root, True, self.t)["seen"]["C|今天"]
        self.assertEqual((total, known), (800 * MB, 0))

    def test_short_lived_temp_files_are_capped(self):
        for i in range(2000):                            # 產生 2 GB 暫存檔又馬上刪掉，多半沒真的寫進硬碟
            self.files((ADDED, rf"tmp\{i}.tmp", 0, i + 10, self.t), (MODIFIED, rf"tmp\{i}.tmp", MB, i + 10, self.t), (REMOVED, rf"tmp\{i}.tmp", MB, i + 10, self.t))
        self.make_file(r"keep\a.bin", 40 * MB, 5)
        self.step(c=50 * MB, minutes=1)
        self.step(minutes=5)
        rows = {r[1]: (r[4], r[9]) for r in self.m.merged_sources()}
        self.assertEqual(rows["keep"][1], 40 * MB)       # 還在的檔案優先對上
        self.assertLessEqual(self.real(), 50 * MB)

    def test_sources_never_exceed_the_disk(self):
        for n in range(12):
            self.make_file(rf"d{n}\x", 3 * GB, n + 1)
            self.step(c=200 * MB, minutes=10)
        self.m.flush()
        d = report.collect(self.root, True, self.t)
        for key, (total, known, sure) in d["seen"].items():
            self.assertTrue(sure <= known <= total, key)
            self.assertLessEqual(sum(r["bytes"] for r in d["sources"][key]), total)

    def test_old_records_are_reconciled_when_shown(self):
        """舊版把分頁檔變大和預留空間都算成寫入；舊紀錄不改，但顯示時要修正。"""
        h = hour_start(self.t)
        x = self.m.store.db.execute
        x("INSERT OR REPLACE INTO hour VALUES(?,?,?,?,?)", (h, "C", 7 * GB, 23 * GB, 3600))
        x("INSERT INTO src VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (h, "C", 0, "C:", "", "C:", 15 * GB, 1, "C:\\pagefile.sys", "", 0, None, None))
        x("INSERT INTO src VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (h, "C", 1, "Chrome", "", "x", 8 * GB, 1, "x\\a", "chrome.exe", 0, None, None))
        rows = report.collect(self.root, True, self.t)["sources"]["C|今天"]
        self.assertEqual({r["name"]: r["bytes"] for r in rows if r["bytes"]}, {"Chrome": 7 * GB})

    def test_page_groups_same_source_with_plain_words(self):
        """同一個來源只列一次、附白話說明；舊紀錄看不懂的名稱也換成現在的。"""
        h, x = hour_start(self.t), self.m.store.db.execute
        x("INSERT OR REPLACE INTO hour VALUES(?,?,?,?,?)", (h, "C", 9 * GB, 9 * GB, 3600))
        for n, (name, folder, b) in enumerate((("WindowsApps", r"C:\Program Files\WindowsApps\OpenAI.Codex_26.1_x64__a", 2 * GB), ("Codex", r"C:\Users\u\.codex", GB), ("Zzz", r"C:\Zzz", MB))):
            x("INSERT INTO src VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (h, "C", n, name, "", folder, b, 1, folder + "\\a", "", 0, b, None))
        d = report.collect(self.root, True, self.t)
        rows = {r["name"]: r for r in d["groups"]["C|今天"]}
        self.assertEqual((rows["Codex"]["bytes"], len(rows["Codex"]["places"])), (3 * GB, 2))
        self.assertIn("AI 工具", rows["Codex"]["about"])
        self.assertIn("沒有內建說明", rows["Zzz"]["about"])          # 認不得就老實說
        self.assertNotIn("WindowsApps", rows)
        self.assertIsNone(d["usual"])                                 # 不到兩天，不說「平常」

    def test_usual_day(self):
        day = lambda m, c: dict(m=m, g=0, c=c)
        self.assertEqual(report.usual([day(2, 1), day(4, 1), day(900, .1), day(50, 1)]), 3)   # 不算今天和大半天沒紀錄的日子

    # ---- 資料缺口 ----
    def test_overflow_is_recorded_with_time_and_disk(self):
        self.step(minutes=3)
        self.m.on_overflow("C")
        self.m.flush()
        d = report.collect(self.root, True, self.t)
        self.assertEqual([(x["vol"], x["kind"]) for x in d["losses"]], [("C", "overflow")])

    def test_watch_break_recovers_and_only_bothers_when_long(self):
        self.m.on_error("D", OSError("拔掉了"))
        self.step(minutes=2)
        self.m.on_back("D")
        self.step(minutes=10)
        self.assertEqual(self.pop.titles, [])
        self.m.on_error("D", OSError("又壞了"))
        self.step(minutes=8)
        self.assertEqual(self.pop.titles, ["D 槽看不到檔案變動"])
        self.m.flush()
        d = report.collect(self.root, True, self.t)
        self.assertEqual(d["down"], ["D"])
        self.assertEqual(d["verdict"]["level"], "watch")
        self.assertEqual(len(d["losses"]), 2)

    def test_sleep_is_marked_not_zero(self):
        self.step(c=10 * MB, minutes=5)
        self.t += 3 * 3600
        self.m.tick()
        self.m.flush()
        d = report.collect(self.root, True, self.t)
        self.assertEqual({x["kind"] for x in d["losses"]}, {"sleep"})

    def test_missing_time_is_not_shown_as_zero(self):
        self.step(c=10 * MB, minutes=30)
        self.m.flush()
        self.m.store.db.execute("UPDATE hour SET sec=600")
        self.assertLess(report.collect(self.root, True, self.t)["charts"]["C"]["hour"][-1]["c"], .5)

    def test_unplugged_disk_counter_restarts_from_zero(self):
        real = self.api.disk_written
        def gone(v):
            if v == "D":
                raise OSError
            return real(v)
        self.api.disk_written = gone
        self.step(minutes=3)
        self.assertEqual(self.m.offline, {"D"})
        self.api.disk_written, self.api.disk["D"] = real, 0
        self.step(d=30 * MB)
        self.assertEqual((self.m.hour_bytes["D"], self.m.offline), (30 * MB, set()))

    def test_counter_going_backwards_is_not_negative(self):
        self.step(c=100 * MB)
        self.api.disk["C"] = 5 * MB
        self.m.tick()
        self.step(c=10 * MB)
        self.assertEqual(self.m.hour_bytes["C"], 110 * MB)
        self.assertIn(("C", "counter"), self.m.losses)

    def test_clock_set_back_keeps_the_hour(self):
        self.step(c=10 * MB, minutes=61)                 # 跨到下一個小時
        self.t -= 3600                                   # 時鐘往回調一小時，回到已經存檔的小時
        self.step(c=10 * MB, minutes=5)
        self.m.flush()
        total = self.m.store.db.execute("SELECT SUM(bytes) FROM hour WHERE vol='C'").fetchone()[0]
        self.assertEqual(total, 66 * 10 * MB)

    def test_crash_without_saving_is_filled_in(self):
        self.step(c=10 * MB, minutes=5)
        self.m.flush()
        self.step(c=10 * MB, minutes=5)                  # 這 5 分鐘沒存檔就當掉
        self.m.store.close()
        self.m = self.make()
        self.assertEqual(self.m.today_c(self.t), 100 * MB)

    def test_two_partitions_on_one_ssd_after_reboot(self):
        disks = [dict(vol="C", ssd=True, system=True, drive=0), dict(vol="D", ssd=True, system=False, drive=0)]
        self.api.volumes = lambda: disks
        self.m.close()
        self.m = self.make()
        self.m.close()
        self.t += 7200
        self.api.boot, self.api.disk = self.t - 600, {"C": 5 * MB, "D": 300 * MB}
        self.api.health["written"] += 1 * GB             # 整顆 SSD 寫了 1 GB，其中 300 MB 是 D 槽
        self.m = self.make()
        gap = dict(self.m.store.db.execute("SELECT vol,SUM(bytes) FROM gap GROUP BY vol"))
        self.assertEqual(gap, {"C": 700 * MB, "D": 300 * MB})

    def test_hour_day_week_agree(self):
        self.step(c=7 * MB, d=3 * MB, minutes=600)       # 10:00 到 20:00
        self.m.flush()
        d = report.collect(self.root, True, self.t)
        for v, want in (("C", 4200 * MB), ("D", 1800 * MB)):
            for kind in ("hour", "day", "week"):
                self.assertEqual(sum(x["m"] + x["g"] for x in d["charts"][v][kind]), want, (v, kind))

    # ---- 健康度 ----
    def test_no_health_data_says_unknown(self):
        self.api.smart = lambda v: None
        self.m.close()
        self.m = self.make()
        self.step(c=MB)
        self.m.flush()
        d = report.collect(self.root, True, self.t)
        self.assertIsNone(d["smart"])
        self.assertIsNone(d["life"])
        self.assertIn("未知", d["verdict"]["title"])

    def test_health_words_do_not_scare(self):
        self.api.health.update(used=120, temp=None)      # 磨耗可以超過 100%；溫度可能沒提供
        self.step()
        self.m.flush()
        v = report.collect(self.root, True, self.t)["verdict"]
        self.assertEqual(v["level"], "watch")
        self.assertIn("不代表馬上會壞", v["notes"][0])

    # ---- 畫面更新與明細 ----
    def test_live_numbers_without_writing_the_disk(self):
        self.m.flush()
        self.step(c=100 * MB, minutes=2)
        before = (self.root / "data/monitor.db").read_bytes()
        d = report.collect(self.root, self.m.peek, self.t)
        self.assertEqual(d["today"], 200 * MB)
        self.assertTrue(d["fresh"])
        self.assertEqual(before, (self.root / "data/monitor.db").read_bytes())
        self.m.flush()
        self.assertEqual(report.collect(self.root, self.m.peek, self.t)["today"], 200 * MB)   # 存檔後不會重複算

    def test_program_detail_shows_file_and_time(self):
        self.api.using, self.api.procs = [7], {(7, 1): ("chrome.exe", 500 * GB, 0)}
        self.m.procs = {(7, 1): ("chrome.exe", 0, 0)}
        self.make_file(r"Users\u\Downloads\movie.mp4", 300 * MB)
        self.step(c=400 * MB)
        self.m.flush()
        d = report.collect(self.root, True, self.t)["procs"]["今天"]
        self.assertEqual((d["rows"][0]["name"], d["rows"][0]["bytes"], d["rows"][0]["over"]), ("chrome.exe", 300 * MB, True))
        p = report.program("chrome.exe", "今天", self.root, True, self.t)
        self.assertEqual((p["files"][0]["path"], p["files"][0]["bytes"], p["files"][0]["exact"]), (r"C:\Users\u\Downloads\movie.mp4", 300 * MB, True))
        self.assertIn("10:0", p["files"][0]["time"])

    def test_pagefile_is_in_program_list(self):
        """分頁檔不屬於任何程式，但常常寫最多：程式排行也要看得到，點開要有位置。"""
        self.api.pages = (self.api.pages + 50000) % 2**32
        self.step(c=400 * MB)
        self.m.flush()
        top = report.collect(self.root, True, self.t)["procs"]["今天"]["rows"][0]
        self.assertEqual((top["name"], top["bytes"], top["output"]), (mon.PAGEFILE, 50000 * 4096, 0))
        self.assertIn("記憶體不夠", top["about"])
        f = report.program(mon.PAGEFILE, "今天", self.root, True, self.t)["files"]
        self.assertEqual([(x["bytes"], x["why"]) for x in f], [(50000 * 4096, "Windows 自己回報的")])

    def test_reader_is_not_blamed(self):
        """兩個程式開著同一個檔，只有一個有在輸出。"""
        self.m.procs = {(1, 1): ("reader.exe", 9, 0), (2, 1): ("writer.exe", 0, 0)}
        self.api.procs, self.api.using = {(1, 1): ("reader.exe", 9, 0), (2, 1): ("writer.exe", 5 * MB, 0)}, [1, 2]
        self.assertEqual(self.m.who_uses("x"), "writer.exe")

    def test_memory_stays_flat(self):
        def day(n):
            for i in range(40000):
                self.m.on_files("C", [(ADDED, rf"w\{i % 700}\{n}-{i}.tmp", 4096, n * 10**6 + i, self.t)])
                if i % 1000 == 0:
                    self.step(c=5 * MB)
        self.m.track.max_files = 5000
        day(1)
        tracemalloc.start()
        try:
            day(2)
            first = tracemalloc.get_traced_memory()[0]
            day(3)
            day(4)
            grown = tracemalloc.get_traced_memory()[0] - first
        finally:
            tracemalloc.stop()
        self.assertLess(grown, 3 * MB)


class WatchTest(unittest.TestCase):
    """監看執行緒：中斷要自己恢復，把手要關掉。"""

    def test_retries_until_back(self):
        opened, waits, done = [], [], threading.Event()
        def fail(*a):
            opened.append(a)
            if len(opened) == 3:                         # 第三次成功打開
                return 4321
            raise OSError("拔掉了")
        def sleep(n):
            waits.append(n)
            if len(waits) == 3:
                done.set()
                raise SystemExit
        closed, errors, back = [], [], []
        with mock.patch.object(win, "_open", fail), mock.patch.object(win, "k") as k:
            k.ReadDirectoryChangesExW.return_value = 0
            k.CloseHandle.side_effect = closed.append
            with mock.patch.object(win.ctypes, "get_last_error", return_value=5):
                win.watch("Q", None, None, lambda v, e: errors.append(v), back.append, sleep)
                self.assertTrue(done.wait(5))
        self.assertEqual((len(errors), back, closed), (3, ["Q"], [4321]))
        self.assertEqual(waits[:2], [5, 15])

    def test_live_memory_roundtrip(self):
        with mock.patch.object(win, "PREFIX", "Local\\ssdmon-unit-"):
            a, b = win.Live(), win.Live()
            self.assertIsNone(b.get())
            a.put("中文" * 1000)
            self.assertEqual(b.get(), "中文" * 1000)
            a.put("x" * win.Live.SIZE)                   # 太大就當作沒有，改看存檔
            self.assertIsNone(b.get())
            a.close()
            b.close()

    def test_no_answer_from_monitor(self):
        with mock.patch.object(win, "PREFIX", "Local\\ssdmon-unit2-"), mock.patch.object(win.Event, "wait", return_value=False):
            self.assertIsNone(ctl.peek())


class StoreTest(unittest.TestCase):
    def test_report_before_any_record(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            self.assertIsNone(report.collect(Path(d)))

    def test_gap_is_spread_by_time(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            s = Store(Path(d) / "x.db")
            s.flush({}, gaps=[(0, 7200, "C", 1000)])
            self.assertEqual((s.gap_bytes("C", 0, 3600), s.gap_bytes("C", 3600, 99999)), (500, 500))
            s.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    unittest.main()
