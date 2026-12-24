"""Rakstvietas -> gatavs VEGAS projekts pēc draudzes RV veidnes (veidne_2026.veg): tas pats stils, teksts, vieta un marķieri."""
import re, struct
from difflib import SequenceMatcher
from pathlib import Path
from rapidfuzz import fuzz
from bible import Bible, fold, label
import bibele_lv

TEMPLATE = Path(__file__).parent / "veidne_2026.veg"
GEN = bytes.fromhex("9d78e80f470c2a44afb00daf97669317")           # (Legacy) Text
MEDIA, MEDIAS, EVENTS, EVENT = "5d2d8fb2", "5b2d8fb2", "49076c4d", "4a076c4d"
MARKS, MARK = "f40e0290", "5662f7ab"
RIGHT, CHARS = 36.0, 78                                            # rindas lielākais platums (em) un garums (zīmes)
MAXL = 4                                                           # vairāk rindu vienā titrā veidnē nav (Y)
BREAK = "\n\n"                                                    # lietotāja likta titra robeža labotā tekstā
Y = {1: .847, 2: .847, 3: .8122, 4: .7557}                          # no veidnes
# Arial Bold zīmju platumi (1/1000 em), lai teksta kreisā mala vienmēr ir tajā pašā vietā kā veidnē
_W = dict(zip(" !\"#$%&'()*+,-./0123456789:;<=>?@", (278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, *[556] * 10, 333, 333, 584, 584, 584, 611, 975)))
_W |= dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611)))
_W |= dict(zip("abcdefghijklmnopqrstuvwxyz", (556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500)))
_W |= {"“": 500, "”": 500, "„": 500, "–": 556, "—": 1000, "…": 1000, "’": 278, "‘": 278}


def width(s):
    return sum(_W.get(c) or _W.get(fold(c), 600) if not c.isupper() else _W.get(fold(c).upper(), 722) for c in s) / 1000


# ---- .veg (RIFF64) koks ----
def parse(d, a, b):
    out = []
    while a + 24 <= b:
        n = struct.unpack_from("<Q", d, a + 16)[0]
        if n < 24 or a + n > b:
            raise ValueError("veidnes fails nav saprotams")
        if d[a:a + 4] in (b"riff", b"list"):
            out.append([d[a:a + 16], d[a + 24:a + 40], parse(d, a + 40, a + n)])
        else:
            out.append([d[a:a + 16], None, d[a + 24:a + n]])
        a += (n + 7) // 8 * 8
    return out


def build(nodes):
    out = b""
    for g, t, x in nodes:
        x = x if t is None else t + build(x)
        out += g + struct.pack("<Q", len(x) + 24) + x + b"\0" * (-len(x) % 8)
    return out


def find(nodes, kind):
    for n in nodes:
        if n[1] is not None:
            if n[1][:4].hex() == kind:
                return n
            r = find(n[2], kind)
            if r:
                return r


def put(b, o, f, *v):
    struct.pack_into("<" + f, b, o, *v)


def rtf(lines):
    esc = lambda s: "".join(("\\" + c if c in "\\{}" else c) if " " <= c < "\x7f" else "".join(f"\\'{x:02x}" for x in c.encode("cp1257", "ignore")) for c in s)
    return (r"{\rtf1\ansi\ansicpg1252\deff0\deflang1033{\fonttbl{\f0\fnil\fcharset186{\*\fname Arial;}Arial Baltic;}{\f1\fnil\fcharset0 Arial;}}" "\r\n"
            r"{\colortbl ;\red0\green0\blue0;}" "\r\n" r"\viewkind4\uc1\pard\cf1\lang1062\b\f0\fs32 " + "\\par\r\n".join(map(esc, lines))
            + "\\lang1033\\fs144\\par\r\n}\r\n").encode("ascii") + b"\0"


def blob_at(p):
    g = p.index(GEN)
    b = g + 52 + struct.unpack_from("<I", p, g + 48)[0]
    return g, b, struct.unpack_from("<I", p, g + 16)[0]


def set_blob(p, make):
    """Nomaina teksta datus abās vietās (pats teksts un tā atslēgkadrs)."""
    g, b, n = blob_at(p)
    if struct.unpack_from("<I", p, b + n + 24)[0] != n or struct.unpack_from("<I", p, b + 456)[0] + 460 != n:
        raise ValueError("veidnes teksta dati nav saprotami")
    new = make(bytes(p[b:b + n]))
    head, mid, tail = bytearray(p[:b]), bytearray(p[b + n:b + n + 28]), p[b + 2 * n + 28:][:152]
    put(head, g + 16, "I", len(new))
    put(mid, 24, "I", len(new))
    r = head + new + mid + new + tail
    return bytes(r + b"\0" * (-len(r) % 8))


