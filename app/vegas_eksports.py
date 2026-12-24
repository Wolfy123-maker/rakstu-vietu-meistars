"""Rakstvietas un frāzes -> VEGAS Pro: datu fails skriptam (vegas.txt) un subtitri (rakstvietas.srt)."""
import os, re, shutil
from pathlib import Path
import veg_veidne

VEG = "RV_Vegas2026.veg"
SCRIPT = Path(__file__).parent / "Rakstu vietu meistars.cs"


def merged(hits):
    """Atzīmētās rakstvietas bez pārklāšanās."""
    H = []
    for h in sorted((h for h in hits if h.get("sel")), key=lambda h: h["start"]):
        p = H[-1] if H else None
        if p and p["ref"] == h["ref"] and h["start"] - p["end"] < 10:
            p["end"] = max(p["end"], h["end"])
            if veg_veidne.fixed(h) and not veg_veidne.fixed(p):    # ar roku labotais teksts ir svarīgāks
                p.update(text=h["text"], own=h.get("own"), pilns=h.get("pilns"))
            p["text"] = p["text"] or h["text"]
            p["said"] += " " + h["said"]
            if h["type"] == "citāts":
                p["type"] = "citāts"
            continue
        if p and h["start"] - p["start"] < 1:                # divas vietas reizē: paliek drošākā / konkrētākā
            if h["conf"] == "augsta" and p["conf"] != "augsta" or not p["text"] and h["text"]:
                H[-1] = dict(h)
            continue
        H.append(dict(h))
    return H


def words(res):
    """Visi transkripta vārdi [(vārds, sākums, beigas)] pēc laika: titru dalīšanai pa runātāja pauzēm."""
    return sorted(((w[0], w[1], w[2]) for s in res.get("segments", []) for w in s["words"]), key=lambda w: w[1])


def srt_time(t):
    n = round(t * 1000)
    return f"{n // 3600000:02}:{n // 60000 % 60:02}:{n // 1000 % 60:02},{n % 1000:03}"


def write(res, d):
    d = Path(d)
    T, marks = veg_veidne.layout(merged(res["hits"]), words=words(res))
    one = lambda s: re.sub(r"\s+", " ", s).strip()
    rows = [f"RVM1\t{Path(res['path']).name}"]
    rows += [f"RAKSTVIETA\t{a:.3f}\t{z:.3f}\t\t{'|'.join(map(one, t))}" for a, z, t in T]
    rows += [f"RV\t{t:.3f}\t{t:.3f}\t{x}\t" for t, x in marks]
    rows += [f"{f['kind'].upper()}\t{f['start']:.3f}\t{f['end']:.3f}\t{one(f['title'])[:80]}\t{one(f['text'])}" for f in res.get("frazes", []) if f.get("sel")]
    (d / "vegas.txt").write_text("\n".join(rows), encoding="utf-8-sig")
    (d / "rakstvietas.srt").write_text("\n".join(
        f"{i}\n{srt_time(a)} --> {srt_time(z)}\n" + "\n".join(t) + "\n" for i, (a, z, t) in enumerate(T, 1)), encoding="utf-8-sig")
    return len(T)


def timeline(parts, titles=True, marks_=True):
    """Viena vai vairākas daļas pēc kārtas (kā ieraksti laika līnijā viens aiz otra) -> titri un marķieri."""
    one = lambda s: re.sub(r"\s+", " ", s).strip()
    T, marks, off = [], [], 0.0
    for res in parts:
        t, m = veg_veidne.layout(merged(res["hits"]), named=not titles, words=words(res))
        T += [(a + off, z + off, x) for a, z, x in t] if titles else []
        marks += [(a + off, x) for a, x in m] if marks_ else []
        marks += [(f["start"] + off, f"{f['kind'].upper()}: {one(f['title'])[:60]}", f["end"] - f["start"])   # zaļš reģions visai frāzei
                  for f in res.get("frazes", []) if f.get("sel")]
        off += res["duration"]
    return T, marks


def veg(res, d, new=True, theme="", name=VEG, titles=True, marks=True):
    """Gatavs VEGAS projekts (res: viena daļa vai saraksts ar visām daļām pēc kārtas).
    Esošu projektu nekad nepārraksta (tas var būt jau labots VEGAS programmā)."""
    d = Path(d)
    T, marks = timeline(res if isinstance(res, list) else [res], titles, marks)
    if not T and not marks or not new and (d / name).exists():
        return None
    b, p, n = veg_veidne.project(T, marks, theme_text=theme), d / name, 1
    while p.exists() and p.read_bytes() != b:
        n += 1
        p = d / f"{Path(name).stem} ({n}).veg"
    p.write_bytes(b)
    return p


