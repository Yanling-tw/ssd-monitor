"""打包成 exe。改完程式後執行：python pack.py

第一次要先準備打包工具（從 PyPI 下載約 3 MB，只裝在 build 資料夾）：python pack.py --setup
成品：dist\\硬碟監測\\硬碟監測.exe，以及可以傳給別人的 dist\\硬碟監測-版本.zip。
重新打包只換掉程式，不動 dist\\硬碟監測 裡的設定和紀錄。
"""
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD, NAME = ROOT / "build", "硬碟監測"
ENV = BUILD / "env" / "Scripts" / "python.exe"
FRESH, DIST = BUILD / "out" / NAME, ROOT / "dist" / NAME


def call(*cmd):
    """暫存檔都放 build 資料夾，不寫到系統槽。"""
    (BUILD / "tmp").mkdir(parents=True, exist_ok=True)
    tmp = str(BUILD / "tmp")
    subprocess.run([str(c) for c in cmd], check=True, cwd=ROOT,
                   env=dict(os.environ, TMP=tmp, TEMP=tmp, PYINSTALLER_CONFIG_DIR=str(BUILD / "cache"), PYTHONUTF8="1"))


def setup():
    call(sys.executable, "-m", "venv", BUILD / "env")
    call(ENV, "-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check", "--only-binary", ":all:",
         "--require-hashes", "-r", ROOT / "pack" / "requirements.txt")


def check_idle():
    """執行中的 exe 不能寫入，用這點判斷；打開再關掉，不會改到內容。"""
    try:
        for f in DIST.glob("*.exe"):
            f.open("r+b").close()
    except PermissionError:
        sys.exit("打包版還在執行。請先按「停止監測」並關掉畫面，再打包一次。什麼都還沒改動。")


def install():
    """把新程式放進 dist，只換程式檔。"""
    check_idle()
    shutil.rmtree(DIST / "_internal", ignore_errors=True)
    shutil.copytree(FRESH, DIST, dirs_exist_ok=True)


def main():
    check_idle()
    if "--setup" in sys.argv:
        setup()
    if not ENV.exists():
        sys.exit("還沒準備打包工具，請先執行：python pack.py --setup")
    call(ENV, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "--distpath", BUILD / "out",
         "--workpath", BUILD / "work", ROOT / "pack" / (NAME + ".spec"))
    shutil.copy2(ROOT / "使用說明.txt", FRESH)
    shutil.copy2(ROOT / "LICENSE", FRESH / "LICENSE.txt")
    shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", FRESH / "Python授權.txt")
    install()
    out = DIST.parent / f"{NAME}-{(ROOT / 'VERSION').read_text('utf-8').strip()}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(FRESH.rglob("*")):
            if f.is_file():
                z.write(f, Path(NAME) / f.relative_to(FRESH))
    size = sum(f.stat().st_size for f in FRESH.rglob("*") if f.is_file())
    print(f"完成：{DIST}（{size / 1e6:.0f} MB）\n壓縮檔：{out}（{out.stat().st_size / 1e6:.0f} MB）")


if __name__ == "__main__":
    main()