def set_theme(p, text):
    """Tēmas titrā nomaina tikai tēmas tekstu (stils, vieta un "SVĒTRUNAS TĒMA" paliek)."""
    esc = rtf([text.strip().upper()]).decode("ascii").split(r"\fs32 ", 1)[1].split("\\lang1033")[0]

    def make(b):
        t = b[460:].rstrip(b"\0").decode("ascii")
        a = t.index("\\fs44 ") + 6
        z = t.index("\\fs32\\par", a)
        t = (t[:a] + esc + t[z:]).encode("ascii") + b"\0"
        b = bytearray(b[:460])
        put(b, 456, "I", len(t))
        return bytes(b) + t
    return set_blob(bytearray(p), make)


def media(p, lines, uid, serial, length):
    def make(b):
        b, t = bytearray(b[:460]), rtf(lines)
        put(b, 440, "d", .024978 * max(map(width, lines)) - .92346)
        put(b, 448, "d", Y[min(4, len(lines))])
        put(b, 456, "I", len(t))
        return bytes(b) + t
    p = bytearray(set_blob(p, make))
    old = struct.unpack_from("<I", p, 60)[0]
    num = re.search(rb"\(\0((?:\d\0){5})\)\0", p)
    p[num.start(1):num.end(1)] = f"{serial:05}".encode("utf-16le")
    g = p.index(GEN)
    if struct.unpack_from("<I", p, g - 20)[0] != old - 14828:
        raise ValueError("veidnes numuri nav saprotami")
    put(p, 60, "I", uid)
    put(p, g - 20, "I", uid - 14828)
    put(p, 284, "q", length)
    put(p, 292, "I", serial)
    return bytes(p)


def event(e, uid, eid, serial, start, length):
    kids = [[g, t, x] for g, t, x in e[2]]
    a, b = bytearray(kids[0][2]), bytearray(kids[1][2])
    put(a, 16, "qq", start, length)
    put(a, 64, "I", eid)
    put(b, 24, "q", length)
    put(b, 36, "I", uid)
    num = re.search(rb"((?:\d\0){5})\0\0", b)
    b[num.start(1):num.end(1)] = f"{serial:05}".encode("utf-16le")
    kids[0][2], kids[1][2] = bytes(a), bytes(b)
    return [e[0], e[1], kids]


def marker(g, pos, mid, text, length=0):
    """length > 0: zaļš reģions (VEGAS rāda to ar sākumu, beigām un tekstu), citādi oranžs marķieris."""
    t = text.encode("utf-16le") + b"\0\0"
    x = struct.pack("<IIqqIIII", 40, 0, pos, length, mid, 1 if length else 0, len(t), 0) + t
    return [g, None, x + b"\0" * (-len(x) % 8)]


def project(pages, marks, template=None, theme_text=""):
    """pages: [(sākums, beigas, [rindas])], marks: [(laiks, teksts)] -> .veg faila baiti. theme_text: svētrunas tēma."""
    d = (template or TEMPLATE).read_bytes()
    tree = parse(d, 0, len(d))
    if build(tree) != d:
        raise ValueError("veidnes fails nav saprotams")
    M, E, K = find(tree, MEDIAS), find(tree, EVENTS), find(tree, MARKS)
    theme, src = None, {}                                                      # rindu skaits -> (media, notikums) no veidnes
    evs = [x for x in E[2] if x[1] and x[1][:4].hex() == EVENT]
    for e in evs:
        uid = struct.unpack_from("<I", e[2][1][2], 36)[0]
        m = next(m for m in M[2] if m[0][:4].hex() == MEDIA and struct.unpack_from("<I", m[2], 60)[0] == uid)
        g, b, _ = blob_at(m[2])
        name = m[2][g + 52:b].decode("utf-16le").strip("\0 ")
        k = re.match(r"RV (\d) rind", name)
        if k:
            src.setdefault(int(k[1]), (m, e))
        elif name == "Svētrunas Tēma":
            theme = theme or e
    uid0 = max(struct.unpack_from("<I", m[2], 60)[0] for m in M[2] if m[0][:4].hex() == MEDIA) + 1
    eid0 = max(struct.unpack_from("<I", e[2][0][2], 64)[0] for e in evs) + 1
    ms, es, f = [], [], lambda t: round(t * 30) * 1000000 // 3    # kadri pie 30 fps, 100 ns vienībās
    for i, (a, z, lines) in enumerate(pages):
        m, e = src.get(max(2, min(len(lines), 3))) or src[min(len(lines), 3)]     # kā draudzes projektos: 1-2 rindas -> "RV 2 rindas"
        s, n = f(a), max(f(z) - f(a), 5000000)
        ms.append([m[0], None, media(m[2], lines, uid0 + i, 16600 + i, n)])
        es.append(event(e, uid0 + i, eid0 + i, 16600 + i, s, n))
    if theme:                                                     # tēmas titrs paliek savā vietā, ja tur nav rakstvietas
        a = bytearray(theme[2][0][2])
        s, n = struct.unpack_from("<qq", a, 16)
        free = f(pages[0][0]) if pages else s + n
        s = min(s, max(0, free - n))
        n = min(n, free - s)
        if n >= 20000000:
            put(a, 16, "qq", s, n)
            es.insert(0, [theme[0], theme[1], [[theme[2][0][0], None, bytes(a)], *theme[2][1:]]])
            if theme_text.strip():
                uid = struct.unpack_from("<I", theme[2][1][2], 36)[0]
                k = next(i for i, m in enumerate(M[2]) if m[0][:4].hex() == MEDIA and struct.unpack_from("<I", m[2], 60)[0] == uid)
                M[2][k] = [M[2][k][0], None, set_theme(M[2][k][2], theme_text)]
            marks = marks + [(s / 1e7, "TEMA new")]
    k = E[2].index(evs[0])
    E[2][k:k + len(evs)] = es
    M[2].extend(ms)                                               # veidnes paraugi paliek projektā
    K[2][:] = [marker(K[2][0][0], f(m[0]), i + 1, m[1], f(m[0] + m[2]) - f(m[0]) if len(m) > 2 else 0)
                for i, m in enumerate(sorted(marks))]
    return build(tree)


