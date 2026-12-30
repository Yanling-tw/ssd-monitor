# 硬碟監測（ssd-monitor）

在背景看著 Windows 的硬碟：每小時、每天、每週寫了多少，**是誰寫的**，SSD 還剩多少壽命，突然冒出大檔時提醒。

*A tiny Windows background monitor for SSD wear: how much is written, by whom, drive health, and big-file alerts. Pure Python standard library, no admin rights, no network. The interface is in English or Traditional Chinese and follows your Windows language.*

![總覽畫面（示範資料）](docs/overview.jpg)

![歷史紀錄：點程式看檔案位置和時間（示範資料）](docs/who.jpg)

<img src="docs/alert.png" width="392" alt="警報通知（示範資料）">

English interface (sample data):

![English interface (sample data)](docs/overview-en.jpg)

## 特色

- **有事才說**：左上角綠燈代表監測中。有狀況時，首頁最上面會寫出原因和要做什麼。畫面每分鐘自己更新。
- **寫入量**：Windows 記錄實際送到硬碟的量，分每小時、每日、每週。資料不完整的時段會標出來，不會當成零。
- **誰寫的**：程式、資料夾、檔案位置和時間；Chrome 擴充功能會顯示名稱。每個來源都附一句白話說明（內建，不用 AI）。找不到來源的會照實說，不硬猜。
- **中文和英文**：跟著 Windows 的顯示語言，也可以在「設定」切換。
- **SSD 健康度**：累計寫入、剩餘壽命、溫度、照目前速度還能用多久（NVMe）。
- **警報**：大檔、資料夾暴增、每小時與每天寫入量、溫度與健康度。門檻都能調。
- **後來怎麼了**：大檔標示還在、在回收桶、已移走、已刪除，或在重開機期間消失。
- **省資源**：平常休眠，每 30 分鐘才存檔一次。開發機實測處理器約 0.35%、記憶體約 35 MB、一天寫約 6～9 MB。畫面開著也不會多寫：數字走記憶體，不經過硬碟。
- **毛玻璃介面**：背景可以用彩色、透出桌面，或匯入自己的圖片。
- **不打擾**：通知幾秒後自己收起（可調），玩遊戲、看全螢幕影片時先不跳。
- **可以重來**：一個按鈕清掉紀錄，重新開始。
- **只看不動**：不刪檔、不搬檔、不停程式。

## 需要什麼

