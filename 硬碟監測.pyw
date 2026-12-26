"""雙擊打開硬碟監測。"""
import ctypes
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent / "app"
if sys.platform != "win32" or sys.version_info < (3, 11):
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, "需要 Python 3.11 以上。\n目前是 " + sys.version.split()[0], "硬碟監測", 0x30)
    sys.exit(1)
subprocess.Popen([sys.executable, "-B", str(APP / "app.py")], cwd=APP, creationflags=0x08000000)
