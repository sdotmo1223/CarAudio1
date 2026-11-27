using System;

namespace DreTunes
{
    /// <summary>
    /// One capture port, as rta.exe reports it: its own level, its own calibration, its own weight
    /// in the average, and its own trace.
    ///
    /// This exists because the daemon can now capture several inputs at once - the ability REW
    /// sells as its paid Pro upgrade - and a single "MicLevel" cannot describe four capsules
    /// without lying about three of them. Nothing here is inferred: every field is a number the
    /// daemon published, including <see cref="Silent"/>, which is the daemon's own verdict that
    /// this port has no signal rather than this app's guess from a low number.
    /// </summary>
    public sealed class MicInput
    {
        public int Index = 1;          // 1-based, the daemon's own numbering
        public int Ch = 1;             // device channel feeding it (index == Ch: never remapped)
        public double LevelDb = -120;
        public double PeakDb = -120;
        public double Weight = 1;
        public double OffsetDb;
        public bool Silent;
        public bool CalLoaded;
        public int CalPoints;
        public double[] Hz;
        public double[] Db;

        public bool HasTrace { get { return Hz != null && Db != null && Hz.Length > 1; } }

        /// <summary>True when this port contributes anything to the published average.</summary>
        public bool InAverage { get { return Weight > 0.0; } }

        /// <summary>"606 pt" / "none" - the cal file's point count, never "calibrated".</summary>
        public string CalWord
        {
            get
            {
                if (!CalLoaded) return "none";
                return CalPoints + " pt";
            }
        }
    }
}
