"""Projekts: kameras, posmi (dziesmas / runa), kadri. Laiki posmos un kados ir veseli kadri (int) uz laika līnijas."""
import copy, json
from fractions import Fraction
from pathlib import Path

ROLES = ["Solisti", "Mūziķi", "Zāle", "Neizmantot"]
SOLO, MUS, HALL, OFF = range(4)
STYLES = ["Automātiski", "Ātrā", "Lēnā", "Deja", "Runa"]
EFFECTS = {"": "Nav", "zoom_in": "Lēns pietuvinājums", "zoom_out": "Lēns attālinājums", "pan_l": "Panorāma pa kreisi",
           "pan_r": "Panorāma pa labi", "push": "Pietuvinājums uz seju", "pull": "Attālinājums no sejas", "punch": "Tuvplāns uz seju",
           "close": "Tuvāks kadrs", "mirror": "Spoguļots", "mirror_close": "Spoguļots + tuvāks"}
ANIM = ("zoom_in", "zoom_out", "pan_l", "pan_r", "push", "pull")                   # kustīgie efekti
FACE = ("zoom_in", "zoom_out", "push", "pull", "punch", "close", "mirror_close")   # mērķē uz seju, ja tās vieta kadrā (px, py) ir zināma
AMT, AMTS = (0.6, 1.0, 1.5), ["Maigi", "Vidēji", "Izteikti"]                        # efektu stiprums
FREQ = ["Retāk", "Normāli", "Biežāk"]                                              # cik bieži rādīt kameru
BACKS = ["Nerādīt", "Reti", "Normāli"]                                             # kadri, kuros cilvēki redzami no aizmugures
TRANS = {"cut": "Griezums", "fade": "Maiga pāreja", "add": "Gaišā pāreja", "flash": "Zibsnis"}
MINK = 5                                                   # īsākais gabals, ko vērts atstāt starp izgriezumiem (kadri)
DEFAULTS = dict(mode="slavesana", strict=0.5, dissolves=True, fade_black=True, slow_zoom=True, long_blend=True, hall_pan=True,
                slowmo=False, flash=False, light=False, glow=False, contrast=False, gopro=True, color=True, color_amt=1.0, loud=True,
                smart=True, punch=True, fx_amt=1, tempo=0.5, backs=1)


class Seg:
    """Viens fails uz laika līnijas. Faila laiks = off + (t - start) * (1 + k)."""
    F = ("path", "start", "len", "off", "k", "w", "h", "audio", "ok", "note", "fps")

    def __init__(self, path, start=0.0, len=0.0, off=0.0, k=0.0, w=0, h=0, audio=True, ok=False, note="", fps=None):
        self.path, self.start, self.len, self.off, self.k = str(path), start, len, off, k
        self.w, self.h, self.audio, self.ok, self.note, self.fps = w, h, audio, ok, note, fps

    end = property(lambda s: s.start + s.len)

    def src(self, t):
        return self.off + (t - self.start) * (1 + self.k)

    def json(self):
        return {f: getattr(self, f) for f in self.F}


class Cam:
    def __init__(self, name, role=0, segs=(), gain=(1, 1, 1), freq=1):
        self.name, self.role, self.segs, self.gain, self.freq = name, role, list(segs), list(gain), freq      # freq: 0 retāk, 1 normāli, 2 biežāk

    def seg(self, t0, t1=None):
        """Fails, kas nosedz [t0, t1]."""
        t1 = t0 if t1 is None else t1
        for s in self.segs:
            if s.ok and s.start <= t0 + .001 and s.end >= t1 - .001:
                return s
        return None

    @property
    def gopro(self):
        n = self.name.lower()
        return "gopro" in n or "go pro" in n or any(Path(s.path).name.lower().startswith(("gx0", "gh0", "gopr", "gp0")) for s in self.segs)

    def json(self):
        return dict(name=self.name, role=self.role, gain=self.gain, freq=self.freq, segs=[s.json() for s in self.segs])


def guess_role(name, idx):
    n = name.lower()
    if any(x in n for x in ("zāl", "zal", "plān", "plan", "draudz", "wide")):
        return HALL
    if any(x in n for x in ("bung", "drum", "gopro", "taust", "key", "ģitār", "gitar", "guitar")) or n.startswith(("gx0", "gh0", "gopr")):
        return MUS
    if any(x in n for x in ("vok", "solist", "voc")):
        return SOLO
    return SOLO if idx == 0 else (SOLO, MUS, HALL)[idx % 3]


