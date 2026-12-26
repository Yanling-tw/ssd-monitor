"""中文警報視窗。平常不存在，有警報時才開，關掉就結束。內容由標準輸入的 JSON 提供。"""
import json
import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    root = tk.Tk()
    root.title(data.get("window", "硬碟監測"))
    root.configure(bg="#ffffff")
    root.attributes("-topmost", True)
    font = "Microsoft JhengHei UI"
    alarm = data.get("alarm", True)
    tk.Frame(root, bg="#dc3c3d" if alarm else "#257de0", height=6).pack(fill="x")
    box = tk.Frame(root, bg="#ffffff", padx=20, pady=14)
    box.pack(fill="both", expand=True)
    items = data["items"]
    lines = sum(2 + i["body"].count("\n") + len(i["body"]) // 48 for i in items)
    text = tk.Text(box, width=64, height=min(24, max(4, lines + len(items))), wrap="char", bd=0, bg="#ffffff",
                   fg="#191919", font=(font, 10), spacing3=3)
    text.tag_configure("t", font=(font, 12, "bold"), spacing1=4, spacing3=6)
    for i, it in enumerate(items):
        text.insert("end", ("\n" if i else "") + it["title"] + "\n", "t")
        text.insert("end", it["body"] + "\n")
    text.configure(state="disabled")
    text.pack(fill="both", expand=True)
    bar = tk.Frame(box, bg="#ffffff")
    bar.pack(fill="x", pady=(10, 0))

    def report():
        subprocess.Popen([sys.executable, "-B", str(HERE / "app.py")], creationflags=0x08000000, cwd=HERE)
        root.destroy()

    tk.Button(bar, text="知道了", font=(font, 10), padx=16, command=root.destroy).pack(side="right")
    if data.get("report", True):
        tk.Button(bar, text="打開硬碟監測", font=(font, 10), padx=16, command=report).pack(side="right", padx=8)
    root.update_idletasks()
    ww, hh = root.winfo_reqwidth(), root.winfo_reqheight()
    root.geometry(f"+{root.winfo_screenwidth() - ww - 30}+{root.winfo_screenheight() - hh - 90}")
    secs = int(os.environ.get("SSDMON_POPUP_SECONDS", "0")) or data.get("seconds", 0)
    if secs:
        root.after(secs * 1000, root.destroy)
    root.mainloop()


def show(items, **kw):
    """由其他模組呼叫：另開程式顯示，不等待。"""
    p = subprocess.Popen([sys.executable, "-B", str(HERE / "popup.py")], stdin=subprocess.PIPE,
                         creationflags=0x08000000, cwd=HERE)
    p.stdin.write(json.dumps(dict(items=items, **kw), ensure_ascii=False).encode("utf-8"))
    p.stdin.close()
    return p


if __name__ == "__main__":
    main()
