"""Mazās kopijas (proxy) un kadru pārbaude vienā piegājienā; seju un cilvēku meklēšana mazajās kopijās; kadru nolasīšana priekšskatījumam;
krāsu salīdzināšana."""
import hashlib, importlib.util, os, threading, time
from pathlib import Path
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np
import riki

PW, PH, CHUNK = 960, 540, 1500            # mazās kopijas izmērs, kadri vienā gabalā
SW, SH, SFPS = 80, 45, 10                 # kratīšanās pārbaudei
FK, DW, DH = 3, 800, 450                  # cik sejas atceras katrā paraugā (lielākās); kadra izmērs seju meklēšanai
MODEL = Path(__file__).resolve().parent / "sejas.onnx"      # seju meklētājs YuNet (OpenCV Zoo, MIT licence)


def _dir(path, fps):
    d = riki.cache_dir() / riki.key(path, fps, "p1")
    d.mkdir(exist_ok=True)
    return d


def _chunks(proj, ranges=None, skip=(3,)):
    """Visi gabali, kas vajadzīgi posmiem: (fails, gabala nr., keša mape). skip: kameru lomas, kuras nav vajadzīgas."""
    seen = set()
    if ranges is None:
        ranges = [(proj.t(s["a"]), proj.t(s["b"])) for s in proj.sections]
    cd = CHUNK / proj.fps
    for c in proj.cams:
        for s in c.segs:
            if not s.ok or c.role in skip:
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
                    yield s.path, i, d


def needed(proj, ranges=None):
    """Kuri gabali vajadzīgi posmiem: [(fails, gabala nr.)] - tikai tie, kas vēl nav gatavi."""
    return [(p, i) for p, i, d in _chunks(proj, ranges) if not (d / f"{i}.npz").exists()]


def todo(proj, what, skip=(3,)):
    """Gabali, kuriem vēl nav mērījumu faila {nr}.{what}.npz ("sejas", "cilveki"): darba apjoma novērtēšanai."""
    return [(p, i) for p, i, d in _chunks(proj, skip=skip) if not (d / f"{i}.{what}.npz").exists()]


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
    riki.move(tmp, d / f"{i}.mp4", "Mazo video kopiju nevar pārrakstīt: vecā vēl ir atvērta. Aizver un atver programmu no jauna, tad spied “Montēt” vēlreiz.")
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


# ---------------------------------------------------------------- sejas ("gudrā kadrēšana")
def faces_ok():
    """Vai seju meklēšana šajā datorā ir pieejama (ir uzstādīts OpenCV). Pašu OpenCV vēl neielādē."""
    try:
        return importlib.util.find_spec("cv2") is not None
    except (ImportError, ValueError):
        return False


_why = None
problem = ""                                               # ko pateikt lietotājam, ja pēdējā seju meklēšana nenotika (find_faces)


def faces_why():
    """Tukšs teksts, ja seju meklēšana šajā datorā tiešām strādā; citādi iemesls latviski. Pārbauda ar īstu mēģinājumu, vienreiz;
    OpenCV ielāde aizņem brīdi, tāpēc saucama ārpus loga pavediena."""
    global _why
    if _why is None:
        if not faces_ok():
            _why = "OpenCV nav uzstādīts"
        else:
            try:
                import cv2
                _why = "" if detector() else f"OpenCV {cv2.__version__} nevar izveidot seju meklētāju"
            except Exception as e:                         # piem., vecs OpenCV kopā ar jaunu numpy
                _why = f"OpenCV neielādējas ({type(e).__name__}: {str(e)[:120]})"
    return _why


