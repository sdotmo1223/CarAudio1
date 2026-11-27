using System;
using System.Collections.Generic;
using System.Drawing;

namespace DreTunes
{
    /// <summary>
    /// Multi-input capture: several input ports recorded in ONE pass, each with its own
    /// calibration, and a weighted rms average across them.
    ///
    /// This is the ability REW sells as its paid Pro upgrade. It belongs on this rig because the
    /// alternative is sequential: eight drivers measured one at a time is eight chances for the
    /// room, the phone volume or the mic position to change between captures, and no way to tell
    /// afterwards which difference came from the car and which from the run.
    ///
    /// Two things this surface will not do:
    ///   * claim more inputs than the device opened - it shows the daemon's `count`, and the
    ///     request separately when the two disagree;
    ///   * draw an average it cannot stand behind - every trace here comes from `inputs[]` in
    ///     /rta.json, and the average is the daemon's own weighted rms, not a re-computation.
    /// </summary>
    public static class SurfaceInputs
    {
        public static void Paint(AppState s, Ui ui, Rectangle a)
        {
            Rectangle left = new Rectangle(a.X, a.Y, 340, a.Height);
            Rectangle ports = new Rectangle(left.X, left.Y, left.Width, 258);
            Rectangle list = new Rectangle(left.X, left.Y + 270, left.Width, a.Height - 270);

            int rx = left.Right + 12;
            int rw = a.Right - rx;
            Rectangle chart = new Rectangle(rx, a.Y, rw, 402);
            Rectangle table = new Rectangle(rx, a.Y + 414, rw, a.Height - 414);

            PaintPorts(s, ui, ports);
            PaintList(s, ui, list);
            PaintTraces(s, ui, chart);
            PaintTable(s, ui, table);
        }

        // ------------------------------------------------------------------ left: the device

        private static void PaintPorts(AppState s, Ui ui, Rectangle r)
        {
            ui.Card(r);
            Chrome.Section(ui, "CAPTURE PORTS \u00b7 ONE PASS", r.X + 14, r.Y + 11, r.Width - 28, Theme.Dim);

            var rig = s.Rig;
            int y = r.Y + 30;
            ui.Text(rig.MicInputCount.ToString(), Theme.F(30f, true),
                    rig.MicInputCount > 1 ? Theme.Ok : Theme.Fg, r.X + 14, y, 56, 38);
            ui.Text(rig.MicInputCount > 1 ? "ports at once" : "port (mono run)",
                    Theme.F(11.5f), Theme.Dim, r.X + 72, y + 14, 220, 18);
            y += 42;

            ui.Text(Chrome.Ellipsis(ui, rig.MicDevice.Length > 0 ? rig.MicDevice : "no capture device",
                                    Theme.F(11f), r.Width - 28),
                    Theme.F(11f), rig.MicDevice.Length > 0 ? Theme.Fg : Theme.Warn,
                    r.X + 14, y, r.Width - 28, 16);
            y += 17;
            ui.Text("device channels " + rig.MicCh + "  \u00b7  rta " +
                    rig.Api.HostLabel + (rig.RtaUp ? " answering" : " DOWN"),
                    Theme.F(10f), rig.RtaUp ? Theme.Muted : Theme.Bad, r.X + 14, y, r.Width - 28, 15);
            y += 20;

            if (rig.RtaUp && rig.MicInputsRequested != rig.MicInputCount)
            {
                ui.Text("asked for " + rig.MicInputsRequested + ", device opened " + rig.MicInputCount,
                        Theme.F(10f, true), Theme.Warn, r.X + 14, y, r.Width - 28, 15);
                y += 18;
            }

            int cx = r.X + 14;
            int[] choices = new int[] { 1, 2, 4, 8 };
            for (int i = 0; i < choices.Length; i++)
            {
                int n = choices[i];
                ui.Chip(new Rectangle(cx, y, 44, 24), n.ToString(), rig.MicInputsRequested == n,
                        delegate { s.Rig.SetInputCount(n); });
                cx += 50;
            }
            y += 32;

            ui.Wrap("The count is a device property: rta.exe reopens the capture device with that " +
                    "many channels. A mono mic is one port; an array or a multi-channel interface " +
                    "exposes as many as it advertises, and the number above is what actually opened.",
                    Theme.F(9.5f), Theme.Muted, new Rectangle(r.X + 14, y, r.Width - 28, r.Bottom - y - 8), 13);
        }

        // ------------------------------------------------------------------ left: the ports

