"""Automātiskā montāža: kadru kvalitāte, montāžas plāns, efekti, Reels brīži (no skriptiem 3, 5 un "Koncerts")."""
import math, random
from pathlib import Path
import numpy as np
import modelis as M
import skana, video
from modelis import SOLO, MUS, HALL, OFF

WIN = 0.5


# ---------------------------------------------------------------- sinhronizācija un dziesmas
def sig(s):
    """Faili ar dažādu mapi, izmēru vai kadru skaitu nav no vienas kameras."""
    p = Path(s.path)
    return str(p.parent).lower(), s.w, s.h, tuple(s.fps or ()), p.suffix.lower()


def split_cams(proj, anchor=None):
    """Ja vienā kamerā ir faili, kas filmēti vienlaikus, tās ir dažādas kameras: katra dabū savu vietu."""
    for ci, c in enumerate(list(proj.cams)):
        lanes = []
        for s in sorted([s for s in c.segs if s.ok], key=lambda s: s.start):
            free = [l for l in lanes if all(min(s.end, x.end) - max(s.start, x.start) < 1 for x in l)]
            l = next((l for l in free if sig(l[-1]) == sig(s)), free[0] if free else None)
            if l is None:
                lanes.append([s])
            else:
                l.append(s)
        if len(lanes) < 2:
            continue
        keep = next((l for l in lanes if any(s is anchor for s in l)), None) if ci == 0 else None
        keep = keep or max(lanes, key=lambda l: sum(s.len for s in l))
        f0 = Path(c.segs[0].path)
        moved = [s for l in lanes if l is not keep for s in l]
        c.segs = [s for s in c.segs if all(s is not m for m in moved)]
        if c.name in (f0.parent.name, f0.stem) or any(c.name == Path(m.path).stem for m in moved):
            c.name = Path(keep[0].path).stem
        for l in lanes:
            if l is not keep:
                n = Path(l[0].path).stem
                proj.cams.append(M.Cam(n, M.guess_role(n, len(proj.cams)), l))


def sync(proj, progress, stop):
    """Saliek visus failus uz laika līnijas pēc skaņas. Atgriež pārskatu."""
    items = [(ci, s) for ci, c in enumerate(proj.cams) for s in c.segs]
    if not items or not proj.cams[0].segs:
        raise RuntimeError("Vispirms pievieno 1. kameru.")
    from concurrent.futures import ThreadPoolExecutor
    done = [0]

    def rd(s):
        if not s.audio:
            return None
        a = skana.read8k(s.path, stop)
        done[0] += 1
        progress(.6 * done[0] / (len(items) + len(proj.desk)), f"Lasu skaņu: {done[0]}/{len(items) + len(proj.desk)}")
        return a
    with ThreadPoolExecutor(4) as ex:
        A = dict(zip([id(s) for s in [x for _, x in items] + proj.desk], ex.map(rd, [x for _, x in items] + proj.desk)))
    main = [s for s in proj.cams[0].segs if A[id(s)] is not None]
    if not main:
        raise RuntimeError("1. kamerai nav skaņas. Par 1. kameru izvēlies to, kas filmē visu laiku un kurai ir skaņa.")
    for _, s in items:
        s.ok, s.note, s.k, s.off = False, "", 0.0, 0.0
    anchor = max(main, key=lambda s: s.len)
    anchor.start, anchor.ok, anchor.note = 0.0, True, "galvenā"
    placed = [anchor]
    left = sorted([s for _, s in items if s is not anchor and A[id(s)] is not None], key=lambda s: -s.len)
    own = {}

    def grow():
        """Salīdzina arī vienas kameras failus savā starpā: ja tie skan vienlaikus, tās ir dažādas kameras (split_cams)."""
        moved = True
        while left and moved:
            moved = False
            for s in list(left):
                for p in sorted(placed, key=lambda p: (own[id(p)] != 0, -p.len)):
                    stop.check()
                    r = skana.align(A[id(p)], A[id(s)])
                    if r:
                        b, k, ag, tot = r                     # s laiks = p laiks * (1+k) + b
                        s.start = p.start + (-b / (1 + k) - p.off) / (1 + p.k)
                        s.k, s.ok = (1 + k) * (1 + p.k) - 1, True
                        s.note = f"sakrīt {ag} no {tot}"
                        placed.append(s)
                        left.remove(s)
                        moved = True
                        progress(.6 + .3 * len(placed) / len(items), f"Sinhronizēju: {len(placed)}/{len(items)}")
                        break

    def regroup():
        split_cams(proj, anchor)
        own.clear()
        own.update({id(s): ci for ci, c in enumerate(proj.cams) for s in c.segs})
    regroup()
    grow()
    regroup()
    # 1. kameras turpinājuma faili, kam nav ar ko salīdzināt: tieši aiz iepriekšējā (kamera failus dala bez pārtraukuma)
    again = True
    while again:
        again = False
        same = {id(s): i for i, s in enumerate(sorted(proj.cams[0].segs, key=lambda s: s.path.lower()))}
        for s in [s for s in left if own[id(s)] == 0]:
            for p in [p for p in placed if own[id(p)] == 0 and sig(p) == sig(s)]:
                d = same[id(s)] - same[id(p)]
                if abs(d) == 1:
                    s.start, s.k = (p.end if d == 1 else p.start - s.len), 0.0
                    s.ok, s.note = True, "pielikts aiz iepriekšējā faila (pārbaudi)"
                    placed.append(s)
                    left.remove(s)
                    again = True
                    break
            if again:
                grow()
                regroup()
                break
    items = [(ci, s) for ci, c in enumerate(proj.cams) for s in c.segs]
    for _, s in items:
        if not s.ok:
            s.note = "nav skaņas" if A[id(s)] is None else "neatradu kopīgu skaņu"
    base = min(s.start for s in placed)
    for s in placed:
        s.start -= base
    proj.length = max(s.end for s in placed)
    sync_desk(proj, progress, stop)


