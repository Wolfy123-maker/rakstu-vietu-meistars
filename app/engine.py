"""Audio -> transkripts -> rakstvietas -> faili. Var lietot arī bez loga:  python engine.py audio.mp3"""
import csv, json, os, re, site, sys
from pathlib import Path
import numpy as np
from bible import Bible, fold, label, ROOT
from refs import find_refs
from quotes import QuoteFinder, Paraphrase, find_stories
from labot import rules, clean, tidy
import resursi
import atminas, bibele_lv, elevenlabs_stt, frazes, gramatika, valoda, vegas_eksports

MODEL = ROOT / "models" / "whisper-lv" / "ct2-int8"
SR = 16000


class Cancelled(Exception):
    pass


def decode(path):
    """Jebkurš audio/video formāts -> 16 kHz mono float32. Bojāti kadri tiek aizstāti, lai laiki nenobīdās."""
    import av
    out, n = [], 0
    with av.open(path) as c:
        if not c.streams.audio:
            raise ValueError("failā nav skaņas celiņa")
        st = c.streams.audio[0]
        rs = av.AudioResampler(format="s16", layout="mono", rate=SR)
        t0 = None
        for pkt in c.demux(st):
            try:
                frames = pkt.decode()
            except av.error.InvalidDataError:
                continue
            for f in frames:
                if f.time is not None:
                    t0 = f.time if t0 is None else t0
                    gap = int((f.time - t0) * SR) - n
                    if gap > SR // 2:                       # iztrūkst vairāk par 0,5 s
                        out.append(np.zeros(gap, np.int16))
                        n += gap
                f.pts = None
                for r in rs.resample(f):
                    a = r.to_ndarray().reshape(-1)
                    out.append(a)
                    n += len(a)
        for r in rs.resample(None):
            out.append(r.to_ndarray().reshape(-1))
    return (np.concatenate(out) if out else np.zeros(0, np.int16)).astype(np.float32) / 32768


def hms(t, ms=False):
    t = max(0, t)
    n = int(t)
    s = f"{n // 3600:02}:{n // 60 % 60:02}:{n % 60:02}"
    return s + f",{int(t * 1000) % 1000:03}" if ms else s


def _cuda_dirs():
    for sp in site.getsitepackages():
        for d in Path(sp).glob("nvidia/*/bin"):
            os.add_dll_directory(str(d))
            os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]


