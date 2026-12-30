"""背景監測主程式。平常在睡覺，每 60 秒醒一次讀幾個計數器；檔案變動由 Windows 主動通知。

絕不刪除、搬移任何檔案，也不停止任何程式。只寫自己資料夾裡的 data。
絕不掃描整個磁碟：實測掃一次 C 槽目錄，就會讓 SSD 多寫約 400 MB。
"""
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
from collections import defaultdict, deque
from pathlib import Path

import lang
import win
from run import HERE, ROOT, command
from store import Store, day_of, day_start, hour_start
from about import OTHER
from tracker import KEEP_FILES, PAGEFILE, SITE, Tracker

TICK = 60
KEEP_SRC = 25
NAP = 180                                        # 超過這麼久沒醒來，代表電腦睡眠過
# 資料缺口的種類。total：連總寫入量都受影響；其他只影響「誰寫的」
LOSS = {"overflow": "檔案變動太多，漏接了一部分", "watch": "監看中斷", "sleep": "電腦睡眠", "counter": "讀不到硬碟計數器"}
GB = 1e9
# 設定名稱 → (預設, 最小, 最大, 每格, 單位, 標題, 說明)
FIELDS = {
    "大檔警報_GB": (2, 1, 10, 0.5, "GB", "大檔案", "監測的磁碟出現這麼大的新檔案時提醒"),
    "資料夾一小時暴增警報_GB": (2, 1, 10, 0.5, "GB", "資料夾暴增", "一個資料夾一小時內變大這麼多時提醒"),
    "C槽一小時寫入警報_GB": (10, 1, 50, 1, "GB", "SSD 每小時寫入", "最近一小時寫入超過這個量時提醒"),
    "C槽一天寫入警報_GB": (60, 5, 300, 5, "GB", "SSD 每天寫入", "一天寫入超過這個量時提醒"),
    "通知停留_秒": (6, 0, 30, 1, "秒", "通知停留", "時間到就自己收起來，0 代表要按掉才會關。滑鼠移上去會暫停"),
    "SSD溫度警報_攝氏": (70, 50, 85, 1, "°C", "SSD 溫度", "到達這個溫度時提醒"),
    "SSD保固寫入量_TB": (0, 0, 5000, 10, "TB", "SSD 保固寫入量（TBW）", "廠商保固可以寫多少。請查你那顆 SSD 的規格；0 代表還沒設定，不影響監測"),
    "紀錄保留天數": (90, 7, 365, 1, "天", "紀錄保留", "超過的舊紀錄會自動清掉"),
    "多久存檔一次_分鐘": (30, 10, 60, 5, "分鐘", "存檔間隔", "越長越省硬碟，當機時最多少這段時間的紀錄"),
}
AI, DISKS, BACK, LANG, MOTION = "允許AI查詢", "監測磁碟", "背景", "語言", "粒子動畫"
BACKS = ("彩色", "透明", "圖片")
DEFAULTS = {**{k: f[0] for k, f in FIELDS.items()}, AI: False, DISKS: [], BACK: BACKS[0], LANG: lang.CHOICES[0], MOTION: True}  # 監測磁碟：空的代表全部
ENDED = ("deleted", "replaced", "off", "reboot")  # 大檔已經不在的幾種狀態，之後不用再查


def clean_config(user):
    """只收認得的項目，超出範圍就拉回範圍內。"""
    cfg = dict(DEFAULTS)
    for k, f in FIELDS.items():
        try:
            v = float(user[k])
            if v == v:
                cfg[k] = min(f[2], max(f[1], v))
        except (KeyError, TypeError, ValueError):
            pass
    cfg[AI] = user.get(AI) is True
    cfg[MOTION] = user.get(MOTION) is not False
    cfg[BACK] = user[BACK] if user.get(BACK) in BACKS else BACKS[0]
    cfg[LANG] = user[LANG] if user.get(LANG) in lang.CHOICES else lang.CHOICES[0]
    if isinstance(user.get(DISKS), list):
        cfg[DISKS] = [v for v in user[DISKS] if isinstance(v, str) and len(v) == 1 and "A" <= v <= "Z"]
    return cfg


def load_config(root=ROOT):
    try:
        return clean_config(json.loads((root / "設定.json").read_text("utf-8-sig")))
    except (OSError, ValueError, AttributeError, TypeError):
        return dict(DEFAULTS)  # 設定檔壞了就用預設值


def save_config(user, root=ROOT):
    """只改有給的項目，其他維持原樣。"""
    cfg = clean_config({**load_config(root), **user})
    (root / "設定.json").write_text(json.dumps({k: int(v) if isinstance(v, float) and v == int(v) else v for k, v in cfg.items()},
                                             ensure_ascii=False, indent=2), "utf-8")
    return cfg


