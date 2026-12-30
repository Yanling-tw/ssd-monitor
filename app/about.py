"""來源和程式的白話說明：這是什麼、什麼時候會變多、要不要處理。

全部內建，不用連網，也不用 AI。認不得的就老實說沒有說明，不猜。
"""
from tracker import PAGEFILE

OTHER = "其他零星檔案"
NONE = "沒有內建說明。點開看檔案位置，通常看得出是哪個程式的。"
_WEB = "瀏覽器的網頁暫存。看影片、開很多分頁時會變多，屬正常。"
_AI = "AI 工具的對話、暫存和更新檔。使用時會寫入，屬正常。"
_SYNC = "雲端同步的檔案和暫存。同步很多檔案時會變多。"
_CHAT = "聊天、影音程式暫存的圖片、影片和音樂，屬正常。"
_GAME = "遊戲下載、更新和存檔。更新完就會降下來。"
_GUARD = "防毒軟體更新病毒碼和掃描的紀錄。屬正常，不建議關掉。"
_CODE = "寫程式時編譯出來的檔案。編譯越多次寫越多，可以改放到傳統硬碟。"
_WIN = "Windows 自己的檔案和紀錄，屬正常。"
EXTENSION = "瀏覽器擴充功能存的資料。如果一直排在前面，可以換別的擴充功能試試。"
SOURCES = {
    PAGEFILE: "記憶體不夠時，Windows 把資料暫放在硬碟。少開一點程式，或加記憶體，就會減少。",
    "Chrome": _WEB, "Edge": _WEB, "Firefox": _WEB, "Brave": _WEB, "Antigravity": _AI, "Claude": _AI, "Codex": _AI,
    "Google 雲端硬碟": _SYNC, "OneDrive": _SYNC, "Dropbox": _SYNC, "Discord": _CHAT, "LINE": _CHAT, "Spotify": _CHAT, "Telegram": _CHAT,
    "Steam": _GAME, "Epic Games": _GAME, "卡巴斯基": _GUARD, "Windows 防毒（Defender）": _GUARD, "編譯產生的檔案": _CODE,
    "開發套件": "寫程式用的套件下載和暫存（npm、pip、cargo）。安裝套件時會變多。",
    "VS Code": "程式碼編輯器的設定、暫存和擴充套件，屬正常。",
    "Docker／WSL": "Docker 或 WSL 的虛擬硬碟。裡面在下載或編譯時會變多。",
    "下載資料夾": "你下載的檔案。",
    "Windows 更新": "下載和安裝 Windows 更新。裝完就會降下來。",
    "Windows 還原點": "Windows 保留的復原資料，出問題時用來救回系統。屬正常，不建議關掉。",
    "Windows 個人設定（含桌布）": "桌布和開始功能表等設定。桌布設成自動輪播時可能會變多。",
    "Windows 搜尋索引": "讓檔案搜尋變快的索引。新增很多檔案後會變多，屬正常。",
    "Windows 系統": _WIN, "暫存區": "各種程式的暫存檔。安裝、解壓縮、編譯時會變多。",
    OTHER: "很多小檔案加起來的量，單獨看都很少。"}
# 程式檔名（小寫）→ 上面的來源名稱
KNOWN = {"chrome.exe": "Chrome", "msedge.exe": "Edge", "msedgewebview2.exe": "Edge", "antigravity.exe": "Antigravity", "claude.exe": "Claude",
         "codex.exe": "Codex", "chatgpt.exe": "Codex", "steam.exe": "Steam", "avp.exe": "卡巴斯基", "googledrivefs.exe": "Google 雲端硬碟",
         "firefox.exe": "Firefox", "brave.exe": "Brave", "discord.exe": "Discord", "line.exe": "LINE", "spotify.exe": "Spotify",
         "telegram.exe": "Telegram", "onedrive.exe": "OneDrive", "dropbox.exe": "Dropbox", "code.exe": "VS Code",
         "epicgameslauncher.exe": "Epic Games", "msmpeng.exe": "Windows 防毒（Defender）", "searchindexer.exe": "Windows 搜尋索引"}
PROGRAMS = {
    "system": "Windows 核心，替其他程式把資料寫進硬碟，屬正常。", "svchost.exe": "Windows 背景服務，例如更新和紀錄，屬正常。",
    "explorer.exe": "檔案總管和桌面。複製檔案、換桌布時會寫入。", "tiworker.exe": "正在安裝 Windows 更新。裝完就會停。",
    "trustedinstaller.exe": "正在安裝 Windows 更新。裝完就會停。", "registry": _WIN, "msiexec.exe": "正在安裝或更新軟體。裝完就會停。",
    "python.exe": "正在執行 Python 程式。寫多少要看那支程式在做什麼。", "node.exe": "正在執行 Node.js 程式，很多開發工具都會用到。",
    "rustc.exe": _CODE, "cargo.exe": _CODE, "cl.exe": _CODE, "link.exe": _CODE, "msbuild.exe": _CODE, "devenv.exe": "Visual Studio。編譯和建立索引時會寫入。",
    "vmmemwsl": "Docker 或 WSL 的虛擬硬碟。裡面在下載或編譯時會變多。", "7zfm.exe": "解壓縮檔案。", "winrar.exe": "解壓縮檔案。",
    "obs64.exe": "錄影或直播。錄影檔很大，可以改存到傳統硬碟。"}


def source(name, ext=None):
    if ext:
        return EXTENSION
    if name.endswith("槽最外層的檔案"):
        return "直接放在磁碟最外層、沒有放進資料夾的檔案。"
    return SOURCES.get(name, NONE)


def program(exe):
    exe = exe.lower()
    return PROGRAMS.get(exe) or SOURCES.get(KNOWN.get(exe), NONE)
