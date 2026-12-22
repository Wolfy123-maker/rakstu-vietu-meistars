"""Skaņa: nolasīšana, kameru sinhronizācija (GCC-PHAT), dziesmu atrašana, ritma analīze.
Algoritmi pārcelti no VEGAS skriptiem "Slavesana 1", "Slavesana 3" un "Koncerts"."""
import math
import numpy as np
import riki

SR = 8000


def read8k(path, stop=None):
    """Mono 8 kHz skaņa visam failam (kešota). 0. paraugs = faila 0. sekunde."""
    f = riki.cache_dir() / f"{riki.key(path, 's8')}.npy"
    if f.exists():
        return np.load(f)
    raw = riki.run(["-vn", "-i", path, "-map", "0:a:0", "-af", "aresample=8000:async=1:first_pts=0", "-ac", "1", "-f", "s16le", "-"], stop)
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    tmp = f.with_suffix(".tmp.npy")
    np.save(tmp, a)
    tmp.replace(f)
    return a


# ---------------------------------------------------------------- sinhronizācija
def _norm(x):
    x = x.astype(np.float64) - x.mean()
    s = x.std()
    return x / (s if s > 0 else 1)


def _decimate(x, d):
    n = len(x) // d
    return x[:n * d].reshape(n, d).mean(1)


def _gcc(ref, sig, maxlag, topk, sep):
    """[(lag, stiprums)]; lag > 0: sig ir vēlāk."""
    n = 1 << math.ceil(math.log2(len(ref) + len(sig)))
    X = np.fft.rfft(_norm(sig), n) * np.conj(np.fft.rfft(_norm(ref), n))
    X /= np.abs(X) + 1e-9
    cc = np.fft.irfft(X, n)
    lo, hi = -(len(ref) - 1), len(sig) - 1
    if maxlag >= 0:
        lo, hi = max(lo, -maxlag), min(hi, maxlag)
    v = np.concatenate([cc[lo:], cc[:hi + 1]]) if lo < 0 else cc[:hi + 1].copy()
    m = np.abs(v).mean() + 1e-12
    out = []
    for _ in range(topk):
        i = int(v.argmax())
        if not np.isfinite(v[i]):
            break
        out.append((lo + i, v[i] / m))
        v[max(0, i - sep):i + sep + 1] = -np.inf
    return out


def _verify(ref, sig, b0):
    lo = max(0, -b0) + 0.5
    hi = min(len(ref) / SR, len(sig) / SR - b0) - 0.5
    if hi - lo < 3:
        return 0, 0, 0, b0, []
    W = min(15.0, hi - lo)
    nw = min(24, max(1, int((hi - lo) / 30) + 1))
    total, offs, st = 0, [], []
    for w in range(nw):
        s = lo if nw == 1 else lo + (hi - lo - W) * w / (nw - 1)
        a0, a1 = int(s * SR), int((s + W) * SR)
        c0, c1 = int((s + b0 - 0.3) * SR), int((s + W + b0 + 0.3) * SR)
        if c0 < 0 or c1 > len(sig) or a1 > len(ref):
            continue
        total += 1
        r = _gcc(ref[a0:a1], sig[c0:c1], int(0.35 * SR) + int(0.3 * SR), 1, 1)
        if not r:
            continue
        off = (c0 - a0 + r[0][0]) / SR
        if r[0][1] > 6 and abs(off - b0) < 0.3:
            offs.append((s + W / 2, off))
            st.append(r[0][1])
    if not offs:
        return 0, total, 0, b0, []
    return len(offs), total, float(np.mean(st)), float(np.median([o for _, o in offs])), offs


