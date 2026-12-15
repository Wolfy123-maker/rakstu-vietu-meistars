"""Bībeles teksts no bibele.lv (1965. g. revidētais tulkojums, ar LBB atļauju).
Vispirms bibele.lv; nolasītā nodaļa saglabājas mapē cache/bibele_lv, lai otrreiz nav jālādē.
Ja interneta nav vai vietne neatbild, atgriež None, un programma izmanto savu teksta kopiju."""
import html, json, re, time, urllib.parse, urllib.request
from bible import ROOT

URL = "https://bibele.lv/bibele/bibele.php"
DIR = ROOT / "cache" / "bibele_lv"
_mem, _down = {}, [0.0]                     # nodaļas atmiņā; kad pēdējo reizi nebija savienojuma


def _fetch(b, c):
    data = dict(view="reference", type="bible", book=b, chapter=c, verse=0, current_mode="reference",
                last_view="reference", search_mode="C", page=1)
    rq = urllib.request.Request(URL, urllib.parse.urlencode(data).encode(), {"User-Agent": "RakstuVietuMeistars"})
    with urllib.request.urlopen(rq, timeout=8) as r:
        s = r.read().decode("utf-8", "replace")
    m = re.search(r"<SPAN CLASS='normal'>(.*?)</SPAN>", s, re.S | re.I)
    if not m:
        raise ValueError("bibele.lv lapa nav saprotama")
    out = {}
    for part in re.split(r"<br\s*/?>", m[1], flags=re.I):
        t = html.unescape(re.sub(r"<[^>]+>", "", part)).strip()
        k = re.match(r"(\d+)\s+(.*)", t, re.S)
        if k:
            out[int(k[1])] = re.sub(r"\s+", " ", k[2]).strip()
    if not out:
        raise ValueError("bibele.lv nodaļa tukša")
    return out


def chapter(b, c):
    """{pants: teksts} vai None (nav interneta un nav saglabāts)."""
    key = (b, c)
    if key in _mem:
        return _mem[key]
    p = DIR / f"{b}_{c}.json"
    if p.exists():
        try:
            _mem[key] = {int(k): v for k, v in json.loads(p.read_text(encoding="utf-8")).items()}
            return _mem[key]
        except (OSError, ValueError):
            pass
    if time.time() - _down[0] < 300:        # nesen nebija savienojuma: nemēģina katram pantam no jauna
        return None
    try:
        v = _fetch(b, c)
    except Exception as e:
        print("bibele.lv:", e)
        _down[0] = time.time()
        return None
    _mem[key] = v
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return v


def text(b, c, v, v2=None):
    """Panta (vai pantu) teksts no bibele.lv vai None."""
    if not (b and c and v):
        return None
    ch = chapter(b, c)
    if not ch:
        return None
    vs = [ch.get(i) for i in range(v, (v2 or v) + 1)]
    return " ".join(vs) if all(vs) else None


def online():
    return time.time() - _down[0] >= 300
