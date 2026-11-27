using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Xml;

namespace Ds18Bridge
{
    /// <summary>
    /// The numbers the .idsp model, the comparators and the apply sequence all agree on.
    ///
    /// This file is compiled into BOTH the bridge (src\build.ps1) and the desktop app
    /// (app\build.ps1), which is how the app's self-test reaches the code behind POST /api/tune.
    /// It therefore uses nothing but System.* - no JavaScriptSerializer, no HTTP, no device.
    /// </summary>
    internal static class TuneSpec
    {
        public const int LivePaths = 8;      // outputs with a real driver
        public const int Cmd11Paths = 16;    // command 11 carries all sixteen
        public const int BandSlots = 31;     // EQ slots per output

        // The tolerances tune\verify-device.py and app\src\Analysis.cs already use. A fourth set
        // would be a fourth answer to "did it land".
        public const double FcTol = 1.0;     // Hz
        public const double GainTol = 0.15;  // dB
        public const double QTol = 0.06;
    }

    /// <summary>One EQ slot of a tune file.</summary>
    internal sealed class TuneBand
    {
        public double Fc;
        public double Gain;
        public double Q;
        public bool Enable = true;

        public bool IsActive { get { return Enable && (Gain < -0.001 || Gain > 0.001); } }
    }

    /// <summary>One output (path) of one memory block: its EQ and its level/delay/polarity.</summary>
    internal sealed class TuneOut
    {
        public int Index;
        public double Gain;
        public double Delay;
        public bool Mute;
        public bool Revert;
        public List<TuneBand> Bands = new List<TuneBand>();

        public int ActiveBands
        {
            get
            {
                int n = 0;
                for (int i = 0; i < Bands.Count; i++) if (Bands[i].IsActive) n++;
                return n;
            }
        }
    }

    internal sealed class TuneMem
    {
        public int Index;
        public List<TuneOut> Outputs = new List<TuneOut>();

        public TuneOut Out(int path)
        {
            for (int i = 0; i < Outputs.Count; i++) if (Outputs[i].Index == path) return Outputs[i];
            return null;
        }
    }

    /// <summary>
    /// A parsed .idsp - the vendor's own preset file: four memory blocks, 17 outputs each.
    ///
    /// Same rules as app\src\TuneFile.cs, and they are not cosmetic:
    ///   * direct-child walks, never a descendant search - an &lt;output&gt; carries
    ///     passBand/Fc before eq/Fc, so a descendant lookup returns the crossover frequency
    ///     every time an EQ band's centre is asked for;
    ///   * gain and delay rounded to 0.1, Q to 0.01 - the resolution the device stores, so a
    ///     diff against the readback compares like with like;
    ///   * nothing here writes to the DSP.
    /// </summary>
    internal sealed class IdspTune
    {
        public string FileName = "";
        public List<TuneMem> Memories = new List<TuneMem>();

        public static IdspTune Parse(byte[] bytes, string fileName)
        {
            if (bytes == null || bytes.Length == 0) throw new InvalidDataException("the upload is empty");
            XmlDocument doc = new XmlDocument();
            doc.XmlResolver = null;
            using (MemoryStream ms = new MemoryStream(bytes, false)) { doc.Load(ms); }

            XmlElement root = doc.DocumentElement;
            if (root == null || root.Name != "DP12_Param")
            {
                throw new InvalidDataException("root is <" + (root == null ? "?" : root.Name) +
                                               ">, expected <DP12_Param>");
            }

            IdspTune t = new IdspTune();
            t.FileName = fileName == null ? "" : fileName;

            int mi = 0;
            foreach (XmlNode n in root.ChildNodes)
            {
                XmlElement mel = n as XmlElement;
                if (mel == null || mel.Name != "memory") continue;
                TuneMem mem = new TuneMem();
                mem.Index = IndexAttr(mel, mi);

                int oi = 0;
                foreach (XmlNode on in mel.ChildNodes)
                {
                    XmlElement oel = on as XmlElement;
                    if (oel == null || oel.Name != "output") continue;
                    TuneOut o = new TuneOut();
                    o.Index = IndexAttr(oel, oi);
                    o.Mute = Num(oel, "mute", 0) != 0;
                    o.Gain = Round1(Num(oel, "gain", 0));
                    o.Delay = Round1(Num(oel, "delay", 0));
                    o.Revert = Num(oel, "revert", 0) != 0;

                    foreach (XmlNode en in oel.ChildNodes)
                    {
                        XmlElement eel = en as XmlElement;
                        if (eel == null || eel.Name != "eq") continue;
                        TuneBand b = new TuneBand();
                        b.Fc = Num(eel, "Fc", 20);
                        b.Gain = Round1(Num(eel, "Gain", 0));
                        b.Q = Math.Round(Num(eel, "Q", 1) * 100.0) / 100.0;
                        b.Enable = true;
                        o.Bands.Add(b);
                    }

                    mem.Outputs.Add(o);
                    oi++;
                }

                t.Memories.Add(mem);
                mi++;
            }

            if (t.Memories.Count == 0) throw new InvalidDataException("no <memory> blocks in this file");
            return t;
        }

        public TuneMem Mem(int index)
        {
            if (Memories.Count == 0) return null;
            for (int i = 0; i < Memories.Count; i++) if (Memories[i].Index == index) return Memories[i];
            return Memories[index >= 0 && index < Memories.Count ? index : 0];
        }

        public int ActiveBands(int mem)
        {
            TuneMem m = Mem(mem);
            if (m == null) return 0;
            int n = 0;
            for (int p = 0; p < TuneSpec.LivePaths; p++)
            {
                TuneOut o = m.Out(p);
                if (o != null) n += o.ActiveBands;
            }
            return n;
        }