        private static void PaintList(AppState s, Ui ui, Rectangle r)
        {
            ui.Card(r);
            Chrome.Section(ui, "EACH PORT \u00b7 LEVEL / CAL / WEIGHT", r.X + 14, r.Y + 11, r.Width - 28, Theme.Dim);

            var rig = s.Rig;
            if (!rig.RtaUp)
            {
                ui.Text("rta.exe is not answering: no ports to list.",
                        Theme.F(11.5f), Theme.Warn, r.X + 14, r.Y + 36, r.Width - 28, 18);
                return;
            }
            if (rig.MicInputs.Count == 0)
            {
                ui.Text("No inputs in the snapshot yet - rta.exe publishes them about a second " +
                        "after the device opens.",
                        Theme.F(11f), Theme.Muted, r.X + 14, r.Y + 36, r.Width - 28, 40);
                return;
            }

            int y = r.Y + 28;
            for (int i = 0; i < rig.MicInputs.Count && y + 44 < r.Bottom - 8; i++)
            {
                MicInput mi = rig.MicInputs[i];
                Rectangle row = new Rectangle(r.X + 8, y, r.Width - 16, 40);
                ui.FillRound(row, 3, Theme.Mix(Theme.Panel, InColor(mi.Index - 1), mi.Silent ? 0.0 : 0.06));

                ui.Text("IN " + mi.Index, Theme.F(11f, true), InColor(mi.Index - 1),
                        row.X + 8, row.Y + 2, 40, 16);
                ui.Text("ch " + mi.Ch, Theme.F(10f), Theme.Dim, row.X + 50, row.Y + 2, 40, 16);
                ui.TextAt(mi.Silent ? "silent" : mi.LevelDb.ToString("0.0") + " dBFS",
                          Theme.F(10.5f, true), mi.Silent ? Theme.Warn : Theme.Fg,
                          new Rectangle(row.Right - 96, row.Y + 2, 88, 16), "r");
                ui.Text("cal " + mi.CalWord, Theme.F(9.5f), mi.CalLoaded ? Theme.Dim : Theme.Warn,
                        row.X + 8, row.Y + 20, 120, 14);
                ui.TextAt(WeightWord(mi), Theme.F(9.5f),
                          mi.InAverage ? Theme.Muted : Theme.Warn,
                          new Rectangle(row.Right - 140, row.Y + 20, 132, 14), "r");
                y += 44;
            }

            if (rig.MicInputs.Count > 0)
                ui.Text("weight 0 = trace kept, excluded from the average.",
                        Theme.F(9f), Theme.Muted, r.X + 14, r.Bottom - 18, r.Width - 28, 13);
        }

        private static string WeightWord(MicInput mi)
        {
            string w = "w " + mi.Weight.ToString("0.##");
            if (Math.Abs(mi.OffsetDb) >= 0.05)
                w += "  \u00b7  " + (mi.OffsetDb > 0 ? "+" : "") + mi.OffsetDb.ToString("0.#") + " dB";
            return w;
        }

        // ------------------------------------------------------------------ right: traces

        private static void PaintTraces(AppState s, Ui ui, Rectangle r)
        {
            ui.Card(r);
            Chrome.Section(ui, "EVERY PORT, AND THE AVERAGE ACROSS THEM", r.X + 14, r.Y + 11,
                           r.Width - 300, Theme.Dim);

            var rig = s.Rig;
            if (!rig.RtaUp)
            {
                ui.Text("rta is not answering on " + rig.Api.HostLabel + ", so there is no live spectrum.",
                        Theme.F(12f), Theme.Warn, r.X + 14, r.Y + 40, r.Width - 28, 18);
                return;
            }

            List<Series> traces = new List<Series>();
            int drawn = 0;
            for (int i = 0; i < rig.MicInputs.Count; i++)
            {
                MicInput mi = rig.MicInputs[i];
                if (!mi.HasTrace) { continue; }
                Series sr = new Series("in " + mi.Index, mi.Hz, mi.Db, InColor(mi.Index - 1));
                sr.Width = 1.3f;
                if (!mi.InAverage) { sr.Dash = true; }
                traces.Add(sr);
                drawn++;
            }
            if (rig.RtaHz != null && rig.RtaDb != null && rig.RtaHz.Length > 1)
            {
                Series avg = new Series("average", rig.RtaHz, rig.RtaDb, Theme.Fg);
                avg.Width = 2.4f;
                traces.Add(avg);
            }
            else
            {
                drawn = 0;
            }

            if (drawn == 0)
            {
                ui.Text("No traces yet: the daemon publishes bands once it has a full 65536-sample " +
                        "buffer to transform, about a second after the device opens.",
                        Theme.F(11f), Theme.Muted, r.X + 14, r.Y + 40, r.Width - 28, 40);
                return;
            }

            Chart chart = new Chart();
            chart.DbMin = -100;
            chart.DbMax = 0;
            chart.Auto = true;
            chart.Unit = "dBFS";
            Rectangle plot = new Rectangle(r.X + 10, r.Y + 30, r.Width - 236, r.Height - 40);
            chart.Prepare(plot);
            if (plot.Contains(Pointer.At)) chart.HoverHz = chart.HzAt(Pointer.At.X);
            chart.Draw(ui, plot, traces);
            chart.Readout(ui, traces, plot);

            int lx = r.Right - 214;
            int ly = r.Y + 34;
            for (int i = 0; i < rig.MicInputs.Count && ly < r.Bottom - 60; i++)
            {
                MicInput mi = rig.MicInputs[i];
                Color c = InColor(mi.Index - 1);
                ui.Dot(lx + 5, ly + 7, 3, c);
                ui.Text("in " + mi.Index + (mi.Silent ? " (silent)" : ""), Theme.F(10.5f, true),
                        mi.Silent ? Theme.Warn : Theme.Fg, lx + 16, ly, 150, 14);
                ui.Text(mi.InAverage ? ("w " + mi.Weight.ToString("0.##")) : "not averaged",
                        Theme.F(9.5f), mi.InAverage ? Theme.Muted : Theme.Warn, lx + 16, ly + 13, 150, 13);
                ly += 32;
            }
            if (ly < r.Bottom - 40)
            {
                ui.Dot(lx + 5, ly + 7, 3, Theme.Fg);
                ui.Text("average", Theme.F(10.5f, true), Theme.Fg, lx + 16, ly, 150, 14);
                ui.Text("weighted rms", Theme.F(9.5f), Theme.Muted, lx + 16, ly + 13, 150, 13);
            }
        }

