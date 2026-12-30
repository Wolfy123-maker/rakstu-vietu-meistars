"""Iestatījumi: globālie (visiem projektiem) un projekta (projekts.json -> "iestatijumi").

Programmas faili (app, models, python, cache) ir programmas mapē; jaunāku versiju ieliek, nomainot tikai mapi app.
Lietotāja faili ir atsevišķi:
    iestatijumi.json  - Dokumenti\\Rakstu vietu meistars\\ vai programmas mapē (ja tur jau ir šis fails: Dokumenti netiek lietoti)
    rezultati\\        - projekti (mapi var mainīt)
    rezultati\\Global\\ - labojumi.txt (paša vārdu labojumi) un zurnals.log (abu vietu var mainīt)
Šeit arī laika rādīšana kā VEGAS laika joslā (Ruler Time Format).
"""
import ctypes, json, os, re, shutil, time
from ctypes import wintypes
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
SATURS = {"abi": "Titri un marķieri", "titri": "Tikai titri", "markieri": "Tikai marķieri"}
FORMATS = {"laiks": "Laiks  hh:mm:ss.mmm", "kadri": "Laiks un kadri  hh:mm:ss:ff", "sekundes": "Sekundes  s.mmm", "abs": "Kadri (absolūtie)"}
FPS = (23.976, 24.0, 25.0, 29.97, 30.0, 50.0, 59.94, 60.0)
TULKOJUMI = {"1965": "1965. g. (bibele.lv)", "2012": "2012. g.", "Gliks": "Glika (1689)"}

# noklusētās vērtības un apraksts, kas tiek ierakstīts arī pašā failā
DEF = dict(rezultati="", labojumi="", zurnals="", saglabasana="uzreiz",
           laiks="laiks", fps=25.0, tulkojums="1965", transkripts_blakus=False, uz_vegas="abi", no_vegas="abi", solis=0.0,
           runas_ierice="auto", valodas_ierice="auto", elevenlabs=True, pavedieni=0, rezerve=10, prioritate="zema", atjauninat_auto=True, atjauninat_parbaudits="",
           taustini={}, pedejie_projekti=[], pedejie_veg=[], logi={}, kolonnas={}, sinhronizet=False)
PER_PROJECT = ("tulkojums", "laiks", "fps", "uz_vegas", "no_vegas", "solis")     # šos var iestatīt atsevišķi katram projektam
SAGLABASANA = {"uzreiz": "Uzreiz pēc katras izmaiņas", "minute": "Reizi minūtē", "izslegts": "Izslēgta (saglabā Ctrl+S; aizverot jautā)"}
IERICE = {"auto": "Automātiski (NVIDIA GPU, ja ir)", "gpu": "NVIDIA GPU", "cpu": "Tikai procesors"}
APRAKSTS = {
    "rezultati": "Mape, kur glabājas projekti (katram ierakstam sava mape ar projekts.json). Tukšs = Dokumenti\\Rakstu vietu meistars\\rezultati.",
    "labojumi": "Tavu vārdu labojumu fails (nepareizi = pareizi). Tukšs = rezultati\\Global\\labojumi.txt.",
    "zurnals": "Darbību žurnāla fails. Tukšs = rezultati\\Global\\zurnals.log. Maiņa darbojas pēc programmas restartēšanas.",
    "saglabasana": "Projekta saglabāšana: uzreiz (pēc katras izmaiņas), minute (reizi minūtē) vai izslegts (tikai Ctrl+S; aizverot jautā).",
    "runas_ierice": "Runas atpazīšana: auto (NVIDIA GPU, ja ir), gpu vai cpu (tikai procesors).",
    "valodas_ierice": "Valodas modelis (gramatika, atstāstītās vietas): auto, gpu vai cpu.",
    "elevenlabs": "true = lietot ElevenLabs runas atpazīšanu caur internetu, ja ir atslēga un konts bezmaksas; false = nelietot (atslēga paliek).",
    "pavedieni": "Procesora pavedieni smagajiem darbiem. 0 = automātiski (ne visi kodoli, datoram paliek rezerve).",
    "rezerve": "Cik procentus datora atmiņas vienmēr atstāt brīvu citām programmām (valodas modelis netiek palaists, ja nepietiek).",
    "prioritate": "zema = programma strādā ar pazeminātu prioritāti (dators paliek atsaucīgs); normala.",
    "atjauninat_auto": "true = reizi dienā, startējot programmu, pārbaudīt GitHub, vai ir jaunāka versija (tikai paziņo, neko nemaina).",
    "atjauninat_parbaudits": "Datums, kad pēdējo reizi pārbaudīts (programma raksta pati).",
    "taustini": "Paša mainītās taustiņu kombinācijas {darbība: taustiņi}. Tukšs = noklusētās.",
    "laiks": "Laika formāts kā VEGAS laika joslā: laiks (hh:mm:ss.mmm), kadri (hh:mm:ss:ff), sekundes, abs (absolūtie kadri).",
    "fps": "Kadri sekundē laika formātiem ar kadriem (kā VEGAS projektā).",
    "tulkojums": "Bībeles tulkojums titriem un tabulai: 1965, 2012 vai Gliks.",
    "transkripts_blakus": "true = transkripts redzams blakus tabulai (nav jāpārslēdz cilnes).",
    "uz_vegas": "Ko \"Uz VEGAS\" liek rakstuvietām: abi (titri un marķieri), titri vai markieri. INTRO/REEL reģioni - vienmēr (pēc ķeksīšiem).",
    "no_vegas": "Ko \"No VEGAS\" nolasa: abi (titri un marķieri), titri vai markieri.",
    "solis": "Laika logā: cik sekundes pieliek vai atņem bultiņas un ritenis. 0 = precīzi (1 kadrs vai 0,01 s).",
    "pedejie_projekti": "Pēdējie atvērtie projekti (programma raksta pati).",
    "pedejie_veg": "Pēdējie VEGAS projekti, ar ko strādāts (programma raksta pati).",
    "kolonnas": "Paslēptās kolonnas katrā tabulā (labais klikšķis uz kolonnu virsrakstiem).",
    "sinhronizet": "true = blakus transkripts un rakstuvietu tabula seko viens otram; false = transkripts pārvietojas tikai ar \"atvērt\".",
    "logi": "Logu izmēri un novietojums [x, y, platums, augstums] (programma raksta pati).",
}