def main_audio(proj):
    """1. kameras skaņa 8 kHz uz laika līnijas un kurās sekundēs tā ir."""
    buf, cov = np.zeros(int(proj.length * skana.SR) + skana.SR, np.float32), np.zeros(int(proj.length) + 1, bool)
    for s in proj.cams[0].segs:
        if s.ok and s.audio:
            a = skana.read8k(s.path)
            i = int(round(s.start * skana.SR))
            a = a[:max(0, len(buf) - i)]
            buf[i:i + len(a)] = a
            cov[math.ceil(s.start):int(s.end)] = True
    return buf, cov


def sync_desk(proj, progress, stop):
    """Pults skaņas faili pret 1. kameras skaņu."""
    if not proj.desk:
        return
    ref, _ = main_audio(proj)
    for i, s in enumerate(proj.desk):
        progress(.9 + .1 * i / len(proj.desk), "Sinhronizēju pults skaņu")
        stop.check()
        r = skana.align(ref, skana.read8k(s.path, stop))
        s.ok, s.off = bool(r), 0.0
        s.note = f"sakrīt {r[2]} no {r[3]}" if r else "neatradu kopīgu skaņu ar 1. kameru"
        if r:
            s.k, s.start = r[1], -r[0] / (1 + r[1])


def section(proj, name, kind, a, b, style=0):
    return dict(name=name, kind=kind, style=style if kind == "song" else 4, a=proj.f(a), b=proj.f(b), shots=[], seed=1, info="")


def find_sections(proj):
    a, cov = main_audio(proj)
    pieces = [(s.start, s.end) for c in proj.cams[1:] for s in c.segs if s.ok and s.len < 900]
    songs = skana.find_songs(a, cov, pieces)
    proj.sections = [section(proj, f"Dziesma {i}", "song", *s) for i, s in enumerate(songs, 1)]
    proj.reels = []
    return len(songs)


def fill_speech(proj):
    """Koncerts: vietas starp dziesmām kļūst par "runa" posmiem, lai viss ir viens garš video."""
    songs = sorted([s for s in proj.sections if s["kind"] == "song"], key=lambda s: s["a"])
    old = {(s["a"], s["b"]): s for s in proj.sections if s["kind"] != "song"}
    seg = [s for s in proj.cams[0].segs if s.ok]
    lo, hi, gap = proj.f(min(s.start for s in seg)), proj.f(max(s.end for s in seg)) - 1, proj.f(4)
    out, cur = [], lo
    for s in songs + [None]:
        a = hi if s is None else s["a"]
        if a - cur >= gap:
            out.append(old.get((cur, a)) or section(proj, "Starp dziesmām", "talk", proj.t(cur), proj.t(a)))
        elif a > cur and out:
            out[-1]["b"] = a
            out[-1]["shots"] = []
        elif a > cur and s:
            s["a"], s["shots"] = cur, []
        if s:
            out.append(s)
            cur = s["b"]
    lost = [r for s in old.values() if not any(s is x for x in out) for r in M.skips(s)]     # izgriezumi paliek, arī ja runas posms izveidots no jauna
    for s in out:
        if lost or M.skips(s):
            M.set_skip(s, M.skips(s) + lost)
    proj.sections = out


# ---------------------------------------------------------------- kadru kvalitāte
class Quality:
    """Pa 0,5 s logiem: -1 nav, 0 labs, 1 nedaudz kustīgs, 2 kratīgs / neass / tumšs."""
    def __init__(self, S, E, t, f):
        self.S, n = S, max(1, math.ceil((E - S) / WIN))
        self.st, self.sc, self.m = np.full(n, -1), np.zeros(n), np.full((n, 5), np.nan)
        self.bmed = 1
        if len(t) < 5:
            return
        pos = np.zeros((len(t), 2))
        br = np.flatnonzero(np.diff(t, prepend=t[0]) > .5)
        for x in np.split(np.arange(len(t)), br):
            pos[x] = np.cumsum(f[x, :2], 0)
        c = np.concatenate([np.zeros((1, 2)), np.cumsum(pos, 0)])
        i = np.arange(len(t))
        a, b = np.maximum(0, i - 5), np.minimum(len(t), i + 6)
        sm = (c[b] - c[a]) / (b - a)[:, None]
        jit = np.hypot(*(pos - sm).T)
        pan = np.hypot(*np.diff(sm, axis=0, prepend=sm[:1]).T) * 10
        sharp = f[:, 2] / (np.median(f[:, 2]) + 1e-9)
        self.bmed = float(np.median(f[:, 3]))
        w = ((t - S) / WIN).astype(int)
        for k in range(n):
            x = w == k
            if x.sum() >= 3:
                j = np.sort(jit[x])
                self.m[k] = j[int(.9 * (len(j) - 1))], pan[x].max(), np.median(sharp[x]), f[x, 3].mean(), f[x, 4].max()

    def ok(self, t0, t1, yellow=False):
        a, b = math.floor((t0 - self.S) / WIN + 1e-6), math.ceil((t1 - self.S) / WIN - 1e-6)
        if a < 0 or b > len(self.st) or b <= a:
            return False
        s = self.st[a:b]
        return bool((s >= 0).all() and (s <= (1 if yellow else 0)).all())

    def qual(self, t0, t1):
        a, b = max(0, math.floor((t0 - self.S) / WIN)), min(len(self.st), math.ceil((t1 - self.S) / WIN))
        return float(self.sc[a:b].mean()) if b > a else 0.0

    def run(self, t0, yellow, mx):
        t = t0
        while t - t0 < mx and self.ok(t, t + WIN, yellow):
            t += WIN
        return t - t0

    def text(self):
        n = (self.st >= 0).sum()
        return f"{100 * (self.st == 0).sum() // n}% labi, {100 * (self.st == 2).sum() // n}% kratīgi" if n else "nav kadru"