# ---- pievienošana jau esošam projektam ----
TRACKS = "47076c4d"
_PATH = re.compile(r"(?:[A-Za-z]:\\|\\\\)[^\x00<>\"|?*\r\n]{2,300}?\.[A-Za-z0-9]{2,5}(?=\x00|$)")


def media_paths(tree):
    """{media uid: faila ceļš} projekta failiem (ieraksti, attēli...)."""
    out = {}
    for m in find(tree, MEDIAS)[2]:
        if m[0][:4].hex() != MEDIA or len(m[2]) < 64 or GEN in m[2]:
            continue
        uid = struct.unpack_from("<I", m[2], 60)[0]
        for k in (0, 1):
            p = _PATH.search(m[2][k:len(m[2]) - (len(m[2]) - k) % 2].decode("utf-16le", "ignore"))
            if p:
                out[uid] = p[0]
                break
    return out


def _events(tree):
    """Visi notikumi visos celiņos: (celiņš, EVENTS saraksts, notikums)."""
    for tr in find(tree, TRACKS)[2]:
        for c in tr[2]:
            if c[1] is not None and c[1][:4].hex() == EVENTS:
                for e in c[2]:
                    if e[1] and e[1][:4].hex() == EVENT:
                        yield tr, c, e


def clips(tree, uid):
    """Ieraksta gabali laika līnijā: [(sākums, vieta ierakstā, garums)] sekundēs (sagriezts ieraksts = vairāki gabali)."""
    out = set()
    for _, _, e in _events(tree):
        if len(e[2]) > 1 and e[2][1][1] is None and struct.unpack_from("<I", e[2][1][2], 36)[0] == uid:
            s, n = struct.unpack_from("<qq", e[2][0][2], 16)
            o = struct.unpack_from("<q", e[2][1][2], 16)[0]
            out.add((s / 1e7, o / 1e7, n / 1e7))
    return sorted(out)


def _name(m):
    try:
        g, b, _ = blob_at(m[2])
        return m[2][g + 52:b].decode("utf-16le").strip("\0 ")
    except (ValueError, UnicodeDecodeError, struct.error):
        return ""


def check_2026(tree):
    TR = find(tree, TRACKS)
    if not TR or any(c[1] is None and len(c[2]) != 368 for tr in TR[2] for c in tr[2][:1]):
        raise ValueError("projekts nav saglabāts ar VEGAS 2026 (citai versijai lieto skriptu Tools > Scripting)")


