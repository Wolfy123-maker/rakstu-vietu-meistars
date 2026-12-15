"""Jaunas versijas izlaišana GitHub (tam, kurš izstrādā programmu).

Lietošana (no mapes, kurā ir app un .git):
    python riki/izlaist.py "Kas mainīts šajā versijā"

Ko dara:
  1. izvēlas versijas numuru pēc datuma: 2026.12.15.1 (ja šodien jau bija - .2, .3 ...);
  2. ieraksta to app/versija.json;
  3. saglabā mapi app failā dist/app.zip (bez __pycache__);
  4. git commit + tag + push un izveido GitHub laidienu ar app.zip (vajag gh, pieslēgtu ar "gh auth login").
Programmās citos datoros: Iestatījumi -> Atjaunināšana -> Pārbaudīt internetā.
"""
import json, os, subprocess, sys, time, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"


def run(*a, check=True):
    r = subprocess.run(a, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode:
        sys.exit(f"Kļūda: {' '.join(a)}\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def main():
    notes = " ".join(sys.argv[1:]).strip() or "Labojumi un uzlabojumi."
    url = run("git", "remote", "get-url", "origin")
    repo = url.rstrip("/").removesuffix(".git").split("github.com")[-1].lstrip(":/")
    tags = set(run("git", "tag", "--list").split())
    day, n = time.strftime("%Y.%m.%d"), 1
    while f"v{day}.{n}" in tags:
        n += 1
    ver = f"{day}.{n}"
    (APP / "versija.json").write_text(json.dumps({"versija": ver, "repo": repo}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    z = dist / "app.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        for x in sorted(APP.rglob("*")):
            if x.is_file() and "__pycache__" not in x.parts and x.suffix != ".pyc":
                f.write(x, "app/" + x.relative_to(APP).as_posix())
    run("git", "add", "-A")
    if run("git", "status", "--porcelain"):
        run("git", "commit", "-m", f"Versija {ver}\n\n{notes}" + (f"\n\n{os.environ['IZLAIST_PIEZIME']}" if os.environ.get("IZLAIST_PIEZIME") else ""))
    run("git", "tag", f"v{ver}")
    run("git", "push", "origin", "HEAD", "--tags")
    run("gh", "release", "create", f"v{ver}", str(z), "--title", f"Versija {ver}", "--notes", notes)
    print(f"Izlaista versija {ver} ({z.stat().st_size / 1e6:.2f} MB): https://github.com/{repo}/releases/tag/v{ver}")


if __name__ == "__main__":
    main()
