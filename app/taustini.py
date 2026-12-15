"""Taustiņu kombinācijas: viens saraksts programmai, iestatījumiem un palīdzībai.

Maināmās kombinācijas glabājas iestatījumos ("taustini": {darbība: taustiņi}); tukšs = noklusētā.
"""
import iestatijumi as I

# (darbība, noklusētie taustiņi, ko dara, kur darbojas, maināms)
KEYS = [
    ("atsaukt", "Ctrl+Z", "Atsaukt pēdējo izmaiņu (līdz 60 soļiem)", "visur", True),
    ("atkartot", "Ctrl+Y", "Atkārtot atsaukto", "visur", True),
    ("dzest", "Del", "Dzēst iezīmētās rindas (transkriptā – rindu tekstu)", "tabulā", True),
    ("kekitis", "Space", "Ieslēgt vai noņemt ķeksīti iezīmētajām rindām", "tabulā", True),
    ("atskanot", "Return", "Atskaņot iezīmēto rindu", "tabulā", True),
    ("labot", "F2", "Labot (rakstuvietu, transkripta rindu vai frāzes laiku)", "tabulā", True),
    ("sakums", "Ctrl+[", "Iezīmētās transkripta rindas laiks kā izvēlētās rakstuvietas sākums", "visur", True),
    ("beigas", "Ctrl+]", "Iezīmētās transkripta rindas laiks kā izvēlētās rakstuvietas beigas", "visur", True),
    ("parbaudit", "Ctrl+K", "Pārbaudīt iezīmētās rakstuvietas", "visur", True),
    ("meklet", "Ctrl+F", "Atlasīt (meklēt tabulā)", "visur", True),
    ("apturet", "Esc", "Apturēt skaņu, notīrīt atlasi un iezīmējumu; logā – aizvērt", "visur", True),
    ("atvert", "Ctrl+O", "Atvērt projektu", "visur", True),
    ("saglabat", "Ctrl+S", "Saglabāt", "visur", True),
    ("saglabat_ka", "Ctrl+Shift+S", "Saglabāt kā (projekta kopija citā mapē)", "visur", True),
    ("uz_vegas", "Ctrl+E", "Uz VEGAS", "visur", True),
    ("iestatijumi", "Ctrl+,", "Iestatījumi", "visur", True),
    ("palidziba", "F1", "Palīdzība", "visur", True),
]
FIXED = [   # nemaināmās (standarta Windows), redzamas palīdzībā un iestatījumos
    ("Ctrl+C", "Kopēt iezīmētās rindas (var ielīmēt Excel)"),
    ("Ctrl+A", "Iezīmēt visas rindas"),
    ("Enter (ciparu blokā)", "Atskaņot iezīmēto rindu (tāpat kā “Atskaņot”)"),
    ("Ctrl / Shift + klikšķis", "Iezīmēt vairākas rindas"),
    ("Dubultklikšķis", "Atskaņot no šīs vietas"),
    ("Labais klikšķis", "Izvēlne: labot, pievienot, pārbaudīt, kopēt"),
]
DEFAULT = {k: d for k, d, *_ in KEYS}
NAMES = {k: t for k, _, t, *_ in KEYS}


def key(k):
    """Pašreizējie taustiņi darbībai (paša iestatītie vai noklusētie; tukšs = izslēgts)."""
    return I.get("taustini").get(k, DEFAULT[k])


def set_keys(d):
    """d: {darbība: taustiņi}; noklusētās vērtības netiek glabātas."""
    I.put("taustini", {k: v for k, v in d.items() if k in DEFAULT and v != DEFAULT[k]}, scope="global")


def conflicts(d):
    """Vienādi taustiņi vairākām darbībām -> {taustiņi: [darbības]}."""
    seen = {}
    for k, v in d.items():
        if v:
            seen.setdefault(v.casefold(), []).append(k)
    for v, _ in FIXED:
        if v.casefold() in seen:
            seen[v.casefold()].append("(standarta)")
    return {v: ks for v, ks in seen.items() if len(ks) > 1}


def html():
    """Tabula palīdzībai: tieši tās kombinācijas, kas tagad iestatītas, un nemaināmās."""
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;")
    rows = [f'<tr><td class="k">{esc(nice(k) or "(nav)")}</td><td>{esc(t)}</td></tr>' for k, _, t, *_ in KEYS]
    rows += [f'<tr><td class="k">{esc(v)}</td><td>{esc(t)}</td></tr>' for v, t in FIXED]
    return ('<table border="0" cellspacing="0"><tr><th>Taustiņi</th><th>Ko dara</th></tr>' + "".join(rows) + "</table>"
            '<p>Kombinācijas var mainīt: <b>Iestatījumi → Taustiņi</b>.</p>')


def render_help(text):
    """Palīdzības HTML: [[darbība]] -> pašreizējie taustiņi, <!--TAUSTINI--> -> tabula."""
    import re
    return re.sub(r"\[\[(\w+)\]\]", lambda m: nice(m[1]) or "(nav)", text.replace("<!--TAUSTINI-->", html()))


SHOW = {"Return": "Enter", "Space": "Atstarpe", "Del": "Del", "Esc": "Esc", "Backspace": "Backspace"}


def nice(k):
    """Kombinācija cilvēkam: Enter, Atstarpe (nevis Return, Space)."""
    return "+".join(SHOW.get(p, p) for p in key(k).split("+")) if key(k) else ""