class Engine:
    def __init__(self):
        self.bible = Bible()
        self.qf = self.para = self.model = self.gr = None
        self.device = "?"

    def _load(self, device):
        _cuda_dirs()
        from faster_whisper import WhisperModel
        import resursi
        self.model = WhisperModel(str(MODEL), device=device, compute_type="int8_float16" if device == "cuda" else "int8",
                                  cpu_threads=resursi.threads(), num_workers=1)
        self.device = "NVIDIA GPU" if device == "cuda" else "procesors"

    def transcribe(self, audio, progress, check):
        dur = len(audio) / SR

        def run():
            segs, _ = self.model.transcribe(
                audio, language="lv", beam_size=5, word_timestamps=True, condition_on_previous_text=False,
                vad_filter=True, vad_parameters=dict(threshold=.35, min_silence_duration_ms=1000, speech_pad_ms=400))
            out = []
            for s in segs:
                check()
                ws = [(w.word.strip(), w.start, w.end, w.probability) for w in (s.words or []) if w.word.strip()]
                if ws:
                    out.append(dict(start=ws[0][1], end=ws[-1][2], text=s.text.strip(), words=ws))
                progress("Pārrakstu runu", min(1, s.end / dur), s)
            return out

        order = ["cuda" if g else "cpu" for g in resursi.use_gpu("runas_ierice")]
        if self.model is not None and (self.device == "NVIDIA GPU") != (order[0] == "cuda") and len(order) == 1:
            self.model = None                                              # iestatījums mainīts: ielādē no jauna
        if self.model is None:
            progress("Ielādēju runas modeli", 0, None)
            for i, dev in enumerate(order):
                try:
                    self._load(dev)
                    break
                except Exception as e:
                    print(dev, "nav pieejams:", e)
                    if i == len(order) - 1:
                        if dev == "cpu":
                            raise
                        print("GPU iestatīts, bet nav pieejams; strādāju ar procesoru")
                        self._load("cpu")
        try:
            return run()
        except RuntimeError as e:
            if self.device != "NVIDIA GPU":
                raise
            print("GPU kļūda, turpinu ar procesoru:", e)
            self._load("cpu")
            return run()

    def process(self, path, progress=lambda *a: None, check=lambda: None, paraphrase=False, grammar=True, pause=False):
        """pause: tikai transkripts (lietotājs to pārbauda un tad spiež "Meklēt rakstvietas" -> search)."""
        res = self.listen(path, progress, check)
        if pause:
            res["posms"] = "transkripts"
            return res
        return self.search(res, progress, check, paraphrase, grammar)

    def listen(self, path, progress=lambda *a: None, check=lambda: None):
        progress("Nolasu audio", 0, None)
        try:
            audio = decode(str(path))
        except Exception as e:
            raise RuntimeError(f"Failu nevar nolasīt kā audio: {e}")
        if len(audio) < SR // 2:
            raise RuntimeError("Audio ir tukšs vai īsāks par pussekundi.")
        segs, asr = elevenlabs_stt.transcribe(path, audio, SR, progress)    # internets (tikai bezmaksas konts), citādi vietējais modelis
        check()
        if segs:
            from types import SimpleNamespace
            for s in segs:
                progress("Pārrakstu runu (ElevenLabs)", 1, SimpleNamespace(start=s["start"], text=s["text"]))
            device = "ElevenLabs, internets"
        else:
            print("runa:", asr)
            segs = self.transcribe(audio, progress, check)
            device = self.device
        check()
        return dict(path=str(path), duration=len(audio) / SR, segments=segs, hits=[], frazes=[], audio=audio, device=device, runa=asr)

    def search(self, res, progress=lambda *a: None, check=lambda: None, paraphrase=False, grammar=True):
        """Rakstvietas un frāzes no (iespējams, izlabota) transkripta. Ar roku pievienotās/labotās rakstvietas paliek."""
        keep = [h for h in res.get("hits", []) if h.get("conf") == "labots"]
        ws = [(w[0], w[1], w[2]) for s in res["segments"] for w in s["words"]]
        res["hits"] = self.scripture(ws, progress, check, paraphrase)
        finish(res, progress)
        if grammar:
            self.improve(res, progress, check)
        online_texts(res, progress)
        if res.get("tulkojums", "1965") != "1965":
            self.retext(res, res["tulkojums"])
        for h in keep:
            res["hits"] = [x for x in res["hits"] if not (x["ref"] == h["ref"] and abs(x["start"] - h["start"]) < 10)] + [h]
        res["hits"].sort(key=lambda h: h["start"])
        res.pop("posms", None)
        return res

    def improve(self, res, progress=lambda *a: None, check=lambda: None, deep=True):
        """Gramatika un frāzes ar vietējo modeli. Ja modeli palaist nevar, rezultāts paliek bez tā."""
        if not valoda.available():
            res["piezime"] = "Gramatikas modeļa mapē nav (models/llm)."
            return
        if self.model is not None:                          # atbrīvo videokartes atmiņu
            self.model.model.unload_model()
            self.model = None
        llm = None
        try:
            progress("Ielādēju gramatikas modeli", 0, None)
            llm = valoda.LLM(check)
            if deep:
                self.deep(res, llm, progress, check)
            if self.gr is None:
                self.gr = gramatika.Grammar(self.bible)
            res["fixes"], res["hints"] = self.gr.run(res["segments"], llm, lambda x: progress("Pārbaudu gramatiku", x, None), check)
            progress("Vērtēju frāzes", 0, None)
            res["frazes"] = frazes.pick(res, rate=lambda c: gramatika.rate(llm, c, check))
            res["piezime"] = "Gramatika pārbaudīta (" + ("videokarte" if llm.gpu else "procesors") + ")."
        except RuntimeError as e:
            res["piezime"] = f"Gramatikas modelis nedarbojās: {e}"
        finally:
            if llm:
                llm.close()
        res["unk"] = sorted(self.gr.unknown(res["segments"])) if self.gr else []

    def deep(self, res, llm, progress, check):
        """Atstāstījumi un mājieni (valodas modelis + e5). Jaunās vietas pievieno trāpījumiem un atzīmē."""
        ws = [(w[0], w[1], w[2]) for s in res["segments"] for w in s["words"]]
        if not ws:
            return
        b = self.bible
        if self.para is None:
            self.para = Paraphrase(b, lambda x: progress("Pirmā reize: mācos Bībeli (vairākas minūtes)", x, None))
        found = atminas.find(ws, b, self.para, llm, lambda x: progress("Meklēju atstāstītas rakstuvietas", x, None), check)
        hits = res["hits"]
        for f in found:
            k, t = f["key"], ws[f["i0"]][1]
            old = next((h for h in hits if h["key"][0] == k[0] and h["key"][1] == k[1] and abs(h["start"] - t) < 40
                        and (not h["key"][2] or abs(h["key"][2] - k[2]) <= 2)), None)
            sure = f["score"] >= atminas.SURE
            if old:
                old["sel"] = old["sel"] or sure
                continue
            said = " ".join(w[0] for w in ws[f["i0"]:f["i1"] + 1])
            hits.append(dict(type="atstāstījums", key=(*k[:3], k[2]), i0=f["i0"], i1=f["i1"], text=b.text(k[0], k[1], k[2]),
                             conf="vidēja" if sure else "zema", note=f"valodas modelis, vērtējums {f['score']}/10; pārbaudi", ref=label(*k[:3]),
                             start=ws[f["i0"]][1], end=ws[f["i1"]][2], said=said, sel=sure))
        hits.sort(key=lambda h: (h["start"], h["type"] != "nosaukta"))
        res["deep"] = len(found)

    def retext(self, res, n):
        """Rakstvietu teksts citā tulkojumā (1965 / 2012 / Gliks). Ar roku labotais teksts paliek."""
        res["tulkojums"] = n
        for h in res["hits"]:
            k = h.get("key") or ()
            if h.get("own") or len(k) != 4 or not all(k):
                continue
            t = (bibele_lv.text(*k) if n == "1965" else None) or self.bible.text(*k, n=n) or self.bible.text(*k)
            if t:
                h["text"], h["tr"] = t, n

    def alternatives(self, res, h, n=12, check=False):
        """Citas rakstvietas, kas der teiktajam, sakārtotas pēc atbilstības: teiktie vārdi, tuvākais konteksts,
        plašāks konteksts un paralēlās vietas (tas pats teksts citā grāmatā). -> [(atsauce, teksts, punkti 0-100, atslēga, kāpēc)]
        check=True: pārbaude pēc labojuma - salīdzina arī pašreizējo rakstuvietu (bez tās teksta priekšrocības);
        tad katram elementam 6. lauks: vai tā ir pašreizējā rakstuvieta."""
        import numpy as np
        from rapidfuzz import fuzz, process
        b = self.bible
        if self.para is None:
            self.para = Paraphrase(b)
        P = self.para
        if not hasattr(self, "_alt"):
            keys = list(b.t[b.main])
            self._alt = (keys, [fold(b.t[b.main][k]) for k in keys], {k: i for i, (nm, k) in enumerate(P.keys) if nm == b.main})
        keys, folded, row = self._alt
        ws = [(w[0], w[1], w[2]) for s in res["segments"] for w in s["words"]]
        said = h.get("said") or " ".join(w for w, a, z in ws if h["start"] <= a <= h["end"])
        near = " ".join(w for w, a, z in ws if h["start"] - 25 <= a <= h["end"] + 25)
        wide = " ".join(w for w, a, z in ws if h["start"] - 120 <= a <= h["end"] + 120)
        q = P.embed(["query: " + x for x in (said or near, near, wide)] + (["query: " + h["text"]] if h.get("text") and not check else []))
        S = q @ P.E.T
        lo = S.mean(1) + 2 * S.std(1)                                      # katrai rindai: kas ir "izcili līdzīgs" tieši šim jautājumam
        hi = np.sort(S, 1)[:, -2]
        norm = lambda x, j: float(max(0.0, min(1.0, (x - lo[j]) / max(1e-6, hi[j] - lo[j]))))
        cand = set()
        for r in S:
            for i in np.argsort(-r)[:40]:
                cand.add(b.to_main(*P.keys[i]))
        fs = fold(said)
        if len(fs.split()) >= 2:
            cand.update(keys[i] for _, _, i in process.extract(fs, folded, scorer=fuzz.partial_ratio, limit=40))
        # vārdu sakritība: cik daudz no teiktā (retākie vārdi sver vairāk) ir pantā - atrod arī brīvi citētu pantu
        if not hasattr(self, "_lex"):
            import math
            from collections import defaultdict
            inv = defaultdict(list)
            for i, t in enumerate(folded):
                for st in {w[:5] for w in re.findall(r"[^\W\d_]{4,}", t)}:
                    inv[st].append(i)
            self._lex = (inv, {st: math.log(1 + len(folded) / len(v)) for st, v in inv.items()}, math.log(1 + len(folded)))
        inv, idf, top = self._lex
        Q = {w[:5] for w in re.findall(r"[^\W\d_]{4,}", fs)}
        tot = sum(idf.get(st, top) for st in Q) or 1.0
        lexs, hits_n = {}, {}
        for st in Q:
            for i in inv.get(st, ()):
                lexs[i] = lexs.get(i, 0.0) + idf[st]
                hits_n[i] = hits_n.get(i, 0) + 1
        lex = {keys[i]: v / tot for i, v in lexs.items() if hits_n[i] >= min(3, len(Q))}
        cand.update(sorted(lex, key=lambda k: -lex[k])[:40])
        k0 = h.get("key") or ()
        if len(k0) == 4 and all(k0[:3]):                                   # blakus panti
            cand.update((k0[0], k0[1], v) for v in range(max(1, k0[2] - 2), k0[3] + 3))
        out = []
        for k in cand:
            t = b.t[b.main].get(k)
            cur = label(k[0], k[1], k[2], None) == h.get("ref") or len(k0) == 4 and k0[0] == k[0] and k0[1] == k[1] and k0[2] <= k[2] <= k0[3]
            if not t or cur and not check:
                continue
            i = row.get(k)
            e = S[:, i] if i is not None else np.full(len(S), .8)
            fz = fuzz.WRatio(fs, fold(t)) if len(fs.split()) >= 2 else 0
            if len(fs) >= 12:                                          # īss citāts garā pantā: der arī panta daļa
                fz = max(fz, fuzz.partial_ratio(fs, fold(t)) - 5)
            lx = lex.get(k, 0.0) if len(Q) >= 3 else 0.0
            w = (20, 15, 5, 25) if len(e) > 3 else (30, 20, 10)
            p = 35 * fz / 100 + sum(w[j] * norm(e[j], j) for j in range(len(w)))
            p = p * 100 / (35 + sum(w))
            p = max(p, 30 + 68 * lx) if lx >= .45 else p                  # liela daļa teikto vārdu ir tieši šajā pantā
            par = len(e) > 3 and e[3] >= .895 and fuzz.token_set_ratio(fold(h["text"]), fold(t)) >= 58   # paralēlā vieta: tas pats teksts citur
            why = "paralēlā vieta" if par else "vārdi sakrīt" if fz >= 80 or lx >= .6 else "tuvais konteksts" if norm(e[1], 1) > .5 else "nozīme līdzīga"
            out.append((label(k[0], k[1], k[2], None), t, round(min(99, p + 30 * par)), [k[0], k[1], k[2], k[2]], why) + ((bool(cur),) if check else ()))
        if check:                                                          # runātājs vietu nosauc pats: tā ir pareizā
            ws_ = [w for w in ws if h["start"] - 3 <= w[1] <= h["end"] + 1]
            named = [r for r in find_refs(ws_, b) if r["book"] and r["v"]] if ws_ else []
            for r in named[:1]:
                k = (r["book"], r["ch"], r["v"], r["v2"] or r["v"])
                lab = label(r["book"], r["ch"], r["v"], r["v2"])
                t = b.t[b.main].get(k[:3]) or ""
                same = len(k0) == 4 and tuple(k0[:2]) == k[:2] and k0[2] <= k[2] <= k0[3]
                out.append((lab, t, 100, list(k), "nosaukta runā", same))
        out.sort(key=lambda x: -x[2])
        return out[:n]

    def verify(self, res, h):
        """Pārbaude pēc labojuma (transkripts vai laiks): vai rakstuvieta der teiktajam. Piesardzīgi - "mainīt" tikai,
        ja runātājs vietu nosauc pats vai ja cita panta vārdi gandrīz pilnībā sakrīt ar teikto, bet pašreizējās - nē.
        -> (stāvoklis "der" / "mainīt" / "pārbaudi", pašreizējā %, ieteikums (atsauce, teksts, atslēga, %, kāpēc) vai None)"""
        b = self.bible
        stem = lambda x: {w[:5] for w in fold(x).split() if len(w) >= 4}
        S = stem(h.get("said") or "")

        def q(key):                                                        # cik daudz teiktā ir šajā pantā (labākais tulkojums)
            best = (0, 0)
            for nm in b.t:
                t = b.t[nm].get(tuple(key[:3]))
                if t:
                    V = stem(t)
                    m = len(S & V)
                    best = max(best, (round(100 * min(1.0, m / max(4, min(len(S), len(V))))) if m >= 3 else 0, m))
            return best
        k0 = h.get("key") or []
        cur = max((q([k0[0], k0[1], v])[0] for v in range(k0[2], (k0[3] or k0[2]) + 1)), default=0) if len(k0) == 4 and all(k0[:3]) else 0
        A = self.alternatives(res, h, n=40, check=True)
        named = next((a for a in A if a[4] == "nosaukta runā"), None)
        if named:
            return ("der", 100, None) if named[5] else ("mainīt", cur, (named[0], named[1], named[3], 100, "runātājs to nosauc"))
        B = [(a[0], a[1], a[3], *q(a[3])) for a in A if not a[5]]
        best = max(B, key=lambda x: x[3:], default=None)
        sug = (best[0], best[1], best[2], best[3], "vārdi sakrīt") if best and best[3] >= 35 else None
        story = h.get("type") in ("atstāstījums", "Bībeles stāsts")
        if sug and not story and best[3] >= 65 and best[4] >= 5 and cur < 20:
            return "mainīt", cur, sug
        if cur >= 30 or story and not sug:
            return "der", cur, sug if sug and sug[3] > cur + 10 else None
        return "pārbaudi", cur, sug

    def lookup(self, s, n="1965"):
        """Lietotāja ierakstīta atsauce -> (atsauce, teksts) vai None."""
        r = [x for x in find_refs([(w, i * .5, i * .5 + .4) for i, w in enumerate(s.split())], self.bible) if x["book"]]
        if len(r) != 1:
            return None
        r = r[0]
        t = r["v"] and ((bibele_lv.text(r["book"], r["ch"], r["v"], r["v2"]) if n == "1965" else self.bible.text(r["book"], r["ch"], r["v"], r["v2"], n=n))
                        or self.bible.text(r["book"], r["ch"], r["v"], r["v2"]))
        return label(r["book"], r["ch"], r["v"], r["v2"]), t or "", [r["book"], r["ch"], r["v"], r["v2"] or r["v"]]

    def scripture(self, ws, progress=lambda *a: None, check=lambda: None, paraphrase=False):
        b = self.bible
        said = lambda i0, i1: " ".join(w[0] for w in ws[i0:i1 + 1])
        hits = []
        for r in find_refs(ws, b):
            if r["book"] is None:
                hits.append(dict(type="nosaukta (jāpārbauda)", key=(None, r["ch"], r["v"], r["v2"]), i0=r["i0"], i1=r["i1"], text="",
                                 conf="zema", note="grāmatas nosaukums nav saprasts, noklausies"))
                continue
            text = b.text(r["book"], r["ch"], r["v"], r["v2"]) if r["v"] else ""
            hits.append(dict(type={"tieša": "nosaukta", "pēc konteksta": "nosaukta (pēc konteksta)", "neskaidra": "nosaukta (jāpārbauda)"}[r["kind"]],
                             key=(r["book"], r["ch"], r["v"], r["v2"] or r["v"]), i0=r["i0"], i1=r["i1"], text=text,
                             conf={"tieša": "augsta", "pēc konteksta": "vidēja", "neskaidra": "zema"}[r["kind"]],
                             note="grāmatas numurs nav skaidri sadzirdēts" if r.get("nonum") else ""))
        if not ws:
            return []
        check()
        if self.qf is None:
            progress("Sagatavoju Bībeles rādītāju", 0, None)
            self.qf = QuoteFinder(b)

        def prog(name):
            def f(x):
                check()
                progress(name, x, None)
            return f
        refs = [h for h in hits if h["key"][0]]
        quotes = self.qf.find(ws, prog("Meklēju citātus"), [(*h["key"][:2], ws[h["i0"]][1]) for h in refs if h["conf"] != "zema"])
        for h in refs:                                      # nosaukto atsauci salīdzina ar to, ko pēc tam lasa
            t = ws[h["i0"]][1]
            q = next((q for q in quotes if q["b"] == h["key"][0] and 0 <= ws[q["i0"]][1] - t < 60 and q["M"] >= 32), None)
            if q and q["ch"] != h["key"][1]:
                h.update(conf="zema", type="nosaukta (jāpārbauda)",
                         note=f"iespējams, pārklausīts: tūlīt pēc tam citēta vieta {label(q['b'], q['ch'], q['v'])}")
        for q in quotes:
            strong = q["M"] >= 32 and q["dens"] >= .7
            note = f"{q['n']}. g. tulkojums" if q["n"].isdigit() else "Glika tulkojums"
            if q["src"] != label(q["b"], q["ch"], q["v"], q["v2"]):
                note += f", tajā: {q['src']}"
            if q["alt"]:
                note += "; līdzīgi: " + ", ".join(label(*k) for k in sorted(q["alt"])[:4])
            hits.append(dict(type="citāts", key=(q["b"], q["ch"], q["v"], q["v2"]), i0=q["i0"], i1=q["i1"], text=q["text"],
                             conf="augsta" if strong else "vidēja", note=note))
        for h in hits:                                      # "14. pants" bez grāmatas: tuvākais konteksts (ko tagad lasa) pārāks par
            if h["type"] != "nosaukta (pēc konteksta)":     # sen nosauktu grāmatu
                continue
            t, (b0, c0, v, v2) = ws[h["i0"]][1], h["key"]
            near = {}
            for q in quotes:
                dt = ws[q["i0"]][1] - t
                if -300 <= dt <= 90:
                    near[(q["b"], q["ch"])] = near.get((q["b"], q["ch"]), 0) + (1 + (q["M"] >= 32)) * (1.5 if abs(dt) < 60 else 1)
            if not near:
                continue
            (nb, nc), sc = max(near.items(), key=lambda kv: kv[1])
            if (nb, nc) != (b0, c0) and sc >= 2.5 and sc > 2 * near.get((b0, c0), 0) and v and b.valid(nb, nc, v) and (not v2 or b.valid(nb, nc, v2)):
                h.update(key=(nb, nc, v, v2), text=b.text(nb, nc, v, v2 if v2 != v else None),
                         note=f"pants pēc tuvākā konteksta (tagad lasa {label(nb, nc, None, None)}; agrāk nosaukta {label(b0, c0, None, None)})")
        for st in find_stories(ws):
            k = st["key"]
            hits.append(dict(type="Bībeles stāsts", key=k, i0=st["i0"], i1=st["i1"], conf="vidēja", note="pēc atslēgvārdiem, pārbaudi",
                             text=b.text(k[0], k[1], k[2], k[3]) if k[2] else ""))
        if paraphrase:
            if self.para is None:
                self.para = Paraphrase(b, prog("Pirmā reize: mācos Bībeli (vairākas minūtes)"))
            busy = set()
            for q in quotes:
                busy.update(range(q["i0"], q["i1"] + 1))
            for h in hits:
                if h["type"].startswith("nosaukta"):
                    busy.update(range(h["i0"], h["i1"] + 1))
            sents, a = [], 0
            for i, w in enumerate(ws):
                n = i - a + 1
                if (w[0][-1:] in ".?!" and n >= 6) or n >= 35 or i == len(ws) - 1:
                    if sum(k in busy for k in range(a, i + 1)) < .4 * n:
                        sents.append((said(a, i), a, i))
                    a = i + 1
            for p in self.para.find(sents, progress=prog("Meklēju pārfrāzes")):
                k = p["k"]
                hits.append(dict(type="iespējama pārfrāze", key=(*k, k[2]), i0=p["i0"], i1=p["i1"], text=p["text"],
                                 conf="zema", note=f"līdzība {p['sim']:.2f}"))
        for h in hits:
            b0, c, v, v2 = h["key"]
            h.update(ref=label(b0, c, v, v2) if b0 else f"? {c}:{v}" + (f"-{v2}" if v2 else ""), start=ws[h["i0"]][1], end=ws[h["i1"]][2], said=said(h["i0"], h["i1"]))
        hits.sort(key=lambda h: (h["start"], h["type"] != "nosaukta"))
        return hits