def documents():
    """Windows mape "Dokumenti" (arī ja tā pārcelta, piemēram, uz OneDrive)."""
    try:
        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
        g = GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
            r = Path(p.value)
            ctypes.windll.ole32.CoTaskMemFree(p)
            return r
    except (AttributeError, OSError):
        pass
    return Path.home() / "Documents"


USER = documents() / "Rakstu vietu meistars"
PORTABLE = APP / "iestatijumi.json"                   # ja šis fails ir programmas mapē, Dokumenti netiek lietoti
F = PORTABLE if PORTABLE.exists() else USER / "iestatijumi.json"
_cache = None
BOJATS = None                                         # bojāta iestatījumu faila kopija (ja tāds atrasts startējot)
PROJ = None                                           # atvērtā projekta iestatījumi (dict projekts.json iekšā) vai None
on_project = None                                     # izsauc, kad mainīts projekta iestatījums (lai saglabātu projektu)


def _load():
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(F.read_text(encoding="utf-8"))
            if not isinstance(_cache, dict):
                raise ValueError("nav vārdnīca")
        except (OSError, ValueError) as e:
            _cache = {}
            if F.exists() and not isinstance(e, FileNotFoundError):     # fails ir, bet nav nolasāms: saglabā kopiju, nepārraksta klusi
                global BOJATS
                try:
                    BOJATS = F.with_name(f"iestatijumi.bojats_{time.strftime('%Y%m%d_%H%M%S')}.json")
                    shutil.copy2(F, BOJATS)
                except OSError:
                    BOJATS = F
            old = APP / "cache" / "iestatijumi.json"                 # iepriekšējā vieta
            if old.exists():
                try:
                    _cache = json.loads(old.read_text(encoding="utf-8"))
                except ValueError:
                    pass
    return _cache


def where():
    return "programma" if F == PORTABLE else "dokumenti"


def set_where(mode):
    """Pārceļ iestatījumu failu: "programma" (programmas mapē, Dokumenti netiek lietoti) vai "dokumenti"."""
    global F
    new = PORTABLE if mode == "programma" else USER / "iestatijumi.json"
    if new == F:
        return
    old, F = F, new
    _write()
    if old.exists():
        old.unlink()