def size_text(b):
    return f"{b / GB:.1f} GB" if b >= GB else f"{b / 1e6:.0f} MB" if b >= 1e6 else f"{b / 1e3:.0f} KB"


def mask(path):
    """遮掉路徑裡的網址，不留瀏覽痕跡。"""
    return SITE.sub(r"\\（網站資料）", path)


def clock(t):
    return time.strftime("%m/%d %H:%M", time.localtime(t))


def ext_name(ext, base=None):
    """Chrome 擴充功能代號 → 名稱（只讀該擴充功能自己的說明檔）。"""
    base = base or Path(os.environ["LOCALAPPDATA"]) / "Google/Chrome/User Data"
    for d in base.glob(f"*/Extensions/{ext}/*/manifest.json"):
        try:
            m = json.loads(d.read_text("utf-8-sig"))
            name = m.get("name", "")
            if not name.startswith("__MSG_"):
                return name
            for loc in ("zh_TW", m.get("default_locale", "en"), "en"):
                f = d.parent / "_locales" / loc / "messages.json"
                if f.is_file():
                    msgs = {k.lower(): v for k, v in json.loads(f.read_text("utf-8-sig")).items()}
                    if name[6:-2].lower() in msgs:
                        return msgs[name[6:-2].lower()]["message"]
        except (OSError, ValueError, KeyError):
            continue
    return ""