def skips(sec):
    """Izgrieztās vietas posmā: sakārtoti [a, b) kadru pāri, kas nebūs gala video."""
    return sec.get("skip") or []


def set_skip(sec, rs):
    """Sakārto, apvieno un apgriež līdz posma robežām; palikušie gabaliņi, kas īsāki par MINK kadriem, arī tiek izgriezti."""
    out, A, B = [], sec["a"], sec["b"]
    for a, b in sorted([max(A, int(a)), min(B, int(b))] for a, b in rs):
        if b <= a:
            continue
        if a - A < MINK:
            a = A
        if B - b < MINK:
            b = B
        if out and a - out[-1][1] < MINK:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    sec["skip"] = out
    return out


def add_skip(sec, a, b):
    return set_skip(sec, skips(sec) + [[a, b]])


def kept(sec):
    """Posma daļas [(a, b)], kas paliek gala video."""
    out, cur = [], sec["a"]
    for a, b in skips(sec):
        if a > cur:
            out.append((cur, a))
        cur = max(cur, b)
    if sec["b"] > cur:
        out.append((cur, sec["b"]))
    return out


def piece(sec, f):
    """Paliekošā daļa (a, b), kurā ir kadrs f, vai None, ja tas ir izgriezts."""
    return next((k for k in kept(sec) if k[0] <= f < k[1]), None)


def shot(a, b, cam, d=0, tr="cut", fx="", warn=False, slow=False, dx=0.0, cx=None, px=None, py=None):
    """px, py: galvenās sejas vieta kadrā 0..1 (None = nav zināma); cx: 9:16 kadra centrs."""
    return dict(a=int(a), b=int(b), cam=cam, d=int(d), tr=tr, fx=fx, warn=warn, slow=slow, dx=dx, cx=cx, px=px, py=py)


def pre(d):
    return d // 2


def post(d):
    return d - d // 2


def fix(shots):
    """Pārejas nedrīkst būt garākas par kadriem, ko tās savieno."""
    for i, s in enumerate(shots):
        if i == 0 or s["tr"] == "cut" or s["d"] < 2:
            s["d"] = 0
        if s["d"]:
            p = shots[i - 1]
            room = min((p["b"] - p["a"]) - post(p["d"]), (s["b"] - s["a"]) - 1)
            if s["d"] - pre(s["d"]) > room:
                s["d"] = max(0, 2 * room)
        if not s["d"]:
            s["tr"] = "cut"
    return shots


def clip(shots, f0, f1):
    """Kadri tikai robežās [f0, f1) (kopija). e0/e1: sākotnējais ilgums, lai tuvinājums turpinās no īstās vietas."""
    out = []
    for i, s in enumerate(shots):
        if s["b"] <= f0 or s["a"] >= f1:
            continue
        nd = shots[i + 1]["d"] if i + 1 < len(shots) else 0
        c = dict(s, e0=s["a"] - pre(s["d"]), e1=s["b"] + post(nd), a=max(f0, s["a"]), b=min(f1, s["b"]))
        out.append(c)
    return fix(out)


def layers(shots, f):
    """[(kadrs, svars)] kadrā f: viens vai divi (pārejas laikā). Trešais elements: pārejas veids."""
    lo, hi = 0, len(shots) - 1
    if hi < 0 or f < shots[0]["a"] or f >= shots[-1]["b"]:
        return [], None
    while lo < hi:
        m = (lo + hi + 1) // 2
        if shots[m]["a"] <= f:
            lo = m
        else:
            hi = m - 1
    s = shots[lo]
    if s["d"] and f < s["a"] + post(s["d"]):
        p = (f - s["a"] + pre(s["d"])) / s["d"]
        return [(lo - 1, 1 - p), (lo, p)], s["tr"]
    if lo + 1 < len(shots):
        n = shots[lo + 1]
        if n["d"] and f >= n["a"] - pre(n["d"]):
            p = (f - n["a"] + pre(n["d"])) / n["d"]
            return [(lo, 1 - p), (lo + 1, p)], n["tr"]
    return [(lo, 1.0)], None


def amt(st):
    """Efektu stipruma reizinātājs no iestatījumiem (vecam projektam: vidēji)."""
    return AMT[max(0, min(2, int(st.get("fx_amt", 1))))]


def vcx(s):
    """9:16 kadra centrs 0..1 platajā kadrā."""
    return min(1 - 81 / 512, max(81 / 512, s["cx"] if s.get("cx") is not None else .5))