def online_texts(res, progress=lambda *a: None):
    """Rakstvietu teksts vispirms no bibele.lv; ja interneta nav, paliek programmas kopija (tas pats 1965. g. teksts)."""
    progress("Ņemu tekstus no bibele.lv", 0, None)
    n = ok = 0
    for h in res["hits"]:
        b, c, v, v2 = h["key"]
        if b and c and v:
            n += 1
            t = bibele_lv.text(b, c, v, v2)
            if t:
                h["text"], ok = t, ok + 1
    if n:
        res["teksts"] = "bibele.lv" if ok == n else f"bibele.lv ({ok} no {n}), pārējie no programmas kopijas" if ok else "programmas kopija (nav savienojuma ar bibele.lv)"
        res["piezime"] = (res.get("piezime", "") + f" Teksts: {res['teksts']}.").strip()


def finish(res, progress=lambda *a: None):
    """Pēc rakstvietu meklēšanas: sakopj tekstu, atzīmē drošās vietas, izvēlas frāzes."""
    progress("Sakopju tekstu un izvēlos frāzes", 0, None)
    res["segments"], R = tidy(res["segments"]), rules()
    for h in res["hits"]:
        h["said"] = " ".join(w[0] for w in clean([(w, 0, 0, 1) for w in h["said"].split()], R))
        h["sel"] = bool(h["key"][0]) and h["conf"] != "zema"
    res["frazes"] = frazes.pick(res)
    return res