class Monitor:
    def __init__(self, root=ROOT, cfg=None, api=win, popup=None, now=time.time):
        self.root, self.api, self.now = root, api, now
        self.cfg = cfg or load_config(root)
        (root / "data").mkdir(exist_ok=True)
        self.store = Store(root / "data" / "monitor.db")
        found = api.volumes()
        self.disks = [d for d in found if d["system"] or not self.cfg[DISKS] or d["vol"] in self.cfg[DISKS]]
        self.vols = [d["vol"] for d in self.disks]
        self.sys = self.vols[0]                  # 系統槽；每小時、每天的警報和健康度都看它
        self.disk_name = "系統碟" if self.disks[0]["ssd"] is False else "SSD"
        page = api.pagefile_volume()
        self.page_vol = page if page in self.vols else None
        self.lock = threading.RLock()
        self.track = Tracker(self.cfg["大檔警報_GB"] * GB, self.who_uses, system=self.sys)
        self.popup, self.pop_proc = popup, None
        self.pending, self.new_alerts, self.new_bigs, self.new_gaps = [], [], [], []
        self.old_losses = []                     # 等著存檔的缺口 (起, 迄, 磁碟, 種類)
        self.losses, self.loss_dirty = {}, set()  # (磁碟, 種類) → [起, 迄]：資料不完整的時段
        self.down = {}                           # 監看中斷的磁碟 → (從何時, 原因)
        self.offline = set()                     # 目前讀不到計數器的磁碟（多半是外接碟拔掉了）
        self.heard = {}                          # 磁碟 → 上次收到檔案變動的時間
        self.roll = deque()                      # 最近 60 分鐘系統槽 (時間, 位元組)
        self.fired = self.store.get("fired", {})  # 警報種類 → 上次時間，避免一直跳
        self.surged = self.store.get("surged", {})
        self.exts = self.store.get("exts", {})
        self.status, self.told = {"overflow": 0, "page_minutes": 0, "page_over": 0}, set()
        self.procs = api.processes()
        self.proc_hour = defaultdict(int)
        self.last = {v: api.disk_written(v) for v in self.vols}
        self.pages = api.pagefile_pages()
        t = now()
        self.smart = None
        self._read_smart(t)
        self.t_tick = self.t_flush = self.t_start = t
        self.hour_ts = hour_start(t)
        self.hour_bytes, self.hour_sec = dict.fromkeys(self.vols, 0), 0
        self.bigs, self.big_changed = {}, set()  # 路徑 → 還在追蹤的大檔
        self.base = {}                           # 重新啟動時，同一小時先前已記的量
        self._resume(t)
        self.day = day_of(t)
        self.own0 = self.store.db.execute("SELECT written,cpu,sec FROM self WHERE day=?", (self.day,)).fetchone() or (0, 0, 0)
        self.own_mark = (api.self_written(), time.process_time(), t)
        self.wake = win.Event("urgent")
        self.save_fails = 0
        # 同一段時間 Windows 記的和 SSD 自己記的各是多少，用來互相核對
        self.cross0 = dict(t=int(t), disk=dict(self.last), smart=self.smart["written"]) if self.smart else None

    # ---- 啟動時接續上次紀錄 ----
    def _resume(self, t):
        s = self.store.get("state")
        self.first = self.store.get("first", t)
        boot, bid = self.api.boot_time(), self.api.boot_id()
        same = s and (s["bid"] == bid if s.get("bid") else abs(boot - s["boot"]) < 300)
        if s:
            s["time"] = min(s["time"], t - 1)    # 時鐘被往回調過
            for v in self.vols:
                if v not in s["disk"]:           # 這次才加入監測的磁碟
                    continue
                if same and self.last[v] >= s["disk"][v]:
                    b = self.last[v] - s["disk"][v]
                elif v == self.sys and self.smart and s.get("smart"):
                    # SSD 自己的累計不會因為重開機歸零。同一顆切成好幾槽時，扣掉其他槽開機後寫的
                    b = max(self.last[v], self.smart["written"] - s["smart"] - sum(self.last[o] for o in self.together(v) if o != v))
                else:
                    b = self.last[v]             # 關機前那一段查不到，只有開機後的量
                if b > 0 or t - s["time"] >= TICK:  # 沒寫入也要記，畫面才分得出「沒寫」和「沒資料」
                    self.new_gaps.append((int(s["time"]), int(t), v, int(max(0, b))))
        self._load_base()
        for path, vol, size, fid, state, place in self.store.db.execute("SELECT path,vol,size,fid,state,place FROM big"):
            if state not in ENDED and vol in self.vols:
                self.bigs[path] = dict(vol=vol, size=size, fid=fid, state=state, place=place, gone=None)
        self.track.watched.update((b["vol"], b["fid"]) for b in self.bigs.values() if b["fid"])
        # 監測關閉期間不見的：只知道不見了，不知道何時
        self.check_bigs(t, off="reboot" if s and not same else "off")
        if self.new_gaps or self.big_changed or not s:
            self.flush()

    def together(self, vol):
        """跟這個磁碟同一顆實體硬碟的所有磁碟代號。"""
        drive = next((d.get("drive") for d in self.disks if d["vol"] == vol), None)
        return [vol] if drive is None else [d["vol"] for d in self.disks if d.get("drive") == drive]

    def _load_base(self):
        """這個小時資料庫裡已經有的部分（重新啟動、或時鐘被往回調時），之後要接著加，不能蓋掉。"""
        q = self.store.db.execute
        self.base = {vol: (b, vis, sec) for vol, b, vis, sec in q("SELECT vol,bytes,visible,sec FROM hour WHERE ts=?", (self.hour_ts,))}
        self.base_src = [(*r[:-1], json.loads(r[-1] or "[]")) for r in q(
            "SELECT vol,name,ext,folder,bytes,rewrites,top,prog,freed,COALESCE(real,bytes),files FROM src WHERE ts=?", (self.hour_ts,))]
        self.base_proc = dict(q("SELECT name,bytes FROM proc WHERE ts=?", (self.hour_ts,)))

    # ---- 資料缺口 ----
    def lose(self, vol, why, t0, t1):
        """記下一段資料不完整的時間。接連發生的併成一段。"""
        old = self.losses.get((vol, why))
        if old and t0 <= old[1] + 2 * TICK:
            old[1] = max(old[1], int(t1))
        else:
            self._loss_out(vol, why)
            self.losses[vol, why] = [int(t0), int(t1)]
        self.loss_dirty.add((vol, why))

    def _loss_out(self, vol, why):
        if (vol, why) in self.loss_dirty:        # 前一段還沒存檔，先排隊
            self.old_losses.append((*self.losses[vol, why], vol, why))

    # ---- 大檔後來怎麼了 ----
    def check_bigs(self, t, off=None, only=None):
        """用檔案代號問 Windows 這個檔還在不在。only：{(磁碟, 代號): (時間, 大小)}，只查剛有動靜的。"""
        for path, b in list(self.bigs.items()):
            key = b["vol"], b["fid"]
            if b["state"] in ENDED or only is not None and key not in only:
                continue
            r = self.api.locate(b["vol"], b["fid"], path)
            if not r:
                continue
            state, place, size = r
            place = "" if state == "here" else place
            new = dict(b, state=state, place=place, size=b["size"] if size is None else size)
            if state == "here" and not b["fid"]:
                new["fid"] = self.api.file_id(path)
                self.track.watched.add((b["vol"], new["fid"]))
            if state in ENDED:
                when, last = (only or {}).get(key, (t, 0))
                new.update(state=off or state, gone=int(when), size=max(new["size"], last))
                self.track.watched.discard(key)
            if new != b:
                self.bigs[path] = new
                self.big_changed.add(path)

    def reload(self):
        """使用者在畫面上改了設定：立刻套用，改過的警報重新計算。"""
        old, self.cfg = self.cfg, load_config(self.root)
        self.track.big = self.cfg["大檔警報_GB"] * GB
        for key, mark in (("C槽一小時寫入警報_GB", "hour"), ("C槽一天寫入警報_GB", "day_of"), ("SSD溫度警報_攝氏", "smart")):
            if old[key] != self.cfg[key]:
                self.fired.pop(mark, None)

    # ---- 檔案變動 ----
    def on_files(self, vol, events):
        t = self.heard[vol] = self.now()
        with self.lock:
            for act, name, size, fid, created in events:
                self.track.event(vol, act, name, size, fid, created, t)
            if self.track.big_found:
                self.wake.set()

    def on_overflow(self, vol):
        t = self.now()
        self.status["overflow"] += 1
        with self.lock:
            self.lose(vol, "overflow", max(self.heard.get(vol, self.t_tick), t - TICK), t)

    def on_error(self, vol, e):
        """監看中斷。win.watch 會自己重試；先記下來，超過 5 分鐘還沒好才打擾使用者。"""
        with self.lock:
            self.down.setdefault(vol, (self.now(), str(e)))

    def on_back(self, vol):
        """監看恢復了。"""
        t = self.now()
        with self.lock:
            since = self.down.pop(vol, None)
            if since:
                self.lose(vol, "watch", since[0], t)
        self.told.discard(vol)

    def who_uses(self, path):
        """查「現在正開著這個檔的程式」。查不到就回空字串，不亂猜。

        開著不代表是它寫的，所以有好幾個時，去掉最近完全沒有輸出的（只是在讀）。
        """
        me = os.getpid()
        pids = {p for p in self.api.pids_using(path) if p != me}
        if not pids:
            return ""
        found = defaultdict(int)
        for key, (name, b, _) in self.api.processes().items():
            if key[0] in pids and name not in ("System", "avp.exe", "MsMpEng.exe", "SearchIndexer.exe", "硬碟監測.exe"):
                found[name] += b - self.procs.get(key, (0, 0))[1]
        wrote = [n for n, b in found.items() if b > 0]
        return "、".join(sorted(wrote or found))

    @staticmethod
    def file_size(path):
        try:
            return os.stat(path).st_size
        except OSError:
            return None

    def busy_writers(self, size):
        """推測：最近一分鐘輸出量夠大的程式。"""
        cur, got = self.api.processes(), defaultdict(int)
        for key, (name, b, _) in cur.items():
            got[name] += b - self.procs.get(key, (0, 0))[1]
        top = [n for n, b in sorted(got.items(), key=lambda x: -x[1]) if b >= size * 0.8][:2]
        return "、".join(top)

    # ---- 每分鐘 ----
    def tick(self):
        t = self.now()
        if t < self.t_tick:  # 時鐘被往回調
            self.t_tick = t
            self.t_flush = min(self.t_flush, t)
            self.roll.clear()
        elif t - self.t_tick > NAP:
            for v in self.vols:
                self.lose(v, "sleep", self.t_tick, t)
        if hour_start(t) != self.hour_ts:
            self._close_hour(t)
        delta = {}
        for v in self.vols:
            try:
                cur = self.api.disk_written(v)
                # 拔掉再插回來，計數器會從 0 開始
                delta[v] = cur - self.last[v] if cur >= self.last[v] else cur if v in self.offline else 0
                if v in self.offline or cur < self.last[v]:
                    self.lose(v, "counter", self.t_tick, t)
                self.offline.discard(v)
                self.last[v] = cur
            except OSError:                      # 外接硬碟被拔掉：這個磁碟先不算，其他照常
                delta[v] = 0
                self.offline.add(v)
                self.lose(v, "counter", self.t_tick, t)
            self.hour_bytes[v] += delta[v]
        self.hour_sec += min(t - self.t_tick, 2 * TICK)
        pages = self.api.pagefile_pages()
        out, self.pages = ((pages - self.pages) & 0xFFFFFFFF) * 4096, pages
        # 計入的量不超過同一分鐘那個磁碟實際寫入；超過的次數留作驗證
        real = delta.get(self.page_vol, 0)
        self.status["page_minutes"] += out > 20e6
        self.status["page_over"] += out > 20e6 and out > real * 1.1
        with self.lock:
            if out and real:
                self.track.add_known(self.page_vol, PAGEFILE, self.page_vol + ":\\pagefile.sys", min(out, real))
            self.track.check_open(t, self.file_size)
            self.track.settle(t, self.api.still_there)
            for v in self.vols:
                self.track.reconcile(v, delta[v] - (min(out, real) if v == self.page_vol else 0))
            for v, (since, _) in self.down.items():
                self.lose(v, "watch", since, t)
            hits, self.track.watch_hits = self.track.watch_hits, {}
            if self.track.big_found:
                self.wake.set()
        if hits:
            self.check_bigs(t, only=hits)
        self.roll.append((t, delta[self.sys]))
        while self.roll and self.roll[0][0] <= t - 3600:
            self.roll.popleft()
        cur = self.api.processes()
        for key, (name, b, _) in cur.items():
            d = b - self.procs.get(key, (0, 0))[1]
            if d > 0 and (key in self.procs or key[1] / 1e7 - win.EPOCH > self.t_start - 5):
                self.proc_hour[name] += d
        self.procs = cur
        self.t_tick = t
        self.check(t)
        if day_of(t) != self.day:
            try:
                self.store.prune(t, self.cfg["紀錄保留天數"])
            except sqlite3.OperationalError:
                pass                             # 明天再清
            self.day, self.own0 = day_of(t), (0, 0, 0)
            self.own_mark = (self.api.self_written(), time.process_time(), t)
        elif t - self.t_flush >= self.cfg["多久存檔一次_分鐘"] * 60:
            self.flush()

    def urgent(self):
        """大檔出現時立刻處理，不等下一分鐘。"""
        t = self.now()
        with self.lock:
            found, self.track.big_found = self.track.big_found, []
        for b in found:
            if "grown" in b:
                self.new_bigs.append((b["path"], b["vol"], b["size"], int(b["created"]), "Windows", int(t), b["fid"]))
                self.bigs[b["path"]] = dict(vol=b["vol"], size=b["size"], fid=b["fid"], state="here", place="", gone=None)
                self.alert("big", f"Windows 多佔用了 {b['vol']} 槽 {size_text(b['grown'])}",
                           f"記憶體不夠用時，Windows 會把 {b['path']} 變大當備用。現在是 {size_text(b['size'])}。\n這是先佔位子，不等於寫入了這麼多。", t,
                           "留意", "高，由 Windows 直接回報", "關掉用不到的程式或分頁。重開機後通常會縮小，不用自己刪。")
                continue
            who = self.who_uses(b["path"]) or b["prog"]
            guess = "" if who else self.busy_writers(b["size"])
            prog = who or (guess and guess + "（推測）")
            kind = "新的大檔" if b["new"] else "檔案一小時內暴增"
            origin = who + "（當時正開著這個檔）" if who else guess + "（推測，依當時輸出量）" if guess else "查不出來"
            self.new_bigs.append((b["path"], b["vol"], b["size"], int(b["created"]), prog, int(t), b["fid"]))
            self.bigs[b["path"]] = dict(vol=b["vol"], size=b["size"], fid=b["fid"], state="here", place="", gone=None)
            self.alert("big", f"{b['vol']} 槽出現{kind}：{size_text(b['size'])}",
                       f"路徑：{mask(b['path'])}\n大小：{size_text(b['size'])}（可能還在變大）\n"
                       f"哪個程式：{origin}\n建立時間：{clock(b['created'])}", t,
                       "留意", "檔案大小確定，程式是推估", "是你下載或匯出的就不用理會；不認得的話，先查清楚來源再決定要不要刪。")
        self.show()

    # ---- 警報 ----
    def once(self, kind, t, hours):
        if t - self.fired.get(kind, 0) < hours * 3600:
            return False
        self.fired[kind] = t
        return True

    def alert(self, kind, title, body, t, level="", trust="", todo=""):
        body += "".join(f"\n{k}：{v}" for k, v in (("建議", todo), ("嚴重程度", level), ("可信程度", trust)) if v)
        self.new_alerts.append((int(t), kind, title, body))
        self.pending.append(dict(title=title, body=body))

    def show(self):
        """同時只開一個視窗；全螢幕（遊戲、影片、簡報）或鎖定時先累積，之後一次看完。"""
        if self.pending and self.popup is not None and (self.pop_proc is None or self.pop_proc.poll() is not None) and not self.api.busy():
            try:
                self.pop_proc = self.popup(self.pending[-12:], seconds=int(self.cfg["通知停留_秒"]))
                self.pending = []
            except OSError as e:                 # 通知開不出來不能影響監測，下一分鐘再試
                self.status["popup"] = str(e)

    def top_text(self, n=3):
        with self.lock:
            rows = self.merged_sources()
        out = []
        rows = [r for r in rows if r[0] == self.sys and r[9] > 0]
        for _, name, ext, folder, _, _, top, prog, _, b, _ in rows[:n]:
            label = self.label(name, ext)
            out.append(f"・{label}：{size_text(b)}{'，程式 ' + prog if prog else ''}\n  {top or folder}")
        seen = sum(r[9] for r in rows)
        real = self.hour_bytes[self.sys] + self.base.get(self.sys, (0,))[0]
        if real > seen:
            out.append(f"這個整點小時實際寫入 {size_text(real)}，其中 {size_text(real - seen)} 不知道是誰寫的。")
        return "\n".join(out)

    def label(self, name, ext):
        return f"{name} 擴充功能「{self.exts.get(ext) or ext}」" if ext else name

    def today_c(self, t):
        d0 = day_start(t)
        saved = self.store.db.execute("SELECT COALESCE(SUM(bytes),0) FROM hour WHERE vol=? AND ts>=? AND ts<?",
                                      (self.sys, d0, self.hour_ts)).fetchone()[0]
        return saved + self.base.get(self.sys, (0,))[0] + self.hour_bytes[self.sys] + self.store.gap_bytes(self.sys, d0, int(t))

    def summary(self):
        """右下角圖示上的字。"""
        t = self.now()
        return (f"硬碟監測：監測中\n{self.disk_name} 今天寫入 {size_text(self.today_c(t))}\n"
                f"最近一小時 {size_text(sum(b for _, b in self.roll))}")

    def check(self, t):
        c = self.cfg
        rolling = sum(b for _, b in self.roll)
        if rolling > c["C槽一小時寫入警報_GB"] * GB and self.once("hour", t, 3):
            self.alert("hour", f"{self.disk_name} 最近一小時寫入偏多：{size_text(rolling)}",
                       f"警報線是每小時 {c['C槽一小時寫入警報_GB']:g} GB。可能的主要來源：\n{self.top_text()}", t,
                       "留意，偶爾一次對 SSD 影響很小", "總量是 Windows 實測，來源是推估", "正在下載、安裝或編譯就不用理會；每天都這樣再找原因。")
        if self.fired.get("day_of") != day_of(t):
            total = self.today_c(t)
            if total > c["C槽一天寫入警報_GB"] * GB:
                self.fired["day_of"] = day_of(t)
                self.alert("day", f"{self.disk_name} 今天已寫入 {size_text(total)}",
                           f"警報線是每天 {c['C槽一天寫入警報_GB']:g} GB。這一小時可能的主要來源：\n{self.top_text()}", t,
                           "留意，偶爾一天對 SSD 影響很小", "總量是 Windows 實測，來源是推估", "到「歷史紀錄」看今天的排行。連續很多天都超過，再考慮調整。")
        today = day_of(t)
        self.surged = {d: day for d, day in self.surged.items() if day == today}
        with self.lock:
            hits = self.track.surges(t, c["資料夾一小時暴增警報_GB"] * GB, self.surged)
        for folder, b in hits:
            self.surged[folder] = today
            self.alert("surge", f"資料夾一小時內變大 {size_text(b)}",
                       f"位置：{mask(folder)}\n這是很多檔案加起來的量（已扣掉刪除的）。\n同一個資料夾今天不會再提醒。", t,
                       "留意", "推估，從檔案變大算出來的", "確認這個資料夾是不是你正在用的程式。")
        s = self.smart
        if s:
            bad, hot = [], 0
            if s["warning"]:
                bad.append("SSD 自己回報有嚴重警告")
            if s["temp"] is not None and s["temp"] >= c["SSD溫度警報_攝氏"]:
                bad.append(f"溫度 {s['temp']}°C，偏高")
                hot = 1
            if s["spare"] <= s["spare_min"]:
                bad.append(f"備用空間剩 {s['spare']}%，已到底線")
            if s["used"] >= 90:
                bad.append(f"磨損已用 {s['used']}%")
            if s["errors"] > self.fired.get("errors_seen", 0):
                bad.append(f"資料錯誤累計 {s['errors']} 次")
                self.fired["errors_seen"] = s["errors"]
            if bad and self.once("smart", t, 24):
                self.alert("smart", "SSD 健康度需要注意", "\n".join(bad), t, "要處理" if len(bad) > hot else "留意", "高，SSD 自己回報",
                           "先備份重要資料，再到 SSD 廠商網站用檢測工具確認。" if len(bad) > hot else "檢查機殼散熱和灰塵。降溫後就沒事。")
        own = self.own_usage(t)
        if (own["written"] > 50e6 or own["rss"] > 150e6 or own["cpu"] > 0.03 * max(3600, own["sec"])) and self.once("self", t, 24):
            self.alert("self", "監測工具自己用量超標",
                       f"今天寫入 {size_text(own['written'])}，記憶體 {size_text(own['rss'])}，處理器 {own['cpu']:.0f} 秒。", t,
                       "輕微", "高", "通常是有大量檔案在變動（例如編譯程式）。每天都出現的話，請回報給作者。")
        self._watch_alert(t)
        self.show()

    def _watch_alert(self, t):
        with self.lock:
            down = [(v, *d) for v, d in self.down.items() if t - d[0] >= 300 and v not in self.told and v not in self.offline]
        for v, since, why in down:
            self.told.add(v)
            self.alert("error", f"{v} 槽看不到檔案變動", f"從 {clock(since)} 開始，查不出 {v} 槽是誰寫的。總寫入量照常記錄。\n原因：{why}", t,
                       "留意", "高", "程式會自己一直重試。過了很久還沒好，請重新開機。")

    # ---- 存檔 ----
    def own_usage(self, t):
        w0, c0, t0 = self.own_mark
        rss = next((v[2] for (pid, _), v in self.procs.items() if pid == os.getpid()), 0)
        return dict(written=self.own0[0] + self.api.self_written() - w0, cpu=self.own0[1] + time.process_time() - c0,
                    sec=self.own0[2] + t - t0, rss=rss)

    def merged_sources(self):
        """目前這一小時的來源排行（含重新啟動前的部分）。呼叫前要先拿 lock。"""
        rows = {}
        for vol, name, ext, folder, *r in self.base_src:
            rows[vol, name, ext or None, folder] = r
        for (vol, name, ext, folder), (b, rw, top, _, prog, freed, real, files) in self.track.hour.items():
            r = rows.setdefault((vol, name, ext, folder), [0, 0, "", "", 0, 0, []])
            files = sorted(r[6] + list(files.values()), key=lambda f: -f[1])
            rows[vol, name, ext, folder] = [r[0] + b, r[1] + rw, top or r[2], prog or r[3], r[4] + freed, r[5] + real, files[:KEEP_FILES]]
        return sorted(((*key, *v) for key, v in rows.items()), key=lambda r: (-r[9], -r[4], -r[5]))

    def _snapshot(self):
        with self.lock:
            rows, vis = self.merged_sources(), dict(self.track.visible)
        src = []
        for v in self.vols:
            mine = [r for r in rows if r[0] == v and r[1] != OTHER]
            rest = mine[KEEP_SRC:] + [r for r in rows if r[0] == v and r[1] == OTHER]
            for n, r in enumerate(mine[:KEEP_SRC]):
                ext = r[2]
                if ext and not self.exts.get(ext):
                    self.exts[ext] = ext_name(ext)
                files = [[p, b, int(t0), int(t1), who] for p, b, t0, t1, who in r[10] if b >= 1e6][:3]
                src.append((v, n, *r[1:10], json.dumps(files, ensure_ascii=False) if files else None))
            if rest:
                src.append((v, KEEP_SRC, OTHER, None, "", sum(r[4] for r in rest), sum(r[5] for r in rest), "", "", sum(r[8] for r in rest), sum(r[9] for r in rest), None))
        vols = {v: (self.hour_bytes[v] + self.base.get(v, (0, 0, 0))[0], vis.get(v, 0) + self.base.get(v, (0, 0, 0))[1],
                    int(self.hour_sec + self.base.get(v, (0, 0, 0))[2])) for v in self.vols}
        proc = defaultdict(int, self.base_proc)
        for n, b in self.proc_hour.items():
            proc[n] += b
        return dict(vols=vols, src=src, proc=dict(sorted(proc.items(), key=lambda x: -x[1])[:12]))

    def _close_hour(self, t):
        if not self.flush():
            return                               # 存不進去就先不換小時，下一分鐘再試，紀錄不會丟
        with self.lock:
            self.track.take_hour()
        self.hour_ts, self.hour_sec = hour_start(t), 0
        self.hour_bytes = dict.fromkeys(self.vols, 0)
        self.proc_hour.clear()
        self._load_base()

    def flush(self):
        """存檔。資料庫暫時不能寫（被鎖住、硬碟滿了）時保留在記憶體，下一分鐘再試。"""
        t = self.now()
        try:
            self._save(t)
        except sqlite3.OperationalError as e:
            self.save_fails += 1
            self.t_flush = t - self.cfg["多久存檔一次_分鐘"] * 60 + TICK / 2
            if self.save_fails == 10:
                self.alert("save", "紀錄存不進去", f"已經試了 10 次：{e}\n監測還在進行。請確認硬碟空間足夠。", t)
                self.show()
            return False
        self.save_fails = 0
        return True

    def _read_smart(self, t):
        """讀 SSD 健康資料。這次讀不到就沿用上次的，at 記下是什麼時候讀到的。"""
        new = self.api.smart(self.sys)
        self.smart = dict(new, at=int(t)) if new else self.smart

    def _save(self, t):
        self._read_smart(t)
        if hasattr(self, "own_mark"):            # 啟動途中已經查過
            self.check_bigs(t)
        with self.lock:                          # 存檔途中新發生的缺口要留到下一次
            data = self._payload(t)
            self.loss_dirty, self.old_losses = set(), []
        try:
            self.store.flush(**data)
        except BaseException:
            with self.lock:
                self.old_losses += data["losses"]
            raise
        self.bigs = {p: b for p, b in self.bigs.items() if b["state"] not in ENDED}
        self.big_changed.clear()
        self.new_alerts, self.new_bigs, self.new_gaps = [], [], []
        self.t_flush = t

    def _payload(self, t):
        """這次要存的全部內容。畫面要看最新數字時也用同一份，只是不存檔。"""
        hours = {self.hour_ts: self._snapshot()}
        own = self.own_usage(t) if hasattr(self, "own_mark") else None
        first = getattr(self, "cross0", None)          # 啟動途中還沒有
        cross = first and self.smart and dict(t0=first["t"], smart=self.smart["written"] - first["smart"], windows=sum(
            self.last[v] - first["disk"][v] for v in self.together(self.sys)))
        with self.lock:
            losses = self.old_losses + [(*self.losses[k], *k) for k in self.loss_dirty]
            down = {v: [int(d[0]), d[1]] for v, d in self.down.items()}
        kv = dict(state=dict(time=t, boot=self.api.boot_time(), bid=self.api.boot_id(), disk=self.last, smart=self.smart and self.smart["written"]),
                  fired=self.fired, surged=self.surged, exts=self.exts, smart_full=self.smart,
                  status=dict(self.status, started=self.t_start, down=down, cross=cross, offline=sorted(self.offline)), first=self.first, disks=self.disks)
        return dict(hours=hours, kv=kv, smart=self.smart, alerts=self.new_alerts, bigs=self.new_bigs, gaps=self.new_gaps,
                    own=own and (self.day, own["written"], own["cpu"], own["sec"], own["rss"]), losses=losses, now=t,
                    big_news=[(b["state"], b["place"], b["size"], b["gone"], b["fid"], p) for p in self.big_changed for b in [self.bigs[p]]])

    def peek(self):
        """給畫面看的最新數字：跟存檔的內容相同，但只放在記憶體。"""
        t = self.now()
        self._read_smart(t)
        return json.dumps(self._payload(t), ensure_ascii=False)

    def close(self):
        self.tick()
        self.flush()
        self.store.close()