def classify(qs, strict):
    f = max(.35, 1.7 - 1.4 * strict)
    med = lambda x, d: float(np.median(x)) if len(x) else d
    al = np.concatenate([q.m[~np.isnan(q.m[:, 0])] for q in qs]) if qs else np.zeros((0, 5))
    gj, gp = med(al[:, 0], .1), med(al[:, 1], 2)
    for q in qs:
        v = ~np.isnan(q.m[:, 0])
        J, P, Sh, B, D = q.m.T
        nj, np_ = max(gj, med(J[v], 0)), max(gp, med(P[v], 0))
        jy, jr, py, pr = max(.14, 1.7 * nj) * f, max(.28, 2.6 * nj) * f, max(5.5, 2 * np_) * f, max(11, 3.2 * np_) * f
        sy, sr = min(.9, .62 / math.sqrt(f)), min(.8, .42 / math.sqrt(f))
        with np.errstate(invalid="ignore"):
            red = (J > jr) | (P > pr) | (Sh < sr) | (B < max(6, .4 * q.bmed)) | (D > 40)
            yel = (J > jy) | (P > py) | (Sh < sy)
            sc = 1 - np.minimum(.5, J / (jr * 2)) - np.minimum(.3, P / (pr * 3)) - np.minimum(.3, np.maximum(0, 1 - Sh) * .6)
        q.sc = np.where(v, np.maximum(0, sc), 0)
        near = red & v
        near = near | np.roll(near, 1) & (np.arange(len(v)) > 0) | np.roll(near, -1) & (np.arange(len(v)) < len(v) - 1)
        q.st = np.where(~v, -1, np.where(near, 2, np.where(yel, 1, 0)))


# ---------------------------------------------------------------- sejas ("gudrā kadrēšana")
class Faces:
    """Sejas vienai kamerai posmā, ap 2 paraugiem sekundē: F[n, 3, (x, y, augstums, drošība)], lielākā pirmā."""
    BIG = .035                                             # seja ir skaidri redzama, ja tā ir vismaz 3,5% no kadra augstuma

    def __init__(self, T, F):
        self.T, self.F = T, F
        self.on = F[:, 0, 2] >= self.BIG
        self.rate = float(self.on.mean()) if len(T) else 0.0      # cik bieži šī kamera vispār redz seju

    def _ix(self, t0, t1):
        return slice(*np.searchsorted(self.T, (t0, t1)))

    def score(self, t0, t1):
        """(cik lielā laika daļā redzama seja, tās vidējais lielums) vai None, ja šajā vietā nav mērījumu."""
        x = self._ix(t0, t1)
        on = self.on[x]
        if not len(on):
            return None
        return float(on.mean()), float(self.F[x, 0, 2][on].mean()) if on.any() else 0.0

    def main(self, t0, t1):
        """Galvenās sejas vieta (x, y, augstums) vai None, ja seja nav redzama vismaz pusi laika vai pārvietojas pa visu kadru."""
        x = self._ix(t0, t1)
        F = self.F[x][self.on[x]]
        if len(F) < max(2, .5 * (x.stop - x.start)):
            return None
        mx = np.median(F[:, 0, 0])                          # ja ir vairāki cilvēki: visu laiku viens un tas pats
        P = F[np.arange(len(F)), np.where(F[:, :, 2] >= self.BIG, np.abs(F[:, :, 0] - mx), 9).argmin(1)]
        c = np.median(P[:, :3], 0)
        if np.quantile(np.abs(P[:, 0] - c[0]), .8) > .12 or np.quantile(np.abs(P[:, 1] - c[1]), .8) > .12:
            return None
        return float(c[0]), float(c[1]), float(c[2])


class People:
    """Cilvēki vienai kamerai posmā (paraugs ap reizi 2 sekundēs): cik to ir, vai redzami no priekšpuses vai no aizmugures.
    N[n, (cilvēku skaits, seju skaits)], P[n, 4, (x, y, platums, augstums, skats, drošība)] - sk. video.analyzer."""
    def __init__(self, T, N, P):
        self.T = T
        ar, view, conf = P[:, :, 2] * P[:, :, 3], P[:, :, 4].astype(int), P[:, :, 5]
        bk = (ar * conf * (view == video.BACK)).sum(1)
        al = (ar * (view != video.UNK)).sum(1)
        self.seen = al > 0                                  # ir vismaz viens pietiekami liels cilvēks, par kuru var spriest
        self.sh = np.where(self.seen, bk / np.where(self.seen, al, 1), 0)      # cik liela daļa no redzamajiem (pēc laukuma) ir ar muguru
        self.none = (N[:, 0] == 0) & (N[:, 1] == 0)         # ne cilvēku, ne seju
        many = (N[:, 0] >= 5) & (P[:, :, 3].max(1) < .45)
        n = int(self.seen.sum())
        self.back = float(self.sh[self.seen].mean()) if n else 0.0
        self.behind = bool(n >= max(4, .15 * len(T)) and self.back >= .6)      # kamera, kas cilvēkus pārsvarā rāda no aizmugures
        self.empty = float(self.none.mean()) if len(T) else 0.0
        self.wide = bool(len(T) and many.mean() >= .5)

    def _ix(self, t0, t1):
        return slice(*np.searchsorted(self.T, (t0 - 1, t1 + 1)))

    def backs(self, t0, t1):
        """Cik lielā mērā šajā vietā redzamie cilvēki ir ar muguru (0..1); None, ja šeit nav mērījumu."""
        x = self._ix(t0, t1)
        if x.stop <= x.start:
            return None
        return float(self.sh[x][self.seen[x]].mean()) if self.seen[x].any() else 0.0

    def gone(self, t0, t1):
        """Cik lielā daļā šīs vietas kadrā nav neviena cilvēka; None, ja nav mērījumu."""
        x = self._ix(t0, t1)
        return float(self.none[x].mean()) if x.stop > x.start else None

    def text(self):
        return ", ".join(x for x in ("galvenokārt rāda cilvēkus no aizmugures" if self.behind else
                                     f"ap {100 * self.back:.0f}% cilvēku redzami no aizmugures" if self.back >= .2 else "",
                                     "plašs kadrs ar daudz cilvēkiem" if self.wide else "",
                                     f"{100 * self.empty:.0f}% laika kadrā nav cilvēku" if self.empty >= .3 else "") if x)