def audio_source(res, p):
    """Ieraksta fails: sākotnējā vietā vai projekta mapē (ja pārvietots kopā ar projektu). None, ja nav."""
    src = Path(res["path"]) if Path(res["path"]).is_file() else Path(p).parent / Path(res["path"]).name
    return src if src.is_file() else None


def open_project(p, audio=True):
    """Agrāk saglabāts darbs (projekts.json). Audio nolasa no sākotnējā faila, ja tas vēl ir (audio=False: vēlāk, fonā)."""
    res = json.loads(Path(p).read_text(encoding="utf-8"))
    res["audio"] = None
    src = audio_source(res, p) if audio else None
    if src:
        try:
            res["audio"] = decode(str(src))
        except Exception as e:
            print("audio:", e)
    return res


def per_second(res):
    """Katrai sekundei vārdi, kas tajā sākas."""
    rows = [[] for _ in range(int(res["duration"]) + 1)]
    for s in res["segments"]:
        for w in s["words"]:
            rows[min(len(rows) - 1, int(w[1]))].append(w[0])
    return [" ".join(r) for r in rows]


def transcript_lines(res):
    """(sākums, beigas, teksts) bez izlaidumiem: garas vietas bez runas ir atzīmētas."""
    return [r[:3] for r in rows(res)]


