"""Uzbūvē Windows instalētāju (Inno Setup 7).

Palaišana (no repozitorija mapes):
    python riki\\buvet_instalatoru.py ["<pārnēsājamā mape>"]

Programmu (mapi app) ņem no šī repozitorija, bet Python, modeļus, Bībeles tekstus,
sagatavotos datus un .exe no pārnēsājamās mapes (noklusēti D:\\Rakstu_vietu_meistars v2).
Rezultāts: dist\\instalators\\Rakstu_vietu_meistars_instalators_<versija>.exe + .bin faili.
Visi faili jādod kopā vienā mapē.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "riki" / "instalators"
RT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"D:\Rakstu_vietu_meistars v2")
OUT = ROOT / "dist" / "instalators"


def iscc():
    for d in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
              Path(os.environ.get("ProgramFiles", "")), Path(os.environ.get("ProgramFiles(x86)", ""))):
        for name in ("Inno Setup 7", "Inno Setup 6"):
            p = d / name / "ISCC.exe"
            if p.exists():
                return p
    p = shutil.which("ISCC")
    if p:
        return Path(p)
    sys.exit("Nav atrasts Inno Setup (ISCC.exe). Uzstādi to no https://jrsoftware.org/isinfo.php")


def main():
    for need in ("python", "models/whisper-lv", "models/e5", "models/llm/gemma.gguf", "bible_src", "Rakstu vietu meistars.exe"):
        if not (RT / need).exists():
            sys.exit(f"Pārnēsājamajā mapē {RT} nav: {need}")
    versija = json.loads((ROOT / "app" / "versija.json").read_text(encoding="utf-8"))["versija"]
    tool = iscc()
    if not (HERE / "Latvian.isl").exists():
        subprocess.run([sys.executable, str(HERE / "_latviski.py"), str(tool.parent)], check=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob(f"Rakstu_vietu_meistars_instalators_{versija}*"):
        old.unlink()
    env = dict(os.environ)
    tmp = OUT / "_tmp"                                    # pagaidu faili tajā pašā diskā, ne C:
    tmp.mkdir(exist_ok=True)
    env["TEMP"] = env["TMP"] = str(tmp)
    cmd = [str(tool), "/Qp",
           f"/DAPP={ROOT / 'app'}", f"/DRT={RT}", f"/DVERSIJA={versija}", f"/DOUT={OUT}",
           str(HERE / "instalators.iss")]
    t = time.time()
    print("Būvē instalētāju", versija, "...", flush=True)
    r = subprocess.run(cmd, env=env)
    shutil.rmtree(tmp, ignore_errors=True)
    if r.returncode:
        sys.exit(f"ISCC beidzās ar kļūdu {r.returncode}")
    files = sorted(OUT.glob(f"Rakstu_vietu_meistars_instalators_{versija}*"))
    total = sum(f.stat().st_size for f in files)
    for f in files:
        print(f"  {f.name}  {f.stat().st_size / 1e9:.2f} GB")
    print(f"Gatavs {time.time() - t:.0f} s, kopā {total / 1e9:.2f} GB: {OUT}")


if __name__ == "__main__":
    main()
