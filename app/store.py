"""資料庫（SQLite）。每 30 分鐘才合併寫一次；超過保留天數自動清掉自己的舊紀錄。"""
import json
import sqlite3
import time

HOUR = 3600
SCHEMA = """
CREATE TABLE IF NOT EXISTS hour(ts INT, vol TEXT, bytes INT, visible INT, sec INT, PRIMARY KEY(ts,vol)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS src(ts INT, vol TEXT, n INT, name TEXT, ext TEXT, folder TEXT, bytes INT, rewrites INT,
  top TEXT, prog TEXT, freed INT DEFAULT 0, real INT, files TEXT, PRIMARY KEY(ts,vol,n)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS proc(ts INT, name TEXT, bytes INT, PRIMARY KEY(ts,name)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS smart(ts INTEGER PRIMARY KEY, written INT, used INT, temp INT, spare INT, errors INT, warning INT);
CREATE TABLE IF NOT EXISTS gap(t0 INT, t1 INT, vol TEXT, bytes INT);
CREATE TABLE IF NOT EXISTS loss(t0 INT, t1 INT, vol TEXT, why TEXT, PRIMARY KEY(t0,vol,why)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS alert(ts INT, kind TEXT, title TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS big(path TEXT PRIMARY KEY, vol TEXT, size INT, created INT, prog TEXT, seen INT,
  fid INT, state TEXT DEFAULT 'here', place TEXT DEFAULT '', gone INT);
CREATE TABLE IF NOT EXISTS self(day TEXT PRIMARY KEY, written INT, cpu REAL, sec REAL, rss INT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
"""
# 舊版資料庫沒有的欄位，開啟時補上
ADDED = {"src": {"freed": "INT DEFAULT 0", "real": "INT", "files": "TEXT"}, "big": {"fid": "INT", "state": "TEXT DEFAULT 'here'", "place": "TEXT DEFAULT ''", "gone": "INT"}}


def day_of(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def day_start(t):
    lt = time.localtime(t)
    return int(time.mktime((lt[0], lt[1], lt[2], 0, 0, 0, 0, 0, -1)))


def hour_start(t):
    """當地時間的整點。用當地午夜起算，時差不是整點的地區（例如印度）也對得上每日總量。"""
    return int(t - (t - day_start(t)) % HOUR)


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        for p in ("journal_mode=TRUNCATE", "synchronous=NORMAL", "temp_store=MEMORY", "cache_size=-1024"):
            self.db.execute("PRAGMA " + p)
        self.db.executescript(SCHEMA)
        for table, cols in ADDED.items():
            have = {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}
            for c, kind in cols.items():
                if c not in have:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {c} {kind}")

    def get(self, key, default=None):
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return json.loads(r[0]) if r else default

    def flush(self, hours, kv=(), smart=None, alerts=(), bigs=(), gaps=(), own=None, big_news=(), losses=(), now=None):
        """一次交易寫完全部。hours: {ts: dict(vols={vol:(bytes,visible,sec)}, src=[...], proc={...})}"""
        x = self.db.execute
        x("BEGIN IMMEDIATE")
        try:
            for ts, h in hours.items():
                for vol, (b, vis, sec) in h["vols"].items():
                    x("INSERT OR REPLACE INTO hour VALUES(?,?,?,?,?)", (ts, vol, b, vis, sec))
                x("DELETE FROM src WHERE ts=?", (ts,))
                x("DELETE FROM proc WHERE ts=?", (ts,))
                self.db.executemany("INSERT INTO src VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", [(ts, *r) for r in h["src"]])
                self.db.executemany("INSERT INTO proc VALUES(?,?,?)", [(ts, *r) for r in h["proc"].items()])
            for key, v in dict(kv).items():
                x("INSERT OR REPLACE INTO kv VALUES(?,?)", (key, json.dumps(v, ensure_ascii=False)))
            if smart:
                x("INSERT OR REPLACE INTO smart VALUES(?,?,?,?,?,?,?)",
                  (hour_start(now or time.time()), *[smart[c] for c in ("written", "used", "temp", "spare", "errors", "warning")]))
            self.db.executemany("INSERT INTO alert VALUES(?,?,?,?)", alerts)
            self.db.executemany("INSERT OR REPLACE INTO loss VALUES(?,?,?,?)", losses)
            self.db.executemany("INSERT INTO gap VALUES(?,?,?,?)", gaps)
            self.db.executemany(
                "INSERT INTO big(path,vol,size,created,prog,seen,fid) VALUES(?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET "
                "size=excluded.size,vol=excluded.vol,fid=excluded.fid,state='here',place='',gone=NULL,"
                "created=excluded.created,seen=excluded.seen,prog=CASE WHEN excluded.prog='' THEN prog ELSE excluded.prog END", bigs)
            self.db.executemany("UPDATE big SET state=?,place=?,size=?,gone=?,fid=? WHERE path=?", big_news)
            if own:
                x("INSERT OR REPLACE INTO self VALUES(?,?,?,?,?)", own)
            x("COMMIT")
        except BaseException:
            x("ROLLBACK")
            raise

    def prune(self, now, days):
        """只刪本工具自己資料庫裡的過期紀錄。"""
        old = int(now - days * 86400)
        self.db.execute("BEGIN IMMEDIATE")       # 中途失敗要還原，否則之後都存不進去
        try:
            self._prune(now, days, old)
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def _prune(self, now, days, old):
        for t in ("hour", "src", "proc", "alert"):
            self.db.execute(f"DELETE FROM {t} WHERE ts<?", (old,))
        self.db.execute("DELETE FROM smart WHERE ts<?", (int(now - 5 * 365 * 86400),))
        self.db.execute("DELETE FROM gap WHERE t1<?", (old,))
        self.db.execute("DELETE FROM loss WHERE t1<?", (old,))
        self.db.execute("DELETE FROM big WHERE seen<?", (old,))
        self.db.execute("DELETE FROM self WHERE day<?", (day_of(old),))

    def gap_bytes(self, vol, t0, t1):
        """監測關閉期間的寫入，按時間比例攤到 [t0, t1)。"""
        return int(sum(b * max(0, min(t1, e) - max(t0, s)) / max(1, e - s) for s, e, b in
                       self.db.execute("SELECT t0,t1,bytes FROM gap WHERE vol=? AND t1>? AND t0<?", (vol, t0, t1))))

    def total(self, vol, t0, t1):
        m = self.db.execute("SELECT COALESCE(SUM(bytes),0) FROM hour WHERE vol=? AND ts>=? AND ts<?", (vol, t0, t1)).fetchone()[0]
        return m, self.gap_bytes(vol, t0, t1)

    def close(self):
        self.db.close()
