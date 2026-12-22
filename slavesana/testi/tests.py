"""Pilna pārbaude ar mākslīgām kamerām, kuru īstās nobīdes ir zināmas:  python testi/tests.py [mape] [daļa]
Daļas: analize (pirmā), pēc tam var reizē: kadri, efekti, reels. Bez daļas - viss pēc kārtas.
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


for f in (globals()[x] for x in (sys.argv[2:] or ["analize", "kadri", "efekti", "reels"])):
    f()
    print(f"{f.__name__}: KĀRTĪBĀ")
