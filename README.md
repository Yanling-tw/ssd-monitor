# 硬碟監測（ssd-monitor）

在背景看著 Windows 的硬碟：每小時、每天、每週寫了多少，**是誰寫的**，SSD 還剩多少壽命，突然冒出大檔時提醒。

*A tiny Windows background monitor for SSD wear: how much is written, by whom, drive health, and big-file alerts. Pure Python standard library, no admin rights, no network. The interface is in Traditional Chinese.*

![總覽畫面（示範資料）](docs/overview.png)

![警報通知（示範資料）](docs/alert.png)

## 特色

- **寫入量**：Windows 回報的實際寫入量，分每小時、每日、每週。
- **誰寫的**：程式、資料夾、檔案；Chrome 擴充功能會顯示名稱。
- **SSD 健康度**：累計寫入、剩餘壽命、溫度、照目前速度還能用多久（NVMe）。
- **警報**：大檔、資料夾暴增、每小時與每天寫入量、溫度與健康度。門檻都能調。
- **後來怎麼了**：大檔標示還在、在回收桶、已移走、已刪除，或在重開機期間消失。
- **省資源**：平常休眠，每 30 分鐘才存檔一次。開發機實測處理器約 0.35%、記憶體約 35 MB、一天寫約 9 MB。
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

1. 到右邊的 **Releases** 下載 `硬碟監測-版本.zip`（打包好的，不用裝 Python），解壓縮到一個**固定的資料夾**。有傳統硬碟的話放那裡更好，紀錄就不會寫進 SSD。
2. 打包版雙擊 `硬碟監測.exe`；原始碼雙擊 `硬碟監測.pyw`。
3. 按右上角「開始監測」。
4. 到「設定」：
   - 把「SSD 保固寫入量」改成**你那顆 SSD 的規格**（包裝或官網寫的 TBW）。預設 110 TB 只是起始值，不改的話壽命估計會不準。
   - 需要的話，打開「開機自動執行」。

右下角會出現藍紫色長條圖圖示。Windows 可能先把它收在「^」裡，拖出來就會一直顯示。

更多說明在 [使用說明.txt](使用說明.txt)。

打包版沒有數位簽章，防毒軟體或 Windows 可能會警告。**只從這裡的 Releases 下載**，並用下面的指令核對檔案雜湊值和 Releases 頁寫的是否相同；不同就代表檔案被改過。不放心的話，可以直接用原始碼執行，或自己打包。

```powershell
Get-FileHash .\硬碟監測-1.1.0.zip
```

## 讓 AI 查詢（可不用）

監測本身完全不用 AI。想讓 AI 助理幫你看數據的話，內建一個**只能讀取**的 MCP 伺服器：

1. 在「設定」打開「允許 AI 查詢」。預設是關的。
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

- 「誰寫的」是從檔案變大推算的。直接改寫舊檔內容的量看不出來；寫完就刪的暫存檔可能偏高。
- 只知道檔案何時被刪，不知道是誰刪的。刪除會還你空間，但不會還 SSD 壽命。
- 毛玻璃視窗用到沒有公開文件的 Windows 功能，之後的 Windows 更新可能讓外觀改變；打不開時會自動改用瀏覽器。
- SATA SSD 和 USB 硬碟通常讀不到健康度，只有寫入量。
- 只支援 NTFS 和 ReFS 的固定磁碟；隨身碟、網路與雲端虛擬磁碟會略過。
- 分頁檔放在兩個以上磁碟時，不會列入「誰寫的」。

## 開發

```powershell
python -B tests\test_all.py
python -B tests\test_app.py
python -B tests\test_mcp.py
python -B tests\test_tray.py
```

以上不會碰真實紀錄。`tests\live_delete.py` 會真的寫檔、刪檔（只動自己建的測試檔）。

| 檔案 | 用途 |
|---|---|
| `app/monitor.py` | 背景主程式 |
| `app/win.py` | Windows 系統呼叫，全部唯讀 |
| `app/tracker.py` | 檔案變動換算成誰寫了多少 |
| `app/store.py`、`app/report.py` | 紀錄與整理 |
| `app/app.py`、`app/app.html` | 畫面 |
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

- 成品在 `dist\硬碟監測`，可以傳給別人的壓縮檔在 `dist`。
- 重新打包只換程式，不動 `dist\硬碟監測` 裡的設定和紀錄。打包版正在執行時會拒絕打包。
- 要改版本號，改 `VERSION`。
- `python -B tests\test_packed.py` 會解開壓縮檔實際執行一遍。

原始碼版和打包版可以放在同一台電腦，但同時只能有一份在監測，兩邊的紀錄也分開。

## 授權

[MIT](LICENSE)
