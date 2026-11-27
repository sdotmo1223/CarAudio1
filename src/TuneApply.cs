using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Net;
using System.Text;
using System.Web.Script.Serialization;

namespace Ds18Bridge
{
    /// <summary>
    /// POST /api/tune's engine: snapshot, write, read back, diff, verdict - the same order, the
    /// same tolerances and the same verdict words as app\src\Swap.cs.
    ///
    /// It drives the bridge's OWN HTTP API on the authority the request arrived on rather than
    /// reaching into the handlers. That is deliberate: the frames, the validation, the connection
    /// checks and the cmd 11 mirror all live behind those endpoints, and a second path into the
    /// device would be a second truth about what a write means. This way a tune applied from a
    /// phone and a tune applied from the desktop window are literally the same requests.
    ///
    /// What it will not do, inherited from Swap.cs:
    ///   * write a flat memory block over a live correction;
    ///   * write a memory the device is not playing without an explicit ack;
    ///   * call command 11 verified - this amplifier cannot echo it, so levels are
    ///     cross-checked against the bridge's mirror and labelled as such.
    ///
    /// The parser and the two comparators live in TuneModel.cs, which the app also compiles so
    /// its self-test covers them; this file is the part that needs a socket.
    /// </summary>
    internal sealed class TuneApply
    {
        public const int LivePaths = TuneSpec.LivePaths;
        public const int Cmd11Paths = TuneSpec.Cmd11Paths;
        public const int BandSlots = TuneSpec.BandSlots;
        public const int MaxUpload = 4 * 1024 * 1024;

        private static readonly JavaScriptSerializer Ser = new JavaScriptSerializer();

        private readonly string _base;
        private readonly string _root;
        private readonly List<object> _steps = new List<object>();
        private readonly DateTime _started = DateTime.UtcNow;

        public TuneApply(string selfBase, string root)
        {
            _base = (selfBase == null ? "" : selfBase).TrimEnd('/');
            _root = root;
        }

        // ------------------------------------------------------------------ the sequence

        public Dictionary<string, object> Run(IdspTune tune, int requestedMem, bool ack)
        {
            try
            {
                return RunInner(tune, requestedMem, ack);
            }
            catch (Exception ex)
            {
                return Fail("unexpected error: " + ex.Message);
            }
        }

