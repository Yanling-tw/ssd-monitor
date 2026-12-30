"""把檔案變動通知換算成「誰寫了多少」，並找出大檔與暴增的資料夾。純運算，不碰硬碟。

檔案變大不等於真的寫進硬碟（可能只是預留空間，或寫完馬上刪掉）。所以每分鐘跟硬碟計數器對帳：
同一段時間硬碟沒有寫那麼多，超出的部分就不列入。對得上的量也仍然是「推估」。
"""
import re
from collections import OrderedDict, defaultdict, deque
from functools import lru_cache

ADDED, REMOVED, MODIFIED, RENAMED_OLD, RENAMED_NEW = 1, 2, 3, 4, 5
EXT_ID = re.compile(r"\\(?:chrome-extension_|(?:local|sync|managed) extension settings\\|dnr extension rules\\|extensions\\|ext\\)([a-p]{32})", re.I)
SITE = re.compile(r"\\(?:https?|file)_[^\\]*", re.I)
APPS = [(re.compile(p, re.I), n) for p, n in (
    (r"\\google\\chrome\\", "Chrome"), (r"\\microsoft\\edge(webview)?\\", "Edge"),
    # 只認程式自己的資料夾；使用者剛好取名 claude、codex 的專案資料夾不算
    (r"\\\.antigravity[^\\]*\\|\\\.gemini\\antigravity[^\\]*\\|\\appdata\\(local|roaming)\\(programs\\)?antigravity[^\\]*\\", "Antigravity"),
    (r"\\\.claude\\|\\appdata\\(local|roaming)\\(programs\\)?(anthropic)?claude(-data|-3p)?\\|\\(packages|windowsapps)\\claude_", "Claude"),
    (r"\\\.codex\\|\\appdata\\(local|roaming)\\(programs\\|openai\\)?codex\\|\\(packages|windowsapps)\\openai\.codex_", "Codex"),
    (r"\\([\w]+-)?target[^\\]*\\(.*\\)?(debug|release)\\", "編譯產生的檔案"), (r"\\steam\\", "Steam"),
    (r"\\mozilla\\firefox\\", "Firefox"), (r"\\bravesoftware\\", "Brave"), (r"\\appdata\\(local|roaming)\\discord\\", "Discord"),
    (r"\\appdata\\local\\line\\", "LINE"), (r"\\appdata\\(local|roaming)\\spotify\\|\\spotifyab\.", "Spotify"),
    (r"\\telegram desktop\\", "Telegram"), (r"\\microsoft\\onedrive\\|^.:\\users\\[^\\]+\\onedrive[^\\]*\\", "OneDrive"),
    (r"\\appdata\\(local|roaming)\\dropbox\\|^.:\\users\\[^\\]+\\dropbox\\", "Dropbox"),
    (r"\\appdata\\roaming\\code\\|\\users\\[^\\]+\\\.vscode\\|\\microsoft vs code\\", "VS Code"),
    (r"\\epic games\\|\\epicgameslauncher\\", "Epic Games"), (r"\\appdata\\local\\(docker|wsl)\\|\\canonicalgrouplimited", "Docker／WSL"),
    (r"\\npm-cache\\|\\pip\\cache\\|\\node_modules\\|\\\.cargo\\|\\\.nuget\\", "開發套件"), (r"^.:\\users\\[^\\]+\\downloads\\", "下載資料夾"),
    (r"\\microsoft\\windows defender\\", "Windows 防毒（Defender）"), (r"\\microsoft\\search\\data\\", "Windows 搜尋索引"),
    (r"\\kaspersky lab\\", "卡巴斯基"), (r"\\google\\drivefs\\", "Google 雲端硬碟"),
    (r"^.:\\windows\\softwaredistribution\\|\\usoprivate\\", "Windows 更新"),
    (r"^.:\\system volume information\\", "Windows 還原點"), (r"\\appdata\\roaming\\microsoft\\windows\\", "Windows 個人設定（含桌布）"),
    (r"\\appdata\\local\\temp\\|^.:\\windows\\temp\\", "暫存區"), (r"^.:\\windows\\", "Windows 系統"))]
# 這幾個檔由 Windows 直接管理：變大只是預留空間，不是寫入。分頁檔真正寫了多少，另外由系統計數器得知
RESERVED = re.compile(r"^(pagefile|swapfile|hiberfil)\.sys$", re.I)
PAGEFILE = "Windows 分頁檔（記憶體不夠用時寫入）"
KEEP_FILES = 5                       # 每個來源記住寫最多的幾個檔案
PATIENCE = 3                         # 檔案變大後，最多等硬碟計數器幾分鐘
CARRY = 10                           # 反過來：硬碟先寫、幾分鐘內才收到檔案通知，也算對得上


