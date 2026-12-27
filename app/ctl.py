"""開始、停止、開機自動執行。只動自己的程式和自己的一筆開機項目。"""
import subprocess
import sys
import time
import winreg
from pathlib import Path

import win

HERE = Path(__file__).resolve().parent
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
NAME = "硬碟監測"


def pythonw():
    exe = Path(sys.base_prefix) / "pythonw.exe"
    return str(exe if exe.exists() else sys.executable)


def running():
    h = win.single_instance()
    if h:
        win.k.CloseHandle(h)
    return not h


def _until(want, sec):
    end = time.time() + sec
    while time.time() < end:
        if running() == want:
            return True
        time.sleep(0.2)
    return False


def start():
    if not running():
        cmd = [pythonw(), "-B", str(HERE / "monitor.py")]
        try:  # 脫離目前的程式群組，開它的程式關掉時監測才不會跟著停
            subprocess.Popen(cmd, cwd=HERE, creationflags=0x01000008, close_fds=True)
        except PermissionError:  # 所在的群組不准脫離：照常啟動，總比沒有監測好
            subprocess.Popen(cmd, cwd=HERE, creationflags=0x00000008, close_fds=True)
    return _until(True, 10)


def stop():
    if running():
        win.Event("stop").set()
    return _until(False, 15)


def save_now():
    """請監測程式立刻存檔，讓畫面看到最新數字。"""
    saved = win.Event("saved")
    saved.reset()
    win.Event("save").set()
    return saved.wait(8)


def _command():
    return f'"{pythonw()}" -B "{HERE / "monitor.py"}"'


def autostart():
    """開機自動執行目前是否有效（包含有沒有被工作管理員停用）。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as key:
            if winreg.QueryValueEx(key, NAME)[0] != _command():
                return False
    except OSError:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED) as key:
            return not winreg.QueryValueEx(key, NAME)[0][0] & 1
    except (OSError, IndexError):
        return True


def set_autostart(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, _command())
        else:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, NAME)
    except OSError:
        pass
    return autostart()