        private static double Round1(double v) { return Math.Round(v * 10.0) / 10.0; }

        private static double Num(XmlElement parent, string name, double dflt)
        {
            foreach (XmlNode n in parent.ChildNodes)
            {
                XmlElement e = n as XmlElement;
                if (e == null || e.Name != name) continue;
                double v;
                if (!double.TryParse(e.InnerText.Trim(), NumberStyles.Float,
                                     CultureInfo.InvariantCulture, out v)) return dflt;
                return v;
            }
            return dflt;
        }

        private static int IndexAttr(XmlElement e, int fallback)
        {
            int v;
            return int.TryParse(e.GetAttribute("index"), NumberStyles.Integer,
                                CultureInfo.InvariantCulture, out v) ? v : fallback;
        }
    }

    /// <summary>
    /// The two comparisons behind the verdict: device readback versus the file, and the sent
    /// command-11 block versus the bridge's mirror.
    ///
    /// Pure functions of arrays, so they can be tested without a socket, a device or a phone -
    /// which is exactly what the app's self-test does.
    /// </summary>
    internal static class TuneApplyCompare
    {
        /// <summary>
        /// Device readback versus the file's memory block. Active bands only, matched greedily on
        /// Fc / gain / Q inside the verify-device tolerances - the identical algorithm to
        /// Analysis.DiffRaw, because "clean" has to mean the same thing on both paths.
        /// </summary>
        public static void Diff(TuneBand[][] device, TuneMem file, out int pathsMatched,
                                out int bandDiffs, out double worst, out List<string> detail)
        {
            pathsMatched = 0;
            bandDiffs = 0;
            worst = 0;
            detail = new List<string>();
            if (file == null) return;

            for (int p = 0; p < TuneSpec.LivePaths; p++)
            {
                TuneOut o = file.Out(p);
                List<TuneBand> want = new List<TuneBand>();
                if (o != null)
                {
                    for (int i = 0; i < o.Bands.Count; i++) if (o.Bands[i].IsActive) want.Add(o.Bands[i]);
                }

                List<TuneBand> have = new List<TuneBand>();
                if (device != null && p < device.Length && device[p] != null)
                {
                    for (int i = 0; i < device[p].Length; i++)
                        if (device[p][i].IsActive) have.Add(device[p][i]);
                }

                // Diagnostic first: the closest gain difference per wanted band, matched or not.
                // Counting only matched pairs made "worst gain error" read 0.00 dB in exactly the
                // case it exists for - a band that moved too far to match at all.
                for (int i = 0; i < want.Count; i++)
                {
                    double best = double.MaxValue;
                    for (int k = 0; k < have.Count; k++)
                    {
                        if (Math.Abs(have[k].Fc - want[i].Fc) > TuneSpec.FcTol) continue;
                        double err = Math.Abs(have[k].Gain - want[i].Gain);
                        if (err < best) best = err;
                    }
                    if (best != double.MaxValue && best > worst) worst = best;
                }

                for (int i = want.Count - 1; i >= 0; i--)
                {
                    int hit = -1;
                    for (int k = 0; k < have.Count; k++)
                    {
                        if (Math.Abs(have[k].Fc - want[i].Fc) <= TuneSpec.FcTol &&
                            Math.Abs(have[k].Gain - want[i].Gain) <= TuneSpec.GainTol &&
                            Math.Abs(have[k].Q - want[i].Q) <= TuneSpec.QTol)
                        {
                            hit = k;
                            break;
                        }
                    }
                    if (hit >= 0) { have.RemoveAt(hit); want.RemoveAt(i); }
                }

                int bad = want.Count + have.Count;
                bandDiffs += bad;
                if (bad == 0) pathsMatched++;
                else if (detail.Count < 8)
                {
                    string why = "";
                    if (want.Count > 0) why += want.Count + " missing";
                    if (have.Count > 0) why += (why.Length > 0 ? ", " : "") + have.Count + " unexpected";
                    detail.Add("CH " + (p + 1) + ": " + bad + " band difference(s) - " + why);
                }
            }
        }

        /// <summary>
        /// The sent command-11 block against the bridge's mirror of it.
        ///
        /// This is NOT a device verification and every caller must label it "mirror". A missing
        /// echo is read=false, never clean - the failure direction this product exists to keep.
        /// </summary>
        public static void Mirror(double[] wantGain, double[] wantDelay, bool[] wantMute,
                                  bool[] wantRevert, double[] echoGain, double[] echoDelay,
                                  bool[] echoMute, bool[] echoRevert, int paths,
                                  out bool read, out int diffs)
        {
            read = false;
            diffs = 0;
            if (echoGain == null || echoDelay == null) return;
            read = true;
            int n = Math.Min(paths, TuneSpec.Cmd11Paths);
            n = Math.Min(n, Math.Min(echoGain.Length, echoDelay.Length));
            for (int i = 0; i < n; i++)
            {
                bool bad = Math.Abs(wantGain[i] - echoGain[i]) > 0.06 ||
                           Math.Abs(wantDelay[i] - echoDelay[i]) > 0.02;
                if (wantMute != null && echoMute != null && i < wantMute.Length && i < echoMute.Length &&
                    wantMute[i] != echoMute[i]) bad = true;
                if (wantRevert != null && echoRevert != null && i < wantRevert.Length && i < echoRevert.Length &&
                    wantRevert[i] != echoRevert[i]) bad = true;
                if (bad) diffs++;
            }
        }
    }
}