def rows(res):
    """Kā transcript_lines, bet klāt (segments, no vārda, līdz vārdam), lai rindu var labot."""
    out, t = [], 0.0
    for k, s in enumerate(res["segments"]):
        if s["start"] - t >= 5:
            out.append((t, s["start"], "[runa nav atpazīta]", None))
        cur, i0 = [], 0
        for w in s["words"]:                                # jauna rinda katram teikumam
            cur.append(w)
            if w[0][-1:] in ".?!" and not w[0][:-1].isdigit() or len(cur) >= 30:
                out.append((cur[0][1], cur[-1][2], " ".join(y[0] for y in cur), (k, i0, i0 + len(cur))))
                i0 += len(cur)
                cur = []
        if cur:
            out.append((cur[0][1], cur[-1][2], " ".join(y[0] for y in cur), (k, i0, i0 + len(cur))))
        t = s["end"]
    if res["duration"] - t >= 5:
        out.append((t, res["duration"], "[runa nav atpazīta]", None))
    return out


PROJEKTS_APRAKSTS = {
    "fails": "Rakstu vietu meistara projekts. Atver ar \"Atvērt projektu\". Laiki sekundēs no ieraksta sākuma.",
    "path": "Svētrunas audio/video fails.",
    "posms": "Ja ir: apstrāde nav pabeigta (\"apstrādā\") vai transkripts gaida pārbaudi (\"transkripts\").",
    "segments": "Transkripts: teksta gabali; words = [vārds, sākums, beigas, drošība 0-1].",
    "hits": "Rakstuvietas: ref (atsauce), key [grāmata, nodaļa, pants, līdz pantam], start/end, said (runā teikts), text (titra teksts), "
            "sel (iekļaut VEGAS), conf (drošība), own (teksts labots ar roku).",
    "frazes": "Intro un reelu frāzes: kind, start, end, text, sel.",
    "veg": "VEGAS projekts, ar ko šis darbs saistīts (pēdējais, uz kuru vai no kura likti marķieri).",
    "iestatijumi": "Šī projekta iestatījumi, kas atšķiras no globālajiem (Iestatījumi -> \"tikai šim projektam\").",
}