def focus(proj, cam, a, b):
    """Galvenās sejas vieta kamerā kadros [a, b) vai None (arī tad, ja sejas nav meklētas)."""
    T, F = video.faces(proj, cam, proj.t(a), proj.t(b))
    return Faces(T, F).main(proj.t(a), proj.t(b)) if len(T) else None


def aim(proj, s):
    """Ieraksta kadrā sejas vietu (px, py) un 9:16 centru tā pašreizējai kamerai; ja sejas nav, notīra."""
    cam = proj.cams[s["cam"]]
    f = focus(proj, cam, s["a"], s["b"]) if cam.role != HALL and proj.set.get("smart", True) else None
    s["px"], s["py"] = (round(f[0], 3), round(f[1], 3)) if f else (None, None)
    if f:
        s["cx"] = round(f[0], 3)
    return f


# ---------------------------------------------------------------- montāžas plāns
def _snap(beats, target, lo):
    b = beats[beats >= lo]
    if len(b):
        i = int(np.abs(b - target).argmin())
        if abs(b[i] - target) < .6:
            return float(b[i])
    return target


def _snap_down(beats, target, lo):
    b = beats[(beats >= lo) & (beats <= target)]
    return float(b[-1]) if len(b) else target


BACKS = ((0, 0, 0), (8, 40, .08), (3, 12, 1))               # "kadri no aizmugures" reti / normāli: kamera no aizmugures ne biežāk kā reizi tik kadros
#                                                            un tik sekundēs, un ne vairāk par šo daļu no laika
BACKS1 = (3, 20, .15)                                       # "reti", ja no priekšpuses filmē tikai viena kamera: citādi tā stāvētu minūti bez maiņas


