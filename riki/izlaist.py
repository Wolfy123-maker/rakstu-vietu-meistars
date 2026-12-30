"""Jaunas versijas izlaišana GitHub (tam, kurš izstrādā programmu).

Lietošana (no mapes, kurā ir app un .git):
    python riki/izlaist.py "Kas mainīts šajā versijā"

    python riki/izlaist.py --ja "Kas mainīts"      (bez jautājuma "Publicēt?")

Ko dara:
  0. pārbauda programmu (sintakse, rakstuvietu atpazīšanas piemēri); ja kas neiziet, neko nepublicē;
  1. izvēlas versijas numuru pēc datuma: 2026.12.15.1 (ja šodien jau bija - .2, .3 ...);
  2. ieraksta to app/versija.json;
  3. saglabā mapi app failā dist/app.zip (bez __pycache__);
  4. parāda, kuri faili mainīti, un pajautā; publicē tikai mapes app un riki un aprakstus (nevis visu mapi);
  5. git commit + tag + push un izveido GitHub laidienu ar app.zip (vajag gh, pieslēgtu ar "gh auth login").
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


PUBLISKS = ("app", "riki", "README.md", "LASI_MANI.txt", ".gitignore", "Instrukcija - Rakstu vietu meistars.docx")


def checks():
    """Pārbaudes pirms publicēšanas: slikts laidiens aiziet visiem lietotājiem. -> kļūdu saraksts."""
    import ast
    bad = []
    for x in sorted(APP.glob("*.py")) + sorted((ROOT / "riki").glob("*.py")):
        try:
            ast.parse(x.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, ValueError) as e:
            bad.append(f"{x.name}: {e}")
    for need in ("main.py", "engine.py", "veidne_2026.veg", "palidziba.html", "logo.ico"):
        if not (APP / need).is_file():
            bad.append(f"trūkst app/{need}")
    t = ROOT / "riki" / "parbaudi_rakstuvietas.py"
    if t.is_file():
        r = subprocess.run([sys.executable, "-X", "utf8", str(t), str(APP)], capture_output=True, text=True, encoding="utf-8")
        print((r.stdout.strip().splitlines() or ["(rakstuvietu pārbaude neko neizdrukāja)"])[-1])
        if r.returncode:
            bad.append("rakstuvietu atpazīšanas pārbaude:\n" + (r.stdout + r.stderr)[-1500:])
    else:
        bad.append("nav riki/parbaudi_rakstuvietas.py")
    return bad


def main():
    args = [a for a in sys.argv[1:] if a != "--ja"]
    notes = " ".join(args).strip() or "Labojumi un uzlabojumi."
    bad = checks()
    if bad:
        sys.exit("NEPUBLICĒJU, pārbaudes neiziet:\n  " + "\n  ".join(bad))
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
    run("git", "add", "--", *[p for p in PUBLISKS if (ROOT / p).exists()])       # tikai publicējamais, nevis viss mapē esošais
    files = run("git", "diff", "--cached", "--name-status")
    print(f"Versija {ver}. Mainītie faili:\n" + (files or "(nav izmaiņu)"))
    if "--ja" not in sys.argv and input("Publicēt? (j/n) ").strip().lower() not in ("j", "ja", "jā", "y"):
        run("git", "reset", "-q")
        run("git", "checkout", "--", "app/versija.json")
        sys.exit("Atcelts, nekas nav publicēts.")
    if files:
        run("git", "commit", "-m", f"Versija {ver}\n\n{notes}" + (f"\n\n{os.environ['IZLAIST_PIEZIME']}" if os.environ.get("IZLAIST_PIEZIME") else ""))
    run("git", "tag", f"v{ver}")
    run("git", "push", "origin", "HEAD", "--tags")
    run("gh", "release", "create", f"v{ver}", str(z), "--title", f"Versija {ver}", "--notes", notes)
    print(f"Izlaista versija {ver} ({z.stat().st_size / 1e6:.2f} MB): https://github.com/{repo}/releases/tag/v{ver}")


if __name__ == "__main__":
    main()
