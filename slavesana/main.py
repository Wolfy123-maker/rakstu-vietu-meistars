"""Slavēšanas meistars: automātiska vairāku kameru montāža bez VEGAS."""
import os, sys, traceback
from fractions import Fraction
from pathlib import Path
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton,
                               QScrollArea, QSlider, QSpinBox, QSplitter, QToolButton, QVBoxLayout, QWidget)
import modelis as M
import montaza, rendere, riki, skats, video

VIDEO = {".mp4", ".mov", ".mts", ".m2ts", ".mxf", ".avi", ".mkv", ".m4v", ".mpg", ".lrv", ".360"}
AUDIO = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".aif", ".aiff", ".wma"}
STYLE = """
* { font-size: 13px; } QMainWindow, QDialog, QScrollArea, QWidget#side { background: #14161a; color: #e6e8ec; }
QLabel { color: #e6e8ec; } QLabel#h { color: #8a909c; font-weight: 600; padding-top: 6px; } QLabel#dim { color: #8a909c; }
QPushButton, QToolButton, QComboBox, QLineEdit, QSpinBox { background: #262a32; color: #e6e8ec; border: 1px solid #30343d; border-radius: 5px; padding: 5px 9px; }
QPushButton:hover, QToolButton:hover { background: #30343d; } QPushButton:disabled, QToolButton:disabled, QComboBox:disabled { color: #5d6370; }
QPushButton#go { background: #e8a33d; color: #14161a; font-weight: 700; border: none; padding: 9px; } QPushButton#go:disabled { background: #6b5630; }
QLineEdit#flat { background: transparent; border: 1px solid transparent; padding: 3px; } QLineEdit#flat:focus { border-color: #e8a33d; background: #262a32; }
QCheckBox { color: #e6e8ec; spacing: 7px; } QFrame#row { background: #1d2026; border-radius: 6px; }
QProgressBar { background: #262a32; border: none; border-radius: 4px; height: 8px; } QProgressBar::chunk { background: #e8a33d; border-radius: 4px; }
QMenu { background: #1d2026; color: #e6e8ec; border: 1px solid #30343d; } QMenu::item:selected { background: #30343d; }
QComboBox QAbstractItemView { background: #1d2026; color: #e6e8ec; selection-background-color: #30343d; }
QSplitter::handle { background: #14161a; } QToolTip { background: #262a32; color: #e6e8ec; border: 1px solid #30343d; }
"""
FX = [("dissolves", "Maigas pārejas"), ("fade_black", "Ieeja un izeja no melna"), ("slow_zoom", "Lēns zoom garajos kadros"),
      ("hall_pan", "Lēna panorāma zāles kadros"), ("long_blend", "Ilgas pārklāšanās lēnajās dziesmās"), ("gopro", "GoPro kadriem dažāds izskats"),
      ("slowmo", "Palēnināti zāles kadri (lēnās dziesmas)"), ("flash", "Zibsnis piedziedājuma sākumā"), ("light", "Gaišās pārejas"),
      ("glow", "Maigs mirdzums"), ("contrast", "Maigs kontrasts un vinjete"), ("color", "Izlīdzināt kameru krāsas"), ("loud", "Izlīdzināt skaļumu (YouTube)")]


class Job(QThread):
    progress, ok, failed = Signal(float, str), Signal(object), Signal(str)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn, self.stop = fn, riki.Stop()

    def run(self):
        try:
            self.ok.emit(self.fn(lambda f, m: self.progress.emit(f, m), self.stop))
        except riki.Cancelled:
            self.failed.emit("")
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(str(e) or type(e).__name__)


def head(t):
    l = QLabel(t.upper())
    l.setObjectName("h")
    return l


def btn(text, fn, tip="", cls=QPushButton):
    b = cls()
    b.setText(text)
    b.clicked.connect(lambda: fn())
    b.setToolTip(tip)
    b.setFocusPolicy(Qt.NoFocus)
    return b


def combo(items, cur, fn, data=None):
    c = QComboBox()
    for i, t in enumerate(items):
        c.addItem(t, data[i] if data else i)
    c.setCurrentIndex(max(0, c.findData(cur)))
    c.activated.connect(lambda i: fn(c.itemData(i)))
    c.setFocusPolicy(Qt.NoFocus)
    return c