def plan(S, E, mus, cams, qual, mode, st, rng, faces=None, people=None):
    """cams: [(nr, Cam)]; mode: 1 ātrā, 2 lēnā, 3 deja, 4 runa; faces: {nr: Faces} kamerām, kam sejas ir meklētas;
    people: {nr: People} kamerām, kam ir meklēti cilvēki (bez tiem viss notiek kā bez šīs ziņas).
    Atgriež [dict t0, t1, cam, d, tr, warn] sekundēs."""
    long_form = st["mode"] == "koncerts"
    slow = mode in (2, 4)
    tf = 1.6 ** (1 - 2 * st.get("tempo", .5))              # griezumu temps: 0 mierīgāk (kadri 1,6x garāki) ... 1 ātrāk (1,6x īsāki)
    mn, mx = (x * tf for x in {1: (2.5, 5.5), 2: (3.5, 8.0), 3: (3.0, 6.0), 4: (6.0, 12.0)}[mode])
    pd = {1: .4, 2: .62, 3: .4, 4: .5}[mode] if st["dissolves"] else 0
    target = {3: (.30, .15, .55), 4: (.55, .05, .40)}.get(mode, (.47, .38, .15))
    fw = lambda r: [(.45, 1, 2)[c.freq] for _, c in cams if c.role == r]       # "cik bieži rādīt": lomas daļa pēc tās kameru vēlmēm
    target = [x * (sum(fw(r)) / len(fw(r)) if fw(r) else 1) for r, x in enumerate(target)]
    target = [x / sum(target) for x in target]
    used, last, shots = [0.0] * 3, {}, []
    tlast, tcam = {}, {}                                     # kad kamera pēdējo reizi beidzās; cik ilgi kopā rādīta
    lastb, ext = {}, 0                                       # tas pats, kas last, tikai skaitot arī kadra pagarinājumus (ext): sk. barred
    ppl = people or {}
    bm = max(0, min(2, int(st.get("backs", 1))))             # kadri no aizmugures: 0 nerādīt, 1 reti, 2 normāli
    behind = {ci for ci, _ in cams if ci in ppl and ppl[ci].behind}
    if len(behind) == len(cams):                             # visas kameras ir no aizmugures: nav no kā izvēlēties
        behind = set()

    def barred(ci, t):
        """Kamera no aizmugures šobrīd nav atļauta: "nerādīt" - nekad; citādi tikko jau bija vai tās jau ir par daudz."""
        if ci not in behind:
            return False
        n, sec, cap = BACKS1 if bm == 1 and len(cams) - len(behind) < 2 else BACKS[bm]
        return bm == 0 or k + ext - lastb.get(ci, -99) < n or t - tlast.get(ci, -1e9) < sec or tcam.get(ci, 0) + 3 > cap * max(60, t - S + 20)
    beats = np.zeros(0) if mode == 4 else mus.beats
    t, prev, k, flash_t, nflash = S, None, 0, -1e9, 0
    C = dict(cams)

    def add(t0, t1, ci, warn=False):
        shots.append(dict(t0=t0, t1=t1, cam=ci, d=0.0, tr="cut", warn=warn))

    while t < E - .2:
        ln = mn + rng.random() * (mx - mn)
        if mode == 1 and mus.en(t) < .35:
            ln = min(mx * 1.2, ln * 1.25)
        elif mode in (1, 3) and mus.en(t) > .75:           # piedziedājumā un kāpumā griezumi biežāki
            ln = max(mn, ln * .85)
        end = _snap(beats, t + ln, t + mn * .8)
        if mode != 4:
            end = mus.accent_near(t + ln, 1.2, t + mn * .8, t + mx * 1.15) or end
        if E - end < mn:
            end = E
        best, bs, bend = None, -1e9, end
        rise = mode != 4 and mus.en(t + 1.5) - mus.en(t - 1.5) > .25
        bar = {ci for ci, _ in cams if barred(ci, t)}
        # citas kameras šobrīd nefilmē vai ir kratīgas: tad kameru no aizmugures drīkst (arī ar "nerādīt": mierīgs kadrs no aizmugures ir labāks par kratīgu)
        if not any(c.seg(t, min(E, t + 2)) and qual[ci].ok(t, min(E, t + 1.5), True) for ci, c in cams if ci not in bar):
            bar = set()
        for ci, c in cams:
            if ci == prev or ci in bar:
                continue
            q, e1 = qual[ci], end
            if not q.ok(t, end) or not c.seg(t, end):
                lmin = max(2.0, mn * .75) if c.role == HALL else 1.8
                L = q.run(t, False, end - t)
                if L < lmin:
                    continue
                e1 = min(end, _snap_down(beats, t + L, t + lmin))
                if not c.seg(t, e1):
                    continue
            tot = sum(used)
            s = 1.5 + 5 * (target[c.role] - (used[c.role] / tot if tot else 0))
            if (mode <= 2 and c.role == HALL or ci in behind and bm < 2) and e1 - t > 3.5 * tf:
                e1 = _snap_down(beats, t + 3.5 * tf, t + 2.0)
            s += .8 * q.qual(t, e1)
            if mode != 4:
                # kāpumā - plašs kadrs, uz spēcīga pīķa - tuvplāns, klusās vietās - solists
                if rise:
                    s += 1.2 * (c.role == HALL)
                elif mus.is_accent(t, .2):
                    s += .6 * (c.role in (SOLO, MUS))
                s += .4 * (mus.en(t + 1) < .3 and c.role == SOLO)
            s += .15 * min(6, k - last.get(ci, -10)) + (-.7, 0, .7)[c.freq]
            if len(cams) > 2 and ci in tlast:                # tā pati kamera pārāk drīz: sliktāk; visstingrāk zāles kadriem
                gap = (t - tlast[ci]) / tf
                s -= (.5, .7, 1.5)[c.role] * max(0, 1 - gap / (6, 9, 16)[c.role]) + 2.5 * (c.role == HALL and gap < 7)
            pv = ppl.get(ci)
            if pv is not None:
                if ci in behind and bm == 1:                # kamera no aizmugures: tikai dziesmas sākumā vai lielā kāpumā, citādi nelabprāt
                    s -= 0 if k == 0 or rise else 1.2
                else:                                       # šajā vietā galvenie cilvēki ir ar muguru: jo vairāk, jo sliktāk
                    s -= (4, 2.2, .5)[bm] * (pv.backs(t, e1) or 0)
                if pv.empty < .5:                           # parasti šajā kamerā cilvēki ir, bet šobrīd kadrs tukšs (viens tukšs paraugs vēl neko nenozīmē)
                    s -= 9 * max(0, (pv.gone(t, e1) or 0) - 1 / 3)
                if rise and pv.wide and c.role != HALL:
                    s += .6
            fc = faces.get(ci) if faces else None
            v = fc.score(t, e1) if fc is not None and c.role in (SOLO, MUS) else None
            if v:                                           # seja skaidri redzama un liela: labāk; solists pazudis no kadra: sliktāk
                s += (.9 if c.role == SOLO else .45) * v[0] * min(1, .4 + v[1] / .15)
                if c.role == SOLO and fc.rate >= .25:
                    s -= 1.8 * (1 - v[0])                    # jo ilgāk šajā kadrā solista nav, jo sliktāk
            if prev is not None and c.role == C[prev].role and c.role != SOLO:
                s -= .6
            s -= .4 * (e1 < end)
            s += rng.random() * .7
            if s > bs:
                best, bs, bend = ci, s, e1
        warn = False
        if best is None:
            # iepriekšējo kadru pagarinām, ja tas joprojām labs
            if prev is not None and shots and qual[prev].ok(t, min(E, t + 1), True) and C[prev].seg(shots[-1]["t0"], min(E, t + 1)):
                # kamera no aizmugures, kas rādīta tikai tāpēc, ka citas nav: pa mazam gabalam, lai nomainās, tiklīdz cita ir
                ne = min(E, t + max(WIN, qual[prev].run(t, True, 1.5 if prev in behind and bm < 2 else mx)))
                if C[prev].seg(shots[-1]["t0"], ne):
                    tcam[prev] = tcam.get(prev, 0) + ne - t
                    shots[-1]["t1"] = tlast[prev] = t = ne
                    lastb[prev], ext = k + ext, ext + 1     # pagarinājums skaitās kā kadrs: citādi ar divām kamerām kamera no aizmugures vairs neatgrieztos
                    continue
            bq = -1e9
            for ci, c in [x for x in cams if x[0] not in bar] or cams:
                if c.seg(t, min(E, t + 1.5)):
                    v = qual[ci].qual(t, t + 1.5) + .2 * (ci == 0) - .3 * (ci == prev)
                    if v > bq:
                        best, bq = ci, v
            bend, warn = min(E, t + 1.5), True
            if best is None:                              # nevienai nav 1,5 s: jebkura, kam ir kaut kas
                have = [(s.end - t, ci) for ci, c in cams for s in c.segs if s.ok and s.start <= t + .001 and s.end > t + .3]
                have = [x for x in have if x[1] not in bar] or have
                if have:
                    L, best = max(have)
                    bend = min(E, t + min(L, 1.5))
                elif shots:                               # neviena kamera nefilmē: tukša vieta paliek iepriekšējam kadram
                    shots[-1]["t1"], shots[-1]["warn"] = min(E, t + WIN), True
                    t = shots[-1]["t1"]
                    continue
                else:
                    best, bend = cams[0][0], min(E, t + WIN)
            if shots and best == prev and C[prev].seg(shots[-1]["t0"], bend):
                shots[-1]["t1"], shots[-1]["warn"] = bend, True
                t = bend
                continue
        add(t, bend, best, warn)
        sh = shots[-1]
        if len(shots) > 1:
            ps, c, pc = shots[-2], C[best], C[shots[-2]["cam"]]
            same = lambda d: pc.seg(ps["t0"], t + d / 2) and c.seg(t - d / 2, bend)
            if rng.random() < pd:
                want = (1.0 if not long_form else .9 + .2 * rng.random()) if mode == 2 else 1.0 if mode == 4 else \
                       (.6 if not long_form else .5 + .2 * rng.random())
                if st["long_blend"] and slow and pc.role != c.role and ps["t1"] - ps["t0"] >= 4.5 and bend - t >= 4.5 and rng.random() < .25:
                    want = 1.3 if long_form else 2.0
                d = min(want, (ps["t1"] - ps["t0"]) * .5, (bend - t) * .5)
                if d >= .3 and qual[ps["cam"]].ok(t, t + d / 2, True) and qual[best].ok(t - d / 2, t, True) and same(d):
                    sh["d"], sh["tr"] = d, "add" if st["light"] else "fade"
            if st["flash"] and mode == 1 and not sh["d"] and t - flash_t >= 25 and nflash < 4 and mus.en(t + 1.5) - mus.en(t - 1.5) > .25 \
                    and ps["t1"] - ps["t0"] > 1.2 and bend - t > 1.2 and same(.4):
                sh["d"], sh["tr"], flash_t, nflash = .4, "flash", t, nflash + 1
        used[C[best].role] += bend - t
        last[best], lastb[best], tlast[best], tcam[best] = k, k + ext, bend, tcam.get(best, 0) + bend - t
        prev, k, t = best, k + 1, bend
    if len(shots) > 1 and E - shots[-1]["t0"] < 1:           # pēdējais kadrs īsāks par sekundi būtu tikai zibsnis: iepriekšējais līdz galam
        pc, t0 = shots[-2]["cam"], shots[-1]["t0"]
        if C[pc].seg(shots[-2]["t0"], E) and qual[pc].ok(t0, E, True):
            shots.pop()
    if shots:
        shots[-1]["t1"] = E
    return shots