        // ------------------------------------------------------------------ right: controls

        private static void PaintTable(AppState s, Ui ui, Rectangle r)
        {
            ui.Card(r);
            Chrome.Section(ui, "THE AVERAGE \u00b7 WEIGHT AND SPL ALIGNMENT", r.X + 14, r.Y + 11,
                           r.Width - 28, Theme.Dim);

            var rig = s.Rig;
            if (!rig.RtaUp || rig.MicInputs.Count == 0)
            {
                ui.Text("Controls appear when rta.exe reports its ports.",
                        Theme.F(11f), Theme.Muted, r.X + 14, r.Y + 34, r.Width - 28, 18);
                return;
            }

            int hx = r.X + 20;
            int y = r.Y + 30;
            ui.Text("PORT", Theme.F(9f, true), Theme.Muted, hx, y, 60, 12);
            ui.Text("LEVEL", Theme.F(9f, true), Theme.Muted, hx + 64, y, 90, 12);
            ui.Text("IN AVERAGE", Theme.F(9f, true), Theme.Muted, hx + 164, y, 200, 12);
            ui.Text("OFFSET", Theme.F(9f, true), Theme.Muted, hx + 344, y, 90, 12);
            ui.Text("CAL", Theme.F(9f, true), Theme.Muted, hx + 424, y, 200, 12);
            y += 16;

            for (int i = 0; i < rig.MicInputs.Count && y + 26 < r.Bottom - 44; i++)
            {
                MicInput mi = rig.MicInputs[i];
                Color c = InColor(mi.Index - 1);
                ui.Text("IN " + mi.Index, Theme.F(10.5f, true), c, hx, y + 4, 58, 18);
                ui.Text(mi.Silent ? "\u2014" : mi.LevelDb.ToString("0.0") + " dB",
                        Theme.F(10.5f), mi.Silent ? Theme.Warn : Theme.Fg, hx + 64, y + 4, 92, 18);

                int b = hx + 164;
                ui.Chip(new Rectangle(b, y, 30, 22), "\u2212", false,
                        delegate { s.Rig.SetInputWeight(mi.Index, mi.Weight - 0.25); });
                ui.Text("w " + mi.Weight.ToString("0.##"), Theme.F(10.5f, mi.InAverage),
                        mi.InAverage ? Theme.Fg : Theme.Warn, b + 36, y + 3, 60, 18);
                ui.Chip(new Rectangle(b + 96, y, 30, 22), "+", false,
                        delegate { s.Rig.SetInputWeight(mi.Index, mi.Weight + 0.25); });
                ui.Chip(new Rectangle(b + 130, y, 46, 22), mi.InAverage ? "out" : "in", !mi.InAverage,
                        delegate { s.Rig.SetInputWeight(mi.Index, mi.InAverage ? 0.0 : 1.0); });

                ui.Text(FormatDb(mi.OffsetDb), Theme.F(10.5f),
                        Math.Abs(mi.OffsetDb) >= 0.05 ? Theme.Fg : Theme.Muted, hx + 344, y + 4, 76, 18);
                ui.Text(mi.CalWord, Theme.F(10.5f), mi.CalLoaded ? Theme.Dim : Theme.Warn,
                        hx + 424, y + 4, 120, 18);
                y += 26;
            }

            Rectangle align = new Rectangle(r.X + 20, r.Bottom - 38, 196, 28);
            ui.Button(align, "Align levels to input 1", 0, delegate { s.Rig.AlignInputs(); }, rig.RtaUp);

            ui.TextAt("POST /cal?name=<file>.txt&input=K  \u00b7  GET /inputs",
                      Theme.F(9.5f), Theme.Muted,
                      new Rectangle(align.Right + 10, align.Y, r.Right - align.Right - 24, 28), "l");
        }

        private static string FormatDb(double db)
        {
            if (Math.Abs(db) < 0.05) return "0 dB";
            return (db > 0 ? "+" : "") + db.ToString("0.#") + " dB";
        }

        private static Color InColor(int i)
        {
            switch (i % 6)
            {
                case 0: return Theme.Accent;
                case 1: return Theme.Ok;
                case 2: return Theme.Warn;
                case 3: return Theme.Curve;
                case 4: return Theme.Bad;
                default: return Theme.Muted;
            }
        }
    }
}
