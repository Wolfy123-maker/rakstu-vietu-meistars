"""Kopējā skaņa un gala video: no oriģinālajiem failiem, gabalos vairākos procesos reizē, beigās salikts bez pārkodēšanas."""
import hashlib, json, os, shutil, tempfile, wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import numpy as np
import modelis as M
import riki

AR = 48000


# ---------------------------------------------------------------- skaņa
def _raw48(path, stop):
    """Faila skaņa 48 kHz stereo s16 (pagaidu fails, memmap)."""
    f = riki.cache_dir() / f"{riki.key(path, 's48')}.s16"
    if not f.exists():
        t = f.with_suffix(f".{os.getpid()}.tmp")             # savs katram procesam: divas programmas reizē viena otrai netraucē
        riki.run(["-vn", "-i", path, "-map", "0:a:0", "-af", f"aresample={AR}:async=1:first_pts=0", "-ac", "2", "-f", "s16le", t], stop)
        riki.move(t, f)
    return f


def _open(f):
    n = f.stat().st_size // 4
    return np.memmap(f, np.int16, "r", shape=(n, 2)) if n else np.zeros((0, 2), np.int16)


def master_path(proj):
    segs = [s for s in proj.cams[0].segs + proj.desk if s.ok and s.audio] if proj.cams else []
    k = json.dumps([[riki.key(s.path), round(s.start, 5), s.k, s.len] for s in segs] + [proj.length, len(proj.desk)])
    return riki.cache_dir() / f"skana_{hashlib.sha1(k.encode()).hexdigest()[:20]}.s16"


def build_master(proj, progress, stop):
    """Visa projekta skaņa: 1. kamera, virsū pults skaņa, kur tā ir."""
    out = master_path(proj)
    if out.exists():
        return out
    N = int(proj.length * AR) + 1
    tmp = out.with_suffix(f".{os.getpid()}.tmp")
    mm = np.memmap(tmp, np.int16, "w+", shape=(N, 2))
    layers = [s for s in proj.cams[0].segs if s.ok and s.audio] + [s for s in proj.desk if s.ok]
    fade = AR // 50
    for li, s in enumerate(layers):
        progress(li / len(layers), f"Gatavoju skaņu: {Path(s.path).name}")
        raw = _raw48(s.path, stop)
        a = _open(raw)
        i0, i1 = max(0, int(np.ceil(s.start * AR))), min(N, int(s.start * AR + len(a) / (1 + s.k)))
        for x in range(i0, i1, AR * 20):
            stop.check()
            y = min(i1, x + AR * 20)
            p = (np.arange(x, y) / AR - s.start) * (1 + s.k) * AR
            q0 = max(0, int(p[0]))
            b = np.asarray(a[q0:int(p[-1]) + 2], np.float32)
            if len(b) < 2:
                break
            v = np.stack([np.interp(p - q0, np.arange(len(b)), b[:, c]) for c in (0, 1)], 1)
            g = np.minimum(1, np.minimum(np.arange(x, y) - i0 + 1, i1 - np.arange(x, y)) / fade)[:, None]
            mm[x:y] = np.clip(v * g + mm[x:y] * (1 - g), -32768, 32767)
        del a
        raw.unlink(missing_ok=True)
    mm.flush()
    del mm
    tmp.replace(out)
    return out


def open_master(proj):
    f = master_path(proj) if proj.cams else None
    return _open(f) if f and f.exists() else None


