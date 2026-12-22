"""Mazās kopijas (proxy) un kadru pārbaude vienā piegājienā; kadru nolasīšana priekšskatījumam; krāsu salīdzināšana."""
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np
import riki

PW, PH, CHUNK = 960, 540, 1500            # mazās kopijas izmērs, kadri vienā gabalā
SW, SH, SFPS = 80, 45, 10                 # kratīšanās pārbaudei


def _dir(path, fps):
    d = riki.cache_dir() / riki.key(path, fps, "p1")
    d.mkdir(exist_ok=True)
    return d


def needed(proj, ranges=None):
    """Kuri gabali vajadzīgi posmiem: [(fails, gabala nr., garums)] - tikai tie, kas vēl nav gatavi."""
    out, seen = [], set()
    if ranges is None:
        ranges = [(proj.t(s["a"]), proj.t(s["b"])) for s in proj.sections]
    cd = CHUNK / proj.fps
    for c in proj.cams:
        for s in c.segs:
            if not s.ok or c.role == 3:
                continue
            d = _dir(s.path, proj.fps)
            for a, b in ranges:
                a, b = max(a - 3, s.start), min(b + 3, s.end)
                if b <= a:
                    continue
                for i in range(int(max(0, s.src(a)) / cd), int(s.src(b) / cd) + 1):
                    if (s.path, i) in seen or i * cd >= s.off + s.len - .05:
                        continue
                    seen.add((s.path, i))
                    if not (d / f"{i}.npz").exists():
                        out.append((s.path, i))
    return out


def _motion(g):
    """Kadru virkne (n, 45, 80) -> [dx, dy, asums, gaišums, atšķirība] katram kadram."""
    n = len(g)
    x = g.astype(np.int16)
    lap = 4 * x[:, 1:-1, 1:-1] - x[:, 1:-1, :-2] - x[:, 1:-1, 2:] - x[:, :-2, 1:-1] - x[:, 2:, 1:-1]
    out = np.zeros((n, 5), np.float32)
    out[:, 2] = (lap.astype(np.float32) ** 2).mean((1, 2))
    out[:, 3] = x.mean((1, 2))
    if n < 2:
        return out
    R, M = 4, 6
    cur, sad = x[1:, M:SH - M, M:SW - M], np.empty((n - 1, 9, 9), np.float32)
    for dy in range(-R, R + 1):
        for dx in range(-R, R + 1):
            sad[:, dy + R, dx + R] = np.abs(cur - x[:-1, M + dy:SH - M + dy, M + dx:SW - M + dx]).mean((1, 2))
    i = sad.reshape(n - 1, -1).argmin(1)
    by, bx, r = i // 9, i % 9, np.arange(n - 1)

    def sub(l, c, h):
        den = l - 2 * c + h
        return np.where(den > 1e-9, 0.5 * (l - h) / np.where(den > 1e-9, den, 1), 0)
    c = sad[r, by, bx]
    fx = bx - R + np.where((bx > 0) & (bx < 8), sub(sad[r, by, np.maximum(bx - 1, 0)], c, sad[r, by, np.minimum(bx + 1, 8)]), 0)
    fy = by - R + np.where((by > 0) & (by < 8), sub(sad[r, np.maximum(by - 1, 0), bx], c, sad[r, np.minimum(by + 1, 8), bx]), 0)
    out[1:, 0], out[1:, 1], out[1:, 4] = -fx, -fy, c
    return out