def detector():
    """Funkcija: kadrs (BGR, DW x DH) -> [(x, y, augstums, drošība)], viss 0..1. None, ja OpenCV vai meklētāja nav.
    Katram pavedienam jāizveido savs."""
    try:
        import cv2
        cv2.setNumThreads(1)                               # vairāki gabali reizē, katrs uz viena kodola: dators paliek lietojams
        try:
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        except Exception:
            pass
        d = None
        if MODEL.exists() and hasattr(cv2, "FaceDetectorYN"):
            try:                                           # modeli nolasa Python: OpenCV Windows datorā neatver failu, ja mapes nosaukumā ir garumzīmes
                d = cv2.FaceDetectorYN.create("onnx", np.frombuffer(MODEL.read_bytes(), np.uint8), np.zeros(0, np.uint8), (DW, DH), .7, .3, 50)
            except Exception:
                try:                                       # vecāks OpenCV (4.5.4-4.7) prot tikai no faila
                    d = cv2.FaceDetectorYN.create(str(MODEL), "", (DW, DH), .7, .3, 50)
                except Exception:
                    d = None                               # tad rezerves meklētājs zemāk
        if d is not None:

            def run(im):
                r = d.detect(im)[1]
                return [] if r is None else [((v[0] + v[2] / 2) / DW, (v[1] + v[3] / 2) / DH, v[3] / DH, v[-1]) for v in r.tolist()]
            return run
        hc = cv2.CascadeClassifier(str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"))      # rezerve bez modeļa faila (OpenCV 4)
        if hc.empty():
            return None
        return lambda im: [((x + w / 2) / DW, (y + h / 2) / DH, .8 * h / DH, .7)
                           for x, y, w, h in hc.detectMultiScale(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), 1.15, 5, minSize=(20, 20))]
    except Exception:
        return None


def _faces(path, i, fps, stop, det):
    """Viena gabala atslēgkadri (ik pēc 12 kadriem, ap 2 reizes sekundē) -> {i}.sejas.npz blakus gabalam."""
    import av
    d = _dir(path, fps)
    T, F = [], []
    with av.open(str(d / f"{i}.mp4")) as box:
        st = box.streams.video[0]
        st.codec_context.skip_frame = "NONKEY"
        for fr in box.decode(st):
            stop.check()
            r = sorted(det(fr.to_ndarray(format="bgr24", width=DW, height=DH)), key=lambda v: -v[2] * v[3])[:FK]
            T.append(float(fr.pts * st.time_base))
            F.append(r + [(0, 0, 0, 0)] * (FK - len(r)))
    np.savez(d / f"{i}.sejas.tmp.npz", t=np.array(T, np.float32), f=np.array(F, np.float32).reshape(-1, FK, 4))
    (d / f"{i}.sejas.tmp.npz").replace(d / f"{i}.sejas.npz")
    return len(T)


