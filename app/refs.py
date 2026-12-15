"""Runā nosauktu rakstvietu atpazīšana (latviešu valoda, visi locījumi, vārdi un cipari)."""
import re
from rapidfuzz import fuzz
from bible import fold

END = r"(?:ais|ajai|ajam|ajas|ajos|ajiem|aja|iem|am|as|ai|os|ie|us|is|a|u|o|i|s|es|e)?"
ONE = [("vien", 1, 0), ("pirm", 1, 1), ("div", 2, 0), ("otr", 2, 1), ("tri|trij|trej", 3, 0), ("tres", 3, 1),
       ("cetr", 4, 0), ("ceturt", 4, 1), ("piec", 5, 0), ("piekt", 5, 1), ("ses", 6, 0), ("sest", 6, 1),
       ("septin", 7, 0), ("septit", 7, 1), ("aston", 8, 0), ("astot", 8, 1), ("devin", 9, 0), ("devit", 9, 1)]
TEENS = {"vien": 11, "div": 12, "tris": 13, "cetr": 14, "piec": 15, "ses": 16, "septin": 17, "aston": 18, "devin": 19}
TENS = {"div": 20, "tris": 30, "cetr": 40, "piec": 50, "ses": 60, "septin": 70, "aston": 80, "devin": 90}
PAT = [(re.compile(rf"(?:{s}){END}$"), v, o) for s, v, o in ONE]
TEEN = re.compile(rf"(vien|div|tris|cetr|piec|ses|septin|aston|devin)padsmit({END})$")
TEN = re.compile(rf"(div|tris|cetr|piec|ses|septin|aston|devin)?desmit({END})$")
HUND = re.compile(rf"simt{END}$")


def numword(w):
    """-> (vērtība, rangs, kārtas?) vai None. Rangs: 3 simti, 2 desmiti, 1 vieni, 0 pilns."""
    if m := TEEN.match(w):
        return TEENS[m[1]], 0, bool(m[2])
    if m := TEN.match(w):
        return (TENS[m[1]], 2, bool(m[2])) if m[1] else (10, 0, bool(m[2]))
    if HUND.match(w):
        return 100, 3, w not in ("simt", "simts", "simti", "simtu")
    for p, v, o in PAT:
        if p.match(w):
            return v, 1, bool(o)
    return None


# (salocīta vārda šablons, grāmatas nr. (sērijai - pirmās), cik grāmatu sērijā)
BOOKS = [(r"mozus", 1, 5), (r"jozua[smi]?", 6, 1), (r"sog[ui]\w{0,3}", 7, 1), (r"rut(es|e|i)", 8, 1),
         (r"samuel[ai]\w{0,2}", 9, 2), (r"kenin[ui]\w{0,2}", 11, 2), (r"laik[ui]|laikos", 13, 2), (r"hronik\w*", 13, 2),
         (r"ezras?", 15, 1), (r"nehemijas?", 16, 1), (r"ester(es?|i)", 17, 1), (r"ijab[as]\w{0,2}", 18, 1),
         (r"psalm\w*", 19, 1), (r"pamacib\w+|sakamvard\w+", 20, 1), (r"macitaj(s|a)", 21, 1),
         (r"augst\w+_dziesm\w+|dziesmu_dziesm\w+", 22, 1), (r"jesajas?|isajas?|jesaj[au]", 23, 1), (r"jeremij(as?|a|s|u|am)?", 24, 1),
         (r"raud[ui]\w*_dziesm\w+", 25, 1), (r"e[cz]e[hk]i[ej]?l[as]\w{0,2}", 26, 1), (r"daniel[as]\w{0,2}", 27, 1),
         (r"hozejas?", 28, 1), (r"joel[as]\w{0,2}", 29, 1), (r"amos[as]\w{0,2}", 30, 1), (r"obadjas?", 31, 1),
         (r"jonas?", 32, 1), (r"mihas?", 33, 1), (r"nahum[as]\w{0,2}", 34, 1), (r"habakuk[as]\w{0,2}", 35, 1),
         (r"cefanjas?", 36, 1), (r"hag+aj[as]\w{0,2}", 37, 1), (r"[zcs]a[kh]{1,2}[ae]rij(as?|a|s|u|am)?", 38, 1),
         (r"mal[ea]*hij[as]\w{0,2}", 39, 1), (r"mat+e[ij][ats]?\w{0,2}", 40, 1), (r"mark[as]\w{0,2}", 41, 1),
         (r"luk+as?", 42, 1), (r"jan[aiu]\w{0,2}", 43, 1), (r"apustul\w*_darb\w+|apustuldarb\w+", 44, 1),
         (r"romies[iu]\w*", 45, 1), (r"korint\w*s[iu]\w*", 46, 2), (r"gala[ct]i?\w*s[iu]\w*", 48, 1),
         (r"efez\w*s[iu]\w*", 49, 1), (r"filip\w*s[iu]\w*", 50, 1), (r"kolos\w*s[iu]\w*", 51, 1),
         (r"te[sz]+aloni\w*s[iu]\w*", 52, 2), (r"timot+ej\w*", 54, 2), (r"tit(am|us|a)", 56, 1),
         (r"filemon\w*", 57, 1), (r"ebrej\w*", 58, 1), (r"jekab[as]\w{0,2}", 59, 1), (r"peter[as]\w{0,2}", 60, 2),
         (r"juda[sm]?", 65, 1), (r"atklasm\w+", 66, 1)]