def _talk_cams(cams, qual, S, E, avoid=()):
    """Runa / aplausi: 1. kamera un labākā no pārējām (avoid: kameras no aizmugures - tikai, ja citu nav)."""
    r = [c for c in cams if c[0] == 0]
    rest = [(qual[i].qual(S, E) + .3 * (c.role == SOLO) - .5 * c.gopro - 2 * (i in avoid), i) for i, c in cams
            if i != 0 and (c.seg(S + .5, min(E, S + 3)) or c.seg(max(S, E - 3), E - .5))]
    if rest:
        i = max(rest)[1]
        r.append((i, dict(cams)[i]))
    return r or cams[:1]


def _punch(mus, fc, c, r, rp, p):
    """Tuvplāna lēciens tajā pašā kamerā uz spēcīga akcenta: (sākums, beigas, sejas vieta) vai None."""
    t0, t1 = r["t0"], r["t1"]
    seg = c.seg(t0, t1)
    if t1 - t0 < 4.2 or rp.random() >= p or r["warn"] or not seg or seg.h < 1080:      # mazākam video tuvplāns būtu neass
        return None
    ta = mus.accent_near(t0 + .55 * (t1 - t0), t1 - t0, t0 + 1.8, t1 - 1.4)
    if ta is None:
        return None
    tb = t1 if t1 - ta <= 3.6 else _snap(mus.beats, ta + 2.4, ta + 1.4)
    if t1 - tb < 1.4:
        tb = t1
    f = fc.main(ta, tb)
    return (ta, tb, f) if f else None


