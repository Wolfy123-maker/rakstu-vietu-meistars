"""Loga pārbaude bez ekrāna:  python testi/logs.py <mape ar tests.slav> [attēls.png]"""
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
D = Path(sys.argv[1])
os.environ.setdefault("SLAV_DATI", str(D / "dati"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
import main, modelis as M

app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(main.STYLE)
w = main.Main()
w.load(D / "tests.slav")
w.resize(1500, 900)
w.show()
P = w.proj
assert P.sections and w.player.master is not None and w.tl.peaks is not None
s = next(i for i, x in enumerate(P.sections) if x["kind"] == "song")
sec = P.sections[s]
n0 = len(sec["shots"])
w.tl.fit(sec["a"], sec["b"])
h = sec["shots"][3]
w.player.seek((h["a"] + h["b"]) // 2)
w.select(s, 3)
old = h["cam"]
new = next(i for i in range(len(P.cams)) if i != old)
w.set_cam(new)
assert h["cam"] == new and sec["manual"]
w.split()
assert len(sec["shots"]) == n0 + 1
w.remove_shot()
assert len(sec["shots"]) == n0
w.do_undo(), w.do_undo(), w.do_undo()
assert P.sections[s]["shots"][3]["cam"] == old
w.do_redo()
sec = P.sections[s]
before = [(x["a"], x["cam"]) for x in sec["shots"]]
w.variant(s)
assert [(x["a"], x["cam"]) for x in P.sections[s]["shots"]] != before, "cits variants neatšķiras"
w.set_style(s, 2)
assert "lēnā" in P.sections[s]["info"]
a = P.sections[s]["a"]
w.set_bounds(s, a + 50, P.sections[s]["b"])
assert P.sections[s]["shots"][0]["a"] == a + 50
w.do_undo() if False else None
# pele uz laika līnijas: griezuma pavilkšana
sh = P.sections[s]["shots"]
x = int(w.tl.X(sh[2]["a"]))
y = w.tl.R + w.tl.S + 20
QTest.mousePress(w.tl, Qt.LeftButton, pos=QPoint(x, y))
QTest.mouseMove(w.tl, QPoint(x + 12, y))
QTest.mouseRelease(w.tl, Qt.LeftButton, pos=QPoint(x + 12, y))
assert all(p["b"] == q["a"] for p, q in zip(sh, sh[1:]))
# atskaņošana: bez skaņas ierīces jāiet pēc pulksteņa
w.player.seek(sh[1]["a"] - 20)
f0 = w.player.f
w.player.play()
QTest.qWait(1200)
w.player.pause()
print("atskaņoti kadri 1,2 s:", w.player.f - f0)
assert 20 <= w.player.f - f0 <= 36
w.select(s, 2)
w.player.seek(sh[2]["a"] + 3)
QTest.qWait(600)
assert any(v is not None for v in w.tiles.im.values()), "nav sīkbilžu"
if len(sys.argv) > 2:
    w.grab().save(sys.argv[2])
    w.b916.click()
    w.grab().save(sys.argv[2].replace(".png", "_916.png"))
w.close()
print("logs: KĀRTĪBĀ")