def folder_for(path):
    """Jauna projekta mape lietotāja rezultātu mapē (ne programmas mapē)."""
    import iestatijumi
    return iestatijumi.results() / Path(path).stem


def pretty(o, ind=0):
    """Cilvēkam lasāms JSON: atkāpes, īsie saraksti (piem., vārds ar laikiem) vienā rindā, laiki līdz milisekundēm."""
    pad, pad1 = "  " * ind, "  " * (ind + 1)
    if isinstance(o, float):
        return json.dumps(round(o, 3))
    if isinstance(o, dict):
        if not o:
            return "{}"
        return "{\n" + ",\n".join(pad1 + json.dumps(str(k), ensure_ascii=False) + ": " + pretty(v, ind + 1) for k, v in o.items()) + "\n" + pad + "}"
    if isinstance(o, (list, tuple)):
        if all(not isinstance(x, (dict, list, tuple)) for x in o) and len(o) <= 12:
            return "[" + ", ".join(pretty(x) for x in o) + "]"
        if not o:
            return "[]"
        return "[\n" + ",\n".join(pad1 + pretty(x, ind + 1) for x in o) + "\n" + pad + "]"
    return json.dumps(o, ensure_ascii=False)


def save_json(res, d):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    body = {"_apraksts": PROJEKTS_APRAKSTS} | {k: v for k, v in res.items() if k not in ("audio", "_apraksts")}
    tmp = d / "projekts.json.tmp"
    tmp.write_text(pretty(body), encoding="utf-8")
    os.replace(tmp, d / "projekts.json")                       # vecais fails nekad nepaliek pa pusei pārrakstīts