def align(ref, sig):
    """sig laiks = ref laiks * (1 + k) + b. Atgriež (b, k, sakrīt, pārbaudes) vai None, ja nav droši."""
    if len(ref) < SR * 3 or len(sig) < SR * 3:
        return None
    dec = 16 if len(ref) / SR > 1800 else 8
    best = None
    for lag, val in _gcc(_decimate(ref, dec), _decimate(sig, dec), -1, 5, int(0.5 * SR / dec)):
        ag, tot, strength, b, offs = _verify(ref, sig, lag * dec / SR)
        if ag < 1:
            continue
        k = round(ag / tot, 1) * 1e6 + strength * 0.5 + val
        if best is None or k > best[0]:
            best = (k, b, ag, tot, offs)
    if best is None:
        return None
    _, b, ag, tot, offs = best
    if ag / max(1, tot) < 0.5 or (tot >= 3 and ag < 2):
        return None
    # garam ierakstam pulksteņi aizpeld: taisne caur nobīdēm (Teila-Sena), ja pietiek pārbaudes vietu
    k = 0.0
    if len(offs) >= 6 and offs[-1][0] - offs[0][0] > 300:
        t, o = np.array(offs).T
        i, j = np.triu_indices(len(t), 1)
        far = t[j] - t[i] > 120
        s = float(np.median((o[j] - o[i])[far] / (t[j] - t[i])[far]))
        if abs(s) < 3e-4 and np.median(np.abs(o - np.median(o - s * t) - s * t)) < 0.01:
            k, b = s, float(np.median(o - s * t))
    return b, k, ag, tot


# ---------------------------------------------------------------- dziesmas
def _medfilt(x, k):
    p = np.pad(x, k, constant_values=np.nan)
    return np.nanmedian(np.lib.stride_tricks.sliding_window_view(p, 2 * k + 1), axis=1)


