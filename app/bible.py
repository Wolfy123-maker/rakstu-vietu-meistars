"""Bībeles tekstu ielāde. Pamata numerācija = 1965. gada izdevums (latviešu baznīcās ierastā)."""
import pickle, re, unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parent.parent
SRC, CACHE = ROOT / "bible_src", ROOT / "cache"
FILES = {"1965": "Latvian1965Bible.xml", "2012": "Latvian2012Bible.xml", "Gliks": "LatvianGluckBible.xml"}

NAMES = """1. Mozus|2. Mozus|3. Mozus|4. Mozus|5. Mozus|Jozuas|Soģu|Rutes|1. Samuēla|2. Samuēla|1. Ķēniņu|2. Ķēniņu|1. Laiku|2. Laiku|Ezras|Nehemijas|Esteres|Ījaba|Psalms|Salamana pamācības|Salamans Mācītājs|Augstā dziesma|Jesajas|Jeremijas|Raudu dziesmas|Ecēhiēla|Daniēla|Hozejas|Joēla|Amosa|Obadjas|Jonas|Mihas|Nahuma|Habakuka|Cefanjas|Hagaja|Zaharijas|Maleahija|Mateja|Marka|Lūkas|Jāņa|Apustuļu darbi|Romiešiem|1. Korintiešiem|2. Korintiešiem|Galatiešiem|Efeziešiem|Filipiešiem|Kolosiešiem|1. Tesaloniķiešiem|2. Tesaloniķiešiem|1. Timotejam|2. Timotejam|Titam|Filemonam|Ebrejiem|Jēkaba|1. Pētera|2. Pētera|1. Jāņa|2. Jāņa|3. Jāņa|Jūdas|Atklāsmes""".split("|")
assert len(NAMES) == 66


def fold(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))


def words(s):
    return re.findall(r"[a-z0-9]+", fold(s))


def label(b, c, v=None, v2=None):
    s = f"{NAMES[b - 1]} {c}"
    if v:
        s += f":{v}" + (f"-{v2}" if v2 and v2 != v else "")
    return s


class Bible:
    def __init__(self):
        self.t = {}
        for n, f in FILES.items():
            if (SRC / f).exists():
                root = ET.parse(SRC / f).getroot()
                self.t[n] = {(int(b.get("number")), int(c.get("number")), int(v.get("number"))): (v.text or "").strip()
                             for b in root.iter("book") for c in b for v in c if (v.text or "").strip()}
        if not self.t:
            raise RuntimeError(f"Mapē {SRC} nav neviena Bībeles teksta faila.")
        self.main = next(iter(self.t))
        self.maxv = {}
        for d in self.t.values():
            for b, c, v in d:
                self.maxv[b, c] = max(v, self.maxv.get((b, c), 0))
        self.canon = self._align()

    def _align(self):
        """(tulkojums, b, c, v) -> tās pašas vietas numurs galvenajā tulkojumā."""
        CACHE.mkdir(exist_ok=True)
        p = CACHE / ("align-" + "-".join(self.t) + ".pkl")
        if p.exists():
            return pickle.loads(p.read_bytes())
        base = self.t[self.main]
        mk = sorted(base)
        pos = {k: i for i, k in enumerate(mk)}
        idx = {}
        for i, k in enumerate(mk):
            idx.setdefault(k[0], []).append(i)
        st = lambda x: " ".join(w[:5] for w in words(x))
        stems = {k: st(x) for k, x in base.items()}
        out = {}
        for n, d in self.t.items():
            if n == self.main:
                continue
            cur = g = None
            for k in sorted(d):
                lo, hi = idx[k[0]][0], idx[k[0]][-1]
                if k[0] != cur:
                    cur, g = k[0], lo - 1
                g = min(hi, g + 1)                      # gaidāmā vieta: nākamais pants pēc iepriekšējā
                s = st(d[k])
                cand = set(range(max(lo, g - 4), min(hi, g + 4) + 1))
                if k in pos:
                    cand |= set(range(max(lo, pos[k] - 2), min(hi, pos[k] + 2) + 1))
                score = lambda i: fuzz.token_sort_ratio(s, stems[mk[i]]) - abs(i - g) * 1.5
                best = max(cand, key=score)
                if fuzz.token_sort_ratio(s, stems[mk[best]]) < 55:
                    best = g
                out[(n,) + k] = mk[best]
                g = best
        p.write_bytes(pickle.dumps(out))
        return out

    def to_main(self, n, k):
        return k if n == self.main else self.canon.get((n,) + k, k)

    def valid(self, b, c, v=None):
        return (b, c) in self.maxv and (v is None or 1 <= v <= self.maxv[b, c])

    def text(self, b, c, v, v2=None, n=None):
        for name in ([n] if n else self.t):
            parts = [self.t[name].get((b, c, i), "") for i in range(v, (v2 or v) + 1)]
            if any(parts):
                return " ".join(p for p in parts if p)
        return ""
