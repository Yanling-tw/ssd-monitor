"""語言測試：程式裡每一句會顯示的中文都要有英文；英文畫面的資料翻完不能剩中文。"""
import ast
import json
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))
import lang  # noqa: E402

ZH = re.compile(r"[\u4e00-\u9fff]")
# 不會顯示出來的：設定檔的欄位名稱、內部代號、用來比對的字
INNER = {"允許AI查詢", "監測磁碟", "語言", "中文", "設定.json", "（網站資料）", "槽最外層的檔案", "硬碟監測.exe", "語言 Language", "改用瀏覽器：",
         # 兩段都會變的，實際組合在下面另外測
         "{} 槽{}", "{} 槽出現{}：{}", "{}{}寫入量", "|今天", "，{} 更新", "，只有 {} 的資料"}


def python_words(name):
    """py 檔裡的中文字串；f"…" 裡會變的部分寫成 {}。說明文字和檔案開頭的註解不算。"""
    tree = ast.parse((APP / name).read_text("utf-8"))
    skip = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
            and n.body and isinstance(n.body[0], ast.Expr)}
    inside = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
    keys = {id(n.slice) for n in ast.walk(tree) if isinstance(n, ast.Subscript)}
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            yield "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip | inside | keys:
            yield n.value


class Texts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.code = [], False

    def handle_starttag(self, tag, attrs):
        self.code = tag in ("script", "style")
        self.out += [v for k, v in attrs if k in ("aria-label", "title") and v]

    def handle_endtag(self, tag):
        self.code = False

    def handle_data(self, data):
        if not self.code:
            self.out.append(data.strip())


def scan(code, i, out, stop=""):
    """掃過 JavaScript，收集字串；`…${…}…` 裡會變的部分寫成 {}。回傳 stop 之後的位置。"""
    last, depth = "", 0
    while i < len(code):
        c = code[i]
        if c == stop and not depth:
            return i + 1
        depth += (c == "{") - (c == "}")
        if code.startswith("//", i):
            i = code.index("\n", i)
        elif code.startswith("/*", i):
            i = code.index("*/", i) + 2
        elif c == "/" and last in "(,=:[!&|?{};" or c in "\"'":
            j, group = i + 1, False                 # 正規表示式或一般字串
            while code[j] != c or group:
                group = c == "/" and (code[j] == "[" or group and code[j] != "]")
                j += 2 if code[j] == "\\" else 1
            if c != "/":
                out.append(code[i + 1:j].replace("\\n", "\n"))
            i, last = j + 1, c
        elif c == "`":
            i, text = i + 1, ""
            while code[i] != "`":
                if code.startswith("${", i):
                    i, text = scan(code, i + 2, out, "}"), text + "{}"
                else:
                    text, i = text + code[i], i + 1
            out.append(text)
            i, last = i + 1, c
        else:
            last = last if c.isspace() else c
            i += 1
    return i


def page_words():
    text = (APP / "app.html").read_text("utf-8")
    p = Texts()
    p.feed(text)
    start = text.index("<script>") + 8
    scan(text[start:text.index("</script>")], 0, p.out)
    return p.out


def words():
    got = set(page_words())
    for f in ("report.py", "monitor.py", "app.py", "tray.py", "popup.py", "about.py", "tracker.py"):
        got.update(python_words(f))
    return sorted({w for w in got if ZH.search(w) and w not in INNER and not re.search(r"_GB|_TB|_秒|_分鐘|_攝氏|保留天數$", w)})


class LangTest(unittest.TestCase):
    def test_every_word_has_english(self):
        parts = [re.sub(r"\{[nc]\}", "{}", k) for k in lang.table()]      # 接在別的字後面的片段，要出現在某一條裡
        miss = [w for w in words() if any(ZH.search(lang.to_english(s)) and not any(s.strip() in k for k in parts)
                                          for s in w.replace("{}", "7").split("\n") if s)]
        self.assertEqual(miss, [], "\n" + "\n".join(miss))

    def test_mixed_text(self):
        for zh, en in (("C 槽（SSD）每日寫入量", "Drive C (SSD): writes per day"), ("D 槽 SSD", "Drive D SSD"), ("監測中，21:05 更新", "Monitoring, updated 21:05"),
                       ("有一部分看不到，只有 12/30 09:00 的資料", "Partly blind, only data up to 12/30 09:00"),
                       ("C 槽出現檔案一小時內暴增：3.0 GB", "A file grew fast within an hour on drive C: 3.0 GB"),
                       ("SSD，系統槽，X 500，第 1 顆硬碟", "SSD, system drive, X 500, physical drive 1"),
                       ("最近 7 天監測期間，C 槽（SSD）實際寫入 5 GB。", "Last 7 days, while monitoring: 5 GB actually written to Drive C (SSD)."),
                       ("・Chrome：1.2 GB，程式 a.exe、b.exe\n  C:\\a", "• Chrome: 1.2 GB, program a.exe, b.exe\n  C:\\a")):
            self.assertEqual(lang.to_english(zh), en)
        for same in ("D:\\我的檔案\\報告、草稿.txt", "chrome.exe", ""):            # 檔名不能被改掉
            self.assertEqual(lang.to_english(same), same)

    def test_choice(self):
        self.assertEqual([lang.english(c) for c in ("中文", "English")], [False, True])
        with mock.patch.object(lang.ctypes, "WinDLL") as dll:
            for code, want in ((0x404, False), (0x804, False), (0x409, True), (0x411, True)):
                dll.return_value.GetUserDefaultUILanguage.return_value = code
                self.assertEqual(lang.english("自動"), want)


if __name__ == "__main__":
    if "--list" in sys.argv:
        print("\n".join(json.dumps(w, ensure_ascii=False) for w in words()))
    else:
        unittest.main()