def merge(d, pages, marks, theme_text=""):
    """Esoša VEGAS 2026 projekta baiti + titri un marķieri (laiki jau projekta laika līnijā) -> jauni baiti.
    Esošie notikumi un marķieri paliek; titri ieiet projekta RV titru celiņā (ja tāda nav - jauns celiņš augšā).
    -> (baiti, pievienoto titru skaits, izlaisto skaits)."""
    tree = parse(d, 0, len(d))
    if build(tree) != d:
        raise ValueError("projekta fails nav saprotams")
    tpl_d = TEMPLATE.read_bytes()
    tpl = parse(tpl_d, 0, len(tpl_d))
    check_2026(tree)
    TR = find(tree, TRACKS)
    M, Mt, Et = find(tree, MEDIAS), find(tpl, MEDIAS), find(tpl, EVENTS)
    src = {}
    for e in (x for x in Et[2] if x[1] and x[1][:4].hex() == EVENT):
        uid = struct.unpack_from("<I", e[2][1][2], 36)[0]
        m = next(m for m in Mt[2] if m[0][:4].hex() == MEDIA and struct.unpack_from("<I", m[2], 60)[0] == uid)
        k = re.match(r"RV (\d) rind", _name(m))
        if k:
            src.setdefault(int(k[1]), (m, e))
    names = {struct.unpack_from("<I", m[2], 60)[0]: _name(m) for m in M[2] if m[0][:4].hex() == MEDIA and GEN in m[2]}
    evs = list(_events(tree))
    uidof = lambda e: struct.unpack_from("<I", e[2][1][2], 36)[0] if len(e[2]) > 1 and e[2][1][1] is None else None
    rv = next((c for tr, c, e in evs if names.get(uidof(e), "").startswith("RV ")), None)
    if rv is None:                                                 # nav RV titru celiņa: veidnes titru celiņš projekta augšā
        tr = next(tr for tr in find(tpl, TRACKS)[2] if Et in tr[2])
        head = bytearray(tr[2][0][2])
        put(head, 20, "I", max(struct.unpack_from("<I", t[2][0][2], 20)[0] for t in TR[2]) + 1)
        rv = [Et[0], Et[1], []]
        TR[2].insert(0, [tr[0], tr[1], [[tr[2][0][0], None, bytes(head)], rv] + [c for c in tr[2][1:] if c is not Et]])
    uid0 = max([struct.unpack_from("<I", m[2], 60)[0] for m in M[2] if m[0][:4].hex() == MEDIA] + [0]) + 1
    eid0 = max([struct.unpack_from("<I", e[2][0][2], 64)[0] for _, _, e in evs] + [0]) + 1
    ser0 = max([16600] + [int(x.decode("utf-16le")) + 1 for m in M[2] for x in re.findall(rb"\(\0((?:\d\0){5})\)\0", m[2])])
    busy = [struct.unpack_from("<qq", e[2][0][2], 16) for e in rv[2] if e[1] and e[1][:4].hex() == EVENT]
    f = lambda t: round(t * 30) * 1000000 // 3
    added = skipped = 0
    for a, z, lines in pages:
        s, n = f(a), max(f(z) - f(a), 5000000)
        if any(s < bs + bn and bs < s + n for bs, bn in busy):        # tur jau ir titrs: neliek otru virsū
            skipped += 1
            continue
        m, e = src.get(max(2, min(len(lines), 3))) or src[min(len(lines), 3)]
        i = added
        M[2].append([m[0], None, media(m[2], lines, uid0 + i, ser0 + i, n)])
        rv[2].append(event(e, uid0 + i, eid0 + i, ser0 + i, s, n))
        busy.append((s, n))
        added += 1
    rv[2].sort(key=lambda e: struct.unpack_from("<q", e[2][0][2], 16)[0] if e[1] and e[1][:4].hex() == EVENT else -1)
    if theme_text.strip():                                         # projekta tēmas titrs (ja ir): jauns teksts
        for k, m in enumerate(M[2]):
            if m[0][:4].hex() == MEDIA and GEN in m[2] and _name(m) == "Svētrunas Tēma":
                try:
                    M[2][k] = [m[0], None, set_theme(m[2], theme_text)]
                except ValueError:
                    pass
    K = find(tree, MARKS)
    if K is None:
        Kt = find(tpl, MARKS)
        K = [Kt[0], Kt[1], []]
        root = tree[0][2]
        root.insert(root.index(TR) + 1, K)
    mg = (K[2] or find(tpl, MARKS)[2])[0][0]
    old = [(struct.unpack_from("<q", x[2], 8)[0], x[2][40:].decode("utf-16le", "ignore").split("\0")[0]) for x in K[2] if len(x[2]) >= 40]
    mid = max([struct.unpack_from("<I", x[2], 24)[0] for x in K[2] if len(x[2]) >= 40] + [0])
    for m in sorted(marks):
        pos = f(m[0])
        if any(t == m[1] and abs(p - pos) < 30000000 for p, t in old):   # tāds marķieris tuvumā (3 s) jau ir
            continue
        mid += 1
        K[2].append(marker(mg, pos, mid, m[1], f(m[0] + m[2]) - pos if len(m) > 2 else 0))
    return build(tree), added, skipped


