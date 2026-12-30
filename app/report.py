"""從資料庫整理出畫面要用的數字。

三種可信程度：sure 系統或 SSD 直接回報；guess 從檔案變大推估，而且跟硬碟計數器對得上；unknown 不知道是誰。
"""
import json
import time
from collections import defaultdict
from contextlib import closing

import about
from about import KNOWN, OTHER
from monitor import ENDED, GB, LOSS, ROOT, clock, load_config, mask, size_text
from store import Store, day_start, hour_start
from tracker import PAGEFILE, RESERVED, classify, share

HM = "%H:%M"


def periods(kind, now):
    """[(起, 迄, 短標籤, 完整標籤)]，由舊到新。"""
    out = []
    if kind == "hour":
        h = hour_start(now)
        for i in range(47, -1, -1):
            s = h - i * 3600
            lt = time.localtime(s)
            out.append((s, s + 3600, f"{lt.tm_hour}時" if lt.tm_hour else f"{lt.tm_mon}/{lt.tm_mday}",
                        time.strftime("%m/%d %H:00", lt)))
        return out
    s = day_start(now)
    if kind == "week":
        s = day_start(s - time.localtime(s).tm_wday * 86400 + 7200)
    step, n = (7, 13) if kind == "week" else (1, 30)
    for i in range(n - 1, -1, -1):
        a, b = day_start(s - i * step * 86400 + 7200), day_start(s - (i - 1) * step * 86400 + 7200)
        lt = time.localtime(a)
        name = f"{lt.tm_mon}/{lt.tm_mday}"
        out.append((a, b, name, name + (" 起的一週" if kind == "week" else "")))
    return out


def rows_of(st, t0, vol=None):
    """每小時的來源紀錄，量都已經跟當時的硬碟計數器對過帳。舊版沒對過帳的，在這裡補做。"""
    where, args = ("vol=? AND ", (vol,)) if vol else ("", ())
    disk = {(ts, v): b for ts, v, b in st.db.execute(f"SELECT ts,vol,bytes FROM hour WHERE {where}ts>=?", (*args, t0))}
    hours = defaultdict(list)
    for r in st.db.execute(f"SELECT ts,vol,name,ext,folder,bytes,rewrites,top,prog,freed,real,files FROM src WHERE {where}ts>=?", (*args, t0)):
        hours[r[0], r[1]].append(list(r))
    out = []
    for key, rows in hours.items():
        old = [r for r in rows if r[10] is None]
        for r in old:                            # 舊版把分頁檔「變大」也當成寫入
            if r[2] == r[1] + ":" and RESERVED.match((r[7] or "").rpartition("\\")[2]):
                r[5] = 0
        sure = sum(r[5] for r in old if r[2] == PAGEFILE)
        rest = [r for r in old if r[2] != PAGEFILE]
        for r, n in zip(rest, share([r[5] for r in rest], max(0, disk.get(key, 0) - sure))):
            r[10] = n
        for r in rows:
            r[10] = r[5] if r[10] is None else r[10]
            if r[2] not in (PAGEFILE, OTHER) and r[4][1:2] == ":":         # 舊紀錄也用現在的名稱，例如「WindowsApps」其實是 Codex
                r[2] = classify((r[7] or "").rpartition("\\")[0] or r[4])[0]
            out.append(r)
    return out


def sources(rows, exts, limit=15):
    """同一個來源、同一個資料夾加總，由多到少。"""
    total = {}
    for ts, vol, name, ext, folder, b, rw, top, prog, freed, real, _ in rows:
        r = total.setdefault((name, ext, folder), [0, 0, 0, "", 0, set(), ts, ts])
        r[0] += real
        r[1] += rw
        r[2] += freed or 0
        if real >= r[4]:
            r[3], r[4] = top or r[3], real
        r[5].update(p for p in (prog or "").split("、") if p)
        r[6], r[7] = min(r[6], ts), max(r[7], ts)
    out = []
    for (name, ext, folder), (b, rw, freed, top, _, progs, t0, t1) in sorted(total.items(), key=lambda x: (-x[1][0], -x[1][1]))[:limit]:
        label = f"{name} 擴充功能「{exts.get(ext) or ext}」" if ext else name
        sure = "sure" if name == PAGEFILE else "guess"
        out.append(dict(name=label, folder=folder, bytes=b, rewrites=rw, prog="、".join(sorted(progs)), top=top, freed=min(freed, b), sure=sure,
                        last=clock(t1), ts=t1))
    return out