def _same(path, res_path):
    a, b = Path(path.replace("\\", "/")), Path(str(res_path).replace("\\", "/"))
    return 2 if a.name.casefold() == b.name.casefold() else 1 if a.stem.casefold() == b.stem.casefold() else 0


def into(parts, proj, theme="", pick=None, titles=True, rv=True):
    """titles / rv: rakstuvietas kā titri un/vai kā marķieri “rv” un “/”. INTRO/REEL reģioni - vienmēr (atzīmētās frāzes)."""
    """Titrus un marķierus ieliek jau esošā VEGAS 2026 projektā, pie īstā ieraksta (arī sagriezta).
    Oriģinālu nepārraksta: blakus rodas "<nosaukums> + rakstvietas.veg".
    pick(res, {uid: ceļš}) -> uid: ja ierakstu pēc nosaukuma neatrod. -> (jaunais fails, titru skaits, piezīmes)."""
    proj = Path(proj)
    d = proj.read_bytes()
    tree = veg_veidne.parse(d, 0, len(d))
    veg_veidne.check_2026(tree)
    paths = veg_veidne.media_paths(tree)
    one =lambda s: re.sub(r"\s+", " ", s).strip()
    T, marks, notes, lost = [], [], [], 0
    if not paths and len(parts) > 1:
        raise ValueError("projektā nav neviena audio ieraksta; ieliec svētrunas ierakstu laika līnijā, saglabā un mēģini vēlreiz")
    for res in parts:
        name = Path(str(res["path"]).replace("\\", "/")).name
        if not paths:                   # projektā vēl nav ieraksta: laiki no laika līnijas sākuma (kā programmas veidotajā projektā)
            C = [(0.0, 0.0, res["duration"])]
            notes.append("projektā nav audio ieraksta: titri likti no laika līnijas sākuma (ieraksts jāliek pašā sākumā)")
        else:
            best = max(paths, key=lambda u: _same(paths[u], res["path"]), default=None)
            uid = best if best is not None and _same(paths[best], res["path"]) else (pick(res, paths) if pick else None)
            C = veg_veidne.clips(tree, uid) if uid is not None else []
        if not C:
            notes.append(f"{name}: projektā nav")
            continue

        def at(t, C=C):
            for s, o, n in C:
                if o - .05 <= t < o + n:
                    return s + max(0.0, t - o), s + n
        t, m = veg_veidne.layout(merged(res["hits"]), named=not titles, words=words(res))
        for a, z, x in (t if titles else []):
            A = at(a)
            if A:
                T.append((A[0], min(A[0] + z - a, A[1]), x))
            else:
                lost += 1
        for a, x in (m if rv else []):
            A = at(a) or at(a - .3)
            if A:
                marks.append((A[0], x))
        for f in res.get("frazes", []):
            A = f.get("sel") and at(f["start"])
            if A:
                marks.append((A[0], f"{f['kind'].upper()}: {one(f['title'])[:60]}", min(f["end"] - f["start"], A[1] - A[0])))
    if not T and not marks:
        raise ValueError("projektā neatradu šīs svētrunas ierakstu (" + "; ".join(notes) + ")")
    b, added, busy = veg_veidne.merge(d, T, marks, theme)
    if lost:
        notes.append(f"{lost} titri izlaisti: šī vieta ierakstā ir izgriezta")
    if busy:
        notes.append(f"{busy} titri izlaisti: tajā vietā projektā jau ir titrs")
    tag = "rakstuvietas" if titles and rv else "titri" if titles else "marķieri"
    p, n = proj.with_name(f"{proj.stem} + {tag}.veg"), 1
    while p.exists():
        n += 1
        p = proj.with_name(f"{proj.stem} + {tag} ({n}).veg")
    p.write_bytes(b)
    return p, added, notes


def siblings(folder):
    """Tās pašas svētrunas citas daļas: mapes ar tādu pašu nosaukumu, tikai citu daļas numuru ("2. daļa ...")."""
    folder = Path(folder)
    rest = re.sub(r"^\d+\.?\s*", "", folder.name)
    if rest == folder.name:
        return [folder]
    found = [x for x in folder.parent.iterdir() if x.is_dir() and re.sub(r"^\d+\.?\s*", "", x.name) == rest and (x / "projekts.json").exists()]
    return sorted(found, key=lambda x: int(re.match(r"\d+", x.name)[0]))