        private Dictionary<string, object> RunInner(IdspTune tune, int requestedMem, bool ack)
        {
            Step(1, "Guard", "resolving the playing memory from the device");

            Dictionary<string, object> status;
            try { status = Get("/api/status", 4000); }
            catch (Exception ex) { return Fail("the DSP link is not answering: " + ex.Message); }
            if (!B(status, "ok", false))
            {
                return Fail("the DSP link is not answering: " + S(status, "error", "not connected"));
            }

            int deviceMem = I(status, "mem", -1);
            if (deviceMem < 0) return Fail("the device has not reported which memory is playing.");

            int mem = requestedMem;
            if (mem < 0)
            {
                mem = deviceMem;
                Step(1, "Guard", "no memory requested; using the playing memory " + (mem + 1));
            }
            else if (mem != deviceMem && !ack)
            {
                return Fail("memory " + (mem + 1) + " is not the memory the device is playing (" +
                            (deviceMem + 1) + "). Writing it would report success and change nothing " +
                            "audible. Send ack=1 to do it anyway.");
            }
            else if (mem != deviceMem)
            {
                Step(1, "Guard", "OVERRIDDEN: memory " + (mem + 1) +
                                 " is not the playing memory (" + (deviceMem + 1) + ")");
            }

            TuneMem fm = tune.Mem(mem);
            if (fm == null) return Fail("the file has no <memory> block " + mem);
            if (tune.ActiveBands(mem) == 0)
            {
                return Fail("the file's memory " + (mem + 1) + " block is flat: applying it would " +
                            "write 31 zero-gain bands per path and silence the correction already in the car");
            }

            // ---- snapshot -------------------------------------------------------------
            Step(2, "Snapshot", "reading the car's current EQ and output block");
            Dictionary<string, object> info = null;
            try { info = Get("/api/info", 4000); }
            catch (Exception) { }

            TuneBand[][] before = new TuneBand[LivePaths][];
            bool[] beforeByPass = new bool[LivePaths];
            if (!ReadAll(mem, before, beforeByPass))
            {
                return Fail("could not read the current state, so there is nothing to revert to. " +
                            "Nothing was written.");
            }

            string snap;
            try { snap = WriteSnapshot(mem, tune.FileName, before, beforeByPass, info); }
            catch (Exception ex)
            {
                return Fail("could not write the revert snapshot: " + ex.Message + ". Nothing was written.");
            }
            Step(2, "Snapshot", "revert point saved: " + Path.GetFileName(snap));

            // ---- EQ -------------------------------------------------------------------
            Step(3, "Write EQ", "writing 31 bands on each of the 8 live paths");
            int bands = 0;
            for (int p = 0; p < LivePaths; p++)
            {
                TuneOut o = fm.Out(p);
                if (o == null) return Fail("the file has no output " + p);

                object[] payload = new object[BandSlots];
                for (int i = 0; i < BandSlots; i++)
                {
                    TuneBand b;
                    if (i < o.Bands.Count) b = o.Bands[i];
                    else { b = new TuneBand(); b.Fc = 20; b.Gain = 0; b.Q = 1; }

                    Dictionary<string, object> bo = new Dictionary<string, object>();
                    bo["fc"] = b.Fc;
                    bo["gain"] = b.Gain;
                    bo["q"] = b.Q;
                    bo["enable"] = true;
                    bo["type"] = 0;
                    payload[i] = bo;
                    if (i < o.Bands.Count && b.IsActive) bands++;
                }

                Dictionary<string, object> body = new Dictionary<string, object>();
                body["mem"] = mem;
                body["path"] = p;
                body["byPass"] = false;
                body["bands"] = payload;

                Dictionary<string, object> res;
                try { res = Post("/api/eq", body, 9000); }
                catch (Exception ex) { return Fail("path " + p + " EQ write failed: " + ex.Message); }
                if (!B(res, "ok", false))
                {
                    return Fail("path " + p + " EQ write refused: " + S(res, "error", "no reason given"));
                }
                Step(3, "Write EQ", "path " + (p + 1) + " of 8 written, " + bands + " bands so far");
            }

            // ---- command 11 -----------------------------------------------------------
            Step(4, "Write levels", "sending the complete 16-entry output block (command 11)");
            double[] g = new double[Cmd11Paths];
            double[] dl = new double[Cmd11Paths];
            bool[] mu = new bool[Cmd11Paths];
            bool[] rv = new bool[Cmd11Paths];
            if (info != null) CopyOutputs(info, g, dl, mu, rv);
            for (int p = 0; p < LivePaths; p++)
            {
                TuneOut o = fm.Out(p);
                if (o == null) continue;
                g[p] = o.Gain;
                dl[p] = o.Delay;
                mu[p] = o.Mute;
                rv[p] = o.Revert;
            }

            int outCount = info == null ? 8 : I(info, "outPathCount", 8);
            Dictionary<string, object> outBody = new Dictionary<string, object>();
            outBody["mem"] = mem;
            outBody["outPathCount"] = outCount;
            outBody["gainDb"] = g;
            outBody["delayMs"] = dl;
            outBody["mute"] = mu;
            outBody["revert"] = rv;

            Dictionary<string, object> outRes;
            try { outRes = Post("/api/output", outBody, 9000); }
            catch (Exception ex) { return Fail("the output block was not accepted: " + ex.Message); }
            if (!B(outRes, "ok", false))
            {
                // EQ landed, levels did not: that is a real, partial, audible state. Say so.
                Dictionary<string, object> partial = Result(0, "EQ written, levels not",
                    "The EQ for " + Stem(tune.FileName) + " is on the amplifier. The output block was " +
                    "refused: " + S(outRes, "error", "no reason given") + ". Levels, delays and polarity " +
                    "are the previous tune's.", mem);
                partial["snapshot"] = snap;
                partial["bandsCompared"] = bands;
                return partial;
            }

            // ---- read back ------------------------------------------------------------
            Step(5, "Read back", "reading all 8 paths back off the amplifier");
            TuneBand[][] after = new TuneBand[LivePaths][];
            bool[] afterByPass = new bool[LivePaths];
            if (!ReadAll(mem, after, afterByPass))
            {
                Dictionary<string, object> unproven = Result(0, "written, not verified",
                    "The write was accepted but the readback failed, so nothing is proven. " +
                    "The previous state is in " + Path.GetFileName(snap) + ".", mem);
                unproven["snapshot"] = snap;
                unproven["bandsCompared"] = bands;
                return unproven;
            }

            // ---- diff -----------------------------------------------------------------
            Step(6, "Diff", "comparing the readback to the file, band by band");
            int pathsMatched, bandDiffs;
            double worst;
            List<string> detail;
            TuneApplyCompare.Diff(after, fm, out pathsMatched, out bandDiffs, out worst, out detail);

            Dictionary<string, object> echo = null;
            try { echo = Get("/api/info", 4000); }
            catch (Exception) { }
            int mirrorDiffs;
            bool mirrorRead;
            TuneApplyCompare.Mirror(g, dl, mu, rv,
                               echo == null ? null : DArr(echo, "outputGainDb"),
                               echo == null ? null : DArr(echo, "outputDelayMs"),
                               echo == null ? null : BArr(echo, "outputMute"),
                               echo == null ? null : BArr(echo, "outputRevert"),
                               Math.Max(1, outCount), out mirrorRead, out mirrorDiffs);

            // ---- verdict --------------------------------------------------------------
            Step(7, "Verdict", "deciding what the evidence supports");
            bool clean = pathsMatched == LivePaths && bandDiffs == 0;
            Dictionary<string, object> r;
            if (clean && mirrorRead && mirrorDiffs == 0)
            {
                r = Result(1, "verified",
                    "EQ verified by readback on all 8 paths (" + pathsMatched + " of " + LivePaths +
                    ", " + bands + " bands compared). Levels, delays and polarity were sent and are held " +
                    "by the bridge's mirror.", mem);
            }
            else if (clean)
            {
                r = Result(0, "EQ verified, levels unproven",
                    "EQ verified by readback on all 8 paths. The output block could not be cross-checked " +
                    "against the mirror" +
                    (mirrorRead ? (" (" + mirrorDiffs + " path(s) differ)") : " (the mirror was not readable)") +
                    ". Command 11 has no device readback on this amplifier.", mem);
            }
            else
            {
                r = Result(-1, "readback disagrees",
                    pathsMatched + " of " + LivePaths + " paths match; " + bandDiffs +
                    " band(s) differ, worst gain error " +
                    worst.ToString("0.00", CultureInfo.InvariantCulture) + " dB.", mem);
            }

            r["snapshot"] = snap;
            r["bandsCompared"] = bands;
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["paths"] = LivePaths;
            d["pathsMatched"] = pathsMatched;
            d["bandDiffs"] = bandDiffs;
            d["worstGainError"] = Math.Round(worst, 3);
            d["clean"] = clean;
            d["detail"] = detail.ToArray();
            r["diff"] = d;

            Dictionary<string, object> m = new Dictionary<string, object>();
            m["read"] = mirrorRead;
            m["diffs"] = mirrorDiffs;
            m["clean"] = mirrorRead && mirrorDiffs == 0;
            r["mirror"] = m;
            return r;
        }

