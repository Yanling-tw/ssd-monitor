// 給一般使用者的單一 exe。裡面包著整個程式：
// 第一次（或換新版本時）解開到旁邊的「硬碟監測」資料夾，之後只負責打開它，不會每次重新解壓縮，避免白白寫入硬碟。
// 由 pack.py 用 Windows 內建的 C# 編譯器編譯；@VERSION@、@BUILD@ 會換成實際內容。
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("硬碟監測")]
[assembly: AssemblyProduct("硬碟監測")]
[assembly: AssemblyCopyright("MIT License")]
[assembly: AssemblyVersion("@VERSION@.0")]
[assembly: AssemblyFileVersion("@VERSION@.0")]
[assembly: AssemblyInformationalVersion("@VERSION@")]

static class Launcher
{
    const string NAME = "硬碟監測", VERSION = "@VERSION@", BUILD = "@BUILD@";
    static readonly string Test = Environment.GetEnvironmentVariable("SSDMON_TEST") ?? "";
    static readonly string Here = AppDomain.CurrentDomain.BaseDirectory, Home = Path.Combine(Here, NAME);
    static readonly string Exe = Path.Combine(Home, NAME + ".exe"), Inside = Path.Combine(Home, "_internal"), Mark = Path.Combine(Inside, "build.txt");

    [STAThread]
    static int Main()
    {
        bool first;
        using (new Mutex(true, "Local\\ssdmon-" + Test + "launcher", out first))
        {
            if (!first) return 0;                        // 連點兩下時只做一次
            try
            {
                bool watching = false;
                if (!Ready())
                {
                    if (!Ask()) return 1;
                    watching = Free(Exe) ? false : StopMonitor();
                    Install();
                }
                if (watching)
                {
                    Open("--monitor");
                    for (int i = 0; i < 50 && !Held("monitor"); i++) Thread.Sleep(200);   // 等監測起來，畫面一打開才是對的
                }
                Open("");
                return 0;
            }
            catch (Exception e)
            {
                Say("沒有完成：" + e.Message + "\n\n你的紀錄和設定沒有被更動。", MessageBoxButtons.OK);
                return 2;
            }
        }
    }

    // 已經裝好同一版，或旁邊的比較新
    static bool Ready()
    {
        if (!File.Exists(Exe) || !File.Exists(Mark)) return false;
        string[] have = File.ReadAllText(Mark).Trim().Split(' ');
        Version v;
        return have.Length == 2 && (have[1] == BUILD || Version.TryParse(have[0], out v) && v > new Version(VERSION));
    }

    static bool Ask()
    {
        if (Path.GetFullPath(Here).StartsWith(Path.GetFullPath(Path.GetTempPath()), StringComparison.OrdinalIgnoreCase) && Test == "")
        {
            Say("請先把這個檔案放到固定的資料夾（例如「文件」）再打開。\n現在的位置是暫存區，紀錄會不見。", MessageBoxButtons.OK);
            return false;
        }
        if (File.Exists(Exe)) return true;               // 換新版本：不用再問
        return Say("第一次使用，會在這裡建立「" + NAME + "」資料夾，程式和紀錄都放在裡面，大約 30 MB：\n\n" + Home +
                   "\n\n有傳統硬碟的話，可以先把這個檔案搬過去，完全不寫到 SSD。\n要在這裡開始嗎？", MessageBoxButtons.YesNo) == DialogResult.Yes;
    }

    static bool Free(string file)
    {
        if (!File.Exists(file)) return true;
        try { using (File.Open(file, FileMode.Open, FileAccess.ReadWrite, FileShare.None)) return true; }
        catch (IOException) { return false; }
    }

    static bool Held(string name)
    {
        Mutex m;
        if (!Mutex.TryOpenExisting("Local\\ssdmon-" + Test + name, out m)) return false;
        m.Dispose();
        return true;
    }

    // 換新版本前，請正在執行的舊版自己存檔後結束。回傳原本有沒有在監測。
    static bool StopMonitor()
    {
        while (Held("app"))
            if (Say("要換成新版本。請先關掉「" + NAME + "」的畫面，再按「確定」。\n紀錄和設定都會保留。", MessageBoxButtons.OKCancel) != DialogResult.OK)
                throw new Exception("你取消了更新");
        if (Free(Exe)) return false;                     // 正在監測的是別的資料夾那一份，不動它
        bool was = Held("monitor");
        EventWaitHandle stop;
        if (was && EventWaitHandle.TryOpenExisting("Local\\ssdmon-" + Test + "stop", out stop)) using (stop) stop.Set();
        for (int i = 0; i < 100 && !Free(Exe) && (i < 15 || Held("monitor")); i++) Thread.Sleep(200);
        // 監測已經存檔結束，剩下的只可能是還開著的通知；內容都在「警報」頁，可以直接收掉
        if (!Held("monitor") && !Free(Exe))
            foreach (Process p in Process.GetProcessesByName(NAME))
                using (p)
                    try { if (string.Equals(p.MainModule.FileName, Exe, StringComparison.OrdinalIgnoreCase)) { p.Kill(); p.WaitForExit(5000); } }
                    catch (InvalidOperationException) { }
        for (int i = 0; i < 25 && !Free(Exe); i++) Thread.Sleep(200);
        if (!Free(Exe)) throw new Exception("舊版還在執行。請在右下角圖示按右鍵選「停止監測」，再打開一次");
        return was;
    }

    static void Install()
    {
        if (!Free(Path.Combine(Home, "ssd-monitor-mcp.exe"))) throw new Exception("AI 助理正在使用查詢程式，請先關掉 AI 助理");
        string fresh = Path.Combine(Home, "_new");
        if (Directory.Exists(fresh)) Directory.Delete(fresh, true);
        Directory.CreateDirectory(fresh);
        using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload"))
        using (ZipArchive z = new ZipArchive(s))
            z.ExtractToDirectory(fresh);
        // 全部解開成功才換掉舊的；只換程式，不碰 data 和 設定.json
        if (Directory.Exists(Inside)) Directory.Delete(Inside, true);
        Directory.Move(Path.Combine(fresh, "_internal"), Inside);
        foreach (string f in Directory.GetFiles(fresh))
        {
            string to = Path.Combine(Home, Path.GetFileName(f));
            File.Delete(to);
            File.Move(f, to);
        }
        Directory.Delete(fresh, true);
        File.WriteAllText(Mark, VERSION + " " + BUILD);  // 最後才寫：中途失敗，下次會重做
    }

    static void Open(string args)
    {
        Process.Start(new ProcessStartInfo(Exe, args) { WorkingDirectory = Home, UseShellExecute = false }).Dispose();
    }

    static DialogResult Say(string text, MessageBoxButtons buttons)
    {
        if (Test != "") { Console.Error.WriteLine(text); return DialogResult.Yes; }  // 自動測試時不跳視窗
        Application.EnableVisualStyles();
        return MessageBox.Show(text, NAME, buttons, MessageBoxIcon.Information);
    }
}