BOOKS = [(re.compile(f"(?:{p})$"), b, n) for p, b, n in BOOKS]
# kļūdaini saklausīti nosaukumi: salīdzina ar šīm formām, ja blakus ir nodaļa, pants vai grāmata
FORMS = {"jozuas": (6, 1), "mozus": (1, 5), "mozes": (1, 5), "sogu": (7, 1), "rutes": (8, 1), "laiku": (13, 2), "ezras": (15, 1), "pamacibas": (20, 1), "joela": (29, 1), "amosa": (30, 1), "jonas": (32, 1), "mihas": (33, 1), "nahuma": (34, 1), "marka": (41, 1), "petera": (60, 2), "judas": (65, 1), "titam": (56, 1), "samuela": (9, 2), "keninu": (11, 2), "nehemijas": (16, 1), "esteres": (17, 1), "ijaba": (18, 1),
         "psalms": (19, 1), "psalma": (19, 1), "psalmu": (19, 1), "psalmos": (19, 1), "psalma": (19, 1), "jesajas": (23, 1),
         "jeremijas": (24, 1), "ecehiela": (26, 1), "daniela": (27, 1), "hozejas": (28, 1), "obadjas": (31, 1),
         "habakuka": (35, 1), "cefanjas": (36, 1), "hagaja": (37, 1), "zaharijas": (38, 1), "maleahija": (39, 1),
         "mateja": (40, 1), "lukas": (42, 1), "romiesiem": (45, 1), "korintiesiem": (46, 2), "galatiesiem": (48, 1),
         "efeziesiem": (49, 1), "filipiesiem": (50, 1), "kolosiesiem": (51, 1), "tesalonikiesiem": (52, 2),
         "timotejam": (54, 2), "filemonam": (57, 1), "ebrejiem": (58, 1), "jekaba": (59, 1), "atklasmes": (66, 1)}
GENRE = re.compile(r"(evangelij|gramat|vestul|pravies|apustul|svet|raksti|parak)\w*$")
MID = re.compile(r"(pavil[as]|salaman[as]|jan[ai]|peter[as]|pie|jeremijas)$")
ANCHOR = re.compile(r"(gramat|vestul|evangelij)\w*$")
NOTBOOK = re.compile(r"(nodal|pant|gramat|vestul|evangel|pravie|apustul|lasam|lasis|saka|teikt|rakst|pirm|otr|sak|prieks|musu|visu|jaun)\w*$")
LETTER = re.compile(r"vestul\w*$")
CH = re.compile(r"(nodal\w*|noda[rl]\w{1,2}|nodel\w{1,2})$")
VS = re.compile(r"(pant\w*|pam(t|st)?s|pans)$")
FILL = re.compile(r"(no|un|ka|ir|kur|kura|kuras|mes|lasam|lasit|lasisim|izlasisim|izlasisu|sakot|iesakot|ar|ari|teikts|"
                  r"rakstits|saka|sis|taja|tad|tur|tas|ta|jau|teksts)$")
