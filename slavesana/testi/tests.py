"""Pilna pārbaude ar mākslīgām kamerām, kuru īstās nobīdes ir zināmas:  python testi/tests.py [mape] [daļa]
Daļas: analize (pirmā), pēc tam var reizē: viena, kadri, efekti, reels, izgriezt, sejas, vadiba, lecieni, hd, dazadi. Bez daļas - viss pēc kārtas.
"sejas" vajag opencv-python-headless un scikit-image (no tā ir fotogrāfija ar seju).
Katrā kamerā kadra augšā ir laika līnijas laiks kā 16 bitu svītrkods, tāpēc gala video var pārbaudīt kadru pa kadram."""
import os, subprocess, sys, tempfile, wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
D = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
D.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("SLAV_DATI", str(D / "dati"))
import numpy as np
import av
import modelis as M, montaza, rendere, riki, video

FPS, SR = 25, 48000
SONGS = [(20, 110), (150, 245)]
CAMS = {"1 kam solisti": (0.0, 280.0, (1, 1, 1)), "2 kam bungas": (7.32, 262.0, (1, .85, .8)), "4 kam zale": (12.88, 250.0, (.85, .9, 1))}


def sound():
    rng, n = np.random.default_rng(1), 290 * SR
    t, a = np.arange(n) / SR, np.zeros(n)
    for S, E in SONGS:
        x = slice(S * SR, E * SR)
        for i, r in enumerate((220, 277, 330, 440)):
            a[x] += .06 * np.sin(2 * np.pi * r * (1 + .12 * (t[x] // 4 % 3)) * t[x])
        for b in np.arange(S, E - .3, .5):
            i, L = int(b * SR), SR // 5
            a[i:i + L] += (.5 if round(b * 2) % 4 == 0 else .25) * rng.normal(size=L) * np.exp(-np.arange(L) / 1500)
    talk = np.ones(n, bool)
    for S, E in SONGS:
        talk[S * SR:E * SR] = False
    p = 0
    while p < n - SR:
        L = int(rng.uniform(.15, .45) * SR)
        v = rng.normal(size=L) * .15 * np.hanning(L)
        a[p:p + L] += v * talk[p:p + L]
        p += L + int(rng.uniform(.05, .5) * SR)
    return a


def make():
    a, rng = sound(), np.random.default_rng(2)

    def wav(f, x):
        with wave.open(str(f), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
            w.writeframes((np.clip(x, -1, 1) * 32000).astype(np.int16).tobytes())
    yy, xx = np.mgrid[0:360, 0:640]
    for ci, (name, (off, L, tint)) in enumerate(CAMS.items()):
        x = a[int(off * SR):int((off + L) * SR)] * .6
        wav(D / "x.wav", x + rng.normal(size=len(x)) * .01)
        p = subprocess.Popen([riki.ffmpeg(), "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "640x360", "-r", str(FPS), "-i", "-",
                              "-i", str(D / "x.wav"), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", str(D / f"{name}.mp4")], stdin=subprocess.PIPE)
        tex = (90 + 50 * np.sin(xx / (9 + 4 * ci)) * np.cos(yy / 13) + 60 * np.exp(-((xx - 200 - 90 * ci) ** 2 + (yy - 200) ** 2) / 5000))[..., None] * np.array(tint)
        tex = np.clip(tex, 0, 255).astype(np.uint8)
        for i in range(int(L * FPS)):
            t = off + i / FPS
            im = tex
            if ci == 1 and 60 < t < 75:                                   # kratīšanās
                im = np.roll(tex, tuple(rng.integers(-28, 28, 2)), (0, 1))
            im = im.copy()
            n = round(t * FPS)
            for b in range(16):
                im[:40, b * 40:b * 40 + 40] = 235 if n >> b & 1 else 16
            p.stdin.write(im.tobytes())
        p.stdin.close()
        p.wait()
    wav(D / "pults.wav", np.interp(np.arange(0, 230 * SR) * (1 - 5e-5) + 15.5 * SR, np.arange(len(a)), a))


def code(im):
    h, w = im.shape[:2]
    y = im[int(h * .055)].astype(int)
    return sum((y[int(w * (b + .5) / 16)] > 125) << b for b in range(16))


say, stop = (lambda f, m: None), riki.Stop()


def analize():
    if not (D / "pults.wav").exists():
        make()
    p = M.Project()
    for i, n in enumerate(CAMS):
        f = D / f"{n}.mp4"
        q = riki.probe(f)
        p.cams.append(M.Cam(n, M.guess_role(n, i), [M.Seg(f, len=q["len"], w=q["w"], h=q["h"], audio=q["audio"])]))
    p.desk = [M.Seg(D / "pults.wav", len=230)]
    p.size = (640, 360)
    assert [c.role for c in p.cams] == [0, 1, 2]
    montaza.sync(p, say, stop)
    for c, (off, *_ ) in zip(p.cams, CAMS.values()):
        s = c.segs[0]
        print(f"{c.name}: {s.start:.4f} s (īstā {off}) {s.note}")
        assert abs(s.start - off) < .02
    d = p.desk[0]
    print(f"pults: {d.start:.4f} (īstā 15.5), k={d.k:.2e}, {d.note}")
    assert d.ok and abs(d.start - 15.5) < .03
    montaza.find_sections(p)
    got = [(p.t(s["a"]), p.t(s["b"])) for s in p.sections]
    print("dziesmas:", got)
    assert len(got) == 2 and all(abs(x - y) < 6 for g, s in zip(got, SONGS) for x, y in zip(g, s))
    p.set.update(gopro=False, color=True)
    for mode in ("slavesana", "koncerts"):
        p.set["mode"] = mode
        montaza.edit_all(p, say, stop)
        for s in p.sections:
            sh = s["shots"]
            print(s["name"], s["info"], s["cams"])
            assert sh[0]["a"] == s["a"] and sh[-1]["b"] == s["b"] and all(x["b"] == y["a"] and x["cam"] != y["cam"] or x["b"] == y["a"] for x, y in zip(sh, sh[1:]))
            bad = [x for x in sh if x["cam"] == 1 and p.t(x["a"]) < 74.5 and p.t(x["b"]) > 60.5]
            assert not bad, ("kratīgs kadrs izmantots", bad)
        print("krāsas:", [c.gain for c in p.cams])
    p.save(D / "tests.slav")


def viena():
    """Visi faili iemesti vienā kamerā: jāsadala pa kamerām un jāsaliek pēc skaņas, nevis vienu aiz otra."""
    p = M.Project()
    segs = []
    for n in CAMS:
        q = riki.probe(D / f"{n}.mp4")
        segs.append(M.Seg(D / f"{n}.mp4", len=q["len"], w=q["w"], h=q["h"], audio=q["audio"], fps=q["fps"]))
    p.cams.append(M.Cam(D.name, 0, segs[::-1]))
    montaza.sync(p, say, stop)
    got = {Path(c.segs[0].path).stem: round(c.segs[0].start, 3) for c in p.cams}
    print(len(p.cams), "kameras:", [c.name for c in p.cams], got)
    assert len(p.cams) == 3 and all(len(c.segs) == 1 and c.segs[0].ok for c in p.cams)
    assert p.cams[0].name == "1 kam solisti" and all(abs(got[n] - v[0]) < .02 for n, v in CAMS.items())
    assert montaza.find_sections(p) == 2


def kadri():
    p = M.Project.load(D / "tests.slav")
    # kadru precizitāte: efekti izslēgti, jo svītrkods jālasa no vietas
    for s in p.sections:
        for x in s["shots"]:
            x["fx"] = ""
    p.set["fade_black"] = False
    out = D / "gala.mp4"
    rendere.render(p, [rendere.job(p, i) for i in range(len(p.sections))], out, say, stop, nv=False, quality=0)
    want = [f for s in p.sections for f in range(s["a"], s["b"])]
    err, skipped = [], 0
    with av.open(str(out)) as c:
        n = 0
        for i, fr in enumerate(c.decode(video=0)):
            n += 1
            f = want[i] if i < len(want) else -1
            sh = p.sections[p.section_at(f)]["shots"]
            L, _ = M.layers(sh, f)
            if len(L) != 1:
                skipped += 1
                continue
            err.append(code(fr.to_ndarray(format="gray")) - f)
    err = np.array(err)
    print(f"kadri: {n} no {len(want)}; pārbaudīti {len(err)}, precīzi {np.mean(err == 0):.1%}, lielākā nobīde {np.abs(err).max()} kadri")
    assert n == len(want) and np.abs(err).max() <= 1
    # skaņa pret video: gala skaņai jāsakrīt ar īsto skaņu tajā pašā laikā
    import skana
    a = skana.read8k(out)
    ref = sound()[p.sections[0]["a"] * SR // FPS:][::1]
    ref = ref[:len(ref) // 6 * 6].reshape(-1, 6).mean(1).astype(np.float32)
    r = skana.align(ref, a)
    print(f"skaņas nobīde gala video: {r[0] * 1000:.1f} ms")
    assert abs(r[0]) < .02


def efekti():
    p = M.Project.load(D / "tests.slav")
    # visi efekti un pārejas
    fx = [k for k in M.EFFECTS if k]
    sh = p.sections[1]["shots"]
    for i, x in enumerate(sh):
        x["fx"], x["dx"] = fx[i % len(fx)], .04
        x["slow"] = i == 5
        if i:
            x["d"], x["tr"] = 14, ("fade", "add", "flash", "fade")[i % 4]
    M.fix(sh)
    p.set.update(glow=True, contrast=True, fade_black=True)
    rendere.render(p, [rendere.job(p, 1)], D / "efekti.mp4", say, stop, nv=False, quality=0)
    q = riki.probe(D / "efekti.mp4")
    print("efekti.mp4:", q)
    assert abs(q["len"] - (p.sections[1]["b"] - p.sections[1]["a"]) / FPS) < .1


def reels():
    p = M.Project.load(D / "tests.slav")
    montaza.find_reels(p, 20, 1, say, stop)
    print("reels:", [(r["name"], (r["b"] - r["a"]) / FPS) for r in p.reels])
    rendere.render(p, [rendere.reel_job(p.reels[0])], D / "reel.mp4", say, stop, vertical=True, nv=False, quality=0)
    q = riki.probe(D / "reel.mp4")
    assert (q["w"], q["h"]) == (1080, 1920)
    print(montaza.chapters(p))
    # "Koncerts" -> "Slavēšana" un "Montēt": posmu numuri mainās, Reels paliek pie savām dziesmām (agrāk: cita dziesma vai kļūda saglabājot)
    assert p.set["mode"] == "koncerts" and len(p.reels) == 2
    was = [(p.sections[r["sec"]]["name"], r["a"], r["b"]) for r in p.reels]
    p.set["mode"] = "slavesana"
    montaza.edit_all(p, say, stop)
    now = [(p.sections[r["sec"]]["name"], r["a"], r["b"]) for r in p.reels]
    print("Reels pēc režīma maiņas:", [(r["sec"], n) for r, (n, *_) in zip(p.reels, now)])
    assert now == was and all(p.sections[r["sec"]]["a"] <= r["a"] < r["b"] <= p.sections[r["sec"]]["b"] and r["name"].endswith(f"({n})") for r, (n, *_) in zip(p.reels, now))
    rendere.render(p, [rendere.reel_job(p.reels[1])], D / "reel2.mp4", say, stop, vertical=True, size=(270, 480), nv=False, quality=0)
    p.set["mode"] = "koncerts"
    montaza.edit_all(p, say, stop)
    assert [(p.sections[r["sec"]]["name"], r["a"], r["b"]) for r in p.reels] == was


def izgriezt():
    """Izgrieztas vietas: gala video ir tieši paliekošie kadri pēc kārtas, skaņa tikpat gara, nodaļu laiki bez izgrieztā."""
    p = M.Project.load(D / "tests.slav")
    assert all(M.skips(s) == [] and M.kept(s) == [(s["a"], s["b"])] for s in p.sections), "vecs projekts bez izgriezumiem"
    for s in p.sections:
        for x in s["shots"]:
            x["fx"] = ""
    p.set["fade_black"] = False
    si = next(i for i, s in enumerate(p.sections) if s["kind"] == "song")
    sec = p.sections[si]
    a, b, sh = sec["a"], sec["b"], sec["shots"]
    tr = next((x for x in sh[2:] if x["d"]), None)             # viens izgriezums sākas tieši pārejas vidū
    m0 = tr["a"] if tr else a + 700
    M.add_skip(sec, a, a + 60)                                 # nogriezts sākums
    M.add_skip(sec, m0, m0 + 333)                              # vidus
    M.add_skip(sec, m0 + 300, m0 + 420)                        # pārklājas ar iepriekšējo: jāapvieno
    M.add_skip(sec, b - 203, b - 200), M.add_skip(sec, b - 198, b - 150)      # 2 kadru gabaliņš pa vidu nepaliek
    M.add_skip(sec, b - 3, b + 50)                             # pāri posma beigām: apgriež
    print("izgriezts:", sec["skip"], "paliek:", M.kept(sec))
    assert sec["skip"] == [[a, a + 60], [m0, m0 + 420], [b - 203, b - 150], [b - 3, b]]
    assert M.kept(sec) == [(a + 60, m0), (m0 + 420, b - 203), (b - 150, b - 3)]
    assert p.skip_at(m0 + 5) == (si, 1) and p.skip_at(m0 - 1) is None and p.play_from(m0 + 5) == m0 + 420 and p.play_from(b - 2) == b
    q = M.Project.load(D / "tests.slav")                       # saglabāšana un ielāde
    q.sections[si]["skip"] = sec["skip"]
    q.save(D / "izgriezts.slav")
    assert M.Project.load(D / "izgriezts.slav").sections[si]["skip"] == sec["skip"]
    jobs = rendere.jobs(p, [si])
    print("darbi:", jobs)
    assert [(j[1], j[2]) for j in jobs] == M.kept(sec) and all(j[3] == j[4] == 0 for j in jobs)
    assert jobs[0][5] == .5 and jobs[-1][6] == 2.0 and jobs[0][6] == jobs[1][5] == jobs[1][6] == jobs[2][5] == rendere.JOIN
    p.set["fade_black"] = True                                 # melnais tikai faila īstajā sākumā un beigās
    j = rendere.jobs(p, [si])
    assert j[0][3] > 0 and j[-1][4] > 0 and not any(x[4] for x in j[:-1]) and not any(x[3] for x in j[1:])
    e = rendere.edges(p, si)
    assert e[0] == p.sections[0]["a"] and e[1] == p.sections[-1]["b"], e      # koncerts: viens fails no visiem posmiem
    p.set["mode"] = "slavesana"
    e = rendere.edges(p, si)
    assert e[:2] == (a + 60, b - 3) and e[2] > 0 and e[3] > 0, e
    p.set.update(mode="koncerts", fade_black=False)
    out = D / "izgriezts.mp4"
    rendere.render(p, jobs, out, say, stop, nv=False, quality=0)
    want = [f for k in M.kept(sec) for f in range(*k)]
    err, joins = [], []
    with av.open(str(out)) as c:
        n = 0
        for i, fr in enumerate(c.decode(video=0)):
            n += 1
            f = want[i] if i < len(want) else -1
            k = M.piece(sec, f)
            L, _ = M.layers(M.clip(sh, *k), f) if k else ([], 0)
            if len(L) != 1:
                continue
            err.append(code(fr.to_ndarray(format="gray")) - f)
            if f - k[0] < 2 or k[1] - f <= 2:
                joins.append(err[-1])
    with av.open(str(out)) as c:
        fr = list(c.decode(audio=0))
        na, sr = sum(x.samples for x in fr), fr[0].sample_rate
    err = np.array(err)
    print(f"kadri: {n} no {len(want)}; pārbaudīti {len(err)}, precīzi {np.mean(err == 0):.1%}, lielākā nobīde {np.abs(err).max()} kadri; pie savienojumiem {[int(x) for x in joins]}")
    assert n == len(want) and np.abs(err).max() <= 1 and len(joins) >= 10 and not any(joins), "pie savienojuma nedrīkst būt neviens izgriezts kadrs"
    print(f"skaņa: {na / sr:.3f} s, video {len(want) / FPS:.3f} s")
    assert abs(na / sr - len(want) / FPS) < .06
    import skana
    got, src = skana.read8k(out), sound()
    ref = np.concatenate([src[k0 * SR // FPS:k1 * SR // FPS] for k0, k1 in M.kept(sec)])
    ref = ref[:len(ref) // 6 * 6].reshape(-1, 6).mean(1).astype(np.float32)
    cut = (m0 - a - 60) * 8000 // FPS                           # katrai pusei no vidējā savienojuma atsevišķi
    r0, r1 = skana.align(ref[:cut], got[:cut]), skana.align(ref[cut:], got[cut:])
    print(f"skaņas nobīde pirms izgriezuma {r0[0] * 1000:.1f} ms, pēc {r1[0] * 1000:.1f} ms")
    assert abs(r0[0]) < .02 and abs(r1[0]) < .02
    # nodaļas: laiki gatavajā video
    p = M.Project.load(D / "tests.slav")
    base = montaza.chapters(p)
    s0, s1, s2 = p.sections[0], p.sections[si], [s for s in p.sections if s["kind"] == "song"][1]
    M.add_skip(s0, s0["a"] + 50, s0["a"] + 50 + 5 * FPS), M.add_skip(s1, s1["a"] + 200, s1["a"] + 200 + 8 * FPS)
    ch = montaza.chapters(p)
    print(base, ch, sep="")
    sec_ = lambda line: sum(int(x) * k for x, k in zip(line.split()[0].split(":")[::-1], (1, 60, 3600)))
    t = lambda txt, n: next(sec_(l) for l in txt.splitlines() if f" {n}. " in l)
    assert t(base, 1) - t(ch, 1) == 5 and t(base, 2) - t(ch, 2) == 13, (base, ch)
    assert abs(t(ch, 2) - (s2["a"] - s0["a"]) / FPS + 13) <= 1
    M.add_skip(s1, s1["a"], s1["b"])                           # pilnībā izgriezta dziesma: nav ne video, ne nodaļās
    assert M.kept(s1) == [] and si not in rendere.exported(p) and s1["name"] not in montaza.chapters(p)
    assert all(j[0] != si for j in rendere.jobs(p, rendere.exported(p)))
    p = M.Project.load(D / "tests.slav")                       # posms bez montāžas gala video nenonāk: nodaļu laiki to neskaita
    s0, s2 = p.sections[0], [s for s in p.sections if s["kind"] == "song"][1]
    assert s0["kind"] != "song" and t(montaza.chapters(p), 1) == (s0["b"] - s0["a"]) // FPS
    s0["shots"] = []
    js, ch = rendere.jobs(p, rendere.exported(p)), montaza.chapters(p)
    at = sum(j[2] - j[1] for j in js[:next(k for k, j in enumerate(js) if p.sections[j[0]] is s2)]) / FPS
    print("bez pirmā runas posma:", ch.replace("\n", " | "), f"(2. dziesma failā sākas {at:.1f} s)")
    assert t(ch, 1) == 0 and abs(t(ch, 2) - at) <= 1 and "Sākums" not in ch
    s2["shots"] = []                                           # nesamontēta dziesma: nav video, nav nodaļās
    assert s2["name"] not in montaza.chapters(p)
    # Reels nepārklājas ar izgriezto
    p = M.Project.load(D / "tests.slav")
    montaza.find_reels(p, 20, 1, say, stop)
    r = next(r for r in p.reels if r["sec"] == si)
    mid = (r["a"] + r["b"]) // 2
    M.add_skip(p.sections[si], mid - 100, mid + 100)
    p.clean_reels()
    assert all(x["sec"] != si for x in p.reels), "klips pāri izgrieztajam jāizmet"
    montaza.find_reels(p, 20, 1, say, stop)
    r2 = next(x for x in p.reels if x["sec"] == si)
    print("reel bija", (r["a"], r["b"]), "izgriezts", p.sections[si]["skip"], "jaunais", (r2["a"], r2["b"]))
    assert r2["b"] <= mid - 100 or r2["a"] >= mid + 100
    # runas posmu izgriezumi paliek pēc "Montēt" koncertam
    M.add_skip(p.sections[0], p.sections[0]["a"] + 30, p.sections[0]["a"] + 90)
    keep = [list(map(list, M.skips(s))) for s in p.sections]
    montaza.fill_speech(p)
    assert [M.skips(s) for s in p.sections] == keep


def _shaky(p):
    return [x for s in p.sections for x in s["shots"] if x["cam"] == 1 and p.t(x["a"]) < 74.5 and p.t(x["b"]) > 60.5]


def _sound(p, s):
    """Kadri posmā ir kārtībā: pēc kārtas, bez caurumiem, katram ir kamera, kas tajā laikā filmē."""
    sh = s["shots"]
    assert sh and sh[0]["a"] == s["a"] and sh[-1]["b"] == s["b"] and all(x["b"] == y["a"] for x, y in zip(sh, sh[1:]))
    for x in sh:
        assert x["a"] < x["b"] and 0 <= x["cam"] < len(p.cams) and x["fx"] in M.EFFECTS, x
        assert p.cams[x["cam"]].seg(p.t(x["a"]), p.t(x["b"]) - 1 / FPS), ("kamera šeit nefilmē", x)


def sejas():
    """Seju meklēšana uz īstas fotogrāfijas, kas kustas pa kadru; kadrēšana uz seju priekšskatījumā un gala video."""
    import time, cv2
    from skimage import data
    FX, FY, FH = .4345, .235, 113 / 512                        # sejas centrs un augstums fotogrāfijā (acis ~y 102, mute ~143 no 512)
    L, SZ = 20, 720
    clip = D / "seja.mp4"
    if not clip.exists():
        cv2.imwrite(str(D / "seja.png"), data.astronaut()[..., ::-1])
        riki.run(["-f", "lavfi", "-i", f"color=c=0x39424e:s=1920x1080:r={FPS}:d={L}", "-loop", "1", "-i", D / "seja.png", "-f", "lavfi", "-i", f"sine=f=330:d={L}",
                  "-filter_complex", f"[1:v]scale={SZ}:{SZ}[a];[0:v][a]overlay=x='if(lt(t,6),100+100*t,700)':y='if(lt(t,6),100+20*t,220)'",
                  "-t", L, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", clip])
    true = lambda t: ((np.where(t < 6, 100 + 100 * t, 700) + FX * SZ) / 1920, (np.where(t < 6, 100 + 20 * t, 220) + FY * SZ) / 1080)
    q = riki.probe(clip)
    p = M.Project()
    p.cams = [M.Cam("seja", M.SOLO, [M.Seg(clip, 0.0, q["len"], w=q["w"], h=q["h"], audio=True, ok=True, fps=q["fps"])])]
    p.size, p.length = (960, 540), q["len"]
    p.sections = [montaza.section(p, "Seja", "song", 0, L)]
    p.set.update(fade_black=False, color=False, gopro=False)
    assert video.faces_ok() and video.detector() is not None, "nav OpenCV vai sejas.onnx"
    video.prepare(p, say, stop)
    dd = video._dir(clip, p.fps)
    (dd / "0.sejas.npz").unlink(missing_ok=True)
    t0 = time.time()
    n = video.find_faces(p, say, stop, workers=1)
    dt = time.time() - t0
    print(f"seju meklēšana: {n} kadri, {1000 * dt / n:.1f} ms uz kadru (viens kodols, ar nolasīšanu); stunda vienas kameras video = ap {dt / n * 7500 / 60:.1f} min")
    mt = (dd / "0.sejas.npz").stat().st_mtime_ns
    assert n >= 2 * L - 2 and video.find_faces(p, say, stop) == 0 and (dd / "0.sejas.npz").stat().st_mtime_ns == mt, "gatavs gabals nav jāskata otrreiz"
    assert not video.needed(p), "seju fails nedrīkst traucēt mazo kopiju pārbaudi"
    T, F = video.faces(p, p.cams[0], 0, L)
    on = F[:, 0, 3] > 0
    tx, ty = true(T)
    ex, ey = np.abs(F[:, 0, 0] - tx)[on], np.abs(F[:, 0, 1] - ty)[on]
    print(f"paraugi {len(T)} ({len(T) / L:.2f} sekundē), seja atrasta {on.mean():.0%}; lielākā kļūda x {ex.max():.3f}, y {ey.max():.3f} (kadra daļas); "
          f"augstums {np.median(F[on, 0, 2]):.3f} (īstais ap {FH * SZ / 1080:.3f})")
    assert on.mean() >= .95 and ex.max() < .03 and ey.max() < .03 and abs(np.median(F[on, 0, 2]) - FH * SZ / 1080) < .04 and (F[:, 1, 3] == 0).all()
    fc = montaza.Faces(T, F)
    m, sx, sy = fc.main(7, 20), *true(np.array(10.0))
    print("galvenā seja stāvošajā daļā:", m, "īstā:", (float(sx), float(sy)))
    assert m and abs(m[0] - sx) < .02 and abs(m[1] - sy) < .02 and fc.main(0, 6) is None, "kustīgai sejai nekustīgs izgriezums neder"
    assert fc.score(7, 20)[0] > .95 and fc.score(30, 40) is None and montaza.focus(p, p.cams[0], 200, 400)
    # automātiskā montāža izmanto sejas
    montaza.edit_all(p, say, stop)
    sec = p.sections[0]
    print(sec["info"], sec["cams"], [(x["a"], x["fx"], x["px"], x["py"], x["cx"]) for x in sec["shots"]])
    assert "seja redzama" in sec["cams"]["0"] and any(x["px"] is not None and abs(x["px"] - sx) < .02 and x["cx"] == x["px"] for x in sec["shots"])
    # kadrēšana: tas pats taisnstūris priekšskatījumā un gala video, un seja tajā ir tur, kur jābūt
    sec["a"], kinds = 150, ("punch", "push", "pull", "zoom_in", "close")
    sec["shots"] = [M.shot(150 + 70 * i, 220 + 70 * i, 0, fx=k) for i, k in enumerate(kinds)]
    for x in sec["shots"]:
        assert montaza.aim(p, x) and abs(x["px"] - sx) < .02 and abs(x["py"] - sy) < .02 and x["cx"] == x["px"]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import skats
    comp, det = skats.Composer(p), video.detector()

    def find(im):
        """Lielākā seja attēlā (x, y, augstums attēla daļās); attēlu ieliek meklētāja kadrā, to neizstiepjot."""
        h, w = im.shape[:2]
        k = min(video.DW / w, video.DH / h)
        c = np.zeros((video.DH, video.DW, 3), np.uint8)
        sm = cv2.resize(np.ascontiguousarray(im[..., ::-1]), (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA)
        c[:sm.shape[0], :sm.shape[1]] = sm
        v = max(det(c), key=lambda v: v[2], default=None)
        return v and (v[0] * video.DW / sm.shape[1], v[1] * video.DH / sm.shape[0], v[2] * video.DH / sm.shape[0])

    def preview(f, vert):
        w, h = (270, 480) if vert else (960, 540)
        im = QImage(w, h, QImage.Format_RGB888)
        g = QPainter(im)
        assert comp.draw(g, QRect(0, 0, w, h), f, vert)
        g.end()
        return np.frombuffer(im.constBits(), np.uint8).reshape(h, im.bytesPerLine())[:, :w * 3].reshape(h, w, 3).copy()
    for vert, size, name in ((False, (960, 540), "seja_gala.mp4"), (True, (270, 480), "seja_916.mp4")):
        rendere.render(p, [rendere.job(p, 0)], D / name, say, stop, size=size, vertical=vert, nv=False, quality=2)
        with av.open(str(D / name)) as c:
            fr = [x.to_ndarray(format="rgb24") for x in c.decode(video=0)]
        assert len(fr) == 350
        worst = [0, 0, 0]
        for x in sec["shots"]:
            for f in (x["a"] + 2, (x["a"] + x["b"]) // 2, x["b"] - 2):
                x0, y0, x1, y1, _ = M.rect(x, (f - x["a"]) / (x["b"] - x["a"] - 1), vert, M.amt(p.set))
                assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1 and abs((x1 - x0) - (y1 - y0)) < 1e-9
                px = .5 + (x["px"] - M.vcx(x)) * 256 / 81 if vert else x["px"]
                want = (px - x0) / (x1 - x0), (x["py"] - y0) / (y1 - y0)                # kur sejai jābūt gatavajā kadrā
                a, b = find(fr[f - 150]), find(preview(f, vert))
                assert a and b, ("seja nav atrasta gatavajā kadrā", x["fx"], f, vert)
                dif = np.abs(fr[f - 150].astype(int) - preview(f, vert)).mean()
                worst = [max(worst[0], abs(a[0] - want[0]), abs(a[1] - want[1])), max(worst[1], abs(a[0] - b[0]), abs(a[1] - b[1])), max(worst[2], dif)]
                if x["fx"] == "punch" or x["fx"] == "push" and f == x["b"] - 2 or x["fx"] == "pull" and f == x["a"] + 2:
                    assert abs(want[0] - .5) < .06 and .3 < want[1] < .45, ("seja nav kadra augšējā trešdaļā", x["fx"], want)
                    assert y1 - y0 <= .83 and a[2] > 1.15 * FH * SZ / 1080, "tuvplānā sejai jābūt lielākai"
        print(f"{'9:16' if vert else '16:9'}: sejas vieta gala video pret aprēķināto līdz {worst[0]:.3f}, priekšskatījums pret gala video līdz {worst[1]:.3f} (kadra daļas), "
              f"attēlu atšķirība līdz {worst[2]:.1f} no 255")
        assert worst[0] < .03 and worst[1] < .025 and worst[2] < 12
    comp.rd.close()
    # kameras maiņai līdzi nāk jaunās kameras seja (vai nekāda)
    x = sec["shots"][0]
    p.set["smart"] = False
    assert montaza.aim(p, x) is None and x["px"] is None and x["py"] is None
    # dators bez OpenCV: nekas nesabrūk, montāža notiek bez sejām
    p.set["smart"], cv, sys.modules["cv2"] = True, sys.modules.get("cv2"), None
    try:
        (dd / "0.sejas.npz").unlink()
        assert not video.faces_ok() and video.detector() is None and video.find_faces(p, say, stop) == 0
        sec["a"] = 0
        montaza.edit_all(p, say, stop)
        assert sec["shots"] and all(x["px"] is None for x in sec["shots"]) and not (dd / "0.sejas.npz").exists() and "seja" not in sec["cams"]["0"]
    finally:
        sys.modules["cv2"] = cv
    print("bez OpenCV: montāža notiek bez sejām")


def vadiba():
    """Efektu stiprums, griezumu temps, "cik bieži rādīt", veci projekti."""
    import json
    d = json.loads((D / "tests.slav").read_text(encoding="utf-8"))
    for c in d["cams"]:                                        # iepriekšējās versijas projekts: bez jaunajiem laukiem
        c.pop("freq", None)
    for s in d["sections"]:
        s.pop("skip", None)
        for x in s["shots"]:
            x.pop("px", None), x.pop("py", None)
    for k in ("smart", "punch", "fx_amt", "tempo"):
        d["set"].pop(k, None)
    (D / "vecs.slav").write_text(json.dumps(d), encoding="utf-8")
    p = M.Project.load(D / "vecs.slav")
    assert all(c.freq == 1 for c in p.cams) and p.set["fx_amt"] == 1 and p.set["tempo"] == .5 and p.set["smart"] and M.amt({}) == 1.0
    for s in p.sections:
        for x in s["shots"]:
            for fx in M.EFFECTS:
                r = M.rect(dict(x, fx=fx), .5, False, M.amt(p.set)), M.rect(dict(x, fx=fx), .5, True, M.amt(p.set))
                assert all(0 <= v[0] < v[2] <= 1 and 0 <= v[1] < v[3] <= 1 for v in r)
    a, _ = montaza.main_audio(p)
    songs = [s for s in p.sections if s["kind"] == "song"]
    for s in p.sections:
        montaza.edit_section(p, s, a)
        _sound(p, s)
    # stiprums: tuvinājuma lielums
    z = [1 - M.rect(M.shot(0, 100, 0, fx="zoom_in"), 1, False, k)[2] + M.rect(M.shot(0, 100, 0, fx="zoom_in"), 1, False, k)[0] for k in M.AMT]
    pan = [M.rect(M.shot(0, 100, 0, fx="pan_r"), 1, False, k)[0] - M.rect(M.shot(0, 100, 0, fx="pan_r"), 0, False, k)[0] for k in M.AMT]
    push = [1 - (lambda r: r[2] - r[0])(M.rect(M.shot(0, 100, 0, fx="push", px=.5, py=.4), 1, False, k)) for k in M.AMT]
    print("lēns pietuvinājums:", np.round(z, 3), "panorāmas ceļš:", np.round(pan, 3), "pietuvinājums uz seju:", np.round(push, 3))
    assert np.allclose(z, (.06, .10, .15)) and pan[0] < pan[1] < pan[2] and np.allclose(pan[1], .09) and push[0] < push[1] < push[2] <= .25 + 1e-9
    assert M.rect(M.shot(0, 100, 0, fx="zoom_in"), .5, False, 1.0)[0] == M.rect(M.shot(0, 100, 0, fx="zoom_out"), .5, False, 1.0)[0]
    r0, r1 = M.rect(M.shot(0, 9, 0, fx="push", px=.2, py=.3), 0), M.rect(M.shot(0, 9, 0, fx="push", px=.2, py=.3), 1)
    rm = M.rect(M.shot(0, 9, 0, fx="push", px=.2, py=.3), .37)
    assert np.allclose(rm[:4], [x + (y - x) * .37 for x, y in zip(r0[:4], r1[:4])]), "kustībai jābūt taisnai: tā to zīmē gala video"

    def stats(**kw):
        """Visas dziesmas ar 6 variantiem: (kadru skaits, kadri ar kustību, katras kameras laiks)."""
        st, fr = dict(p.set), [c.freq for c in p.cams]
        p.set.update({k: v for k, v in kw.items() if k != "freq"})
        for c, f in zip(p.cams, kw.get("freq", fr)):
            c.freq = f
        n, fx, tm = 0, 0, [0] * len(p.cams)
        for seed in range(1, 7):
            for s in songs:
                montaza.edit_section(p, s, a, seed)
                _sound(p, s)
                assert not _shaky(p), "kratīgs kadrs izmantots"
                n, fx = n + len(s["shots"]), fx + sum(bool(x["fx"]) for x in s["shots"])
                for x in s["shots"]:
                    tm[x["cam"]] += x["b"] - x["a"]
        p.set = st
        for c, f in zip(p.cams, fr):
            c.freq = f
        return n, fx, [round(v / sum(tm), 3) for v in tm]
    base = stats()
    assert stats() == base, "tie paši iestatījumi un variants: tā pati montāža"
    e = [stats(fx_amt=k, hall_pan=False) for k in range(3)]
    print("kadri ar kustību (maigi, vidēji, izteikti):", [x[1] for x in e], "no", [x[0] for x in e])
    assert e[0][1] < e[1][1] < e[2][1]
    t = [stats(tempo=v) for v in (0, .5, 1)]
    print("kadru skaits (mierīgāk, normāli, ātrāk):", [x[0] for x in t])
    assert t[0][0] < t[1][0] < t[2][0] and t[2][0] > 1.5 * t[0][0] and t[1] == base
    for ci, c in enumerate(p.cams):
        lo, hi = (stats(freq=[1 if j != ci else f for j in range(len(p.cams))])[2][ci] for f in (0, 2))
        print(f"{c.name}: ekrāna laiks retāk {lo:.0%}, normāli {base[2][ci]:.0%}, biežāk {hi:.0%}")
        assert lo < base[2][ci] < hi and hi > 1.4 * lo
    q = M.Project.load(D / "vecs.slav")                         # saglabājas un ielādējas
    q.cams[2].freq, q.set["tempo"], q.set["fx_amt"] = 0, .8, 2
    q.save(D / "vadiba.slav")
    q = M.Project.load(D / "vadiba.slav")
    assert q.cams[2].freq == 0 and q.cams[0].freq == 1 and q.set["tempo"] == .8 and q.set["fx_amt"] == 2


def lecieni():
    """Tuvplāna lēcieni (punch-in) ar izdomātām sejām: tikai īstās vietās, nekad divi pēc kārtas, kadri vienmēr derīgi."""
    p = M.Project.load(D / "tests.slav")
    a, _ = montaza.main_audio(p)
    real = video.faces

    def fake(proj, cam, S, E):
        """1. kamerā seja ir vienmēr, izņemot 40.-56. sekundi (solists aizgājis); 2. kamerā mazāka seja; zālei nav."""
        ci = proj.cams.index(cam)
        s = cam.segs[0]
        T = np.arange(max(S, s.start), min(E, s.end), .48)
        F = np.zeros((len(T), video.FK, 4), np.float32)
        if ci == 0:
            F[:, 0] = (.4, .35, .12, .9)
            F[(T > 40) & (T < 56)] = 0
        elif ci == 1:
            F[:, 0] = (.62, .4, .07, .8)
        return (T, F) if ci < 2 else (np.zeros(0), F[:0])
    songs = [s for s in p.sections if s["kind"] == "song"]
    p.set.update(fx_amt=2, punch=True, smart=True, hall_pan=True)

    def go(seeds=range(1, 9), secs=None):
        n, solo = 0, 0
        for seed in seeds:
            for s in (secs or p.sections):
                montaza.edit_section(p, s, a, seed)
                _sound(p, s)
                sh = s["shots"]
                for i, x in enumerate(sh):
                    if x["fx"] == "punch":
                        n += 1
                        y = sh[i - 1]
                        assert i and y["cam"] == x["cam"] and y["fx"] != "punch" and not x["d"] and x["px"] is not None and x["b"] - x["a"] >= FPS, (y, x)
                        assert p.cams[x["cam"]].role != M.HALL and p.cams[x["cam"]].segs[0].h >= 1080
                        r = M.rect(x, 0, False, M.amt(p.set))
                        assert 0 <= r[0] and r[2] <= 1 and 0 <= r[1] and r[3] <= 1 and r[2] - r[0] >= .75 - 1e-9, r
                    if x["cam"] == 0:
                        solo += max(0, min(x["b"], 56 * FPS) - max(x["a"], 40 * FPS))
                runs = []                                      # kameras pēc kārtas: [vai šajā reizē bija tuvplāns]
                for i, x in enumerate(sh):
                    if i and sh[i - 1]["cam"] == x["cam"] and not x["d"]:
                        runs[-1] += x["fx"] == "punch"
                    else:
                        runs.append(int(x["fx"] == "punch"))
                assert max(runs) <= 1 and not any(u and v for u, v in zip(runs, runs[1:])), ("divi tuvplāna lēcieni pēc kārtas", runs)
                assert not _shaky(p), "kratīgs kadrs izmantots"
        return n, solo
    base = go()
    assert base[0] == 0, "bez sejām un ar mazu video tuvplāna lēcienu nav"
    video.faces = fake
    try:
        small = go()
        assert small[0] == 0, "360 rindu video: tuvplāns būtu neass"
        print(f"solists aizgājis no kadra (40.-56. s): 1. kameras laiks tur {base[1] / FPS / 8:.1f} s bez sejām -> {small[1] / FPS / 8:.1f} s ar sejām (vidēji variantā)")
        assert small[1] < .8 * base[1]
        for c in p.cams:
            c.segs[0].h = 1080
        n = go()[0]
        info = songs[0]["info"]
        fx = sorted({x["fx"] for s in songs for x in s["shots"]})
        print(f"tuvplāna lēcieni 8 variantos: {n}; pēdējā: {info}; efekti: {fx}")
        assert n >= 8 and "push" in fx
        assert all(x["px"] is not None and x["cx"] == x["px"] for s in songs for x in s["shots"] if x["cam"] == 0 and x["fx"] in ("push", "pull", "punch"))
        for s in songs:
            s["style"] = 2                                     # lēnā dziesmā nav
        assert go(range(1, 4), songs)[0] == 0 and not any(x["fx"] == "punch" for s in p.sections for x in s["shots"])
        for s in songs:
            s["style"] = 1
        p.set["punch"] = False
        assert go(range(1, 4))[0] == 0
        p.set.update(punch=True, smart=False)
        assert go(range(1, 4))[0] == 0 and not any(x["px"] is not None for s in p.sections for x in s["shots"])
        p.set.update(smart=True, fade_black=False)
        s = songs[0]                                           # gala video ar lēcieniem: kadru skaits precīzs
        seed = next(k for k in range(1, 40) if montaza.edit_section(p, s, a, k) or sum(x["fx"] == "punch" for x in s["shots"]) >= 2)
        k = next(i for i, x in enumerate(s["shots"]) if x["fx"] == "punch")
        f0, f1 = s["shots"][max(0, k - 2)]["a"], s["shots"][min(len(s["shots"]) - 1, k + 3)]["b"]
        out = D / "lecieni.mp4"
        rendere.render(p, [(p.sections.index(s), f0, f1, 0, 0, 0, 0)], out, say, stop, nv=False, quality=0)
        with av.open(str(out)) as c:
            fr = [x.to_ndarray(format="gray") for x in c.decode(video=0)]
        x = s["shots"][k]
        cut = np.abs(fr[x["a"] - f0].astype(int) - fr[x["a"] - f0 - 1]).mean(), np.abs(fr[x["a"] - f0 - 1].astype(int) - fr[x["a"] - f0 - 2]).mean()
        print(f"variants {seed}: gala video {len(fr)} kadri no {f1 - f0}; attēla lēciens tuvplāna sākumā {cut[0]:.1f} (kadru pirms tam {cut[1]:.1f})")
        assert len(fr) == f1 - f0 and cut[0] > 4 * cut[1] + 2
    finally:
        video.faces = real


def _luma(path):
    """Katra kadra vidējais gaišums (bez svītrkoda rindām augšā)."""
    with av.open(str(path)) as c:
        return np.array([fr.to_ndarray(format="gray")[60:].mean() for fr in c.decode(video=0)])


def hd():
    """Īsta izmēra (1920x1080) video: izgriezti kadri (tuvplāns, tuvāks, spoguļots + tuvāks), kas ar blakus kadru savienoti ar griezumu,
    16:9 un 9:16. Ar 640x360 testa video šī kļūda (dažāds SAR pie concat) nebija redzama."""
    clip = D / "hd.mp4"
    if not clip.exists():
        riki.run(["-f", "lavfi", "-i", f"testsrc2=s=1920x1080:r={FPS}:d=7", "-f", "lavfi", "-i", "sine=f=330:d=7",
                  "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", clip])
    q = riki.probe(clip)
    p = M.Project()
    p.cams = [M.Cam("hd", M.SOLO, [M.Seg(clip, 0.0, q["len"], w=q["w"], h=q["h"], audio=True, ok=True, fps=q["fps"])])]
    p.size, p.length = (1920, 1080), q["len"]
    kinds = ("", "punch", "", "close", "", "mirror_close", "")
    p.sections = [montaza.section(p, "HD", "song", 0, 20 * len(kinds) / FPS)]
    p.sections[0]["shots"] = [M.shot(20 * i, 20 * i + 20, 0, fx=k, px=.4 if k == "punch" else None, py=.35 if k == "punch" else None) for i, k in enumerate(kinds)]
    p.set.update(fade_black=False, color=False, loud=False)
    for amt in (0, 1):                                         # "Maigi" un "Vidēji": dažāds izgriezuma izmērs
        p.set["fx_amt"] = amt
        for vert in (False, True):
            out = D / f"hd_{amt}_{int(vert)}.mp4"
            rendere.render(p, [rendere.job(p, 0)], out, say, stop, vertical=vert, nv=False, quality=0)
            q = riki.probe(out)
            with av.open(str(out)) as c:
                n = sum(1 for _ in c.decode(video=0))
            print(f"{'9:16' if vert else '16:9'}, stiprums {M.AMTS[amt]}: {q['w']}x{q['h']}, {n} kadri")
            assert (q["w"], q["h"]) == ((1080, 1920) if vert else (1920, 1080)) and n == 20 * len(kinds)


def dazadi():
    """Melnā izeja neatkarīga no gabaliem; gari īsu kadru virknes; zāles kameras bez seju meklēšanas; žurnāls un failu pārlikšana."""
    import time
    p = M.Project.load(D / "tests.slav")
    p.set.update(mode="slavesana", fade_black=True, glow=False, contrast=False)
    si = next(i for i, s in enumerate(p.sections) if s["kind"] == "song")
    sec = p.sections[si]
    for x in sec["shots"]:
        x["fx"] = ""
    # 1) beigas nogrieztas 12 kadrus aiz griezuma: pēdējais renderēšanas gabals agrāk bija 12 kadri un melnā izeja tikai 6 kadri
    k = next(i for i, x in enumerate(sec["shots"]) if i >= 8 and i % 4 == 0 and not x["d"] and x["b"] - x["a"] > 30)
    cut = sec["shots"][k]["a"] + 12
    M.add_skip(sec, cut, sec["b"])
    j = rendere.jobs(p, [si])[0]
    e = rendere.edges(p, si)
    assert (j[1], j[2]) == (sec["a"], cut) == e[:2] and e[3] == round(1.5 * FPS) and e[2] == FPS, (j, e)
    shots = M.clip(sec["shots"], j[1], j[2])
    old, new = rendere._pieces(shots, j[1], j[2]), rendere._pieces(shots, j[1], j[2], lo=j[1] + e[2], hi=j[2] - e[3])
    print("gabali faila beigās agrāk:", old[-2:], "tagad:", new[-2:], "melnā izeja:", e[3], "kadri")
    assert old[-1][1] - old[-1][0] < e[3] <= new[-1][1] - new[-1][0] and new[0][1] - new[0][0] >= e[2] and new[0][0] == j[1] and new[-1][1] == j[2]
    assert all(a < b and b == c for (a, b), (c, _) in zip(new, new[1:]))
    f0 = cut - 150                                             # gala video: pēdējie 6 s, ar ieeju un izeju
    out = D / "izeja.mp4"
    rendere.render(p, [(si, f0, cut, 1.0, 1.5, .5, 1.0)], out, say, stop, nv=False, quality=0)
    y = _luma(out)
    fi, fo = rendere.fade_frames(p, f0, cut, 1.0, 1.5)
    full = np.median(y[fi + 5:len(y) - fo - 5])
    rel = [round(float(v / full), 2) for v in (y[fi // 2], y[len(y) - fo - 2], y[len(y) - fo // 2], y[-1])]
    print(f"gaišums pret pilnu: ieejas vidū {rel[0]}, tieši pirms izejas {rel[1]}, izejas vidū {rel[2]}, pēdējā kadrā {rel[3]}")
    assert len(y) == 150 and (fi, fo) == (25, 38) and .3 < rel[0] < .7 and rel[1] > .9 and .3 < rel[2] < .7 and rel[3] < .2
    # 2) 60 īsi kadri ar pārejām pēc kārtas: agrāk viens gabals ar 60 kadriem (26 atvērti faili, komanda ap 30 000 zīmēm)
    p = M.Project.load(D / "tests.slav")
    p.set.update(fade_black=False, glow=False, contrast=False)
    sec = p.sections[si]
    a0 = sec["a"] + 100
    sec["shots"] = M.fix([M.shot(sec["a"], a0, 0)] + [M.shot(a0 + 13 * i, a0 + 13 * i + 13, i % 2, d=12, tr=("fade", "add")[i % 2]) for i in range(60)] +
                         [M.shot(a0 + 780, sec["b"], 0)])
    f0, f1 = a0 - 20, a0 + 800
    shots = M.clip(sec["shots"], f0, f1)
    assert all(x["d"] == 12 for x in shots[1:-1])
    ps = rendere._pieces(shots, f0, f1)
    most = max(sum(x["b"] > a and x["a"] < b for x in shots) for a, b in ps)
    print(f"īsu kadru virkne: {len(shots)} kadri {len(ps)} gabalos, lielākajā {most} kadri (bez ierobežojuma: {len(rendere._pieces(shots, f0, f1, cap=10 ** 9))} gabals)")
    assert most <= 10 and len(ps) >= 6 and ps[0][0] == f0 and ps[-1][1] == f1 and all(a < b and b == c for (a, b), (c, _) in zip(ps, ps[1:]))
    out = D / "virkne.mp4"
    rendere.render(p, [(si, f0, f1, 0, 0, 0, 0)], out, say, stop, nv=False, quality=0)
    with av.open(str(out)) as c:
        fr = [x.to_ndarray(format="gray") for x in c.decode(video=0)]
    err = [code(fr[f - f0]) - f for f in range(f0, f1) if len(M.layers(shots, f)[0]) == 1]
    print(f"gala video {len(fr)} kadri no {f1 - f0}; ārpus pārejām pārbaudīti {len(err)}, lielākā nobīde {max(map(abs, err))}")
    assert len(fr) == f1 - f0 and len(err) > 60 and max(map(abs, err)) <= 1
    # 3) zāles kamerās sejas nemeklē; ja meklētāja nav, lietotājs to uzzina
    p = M.Project.load(D / "tests.slav")
    hall = {s.path for c in p.cams if c.role == M.HALL for s in c.segs}
    allc, fc = {x[0] for x in video._chunks(p)}, {x[0] for x in video._chunks(p, skip=(2, 3))}
    assert hall and hall <= allc and not hall & fc and fc == allc - hall
    real = video._chunks, video.faces_ok, video.detector, video._faces
    fake = D / "nav_seju"
    fake.mkdir(exist_ok=True)
    (fake / "0.npz").write_bytes(b"")
    seen = []
    try:
        video._chunks = lambda proj, ranges=None, skip=(3,): (seen.append(skip), [("x.mp4", 0, fake)])[1]
        video.faces_ok = lambda: False
        assert video.find_faces(p, say, stop) == 0 and seen == [(2, 3)] and "nedarbojas" in video.problem and "OpenCV" in video.problem
        video.faces_ok, video.detector, video._faces = (lambda: True), (lambda: (lambda im: [])), (lambda *a: 7)
        assert video.find_faces(p, say, stop) == 7 and video.problem == ""
        video._faces = lambda *a: 1 / 0                        # kļūda meklējot: montāža turpinās, iemesls ir žurnālā
        assert video.find_faces(p, say, stop) == 0 and "neizdevās" in video.problem and "ZeroDivisionError" in riki.log_path().read_text(encoding="utf-8")
    finally:
        video._chunks, video.faces_ok, video.detector, video._faces = real
        video._why = None
    print("seju meklēšana:", video.problem)
    # vecāks OpenCV (4.5.4-4.7): meklētāju var izveidot tikai no faila; ja nevar nemaz, iemesls ir zināms
    import types, importlib.machinery
    calls, broken = [], []

    class YN:
        @staticmethod
        def create(*a):
            calls.append(a[0] == "onnx")
            if a[0] == "onnx" or broken:
                raise TypeError("šajā versijā tā nevar")
            return types.SimpleNamespace(detect=lambda im: (1, None))
    old = types.SimpleNamespace(setNumThreads=lambda n: None, FaceDetectorYN=YN, __version__="4.7.0", __spec__=importlib.machinery.ModuleSpec("cv2", None))
    cv, sys.modules["cv2"] = sys.modules.get("cv2"), old
    try:
        det = video.detector()
        assert det is not None and det(None) == [] and calls == [True, False], calls
        video._why = None
        assert video.faces_ok() and video.faces_why() == ""
        broken.append(1)
        video._why = None
        assert video.detector() is None and "4.7.0" in video.faces_why(), video.faces_why()
        print("vecs OpenCV: meklētājs no faila; ja neizdodas:", video.faces_why())
    finally:
        video._why = None
        if cv is None:
            del sys.modules["cv2"]
        else:
            sys.modules["cv2"] = cv
    # 4) kļūdu žurnāls, atkārtots mēģinājums, faila pārlikšana, kad vecais ir atvērts
    riki.log("pārbaudes ieraksts ā")
    assert "pārbaudes ieraksts ā" in riki.log_path().read_text(encoding="utf-8") and riki.log_path().name == "kludas.txt"
    riki.log_path().write_text("x" * (1 << 20) + "BEIGAS", encoding="utf-8")
    riki.log("pēc saīsināšanas")
    t = riki.log_path().read_text(encoding="utf-8")
    assert len(t) < 600000 and "BEIGAS" in t and t.rstrip().endswith("pēc saīsināšanas")
    riki.log_path().unlink()
    (riki.data_dir() / "tests.megin").unlink(missing_ok=True)
    assert riki.due("tests", 3) and not riki.due("tests", 3) and riki.due("tests", 0)
    a, b = D / "parlikt_a.txt", D / "parlikt_b.txt"
    a.write_text("jauns"), b.write_text("vecs")
    assert riki.writable(b) and riki.writable(D / "tada_nav.txt")
    real, calls, nap = os.replace, [], time.sleep

    def busy(src, dst):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(5, "Access is denied")
        return real(src, dst)
    try:
        os.replace, time.sleep = busy, lambda s: None
        riki.move(a, b)
        assert b.read_text() == "jauns" and len(calls) == 3
        os.replace = lambda src, dst: (_ for _ in ()).throw(PermissionError(5, "Access is denied"))
        a.write_text("jauns")
        try:
            riki.move(a, b, "Aizver atskaņotāju")
            raise AssertionError("vajadzēja kļūdu")
        except RuntimeError as e:
            assert str(e) == "Aizver atskaņotāju" and a.exists()
        try:
            riki.move(a, b)
        except RuntimeError as e:
            print("fails atvērts citur:", e)
            assert "parlikt_b.txt" in str(e) and "atvērts" in str(e)
    finally:
        os.replace, time.sleep = real, nap


for f in (globals()[x] for x in (sys.argv[2:] or ["analize", "kadri", "efekti", "reels", "izgriezt", "sejas", "vadiba", "lecieni", "hd", "dazadi"])):
    f()
    print(f"{f.__name__}: KĀRTĪBĀ")
