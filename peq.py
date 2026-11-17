#!/usr/bin/env python3
"""
PEQ fitting engine: work out which parametric filters best correct a measured
response toward a target, within the limits the DSP actually allows.

The DSP's bands are peaking-only (Fc / Gain / Q), so the biquad is the standard
RBJ "peaking EQ" from the Audio EQ Cookbook. Filter shapes are assumed to be
RBJ; the DSP's exact coefficients are not published.

Nothing here measures anything - it fits filters to a response curve you already
have (e.g. a REW measurement export).
"""

import numpy as np
from scipy.optimize import least_squares

FS = 48000.0
F_MIN, F_MAX = 20.0, 20000.0
Q_MIN, Q_MAX = 0.30, 20.0
Q_MAX_BOOST = 4.0          # Cap boost Q to prevent audible narrow-band ringing
G_MIN, G_MAX = -24.0, 24.0


# --------------------------------------------------------------- filter maths

def peq_response(f, f0, gain_db, q, fs=FS):
    """Magnitude response (dB) of one RBJ peaking filter at frequencies f."""
    f = np.asarray(f, dtype=float)
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * np.pi * f0 / fs
    alpha = np.sin(w0) / (2.0 * q)

    b0 = 1.0 + alpha * A
    b1 = -2.0 * np.cos(w0)
    b2 = 1.0 - alpha * A
    a0 = 1.0 + alpha / A
    a1 = -2.0 * np.cos(w0)
    a2 = 1.0 - alpha / A

    w = 2.0 * np.pi * f / fs
    z1, z2 = np.exp(-1j * w), np.exp(-2j * w)
    H = (b0 + b1 * z1 + b2 * z2) / (a0 + a1 * z1 + a2 * z2)
    return 20.0 * np.log10(np.abs(H) + 1e-30)


def bank_response(f, params, fs=FS):
    """Combined response (dB) of a bank of peaking filters.

    params: flat array, groups of 3 -> [log10(f0), gain_db, log10(q)]
    """
    f = np.asarray(f, dtype=float)
    total = np.zeros_like(f)
    for i in range(0, len(params), 3):
        total += peq_response(f, 10.0 ** params[i], params[i + 1],
                              10.0 ** params[i + 2], fs)
    return total


def unpack(params):
    return [(10.0 ** params[i], params[i + 1], 10.0 ** params[i + 2])
            for i in range(0, len(params), 3)]


def smooth_log(freqs, db, octave_fraction=6.0):
    """Smooth a response over roughly 1/octave_fraction-octave windows.

    Measurements are noisy; fitting the raw wiggle produces filters that chase
    measurement artefacts instead of audible problems.
    """
    freqs = np.asarray(freqs, float)
    db = np.asarray(db, float)
    out = np.empty_like(db)
    half = 2.0 ** (1.0 / (2.0 * octave_fraction))   # window half-width factor
    for i, f in enumerate(freqs):
        m = (freqs >= f / half) & (freqs <= f * half)
        out[i] = db[m].mean() if m.any() else db[i]
    return out


def mask_acoustic_nulls(freqs, correction_db, weights, null_threshold_db=4.5):
    """Down-weight narrow acoustic phase cancellations (deep dips where
    correction_db demands a sharp boost) so the optimizer saves bands and
    amplifier headroom for minimum-phase peaks and broad tonal balance.
    """
    w = np.array(weights, dtype=float, copy=True)
    if len(freqs) < 16:
        return w
    narrow = smooth_log(freqs, correction_db, octave_fraction=12.0)
    broad = smooth_log(freqs, correction_db, octave_fraction=2.0)
    is_null = (narrow - broad) > null_threshold_db
    w[is_null] *= 0.05
    return w


def quantize_for_idsp(filters):
    """Snap (Fc, Gain, Q) to the exact resolution stored by DS18 .idsp XML files:
    Fc -> integer Hz (1 Hz step), Gain -> 0.1 dB, Q -> 0.1.
    """
    out = []
    for f0, g, q in filters:
        f_q = float(np.clip(round(float(f0), 0), F_MIN, F_MAX))
        g_q = float(round(float(g), 1))
        q_cap = Q_MAX_BOOST if g_q > 0 else Q_MAX
        q_q = float(np.clip(round(float(q), 1), Q_MIN, q_cap))
        out.append((f_q, g_q, q_q))
    return out


# --------------------------------------------------------------------- fitting

def _band(freqs, fs):
    return (freqs >= F_MIN) & (freqs <= min(F_MAX, fs / 2 * 0.95))