SINGLE = {31, 57, 63, 64, 65}


def tokenize(ws):
    return [(m[0], i) for i, (w, *_) in enumerate(ws) for m in re.finditer(r"\d+|[a-z]+|[:\-–—.,;?!]", fold(w))]


ORDS = ["pirmais", "otrais", "tresais", "ceturtais", "piektais", "sestais", "septitais", "astotais", "devitais"]
# kļūdaini saklausītas kārtas skaitļa formas pirms "nodaļa" / "pants" (arī 10-19 un sieviešu dzimte: "piecpadsmitās nodaļas")
_ST = ["pirm", "otr", "tres", "ceturt", "piekt", "sest", "septit", "astot", "devit", "desmit", "vienpadsmit", "divpadsmit", "trispadsmit",
       "cetrpadsmit", "piecpadsmit", "sespadsmit", "septinpadsmit", "astonpadsmit", "devinpadsmit"]
ORDF = [(st + e, k) for k, st in enumerate(_ST, 1) for e in ("ais", "as", "aja", "o")]


def numbers(tok):
    """Apvieno skaitļa vārdus; -> [(tips, vērtība, kārtas?, vārds_no, vārds_līdz)]"""
    out, i = [], 0
    while i < len(tok):
        t, wi = tok[i]
        if t.isdigit():
            o = i + 1 < len(tok) and tok[i + 1][0] == "." and tok[i + 1][1] == wi
            if o and i + 2 < len(tok) and tok[i + 2][0].isdigit() and tok[i + 2][1] == wi:
                o = False                                   # "3.16" = nodaļa.pants
            out.append(("n", int(t), o, wi, wi))
            i += 2 if o else 1
            continue
        n = numword(t)
        if not n and i + 1 < len(tok):
            nx = tok[i + 1][0] if tok[i + 1][0] not in ",." or i + 2 >= len(tok) else tok[i + 2][0]
            if CH.match(nx) or VS.match(nx):
                m = re.match(r"(div|tris|cetr|piec|ses|septin|aston|devin)desmit(.+)$", t)
                base = TENS[m[1]] if m else 0
                best = max((fuzz.ratio(m[2] if m else t, f), k) for f, k in ORDF if not m or k < 10)
                if len(t) >= 5 and best[0] >= (70 if m or best[1] >= 10 else 80):
                    n = base + best[1], 1, True
        if n:
            v, rank, o = n
            j, last = i + 1, wi
            if rank == 1 and not o and j < len(tok) and HUND.match(tok[j][0]):
                v, rank, o, last = v * 100, 3, tok[j][0] not in ("simt", "simts", "simti", "simtu"), tok[j][1]
                j += 1
            while j < len(tok) and not o and rank in (2, 3):
                m = numword(tok[j][0])
                if not m or (m[1] == 0 and rank != 3) or m[1] >= rank:
                    break
                v, last, o, rank = v + m[0], tok[j][1], m[2], m[1]
                j += 1
            out.append(("n", v, o, wi, last))
            i = j
            continue
        out.append(("-" if t in "-–—" else t, None, None, wi, wi) if t in ":.,;-–—?!" else ("w", t, None, wi, wi))
        i += 1
    return out


def isch(x, q):
    return x[q][0] == "w" and bool(CH.match(x[q][1]))