# ---- teksts pēc RV pieraksta ----
_bible = None


def old_text(h):
    """1965. gada teksts; ja lietotājs tekstu vai atsauci labojis ar roku, paliek lietotāja teksts."""
    global _bible
    k = h.get("key") or ()
    if h.get("tr", "1965") != "1965":                                # izvēlēts cits tulkojums: tā teksts
        return h["text"]
    if len(k) == 4 and all(k):
        _bible = _bible or Bible()
        lv = bibele_lv.text(*k)
        if h["ref"] == label(*k) and (h["text"] in [_bible.text(*k, n=n) for n in _bible.t] or h["text"] == lv):
            return lv or _bible.text(*k, n="1965") or h["text"]
    return h["text"]


def quotes(s):
    s = re.sub(r'(^|[\s(“])"', r"\1“", s).replace('"', "”").replace(" - ", " – ")
    return re.sub(r"\s+", " ", s).strip()


def plain(lines):
    """Titrā pēdiņas un domuzīme kā bibele.lv un Daniela titros: " un -."""
    return [re.sub(r"[“”„]", '"', x).replace(" – ", " - ") for x in lines]


def clean(s):
    """Nogriezta gabala malas: bez liekām pēdiņām un pieturzīmēm beigās."""
    s = s.strip().rstrip(",;:–- ")
    if s.count("“") > s.count("”"):
        s = s[1:] if s.startswith("“") and s.count("“") == 1 else s + "”"
    elif s.count("”") > s.count("“"):
        s = s.replace("”", "", 1)
    return s


def part(text, said):
    """Tikai tā panta daļa, ko runātājs tiešām citē: no pirmās līdz pēdējai sadzirdētajai frāzei."""
    cl = re.findall(r"[^,;:.?!]+(?:[,;:.?!]+[”\"]?|$)\s*", text)
    q = fold(said)
    w = [x for x in re.findall(r"\w+", q)]
    def hit(c):
        x = re.findall(r"\w+", fold(c))
        if len(x) < 2:
            return False
        m = sum(b.size for b in SequenceMatcher(None, x, w, autojunk=False).get_matching_blocks())
        return m / len(x) >= .6 or len(x) >= 3 and fuzz.partial_ratio(" ".join(x), q) >= 80
    ok = [i for i, c in enumerate(cl) if hit(c)]
    if not ok:
        return text, False, False
    a, z = ok[0], ok[-1] + 1
    while a and len(re.findall(r"\w+", "".join(cl[a:z]))) < 5:      # pārāk īss gabals nav saprotams
        a -= 1
    while z < len(cl) and len(re.findall(r"\w+", "".join(cl[a:z]))) < 5:
        z += 1
    kept = "".join(cl[a:z])
    got = lambda x: len(set(re.findall(r"\w{3,}", fold(x))) & set(w))
    if got(kept) < .8 * got(text):                                  # runātājs citē arī pārējo, tikai citiem vārdiem
        return text, False, False
    return kept, a > 0, z < len(cl)


def wrap(text):
    lines = [""]
    for w in text.split(" "):
        t = (lines[-1] + " " + w).strip()
        if lines[-1] and (width(t) > RIGHT or len(t) > CHARS):
            lines.append(w)
        else:
            lines[-1] = t
    return lines


SHOW = {"Zaharijas": "Caharijas", "Psalms": "Psalmi", "Amosa": "Āmosa", "Obadjas": "Obadijas", "Cefanjas": "Cefanijas"}   # kā bibele.lv


def show_ref(r):
    w = r.split(" ")
    i = 1 if w[0].endswith(".") and len(w) > 1 else 0
    w[i] = SHOW.get(w[i], w[i])
    return " ".join(w)


def stems(x):
    return {w[:5] for w in re.findall(r"\w{3,}", fold(x))}


