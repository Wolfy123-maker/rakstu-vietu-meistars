"""Rakstu vietu meistars — logs."""
import time as _t
_T0 = _t.time()                                      # palaišanas laiks (žurnālam)
import json, os, re, shutil, subprocess, sys, tempfile, time, traceback, wave, winsound
from pathlib import Path
import numpy as np
from PySide6.QtCore import QEvent, QEventLoop, QItemSelectionModel, QObject, QPoint, QStandardPaths, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QActionGroup, QColor, QFont, QGuiApplication, QIcon, QKeySequence, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QSlider, QSpinBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu,
                               QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QStyledItemDelegate, QTableWidget,
                               QSplitter, QTableWidgetItem, QTabWidget, QTextBrowser, QToolButton, QVBoxLayout, QWidget)
from engine import Cancelled, Engine, SR, audio_source, decode, finish, folder_for, hms, open_project, per_second, rows, save, save_json
import atjauninat, elevenlabs_stt, frazes, gramatika, iestatijumi as I, labot, resursi, taustini as K, valoda, veg_veidne, vegas_eksports, zurnals
log = zurnals.log

HERE = Path(__file__).parent
NAME = "Rakstu vietu meistars"
AUDIO = "Audio un video (*.mp3 *.wav *.m4a *.aac *.ogg *.opus *.flac *.wma *.mp4 *.mkv *.mov *.webm *.avi);;Visi faili (*.*)"
COL = {"labots": "#1b7f4d", "augsta": "#1b7f4d", "vidēja": "#b7791f", "zema": "#9b2c2c"}
IDX, KEY = Qt.UserRole + 1, Qt.UserRole + 2           # rindas numurs datos (arī pēc kārtošanas) un kārtošanas atslēga
PLAY = 180                                             # cik sekundes atskaņo pēc dubultklikšķa
UNDO = ("segments", "hits", "frazes", "tema", "veg")   # kas atsaucams ar Ctrl+Z


def open_file(p):
    """Atver failu ar Windows programmu; .json un .txt bez piesaistītas programmas: Notepad."""
    try:
        os.startfile(str(p))
    except OSError:
        subprocess.Popen(["notepad.exe", str(p)])


def reveal(p):
    """Explorer ar iezīmētu failu."""
    subprocess.Popen(f'explorer /select,"{Path(p)}"')


class AudioLoader(QThread):
    """Projekta ieraksta nolasīšana fonā: logs ir lietojams uzreiz, atskaņot var, kad audio nolasīts."""
    done = Signal(object, object, str)

    def __init__(self, res, src):
        super().__init__()
        self.res, self.src = res, src

    def run(self):
        try:
            self.done.emit(self.res, decode(str(self.src)), "")
        except Exception as e:
            self.done.emit(self.res, None, str(e))


class Worker(QThread):
    prog = Signal(str, float)
    line = Signal(float, str)
    done = Signal(object, str)
    fail = Signal(str)

    saved = Signal(str)

    def __init__(self, app, path, folder, para, gram, pause=False, res=None):
        super().__init__()
        self.app, self.path, self.folder, self.para, self.gram, self.pause, self.res, self.stop = app, path, folder, para, gram, pause, res, False

    def check(self):
        if self.stop:
            raise Cancelled

    def run(self):
        try:
            if self.app.engine is None:
                self.prog.emit("Ielādēju Bībeli", 0)
                self.app.engine = Engine()

            def p(stage, x, seg=None):
                self.prog.emit(stage, x)
                if seg is not None:
                    self.line.emit(seg.start, seg.text.strip())
            E = self.app.engine
            if self.res is not None:                       # transkripts jau ir (pārbaudīts): tikai meklē rakstuvietas
                res = E.search(self.res, p, self.check, self.para, self.gram)
            else:                                          # projekts ir saglabāts jau no sākuma, pēc tam arī transkripts
                save_json(dict(path=str(self.path), posms="apstrādā", duration=0, segments=[], hits=[], frazes=[]), self.folder)
                self.saved.emit(self.folder)
                res = E.listen(self.path, p, self.check)
                res["posms"] = "transkripts"
                save_json(res, self.folder)
                self.saved.emit(self.folder)
                if not self.pause:
                    self.check()
                    res = E.search(res, p, self.check, self.para, self.gram)
            self.check()
            self.done.emit(res, str(save(res, self.folder)))
        except Cancelled:
            self.fail.emit("")
        except Exception as e:
            traceback.print_exc()
            self.fail.emit(str(e) or repr(e))


class Item(QTableWidgetItem):
    """Kārto pēc skaitļa (laiki, sekundes), ja tāds ir, citādi pēc teksta."""
    def __lt__(self, o):
        a, b = self.data(KEY), o.data(KEY)
        if a is not None and b is not None:
            return a < b
        return self.text().casefold() < o.text().casefold()


def table(heads, stretch):
    t = QTableWidget(0, len(heads))
    t.setHorizontalHeaderLabels(heads)
    t.verticalHeader().hide()
    t.setWordWrap(True)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QAbstractItemView.ExtendedSelection)
    t.setAlternatingRowColors(True)
    t.horizontalHeader().setToolTip("Klikšķis uz virsraksta: kārtot pēc šīs kolonnas (vēlreiz: pretējā secībā)")
    for i in range(len(heads)):
        t.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch if i in stretch else QHeaderView.ResizeToContents)
    return t


def add(t, vals, sec, idx, keys=()):
    """keys: kolonnas, kurās kārto pēc laika (sec)."""
    r = t.rowCount()
    t.insertRow(r)
    for c, v in enumerate(vals):
        it = Item(v)
        it.setData(Qt.UserRole, sec)
        it.setData(IDX, idx)
        if c in keys:
            it.setData(KEY, float(sec))
        it.setTextAlignment(Qt.AlignLeft | Qt.AlignTop)
        t.setItem(r, c, it)
    return r


class TimeEdit(QDoubleSpinBox):
    """Laiks tādā formātā kā VEGAS laika joslā (hh:mm:ss.mmm, kadri, sekundes). Bultiņas / ritenis: 1 kadrs vai 10 ms."""
    def __init__(self, dur):
        super().__init__()
        self.setRange(0, dur)
        self.setDecimals(3)
        self.setKeyboardTracking(False)
        self.setMinimumWidth(150)
        self.restep()

    def restep(self):
        st = float(I.get("solis") or 0)
        self.setSingleStep(st if st > 0 else 1 / I.get("fps") if I.get("laiks") in ("kadri", "abs") else .01)
        self.setValue(self.value())
        self.lineEdit().setText(self.textFromValue(self.value()))

    def textFromValue(self, v):
        return I.fmt(v)

    def valueFromText(self, t):
        x = I.parse(t)
        return self.value() if x is None else x

    def validate(self, t, pos):
        from PySide6.QtGui import QValidator
        return (QValidator.Acceptable if I.parse(t) is not None else QValidator.Intermediate), t, pos


