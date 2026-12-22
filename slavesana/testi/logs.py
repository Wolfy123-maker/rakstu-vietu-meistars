"""Loga pārbaude bez ekrāna:  python testi/logs.py <mape ar tests.slav> [attēls.png]"""
import os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
D = Path(sys.argv[1])
os.environ.setdefault("SLAV_DATI", str(D / "dati"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
import main, modelis as M, riki

(D / "dati" / "iestatijumi.json").unlink(missing_ok=True)   # iepriekšējās reizes iestatījumi netraucē
app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(main.STYLE.replace("KEKSIS", main.skats.tick()))
w = main.Main()
scr = w.screen().availableGeometry()
print("ekrāns", scr.width(), "x", scr.height(), "- loga sākuma izmērs", w.width(), "x", w.height())
assert w.width() <= scr.width() and w.height() <= scr.height(), "logs nedrīkst būt lielāks par ekrānu"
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
# rīku josla zem attēla: atzīmēt, izgriezt, atjaunot, atsaukt
assert set(w.tools) == {"prev", "play", "next", "split", "remove", "in", "out", "cut", "trim_a", "trim_b", "undo", "redo"}
assert all(b.toolTip() and not b.icon().isNull() and b.focusPolicy() == Qt.NoFocus and b.toolButtonStyle() == Qt.ToolButtonTextUnderIcon for b in w.tools.values())
on = lambda k: w.act[k].isEnabled()
sec, T = P.sections[s], w.tl
sh, nu = sec["shots"], len(w.undo)
m0, m1 = sh[4]["a"] + 7, sh[6]["a"] + 9
assert on("in") and on("out") and not on("cut") and not on("restore") and not on("unmark") and on("undo")
w.player.seek(m0)
w.activateWindow()
QTest.keyClick(w, Qt.Key_I)                                # taustiņš I = sākums
if T.mark[0] is None:
    print("(taustiņi bez ekrāna nestrādā: spiežu pogu)")
    w.tools["in"].click()
assert T.mark == [m0, None] and not on("cut") and on("unmark")
w.player.seek(m1)
w.tools["out"].click()
assert T.mark == [m0, m1] and on("cut")
w.player.seek(m0 - 30)
w.act["out"].trigger()                                     # beigas pirms sākuma: paliek tikai jaunā atzīme
assert T.mark == [None, m0 - 30]
w.act["unmark"].trigger()
assert T.mark == [None, None]
w.player.seek(m0), w.act["in"].trigger(), w.player.seek(m1), w.act["out"].trigger()
w.grab().save(sys.argv[2].replace(".png", "_atzime.png")) if len(sys.argv) > 2 else None
w.tools["cut"].click()
assert sec["skip"] == [[m0, m1]] and T.mark == [None, None] and len(w.undo) == nu + 1 and not on("cut")
assert w.player.f == m0 - 1 and M.kept(sec) == [(sec["a"], m0), (m1, sec["b"])]
assert "izgriezts" in w.secs.itemAt(s).widget().findChildren(main.QLabel)[0].text()
# atskaņošana pārlec pāri izgrieztajam
w.player.seek(m0 - 8)
w.player.play()
QTest.qWait(1000)
w.player.pause()
print("atskaņošana pāri izgrieztajam:", m0 - 8, "->", w.player.f, "izgriezts", (m0, m1))
assert m1 + 5 <= w.player.f <= m1 + 26
w.player.seek(m0 - 1), w.step(1)                           # arī pa kadram
assert w.player.f == m1
w.step(-1)
assert w.player.f == m0 - 1
w.jump(1)
assert w.player.f == m1, "nākamais griezums = vieta aiz izgrieztā"
# klikšķis uz izgrieztās vietas: var iekļūt un atjaunot
x, y = int((T.X(m0) + T.X(m1)) / 2), T.height() - 12
QTest.mouseClick(T, Qt.LeftButton, pos=QPoint(x, y))
assert T.skip_sel == (s, 0) and w.sel is None and m0 <= w.player.f < m1 and on("restore") and not on("trim_a") and not on("trim_b") and not on("split")
assert any(isinstance(b, main.QPushButton) and "Atjaunot" in b.text() for b in (w.shot.itemAt(i).widget() for i in range(w.shot.count())))
QTest.qWait(50)
w.grab().save(sys.argv[2].replace(".png", "_izgriezts.png")) if len(sys.argv) > 2 else None
w.player.play()                                            # no izgrieztās vietas: uzreiz uz tās beigām
assert w.player.f == m1
w.player.pause()
names = [a.text() for a in w.tl_menu().actions() if not a.isSeparator()]
print("izvēlne:", names)
assert "Izgriezt atzīmēto" in names and "Atjaunot izgriezto" in names and "Sagriezt šeit" in names
shown = []                                                 # labais klikšķis atver izvēlni šajā vietā
QTimer.singleShot(300, lambda: (shown.append(app.activePopupWidget()), shown[0] and shown[0].close()))
QTest.mouseClick(T, Qt.RightButton, pos=QPoint(x, y))
assert shown and isinstance(shown[0], main.QMenu), "labā klikšķa izvēlne neatvērās"
# malas pavilkšana skaņas joslā
QTest.mousePress(T, Qt.LeftButton, pos=QPoint(int(T.X(m1)), y))
QTest.mouseMove(T, QPoint(int(T.X(m1)) + 15, y))
QTest.mouseRelease(T, Qt.LeftButton, pos=QPoint(int(T.X(m1)) + 15, y))
m2 = sec["skip"][0][1]
print("izgriezuma beigas pavilktas:", m1, "->", m2)
assert m2 > m1 and sec["skip"][0][0] == m0
w.do_undo()
sec = P.sections[s]
assert sec["skip"] == [[m0, m1]]
QTest.mouseClick(T, Qt.LeftButton, pos=QPoint(x, y))
w.restore()
assert sec["skip"] == [] and not on("restore")
w.do_undo()
sec = P.sections[s]
assert sec["skip"] == [[m0, m1]]
w.do_undo()                                                # atsauc izgriešanu: atzīmes ir atpakaļ
sec = P.sections[s]
assert M.skips(sec) == [] and T.mark == [m0, m1] and on("cut")
w.do_redo()
sec = P.sections[s]
assert sec["skip"] == [[m0, m1]] and T.mark == [None, None]
# nogriezt sākumu / beigas, vairākas dziesmas reizē
a, b = sec["a"], sec["b"]
w.player.seek(a + 100), w.tools["trim_a"].click()
assert sec["skip"][0] == [a, a + 100] and w.player.f == a + 100 and not on("trim_a") and on("trim_b")
assert "sākums nogriezts" in w.status.text(), w.status.text()
w.player.seek(b - 80), w.act["trim_b"].trigger()
assert sec["skip"] == [[a, a + 100], [m0, m1], [b - 80, b]] and w.player.f == b - 81
if s + 1 < len(P.sections):                                # atzīme pāri divu posmu robežai: katrā izgriež savu daļu
    nx = P.sections[s + 1]
    w.player.seek(b - 120), w.act["in"].trigger(), w.player.seek(nx["a"] + 40), w.act["out"].trigger(), w.act["cut"].trigger()
    assert sec["skip"][-1] == [b - 120, b] and nx["skip"] == [[nx["a"], nx["a"] + 40]], (sec["skip"], nx["skip"])
# izgriezumi paliek pēc cita varianta, stila maiņas, robežu maiņas un sadalīšanas
keep = [list(r) for r in sec["skip"]]
w.variant(s)
assert P.sections[s]["skip"] == keep and P.sections[s]["shots"]
w.set_bounds(s, a + 50, b - 100)
sec = P.sections[s]
assert sec["skip"] == [[a + 50, a + 100], [m0, m1], [b - 120, b - 100]], sec["skip"]
mid = (m1 + b) // 2
w.player.seek(mid)
w.split_song(s)
assert P.sections[s]["skip"] == [[a + 50, a + 100], [m0, m1]] and P.sections[s + 1]["skip"] == [[b - 120, b - 100]]
w.do_undo()
w.restore_all(s)
assert P.sections[s]["skip"] == []
# vadība: efektu grupa, griezumu temps, efektu stiprums, cik bieži rādīt kameru - samontētais mainās uzreiz
QTest.qWait(450)
assert not w.fxopen and w.fxbox.isHidden() and "ieslēgti" in w.fxbtn.text() and w.fxbtn.text().startswith("▸")
w.fxbtn.click()
assert w.fxopen and not w.fxbox.isHidden() and w.fxbtn.text().startswith("▾")
assert set(w.fx) == {k for k, *_ in main.FX} | {"smart"} and len(w.freqs) == len(P.cams) and w.fx["smart"].isEnabled()
assert all(c.toolTip() for c in [w.tempo, w.amt, w.backs, w.strict, w.mode, w.fxbtn, *w.fx.values(), *w.freqs])
shots = lambda: sum(len(x["shots"]) for x in P.sections)
snap = lambda: [(x["a"], x["b"], x["cam"], x["fx"]) for y in P.sections for x in y["shots"]]
share = lambda ci: sum(x["b"] - x["a"] for y in P.sections for x in y["shots"] if x["cam"] == ci) / sum(y["b"] - y["a"] for y in P.sections)


def wait(ms):
    """Gaida, ļaujot strādāt arī fona pavedienam (QTest.qWait to bremzē)."""
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


settle = lambda: (wait(450), [wait(50) for _ in range(400) if w.busy])
w.reedit()
base, n0, nu = snap(), shots(), len(w.undo)
w.reedit()
assert snap() == base and len(w.undo) == nu + 1, "tie paši iestatījumi: tā pati montāža"
w.tempo.setValue(80), w.tempo.setValue(100)                # slīdnis: pārmontē vienreiz, kad apstājas
settle()
n1 = shots()
print("griezumu temps: kadri", n0, "->", n1, "(ātrāk)")
assert P.set["tempo"] == 1.0 and n1 > 1.2 * n0 and len(w.undo) == nu + 2 and "pielāgota" in w.status.text()
w.do_undo()
assert snap() == base
w.tempo.setValue(0)
settle()
print("griezumu temps: kadri", n0, "->", shots(), "(mierīgāk)")
assert shots() < .85 * n0
P.sections[s]["manual"] = True                             # ar roku labota dziesma paliek neskarta
mine = [dict(x) for x in P.sections[s]["shots"]]
w.tempo.setValue(50)
settle()
assert P.sections[s]["shots"] == mine and "Ar roku labotās (1)" in w.status.text() and shots() != n0
P.sections[s]["manual"] = False
w.reedit()
assert snap() == base, "atpakaļ pie parastā tempa: tā pati montāža"
main.INSTANT = 0                                           # daudz dziesmu: pārmontē fonā
fx0 = sum(bool(x[3]) for x in snap())
w.amt.setCurrentIndex(2), w.amt.activated.emit(2)
wait(330)
was = w.busy
settle()
fx2 = sum(bool(x[3]) for x in snap())
print("efektu stiprums: kadri ar kustību", fx0, "->", fx2, "(izteikti)")
print("fonā:", was, "-", w.status.text())
assert P.set["fx_amt"] == 2 and not w.busy and fx2 > fx0 and "pielāgota" in w.status.text() and main.riki.load_prefs()["set"]["fx_amt"] == 2
main.INSTANT = 600
assert w.tempo.isEnabled() and w.mode.isEnabled() and not T.locked
w.amt.setCurrentIndex(1), w.amt.activated.emit(1)
settle()
assert snap() == base
# "Kadri no aizmugures": slēdzis ir, saglabājas, pārmontē uzreiz; ar izdomātiem cilvēkiem zāles kamera ir "no aizmugures"
import numpy as np
ci = next(i for i, c in enumerate(P.cams) if c.role == M.HALL)
assert w.backs.count() == 3 and w.backs.currentData() == 1 and P.set["backs"] == 1 and w.backs.toolTip() and "backs" in main.EDIT
real = main.video.people


def people(proj, cam, S, E):
    sg = cam.segs[0]
    t = np.arange(max(S, sg.start), min(E, sg.end), 1.92)
    n, p = np.full((len(t), 2), (2, 1), np.int16), np.zeros((len(t), main.video.PK, 6), np.float32)
    p[:, 0] = (.3, .2, .25, .7, main.video.BACK if proj.cams.index(cam) == ci else main.video.FRONT, .9)
    return t, n, p


main.video.people = people
# kamēr projektam cilvēki vēl nav meklēti (piem., projekts no iepriekšējās versijas), slēdzis neizliekas, ka kaut ko izdarījis
has, main.video.has_people = main.video.has_people, lambda proj: False
before, nu = snap(), len(w.undo)
w.backs.setCurrentIndex(0), w.backs.activated.emit(0)
settle()
assert P.set["backs"] == 0 and snap() == before and len(w.undo) == nu and "jāspiež “Montēt”" in w.status.text(), w.status.text()
w.backs.setCurrentIndex(1), w.backs.activated.emit(1)
main.video.has_people = lambda proj: True
assert has(P) in (True, False) and P.set["backs"] == 1
# bez "Gudrās kadrēšanas" slēdzis ir pelēks un pasaka, kāpēc
w.fx["smart"].setChecked(False)
assert not w.backs.isEnabled() and "Šobrīd nedarbojas" in w.backs.toolTip() and "Gudrā kadrēšana" in w.backs.toolTip()
w.fx["smart"].setChecked(True)
settle()
assert w.backs.isEnabled() and "Šobrīd" not in w.backs.toolTip() and snap() != before
w.reedit()
b1 = share(ci)
w.backs.setCurrentIndex(0), w.backs.activated.emit(0)
settle()
b0, tip = share(ci), next(x for x in P.sections if x["kind"] == "song")["cams"][str(ci)]
assert P.set["backs"] == 0 and b0 == 0 and "pielāgota" in w.status.text() and main.riki.load_prefs()["set"]["backs"] == 0
w.backs.setCurrentIndex(2), w.backs.activated.emit(2)
settle()
print(f"kadri no aizmugures “{P.cams[ci].name}”: nerādīt {b0:.0%}, reti {b1:.0%}, normāli {share(ci):.0%}; par kameru: {tip}")
assert 0 < b1 < share(ci) and "galvenokārt rāda cilvēkus no aizmugures" in tip
w.fill_cams(), w.fill_sections()
lab = [x.text() for x in w.cams.itemAt(ci).widget().findChildren(main.QLabel)]
assert any("rāda no aizmugures" in x for x in lab) and not any("aizmugures" in x.text() for x in w.cams.itemAt(0).widget().findChildren(main.QLabel))
assert any("no aizmugures" in x.toolTip() for x in w.secs.itemAt(s).widget().findChildren(main.QLabel)), "dziesmas rindā redzams, ko programma secinājusi"
main.video.people = real
w.backs.setCurrentIndex(1), w.backs.activated.emit(1)
settle()
w.fill_cams()
assert snap() == base and P.set["backs"] == 1, "bez cilvēku mērījumiem un ar “Reti”: tā pati montāža"
main.video.has_people = has
# poga "Izlaist" ir redzama tikai, kamēr notiek izlaižams darbs (cilvēku meklēšana), un to aptur, pārējo neatceļot
def slow(progress, stop):
    stop.skippable = True
    for _ in range(300):
        progress(.5, "Gudrā kadrēšana: skatos, kur ir cilvēki, 1/9 minūtes")
        if stop.skip:
            stop.skippable = False
            return "izlaists"
        time.sleep(.02)


res = []
assert not w.bskip.isVisible() and w.bskip.toolTip()
w.run(slow, res.append, "Pārbaude")
wait(300)
assert w.busy and w.bskip.isVisible() and w.bcancel.isVisible()
w.bskip.click()
for _ in range(100):
    if not w.busy:
        break
    wait(50)
assert res == ["izlaists"] and not w.busy and not w.bskip.isVisible()
sh0 = share(ci)
w.freqs[ci].setCurrentIndex(0), w.freqs[ci].activated.emit(0)
settle()
sh1 = share(ci)
w.freqs[ci].setCurrentIndex(2), w.freqs[ci].activated.emit(2)
settle()
print(f"cik bieži rādīt “{P.cams[ci].name}”: retāk {sh1:.0%}, normāli {sh0:.0%}, biežāk {share(ci):.0%}")
assert P.cams[ci].freq == 2 and sh1 < sh0 < share(ci)
# kameras maiņa notīra iepriekšējās kameras sejas vietu; jaunie efekti ir sarakstā
sec = P.sections[s]
i = next(i for i, x in enumerate(sec["shots"]) if x["b"] - x["a"] > 40 and i)
h = sec["shots"][i]
old = h["cam"]
new = next(k for k in range(len(P.cams)) if k != old)
h.update(fx="punch", px=.3, py=.3, cx=.3)
w.player.seek(h["a"] + 3), w.select(s, i)
T.repaint()
w.set_cam(new)
assert h["cam"] == new and h["px"] is None and h["py"] is None and h["cx"] is None and h["fx"] == "", h
h.update(fx="push", px=.3, py=.3)
w.set_cam(old)
assert h["cam"] == old and h["px"] is None and h["fx"] == "zoom_in"
kust = next(c for c in w.shot.itemAt(0).widget().findChildren(main.QComboBox) if c.findText("Pietuvinājums uz seju") >= 0)
assert all(kust.findText(t) >= 0 for t in M.EFFECTS.values()) and kust.toolTip()
kust.activated.emit(kust.findText("Tuvplāns uz seju"))
assert sec["shots"][i]["fx"] == "punch" and sec["manual"]
assert any("seja nav atrasta" in l.text() for k in range(w.shot.count()) for l in [w.shot.itemAt(k).widget()] if isinstance(l, main.QLabel))
# kamēr fonā notiek darbs, projektu mainīt nevar, un iestatījuma maiņa darba laikā nepazūd
def settle2():
    wait(450)
    for _ in range(600):
        if not (w.busy or w.again or w.soon.isActive()):
            break
        wait(50)


for x in P.sections:
    x["manual"] = False
real_edit, main.INSTANT = main.montaza.edit_section, 0
main.montaza.edit_section = lambda *a, **k: (time.sleep(.3), real_edit(*a, **k))[1]
rows = lambda lay: [lay.itemAt(k).widget() for k in range(lay.count()) if lay.itemAt(k).widget()]
w.tempo.setValue(100)
wait(380)
assert w.busy and T.locked and not any(c.isEnabled() for c in [w.tempo, w.mode, w.amt, w.backs, w.strict, w.fx["smart"], w.fxbox, *rows(w.cams), *rows(w.secs)])
nsec, names = len(P.sections), [x["name"] for x in P.sections]
w.del_song(s), w.split_song(s), w.set_style(s, 3), w.del_cam(1), w.first_cam(1), w.add_song()
assert len(P.sections) == nsec and [x["name"] for x in P.sections] == names and len(P.cams) == 3 and "Pagaidi" in w.status.text()
T.fit(P.sections[s]["a"], P.sections[s]["b"])
cx = int(T.X(P.sections[s]["shots"][2]["a"]))
QTest.mousePress(T, Qt.LeftButton, pos=QPoint(cx, T.R + T.S + 20))
assert T.drag == ("seek",), "griezumu darba laikā pavilkt nevar"
QTest.mouseRelease(T, Qt.LeftButton, pos=QPoint(cx, T.R + T.S + 20))
w.setting("tempo", 0.0)                                    # maiņa, kas tomēr notiek darba laikā (slīdnis vēl bija rokā)
wait(380)
assert w.busy and w.again
settle2()
got = snap()
assert not w.busy and not w.again and P.set["tempo"] == 0 and w.tempo.isEnabled() and not T.locked and all(c.isEnabled() for c in [*rows(w.cams), *rows(w.secs)])
w.reedit()
settle2()
print("maiņa darba laikā: kadri", shots(), "- tāpat kā pilnā pārmontēšanā ar šo tempu:", snap() == got)
assert snap() == got, "darba laikā mainīts iestatījums nav ņemts vērā"
main.montaza.edit_section, main.INSTANT = real_edit, 600
w.tempo.setValue(50)
settle2()
# izvēlēta izgriezta vieta: Delete un cipari neskar neredzamos kadrus tajā
sec = P.sections[s]
sh = sec["shots"]
T.fit(sec["a"], sec["b"])
a0, b0 = sh[3]["a"] + 5, sh[5]["a"] + 5
w.player.seek(a0), w.act["in"].trigger(), w.player.seek(b0), w.act["out"].trigger(), w.act["cut"].trigger()
sec = P.sections[s]
k = sec["skip"].index([a0, b0])
QTest.mouseClick(T, Qt.LeftButton, pos=QPoint(int((T.X(a0) + T.X(b0)) / 2), T.height() - 12))
assert T.skip_sel == (s, k) and w.sel is None and a0 <= w.player.f < b0 and not on("remove") and on("restore")
was = [dict(x) for x in sec["shots"]]
w.activateWindow()
QTest.keyClick(w, Qt.Key_Delete), QTest.keyClick(w, Qt.Key_2), QTest.keyClick(w, Qt.Key_3)
w.remove_shot(), w.set_cam(1), w.set_cam(2), w.tiles.picked.emit(0)
assert sec["shots"] == was and not sec.get("manual") and "izgriezta" in w.status.text(), "kadri izgrieztajā vietā nedrīkst mainīties"
w.restore()
assert [a0, b0] not in P.sections[s]["skip"]
# rakstīšana nosaukumā: Enter atdod taustiņus rīkiem; bultiņas skaitļa laukā maina skaitli
assert all(x.focusPolicy() == Qt.ClickFocus for x in (T, w.view, w.tiles))
e = w.secs.itemAt(s).widget().findChildren(main.QLineEdit)[0]
e.setFocus()
if app.focusWidget() is e:
    QTest.keyClicks(e, " X")
    QTest.keyClick(e, Qt.Key_Return)
    assert app.focusWidget() is not e and P.sections[s]["name"].endswith(" X"), "Enter nepabeidz rakstīšanu"
    e.setFocus()
    QTest.mouseClick(T, Qt.LeftButton, pos=QPoint(int(T.X(P.sections[s]["a"] + 200)), 8))
    assert app.focusWidget() is T, "klikšķis laika līnijā nepaņem taustiņus"
    print("nosaukuma lauks: Enter un klikšķis laika līnijā atdod taustiņus")
else:
    print("(bez ekrāna lauku nevar aktivizēt: fokusa pārbaude izlaista)")
sec = P.sections[s]
i = next((i for i, x in enumerate(sec["shots"]) if x["d"]), None)
if i is not None:
    w.player.seek(sec["shots"][i]["a"] + 20), w.select(s, i)
    sp = w.shot.itemAt(0).widget().findChildren(main.QSpinBox)[0]
    sp.setFocus()
    f0, d0 = w.player.f, sp.value()
    QTest.keyClick(sp, Qt.Key_Up)
    print("bultiņa uz augšu pārejas garuma laukā:", d0, "->", sp.value(), "; kursors", f0, "->", w.player.f)
    assert sp.value() == d0 + 1 and w.player.f == f0
    w.setFocus()
# izvēlētā kadra panelis nav platāks par vietu (garš kameras nosaukums, garākais efekta nosaukums)
P.cams[0].name = "Ļoti garš kameras nosaukums ar solistiem un kori"
i = next(i for i, x in enumerate(sec["shots"]) if i and x["cam"] == 0)
w.player.seek(sec["shots"][i]["a"] + 3), w.select(s, i)
wait(50)
need, room = w.right.area.widget().minimumSizeHint().width(), w.right.area.viewport().width()
print("labā paneļa saturs", need, "px, vieta", room, "px")
assert need <= room, "labais panelis ir platāks par savu vietu: mala būtu nogriezta"
P.cams[0].name = "1 kam solisti"
w.fill_shot()
# soļu pogas ir ārpus ritināmās daļas: redzamas arī mazā logā
w.resize(1366, 700)
wait(80)
for b in (w.bsync, w.bedit, w.bexp):
    y = b.mapTo(w, QPoint(0, b.height())).y()
    assert b.isVisible() and 0 < y <= w.height() and not isinstance(b.parent().parent(), main.QScrollArea) and b.toolTip(), (b.text(), y, w.height())
print("pogas mazā logā (1366x700) redzamas:", [b.text() for b in (w.bsync, w.bedit, w.bexp)])
w.resize(1500, 900)
wait(80)
# palīdzība: ritināms logs, kas ietilpst ekrānā
d = w.help(show=False)
txt = d.findChildren(main.QPlainTextEdit)[0]
print("palīdzības logs", d.width(), "x", d.height(), "-", len(txt.toPlainText()), "zīmes")
assert d.height() <= scr.height() and d.width() <= scr.width() and "DARBA GAITA" in txt.toPlainText() and txt.isReadOnly() and "kludas.txt" in txt.toPlainText()
assert any(b.text() == "Aizvērt" for b in d.findChildren(main.QPushButton))
d.deleteLater()
# kļūdas: pierakstītas žurnālā, un paziņojumā ir teikts, kur tas ir
riki.log_path().unlink(missing_ok=True)
said = []
crit, warn = main.QMessageBox.critical, main.QMessageBox.warning
main.QMessageBox.critical = main.QMessageBox.warning = staticmethod(lambda parent, title, text, *a: said.append(text))
hook, sys.excepthook = sys.excepthook, main.crash
try:
    QTimer.singleShot(0, lambda: [][1])                    # nenoķerta kļūda loga darbībā
    wait(150)
    log = riki.log_path().read_text(encoding="utf-8")
    assert "IndexError" in log and "Traceback" in log and len(said) == 1 and str(riki.log_path()) in said[0] and "negaidīta kļūda" in said[0], said
    main.crash(ValueError, ValueError("otra"), None)       # uzreiz pēc pirmās: žurnālā ir, otru paziņojumu nerāda
    assert "otra" in riki.log_path().read_text(encoding="utf-8") and len(said) == 1
    w.run(lambda progress, stop: {}["nav"], lambda _: None, "Pārbaude")      # kļūda fona darbā
    settle2()
    log = riki.log_path().read_text(encoding="utf-8")
    assert "KeyError" in log and len(said) == 2 and "Pārbaude neizdevās" in said[1] and str(riki.log_path()) in said[1] and not w.busy, said
finally:
    main.QMessageBox.critical, main.QMessageBox.warning, sys.excepthook = crit, warn, hook
print("kļūdu žurnāls:", riki.log_path(), "-", len(log.splitlines()), "rindas; paziņojums:", said[0].splitlines()[0])
assert any(a.text() == "Atvērt kļūdu žurnāla mapi" for a in w.menuBar().actions()[0].menu().actions())
# pagaidu failu tīrīšanai: sīkbilžu pavediens aizver visas mazās kopijas (Windows neizdzēš atvērtus failus)
if os.path.isdir("/proc/self/fd"):
    def held():
        out = []
        for f in os.listdir("/proc/self/fd"):
            try:
                out.append(os.readlink(f"/proc/self/fd/{f}"))
            except OSError:
                pass
        return [x for x in out if "kess" in x and x.endswith(".mp4")]
    w.player.seek(P.sections[s]["a"] + 300)
    wait(400)
    n = len(held())
    w.view.set_project(P)
    w.tiles.drop()
    print("atvērtas mazās kopijas:", n, "-> pēc aizvēršanas:", len(held()))
    assert n and not held()
    w.player.seek(P.sections[s]["a"] + 320)
    wait(500)
    assert any(v is not None for v in w.tiles.im.values()) and held(), "pēc aizvēršanas sīkbildēm jāstrādā atkal"
T.repaint(), w.view.repaint()
P.save(D / "ar_izgriezumiem.slav")
w.load(D / "ar_izgriezumiem.slav")
P = w.proj
assert T.mark == [None, None] and not w.undo
assert P.cams[ci].freq == 2 and w.freqs[ci].currentData() == 2 and w.tempo.value() == 50 and w.amt.currentData() == 1
P.set.update(tempo=.2, fx_amt=0, smart=False, backs=2)       # projekta iestatījumi pēc ielādes ir redzami slēdžos
P.save(D / "ar_izgriezumiem.slav")
w.load(D / "ar_izgriezumiem.slav")
P = w.proj
assert w.tempo.value() == 20 and w.amt.currentData() == 0 and not w.fx["smart"].isChecked() and w.backs.currentData() == 2
w.tempo.setValue(50), w.amt.setCurrentIndex(1), w.amt.activated.emit(1), w.fx["smart"].setChecked(True)       # nākamajai reizei: noklusējums
w.backs.setCurrentIndex(1), w.backs.activated.emit(1)
settle()
wait(100)
if len(sys.argv) > 2:
    w.grab().save(sys.argv[2].replace(".png", "_efekti.png"))
w.fxbtn.click()
assert not w.fxopen
wait(100)
if len(sys.argv) > 2:
    w.grab().save(sys.argv[2])
    w.b916.click()
    w.grab().save(sys.argv[2].replace(".png", "_916.png"))
w.close()
print("logs: KĀRTĪBĀ")