def short(text, said, fits):
    """Garam pantam paliek tikai tā daļa (frāzes pēc kārtas), kas visvairāk atbilst teiktajam un ietilpst titrā.
    -> (teksts, vai nogriezts sākums)."""
    cl = [c for c in re.findall(r"[^,;:.?!]+(?:[,;:.?!]+[”\"]?|$)\s*", text) if c.strip()]
    q = stems(said)
    sc = [len(stems(c) & q) for c in cl]
    best = None
    for a in range(len(cl)):
        for z in range(a + 1, len(cl) + 1):
            t = "".join(cl[a:z]).strip()
            if not fits(t):
                break
            if len(t.split()) < 5 and not (a == 0 and z == len(cl)):        # pārāk īss gabals nav saprotams
                continue
            key = (sum(sc[a:z]), -(z - a), -a)
            if best is None or key > best[0]:
                best = (key, a, t)
    if best is None:
        return text, False
    if best[0][0] == 0:                                            # nekas nesakrīt: panta sākums
        a = 0
        t = next(("".join(cl[:z]).strip() for z in range(len(cl), 0, -1) if fits("".join(cl[:z]).strip())), cl[0].strip())
        return t, False
    t = best[2]
    if best[1] > 0:
        t = re.sub(r"^(ka|jo|ko)\s+", "", t, flags=re.I)              # "(..) Ka jūsu miesa" -> "(..) Jūsu miesa"
    return t, best[1] > 0


def fixed(h):
    """Teksts, ko programma nedrīkst pati saīsināt: labots ar roku, nolasīts no VEGAS vai lietotājs tā izvēlējies."""
    return bool(h.get("own") or h.get("pilns"))


def _finish(t, cut):
    """Titra teksts kā pabeigts teikums: pēdiņas, beigu pieturzīme, (..) nogrieztam sākumam."""
    while t.count("”") > t.count("“"):                              # runa sākās iepriekšējā pantā: aizverošā pēdiņa lieka
        i = len(t) - 1 if t.endswith("”") else t.index("”")
        t = t[:i] + t[i + 1:]
    t = t.rstrip(",;:–- ")
    t = re.sub(r"\s*[,;:–-]+”$", ".”", t)                          # "pēcnācēju,”" -> "pēcnācēju.”"
    if t.startswith("“") and t.count("“") == 1 and t.count("”") == 1 and t.endswith("”"):
        t = t[1:-1].rstrip(",;:–- ")                                # tikai runātie vārdi: bez pēdiņām (kā Daniela titros)
    if t[-1:] == "”" and t[-2:-1] not in ".?!…,;:":
        t = t[:-1] + ".”"
    elif t[-1:] not in ".?!”…)":
        t += "."
    t += "”" * (t.count("“") > t.count("”"))                       # runa turpinās nākamajā pantā: aizver pēdiņas
    if cut and not t.startswith("(..)"):
        k = 1 if t[:1] == "“" else 0
        t = "(..) " + t[:k] + t[k:k + 1].upper() + t[k + 1:]
    return t


