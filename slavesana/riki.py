"""FFmpeg atrašana un palaišana, failu īpašības, keša mape, iestatījumi."""
import hashlib, json, os, shutil, subprocess, sys, threading, time, traceback
from fractions import Fraction
from pathlib import Path

NAME = "Slavēšanas meistars"
WIN = os.name == "nt"
FLAGS = {"creationflags": 0x08000000 | 0x00004000} if WIN else {}      # bez loga, zemāka prioritāte: dators paliek lietojams
CORES = os.cpu_count() or 4


class Cancelled(Exception):
    pass


def data_dir():
    base = os.environ.get("SLAV_DATI") or os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "SlavesanasMeistars")
    p = Path(base)
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir():
    p = data_dir() / "kess"
    p.mkdir(exist_ok=True)
    return p


def load_prefs():
    try:
        return json.loads((data_dir() / "iestatijumi.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_prefs(d):
    (data_dir() / "iestatijumi.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def log_path():
    """Kļūdu žurnāls: Windows datorā programma strādā bez konsoles loga, tāpēc kļūdas tiek pierakstītas šeit."""
    return data_dir() / "kludas.txt"


_log = threading.Lock()
console = True                                             # False, ja konsoles nav un sys.stderr jau raksta žurnālā (main.main)


def log(text):
    """Pieraksta tekstu kļūdu žurnālā (ar laiku) un, ja ir konsole, parāda arī tur. Nekad neizraisa jaunu kļūdu."""
    text = str(text).rstrip()
    try:
        if console and sys.stderr:
            print(text, file=sys.stderr, flush=True)
    except Exception:
        pass
    try:
        with _log:
            f = log_path()
            if f.exists() and f.stat().st_size > 1 << 20:     # neaug bezgalīgi: paliek pēdējā puse
                f.write_bytes(f.read_bytes()[-(1 << 19):])
            with open(f, "a", encoding="utf-8") as w:
                w.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}\n")
    except Exception:
        pass


def log_exc(what=""):
    """Pieraksta žurnālā kļūdu, kas tikko noķerta ar except."""
    log((what + "\n" if what else "") + traceback.format_exc())


def due(name, days):
    """Vai ir pienācis laiks mēģināt vēlreiz (piem., uzstādīt papildu daļu): ne biežāk kā reizi `days` dienās. Atzīmē šo mēģinājumu."""
    f = data_dir() / f"{name}.megin"
    try:
        if f.exists() and time.time() - f.stat().st_mtime < days * 86400:
            return False
        f.write_text(time.strftime("%Y-%m-%d %H:%M"), encoding="utf-8")
    except OSError:
        pass
    return True


def move(src, dst, msg=None):
    """Pārliek gatavu failu īstajā vietā. Windows to neļauj, kamēr vecais fails ir kaut kur atvērts: pamēģina vairākas reizes,
    tad saprotama kļūda."""
    for k in range(6):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if k == 5:
                raise RuntimeError(msg or f"Nevar pārrakstīt failu “{Path(dst).name}”: tas ir atvērts citā programmā. "
                                   "Aizver to (vai aizver un atver šo programmu no jauna) un mēģini vēlreiz.")
            time.sleep(.4)


def writable(path):
    """Vai esošu failu drīkstēs pārrakstīt (False, ja tas ir atvērts, piem., video atskaņotājā, vai aizsargāts)."""
    try:
        if os.path.exists(path):
            open(path, "ab").close()
            if WIN:
                os.rename(path, path)                      # Windows: neizdodas, ja fails ir atvērts citā programmā
        return True
    except OSError:
        return False


_ff = None


def ffmpeg():
    """ffmpeg.exe: blakus programmai, sistēmā vai no imageio-ffmpeg."""
    global _ff
    if _ff is None:
        here = Path(__file__).resolve().parent / ("ffmpeg.exe" if WIN else "ffmpeg")
        _ff = str(here) if here.exists() else shutil.which("ffmpeg")
        if not _ff:
            import imageio_ffmpeg
            _ff = imageio_ffmpeg.get_ffmpeg_exe()
    return _ff


class Stop:
    """Atcelšana: aptur arī visus palaistos ffmpeg procesus."""
    def __init__(self):
        self.on, self.procs, self.lock = False, set(), threading.Lock()

    def cancel(self):
        with self.lock:
            self.on = True
            for p in self.procs:
                try:
                    p.kill()
                except OSError:
                    pass

    def check(self):
        if self.on:
            raise Cancelled()


def run(args, stop=None, cwd=None):
    """Palaiž ffmpeg, atgriež stdout baitus. Kļūdas gadījumā RuntimeError ar ffmpeg paziņojumu."""
    stop = stop or Stop()
    stop.check()
    p = subprocess.Popen([ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *map(str, args)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, **FLAGS)
    with stop.lock:
        stop.procs.add(p)
        if stop.on:
            p.kill()
    try:
        out, err = p.communicate()
    finally:
        with stop.lock:
            stop.procs.discard(p)
    stop.check()
    if p.returncode:
        raise RuntimeError(err.decode("utf-8", "replace").strip()[-1500:] or f"ffmpeg kļūda {p.returncode}")
    return out


def probe(path):
    """Faila īpašības: ilgums, izmērs, kadri sekundē, vai ir skaņa."""
    import av
    with av.open(str(path)) as c:
        d = {"len": (c.duration or 0) / 1e6, "w": 0, "h": 0, "fps": None, "audio": bool(c.streams.audio), "video": False}
        vs = [s for s in c.streams.video if not (s.disposition & av.stream.Disposition.attached_pic)]
        if vs:
            v = vs[0]
            r = v.average_rate or v.guessed_rate or Fraction(25)
            d.update(video=True, w=v.width, h=v.height, fps=[r.numerator, r.denominator])
            if v.duration and v.time_base:
                d["len"] = min(d["len"], float(v.duration * v.time_base)) or d["len"]
    return d


def key(path, *extra):
    """Keša atslēga: mainās, ja mainās fails."""
    try:
        st = os.stat(path)
        sig = f"{st.st_size}|{int(st.st_mtime)}"
    except OSError:
        sig = "nav"
    return hashlib.sha1("|".join([str(path), sig, *map(str, extra)]).encode("utf-8")).hexdigest()[:20]


def has_nvenc():
    """Vai der NVIDIA kodētājs (pārbauda ar īstu mēģinājumu)."""
    global _nv
    if _nv is None:
        try:
            run(["-f", "lavfi", "-i", "color=black:s=640x360:r=25:d=0.4", "-c:v", "h264_nvenc", "-f", "null", "-"])
            _nv = True
        except (RuntimeError, OSError):
            _nv = False
    return _nv


_nv = None


def clear_cache():
    shutil.rmtree(cache_dir(), ignore_errors=True)


def cache_size():
    return sum(f.stat().st_size for f in cache_dir().rglob("*") if f.is_file())
