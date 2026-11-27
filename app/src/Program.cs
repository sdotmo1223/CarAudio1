using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Net;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace DreTunes
{
    /// <summary>Process-wide logging that survives a window that never opened.</summary>
    public static class App
    {
        public static readonly string LogPath = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "DreTunes", "desktop.log");

        public static void Log(string message)
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(LogPath));
                File.AppendAllText(LogPath,
                    DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  " + message + "\r\n",
                    new UTF8Encoding(false));
            }
            catch { }
        }
    }

    /// <summary>
    /// Entry point, process lifecycle and the one place the app decides to spawn something.
    ///
    ///   DreTunes.exe                          the app
    ///   DreTunes.exe --selftest               the self-test (exit 0)
    ///   DreTunes.exe --selftest --mutant      the negative control (exit 1)
    ///   DreTunes.exe --shot out.png [--surface N (0..5)] [--step N] [--tab N] [--host H[:P]]
    ///                                        [--rta-host H[:P]]
    ///   DreTunes.exe --host 192.168.1.50     reach a bridge/rta on another machine (no spawn)
    ///   DreTunes.exe --host 10.0.0.5 --rta-host 127.0.0.1
    ///                                        bridge at the amplifier, microphone still on this laptop
    ///
    /// The window is shown first and the rig is brought up on a background thread, so a cold
    /// start with the bridge down does not wait 25 s on a black screen. What the window says
    /// during those seconds is true: the bridge is down, and it says so.
    /// </summary>
    public static class Program
    {
        [STAThread]
        public static int Main(string[] args)
        {
            string root = null;
            string shot = null;
            bool selftest = false;
            bool mutant = false;
            int surface = 0, step = 0, tab = 0;
            string hostArg = null;
            string rtaHostArg = null;

            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i];
                if (a == "--selftest") selftest = true;
                else if (a == "--mutant") mutant = true;
                else if (a == "--root" && i + 1 < args.Length) root = args[++i];
                else if (a == "--shot" && i + 1 < args.Length) shot = args[++i];
                else if (a == "--surface" && i + 1 < args.Length) int.TryParse(args[++i], out surface);
                else if (a == "--step" && i + 1 < args.Length) int.TryParse(args[++i], out step);
                else if (a == "--tab" && i + 1 < args.Length) int.TryParse(args[++i], out tab);
                else if (a == "--host" && i + 1 < args.Length) hostArg = args[++i];
                else if (a == "--rta-host" && i + 1 < args.Length) rtaHostArg = args[++i];
            }

            if (root == null) root = FindRoot();
            string host = ResolveHost(hostArg);
            string rtaHost = ResolveRtaHost(rtaHostArg);
            App.Log("start args=" + string.Join(" ", args) + " root=" + root +
                    (host == null ? "" : (" host=" + host)) +
                    (rtaHost == null ? "" : (" rtaHost=" + rtaHost)));

            if (selftest) return SelfTest.Run(root, mutant);

            try
            {
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
                Application.ThreadException += delegate(object s, ThreadExceptionEventArgs e)
                {
                    App.Log("UI exception: " + e.Exception);
                    MessageBox.Show("DreTunes hit an error:\n\n" + e.Exception.Message +
                                    "\n\nDetails: " + App.LogPath, "DreTunes",
                                    MessageBoxButtons.OK, MessageBoxIcon.Error);
                };
                SetProcessDPIAware();
            }
            catch (Exception ex) { App.Log("startup: " + ex.Message); }

            if (shot != null) return Shot(root, shot, surface, step, tab, host, rtaHost);

            bool created;
            using (Mutex only = new Mutex(true, "Local\\DreTunesDesktop", out created))
            {
                if (!created)
                {
                    IntPtr w = FindWindow(null, "DreTunes");
                    if (w != IntPtr.Zero) { ShowWindow(w, 9); SetForegroundWindow(w); }
                    return 0;
                }

                AppState state = new AppState(root);
                PointAt(state, host, rtaHost);
                state.Surface = Math.Max(0, Math.Min(5, surface));

                MainForm form = new MainForm(state);
                form.Shown += delegate
                {
                    state.Start();
                    Thread t = new Thread(delegate()
                    {
                        EnsureRig(root, state.Rig.Api);
                        state.RunDoctor();
                    });
                    t.IsBackground = true;
                    t.Name = "bootstrap";
                    t.Start();
                };
                Application.Run(form);
                state.Rig.Stop();
                App.Log("exit");
                GC.KeepAlive(only);
                return 0;
            }
        }

        /// <summary>Locate ds18-bridge from the exe, wherever the folder is moved to.</summary>
        private static string FindRoot()
        {
            string d = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            for (int i = 0; i < 6; i++)
            {
                if (File.Exists(Path.Combine(d, "web", "index.html")) &&
                    File.Exists(Path.Combine(d, "src", "BridgeServer.cs")))
                    return d;
                DirectoryInfo parent = Directory.GetParent(d);
                if (parent == null) break;
                d = parent.FullName;
            }
            // Fall back to the conventional layout rather than the current directory, so a
            // shortcut with no "start in" still finds the rig.
            return Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", ".."));
        }

        // ------------------------------------------------------------------ rig lifecycle

        private static bool Alive(string url, int timeoutMs)
        {
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create(url);
                req.Proxy = null;
                req.Timeout = timeoutMs;
                req.ReadWriteTimeout = timeoutMs;
                req.KeepAlive = false;
                using (HttpWebResponse r = (HttpWebResponse)req.GetResponse())
                using (Stream s = r.GetResponseStream())
                using (StreamReader rd = new StreamReader(s))
                    return rd.ReadToEnd().Length > 0;
            }
            catch { return false; }
        }

        private static bool WaitUp(string url, int timeoutMs)
        {
            Stopwatch sw = Stopwatch.StartNew();
            while (sw.ElapsedMilliseconds < timeoutMs)
            {
                if (Alive(url, 800)) return true;
                Thread.Sleep(400);
            }
            return false;
        }

        /// <summary>
        /// Start what is down. The bridge is required; the RTA is optional and is allowed to fail
        /// (its failure is a readiness row, not a startup error). Neither is stopped on exit: the
        /// bridge also serves the phone, and killing it would break the surface this app must
        /// not break.
        /// </summary>
        private static void EnsureRig(string root, Api api)
        {
            try
            {
                if (!api.Alive(api.BridgeBase + "/api/info", 700))
                {
                    if (api.Remote)
                    {
                        // A remote rig is somebody else's process. Starting a local bridge here
                        // would connect to nothing, burn the USB driver, and still leave the
                        // window claiming a rig that is not the one it is pointed at.
                        App.Log("bridge at " + api.BridgeBase + " is not answering; not spawning a local one");
                    }
                    else
                    {
                        string exe = Path.Combine(root, "bin", "ds18-bridge.exe");
                        if (File.Exists(exe))
                        {
                            App.Log("starting bridge");
                            Spawn(exe, "--serve --port 8585", root);
                            App.Log(WaitUp(api.BridgeBase + "/api/info", 25000)
                                ? "bridge up" : "bridge did not answer within 25 s");
                        }
                        else App.Log("bridge missing at " + exe);
                    }
                }

                if (!api.Alive(api.RtaBase + "/rta.json", 700))
                {
                    if (api.RtaRemote)
                    {
                        // Same rule as the bridge: a remote RTA is another machine's process. A
                        // remote mic is a readiness row, not a reason to start a second daemon
                        // here that would listen on an address nobody reads.
                        App.Log("rta at " + api.RtaBase + " is not answering; not spawning a local one");
                    }
                    else
                    {
                        string exe = Path.Combine(root, "bin", "rta.exe");
                        if (File.Exists(exe))
                        {
                            App.Log("starting rta");
                            Spawn(exe, "", Path.Combine(root, "bin"));
                            App.Log(WaitUp(api.RtaBase + "/rta.json", 12000)
                                ? "rta up" : "rta did not answer within 12 s");
                        }
                    }
                }
            }
            catch (Exception ex) { App.Log("EnsureRig: " + ex.Message); }
        }

        // ------------------------------------------------------------------ where the rig is

        /// <summary>
        /// Resolve the rig's address: `--host` wins, then %LOCALAPPDATA%\DreTunes\host.txt, then
        /// this laptop's loopback (the previous behaviour, unchanged).
        ///
        ///   --host 192.168.1.50          bridge on :8585, rta on :8586
        ///   --host 192.168.1.50:9000     bridge on :9000, rta on :9001
        ///
        /// The convention exists because the two daemons have always been adjacent ports; a
        /// bridge moved to another host keeps that relationship unless it is told otherwise.
        /// </summary>
        private static string ResolveHost(string fromArg)
        {
            string h = fromArg;
            if (string.IsNullOrEmpty(h))
            {
                try
                {
                    string dir = Path.Combine(Environment.GetFolderPath(
                        Environment.SpecialFolder.LocalApplicationData), "DreTunes");
                    string f = Path.Combine(dir, "host.txt");
                    if (File.Exists(f))
                    {
                        string[] lines = File.ReadAllLines(f);
                        for (int i = 0; i < lines.Length; i++)
                        {
                            string t = lines[i].Trim();
                            if (t.Length > 0 && !t.StartsWith("#")) { h = t; break; }
                        }
                    }
                }
                catch { }
            }
            if (h == null) { return null; }
            h = h.Trim().TrimEnd('/');
            if (h.Length == 0 || h == "127.0.0.1" || h == "localhost" || h == "::1") { return null; }
            return h;
        }

        /// <summary>
        /// The RTA's own address: `--rta-host` wins, then %LOCALAPPDATA%\DreTunes\rta-host.txt,
        /// then null - which means "wherever the bridge is".
        ///
        ///   --rta-host 127.0.0.1         keep the mic on this laptop while the bridge is remote
        ///   --rta-host 192.168.1.50      the mic is on another machine
        ///
        /// Unlike ResolveHost, loopback is NOT normalised away here: null and 127.0.0.1 mean
        /// different things ("follow the bridge" vs "the mic is here"), and collapsing them is
        /// exactly how the mic would quietly end up at the amplifier.
        /// </summary>
        private static string ResolveRtaHost(string fromArg)
        {
            string h = fromArg;
            if (string.IsNullOrEmpty(h))
            {
                try
                {
                    string dir = Path.Combine(Environment.GetFolderPath(
                        Environment.SpecialFolder.LocalApplicationData), "DreTunes");
                    string f = Path.Combine(dir, "rta-host.txt");
                    if (File.Exists(f))
                    {
                        string[] lines = File.ReadAllLines(f);
                        for (int i = 0; i < lines.Length; i++)
                        {
                            string t = lines[i].Trim();
                            if (t.Length > 0 && !t.StartsWith("#")) { h = t; break; }
                        }
                    }
                }
                catch { }
            }
            if (h == null) { return null; }
            h = h.Trim().TrimEnd('/');
            return h.Length == 0 ? null : h;
        }

        /// <summary>
        /// Point the app at a rig. `bridgeHost` moves the bridge and, by the adjacent-port
        /// convention, the RTA with it; `rtaHost` moves the RTA alone, so the bridge can sit at the
        /// amplifier while the measurement mic stays on this laptop. Either may be null.
        ///
        /// A line in host.txt / rta-host.txt does the same thing without arguments, and `--rta-host
        /// 127.0.0.1` is the explicit way to keep the mic local when host.txt points at the car.
        /// </summary>
        private static void PointAt(AppState state, string bridgeHost, string rtaHost)
        {
            if (string.IsNullOrEmpty(bridgeHost) && string.IsNullOrEmpty(rtaHost)) { return; }

            string bridgeBase = null, bridgeLabel = null, rtaBase = null, rtaLabel = null;

            if (!string.IsNullOrEmpty(bridgeHost))
            {
                int port = 8585;
                string addr = HostAndPort(bridgeHost, ref port);
                bridgeBase = "http://" + addr + ":" + port;
                bridgeLabel = addr + ":" + port;
                if (string.IsNullOrEmpty(rtaHost))
                {
                    // The daemons have always been adjacent ports; a bridge elsewhere keeps that
                    // relationship unless the RTA is moved separately.
                    rtaBase = "http://" + addr + ":" + (port + 1);
                    rtaLabel = addr + ":" + (port + 1);
                }
            }

            if (!string.IsNullOrEmpty(rtaHost))
            {
                int port = 8586;
                string addr = HostAndPort(rtaHost, ref port);
                rtaBase = "http://" + addr + ":" + port;
                rtaLabel = addr + ":" + port;
            }

            state.Rig.Api.Configure(bridgeBase, rtaBase, bridgeLabel, rtaLabel);
            App.Log("rig = bridge " + state.Rig.Api.BridgeBase + " (" + state.Rig.Api.HostLabel +
                    "), rta " + state.Rig.Api.RtaBase + " (" + state.Rig.Api.RtaLabel + ")");
        }

        /// <summary>`host` or `host:port`; a bare IPv6 literal has more than one colon and is left alone.</summary>
        private static string HostAndPort(string host, ref int port)
        {
            string addr = host.Trim();
            int colon = addr.LastIndexOf(':');
            if (colon > 0 && addr.IndexOf(':') == colon)
            {
                int parsed;
                if (int.TryParse(addr.Substring(colon + 1), out parsed) && parsed > 0 && parsed < 65534)
                {
                    port = parsed;
                    addr = addr.Substring(0, colon);
                }
            }
            return addr;
        }

        private static void Spawn(string exe, string args, string cwd)
        {
            ProcessStartInfo psi = new ProcessStartInfo(exe, args);
            psi.WorkingDirectory = cwd;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.WindowStyle = ProcessWindowStyle.Hidden;
            Process.Start(psi);
        }

        // ------------------------------------------------------------------ screenshots

        /// <summary>
        /// Render one frame to a PNG without showing a window. This is how the layout was checked
        /// against the real 1366x768 screen (client 1366x730) during development, and it stays in
        /// the binary because a screenshot is the only honest way to review a custom-painted UI.
        /// </summary>
        private static int Shot(string root, string file, int surface, int step, int tab,
                                string host, string rtaHost)
        {
            AppState s = new AppState(root);
            PointAt(s, host, rtaHost);
            s.Surface = Math.Max(0, Math.Min(5, surface));
            s.ShowStep = Math.Max(0, Math.Min(5, step));
            s.LibraryTab = tab == 1 ? 1 : 0;
            s.RigTab = tab == 1 ? 1 : 0;
            s.LoadLibrary();
            s.LoadMeasures();

            s.Rig.Start();
            Thread.Sleep(2200);
            if (s.Surface == 3)
            {
                s.RunDoctor();
                Thread.Sleep(9000);
            }
            if (s.Surface == 1 || s.Surface == 2) s.SwapGate = new ToolResult();

            MainForm form = new MainForm(s);
            using (Bitmap bmp = form.Shot(new Size(1366, 730), 1f))
            {
                bmp.Save(file, ImageFormat.Png);
            }
            s.Rig.Stop();
            Console.WriteLine("wrote " + file);
            return 0;
        }

        [System.Runtime.InteropServices.DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        [System.Runtime.InteropServices.DllImport("user32.dll")]
        private static extern IntPtr FindWindow(string cls, string title);

        [System.Runtime.InteropServices.DllImport("user32.dll")]
        private static extern bool SetForegroundWindow(IntPtr hwnd);

        [System.Runtime.InteropServices.DllImport("user32.dll")]
        private static extern bool ShowWindow(IntPtr hwnd, int cmd);
    }
}