def get(k, scope=None):
    """scope=None: projekta vērtība, ja tāda ir, citādi globālā; "global": tikai globālā."""
    if scope is None and PROJ is not None and k in PROJ:
        return PROJ[k]
    d = _load()
    if k == "uz_vegas" and k not in d and d.get("tikai_markieri"):     # vecais iestatījums
        return "markieri"
    return d.get(k, DEF[k])


def put(k, v, scope=None):
    """Ja atvērtajam projektam šis iestatījums ir savs, maina projekta vērtību; citādi globālo.
    scope="project": vienmēr projektam, scope="global": vienmēr globāli."""
    if scope == "project" or scope is None and PROJ is not None and k in PROJ:
        if PROJ is not None:
            PROJ[k] = v
            if on_project:
                on_project()
        return
    _load()[k] = v
    _write()


def unset_project(k):
    if PROJ is not None and k in PROJ:
        del PROJ[k]
        if on_project:
            on_project()


def _write():
    d = _load()
    d.pop("_apraksts", None)
    F.parent.mkdir(parents=True, exist_ok=True)
    out = {"_apraksts": APRAKSTS} | {k: d[k] for k in DEF if k in d}
    tmp = F.with_name(F.name + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, F)                                 # vecais fails nekad nepaliek pa pusei pārrakstīts


def remember(k, item, n=10):
    """Saraksts "pēdējie ...": jaunākais pirmais, bez atkārtojumiem, tikai esoši faili."""
    item = str(item)
    put(k, [item] + [x for x in get(k) if x != item and Path(x).exists()][:n - 1])


def results():
    """Projektu mape (izveido, ja nav)."""
    p = Path(get("rezultati") or USER / "rezultati")
    p.mkdir(parents=True, exist_ok=True)
    return p


def global_dir():
    """rezultati\\Global: kopīgi faili visiem projektiem."""
    return results() / "Global"


def log_file():
    return Path(get("zurnals") or global_dir() / "zurnals.log")


def user_rules():
    """Lietotāja labojumu fails (izveido ar paskaidrojumu, ja nav; pārceļ no iepriekšējās vietas)."""
    p = Path(get("labojumi") or global_dir() / "labojumi.txt")
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        old = USER / "labojumi.txt"
        if not get("labojumi") and old.exists() and old != p:
            shutil.move(str(old), str(p))
            return p
        p.write_text("# Tavi labojumi vārdiem, ko runas atpazīšana mēdz pārprast. Formāts:  nepareizi = pareizi\n"
                     "# Piemērs:  Zara Bābels = Zerubābels\n"
                     "# Darbojas nākamajā apstrādē (vai ar \"Meklēt rakstuvietas no jauna\"). Programmas pašas labojumi: app\\labojumi.txt\n",
                     encoding="utf-8")
    return p


def ensure():
    """Iestatījumu fails, rezultātu mape un labojumu fails, lai tos var atvērt un apskatīt."""
    if not F.exists():
        _write()
    user_rules()
    results()


def fmt(t, kind=None, fps=None):
    kind, fps = kind or get("laiks"), fps or get("fps")
    t = max(0.0, float(t))
    if kind == "sekundes":
        return f"{t:.3f}"
    if kind == "abs":
        return str(round(t * fps))
    if kind == "kadri":
        n = round(t * fps)
        r = round(fps)
        s = int(n // fps)
        return f"{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}:{min(r - 1, int(round(n - s * fps))):02}"
    ms = round(t * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"


def parse(s, kind=None, fps=None):
    """Teksts -> sekundes vai None. Saprot visus formātus: 1:02:03.456, 02:03,4, 01:02:03:12 (kadri), 123.5, 3087 (kadri)."""
    kind, fps = kind or get("laiks"), fps or get("fps")
    s = s.strip().replace(",", ".")
    if not s:
        return None
    try:
        if ":" not in s:
            x = float(s)
            return x / fps if kind == "abs" else x
        p = s.split(":")
        if len(p) == 4:                                      # hh:mm:ss:ff
            h, m, sec, fr = p
            return int(h) * 3600 + int(m) * 60 + float(sec) + float(fr) / fps
        if len(p) > 3 or not all(re.fullmatch(r"\d+(\.\d*)?", x) for x in p):
            return None
        v = 0.0
        for x in p:
            v = v * 60 + float(x)
        return v
    except ValueError:
        return None