def clear(layout):
    while layout.count():
        it = layout.takeAt(0)
        if it.widget():
            it.widget().deleteLater()


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(riki.NAME)
        self.setAcceptDrops(True)
        self.resize(1500, 900)
        self.proj, self.job, self.undo, self.redo, self.sel, self.audio8 = M.Project(), None, [], [], None, None
        self.prefs = riki.load_prefs()
        self.proj.set.update({k: v for k, v in self.prefs.get("set", {}).items() if k in M.DEFAULTS})
        self.player = skats.Player(self.proj)
        self.view, self.tiles, self.tl = skats.Preview(self.player), skats.Tiles(self.player), skats.Timeline(self.player)
        self._build()
        self.player.moved.connect(self._moved)
        self.player.state.connect(lambda on: self.bplay.setText("⏸" if on else "▶"))
        self.tiles.picked.connect(self.set_cam)
        self.tl.seek.connect(self.player.seek)
        self.tl.before.connect(self.push)
        self.tl.selected.connect(self.select)
        self.tl.edited.connect(self.changed)
        self.tl.bounds.connect(self.set_bounds)
        self._keys()
        last = riki.data_dir() / "pedejais.slav"
        if last.exists():
            try:
                self.load(last, quiet=True)
            except Exception:
                traceback.print_exc()
        self.refresh()

    # ------------------------------------------------------------ logs
    def _build(self):
        def side(w):
            s = QScrollArea()
            s.setWidgetResizable(True)
            s.setFrameShape(QFrame.NoFrame)
            s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            s.setWidget(w)
            w.setObjectName("side")
            return s
        L = QWidget()
        l = QVBoxLayout(L)
        l.addWidget(head("1. Kameras"))
        self.cams = QVBoxLayout()
        self.cams.setSpacing(4)
        l.addLayout(self.cams)
        h = QHBoxLayout()
        h.addWidget(btn("+ Kamera…", self.add_cam, "Izvēlies vienas kameras failus. Var arī ievilkt logā failus vai mapi ar kameru mapēm."))
        h.addWidget(btn("+ Pults skaņa…", self.add_desk, "Skaņa no pults (WAV, MP3…). Var pielikt arī vēlāk: montāža paliek."))
        l.addLayout(h)
        self.desk = QLabel()
        self.desk.setObjectName("dim")
        self.desk.setWordWrap(True)
        l.addWidget(self.desk)
        self.bsync = btn("Sinhronizēt un atrast dziesmas", self.do_sync, "Saliek visas kameras pēc skaņas un atrod dziesmas")
        self.bsync.setObjectName("go")
        l.addWidget(self.bsync)
        l.addWidget(head("2. Montāža"))
        self.mode = combo(["Slavēšana (katra dziesma atsevišķi)", "Koncerts (viens garš video)"], self.proj.set["mode"], lambda v: self.setting("mode", v), ["slavesana", "koncerts"])
        l.addWidget(self.mode)
        h = QHBoxLayout()
        h.addWidget(QLabel("Stingrība pret kratīgiem kadriem"))
        self.strict = QSlider(Qt.Horizontal, minimum=0, maximum=100, value=int(self.proj.set["strict"] * 100))
        self.strict.valueChanged.connect(lambda v: self.setting("strict", v / 100))
        self.strict.setFocusPolicy(Qt.NoFocus)
        h.addWidget(self.strict)
        l.addLayout(h)
        self.fx = {}
        for k, t in FX:
            c = self.fx[k] = QCheckBox(t)
            c.setChecked(bool(self.proj.set[k]))
            c.setFocusPolicy(Qt.NoFocus)
            c.toggled.connect(lambda v, k=k: self.setting(k, v))
            l.addWidget(c)
        self.bedit = btn("Montēt", self.do_edit, "Sagatavo video, atmet kratīgos kadrus un samontē visas dziesmas mūzikas ritmā")
        self.bedit.setObjectName("go")
        l.addWidget(self.bedit)
        l.addStretch()

        R = QWidget()
        r = QVBoxLayout(R)
        r.addWidget(head("Dziesmas"))
        self.secs = QVBoxLayout()
        self.secs.setSpacing(4)
        r.addLayout(self.secs)
        r.addWidget(btn("+ Dziesma no kursora vietas", self.add_song, "Ja programma kādu dziesmu neatrada: nostājies tās sākumā un spied šo. Robežas pavelc laika līnijā."))
        r.addWidget(head("Izvēlētais kadrs"))
        self.shot = QVBoxLayout()
        r.addLayout(self.shot)
        r.addWidget(head("Reels / Shorts"))
        h = QHBoxLayout()
        self.rlen = combo(["20 s", "30 s", "45 s", "60 s"], self.prefs.get("rlen", 30), lambda v: None, [20, 30, 45, 60])
        self.rper = combo(["1 no dziesmas", "2 no dziesmas", "3 no dziesmas"], self.prefs.get("rper", 1), lambda v: None, [1, 2, 3])
        h.addWidget(self.rlen), h.addWidget(self.rper)
        r.addLayout(h)
        self.breel = btn("Atrast labākos brīžus", self.do_reels, "Katrā dziesmā atrod enerģiskāko brīdi un apgriež kadru 9:16 ap cilvēkiem")
        r.addWidget(self.breel)
        self.reels = QLabel()
        self.reels.setObjectName("dim")
        self.reels.setWordWrap(True)
        r.addWidget(self.reels)
        r.addWidget(head("3. Gatavs video"))
        self.bexp = btn("Saglabāt video…", self.do_export)
        self.bexp.setObjectName("go")
        r.addWidget(self.bexp)
        r.addStretch()

        C = QWidget()
        c = QVBoxLayout(C)
        c.setContentsMargins(0, 8, 0, 0)
        sp = QSplitter(Qt.Horizontal)
        sp.addWidget(self.view), sp.addWidget(self.tiles)
        sp.setSizes([900, 260])
        c.addWidget(sp, 1)
        h = QHBoxLayout()
        self.bplay = btn("▶", self.player.toggle, "Atskaņot / apturēt (atstarpe)", QToolButton)
        self.time = QLabel("0:00.0")
        self.b916 = btn("9:16", self.toggle916, "Rādīt, kā kadrs izskatīsies vertikālā klipā", QToolButton)
        self.b916.setCheckable(True)
        self.status = QLabel()
        self.status.setObjectName("dim")
        self.bar = QProgressBar(maximum=1000, textVisible=False)
        self.bar.setFixedWidth(220)
        self.bcancel = btn("Atcelt", lambda: self.job and self.job.stop.cancel())
        for w in (self.bplay, self.time, self.b916, btn("Viss", lambda: self.tl.fit(), "Rādīt visu laika līniju", QToolButton),
                  btn("Dziesma", self.fit_song, "Rādīt dziesmu, kurā ir kursors", QToolButton)):
            h.addWidget(w)
        h.addWidget(self.status, 1)
        h.addWidget(self.bar), h.addWidget(self.bcancel)
        c.addLayout(h)
        c.addWidget(self.tl)
        sp = QSplitter(Qt.Horizontal)
        sp.addWidget(side(L)), sp.addWidget(C), sp.addWidget(side(R))
        sp.setSizes([330, 860, 310])
        sp.setStretchFactor(1, 1)
        self.setCentralWidget(sp)
        m = self.menuBar().addMenu("Projekts")
        for t, f, k in (("Jauns", self.new, "Ctrl+N"), ("Atvērt…", self.open, "Ctrl+O"), ("Saglabāt kā…", self.save_as, "Ctrl+S"), (None, 0, 0),
                        ("Atsaukt", self.do_undo, "Ctrl+Z"), ("Atcelt atsaukšanu", self.do_redo, "Ctrl+Y"), (None, 0, 0),
                        ("Iztīrīt pagaidu failus…", self.clean, ""), ("Palīdzība", self.help, "F1")):
            if t is None:
                m.addSeparator()
                continue
            a = QAction(t, self)
            a.triggered.connect(lambda _=0, f=f: f())
            if k:
                a.setShortcut(QKeySequence(k))
            m.addAction(a)

    def _keys(self):
        def key(k, fn):
            QShortcut(QKeySequence(k), self, activated=fn, context=Qt.WindowShortcut)
        key(Qt.Key_Space, self.player.toggle)
        key(Qt.Key_Left, lambda: self.player.seek(self.player.f - 1))
        key(Qt.Key_Right, lambda: self.player.seek(self.player.f + 1))
        key("Shift+Left", lambda: self.player.seek(self.player.f - self.proj.f(5)))
        key("Shift+Right", lambda: self.player.seek(self.player.f + self.proj.f(5)))
        key(Qt.Key_Up, lambda: self.jump(-1))
        key(Qt.Key_Down, lambda: self.jump(1))
        key(Qt.Key_S, self.split)
        key(Qt.Key_Delete, self.remove_shot)
        for i in range(9):
            key(str(i + 1), lambda i=i: self.set_cam(i))

    # ------------------------------------------------------------ stāvoklis
    busy = property(lambda s: s.job is not None)

    def say(self, t):
        self.status.setText(t)

    def setting(self, k, v):
        self.proj.set[k] = v
        self.prefs["set"] = self.proj.set
        riki.save_prefs(self.prefs)
        self.view.update()
        self.autosave()

    def autosave(self):
        if self.proj.cams:
            try:
                self.proj.save(riki.data_dir() / "pedejais.slav")
            except OSError:
                pass

    def push(self):
        self.undo.append(self.proj.snapshot())
        del self.undo[:-60]
        self.redo.clear()

    def _swap(self, a, b):
        if not a or self.busy:
            return
        b.append(self.proj.snapshot())
        self.proj.sections, self.proj.reels = a.pop()
        self.sel = None
        self.changed(lists=True)

    def do_undo(self):
        self._swap(self.undo, self.redo)

    def do_redo(self):
        self._swap(self.redo, self.undo)

    def changed(self, lists=False):
        """Pēc jebkura labojuma."""
        if lists:
            self.fill_sections()
        self.fill_shot()
        self.tl.sel = self.sel
        self.tl.update(), self.view.update()
        self.autosave()

    def _moved(self, f):
        self.time.setText(skats.tc(self.proj.t(f)))
        if not self.player.playing or f % 3 == 0:
            self.tiles.ask(f)
        si = self.proj.section_at(f)
        sh = self.proj.sections[si]["shots"] if si is not None else []
        L, _ = M.layers(sh, f)
        self.tiles.active = sh[L[-1][0]]["cam"] if L else None
        if self.player.playing and L and self.sel != (si, L[-1][0]):
            self.sel = self.tl.sel = (si, L[-1][0])
            self.fill_shot()

    def refresh(self):
        """Pēc projekta maiņas: viss no jauna."""
        P = self.proj
        self.player.proj = self.tiles.player.proj = P
        self.player.master = rendere.open_master(P) if P.length else None
        self.view.set_project(P)
        self.tl.set_master(self.player.master)
        self.audio8 = None
        self.fill_cams(), self.fill_sections(), self.fill_shot()
        self.tl.fit()
        self.player.seek(min(self.player.f, max(0, P.f(P.length) - 1)))
        self.enable()

    def enable(self):
        P, free = self.proj, not self.busy
        synced = bool(P.length) and all(s.ok or s.note for c in P.cams for s in c.segs) and any(s.ok for c in P.cams for s in c.segs)
        edited = any(s["shots"] for s in P.sections)
        self.bsync.setEnabled(free and bool(P.cams))
        self.bedit.setEnabled(free and synced and bool(P.sections))
        self.bexp.setEnabled(free and edited)
        self.breel.setEnabled(free and edited)
        self.bar.setVisible(not free), self.bcancel.setVisible(not free)
        self.bsync.setObjectName("go" if not synced else "")
        self.bedit.setObjectName("go" if synced and not edited else "")
        for b in (self.bsync, self.bedit):
            b.setStyle(b.style())
        n = len(P.reels)
        self.reels.setText(f"Atrasti {n} klipi (sarkanās līnijas laika līnijā). Saglabā tos ar “Saglabāt video”." if n else "")

    def run(self, fn, done, what):
        if self.busy:
            return
        self.player.pause()
        self.job = j = Job(fn, self)
        j.progress.connect(lambda f, m: (self.bar.setValue(int(f * 1000)), self.say(m)))

        def end(res, err=None):
            self.job = None
            if err is None:
                done(res)
            else:
                self.say("Atcelts." if err == "" else "")
                self.refresh()
                if err:
                    QMessageBox.warning(self, riki.NAME, f"{what} neizdevās:\n\n{err}")
            self.enable()
        j.ok.connect(end)
        j.failed.connect(lambda e: end(None, e))
        self.bar.setValue(0)
        self.enable()
        j.start()

    # ------------------------------------------------------------ kameras
    def fill_cams(self):
        clear(self.cams)
        P = self.proj
        for i, c in enumerate(P.cams):
            f = QFrame()
            f.setObjectName("row")
            g = QGridLayout(f)
            g.setContentsMargins(8, 6, 6, 6)
            n = QLabel(f" {i + 1} ")
            n.setStyleSheet(f"background: {skats.color(i).name()}; color: #14161a; font-weight: 700; border-radius: 4px;")
            e = QLineEdit(c.name)
            e.setObjectName("flat")
            e.editingFinished.connect(lambda c=c, e=e: (setattr(c, "name", e.text().strip() or c.name), self.tiles.update(), self.autosave()))
            g.addWidget(n, 0, 0), g.addWidget(e, 0, 1)
            b = btn("⋯", lambda: None, cls=QToolButton)
            m = QMenu(b)
            m.addAction("Pielikt failus…", lambda i=i: self.add_cam(i))
            if i:
                m.addAction("Padarīt par 1. kameru", lambda i=i: self.first_cam(i))
            m.addAction("Noņemt", lambda i=i: self.del_cam(i))
            b.setMenu(m)
            b.setPopupMode(QToolButton.InstantPopup)
            g.addWidget(b, 0, 2)
            g.addWidget(combo(M.ROLES, c.role, lambda v, c=c: (setattr(c, "role", v), self.autosave())), 1, 1, 1, 2)
            bad = [s for s in c.segs if s.note and not s.ok]
            t = QLabel(f"Faili: {len(c.segs)}" + (", galvenā (tās skaņa)" if i == 0 else "") + (f" · ⚠ {len(bad)} nav salikti" if bad else ""))
            t.setObjectName("dim")
            t.setToolTip("\n".join(f"{Path(s.path).name}: {skats.tc(s.start) + ' · ' if s.ok else ''}{s.note or 'vēl nav sinhronizēts'}" for s in c.segs))
            if bad:
                t.setStyleSheet("color: #ff8a65;")
            g.addWidget(t, 2, 1, 1, 2)
            self.cams.addWidget(f)
        if not P.cams:
            t = QLabel("Ievelc logā visus kameru failus vai mapi: programma pati saprot, kurš fails ir kura kamera.\nPirmā kamera ir galvenā: tai jāfilmē viss un jābūt ar skaņu.")
            t.setObjectName("dim")
            t.setWordWrap(True)
            self.cams.addWidget(t)
        d = P.desk
        self.desk.setText("" if not d else "Pults skaņa: " + ", ".join(Path(s.path).name + ("" if s.ok or not s.note else " ⚠ " + s.note) for s in d))

    def _files(self, title, exts):
        d = self.prefs.get("mape", "")
        fs, _ = QFileDialog.getOpenFileNames(self, title, d, "Faili (" + " ".join("*" + e for e in sorted(exts)) + ");;Visi faili (*)")
        if fs:
            self.prefs["mape"] = str(Path(fs[0]).parent.parent)
            riki.save_prefs(self.prefs)
        return fs

    def add_cam(self, to=None, files=None, name=None):
        files = files or self._files("Vienas kameras faili", VIDEO)
        segs = []
        for f in sorted(files, key=lambda x: str(x).lower()):
            try:
                q = riki.probe(f)
            except Exception as e:
                QMessageBox.warning(self, riki.NAME, f"Nevar atvērt {Path(f).name}:\n{e}")
                continue
            if q["video"]:
                segs.append((M.Seg(f, len=q["len"], w=q["w"], h=q["h"], audio=q["audio"], fps=q["fps"]), q))
        if not segs:
            return
        P = self.proj
        if to is not None:
            P.cams[to].segs += [s for s, _ in segs]
            return self.unsync()
        if not P.cams:
            r = Fraction(*segs[0][1]["fps"])
            P.fps = (r / 2 if r > 32 else r).limit_denominator(1001)
        groups = {}                                            # dažāda mape, izmērs vai kadru skaits: dažādas kameras
        for s, _ in segs:
            groups.setdefault(montaza.sig(s), []).append(s)
        for k, g in groups.items():
            f0 = Path(g[0].path)
            alone = sum(x[0] == k[0] for x in groups) == 1
            n = (name if len(groups) == 1 else None) or (f0.parent.name if len(g) > 1 and alone else f0.stem)
            P.cams.append(M.Cam(n, M.guess_role(n + " " + f0.name, len(P.cams)), g))
        self.unsync()

    def add_desk(self, files=None):
        for f in files or self._files("Pults skaņa", AUDIO | VIDEO):
            try:
                q = riki.probe(f)
            except Exception:
                continue
            if q["audio"]:
                self.proj.desk.append(M.Seg(f, len=q["len"]))
        if not self.proj.desk:
            return
        self.fill_cams()
        if self.proj.length:                                   # montāža paliek: tikai pieliek skaņu
            def go(progress, stop):
                montaza.sync_desk(self.proj, progress, stop)
                rendere.build_master(self.proj, progress, stop)
            self.run(go, lambda _: (self.refresh(), self.say("Pults skaņa pielikta." if all(s.ok for s in self.proj.desk) else "Pults skaņu neizdevās salikt ar 1. kameru.")), "Pults skaņas pielikšana")

    def unsync(self, drop=True):
        if drop:
            for s in self.proj.sections:
                s["shots"] = []
            self.proj.reels = []
        self.sel = None
        self.undo.clear(), self.redo.clear()
        self.refresh()
        self.autosave()
        if self.proj.length:
            self.say("Kameras mainītas: spied “Sinhronizēt”.")

    def del_cam(self, i):
        del self.proj.cams[i]
        if i == 0 or not self.proj.cams:
            self.proj.sections, self.proj.length = [], 0.0
        self.unsync()

    def first_cam(self, i):
        self.proj.cams.insert(0, self.proj.cams.pop(i))
        self.proj.sections, self.proj.length = [], 0.0
        self.unsync()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and not self.busy:
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        if len(paths) == 1 and paths[0].suffix.lower() == ".slav":
            return self.load(paths[0])
        vids = lambda d: sorted(x for x in d.iterdir() if x.is_file() and x.suffix.lower() in VIDEO)
        loose, desk = [], []
        for p in paths:
            if p.is_dir():
                subs = [(d, vids(d)) for d in sorted(p.iterdir()) if d.is_dir()]
                for d, v in [(p, vids(p))] + subs:           # mape ar kameru mapēm: katra apakšmape ir viena kamera
                    if v:
                        self.add_cam(files=v, name=d.name)
                desk += [x for x in p.iterdir() if x.is_file() and x.suffix.lower() in AUDIO]
            elif p.suffix.lower() in AUDIO:
                desk.append(p)
            elif p.suffix.lower() in VIDEO:
                loose.append(p)
        if loose:
            self.add_cam(files=loose)
        if desk:
            self.add_desk(desk)

    # ------------------------------------------------------------ darbi
    def do_sync(self):
        P = self.proj
        old = next((s.start for s in P.cams[0].segs if s.ok), None) if P.cams else None
        ncam = len(P.cams)

        def go(progress, stop):
            anchor = max((s for s in P.cams[0].segs), key=lambda s: s.len)
            was = anchor.start if anchor.ok else None
            montaza.sync(P, lambda f, m: progress(f * .7, m), stop)
            rendere.build_master(P, lambda f, m: progress(.7 + .3 * f, m), stop)
            if was is not None and P.sections:                 # dziesmas un montāža paliek savās vietās
                d = P.f(anchor.start - was)
                for s in P.sections:
                    s["a"], s["b"] = s["a"] + d, s["b"] + d
                    for x in s["shots"]:
                        x["a"], x["b"] = x["a"] + d, x["b"] + d
                for r in P.reels:
                    r["a"], r["b"] = r["a"] + d, r["b"] + d
                return None
            return montaza.find_sections(P)

        def done(n):
            self.refresh()
            bad = [Path(s.path).name for c in P.cams for s in c.segs if not s.ok]
            t = (f"Faili filmēti vienlaikus, tāpēc sadalīju tos {len(P.cams)} kamerās: pārbaudi lomas. " if len(P.cams) > ncam else "") + "Kameras saliktas." + ("" if n is None else f" Atrastas {n} dziesmas: pārbaudi robežas un nosaukumus, tad spied “Montēt”." if n
                                       else " Dziesmas neatradu: pieliec tās ar pogu “+ Dziesma”.")
            self.say(t)
            if bad:
                QMessageBox.warning(self, riki.NAME, "Šos failus neizdevās salikt pēc skaņas, tie netiks izmantoti:\n\n" + "\n".join(bad[:15]))
        self.run(go, done, "Sinhronizācija")

    def do_edit(self, only=None):
        P = self.proj
        if only is None and any(s.get("manual") and s["shots"] for s in P.sections):
            b = QMessageBox(QMessageBox.Question, riki.NAME, "Dažas dziesmas esi labojis ar roku. Ko montēt no jauna?", parent=self)
            rest, _all = b.addButton("Tikai nelabotās", QMessageBox.AcceptRole), b.addButton("Visas", QMessageBox.DestructiveRole)
            b.addButton("Atcelt", QMessageBox.RejectRole)
            b.exec()
            if b.clickedButton() not in (rest, _all):
                return
            if b.clickedButton() is rest:
                only = [i for i, s in enumerate(P.sections) if not s.get("manual")]
        self.push()
        if only is None or len(only) > 1:
            for i, s in enumerate(P.sections):
                if only is None or i in only:
                    s["seed"], s["manual"] = s.get("seed", 1) + bool(s["shots"]), False
        self.run(lambda progress, stop: montaza.edit_all(P, progress, stop, only),
                 lambda _: (self.refresh(), self.say("Samontēts. Noskaties: atstarpe = atskaņot, cipari 1–9 = nomainīt kameru, S = sagriezt.")), "Montāža")

    def do_reels(self):
        self.push()
        L, n = self.rlen.currentData(), self.rper.currentData()
        self.prefs.update(rlen=L, rper=n)
        riki.save_prefs(self.prefs)
        self.run(lambda progress, stop: montaza.find_reels(self.proj, L, n, progress, stop),
                 lambda _: (self.changed(), self.say("Reels brīži atrasti. Ieslēdz “9:16”, lai redzētu, kā tie izskatīsies.")), "Reels meklēšana")

    def do_export(self):
        P = self.proj
        d = QDialog(self)
        d.setWindowTitle("Saglabāt video")
        f = QFormLayout(d)
        folder = QLineEdit(self.prefs.get("izvade") or str(Path(P.cams[0].segs[0].path).parent / "Gatavs"))
        h = QHBoxLayout()
        h.addWidget(folder)
        h.addWidget(btn("…", lambda: folder.setText(QFileDialog.getExistingDirectory(d, "Mape", folder.text()) or folder.text()), cls=QToolButton))
        f.addRow("Mape", h)
        konc = P.set["mode"] == "koncerts"
        songs = [i for i, s in enumerate(P.sections) if s["shots"] and (konc or s["kind"] == "song")]
        cur = P.section_at(self.player.f)
        what = QComboBox()
        what.addItem("Viss koncerts vienā failā" if konc else f"Visas dziesmas ({len(songs)} faili)", "all")
        if not konc and cur in songs:
            what.addItem(f"Tikai “{P.sections[cur]['name']}”", "one")
        if P.reels:
            what.addItem(f"Tikai Reels ({len(P.reels)} klipi)", "reels")
        f.addRow("Ko saglabāt", what)
        reels = QCheckBox(f"Arī Reels / Shorts ({len(P.reels)} vertikāli klipi)")
        reels.setChecked(bool(P.reels))
        reels.setVisible(bool(P.reels))
        f.addRow("", reels)
        w, hh = P.cams[0].segs[0].w, P.cams[0].segs[0].h
        size = QComboBox()
        size.addItem("Full HD 1920×1080", (1920, 1080))
        if hh > 1200:
            size.addItem(f"Kā 1. kamera: {hh * 16 // 9 // 2 * 2}×{hh // 2 * 2} (lēnāk)", (hh * 16 // 9 // 2 * 2, hh // 2 * 2))
            size.setCurrentIndex(self.prefs.get("izmers", 0))
        f.addRow("Izmērs", size)
        q = QComboBox()
        q.addItems(["Mazāks fails", "Laba (YouTube)", "Augstākā"])
        q.setCurrentIndex(self.prefs.get("kvalitate", 1))
        f.addRow("Kvalitāte", q)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Saglabāt")
        bb.button(QDialogButtonBox.Cancel).setText("Atcelt")
        bb.accepted.connect(d.accept), bb.rejected.connect(d.reject)
        f.addRow(bb)
        if not d.exec():
            return
        out = Path(folder.text())
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            return QMessageBox.warning(self, riki.NAME, f"Nevar izveidot mapi:\n{e}")
        self.prefs.update(izvade=str(out), izmers=size.currentIndex(), kvalitate=q.currentIndex())
        riki.save_prefs(self.prefs)
        safe = lambda n: "".join("_" if ch in '<>:"/\\|?*' else ch for ch in n).strip(" .") or "video"
        mode, files = what.currentData(), []
        if mode == "all" and konc:
            files.append((out / f"{safe(Path(P.path).stem if P.path and 'pedejais' not in P.path else 'Koncerts')}.mp4", [rendere.job(P, i) for i in songs], False))
        elif mode != "reels":
            k = 0
            for i in songs:
                k += 1
                if mode == "all" or i == cur:
                    files.append((out / f"{k:02} {safe(P.sections[i]['name'])}.mp4", [rendere.job(P, i)], False))
        if P.reels and (mode == "reels" or reels.isChecked()):
            files += [(out / f"{safe(r['name'])}.mp4", [rendere.reel_job(r)], True) for r in P.reels]
        have = [f.name for f, *_ in files if f.exists()]
        if have and QMessageBox.question(self, riki.NAME, "Šie faili jau ir un tiks pārrakstīti:\n\n" + "\n".join(have[:12]) + "\n\nTurpināt?") != QMessageBox.Yes:
            return
        sz, ql = size.currentData(), q.currentIndex()
        total = sum(j[2] - j[1] for _, js, _ in files for j in js)

        def go(progress, stop):
            done = 0
            for path, jobs, vert in files:
                n = sum(j[2] - j[1] for j in jobs)
                rendere.render(P, jobs, path, lambda f, m, d=done, n=n: progress((d + f * n) / total, m), stop, size=None if vert else sz, vertical=vert, quality=ql)
                done += n
            if konc and mode == "all":
                (out / "YouTube nodalas.txt").write_text(montaza.chapters(P), encoding="utf-8")
            return len(files)

        def done(n):
            self.say(f"Saglabāti {n} video: {out}")
            if QMessageBox.information(self, riki.NAME, f"Gatavs! Saglabāti {n} video mapē:\n{out}", QMessageBox.Open | QMessageBox.Ok) == QMessageBox.Open:
                os.startfile(out) if riki.WIN else None
        self.run(go, done, "Video saglabāšana")

    # ------------------------------------------------------------ dziesmas
    def fill_sections(self):
        clear(self.secs)
        P = self.proj
        for i, s in enumerate(P.sections):
            f = QFrame()
            f.setObjectName("row")
            g = QGridLayout(f)
            g.setContentsMargins(8, 5, 6, 5)
            e = QLineEdit(s["name"])
            e.setObjectName("flat")
            e.editingFinished.connect(lambda s=s, e=e: (s.__setitem__("name", e.text().strip() or s["name"]), self.tl.update(), self.autosave()))
            g.addWidget(e, 0, 0, 1, 2)
            b = btn("⋯", lambda: None, cls=QToolButton)
            m = QMenu(b)
            m.addAction("Rādīt", lambda i=i: (self.player.seek(P.sections[i]["a"]), self.tl.fit(P.sections[i]["a"], P.sections[i]["b"])))
            if s["shots"]:
                m.addAction("Cits montāžas variants", lambda i=i: self.variant(i))
            if s["kind"] == "song":
                m.addAction("Sadalīt divās kursora vietā", lambda i=i: self.split_song(i))
                m.addAction("Dzēst dziesmu", lambda i=i: self.del_song(i))
            b.setMenu(m)
            b.setPopupMode(QToolButton.InstantPopup)
            g.addWidget(b, 0, 2)
            t = QLabel(f"{skats.tc(P.t(s['a']))} – {skats.tc(P.t(s['b']))}" + (f" · {s['info']}" if s["info"] else ""))
            t.setObjectName("dim")
            t.setWordWrap(True)
            if s.get("cams"):
                t.setToolTip("\n".join(f"{P.cams[int(k)].name}: {v}" for k, v in s["cams"].items() if int(k) < len(P.cams)))
            g.addWidget(t, 1, 0)
            if s["kind"] == "song":
                g.addWidget(combo(M.STYLES[:4], s["style"], lambda v, i=i: self.set_style(i, v)), 1, 1, 1, 2)
            self.secs.addWidget(f)
        if not P.sections:
            t = QLabel("Dziesmas parādīsies pēc sinhronizācijas.")
            t.setObjectName("dim")
            self.secs.addWidget(t)

    def _audio(self):
        if self.audio8 is None:
            self.audio8 = montaza.main_audio(self.proj)[0]
        return self.audio8

    def _ready(self, i):
        s = self.proj.sections[i]
        return not video.needed(self.proj, [(self.proj.t(s["a"]), self.proj.t(s["b"]))])

    def variant(self, i, keep_seed=False):
        """Cits variants ir tūlītējs: kadru mērījumi jau ir saglabāti."""
        if self.busy:
            return
        s = self.proj.sections[i]
        if not self._ready(i):
            return self.do_edit([i])
        self.push()
        try:
            montaza.edit_section(self.proj, s, self._audio(), s.get("seed", 1) + (not keep_seed))
        except Exception as e:
            traceback.print_exc()
            return QMessageBox.warning(self, riki.NAME, str(e))
        s["manual"], self.sel = False, None
        self.proj.reels = [r for r in self.proj.reels if r["sec"] != i]
        self.changed(lists=True)
        self.enable()

    def set_style(self, i, v):
        s = self.proj.sections[i]
        s["style"] = v
        if s["shots"]:
            self.variant(i, keep_seed=True)
        else:
            self.autosave()

    def _renumber(self, drop=None, ins=None):
        """Reels atsaucas uz posma numuru."""
        P = self.proj
        P.reels = [r for r in P.reels if r["sec"] != drop]
        for r in P.reels:
            r["sec"] += (ins is not None and r["sec"] >= ins) - (drop is not None and r["sec"] > drop)

    def add_song(self):
        P, f = self.proj, self.player.f
        if not P.length or self.busy:
            return
        songs = [s for s in P.sections if s["kind"] == "song"]
        if any(s["a"] <= f < s["b"] for s in songs):
            return self.say("Šajā vietā jau ir dziesma. Lai to sadalītu: dziesmas izvēlne ⋯ → Sadalīt.")
        nxt = min((s["a"] for s in songs if s["a"] > f), default=P.f(P.length) - 1)
        b = min(nxt, f + P.f(240))
        if b - f < P.f(10):
            return self.say("Šeit dziesmai nav vietas.")
        self.push()
        new = montaza.section(P, f"Dziesma {len(songs) + 1}", "song", P.t(f), P.t(b))
        P.sections = [s for s in P.sections if s["kind"] == "song"] + [new]      # runas posmus koncertam izveidos “Montēt”
        P.sections.sort(key=lambda s: s["a"])
        P.reels = []
        self.changed(lists=True)
        self.enable()
        self.say("Dziesma pielikta: pavelc tās beigas laika līnijā, tad spied “Montēt”.")

    def del_song(self, i):
        self.push()
        del self.proj.sections[i]
        self._renumber(drop=i)
        self.sel = None
        self.changed(lists=True)
        self.enable()

    def split_song(self, i):
        P, f, s = self.proj, self.player.f, self.proj.sections[i]
        if not s["a"] + P.f(10) < f < s["b"] - P.f(10):
            return self.say("Nostājies vietā, kur dziesma jāsadala (vismaz 10 s no malām).")
        self.push()
        new = dict(s, name=s["name"] + " (2)", a=f, shots=[], info="", manual=False)
        s["b"], s["shots"], s["info"] = f, [], ""
        P.sections.insert(i + 1, new)
        self._renumber(drop=i)
        self._renumber(ins=i + 1)
        self.sel = None
        self.changed(lists=True)
        self.enable()
        self.say("Sadalīts. Spied “Montēt”, lai samontētu abas daļas.")

    def set_bounds(self, si, a, b):
        s = self.proj.sections[si]
        sh = [x for x in s["shots"] if x["b"] > a + 3 and x["a"] < b - 3]
        if sh:
            sh[0]["a"], sh[-1]["b"] = a, b
            sh[0]["d"], sh[0]["tr"] = 0, "cut"
        s["a"], s["b"], s["shots"] = a, b, M.fix(sh)
        self.sel = None
        self.proj.reels = [r for r in self.proj.reels if r["sec"] != si]
        if not self.tl.drag:
            self.changed(lists=True)

    def fit_song(self):
        i = self.proj.section_at(self.player.f)
        if i is not None:
            self.tl.fit(self.proj.sections[i]["a"], self.proj.sections[i]["b"])

    # ------------------------------------------------------------ kadri
    def cur(self):
        """(posms, kadra nr.) zem kursora."""
        si = self.proj.section_at(self.player.f)
        if si is None:
            return None
        for i, s in enumerate(self.proj.sections[si]["shots"]):
            if s["a"] <= self.player.f < s["b"]:
                return si, i
        return None

    def select(self, si, i):
        self.sel = self.tl.sel = (si, i)
        self.fill_shot()
        self.tl.update()

    def _shots(self, at=None):
        at = at or self.sel or self.cur()
        if not at or self.busy or at[0] >= len(self.proj.sections) or at[1] >= len(self.proj.sections[at[0]]["shots"]):
            return None, None, None
        return self.proj.sections[at[0]], self.proj.sections[at[0]]["shots"], at[1]

    def _touch(self, sec):
        sec["manual"] = True
        M.fix(sec["shots"])
        self.changed()

    def set_cam(self, ci):
        sec, sh, i = self._shots(self.cur() if self.player.playing or not self.sel else self.sel)
        if sh is None or ci >= len(self.proj.cams) or sh[i]["cam"] == ci:
            return
        s, P = sh[i], self.proj
        nd = sh[i + 1]["d"] if i + 1 < len(sh) else 0
        if not P.cams[ci].seg(P.t(s["a"] - M.pre(s["d"])), P.t(s["b"] + M.post(nd)) - .05):
            return self.say(f"{P.cams[ci].name}: šajā vietā šī kamera nefilmēja.")
        self.push()
        s.update(cam=ci, warn=False, cx=None)
        if s["fx"] in ("mirror", "mirror_close", "close") and not P.cams[ci].gopro:
            s["fx"] = ""
        self._touch(sec)

    def split(self):
        sec, sh, i = self._shots(self.cur())
        f = self.player.f
        if sh is None or f - sh[i]["a"] < 5 or sh[i]["b"] - f < 5:
            return
        self.push()
        sh.insert(i + 1, dict(sh[i], a=f, d=0, tr="cut"))
        sh[i]["b"] = f
        self.sel = (self.proj.sections.index(sec), i + 1)
        self._touch(sec)

    def remove_shot(self):
        sec, sh, i = self._shots()
        if sh is None or len(sh) < 2:
            return
        P, s = self.proj, sh[i]
        self.push()
        if i and P.cams[sh[i - 1]["cam"]].seg(P.t(sh[i - 1]["a"]), P.t(s["b"]) - .05):
            sh[i - 1]["b"] = s["b"]
        elif i + 1 < len(sh) and P.cams[sh[i + 1]["cam"]].seg(P.t(s["a"]), P.t(sh[i + 1]["b"]) - .05):
            sh[i + 1].update(a=s["a"], d=s["d"], tr=s["tr"])
        else:
            self.undo.pop()
            return self.say("Blakus kadru kameras šajā vietā nefilmēja: nomaini kameru ar cipariem 1–9.")
        del sh[i]
        self.sel = None
        self._touch(sec)

    def jump(self, d):
        P, f = self.proj, self.player.f
        cuts = sorted({x["a"] for s in P.sections for x in s["shots"]})
        c = [x for x in cuts if (x > f if d > 0 else x < f)]
        if c:
            self.player.seek(c[0] if d > 0 else c[-1])
            at = self.cur()
            at and self.select(*at)

    def fill_shot(self):
        clear(self.shot)
        sec, sh, i = self._shots(self.sel) if self.sel else (None, None, None)
        if sh is None:
            t = QLabel("Uzklikšķini uz kadra laika līnijā.\n\n1–9  nomainīt kameru\nS  sagriezt kursora vietā\nDelete  izņemt kadru\n↑ ↓  iepriekšējais / nākamais griezums\n"
                       "Griezumu un dziesmu robežas var pavilkt ar peli.")
            t.setObjectName("dim")
            t.setWordWrap(True)
            self.shot.addWidget(t)
            return
        s, P = sh[i], self.proj

        def put(k, v):
            self.push()
            s[k] = v
            if k == "tr":
                s["d"] = 0 if v == "cut" else s["d"] or round((.4 if v == "flash" else .8) * P.fps)
            self._touch(sec)
        f = QFormLayout()
        f.addRow("Kamera", combo([f"{k + 1}  {c.name}" for k, c in enumerate(P.cams)], s["cam"], self.set_cam))
        f.addRow("Kustība", combo(list(M.EFFECTS.values()), s["fx"], lambda v: put("fx", v), list(M.EFFECTS)))
        if i:
            f.addRow("Pāreja uz šo kadru", combo(list(M.TRANS.values()), s["tr"], lambda v: put("tr", v), list(M.TRANS)))
            if s["d"]:
                sp = QSpinBox(minimum=2, maximum=int(4 * P.fps), value=s["d"], suffix=" kadri")
                sp.editingFinished.connect(lambda: sp.value() != s["d"] and put("d", sp.value()))
                f.addRow("Pārejas garums", sp)
        c = QCheckBox("Palēnināts (2×)")
        c.setChecked(s["slow"])
        c.setFocusPolicy(Qt.NoFocus)
        c.toggled.connect(lambda v: put("slow", v))
        f.addRow("", c)
        if self.view.vertical:
            sl = QSlider(Qt.Horizontal, minimum=16, maximum=84, value=int((s["cx"] if s["cx"] is not None else .5) * 100))
            sl.setFocusPolicy(Qt.NoFocus)
            sl.valueChanged.connect(lambda v: (s.__setitem__("cx", v / 100), self.view.update()))
            sl.sliderReleased.connect(self.autosave)
            f.addRow("9:16 kadra vieta", sl)
        w = QWidget()
        w.setLayout(f)
        f.setContentsMargins(0, 0, 0, 0)
        self.shot.addWidget(w)
        h = QHBoxLayout()
        h.addWidget(btn("Sagriezt (S)", self.split)), h.addWidget(btn("Izņemt (Del)", self.remove_shot))
        w2 = QWidget()
        w2.setLayout(h)
        h.setContentsMargins(0, 0, 0, 0)
        self.shot.addWidget(w2)

    def toggle916(self):
        self.view.vertical = self.b916.isChecked()
        self.view.update()
        self.fill_shot()

    # ------------------------------------------------------------ projekts
    def new(self):
        if self.busy or (self.proj.cams and QMessageBox.question(self, riki.NAME, "Sākt jaunu projektu? Pašreizējais paliek saglabāts tikai tad, ja to saglabāji ar “Saglabāt kā”.") != QMessageBox.Yes):
            return
        self.player.pause()
        self.proj = M.Project()
        self.proj.set.update({k: v for k, v in self.prefs.get("set", {}).items() if k in M.DEFAULTS})
        (riki.data_dir() / "pedejais.slav").unlink(missing_ok=True)
        self.sel, self.player.f = None, 0
        self.undo.clear(), self.redo.clear()
        self.refresh()
        self.say("")

    def load(self, path, quiet=False):
        if self.busy:
            return
        try:
            p = M.Project.load(path)
        except Exception as e:
            if not quiet:
                QMessageBox.warning(self, riki.NAME, f"Nevar atvērt projektu:\n{e}")
            return
        self.player.pause()
        self.proj, self.sel = p, None
        self.undo.clear(), self.redo.clear()
        self.mode.setCurrentIndex(max(0, self.mode.findData(p.set["mode"])))
        self.strict.setValue(int(p.set["strict"] * 100))
        for k, c in self.fx.items():
            c.blockSignals(True)
            c.setChecked(bool(p.set[k]))
            c.blockSignals(False)
        self.refresh()
        miss = [Path(s.path).name for c in p.cams for s in c.segs if not os.path.exists(s.path)]
        if miss and not quiet:
            QMessageBox.warning(self, riki.NAME, "Nav atrasti šie video faili (varbūt nav pieslēgts disks):\n\n" + "\n".join(miss[:12]))
        if miss and quiet:
            self.say("Pēdējā projekta video faili nav atrasti: pieslēdz disku vai sāc jaunu projektu.")

    def open(self):
        f, _ = QFileDialog.getOpenFileName(self, "Atvērt projektu", self.prefs.get("projekti", ""), "Slavēšanas meistars (*.slav)")
        if f:
            self.load(f)

    def save_as(self):
        if not self.proj.cams:
            return
        d = self.prefs.get("projekti") or str(Path(self.proj.cams[0].segs[0].path).parent)
        f, _ = QFileDialog.getSaveFileName(self, "Saglabāt projektu", d, "Slavēšanas meistars (*.slav)")
        if f:
            self.proj.save(f if f.lower().endswith(".slav") else f + ".slav")
            self.prefs["projekti"] = str(Path(f).parent)
            riki.save_prefs(self.prefs)
            self.say(f"Projekts saglabāts: {f}")

    def clean(self):
        if self.busy:
            return
        gb = riki.cache_size() / 1e9
        if QMessageBox.question(self, riki.NAME, f"Pagaidu faili (mazās video kopijas un skaņa) aizņem {gb:.1f} GB.\n\nIzdzēst? Projekti un gatavie video paliek; "
                                "mazās kopijas tiks sagatavotas no jauna, kad spiedīsi “Montēt”.") == QMessageBox.Yes:
            self.player.pause()
            self.player.master = None
            self.tl.set_master(None)
            self.view.set_project(self.proj)
            riki.clear_cache()
            self.refresh()

    def help(self):
        f = Path(__file__).resolve().parent / "LASI_MANI.txt"
        QMessageBox.information(self, riki.NAME, f.read_text(encoding="utf-8") if f.exists() else "")

    def closeEvent(self, e):
        if self.job:
            self.job.stop.cancel()
            self.job.wait(8000)
        self.player.pause()
        self.autosave()
        self.view.stills.end(), self.tiles.end()
        e.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    w = Main()
    w.show()
    for a in sys.argv[1:]:
        if a.lower().endswith(".slav"):
            w.load(a)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