def edit_section(proj, sec, audio, seed=None):
    """Samontē vienu posmu. Mērījumi ir kešā, tāpēc cits variants top uzreiz."""
    st = proj.set
    sec["seed"] = seed if seed is not None else sec.get("seed", 1)
    rng = random.Random(sec["seed"] * 7919 + sec["a"])
    rp = random.Random(sec["seed"] * 104729 + sec["a"])       # tuvplāna lēcieniem savs, lai pārējā montāža no tiem nemainās
    S, E = proj.t(sec["a"]), proj.t(sec["b"])
    mus = skana.Music(audio[int(S * skana.SR):int(E * skana.SR)], S)
    cams = [(i, c) for i, c in enumerate(proj.cams) if c.role != OFF and any(s.ok and s.start < E and s.end > S for s in c.segs)]
    if not cams:
        sec["shots"], sec["info"] = [], "nav video"
        return
    qual = {i: Quality(S, E, *video.features(proj, c, S, E)) for i, c in cams}
    classify(list(qual.values()), st["strict"])
    fcs = {i: Faces(*video.faces(proj, c, S, E)) for i, c in cams} if st.get("smart", True) else {}
    fcs = {i: f for i, f in fcs.items() if len(f.T)}          # kamerām bez seju mērījumiem viss ir kā agrāk
    mode = 4 if sec["kind"] != "song" else sec["style"] or (2 if mus.slow else 1)
    ppl = {i: People(*video.people(proj, c, S, E)) for i, c in cams} if st.get("smart", True) else {}
    ppl = {i: p for i, p in ppl.items() if len(p.T)}          # kamerām bez cilvēku mērījumiem arī viss ir kā agrāk
    use = _talk_cams(cams, qual, S, E, [i for i, p in ppl.items() if p.behind and st.get("backs", 1) < 2]) if mode == 4 else cams
    raw = plan(S, E, mus, use, qual, mode, st, rng, fcs, ppl)
    slow = mode in (2, 4)
    fps = float(proj.fps)
    ai = max(0, min(2, int(st.get("fx_amt", 1))))              # efektu stiprums: arī cik bieži efekti parādās
    pz, pp = (.7, 1, 1.3)[ai], (.25, .45, .65)[ai] * bool(st.get("punch", True) and mode in (1, 3))
    out, zin, right, gv, ns, pun, np_ = [], False, False, 0, 0, False, 0
    face = lambda x, f: x.update(px=round(f[0], 3), py=round(f[1], 3), cx=round(f[0], 3))
    for r in raw:
        c = proj.cams[r["cam"]]
        a, b = proj.f(r["t0"]), proj.f(r["t1"])
        if b <= a:
            continue
        s = M.shot(a, b, r["cam"], round(r["d"] * fps), r["tr"], warn=r["warn"])
        L = (b - a) / fps
        fc = fcs.get(r["cam"]) if c.role != HALL else None
        foc = fc.main(r["t0"], r["t1"]) if fc else None
        if foc:
            face(s, foc)
        pn, more = None, []
        if st["gopro"] and c.gopro:
            s["fx"] = ("mirror", "close", "zoom_in", "mirror_close")[gv % 4]
            s["dx"] = round((rng.random() - .5) * .14, 3)
            gv += 1
        elif st["hall_pan"] and c.role == HALL and L >= 2.5:
            right = not right
            s["fx"] = "pan_r" if right else "pan_l"
        else:
            pn = _punch(mus, fc, c, r, rp, pp) if fc and pp and not pun else None
            if st["slow_zoom"] and L >= 3.5 and rng.random() < min(.95, (.7 if slow else .5) * pz) and not pn:
                zin = not zin
                if foc:                                    # klusā vietā un lēnā dziesmā: mierīgs pietuvinājums sejai; skaļā - pamīšus arī attālinājums
                    s["fx"] = "push" if slow or zin or mus.en((r["t0"] + r["t1"]) / 2) < .45 else "pull"
                else:
                    s["fx"] = "zoom_in" if zin else "zoom_out"
        if pn:                                             # tā pati kamera: parastais kadrs -> tuvplāns uz akcenta (-> atpakaļ)
            fa, fb = max(a + 1, proj.f(pn[0])), min(b, proj.f(pn[1]))
            more = [M.shot(fa, fb, r["cam"], fx="punch")] + ([M.shot(fb, b, r["cam"])] if fb < b else [])
            face(more[0], pn[2])
            if foc and fb < b:
                face(more[1], foc)
            s["b"], np_ = fa, np_ + 1
        pun = bool(pn)
        if st["slowmo"] and mode == 2 and c.role == HALL and L >= 2.5 and ns < 3 and rng.random() < .5:
            s["slow"], ns = True, ns + 1
        out += [s] + more
    for x, y in zip(out, out[1:]):
        y["a"] = x["b"]
    if out:
        out[0]["a"], out[-1]["b"] = sec["a"], sec["b"]
    sec["shots"] = M.fix(out)
    w = sum(s["warn"] for s in out)
    sec["info"] = f"{M.STYLES[mode].lower()}" + (f", ~{mus.bpm:.0f} BPM" if mode != 4 else "") + \
                  f", {len(out)} kadri" + (f", {np_} tuvplāna lēcieni" if np_ else "") + (f", pārbaudi {w} vietas" if w else "")
    sec["cams"] = {str(i): ", ".join(x for x in (q.text(), f"seja redzama {100 * fcs[i].rate:.0f}% laika" if i in fcs else "",
                                                 ppl[i].text() if i in ppl else "") if x) for i, q in qual.items()}
    sec["behind"] = sorted(i for i, p in ppl.items() if p.behind)      # kameras, ko programma šajā posmā uzskata par "no aizmugures"


def reedit(proj, idx, audio, progress=None, stop=None):
    """Tūlītēja pārmontēšana ar to pašu variantu (pēc tempa, stipruma, kameru biežuma u.c. maiņas); Reels paliek savās vietās."""
    for n, i in enumerate(idx):
        if stop:
            stop.check()
        if progress:
            progress(n / len(idx), f"Montēju: {proj.sections[i]['name']}")
        edit_section(proj, proj.sections[i], audio)
    _recenter(proj, [r for r in proj.reels if r["sec"] in idx])


def _recenter(proj, rs):
    """Pēc pārmontēšanas: 9:16 kadra centri jaunajiem kadriem šajos Reels."""
    if rs:
        rd = video.Reader(proj, size=(160, 90))
        try:
            for r in rs:
                centers(proj, rd, r)
        finally:
            rd.close()