def find_faces(proj, progress, stop, workers=None):
    """Meklē sejas visos gatavajos gabalos, kur tās vēl nav meklētas. Atgriež apskatīto kadru skaitu.
    Ja OpenCV nav vai kaut kas neizdodas, montāža vienkārši notiek bez sejām; iemesls paliek mainīgajā `problem`.
    Zāles kameras neskata: to sejas montāžā neizmanto (ja lomu vēlāk nomaina, nākamais "Montēt" tās apskata)."""
    global problem
    problem = ""
    todo = [(p, i) for p, i, d in _chunks(proj, skip=(2, 3)) if (d / f"{i}.npz").exists() and not (d / f"{i}.sejas.npz").exists()]
    if not todo:
        return 0
    if not faces_ok() or detector() is None:
        global _why
        _why = None                                        # pārbauda no jauna: varbūt tikko uzstādīts vai sabojāts
        problem = f"Seju meklēšana šajā datorā nedarbojas ({faces_why() or 'nezināms iemesls'}), tāpēc montāža notika bez sejām."
        riki.log(problem)
        return 0
    loc, n = threading.local(), 0

    def one(p, i):
        if not hasattr(loc, "det"):
            loc.det = detector()
        return _faces(p, i, proj.fps, stop, loc.det)
    with ThreadPoolExecutor(workers or max(1, min(3, riki.CORES // 2))) as ex:
        fs = [ex.submit(one, p, i) for p, i in todo]
        try:
            for k, f in enumerate(as_completed(fs), 1):
                n += f.result()
                progress(k / len(todo), f"Gudrā kadrēšana: meklēju sejas, {k}/{len(todo)} minūtes")
        except riki.Cancelled:
            for f in fs:
                f.cancel()
            raise
        except Exception as e:                             # sejas nav obligātas
            riki.log_exc("Seju meklēšana neizdevās")
            problem = f"Seju meklēšana neizdevās ({type(e).__name__}), tāpēc daļa montāžas notika bez sejām. Sīkāk: {riki.log_path()}"
            for f in fs:
                f.cancel()
    return n


def faces(proj, cam, S, E):
    """Sejas kamerai posmā [S, E]: (laiki, f[n, FK, (x, y, augstums, drošība)]); tukšs, ja nav meklētas."""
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
            f = d / f"{i}.sejas.npz"
            if not f.exists():
                continue
            try:
                with np.load(f) as z:
                    t, m = z["t"], z["f"]
            except (OSError, ValueError, KeyError):
                continue
            t = s.start + (i * cd + t - s.off) / (1 + s.k)
            ok = (t >= a) & (t <= b)
            T.append(t[ok])
            F.append(m[ok])
    if not T:
        return np.zeros(0), np.zeros((0, FK, 4), np.float32)
    T, F = np.concatenate(T), np.concatenate(F)
    o = np.argsort(T, kind="stable")
    return T[o], F[o]

# ---------------------------------------------------------------- cilvēki: cik, kur, no priekšpuses vai no aizmugures
PK, PSTEP, PMIN = 4, 4, .2                # cik cilvēkus atceras katrā paraugā (lielākie); katrs 4. seju paraugs (ap reizi 2 sekundēs);
#                                           par skatu spriež tikai, ja cilvēks aizņem vismaz 20% kadra augstuma (mazākiem tas nav droši)
UNK, FRONT, BACK, SIDE = range(4)         # skats: nezināms, no priekšpuses, no aizmugures, no sāniem
# Modeļi (abi Apache-2.0): cilvēku meklētājs YOLOX-tiny un pozas modelis MoveNet Lightning. Nav programmas mapē (kopā 30 MB), tāpēc
# pirmajā reizē tiek lejupielādēti; ja tos ieliek blakus programmai, internetu nevajag. (fails, adrese, SHA-256, MB)
MODELS = {"det": ("yolox_tiny.onnx", "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx",
                  "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7", 20),
          "pose": ("movenet_lightning.onnx", "https://raw.githubusercontent.com/Kazuhito00/MoveNet-Python-Example/main/onnx/movenet_singlepose_lightning_4.onnx",
                   "402dadf6a184171f293bc2ef4edf2f96c4b3e0ed6d3b5890198d036a3087b623", 9)}
_nopose = False
people_problem = ""                                        # ko pateikt lietotājam, ja pēdējā cilvēku meklēšana nenotika (find_people)
backend = ""                                               # ar ko modeļi tiek rēķināti: "onnxruntime" vai "OpenCV"


_sha = {}                                                  # (fails, izmērs, laiks) -> vai SHA-256 ir īstais: katru failu pārbauda vienreiz


def _whole(f, sha):
    """Vai modeļa fails ir vesels un īstais (pārtraukta kopēšana vai diska kļūda citādi izslēgtu cilvēku atpazīšanu uz visiem laikiem)."""
    try:
        st = f.stat()
        k = str(f), st.st_size, st.st_mtime_ns
        if k not in _sha:
            _sha[k] = hashlib.sha256(f.read_bytes()).hexdigest() == sha
            if not _sha[k]:
                riki.log(f"Modeļa fails ir bojāts vai nav īstais (SHA-256 nesakrīt), tāpēc netiek izmantots: {f}")
        return _sha[k]
    except OSError:
        return False


def _model(key, get=None, stop=None):
    """Modeļa fails: SLAV_MODELI mapē, blakus programmai vai datu mapē; bojātu failu izlaiž (programmas pašas kopiju izdzēš).
    get(teksts): ja faila nav, lejupielādē (ne biežāk kā reizi stundā)."""
    name, url, sha, mb = MODELS[key]
    own = riki.data_dir() / "modeli" / name
    for f in (Path(os.environ.get("SLAV_MODELI") or MODEL.parent) / name, MODEL.parent / name, own):
        if f.exists():
            if _whole(f, sha):
                return f
            if f == own:                                   # tad nākamais solis to lejupielādē no jauna
                try:
                    f.unlink()
                except OSError:
                    pass
    if get is None:
        raise FileNotFoundError(f"nav modeļa faila {name}")
    if not riki.due("modelis_" + key, .04):
        raise RuntimeError(f"modeli {name} nesen neizdevās lejupielādēt; nākamais mēģinājums pēc stundas")
    try:
        riki.fetch(url, own, sha, lambda n, tot: get(f"Lejupielādēju cilvēku atpazīšanas modeli ({mb} MB, tikai vienreiz): {min(100, 100 * n // (tot or mb << 20))}%"), stop)
    except (riki.Cancelled, riki.Busy) as e:               # atcelts vai gatavo failu neļāva ielikt vietā: nākamreiz drīkst mēģināt uzreiz
        (riki.data_dir() / f"modelis_{key}.megin").unlink(missing_ok=True)
        if isinstance(e, riki.Cancelled):
            raise
        riki.log_exc(f"Lejupielādēto modeli neizdevās saglabāt: {own}")
        raise RuntimeError(f"lejupielādēto modeli {name} neizdevās saglabāt (failu tur vaļā cita programma, piem., pretvīruss); "
                           "nākamajā “Montēt” reizē mēģināšu vēlreiz") from e
    except Exception as e:
        riki.log_exc(f"Modeļa lejupielāde neizdevās: {url}")
        why = "lejupielādētais fails ir bojāts" if isinstance(e, RuntimeError) else "vai ir internets?"
        raise RuntimeError(f"neizdevās lejupielādēt modeli {name} ({why}); mēģināšu vēlreiz pēc stundas") from e
    return own


def _net(path):
    """ONNX modelis -> funkcija(ievade) -> izvade. Ar onnxruntime, ja tas ir uzstādīts (ap 2x ātrāk), citādi ar OpenCV.
    Failu nolasa Python: garumzīmes mapes nosaukumā tad netraucē. Viens kodols: dators paliek lietojams."""
    global backend
    data = Path(path).read_bytes()
    try:
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = so.inter_op_num_threads = 1
        so.log_severity_level = 3
        s = ort.InferenceSession(data, so, providers=["CPUExecutionProvider"])
        i = s.get_inputs()[0]
        ty, backend = (np.int32 if "int" in i.type else np.float32), "onnxruntime"
        return lambda x: s.run(None, {i.name: x.astype(ty)})[0]
    except ImportError:
        pass
    except Exception:                                      # onnxruntime ir, bet nestrādā (piem., Windows trūkst VC++ bibliotēku): mēģina OpenCV
        riki.log_exc("onnxruntime nestrādā, mēģinu ar OpenCV")
    import cv2
    n = cv2.dnn.readNetFromONNX(np.frombuffer(data, np.uint8))
    backend = "OpenCV"

    def run(x):
        n.setInput(x.astype(np.float32))
        return n.forward()
    return run


def _match(B, faces):
    """Kuram ķermenim (x, y, w, h, kadra daļās) ir sava seja: seja ķermeņa augšdaļā, katra seja tikai vienam cilvēkam (tuvākajam)."""
    c = []
    for fi, f in enumerate(faces):
        for bi, (x, y, w, h) in enumerate(B):
            if x <= f[0] <= x + w and y - .05 * h <= f[1] <= y + .45 * h and f[2] <= .6 * h:
                c.append((abs(f[0] - x - w / 2) / w + abs(f[1] - y - .12 * h) / h, fi, bi))
    got, used = [False] * len(B), set()
    for _, fi, bi in sorted(c):
        if fi not in used and not got[bi]:
            used.add(fi)
            got[bi] = True
    return got


def _view(kp, w, face):
    """Skats no pleciem: kp[17, (x, y, drošība)] (COCO secība: 5 kreisais, 6 labais plecs), w ķermeņa platums tajās pašās vienībās.
    Ja cilvēks skatās uz kameru, viņa kreisais plecs attēlā ir pa labi; no aizmugures - otrādi. Šauri pleci = sānskats.
    Atgriež (skats, drošība 0..1). Sliekšņi noskaņoti uz parastām fotogrāfijām (testi: "cilveki")."""
    if kp is None or min(kp[5, 2], kp[6, 2]) < .2:         # pleci nav saskatāmi: zinām tikai to, ko rāda seja; "no aizmugures" bez pleciem nesakām nekad
        return (FRONT, .6) if face else (UNK, 0)
    sd = float(kp[5, 0] - kp[6, 0]) / w
    conf = min(1.0, .5 + abs(sd)) * min(1.0, .5 + min(kp[5, 2], kp[6, 2]))
    if sd <= -.15 and not (face and sd > -.28):            # redzama seja un pleci gandrīz sāniski: cilvēks pagriezies, nevis stāv ar muguru
        return BACK, conf
    if sd >= .15 or face and sd > -.05:
        return FRONT, conf if sd >= .15 else .6
    return SIDE, .5


def analyzer(pose=True):
    """Funkcija: (kadrs BGR PW x PH, sejas [(x, y, augstums, drošība)] vai None = sameklēt pašai) ->
    (cilvēku skaits, seju skaits, P[PK, 6]: x, y, platums, augstums (kreisais augšējais stūris, kadra daļas), skats, drošība; lielākie pirmie).
    None, ja šajā datorā tas nav iespējams (iemesls žurnālā). Modeļiem jau jābūt uz vietas (find_people). Katram pavedienam jāizveido sava.
    Ja neielādējas tikai pozas modelis (OpenCV 4 bez onnxruntime), strādā bez tā (run.pose = False): "no aizmugures" tad nesaka nekad."""
    global _nopose
    try:
        import cv2
        fdet = detector()
        yolo = _net(_model("det"))
        G, Q = 416, 192
        pnet = None
        if pose:
            try:
                pnet = _net(_model("pose"))
                pnet(np.zeros((1, Q, Q, 3), np.uint8))
            except Exception:
                pnet = None
                if not _nopose:                            # žurnālā vienreiz, nevis katram pavedienam un katrā "Montēt"
                    _nopose = True
                    riki.log_exc("Pozas modeli neizdevās ielādēt: cilvēkus meklēju bez tā (no aizmugures vai no priekšpuses - nebūs zināms)")
        g = np.concatenate([np.stack(np.meshgrid(np.arange(G // k), np.arange(G // k)), 2).reshape(-1, 2) for k in (8, 16, 32)])
        st = np.concatenate([np.full(((G // k) ** 2, 1), k) for k in (8, 16, 32)])
        r = min(G / PW, G / PH)
        rw, rh = int(PW * r), int(PH * r)

        def bodies(im):
            p = np.full((G, G, 3), 114, np.uint8)
            p[:rh, :rw] = cv2.resize(im, (rw, rh))
            o = yolo(p.transpose(2, 0, 1)[None])[0]
            sc = o[:, 4] * o[:, 5]                         # 5: "cilvēks"
            m = sc > .45
            if not m.any():
                return []
            b = np.concatenate([(o[m, :2] + g[m]) * st[m] - np.exp(o[m, 2:4]) * st[m] / 2, np.exp(o[m, 2:4]) * st[m]], 1) / r
            keep = np.array(cv2.dnn.NMSBoxes(b.tolist(), sc[m].tolist(), .45, .45)).reshape(-1)
            b = b[keep]
            b[:, 2:] = np.minimum(b[:, :2] + b[:, 2:], (PW, PH))
            b[:, :2] = np.maximum(b[:, :2], 0)
            b[:, 2:] -= b[:, :2]
            b = b[(b[:, 2] > 2) & (b[:, 3] > 2)]
            return b[np.argsort(-b[:, 2] * b[:, 3])].tolist()

        def joints(im, x, y, w, h):
            x0, y0, x1, y1 = int(max(0, x - .1 * w)), int(max(0, y - .05 * h)), int(min(PW, x + 1.1 * w)), int(min(PH, y + 1.05 * h))
            c = im[y0:y1, x0:x1]
            k = Q / max(c.shape[:2])
            c = cv2.resize(c, (max(1, round(c.shape[1] * k)), max(1, round(c.shape[0] * k))), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
            p = np.zeros((Q, Q, 3), np.uint8)
            oy, ox = (Q - c.shape[0]) // 2, (Q - c.shape[1]) // 2
            p[oy:oy + c.shape[0], ox:ox + c.shape[1]] = c[..., ::-1]
            o = pnet(p[None])[0, 0]                        # [17, (y, x, drošība)] 0..1
            return np.stack([(o[:, 1] * Q - ox) / k + x0, (o[:, 0] * Q - oy) / k + y0, o[:, 2]], 1)

        def run(im, faces=None):
            B = bodies(im)
            if faces is None:
                faces = fdet(cv2.resize(im, (DW, DH), interpolation=cv2.INTER_AREA)) if fdet else []
            got = _match([(x / PW, y / PH, w / PW, h / PH) for x, y, w, h in B[:PK]], faces)
            P, n = np.zeros((PK, 6), np.float32), 0
            for i, (x, y, w, h) in enumerate(B[:PK]):
                v = (UNK, 0)
                if h >= PMIN * PH:
                    if pnet and n < 3:                     # pozu skatās tikai 3 lielākajiem: pietiek, lai saprastu kadru, un nemaksā daudz
                        v, n = _view(joints(im, x, y, w, h), w, got[i]), n + 1
                    else:
                        v = _view(None, w, got[i])
                P[i] = x / PW, y / PH, w / PW, h / PH, *v
            return len(B), len(faces), P
        run(np.zeros((PH, PW, 3), np.uint8))               # pārbaude ar īstu mēģinājumu: vai modeļi šajā datorā tiešām rēķinās
        run.pose = pnet is not None
        return run
    except Exception:
        riki.log_exc("Cilvēku atpazīšanu neizdevās sagatavot")
        return None


def _people(path, i, fps, stop, an):
    """Viena gabala katrs PSTEP-tais atslēgkadrs (tie paši brīži, kuros meklētas sejas) -> {i}.cilveki.npz blakus gabalam.
    Sejas ņem no {i}.sejas.npz, ja tās tur ir (tur gan tikai FK lielākās); citādi (zāles kamerām) sameklē šeit, seju failu neaiztiekot.
    Failā ir arī "pose": vai skatīts ar pozas modeli (ja nē, gabalu apskata vēlreiz, kad pozas modelis ir pieejams; vecos failos tā nav = ir)."""
    import av
    d = _dir(path, fps)
    FT = FF = None
    try:
        with np.load(d / f"{i}.sejas.npz") as z:
            FT, FF = z["t"], z["f"]
    except (OSError, ValueError, KeyError):
        pass
    T, N, P = [], [], []
    try:
        with av.open(str(d / f"{i}.mp4")) as box:
            st = box.streams.video[0]
            st.codec_context.skip_frame = "NONKEY"
            for k, fr in enumerate(box.decode(st)):
                stop.check()
                if stop.skip:
                    return 0
                if k % PSTEP:
                    continue
                t = float(fr.pts * st.time_base)
                fc = [tuple(v) for v in FF[k].tolist() if v[3] > 0] if FT is not None and k < len(FT) and abs(float(FT[k]) - t) < .02 else None
                n, nf, p = an(fr.to_ndarray(format="bgr24", width=PW, height=PH), fc)
                T.append(t), N.append((n, nf)), P.append(p)
    except av.error.InvalidDataError:                      # bojāta mazā kopija: paliek tas, ko izdevās nolasīt, un pie tās vairs neatgriežas
        riki.log_exc(f"Mazā kopija ir bojāta, cilvēki meklēti tikai nolasāmajā daļā ({len(T)} kadri): {d / f'{i}.mp4'}")
    np.savez(d / f"{i}.cilveki.tmp.npz", t=np.array(T, np.float32), n=np.array(N, np.int16).reshape(-1, 2), p=np.array(P, np.float32).reshape(-1, PK, 6),
             pose=np.array(bool(getattr(an, "pose", True))))
    riki.move(d / f"{i}.cilveki.tmp.npz", d / f"{i}.cilveki.npz")       # Windows: tikko uzrakstītu failu brīdi mēdz turēt pretvīruss
    return len(T)


def _nopose_chunks(proj):
    """Gabali, kuros cilvēki meklēti bez pozas modeļa: tie jāapskata vēlreiz, tiklīdz pozas modelis šajā datorā strādā."""
    out = []
    for p, i, d in _chunks(proj):
        try:
            with np.load(d / f"{i}.cilveki.npz") as z:
                if "pose" in z.files and not z["pose"]:
                    out.append((p, i))
        except (OSError, ValueError, KeyError):
            pass
    return out


def has_people(proj):
    """Vai šim projektam vismaz kaut kur jau ir meklēti cilvēki (tikai paskatās, vai ir faili)."""
    return any((d / f"{i}.cilveki.npz").exists() for p, i, d in _chunks(proj))


NO_POSE = ("Šajā datorā programma nevar noteikt, vai cilvēki kadrā redzami no aizmugures (trūkst onnxruntime vai jaunāka OpenCV), tāpēc "
           "“Kadri no aizmugures” pagaidām neko nemaina; viss pārējais strādā. Aizver programmu un ar interneta pieslēgumu palaid "
           "“Slavesanas meistars.bat”: tā mēģinās uzstādīt trūkstošo.")


def find_people(proj, progress, stop, workers=None):
    """Meklē cilvēkus visos gatavajos gabalos (visām kamerām, arī zāles), kur tie vēl nav meklēti. Atgriež apskatīto kadru skaitu.
    Ja kaut kā trūkst (OpenCV, modeļi, internets pirmajā reizē) vai kaut kas neizdodas, montāža vienkārši notiek bez šīs ziņas;
    iemesls paliek mainīgajā `people_problem`. Kļūda vienā gabalā pārējos neaptur. Kamēr tas notiek, stop.skippable ir True:
    ja kāds ieslēdz stop.skip, atlikušo izlaiž (gatavie gabali paliek, pārējie tiks apskatīti nākamreiz)."""
    global people_problem
    people_problem = ""
    todo = [(p, i) for p, i, d in _chunks(proj) if (d / f"{i}.npz").exists() and not (d / f"{i}.cilveki.npz").exists()]
    weak = _nopose_chunks(proj)
    if not todo and not weak:
        return 0
    try:
        if not faces_ok():
            raise RuntimeError("OpenCV nav uzstādīts")
        for k in MODELS:
            _model(k, lambda m: progress(0, m), stop)
        an = analyzer()
        if an is None:
            raise RuntimeError(f"modeļus neizdevās ielādēt; sīkāk: {riki.log_path()}")
    except riki.Cancelled:
        raise
    except Exception as e:
        people_problem = f"Cilvēku atpazīšana (kadri no aizmugures) šoreiz nenotika: {e}."
        riki.log(people_problem)
        return 0
    if an.pose:
        todo += weak
    elif todo:                                             # lai .bat nākamreiz mēģina uzstādīt onnxruntime uzreiz, nevis pēc 3 dienām
        (riki.data_dir() / "onnxruntime.megin").unlink(missing_ok=True)
    if not todo:
        return 0
    loc, n, bad, t0 = threading.local(), 0, [], time.time()

    def one(p, i):
        try:
            if stop.skip:
                return 0
            if not hasattr(loc, "an"):
                loc.an = analyzer()
            return _people(p, i, proj.fps, stop, loc.an)
        except riki.Cancelled:
            raise
        except Exception as e:                             # nav obligāti: kļūda vienā gabalā neaptur pārējos
            if not bad:
                riki.log_exc(f"Cilvēku meklēšana neizdevās: {p}, {i}. minūte")
            bad.append(type(e).__name__)
            return 0
    stop.skip, stop.skippable = False, True
    try:
        with ThreadPoolExecutor(workers or max(1, min(2, riki.CORES // 2))) as ex:
            fs = [ex.submit(one, p, i) for p, i in todo]
            try:
                for k, f in enumerate(as_completed(fs), 1):
                    n += f.result()
                    left = (time.time() - t0) / k * (len(todo) - k) / 60
                    progress(k / len(todo), f"Gudrā kadrēšana: skatos, kur ir cilvēki, {k}/{len(todo)} minūtes" +
                             (f" (vēl ap {left:.0f} min; var izlaist)" if k >= 2 and left >= 1.5 and not stop.skip else ""))
            except riki.Cancelled:
                for f in fs:
                    f.cancel()
                raise
        if stop.skip:
            people_problem = "Cilvēku meklēšana izlaista: montāža notika ar to, kas jau apskatīts; pārējo programma apskatīs nākamajā “Montēt” reizē."
        elif bad:
            people_problem = (f"Cilvēku atpazīšana neizdevās {len(bad)} no {len(todo)} video minūtēm ({bad[0]}), tāpēc tur montāža notika bez tās. "
                              f"Sīkāk: {riki.log_path()}")
        elif not an.pose:
            people_problem = NO_POSE
    finally:
        stop.skippable = False
    return n


def people(proj, cam, S, E):
    """Cilvēki kamerai posmā [S, E]: (laiki, n[k, (cilvēku skaits, seju skaits)], p[k, PK, 6]); tukšs, ja nav meklēti."""
    T, N, P = [], [], []
    cd = float(CHUNK / proj.fps)
    for s in cam.segs:
        if not s.ok:
            continue
        a, b = max(S, s.start), min(E, s.end)
        if b - a < 1:
            continue
        d = _dir(s.path, proj.fps)
        for i in range(int(max(0, s.src(a)) / cd), int(s.src(b) / cd) + 1):
            f = d / f"{i}.cilveki.npz"
            if not f.exists():
                continue
            try:
                with np.load(f) as z:
                    t, n, p = z["t"], z["n"], z["p"]
            except (OSError, ValueError, KeyError):
                continue
            t = s.start + (i * cd + t - s.off) / (1 + s.k)
            ok = (t >= a) & (t <= b)
            T.append(t[ok]), N.append(n[ok]), P.append(p[ok])
    if not T:
        return np.zeros(0), np.zeros((0, 2), np.int16), np.zeros((0, PK, 6), np.float32)
    T, N, P = np.concatenate(T), np.concatenate(N), np.concatenate(P)
    o = np.argsort(T, kind="stable")
    return T[o], N[o], P[o]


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
