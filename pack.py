"""打包成 exe。改完程式後執行：python pack.py

第一次要先準備打包工具（從 PyPI 下載約 3 MB，只裝在 build 資料夾）：python pack.py --setup
成品：dist\\硬碟監測\\硬碟監測.exe（自己用），以及可以傳給別人的 dist\\硬碟監測-版本.exe（單一檔案）和 .zip；
ssd-monitor-版本 開頭的兩個內容相同，只是檔名用英文，放網路上比較不會出問題。
單一檔案用 Windows 內建的 C# 編譯器製作，不用另外下載。
重新打包只換掉程式，不動 dist\\硬碟監測 裡的設定和紀錄。
只想做成品、不換掉正在用的那份：python pack.py --no-install
"""
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD, NAME = ROOT / "build", "硬碟監測"
ENV = BUILD / "env" / "Scripts" / "python.exe"
CSC = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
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


def single(version, out):
    """把整個程式包進一個 exe。第一次執行時解開到旁邊的資料夾，之後只負責打開。"""
    work, payload = BUILD / "single", BUILD / "single" / "payload.zip"
    work.mkdir(exist_ok=True)
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(FRESH.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(FRESH))
    build = hashlib.sha256(payload.read_bytes()).hexdigest()[:16]
    code = (ROOT / "pack" / "單一exe.cs").read_text("utf-8").replace("@VERSION@", version).replace("@BUILD@", build)
    (work / "main.cs").write_text(code, "utf-8-sig")
    call(CSC, "/nologo", "/target:winexe", "/optimize+", "/platform:x64", f"/out:{out}", f"/win32icon:{ROOT / 'app' / 'icon.ico'}",
         f"/win32manifest:{ROOT / 'pack' / '單一exe.manifest'}", f"/resource:{payload},payload", "/r:System.Windows.Forms.dll",
         "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll", work / "main.cs")
    return build


def install():
    """把新程式放進 dist，只換程式檔。"""
    check_idle()
    shutil.rmtree(DIST / "_internal", ignore_errors=True)
    shutil.copytree(FRESH, DIST, dirs_exist_ok=True)


def main():
    keep = "--no-install" in sys.argv        # 只做成品，不換掉 dist\\硬碟監測（正在使用時用這個）
    if not keep:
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
    version = (ROOT / "VERSION").read_text("utf-8").strip()
    one = DIST.parent / f"{NAME}-{version}.exe"
    build = single(version, one)
    if not keep:
        install()
        (DIST / "_internal" / "build.txt").write_text(f"{version} {build}", "utf-8")
    out = one.with_suffix(".zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(FRESH.rglob("*")):
            if f.is_file():
                z.write(f, Path(NAME) / f.relative_to(FRESH))
    for f in (one, out):                      # 內容相同、檔名是英文的，放網路上給人下載用
        shutil.copyfile(f, f.with_name(f"ssd-monitor-{version}{f.suffix}"))
    size = sum(f.stat().st_size for f in FRESH.rglob("*") if f.is_file())
    print(f"完成：{DIST}（{size / 1e6:.0f} MB）\n單一檔案：{one}（{one.stat().st_size / 1e6:.0f} MB）\n壓縮檔：{out}（{out.stat().st_size / 1e6:.0f} MB）")
    for f in (one, out):
        print(hashlib.sha256(f.read_bytes()).hexdigest(), f.name)


if __name__ == "__main__":
    main()