def groups(rows, exts, limit=20):
    """給畫面看的排行：同一個來源不管寫在幾個資料夾都合成一列，附白話說明和主要位置。"""
    total = {}
    for _, _, name, ext, folder, _, _, top, prog, freed, real, _ in rows:
        if not real:
            continue
        r = total.setdefault((name, ext), [0, 0, set(), {}])
        r[0] += real
        r[1] += min(freed or 0, real)
        r[2].update(p for p in (prog or "").split("、") if p)
        p = r[3].setdefault(folder, [0, top or folder, 0])
        p[0] += real
        if real > p[2]:
            p[1], p[2] = top or folder, real
    return [dict(name=f"{name} 擴充功能「{exts.get(ext) or ext}」" if ext else name, bytes=b, freed=freed, prog="、".join(sorted(progs)), about=about.source(name, ext),
                 places=[dict(path=mask(top), bytes=n) for n, top, _ in sorted(places.values(), key=lambda p: -p[0])[:5] if top])
            for (name, ext), (b, freed, progs, places) in sorted(total.items(), key=lambda x: -x[1][0])[:limit]]


def belongs(exe, name, prog):
    """這筆紀錄跟某個程式有沒有關係：當時正開著檔案，或檔案在它自己的資料夾。"""
    if exe == PAGEFILE:                          # 不屬於任何程式，由 Windows 直接回報
        return "Windows 自己回報的" if name == PAGEFILE else ""
    if exe in (prog or "").split("、"):
        return "當時開著這個檔"
    return "在它自己的資料夾" if name and KNOWN.get(exe.lower()) == name else ""


def programs(st, rows, t0, total):
    """各程式：可能寫進硬碟多少（推估），以及包含網路等等的總輸出（僅供工程師參考）。"""
    guess = defaultdict(int)
    names = {n for (n,) in st.db.execute("SELECT DISTINCT name FROM proc WHERE ts>=?", (t0,))}
    names.update(p for r in rows for p in (r[8] or "").split("、") if p)
    names.update(r[2] for r in rows if r[2] == PAGEFILE)
    for r in rows:
        for exe in {p for p in (r[8] or "").split("、") if p} or {e for e in names if belongs(e, r[2], "")}:
            guess[exe] += r[10]
    output = dict(st.db.execute("SELECT name,SUM(bytes) FROM proc WHERE ts>=? GROUP BY name", (t0,)))
    top = sorted(names, key=lambda n: (-guess[n], -output.get(n, 0)))[:12]
    top += [n for n in sorted(output, key=lambda n: -output[n])[:6] if n not in top]
    return [dict(name=n, about=about.source(n) if n == PAGEFILE else about.program(n), bytes=guess[n], output=output.get(n, 0), over=output.get(n, 0) > total) for n in top if guess[n] or output.get(n)]


def when(t0, t1):
    a, b = time.localtime(t0), time.localtime(t1)
    return clock(t0) + ("" if t1 - t0 < 60 else "～" + time.strftime(HM if a[:3] == b[:3] else "%m/%d %H:%M", b))