def share(want, have):
    """把 have 分給各個需求，小的先滿足。大得離譜的（多半是預留空間）排最後，不會擠掉別人。"""
    got, left = [0] * len(want), have
    for n, i in enumerate(sorted(range(len(want)), key=want.__getitem__)):
        got[i] = max(0, min(want[i], left // (len(want) - n)))
        left -= got[i]
    return got


@lru_cache(4096)
def classify(folder):
    """資料夾 → (來源名稱, 擴充功能代號, 彙整後的資料夾)。網站名稱會被遮掉，不留瀏覽痕跡。"""
    folder = SITE.sub(r"\\（網站資料）", folder)
    parts, probe = folder.split("\\"), folder + "\\"
    low = [p.lower() for p in parts]
    depth = 5
    if "user data" in low:
        depth = low.index("user data") + 4
    elif len(low) > 3 and low[1] == "users" and low[3] == "appdata":
        depth = 7
    elif len(low) > 1 and low[1] in ("windows", "programdata", "program files", "program files (x86)"):
        depth = 4
    m = EXT_ID.search(probe)
    if m:
        depth = max(depth, probe[:m.end()].count("\\") + 1)
    short = "\\".join(parts[:depth])
    for rx, name in APPS:
        if rx.search(probe):
            return name, m and m[1].lower(), short
    if len(parts) == 1:
        return parts[0][0].upper() + " 槽最外層的檔案", None, short
    at = 1
    if low[1:2] == ["users"]:
        at = 5 if low[3:4] == ["appdata"] else 3
    elif low[1:2] in (["programdata"], ["program files"], ["program files (x86)"]):
        at = 2
    at = min(at, len(parts) - 1)
    more = at + 1 < len(parts)
    if low[at] in ("windowsapps", "packages") and more:      # 市集程式：OpenAI.Codex_26.1_x64__abc → Codex
        name = parts[at + 1].partition("_")[0].rpartition(".")[2] or parts[at + 1]
    elif low[at] == "microsoft" and more:                    # 只寫 Microsoft 看不出是什麼
        name = "Microsoft " + parts[at + 1]
    else:
        name = parts[at + 1] if low[at] == "programs" and more else parts[at]
    return name, m and m[1].lower(), short


class _File:
    __slots__ = ("size", "folder", "marks", "new", "alerted", "probed", "prog", "wrote", "since")

    def __init__(self, size, folder, new):
        self.size, self.folder, self.new = size, folder, new
        self.marks, self.alerted, self.probed, self.prog = (), False, False, ""
        self.since = (-1, 0, 0)   # (第幾個小時, 這小時變大多少, 第一次看到的時間)
        self.wrote = 0      # 監測期間看到它寫了多少；刪掉時就是「寫完又刪掉」的量


class Tracker:
    """marks 是 ((分鐘, 位元組), …)：這個檔最近一小時各分鐘寫了多少，刪檔時用來扣回淨增量。"""

    def __init__(self, big_bytes, probe=lambda path: "", max_files=60000, system="C"):
        self.big, self.probe, self.max_files, self.system = big_bytes, probe, max_files, system
        self.files = OrderedDict()
        self.buckets = defaultdict(lambda: defaultdict(int))  # 分鐘 → {(磁碟, 資料夾): 淨增}
        self.hour = {}      # (磁碟, 來源, 擴充代號, 資料夾) → [變大的量, 內容更新次數, 最大檔, 最大檔的量, 當時開著檔的程式, 已刪除的量, 對得上硬碟計數器的量, {路徑: [遮過網址的路徑, 量, 起, 迄, 程式]}]
        self.pend = defaultdict(lambda: deque([{}], PATIENCE))   # 磁碟 → 最近幾分鐘還沒對帳的 {來源: [量, 其中已刪除]}
        self.spare = defaultdict(lambda: deque(maxlen=CARRY))    # 磁碟 → 最近幾分鐘硬碟寫了、還沒有檔案認領的量
        self.turn = 0       # 第幾個小時
        self.probes = 0     # 這一分鐘查了幾次「誰開著」，避免查太多
        self.visible = defaultdict(int)
        self.big_found = []
        self.folders = {}
        self.gone = OrderedDict()   # 剛消失的檔 → (檔案, 路徑, 時間)。移到別的資料夾也會先收到「刪除」，要等一下才能確定
        self.watched = set()        # 列在「最近的大檔」裡的檔 (磁碟, 檔案代號)
        self.watch_hits = {}        # 其中有動靜的 → (時間, 當時大小)
        self.young = OrderedDict()  # 剛建立、還沒看到大小的檔（可能正被程式開著慢慢寫）

    def event(self, vol, act, name, size, fid, created, now):
        path = f"{vol}:\\{name}"
        if RESERVED.match(name):
            f = self.files.get((vol, fid))
            if f is None:
                self.files[vol, fid] = _File(size if now - created >= 60 else 0, vol + ":", False)
                return
            if size - f.size >= self.big:
                self.big_found.append(dict(path=path, size=size, created=created, new=False, vol=vol, prog="", fid=fid, grown=size - f.size))
            f.size = size
            return
        folder = path.rpartition("\\")[0]
        folder = self.folders.setdefault(folder, folder)
        key = vol, fid
        f = self.files.get(key)
        if act in (REMOVED, RENAMED_OLD) and key in self.watched:
            self.watch_hits[key] = now, max(size, f.size if f else 0)
        if act == REMOVED:
            if f:
                marks = f.marks
                self._uncount(vol, f)
                f.marks = marks
                del self.files[key]
                if f.wrote:
                    self.gone[key] = f, path, now
                    if len(self.gone) > 20000:
                        self._freed(*self.gone.popitem(last=False))
            return
        if act == RENAMED_OLD:
            return
        if f is None and key in self.gone:  # 其實是移動：接回原本的紀錄，不重複算寫入
            f = self.files[key] = self.gone.pop(key)[0]
            for minute, b in f.marks:
                if minute > now // 60 - 60 and not f.alerted:
                    self.buckets[minute][vol, folder] += b
        if f is None:
            # 剛建立的檔從 0 算起；早就存在的檔（移動、硬連結、第一次看到）只記下目前大小，不算寫入
            fresh = (act == ADDED and size == 0) or now - created < 60
            f = self.files[key] = _File(0 if fresh else size, folder, fresh)
            if len(self.files) > self.max_files:
                self.files.popitem(last=False)
            if fresh and size == 0:
                self.young[key] = [path, created, now, 0]
                if len(self.young) > 500:
                    self.young.popitem(last=False)
        else:
            self.files.move_to_end(key)
        f.folder = folder
        grown = size - f.size
        shrunk, f.size = grown < 0, size
        if grown > 0:
            self._count(vol, f, path, grown, now)
        elif act == MODIFIED and size and (shrunk or grown == 0):
            self._row(vol, folder)[1] += 1
        if size >= self.big and not f.alerted and (f.new or sum(b for _, b in f.marks) >= self.big):
            f.alerted = True
            self._uncount(vol, f)  # 已單獨警報，不再算進資料夾暴增
            self.big_found.append(dict(path=path, size=size, created=created, new=f.new, vol=vol, prog=f.prog, fid=fid))
            self.watched.add(key)

    def _row(self, vol, folder):
        src, ext, short = classify(folder)
        return self.hour.setdefault((vol, src, ext, short), [0, 0, "", 0, "", 0, 0, {}])

    def _freed(self, key, item):
        f, vol = item[0], key[0]
        self._row(vol, f.folder)[5] += f.wrote
        left, src = f.wrote, (vol, *classify(f.folder))
        for gen in reversed(self.pend[vol]):   # 已經刪掉的最後才對帳：可能還沒寫進硬碟就沒了
            p = gen.get(src)
            if p and left:
                n = min(left, p[0] - p[1])
                p[1] += n
                left -= n

    def reconcile(self, vol, written):
        """每分鐘一次：written 是這分鐘硬碟真正寫了多少，分給檔案變大的來源。"""
        self.probes = 0
        gens, spare = self.pend[vol], self.spare[vol]
        spare.append(max(0, written))
        for part in (0, 1):                    # 先算還在的檔，再算已刪除的
            for gen in gens:
                keys = [s for s, p in gen.items() if (p[1] if part else p[0] - p[1]) > 0]
                want = [gen[s][1] if part else gen[s][0] - gen[s][1] for s in keys]
                have = sum(spare)
                if not have or not keys:
                    continue
                for s, n in zip(keys, share(want, have)):
                    gen[s][0] -= n
                    gen[s][1] -= n * part
                    self.hour.setdefault(s, [0, 0, "", 0, "", 0, 0, {}])[6] += n
                    for i in range(len(spare)):
                        used = min(n, spare[i])
                        spare[i] -= used
                        n -= used
        gens.append({})                        # 太久沒對上的自動丟掉

    def settle(self, now, still_there=lambda vol, fid: False):
        """消失超過 5 秒還沒在別處出現，才算真的刪除。大一點的檔再確認是不是還有另一個名字（硬連結）。"""
        for key, item in list(self.gone.items()):
            if now - item[2] < 5:
                break
            del self.gone[key]
            if item[0].wrote < 1e7 or not still_there(*key):
                self._freed(key, item)

    def _count(self, vol, f, path, grown, now):
        minute = int(now // 60)
        if not f.alerted:
            marks = [m for m in f.marks if m[0] > minute - 60]
            if marks and marks[-1][0] == minute:
                marks[-1] = (minute, marks[-1][1] + grown)
            else:
                marks.append((minute, grown))
            f.marks = tuple(marks)
            self.buckets[minute][vol, f.folder] += grown
        self.visible[vol] += grown
        f.wrote += grown
        row = self._row(vol, f.folder)
        row[0] += grown
        p = self.pend[vol][-1].setdefault((vol, *classify(f.folder)), [0, 0])
        p[0] += grown
        mine = max(grown, sum(b for _, b in f.marks))
        if mine > row[3]:
            row[2], row[3] = SITE.sub(r"\\（網站資料）", path), mine
        # 系統槽每個資料夾每小時查一次「誰開著這個檔」；其他磁碟只在大檔時查，避免干擾編譯
        if not f.probed and (row[0] >= 4e6 and (not row[4] or mine >= 4e6) and vol == self.system and self.probes < 40 or f.size >= 1e9):
            f.probed = True
            self.probes += 1
            f.prog = self.probe(path) or f.prog
            row[4] = f.prog or row[4]
        turn, amount, start = f.since
        f.since = turn, amount, start = (turn, amount + grown, start) if turn == self.turn else (self.turn, grown, now)
        top = row[7]
        if path not in top and len(top) >= KEEP_FILES:
            least = min(top, key=lambda i: top[i][1])
            if top[least][1] >= amount:
                return
            del top[least]
        top[path] = [SITE.sub(r"\\（網站資料）", path), amount, start, now, f.prog]

    def _uncount(self, vol, f):
        for minute, b in f.marks:
            if minute in self.buckets:
                self.buckets[minute][vol, f.folder] -= b
        f.marks = ()

    def check_open(self, now, stat):
        """程式還開著的檔，Windows 要等關檔才更新大小；所以對少數新檔主動問一次目前大小。"""
        for key, y in list(self.young.items()):
            path, created, seen, idle = y
            if now - seen < 20:
                continue
            f = self.files.get(key)
            if f is None or (f.size and idle >= 0):  # 已刪除，或已經收到正常通知
                del self.young[key]
                continue
            size = stat(path)
            if size is None or (size == f.size and idle >= 3):
                del self.young[key]
            elif size == f.size:
                y[3] += 1
            else:
                y[3] = -5  # 正在變大，繼續追蹤
                if size - f.size >= 1e8 and not f.prog:
                    f.prog = self.probe(path)
                self.event(key[0], MODIFIED, path[3:], size, key[1], created, now)

    def add_known(self, vol, name, folder, amount):
        """加入由系統計數器得知的寫入（例如分頁檔）。這是確定的量，不用對帳。"""
        row = self.hour.setdefault((vol, name, None, folder), [0, 0, "", 0, "", 0, 0, {}])
        row[0] += amount
        row[6] += amount
        self.visible[vol] += amount

    def surges(self, now, limit, skip=()):
        """最近 60 分鐘淨增超過 limit 的資料夾，取最深、最精確的那一層。skip 內的資料夾不重複計算。"""
        minute = int(now // 60)
        for m in [m for m in self.buckets if m <= minute - 60]:
            del self.buckets[m]
        skip = [s.lower() + "\\" for s in skip]
        total = defaultdict(int)
        for b in self.buckets.values():
            for (_, folder), n in b.items():
                if n and not any((folder.lower() + "\\").startswith(s) for s in skip):
                    total[folder] += n
        up = defaultdict(int)
        for folder, n in total.items():
            parts = folder.split("\\")
            for i in range(1, len(parts) + 1):
                up["\\".join(parts[:i])] += n
        hits = {d for d, n in up.items() if n >= limit}
        return [(d, up[d]) for d in sorted(hits) if not any(o != d and o.startswith(d + "\\") for o in hits)]

    def take_hour(self):
        """交出這一小時的彙整並歸零。"""
        rows, vis = self.hour, dict(self.visible)
        self.turn += 1
        self.hour, self.visible = {}, defaultdict(int)
        self.folders.clear()
        return rows, vis
