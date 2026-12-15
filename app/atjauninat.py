"""Jaunākās versijas pārbaude GitHub (publisks repozitorijs, bez paroles).

Versija un repozitorijs ir failā versija.json (to raksta laidiena skripts riki/izlaist.py).
Laidienā ir viens fails app.zip: tajā ir tikai mape app. Modeļi, Python un Bībeles teksti nemainās.
"""
import json, re, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
UA = {"User-Agent": "RakstuVietuMeistars", "Accept": "application/vnd.github+json"}


def info():
    """{"versija": "2026.12.15.1" vai "izstrāde", "repo": "konts/nosaukums"}"""
    try:
        return json.loads((HERE / "versija.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"versija": "nezināma", "repo": ""}


def key(tag):
    """Versijas salīdzināšanai: "v2026.12.15.2" -> (2026, 12, 15, 2); nezināma -> ()."""
    return tuple(int(x) for x in re.findall(r"\d+", tag or ""))


def latest(timeout=15):
    """Jaunākais laidiens: {"versija", "apraksts", "url" (app.zip), "izmers", "lapa"}. Kļūda -> izņēmums."""
    repo = info().get("repo")
    if not repo:
        raise RuntimeError("versija.json nav norādīts GitHub repozitorijs")
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest", headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    asset = next((a for a in d.get("assets", []) if a["name"].lower().endswith(".zip")), None)
    if not asset:
        raise RuntimeError("laidienā nav app.zip faila")
    return {"versija": d["tag_name"].lstrip("v"), "apraksts": d.get("body") or "", "url": asset["browser_download_url"],
            "izmers": asset["size"], "lapa": d.get("html_url", "")}


def newer(rel):
    """Vai laidiens ir jaunāks par šo programmu? Izstrādes kopijai (bez numura) - nekad automātiski."""
    cur = key(info().get("versija"))
    return bool(cur) and key(rel["versija"]) > cur


def download(rel, dest, timeout=60):
    """Lejupielādē app.zip uz dest. -> dest."""
    req = urllib.request.Request(rel["url"], headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
        while True:
            b = r.read(1 << 16)
            if not b:
                break
            f.write(b)
    if Path(dest).stat().st_size != rel["izmers"]:
        raise RuntimeError("lejupielāde nepilnīga")
    return Path(dest)