def program(exe, span, root=ROOT, live=False, now=None):
    """點開一個程式：可能是它寫的檔案、位置、時間，以及每小時跟整台電腦硬碟寫入量的對照。"""
    now = now or time.time()
    with closing(view(root, live)) as st:
        t0 = dict(spans(now)).get(span, day_start(now))
        files = {}
        for ts, vol, name, ext, folder, b, rw, top, prog, freed, real, detail in rows_of(st, t0):
            why = belongs(exe, name, prog)
            if not why or not real:
                continue
            left = real
            parts = json.loads(detail or "[]")
            for (path, _, a, z, who), n in zip(parts, share([p[1] for p in parts], real)):
                left -= n
                if not n or who and exe not in who.split("、"):
                    continue
                f = files.setdefault(path, [0, a, z, "", True])
                f[:] = f[0] + n, min(f[1], a), max(f[2], z), "當時開著這個檔" if who else f[3] or why, f[4]
            if left >= 1e6 or left == real:      # 沒有逐檔紀錄的部分，只知道是哪個小時、哪個資料夾
                f = files.setdefault("*" + folder, [0, ts, ts + 3600, "", top or ""])
                f[:] = f[0] + left, min(f[1], ts), max(f[2], ts + 3600), f[3] or why, top or f[4]
        rows = sorted(files.items(), key=lambda x: -x[1][0])[:30]
        out = dict(st.db.execute("SELECT ts,bytes FROM proc WHERE name=? AND ts>=?", (exe, t0)))
        disk = dict(st.db.execute("SELECT ts,SUM(bytes) FROM hour WHERE ts>=? GROUP BY ts", (t0,)))
        busy = max(out, key=out.get, default=None)
        return dict(name=exe, span=span, output=sum(out.values()), disk=sum(disk.values()),
                    busiest=busy and dict(time=when(busy, busy + 3600), output=out[busy], disk=disk.get(busy, 0)),
                    files=[dict(path=mask(p.lstrip("*")), bytes=b, time=when(a, z), ts=a, why=why, exact=not p.startswith("*"),
                                top=mask(top) if isinstance(top, str) else "") for p, (b, a, z, why, top) in rows])


def big_files(st):
    out = []
    for path, size, created, prog, state, place, gone in st.db.execute(
            "SELECT path,size,created,prog,state,place,gone FROM big ORDER BY MAX(created,COALESCE(gone,0)) DESC LIMIT 40"):
        out.append(dict(path=mask(path), size=size, created=clock(created), prog=prog or "查不出來", state=state or "here",
                        place=mask(place or ""), gone=clock(gone) if gone else "", freed=size if state in ENDED else 0))
    return out


def life(st, smart, cfg, now):
    """照最近 30 天的平均速度，估計多久到達保固寫入量。資料不到 7 天、或沒設定保固值就不估，避免誤導。"""
    if not smart:
        return None
    limit = cfg["SSD保固寫入量_TB"] * 1e12
    r = st.db.execute("SELECT ts,written FROM smart WHERE ts>=? ORDER BY ts LIMIT 1", (int(now - 30 * 86400),)).fetchone()
    span = (now - r[0]) / 86400 if r else 0
    if not limit or span < 7:
        return dict(ready=False, set=bool(limit), span=span)
    left, rate = limit - smart["written"], max(0, smart["written"] - r[1]) / span
    days = left / rate if rate and left > 0 else 0
    years = days / 365
    text = "已超過" if left <= 0 else "10 年以上" if not days or years > 10 else f"約 {years:.0f} 年" if years >= 2 else f"約 {max(1, round(days / 30)):.0f} 個月"
    return dict(ready=True, set=True, rate=rate, span=span, days=days, over=left <= 0, text=text)


def view(root, live):
    """要給畫面看的資料庫。監測中：把硬碟上的複製到記憶體，再加上還沒存檔的最新數字；全程不寫硬碟。"""
    st = Store(root / "data" / "monitor.db")
    if not live:
        return st
    fresh = live() if callable(live) else None
    if not fresh:
        return st
    copy = Store(":memory:")
    st.db.backup(copy.db)
    st.close()
    d = json.loads(fresh)
    d["hours"] = {int(k): h for k, h in d["hours"].items()}
    copy.flush(**d)
    return copy


def collect(root=ROOT, live=False, now=None):
    """live：False 沒在監測；True 監測中但只看存檔；也可以給一個函式，回傳監測程式目前的最新數字。"""
    now = now or time.time()
    (root / "data").mkdir(exist_ok=True)
    with closing(view(root, live)) as st:
        return _collect(st, load_config(root), root, bool(live), now)


def spans(now):
    today = day_start(now)
    return [("今天", today), ("最近 7 天", today - 6 * 86400), ("最近 30 天", today - 29 * 86400)]