def book_at(x, i):
    if i >= len(x) or x[i][0] != "w":
        return None
    w = x[i][1]
    cand = [(w, 1)]
    if i + 1 < len(x) and x[i + 1][0] == "w":
        cand.insert(0, (f"{w}_{x[i + 1][1]}", 2))
    for s, ln in cand:
        for p, b, n in BOOKS:
            if p.match(s):
                return b, n, ln
    if w in ("musu", "muzus", "mozu", "mozes", "mozs") and i and x[i - 1][0] == "n" and x[i - 1][2] and i + 2 < len(x) \
            and x[i + 1][0] == "w" and x[i + 1][1].startswith("gramat") and any(isch(x, q) for q in range(i + 2, min(len(x), i + 6))):
        return 1, 5, 1
    if w in ("celms", "celma", "salms", "salma") and i and x[i - 1][0] == "n" and x[i - 1][2] and \
            any(x[q][0] == "w" and VS.match(x[q][1]) for q in range(i + 1, min(len(x), i + 5))):
        return 19, 1, 1
    # neprecīzi saklausīts nosaukums (arī pārrauts divos vārdos)
    rng = range(max(0, i - 3), min(len(x), i + 7))
    near = [x[q][1] for q in rng if x[q][0] == "w" and q != i]
    nums = any(x[q][0] == "n" for q in range(i + 1, min(len(x), i + 5))) or (i and x[i - 1][0] == "n")
    if nums and not NOTBOOK.match(w) and not VS.match(w) and not CH.match(w) and any(CH.match(q) or VS.match(q) for q in near):
        anch = any(q < len(x) and x[q][0] == "w" and ANCHOR.match(x[q][1]) for q in (i - 1, i + 1))
        chap = any(isch(x, q) for q in range(i + 1, min(len(x), i + 8)))
        opts = [(w, 1)]
        if i + 1 < len(x) and x[i + 1][0] == "w" and not NOTBOOK.match(x[i + 1][1]):
            opts.append((w + x[i + 1][1], 2))
        best = max(((fuzz.ratio(o, f), f, ln) for o, ln in opts for f in FORMS if len(o) >= 4), default=(0,))
        if best[0] >= (62 if anch and chap else 76):
            return (*FORMS[best[1]], best[2])
    return None