def _pauses(bits, words):
    """Katrai robežai aiz gabala i: cik ilgi runātājs tur klusē vai runā ko citu (sek.) un kad sāk nākamo gabalu.
    words: [(vārds, sākums, beigas)] rakstuvietas laikā. -> ([pauze], [nākamā gabala sākuma laiks vai None])"""
    n = len(bits)
    if not words or n < 2:
        return [0.0] * n, [None] * n
    st = lambda x: fold(x)[:5]
    tok, own = [], []
    for i, b in enumerate(bits):
        for w in re.findall(r"\w+", b):
            tok.append(st(w))
            own.append(i)
    W = [st(re.sub(r"\W", "", w[0])) for w in words]
    m = {}
    for blk in SequenceMatcher(None, tok, W, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            m[blk.a + k] = blk.b + k
    last, first = {}, {}                                            # gabals -> pēdējais / pirmais sadzirdētais vārds
    for t, w in sorted(m.items()):
        first.setdefault(own[t], w)
        last[own[t]] = w
    P, T = [0.0] * n, [None] * n
    for i in range(n - 1):
        a = next((last[k] for k in range(i, -1, -1) if k in last), None)
        z = next((first[k] for k in range(i + 1, n) if k in first), None)
        if a is not None and z is not None and z > a:
            P[i] = max(0.0, words[z][1] - words[a][2])
        if i + 1 in first:
            T[i] = words[first[i + 1]][1]
    return P, T


def split(t, fits, words=None, ends=()):
    """Garu tekstu sadala titros tā, lai nekas nepazūd: vispirms tur, kur runātājs ietur pauzi vai iestarpina savus vārdus,
    panta vai teikuma beigās; ja tāda vietas nav - aiz komata. -> [(teksts, sākuma laiks vai None)]"""
    bits = []
    for b in re.findall(r"\S.*?(?:[.?!;]+[”\"]?(?=\s|$)|$)", t):
        if fits(b):
            bits.append(b)
            continue
        for c in re.findall(r"\S.*?(?:[,:–](?=\s|$)|$)", b):       # teikums par garu: pa frāzēm
            if fits(c):
                bits.append(c)
                continue
            cur = ""                                               # frāze bez pieturzīmēm par garu: pa vārdiem
            for w in c.split():
                if cur and not fits(cur + " " + w):
                    bits.append(cur)
                    cur = w
                else:
                    cur = (cur + " " + w).strip()
            bits.append(cur)
    n = len(bits)
    P, T = _pauses(bits, words)
    tails = {" ".join(re.findall(r"\w+", fold(e))[-2:]) for e in ends}
    gain = []
    for i, b in enumerate(bits):
        g = min(P[i], 4.0) * 2
        g += 2.0 if re.search(r"[.?!][”\"]?$", b) else 1.0 if b.endswith(";") else .3 if re.search(r"[,:–]$", b) else 0
        g += 1.5 if " ".join(re.findall(r"\w+", fold(b))[-2:]) in tails else 0      # panta beigas
        gain.append(g)
    INF = (10 ** 9, 0.0)
    best, prev = [INF] * (n + 1), [0] * (n + 1)
    best[0] = (0, 0.0)
    for z in range(1, n + 1):                                      # mazāk titru; starp vienādiem - labākās robežas
        for a in range(z - 1, -1, -1):
            if not fits(" ".join(bits[a:z])):
                break
            c = (best[a][0] + 1, best[a][1] - (gain[a - 1] if a else 0))
            if c < best[z]:
                best[z], prev[z] = c, a
    cuts, z = [], n
    while z > 0:
        cuts.append((prev[z], z))
        z = prev[z]
    return [(" ".join(bits[a:z]), T[a - 1] if a else None) for a, z in reversed(cuts)]


def pages(h, said, words=None, times=False):
    """Viena rakstvieta -> saraksts ar titriem (katrā 1-4 rindas, beigās /Grāmata n:p/). Teksts nekad netiek izmests:
    garš teksts tiek sadalīts vairākos titros. times=True: -> ([titri], [katra titra sākuma laiks vai None])."""
    ref = f"/{show_ref(h['ref'])}/"
    tail = "\N{NO-BREAK SPACE}"
    glue = lambda s: [x.replace(tail, " ") for x in wrap(s + " " + ref.replace(" ", tail))]
    out = lambda P, T: (P, T) if times else P
    src = old_text(h)
    if not src.strip():
        return out([[ref]], [None])
    fix = fixed(h)                                                  # teksts labots ar roku: rāda tieši tā
    chunks = [quotes(x) for x in src.split(BREAK) if x.strip()] if fix else [quotes(src)]
    t, cut, end = chunks[0], False, False
    if not fix:
        if said and h["type"] == "citāts":
            t, cut, end = part(t, said)
            if 2 < len(glue(t)) <= 3:                                 # kā Daniela titros: tikai teiktā daļa, 1-2 rindas
                t2, c2 = short(t, said, lambda x: len(glue("(..) " + x)) <= 2)
                if t2 != t:
                    t, cut, end = t2, cut or c2, True
        if h["type"] != "citāts" and len(glue("(..) " + t)) > 2:      # atstāstījums: kā draudzes titros, tikai teiktā daļa, 1-2 rindas
            t, c2 = short(t, said or "", lambda x: len(glue("(..) " + x)) <= 2)
            cut, end = cut or c2, True
        t = clean(t) if cut or end else t
        chunks = [t]
    ends = []
    k = h.get("key") or ()
    if len(k) == 4 and all(k) and k[3] > k[2]:                      # vairāki panti: katra panta beigas ir laba robeža
        global _bible
        _bible = _bible or Bible()
        ends = [x for x in (_bible.text(k[0], k[1], v) for v in range(k[2], k[3])) if x]
    P, T = [], []
    for ci, c in enumerate(chunks):
        c = _finish(c, (cut or c[:1].islower()) if ci == 0 else c[:1].islower())
        if len(glue(c)) <= MAXL:
            parts = [(c, None)]
        else:
            parts = split(c, lambda x: len(glue("(..) " + x)) <= MAXL, words, ends)
        for i, (s, at) in enumerate(parts):
            if len(parts) > 1:
                s = _finish(s, i > 0 and s[:1].islower())
            P.append(plain(glue(s)))
            T.append(at)
    return out(P, T)


def around(words, a, z):
    """Vārdi [(vārds, sākums, beigas)] laikā a..z (words sakārtoti pēc laika)."""
    if not words:
        return []
    import bisect
    i = bisect.bisect_left(words, a - .6, key=lambda w: w[1])
    j = bisect.bisect_right(words, z + .6, key=lambda w: w[1])
    return words[i:j]


def layout(H, named=False, words=None):
    """Atzīmētās rakstvietas (bez pārklāšanās) -> titri ar laikiem un marķieri. Neviens titrs netiek izmests:
    ja runātājs vietu pasaka ātri, titri paliek īsāki (bet ne īsāki par MIN), un beigas pavirzās līdz nākamajai rakstuvietai."""
    P, marks = [], []
    MIN = 1.5
    for i, h in enumerate(H):
        nxt = H[i + 1]["start"] if i + 1 < len(H) else 1e9
        pg, at = pages(h, h["said"], around(words, h["start"], h["end"]), times=True)
        n = len(pg)
        end = min(nxt - .2, max(h["end"] + 1, h["start"] + 4 * n), h["start"] + 10 * n)   # titrs ~ tik ilgi, cik runā
        end = max(end, h["start"] + 1, min(nxt - .2, h["start"] + MIN * n))
        t = [h["start"]] + [None] * (n - 1)
        for j in range(1, n):                                       # titrs mainās tad, kad runātājs sāk nākamo gabalu
            x = at[j]
            if x is not None and t[j - 1] is not None and t[j - 1] + MIN <= x <= end - MIN * (n - j):
                t[j] = x
        for j in range(1, n):                                       # kur laiks nav zināms: vienmērīgi starp zināmajiem
            if t[j] is None:
                k = next((q for q in range(j + 1, n) if t[q] is not None), None)
                hi = t[k] if k is not None else end
                t[j] = t[j - 1] + (hi - t[j - 1]) / ((k if k is not None else n) - j + 1)
        for j, x in enumerate(pg):
            P.append((t[j], t[j + 1] if j + 1 < n else end, x))
        marks += [(h["start"], f"rv {h['ref']}" if named else "rv"), (end, "/")]                  # kā draudzes projektos: sākums un beigas
    return P, marks


# ---- nolasīšana no VEGAS projekta (marķieri un titri atpakaļ programmā) ----
_RTF = re.compile(r"\\'([0-9a-fA-F]{2})|\\u(-?\d+)\??|\\([\\{}])|\\par\b ?|\\[a-zA-Z]+-?\d* ?|[{}]")


def title_lines(m):
    """Teksta titra (Legacy Text) rindas."""
    try:
        g, b, n = blob_at(m)
        blob = m[b:b + n]
        k = blob.find(b"{\\rtf")
        if k < 0:
            return []
        t = blob[k:].split(b"\0")[0].decode("latin1")
    except (ValueError, struct.error):
        return []
    for kw in ("{\\fonttbl", "{\\colortbl", "{\\*"):           # izmet galvas grupas (ar ligzdotām iekavām)
        while (a := t.find(kw)) >= 0:
            k, z = 0, a
            for z in range(a, len(t)):
                k += (t[z] == "{" and t[z - 1:z] != "\\") - (t[z] == "}" and t[z - 1:z] != "\\")
                if k == 0:
                    break
            t = t[:a] + t[z + 1:]

    def rep(x):
        if x[1]:
            c = bytes([int(x[1], 16)])
            try:
                return c.decode("cp1257")
            except UnicodeDecodeError:                             # daļa teksta var būt rakstīta ar 1252 kodējumu
                return c.decode("cp1252", "replace")
        if x[2]:
            return chr(int(x[2]) % 65536)
        if x[3]:
            return x[3]
        return "\n" if x[0].startswith("\\par") else ""
    return [re.sub(r"\s+", " ", s).strip() for s in _RTF.sub(rep, t).split("\n") if s.strip()]


def read_project(d):
    """VEGAS projekta baiti -> dict(tree, marks=[(sek, garums, teksts)], titles=[(sākums, garums, [rindas])]) projekta laikā."""
    tree = parse(d, 0, len(d))
    K = find(tree, MARKS)
    marks = []
    for x in (K[2] if K else []):
        if len(x[2]) >= 40:
            pos, n = struct.unpack_from("<qq", x[2], 8)
            marks.append((pos / 1e7, n / 1e7, x[2][40:].decode("utf-16le", "ignore").split("\0")[0]))
    M = {struct.unpack_from("<I", m[2], 60)[0]: m[2] for m in find(tree, MEDIAS)[2] if m[0][:4].hex() == MEDIA and GEN in m[2]}
    titles = []
    for _, _, e in _events(tree):
        if len(e[2]) > 1 and e[2][1][1] is None:
            m = M.get(struct.unpack_from("<I", e[2][1][2], 36)[0])
            if m:
                s, n = struct.unpack_from("<qq", e[2][0][2], 16)
                L = title_lines(m)
                if L:
                    titles.append((s / 1e7, n / 1e7, L))
    return dict(tree=tree, marks=sorted(marks), titles=sorted(titles))
