"""Droša gramatikas pārbaude: vārdnīca atrod kļūdainos vārdus, modelis piedāvā labojumu. Vārdnīcā esošus vārdus nekad nemaina."""
import difflib, re
from collections import Counter
from rapidfuzz.distance import Levenshtein
from bible import fold
from vardnica import Dictionary

A = ("Tu esi rūpīgs latviešu valodas redaktors. Izlabo automātiski atpazīta sprediķa teikumu: galotnes, locījumus, dzimti, skaitli un "
     "pārklausītus vārdus. Vārdu secību, skaitu un stilu nemaini. Pareizu teikumu atkārto nemainītu. Atbildi tikai ar teikumu.\n\nPiemēri:\n"
     "Teikums: Viņš to darija ar saviem rokām.\nAtbilde: Viņš to darīja ar savām rokām.\n"
     "Teikums: Nu, jā, un tad viņš aizgāja uz mājām.\nAtbilde: Nu, jā, un tad viņš aizgāja uz mājām.\n"
     "Teikums: Mēs lūdzam Dievs, lai viņš mūs vadi.\nAtbilde: Mēs lūdzam Dievu, lai viņš mūs vada.")
EXTRA = set("amen āmen amēn vau jēzus kristus dieviņ".split())
ROOTS = ("rakstviet", "fotogrāf", "nofotograf", "podkāst", "podkast", "supermen", "evaņģēl", "kalpošan", "slavēšan", "bišķi")
core = lambda w: re.sub(r"^\W+|\W+$", "", w)


class Grammar:
    def __init__(self, bible):
        self.d = Dictionary()
        self.bible = {w.lower() for t in bible.t.values() for v in t.values() for w in re.findall(r"[^\W\d_]+", v)} | EXTRA

    def ok(self, w):
        c = core(w)
        l = c.lower()
        return not c.isalpha() or len(c) < 3 or l in self.bible or l.startswith(ROOTS) or self.d(c) or any(l.startswith(p) and len(l) > len(p) + 3 and self.d(l[len(p):]) for p in ("ne", "vis", "jā"))

    def unknown(self, segs):
        """Aizdomīgie vārdi. Īpašvārdus un vārdus, kas ierakstā atkārtojas, neaiztiek."""
        n = Counter(core(w[0]).lower() for s in segs for w in s["words"])
        out = set()
        for s in segs:
            prev = ""
            for w in s["words"]:
                c = core(w[0])
                if c and not self.ok(c) and not (c[0].isupper() and prev[-1:] not in (".", "?", "!", "")):
                    if n[c.lower()] < 3:
                        out.add(c)
                prev = w[0]
        return out

    def run(self, segs, llm, progress=lambda x: None, check=lambda: None):
        """Maina segs. Atgriež (izdarītie labojumi, ieteikumi)."""
        bad, fixes, hints, lines = self.unknown(segs), [], [], []
        for k, s in enumerate(segs):
            a = 0
            for i, w in enumerate(s["words"]):
                if w[0][-1:] in ".?!" or i - a >= 30 or i == len(s["words"]) - 1:
                    lines.append((k, a, i + 1))
                    a = i + 1
        prev, fix = "", {}
        for j, (k, a, z) in enumerate(lines):
            check()
            ws = segs[k]["words"][a:z]
            x = [w[0] for w in ws]
            u = [core(w) for w in x if core(w) in bad]
            if u:
                y = llm.ask(A, f"Iepriekšējais teikums (tikai kontekstam): {prev}\nTeikums: {' '.join(x)}\nVārdnīcā nav: {', '.join(u)}", 250).strip()
                y = y.removeprefix("Atbilde:").split()
                for op, a0, a1, b0, b1 in difflib.SequenceMatcher(None, [core(w) for w in x], [core(w) for w in y], autojunk=False).get_opcodes():
                    if op != "replace" or a1 - a0 != b1 - b0:
                        continue
                    for p, q, i in zip(x[a0:a1], y[b0:b1], range(a0, a1)):
                        p, q = core(p), core(q)
                        if p not in bad or not q.isalpha() or not self.ok(q) or p.lower() == q.lower():
                            continue
                        dist, fp, fq = Levenshtein.distance(p.lower(), q.lower()), fold(p), fold(q)
                        if fp[:2] != fq[:2] or fp.startswith("ne") != fq.startswith("ne") or dist > max(2, len(p) // 3):
                            continue
                        new = q[:1].upper() + q[1:] if p[0].isupper() else q.lower()
                        row = dict(t=ws[i][1], no=p, uz=new, teikums=" ".join(x))
                        if Levenshtein.distance(fp, fq) <= 1 and len(p) >= 5:
                            w = segs[k]["words"][a + i]
                            segs[k]["words"][a + i] = (w[0].replace(p, new), *w[1:])
                            fixes.append(row)
                        else:
                            hints.append(row)
            prev = " ".join(x)
            progress((j + 1) / len(lines))
        return fixes, hints


def rate(llm, c, check=lambda: None):
    """Frāzes kandidāta vērtējums 1-10 (cik tā saprotama un spēcīga pati par sevi)."""
    check()
    schema = dict(type="object", properties=dict(v=dict(type="integer", minimum=1, maximum=10)), required=["v"])
    o = llm.ask("Tu izvēlies sprediķa fragmentus īsiem video. Novērtē fragmentu no 1 līdz 10: vai cilvēks, kurš neko citu nav dzirdējis, to saprot, "
                "vai tajā ir viena spēcīga, iedvesmojoša doma, vai tas sākas un beidzas loģiski. Ja fragments ir juceklīgs, aprauts vai runā par "
                "bildēm, tehniku un sadzīvi, dod 1-3. Atbildi ar JSON {\"v\": skaitlis}.", c, 20, schema)
    m = re.search(r"\d+", o)
    return int(m.group()) if m else 5