class MinuteLine(QStyledItemDelegate):
    """Biezāka līnija virs pirmās rindas katrā jaunā minūtē (ja tabula kārtota pēc laika)."""
    def paint(self, p, opt, ix):
        super().paint(p, opt, ix)
        t = self.parent()
        r = ix.row()
        h = t.horizontalHeader()
        c = h.sortIndicatorSection()
        if r == 0 or not t.isSortingEnabled() or t.item(r, c) is None or t.item(r, c).data(KEY) is None:
            return
        k = r - 1
        while k > 0 and t.isRowHidden(k):
            k -= 1
        a, b = t.item(k, 0), t.item(r, 0)
        if a is None or b is None or a.data(Qt.UserRole) is None or b.data(Qt.UserRole) is None:
            return
        if int(a.data(Qt.UserRole) // 60) != int(b.data(Qt.UserRole) // 60):
            p.save()
            p.setPen(QPen(QColor("#3c4a5a"), 2))
            p.drawLine(opt.rect.left(), opt.rect.top() + 1, opt.rect.right(), opt.rect.top() + 1)
            p.restore()


class TimeDialog(QDialog):
    """Precīzs sākums un beigas ar teikto tekstu un atskaņošanu. Laika formāts kā VEGAS (Ruler Time Format)."""
    def __init__(self, main, title, a, b, note=""):
        super().__init__(main)
        self.m = main
        self.setWindowTitle(title)
        self.resize(760, 330)
        dur = main.res["duration"]
        self.a, self.b = TimeEdit(dur), TimeEdit(dur)
        lo, hi = max(0.0, a - 60), min(dur, b + 60)                     # slīdņiem: minūte pirms un pēc
        self.sl = []
        for s, v in ((self.a, a), (self.b, b)):
            s.setValue(v)
            s.valueChanged.connect(self.show_text)
            sl = QSlider(Qt.Horizontal)
            sl.setRange(int(lo * 100), int(hi * 100))
            sl.setSingleStep(10)
            sl.setPageStep(500)
            sl.setValue(int(v * 100))
            sl.setToolTip(f"Velc, lai ātri mainītu laiku ({I.fmt(lo)} – {I.fmt(hi)}). Precīzi – ar bultiņām pie laika vai ierakstot.")
            sl.valueChanged.connect(lambda x, s=s: abs(s.value() - x / 100) >= .005 and s.setValue(x / 100))
            s.valueChanged.connect(lambda x, sl=sl: sl.blockSignals(True) or sl.setValue(int(round(x * 100))) or sl.blockSignals(False))
            self.sl.append(sl)
        self.step = QComboBox()
        self.steps = [0.0, 0.01, 0.1, 0.5, 1.0, 5.0]
        self.step.addItems(["precīzi (1 kadrs / 0,01 s)", "0,01 s", "0,1 s", "0,5 s", "1 s", "5 s"])
        cur = float(I.get("solis") or 0)
        self.step.setCurrentIndex(min(range(len(self.steps)), key=lambda i: abs(self.steps[i] - cur)))
        self.step.setToolTip("Cik daudz laiks mainās ar vienu bultiņas klikšķi vai riteņa soli")

        def restep(i):
            I.put("solis", self.steps[i])
            for s in (self.a, self.b):
                s.restep()
        self.step.currentIndexChanged.connect(restep)
        self.kind, self.fps = QComboBox(), QComboBox()
        self.kind.addItems(list(I.FORMATS.values()))
        self.kind.setCurrentIndex(list(I.FORMATS).index(I.get("laiks")))
        self.fps.addItems([f"{x:g} fps" for x in I.FPS])
        self.fps.setCurrentIndex(min(range(len(I.FPS)), key=lambda i: abs(I.FPS[i] - I.get("fps"))))
        self.kind.currentIndexChanged.connect(self.reformat)
        self.fps.currentIndexChanged.connect(self.reformat)
        fr = QHBoxLayout()
        fr.addWidget(self.kind)
        fr.addWidget(self.fps)
        fr.addSpacing(16)
        fr.addWidget(QLabel("Solis:"))
        fr.addWidget(self.step)
        fr.addStretch()
        self.text = QLabel(wordWrap=True)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.text.setStyleSheet("padding:6px; border:1px solid #ccc;")
        play = QPushButton("▶ Atskaņot šo posmu")
        play.clicked.connect(lambda: main.play(self.a.value(), self.b.value() + .3, follow=False))
        f = QFormLayout(self)
        if note:
            f.addRow(QLabel(note, wordWrap=True))
        f.addRow("Laika formāts:", fr)
        for lbl, s, sl in (("Sākums:", self.a, self.sl[0]), ("Beigas:", self.b, self.sl[1])):
            row = QHBoxLayout()
            row.addWidget(s)
            row.addWidget(sl, 1)
            f.addRow(lbl, row)
        f.addRow("Teikts:", self.text)
        f.addRow(play)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.orig = (a, b)
        self.show_text()

    def reformat(self):
        I.put("laiks", list(I.FORMATS)[self.kind.currentIndex()])
        I.put("fps", I.FPS[self.fps.currentIndex()])
        self.fps.setEnabled(I.get("laiks") in ("kadri", "abs"))
        for s in (self.a, self.b):
            s.restep()
        self.show_text()

    def words(self):
        a, b = self.a.value(), self.b.value()
        return " ".join(w[0] for s in self.m.res["segments"] for w in s["words"] if a <= (w[1] + w[2]) / 2 <= b)

    def show_text(self):
        self.text.setText(f"{I.fmt(self.a.value())} – {I.fmt(self.b.value())}:  " + (self.words() or "(nav vārdu)"))

    def get(self):
        ok = self.m.wait(self, "laiks", lambda: (self.a.value(), self.b.value()) != self.orig)
        a, b = self.a.value(), self.b.value()
        if ok and b <= a:
            QMessageBox.warning(self.m, NAME, "Beigām jābūt pēc sākuma.")
            return None
        return (a, b, self.words()) if ok else None


class Touch(QObject):
    """Peles klikšķis vai ritenis tabulā: lietotājs pats pārvietojas, automātiska sekošana beidzas."""
    def __init__(self, cb):
        super().__init__()
        self.cb = cb

    def eventFilter(self, o, e):
        if e.type() in (QEvent.MouseButtonPress, QEvent.Wheel):
            self.cb(e.type())
        return False


class HeadClick(QObject):
    """Klikšķis uz ✓ kolonnas virsraksta: izvēlne (rādīt atzīmētās, atzīmēt visas), nevis kārtošana."""
    def __init__(self, t, cb):
        super().__init__()
        self.t, self.cb = t, cb

    def eventFilter(self, o, e):
        if e.type() == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            h = self.t.horizontalHeader()
            if h.logicalIndexAt(e.position().toPoint()) == 0:
                self.cb(self.t, h.mapToGlobal(QPoint(h.sectionViewportPosition(0), h.height())))
                return True
        return False


class MainClick(QObject):
    """Peles klikšķis jebkur galvenajā logā (ne citā logā)."""
    def __init__(self, main):
        super().__init__()
        self.m = main

    def eventFilter(self, o, e):
        if e.type() == QEvent.MouseButtonPress and self.m.dlgs and isinstance(o, QWidget) and o.window() is self.m:
            self.m.main_clicked()
        return False


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.engine = self.worker = self.res = self.folder = self.helpwin = self.loader = None
        self.sc, self.dirty, self.exports = {}, False, False
        I.on_project = lambda: self.res is not None and self.store()
        self.follow, self.playing, self.auto = True, None, False
        self.undo, self.redo, self.last, self.dlgs, self.saved_at, self.maxed = [], [], None, [], "", False
        self.new_rel, self.tcache, self.syncing = None, {}, False
        self.fitT = QTimer(self, singleShot=True, interval=60, timeout=self.fit)      # rindu augstumi pēc kolonnu platuma maiņas
        self.setWindowTitle(NAME)
        self.resize(1200, 760)
        self.setAcceptDrops(True)
        self.clickf = MainClick(self)
        QApplication.instance().installEventFilter(self.clickf)
        self.drop = QLabel("Ievelc šeit audio failu vai spied “Izvēlēties failu”")
        self.drop.setAlignment(Qt.AlignCenter)
        self.drop.setStyleSheet("border:2px dashed #8aa; border-radius:10px; padding:18px; font-size:16px;")
        self.pick = QPushButton("Izvēlēties failu")
        self.old = QToolButton()
        self.old.setText("Atvērt projektu")
        self.old.setToolTip("Atvērt agrāku darbu (projekts.json). Bultiņa: pēdējie projekti.")
        self.old.setPopupMode(QToolButton.MenuButtonPopup)
        self.old.clicked.connect(self.open_old)
        self.old.setMenu(QMenu(self.old))
        self.old.menu().aboutToShow.connect(self.recent_menu)
        self.setup_btn = QPushButton("Iestatījumi…")
        self.setup_btn.setToolTip("Rezultātu mape, laika formāts, tulkojums, interneta runa, faili (iestatijumi.json, labojumi.txt, žurnāls)")
        self.setup_btn.clicked.connect(self.settings)
        self.help_btn = QPushButton("Palīdzība")
        self.help_btn.setToolTip("Kā lietot programmu (F1)")
        self.help_btn.clicked.connect(self.show_help)
        self.el = QPushButton("Interneta runa…")
        self.el.setToolTip("ElevenLabs runas atpazīšana caur internetu (tikai bezmaksas konts)")
        self.el.clicked.connect(self.set_el)
        self.tr = QComboBox()
        self.tr.addItems(list(I.TULKOJUMI.values()))
        self.tr.setCurrentIndex(list(I.TULKOJUMI).index(I.get("tulkojums")) if I.get("tulkojums") in I.TULKOJUMI else 0)
        self.tr.setToolTip("Bībeles tulkojums titriem un kolonnai “Bībeles teksts”")
        self.tr.currentIndexChanged.connect(self.set_tr)
        self.veglbl = QLabel()
        self.veglbl.setTextFormat(Qt.RichText)
        self.veglbl.linkActivated.connect(self.veg_link)
        self.fromveg = QToolButton()
        self.fromveg.setText("No VEGAS")
        self.fromveg.setToolTip("Nolasīt marķierus un titrus no VEGAS projekta un ielikt tos šeit kā rakstuvietas.\n"
                                "Tikai izvēlēties failu (neko nenolasot): “mainīt…” pie “VEGAS:” vai bultiņa.")
        self.fromveg.setPopupMode(QToolButton.MenuButtonPopup)
        self.fromveg.clicked.connect(lambda: self.from_vegas())
        self.fromveg.setMenu(QMenu(self.fromveg))
        self.fromveg.menu().aboutToShow.connect(lambda: self.veg_menu(self.fromveg.menu(), False))
        self.vegas = QToolButton()
        self.vegas.setText("Uz VEGAS ▶")
        self.vegas.setToolTip("Ielikt atzīmētās rakstuvietas VEGAS projektā (titri un marķieri). Bultiņa: izvēlēties, kurā projektā.")
        self.vegas.setStyleSheet("QToolButton { font-weight:600; padding:6px 14px; }")
        self.vegas.setPopupMode(QToolButton.MenuButtonPopup)
        self.vegas.clicked.connect(lambda: self.to_vegas())
        self.vegas.setMenu(QMenu(self.vegas))
        self.vegas.menu().aboutToShow.connect(lambda: self.veg_menu(self.vegas.menu(), True))
        self.search = QPushButton("Meklēt rakstuvietas")
        self.search.setToolTip("Meklē rakstuvietas pēc pašreizējā (izlabotā) transkripta. Ar roku labotās un pievienotās rakstuvietas paliek.")
        self.search.clicked.connect(self.do_search)
        self.check = QToolButton()
        self.check.setText("Pārbaudīt iezīmētās")
        self.check.setPopupMode(QToolButton.MenuButtonPopup)
        self.check.setToolTip("Iezīmētās rakstuvietas pārbauda vēlreiz pēc izlabotā transkripta un laika: parāda, kuras der un ko ieteikt citām.\n"
                              "Bultiņa: izlabot uzreiz (bez pārbaudes loga). Pārējās rakstuvietas netiek aiztiktas.")
        self.check.clicked.connect(lambda: self.check_hits())
        cm = QMenu(self.check)
        cm.addAction("Pārbaudīt iezīmētās…", lambda: self.check_hits())
        cm.addAction("Izlabot iezīmētās uzreiz (pēc labākā ieteikuma)", lambda: self.check_hits(direct=True))
        self.check.setMenu(cm)
        self.cancel = QPushButton("Pārtraukt")
        self.cancel.setToolTip("Apturēt apstrādi. Ja transkripts jau gatavs, tas paliek saglabāts.")
        self.stop_play = QPushButton("■ Apturēt skaņu")
        self.stop_play.setToolTip("Apturēt atskaņošanu (Esc)")
        self.open = QPushButton("Atvērt rezultātu mapi")
        self.open.setToolTip("Atvērt šī projekta mapi (projekts.json, subtitri, VEGAS faili)")
        self.pick.setToolTip("Izvēlēties svētrunas audio vai video failu (vai ievelc to logā)")
        self.para = QCheckBox("Arī pārfrāzes (daudz kļūdu)")
        self.para.setToolTip("Meklēt arī brīvi pārstāstītas vietas. Atrod vairāk, bet daudz nepareizu: tās būs jāpārbauda.")
        self.para.setChecked(False)
        self.gram = QCheckBox("Gramatika un atstāstītas rakstuvietas")
        self.gram.setChecked(valoda.available())
        self.gram.setEnabled(valoda.available())
        self.gram.setToolTip("Izlabot transkripta vārdus pēc vārdnīcas un valodas modeļa, atrast atstāstītas rakstuvietas (lēnāk, precīzāk)")
        self.pause = QCheckBox("Vispirms pārbaudīt transkriptu")
        self.pause.setToolTip("Programma apstājas pēc teksta atpazīšanas. Izlabo transkriptu, tad spied “Meklēt rakstuvietas”.")
        self.pick.clicked.connect(self.choose)
        self.cancel.clicked.connect(self.do_cancel)
        self.stop_play.clicked.connect(self.stop_sound)
        self.open.clicked.connect(lambda: os.startfile(self.folder))
        self.bar, self.stat = QProgressBar(), QLabel("Gatavs darbam.")
        self.stat.setWordWrap(True)
        self.bar.setRange(0, 100)
        self.find = QLineEdit(placeholderText="Meklēt…  (Ctrl+F)")
        self.find.setToolTip("Rādīt tikai rindas, kurās ir šis teksts. Esc: notīrīt.")
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self.filter)
        self.col = QComboBox()
        self.col.currentIndexChanged.connect(self.filter)
        self.only = QComboBox()
        self.only.addItems(["Visas rindas", "Tikai atzīmētās", "Tikai neatzīmētās"])
        self.only.currentIndexChanged.connect(self.filter)
        self.side = QCheckBox("Transkripts blakus")
        self.side.setToolTip("Rādīt transkriptu blakus tabulai: izvēlētā rinda transkriptā tiek parādīta pati, nav jāpārslēdz cilnes")
        self.side.setChecked(bool(I.get("transkripts_blakus")))
        self.sync = QCheckBox("Sinhronizēt ar rakstuvietām")
        self.sync.setToolTip("Ieslēgts: izvēloties rakstuvietu, blakus transkripts parāda to vietu, un otrādi – izvēloties vai atskaņojot\n"
                             "transkripta rindu, rakstuvietu tabulā tiek izvēlēta atbilstošā (vai nākamā) rakstuvieta.\n"
                             "Izslēgts: transkripts pārvietojas tikai ar “↗ atvērt”.")
        self.sync.setChecked(bool(I.get("sinhronizet")))
        self.sync.toggled.connect(lambda x: I.put("sinhronizet", bool(x), scope="global"))
        self.sync.setEnabled(self.side.isChecked())
        self.side.toggled.connect(self.sync.setEnabled)
        self.proj = QLabel()
        self.proj.setTextFormat(Qt.RichText)
        self.proj.setToolTip("Projekts tiek saglabāts automātiski pēc katras izmaiņas. Klikšķis: atvērt mapi.")
        self.proj.linkActivated.connect(lambda _: self.folder and os.startfile(self.folder))
        self.count = QLabel()
        self.count.setStyleSheet("font-weight:600;")
        self.follow_btn = QPushButton("↓ Sekot līdzi")
        self.follow_btn.setToolTip("Atkal rādīt jaunāko rindu, kamēr programma strādā")
        self.follow_btn.clicked.connect(self.follow_on)
        self.follow_btn.hide()
        self.t1 = table(["✓ Laiks", "Sekunde", "Rakstuvieta", "Veids", "Drošība", "Runā teikts", "Transkriptā", "Bībeles teksts", "Piezīme", "Titrs"], (5, 7))
        self.t1.horizontalHeader().moveSection(9, 8)                  # “Titrs” redzams blakus Bībeles tekstam
        self.t1.horizontalHeaderItem(7).setToolTip("Teksts tieši tā, kā tas būs titrā (rindas kā VEGAS veidnē; ——— atdala titrus). Viss Bībeles teksts: norāde uz šūnas.")
        self.t1.horizontalHeaderItem(9).setToolTip("Titra veids: pilna rv, saīsināta rv (tikai teiktā daļa), pilns teksts (nesaīsināt), labots ar roku; cik titros sadalīts")
        self.t2 = table(["Laiks", "Teksts"], (1,))
        self.t3 = table(["Sekunde", "Laiks", "Vārdi"], (2,))
        self.t4 = table(["✓ Veids", "Sākums", "Beigas", "Garums", "Frāze"], (4,))
        self.t2b = table(["Laiks", "Transkripts"], (1,))
        self.T = (self.t1, self.t2, self.t3, self.t4)
        self.heads = {t: [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())] for t in self.T}
        self.lines = []
        self.heads_click = [HeadClick(t, self.head_menu) for t in (self.t1, self.t4)]
        for t, hc in zip((self.t1, self.t4), self.heads_click):
            t.horizontalHeader().viewport().installEventFilter(hc)
            t.horizontalHeaderItem(0).setToolTip("Klikšķis: rādīt visas / tikai atzīmētās / tikai neatzīmētās rindas, atzīmēt visas")
        for t in (self.t1, self.t4):
            t.itemChanged.connect(lambda it, t=t: self.ticked(t, it))
        self.touch = Touch(self.touched)
        for t in self.T + (self.t2b,):
            t.setContextMenuPolicy(Qt.CustomContextMenu)
            t.customContextMenuRequested.connect(lambda pos, t=t: self.menu(t, pos))
            QShortcut(QKeySequence.Copy, t, activated=lambda t=t: self.copy(t))
            t.viewport().installEventFilter(self.touch)
            t.verticalScrollBar().valueChanged.connect(lambda v, t=t: self.scrolled(t, v))
            t.setItemDelegate(MinuteLine(t))
            t.horizontalHeader().sectionResized.connect(lambda *_: self.fitT.start())
            if t is not self.t2b:
                t.horizontalHeader().setContextMenuPolicy(Qt.CustomContextMenu)
                t.horizontalHeader().customContextMenuRequested.connect(lambda pos, t=t: self.col_menu(t, pos))
            for k, f in (("dzest", lambda t=t: self.delete_rows(t)), ("kekitis", lambda t=t: self.toggle_rows(t)),
                         ("atskanot", lambda t=t: self.play_row(t)), ("labot", lambda t=t: self.edit_row(t))):
                self.sc.setdefault(k, []).append(QShortcut(QKeySequence(K.key(k)), t, f, context=Qt.WidgetWithChildrenShortcut))
            QShortcut(QKeySequence(Qt.Key_Enter), t, activated=lambda t=t: self.play_row(t), context=Qt.WidgetWithChildrenShortcut)
        self.t2b.cellDoubleClicked.connect(lambda r, c: self.play(self.t2b.item(r, 0).data(Qt.UserRole), src=self.t2b))
        self.t2b.itemSelectionChanged.connect(self.back_follow)
        for t in (self.t1, self.t4):
            t.itemSelectionChanged.connect(lambda t=t: self.side_follow(t))
        self.t1.cellClicked.connect(lambda r, c: c == 6 and self.to_transcript(self.t1.item(r, 0).data(Qt.UserRole)))
        self.tabs = QTabWidget()
        for t, n in ((self.t1, "Rakstuvietas"), (self.t2, "Transkripts"), (self.t3, "Pa sekundēm"), (self.t4, "Intro un reeli")):
            self.tabs.addTab(t, n)
            t.cellDoubleClicked.connect(lambda r, c, t=t: self.play(t.item(r, 0).data(Qt.UserRole), src=t))
        row = QHBoxLayout()
        for w in (self.pick, self.old, self.cancel, self.open, self.stop_play, self.gram, self.para, self.pause):
            row.addWidget(w)
        row.addStretch()
        row.addWidget(self.setup_btn)
        row.addWidget(self.help_btn)
        frow = QHBoxLayout()
        frow.addWidget(QLabel("Atlasīt:"))
        frow.addWidget(self.find, 2)
        frow.addWidget(QLabel("kolonnā"))
        frow.addWidget(self.col, 1)
        frow.addWidget(self.side)
        frow.addWidget(self.sync)
        frow.addSpacing(12)
        frow.addWidget(QLabel("Tulkojums:"))
        frow.addWidget(self.tr)
        frow.addStretch()
        frow.addWidget(self.follow_btn)
        bottom = QHBoxLayout()
        bottom.addWidget(self.count)
        bottom.addStretch()
        bottom.addWidget(self.veglbl)
        bottom.addWidget(self.fromveg)
        bottom.addWidget(self.check)
        bottom.addWidget(self.search)
        bottom.addWidget(self.vegas)
        box = QVBoxLayout()
        top = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(QPixmap(str(HERE / "logo.png")).scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        logo.setToolTip(NAME)
        name = QLabel(NAME)
        name.setStyleSheet("font-size:22px; font-weight:600; padding:0 14px 0 6px;")
        top.addWidget(logo)
        top.addWidget(name)
        top.addWidget(self.drop, 1)
        box.addLayout(top)
        box.addLayout(row)
        box.addWidget(self.bar)
        srow = QHBoxLayout()
        srow.addWidget(self.stat, 1)
        srow.addWidget(self.proj)
        box.addLayout(srow)
        box.addLayout(frow)
        self.split = QSplitter(Qt.Horizontal)
        self.split.addWidget(self.tabs)
        self.split.addWidget(self.t2b)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        self.split.splitterMoved.connect(lambda *_: QTimer.singleShot(50, self.fit))
        box.addWidget(self.split, 1)
        box.addLayout(bottom)
        self.hint = QLabel()
        box.addWidget(self.hint)
        w = QWidget()
        w.setLayout(box)
        self.setCentralWidget(w)
        self.tabs.currentChanged.connect(self.tab_changed)
        self.clock = QTimer(self, interval=250, timeout=self.tick)
        for k, f in (("atsaukt", lambda: self.do_undo(True)), ("atkartot", lambda: self.do_undo(False)), ("meklet", self.focus_find),
                     ("atvert", self.open_old), ("saglabat", self.save_now), ("saglabat_ka", self.save_as), ("palidziba", self.show_help),
                     ("apturet", self.escape), ("sakums", lambda: self.edge_key("start")), ("beigas", lambda: self.edge_key("end")),
                     ("parbaudit", lambda: self.editing() and self.check_hits()), ("uz_vegas", lambda: self.vegas.isEnabled() and self.to_vegas()),
                     ("iestatijumi", self.settings)):
            self.sc.setdefault(k, []).append(QShortcut(QKeySequence(K.key(k)), self, f))
        self.apply_keys()
        self.autosave = QTimer(self, interval=60000, timeout=lambda: self.dirty and self.store(force=True))
        self.autosave.start()
        self.exp = QTimer(self, singleShot=True, interval=2500, timeout=self.export)
        self.side.toggled.connect(self.set_side)
        self.t2b.setVisible(self.side.isChecked())
        self.apply_cols()
        self.tab_changed()
        self.busy(False)
        self.show_project()
        self.restore(self, "galvenais")
        QTimer.singleShot(4000, self.auto_update_check)
        last = [x for x in I.get("pedejie_projekti") if Path(x).exists()]
        mark = HERE.parent / "atjauninasana.txt"                      # iepriekšējās atjaunināšanas rezultāts
        try:
            failed = mark.read_text(encoding="utf-8").strip().startswith("neizdev")
            mark.unlink()
        except OSError:
            failed = False
        if I.BOJATS:
            log.warning("Iestatījumu fails bija bojāts; kopija: %s", I.BOJATS)
            self.stat.setText(f"Iestatījumu fails bija bojāts, tāpēc lietoti noklusētie iestatījumi. Bojātā faila kopija: {I.BOJATS}")
        elif failed:
            log.warning("Iepriekšējā atjaunināšana neizdevās: darbojas vecā versija")
            self.stat.setText("Atjaunināšana neizdevās (mape app bija aizņemta), tāpēc darbojas iepriekšējā versija. "
                              "Aizver citas programmas, kas lieto šo mapi, un mēģini vēlreiz: Iestatījumi → Atjaunināšana.")
        elif last:
            self.stat.setText(f"Pēdējais darbs: {Path(last[0]).parent.name}. Atver to ar “Atvērt projektu” bultiņu (vai {K.nice('atvert')}).")

    # ---- stāvoklis ----
    def busy(self, b):
        stage = bool(self.res and self.res.get("posms"))
        for w in (self.pick, self.para, self.el, self.old, self.pause):
            w.setEnabled(not b)
        self.gram.setEnabled(not b and valoda.available())
        self.cancel.setEnabled(b)
        self.open.setEnabled(not b and bool(self.folder))
        self.vegas.setEnabled(not b and self.res is not None and not stage)
        self.fromveg.setEnabled(not b and self.res is not None and not stage)
        v = self.res.get("veg") if self.res else None
        self.veglbl.setText("" if not self.res or stage else f'VEGAS: <a href="v">{Path(v).name}</a> · <a href="c">mainīt…</a>' if v
                            else 'VEGAS: <a href="c">izvēlēties failu…</a>')
        self.veglbl.setToolTip((v + "\nKlikšķis uz nosaukuma: parādīt failu mapē. " if v else "")
                               + "“Uz VEGAS” liek šajā projektā, “No VEGAS” lasa no tā. Izvēle saglabājas šajā RVM projektā.")
        self.tr.setEnabled(not b)
        self.search.setEnabled(not b and self.res is not None)
        self.check.setEnabled(not b and self.res is not None and not stage and bool(self.res.get("hits")))
        self.search.setText("Meklēt rakstuvietas ▶" if stage else "Meklēt rakstuvietas no jauna")
        self.search.setStyleSheet("font-weight:600; padding:6px 18px;" if stage else "")
        self.stop_play.setEnabled(not b and self.res is not None)
        self.update_count()

    def editing(self):
        return self.res is not None and not (self.worker and self.worker.isRunning())

    def choose(self):
        f, _ = QFileDialog.getOpenFileName(self, "Izvēlies audio failu", "", AUDIO)
        if f:
            self.start(f)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and self.pick.isEnabled():
            e.acceptProposedAction()

    def dropEvent(self, e):
        f = e.mimeData().urls()[0].toLocalFile()
        if f:
            self.start(f)

    def project_folder(self, f):
        """Projekta mape rezultātu mapē. Cits fails ar tādu pašu nosaukumu: mape "(2)". Tas pats fails vēlreiz:
        iepriekšējais projekts paliek kā "projekts <datums>.json"."""
        d0 = d = folder_for(f)
        k = 1
        while (d / "projekts.json").exists():
            try:
                old = json.loads((d / "projekts.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                old = {}
            if not old.get("path") or Path(old["path"]).resolve() == Path(f).resolve():
                if old.get("segments"):
                    b = d / f"projekts {time.strftime('%Y-%m-%d %H-%M-%S')}.json"
                    (d / "projekts.json").replace(b)
                    log.info("Iepriekšējais projekts saglabāts kā %s", b)
                break
            k += 1
            d = d0.parent / f"{d0.name} ({k})"
        return d

    def start(self, f):
        if not self.pick.isEnabled():
            return
        log.info("Sāku apstrādāt: %s  (gramatika %s, pārfrāzes %s, vispirms transkripts %s)", f, self.gram.isChecked(),
                 self.para.isChecked(), self.pause.isChecked())
        self.stop_sound()
        if not self.flush(ask=True):
            return
        try:
            d = self.project_folder(f)
        except OSError as e:
            return QMessageBox.warning(self, NAME, f"Nevar izveidot projekta mapi: {e}")
        self.res, self.folder, self.saved_at, self.dirty, self.exports = None, str(d), "", False, False
        I.PROJ = None
        self.reset_undo()
        self.drop.setText(Path(f).name)
        for t in self.T:
            t.setSortingEnabled(False)
            t.setRowCount(0)
        self.tabs.setCurrentIndex(1)
        self.follow_on()
        self.t2b.setRowCount(0)
        self.run(Worker(self, f, str(d), self.para.isChecked(), self.gram.isChecked(), self.pause.isChecked()))

    def run(self, worker):
        self.t0, self.stage, self.ts = time.time(), "", time.time()
        self.worker = worker
        self.stage = ""
        worker.prog.connect(self.on_prog)
        worker.line.connect(self.on_line)
        worker.done.connect(self.on_done)
        worker.fail.connect(self.on_fail)
        worker.saved.connect(self.on_saved)
        resursi.lower_priority()
        self.busy(True)
        worker.start()

    def do_search(self):
        if not self.editing():
            return
        if not self.res.get("posms") and QMessageBox.question(
                self, NAME, "Meklēt rakstuvietas no jauna pēc pašreizējā transkripta?\n\n"
                "Ar roku labotās un pievienotās rakstuvietas paliks. Pārējās tiks atrastas no jauna, un to ķeksīši atjaunosies.") != QMessageBox.Yes:
            return
        self.stop_sound()
        self.res["tulkojums"] = list(I.TULKOJUMI)[self.tr.currentIndex()]
        log.info("Meklēju rakstuvietas pēc transkripta: %s", self.folder)
        self.store()
        import copy                                         # meklē kopijā: ja pārtrauc, pašreizējais darbs paliek neskarts
        work = dict(self.res, hits=copy.deepcopy(self.res["hits"]), frazes=copy.deepcopy(self.res["frazes"]),
                    segments=copy.deepcopy(self.res["segments"]))
        self.run(Worker(self, self.res["path"], self.folder, self.para.isChecked(), self.gram.isChecked(), res=work))

    def do_cancel(self):
        if self.worker:
            self.worker.stop = True
            log.info("Lietotājs pārtrauca apstrādi")
            self.stat.setText("Pārtraucu…")

    def on_prog(self, stage, x):
        if stage != self.stage:
            if self.stage:
                log.info("  posms gatavs: %s (%.0f s)", self.stage, time.time() - self.ts)
            self.stage, self.ts = stage, time.time()
        e = time.time() - self.ts
        eta = f", vēl apm. {hms(e / x - e)}" if x > .03 and e > 3 else ""
        self.bar.setValue(int(x * 100))
        self.stat.setText(f"{stage}… {int(x * 100)} %{eta}")

    def on_saved(self, folder):
        self.folder, self.saved_at = folder, time.strftime("%H:%M:%S")
        I.remember("pedejie_projekti", Path(folder) / "projekts.json")
        self.show_project()

    def on_line(self, s, x):
        add(self.t2, [hms(s), x], s, -1, (0,))
        add(self.t2b, [hms(s), x], s, -1, (0,))
        if self.follow:
            self.auto = True
            self.t2.scrollToBottom()
            self.t2b.scrollToBottom()
            self.auto = False

    def on_done(self, res, folder):
        self.res, self.folder = res, folder
        I.PROJ = res.setdefault("iestatijumi", {})
        log.info("Gatavs: %d rakstuvietas, %d frāzes, audio %s, apstrāde %s, %s, runa: %s. Mape: %s", len(res.get("hits", [])),
                 len(res.get("frazes", [])), hms(res.get("duration", 0)), hms(time.time() - self.t0), res.get("device"), res.get("runa", ""), folder)
        self.fill()
        self.reset_undo()
        self.saved_at = time.strftime("%H:%M:%S")
        I.remember("pedejie_projekti", Path(folder) / "projekts.json")
        self.show_project()
        stage = res.get("posms") == "transkripts"
        self.tabs.setCurrentIndex(1 if stage else 0)
        QTimer.singleShot(50, self.fit)
        self.bar.setValue(100)
        self.follow_btn.hide()
        runa = '' if res.get('runa', '').startswith(('nav ElevenLabs', 'ElevenLabs scribe')) else res.get('runa', '') + '. '
        if stage:
            self.stat.setText(f"Transkripts gatavs ({hms(time.time() - self.t0)}, {res['device']}). {runa}Pārbaudi to: labais klikšķis uz rindas — labot. "
                              "Kad gatavs, spied “Meklēt rakstuvietas ▶” apakšā.")
        else:
            self.stat.setText(f"Gatavs: {len(res['hits'])} rakstuvietas, audio {hms(res['duration'])}, apstrāde "
                              f"{hms(time.time() - self.t0)} ({res['device']}). {runa}{res.get('piezime', '')} Saglabāts: {folder}")
        self.busy(False)

    def on_fail(self, msg):
        if msg:
            log.error("Kļūda apstrādē: %s", msg)
        pj = Path(self.folder) / "projekts.json" if self.folder else None
        if self.res is None and pj and pj.exists():               # pārtraukts pēc transkripta: tas ir saglabāts, var turpināt
            try:
                posms = json.loads(pj.read_text(encoding="utf-8")).get("posms")
            except (OSError, ValueError):
                posms = None
            if posms == "transkripts":
                self.busy(False)
                self.follow_btn.hide()
                self.load_project(str(pj))
                self.stat.setText(("Kļūda rakstuvietu meklēšanā" if msg else "Pārtraukts") +
                                  ". Transkripts ir saglabāts: pārbaudi to un spied “Meklēt rakstuvietas ▶”.")
                if msg:
                    QMessageBox.warning(self, "Kļūda", msg)
                return
        self.busy(False)
        self.follow_btn.hide()
        self.bar.setValue(0)
        self.stat.setText("Pārtraukts." if not msg else "Kļūda.")
        if msg:
            QMessageBox.warning(self, "Kļūda", msg)

    # ---- tabulas ----
    def fill(self):
        res = self.res
        sort = {}
        sig = json.dumps([res.get(k) for k in ("segments", "fixes", "unk", "hints", "duration")], ensure_ascii=False)
        same = sig == getattr(self, "tsig", None) and self.t2.rowCount() > 0      # transkripts nav mainījies: tā tabulas nepārzīmē
        self.tsig = sig
        T = [t for t in self.T if not (same and t in (self.t2, self.t3))]
        for t in T:
            h = t.horizontalHeader()
            sort[t] = (h.sortIndicatorSection(), h.sortIndicatorOrder()) if t.isSortingEnabled() else (0, Qt.AscendingOrder)
            t.setSortingEnabled(False)
            t.blockSignals(True)
            t.setRowCount(0)
        self.lines = rows(res)
        fixes = res.get("fixes", [])
        unk, hint = set(res.get("unk", [])), {h["no"]: h["uz"] for h in res.get("hints", [])}
        if not same:
            self.t2b.setRowCount(0)
        for i, (a, z, x, _) in enumerate([] if same else self.lines):
            bad = [w for w in map(gramatika.core, x.split()) if w in unk]
            done = [f for f in fixes if a - .01 <= f["t"] <= z and f["uz"] in map(gramatika.core, x.split())]
            for tt in (self.t2, self.t2b):
                r = add(tt, [hms(a), x], a, i, (0,))
                if bad:
                    tt.item(r, 1).setBackground(QColor(255, 214, 90, 110))
                    tt.item(r, 1).setToolTip("Vārdnīcā nav: " + ", ".join(w + (f" (varbūt: {hint[w]})" if w in hint else "") for w in bad))
                if done:
                    tt.item(r, 1).setBackground(QColor(90, 160, 255, 90))
                    tt.item(r, 1).setToolTip("Izlabots: " + ", ".join(f"{f['no']} → {f['uz']}" for f in done))
        for i, x in enumerate([] if same else per_second(res)):
            add(self.t3, [str(i), hms(i), x], i, i, (0, 1))
        box = lambda t, r, on: t.item(r, 0).setCheckState(Qt.Checked if on else Qt.Unchecked)
        f = QFont()
        f.setBold(True)
        link = QColor("#1a5fb4")
        W = vegas_eksports.words(res)
        for i, h in enumerate(res["hits"]):
            shown, kind = self.title_of(h, W)
            r = add(self.t1, [I.fmt(h["start"]), str(int(h["start"])), h["ref"], h["type"], h["conf"], h["said"], "↗ atvērt",
                              shown, h["note"], kind], h["start"], i, (0, 1, 6))
            self.t1.item(r, 7).setToolTip("Bībeles teksts:\n" + h["text"][:1500] if h["text"] else "")
            self.t1.item(r, 2).setFont(f)
            self.t1.item(r, 4).setForeground(QColor(COL.get(h["conf"], "#444")))
            self.t1.item(r, 6).setForeground(link)
            self.t1.item(r, 6).setToolTip("Atvērt šo vietu transkriptā")
            box(self.t1, r, h["sel"])
        for i, x in enumerate(res["frazes"]):
            r = add(self.t4, [x["kind"], I.fmt(x["start"]), I.fmt(x["end"]), f"{x['end'] - x['start']:.0f} s", x["text"]], x["start"], i, (0, 1))
            self.t4.item(r, 2).setData(KEY, float(x["end"]))
            self.t4.item(r, 3).setData(KEY, float(x["end"] - x["start"]))
            self.t4.item(r, 0).setFont(f)
            box(self.t4, r, x["sel"])
        for t in T:
            t.blockSignals(False)
            t.setSortingEnabled(True)
            t.sortByColumn(*sort[t])
        self.t1.resizeRowsToContents()
        if not same:
            self.t2.resizeRowsToContents()
            if self.t2b.isVisible():
                self.t2b.resizeRowsToContents()
        self.filter()

    def title_of(self, h, W):
        """Kā rakstuvieta izskatīsies titrā (rindas kā VEGAS veidnē; ——— atdala titrus) un titra veids."""
        if not h.get("text"):
            return "", "—"
        k = json.dumps([h["ref"], h["text"], h["said"], h["type"], h.get("own"), h.get("pilns"), round(h["start"], 2), round(h["end"], 2)], ensure_ascii=False)
        if k not in self.tcache:
            if len(self.tcache) > 4000:
                self.tcache.clear()
            try:
                pg = veg_veidne.pages(h, h["said"], veg_veidne.around(W, h["start"], h["end"]))
                ref = f"/{veg_veidne.show_ref(h['ref'])}/"
                n = lambda x: re.sub(r"[\W_]+", "", x.lower())
                whole = n(" ".join(" ".join(x) for x in pg).replace(ref, "").replace("(..)", "")) == n(veg_veidne.quotes(veg_veidne.old_text(h)))
                kind = "labots ar roku" if h.get("own") else "pilns teksts" if h.get("pilns") else "pilna rv" if whole else "saīsināta rv"
                self.tcache[k] = ("\n———\n".join("\n".join(x) for x in pg), kind + (f" · {len(pg)} titri" if len(pg) > 1 else ""))
            except Exception as e:                              # titra priekšskatījums nedrīkst apturēt darbu
                log.warning("Titra priekšskatījums %s: %r", h.get("ref"), e)
                self.tcache[k] = (h["text"][:400], "?")
        return self.tcache[k]

    def changed(self):
        """Labojums: atsaucams (Ctrl+Z), saglabāts, tabulas pārzīmētas tajā pašā vietā."""
        self.commit()
        self.redraw()

    def redraw(self):
        t = self.tabs.currentWidget()
        y, yb = t.verticalScrollBar().value(), self.t2b.verticalScrollBar().value()
        keep = {self.ix(t, r) for r in self.selected(t)}
        self.store()
        self.fill()
        self.fit()
        sm = t.selectionModel()
        for r in range(t.rowCount()):
            if self.ix(t, r) in keep:
                sm.select(t.model().index(r, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
        QTimer.singleShot(80, lambda: (t.verticalScrollBar().setValue(y), self.t2b.verticalScrollBar().setValue(yb)))
        self.busy(False)

    def store(self, force=False):
        """Saglabā projekts.json uzreiz (ātri); pārējos failus (subtitri, CSV, vegas.txt) - pēc īsas pauzes.
        Ja saglabāšana nav "uzreiz", tikai atzīmē, ka ir nesaglabātas izmaiņas (force: saglabāt tik un tā)."""
        if not self.res or not self.folder:
            return
        if I.get("saglabasana") != "uzreiz" and not force:
            self.dirty = self.exports = True
            return self.show_project()
        try:
            save_json(self.res, self.folder)
            self.dirty, self.exports = False, True
            self.saved_at = time.strftime("%H:%M:%S")
            self.show_project()
            self.exp.start()
        except OSError as e:
            QMessageBox.warning(self, NAME, f"Neizdevās saglabāt (vai fails ir atvērts Excel?): {e}")

    def export(self):
        """Rezultātu faili (transkripts.txt, subtitri, CSV, vegas.txt) pēc saglabātā projekta."""
        if self.res and self.folder and self.exports and not self.dirty:
            try:
                save(self.res, self.folder)
                self.exports = False
            except OSError as e:
                log.error("Rezultātu failus neizdevās saglabāt: %s", e)

    def flush(self, ask=False):
        """Pirms projekta maiņas, aizvēršanas vai VEGAS: viss saglabāts. ask: ja saglabāšana izslēgta, pajautāt.
        -> False, ja lietotājs atcēla."""
        if self.res and self.dirty:
            if ask and I.get("saglabasana") == "izslegts":
                b = QMessageBox.question(self, NAME, f"Projektā {Path(self.folder).name} ir nesaglabātas izmaiņas. Saglabāt?",
                                         QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
                if b == QMessageBox.Cancel:
                    return False
                if b == QMessageBox.Discard:
                    self.dirty = self.exports = False
                    return True
            self.store(force=True)
        self.exp.stop()
        self.export()
        return True

    def ticked(self, t, it):
        if it.column() == 0 and self.res:
            (self.res["hits"] if t is self.t1 else self.res["frazes"])[it.data(IDX)]["sel"] = it.checkState() == Qt.Checked
            self.commit()
            self.store()
            self.update_count()
            if self.only.currentIndex():
                QTimer.singleShot(0, self.filter)

    def update_count(self):
        if not self.res or self.res.get("posms"):
            self.count.setText(f"Transkripts: {len(self.lines)} rindas" if self.res else "")
            return
        h, f = self.res["hits"], self.res["frazes"]
        t = self.tabs.currentWidget()
        shown = sum(not t.isRowHidden(r) for r in range(t.rowCount()))
        self.count.setText(f"Atzīmētas: {sum(x['sel'] for x in h)} no {len(h)} rakstuvietām · {sum(x['sel'] for x in f)} no {len(f)} frāzēm"
                           + (f"   (redzamas {shown} no {t.rowCount()} rindām)" if shown < t.rowCount() else ""))

    def tab_changed(self, *_):
        t = self.tabs.currentWidget()
        self.col.blockSignals(True)
        self.col.clear()
        self.col.addItem("visās")
        self.col.addItems([x.replace("✓ ", "") for x in self.heads[t]])
        self.col.blockSignals(False)
        self.filter()
        QTimer.singleShot(50, self.fit)

    def filter(self, *_):
        s = self.find.text().lower()
        cur, c = self.tabs.currentWidget(), self.col.currentIndex() - 1
        k = self.only.currentIndex()
        for t in self.T:
            cols = [c] if t is cur and c >= 0 else range(t.columnCount())
            for r in range(t.rowCount()):
                hide = bool(s) and not any(s in t.item(r, x).text().lower() for x in cols)
                if k and t in (self.t1, self.t4):
                    hide = hide or (t.item(r, 0).checkState() == Qt.Checked) != (k == 1)
                t.setRowHidden(r, hide)
        for t in (self.t1, self.t4):
            t.horizontalHeaderItem(0).setText(self.heads[t][0] + ("  ▾", "  ▾ ✓", "  ▾ ☐")[k])    # īss: kolonnas platums nemainās
        self.update_count()
        self.fitT.start()

    def fit(self):
        t = self.tabs.currentWidget()
        if t is not self.t3 and self.res:
            t.resizeRowsToContents()
        if self.t2b.isVisible() and self.t2b.rowCount():
            self.t2b.resizeRowsToContents()

    def tname(self, t):
        return ("rakstuvietas", "transkripts", "sekundes", "frazes")[self.T.index(t)]

    def col_menu(self, t, pos):
        """Labais klikšķis uz kolonnu virsrakstiem: kuras kolonnas rādīt."""
        hid = set(I.get("kolonnas").get(self.tname(t), []))
        m = QMenu(self)
        m.addAction("Rādīt kolonnas:").setEnabled(False)
        for c in sorted(range(t.columnCount()), key=t.horizontalHeader().visualIndex):
            a = m.addAction(self.heads[t][c].replace("✓ ", ""))
            a.setCheckable(True)
            a.setChecked(c not in hid)
            a.setEnabled(c != 0)
            a.triggered.connect(lambda on, c=c: self.set_col(t, c, on))
        m.addSeparator()
        m.addAction("Rādīt visas", lambda: self.set_col(t, None, True))
        m.exec(t.horizontalHeader().mapToGlobal(pos))

    def set_col(self, t, c, on):
        K_ = dict(I.get("kolonnas"))
        hid = set() if c is None else set(K_.get(self.tname(t), []))
        hid = hid - {c} if on else hid | {c}
        K_[self.tname(t)] = sorted(hid)
        I.put("kolonnas", K_, scope="global")
        self.apply_cols()

    def apply_cols(self):
        K_ = I.get("kolonnas")
        for t in self.T:
            hid = set(K_.get(self.tname(t), []))
            for c in range(1, t.columnCount()):
                t.setColumnHidden(c, c in hid)
        self.fitT.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(50, self.fit)

    # ---- sekošana: jaunākā rinda apstrādes laikā un skanošā rinda ----
    def scrolled(self, t, v):
        if self.auto:
            return
        if t is self.t2 and self.worker and self.worker.isRunning():
            bar = t.verticalScrollBar()
            if v < bar.maximum() - 3 and self.follow:
                self.follow = False
                self.follow_btn.show()
            elif v >= bar.maximum() - 3 and not self.follow:
                self.follow_on()

    def follow_on(self):
        self.follow = True
        self.follow_btn.hide()
        self.auto = True
        self.t2.scrollToBottom()
        self.auto = False

    def touched(self, kind):
        if self.playing and self.playing[3]:                       # lietotājs pats klikšķina vai ritina: iezīme vairs neseko skaņai
            self.playing = (*self.playing[:3], False, self.playing[4])
        if kind == QEvent.Wheel and self.worker and self.worker.isRunning() and self.tabs.currentWidget() is self.t2:
            QTimer.singleShot(0, lambda: self.scrolled(self.t2, self.t2.verticalScrollBar().value()))

    def tick(self):
        if not self.playing:
            return self.clock.stop()
        t0, a, z, on, t = self.playing
        pos = a + time.time() - t0
        if pos > z:
            self.playing = None
            return self.clock.stop()
        if not on:
            return
        best, bt = -1, -1e9
        for r in range(t.rowCount()):
            if not t.isRowHidden(r):
                x = t.item(r, 0).data(Qt.UserRole)
                if x is not None and bt < x <= pos + .2:
                    best, bt = r, x
        if best >= 0 and t.currentRow() != best:
            self.auto = True
            t.selectRow(best)
            t.scrollToItem(t.item(best, 0), QAbstractItemView.EnsureVisible)
            self.auto = False

    def play(self, sec, end=None, follow=True, src=None):
        """src: tabula, kurā atskaņošana palaista - tikai tajā iezīme seko skaņai."""
        if self.res and self.res["audio"] is None and self.loader and self.loader.isRunning():
            return self.stat.setText("Ieraksts vēl tiek nolasīts – atskaņot varēs pēc brīža.")
        if not self.res or self.res["audio"] is None or sec is None:
            return
        a, z = max(0, sec - .3), min(self.res["duration"], end if end else sec + PLAY)
        x = self.res["audio"][int(a * SR):int(z * SR)]
        winsound.PlaySound(None, 0)
        p = os.path.join(tempfile.gettempdir(), "rakstu_vietu_meistars.wav")
        with wave.open(p, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(SR)
            f.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
        winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC)
        self.playing = (time.time(), a, z, follow, src or self.tabs.currentWidget())
        self.clock.start()

    def stop_sound(self):
        winsound.PlaySound(None, 0)
        self.playing = None
        self.clock.stop()

    # ---- izvēlne, labošana, kopēšana ----
    def selected(self, t):
        return sorted({i.row() for i in t.selectedItems()})

    def menu(self, t, pos):
        r = t.rowAt(pos.y())
        sel = self.selected(t)
        if r >= 0 and r not in sel:
            t.selectRow(r)
            sel = [r]
        n = len(sel)
        m = QMenu(self)
        act = lambda text, f, on=True: m.addAction(text, f).setEnabled(on)
        ed = self.editing() and r >= 0
        one = ed and n == 1
        if t is self.t1:
            act("Alternatīvas (citas atbilstošas rakstuvietas)…", lambda: self.alternatives(r), one)
            act(f"Pārbaudīt iezīmētās pēc teiktā ({n})…\t{K.nice("parbaudit")}", lambda: self.check_hits(sel), ed)
            act(f"Izlabot iezīmētās pēc teiktā ({n})", lambda: self.check_hits(sel, direct=True), ed)
            act(f"Labot rakstuvietu (atsauci)…\t{K.nice("labot")}", lambda: self.edit_ref(r), one)
            act("Labot / saīsināt Bībeles tekstu titram…", lambda: self.edit_text(r), one)
            act(f"Titrā viss Bībeles teksts – nesaīsināt ({n})", lambda: self.set_full(sel, True), ed)
            act(f"Titrā automātiski – tikai runā teiktā daļa ({n})", lambda: self.set_full(sel, False), ed)
            act("Labot sākumu un beigas (runā teikts)…", lambda: self.edit_time(r), one)
            act("Atvērt transkriptā", lambda: self.to_transcript(t.item(r, 0).data(Qt.UserRole)), r >= 0)
            m.addSeparator()
            act(f"Atzīmēt iezīmētās ({n})\t{K.nice("kekitis")}", lambda: self.check_rows(t, True, sel), ed)
            act(f"Noņemt atzīmi iezīmētajām ({n})", lambda: self.check_rows(t, False, sel), ed)
            m.addSeparator()
            act("Pievienot izlaistu rakstuvietu (pēc laika)…", lambda: self.add_hit(t.item(r, 0).data(Qt.UserRole) if r >= 0 else 0), self.editing())
            act(f"Dzēst iezīmētās rindas ({n})\t{K.nice("dzest")}", lambda: self.delete_rows(t, sel), ed)
        elif t in (self.t2, self.t2b):
            act(f"Labot rindu…\t{K.nice("labot")}", lambda: self.edit_line(r, t), one)
            act(f"Pievienot rakstuvietu šajā vietā ({n} rindas)…" if n > 1 else "Pievienot rakstuvietu šajā vietā…",
                lambda: self.add_hit(min(self.line_span(q, t)[0] for q in sel), max(self.line_span(q, t)[1] for q in sel)),
                ed and not self.res.get("posms"))
            hi = self.active_hit()
            nm = f"{self.res['hits'][hi]['ref']}" if hi is not None else "(rakstuvietu tabulā nav izvēlēta)"
            if r >= 0:
                a_, z_ = self.line_span(r, t)
                m.addSeparator()
                act(f"Likt kā sākumu: {nm}  ← {I.fmt(a_)}\t{K.nice("sakums")}", lambda: self.set_edge("start", a_), ed and hi is not None)
                act(f"Likt kā beigas: {nm}  ← {I.fmt(z_)}\t{K.nice("beigas")}", lambda: self.set_edge("end", z_), ed and hi is not None)
                m.addSeparator()
            act(f"Dzēst iezīmēto rindu tekstu ({n})\t{K.nice("dzest")}", lambda: self.delete_rows(t, sel), ed)
        elif t is self.t4:
            act(f"Labot sākumu un beigas…\t{K.nice("labot")}", lambda: self.edit_time(r, frase=True), one)
            act(f"Atzīmēt iezīmētās ({n})\t{K.nice("kekitis")}", lambda: self.check_rows(t, True, sel), ed)
            act(f"Noņemt atzīmi iezīmētajām ({n})", lambda: self.check_rows(t, False, sel), ed)
            act(f"Dzēst iezīmētās rindas ({n})\t{K.nice("dzest")}", lambda: self.delete_rows(t, sel), ed)
        m.addSeparator()
        act("Kopēt šūnas tekstu", lambda: QApplication.clipboard().setText(t.itemAt(pos).text()), t.itemAt(pos) is not None)
        act("Kopēt iezīmētās rindas\tCtrl+C", lambda: self.copy(t), bool(t.selectedItems()))
        act("Rādīt tekstu (var iezīmēt un kopēt)…", lambda: self.show_text(t, t.itemAt(pos)), t.itemAt(pos) is not None)
        m.addSeparator()
        act(f"Atsaukt\t{K.nice("atsaukt")}", lambda: self.do_undo(True), self.editing() and bool(self.undo))
        act(f"Atkārtot\t{K.nice("atkartot")}", lambda: self.do_undo(False), self.editing() and bool(self.redo))
        m.exec(t.viewport().mapToGlobal(pos))

    def head_menu(self, t, at):
        """✓ kolonnas virsraksts: kuras rindas rādīt, atzīmēt visas, kārtot pēc laika."""
        m = QMenu(self)
        k = self.only.currentIndex()
        for i, txt in enumerate(("Rādīt visas rindas", "Rādīt tikai atzīmētās", "Rādīt tikai neatzīmētās")):
            a = m.addAction(txt)
            a.setCheckable(True)
            a.setChecked(i == k)
            a.triggered.connect(lambda _=False, i=i: self.only.setCurrentIndex(i))
        m.addSeparator()
        vis = [r for r in range(t.rowCount()) if not t.isRowHidden(r)]
        m.addAction(f"Atzīmēt visas redzamās ({len(vis)})", lambda: self.check_rows(t, True, vis)).setEnabled(self.editing() and bool(vis))
        m.addAction("Noņemt atzīmi visām redzamajām", lambda: self.check_rows(t, False, vis)).setEnabled(self.editing() and bool(vis))
        m.addSeparator()
        m.addAction("Kārtot pēc laika", lambda: t.sortByColumn(0, Qt.AscendingOrder))
        m.exec(at)

    def ix(self, t, r):
        return t.item(r, 0).data(IDX)

    def copy(self, t):
        rows_ = sorted({i.row() for i in t.selectedItems()})
        QApplication.clipboard().setText("\n".join("\t".join(t.item(r, c).text() for c in range(t.columnCount())) for r in rows_))

    def show_text(self, t, it):
        d = QDialog(self)
        d.setWindowTitle(t.horizontalHeaderItem(it.column()).text())
        d.resize(640, 240)
        e = QPlainTextEdit(self.res["hits"][self.ix(t, it.row())]["text"] if t is self.t1 and it.column() == 7 else it.text())
        e.setReadOnly(True)
        v = QVBoxLayout(d)
        v.addWidget(e)
        b = QDialogButtonBox(QDialogButtonBox.Close)
        b.rejected.connect(d.reject)
        v.addWidget(b)
        self.wait(d, "teksts")

    def need_engine(self):
        if self.engine is None:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            self.engine = Engine()
            QApplication.restoreOverrideCursor()
        return self.engine

    # ---- logi, kas neaizsedz galveno logu; logu izmēri ----
    def wait(self, d, key, keep=lambda: False):
        """Logs nebloķē galveno logu. Klikšķis galvenajā logā to aizver (atceļ), ja tajā nekas nav mainīts;
        ja ir mainīts, logs paliek atvērts blakus. True = nospiests OK, un darbs pa to laiku nav nomainīts."""
        res0 = self.res
        d.setWindowModality(Qt.NonModal)
        self.restore(d, key)
        for d0, _ in list(self.dlgs):                         # tāds pats logs jau ir vaļā (palicis blakus): vecais aizveras,
            if d0 is not d and d0.property("rvm") == key:      # citādi tā pogas vairs nedarbotos, kamēr vaļā ir jaunais
                log.info("Logs “%s” atvērts vēlreiz: iepriekšējais aizvērts", key)
                d0.reject()
        d.setProperty("rvm", key)
        loop = QEventLoop()
        d.finished.connect(loop.quit)
        self.dlgs.append((d, keep))
        d.show()
        d.raise_()
        d.activateWindow()
        loop.exec()
        self.dlgs = [x for x in self.dlgs if x[0] is not d]
        self.remember(d, key)
        return d.result() == QDialog.Accepted and self.res is res0 and self.editing()

    def main_clicked(self):
        """Klikšķis galvenajā logā: atvērtie logi, kuros nekas nav mainīts, aizveras."""
        for d, keep in list(self.dlgs):
            if d.isVisible() and not keep():
                d.reject()

    def remember(self, w, key):
        g = w.normalGeometry() if w is self else w.geometry()
        L = dict(I.get("logi"))
        L[key] = [g.x(), g.y(), g.width(), g.height()] + ([int(self.isMaximized())] if w is self else [])
        if w is self and self.t2b.isVisible():
            L["dalitajs"] = self.split.sizes()
        I.put("logi", L)

    def restore(self, w, key):
        L = I.get("logi")
        g = L.get(key)
        if w is self and L.get("dalitajs"):
            self.split.setSizes(L["dalitajs"])
        if not g or len(g) < 4:
            return
        x, y, wd, ht = g[:4]
        if QGuiApplication.screenAt(QPoint(x + wd // 2, y + 10)) is None:       # tāda ekrāna vairs nav: tikai izmērs
            w.resize(wd, ht)
        else:
            w.setGeometry(x, y, wd, ht)
        if w is self:
            self.maxed = len(g) > 4 and bool(g[4])

    def ask_line(self, title, label, text=""):
        d = QDialog(self)
        d.setWindowTitle(title)
        e = QLineEdit(text)
        e.setMinimumWidth(380)
        b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        b.accepted.connect(d.accept)
        b.rejected.connect(d.reject)
        v = QVBoxLayout(d)
        v.addWidget(QLabel(label, wordWrap=True))
        v.addWidget(e)
        v.addWidget(b)
        ok = self.wait(d, "rinda", lambda: e.text() != text)
        return e.text(), ok

    def ask_text(self, title, text, note="", breaks=False):
        """breaks: tukša rinda tekstā paliek (titra robeža)."""
        d = QDialog(self)
        d.setWindowTitle(title)
        d.resize(640, 220)
        e = QPlainTextEdit(text)
        b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        b.accepted.connect(d.accept)
        b.rejected.connect(d.reject)
        v = QVBoxLayout(d)
        if note:
            v.addWidget(QLabel(note, wordWrap=True))
        v.addWidget(e)
        v.addWidget(b)
        ok = self.wait(d, "teksts_labot", lambda: e.toPlainText() != text)
        if breaks:
            return veg_veidne.BREAK.join(" ".join(x.split()) for x in re.split(r"\n\s*\n", e.toPlainText()) if x.strip()), ok
        return " ".join(e.toPlainText().split()), ok

    # ---- atsaukšana ----
    def snapshot(self):
        return json.dumps({k: self.res.get(k) for k in UNDO}, ensure_ascii=False)

    def reset_undo(self):
        self.undo.clear()
        self.redo.clear()
        self.last = self.snapshot() if self.res else None

    def commit(self):
        if not self.res:
            return
        cur = self.snapshot()
        if self.last is not None and cur != self.last:
            self.undo.append(self.last)
            del self.undo[:-60]
            self.redo.clear()
        self.last = cur

    def do_undo(self, back):
        if not self.editing():
            return
        src, dst = (self.undo, self.redo) if back else (self.redo, self.undo)
        if not src:
            return self.stat.setText("Nav ko atsaukt." if back else "Nav ko atkārtot.")
        self.stop_sound()
        dst.append(self.last)
        self.last = src.pop()
        for k, v in json.loads(self.last).items():
            if v is None:
                self.res.pop(k, None)
            else:
                self.res[k] = v
        log.info("Atsaukts (Ctrl+Z)" if back else "Atkārtots (Ctrl+Y)")
        self.redraw()
        self.stat.setText(("Atsaukts." if back else "Atkārtots.") + f" Atsaucami soļi: {len(self.undo)}, atkārtojami: {len(self.redo)}.")

    # ---- darbības ar iezīmētajām rindām; taustiņi ----
    def delete_rows(self, t, rows=None):
        if not self.editing():
            return
        rows = self.selected(t) if rows is None else rows
        if not rows or t not in (self.t1, self.t2, self.t2b, self.t4):
            return
        self.stop_sound()
        if t in (self.t2, self.t2b):
            return self.delete_lines(t, rows)
        L = self.res["hits"] if t is self.t1 else self.res["frazes"]
        for i in sorted({self.ix(t, r) for r in rows}, reverse=True):
            log.info("Dzēsta rinda: %s %s", hms(L[i]["start"]), L[i].get("ref") or L[i].get("kind"))
            L.pop(i)
        self.changed()
        self.stat.setText(f"Dzēstas rindas: {len(rows)}. {K.nice('atsaukt')}: atsaukt.")

    def delete_lines(self, t, rows):
        L = sorted((self.lines[self.ix(t, r)] for r in rows), key=lambda x: x[3] or (-1, 0, 0), reverse=True)
        for a, z, x, ptr in L:                                  # no beigām, lai vārdu numuri nesajūk
            if not ptr:
                continue
            k, i0, i1 = ptr
            seg = self.res["segments"][k]
            seg["words"] = labot.replace_line(seg["words"], i0, i1, "")
            if not seg["words"]:
                self.res["segments"].pop(k)
            log.info("Dzēsta transkripta rinda %s: %s", hms(a), x)
        for a, z, _, _ in L:
            self.after_transcript_edit(a, z)
        self.changed()
        self.stat.setText(f"Dzēstas transkripta rindas: {len(L)}. {K.nice('atsaukt')}: atsaukt.")

    def check_rows(self, t, on, rows=None):
        if not self.editing() or t not in (self.t1, self.t4):
            return
        rows = self.selected(t) if rows is None else rows
        L = self.res["hits"] if t is self.t1 else self.res["frazes"]
        for r in rows:
            L[self.ix(t, r)]["sel"] = on
        log.info("%s %d rindām", "Atzīmēts" if on else "Noņemta atzīme", len(rows))
        self.changed()

    def toggle_rows(self, t):
        rows = self.selected(t)
        if rows and t in (self.t1, self.t4):
            self.check_rows(t, not all(t.item(r, 0).checkState() == Qt.Checked for r in rows), rows)

    def play_row(self, t):
        r = t.currentRow()
        if r >= 0 and t.item(r, 0):
            self.play(t.item(r, 0).data(Qt.UserRole), src=t)

    def edit_row(self, t):
        r = t.currentRow()
        if r < 0 or not self.editing():
            return
        if t is self.t1:
            self.edit_ref(r)
        elif t in (self.t2, self.t2b):
            self.edit_line(r, t)
        elif t is self.t4:
            self.edit_time(r, frase=True)

    def focus_find(self):
        self.find.setFocus()
        self.find.selectAll()

    def escape(self):
        self.stop_sound()
        if self.find.text():
            self.find.clear()
        self.tabs.currentWidget().clearSelection()

    def save_now(self):
        if self.editing():
            self.store(force=True)
            self.flush()
            self.stat.setText(f"Saglabāts: {self.folder}" + {"uzreiz": "  (saglabājas arī pats pēc katras izmaiņas)",
                              "minute": "  (saglabājas arī pats reizi minūtē)", "izslegts": ""}[I.get("saglabasana")])

    def save_as(self):
        """Projekta kopija citā mapē (piem., lai sadalītu darbu); tālāk strādā ar kopiju."""
        if not self.editing() or not self.folder:
            return
        src = Path(self.folder)
        p, _ = QFileDialog.getSaveFileName(self, "Saglabāt kā: jaunās projekta mapes nosaukums", str(src.parent / f"{src.name} (kopija)"),
                                           "Projekta mape (*)", options=QFileDialog.DontConfirmOverwrite)
        if not p:
            return
        d = Path(p)
        d = d.with_suffix("") if d.suffix.lower() == ".json" else d
        if d.exists() and any(d.iterdir()):
            return QMessageBox.warning(self, NAME, f"Mape {d} jau eksistē un nav tukša. Izvēlies citu nosaukumu.")
        self.flush()
        try:
            d.mkdir(parents=True, exist_ok=True)
            for x in src.iterdir():
                if x.is_file() and not x.name.startswith("projekts ") and not x.name.endswith(".tmp"):
                    shutil.copy2(x, d / x.name)
        except OSError as e:
            return QMessageBox.warning(self, NAME, f"Neizdevās nokopēt: {e}")
        log.info("Saglabāts kā: %s -> %s", src, d)
        self.folder = str(d)
        self.store(force=True)
        I.remember("pedejie_projekti", d / "projekts.json")
        self.stat.setText(f"Saglabāts kā: {d}. Tālāk strādā ar šo kopiju; oriģināls paliek {src}.")

    # ---- transkripts blakus ----
    def set_side(self, on):
        I.put("transkripts_blakus", bool(on))
        self.t2b.setVisible(on)
        if on:
            if self.res and not self.t2b.rowCount():
                self.fill()
            self.side_follow(self.tabs.currentWidget())
        QTimer.singleShot(50, self.fit)

    def side_follow(self, t):
        if self.auto or self.syncing or not self.sync.isChecked():       # bez sinhronizācijas: tikai ar “↗ atvērt”
            return
        if self.t2b.isVisible() and t is self.tabs.currentWidget():
            r = t.currentRow()
            if r >= 0 and t.item(r, 0):
                self.side_to(t.item(r, 0).data(Qt.UserRole))

    def side_to(self, sec):
        best, bt = None, -1e9
        for r in range(self.t2b.rowCount()):
            x = self.t2b.item(r, 0).data(Qt.UserRole)
            if x is not None and bt < x <= sec + .3:
                best, bt = r, x
        if best is not None:
            self.syncing = True
            self.t2b.selectRow(best)
            self.syncing = False
            self.t2b.scrollToItem(self.t2b.item(best, 0), QAbstractItemView.PositionAtCenter)

    def back_follow(self):
        """Transkripts blakus -> rakstuvietu tabula: izvēlas rakstuvietu, kas ir šajā vietā, vai nākamo."""
        if self.syncing or not self.res or not self.sync.isChecked() or not self.t2b.isVisible() or self.tabs.currentWidget() is not self.t1:
            return
        r = self.t2b.currentRow()
        sec = self.t2b.item(r, 0).data(Qt.UserRole) if r >= 0 and self.t2b.item(r, 0) else None
        if sec is None:
            return
        best, key = -1, None
        for q in range(self.t1.rowCount()):
            if self.t1.isRowHidden(q):
                continue
            h = self.res["hits"][self.ix(self.t1, q)]
            k = (0, -h["start"]) if h["start"] - .3 <= sec <= h["end"] else (1, h["start"]) if h["start"] > sec else None
            if k is not None and (key is None or k < key):
                best, key = q, k
        if best >= 0 and self.t1.currentRow() != best:
            self.syncing = True
            self.t1.selectRow(best)
            self.t1.scrollToItem(self.t1.item(best, 0), QAbstractItemView.EnsureVisible)
            self.syncing = False

    # ---- labošana ----
    def edit_ref(self, r):
        self.stop_sound()
        h = self.res["hits"][self.ix(self.t1, r)]
        x, ok = self.ask_line("Labot rakstuvietu", "Rakstuvieta, piemēram, Jāņa 3:16:", h["ref"])
        if not ok or not x.strip() or x.strip() == h["ref"]:
            return
        f = self.need_engine().lookup(x, self.trn())
        if not f:
            return QMessageBox.warning(self, NAME, "Tādu rakstuvietu Bībelē neatradu: " + x)
        log.info("Labota rakstuvieta %s: %s -> %s", hms(h["start"]), h["ref"], f[0])
        h.update(ref=f[0], text=f[1], key=f[2], conf="labots", note="labots ar roku", sel=True, tr=self.trn())
        h.pop("own", None)
        self.changed()

    def edit_text(self, r):
        self.stop_sound()
        h = self.res["hits"][self.ix(self.t1, r)]
        x, ok = self.ask_text(f"Bībeles teksts titram: {h['ref']}", h["text"],
                              "Izlabo vai saīsini tekstu tieši tā, kā tam jābūt titrā. Ja vajag, sāc ar (..). Programma šo tekstu vairs nesaīsina: "
                              "ja tas neietilpst vienā titrā (4 rindas), tas tiek sadalīts vairākos. Tukša rinda = jauns titrs šajā vietā. "
                              "Viss izdzēsts = atjaunot oriģinālo tekstu (automātiski).", breaks=True)
        if not ok:
            return
        log.info("Labots Bībeles teksts %s %s: %s", hms(h["start"]), h["ref"], x or "(atjaunots oriģinālais)")
        if not x:
            f = self.need_engine().lookup(h["ref"], self.trn())
            if f:
                h.update(text=f[1], tr=self.trn())
            h.pop("own", None)
            h.pop("pilns", None)
        elif x != h["text"]:
            h.update(text=x, own=True, conf="labots", note="teksts labots ar roku", sel=True)
        self.changed()

    def edit_time(self, r, frase=False):
        self.stop_sound()
        x = (self.res["frazes"] if frase else self.res["hits"])[self.ix(self.t4 if frase else self.t1, r)]
        got = TimeDialog(self, "Sākums un beigas", x["start"], x["end"],
                         "Titrs un marķieri sāksies un beigsies šajos laikos." if not frase else "").get()
        if not got:
            return
        a, b, words = got
        log.info("Labots laiks (%s): %s–%s -> %s–%s", "frāze" if frase else x.get("ref"), I.fmt(x["start"]), I.fmt(x["end"]), I.fmt(a), I.fmt(b))
        if frase:
            x.update(start=a, end=b, text=words, sel=True)
        else:
            x.update(start=a, end=b, said=words, conf="labots", note="laiks labots ar roku", sel=True)
        self.changed()

    def line_span(self, r, t=None):
        a, z, _, _ = self.lines[self.ix(t or self.t2, r)]
        return a, z

    def set_full(self, rows, on):
        """on: titrā viss Bībeles teksts (programma nesaīsina, garu sadala). Citādi: atpakaļ uz automātisko."""
        E = self.need_engine() if not on else None
        for r in rows:
            h = self.res["hits"][self.ix(self.t1, r)]
            if on:
                h.update(pilns=True, conf="labots", sel=True)
            else:
                h.pop("pilns", None)
                if h.pop("own", None):
                    f = E.lookup(h["ref"], self.trn())
                    if f:
                        h.update(text=f[1], tr=self.trn())
            log.info("Titra teksts %s %s: %s", hms(h["start"]), h["ref"], "pilns" if on else "automātiski")
        self.changed()

    def pick_ref(self, h, title="Kura rakstuvieta šī ir?"):
        """Ieteikumi pēc tur teiktā un konteksta, un lauks, kur ierakstīt pašam.
        -> (atsauce, teksts, atslēga); () = bez rakstuvietas; None = atcelts."""
        E = self.need_engine()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.stat.setText("Meklēju, kura rakstuvieta tur teikta (pirmajā reizē ielādē modeli)…")
        QApplication.processEvents()
        try:
            A = E.alternatives(self.res, dict(h, key=None, text=""), check=True)
        except Exception as e:
            log.warning("Ieteikumus neizdevās atrast: %r", e)
            A = []
        finally:
            QApplication.restoreOverrideCursor()
        self.stat.setText("")
        d = QDialog(self)
        d.setWindowTitle(title)
        d.resize(900, 500)
        t = table(["Atbilstība", "Rakstuvieta", "Kāpēc", "Bībeles teksts"], (3,))
        for i, a in enumerate(A):
            add(t, [f"{a[2]} %", a[0], a[4], a[1]], h["start"], i)
            t.item(i, 0).setData(KEY, float(a[2]))
        t.setSortingEnabled(True)
        t.sortByColumn(0, Qt.DescendingOrder)
        t.resizeRowsToContents()
        if A:
            t.selectRow(0)
        e = QLineEdit(placeholderText="vai ieraksti pats, piemēram: Jāņa 3:16")
        v = QVBoxLayout(d)
        v.addWidget(QLabel(f"Runā teikts ({I.fmt(h['start'])} – {I.fmt(h['end'])}): {h['said'] or '(nav vārdu)'}\n\n"
                           "Ieteikumi pēc teiktā un tuvākā konteksta. Izvēlies (dubultklikšķis) vai ieraksti rakstuvietu pats.", wordWrap=True))
        v.addWidget(t)
        v.addWidget(e)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.addButton("Lietot", QDialogButtonBox.AcceptRole)
        none = bb.addButton("Pievienot bez rakstuvietas (norādīšu vēlāk)", QDialogButtonBox.ActionRole)
        st = {}
        none.clicked.connect(lambda: (st.update(none=True), d.accept()))
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        t.cellDoubleClicked.connect(lambda *_: d.accept())
        v.addWidget(bb)
        if not self.wait(d, "ieteikumi", lambda: bool(e.text())):
            return None
        if st.get("none"):
            return ()
        if e.text().strip():
            f = E.lookup(e.text(), self.trn())
            if not f:
                QMessageBox.warning(self, NAME, "Tādu rakstuvietu Bībelē neatradu: " + e.text())
            return f or None
        if t.currentRow() < 0:
            return ()
        a = A[t.item(t.currentRow(), 0).data(IDX)]
        return E.lookup(a[0], self.trn()) or (a[0], a[1], a[3])

    def add_hit(self, a, z=None):
        """Izlaista rakstuvieta: vispirms laiks (kur to saka), tad programma pati piedāvā, kura tā ir."""
        self.stop_sound()
        got = TimeDialog(self, "Kur runātājs saka rakstuvietu?", a or 0, z or min(self.res["duration"], (a or 0) + 6),
                         "Norādi sākumu un beigas (vari atskaņot un precizēt). Pēc tam programma piedāvās rakstuvietas pēc tur teiktā.").get()
        if not got:
            return
        s, e, words = got
        h = dict(type="pievienota", key=[0, 0, 0, 0], text="", conf="labots", note="pievienota ar roku", ref="? (jānorāda)",
                 start=s, end=e, said=words, sel=False, tr=self.trn())
        f = self.pick_ref(h)
        if f is None:
            return
        if f:
            h.update(ref=f[0], text=f[1], key=f[2], sel=True)
        log.info("Pievienota rakstuvieta %s %s", I.fmt(s), h["ref"])
        self.res["hits"].append(h)
        self.res["hits"].sort(key=lambda x: x["start"])
        self.changed()

    def span(self, a, z):
        return " ".join(w[0] for g in self.res["segments"] for w in g["words"] if a <= (w[1] + w[2]) / 2 <= z)

    def after_transcript_edit(self, a, z):
        """Frāzes un "Runā teikts" seko izlabotajam transkriptam."""
        for f in self.res["frazes"]:
            if f["start"] < z and f["end"] > a:
                f["text"] = self.span(f["start"], f["end"])
                f["title"] = f["text"][:80]
        for h in self.res["hits"]:
            if h["start"] <= z + .3 and h["end"] >= a - .3:
                h["said"] = self.span(h["start"] - .05, h["end"] + .05) or h["said"]

    def edit_line(self, r, t=None):
        self.stop_sound()
        a0, z0, txt, ptr = self.lines[self.ix(t or self.t2, r)]
        if not ptr:
            return
        x, ok = self.ask_text("Labot rindu", txt)
        if not ok or x == txt:
            return
        i = next((j for j, L in enumerate(self.lines) if L[0] == a0 and L[2] == txt and L[3]), None)   # kamēr logs bija vaļā, varēja mainīties
        if i is None:
            return
        k, a, b = self.lines[i][3]
        seg = self.res["segments"][k]
        seg["words"] = labot.replace_line(seg["words"], a, b, x)
        if not seg["words"]:
            self.res["segments"].pop(k)
        log.info("Labota transkripta rinda %s: %s -> %s", hms(a0), txt, x)
        self.after_transcript_edit(a0, z0)
        self.changed()
        self.learn(txt, x)

    def ask_yes(self, text):
        return QMessageBox.question(self, NAME, text) == QMessageBox.Yes

    def learn(self, old, new):
        """Mācās no transkripta labojumiem: ja vārds izlabots atkārtoti vai tāds pats ir vēl citur,
        piedāvā izlabot visur un turpmāk labot pašai (lietotāja labojumi.txt)."""
        import difflib
        core = lambda w: re.sub(r"^\W+|\W+$", "", w)
        A, B = [core(w) for w in old.split()], [core(w) for w in new.split()]
        pairs = []
        for op, a0, a1, b0, b1 in difflib.SequenceMatcher(None, [w.lower() for w in A], [w.lower() for w in B], autojunk=False).get_opcodes():
            a, b = " ".join(A[a0:a1]), " ".join(B[b0:b1])
            if op == "replace" and a1 - a0 <= 3 and 0 < b1 - b0 <= 3 and len(a) >= 4 and a.lower() != b.lower() and "=" not in a + b and "#" not in a + b:
                pairs.append((a, b))
        if not pairs:
            return
        f = I.global_dir() / "iemacitais.json"
        try:
            M = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            M = {}
        known = {" ".join(x).lower() for x, _ in labot.rules()}
        todo = []
        for a, b in pairs:
            k = f"{a.lower()} = {b}"
            M[k] = M.get(k, 0) + 1
            words = [core(w[0]).lower() for s in self.res["segments"] for w in s["words"]]
            q = a.lower().split()
            more = sum(words[i:i + len(q)] == q for i in range(len(words)))
            if a.lower() not in known and (M[k] >= 2 or more):
                todo.append((a, b, M[k], more))
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(M, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as e:
            log.warning("Neizdevās saglabāt %s: %s", f, e)
        for a, b, cnt, more in todo:
            if not self.ask_yes(f"Tu izlaboji “{a}” → “{b}”" + (f" (jau {cnt}. reizi)" if cnt > 1 else "") + "."
                                + (f"\nŠajā transkriptā “{a}” ir vēl {more} vietās." if more else "")
                                + "\n\nVai izlabot visur šajā transkriptā un turpmāk labot pašai?\n"
                                f"(Labojums tiks ierakstīts failā {I.user_rules().name}; to var atvērt Iestatījumos.)"):
                continue
            try:
                with open(I.user_rules(), "a", encoding="utf-8") as u:
                    u.write(f"\n{a} = {b}    # iemācīts {time.strftime('%Y-%m-%d')}")
            except OSError as e:
                log.warning("Neizdevās papildināt labojumu failu: %s", e)
            rule = [(a.split(), b.split())]
            for s in self.res["segments"]:
                s["words"] = [list(w) for w in labot.clean(s["words"], rule)]
            log.info("Iemācīts labojums: %s = %s (vēl %d vietas)", a, b, more)
            self.after_transcript_edit(0, self.res["duration"])
            self.changed()
            self.stat.setText(f"Iemācīts: “{a}” → “{b}”. Izlabots vēl {more} vietās; turpmāk labosies pats. {K.nice('atsaukt')} atsauc izmaiņas transkriptā.")

    def to_transcript(self, sec):
        if sec is None or not self.res:
            return
        if self.t2b.isVisible():
            return self.side_to(sec)
        best, bt = None, -1e9
        for r in range(self.t2.rowCount()):
            x = self.t2.item(r, 0).data(Qt.UserRole)
            if bt < x <= sec + .3:
                best, bt = r, x
        self.tabs.setCurrentWidget(self.t2)
        if best is not None:
            self.t2.setRowHidden(best, False)
            self.t2.selectRow(best)
            QTimer.singleShot(60, lambda: self.t2.scrollToItem(self.t2.item(best, 0), QAbstractItemView.PositionAtCenter))

    # ---- projekti ----
    def show_project(self):
        if not self.folder:
            return self.proj.setText("")
        self.proj.setText(f'Projekts: <a href="p">{Path(self.folder).name}</a>'
                          + (" · <b>nav saglabāts</b>" if self.dirty else f" · saglabāts {self.saved_at}" if self.saved_at else ""))
        self.proj.setToolTip(f"{self.folder}\nSaglabāšana: {I.SAGLABASANA[I.get('saglabasana')]}. Klikšķis: atvērt mapi.")
        self.setWindowTitle(f"{NAME} — {Path(self.folder).name}{' *' if self.dirty else ''}")

    def recent_menu(self):
        m = self.old.menu()
        m.clear()
        m.setToolTipsVisible(True)
        L = [x for x in I.get("pedejie_projekti") if Path(x).exists()]
        for x in L:
            m.addAction(Path(x).parent.name, lambda x=x: self.load_project(x)).setToolTip(x)
        if not L:
            m.addAction("(vēl nav neviena projekta)").setEnabled(False)
        m.addSeparator()
        m.addAction(f"Atvērt citu projektu…\t{K.nice("atvert")}", self.open_old)
        m.addAction(f"Saglabāt kā… (kopija citā mapē)\t{K.nice("saglabat_ka")}", self.save_as).setEnabled(self.editing())
        m.addAction("Atvērt rezultātu mapi", lambda: os.startfile(I.results()))

    def open_old(self):
        if not self.pick.isEnabled():
            return
        f, _ = QFileDialog.getOpenFileName(self, "Izvēlies projekts.json", str(I.results()), "Projekts (projekts*.json)")
        if f:
            self.load_project(f)

    def loading(self, text):
        """Ielādes statuss: kustīga josla un precīzi, kas notiek."""
        self.bar.setRange(0, 0)
        self.stat.setText(text)
        QApplication.processEvents()

    def loaded(self, text=""):
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        if text:
            self.stat.setText(text)

    def load_project(self, f):
        self.stop_sound()
        if not self.flush(ask=True):
            return
        t0 = time.time()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.loading(f"Atveru projektu: lasu {Path(f).name} ({Path(f).stat().st_size / 1e6:.1f} MB)…")
            res = open_project(f, audio=False)
        except (ValueError, KeyError, OSError) as e:
            QApplication.restoreOverrideCursor()
            self.loaded("")
            log.error("Neizdevās atvērt %s: %s", f, e)
            return QMessageBox.warning(self, NAME, f"Neizdevās atvērt: {e}")
        QApplication.restoreOverrideCursor()
        self.loaded("")
        if res.get("posms") == "apstrādā" or not res.get("segments"):
            if not Path(res.get("path", "")).is_file():
                return QMessageBox.warning(self, NAME, f"Šī ieraksta apstrāde netika pabeigta, un audio fails vairs nav atrodams:\n{res.get('path')}")
            if QMessageBox.question(self, NAME, f"Šī ieraksta apstrāde netika pabeigta:\n{res['path']}\n\nApstrādāt no jauna?") == QMessageBox.Yes:
                self.start(res["path"])
            return
        self.res, self.folder, self.dirty, self.exports, self.saved_at = res, str(Path(f).parent), False, False, ""
        I.PROJ = res.setdefault("iestatijumi", {})
        log.info("Atvērts projekts: %s", f)
        self.tr.blockSignals(True)
        self.tr.setCurrentIndex(list(I.TULKOJUMI).index(I.get("tulkojums")) if I.get("tulkojums") in I.TULKOJUMI else 0)
        self.tr.blockSignals(False)
        n = self.trn()
        if not self.res.get("posms") and self.res.get("tulkojums", "1965") != n:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            self.loading(f"Atveru projektu: Bībeles teksts – {I.TULKOJUMI[n]}…")
            self.need_engine().retext(self.res, n)
            QApplication.restoreOverrideCursor()
            self.store()
        I.remember("pedejie_projekti", f)
        self.reset_undo()
        self.drop.setText(Path(self.res["path"]).name)
        self.loading(f"Atveru projektu: aizpildu tabulas ({len(res.get('hits', []))} rakstuvietas, {len(res.get('segments', []))} transkripta gabali)…")
        self.fill()
        self.tabs.setCurrentIndex(1 if self.res.get("posms") else 0)
        self.busy(False)
        self.show_project()
        note = "  Transkripts vēl jāpārbauda: pēc tam spied “Meklēt rakstuvietas ▶”." if self.res.get("posms") else ""
        src = audio_source(res, f)
        if src is None:
            self.loaded(f"Atvērts: {self.folder}  (audio fails nav atrasts, atskaņot nevar){note}")
            return
        self.loading(f"Atvērts ({time.time() - t0:.1f} s). Nolasu ierakstu {src.name} ({src.stat().st_size / 1e6:.0f} MB) – "
                     f"var jau strādāt, atskaņot varēs pēc brīža…{note}")
        self.loader = AudioLoader(res, src)
        self.loader.done.connect(lambda r, a, err, note=note, t0=t0: self.audio_loaded(r, a, err, note, t0))
        self.loader.start()

    def audio_loaded(self, r, a, err, note, t0):
        if r is not self.res:                                 # pa to laiku atvērts cits projekts
            return
        r["audio"] = a
        if err:
            log.error("Audio neizdevās nolasīt: %s", err)
        self.loaded(f"Atvērts: {self.folder}" + (f"  (audio neizdevās nolasīt: {err})" if err else f"  (kopā {time.time() - t0:.1f} s)") + note)

    def trn(self):
        return list(I.TULKOJUMI)[self.tr.currentIndex()]

    def set_tr(self):
        n = self.trn()
        I.put("tulkojums", n)
        log.info("Tulkojums: %s", n)
        if self.editing() and not self.res.get("posms"):
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self.need_engine().retext(self.res, n)
            finally:
                QApplication.restoreOverrideCursor()
            self.changed()
            self.stat.setText(f"Bībeles teksts tagad: {I.TULKOJUMI[n]}. Ar roku labotie teksti palika.")

    def active_hit(self):
        """Rakstuvieta, kas izvēlēta rakstuvietu tabulā (arī ja tagad atvērts transkripts)."""
        r = self.t1.currentRow()
        if r < 0 or not self.res or self.t1.item(r, 0) is None:
            return None
        i = self.ix(self.t1, r)
        return i if i is not None and i < len(self.res["hits"]) else None

    def edge_key(self, which):
        """Ctrl+[ / Ctrl+]: iezīmētās transkripta rindas laiks kā rakstuvietas sākums / beigas."""
        t = self.t2b if self.t2b.hasFocus() or self.tabs.currentWidget() is not self.t2 and self.t2b.isVisible() else self.t2
        r = t.currentRow()
        if r < 0 or not self.editing() or t.isHidden():
            return
        a, z = self.line_span(r, t)
        self.set_edge(which, a if which == "start" else z)

    def set_edge(self, which, sec):
        i = self.active_hit()
        if i is None:
            return self.stat.setText("Vispirms izvēlies rakstuvietu tabulā “Rakstuvietas”.")
        h = self.res["hits"][i]
        a, z = h["start"], h["end"]
        if which == "start":
            a = sec
            if z <= a + .2:
                z = min(self.res["duration"], a + max(2.0, h["end"] - h["start"]))
        else:
            z = sec
            if z <= a + .2:
                return QMessageBox.warning(self, NAME, f"Beigas ({I.fmt(z)}) būtu pirms sākuma ({I.fmt(a)}). Vispirms liec sākumu.")
        log.info("Laiks no transkripta (%s): %s–%s -> %s–%s", h["ref"], I.fmt(h["start"]), I.fmt(h["end"]), I.fmt(a), I.fmt(z))
        h.update(start=a, end=z, said=self.span(a - .05, z + .05) or h["said"], conf="labots", note="laiks no transkripta", sel=True)
        self.changed()
        for r in range(self.t1.rowCount()):
            if self.ix(self.t1, r) == i:
                self.t1.setCurrentCell(r, 0)
                break
        self.stat.setText(f"{h['ref']}: {I.fmt(a)} – {I.fmt(z)}")

    def check_hits(self, rows_=None, direct=False):
        """Iezīmētās rakstuvietas vēlreiz pēc izlabotā transkripta un laika: der vai ieteikt citu. Pārējās netiek aiztiktas."""
        self.stop_sound()
        if not self.editing():
            return
        rows_ = self.selected(self.t1) if rows_ is None else rows_
        if not rows_:
            return QMessageBox.information(self, NAME, "Iezīmē rakstuvietu tabulā rindas, kuras pārbaudīt (Ctrl vai Shift + klikšķis).")
        idx = [self.ix(self.t1, r) for r in rows_]
        E = self.need_engine()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        out = []
        try:
            for j, i in enumerate(idx):
                self.stat.setText(f"Pārbaudu {j + 1}/{len(idx)}…" + (" (pirmajā reizē ielādē modeli)" if j == 0 else ""))
                QApplication.processEvents()
                h = self.res["hits"][i]
                out.append((i, h, *E.verify(self.res, h)))
        finally:
            QApplication.restoreOverrideCursor()
        self.stat.setText("")
        cnt = {k: sum(x[2] == k for x in out) for k in ("der", "mainīt", "pārbaudi")}
        if direct:
            todo = [(i, sug) for i, h, st, cur, sug in out if st == "mainīt"]
        else:
            d = QDialog(self)
            d.setWindowTitle(f"Pārbaude: {len(out)} rakstuvietas")
            d.resize(1050, 480)
            t = table(["✓", "Laiks", "Tagad", "Vērtējums", "Ieteikums", "Runā teikts"], (5,))
            col = {"der": "#2e7d32", "mainīt": "#c62828", "pārbaudi": "#b26a00"}
            for k, (i, h, st, cur, sug) in enumerate(out):
                add(t, ["", I.fmt(h["start"]), h["ref"], {"der": "der", "mainīt": "jāmaina", "pārbaudi": "noklausies"}[st] + (f" ({cur} %)" if cur else ""),
                        f"{sug[0]} – {sug[4]} ({sug[3]} %)" if sug else "", h["said"]], h["start"], k)
                it = t.item(k, 0)
                if sug:
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                    it.setCheckState(Qt.Checked if st == "mainīt" else Qt.Unchecked)
                t.item(k, 3).setForeground(QColor(col[st]))
            t.resizeRowsToContents()
            t.cellDoubleClicked.connect(lambda r, c: self.play(out[t.item(r, 0).data(IDX)][1]["start"], out[t.item(r, 0).data(IDX)][1]["end"] + .5, follow=False))
            v = QVBoxLayout(d)
            v.addWidget(QLabel(f"Der: {cnt['der']}.  Jāmaina: {cnt['mainīt']}.  Noklausies: {cnt['pārbaudi']}.\n"
                               "Pārbaudīts pēc pašreizējā transkripta un laika. “Jāmaina” – runātājs nosauc citu vietu vai citē citu pantu gandrīz vārds vārdā. "
                               "“Noklausies” – teiktais ar pantu sakrīt maz (bieži tā ir pārstāstīts vai brīvi citēts teksts): noklausies (dubultklikšķis) "
                               f"vai izmanto Alternatīvas. Ar ķeksīti atzīmētās nomainīs uz ieteikumu; {K.nice('atsaukt')} atsauc.", wordWrap=True))
            v.addWidget(t)
            bb = QDialogButtonBox(QDialogButtonBox.Cancel)
            bb.addButton("Izlabot atzīmētās", QDialogButtonBox.AcceptRole)
            bb.accepted.connect(d.accept)
            bb.rejected.connect(d.reject)
            v.addWidget(bb)
            ok = self.wait(d, "parbaude")
            self.stop_sound()
            if not ok:
                return
            todo = [(out[t.item(k, 0).data(IDX)][0], out[t.item(k, 0).data(IDX)][4]) for k in range(t.rowCount())
                    if t.item(k, 0).checkState() == Qt.Checked and out[t.item(k, 0).data(IDX)][4]]
        for i, a in todo:
            h = self.res["hits"][i]
            f = E.lookup(a[0], self.trn())
            log.info("Pārbaude %s: %s -> %s (%s %%, %s)", hms(h["start"]), h["ref"], a[0], a[3], a[4])
            h.update(ref=a[0], text=f[1] if f else a[1], key=f[2] if f else a[2], conf="labots", note=f"pārbaudīts (bija {h['ref']})", sel=True, tr=self.trn())
            h.pop("own", None)
        if todo:
            self.changed()
        self.stat.setText(f"Pārbaudītas {len(out)}: der {cnt['der']}, izlabotas {len(todo)}"
                          + (f", noklausies {cnt['pārbaudi']} (tās nav mainītas)" if cnt["pārbaudi"] else "") + "." + (f" {K.nice('atsaukt')} atsauc." if todo else ""))

    def alternatives(self, r):
        self.stop_sound()
        h = self.res["hits"][self.ix(self.t1, r)]
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.stat.setText("Meklēju alternatīvas (pirmajā reizē ielādē modeli)…")
        QApplication.processEvents()
        try:
            A = self.need_engine().alternatives(self.res, h if any(h.get("key") or ()) else dict(h, key=None, text=""))
        finally:
            QApplication.restoreOverrideCursor()
        self.stat.setText("")
        if not A:
            return QMessageBox.information(self, NAME, "Alternatīvas neatradu.")
        d = QDialog(self)
        d.setWindowTitle(f"Alternatīvas: {h['ref']}")
        d.resize(900, 460)
        t = table(["Atbilstība", "Rakstuvieta", "Kāpēc", "Bībeles teksts"], (3,))
        for i, a in enumerate(A):
            add(t, [f"{a[2]} %", a[0], a[4], a[1]], h["start"], i)
            t.item(i, 0).setData(KEY, float(a[2]))
        t.setSortingEnabled(True)
        t.sortByColumn(0, Qt.DescendingOrder)
        t.resizeRowsToContents()
        t.selectRow(0)
        v = QVBoxLayout(d)
        v.addWidget(QLabel(f"Runā teikts: {h['said']}\n\nSakārtots pēc atbilstības teiktajam un tuvākajam kontekstam, ņemot vērā arī visu teikto ap to. "
                           "“Paralēlā vieta”: tas pats teksts citā grāmatā. Dubultklikšķis vai “Lietot”: nomainīt rakstuvietu.", wordWrap=True))
        v.addWidget(t)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.addButton("Lietot izvēlēto", QDialogButtonBox.AcceptRole)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        t.cellDoubleClicked.connect(lambda *_: d.accept())
        v.addWidget(bb)
        if not self.wait(d, "alternativas") or t.currentRow() < 0:
            return
        a = A[t.item(t.currentRow(), 0).data(IDX)]
        f = self.need_engine().lookup(a[0], self.trn())
        log.info("Izvēlēta alternatīva %s: %s -> %s (%s %%)", hms(h["start"]), h["ref"], a[0], a[2])
        h.update(ref=a[0], text=f[1] if f else a[1], key=a[3], conf="labots", note=f"alternatīva (bija {h['ref']})", sel=True, tr=self.trn())
        h.pop("own", None)
        self.changed()

    # ---- iestatījumi un palīdzība ----
    def settings(self):
        """Iestatījumi pa sadaļām. Izmaiņas saglabājas uzreiz (iestatijumi.json vai projekts.json)."""
        d = QDialog(self)
        d.setWindowTitle("Iestatījumi")
        tabs = QTabWidget()
        v = QVBoxLayout(d)
        v.addWidget(tabs)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(d.reject)
        v.addWidget(bb)
        for title, build in (("Vispārīgi", self.set_general), ("Saglabāšana un faili", self.set_files), ("Resursi", self.set_resources),
                             ("Taustiņi", self.set_keys), ("Atjaunināšana", self.set_update)):
            w = QWidget()
            build(w, d)
            for c in w.findChildren(QComboBox):                 # gari ceļi nepadara logu ekrāna platumā
                c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                c.setMinimumContentsLength(24)
            tabs.addTab(w, title + ("  ● jauna versija" if title == "Atjaunināšana" and self.new_rel else ""))
        d.resize(860, 600)
        tabs.setCurrentIndex(getattr(self, "set_tab", 0))
        tabs.currentChanged.connect(lambda i: setattr(self, "set_tab", i))
        self.wait(d, "iestatijumi")

    def set_general(self, w, d):
        f = QFormLayout(w)
        scope = QComboBox()
        scope.addItems(["Visiem projektiem (globāli)", "Tikai šim projektam"])
        scope.setEnabled(self.res is not None)
        scope.setToolTip("Tikai šim projektam: vērtība tiek saglabāta projekts.json un atšķiras no globālās. "
                         "Projekta iestatījumi ir atzīmēti ar ●.")
        f.addRow("Mainīt:", scope)
        note = QLabel(wordWrap=True)
        f.addRow(note)
        proj = lambda: scope.currentIndex() == 1
        val = lambda k: I.get(k) if proj() else I.get(k, scope="global")
        rows = {}

        def setv(k, x):
            I.put(k, x, scope="project" if proj() else "global")
            eff = I.get("tulkojums")
            if k == "tulkojums" and eff != self.trn():
                self.tr.setCurrentIndex(list(I.TULKOJUMI).index(eff))
            if k in ("laiks", "fps") and self.res:
                self.fill()
            refresh()

        kind, fps = QComboBox(), QComboBox()
        kind.addItems(list(I.FORMATS.values()))
        fps.addItems([f"{x:g} fps" for x in I.FPS])
        kind.currentIndexChanged.connect(lambda i: setv("laiks", list(I.FORMATS)[i]))
        fps.currentIndexChanged.connect(lambda i: setv("fps", I.FPS[i]))
        tr = QHBoxLayout()
        tr.addWidget(kind)
        tr.addWidget(fps)
        rows["laiks"] = QLabel("Laika formāts:")
        f.addRow(rows["laiks"], tr)
        step = QComboBox()
        steps = [0.0, 0.01, 0.1, 0.5, 1.0, 5.0]
        step.addItems(["precīzi (1 kadrs / 0,01 s)", "0,01 s", "0,1 s", "0,5 s", "1 s", "5 s"])
        step.currentIndexChanged.connect(lambda i: setv("solis", steps[i]))
        rows["solis"] = QLabel("Laika solis:")
        f.addRow(rows["solis"], step)
        trc = QComboBox()
        trc.addItems(list(I.TULKOJUMI.values()))
        trc.currentIndexChanged.connect(lambda i: setv("tulkojums", list(I.TULKOJUMI)[i]))
        rows["tulkojums"] = QLabel("Bībeles tulkojums:")
        f.addRow(rows["tulkojums"], trc)
        vg = {}
        for k, lbl in (("uz_vegas", "“Uz VEGAS” liek:"), ("no_vegas", "“No VEGAS” nolasa:")):
            c = QComboBox()
            c.addItems(list(I.SATURS.values()))
            c.currentIndexChanged.connect(lambda i, k=k: setv(k, list(I.SATURS)[i]))
            c.setToolTip("Rakstuvietas kā titri, kā marķieri “rv” un “/” vai abi. Zaļie INTRO/REEL reģioni – vienmēr (pēc ķeksīšiem).")
            rows[k] = QLabel(lbl)
            f.addRow(rows[k], c)
            vg[k] = c
        side = QCheckBox("Transkripts blakus tabulai (visiem projektiem)")
        side.setChecked(self.side.isChecked())
        side.toggled.connect(self.side.setChecked)
        f.addRow("", side)
        reset = QPushButton("Šim projektam lietot globālos iestatījumus")
        reset.clicked.connect(lambda: ([I.unset_project(k) for k in I.PER_PROJECT], self.after_scope(), refresh()))
        f.addRow("", reset)
        widgets = dict(laiks=kind, fps=fps, solis=step, tulkojums=trc, **vg)

        def refresh():
            for k, x in widgets.items():
                x.blockSignals(True)
            kind.setCurrentIndex(list(I.FORMATS).index(val("laiks")))
            fps.setCurrentIndex(min(range(len(I.FPS)), key=lambda i: abs(I.FPS[i] - val("fps"))))
            fps.setEnabled(val("laiks") in ("kadri", "abs"))
            step.setCurrentIndex(min(range(len(steps)), key=lambda i: abs(steps[i] - float(val("solis") or 0))))
            trc.setCurrentIndex(list(I.TULKOJUMI).index(val("tulkojums")) if val("tulkojums") in I.TULKOJUMI else 0)
            for k, c in vg.items():
                c.setCurrentIndex(list(I.SATURS).index(val(k)))
            for k, x in widgets.items():
                x.blockSignals(False)
            own = [k for k in I.PER_PROJECT if I.PROJ is not None and k in I.PROJ]
            for k, lbl in rows.items():
                base = lbl.text().lstrip("● ")
                lbl.setText(("● " if k in own or k == "laiks" and "fps" in own else "") + base)
            reset.setEnabled(bool(own))
            note.setText(("Maina tikai šo projektu: " + Path(self.folder).name + ". " if proj() else
                          "Maina visiem projektiem. " + ("● – šim projektam ir savs iestatījums (tas paliek). " if own else ""))
                         + "Izmaiņas saglabājas uzreiz.")
        scope.currentIndexChanged.connect(lambda *_: refresh())
        refresh()

    def after_scope(self):
        """Pēc projekta iestatījumu atiestatīšanas: tulkojums un laiki kā globālie."""
        eff = I.get("tulkojums")
        if eff != self.trn():
            self.tr.setCurrentIndex(list(I.TULKOJUMI).index(eff))
        if self.res:
            self.fill()

    def set_files(self, w, d):
        f = QFormLayout(w)
        sv = QComboBox()
        sv.addItems(list(I.SAGLABASANA.values()))
        sv.setCurrentIndex(list(I.SAGLABASANA).index(I.get("saglabasana")))

        def save_mode(i):
            I.put("saglabasana", list(I.SAGLABASANA)[i], scope="global")
            log.info("Saglabāšana: %s", I.get("saglabasana"))
            if I.get("saglabasana") == "uzreiz" and self.dirty:
                self.store(force=True)
            self.show_project()
        sv.currentIndexChanged.connect(save_mode)
        sv.setToolTip("Ja izslēgta: saglabā ar Ctrl+S (vai bultiņa pie “Atvērt projektu”); aizverot vai atverot citu projektu programma jautā.")
        f.addRow("Projekta saglabāšana:", sv)

        def path_row(label, get, choose, tip, reset=None):
            """Ceļš ar pogām Mainīt, Atvērt un (ja reset) Noklusētais."""
            e = QLineEdit(str(get()))
            e.setReadOnly(True)
            e.setToolTip(tip)
            ch, op = QPushButton("Mainīt…"), QPushButton("Atvērt")
            ch.clicked.connect(lambda: (choose(), e.setText(str(get()))))
            op.clicked.connect(lambda: open_file(get()) if Path(get()).is_file() else os.startfile(Path(get())) if Path(get()).exists() else None)
            r = QHBoxLayout()
            for x in (e, ch, op):
                r.addWidget(x)
            if reset:
                df = QPushButton("Noklusētais")
                df.clicked.connect(lambda: (reset(), e.setText(str(get()))))
                r.addWidget(df)
            f.addRow(label, r)

        def ch_results():
            x = QFileDialog.getExistingDirectory(d, "Rezultātu mape", str(I.results()))
            if x:
                I.put("rezultati", x, scope="global")
                log.info("Rezultātu mape: %s", x)
        path_row("Rezultātu mape:", I.results, ch_results, "Kur glabājas projekti (katram ierakstam sava mape).")

        def ch_rules():
            x, _ = QFileDialog.getSaveFileName(d, "Labojumu fails", str(I.user_rules()), "Teksts (*.txt)", options=QFileDialog.DontConfirmOverwrite)
            if x:
                I.put("labojumi", x, scope="global")
                I.user_rules()
        path_row("Labojumu fails:", I.user_rules, ch_rules, "Tavi vārdu labojumi (nepareizi = pareizi). Noklusētais: rezultati\\Global.",
                 lambda: (I.put("labojumi", "", scope="global"), I.user_rules()))

        def ch_log():
            x, _ = QFileDialog.getSaveFileName(d, "Žurnāla fails", str(I.log_file()), "Žurnāls (*.log)", options=QFileDialog.DontConfirmOverwrite)
            if x:
                I.put("zurnals", x, scope="global")
        path_row("Žurnāls:", I.log_file, ch_log, "Darbību žurnāls. Jaunā vieta darbojas pēc programmas restartēšanas.",
                 lambda: I.put("zurnals", "", scope="global"))
        f.addRow("", QLabel("Žurnāla vietas maiņa darbojas pēc programmas restartēšanas. Ja kas nogāja greizi, atsūti žurnāla failu.", wordWrap=True))
        loc = QComboBox()
        loc.addItems([f"Dokumentos: {I.USER / 'iestatijumi.json'}", f"Programmas mapē: {I.PORTABLE}  (Dokumenti netiek lietoti)"])
        loc.setCurrentIndex(0 if I.where() == "dokumenti" else 1)

        def move_settings(i):
            mode = "dokumenti" if i == 0 else "programma"
            if mode == "programma" and not I.get("rezultati", scope="global"):
                x = QFileDialog.getExistingDirectory(d, "Kur glabāt projektus? (lai Dokumenti netiktu lietoti)", str(I.results()))
                if not x:
                    loc.blockSignals(True)
                    loc.setCurrentIndex(0)
                    loc.blockSignals(False)
                    return
                I.put("rezultati", x, scope="global")
            try:
                I.set_where(mode)
            except OSError as e:
                return QMessageBox.warning(d, NAME, f"Neizdevās pārcelt iestatījumus: {e}")
            log.info("Iestatījumu fails: %s", I.F)
            QMessageBox.information(d, NAME, f"Iestatījumi tagad: {I.F}")
        loc.currentIndexChanged.connect(move_settings)
        loc.setToolTip("Programmas mapē: piemērots pārnēsājamai programmai (USB). Atjauninot programmu, mainās tikai mape app – iestatījumi paliek.")
        f.addRow("Iestatījumu fails:", loc)
        lbl = QLabel('<a href="s">iestatijumi.json</a> (visi iestatījumi ar aprakstu) · <a href="g">rezultati\\Global</a> (kopīgie faili)')
        lbl.linkActivated.connect(lambda x: open_file(I.F) if x == "s" else os.startfile(I.global_dir()) if I.global_dir().exists() else None)
        f.addRow("", lbl)
        old = HERE.parent / "rezultati"
        if old.is_dir() and any(x.is_dir() for x in old.iterdir()) and old.resolve() != I.results().resolve():
            mv = QPushButton(f"Pārvietot vecos projektus ({sum(1 for _ in old.iterdir())}) no programmas mapes uz rezultātu mapi")
            mv.clicked.connect(lambda: self.move_old(old, mv))
            f.addRow("Vecie rezultāti:", mv)

    def set_resources(self, w, d):
        f = QFormLayout(w)
        tot, free = resursi.memory()
        g = resursi.gpus()
        info = [f"<b>Procesors:</b> {resursi.cpu_name()}, {resursi.CORES} pavedieni",
                f"<b>Atmiņa (RAM):</b> {tot:.1f} GB, brīva {free:.1f} GB",
                "<b>Videokarte:</b> " + ("; ".join(f"{n}, {t:.1f} GB (aizņemts {u:.1f} GB)" for n, t, u in g) if g else "NVIDIA karte nav atrasta (strādā procesors)"),
                f"<b>Runas modelis:</b> " + (f"ielādēts ({self.engine.device})" if self.engine and getattr(self.engine, "model", None) else "vēl nav ielādēts"),
                "<b>Valodas modelis:</b> " + ("ir" if valoda.available() else "nav (gramatika un atstāstītās vietas nav pieejamas)"),
                "<b>ElevenLabs:</b> " + ("atslēga saglabāta" if elevenlabs_stt.get_key() else "nav atslēgas")]
        lab = QLabel("<br>".join(info), wordWrap=True)
        lab.setTextFormat(Qt.RichText)
        lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        f.addRow(lab)

        def combo(k, items, tip):
            c = QComboBox()
            c.addItems(list(items.values()))
            c.setCurrentIndex(list(items).index(I.get(k)))
            c.currentIndexChanged.connect(lambda i: (I.put(k, list(items)[i], scope="global"), log.info("%s: %s", k, I.get(k))))
            c.setToolTip(tip)
            return c
        f.addRow("Runas atpazīšana:", combo("runas_ierice", I.IERICE, "Kur darbojas runas atpazīšanas modelis. Maiņa darbojas nākamajā apstrādē."))
        f.addRow("Valodas modelis:", combo("valodas_ierice", I.IERICE, "Gramatika un atstāstītās vietas. Maiņa darbojas nākamajā meklēšanā."))
        el = QCheckBox("Lietot ElevenLabs runas atpazīšanu caur internetu (tikai ar bezmaksas kontu)")
        el.setChecked(bool(I.get("elevenlabs")))
        el.toggled.connect(lambda x: (I.put("elevenlabs", bool(x), scope="global"), log.info("ElevenLabs: %s", x)))
        el.setToolTip("Izslēgts: vienmēr strādā programmas modelis šajā datorā. Atslēga paliek saglabāta.")
        er = QHBoxLayout()
        er.addWidget(el, 1)
        kb = QPushButton("Atslēga…")
        kb.clicked.connect(self.set_el)
        er.addWidget(kb)
        f.addRow("Internets:", er)
        th = QSpinBox()
        th.setRange(0, resursi.CORES)
        th.setSpecialValueText(f"automātiski ({resursi.CORES - max(1, resursi.CORES // 8)})")
        th.setValue(int(I.get("pavedieni") or 0))
        th.valueChanged.connect(lambda x: I.put("pavedieni", int(x), scope="global"))
        th.setToolTip("Cik procesora pavedienus lietot smagajiem darbiem. Mazāk = dators atsaucīgāks, apstrāde lēnāka.")
        f.addRow("Procesora pavedieni:", th)
        rz = QSpinBox()
        rz.setRange(5, 50)
        rz.setSuffix(" % atmiņas")
        rz.setValue(int(I.get("rezerve")))
        rz.valueChanged.connect(lambda x: I.put("rezerve", int(x), scope="global"))
        rz.setToolTip("Tik daudz atmiņas vienmēr paliek citām programmām. Ja valodas modelim nepietiek, programma strādā bez tā.")
        f.addRow("Atmiņas rezerve:", rz)
        pr = combo("prioritate", {"zema": "Pazemināta (dators paliek atsaucīgs)", "normala": "Normāla (ātrāk, bet dators var kavēties)"},
                   "Procesa prioritāte apstrādes laikā.")
        pr.currentIndexChanged.connect(lambda *_: resursi.lower_priority())
        f.addRow("Prioritāte:", pr)
        f.addRow(QLabel("Ierīču maiņa darbojas nākamajā apstrādē vai meklēšanā. Programma pati pāriet uz procesoru, ja GPU nav pieejams.", wordWrap=True))

    def set_keys(self, w, d):
        from PySide6.QtWidgets import QKeySequenceEdit
        v = QVBoxLayout(w)
        v.addWidget(QLabel("Klikšķini laukā un nospied jauno kombināciju. Izmaiņas darbojas uzreiz; palīdzībā redzamas tās pašas.", wordWrap=True))
        t = QTableWidget(len(K.KEYS) + len(K.FIXED), 3)
        t.setHorizontalHeaderLabels(["Ko dara", "Taustiņi", ""])
        t.verticalHeader().hide()
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        t.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        t.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        warn = QLabel()
        warn.setStyleSheet("color:#c62828;")
        cur = {k: K.key(k) for k in K.DEFAULT}
        eds = {}

        def changed(k, seq):
            cur[k] = seq
            bad = K.conflicts(cur)
            if bad:
                warn.setText("Vienādas kombinācijas: " + "; ".join(f"{s}: " + ", ".join(K.NAMES.get(x, x) for x in ks) for s, ks in bad.items())
                             + ". Nav saglabāts – nomaini vienu no tām.")
                return
            warn.setText("")
            K.set_keys(cur)
            self.apply_keys()
            log.info("Taustiņi: %s", I.get("taustini"))
        for r, (k, dflt, txt, where, _) in enumerate(K.KEYS):
            t.setItem(r, 0, QTableWidgetItem(f"{txt}  ({where})"))
            e = QKeySequenceEdit(QKeySequence(cur[k]))
            e.setMaximumSequenceLength(1)
            e.editingFinished.connect(lambda k=k, e=e: changed(k, e.keySequence().toString()))
            t.setCellWidget(r, 1, e)
            b = QPushButton("Noklusētais")
            b.setToolTip(f"Noklusētais: {dflt}")
            b.clicked.connect(lambda _=False, k=k, e=e, dflt=dflt: (e.setKeySequence(QKeySequence(dflt)), changed(k, dflt)))
            t.setCellWidget(r, 2, b)
            eds[k] = e
        for i, (seq, txt) in enumerate(K.FIXED):
            r = len(K.KEYS) + i
            a, b = QTableWidgetItem(f"{txt}  (standarta, nemaināms)"), QTableWidgetItem(seq)
            for x in (a, b):
                x.setForeground(QColor("#777"))
            t.setItem(r, 0, a)
            t.setItem(r, 1, b)
        t.resizeColumnsToContents()
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        v.addWidget(t)
        v.addWidget(warn)
        allb = QPushButton("Atjaunot visas noklusētās")
        allb.clicked.connect(lambda: ([eds[k].setKeySequence(QKeySequence(dv)) for k, dv in K.DEFAULT.items()], cur.update(K.DEFAULT),
                                      changed("atsaukt", K.DEFAULT["atsaukt"])))
        v.addWidget(allb, 0, Qt.AlignLeft)
        w.setMinimumSize(720, 520)

    def set_update(self, w, d):
        v = QVBoxLayout(w)
        inf = atjauninat.info()
        newest = max((x.stat().st_mtime for x in HERE.glob("*.py")), default=0)
        v.addWidget(QLabel(
            f"<b>Versija:</b> {inf.get('versija')}" + (f" &nbsp;·&nbsp; <a href='https://github.com/{inf['repo']}/releases'>github.com/{inf['repo']}</a>" if inf.get("repo") else "")
            + f"<br><b>Programmas faili:</b> {HERE} (izmainīti {time.strftime('%Y-%m-%d %H:%M', time.localtime(newest))})<br><br>"
            "Jaunākai versijai mainās tikai mape <b>app</b> (ap 0,2 MB). Modeļi, Python, Bībeles teksti, tavi iestatījumi un projekti paliek. "
            "Iepriekšējā versija paliek kā rezerves kopija <b>app_vecais_…</b>: ja kas nav kārtībā, izdzēs app un pārsauc rezerves kopiju par app.",
            wordWrap=True, textFormat=Qt.RichText, openExternalLinks=True))
        row = QHBoxLayout()
        chk = QPushButton("Pārbaudīt internetā")
        get = QPushButton("Lejupielādēt un atjaunināt")
        get.setEnabled(False)
        row.addWidget(chk)
        row.addWidget(get)
        row.addStretch()
        v.addLayout(row)
        res = QLabel(wordWrap=True, textFormat=Qt.RichText, openExternalLinks=True)
        res.setTextInteractionFlags(Qt.TextBrowserInteraction)
        v.addWidget(res)
        found = {}

        def show(rel):
            found["rel"] = rel
            new = atjauninat.newer(rel) or not atjauninat.key(inf.get("versija"))
            note = rel["apraksts"].strip().replace("<", "&lt;").replace("\n", "<br>")
            res.setText((f"<b>● Pieejama jaunāka versija {rel['versija']}</b> ({rel['izmers'] / 1e6:.1f} MB)." if atjauninat.newer(rel) else
                         f"Jaunākā versija GitHub: {rel['versija']}." + (" Tev jau ir šī vai jaunāka." if atjauninat.key(inf.get("versija")) else
                                                                     " Šī ir izstrādes kopija (bez numura)."))
                        + (f"<br><br>{note}" if note else "") + (f"<br><a href='{rel['lapa']}'>Laidiena lapa</a>" if rel["lapa"] else ""))
            get.setEnabled(new)

        def check():
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                rel = atjauninat.latest()
            except Exception as e:
                res.setText(f"Neizdevās pārbaudīt (vai ir internets?): {e}")
                log.warning("Atjauninājumu pārbaude: %s", e)
                return
            finally:
                QApplication.restoreOverrideCursor()
            show(rel)
            I.put("atjauninat_parbaudits", time.strftime("%Y-%m-%d"), scope="global")

        def fetch():
            rel = found.get("rel")
            dest = Path(tempfile.gettempdir()) / f"rakstu_vietu_meistars_{rel['versija']}.zip"
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                atjauninat.download(rel, dest)
            except Exception as e:
                QApplication.restoreOverrideCursor()
                return QMessageBox.warning(d, NAME, f"Lejupielāde neizdevās: {e}")
            QApplication.restoreOverrideCursor()
            log.info("Lejupielādēta versija %s", rel["versija"])
            self.update_from_zip(d, str(dest))
        chk.clicked.connect(check)
        get.clicked.connect(fetch)
        if not inf.get("repo"):
            chk.setEnabled(False)
            res.setText("Šai kopijai nav norādīts GitHub repozitorijs (versija.json).")
        if self.new_rel:
            show(self.new_rel)
        auto = QCheckBox("Startējot reizi dienā pārbaudīt, vai ir jaunāka versija (tikai paziņo)")
        auto.setChecked(bool(I.get("atjauninat_auto")))
        auto.toggled.connect(lambda x: I.put("atjauninat_auto", bool(x), scope="global"))
        v.addWidget(auto)
        v.addSpacing(14)
        v.addWidget(QLabel("<b>Bez interneta:</b> atjauninājuma .zip failu var atnest ar USB.", textFormat=Qt.RichText))
        b = QPushButton("Atjaunināt no faila (.zip)…")
        b.clicked.connect(lambda: self.update_from_zip(d))
        v.addWidget(b, 0, Qt.AlignLeft)
        c = QPushButton("Izveidot atjauninājuma failu no šīs programmas…")
        c.clicked.connect(lambda: self.make_update(d))
        v.addWidget(c, 0, Qt.AlignLeft)
        v.addSpacing(14)
        v.addWidget(QLabel("<b>Ja kaut kas nestrādā:</b> sagatavo ziņojumu (žurnāls, iestatījumi un atvērtā projekta dati vienā .zip failā) "
                           "un nosūti to izstrādātājam. Programma pati neko nekur nesūta.", wordWrap=True, textFormat=Qt.RichText))
        r = QPushButton("Sagatavot problēmas ziņojumu…")
        r.clicked.connect(lambda: self.bug_report(d))
        v.addWidget(r, 0, Qt.AlignLeft)
        v.addStretch()

    def bug_report(self, parent):
        txt, ok = QInputDialog.getMultiLineText(parent, "Problēmas ziņojums", "Apraksti īsi, kas notika un ko darīji pirms tam:")
        if not ok:
            return
        p, _ = QFileDialog.getSaveFileName(parent, "Kur saglabāt ziņojumu", str(Path.home() / "Desktop" / f"RVM zinojums {time.strftime('%Y-%m-%d %H-%M')}.zip"),
                                           "Zip (*.zip)")
        if not p:
            return
        try:
            n = self.make_report(p, txt)
        except OSError as e:
            return QMessageBox.warning(parent, NAME, f"Neizdevās izveidot ziņojumu: {e}")
        log.info("Sagatavots problēmas ziņojums: %s (%d faili)", p, n)
        reveal(p)
        QMessageBox.information(parent, NAME, f"Ziņojums saglabāts:\n{p}\n\nTajā ir: tavs apraksts, žurnāls, iestatījumi un atvērtā projekta dati "
                                "(transkripts un rakstuvietas; bez skaņas un bez interneta atslēgām).\n\n"
                                "Nosūti šo failu izstrādātājam (e-pasts vai WhatsApp). Programma pati neko nekur nesūta.")

    def make_report(self, p, txt):
        """Viens .zip ar visu, kas vajadzīgs kļūdas atrašanai. -> failu skaits."""
        import platform, zipfile
        self.flush()
        inf = atjauninat.info()
        with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("apraksts.txt", f"{txt}\n\nVersija: {inf.get('versija')}\nProgramma: {HERE}\nWindows: {platform.platform()}\n"
                       f"Projekts: {self.folder}\nVEGAS: {self.res.get('veg') if self.res else ''}\nLaiks: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            for f in sorted(zurnals.FILE.parent.glob(zurnals.FILE.name + "*")):
                z.write(f, f"zurnals/{f.name}")
            for f, name in ((I.F, "iestatijumi.json"), (HERE / "versija.json", "versija.json"), (I.user_rules(), "labojumi.txt"),
                            (I.global_dir() / "iemacitais.json", "iemacitais.json")):
                if Path(f).is_file():
                    z.write(f, name)
            if self.folder:
                for name in ("projekts.json", "rakstvietas.csv", "vegas.txt", "vegas_kluda.txt"):
                    if (Path(self.folder) / name).is_file():
                        z.write(Path(self.folder) / name, f"projekts/{name}")
            return len(z.namelist())

    def auto_update_check(self):
        """Reizi dienā fonā: ja GitHub ir jaunāka versija, paziņo statusa rindā. Qt tīkls: bez pavedieniem, Windows sertifikāti."""
        if not I.get("atjauninat_auto") or not atjauninat.info().get("repo") or I.get("atjauninat_parbaudits") == time.strftime("%Y-%m-%d"):
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
        self.net = QNetworkAccessManager(self)
        req = QNetworkRequest(QUrl(atjauninat.api_url()))
        for k, v in atjauninat.UA.items():
            req.setRawHeader(k.encode(), v.encode())
        req.setTransferTimeout(15000)
        self.upd = self.net.get(req)

        def got():
            r = self.upd
            r.deleteLater()
            if r.error() != QNetworkReply.NoError:
                return self.auto_update_done(None, r.errorString())
            try:
                self.auto_update_done(atjauninat.parse(json.loads(bytes(r.readAll()))), "")
            except (ValueError, KeyError, RuntimeError) as e:
                self.auto_update_done(None, str(e))
        self.upd.finished.connect(got)

    def auto_update_done(self, rel, err):
        if err:
            return log.info("Atjauninājumu pārbaude neizdevās: %s", err)
        I.put("atjauninat_parbaudits", time.strftime("%Y-%m-%d"), scope="global")
        if rel and atjauninat.newer(rel):
            log.info("Pieejama versija %s", rel["versija"])
            self.new_rel = rel
            self.setup_btn.setText("Iestatījumi…  ● jauna versija")
            self.setup_btn.setStyleSheet("font-weight:600;")
            self.setup_btn.setToolTip(f"Pieejama jaunāka versija {rel['versija']}: Iestatījumi → Atjaunināšana.")
            self.stat.setText(f"Pieejama jaunāka versija {rel['versija']}: Iestatījumi → Atjaunināšana.")

    def make_update(self, parent):
        import zipfile
        p, _ = QFileDialog.getSaveFileName(parent, "Atjauninājuma fails", str(Path.home() / "Desktop" / f"Rakstu vietu meistars atjauninajums {time.strftime('%Y-%m-%d')}.zip"),
                                           "Zip (*.zip)")
        if not p:
            return
        n = 0
        with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
            for x in sorted(HERE.rglob("*")):
                if x.is_file() and "__pycache__" not in x.parts and x.suffix != ".pyc":
                    z.write(x, "app/" + x.relative_to(HERE).as_posix())
                    n += 1
        log.info("Izveidots atjauninājums: %s (%d faili)", p, n)
        QMessageBox.information(parent, NAME, f"Atjauninājums izveidots ({n} faili, {Path(p).stat().st_size / 1e6:.1f} MB):\n{p}")
        reveal(p)

    def update_from_zip(self, parent, p=None):
        import zipfile
        if not p:
            p, _ = QFileDialog.getOpenFileName(parent, "Atjauninājuma fails", str(Path.home() / "Downloads"), "Zip (*.zip)")
        if not p:
            return
        root = HERE.parent
        new = root / "app_jauns"
        try:
            with zipfile.ZipFile(p) as z:
                names = z.namelist()
                pre = "app/" if any(x.startswith("app/") for x in names) else ""
                if pre + "main.py" not in names or pre + "engine.py" not in names:
                    return QMessageBox.warning(parent, NAME, "Šis nav programmas atjauninājums (zip failā nav app\\main.py).")
                shutil.rmtree(new, ignore_errors=True)
                for x in names:
                    if not x.startswith(pre) or x.endswith("/") or ".." in x:
                        continue
                    out = new / x[len(pre):]
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(z.read(x))
        except (OSError, zipfile.BadZipFile) as e:
            shutil.rmtree(new, ignore_errors=True)
            return QMessageBox.warning(parent, NAME, f"Atjauninājumu neizdevās nolasīt: {e}")
        import ast
        try:
            for x in new.glob("*.py"):
                ast.parse(x.read_text(encoding="utf-8"))
            broken = False
        except (SyntaxError, UnicodeDecodeError, ValueError):
            broken = True
        if broken:
            shutil.rmtree(new, ignore_errors=True)
            return QMessageBox.warning(parent, NAME, "Atjauninājums ir bojāts (programmas faili nav nolasāmi). Nekas nav mainīts.")
        if QMessageBox.question(parent, NAME, f"Atjauninājums pārbaudīts ({sum(1 for _ in new.rglob('*'))} faili).\n\n"
                                "Programma tagad aizvērsies, nomainīs mapi app un atvērsies no jauna. Iepriekšējā versija paliks kā app_vecais_…\n\nTurpināt?") != QMessageBox.Yes:
            return shutil.rmtree(new, ignore_errors=True)
        if not self.flush(ask=True):
            return
        old = f"app_vecais_{time.strftime('%Y%m%d_%H%M%S')}"
        exe = root / "Rakstu vietu meistars.exe"
        start = f'start "" "{exe}"' if exe.exists() else f'start "" "{sys.executable.replace("python.exe", "pythonw.exe")}" "{root / "app" / "main.py"}"'
        bat = Path(tempfile.gettempdir()) / "rakstu_vietu_meistars_atjaunot.bat"
        bat.write_text(atjauninat.swap_script(root, os.getpid(), old, start), encoding="utf-8", newline="")
        log.info("Atjaunināšana no %s; vecā versija -> %s", p, old)
        subprocess.Popen(["cmd", "/c", str(bat)], creationflags=subprocess.CREATE_NO_WINDOW, cwd=str(root))
        parent.reject()
        self.close()

    def move_old(self, old, btn):
        dest, moved, skip = I.results(), 0, []
        for x in sorted(old.iterdir()):
            if (dest / x.name).exists():
                skip.append(x.name)
                continue
            try:
                shutil.move(str(x), str(dest / x.name))
                moved += 1
            except OSError as e:
                skip.append(f"{x.name} ({e})")
        new = lambda p: str(dest / Path(p).relative_to(old)) if Path(p).is_relative_to(old) else p
        I.put("pedejie_projekti", [new(p) for p in I.get("pedejie_projekti")])
        I.put("pedejie_veg", [new(p) for p in I.get("pedejie_veg")])
        if self.folder and Path(self.folder).is_relative_to(old) and (dest / Path(self.folder).relative_to(old)).exists():
            self.folder = new(self.folder)
            self.show_project()
        log.info("Vecie projekti pārvietoti uz %s: %d, palika: %s", dest, moved, skip)
        btn.setEnabled(False)
        QMessageBox.information(self, NAME, f"Pārvietoti: {moved} uz\n{dest}" + (f"\n\nPalika vecajā vietā (tāds nosaukums jau ir): {', '.join(skip)}" if skip else ""))

    def apply_keys(self):
        """Taustiņu kombinācijas no iestatījumiem (Iestatījumi -> Taustiņi)."""
        for k, L in self.sc.items():
            for x in L:
                x.setKey(QKeySequence(K.key(k)))
        k = lambda x: K.nice(x) or "–"
        self.hint.setText(f"Dubultklikšķis vai {k('atskanot')}: atskaņot. Labais klikšķis: labot, pievienot, kopēt. {k('dzest')}: dzēst iezīmētās. "
                          f"{k('atsaukt')}: atsaukt. {k('kekitis')}: ķeksītis. Dzeltens: iespējama kļūda, zils: izlabots automātiski. "
                          f"Ķeksītis: iekļaut VEGAS. {k('palidziba')}: palīdzība.")
        self.old.setToolTip(f"Atvērt agrāku darbu (projekts.json). Bultiņa: pēdējie projekti, Saglabāt kā. {k('atvert')}")
        self.help_btn.setToolTip(f"Kā lietot programmu ({k('palidziba')})")
        self.find.setPlaceholderText(f"Meklēt…  ({k('meklet')})")

    def show_help(self):
        if self.helpwin is None:
            from PySide6.QtGui import QTextCursor
            d = QDialog(self, Qt.Window)
            d.setWindowTitle(NAME + " — palīdzība")
            b = QTextBrowser()
            b.setOpenExternalLinks(True)
            b.setHtml(K.render_help((HERE / "palidziba.html").read_text(encoding="utf-8")))
            self.helpbrowser = b
            q = QLineEdit(placeholderText="Meklēt palīdzībā… (Enter: nākamais)")

            def find():
                if not b.find(q.text()):
                    b.moveCursor(QTextCursor.Start)
                    b.find(q.text())
            q.returnPressed.connect(find)
            v = QVBoxLayout(d)
            v.addWidget(q)
            v.addWidget(b)
            d.resize(780, 820)
            self.restore(d, "palidziba")
            d.finished.connect(lambda *_: self.remember(d, "palidziba"))
            self.helpwin = d
        self.helpbrowser.setHtml(K.render_help((HERE / "palidziba.html").read_text(encoding="utf-8")))   # taustiņi - kā tagad iestatīti
        self.helpwin.show()
        self.helpwin.raise_()
        self.helpwin.activateWindow()

    def set_el(self):
        k = elevenlabs_stt.get_key()
        t, ok = QInputDialog.getText(self, NAME, "ElevenLabs API atslēga (tukšs = nelietot internetu).\n"
                                     "Lieto tikai tad, ja konts ir BEZMAKSAS; citādi programma strādā ar savu modeli.",
                                     QLineEdit.Password, k or "")
        if not ok:
            return
        elevenlabs_stt.set_key(t.strip() or None)
        if not t.strip():
            return QMessageBox.information(self, NAME, "Interneta runas atpazīšana izslēgta. Lieto programmas modeli.")
        free, why = elevenlabs_stt.plan(t.strip())
        QMessageBox.information(self, NAME, ("Gatavs: konts ir bezmaksas, runu atpazīs ElevenLabs. " if free else
                                             "Atslēga saglabāta, bet ElevenLabs NETIKS lietots: ") + why +
                                ("" if free else "\nProgramma strādās ar savu modeli."))

    # ---- VEGAS ----
    def veg_dir(self):
        for x in ([self.res.get("veg")] if self.res else []) + I.get("pedejie_veg"):
            if x and Path(x).parent.is_dir():
                return str(Path(x).parent)
        return str(Path(self.folder).parent) if self.folder else str(I.results())

    def cur_veg(self):
        x = self.res.get("veg") if self.res else None
        return x if x and Path(x).is_file() else None

    def set_veg(self, f, made=None):
        """Šis VEGAS projekts kļūst par “Uz VEGAS” / “No VEGAS” failu šim darbam."""
        self.res["veg"] = str(f)
        if made:
            self.res["veg_izveidots"] = str(made)
        I.remember("pedejie_veg", f)
        self.store()
        self.busy(False)

    def veg_link(self, href):
        if href == "v" and self.cur_veg():
            reveal(self.res["veg"])
        else:
            self.choose_veg()

    def choose_veg(self):
        """Tikai izvēlas VEGAS projektu šim darbam: neko nenolasa un neraksta. Izvēle saglabājas RVM projektā."""
        if not self.editing():
            return
        f, _ = QFileDialog.getOpenFileName(self, "VEGAS projekts šim darbam", self.veg_dir(), "VEGAS projekts (*.veg)")
        if not f:
            return
        log.info("Izvēlēts VEGAS projekts (bez darbības): %s", f)
        self.set_veg(f)
        self.commit()
        self.stat.setText(f"VEGAS projekts šim darbam: {f}. “Uz VEGAS” liks tajā, “No VEGAS” lasīs no tā.")

    def veg_menu(self, m, to):
        m.clear()
        m.setToolTipsVisible(True)
        cur = self.cur_veg()
        m.addAction("Tikai izvēlēties VEGAS projektu šim darbam (neko nedarot)…", self.choose_veg)
        m.addSeparator()
        if to:
            if cur:
                m.addAction(f"Esošā projektā: {Path(cur).name}", lambda: self.to_vegas("old", cur)).setToolTip(cur)
            m.addAction("Esošā projektā – izvēlēties failu…", lambda: self.to_vegas("old"))
            m.addAction("Jaunā projektā (RV veidne)", lambda: self.to_vegas("new"))
        else:
            if cur:
                m.addAction(f"No: {Path(cur).name}", lambda: self.from_vegas(cur)).setToolTip(cur)
            m.addAction("Izvēlēties VEGAS projektu…", lambda: self.from_vegas(choose=True))
        rec = [x for x in I.get("pedejie_veg") if Path(x).is_file() and x != cur][:8]
        if rec:
            m.addSeparator()
            m.addAction("Pēdējie VEGAS projekti:").setEnabled(False)
            for x in rec:
                m.addAction("   " + Path(x).name, (lambda x=x: self.to_vegas("old", x)) if to else (lambda x=x: self.from_vegas(x))).setToolTip(x)
        made = self.res.get("veg_izveidots") if self.res else None
        if to and made and Path(made).is_file():
            m.addSeparator()
            m.addAction(f"Parādīt izveidoto failu: {Path(made).name}", lambda: reveal(made)).setToolTip(made)
        m.addSeparator()
        k = "uz_vegas" if to else "no_vegas"
        m.addAction("Rakstuvietas liek kā:" if to else "Nolasa rakstuvietas no:").setEnabled(False)
        g = QActionGroup(m)
        names = I.SATURS if to else {"abi": "titriem un marķieriem", "titri": "tikai titriem", "markieri": "tikai marķieriem"}
        for v, txt in names.items():
            a = m.addAction("   " + txt)
            a.setCheckable(True)
            a.setChecked(I.get(k) == v)
            g.addAction(a)
            a.triggered.connect(lambda _=False, v=v: I.put(k, v))

    def from_vegas(self, f=None, choose=False):
        self.stop_sound()
        if not self.editing():
            return
        if f is None and not choose:
            f = self.cur_veg()
        if not f:
            f, _ = QFileDialog.getOpenFileName(self, "VEGAS projekts ar marķieriem", self.veg_dir(), "VEGAS projekts (*.veg)")
            if not f:
                return

        def pick(res, paths):
            x, ok = QInputDialog.getItem(self, NAME, f"Projektā neatradu failu {Path(res['path']).name}.\nKurš no šiem ir šīs svētrunas ieraksts?",
                                         list(paths.values()), 0, False)
            return next((u for u, p in paths.items() if p == x), None) if ok else None
        try:
            what = I.get("no_vegas")
            g = vegas_eksports.from_vegas(self.res, f, pick, what)
        except (OSError, ValueError, KeyError) as e:
            log.error("No VEGAS neizdevās (%s): %s", f, e)
            return QMessageBox.warning(self, NAME, f"Neizdevās nolasīt {Path(f).name}: {e}")
        E = self.need_engine()
        new, bad = [], []
        for h in g["hits"]:
            k = E.lookup(h["ref"], self.trn())
            txt = re.sub(r"^\(\.\.\)\s*", "", h["text"])
            if k:
                new.append(dict(type="no VEGAS", key=k[2], ref=k[0], text=txt or k[1], own=bool(txt), conf="labots", note=h["note"],
                                start=h["start"], end=h["end"], said=self.span(h["start"], h["end"]), sel=True, tr=self.trn()))
            else:
                bad.append(h["ref"])
        for a, z, x, ref in g["unknown"]:
            k = ref and E.lookup(ref, self.trn())
            new.append(dict(type="no VEGAS", key=k[2] if k else [0, 0, 0, 0], ref=k[0] if k else "? (jānorāda)", text=k[1] if k else "",
                            conf="labots", note=f"VEGAS marķieris: {x}", start=a, end=z, said=self.span(a, z), sel=bool(k), tr=self.trn()))
        if not new and not g["frazes"]:
            return QMessageBox.information(self, NAME, f"Projektā {Path(f).name} pie šī ieraksta neatradu "
                                           + {"abi": "ne rakstuvietu titrus, ne rv marķierus.", "titri": "rakstuvietu titrus.", "markieri": "rv marķierus."}[what]
                                           + "\nKo nolasīt, var izvēlēties ar bultiņu pie pogas “No VEGAS”.")
        box = QMessageBox(QMessageBox.Question, NAME, f"{Path(f).name}: atradu {len(new)} rakstuvietas "
                          + {"abi": "(titri un marķieri)", "titri": "(tikai titri)", "markieri": "(tikai marķieri)"}[what]
                          + f" un {len(g['frazes'])} intro/reelu reģionus.",
                          parent=self)
        box.setInformativeText("Aizstāt: VEGAS projekts ir pareizais, programmas atrastās nomet.\n"
                               "Pievienot: VEGAS rakstuvietas pievieno, tās pašas vietas neliek divreiz.\n"
                               f"Abos gadījumos {K.nice('atsaukt')} atsauc.")
        b_rep = box.addButton("Aizstāt", QMessageBox.AcceptRole)
        b_add = box.addButton("Pievienot", QMessageBox.AcceptRole)
        box.addButton("Atcelt", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() not in (b_rep, b_add):
            return
        if box.clickedButton() is b_rep:
            self.res["hits"] = new
            if g["frazes"]:
                self.res["frazes"] = []
        else:
            self.res["hits"] = [x for x in self.res["hits"] if not any(abs(x["start"] - n["start"]) < 10 and x["ref"] == n["ref"] for n in new)] + new
        for x in g["frazes"]:
            t = self.span(x["start"], x["end"])
            self.res["frazes"].append(dict(kind=x["kind"], start=x["start"], end=x["end"], title=x["title"] or t[:80], text=t, score=0, sel=True))
        self.res["hits"].sort(key=lambda h: h["start"])
        self.res["frazes"].sort(key=lambda x: x["start"])
        self.res["veg"] = str(f)                                # šis fails kļūst arī par “Uz VEGAS” failu
        I.remember("pedejie_veg", f)
        log.info("No VEGAS (%s, %s): %d rakstuvietas, %d reģioni, neatpazītas atsauces: %s", f,
                 "aizstāt" if box.clickedButton() is b_rep else "pievienot", len(new), len(g["frazes"]), bad)
        self.changed()
        self.tabs.setCurrentWidget(self.t1)
        QMessageBox.information(self, NAME, f"Ielikts: {len(new)} rakstuvietas, {len(g['frazes'])} intro/reelu reģioni."
                                + f"\n\n“Uz VEGAS” tagad liks marķierus šajā pašā projektā: {Path(f).name}"
                                + (f"\n\nŠīs atsauces Bībelē neatradu: {', '.join(bad)}" if bad else "")
                                + ("\n\nMarķieri bez atsauces ir ar “? (jānorāda)”: labais klikšķis → Labot rakstuvietu." if any(not n["sel"] for n in new) else ""))

    def ask_theme(self):
        d = QDialog(self)
        d.setWindowTitle("Uz VEGAS")
        e = QLineEdit(self.res.get("tema", ""))
        e.setMinimumWidth(420)
        only = QComboBox()
        only.addItems(["Rakstuvietas kā titri un marķieri “rv” un “/”", "Tikai titri (bez marķieriem)", "Tikai marķieri “rv <rakstuvieta>” un “/” (bez titriem)"])
        only.setCurrentIndex(list(I.SATURS).index(I.get("uz_vegas")))
        only.setToolTip("Zaļie INTRO/REEL reģioni tiek likti vienmēr (atzīmētās frāzes).")
        b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        b.accepted.connect(d.accept)
        b.rejected.connect(d.reject)
        v = QVBoxLayout(d)
        v.addWidget(QLabel("Svētrunas tēma (titram “SVĒTRUNAS TĒMA”; var atstāt tukšu):"))
        v.addWidget(e)
        v.addWidget(only)
        v.addWidget(b)
        k0 = only.currentIndex()
        ok = self.wait(d, "tema", lambda: e.text() != self.res.get("tema", "") or only.currentIndex() != k0)
        kind = list(I.SATURS)[only.currentIndex()]
        if ok:
            I.put("uz_vegas", kind)
        return e.text().strip(), kind, ok

    def to_vegas(self, mode=None, f=None):
        self.stop_sound()
        log.info("Uz VEGAS nospiests (veids %s, fails %s, saturs %s, atvērti logi: %s)", mode, f or self.cur_veg(), I.get("uz_vegas"),
                 [d.property("rvm") for d, _ in self.dlgs])
        if not self.editing():
            log.info("  nedaru: %s", "nav projekta" if self.res is None else "notiek apstrāde")
            return self.stat.setText("“Uz VEGAS” varēs lietot, kad apstrāde būs pabeigta." if self.res else "Vispirms atver projektu.")
        self.flush()
        if not any(h["sel"] for h in self.res["hits"]) and not any(x["sel"] for x in self.res["frazes"]):
            return QMessageBox.information(self, NAME, "Nav atzīmēta neviena rinda.")
        if mode is None and self.cur_veg():                      # jau ir šī darba VEGAS projekts: liek tajā
            mode, f = "old", self.cur_veg()
        theme, kind, ok = self.ask_theme()
        titles, rv = kind != "markieri", kind != "titri"
        if not ok:
            log.info("  atcelts tēmas logā (vai projekts pa to laiku nomainīts)")
            return
        self.res["tema"] = theme
        self.store()
        parts = vegas_eksports.siblings(self.folder)
        if mode is None:
            box = QMessageBox(QMessageBox.Question, NAME, "Kur likt titrus un marķierus?", parent=self)
            b_old = box.addButton("Esošā VEGAS projektā…", QMessageBox.AcceptRole)
            b_new = box.addButton("Jaunā projektā", QMessageBox.AcceptRole)
            box.addButton("Atcelt", QMessageBox.RejectRole)
            box.setInformativeText("Esošā projektā: izvēlies savu .veg failu (VEGAS 2026). Programma pati atradīs tajā svētrunas ierakstu, "
                                   "arī sagrieztu, un ieliks titrus un marķierus īstajās vietās. Oriģināls paliek, blakus rodas jauns fails.\n\n"
                                   "Nākamreiz programma šo failu atcerēsies (redzams apakšā pie “VEGAS:”); citu var izvēlēties ar bultiņu pie pogas.")
            box.exec()
            if box.clickedButton() not in (b_old, b_new):
                return
            mode = "old" if box.clickedButton() is b_old else "new"
        log.info("Uz VEGAS: %s, %s", "esošā projektā " + (f or "") if mode == "old" else "jauns projekts", I.SATURS[kind])
        if mode == "old":
            return self.to_old_project(parts, theme, kind, f)
        tag = {"abi": "", "titri": " (titri)", "markieri": " (marķieri)"}[kind]
        whole = len(parts) > 1 and QMessageBox.question(
            self, NAME, f"Atradu {len(parts)} šīs svētrunas daļas:\n" + "\n".join(x.name for x in parts)
            + "\n\nVai taisīt vienu VEGAS projektu visai svētrunai (daļas laika līnijā viena aiz otras, kārtībā 1, 2, 3 ...)?") == QMessageBox.Yes
        try:
            if whole:
                R = [self.res if x == Path(self.folder) else json.loads((x / "projekts.json").read_text(encoding="utf-8")) for x in parts]
                rest = re.sub(r"^\d+\.?\s*", "", parts[0].name)
                veg = vegas_eksports.veg(R, Path(self.folder).parent, theme=theme, titles=titles, marks=rv,
                                         name=f"RV_Vegas2026 visa svētruna - {rest}{tag}.veg")
            else:
                veg = vegas_eksports.veg(self.res, self.folder, theme=theme, titles=titles, marks=rv,
                                         name=vegas_eksports.VEG if kind == "abi" else f"RV_Vegas2026{tag}.veg")
            log.info("  izveidots: %s", veg)
            self.res["veg_izveidots"] = str(veg)
            self.store()
        except (OSError, ValueError, KeyError) as e:
            veg = None
            log.error("VEGAS projektu neizdevās izveidot: %s", e)
            QMessageBox.warning(self, NAME, f"VEGAS projektu neizdevās izveidot: {e}\nVari lietot skriptu vai subtitrus.")
        try:
            m = vegas_eksports.install(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation), Path(self.folder) / "vegas.txt")
        except OSError as e:
            return QMessageBox.warning(self, NAME, f"Neizdevās ielikt skriptu: {e}\nSkripts ir arī te: {vegas_eksports.SCRIPT}")
        n = sum(h["sel"] for h in self.res["hits"])
        k = sum(x["sel"] for x in self.res["frazes"])
        QMessageBox.information(self, NAME, f"Sagatavots: {n} rakstuvietas, {k} intro/reelu frāzes.\n\n"
                                + (f"Gatavs projekts RV veidnē (VEGAS 2026):\n{veg}\nAtver to VEGAS 2026 un ieliec ierakstu laika līnijas sākumā"
                                   + (" (visas daļas pēc kārtas, bez atstarpēm)" if whole else "") + ".\n\n" if veg else "")
                                + "Cita VEGAS versija vai jau sagriezts projekts:\n"
                                "Tools > Scripting > Rakstu vietu meistars (pirmajā reizē: Rescan Script Menu Folder).\n"
                                f"Skripts: {m}\nBez skripta: rakstvietas.srt no rezultātu mapes.")

    def to_old_project(self, parts, theme, kind="abi", f=None):
        titles, rv = kind != "markieri", kind != "titri"
        if not f:
            f, _ = QFileDialog.getOpenFileName(self, "Tavs VEGAS projekts", self.veg_dir(), "VEGAS projekts (*.veg)")
            if not f:
                return
        R = [self.res if x == Path(self.folder) else json.loads((x / "projekts.json").read_text(encoding="utf-8")) for x in parts]

        def pick(res, paths):                                         # ieraksta nosaukums projektā cits: lai izvēlas pats
            if res is not self.res or not paths:
                return None
            items = [f"{p}" for p in paths.values()]
            x, ok = QInputDialog.getItem(self, NAME, f"Projektā neatradu failu {Path(res['path']).name}.\n"
                                         "Kurš no šiem ir šīs svētrunas ieraksts?", items, 0, False)
            return next((u for u, p in paths.items() if p == x), None) if ok else None
        try:
            p, n, notes = vegas_eksports.into(R, f, theme=theme, pick=pick, titles=titles, rv=rv)
        except (OSError, ValueError, KeyError) as e:
            log.error("Neizdevās pievienot projektam %s: %s", f, e)
            return QMessageBox.warning(self, NAME, f"Neizdevās pievienot projektam {Path(f).name}: {e}")
        log.info("  pievienots esošam projektam: %s -> %s (%d titri) %s", f, p, n, notes)
        self.set_veg(f, made=p)
        box = QMessageBox(QMessageBox.Information, NAME, {"abi": f"Pievienoti {n} titri un marķieri.", "titri": f"Pievienoti {n} titri (bez marķieriem).",
                                                           "markieri": "Pievienoti marķieri (bez titriem)."}[kind]
                          + f"\n\nJaunais projekts:\n{p}\n\nTavs oriģinālais projekts nav mainīts. Aizver to VEGAS un atver jauno."
                          + ("\n\n" + "\n".join(notes) if notes else ""), parent=self)
        show = box.addButton("Parādīt mapē", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Ok)
        box.exec()
        if box.clickedButton() is show:
            reveal(p)

    def closeEvent(self, e):
        self.stop_sound()
        if not self.flush(ask=True):
            return e.ignore()
        if self.loader and self.loader.isRunning():             # ieraksts vēl tiek nolasīts: pagaida (dažas sekundes)
            self.loader.wait()
        for d, _ in list(self.dlgs):
            d.reject()
        if self.worker and self.worker.isRunning():
            self.worker.stop = True
            self.worker.wait(8000)
        self.remember(self, "galvenais")
        if self.helpwin:
            self.helpwin.close()
        log.info("Programma aizvērta")
        e.accept()


if __name__ == "__main__":
    zurnals.setup()                            # viss notiekošais un kļūdas: Dokumenti\Rakstu vietu meistars\zurnals.log
    I.ensure()
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RakstuVietuMeistars")
    app = QApplication(sys.argv)
    from PySide6.QtCore import QLibraryInfo, QTranslator
    tr = QTranslator(app)                      # standarta pogas (Labi, Atcelt, Jā, Nē, Aizvērt) latviski
    if tr.load("qtbase_lv", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(tr)
    app.setWindowIcon(QIcon(str(HERE / "logo.ico")))
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    mutex = k32.CreateMutexW(None, False, "RakstuVietuMeistars_darbojas")
    again = ctypes.get_last_error() == 183                            # iepriekšējā kopija vēl nav aizvērusies
    m = Main()
    m.showMaximized() if m.maxed else m.show()
    log.info("Logs atvērts %.1f s pēc palaišanas%s", time.time() - _T0, " (vēl darbojas cita programmas kopija!)" if again else "")
    if again:
        m.stat.setText("Uzmanību: vēl darbojas cita šīs programmas kopija (vai iepriekšējā vēl aizveras). Tas var palēnināt darbu.")
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg.lower().endswith(".json") and Path(arg).is_file():     # projekts.json (piem., uzvilkts uz ikonas)
        m.load_project(arg)
    elif arg and Path(arg).is_file():                              # audio failu var uzvilkt arī uz programmas ikonas
        m.start(arg)
    rc = app.exec()
    log.info("Process beidzas")
    zurnals.logging.shutdown()
    os._exit(rc)                               # uzreiz: lai fonā nepaliek karājamies process ar ielādētiem modeļiem (lēns nākamais starts)