def install(docs, data):
    """Ieliek skriptu mapē, ko lasa visas VEGAS Pro versijas, un atceras pēdējo datu failu."""
    m = Path(docs) / "Vegas Script Menu"
    m.mkdir(parents=True, exist_ok=True)
    shutil.copy(SCRIPT, m / SCRIPT.name)
    a = Path(os.environ["LOCALAPPDATA"]) / "RakstuVietuMeistars"
    a.mkdir(exist_ok=True)
    (a / "pedejais.txt").write_text(str(data), encoding="utf-8")
    return m


_REF = re.compile(r"/([^/]{2,40}?\d+\s*:\s*\d+[^/]{0,12})/\s*$")
_TXTREF = re.compile(r"((?:[1-5]\.\s*)?[A-ZĀČĒĢĪĶĻŅŠŪŽ][a-zāčēģīķļņšūž]+\.?\s+\d+\s*:\s*\d+(?:\s*-\s*\d+)?)")


def from_vegas(res, proj, pick=None, what="abi"):
    """Marķieri un titri no VEGAS projekta atpakaļ programmā (šī ieraksta laikā, arī ja projektā ieraksts ir sagriezts).
    what: "abi", "titri" (tikai titri) vai "markieri" (tikai “rv” un “/” marķieri). INTRO/REEL reģioni - vienmēr.
    -> dict(hits=[{ref, start, end, text, note}], unknown=[(sākums, beigas, marķiera teksts)], frazes=[{kind, start, end, title}])"""
    d = Path(proj).read_bytes()
    P = veg_veidne.read_project(d)
    tree = P["tree"]
    paths = veg_veidne.media_paths(tree)
    if not paths:                       # projektā vēl nav ieraksta (piem., programmas veidots): laiki no laika līnijas sākuma
        C = [(0.0, 0.0, res["duration"])]
    else:
        best = max(paths, key=lambda u: _same(paths[u], res["path"]), default=None)
        uid = best if best is not None and _same(paths[best], res["path"]) else (pick(res, paths) if pick else None)
        C = veg_veidne.clips(tree, uid) if uid is not None else []
    if not C:
        raise ValueError(f"projektā neatradu ierakstu {Path(str(res['path']).replace(chr(92), '/')).name}")
    dur = res["duration"]

    def back(T):
        for s, o, n in C:
            if s - .05 <= T <= s + n + .05:
                t = o + T - s
                return t if -.5 <= t <= dur + .5 else None
        return None
    hits = []
    for s, n, L in (P["titles"] if what != "markieri" else []):
        x = " ".join(L)
        m = _REF.search(x)
        t = back(s)
        if not m or t is None:
            continue
        ref, text = re.sub(r"\s+", " ", m[1]).strip(), x[:m.start()].strip()
        p = hits[-1] if hits else None
        if p and p["ref"] == ref and t - p["end"] < 3:                 # tā paša panta nākamā lapa
            p["end"] = max(p["end"], t + n)
            p["pages"].append(text)
            continue
        hits.append(dict(ref=ref, start=t, end=t + n, pages=[text], note="no VEGAS projekta"))
    ends, unknown, frz = [], [], []
    for s, n, x in P["marks"]:
        t = back(s)
        if t is None:
            continue
        k = re.match(r"\s*(INTRO|REEL)\w*\s*:?\s*(.*)", x, re.I)
        if n > 0 and k:
            frz.append(dict(kind="Intro" if k[1].upper() == "INTRO" else "Reels", start=t, end=min(dur, t + n), title=k[2].strip()))
        elif what == "titri":
            continue
        elif x.strip() == "/":
            ends.append(t)
        elif "rv" in x.lower() or _TXTREF.search(x):
            unknown.append([t, None, x.strip()])
    for h in hits:                                                     # beigas: "/" marķieris pēc titra, ja tāds ir tuvumā
        e = [t for t in ends if h["start"] < t <= h["end"] + 15]
        if e:
            h["end"] = max(h["end"], min(e))
        h["text"] = " ".join(h.pop("pages"))
    for u in unknown:
        e = [t for t in ends if u[0] < t <= u[0] + 60]
        u[1] = min(e) if e else u[0] + 6
    near = lambda t: any(h["start"] - 3 <= t <= h["end"] for h in hits)   # rv marķieris pie titra: tas jau ir
    unknown = [(a, z, x, (_TXTREF.search(x) or [None])[0]) for a, z, x in unknown if not near(a) or _TXTREF.search(x) and not near(a)]
    return dict(hits=hits, unknown=unknown, frazes=frz)