def _box(s, z, dx, vertical):
    """Izgriezums ar mērogu z: ap seju, ja tās vieta zināma (seja paliek kadra augšējā trešdaļā), citādi ap centru; vienmēr kadra iekšpusē."""
    cx, cy, h = .5 + dx, .5, z / 2
    if s.get("px") is not None and s["fx"] in FACE:
        cx, cy = s["px"], (s["py"] if s.get("py") is not None else .38) + .12 * z
        if vertical:
            cx = .5 + (cx - vcx(s)) * 256 / 81
    cx, cy = max(h, min(1 - h, cx)), max(h, min(1 - h, cy))
    return cx - h, cy - h, cx + h, cy + h


def rect(s, u, vertical=False, k=1.0):
    """Redzamā kadra daļa (x0, y0, x1, y1) 0..1 un vai spoguļots; u = 0..1 kadra gaitā; k = efektu stiprums (amt).
    Kopīgs priekšskatījumam un gala video. Kustīgie efekti ir taisna kustība starp u=0 un u=1."""
    fx, r = s["fx"], (0.0, 0.0, 1.0, 1.0)
    if fx in ("zoom_in", "zoom_out", "push", "pull"):
        e = _box(s, 1 - (.1 * k if fx.startswith("zoom") else min(.25, .18 * k)), 0, vertical)
        u = 1 - u if fx in ("zoom_out", "pull") else u
        r = tuple(a + (b - a) * u for a, b in zip(r, e))
    elif fx in ("pan_l", "pan_r"):
        r = _box(s, 1 - .1 * k, .045 * k * (2 * u - 1) * (1 if fx == "pan_r" else -1), vertical)
    elif fx in ("close", "mirror_close", "punch"):
        r = _box(s, {"close": .78, "mirror_close": .85}.get(fx, max(.75, 1 - .25 * k)), s.get("dx") or 0.0, vertical)
    return (*r, fx.startswith("mirror"))


class Project:
    def __init__(self):
        self.path, self.fps, self.size = None, Fraction(25), (1920, 1080)
        self.cams, self.desk, self.sections, self.reels = [], [], [], []
        self.set = dict(DEFAULTS)
        self.length = 0.0

    def t(self, f):
        return float(f / self.fps)

    def f(self, t):
        return round(t * self.fps)

    def section_at(self, f):
        for i, s in enumerate(self.sections):
            if s["a"] <= f < s["b"]:
                return i
        return None

    def skip_at(self, f):
        """(posma nr., izgriezuma nr.), ja kadrs f ir izgriezts."""
        si = self.section_at(f)
        if si is not None:
            for k, (a, b) in enumerate(skips(self.sections[si])):
                if a <= f < b:
                    return si, k
        return None

    def play_from(self, f):
        """Pirmais kadrs no f uz priekšu, kas nav izgriezts."""
        while True:
            h = self.skip_at(f)
            if not h:
                return f
            f = self.sections[h[0]]["skip"][h[1]][1]

    def clean_reels(self):
        """Reels, kas pārklājas ar izgrieztu vietu, vairs neder."""
        self.reels = [r for r in self.reels if r["sec"] < len(self.sections) and
                      not any(a < r["b"] and b > r["a"] for a, b in skips(self.sections[r["sec"]]))]

    def json(self):
        return dict(slav=1, fps=[self.fps.numerator, self.fps.denominator], size=self.size, length=self.length, set=self.set,
                    cams=[c.json() for c in self.cams], desk=[s.json() for s in self.desk], sections=self.sections, reels=self.reels)

    def save(self, path=None):
        p = Path(path or self.path)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.json(), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
        self.path = str(p)

    @classmethod
    def load(cls, path):
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if d.get("slav") != 1:
            raise ValueError("Šis nav Slavēšanas meistara projekts.")
        p = cls()
        p.path, p.fps, p.size, p.length = str(path), Fraction(*d["fps"]), tuple(d["size"]), d["length"]
        p.set.update(d["set"])
        p.cams = [Cam(c["name"], c["role"], [Seg(**s) for s in c["segs"]], c["gain"], c.get("freq", 1)) for c in d["cams"]]
        p.desk = [Seg(**s) for s in d["desk"]]
        p.sections, p.reels = d["sections"], d["reels"]
        return p

    def snapshot(self):
        return copy.deepcopy((self.sections, self.reels))