def _make(path, i, fps, stop):
    d = _dir(path, fps)
    dur = float(CHUNK / fps)
    tmp = d / f"{i}.tmp.mp4"
    fit = f"scale={PW}:{PH}:force_original_aspect_ratio=decrease:flags=fast_bilinear,pad={PW}:{PH}:-1:-1,setsar=1,format=yuv420p"
    fl = (f"[0:v:0]bwdif=deint=interlaced,{fit},split[p][s];[p]fps={fps}:start_time=0,trim=end_frame={CHUNK}[pv];"
          f"[s]fps={SFPS}:start_time=0,scale={SW}:{SH}:flags=area,format=gray[g]")

    def go(hw):
        return riki.run([*hw, "-ss", f"{float(i * CHUNK / fps):.6f}", "-t", f"{dur + .1:.6f}", "-i", path, "-filter_complex", fl,
                         "-map", "[pv]", "-an", "-c:v", "libx264", "-preset", "ultrafast", "-tune", "fastdecode", "-crf", "24", "-g", "12", "-bf", "0", tmp,
                         "-map", "[g]", "-t", f"{dur:.6f}", "-f", "rawvideo", "-"], stop)
    try:
        raw = go(["-hwaccel", "auto"])
    except RuntimeError:
        raw = go([])                      # videokarte nemācēja: procesors
    g = np.frombuffer(raw, np.uint8)
    g = g[:len(g) // (SW * SH) * SW * SH].reshape(-1, SH, SW)
    m = _motion(g) if len(g) else np.zeros((0, 5), np.float32)
    tmp.replace(d / f"{i}.mp4")
    np.savez(d / f"{i}.tmp.npz", m=m)
    (d / f"{i}.tmp.npz").replace(d / f"{i}.npz")


def prepare(proj, progress, stop, workers=None):
    """Iztaisa trūkstošos gabalus vairākos procesos reizē."""
    todo = needed(proj)
    if not todo:
        return 0
    n = workers or max(2, min(3, riki.CORES // 3))          # vājam datoram: ne vairāk par 3 reizē
    with ThreadPoolExecutor(n) as ex:
        fs = [ex.submit(_make, p, i, proj.fps, stop) for p, i in todo]
        try:
            for k, f in enumerate(as_completed(fs), 1):
                f.result()
                progress(k / len(todo), f"Sagatavoju video: {k}/{len(todo)} minūtes")
        except BaseException:
            stop.on or stop.cancel()
            for f in fs:
                f.cancel()
            raise
    return len(todo)


def features(proj, cam, S, E):
    """Kadru mērījumi kamerai posmā [S, E]: (laiki, mērījumi)."""
    T, F = [], []
    cd = float(CHUNK / proj.fps)
    for s in cam.segs:
        if not s.ok:
            continue
        a, b = max(S, s.start), min(E, s.end)
        if b - a < 1:
            continue
        d = _dir(s.path, proj.fps)
        for i in range(int(max(0, s.src(a)) / cd), int(s.src(b) / cd) + 1):
            f = d / f"{i}.npz"
            if not f.exists():
                continue
            with np.load(f) as z:
                m = z["m"]
            t = s.start + (i * cd + np.arange(len(m)) / SFPS - s.off) / (1 + s.k)
            ok = (t >= a) & (t <= b)
            T.append(t[ok])
            F.append(m[ok])
    if not T:
        return np.zeros(0), np.zeros((0, 5))
    T, F = np.concatenate(T), np.concatenate(F)
    o = np.argsort(T, kind="stable")
    return T[o], F[o]


class Reader:
    """Nolasa mazo kopiju kadrus (RGB). Secīga lasīšana ir ātra, lēciens - līdz 12 kadriem. Katram pavedienam savs."""
    def __init__(self, proj, keep=6, size=None):
        self.proj, self.keep, self.size = proj, keep, size
        self.open, self.cache = OrderedDict(), OrderedDict()

    def close(self):
        for c in self.open.values():
            c[0].close()
        self.open.clear()
        self.cache.clear()

    def frame(self, cam, t):
        """Kameras kadrs laika līnijas laikā t vai None."""
        s = cam.seg(t)
        return self.at(s, s.src(t)) if s else None

    def at(self, seg, src):
        n = max(0, int(src * float(self.proj.fps) + 0.5))
        k = (seg.path, n)
        if k in self.cache:
            self.cache.move_to_end(k)
            return self.cache[k]
        im = self._read(seg.path, *divmod(n, CHUNK))
        if im is not None:
            self.cache[k] = im
            while len(self.cache) > 12:
                self.cache.popitem(last=False)
        return im

    def _read(self, path, i, j):
        import av
        c = self.open.get((path, i))
        if c is None:
            f = _dir(path, self.proj.fps) / f"{i}.mp4"
            if not f.exists() or not f.with_suffix(".npz").exists():
                return None
            box = av.open(str(f))
            st = box.streams.video[0]
            c = self.open[(path, i)] = [box, st, None, -1, None]
            while len(self.open) > self.keep:
                self.open.popitem(last=False)[1][0].close()
        self.open.move_to_end((path, i))
        box, st = c[0], c[1]
        fps, tb = self.proj.fps, st.time_base
        if c[2] is None or j < c[3] or j > c[3] + 24:
            box.seek(int(j / fps / tb), stream=st)
            c[2], c[3] = box.decode(st), -1
        while c[3] < j:
            try:
                fr = next(c[2])
            except (StopIteration, av.error.EOFError):
                c[2] = None                                # faila beigas: rādām pēdējo kadru
                break
            c[3], c[4] = round(fr.pts * tb * fps), fr
        if c[4] is None:
            return None
        w, h = self.size or (c[4].width, c[4].height)
        return c[4].to_ndarray(format="rgb24", width=w, height=h)


# ---------------------------------------------------------------- krāsas (kā skriptā "Slavesana 6")
def _pct(h, q):
    return int(np.searchsorted(np.cumsum(h), q * h.sum()))


def curve(gain):
    """Kanāla līkne 0..255: reizinātājs, maigi pie baltā."""
    v = np.arange(256) * gain
    return np.clip(np.where(v > 235, 235 + 20 * (1 - np.exp(-(v - 235) / 20)), v), 0, 255)


def match_colors(proj, progress, stop):
    ref = proj.cams[0]
    rd = Reader(proj, size=(160, 90))
    ts = [t for s in proj.sections for t in np.arange(proj.t(s["a"]) + 2, proj.t(s["b"]) - 2, 3.0)]
    try:
        for ci, c in enumerate(proj.cams):
            c.gain = [1, 1, 1]
            if ci == 0 or c.role == 3 or not proj.set["color"]:
                continue
            stop.check()
            progress(ci / len(proj.cams), f"Salīdzinu krāsas: {c.name}")
            tl = [t for t in ts if c.seg(t - .2, t + .2) and ref.seg(t - .2, t + .2)]
            tl = [tl[i * len(tl) // 90] for i in range(90)] if len(tl) > 90 else tl
            h, n = np.zeros((2, 3, 256)), 0
            for t in tl:
                pair = rd.frame(c, t), rd.frame(ref, t)
                if pair[0] is None or pair[1] is None:
                    continue
                n += 1
                for a in (0, 1):
                    for k in range(3):
                        h[a, k] += np.bincount(pair[a][..., k].ravel(), minlength=256)
            if n < 5:
                continue
            for k in range(3):
                g = np.mean([(_pct(h[1, k], q) + 4) / (_pct(h[0, k], q) + 4) for q in (.90, .94, .98)])
                c.gain[k] = round(float(1 + proj.set["color_amt"] * (np.clip(g, .8, 1.25) - 1)), 4)
    finally:
        rd.close()


def subject_center(proj, rd, cam, a, b):
    """Kur kadrā ir cilvēki (0..1): apgaismotas vietas un kustība; 9:16 apgriešanai."""
    ts = np.arange(a + .1, b - .05, max(.4, (b - a) / 8))
    fr = [f for f in (rd.frame(cam, t) for t in ts) if f is not None]
    if not fr:
        return 0.5
    L = np.stack(fr).astype(np.float32) @ np.array([.3, .59, .11], np.float32)
    W, H = L.shape[2], L.shape[1]
    med, top = np.median(L, (1, 2))[:, None, None], np.quantile(L, .97, (1, 2))[:, None, None]
    col = np.where((L > med + 12) & (L < top), (L - med) / 255, 0).sum((0, 1)) * .6
    if len(L) > 1:
        col += np.abs(np.diff(L, axis=0)).sum((0, 1)) / 255 * 1.5
    cw = max(4, round(H * 9 / 16))
    s = np.convolve(col, np.ones(cw), "valid")
    x = np.arange(len(s))
    s *= 1 - .15 * np.abs((x + cw / 2) / W - .5)
    return float((int(s.argmax()) + cw / 2) / W)