def find_refs(ws, bible, ctx_sec=600):
    """ws: [(vārds, sākums, beigas)] -> [{book, ch, v, v2, i0, i1, kind}]; kind: tieša | pēc konteksta | neskaidra"""
    x = numbers(tokenize(ws))
    out, ctx, i, nonum = [], None, 0, [False]
    isw = lambda j, p: 0 <= j < len(x) and x[j][0] == "w" and bool(p.match(x[j][1]))
    isn = lambda j: 0 <= j < len(x) and x[j][0] == "n"
    now = lambda j: ws[x[j][3]][1]

    def add(b, c, vs, a, z, kind):
        ok = [(v, v2) for v, v2 in (vs or [(None, None)])
              if bible.valid(b, c, v) and (v2 is None or (v2 >= v and bible.valid(b, c, v2)))]
        for v, v2 in ok:
            out.append(dict(book=b, ch=c, v=v, v2=v2, i0=x[a][3], i1=x[z][4], kind=kind, nonum=nonum[0]))
        return bool(ok)

    def skip(j, lim=4):
        k = 0
        while j < len(x):
            if x[j][0] in (",", ".", ";", ":"):
                j += 1
            elif k < lim and (isw(j, FILL) or isw(j, GENRE)):
                j, k = j + 1, k + 1
            else:
                break
        return j

    def verses(j):
        """'16', '16-18', '16. un 17.', 'no 4. līdz 7. pantam' -> (saraksts, pēdējais žetons, vai bija 'pants')"""
        vs, end, lab, rng, pend = [], j - 1, False, False, False
        while j < len(x):
            t = x[j]
            if t[0] == "n":
                if isw(j + 1, CH) or (vs and not rng and not pend) or book_at(x, j + 1):
                    break
                if rng and vs:
                    vs[-1] = (vs[-1][0], t[1])
                else:
                    vs.append((t[1], None))
                end, rng, pend = j, False, False
            elif isw(j, VS) and (vs or isn(j + 1)):
                # "16. pants un 3. ..." - pēc otrā vārda 'pants' turpinām tikai ar 'un' / 'līdz'
                lab, end = True, (j if vs else end)
            elif t[0] == "-" or (t[0] == "w" and t[1] == "lidz"):
                if not vs:
                    break
                rng = True
            elif t[0] == "w" and t[1] == "un":
                if not vs:
                    break
                pend = True
            elif t[0] == "w" and t[1] in ("no", "sakot", "iesakot") and not vs:
                pass
            elif t[0] == "," and vs and x[end][0] == "n" and x[end][2] and isn(j + 1) and x[j + 1][2]:
                pend = True
            elif t[0] in (",", ".") and (not vs or isw(j + 1, VS)):
                pass
            else:
                break
            j += 1
        return vs, end, lab

    while i < len(x):
        nonum[0] = False
        lastref = out[-1]["i1"] if out else -1
        bk = book_at(x, i)
        if bk:
            b, n, ln = bk
            first, serial = (62, 3) if b == 43 else (b, n)
            j, start = i + ln, i
            if b in (43, 24) and (nb := book_at(x, j)) and nb[0] in (66, 25):
                i = j                                       # "Jāņa atklāsmes", "Jeremijas raudu dziesmas"
                continue
            k, gap = i - 1, 0
            while gap < 4 and (isw(k, GENRE) or isw(k, MID) or (k > 0 and x[k][0] in (",", "-") and isw(k - 1, LETTER))):
                k, gap = k - 1, gap + (x[k][0] == "w")
            # skaitlis, kas beidz iepriekšējo rakstvietu ("Mateja 5:3, Marka..."), nav kārtas numurs
            used = out and isn(k) and x[k][3] <= out[-1]["i1"] and x[k][3] >= out[-1]["i0"]
            num = x[k][1] if isn(k) and not used else None
            letters = any(isw(q, LETTER) for q in range(max(0, k), min(len(x), j + 3)))
            post = x[j][1] if isn(j) and x[j][2] and j + 1 < len(x) and x[j + 1][0] == "w" and re.match("vestul|gramat", x[j + 1][1]) else None
            resolved = n == 1
            if (n > 1 or b == 43) and post and 1 <= post <= serial:
                b, j, resolved = first + post - 1, j + 2, True
            elif (n > 1 or (b == 43 and (letters or gap == 0))) and num and 1 <= num <= serial and (x[k][2] or letters):
                b, start, resolved = first + num - 1, k, True
            elif b == 19 and num and gap == 0 and x[k][2] and bible.valid(19, num):
                vs, e, lab = verses(skip(j))                # "divdesmit trešais psalms"
                use = vs and lab
                add(19, num, vs if use else None, k, e if use else i, "tieša")
                ctx = (19, num, now(i))
                i = (e if use else i) + 1
                continue
            chap_before = x[start - 2][1] if isw(start - 1, CH) and isn(start - 2) else None
            j = skip(j)
            if isw(j, CH) and isn(j + 1):
                j += 1                                      # "nodaļa 3"
            if isw(j, VS) and isn(j + 1) and b in SINGLE:
                j += 1
            if isn(j):
                c, e, h = x[j], j, j + 1
                while h < len(x) and x[h][0] in (",", "."):
                    h += 1
                after = isw(h, CH)
                haslab = after or isw(j - 1, CH)
                if isw(h, VS) or (b in SINGLE and isw(j - 1, VS)):
                    if b in SINGLE:
                        vs, e, _ = verses(j)
                        add(b, 1, vs, start, e, "tieša")
                        ctx, i = (b, 1, now(i)), e + 1
                    elif ctx and ctx[0] == b:
                        vs, e, _ = verses(j)
                        add(b, ctx[1], vs, start, e, "pēc konteksta")
                        i = e + 1
                    else:
                        i = j
                    continue
                e = h if after else j
                g = skip(e + 1, 6)
                vs, ve, lab = verses(g) if g < len(x) else ([], e, False)
                digits = ws[c[3]][0].strip("(\"„“”.,;:")[:1].isdigit()
                colon = e + 1 < len(x) and x[e + 1][0] in (":", ".", ",") and x[e + 1][3] == c[4] and isn(e + 2) and x[e + 2][3] == c[4]
                # tālu stāvošs skaitlis bez vārda "pants" nav pants
                if vs and not lab and not colon and (g - e > 2 or (g - e > 1 and x[e + 1][0] == "w")):
                    vs = []
                if vs:
                    e = ve
                if haslab or lab or colon or (b == 19 and digits):
                    kind = "tieša"
                elif vs and not c[2]:
                    kind = "tieša" if b >= 44 or not b in (6, 13, 32) else "neskaidra"
                elif digits or b == 19 or b >= 45:
                    kind = "neskaidra"
                else:
                    kind = None
                # bez norādēm: "Marka divi bērni" nav rakstvieta
                if kind and not (haslab or lab or colon) and b in (11, 13, 41, 42, 43, 59, 65) and not vs and not digits:
                    kind = None
                if kind and not resolved:
                    kind = "neskaidra" if haslab or lab or colon else None
                    nonum[0] = True
                if kind and n > 1 and first in (11, 13) and not resolved:
                    kind = None
                if kind:
                    done = add(b, c[1], vs, start, e, kind)
                    if not done and vs:                     # pants neeksistē: nodaļa ir, bet skaitļi pārprasti
                        done = add(b, c[1], None, start, e, "neskaidra")
                    if done:
                        ctx, i = (b, c[1], now(i)), e + 1
                        continue
            elif chap_before and bible.valid(b, chap_before):
                vs, e, lab = verses(j)
                use = vs and lab
                add(b, chap_before, vs if use else None, start - 2, e if use else i, "tieša")
                ctx, i = (b, chap_before, now(i)), (e if use else i + ln - 1) + 1
                continue
            i += ln
            continue
        if isn(i) and ctx and now(i) - ctx[2] < ctx_sec:    # tikai "N. pants" / "N. nodaļa"
            if isw(i + 1, CH) and any(isw(q, ANCHOR) and x[q][4] > lastref for q in range(max(0, i - 6), i)):
                ctx = None                                  # tikko nosaukta grāmata, kuru nesapratām
            elif isw(i + 1, CH) and x[i][2]:
                if not any(book_at(x, k) for k in range(i + 2, min(i + 5, len(x)))):
                    vs, e, lab = verses(skip(i + 2))
                    use = vs and lab
                    if add(ctx[0], x[i][1], vs if use else None, i, e if use else i + 1, "pēc konteksta"):
                        ctx, i = (ctx[0], x[i][1], now(i)), (e if use else i + 1) + 1
                        continue
            else:
                if any((isw(q, ANCHOR) or isw(q, CH)) and x[q][4] > lastref for q in range(max(0, i - 7), i)):
                    ctx = None
                    i += 1
                    continue
                vs, e, lab = verses(i)
                if vs and lab and (x[i][2] or x[i - 1][0] == "w" and x[i - 1][1] == "pants") and add(ctx[0], ctx[1], vs, i, e, "pēc konteksta"):
                    ctx, i = (ctx[0], ctx[1], now(i)), e + 1
                    continue
        i += 1
    # nodaļa un pants dzirdami, bet grāmata nav saprasta: parādām, lai lietotājs var noklausīties
    for q in range(len(x) - 3):
        if isn(q) and isw(q + 1, CH):
            vs, e, lab = verses(skip(q + 2))
            if vs and lab and not any(r["i0"] <= x[q][4] and r["i1"] >= x[q][3] for r in out):
                out.append(dict(book=None, ch=x[q][1], v=vs[0][0], v2=vs[0][1], i0=max(0, x[q][3] - 4), i1=x[e][4],
                                kind="neskaidra", nonum=False))
    return out
