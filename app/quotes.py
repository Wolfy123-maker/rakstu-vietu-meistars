"""Citātu (bez nosauktas atsauces) un pārfrāžu meklēšana visā Bībelē."""
import math
from collections import defaultdict
import numpy as np
from rapidfuzz import fuzz
from bible import words, label, CACHE, ROOT

STEM = 5
stem = lambda w: w[:STEM]


class QuoteFinder:
    def __init__(self, bible):
        self.b = bible
        self.keys, self.toks = [], []
        for n, d in bible.t.items():
            for k, t in d.items():
                self.keys.append((n, k))
                self.toks.append([stem(w) for w in words(t)])
        df, post = defaultdict(int), defaultdict(list)
        for i, t in enumerate(self.toks):
            for w in set(t):
                df[w] += 1
                post[w].append(i)
        N = len(self.toks)
        self.idf = {w: math.log(N / c) for w, c in df.items()}
        self.post = {w: np.array(p, np.int32) for w, p in post.items()}
        self.max_idf = math.log(N)

    def w(self, s):
        return self.idf.get(s, self.max_idf * .7)

    def _align(self, a, v):
        """Vietējā salīdzināšana (Smith-Waterman). a = runas celmi, v = panta celmi."""
        best, bp = 0, None
        H = [[0.0] * (len(v) + 1) for _ in range(len(a) + 1)]
        wa, wv = [self.w(s) for s in a], [self.w(s) for s in v]
        for i in range(1, len(a) + 1):
            for j in range(1, len(v) + 1):
                if a[i - 1] == v[j - 1]:
                    s = wa[i - 1]
                elif a[i - 1][0] == v[j - 1][0] and len(a[i - 1]) > 3 and fuzz.ratio(a[i - 1], v[j - 1]) >= 75:
                    s = .7 * min(wa[i - 1], wv[j - 1])
                else:
                    s = -1.5
                h = max(0, H[i - 1][j - 1] + s, H[i - 1][j] - 1.5, H[i][j - 1] - 1.5)
                H[i][j] = h
                if h > best:
                    best, bp = h, (i, j)
        if not bp:
            return None
        i, j = bp
        hits, M = 0, 0.0
        while i and j and H[i][j] > 0:
            h = H[i][j]
            eq = a[i - 1] == v[j - 1]
            fz = not eq and a[i - 1][0] == v[j - 1][0] and len(a[i - 1]) > 3 and fuzz.ratio(a[i - 1], v[j - 1]) >= 75
            s = wa[i - 1] if eq else .7 * min(wa[i - 1], wv[j - 1]) if fz else -1.5
            if abs(h - (H[i - 1][j - 1] + s)) < 1e-9:
                if s > 0:
                    hits, M = hits + 1, M + s
                i, j = i - 1, j - 1
            elif abs(h - (H[i - 1][j] - 1.5)) < 1e-9:
                i -= 1
            else:
                j -= 1
        span_a, span_v = sum(wa[i:bp[0]]), sum(wv[j:bp[1]])
        dens = 2 * M / (span_a + span_v)
        return dict(i0=i, i1=bp[0] - 1, hits=hits, M=M, dens=dens, cover=M / (sum(wv) or 1), j0=j, j1=bp[1])

    def find(self, ws, progress=None, near=(), min_hits=4, min_M=18.0, min_dens=.6):
        A, at = [], []
        for i, (w, *_) in enumerate(ws):
            for t in words(w):
                A.append(stem(t))
                at.append(i)
        found, seen = [], set()
        step = 4
        for p in range(0, max(1, len(A) - 3), step):
            if progress and p % 200 == 0:
                progress(p / max(1, len(A)))
            for size in (8, 16):
                win = A[p:p + size]
                cnt = defaultdict(float)
                ids, wt = [], []
                for s in set(win):
                    if s in self.post and self.idf[s] > 2:
                        ids.append(self.post[s])
                        wt.append(np.full(len(self.post[s]), self.idf[s]))
                if not ids:
                    continue
                sc = np.bincount(np.concatenate(ids), np.concatenate(wt), minlength=len(self.toks))
                for vi in np.argpartition(sc, -8)[-8:]:
                    if sc[vi] < 12 or (int(vi), p // 8) in seen:
                        continue
                    seen.add((int(vi), p // 8))
                    v = self.toks[vi]
                    lo, hi = max(0, p - 12), min(len(A), p + size + 24)
                    r = self._align(A[lo:hi], v)
                    if r and r["hits"] >= min_hits and r["M"] >= min_M and r["dens"] >= min_dens and \
                            (r["hits"] >= 5 or r["cover"] > .7):
                        n, k = self.keys[vi]
                        found.append(dict(r, i0=at[lo + r["i0"]], i1=at[lo + r["i1"]], n=n, k=k,
                                          score=r["M"] * r["dens"] + (.5 if n == self.b.main else 0)))
        # paturam labāko katrā runas posmā; pārējie tie paši vārdi = līdzīgās vietas
        # ja runātājs tuvumā skaidri lieto kādu nodaļu, tās panti ir ticamāki par līdzīgiem citviet
        anchors = [(b, c, t) for b, c, t in near]
        anchors += [(*self.b.to_main(r["n"], r["k"])[:2], ws[r["i0"]][1]) for r in found if r["M"] >= 32 and r["dens"] >= .8]
        for r in found:
            t, m = ws[r["i0"]][1], self.b.to_main(r["n"], r["k"])
            r["local"] = any((b, c) == m[:2] and abs(t - ta) < 180 for b, c, ta in anchors)
            r["score"] *= 1.4 if r["local"] else 1
        found = [r for r in found if r["local"] or r["M"] >= 30 or r["dens"] >= .75 or r["cover"] >= .3]
        found.sort(key=lambda r: -r["score"])
        keep = []
        for r in found:
            L = r["i1"] - r["i0"] + 1
            for q in keep:
                if min(r["i1"], q["i1"]) - max(r["i0"], q["i0"]) + 1 > .45 * L:
                    if self.b.to_main(r["n"], r["k"]) != self.b.to_main(q["n"], q["k"]) and r["score"] > .8 * q["score"]:
                        q["alt"].add(self.b.to_main(r["n"], r["k"]))
                    break
            else:
                keep.append(dict(r, alt=set()))
        keep.sort(key=lambda r: r["i0"])
        # secīgi panti -> viens fragments
        out = []
        for r in keep:
            k = r["k"]
            p = out[-1] if out else None
            if p and p["n"] == r["n"] and p["b"] == k[0] and p["ch"] == k[1] and k[2] == p["v2"] + 1 and r["i0"] - p["i1"] < 8:
                p["v2"], p["i1"] = k[2], r["i1"]
                p["cover"] = max(p["cover"], r["cover"]); p["M"] += r["M"]
                p["dens"] = min(p["dens"], r["dens"])
                p["alt"] = set()
            else:
                out.append(dict(b=k[0], ch=k[1], v=k[2], v2=k[2], n=r["n"], i0=r["i0"], i1=r["i1"], M=r["M"],
                                dens=r["dens"], cover=r["cover"], alt=r["alt"]))
        for r in out:
            # 1965 numerācija rādīšanai, ja citēts cits tulkojums
            a = self.b.to_main(r["n"], (r["b"], r["ch"], r["v"]))
            z = self.b.to_main(r["n"], (r["b"], r["ch"], r["v2"]))
            r["src"] = label(r["b"], r["ch"], r["v"], r["v2"])
            r["text"] = self.b.text(r["b"], r["ch"], r["v"], r["v2"], r["n"])
            if a[:2] == z[:2] and z[2] >= a[2]:
                r["ch"], r["v"], r["v2"] = a[1], a[2], z[2]
        return out


def find_stories(ws, span=30):
    """Pazīstami stāsti pēc atslēgvārdiem (app/stasti.txt)."""
    F = [(w, i) for i, x in enumerate(ws) for w in words(x[0])]
    out = []
    for ln in (ROOT / "app" / "stasti.txt").read_text(encoding="utf-8").splitlines():
        if "|" not in ln or ln.startswith("#"):
            continue
        ref, pat, *sp = ln.split("|")
        maxspan = int(sp[0]) if sp else span
        b, rest = ref.split()
        c, _, vv = rest.partition(":")
        v, _, v2 = vv.partition("-")
        key = (int(b), int(c), int(v) if v else None, int(v2 or v) if v else None)
        groups = [tuple(x.strip() for x in g.split("/")) for g in pat.split("+")]
        ev = [(i, g) for w, i in F for g, al in enumerate(groups) if w.startswith(al)]
        seen, last = {}, -10 ** 9
        for i, g in ev:
            seen[g] = i
            i0 = min(seen.values())
            if len(seen) == len(groups) and i - i0 <= maxspan and i0 - last > 150:
                out.append(dict(key=key, i0=i0, i1=i))
                last = i
    return out


class Paraphrase:
    """Nozīmes meklēšana ar daudzvalodu modeli multilingual-e5-small (ONNX, procesors)."""

    def __init__(self, bible, progress=None):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        d = ROOT / "models" / "e5" / "onnx"
        self.tok = Tokenizer.from_file(str(d / "tokenizer.json"))
        self.tok.enable_padding(pad_id=1, pad_token="<pad>")
        self.tok.enable_truncation(160)
        import resursi
        so = ort.SessionOptions()
        so.intra_op_num_threads = resursi.threads()                   # ne visi kodoli: datoram paliek rezerve
        self.s = ort.InferenceSession(str(d / "model.onnx"), so, providers=["CPUExecutionProvider"])
        self.inp = {i.name for i in self.s.get_inputs()}
        self.b, self.keys = bible, []
        texts = []
        for n in [x for x in ("1965", "2012") if x in bible.t] or [bible.main]:
            for k, t in bible.t[n].items():
                self.keys.append((n, k))
                texts.append("passage: " + t)
        p = CACHE / f"e5-{len(texts)}.npy"
        if not p.exists():
            np.save(p, self.embed(texts, progress).astype(np.float16))
        self.E = np.load(p).astype(np.float32)

    def embed(self, texts, progress=None, bs=32):
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        out = np.zeros((len(texts), 384), np.float32)
        for a in range(0, len(texts), bs):
            ids = order[a:a + bs]
            enc = self.tok.encode_batch([texts[i] for i in ids])
            x = np.array([e.ids for e in enc], np.int64)
            m = np.array([e.attention_mask for e in enc], np.int64)
            f = dict(input_ids=x, attention_mask=m)
            if "token_type_ids" in self.inp:
                f["token_type_ids"] = np.zeros_like(x)
            h = self.s.run(None, f)[0]
            v = (h * m[..., None]).sum(1) / m.sum(1, keepdims=True)
            out[ids] = v / np.linalg.norm(v, axis=1, keepdims=True)
            if progress:
                progress(min(1, (a + bs) / len(texts)))
        return out

    def find(self, sents, threshold=.894, progress=None):
        """sents: [(teksts, i0, i1)] -> labākās atbilstības virs sliekšņa."""
        sents = [s for s in sents if len(words(s[0])) >= 6]
        if not sents:
            return []
        q = self.embed(["query: " + s[0] for s in sents], progress)
        out = []
        for a in range(0, len(q), 64):
            S = q[a:a + 64] @ self.E.T
            for r, row in enumerate(S):
                i = int(row.argmax())
                if row[i] >= threshold:
                    n, k = self.keys[i]
                    out.append(dict(k=self.b.to_main(n, k), n=n, src=k, sim=float(row[i]),
                                    i0=sents[a + r][1], i1=sents[a + r][2], text=self.b.t[n][k]))
        return out