        // ------------------------------------------------------------------ device calls

        private bool ReadAll(int mem, TuneBand[][] into, bool[] byPass)
        {
            for (int p = 0; p < LivePaths; p++)
            {
                Dictionary<string, object> d;
                try
                {
                    Dictionary<string, object> body = new Dictionary<string, object>();
                    body["mem"] = mem;
                    body["path"] = p;
                    d = Post("/api/eqread", body, 8000);
                }
                catch (Exception) { return false; }
                if (!B(d, "ok", false)) return false;

                TuneBand[] b = new TuneBand[BandSlots];
                Array list = Arr(d, "bands");
                for (int i = 0; i < BandSlots; i++)
                {
                    TuneBand band = new TuneBand();
                    band.Fc = 20; band.Gain = 0; band.Q = 1;
                    if (list != null && i < list.Length)
                    {
                        Dictionary<string, object> bo = list.GetValue(i) as Dictionary<string, object>;
                        if (bo != null)
                        {
                            band.Fc = Dbl(bo, "fc", 20);
                            band.Gain = Dbl(bo, "gain", 0);
                            band.Q = Dbl(bo, "q", 1);
                            band.Enable = B(bo, "enable", true);
                        }
                    }
                    b[i] = band;
                }
                into[p] = b;
                byPass[p] = B(d, "byPass", false);
            }
            return true;
        }

        // ------------------------------------------------------------------ snapshot

