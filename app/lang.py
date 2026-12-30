"""中文／英文切換。程式裡一律寫中文、紀錄也存中文，要顯示時才翻，所以切換語言時舊警報也會跟著變。

對照表在 en.json：{中文: 英文}。{} 是會變的部分（數字用 {n}，日期時間用 {c}）。
英文裡用 {} 依序放回，順序不同時用 {0}、{1} 指定。認不得的字（例如檔名）照原樣顯示。
app.html 裡有一份同樣規則的 JavaScript。
"""
import ctypes
import json
import re
from functools import lru_cache

from run import HERE

CHOICES = ("自動", "中文", "English")
CJK = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef・]")
HOLE = {"{}": "(.+?)", "{n}": r"([\d.,]+)", "{c}": r"([\d/: ]+)"}


def english(choice):
    """自動：Windows 的介面是中文就用中文，其他一律英文。"""
    if choice in CHOICES[1:]:
        return choice == "English"
    return ctypes.WinDLL("kernel32").GetUserDefaultUILanguage() & 0x3FF != 4


@lru_cache(1)
def table():
    return json.loads((HERE / "en.json").read_text("utf-8"))


@lru_cache(1)
def patterns():
    out = [(re.compile("".join(HOLE.get(p, re.escape(p)) for p in re.split(r"(\{[nc]?\})", zh)) + r"\Z"), en) for zh, en in table().items() if "{" in zh]
    return sorted(out, key=lambda p: -len(re.sub(r"\(.*?\)", "", p[0].pattern)))   # 越具體的越先比對


@lru_cache(4096)
def to_english(text):
    if not CJK.search(text):
        return text
    if text in table():
        return table()[text]
    for rx, en in patterns():
        m = rx.match(text)
        if m:
            return en.format(*map(to_english, m.groups()))
    for cut, glue in (("\n", "\n"), ("(?<=。)", " "), ("，", ", "), ("、", ", ")):
        parts = [p if cut == "\n" else p.strip() for p in re.split(cut, text) if p.strip()]
        if len(parts) > 1:
            done = [to_english(p) for p in parts]
            if cut == "\n" or not any(CJK.search(p) for p in done):
                return glue.join(done)
    return text


def tr(text, en):
    return to_english(text) if en else text