def open_window():
    subprocess.Popen(command("app"), cwd=HERE, creationflags=0x08000020, close_fds=True)  # 0x20：畫面用一般優先權


def main():
    lock = win.single_instance()
    if not lock:
        return
    stop = win.Event("stop")
    stop.reset()  # 清掉以前留下的；要在啟動的一開始做，才不會漏掉啟動途中按的停止
    from popup import show
    from tray import Tray
    win.low_priority()
    m = Monitor(popup=show)
    save, saved, reload, peek, peeked = (win.Event(n) for n in ("save", "saved", "reload", "peek", "peeked"))
    live = win.Live()
    for v in m.vols:
        win.watch(v, m.on_files, m.on_overflow, m.on_error, m.on_back)
    # 圖示壞掉不影響監測；原因會存進紀錄
    tray = Tray(open_window, stop.set, lambda e: m.status.update(tray=str(e)))
    try:
        loop(m, tray, stop, save, saved, reload, peek, peeked, live)
    finally:
        tray.close()


def loop(m, tray, stop, save, saved, reload, peek, peeked, live):
    due = time.monotonic() + TICK
    while True:
        tray.en = lang.english(m.cfg[LANG])
        tray.say(lang.tr(m.summary(), tray.en))
        r = win.wait_any((stop, save, m.wake, reload, peek), due - time.monotonic())
        if r == 0:
            m.close()
            return
        if r == 1:
            m.tick()
            m.flush()
            saved.set()
        elif r == 2:
            time.sleep(1)  # 把同時出現的幾個大檔合成一次警報
            m.urgent()
        elif r == 3:
            m.reload()
            m.tick()
        elif r == 4:
            m.tick()
            live.put(m.peek())
            peeked.set()
        else:
            m.tick()
            due = max(due + TICK, time.monotonic() + 1)


def run():
    try:
        main()
    except Exception:  # noqa: BLE001 - 沒有視窗，錯誤要留下紀錄並告訴使用者
        msg = traceback.format_exc()
        (ROOT / "data").mkdir(exist_ok=True)
        (ROOT / "data" / "error.log").write_text(time.strftime("%Y-%m-%d %H:%M:%S\n") + msg, "utf-8")
        from popup import show
        show([dict(title="硬碟監測意外停止", body="錯誤紀錄在 data\\error.log\n" + msg[-600:])], report=False)
        sys.exit(1)


if __name__ == "__main__":
    run()
