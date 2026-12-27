"""程式放在哪裡、怎麼開啟自己的其他部分。修改版（用 Python 執行）和打包版（exe）的差別只在這裡。"""
import os
import sys
from pathlib import Path

PACKED = getattr(sys, "frozen", False)
HERE = Path(__file__).resolve().parent                    # app.html、icon.ico 的位置
ROOT = Path(os.environ.get("SSDMON_ROOT") or (Path(sys.executable).parent if PACKED else HERE.parent))  # 設定和紀錄


def command(name, quiet=False):
    """開啟 app／monitor／popup 的指令。quiet：用沒有黑視窗的 pythonw。"""
    if PACKED:
        return [sys.executable] + ([] if name == "app" else ["--" + name])
    exe = Path(sys.base_prefix) / "pythonw.exe"
    return [str(exe) if quiet and exe.exists() else sys.executable, "-B", str(HERE / (name + ".py"))]
