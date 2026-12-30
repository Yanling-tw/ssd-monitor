# PyInstaller 設定。請用 pack.py 執行，不要直接用。
import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo,
                                                 VarStruct, VSVersionInfo)

ROOT = Path(SPECPATH).parent
APP = ROOT / "app"
VERSION = (ROOT / "VERSION").read_text("utf-8").strip()
NUM = tuple(map(int, VERSION.split("."))) + (0,)
# 用不到的部分：畫面只連本機，不需要加密連線
SKIP = ["ssl", "_ssl", "_hashlib", "unittest", "pydoc", "doctest", "lib2to3", "test", "asyncio", "multiprocessing", "tkinter", "_tkinter"]


def info(name, text):
    s = [StringStruct(k, v) for k, v in dict(FileDescription=text, ProductName="硬碟監測", FileVersion=VERSION, ProductVersion=VERSION,
                                             OriginalFilename=name, LegalCopyright="MIT License").items()]
    return VSVersionInfo(ffi=FixedFileInfo(filevers=NUM, prodvers=NUM),
                         kids=[StringFileInfo([StringTable("040404b0", s)]), VarFileInfo([VarStruct("Translation", [0x404, 1200])])])


def exe(script, name, text, console, datas=()):
    a = Analysis([str(APP / script)], pathex=[str(APP)], datas=list(datas), excludes=SKIP)
    e = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=name, icon=str(APP / "icon.ico"), console=console, upx=False,
            version=info(name + ".exe", text))
    return [e, a.binaries, a.datas]


COLLECT(*exe("main.py", "硬碟監測", "硬碟監測", False, [(str(APP / "app.html"), "."), (str(APP / "cosmos.js"), "."), (str(APP / "en.json"), "."), (str(APP / "icon.ico"), "."), (str(ROOT / "VERSION"), ".")]),
        *exe("mcp_server.py", "ssd-monitor-mcp", "硬碟監測：給 AI 的查詢介面（只能讀取）", True),
        name="硬碟監測", upx=False)