        /// <summary>
        /// The revert point, in the shape apply-tune.ps1 -Restore and the app's Snapshot both
        /// write: at/tag/mem/mute/gainDb/delayMs/revert/paths[{path,byPass,bands[{fc,gain,q,enable}]}].
        /// Same field names on purpose - any of the three tools can restore what the other wrote.
        /// </summary>
        private string WriteSnapshot(int mem, string fileName, TuneBand[][] bands, bool[] byPass,
                                     Dictionary<string, object> info)
        {
            double[] g = new double[Cmd11Paths];
            double[] dl = new double[Cmd11Paths];
            bool[] mu = new bool[Cmd11Paths];
            bool[] rv = new bool[Cmd11Paths];
            if (info != null) CopyOutputs(info, g, dl, mu, rv);

            string stamp = DateTime.Now.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture);

            Dictionary<string, object> snap = new Dictionary<string, object>();
            snap["at"] = DateTime.Now.ToString("s", CultureInfo.InvariantCulture);
            snap["tag"] = "before-upload-" + Stem(fileName);
            snap["mem"] = mem;
            snap["mute"] = mu;
            snap["gainDb"] = g;
            snap["delayMs"] = dl;
            snap["revert"] = rv;

            object[] paths = new object[LivePaths];
            for (int p = 0; p < LivePaths; p++)
            {
                Dictionary<string, object> po = new Dictionary<string, object>();
                po["path"] = p;
                po["byPass"] = byPass[p];
                object[] list = new object[BandSlots];
                for (int i = 0; i < BandSlots; i++)
                {
                    Dictionary<string, object> bo = new Dictionary<string, object>();
                    TuneBand b = bands[p][i];
                    bo["fc"] = b.Fc;
                    bo["gain"] = b.Gain;
                    bo["q"] = b.Q;
                    bo["enable"] = b.Enable;
                    list[i] = bo;
                }
                po["bands"] = list;
                paths[p] = po;
            }
            snap["paths"] = paths;

            string dir = Path.Combine(_root, "evidence");
            Directory.CreateDirectory(dir);
            string path = Path.Combine(dir, "tune-before-" + stamp + ".json");
            int n = 0;
            while (File.Exists(path))
            {
                n++;
                path = Path.Combine(dir, "tune-before-" + stamp + "-" + n + ".json");
            }
            File.WriteAllText(path, Ser.Serialize(snap), new UTF8Encoding(false));
            return path;
        }

        private static void CopyOutputs(Dictionary<string, object> info, double[] g, double[] dl,
                                        bool[] mu, bool[] rv)
        {
            double[] eg = DArr(info, "outputGainDb");
            double[] ed = DArr(info, "outputDelayMs");
            bool[] em = BArr(info, "outputMute");
            bool[] er = BArr(info, "outputRevert");
            for (int i = 0; i < Cmd11Paths; i++)
            {
                if (eg != null && i < eg.Length) g[i] = eg[i];
                if (ed != null && i < ed.Length) dl[i] = ed[i];
                if (em != null && i < em.Length) mu[i] = em[i];
                if (er != null && i < er.Length) rv[i] = er[i];
            }
        }

        // ------------------------------------------------------------------ result shape

        private Dictionary<string, object> Result(int level, string verdict, string detail, int mem)
        {
            Dictionary<string, object> r = new Dictionary<string, object>();
            r["ok"] = true;                       // the run finished; the verdict carries the outcome
            r["level"] = level;                   // 1 verified, 0 unproven, -1 disagrees
            r["verdict"] = verdict;
            r["detail"] = detail;
            r["mem"] = mem;
            r["steps"] = _steps.ToArray();
            r["caveat"] = "Levels, delays and polarity travel in command 11, which this amplifier " +
                          "cannot echo back. The bridge's mirror is what was cross-checked - not the " +
                          "device. EQ and crossovers are read back off the amplifier and are the only " +
                          "device-verified claims here.";
            r["tookMs"] = (int)(DateTime.UtcNow - _started).TotalMilliseconds;
            return r;
        }

        private Dictionary<string, object> Fail(string message)
        {
            Step(0, "Stopped", message);
            Dictionary<string, object> r = new Dictionary<string, object>();
            r["ok"] = false;
            r["level"] = -1;
            r["verdict"] = "not applied";
            r["detail"] = message;
            r["error"] = message;
            r["steps"] = _steps.ToArray();
            r["tookMs"] = (int)(DateTime.UtcNow - _started).TotalMilliseconds;
            return r;
        }

