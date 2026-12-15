"""Dziļā rakstvietu meklēšana ar vietējo valodas modeli: atstāstījumi, notikumi, mājieni (ne tikai citāti).
Katram ~70 vārdu logam: 1) modelis no atmiņas min atsauces, 2) e5 atrod līdzīgus pantus,
3) modelis no kopējā saraksta izvēlas tos, par kuriem runātājs tiešām runā. Paliek tikai tie,
kuru vārdi tiešām ir fragmentā un kas ir ļoti līdzīgi pantam vai sakrīt ar modeļa atmiņu."""
import json, re
import numpy as np
from rapidfuzz import fuzz
from bible import NAMES, fold, label

EN = ("Genesis|Exodus|Leviticus|Numbers|Deuteronomy|Joshua|Judges|Ruth|1 Samuel|2 Samuel|1 Kings|2 Kings|1 Chronicles|2 Chronicles|Ezra|"
      "Nehemiah|Esther|Job|Psalms|Proverbs|Ecclesiastes|Song of Songs|Isaiah|Jeremiah|Lamentations|Ezekiel|Daniel|Hosea|Joel|Amos|Obadiah|"
      "Jonah|Micah|Nahum|Habakkuk|Zephaniah|Haggai|Zechariah|Malachi|Matthew|Mark|Luke|John|Acts|Romans|1 Corinthians|2 Corinthians|"
      "Galatians|Ephesians|Philippians|Colossians|1 Thessalonians|2 Thessalonians|1 Timothy|2 Timothy|Titus|Philemon|Hebrews|James|1 Peter|"
      "2 Peter|1 John|2 John|3 John|Jude|Revelation").split("|")
_EN = {fold(x).replace(" ", ""): i + 1 for i, x in enumerate(EN)}
_EN |= {"songofsolomon": 22, "psalm": 19, "canticles": 22, "revelations": 66}
_ALL = list(_EN.items()) + [(fold(x).replace(" ", "").replace(".", ""), i + 1) for i, x in enumerate(NAMES)]


def book(name):
    """Grāmatas nosaukums angliski vai latviski, arī saīsināts vai kļūdains ("Neh.", "Ezravs") -> numurs."""
    k = re.sub(r"[\s.]", "", fold(name))
    if k in _EN:
        return _EN[k]
    for n in (5, 4, 3):
        if len(k) >= n:
            hit = {b for x, b in _ALL if x[:n] == k[:n]}
            if len(hit) == 1:
                return hit.pop()

MEM = ("You are an expert Bible scholar who knows the whole Bible by heart. You read fragments of a Latvian sermon transcript made by speech recognition "
       "(it has recognition errors). Find every place where the speaker quotes, paraphrases, retells or clearly alludes to a specific Bible passage: "
       "a verse, an event, a person's action, a historical fact recorded in the Bible, or a teaching of Jesus or the apostles. "
       "For each, give the most precise reference (book chapter:verse, a short verse range if needed) in English book names. "
       "Also give the exact Latvian words from the fragment that refer to it. Ignore general Christian talk that is not tied to a specific passage. "
       "If there is none, return an empty list.")
MEM_S = dict(type="object", properties=dict(refs=dict(type="array", maxItems=6, items=dict(type="object", properties=dict(
    ref=dict(type="string"), words=dict(type="string")), required=["ref", "words"]))), required=["refs"])
PICK = ("Tu esi Bībeles eksperts. Tev dots automātiski atpazīts latviešu sprediķa fragments (ar atpazīšanas kļūdām) un numurēts Bībeles pantu saraksts. "
        "Izvēlies tikai tos pantus, kurus runātājs šajā fragmentā citē, pārfrāzē, atstāsta vai uz kuriem skaidri atsaucas (notikums, cilvēka rīcība, Jēzus vai apustuļu mācība). "
        "Pantu, kas tikai līdzīgs pēc vārdiem, bet runātājs par to nerunā, neizvēlies. Katram izvēlētajam norādi fragmenta vārdus, kas uz to attiecas. Ja neviens neder, atgriez tukšu sarakstu.")
PICK_S = dict(type="object", properties=dict(pick=dict(type="array", maxItems=6, items=dict(type="object", properties=dict(
    n=dict(type="integer"), words=dict(type="string")), required=["n", "words"]))), required=["pick"])
CHECK = ("Tu esi Bībeles eksperts un stingrs vērtētājs. Tev dots automātiski atpazīts latviešu sprediķa fragments (ar atpazīšanas kļūdām) un viens Bībeles pants. "
         "Novērtē, vai runātājs šajā fragmentā tiešām citē, pārfrāzē vai atstāsta TIEŠI ŠO pantu vai notikumu, vai skaidri uz to atsaucas. "
         "Ja tikai līdzīga tēma, kopīgi vārdi vai vispārīga kristīga doma, tas NAV atsauce. Atbildi ar vērtējumu 0-10 (10 = noteikti šis pants).")
CHECK_S = dict(type="object", properties=dict(score=dict(type="integer")), required=["score"])
KEEP, SURE = 3, 4                                                  # vērtējums: no 3 parāda tabulā, no 4 atzīmē
L, STEP = 70, 40
MIN_IN, MIN_SIM = 60, .88


def parse(r):
    m = re.match(r"\s*([1-3]?\.?\s*[^\d:]+?)\s*(\d+)(?::(\d+)(?:\s*[-–]\s*(?:\d+:)?(\d+))?)?", r)
    b = m and book(m[1])
    if not b:
        return None
    v = int(m[3]) if m[3] else None
    return b, int(m[2]), v, int(m[4]) if m[4] else v