def find_songs(a, cov, pieces):
    """a: galvenās kameras skaņa uz laika līnijas; cov: kurās sekundēs tā ir; pieces: citu kameru īsie gabali.
    Atgriež [(sākums, beigas)] sekundēs."""
    hop = SR // 20
    n = (len(a) // hop - 1) // 20
    if n < 30:
        return []
    c = np.concatenate([[0], np.cumsum(a.astype(np.float64) ** 2)])
    o = np.arange(n * 20) * hop
    db = 10 * np.log10((c[np.minimum(o + 2 * hop, len(a))] - c[o]) / (2 * hop) + 1e-12)
    B = db.reshape(n, 20)
    loc = np.array([np.sort(db[max(0, i - 15) * 20:(i + 15) * 20])[int(.9 * (len(db[max(0, i - 15) * 20:(i + 15) * 20]) - 1))] for i in range(n)])
    pause, var, loud = (B < loc[:, None] - 14).mean(1), B.std(1), B.mean(1)
    cv = np.zeros(n, bool)
    cv[:min(n, len(cov))] = cov[:n]
    has = cv & (loud > -70)
    if has.sum() < 30:
        return []
    p20 = np.sort(loc[has])[int(.2 * (has.sum() - 1))]
    m = (0.35 * (1 - np.clip(pause / .25, 0, 1)) + 0.65 * (1 - np.clip((var - 2.2) / 2.5, 0, 1))) * (0.7 + 0.3 * (loc > p20 + 6))
    m = _medfilt(m, 9)
    m[~has] = 0
    cover = np.zeros(n)
    for p0, p1 in pieces:
        cover[max(0, int(p0)):max(0, int(p1))] += 1
    score = np.where(cover > 0, 0.6 * m + 0.4 * np.clip(cover / 2, 0, 1) + 0.1, m * (0.85 if len(pieces) else 1.0))
    score[~has] = 0
    e = np.flatnonzero(np.diff(np.concatenate([[0], (score > .5).astype(int), [0]])))
    segs = []
    for x, y in zip(e[::2], e[1::2]):
        if segs and x - segs[-1][1] <= 10:
            segs[-1][1] = int(y)
        else:
            segs.append([int(x), int(y)])
    # vairākas kameras sāk/beidz vienā vietā: tur ir dziesmu robeža
    events = sorted(v for p in pieces for v in p)
    out = []
    for s0, s1 in segs:
        ev, prev, i = [x for x in events if s0 + 30 < x < s1 - 30], s0, 0
        while i < len(ev):
            g = [ev[i]]
            while i + 1 < len(ev) and ev[i + 1] - g[0] < 20:
                i += 1
                g.append(ev[i])
            if len(g) >= 2:
                c0, c1 = max(s0 + 1, int(g[0]) - 8), min(s1 - 1, int(g[-1]) + 8)
                if c1 > c0:
                    cut = min(range(c0, c1), key=lambda j: loud[max(0, j - 1):j + 2].mean())
                    out.append((prev, cut))
                    prev = cut
            i += 1
        out.append((prev, s1))
    res = []
    for x, y in out:
        if y - x < 60:
            continue
        for _ in range(20):
            if x < y - 60 and m[x] < .5:
                x += 1
        for _ in range(20):
            if y - 1 > x + 60 and m[y - 1] < .5:
                y -= 1
        res.append((float(x), float(y)))
    return res


# ---------------------------------------------------------------- mūzika
class Music:
    """Temps, sitieni, akcenti un enerģija pa sekundēm. Laiki: laika līnijas sekundes (S = dziesmas sākums)."""
    def __init__(self, a, S):
        self.S = S
        hop, win = SR // 100, 512
        if len(a) < SR * 3:
            a = np.pad(a, (0, SR * 3 - len(a)))
        nf = (len(a) - win) // hop
        w = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(win) / win)
        fr = np.lib.stride_tricks.sliding_window_view(a, win)[::hop][:nf]
        env, last = np.zeros(nf), np.zeros((1, win // 2 - 1))
        for i in range(0, nf, 4096):
            mag = np.log(1 + 100 * np.abs(np.fft.rfft(fr[i:i + 4096] * w))[:, 1:win // 2])
            env[i:i + 4096] = np.maximum(0, np.diff(mag, axis=0, prepend=last)).sum(1)
            last = mag[-1:]
        c = np.concatenate([[0], np.cumsum(env)])
        ix = np.arange(nf)
        lo, hi = np.maximum(0, ix - 50), np.minimum(nf, ix + 50)
        e = np.maximum(0, env - (c[hi] - c[lo]) / (hi - lo))
        lags = np.arange(33, min(121, nf // 2))
        sc = [np.dot(e[:-l], e[l:]) * math.exp(-0.5 * (math.log(6000 / l / 110) / 0.9) ** 2) for l in lags]
        lag = int(lags[int(np.argmax(sc))])
        self.bpm = 6000 / lag
        self.slow = self.bpm < 85
        mx = np.pad(e, 15)
        mx = np.lib.stride_tricks.sliding_window_view(mx, 31).max(1)
        peak = (e >= mx) & (ix >= 15) & (ix < nf - 15)
        mu, sd = e.mean(), e.std()

        def pick(level, gap):
            r, prev = [], -10 ** 6
            for i in np.flatnonzero(peak & (e >= mu + level * sd) & (e > 0)):
                if i - prev >= gap:
                    r.append(S + i / 100)
                    prev = i
            return r
        self.beats, self.accents = pick(1, 20), pick(2.5, 80)
        if len(self.beats) < 10:              # ļoti mierīga dziesma: vienmērīgs režģis pēc tempa
            ph = int(np.argmax([e[p::lag].sum() for p in range(lag)]))
            self.beats = sorted(self.beats + [S + i / 100 for i in range(ph, nf, lag)])
        self.beats, self.accents = np.array(self.beats), np.array(self.accents)
        ns = max(1, len(a) // SR)
        rms = np.sqrt((a[:ns * SR].reshape(ns, SR).astype(np.float64) ** 2).mean(1))
        s = np.sort(rms)
        l, h = s[int(.1 * (ns - 1))], s[int(.95 * (ns - 1))]
        self.energy = np.clip((rms - l) / (h - l + 1e-9), 0, 1)
        self.loud = 20 * np.log10(rms + 1e-5)

    def en(self, t):
        return float(self.energy[min(len(self.energy) - 1, max(0, int(t - self.S)))])

    def is_accent(self, t, tol):
        return bool(len(self.accents) and np.abs(self.accents - t).min() <= tol)

    def accent_near(self, target, tol, lo, hi):
        a = self.accents[(self.accents >= lo) & (self.accents <= hi)]
        if len(a):
            i = int(np.abs(a - target).argmin())
            if abs(a[i] - target) <= tol:
                return float(a[i])
        return None
