"""Latviešu vārdnīca (Hunspell .aff/.dic): vai vārds ir pareizs. Bez ārējām bibliotēkām."""
import re
from collections import defaultdict
from bible import ROOT

D = ROOT / "models" / "llm" / "dict"


class Dictionary:
    def __init__(self):
        def read(p):
            raw = p.read_bytes()
            try:
                return raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                return raw.decode("cp1257")
        aff = read(D / "lv_LV.aff")
        self.sfx, self.pfx, cross = defaultdict(list), defaultdict(list), {}
        for ln in aff.splitlines():
            p = ln.split("#")[0].split()
            if len(p) < 4 or p[0] not in ("SFX", "PFX"):
                continue
            if len(p) == 4 and p[2] in "YN" and p[3].isdigit():
                cross[p[0], p[1]] = p[2] == "Y"
                continue
            if len(p) < 5:
                continue
            strip = "" if p[2] == "0" else p[2]
            add, _, cont = p[3].partition("/")
            add = "" if add == "0" else add
            cond = re.compile(("^" + p[4]) if p[0] == "PFX" else (p[4] + "$"))
            (self.sfx if p[0] == "SFX" else self.pfx)[add].append((p[1], strip, cond, cross.get((p[0], p[1]), False), set(cont)))
        self.dic = defaultdict(set)
        for ln in read(D / "lv_LV.dic").splitlines()[1:]:
            w, _, f = ln.split()[0].partition("/") if ln.split() else ("", "", "")
            if w:
                self.dic[w] |= set(f) | {""}
        self.ms, self.mp = max(map(len, self.sfx), default=0), max(map(len, self.pfx), default=0)
        self.memo = {}

    def _form(self, w, flag=None, depth=2):
        """Vai w ir vārds vai tā forma (un vai tam der karogs `flag`)."""
        if w in self.dic and (flag is None and not ("{" in self.dic[w] and len(w) < 2) or flag in self.dic[w]):
            return True
        if depth == 0:
            return False
        for k in range(0, min(self.ms, len(w) - 1) + 1):
            for f, strip, cond, _, cont in self.sfx.get(w[len(w) - k:] if k else "", ()):
                st = w[:len(w) - k] + strip
                if (flag is None or flag in cont) and cond.search(st) and (k or strip) and self._form(st, f, depth - 1):
                    return True
        return False

    def _one(self, w):
        if self._form(w):
            return True
        for k in range(1, min(self.mp, len(w) - 2) + 1):
            for f, strip, cond, _, cont in self.pfx.get(w[:k], ()):
                r = strip + w[k:]
                if cond.search(r) and (self._form(r, f) or self._form(r)):
                    return True
        return False

    def __call__(self, w):
        if w not in self.memo:
            c = w.lower()
            self.memo[w] = not c.isalpha() or self._one(c) or self._one(c[:1].upper() + c[1:])
        return self.memo[w]
