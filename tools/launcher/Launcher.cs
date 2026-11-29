// myFoam.exe — Windows başlatıcısı (C# 5 / .NET Framework 4, bağımlılıksız)
//  * Yerli mod (varsayılan): exe yanındaki runtime\ klasöründe gömülü Python + OpenFOAM v2606 (Windows/mingw
//    derlemesi) + MS-MPI vardır; WSL, kurulum veya yönetici izni gerekmez. Sunucu runtime\python\python.exe ile çalışır.
//  * WSL modu (yedek / myFoam.ini'de distro=): WSL içinde myFoam sunucusunu (python3 server/app.py) başlatır.
//  * Hazır olunca arayüzü
//    Edge/Chrome "uygulama penceresi" olarak (adres çubuksuz) açar.
//  * Sistem tepsisinde durur: arayüzü aç, tarayıcıda aç, günlük, yeniden başlat, çıkış.
//  * Exe, server/ ve web/ klasörlerinin yanındaysa onları kullanır (geliştirme modu);
//    değilse içine gömülü uygulamayı %LOCALAPPDATA%\myFoam\app-<sürüm> altına çıkarır (taşınabilir).
//  * Ayarlar: myFoam.ini (exe yanında ya da %APPDATA%\myFoam\) — distro=, port=, window=app|browser
//  * Gömülü çalışma ortamı: exe yanında myFoam-runtime-*.tar.gz varsa ilk açılışta "myFoam" adlı ayrı bir WSL
//    dağıtımı olarak içe aktarılır (kullanıcının kendi Ubuntu'suna dokunulmaz); kaldırma: wsl --unregister myFoam
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("myFoam")]
[assembly: AssemblyDescription("OpenFOAM v2606 web arayüzü başlatıcısı")]
[assembly: AssemblyProduct("myFoam")]
[assembly: AssemblyCompany("Salih Said ÇATALBAŞ")]
[assembly: AssemblyCopyright("Salih Said ÇATALBAŞ — kamu malı (The Unlicense), serbestçe kullanılabilir ve değiştirilebilir")]
[assembly: AssemblyVersion("1.5.2.0")]
[assembly: AssemblyFileVersion("1.5.2.0")]

namespace MyFoam
{
    static class Program
    {
        [STAThread]
        static void Main(string[] args)
        {
            bool created;
            // --plan / --selftest are non-interactive checks: they must not just hand over to a running instance
            bool check = Array.IndexOf(args, "--plan") >= 0 || Array.IndexOf(args, "--selftest") >= 0;
            using (Mutex m = new Mutex(true, check ? "Local\\myFoamLauncherCheck" + Process.GetCurrentProcess().Id : "Local\\myFoamLauncher", out created))
            {
                if (!created)
                {
                    // already running: just open another UI window
                    int p = Launcher.ReadRunningPort();
                    if (p > 0) Launcher.OpenUi(p, "app");
                    return;
                }
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Launcher l = new Launcher(args);
                Application.Run(l);
            }
        }
    }

    class Launcher : ApplicationContext
    {
        readonly string dataDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "myFoam");
        string appDir;
        string distro;
        int port = 8642;
        string windowMode = "app";
        Process server;
        bool ownServer;
        Process uiProc;
        NotifyIcon tray;
        string logPath;
        StreamWriter logWriter;
        readonly object logLock = new object();
        SplashForm splash;
        bool quitting;
        readonly Control ui;
        string selftest;
        string planFile;
        string iniRuntime;      // myFoam.ini: runtime=<klasör>
        string iniMode;         // myFoam.ini: mode=native|wsl
        string nativeRt;        // runtime klasörü (python\, openfoam\, msmpi\)
        bool native;
        public const string RuntimeDistro = "myFoam";