        private void Step(int n, string step, string message)
        {
            Dictionary<string, object> s = new Dictionary<string, object>();
            s["n"] = n;
            s["step"] = step;
            s["message"] = message;
            _steps.Add(s);
        }

        private static string Stem(string fileName)
        {
            string n = fileName == null ? "" : fileName;
            if (n.EndsWith(".idsp", StringComparison.OrdinalIgnoreCase)) n = n.Substring(0, n.Length - 5);
            return n.Length == 0 ? "upload" : n;
        }

        // ------------------------------------------------------------------ json over loopback

        private Dictionary<string, object> Get(string path, int timeoutMs)
        {
            return Send(path, null, timeoutMs);
        }

        private Dictionary<string, object> Post(string path, Dictionary<string, object> body, int timeoutMs)
        {
            return Send(path, Ser.Serialize(body), timeoutMs);
        }

        private Dictionary<string, object> Send(string path, string json, int timeoutMs)
        {
            HttpWebRequest req = (HttpWebRequest)WebRequest.Create(_base + path);
            req.Proxy = null;
            req.Method = json == null ? "GET" : "POST";
            req.Timeout = timeoutMs;
            req.ReadWriteTimeout = timeoutMs;
            req.KeepAlive = false;

            if (json != null)
            {
                byte[] bytes = Encoding.UTF8.GetBytes(json);
                req.ContentType = "application/json";
                req.ContentLength = bytes.Length;
                using (Stream s = req.GetRequestStream()) s.Write(bytes, 0, bytes.Length);
            }

            using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
            using (Stream s = resp.GetResponseStream())
            using (StreamReader r = new StreamReader(s, Encoding.UTF8))
            {
                string text = r.ReadToEnd();
                if (text.Length == 0) throw new InvalidDataException("empty reply from the bridge");
                object o = Ser.DeserializeObject(text);
                Dictionary<string, object> d = o as Dictionary<string, object>;
                if (d == null) throw new InvalidDataException("reply from the bridge was not an object");
                return d;
            }
        }

        // ------------------------------------------------------------------ tolerant readers
        // The bridge answers with ints, doubles and booleans; JavaScriptSerializer hands them back
        // as int/long/decimal/double, so every read goes through Convert rather than a cast.

        private static int I(Dictionary<string, object> d, string key, int dflt)
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v) || v == null) return dflt;
            try { return Convert.ToInt32(v, CultureInfo.InvariantCulture); }
            catch { return dflt; }
        }

        private static double Dbl(Dictionary<string, object> d, string key, double dflt)
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v) || v == null) return dflt;
            try { return Convert.ToDouble(v, CultureInfo.InvariantCulture); }
            catch { return dflt; }
        }

        private static bool B(Dictionary<string, object> d, string key, bool dflt)
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v) || v == null) return dflt;
            try { return Convert.ToBoolean(v, CultureInfo.InvariantCulture); }
            catch { return dflt; }
        }

        private static string S(Dictionary<string, object> d, string key, string dflt)
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v) || v == null) return dflt;
            return v.ToString();
        }

        /// <summary>
        /// Any JSON array. Deliberately `as Array` and not `as object[]`: a typed array
        /// (double[], bool[]) is not an object[] under array covariance, which only applies to
        /// reference element types. That cast silently produced "the mirror was not readable" for
        /// a caller that handed over a double[] - a wrong answer, not a compile error.
        /// </summary>
        private static Array Arr(Dictionary<string, object> d, string key)
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v)) return null;
            return v as Array;
        }

        private static double[] DArr(Dictionary<string, object> d, string key)
        {
            Array a = Arr(d, key);
            if (a == null) return null;
            double[] r = new double[a.Length];
            for (int i = 0; i < a.Length; i++)
            {
                try { r[i] = Convert.ToDouble(a.GetValue(i), CultureInfo.InvariantCulture); }
                catch { r[i] = 0; }
            }
            return r;
        }

        private static bool[] BArr(Dictionary<string, object> d, string key)
        {
            Array a = Arr(d, key);
            if (a == null) return null;
            bool[] r = new bool[a.Length];
            for (int i = 0; i < a.Length; i++)
            {
                try { r[i] = Convert.ToBoolean(a.GetValue(i), CultureInfo.InvariantCulture); }
                catch { r[i] = false; }
            }
            return r;
        }
    }
}