def cover(st, vol, a, b, first, now):
    """這段時間有多少比例有資料：監測到的、關閉期間補算的、電腦睡眠的都算。還沒開始監測之前回傳 None。"""
    a, b = max(a, first), min(b, now)
    if b <= a:
        return None
    q, clip = st.db.execute, "SELECT COALESCE(SUM(MIN(t1,?)-MAX(t0,?)),0) FROM "
    sec = q("SELECT COALESCE(SUM(sec),0) FROM hour WHERE vol=? AND ts>=? AND ts<?", (vol, hour_start(a), b)).fetchone()[0]
    sec += q(clip + "gap WHERE vol=? AND t1>? AND t0<?", (b, a, vol, a, b)).fetchone()[0]
    sec += q(clip + "loss WHERE why='sleep' AND vol=? AND t1>? AND t0<?", (b, a, vol, a, b)).fetchone()[0]
    return min(1, sec / (b - a))


def recent(rows, least):
    """去掉還沒開始監測、全空的前半段，至少留 least 格。"""
    first = next((i for i, r in enumerate(rows) if r["m"] or r["g"]), len(rows))
    return rows[min(first, len(rows) - least):]


def usual(days):
    """平常一天寫多少：今天以外、大半天都有紀錄的日子平均。不到 2 天就不說。"""
    full = [r["m"] + r["g"] for r in days[:-1] if (r["c"] or 0) >= .5]
    return sum(full) / len(full) if len(full) > 1 else None


def losses(st, t0):
    """資料不完整的時段，新的在前。"""
    return [dict(vol=v, why=LOSS.get(why, why), kind=why, time=when(a, b), minutes=max(1, round((b - a) / 60))) for a, b, v, why in
            st.db.execute("SELECT t0,t1,vol,why FROM loss WHERE t1>=? ORDER BY t0 DESC LIMIT 60", (t0,))]


def cross(status, now):
    """同一段時間，Windows 記的寫入量和 SSD 自己記的互相核對。不到 1 小時或寫太少就不比。"""
    c = status.get("cross")
    if not c or now - c["t0"] < 3600 or c["smart"] < GB:
        return None
    return dict(since=clock(c["t0"]), smart=c["smart"], windows=c["windows"], ratio=c["windows"] / c["smart"])


def verdict(d, cfg):
    """首頁第一句話：現在好不好、為什麼、要做什麼。level：ok 正常、watch 留意、act 要處理、none 不知道。"""
    s, notes, level, do = d["smart"], [], "ok", []

    def add(to, note, what=""):
        nonlocal level
        order = ("ok", "watch", "act")
        level = max(level, to, key=order.index)
        notes.append(note)
        if what and what not in do:
            do.append(what)
    backup = "先備份重要資料，再到 SSD 廠商網站用檢測工具確認。"
    if s:
        if s["warning"]:
            add("act", "SSD 自己回報有嚴重警告。", backup)
        if s["spare"] <= s["spare_min"]:
            add("act", f"SSD 的備用空間只剩 {s['spare']}%。", backup)
        if s["errors"]:
            add("act", f"SSD 回報有 {s['errors']} 次資料錯誤。", backup)
        if s["used"] >= 90:
            add("watch", f"SSD 回報已磨損 {s['used']}%，但不代表馬上會壞。", "確認重要資料有備份，開始留意新的 SSD。")
        if s["temp"] is not None and s["temp"] >= cfg["SSD溫度警報_攝氏"]:
            add("watch", f"SSD 溫度 {s['temp']}°C，偏高。", "檢查機殼散熱和灰塵。")
    if d["today"] > cfg["C槽一天寫入警報_GB"] * GB:
        add("watch", f"今天寫入 {size_text(d['today'])}，超過你設的 {cfg['C槽一天寫入警報_GB']:g} GB。",
            "到「歷史紀錄」看是誰寫的。正在下載、安裝或編譯就不用理會。")
    if d["down"]:
        add("watch", "、".join(d["down"]) + " 槽目前查不出是誰寫的，總寫入量照常記錄。", "程式會自己重試。過了很久還沒好，請重新開機。")
    if d["offline"]:
        add("watch", "、".join(d["offline"]) + " 槽目前讀不到，可能是外接硬碟拔掉了。", "是你自己拔的就不用理會。")
    if not d["live"]:
        title = "監測沒有在執行"
        do.insert(0, "按右上角「開始監測」。")
        notes.insert(0, f"下面是 {d['saved']} 以前的資料。")
        level = level if level == "act" else "none"
    else:
        title = {"ok": "目前一切正常", "watch": "有地方要留意", "act": "請盡快處理"}[level]
    if not s:
        notes.append("這顆硬碟沒有提供健康資料（外接硬碟和 SATA 硬碟常見），所以健康狀況未知，不代表有問題。")
        if level == "ok":
            title = "寫入量正常，健康狀況未知"
    elif level == "ok":
        notes.append("SSD 沒有回報任何問題，今天的寫入量也在範圍內。")
    return dict(level=level, title=title, notes=notes, do=do or ["不用做任何事。"])