def edit_all(proj, progress, stop, only=None):
    """Mazās kopijas -> krāsas -> montāža visiem posmiem. Atgriež piezīmi lietotājam (parasti tukšu)."""
    if only is None or proj.set["mode"] == "koncerts":
        ids = [id(s) for s in proj.sections]
        keep = [ids[i] for i in only or []]
        if proj.set["mode"] == "koncerts":
            fill_speech(proj)
        else:
            proj.sections = [s for s in proj.sections if s["kind"] == "song"]
        only = None if only is None else [i for i, s in enumerate(proj.sections) if id(s) in keep]
        pos = {id(s): i for i, s in enumerate(proj.sections)}  # Reels atsaucas uz posma numuru, un tas tikko varēja mainīties
        proj.reels = [dict(r, sec=pos[ids[r["sec"]]]) for r in proj.reels if r["sec"] < len(ids) and ids[r["sec"]] in pos]
        proj.clean_reels()
    if not proj.sections:
        raise RuntimeError("Nav nevienas dziesmas. Pievieno to sadaļā Dziesmas.")
    smart = bool(proj.set.get("smart", True))
    # joslas daļas pēc darba apjoma (video minūtes): mazās kopijas, sejas, cilvēki - lai josla nestāv vienā vietā, ja kopijas jau ir gatavas
    w = [len(video.needed(proj)) + .02, .1 * smart * len(video.todo(proj, "sejas", (2, 3))), .5 * smart * len(video.todo(proj, "cilveki"))]
    b = [.9 * sum(w[:i]) / sum(w) for i in range(4)]
    part = lambda i: lambda f, m: progress(b[i] + (b[i + 1] - b[i]) * f, m)
    video.prepare(proj, part(0), stop)
    note = ""
    if smart:
        video.find_faces(proj, part(1), stop)
        video.find_people(proj, part(2), stop)
        note = video.problem or video.people_problem       # ja nav OpenCV, pietiek ar vienu paziņojumu
    video.match_colors(proj, lambda f, m: progress(.9 + .04 * f, m), stop)
    a, _ = main_audio(proj)
    done = []
    for i, s in enumerate(proj.sections):
        stop.check()
        if only is not None and i not in only and s["shots"]:
            continue
        progress(.94 + .06 * i / len(proj.sections), f"Montēju: {s['name']}")
        edit_section(proj, s, a)
        done.append(i)
    _recenter(proj, [r for r in proj.reels if r["sec"] in done])
    return note


# ---------------------------------------------------------------- Reels
def find_reels(proj, length, per, progress, stop):
    """Enerģiskākie brīži katrā dziesmā; sākums un beigas uz sitiena; kadra centrs ap cilvēkiem."""
    a, _ = main_audio(proj)
    rd, reels = video.Reader(proj, size=(160, 90)), []
    songs = [(i, s) for i, s in enumerate(proj.sections) if s["kind"] == "song" and s["shots"]]
    try:
        for q, (si, s) in enumerate(songs):
            stop.check()
            progress(q / len(songs), f"Meklēju labākos brīžus: {s['name']}")
            S, E = proj.t(s["a"]), proj.t(s["b"])
            m = skana.Music(a[int(S * skana.SR):int(E * skana.SR)], S)
            n = len(m.energy)
            keep = [(proj.t(k0), proj.t(k1)) for k0, k1 in M.kept(s)]
            L = int(min(length, max(15, n - 10), max((k1 - k0 for k0, k1 in keep), default=0)))
            if L < 8:                                      # gandrīz viss izgriezts
                continue
            lo = m.loud[m.loud > -80].min(initial=0)
            v = m.energy + .6 * (m.loud - lo) / max(1, m.loud.max() - lo)
            picked = []
            for _ in range(per):
                c = [(v[i:i + L].mean(), i) for i in range(min(6, n // 10), n - 2 - L)
                     if all(i >= y - L * .3 or i + L <= x + L * .3 for x, y in picked) and any(k0 <= S + i and S + i + L <= k1 for k0, k1 in keep)]
                if not c:
                    break
                i = max(c)[1]
                a0 = S + i
                k0, k1 = next(k for k in keep if k[0] <= a0 and a0 + L <= k[1])      # klips nekad nepārklāj izgriezto
                near = [b for b in m.beats if abs(b - a0) <= 3 and b >= max(S + 1, k0)]
                x = max(near, key=lambda b: m.en(b + 2) - m.en(b - 1) - .05 * abs(b - a0), default=a0)
                y = min([b for b in m.beats if abs(b - x - L) < 1.5 and b < E - .5 and b <= k1], key=lambda b: abs(b - x - L), default=min(x + L, k1))
                picked.append((x - S, y - S))
                reels.append(dict(name=f"Reel {len(reels) + 1} ({s['name']})", sec=si, a=max(proj.f(x), proj.f(k0)), b=min(proj.f(min(E, y)), proj.f(k1))))
        for k, r in enumerate(reels):
            centers(proj, rd, r)
        proj.reels = reels
    finally:
        rd.close()


def centers(proj, rd, r):
    for s in proj.sections[r["sec"]]["shots"]:
        if s.get("cx") is None and s["b"] > r["a"] and s["a"] < r["b"]:
            s["cx"] = round(video.subject_center(proj, rd, proj.cams[s["cam"]], proj.t(s["a"]), proj.t(s["b"])), 3)


def chapters(proj):
    """YouTube nodaļas koncertam: laiki gatavajā video, t.i. bez izgrieztajām vietām un bez posmiem, kas nav samontēti
    (tie gala video nenonāk, sk. rendere.exported)."""
    tc = lambda t: (f"{int(t) // 3600}:{int(t) // 60 % 60:02}" if t >= 3600 else f"{int(t) // 60}") + f":{int(t) % 60:02}"
    pos, songs = 0, []
    for s in proj.sections:
        n = sum(b - a for a, b in M.kept(s)) if s["shots"] else 0
        if s["kind"] == "song" and n:
            songs.append((proj.t(pos), s["name"]))
        pos += n
    out = ["0:00 Sākums"] if songs and songs[0][0] > 5 else []
    for i, (t, name) in enumerate(songs, 1):
        out.append(f"{tc(0 if i == 1 and t <= 5 else t)} {i}. {name}")
    return "\n".join(out) + "\n" if out else ""
