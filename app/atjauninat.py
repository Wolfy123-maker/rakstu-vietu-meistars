"""Jaunākās versijas pārbaude GitHub (publisks repozitorijs, bez paroles).

Versija un repozitorijs ir failā versija.json (to raksta laidiena skripts riki/izlaist.py).
Laidienā ir viens fails app.zip: tajā ir tikai mape app. Modeļi, Python un Bībeles teksti nemainās.
"""
import json, os, re, ssl, subprocess, urllib.error, urllib.request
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


CURL = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "curl.exe"


def fetch(url, dest=None, timeout=60, headers=UA):
    """GET: -> bytes (vai ieraksta dest). Ja Python neuzticas sertifikātam (Windows saknes sertifikāts vēl nav ielādēts),
    mēģina ar Windows curl.exe, kas sertifikātus pārbauda ar pašu Windows."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
            data = r.read()
    except urllib.error.URLError as e:
        if not isinstance(getattr(e, "reason", None), ssl.SSLError) or not CURL.exists():
            raise
        cmd = [str(CURL), "-sSfL", "--max-time", str(timeout)] + sum((["-H", f"{k}: {v}"] for k, v in headers.items()), [])
        r = subprocess.run(cmd + [url], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode:
            raise RuntimeError(r.stderr.decode("utf-8", "replace").strip() or f"curl {r.returncode}") from e
        data = r.stdout
    if dest:
        Path(dest).write_bytes(data)
    return data


def latest(timeout=15):
    """Jaunākais laidiens: {"versija", "apraksts", "url" (app.zip), "izmers", "lapa"}. Kļūda -> izņēmums."""
    repo = info().get("repo")
    if not repo:
        raise RuntimeError("versija.json nav norādīts GitHub repozitorijs")
    return parse(json.loads(fetch(api_url(), timeout=timeout)))


def api_url():
    return f"https://api.github.com/repos/{info().get('repo')}/releases/latest"


def parse(d):
    """GitHub atbilde (dict) -> laidiens."""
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
    fetch(rel["url"], dest, timeout, {"User-Agent": UA["User-Agent"]})
    if Path(dest).stat().st_size != rel["izmers"]:
        raise RuntimeError("lejupielāde nepilnīga")
    return Path(dest)


def swap_script(root, pid, old, start):
    """Windows skripts, kas pēc programmas aizvēršanās nomaina mapi app ar app_jauns.
    Ja kāds solis neizdodas, vecā mape app tiek atlikta atpakaļ, un programma startē ar veco versiju."""
    sysdir = "%SystemRoot%\\System32\\"
    return ("@echo off\r\nchcp 65001 >nul\r\n"
            f":w\r\n{sysdir}tasklist.exe /FI \"PID eq {pid}\" | {sysdir}find.exe \"{pid}\" >nul && ({sysdir}PING.EXE -n 2 127.0.0.1 >nul & goto w)\r\n"
            f'cd /d "{root}"\r\n'
            "set N=0\r\n"
            f":a\r\nrename app {old}\r\n"                                   # mape vēl aizņemta: mēģina līdz 10 reizēm
            f"if exist app (set /a N+=1 & if %N% LSS 10 ({sysdir}PING.EXE -n 2 127.0.0.1 >nul & goto a))\r\n"
            "if exist app goto fail\r\n"
            "rename app_jauns app\r\n"
            f"if not exist app\\main.py (if exist app rename app app_bojats_{old[11:]}) & rename {old} app & goto fail\r\n"
            "echo ok> atjauninasana.txt\r\ngoto run\r\n"
            ":fail\r\necho neizdevas> atjauninasana.txt\r\n"
            f":run\r\n{start}\r\n")