        public Launcher(string[] args)
        {
            ui = new Control();
            ui.CreateControl();
            IntPtr forceHandle = ui.Handle;
            Directory.CreateDirectory(dataDir);
            logPath = Path.Combine(dataDir, "server.log");
            ReadIni();
            for (int i = 0; i < args.Length; i++)
            {
                if (args[i] == "--port" && i + 1 < args.Length) int.TryParse(args[++i], out port);
                else if (args[i] == "--distro" && i + 1 < args.Length) distro = SafeDistro(args[++i]);
                else if (args[i] == "--browser") windowMode = "browser";
                else if (args[i] == "--selftest" && i + 1 < args.Length) selftest = args[++i];
                else if (args[i] == "--plan" && i + 1 < args.Length) planFile = args[++i];
                else if (args[i] == "--runtime" && i + 1 < args.Length) iniRuntime = args[++i];
                else if (args[i] == "--wsl") iniMode = "wsl";
            }
            if (planFile != null)
            {
                // dry run: report what the launcher would do (WSL, runtime package, distro) without changing anything
                ThreadPool.QueueUserWorkItem(delegate { WritePlan(); OnUi(delegate { ExitThread(); }); });
                return;
            }
            tray = new NotifyIcon();
            tray.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            tray.Text = "myFoam — başlatılıyor…";
            tray.Visible = true;
            ContextMenuStrip menu = new ContextMenuStrip();
            menu.Items.Add("Arayüzü aç", null, delegate { OpenUi(port, windowMode); });
            menu.Items.Add("Varsayılan tarayıcıda aç", null, delegate { OpenUi(port, "browser"); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Sunucu günlüğü", null, delegate { try { Process.Start("notepad.exe", "\"" + logPath + "\""); } catch { } });
            menu.Items.Add("Sunucuyu yeniden başlat", null, delegate { RestartServer(); });
            ToolStripMenuItem rt = new ToolStripMenuItem("Çalışma ortamı (OpenFOAM)");
            rt.DropDownItems.Add("Durum…", null, delegate { ThreadPool.QueueUserWorkItem(delegate { ShowRuntimeStatus(); }); });
            ToolStripItem rtInstall = rt.DropDownItems.Add("Gömülü OpenFOAM'u paketten kur…", null, delegate { ThreadPool.QueueUserWorkItem(delegate { InstallFromMenu(); }); });
            ToolStripItem rtRemove = rt.DropDownItems.Add("Gömülü OpenFOAM'u kaldır…", null, delegate { ThreadPool.QueueUserWorkItem(delegate { RemoveRuntime(); }); });
            rt.DropDownOpening += delegate
            {
                if (native) { rtInstall.Visible = false; rtRemove.Visible = false; return; }
                bool inst = DistroExists(RuntimeDistro);
                rtInstall.Enabled = !inst && FindRuntimePackage() != null;
                rtRemove.Enabled = inst;
            };
            menu.Items.Add(rt);
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Hakkında", null, delegate { ShowAbout(); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Çıkış (sunucuyu durdur)", null, delegate { Quit(); });
            tray.ContextMenuStrip = menu;
            tray.DoubleClick += delegate { OpenUi(port, windowMode); };
            splash = new SplashForm();
            if (selftest == null) splash.Show();
            ThreadPool.QueueUserWorkItem(delegate { Startup(); });
        }

        public const string Author = "Salih Said ÇATALBAŞ";
        public const string Contact = "saidcatalbas@gmail.com";

        static void ShowAbout()
        {
            string v = Assembly.GetExecutingAssembly().GetName().Version.ToString(3);
            DialogResult r = MessageBox.Show(
                "myFoam " + v + " — OpenFOAM v2606 için web arayüzü\n\n" +
                Author + " tarafından üretilmiştir.\n\n" +
                "Özgür yazılımdır: myFoam'un kendi kodu kamu malı olarak (The Unlicense) yayımlanmıştır. Yazarın koyduğu bir lisans koşulu yoktur; herkes dilediği gibi indirebilir, kullanabilir, değiştirebilir ve dağıtabilir. Hiçbir garanti verilmez. Paketteki OpenFOAM, Python, MS-MPI ve MSYS2/GCC kendi lisanslarına tabidir.\n\n" +
                "İletişim: " + Contact + "\n\n" +
                "OpenFOAM® OpenCFD Ltd.'nin tescilli markasıdır; myFoam, OpenCFD tarafından üretilmemiş veya onaylanmamıştır.\n\n" +
                "E-posta göndermek için Evet'e tıklayın.",
                "myFoam hakkında", MessageBoxButtons.YesNo, MessageBoxIcon.Information, MessageBoxDefaultButton.Button2);
            if (r == DialogResult.Yes)
            {
                try { Process.Start("mailto:" + Contact + "?subject=myFoam"); } catch { }
            }
        }

        // ------------------------------------------------------------------ config
        void ReadIni()
        {
            string[] cands = new string[] {
                Path.Combine(Path.GetDirectoryName(Application.ExecutablePath), "myFoam.ini"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "myFoam", "myFoam.ini") };
            foreach (string f in cands)
            {
                if (!File.Exists(f)) continue;
                foreach (string raw in File.ReadAllLines(f))
                {
                    string line = raw.Trim();
                    if (line.StartsWith("#") || line.StartsWith(";") || !line.Contains("=")) continue;
                    string k = line.Substring(0, line.IndexOf('=')).Trim().ToLowerInvariant();
                    string v = line.Substring(line.IndexOf('=') + 1).Trim();
                    if (k == "distro" && v.Length > 0) distro = SafeDistro(v);
                    else if (k == "runtime" && v.Length > 0) iniRuntime = Environment.ExpandEnvironmentVariables(v);
                    else if (k == "mode" && v.Length > 0) iniMode = v.ToLowerInvariant();
                    else if (k == "port") int.TryParse(v, out port);
                    else if (k == "window") windowMode = v;
                }
                break;
            }
        }

        void Status(string s)
        {
            Log("[başlatıcı] " + DateTime.Now.ToString("HH:mm:ss.fff") + " " + s);
            if (splash != null && !splash.IsDisposed)
            {
                try { splash.BeginInvoke((MethodInvoker)delegate { splash.SetStatus(s); }); } catch { }
            }
        }

        void Log(string s)
        {
            lock (logLock)
            {
                try
                {
                    if (logWriter == null) logWriter = new StreamWriter(new FileStream(logPath, FileMode.Create, FileAccess.Write, FileShare.ReadWrite), new UTF8Encoding(false));
                    logWriter.WriteLine(s);
                    logWriter.Flush();
                }
                catch { }
            }
        }

        // ------------------------------------------------------------------ startup
        void Startup()
        {
            try
            {
                if (string.IsNullOrEmpty(distro) && iniMode != "wsl")
                {
                    nativeRt = FindNativeRuntime();
                    if (nativeRt != null)
                    {
                        native = true;
                        StartupNative();
                        return;
                    }
                    // a runtime found by searching (not next to the exe, not chosen before): it runs python.exe from
                    // there, so the user confirms it once (then it is remembered)
                    string found = FindDiscoveredRuntime();
                    if (found != null)
                    {
                        if (selftest != null) { nativeRt = found; native = true; StartupNative(); return; }
                        OnUi(delegate { ConfirmRuntime(found); });
                        return;
                    }
                    // no Windows runtime anywhere: never fall back to WSL silently — ask what to do
                    Log("[başlatıcı] yerli çalışma ortamı bulunamadı; aranan yerler:\n  " + string.Join("\n  ", RuntimeCandidates().ToArray()));
                    if (selftest != null) { Fail("Çalışma ortamı (runtime klasörü) bulunamadı", string.Join("\n", RuntimeCandidates().ToArray())); return; }
                    OnUi(AskRuntime);
                    return;
                }
                StartupWsl();
            }
            catch (Exception ex)
            {
                Fail("Başlatma hatası", ex.ToString());
            }
        }

        /// <summary>A runtime found in a release folder near the exe: use it only after the user says so (remembered).</summary>
        void ConfirmRuntime(string rt)
        {
            IWin32Window owner = (splash != null && !splash.IsDisposed) ? (IWin32Window)splash : null;
            DialogResult r = MessageBox.Show(owner,
                "Bu exe'nin yanında çalışma ortamı (runtime klasörü) yok, ama şu klasörde bir myFoam çalışma ortamı bulundu:\n\n" +
                rt + "\n\nBu çalışma ortamı kullanılsın mı? myFoam bu seçimi hatırlar ve bir daha sormaz.\n\n" +
                "Hayır: başka bir klasör seç ya da WSL ile çalış",
                "myFoam — çalışma ortamı", MessageBoxButtons.YesNo, MessageBoxIcon.Question);
            if (r == DialogResult.Yes)
            {
                RememberRuntime(rt);
                nativeRt = rt;
                native = true;
                ThreadPool.QueueUserWorkItem(delegate
                {
                    try { StartupNative(); } catch (Exception ex) { Fail("Başlatma hatası", ex.ToString()); }
                });
                return;
            }
            AskRuntime();
        }

        /// <summary>No runtime found: let the user point at it (remembered), use WSL deliberately, or quit.</summary>
        void AskRuntime()
        {
            string exeDir = Path.GetDirectoryName(Application.ExecutablePath);
            IWin32Window owner = (splash != null && !splash.IsDisposed) ? (IWin32Window)splash : null;
            DialogResult r = MessageBox.Show(owner,
                "myFoam'un Windows çalışma ortamı (runtime klasörü: gömülü Python + OpenFOAM) bulunamadı.\n\n" +
                "Bu exe şurada çalışıyor:\n" + exeDir + "\n\n" +
                "myFoam-<sürüm>-windows.zip dosyasını bir klasöre açıp içindeki myFoam.exe'yi çalıştırmanız yeterlidir. " +
                "Zip'i zaten açtıysanız o klasörü şimdi gösterebilirsiniz; myFoam yeri hatırlar.\n\n" +
                "Evet: açılmış myFoam klasörünü (ya da runtime klasörünü) seç\n" +
                "Hayır: WSL içindeki OpenFOAM ile çalış (eski yöntem)\n" +
                "İptal: kapat",
                "myFoam — çalışma ortamı bulunamadı", MessageBoxButtons.YesNoCancel, MessageBoxIcon.Warning);
            if (r == DialogResult.Yes)
            {
                using (FolderBrowserDialog dlg = new FolderBrowserDialog())
                {
                    dlg.Description = "Açılmış myFoam klasörünü (içinde runtime\\ olan) ya da runtime klasörünü seçin";
                    dlg.ShowNewFolderButton = false;
                    if (dlg.ShowDialog(owner) == DialogResult.OK)
                    {
                        string rt = RuntimeIn(dlg.SelectedPath);
                        if (rt == null)
                        {
                            MessageBox.Show(owner, "Seçilen klasörde çalışma ortamı yok (python\\python.exe ve openfoam\\OpenFOAM-v* bekleniyor):\n" + dlg.SelectedPath,
                                            "myFoam", MessageBoxButtons.OK, MessageBoxIcon.Error);
                            AskRuntime();
                            return;
                        }
                        RememberRuntime(rt);
                        nativeRt = rt;
                        native = true;
                        ThreadPool.QueueUserWorkItem(delegate
                        {
                            try { StartupNative(); } catch (Exception ex) { Fail("Başlatma hatası", ex.ToString()); }
                        });
                        return;
                    }
                }
                AskRuntime();
                return;
            }
            if (r == DialogResult.No)
            {
                ThreadPool.QueueUserWorkItem(delegate
                {
                    try { StartupWsl(); } catch (Exception ex) { Fail("Başlatma hatası", ex.ToString()); }
                });
                return;
            }
            Quit();
        }

        void StartupWsl()
        {
            try
            {
                Status("WSL denetleniyor…");
                if (!WslAvailable())
                {
                    OnUi(OfferWslInstall);
                    return;
                }
                Status("WSL dağıtımı aranıyor…");
                if (string.IsNullOrEmpty(distro))
                {
                    if (DistroExists(RuntimeDistro))
                    {
                        distro = RuntimeDistro;
                        Log("[başlatıcı] gömülü çalışma ortamı kullanılıyor (" + RuntimeDistro + ")");
                    }
                    else
                    {
                        string any;
                        string foam = FindFoamDistro(out any);
                        string pkg = FindRuntimePackage();
                        if (pkg != null && AskInstallRuntime(pkg, foam))
                        {
                            if (!InstallRuntime(pkg)) return;
                            distro = RuntimeDistro;
                        }
                        else distro = foam;
                    }
                }
                if (string.IsNullOrEmpty(distro))
                {
                    Fail("OpenFOAM kurulu bir WSL dağıtımı bulunamadı.",
                         "myFoam, OpenFOAM'u WSL (Windows Subsystem for Linux) içinde çalıştırır. İki yol var:\n\n" +
                         "1) Gömülü çalışma ortamı: myFoam-runtime-v2606.tar.gz paketini bu exe'nin yanına koyup myFoam'u yeniden açın; " +
                         "OpenFOAM v2606 + derleyici ayrı bir 'myFoam' dağıtımına kurulur.\n\n" +
                         "2) Kendi kurulumunuz: Ubuntu-24.04 içinde OpenFOAM v2606 kurun (/usr/lib/openfoam/openfoam2606).\n\n" +
                         "Belirli bir dağıtım için exe yanına myFoam.ini koyun:  distro=Ubuntu-24.04");
                    return;
                }
                Status("Uygulama dosyaları hazırlanıyor…");
                appDir = ResolveAppDir();
                // reuse a myFoam server that is already running on the port
                if (IsMyFoam(port))
                {
                    Status("Çalışan myFoam sunucusu bulundu (port " + port + ")");
                    ownServer = false;
                    Ready();
                    return;
                }
                if (PortBusy(port))
                {
                    int p = port;
                    for (int i = 1; i < 30 && PortBusy(p); i++) p = port + i;
                    Log("[başlatıcı] port " + port + " dolu, " + p + " kullanılacak");
                    port = p;
                }
                StartServer();
            }
            catch (Exception ex)
            {
                Fail("Başlatma hatası", ex.ToString());
            }
        }

        // ------------------------------------------------------------------ native (no WSL)
        /// <summary>Trusted runtime (myFoam.ini, next to the exe, or chosen by the user before), or null.</summary>
        string FindNativeRuntime()
        {
            foreach (string d in TrustedCandidates())
            {
                if (IsRuntime(d))
                {
                    string full = Path.GetFullPath(d);
                    Log("[başlatıcı] çalışma ortamı: " + full);
                    return full;
                }
            }
            return null;
        }

        static bool IsRuntime(string d)
        {
            try { return !string.IsNullOrEmpty(d) && File.Exists(Path.Combine(d, "python", "python.exe")) && FoamRoot(d) != null; }
            catch { return false; }
        }

        /// <summary>Where a Windows runtime may be, in priority order: myFoam.ini / --runtime, next to the exe, the folder the
        /// user pointed at last time, an extracted release next to (or one level above) the exe — also the
        /// "Tümünü ayıkla" layout myFoam-x-windows\myFoam-x\runtime — and the build area %USERPROFILE%\myFoam-dagitim.</summary>
        List<string> RuntimeCandidates()
        {
            string exeDir = Path.GetDirectoryName(Application.ExecutablePath);
            List<string> c = TrustedCandidates();
            AddReleaseRuntimes(c, exeDir);
            AddReleaseRuntimes(c, Path.GetDirectoryName(exeDir));
            AddReleaseRuntimes(c, Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "myFoam-dagitim"));
            return c;
        }

        /// <summary>Places the user decided on: myFoam.ini / --runtime, next to the exe, the folder confirmed before.</summary>
        List<string> TrustedCandidates()
        {
            string exeDir = Path.GetDirectoryName(Application.ExecutablePath);
            List<string> c = new List<string>();
            if (!string.IsNullOrEmpty(iniRuntime)) c.Add(iniRuntime);
            c.Add(Path.Combine(exeDir, "runtime"));
            string remembered = RememberedRuntime();
            if (remembered != null) c.Add(remembered);
            return c;
        }

        /// <summary>First runtime found by searching release folders (needs the user's confirmation), or null.</summary>
        string FindDiscoveredRuntime()
        {
            List<string> trusted = TrustedCandidates();
            foreach (string d in RuntimeCandidates())
            {
                if (trusted.Contains(d) || !IsRuntime(d)) continue;
                string full = Path.GetFullPath(d);
                Log("[başlatıcı] bulunan çalışma ortamı (onay gerekir): " + full);
                return full;
            }
            return null;
        }

        static void AddReleaseRuntimes(List<string> c, string dir)
        {
            if (string.IsNullOrEmpty(dir) || !Directory.Exists(dir)) return;
            List<string> found = new List<string>();
            try
            {
                foreach (string d in Directory.GetDirectories(dir, "myFoam-*"))
                {
                    found.Add(Path.Combine(d, "runtime"));
                    foreach (string s in Directory.GetDirectories(d, "myFoam-*")) found.Add(Path.Combine(s, "runtime"));
                }
            }
            catch { return; }
            // newest release first (myFoam-1.10.0 after myFoam-1.9.0)
            found.Sort(delegate(string a, string b) { return VersionOf(b).CompareTo(VersionOf(a)); });
            foreach (string f in found) if (!c.Contains(f)) c.Add(f);
        }

        static Version VersionOf(string runtimeDir)
        {
            string name = Path.GetFileName(Path.GetDirectoryName(runtimeDir)) ?? "";
            System.Text.RegularExpressions.Match m = System.Text.RegularExpressions.Regex.Match(name, @"(\d+)\.(\d+)(?:\.(\d+))?");
            if (!m.Success) return new Version(0, 0);
            return new Version(int.Parse(m.Groups[1].Value), int.Parse(m.Groups[2].Value), m.Groups[3].Success ? int.Parse(m.Groups[3].Value) : 0);
        }

        /// <summary>A runtime inside a folder the user picked: the folder itself, its runtime\, or myFoam-*\runtime below it.</summary>
        static string RuntimeIn(string dir)
        {
            if (IsRuntime(dir)) return Path.GetFullPath(dir);
            if (IsRuntime(Path.Combine(dir, "runtime"))) return Path.GetFullPath(Path.Combine(dir, "runtime"));
            List<string> c = new List<string>();
            AddReleaseRuntimes(c, dir);
            foreach (string d in c) if (IsRuntime(d)) return Path.GetFullPath(d);
            return null;
        }

        /// <summary>WSL distribution names go into wsl.exe command lines: allow only plain names.</summary>
        static string SafeDistro(string d)
        {
            return System.Text.RegularExpressions.Regex.IsMatch(d ?? "", @"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$") ? d : null;
        }

        static string RememberFile()
        {
            return Path.Combine(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "myFoam"), "runtime-path.txt");
        }

        static string RememberedRuntime()
        {
            try { string p = File.ReadAllText(RememberFile()).Trim(); return p.Length > 0 ? p : null; } catch { return null; }
        }

        static void RememberRuntime(string rt)
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(RememberFile()));
                File.WriteAllText(RememberFile(), rt);
            }
            catch { }
        }

        static string FoamRoot(string rt)
        {
            string of = Path.Combine(rt, "openfoam");
            if (!Directory.Exists(of)) return null;
            string[] ds = Directory.GetDirectories(of, "OpenFOAM-v*");
            Array.Sort(ds);
            for (int i = ds.Length - 1; i >= 0; i--)
                if (Directory.Exists(Path.Combine(ds[i], "platforms"))) return ds[i];
            return null;
        }

        void StartupNative()
        {
            Log("[başlatıcı] yerli mod: " + nativeRt + " (OpenFOAM: " + FoamRoot(nativeRt) + ")");
            distro = "Windows (yerli)";
            Status("Uygulama dosyaları hazırlanıyor…");
            appDir = ResolveAppDirNative();
            string body = MyFoamEnv(port);
            if (body != null && body.Contains("\"native\": true"))
            {
                Status("Çalışan myFoam sunucusu bulundu (port " + port + ")");
                ownServer = false;
                Ready();
                return;
            }
            if (body != null || PortBusy(port))
            {
                int p = port;
                for (int i = 1; i < 30 && (PortBusy(p) || MyFoamEnv(p) != null); i++) p = port + i;
                Log("[başlatıcı] port " + port + " dolu, " + p + " kullanılacak");
                port = p;
            }
            StartServer();
        }

        string ResolveAppDirNative()
        {
            string exeDir = Path.GetDirectoryName(Application.ExecutablePath);
            if (File.Exists(Path.Combine(exeDir, "server", "app.py")) && File.Exists(Path.Combine(exeDir, "web", "index.html")))
            {
                Log("[başlatıcı] geliştirme modu: " + exeDir);
                return exeDir;
            }
            Stream rs = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip");
            if (rs == null) throw new Exception("Gömülü uygulama bulunamadı ve exe, server/ ile web/ klasörlerinin yanında değil.");
            byte[] data;
            using (MemoryStream ms = new MemoryStream()) { rs.CopyTo(ms); data = ms.ToArray(); }
            string hash;
            using (SHA1 sha = SHA1.Create()) hash = BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "").Substring(0, 10).ToLowerInvariant();
            string d = Path.Combine(dataDir, "app-" + hash);
            if (!File.Exists(Path.Combine(d, "server", "app.py")))
            {
                string t = d + ".tmp";
                if (Directory.Exists(t)) Directory.Delete(t, true);
                string tfull = Path.GetFullPath(t) + Path.DirectorySeparatorChar;
                using (ZipArchive z = new ZipArchive(new MemoryStream(data), ZipArchiveMode.Read))
                {
                    foreach (ZipArchiveEntry e in z.Entries)
                    {
                        string rel = e.FullName.Replace('/', '\\');
                        string target = Path.GetFullPath(Path.Combine(t, rel));
                        if (!target.StartsWith(tfull, StringComparison.OrdinalIgnoreCase)) continue;
                        if (rel.EndsWith("\\")) { Directory.CreateDirectory(target); continue; }
                        Directory.CreateDirectory(Path.GetDirectoryName(target));
                        using (Stream src = e.Open()) using (FileStream dst = File.Create(target)) src.CopyTo(dst);
                    }
                }
                if (Directory.Exists(d)) Directory.Delete(d, true);
                Directory.Move(t, d);
                foreach (string old in Directory.GetDirectories(dataDir, "app-*"))
                {
                    if (!string.Equals(old, d, StringComparison.OrdinalIgnoreCase)) { try { Directory.Delete(old, true); } catch { } }
                }
            }
            Log("[başlatıcı] gömülü uygulama: " + d);
            return d;
        }

        string ResolveAppDir()
        {
            string exeDir = Path.GetDirectoryName(Application.ExecutablePath);
            if (File.Exists(Path.Combine(exeDir, "server", "app.py")) && File.Exists(Path.Combine(exeDir, "web", "index.html")))
            {
                Log("[başlatıcı] geliştirme modu: " + exeDir);
                return exeDir;
            }
            Stream rs = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip");
            if (rs == null) throw new Exception("Gömülü uygulama bulunamadı ve exe, server/ ile web/ klasörlerinin yanında değil.");
            byte[] data;
            using (MemoryStream ms = new MemoryStream()) { rs.CopyTo(ms); data = ms.ToArray(); }
            string hash;
            using (SHA1 sha = SHA1.Create()) hash = BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "").Substring(0, 10).ToLowerInvariant();
            // extract inside the WSL file system (~/.myfoam/app-<hash>): fast Linux I/O and independent of
            // Windows-side folder virtualisation; older versions are removed
            string py =
                "import io,os,sys,shutil,zipfile\n" +
                "h=sys.argv[1]\n" +
                "base=os.path.expanduser('~/.myfoam')\n" +
                "d=os.path.join(base,'app-'+h)\n" +
                "if not os.path.isfile(os.path.join(d,'server','app.py')):\n" +
                "    t=d+'.tmp'\n" +
                "    shutil.rmtree(t,ignore_errors=True)\n" +
                "    z=zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read()))\n" +
                "    for i in z.infolist():\n" +
                "        n=i.filename.replace(chr(92),'/')\n" +
                "        p=os.path.join(t,n)\n" +
                "        if n.endswith('/'):\n" +
                "            os.makedirs(p,exist_ok=True); continue\n" +
                "        os.makedirs(os.path.dirname(p),exist_ok=True)\n" +
                "        open(p,'wb').write(z.read(i))\n" +
                "    shutil.rmtree(d,ignore_errors=True)\n" +
                "    os.rename(t,d)\n" +
                "    for x in os.listdir(base):\n" +
                "        if x.startswith('app-') and x!='app-'+h: shutil.rmtree(os.path.join(base,x),ignore_errors=True)\n" +
                "else:\n" +
                "    sys.stdin.buffer.read()\n" +
                "print(d)\n";
            string b64 = Convert.ToBase64String(Encoding.UTF8.GetBytes(py));
            ProcessStartInfo psi = new ProcessStartInfo("wsl.exe", "-d " + distro + " --exec python3 -c \"import base64;exec(base64.b64decode('" + b64 + "'))\" " + hash);
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardInput = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            psi.StandardErrorEncoding = Encoding.UTF8;
            string outp, err;
            using (Process p = Process.Start(psi))
            {
                p.StandardInput.BaseStream.Write(data, 0, data.Length);
                p.StandardInput.Close();
                outp = p.StandardOutput.ReadToEnd();
                err = p.StandardError.ReadToEnd();
                p.WaitForExit(60000);
            }
            string dir = outp.Trim();
            if (!dir.StartsWith("/")) throw new Exception("Uygulama WSL içine çıkarılamadı:\n" + outp + "\n" + err);
            Log("[başlatıcı] gömülü uygulama (WSL): " + dir);
            return dir;
        }

        static string RunCapture(string exe, string args, int timeoutMs, Encoding enc)
        {
            ProcessStartInfo psi = new ProcessStartInfo(exe, args);
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            if (enc != null) { psi.StandardOutputEncoding = enc; psi.StandardErrorEncoding = enc; }
            using (Process p = Process.Start(psi))
            {
                string o = p.StandardOutput.ReadToEnd();
                p.WaitForExit(timeoutMs);
                return o;
            }
        }

        static List<string> Distros()
        {
            List<string> names = new List<string>();
            string list;
            try { list = RunCapture("wsl.exe", "-l -q", 15000, Encoding.Unicode); }
            catch { return names; }
            foreach (string l in list.Split(new char[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries))
            {
                string n = l.Replace("\0", "").Trim();
                if (n.Length > 0 && !n.StartsWith("docker-desktop")) names.Add(n);
            }
            return names;
        }

        static bool DistroExists(string name)
        {
            foreach (string n in Distros()) if (string.Equals(n, name, StringComparison.OrdinalIgnoreCase)) return true;
            return false;
        }

        /// <summary>First distro with OpenFOAM installed (null if none); <paramref name="any"/> = first distro at all.</summary>
        string FindFoamDistro(out string any)
        {
            List<string> names = Distros();
            any = names.Count > 0 ? names[0] : null;
            foreach (string n in names)
            {
                if (n == RuntimeDistro) continue;
                try
                {
                    string o = RunCapture("wsl.exe", "-d " + n + " -- sh -c \"ls -d /usr/lib/openfoam/openfoam* /opt/openfoam* 2>/dev/null | head -1\"", 20000, Encoding.UTF8);
                    Log("[başlatıcı] " + n + ": " + o.Trim());
                    if (o.Trim().Length > 0) return n;
                }
                catch { }
            }
            return null;
        }

        // ------------------------------------------------------------------ WSL + embedded runtime
        static bool WslAvailable()
        {
            string sys = Environment.GetFolderPath(Environment.SpecialFolder.System);
            if (!File.Exists(Path.Combine(sys, "wsl.exe"))) return false;
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo("wsl.exe", "--status");
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.RedirectStandardOutput = true;
                psi.RedirectStandardError = true;
                psi.StandardOutputEncoding = Encoding.Unicode;
                using (Process p = Process.Start(psi))
                {
                    p.StandardOutput.ReadToEnd();
                    p.WaitForExit(20000);
                    return p.HasExited && p.ExitCode == 0;
                }
            }
            catch { return false; }
        }

        void OfferWslInstall()
        {
            if (splash != null) { splash.Close(); splash = null; }
            if (selftest != null) { Fail("WSL kurulu değil", "wsl --status başarısız"); return; }
            DialogResult r = MessageBox.Show(
                "myFoam, OpenFOAM'u WSL (Windows Subsystem for Linux) içinde çalıştırır ve bu bilgisayarda WSL etkin değil.\n\n" +
                "Şimdi kurulsun mu?  (wsl --install --no-distribution)\n" +
                "• Yönetici izni istenir.\n• Kurulumdan sonra bilgisayarı yeniden başlatmanız gerekir.\n" +
                "• Sonra myFoam'u tekrar açın; gömülü OpenFOAM paketi exe'nin yanındaysa otomatik kurulur.",
                "myFoam — WSL gerekli", MessageBoxButtons.YesNo, MessageBoxIcon.Question);
            if (r == DialogResult.Yes)
            {
                try
                {
                    ProcessStartInfo psi = new ProcessStartInfo("wsl.exe", "--install --no-distribution");
                    psi.UseShellExecute = true;
                    psi.Verb = "runas";
                    Process.Start(psi);
                }
                catch (Exception ex) { MessageBox.Show("WSL kurulumu başlatılamadı: " + ex.Message, "myFoam"); }
            }
            Quit();
        }

        /// <summary>myFoam-runtime-*.tar.gz / .tar / .wsl next to the exe (or in .\runtime), newest first.</summary>
        static string FindRuntimePackage()
        {
            string exeDir = Path.GetDirectoryName(Application.ExecutablePath);
            string best = null;
            DateTime bt = DateTime.MinValue;
            foreach (string d in new string[] { exeDir, Path.Combine(exeDir, "runtime") })
            {
                if (!Directory.Exists(d)) continue;
                foreach (string pat in new string[] { "myFoam-runtime*.tar.gz", "myFoam-runtime*.tar", "myFoam-runtime*.wsl" })
                {
                    foreach (string f in Directory.GetFiles(d, pat))
                    {
                        DateTime t = File.GetLastWriteTime(f);
                        if (t > bt) { bt = t; best = f; }
                    }
                }
            }
            return best;
        }

        bool AskInstallRuntime(string pkg, string foamDistro)
        {
            if (selftest != null) return false;
            bool yes = false;
            long mb = new FileInfo(pkg).Length / (1024 * 1024);
            ManualResetEvent done = new ManualResetEvent(false);
            OnUi(delegate
            {
                string msg = "Gömülü OpenFOAM çalışma ortamı bulundu:\n" + Path.GetFileName(pkg) + " (" + mb + " MB)\n\n" +
                             "Kurulsun mu? OpenFOAM v2606, derleyici (g++/wmake) ve myFoam'un ihtiyaçları ayrı bir 'myFoam' WSL dağıtımına " +
                             "kurulur (yaklaşık 1-2 dakika, diskte ~2,5 GB). Var olan Linux kurulumlarınız değişmez.\n\n" +
                             (foamDistro != null ? "Not: '" + foamDistro + "' içinde zaten OpenFOAM var. 'Hayır' derseniz o kullanılır.\n\n" : "") +
                             "Kaldırmak için: tepsi simgesi → Çalışma ortamı → Gömülü OpenFOAM'u kaldır.";
                yes = MessageBox.Show(msg, "myFoam — çalışma ortamı", MessageBoxButtons.YesNo, MessageBoxIcon.Question,
                                      foamDistro != null ? MessageBoxDefaultButton.Button2 : MessageBoxDefaultButton.Button1) == DialogResult.Yes;
                done.Set();
            });
            done.WaitOne();
            return yes;
        }

        bool InstallRuntime(string pkg)
        {
            string loc = Path.Combine(dataDir, "runtime");
            Directory.CreateDirectory(loc);
            Status("Gömülü OpenFOAM kuruluyor (bir kez; 1-3 dk)…");
            Log("[başlatıcı] wsl --import " + RuntimeDistro + " \"" + loc + "\" \"" + pkg + "\"");
            ProcessStartInfo psi = new ProcessStartInfo("wsl.exe", "--import " + RuntimeDistro + " \"" + loc + "\" \"" + pkg + "\" --version 2");
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.Unicode;
            string outp;
            int rc;
            using (Process p = Process.Start(psi))
            {
                outp = p.StandardOutput.ReadToEnd();
                p.WaitForExit(30 * 60 * 1000);
                rc = p.HasExited ? p.ExitCode : -1;
            }
            Log(outp.Replace("\0", ""));
            if (rc != 0 || !DistroExists(RuntimeDistro))
            {
                Fail("Gömülü çalışma ortamı kurulamadı (wsl --import, kod " + rc + ")", outp.Replace("\0", "") +
                     "\n\nDisk alanını ve paketin bütünlüğünü (SHA256) kontrol edin.");
                return false;
            }
            string chk = RunCapture("wsl.exe", "-d " + RuntimeDistro + " -- sh -c \"test -f /usr/lib/openfoam/openfoam2606/etc/bashrc && cat /etc/myfoam-runtime 2>/dev/null; echo OK\"", 60000, Encoding.UTF8);
            Log("[başlatıcı] çalışma ortamı: " + chk.Trim());
            if (!chk.Contains("OK") || !chk.Contains("openfoam"))
            {
                Fail("Çalışma ortamı kuruldu ama OpenFOAM bulunamadı", chk);
                return false;
            }
            Status("Çalışma ortamı hazır");
            return true;
        }

        void InstallFromMenu()
        {
            string pkg = FindRuntimePackage();
            if (pkg == null) { MessageBox.Show("Exe'nin yanında myFoam-runtime-*.tar.gz paketi yok.", "myFoam"); return; }
            if (!AskInstallRuntime(pkg, null)) return;
            if (InstallRuntime(pkg))
                MessageBox.Show("Gömülü OpenFOAM kuruldu. Kullanmak için myFoam'u kapatıp yeniden açın.\n(myFoam.ini içinde distro= satırı varsa kaldırın.)",
                                "myFoam", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }

        void ShowRuntimeStatus()
        {
            if (native)
            {
                string mpi = Path.Combine(nativeRt, "msmpi", "mpiexec.exe");
                MessageBox.Show(
                    "Çalışma ortamı: yerli Windows (WSL gerekmez)\n\n" +
                    "OpenFOAM: " + FoamRoot(nativeRt) + "\n" +
                    "Python: " + Path.Combine(nativeRt, "python") + "\n" +
                    "MPI (paralel): " + (File.Exists(mpi) ? "MS-MPI, gömülü" : "yok — yalnızca seri") + "\n\n" +
                    "Vakalar: " + Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "myFoam", "cases") + "\n" +
                    "Sunucu: http://localhost:" + port,
                    "myFoam — çalışma ortamı", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            bool inst = DistroExists(RuntimeDistro);
            string info = inst ? RunCapture("wsl.exe", "-d " + RuntimeDistro + " -- cat /etc/myfoam-runtime", 30000, Encoding.UTF8).Trim() : "";
            string pkg = FindRuntimePackage();
            MessageBox.Show(
                "Kullanılan dağıtım: " + (distro ?? "—") + "\n\n" +
                "Gömülü çalışma ortamı ('" + RuntimeDistro + "'): " + (inst ? "KURULU\n" + info : "kurulu değil") + "\n\n" +
                "Paket: " + (pkg ?? "exe yanında yok") + "\n" +
                "Konum: " + Path.Combine(dataDir, "runtime"),
                "myFoam — çalışma ortamı", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }

        void RemoveRuntime()
        {
            DialogResult r = MessageBox.Show(
                "'" + RuntimeDistro + "' WSL dağıtımı TAMAMEN silinecek (wsl --unregister " + RuntimeDistro + ").\n\n" +
                "İçindeki her şey kaybolur: OpenFOAM kurulumu VE bu ortamdaki vakalar/projeler (~/myFoam/cases, ~/myFoam/src).\n" +
                "Önce yedekleyin:  \\\\wsl.localhost\\" + RuntimeDistro + "\\home\\foam\\myFoam\n\n" +
                "Bu işlem geri alınamaz. Devam edilsin mi?",
                "myFoam — gömülü ortamı kaldır", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2);
            if (r != DialogResult.Yes) return;
            if (distro == RuntimeDistro) StopServer();
            string o = RunCapture("wsl.exe", "--unregister " + RuntimeDistro, 120000, Encoding.Unicode).Replace("\0", "");
            Log("[başlatıcı] unregister: " + o);
            try { Directory.Delete(Path.Combine(dataDir, "runtime"), true); } catch { }
            MessageBox.Show(DistroExists(RuntimeDistro) ? "Kaldırılamadı:\n" + o : "Gömülü çalışma ortamı kaldırıldı." +
                            (distro == RuntimeDistro ? "\nmyFoam şimdi kapanacak." : ""), "myFoam");
            if (distro == RuntimeDistro) OnUi(delegate { Quit(); });
        }

        void WritePlan()
        {
            StringBuilder sb = new StringBuilder();
            string nrt = (string.IsNullOrEmpty(distro) && iniMode != "wsl") ? FindNativeRuntime() : null;
            string disc = (nrt == null && string.IsNullOrEmpty(distro) && iniMode != "wsl") ? FindDiscoveredRuntime() : null;
            if (nrt != null || disc != null)
            {
                sb.AppendLine("native=" + (nrt ?? disc));
                sb.AppendLine("openfoam=" + FoamRoot(nrt ?? disc));
                sb.AppendLine(nrt != null ? "decision=native" : "decision=confirm-runtime");
                try { File.WriteAllText(planFile, sb.ToString()); } catch { }
                return;
            }
            if (string.IsNullOrEmpty(distro) && iniMode != "wsl")
            {
                // the real launch would ask (pick the runtime folder / use WSL deliberately / quit) — no WSL probing here
                sb.AppendLine("native=none");
                sb.AppendLine("searched=" + string.Join(";", RuntimeCandidates().ToArray()));
                sb.AppendLine("decision=ask-runtime");
                try { File.WriteAllText(planFile, sb.ToString()); } catch { }
                return;
            }
            bool wsl = WslAvailable();
            sb.AppendLine("wsl=" + (wsl ? "ok" : "none"));
            if (wsl)
            {
                sb.AppendLine("distros=" + string.Join(",", Distros().ToArray()));
                sb.AppendLine("runtimeInstalled=" + DistroExists(RuntimeDistro));
                string any;
                string foam = FindFoamDistro(out any);
                sb.AppendLine("foamDistro=" + (foam ?? "none"));
                string pkg = FindRuntimePackage();
                sb.AppendLine("package=" + (pkg ?? "none"));
                string decision = !string.IsNullOrEmpty(distro) ? "ini/arg:" + distro
                    : DistroExists(RuntimeDistro) ? "runtime:" + RuntimeDistro
                    : pkg != null ? "ask-install-runtime (default " + (foam != null ? "no → " + foam : "yes") + ")"
                    : foam != null ? "use:" + foam : "fail:no-openfoam";
                sb.AppendLine("decision=" + decision);
            }
            else sb.AppendLine("decision=offer-wsl-install");
            try { File.WriteAllText(planFile, sb.ToString()); } catch { }
        }

        static bool IsMyFoam(int p) { return MyFoamEnv(p) != null; }

        /// <summary>/api/env JSON of a myFoam server on port p, or null.</summary>
        static string MyFoamEnv(int p)
        {
            try
            {
                HttpWebRequest rq = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + p + "/api/env");
                rq.Timeout = 1500;
                rq.Proxy = null;
                using (HttpWebResponse r = (HttpWebResponse)rq.GetResponse())
                using (StreamReader sr = new StreamReader(r.GetResponseStream()))
                {
                    string s = sr.ReadToEnd();
                    return s.Contains("serverVersion") ? s : null;
                }
            }
            catch { return null; }
        }

        static bool PortBusy(int p)
        {
            try
            {
                System.Net.Sockets.TcpListener l = new System.Net.Sockets.TcpListener(IPAddress.Loopback, p);
                l.Start();
                l.Stop();
                return false;
            }
            catch { return true; }
        }

        void StartServer()
        {
            if (native) { StartServerNative(); return; }
            Status("WSL yolu çözülüyor…");
            string app = appDir.StartsWith("/") ? appDir.TrimEnd('/') + "/server/app.py"
                : RunCapture("wsl.exe", "-d " + distro + " -- wslpath -a \"" + Path.Combine(appDir, "server", "app.py").Replace("\\", "/") + "\"", 20000, Encoding.UTF8).Trim();
            if (!app.StartsWith("/")) { Fail("WSL yolu çözülemedi", "wslpath çıktısı: " + app); return; }
            // stop a stale server of ours on this port
            try { RunCapture("wsl.exe", "-d " + distro + " -- sh -c \"pkill -f 'server/app.py --port " + port + "' ; true\"", 10000, Encoding.UTF8); } catch { }
            Status("Sunucu başlatılıyor (" + distro + ", port " + port + ")…");
            ProcessStartInfo psi = new ProcessStartInfo("wsl.exe", "-d " + distro + " -- python3 -u \"" + app + "\" --port " + port);
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            psi.StandardErrorEncoding = Encoding.UTF8;
            server = new Process();
            server.StartInfo = psi;
            server.EnableRaisingEvents = true;
            server.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) Log(e.Data); };
            server.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) Log(e.Data); };
            server.Start();
            server.BeginOutputReadLine();
            server.BeginErrorReadLine();
            ownServer = true;
            DateTime t0 = DateTime.Now;
            while ((DateTime.Now - t0).TotalSeconds < 45)
            {
                if (server.HasExited)
                {
                    Thread.Sleep(300);
                    Fail("Sunucu başlamadı (çıkış kodu " + server.ExitCode + ")", Diagnose(Tail(40)));
                    return;
                }
                if (IsMyFoam(port)) { Status("Sunucu hazır"); Ready(); return; }
                Thread.Sleep(400);
            }
            Fail("Sunucu 45 saniyede yanıt vermedi", Diagnose(Tail(40)));
        }

        void StartServerNative()
        {
            Status("Sunucu başlatılıyor (port " + port + ")…");
            string py = Path.Combine(nativeRt, "python", "python.exe");
            string app = Path.Combine(appDir, "server", "app.py");
            ProcessStartInfo psi = new ProcessStartInfo(py, "-X utf8 -u \"" + app + "\" --port " + port);
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.WorkingDirectory = appDir;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            psi.StandardErrorEncoding = Encoding.UTF8;
            psi.EnvironmentVariables["MYFOAM_OPENFOAM"] = FoamRoot(nativeRt);
            string mpi = Path.Combine(nativeRt, "msmpi");
            if (File.Exists(Path.Combine(mpi, "mpiexec.exe"))) psi.EnvironmentVariables["MYFOAM_MSMPI"] = mpi;
            string tools = Path.Combine(nativeRt, "tools");
            if (File.Exists(Path.Combine(tools, "usr", "bin", "bash.exe"))) psi.EnvironmentVariables["MYFOAM_TOOLS"] = tools;
            psi.EnvironmentVariables["PYTHONUTF8"] = "1";
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            server = new Process();
            server.StartInfo = psi;
            server.EnableRaisingEvents = true;
            server.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) Log(e.Data); };
            server.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) Log(e.Data); };
            server.Start();
            server.BeginOutputReadLine();
            server.BeginErrorReadLine();
            ownServer = true;
            DateTime t0 = DateTime.Now;
            while ((DateTime.Now - t0).TotalSeconds < 60)
            {
                if (server.HasExited)
                {
                    Thread.Sleep(300);
                    Fail("Sunucu başlamadı (çıkış kodu " + server.ExitCode + ")", Diagnose(Tail(40)));
                    return;
                }
                if (IsMyFoam(port)) { Status("Sunucu hazır"); Ready(); return; }
                Thread.Sleep(300);
            }
            Fail("Sunucu 60 saniyede yanıt vermedi", Diagnose(Tail(40)));
        }

        string Tail(int n)
        {
            try
            {
                string[] lines;
                using (FileStream fs = new FileStream(logPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                using (StreamReader sr = new StreamReader(fs)) lines = sr.ReadToEnd().Split('\n');
                int s = Math.Max(0, lines.Length - n);
                return string.Join("\n", lines, s, lines.Length - s);
            }
            catch { return ""; }
        }

        static string Diagnose(string log)
        {
            StringBuilder sb = new StringBuilder();
            if (log.Contains("No module named 'numpy'")) sb.AppendLine("→ numpy eksik. WSL'de çalıştırın:  sudo apt install python3-numpy\n");
            if (log.Contains("python3: not found") || log.Contains("python3: No such file")) sb.AppendLine("→ python3 yok. WSL'de:  sudo apt install python3 python3-numpy\n");
            if (log.Contains("WinError 10048")) sb.AppendLine("→ Port kullanımda. myFoam.ini içinde port=8650 gibi başka bir port verin.\n");
            if (log.Contains("Address already in use")) sb.AppendLine("→ Port kullanımda. myFoam.ini içinde port=8650 gibi başka bir port verin.\n");
            if (log.Contains("bashrc") && log.Contains("bulunamad")) sb.AppendLine("→ OpenFOAM ortamı bulunamadı. Ayarlar'dan kurulum yolunu seçin.\n");
            sb.AppendLine("Son günlük satırları:");
            sb.AppendLine(log);
            return sb.ToString();
        }

        void Ready()
        {
            OnUi(ReadyUi);
        }

        void ReadyUi()
        {
            if (selftest != null)
            {
                bool ok = IsMyFoam(port);
                try { File.WriteAllText(selftest, (ok ? "OK" : "FAIL") + " mode=" + (native ? "native" : "wsl") + " port=" + port + " distro=" + distro + " own=" + ownServer + " app=" + appDir); } catch { }
                Quit();
                return;
            }
            tray.Text = "myFoam — http://localhost:" + port;
            Status("Hazır");
            WriteRunningPort(port);
            if (splash != null) { splash.Close(); splash = null; }
            uiProc = OpenUi(port, windowMode);
            if (uiProc != null)
            {
                DateTime started = DateTime.Now;
                uiProc.EnableRaisingEvents = true;
                uiProc.Exited += delegate
                {
                    // the dedicated app window closed → shut down (unless it handed off to an existing instance immediately)
                    if ((DateTime.Now - started).TotalSeconds > 5 && !quitting)
                    {
                        OnUi(delegate { Quit(); });
                    }
                };
            }
            else
            {
                try { tray.ShowBalloonTip(4000, "myFoam hazır", "Arayüz tarayıcıda açıldı. Kapatmak için tepsi simgesine sağ tıklayın.", ToolTipIcon.Info); } catch { }
            }
        }

        void OnUi(MethodInvoker a)
        {
            if (ui.InvokeRequired) ui.BeginInvoke(a); else a();
        }

        static string RunningFile()
        {
            return Path.Combine(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "myFoam"), "running.port");
        }

        static void WriteRunningPort(int p) { try { File.WriteAllText(RunningFile(), p.ToString()); } catch { } }

        public static int ReadRunningPort()
        {
            try { int p; return int.TryParse(File.ReadAllText(RunningFile()).Trim(), out p) ? p : 8642; } catch { return 8642; }
        }

        static string FindBrowser()
        {
            string pf86 = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86);
            string pf = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
            string la = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string[] c = new string[] {
                Path.Combine(pf86, @"Microsoft\Edge\Application\msedge.exe"), Path.Combine(pf, @"Microsoft\Edge\Application\msedge.exe"),
                Path.Combine(pf, @"Google\Chrome\Application\chrome.exe"), Path.Combine(pf86, @"Google\Chrome\Application\chrome.exe"),
                Path.Combine(la, @"Google\Chrome\Application\chrome.exe") };
            foreach (string f in c) if (File.Exists(f)) return f;
            return null;
        }

        public static Process OpenUi(int p, string mode)
        {
            string url = "http://localhost:" + p + "/";
            string br = mode == "app" ? FindBrowser() : null;
            if (br != null)
            {
                string prof = Path.Combine(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "myFoam"), "window");
                try
                {
                    return Process.Start(br, "--app=" + url + " --user-data-dir=\"" + prof + "\" --window-size=1600,1000 --no-first-run --no-default-browser-check");
                }
                catch { }
            }
            try { Process.Start(url); } catch { }
            return null;
        }

        void RestartServer()
        {
            if (!ownServer) { MessageBox.Show("Bu sunucu başka bir yerden başlatılmış; yeniden başlatılamaz.", "myFoam"); return; }
            ThreadPool.QueueUserWorkItem(delegate
            {
                StopServer();
                Thread.Sleep(500);
                try { StartServer(); } catch (Exception ex) { Log(ex.ToString()); }
            });
        }

        void StopServer()
        {
            if (!ownServer) return;
            if (native)
            {
                // the server and every solver it started (own process groups) go together
                try { if (server != null && !server.HasExited) RunCapture("taskkill.exe", "/PID " + server.Id + " /T /F", 15000, null); } catch { }
                try { if (server != null && !server.HasExited) server.Kill(); } catch { }
                return;
            }
            try { RunCapture("wsl.exe", "-d " + distro + " -- sh -c \"pkill -f 'server/app.py --port " + port + "' ; true\"", 10000, Encoding.UTF8); } catch { }
            try { if (server != null && !server.HasExited) server.Kill(); } catch { }
        }

        void Fail(string title, string detail)
        {
            Log("[başlatıcı] HATA: " + title + "\n" + detail);
            if (selftest != null)
            {
                try { File.WriteAllText(selftest, "FAIL " + title + "\n" + detail); } catch { }
                OnUi(delegate { Quit(); });
                return;
            }
            MethodInvoker show = delegate
            {
                if (splash != null) { splash.Close(); splash = null; }
                MessageBox.Show(title + "\n\n" + detail + "\n\nGünlük: " + logPath, "myFoam başlatılamadı", MessageBoxButtons.OK, MessageBoxIcon.Error);
                Quit();
            };
            OnUi(show);
        }

        void Quit()
        {
            if (quitting) return;
            quitting = true;
            try { File.Delete(RunningFile()); } catch { }
            StopServer();
            tray.Visible = false;
            tray.Dispose();
            lock (logLock) { try { if (logWriter != null) logWriter.Close(); } catch { } }
            ExitThread();
        }
    }

    class SplashForm : Form
    {
        readonly Label status;
        public SplashForm()
        {
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.CenterScreen;
            Size = new Size(420, 182);
            BackColor = Color.FromArgb(22, 27, 34);
            ShowInTaskbar = true;
            Text = "myFoam";
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
            Label t = new Label();
            t.Text = "myFoam";
            t.Font = new Font("Segoe UI Semibold", 22f);
            t.ForeColor = Color.FromArgb(88, 166, 255);
            t.AutoSize = true;
            t.Location = new Point(24, 22);
            Label s = new Label();
            s.Text = "OpenFOAM v2606 arayüzü";
            s.Font = new Font("Segoe UI", 10f);
            s.ForeColor = Color.FromArgb(139, 148, 158);
            s.AutoSize = true;
            s.Location = new Point(28, 66);
            status = new Label();
            status.Text = "Başlatılıyor…";
            status.Font = new Font("Segoe UI", 9.5f);
            status.ForeColor = Color.FromArgb(201, 209, 217);
            status.AutoSize = false;
            status.Size = new Size(372, 30);
            status.Location = new Point(28, 112);
            Controls.Add(t);
            Controls.Add(s);
            Controls.Add(status);
            Label a = new Label();
            a.Text = Launcher.Author + " · özgür yazılım (The Unlicense)";
            a.Font = new Font("Segoe UI", 8f);
            a.ForeColor = Color.FromArgb(110, 118, 129);
            a.AutoSize = true;
            a.Location = new Point(28, 150);
            Controls.Add(a);
        }
        public void SetStatus(string s) { status.Text = s; }
        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            using (Pen p = new Pen(Color.FromArgb(48, 54, 61))) e.Graphics.DrawRectangle(p, 0, 0, Width - 1, Height - 1);
            using (Brush b = new SolidBrush(Color.FromArgb(88, 166, 255))) e.Graphics.FillRectangle(b, 0, Height - 4, Width, 4);
        }
    }
}