def _estimate_initial_q(freqs, residual, idx):
    """Estimate initial Q from the local half-amplitude bandwidth around idx."""
    peak_val = residual[idx]
    if abs(peak_val) < 1e-6:
        return 1.0
    half_val = 0.5 * peak_val

    left = idx
    while left > 0 and (residual[left] * np.sign(peak_val)) > abs(half_val):
        left -= 1
    right = idx
    n = len(freqs) - 1
    while right < n and (residual[right] * np.sign(peak_val)) > abs(half_val):
        right += 1

    f_lo = freqs[max(0, left)]
    f_hi = freqs[min(n, right)]
    bw_oct = max(0.08, np.log2(max(f_hi, f_lo + 1.0) / max(f_lo, 1.0)))
    q_est = 1.0 / (2.0 * np.sinh(np.log(2.0) / 2.0 * bw_oct))
    q_cap = Q_MAX_BOOST if peak_val > 0 else Q_MAX
    return float(np.clip(q_est, Q_MIN, q_cap))


def _fit_one(freqs, residual, x0, band, w_sqrt, fs, min_cut_db, max_boost_db):
    is_boost = x0[1] > 0
    q_hi = Q_MAX_BOOST if is_boost else Q_MAX
    lo = np.array([np.log10(F_MIN), min_cut_db, np.log10(Q_MIN)])
    hi = np.array([np.log10(F_MAX), min(G_MAX, max_boost_db), np.log10(q_hi)])

    def r(p):
        return (peq_response(freqs, 10.0 ** p[0], p[1], 10.0 ** p[2], fs)
                - residual)[band] * w_sqrt

    x0 = np.clip(x0, lo, hi)
    sol = least_squares(r, x0, bounds=(lo, hi), max_nfev=200)
    return sol.x


def _merge_close(filters, tol_oct=0.15, min_cut_db=G_MIN, max_boost_db=G_MAX):
    """Collapse bands the optimiser drove onto (nearly) the same frequency."""
    out = []
    for f0, g, q in sorted(filters, key=lambda t: t[0]):
        if out and abs(np.log2(f0 / out[-1][0])) < tol_oct:
            pf, pg, pq = out[-1]
            w1, w2 = abs(pg) + 1e-6, abs(g) + 1e-6
            merged_f = float(pf ** (w1 / (w1 + w2)) * f0 ** (w2 / (w1 + w2)))
            merged_g = float(np.clip(pg + g, min_cut_db, max_boost_db))
            q_cap = Q_MAX_BOOST if merged_g > 0 else Q_MAX
            merged_q = float(np.clip(min(pq, q), Q_MIN, q_cap))
            out[-1] = (merged_f, merged_g, merged_q)
        else:
            out.append((f0, g, q))
    return out


def _polish_and_quantize(freqs, target, filters, band, w_sqrt, fs,
                         min_cut_db, max_boost_db, min_gain_db):
    """Lock Fc to integer Hz (matching DS18 .idsp format), re-optimise (Gain, Q)
    to compensate for any merged bands or integer Fc rounding, and snap Gain/Q
    to 0.1 steps.
    """
    if not filters:
        return []

    f_locked = [float(np.clip(round(f0, 0), F_MIN, F_MAX)) for f0, _, _ in filters]
    p0, lb, ub = [], [], []
    for f_int, g, q in zip(f_locked, [x[1] for x in filters], [x[2] for x in filters]):
        q_cap = Q_MAX_BOOST if g > 0 else Q_MAX
        p0 += [float(np.clip(g, min_cut_db, max_boost_db)),
               float(np.log10(np.clip(q, Q_MIN, q_cap)))]
        lb += [min_cut_db, np.log10(Q_MIN)]
        ub += [min(G_MAX, max_boost_db), np.log10(q_cap)]

    def resid_gq(gq_params):
        total = np.zeros_like(freqs)
        for idx, f_int in enumerate(f_locked):
            g_val = gq_params[2 * idx]
            q_val = 10.0 ** gq_params[2 * idx + 1]
            total += peq_response(freqs, f_int, g_val, q_val, fs)
        err = (total - target)[band] * w_sqrt
        gains = gq_params[0::2]
        qs = 10.0 ** gq_params[1::2]
        ring_pen = np.sum(np.maximum(0.0, gains) * np.maximum(0.0, qs - Q_MAX_BOOST)) * 0.05
        return np.concatenate([err, [ring_pen]])

    sol = least_squares(resid_gq, np.clip(p0, lb, ub), bounds=(lb, ub),
                        max_nfev=400, xtol=1e-7, ftol=1e-7)

    polished = []
    for idx, f_int in enumerate(f_locked):
        g_val = sol.x[2 * idx]
        q_val = 10.0 ** sol.x[2 * idx + 1]
        polished.append((f_int, g_val, q_val))

    quantized = quantize_for_idsp(polished)
    return [x for x in quantized if abs(x[1]) >= min_gain_db]


