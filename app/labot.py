"""Transkripta sakopšana bez valodas modeļa: stostīšanās, atstarpes, lielie burti, zināmie pārklausījumi (labojumi.txt)."""
import re
from pathlib import Path

RULES = Path(__file__).parent / "labojumi.txt"
END = ".?!…"


def rules():
    """Programmas labojumi (app\\labojumi.txt) un lietotāja paša labojumi (Dokumenti\\Rakstu vietu meistars\\labojumi.txt)."""
    out, text = [], RULES.read_text(encoding="utf-8-sig")
    try:
        import iestatijumi
        text += "\n" + iestatijumi.user_rules().read_text(encoding="utf-8-sig")
    except OSError:
        pass
    for ln in text.splitlines():
        ln = ln.split("#")[0].strip()
        if "=" in ln:
            a, b = (x.strip() for x in ln.split("=", 1))
            if a:
                out.append((a.split(), b.split()))
    return sorted(out, key=lambda r: -len(r[0]))


def _core(w):
    return re.match(r"^(\W*)(.*?)(\W*)$", w, re.S).groups()


def _case(new, old):
    return new[:1].upper() + new[1:] if old[:1].isupper() else new


def clean(ws, R):
    """ws: [(vārds, sāk., beig., drošība)] -> tas pats, sakopts."""
    W, i = [], 0
    while i < len(ws):
        for a, b in R:
            part = ws[i:i + len(a)]
            c = [_core(w[0]) for w in part]
            if len(part) < len(a) or not b or any(k[1].lower() != x.lower() for k, x in zip(c, a)) or any(k[2] for k in c[:-1]):
                continue
            t0, t1, n = part[0][1], part[-1][2], len(b)
            for j, x in enumerate(b):
                pre, post = c[0][0] if j == 0 else "", c[-1][2] if j == n - 1 else ""
                W.append((pre + (_case(x, c[0][1]) if j == 0 else x) + post, t0 + (t1 - t0) * j / n, t0 + (t1 - t0) * (j + 1) / n, part[0][3]))
            i += len(a)
            break
        else:
            W.append(tuple(ws[i]))
            i += 1
    out = []
    for w in W:
        t = w[0]
        if out:
            p = out[-1]
            if re.match(r"^,\d", t) and p[0][-1:].isdigit() or re.match(r"^-\w", t):   # "1 ,6" -> "1,6"; "He -he" -> "He-he"
                out[-1] = (p[0] + t, p[1], w[2], min(p[3], w[3]))
                continue
            a, b = _core(p[0]), _core(t)
            if a[1].isalpha() and len(a[1]) <= 4 and a[1].lower() == b[1].lower() and a[2] in ("", ",", "...") and a[1].lower() not in ("nē", "jā", "ļoti"):
                out[-1] = (_case(t, p[0]), p[1], w[2], w[3])                          # "Uz, uz, uz" -> "uz"
                continue
        out.append((t, *w[1:]))
    return out


def tidy(segs):
    """Sakopj visus segmentus; teikuma sākumā lielais burts."""
    R, start, out = rules(), True, []
    for s in segs:
        ws = []
        for w in clean(s["words"], R):
            pre, c, post = _core(w[0])
            if start and c:
                w = (pre + c[:1].upper() + c[1:] + post, *w[1:])
            if c:
                start = w[0][-1:] in END and not w[0].endswith("...") and not c.isdigit()
            ws.append(w)
        if ws:
            out.append(dict(s, words=ws))
    return out


def replace_line(words, i0, i1, text):
    """Lietotāja izlabota rinda: paliek vecie laiki, jaunie vārdi sadalās starp tiem."""
    import difflib
    old, new, out = words[i0:i1], text.split(), []
    for op, a0, a1, b0, b1 in difflib.SequenceMatcher(None, [w[0] for w in old], new, autojunk=False).get_opcodes():
        if op == "equal":
            out += old[a0:a1]
        elif b1 > b0:
            t0 = old[a0][1] if a0 < len(old) else old[-1][2]
            t1 = old[a1 - 1][2] if a1 > a0 else t0
            n = b1 - b0
            out += [(new[b0 + j], t0 + (t1 - t0) * j / n, t0 + (t1 - t0) * (j + 1) / n, 1.0) for j in range(n)]
    return words[:i0] + out + words[i1:]
