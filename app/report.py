"""從資料庫整理出畫面要用的數字。"""
import time
from contextlib import closing

from monitor import ENDED, ROOT, clock, load_config, mask
from store import Store, day_start, hour_start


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


def sources(st, vol, t0, exts):
    rows = st.db.execute(
        "SELECT name,ext,folder,SUM(bytes),SUM(rewrites),MAX(prog),top,SUM(freed),MAX(bytes) FROM src WHERE vol=? AND ts>=? "
        "GROUP BY name,ext,folder ORDER BY SUM(bytes) DESC, SUM(rewrites) DESC", (vol, t0)).fetchall()
    out = []
    for name, ext, folder, b, rw, prog, top, freed, _ in rows[:15]:
        label = f"{name} 擴充功能「{exts.get(ext) or ext}」" if ext else name
        out.append(dict(name=label, folder=folder, bytes=b, rewrites=rw, prog=prog or "", top=top or "", freed=min(freed or 0, b)))
    return out


def big_files(st):
    out = []
    for path, size, created, prog, state, place, gone in st.db.execute(
            "SELECT path,size,created,prog,state,place,gone FROM big ORDER BY MAX(created,COALESCE(gone,0)) DESC LIMIT 40"):
        out.append(dict(path=mask(path), size=size, created=clock(created), prog=prog or "查不出來", state=state or "here",
                        place=mask(place or ""), gone=clock(gone) if gone else "", freed=size if state in ENDED else 0))
    return out


def life(st, smart, cfg, now):
    """照最近 30 天的平均速度，估計多久到達保固寫入量。資料不到 3 天就不估，避免誤導。"""
    if not smart:
        return None
    left = cfg["SSD保固寫入量_TB"] * 1e12 - smart["written"]
    r = st.db.execute("SELECT ts,written FROM smart WHERE ts>=? ORDER BY ts LIMIT 1", (int(now - 30 * 86400),)).fetchone()
    span = (now - r[0]) / 86400 if r else 0
    if span < 3:
        return dict(ready=False)
    rate = max(0, smart["written"] - r[1]) / span
    return dict(ready=True, rate=rate, span=span, days=left / rate if rate and left > 0 else 0, over=left <= 0)


def collect(root=ROOT, live=False, now=None):
    now = now or time.time()
    (root / "data").mkdir(exist_ok=True)
    with closing(Store(root / "data" / "monitor.db")) as st:
        return _collect(st, load_config(root), root, live, now)


def recent(rows, least):
    """去掉還沒開始監測、全空的前半段，至少留 least 格。"""
    first = next((i for i, r in enumerate(rows) if r["m"] or r["g"]), len(rows))
    return rows[min(first, len(rows) - least):]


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
            charts[vol][kind] = recent([dict(x=s, full=f, m=m, g=g) for a, b, s, f in periods(kind, now)
                                        for m, g in [st.total(vol, a, b)]], least)
    today = day_start(now)
    spans = {"今天": today, "最近 7 天": today - 6 * 86400, "最近 30 天": today - 29 * 86400}
    src, seen = {}, {}
    for vol in vols:
        for name, t0 in spans.items():
            src[f"{vol}|{name}"] = sources(st, vol, t0, exts)
            seen[f"{vol}|{name}"] = st.db.execute(
                "SELECT COALESCE(SUM(bytes),0),COALESCE(SUM(visible),0) FROM hour WHERE vol=? AND ts>=?", (vol, t0)).fetchone()
    procs = {n: st.db.execute("SELECT name,SUM(bytes) FROM proc WHERE ts>=? GROUP BY name ORDER BY 2 DESC LIMIT 10", (t0,)).fetchall()
             for n, t0 in spans.items()}
    own = st.db.execute("SELECT day,written,cpu,sec,rss FROM self ORDER BY day DESC LIMIT 7").fetchall()
    return dict(
        now=clock(now), live=live, saved=clock(state["time"]), status=st.get("status", {}), smart=smart,
        life=life(st, smart, cfg, now), tbw=cfg["SSD保固寫入量_TB"],
        today=sum(st.total(system, today, today + 90000)), since=clock(first), first_day=first > today,
        limits=dict(hour=cfg["C槽一小時寫入警報_GB"], day=cfg["C槽一天寫入警報_GB"]),
        charts=charts, sources=src, seen=seen, procs=procs,
        alerts=[dict(t=clock(t), title=a, body=b) for t, a, b in
                st.db.execute("SELECT ts,title,body FROM alert ORDER BY ts DESC LIMIT 30")],
        big=big_files(st), disks=disks, data_disk=root.drive,
        own=[dict(day=d, written=w, cpu=c, sec=s, rss=r) for d, w, c, s, r in own])