def _json(a, k):
    try:
        return json.loads(a)[k]
    except Exception:
        return []


def _span(ws, words):
    """Kur logā ir modeļa norādītie vārdi -> (i0, i1, līdzība)."""
    q = fold(words)
    n = max(1, len(q.split()))
    best = (0, len(ws) - 1, 0)
    for a in range(len(ws)):
        for m in (n - 2, n, n + 2):
            if m < 1 or a + m > len(ws):
                continue
            s = fuzz.ratio(q, fold(" ".join(w[0] for w in ws[a:a + m])))
            if s > best[2]:
                best = (a, a + m - 1, s)
    return best


_rows = {}


def chapter_rows(bible, para, b, c):
    """e5 rindas visiem nodaļas pantiem (abi tulkojumi), pēc galvenā numura."""
    if not _rows:
        for i, (nn, k) in enumerate(para.keys):
            m = bible.to_main(nn, k)
            _rows.setdefault(m[:2], []).append((m, i))
    return _rows.get((b, c), [])


def find(ws, bible, para, llm, progress=lambda x: None, check=lambda: None):
    """ws: [(vārds, sākums, beigas)]. Atgriež [dict(key, i0, i1, words, sim)] - katrs ar indeksiem visā ws."""
    V = bible.t["1965"]
    out, starts = [], list(range(0, max(1, len(ws) - L // 2), STEP)) or [0]
    for j, i in enumerate(starts):
        check()
        progress(.9 * j / len(starts))
        w = ws[i:i + L]
        if len(w) < 8:
            continue
        txt = " ".join(x[0] for x in w)
        mem = [parse(x["ref"]) for x in _json(llm.ask(MEM, f"Fragment ({w[0][1]:.0f}-{w[-1][2]:.0f} s):\n{txt}", 400, MEM_S), "refs")]
        mem = [k for k in mem if k]
        qs = [txt] + [" ".join(x[0] for x in w[a:a + 25]) for a in range(0, len(w), 15)]
        S = para.embed(["query: " + q for q in qs]) @ para.E.T
        cand = {}
        for row in S:
            for p in np.argsort(-row)[:6]:
                nn, k = para.keys[p]
                k = bible.to_main(nn, k)
                if k in V:
                    cand[k] = max(cand.get(k, 0), float(row[p]))
        for k in mem:
            if k[2]:
                for v in range(k[2], min(k[3] or k[2], k[2] + 4) + 1):
                    if (k[0], k[1], v) in V:
                        cand.setdefault((k[0], k[1], v), 0)
            rows = chapter_rows(bible, para, k[0], k[1])                 # modelis zina nodaļu: labākie panti tajā
            if rows:
                sc = (S[:, [i for _, i in rows]]).max(0)
                best = {}
                for (m, _), x in zip(rows, sc):
                    best[m] = max(best.get(m, 0), float(x))
                for m in sorted(best, key=lambda m: -best[m])[:3]:
                    if m in V:
                        cand[m] = max(cand.get(m, 0), best[m] + .05)
        C = sorted(cand, key=lambda k: -cand[k])[:30]
        lst = "\n".join(f"[{n + 1}] {label(*k)}: {V[k]}" for n, k in enumerate(C))
        for p in _json(llm.ask(PICK, f"Fragments ({w[0][1]:.0f}-{w[-1][2]:.0f} s):\n{txt}\n\nPanti:\n{lst}", 300, PICK_S), "pick"):
            if not (1 <= p.get("n", 0) <= len(C)) or not p.get("words", "").strip():
                continue
            k, words = C[p["n"] - 1], p["words"]
            if fuzz.partial_ratio(fold(words), fold(txt)) < MIN_IN:
                continue
            e = para.embed(["query: " + words, "passage: " + V[k]])
            sim = float(e[0] @ e[1])
            if sim < MIN_SIM and not any(m[0] == k[0] and m[1] == k[1] for m in mem):
                continue
            a, b, _ = _span(w, words)
            out.append(dict(key=k, i0=i + a, i1=i + b, words=words, sim=sim))
    # vienādi panti pārklājošos logos -> viens
    out.sort(key=lambda h: (h["key"], h["i0"]))
    res = []
    for h in out:
        r = res[-1] if res else None
        if r and r["key"][:2] == h["key"][:2] and abs(r["key"][2] - h["key"][2]) <= 1 and h["i0"] <= r["i1"] + 15:
            r["i0"], r["i1"], r["sim"] = min(r["i0"], h["i0"]), max(r["i1"], h["i1"]), max(r["sim"], h["sim"])
            continue
        res.append(h)
    out = []
    for j, h in enumerate(res):                                     # otrais modeļa skatiens katrai vietai atsevišķi
        check()
        progress(.9 + .1 * j / max(1, len(res)))
        frag = " ".join(w[0] for w in ws[max(0, h["i0"] - 30):h["i1"] + 30])
        k = h["key"]
        a = llm.ask(CHECK, f"Fragments:\n{frag}\n\nPants ({label(*k)}):\n{V[k]}", 20, CHECK_S)
        try:
            h["score"] = int(json.loads(a)["score"])
        except Exception:
            h["score"] = 0
        if h["score"] >= KEEP:
            out.append(h)
    return sorted(out, key=lambda h: h["i0"])