- Windows 10 1709 以後，或 Windows 11（64 位元 Intel／AMD）。**目前只在 Windows 10 22H2 實測過**，其他版本是照微軟文件推斷，歡迎回報。
- 打包版不需要 Python。用原始碼執行的話，要 [Python 3.11](https://www.python.org/downloads/) 以上，不用另外安裝任何套件。
- 畫面用 Windows 內建的 WebView2 顯示；沒有的話會改用 Edge 或 Chrome。

不需要系統管理員權限。

## 怎麼用

1. 到右邊的 **Releases** 下載 `ssd-monitor-版本.exe`（不用裝 Python），放到一個**固定的資料夾**。有傳統硬碟的話放那裡更好，紀錄就不會寫進 SSD。
2. 雙擊打開。第一次會在旁邊建立「硬碟監測」資料夾，程式和紀錄都放在裡面，之後不會重複解壓縮。原始碼版雙擊 `硬碟監測.pyw`。也有 `.zip`，內容相同。
3. 按右上角「開始監測」。
4. 到「設定」：
   - 「更多設定」裡的「SSD 保固寫入量」填**你那顆 SSD 的規格**（包裝或官網寫的 TBW，設定頁會顯示型號）。沒填也能監測，只是不估算多久到達。
   - 需要的話，打開「開機自動執行」。

右下角會出現藍紫色長條圖圖示。Windows 可能先把它收在「^」裡，拖出來就會一直顯示。

更多說明在 [使用說明.txt](使用說明.txt)。

打包版沒有數位簽章，防毒軟體或 Windows 可能會警告。**只從這裡的 Releases 下載**，並用下面的指令核對檔案雜湊值和 Releases 頁寫的是否相同；不同就代表檔案被改過。不放心的話，可以直接用原始碼執行，或自己打包。

```powershell
Get-FileHash .\ssd-monitor-1.3.1.exe
```

## 讓 AI 查詢（可不用）

監測本身完全不用 AI。想讓 AI 助理幫你看數據的話，內建一個**只能讀取**的 MCP 伺服器：

1. 在「設定」最下面的「進階」打開「允許 AI 查詢」。預設是關的。
2. 把它加進你的 AI 助理。以 Claude Code 為例，路徑換成你自己的：

   ```powershell
   claude mcp add --scope user ssd-monitor -- python -B "D:\ssd-monitor\app\mcp_server.py"
   ```

   打包版改用 `claude mcp add --scope user ssd-monitor -- "D:\硬碟監測\ssd-monitor-mcp.exe"`。

   移除：`claude mcp remove ssd-monitor`

**注意**：AI 查到的檔名和路徑會傳給那家 AI 公司。

| 工具 | 內容 |
|---|---|
| `get_overview` | 今天寫入量、健康度、壽命估計 |
| `get_write_history` | 每小時／每日／每週寫入量 |
| `get_top_writers` | 誰寫的 |
| `get_alerts` | 警報紀錄 |
| `get_big_files` | 大檔與現在的狀況 |

## 隱私

- 程式本身不連外部網路。畫面只在本機 `127.0.0.1` 開啟，並用每次不同的隨機通行碼保護。
- 不讀檔案內容、瀏覽紀錄、Cookie、密碼，只看檔名、大小、時間。唯一例外是擴充功能自己的說明檔，用來顯示名稱。
- 網站資料夾的網址會遮掉。
- 匯入的背景圖片會縮小並重新存檔（去掉拍攝地點等資訊），只放在 `data` 資料夾。
- 紀錄都在 `data` 資料夾，預設保留 90 天。**回報問題時請不要附上這個資料夾**，裡面有你的檔案路徑。

## 做不到的事

- **看不到 SSD 內部真正寫了多少（NAND 寫入量）**。寫入量是 Windows 送到硬碟的量，累計寫入是 SSD 自己回報的主機寫入量，兩者都不含 SSD 內部整理。
- 「誰寫的」是從檔案變大推估，再跟硬碟計數器每分鐘對帳，超出的不算。直接改寫舊檔內容看不出是誰，會列為「找不到來源」；如果同一分鐘剛好有別的檔案在預留空間，可能算到那個檔案頭上。
- 「當時開著檔的程式」不能證明一定是它寫的。要百分之百確認，得用系統管理員權限追蹤，這個工具刻意不要求。
- 監測關閉期間的量是用前後累計相減得到。重開機過的話，系統碟用 SSD 自己的累計，其他磁碟只有開機後的量，可能偏低。
- 只知道檔案何時被刪，不知道是誰刪的。刪除會還你空間，但不會還 SSD 壽命。
- 毛玻璃視窗用到沒有公開文件的 Windows 功能，之後的 Windows 更新可能讓外觀改變；打不開時會自動改用瀏覽器。
- SATA SSD 和 USB 硬碟通常讀不到健康度，只有寫入量。
- 只支援 NTFS 和 ReFS 的固定磁碟；隨身碟、網路與雲端虛擬磁碟會略過。
- 分頁檔放在兩個以上磁碟時，不會列入「歷史紀錄」的來源。

## 開發

```powershell
python -B tests\test_all.py
python -B tests\test_app.py
python -B tests\test_mcp.py
python -B tests\test_tray.py
python -B tests\test_lang.py
```

以上不會碰真實紀錄。`tests\live_delete.py` 會真的寫檔、刪檔（只動自己建的測試檔）。

| 檔案 | 用途 |
|---|---|
| `app/monitor.py` | 背景主程式 |
| `app/win.py` | Windows 系統呼叫，全部唯讀 |
| `app/tracker.py` | 檔案變動換算成誰寫了多少 |
| `app/store.py`、`app/report.py` | 紀錄與整理 |
| `app/app.py`、`app/app.html` | 畫面 |
| `app/about.py` | 來源和程式的白話說明 |
| `app/lang.py`、`app/en.json` | 中英文切換與對照表 |
| `app/glass.py` | 毛玻璃視窗 |
| `app/tray.py`、`app/popup.py` | 右下角圖示與警報視窗 |
| `app/mcp_server.py` | 給 AI 的查詢介面 |
| `app/run.py`、`app/main.py` | 原始碼版與打包版的啟動方式 |
| `pack.py`、`pack/` | 打包成 exe |

### 打包成 exe

```powershell
python pack.py --setup
```

第一次用上面這行，會從 PyPI 下載 PyInstaller（約 3 MB，版本和雜湊值都鎖定，只裝在 `build` 資料夾）。之後改完程式只要：

```powershell
python pack.py
```

- 成品在 `dist\硬碟監測`，可以傳給別人的單一 exe 和壓縮檔在 `dist`。單一 exe 的外殼用 Windows 內建的 C# 編譯器製作，不用另外下載。
- 打包版正在使用時，用 `python pack.py --no-install` 只做成品。
- 重新打包只換程式，不動 `dist\硬碟監測` 裡的設定和紀錄。打包版正在執行時會拒絕打包。
- 要改版本號，改 `VERSION`。
- `python -B tests\test_packed.py` 會實際執行壓縮檔版和單一 exe（含更新）。

原始碼版和打包版可以放在同一台電腦，但同時只能有一份在監測，兩邊的紀錄也分開。

## English quick start

1. Download `ssd-monitor-<version>.exe` from **Releases** and put it in a permanent folder, ideally on a hard disk rather than the SSD.
2. Open it. The first run creates a folder next to it for the program and its records (about 30 MB).
3. Press **Start monitoring** at the top right. In **Settings**, enter your SSD's warranty limit (TBW) if you want a lifetime estimate.

Tested on Windows 10 22H2 only. The exe is not code-signed, so Windows or your antivirus may warn you; compare its SHA256 with the one on the Releases page. "Who wrote it" is estimated from file growth and checked against disk counters, not measured per program. It never deletes, moves or stops anything, and it never connects to the internet.

## 授權

[MIT](LICENSE)