def _wav(master, proj, parts, path):
    """parts: [(f0, f1, ieeja s, izeja s)] pēc kārtas vienā WAV; paraugu skaits precīzi atbilst kadriem."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(AR)
        done = frames = 0
        for f0, f1, fi, fo in parts:
            frames += f1 - f0
            n = round(frames / proj.fps * AR) - done
            done += n
            i = round(f0 / proj.fps * AR)
            a = np.zeros((n, 2), np.float32)
            src = master[i:i + n]
            a[:len(src)] = src
            for L, rev in ((int(fi * AR), False), (int(fo * AR), True)):
                L = min(L, n // 2)
                if L:
                    r = (np.arange(L) / L)[:, None]
                    if rev:
                        a[n - L:] *= r[::-1]
                    else:
                        a[:L] *= r
            w.writeframes(a.astype(np.int16).tobytes())


def _gain(wav, stop):
    """Cik dB pielikt, lai skaļums būtu -14 LUFS (YouTube)."""
    out = riki.run(["-i", wav, "-af", "ebur128=metadata=1,ametadata=print:key=lavfi.r128.I:file=-", "-f", "null", "-"], stop).decode("utf-8", "replace")
    v = [x.split("=")[1] for x in out.splitlines() if x.startswith("lavfi.r128.I=")]
    i = float(v[-1]) if v else -70
    return max(-12.0, min(20.0, -14 - i)) if i > -60 else 0.0


# ---------------------------------------------------------------- video
def _pieces(shots, f0, f1, per=4, lo=None, hi=None, cap=8):
    """Sadala posmu gabalos ap `per` kadriem. Griež uz griezuma vai kadra vidū, nekad pārejas laikā.
    lo, hi: griezt drīkst tikai starp tiem (melnā ieeja un izeja katra paliek vienā gabalā, tāpēc ir tikpat gara kā priekšskatījumā).
    Kad gabalā sakrājas `cap` kadri (īsi kadri ar pārejām pēc kārtas), griež arī tieši starp divām pārejām:
    citādi viena ffmpeg komanda kļūtu par garu un atvērtu pārāk daudz failu reizē."""
    lo, hi = f0 if lo is None else lo, f1 if hi is None else hi
    cuts, n = [f0], 0
    for i, s in enumerate(shots[:-1]):
        n += 1
        if n < per:
            continue
        nx = shots[i + 1]
        if not nx["d"]:
            c = s["b"]
        else:
            x, y = s["a"] + M.post(s["d"]), s["b"] - M.pre(nx["d"])
            c = (x + y) // 2 if y - x >= (2 if n < cap else 0) else None
        if c is not None and cuts[-1] < c < f1 and lo <= c <= hi:
            cuts.append(c)
            n = 0
    return list(zip(cuts, cuts[1:] + [f1]))


LUMA = []                                                  # katra gabala gaišākais kadrs pēdējā renderēšanā
BLACK = []                                                 # gabali, kas iznāca melni, lai gan kamerā ir bilde


def _bright(proj, sh, f0, f1):
    """Cik gaišam (0..255) jābūt gaišākajam kadram šajā gabalā pēc mazo kopiju mērījumiem; 0, ja nav zināms."""
    import video
    best = 0.0
    try:
        for s in sh:
            a, b = proj.t(max(f0, s["a"])), proj.t(min(f1, s["b"]))
            _, f = video.features(proj, proj.cams[s["cam"]], a - .2, b + .2)
            if len(f):
                best = max(best, float(np.median(f[:, 3])))
    except Exception:
        riki.log_exc()
    return best


def _chunk(proj, shots, f0, f1, size, vertical, fades, enc, out, stop, tmp):
    """Viens gabals: ffmpeg filtru virkne visiem kadriem [f0, f1)."""
    F, (W, H), K = proj.fps, size, M.amt(proj.set)
    inp, fl = [], []
    sh = [s for s in shots if s["b"] > f0 and s["a"] < f1]
    base = f"settb={F.denominator}/{F.numerator},setpts=N"
    lens = []
    for i, s in enumerate(sh):
        nd = sh[i + 1]["d"] if i + 1 < len(sh) else 0
        a = max(f0, s["a"] - (M.pre(s["d"]) if i else 0))
        b = min(f1, s["b"] + (M.post(nd) if nd else 0))
        n = b - a
        lens.append((n, s["d"] if i else 0, s["tr"]))
        cam, e0, e1 = proj.cams[s["cam"]], s.get("e0", s["a"]), s.get("e1", s["b"])
        t0, dur = proj.t(a), n / float(F)
        if s["slow"]:
            t0, dur = proj.t(e0) + (t0 - proj.t(e0)) / 2, dur / 2
        seg = cam.seg(t0, t0 + dur - 1 / float(F)) or cam.seg(t0)
        if seg is None:                                    # kamera šeit nefilmē: melns kadrs
            fl.append(f"color=black:s={W}x{H}:r={F},format=yuv420p,trim=end_frame={n},{base}[v{i}]")
            continue
        k = len(inp)
        inp.append(["-ss", f"{max(0, seg.src(t0)):.6f}", "-t", f"{dur + 1:.4f}", "-i", seg.path])
        c = [f"[{k}:v:0]bwdif=deint=interlaced"] + (["setpts=2*PTS"] if s["slow"] else []) + [f"fps={F}:start_time=0"]
        c.append("scale=w='if(gte(iw*sar/ih,16/9),iw*sar,ceil(ih*16/9/2)*2)':h='if(gte(iw*sar/ih,16/9),ceil(iw*sar*9/16/2)*2,ih)'"
                 ":force_original_aspect_ratio=decrease,pad=w='max(iw,ceil(ih*16/9/2)*2)':h='max(ih,ceil(iw*9/16/2)*2)':x=-1:y=-1,setsar=1"
                 if seg.w and abs(seg.w / seg.h - 16 / 9) > .01 else "setsar=1")
        if vertical:
            c.append(f"crop=w=ih*9/16:h=ih:x='iw*{M.vcx(s):.4f}-ow/2':y=0")
        anim = s["fx"] in M.ANIM
        if s["fx"] and not anim:
            x0, y0, x1, y1, mir = M.rect(s, 0, vertical, K)
            c.append(f"crop=w=iw*{x1 - x0:.5f}:h=ih*{y1 - y0:.5f}:x=iw*{x0:.5f}:y=ih*{y0:.5f}" + (",hflip" if mir else ""))
        c.append(f"scale={W}:{H}:flags=bicubic,setsar=1")     # izgriezums noapaļojas līdz pāra pikseļiem: bez setsar griezuma savienojums (concat) neizdodas
        if any(abs(g - 1) > .004 for g in cam.gain):
            c.append(f"format=gbrp,lut1d=file=k{s['cam']}.cube:interp=linear")
        c.append("format=yuv420p")
        if anim:
            L = max(1, e1 - e0 - 1)
            A, B = M.rect(s, 0, vertical, K), M.rect(s, 1, vertical, K)
            u = f"min(1,({a - e0}+on)/{L})"
            e = lambda j, d: f"'{d}*({A[j]:.5f}+({B[j] - A[j]:.5f})*{u})'"
            c.append(f"perspective=x0={e(0, 'W')}:y0={e(1, 'H')}:x1={e(2, 'W')}:y1={e(1, 'H')}:x2={e(0, 'W')}:y2={e(3, 'H')}"
                     f":x3={e(2, 'W')}:y3={e(3, 'H')}:interpolation=cubic:sense=source:eval=frame")
        c.append(f"tpad=stop_mode=clone:stop_duration=3,trim=end_frame={n},{base}")
        fl.append(",".join(c) + f"[v{i}]")
    cur, L = "v0", lens[0][0]
    for i, (n, d, tr) in enumerate(lens[1:], 1):
        if d:
            t = {"fade": "fade", "flash": "fadewhite",
                 "add": "custom:expr='if(eq(PLANE,0),min(235,16+(A-16)*min(1,2*P)+(B-16)*min(1,2-2*P)),"
                        "128+(A-128)*min(1,2*P)+(B-128)*min(1,2-2*P))'"}[tr]
            fl.append(f"[{cur}][v{i}]xfade=transition={t}:duration={d / float(F):.6f}:offset={(L - d) / float(F):.6f},{base}[x{i}]")
            L += n - d
        else:
            fl.append(f"[{cur}][v{i}]concat=n=2:v=1:a=0,{base}[x{i}]")
            L += n
        cur = f"x{i}"
    if L != f1 - f0:
        raise RuntimeError(f"Iekšēja kļūda: gabalā {L} kadri, vajag {f1 - f0}")
    end = []
    if proj.set["glow"]:
        fl.append(f"[{cur}]split[g0][g1];[g1]scale={W // 8 * 2 // 2}:{H // 8 * 2 // 2}:flags=area,gblur=sigma=6,scale={W}:{H}:flags=bilinear[g2];"
                  "[g0][g2]blend=c0_mode=screen:c0_opacity=0.22:c1_opacity=0:c2_opacity=0[gl]")
        cur = "gl"
    if proj.set["contrast"]:
        end.append("eq=contrast=1.07:saturation=1.05,vignette=PI/7")
    if fades[0]:
        end.append(f"fade=in:0:{fades[0]}")
    if fades[1]:
        end.append(f"fade=out:{f1 - f0 - fades[1]}:{fades[1]}")
    end.append(f"trim=end_frame={f1 - f0},format=yuv420p")
    fl.append(f"[{cur}]" + ",".join(end) + "[out]")
    fl.append("[out]split[o1][o2];[o2]fps=1,scale=32:18:flags=area,format=gray[chk]")      # sīka kopija pārbaudei: vai bilde nav melna

    def go(hw):
        raw = riki.run([*[x for j in inp for x in (*hw, *j)], "-filter_complex", ";".join(fl), "-map", "[o1]", "-an", *enc,
                        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-f", "h264", out,
                        "-map", "[chk]", "-f", "rawvideo", "-"], stop, cwd=tmp)
        g = np.frombuffer(raw, np.uint8)
        return float(g[:len(g) // 576 * 576].reshape(-1, 576).mean(1).max()) if len(g) >= 576 else -1.0
    want = _bright(proj, sh, f0, f1)
    dark = lambda y: 0 <= y < 6 and want > 3 * y + 12           # video ir gaišs, bet iznāca melns
    try:
        y = go(["-hwaccel", "auto"])
        if dark(y):                                           # videokarte klusām atdod melnus kadrus (trūkst atmiņas): bez tās
            riki.log(f"Renderēšana: gabals {f0}-{f1} ar videokartes atkodēšanu iznāca melns (gaišums {y:.1f}, vajag ap {want:.0f}); atkārtoju bez tās")
            raise RuntimeError("melns")
    except RuntimeError:
        y = go([])
        if dark(y):
            riki.log(f"Renderēšana: gabals {f0}-{f1} ir melns arī bez videokartes (gaišums {y:.1f}, vajag ap {want:.0f}); kameras: {sorted({s['cam'] + 1 for s in sh})}")
            BLACK.append((f0, f1))
    LUMA.append(y)
    return f1 - f0


def _cube(path, gain):
    from video import curve
    c = np.stack([curve(g) / 255 for g in gain], 1)
    path.write_text("LUT_1D_SIZE 256\n" + "\n".join("%.6f %.6f %.6f" % tuple(x) for x in c) + "\n", encoding="ascii")


def encoder(nv, height, quality):
    """quality: 0 mazāks fails, 1 laba, 2 augstākā."""
    if nv:
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", str((25, 21, 17)[quality]), "-b:v", "0", "-bf", "0", "-g", "50"]
    return ["-c:v", "libx264", "-preset", ("veryfast", "faster", "medium")[quality], "-crf", str((23, 19, 16)[quality]), "-bf", "0", "-g", "50"]


def _peek(path, dur, stop):
    """Gatavā faila gaišākais no 5 kadriem (0..255), atkodēts bez videokartes; -1, ja neizdodas."""
    best = -1.0
    for k in range(5):
        try:
            raw = riki.run(["-ss", f"{dur * (k + .5) / 5:.2f}", "-i", path, "-frames:v", "1", "-vf", "scale=32:18:flags=area,format=gray", "-f", "rawvideo", "-"], stop)
        except RuntimeError:
            continue
        if len(raw) >= 576:
            best = max(best, float(np.frombuffer(raw[:576], np.uint8).mean()))
    return best


def render(proj, jobs, out, progress, stop, size=None, vertical=False, quality=1, nv=None, _again=False):
    """jobs: [(posma nr., f0, f1, video ieeja s, izeja s, skaņas ieeja s, izeja s)] -> viens MP4."""
    nv = riki.has_nvenc() if nv is None else nv
    size = size or ((1080, 1920) if vertical else proj.size)
    if not riki.writable(out):                             # uzreiz, nevis pēc visa renderēšanas laika
        raise RuntimeError(f"Failu “{Path(out).name}” nevar pārrakstīt: tas ir atvērts citā programmā (piemēram, video atskaņotājā). Aizver to un mēģini vēlreiz.")
    tmp = Path(tempfile.mkdtemp(prefix="rend_", dir=riki.cache_dir()))
    if not _again:
        del BLACK[:]
    del LUMA[:]
    try:
        master = _open(build_master(proj, lambda f, m: progress(.02 * f, m), stop))
        for i, c in enumerate(proj.cams):
            _cube(tmp / f"k{i}.cube", c.gain)
        enc = encoder(nv, size[1], quality)
        todo = []
        for si, f0, f1, vi, vo, *_ in jobs:
            shots = M.clip(proj.sections[si]["shots"], f0, f1)
            if not shots:
                raise RuntimeError(f"{proj.sections[si]['name']}: nav montāžas. Vispirms spied “Montēt”.")
            fi, fo = fade_frames(proj, f0, f1, vi, vo)
            ps = _pieces(shots, f0, f1, lo=f0 + fi, hi=f1 - fo)
            for j, (a, b) in enumerate(ps):
                todo.append((shots, a, b, (fi * (j == 0), fo * (j == len(ps) - 1)), tmp / f"{len(todo):05}.h264"))
        total, done = sum(b - a for _, a, b, *_ in todo), 0
        n = 2 if nv else max(1, min(4, riki.CORES // 4))      # 4 GB videokartei pietiek ar 2 reizē
        with ThreadPoolExecutor(n) as ex:
            fs = [ex.submit(_chunk, proj, s, a, b, size, vertical, fd, enc, o, stop, tmp) for s, a, b, fd, o in todo]
            try:
                for f in as_completed(fs):
                    done += f.result()
                    progress(.02 + .93 * done / total, f"Renderēju {Path(out).name}: {100 * done // total}%")
            except BaseException:
                stop.on or stop.cancel()
                for f in fs:
                    f.cancel()
                raise
        progress(.96, "Salieku video un skaņu")
        allv = tmp / "viss.h264"
        with open(allv, "wb") as w:
            for *_, o in todo:
                with open(o, "rb") as r:
                    shutil.copyfileobj(r, w, 1 << 22)
                o.unlink()
        wav = tmp / "skana.wav"
        _wav(master, proj, [(j[1], j[2], j[5], j[6]) for j in jobs], wav)
        af = f"volume={_gain(wav, stop):.2f}dB,alimiter=limit=0.89:level=false:latency=true,aresample={AR}" if proj.set["loud"] else "anull"
        part = Path(out).with_name(Path(out).stem + ".nepabeigts.mp4")
        riki.run(["-framerate", str(proj.fps), "-f", "h264", "-i", allv, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-af", af,
                  "-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart", part], stop)
        frames = sum(j[2] - j[1] for j in jobs)
        y = _peek(part, frames / float(proj.fps), stop)
        riki.log(f"Renderēts {Path(out).name}: {size[0]}x{size[1]}, {frames} kadri, kodētājs {enc[1]}, gabalu gaišums {min(LUMA, default=-1):.0f}-{max(LUMA, default=-1):.0f}, gatavā faila gaišums {y:.0f}")
        if 0 <= y < 6 and max(LUMA, default=0) > 3 * y + 12 and nv and not _again:      # gabali bija gaiši, fails melns: bez videokartes kodētāja
            riki.log("Gatavais fails ir melns, lai gan gabali nebija: renderēju vēlreiz bez videokartes kodētāja")
            part.unlink(missing_ok=True)
            shutil.rmtree(tmp, ignore_errors=True)
            return render(proj, jobs, out, progress, stop, size, vertical, quality, False, True)
        riki.move(part, out, f"Video ir gatavs, bet failu “{Path(out).name}” nevar pārrakstīt: tas ir atvērts citā programmā (piemēram, video atskaņotājā). "
                             f"Gatavais video ir saglabāts blakus ar nosaukumu “{part.name}”: aizver atskaņotāju un pārsauc to vai saglabā vēlreiz.")
        progress(1, f"Gatavs: {Path(out).name}")
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


JOIN = .04                                                 # skaņas ieeja/izeja izgriezuma vietā, lai nav klikšķa


def _fade(proj):
    """(video ieeja, izeja, skaņas ieeja, izeja) sekundēs vienam gatavam failam."""
    on = proj.set["fade_black"]
    return (1.5 * on, 2.5 * on, .5, 2.0) if proj.set["mode"] == "koncerts" else (1.0 * on, 1.5 * on, .5, 1.0)


def fade_frames(proj, f0, f1, vi, vo):
    """Melnās ieejas un izejas garums kadros gabalam [f0, f1): ne vairāk par pusi gabala. Kopīgs priekšskatījumam un gala video."""
    return min(round(vi * proj.fps), (f1 - f0) // 2), min(round(vo * proj.fps), (f1 - f0) // 2)


def fades(proj, si):
    """(video ieeja, izeja, skaņas ieeja, izeja) sekundēs veselam posmam."""
    a, b, c, d = _fade(proj)
    if proj.set["mode"] == "koncerts":
        first, last = si == 0, si == len(proj.sections) - 1
        return a * first, b * last, c * first, d * last
    return a, b, c, d


def job(proj, si):
    """Vesels posms, neskatoties uz izgriezumiem."""
    s, (a, b, c, d) = proj.sections[si], fades(proj, si)
    return si, s["a"], s["b"], a, b, c, d


def jobs(proj, sis):
    """Viena faila darbi: posmu paliekošās daļas pēc kārtas. Melnais tikai faila sākumā un beigās;
    kur kaut kas izgriezts, attēls griežas uzreiz un skaņai ir ļoti īsa izeja un ieeja."""
    ks = [(si, a, b) for si in sis for a, b in M.kept(proj.sections[si])]
    vi, vo, ai, ao = _fade(proj)
    out = []
    for n, (si, a, b) in enumerate(ks):
        first, last = n == 0, n == len(ks) - 1
        ji = 0 if first or ks[n - 1][2] == a else JOIN
        jo = 0 if last or ks[n + 1][1] == b else JOIN
        out.append((si, a, b, vi * first, vo * last, ai if first else ji, ao if last else jo))
    return out


def exported(proj):
    """Posmi, kas nonāk gala video: samontēti un nav pilnībā izgriezti."""
    konc = proj.set["mode"] == "koncerts"
    return [i for i, s in enumerate(proj.sections) if s["shots"] and (konc or s["kind"] == "song") and M.kept(s)]


def edges(proj, si):
    """Priekšskatījumam: faila, kurā nonāk posms si, pirmais kadrs, kadrs aiz pēdējā un melnās ieejas / izejas garums kadros."""
    ks = [k for i in (exported(proj) if proj.set["mode"] == "koncerts" else [si]) for k in M.kept(proj.sections[i])]
    if not ks:
        return None
    vi, vo, *_ = _fade(proj)
    return ks[0][0], ks[-1][1], fade_frames(proj, *ks[0], vi, 0)[0], fade_frames(proj, *ks[-1], 0, vo)[1]


def reel_job(r):
    return r["sec"], r["a"], r["b"], .3, .8, .4, 1.5