def save(res, folder=None):
    p = Path(res["path"])
    d = Path(folder) if folder else folder_for(p)
    d.mkdir(parents=True, exist_ok=True)
    W = lambda n, t: (d / n).write_text(t, encoding="utf-8-sig")
    L = transcript_lines(res)
    W("transkripts.txt", "\n".join(f"[{hms(a)}] {t}" for a, _, t in L))
    W("transkripts_pa_sekundem.txt", "\n".join(f"{i:>6} s  [{hms(i)}]  {t}" for i, t in enumerate(per_second(res))))
    W("subtitri.srt", "\n".join(f"{i}\n{hms(a, True)} --> {hms(z, True)}\n{t}\n" for i, (a, z, t) in enumerate(L, 1)))
    W("rakstvietas.txt", "\n\n".join(
        f"[{hms(h['start'])}] ({int(h['start'])}. sekunde)  {h['ref']}  —  {h['type']}, drošība: {h['conf']}"
        f"{' (' + h['note'] + ')' if h['note'] else ''}\n   Runā:   {h['said']}" + (f"\n   Bībelē: {h['text'][:600]}" if h["text"] else "")
        for h in res["hits"]) or "Rakstuvietas netika atrastas.")
    with open(d / "rakstvietas.csv", "w", newline="", encoding="utf-8-sig") as f:
        c = csv.writer(f, delimiter=";")
        c.writerow(["Sekunde", "Laiks", "Beigas", "Rakstuvieta", "Veids", "Drošība", "Runā teikts", "Bībeles teksts", "Piezīme"])
        for h in res["hits"]:
            c.writerow([int(h["start"]), hms(h["start"]), hms(h["end"]), h["ref"], h["type"], h["conf"], h["said"], h["text"], h["note"]])
    W("frazes.txt", "\n\n".join(f"{f['kind']}  [{hms(f['start'])} – {hms(f['end'])}]  ({f['end'] - f['start']:.0f} s)\n   {f['text']}"
                               for f in res["frazes"]) or "Piemērotas frāzes netika atrastas.")
    with open(d / "frazes.csv", "w", newline="", encoding="utf-8-sig") as f:
        c = csv.writer(f, delimiter=";")
        c.writerow(["Veids", "Sākums", "Beigas", "Sākuma sekunde", "Beigu sekunde", "Garums", "Teksts"])
        for x in res["frazes"]:
            c.writerow([x["kind"], hms(x["start"]), hms(x["end"]), f"{x['start']:.2f}", f"{x['end']:.2f}", round(x["end"] - x["start"]), x["text"]])
    if "fixes" in res:
        show = lambda L: "\n".join(f"[{hms(x['t'])}] {x['no']} -> {x['uz']}\n      {x['teikums']}" for x in L) or "(nav)"
        W("gramatika.txt", "IZLABOTS AUTOMĀTISKI\n" + show(res["fixes"]) + "\n\nIETEIKUMI (nav ielikti, pārbaudi)\n" + show(res["hints"])
          + "\n\nVĀRDNĪCĀ NAV (tabulā dzelteni)\n" + ", ".join(res.get("unk", [])))
    save_json(res, d)
    vegas_eksports.write(res, d)
    try:
        vegas_eksports.veg(res, d, new=False)
    except (OSError, ValueError, KeyError) as e:
        W("vegas_kluda.txt", f"VEGAS projektu neizdevās izveidot: {e}")
    return d


if __name__ == "__main__":
    import time
    t = time.time()
    last = [""]

    def pr(a, x, _):
        if a != last[0]:
            print(f"{time.time() - t:6.1f}s {a}", flush=True)
            last[0] = a
    r = Engine().process(sys.argv[1], pr)
    print("Saglabāts:", save(r), "|", r["device"], f"| audio {r['duration']:.0f}s, kopā {time.time() - t:.0f}s")
    print((save(r) / "rakstvietas.txt").read_text(encoding="utf-8-sig"))
