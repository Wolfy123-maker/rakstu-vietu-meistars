"""Labākās frāzes intro (3–12 s) un reeliem (18–60 s). Likumi: uzruna, pretstats, spēks balsī, pabeigts teikums, bez liekvārdiem."""
import re
import numpy as np
from bible import fold

PUNCH = r"\b(nekad|vienmer|tikai|nevis|katr\w+|svarigak\w+|iedomajies|dzivib\w*|dzive\w*|dzivi|mil\w{2,}|milestib\w+|ticib\w+|cerib\w+|" \
        r"briv\w+|dievs|diev[au]m?|jezus|kristus|sird\w+|sapn\w+|nakotn\w+|mainit?\w*|maina|izvel\w+|spek\w+|speja\w*|uzvar\w+|bail\w+|" \
        r"piedo\w+|patiesib\w+|veido|pabeigt\w*|nepabeigt\w*|iespejam\w*|neiespejam\w*|rezultat\w+|sakum\w+|cel[su]|nozim\w+)\b"
CONTRAST = r"\b(nevis|bet tu vari|bet nekad|tikai tad|ja tu .{3,60} tu|nevari .{3,60} vari|lidz tu|kamer)\b"
FILL = r"\b(nu|ja|tur|te|kaut kad\w*|kaut kur|kaut ko|kaut kas|ta ka|ka lai saka|butiba|tatad|vispar|laikam|bildit\w*|slaid\w*|ekran\w*|video|man liekas|tada?)\b"
DANGLE = r"^(un tad|un|bet|jo|ka|kas|kur[sau]?|lai|vai|tad|tapec ka|ari|jeb|vins|vina|vini|tas|ta|sis|tie|taja|no ka)\b"
TAIL = r"\b(un|bet|ka|jo|lai|vai|ar|par|no|uz|pie|kas|tas|ir|ja|nu)\W*$"


def sentences(res):
    out, cur = [], []
    ws = [w for s in res["segments"] for w in s["words"]]
    for i, w in enumerate(ws):
        cur.append(w)
        gap = ws[i + 1][1] - w[2] if i + 1 < len(ws) else 9
        if w[0][-1:] in "?!" or w[0].endswith(".") and not w[0].endswith("...") and not w[0][:-1].isdigit() or gap > 1.5:
            t = " ".join(x[0] for x in cur)
            out.append(dict(a=cur[0][1], z=cur[-1][2], text=t, f=fold(t), n=len(cur), p=float(np.mean([x[3] for x in cur])),
                            lo=min(x[3] for x in cur), ok=w[0][-1:] in ".?!" and not w[0].endswith("...")))
            cur = []
    return out


def _loud(res, S):
    a = res.get("audio")
    if a is None or not S:
        return [0.0] * len(S)
    db = np.array([10 * np.log10(float(np.mean(a[int(s["a"] * 16000):max(int(s["z"] * 16000), int(s["a"] * 16000) + 160)] ** 2)) + 1e-9) for s in S])
    return list(np.clip((db - np.median(db)) / 6, -1, 1))


def _rate(x):
    f, n = x["f"], x["n"]
    punch = set(re.findall(PUNCH, f))
    s = min(len(punch), 5) * 1.0
    s += 1.6 * bool(re.search(CONTRAST, f))
    s += 1.0 * bool(re.search(r"\b(tu|tev|tavs|tava|tevi|tavu|tavam|tavai|jus|jums)\b", f))
    s += .5 * ("?" in x["text"])
    s -= 14 * len(re.findall(FILL, f)) / max(n, 8)
    s -= 1.5 * ("..." in x["text"])
    s -= 3 * (not x["ok"])
    s -= 4 * max(0, .9 - x["p"]) / .1 * .5 + (1.0 if x["lo"] < .35 else 0)
    ws = re.findall(r"\w+", f)
    s -= 2.5 * max(0, .7 - len(set(ws)) / max(1, len(ws)))
    return s


def _distinct(c, n):
    out = []
    for x in sorted(c, key=lambda x: -x[0]):
        if sum(x[1] < o[2] and x[2] > o[1] for o in out) < 2:
            out.append(x)
        if len(out) == n:
            break
    return out


def pick(res, n_intro=12, n_reel=8, rate=None):
    S = sentences(res)
    loud, hits = _loud(res, S), [h["start"] for h in res["hits"] if h["conf"] != "zema"]
    base = [_rate(s) for s in S]
    intro, reel = [], []
    for i, s in enumerate(S):
        for j in range(i, min(i + 3, len(S))):
            d = S[j]["z"] - s["a"]
            if d > 12 or j > i and S[j]["a"] - S[j - 1]["z"] > 1.5:
                break
            n = sum(x["n"] for x in S[i:j + 1])
            if d < 2.5 or n < 6:
                continue
            f = " ".join(x["f"] for x in S[i:j + 1])
            x = dict(f=f, n=n, text=" ".join(y["text"] for y in S[i:j + 1]), ok=all(y["ok"] for y in S[i:j + 1]), lo=min(y["lo"] for y in S[i:j + 1]),
                     p=float(np.mean([y["p"] for y in S[i:j + 1]])))
            sc = _rate(x) + .8 * loud[j] - 1.6 * bool(re.match(DANGLE, f)) - 2 * bool(re.search(TAIL, f)) - .3 * (j - i)
            intro.append((sc, s["a"], S[j]["z"], x["text"], x["text"]))
        best = None
        for j in range(i + 1, len(S)):
            d = S[j]["z"] - s["a"]
            if d > 60 or S[j]["a"] - S[j - 1]["z"] > 4:
                break
            if d < 18 or not S[j]["ok"]:
                continue
            w = [x["n"] for x in S[i:j + 1]]
            mean = float(np.dot(base[i:j + 1], w) / sum(w))
            first = max(base[i], base[i + 1] - .5)
            sc = mean * 1.5 + .7 * first + .6 * base[j] + .5 * max(loud[i:j + 1]) + .5 * any(s["a"] - 5 <= h <= S[j]["z"] for h in hits)
            sc -= 2 * bool(re.match(DANGLE, s["f"])) + 1.5 * bool(re.search(TAIL, S[j]["f"])) + .03 * abs(d - 35)
            sc -= .25 * sum(max(0, S[k]["a"] - S[k - 1]["z"] - 1.2) for k in range(i + 1, j + 1))
            if best is None or sc > best[0]:
                best = (sc, s["a"], S[j]["z"], s["text"], " ".join(x["text"] for x in S[i:j + 1]))
        if best:
            reel.append(best)

    def top(c, n, kind):
        if rate:                                             # modelis pārvērtē labākos kandidātus
            c = _distinct(c, n * 3)
            c = [(x[0] + (rate(x[4]) - 5) * .6, *x[1:]) for x in c]
        out, seen = [], []
        for sc, a, z, title, text in sorted(c, key=lambda x: -x[0]):
            ws = set(re.findall(r"\w{4,}", fold(text)))
            if any(a < o["end"] and z > o["start"] for o in out) or any(len(ws & o) > .6 * min(len(ws), len(o)) for o in seen if o and ws):
                continue
            out.append(dict(kind=kind, start=max(0, a - .15), end=min(res["duration"], z + .25), title=title, text=text, score=round(float(sc), 1), sel=len(out) < (5 if kind == "Intro" else 4)))
            seen.append(ws)
            if len(out) == n:
                break
        return out
    scale = lambda n, d: max(3, min(n, int(res["duration"] / d) + 2))
    return top(intro, scale(n_intro, 90), "Intro") + top(reel, scale(n_reel, 150), "Reel")