def _collect(st, cfg, root, live, now):
    state = st.get("state")
    if not state:
        return None
    disks = st.get("disks") or [dict(vol="C", ssd=True, system=True), dict(vol="D", ssd=False, system=False)]
    vols, system = [d["vol"] for d in disks], disks[0]["vol"]
    exts, smart, first = st.get("exts", {}), st.get("smart_full"), st.get("first", state["time"])
    charts = {}
    for vol in vols:
        charts[vol] = {}
        for kind, least in (("hour", 24), ("day", 7), ("week", 4)):
            charts[vol][kind] = recent([dict(x=s, full=f, m=m, g=g, c=cover(st, vol, a, b, first, now)) for a, b, s, f in periods(kind, now)
                                        for m, g in [st.total(vol, a, b)]], least)
    today, src, group, seen, procs = day_start(now), {}, {}, {}, {}
    rows = rows_of(st, today - 29 * 86400)
    for name, t0 in spans(now):
        part, whole = [r for r in rows if r[0] >= hour_start(t0)], 0
        for vol in vols:
            mine = [r for r in part if r[1] == vol]
            tot = st.db.execute("SELECT COALESCE(SUM(bytes),0) FROM hour WHERE vol=? AND ts>=?", (vol, t0)).fetchone()[0]
            src[f"{vol}|{name}"] = sources(mine, exts)
            group[f"{vol}|{name}"] = groups(mine, exts)
            sure = sum(r[10] for r in mine if r[2] == PAGEFILE)
            seen[f"{vol}|{name}"] = tot, min(tot, sum(r[10] for r in mine)), min(tot, sure)
            whole += tot
        procs[name] = dict(rows=programs(st, part, t0, whole), disk=whole)
    status = st.get("status", {})
    own = st.db.execute("SELECT day,written,cpu,sec,rss FROM self ORDER BY day DESC LIMIT 7").fetchall()
    d = dict(
        now=clock(now), live=live, fresh=now - state["time"] < 120, saved=clock(state["time"]), status=status, smart=smart,
        down=sorted(status.get("down", {})), offline=status.get("offline", []), cross=cross(status, now), losses=losses(st, today - 6 * 86400),
        cover=cover(st, system, today, today + 90000, first, now),
        life=life(st, smart, cfg, now), tbw=cfg["SSD保固寫入量_TB"],
        today=sum(st.total(system, today, today + 90000)), since=clock(first), first_day=first > today,
        limits=dict(hour=cfg["C槽一小時寫入警報_GB"], day=cfg["C槽一天寫入警報_GB"]),
        charts=charts, sources=src, groups=group, usual=usual(charts[system]["day"]), seen=seen, procs=procs,
        alerts=[dict(t=clock(t), title=a, body=b) for t, a, b in
                st.db.execute("SELECT ts,title,body FROM alert ORDER BY ts DESC LIMIT 30")],
        big=big_files(st), disks=disks, data_disk=root.drive,
        own=[dict(day=d, written=w, cpu=c, sec=s, rss=r) for d, w, c, s, r in own])
    if smart:
        old = now - smart.get("at", state["time"]) > 2 * 3600 if live else False
        d["smart_old"] = clock(smart["at"]) if old else None
    d["verdict"] = verdict(d, cfg)
    return d