def fit_peq(freqs, correction_db, n_filters=15, weights=None, fs=FS,
            max_boost_db=3.0, max_cut_db=None, min_gain_db=0.15,
            protect_nulls=True, quantize=True, seed=0):
    """Fit up to `n_filters` peaking filters so their sum matches `correction_db`."""
    freqs = np.asarray(freqs, float)
    target = np.asarray(correction_db, float)
    min_cut_db = -abs(max_cut_db) if max_cut_db is not None else G_MIN

    if weights is None:
        weights = np.ones_like(freqs)
    else:
        weights = np.array(weights, dtype=float, copy=True)

    if protect_nulls and max_boost_db > 0:
        weights = mask_acoustic_nulls(freqs, target, weights)

    band = _band(freqs, fs) & np.isfinite(target)
    w_sum = weights[band].sum()
    if not np.isfinite(w_sum) or w_sum <= 0:
        raise ValueError('all fitting weights are zero - check that fit_lo/fit_hi '
                         'overlap the measurement range')
    weights = weights / w_sum
    w_sqrt = np.sqrt(weights[band])

    residual = target.copy()
    params = []
    chosen = []

    for _ in range(n_filters):
        if not np.isfinite(residual[band]).any():
            break

        gains = np.clip(residual, min_cut_db, max_boost_db)
        score = np.abs(gains) * np.abs(residual) * weights

        for c in chosen:
            score[np.abs(np.log2(freqs / c)) < 0.2] = -np.inf

        masked = np.where(band, score, -np.inf)
        j = int(np.argmax(masked))
        if not np.isfinite(masked[j]) or masked[j] <= 0:
            break

        f0 = float(np.clip(freqs[j], F_MIN, F_MAX))
        chosen.append(f0)
        q_init = _estimate_initial_q(freqs, residual, j)
        x0 = np.array([np.log10(f0),
                       float(np.clip(residual[j], min_cut_db, max_boost_db)),
                       np.log10(q_init)])
        x = _fit_one(freqs, residual, x0, band, w_sqrt, fs,
                     min_cut_db, max_boost_db)
        params += list(x)
        residual -= peq_response(freqs, 10.0 ** x[0], x[1], 10.0 ** x[2], fs)

    if not params:
        return [], {'rms_error': float('nan'), 'max_error': float('nan'),
                    'flat_params': np.array([]), 'predicted_db': np.zeros_like(freqs),
                    'requested': n_filters, 'used': 0}

    # ---- joint refinement ---------------------------------------------------
    params = np.array(params)
    lb, ub = [], []
    for i in range(len(params) // 3):
        # A boost band is never allowed a high Q: that is what rings.
        q_cap = Q_MAX_BOOST if params[3 * i + 1] > 0 else Q_MAX
        lb += [np.log10(F_MIN), min_cut_db, np.log10(Q_MIN)]
        ub += [np.log10(F_MAX), min(G_MAX, max_boost_db), np.log10(q_cap)]

    def resid(p):
        err = (bank_response(freqs, p, fs) - target)[band] * w_sqrt
        gains = p[1::3]
        qs = 10.0 ** p[2::3]
        ring_pen = np.sum(np.maximum(0.0, gains) * np.maximum(0.0, qs - Q_MAX_BOOST)) * 0.05
        return np.concatenate([err, [ring_pen]])

    sol = least_squares(resid, np.clip(params, lb, ub), bounds=(lb, ub),
                        max_nfev=1500, xtol=1e-9, ftol=1e-9)

    # ---- collapse stacked bands, polish & quantize to DS18 resolution -------
    kept = _merge_close(unpack(sol.x), min_cut_db=min_cut_db,
                        max_boost_db=max_boost_db)
    kept = [x for x in kept if abs(x[1]) >= min_gain_db]
    kept.sort(key=lambda t: t[0])

    if quantize and kept:
        kept = _polish_and_quantize(freqs, target, kept, band, w_sqrt, fs,
                                    min_cut_db, max_boost_db, min_gain_db)
        kept.sort(key=lambda t: t[0])

    flat = []
    for f0, g, q in kept:
        flat += [np.log10(f0), g, np.log10(q)]
    flat = np.array(flat) if flat else np.array([])

    pred = bank_response(freqs, flat, fs) if len(flat) else np.zeros_like(freqs)
    err = (pred - target)[band]
    w = weights[band]
    info = {
        'rms_error': float(np.sqrt(np.sum(w * err ** 2))),
        'max_error': float(np.max(np.abs(err))) if err.size else float('nan'),
        'flat_params': flat,
        'predicted_db': pred,
        'requested': n_filters,
        'used': len(kept),
    }
    return kept, info


# ---------------------------------------------------------------- target curve

def target_tilt(freqs, anchor_hz=1000.0, db_per_octave=-0.5, level_db=0.0):
    """A simple downward house curve, the usual starting point."""
    freqs = np.asarray(freqs, float)
    return level_db + db_per_octave * np.log2(freqs / anchor_hz)


def car_target_curve(freqs, anchor_hz=1000.0, db_per_octave=-0.5,
                     sub_boost_db=6.0, sub_corner_hz=90.0, level_db=0.0):
    """Audiophile car house curve: combines a smooth Butterworth-style sub-bass
    shelf below `sub_corner_hz` with a linear dB/octave tilt above.
    """
    freqs = np.asarray(freqs, float)
    tilt = db_per_octave * np.log2(freqs / anchor_hz)
    shelf = sub_boost_db / np.sqrt(1.0 + (freqs / sub_corner_hz) ** 4)
    return level_db + tilt + shelf
