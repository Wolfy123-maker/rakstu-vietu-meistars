"""Slavēšanas meistars: automātiska vairāku kameru montāža bez VEGAS."""
import os, sys, threading, time, traceback
from fractions import Fraction
from pathlib import Path
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLayout, QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QScrollArea, QSizePolicy, QSlider, QSpinBox, QSplitter, QToolButton, QVBoxLayout, QWidget)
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
QCheckBox { color: #e6e8ec; spacing: 8px; } QCheckBox::indicator { width: 18px; height: 18px; border: 2px solid #8a909c; border-radius: 4px; background: #14161a; }
QCheckBox::indicator:hover { border-color: #e8a33d; } QCheckBox::indicator:checked { background: #e8a33d; border-color: #e8a33d; image: url(KEKSIS); }
QCheckBox::indicator:disabled { border-color: #3a3f4a; } QCheckBox::indicator:checked:disabled { background: #6b5630; border-color: #6b5630; } QFrame#row { background: #1d2026; border-radius: 6px; }
QProgressBar { background: #262a32; border: none; border-radius: 4px; height: 8px; } QProgressBar::chunk { background: #e8a33d; border-radius: 4px; }
QMenu { background: #1d2026; color: #e6e8ec; border: 1px solid #30343d; } QMenu::item:selected { background: #30343d; }
QComboBox QAbstractItemView { background: #1d2026; color: #e6e8ec; selection-background-color: #30343d; }
QToolButton#tool { font-size: 11px; padding: 3px 2px 2px 2px; border: none; background: transparent; min-width: 54px; }
QToolButton#tool:hover:enabled { background: #30343d; } QToolButton#tool:pressed { background: #3a3f4a; } QLabel#time { font-size: 15px; font-weight: 600; }
QPushButton#fold { text-align: left; background: transparent; border: none; padding: 5px 2px; } QPushButton#fold:hover { background: #262a32; }
QSplitter::handle { background: #14161a; } QToolTip { background: #262a32; color: #e6e8ec; border: 1px solid #30343d; }
"""
FX = [("dissolves", "Maigas pārejas", "Daļa griezumu ir maiga pārplūšana no viena kadra otrā (lēnās dziesmās biežāk)"),
      ("fade_black", "Ieeja un izeja no melna", "Katrs gatavais video sākas no melna un beigās izdziest melnā"),
      ("slow_zoom", "Lēns pietuvinājums garajos kadros", "Garākos kadros attēls lēnām tuvojas vai attālinās; ja kadrā atrasta seja, tuvojas tieši sejai"),
      ("punch", "Tuvplāna lēciens uz mūzikas akcenta", "Ātrās dziesmās garā kadrā uz spēcīga akcenta attēls pielec tuvāk sejai tajā pašā kamerā un pēc brīža atgriežas. "
       "Tikai kamerām ar vismaz 1080 rindu video un tikai tad, ja ieslēgta gudrā kadrēšana"),
      ("hall_pan", "Lēna panorāma zāles kadros", "Zāles kameras kadri lēnām slīd pa kreisi vai pa labi"),
      ("long_blend", "Ilgas pārklāšanās lēnajās dziesmās", "Lēnās dziesmās dažreiz divi kadri ilgi pārklājas viens otram"),
      ("gopro", "GoPro kadriem dažāds izskats", "GoPro kamera stāv uz vietas, tāpēc tās kadri tiek pamīšus spoguļoti un pietuvināti, lai neizskatās vienādi"),
      ("slowmo", "Palēnināti zāles kadri (lēnās dziesmas)", "Lēnās dziesmās daži zāles kadri tiek rādīti divreiz lēnāk"),
      ("flash", "Zibsnis piedziedājuma sākumā", "Ātrās dziesmās, kur mūzika strauji kļūst skaļāka, griezums notiek ar īsu baltu zibsni"),
      ("light", "Gaišās pārejas", "Maigajās pārejās abi kadri saplūst gaišāk"),
      ("glow", "Maigs mirdzums", "Gaišās vietas viegli mirdz (redzams gatavajā video)"),
      ("contrast", "Maigs kontrasts un vinjete", "Nedaudz vairāk kontrasta un tumšāki kadra stūri"),
      ("color", "Izlīdzināt kameru krāsas", "Pārējo kameru krāsas tiek pieskaņotas 1. kamerai (nākamajā “Montēt” reizē)"),
      ("loud", "Izlīdzināt skaļumu (YouTube)", "Gatavā video skaļums tiek noregulēts tā, kā to sagaida YouTube")]
# iestatījumi, pēc kuru maiņas jau samontētās dziesmas uzreiz tiek pārmontētas
EDIT = {"strict", "tempo", "fx_amt", "backs", "smart", "punch", "dissolves", "slow_zoom", "hall_pan", "long_blend", "gopro", "slowmo", "flash", "light"}
INSTANT = 300                                              # līdz tik sekundēm dziesmu pārmontē uzreiz (logs uz mirkli sastingst); vairāk - fonā ar progresa joslu
SMART_TIP = ("Programma pati, šajā datorā, atrod sejas un cilvēkus kameru kadros. Tad montāžā biežāk tiek izvēlēti kadri, kur dziedātāja seja ir labi redzama, "
             "retāk kadri, kur cilvēki redzami no aizmugures vai kadrs ir tukšs, pietuvinājumi un tuvplāni mērķē uz seju, nevis kadra vidu, "
             "un 9:16 klipi tiek centrēti uz cilvēku. Pirmajā “Montēt” reizē tas aizņem papildu laiku: dažas minūtes, bet gariem ierakstiem vājā datorā "
             "arī stundu vai vairāk (apakšā redzams, cik atlicis; cilvēku meklēšanu var izlaist ar pogu “Izlaist”).")
BACKS_TIP = ("Ko darīt ar kadriem, kuros cilvēki redzami no aizmugures (piemēram, kamera zāles galā, kas filmē draudzes muguras). "
             "Nerādīt: šādi kadri montāžā neparādās, ja vien tajā brīdī ir cita kamera, kas filmē un nav kratīga. Reti: tikai īsi dziesmas sākumā vai lielā kāpumā un nekad divreiz drīz pēc kārtas. "
             "Normāli: gandrīz kā jebkuru citu kadru, tikai ne vairākas reizes drīz pēc kārtas. Ko programma secinājusi par katru kameru, redzams, uzvedot peli uz dziesmas rindas. "
             "Darbojas, ja ieslēgta “Gudrā kadrēšana”; jau samontētās dziesmas mainās uzreiz.")
NO_CV = ("Šajā datorā seju meklēšanas daļa (OpenCV) nav uzstādīta vai nedarbojas. Aizver programmu un ar interneta pieslēgumu palaid "
         "“Slavesanas meistars.bat”: tā mēģinās to uzstādīt pati. Viss pārējais strādā arī bez tās.")
WHERE = "Sīkāka informācija par kļūdu ir pierakstīta failā (to var atsūtīt programmas veidotājam):\n{}"


def crash(et, ev, tb):
    """Nenoķerta kļūda: pieraksta kļūdu žurnālā un pasaka lietotājam, kur tas ir (Windows datorā programmai nav konsoles loga)."""
    if issubclass(et, KeyboardInterrupt):
        return
    riki.log("".join(traceback.format_exception(et, ev, tb)))
    if QApplication.instance() and threading.current_thread() is threading.main_thread() and time.time() - crash.last > 20:
        crash.last = float("inf")                          # kamēr paziņojums ir vaļā, otru nerāda
        try:
            QMessageBox.critical(None, riki.NAME, f"Programmā notika negaidīta kļūda:\n\n{et.__name__}: {ev}\n\n"
                                 "Darbu var turpināt; ja kaut kas nestrādā, aizver un atver programmu no jauna.\n\n" + WHERE.format(riki.log_path()))
        finally:
            crash.last = time.time()


crash.last = 0.0


class Keys(QObject):
    """Bultiņas uz augšu / leju ievades laukā paliek laukam (skaitlis mainās), nevis lec uz citu griezumu."""
    def eventFilter(self, o, e):
        if e.type() == QEvent.ShortcutOverride and e.key() in (Qt.Key_Up, Qt.Key_Down):
            e.accept()
            return True
        return False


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
            riki.log_exc()
            self.failed.emit(str(e) or type(e).__name__)


def head(t):
    l = QLabel(t.upper())
    l.setObjectName("h")
    return l


def dim(t):
    l = QLabel(t)
    l.setObjectName("dim")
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
            it.widget().hide()
            it.widget().deleteLater()


# Rīki zem priekšskatījuma: (nosaukums, teksts zem ikonas, teksts izvēlnē, taustiņš, paskaidrojums); None = jauna grupa
TOOLS = [("prev", "Iepriekšējais\ngriezums", "Iepriekšējais griezums", "Up", "Pāriet uz iepriekšējo griezumu"),
         ("play", "Atskaņot", "Atskaņot / pauze", "Space", "Atskaņot vai apturēt"),
         ("next", "Nākamais\ngriezums", "Nākamais griezums", "Down", "Pāriet uz nākamo griezumu"), None,
         ("split", "Sagriezt", "Sagriezt šeit", "S", "Sagriezt kadru divās daļās kursora vietā. Pēc tam katrai daļai var izvēlēties savu kameru (1–9)"),
         ("remove", "Izņemt\nkadru", "Izņemt kadru", "Delete", "Izņemt izvēlēto kadru: tā vietu aizpilda blakus kadrs. Video garums nemainās"), None,
         ("in", "Sākums", "Atzīmēt sākumu šeit", "I", "Atzīmēt liekās daļas SĀKUMU kursora vietā"),
         ("out", "Beigas", "Atzīmēt beigas šeit", "O", "Atzīmēt liekās daļas BEIGAS kursora vietā"),
         ("cut", "Izgriezt\natzīmēto", "Izgriezt atzīmēto", "X", "Izgriezt no video visu starp atzīmēto sākumu un beigām. Izgriezto vienmēr var atjaunot"),
         ("trim_a", "Nogriezt\nsākumu", "Nogriezt sākumu līdz šai vietai", "Q", "Izgriezt visu šīs dziesmas sākumu līdz kursoram"),
         ("trim_b", "Nogriezt\nbeigas", "Nogriezt beigas no šīs vietas", "W", "Izgriezt visu šīs dziesmas atlikumu aiz kursora"), None,
         ("undo", "Atsaukt", "Atsaukt", "Ctrl+Z", "Atsaukt pēdējo labojumu"),
         ("redo", "Atcelt\natsaukšanu", "Atcelt atsaukšanu", "Ctrl+Y", "Atlikt atpakaļ atsaukto labojumu"),
         ("restore", "", "Atjaunot izgriezto", "", "Ielikt izgriezto vietu atpakaļ video"), ("unmark", "", "Noņemt atzīmes", "Esc", "Noņemt atzīmēto sākumu un beigas")]
KEYS = {"Up": "↑", "Down": "↓", "Space": "atstarpe", "Delete": "Delete", "Esc": "Esc"}


class Flow(QLayout):
    """Rinda, kas šaurā logā pārlec nākamajā rindā."""
    def __init__(self, gap=6):
        super().__init__()
        self.items, self.gap = [], gap
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, it):
        self.items.append(it)

    def count(self):
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._place(QRect(0, 0, w, 0), False)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._place(r, True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self.items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _place(self, r, apply):
        x, y, h = r.x(), r.y(), 0
        for it in self.items:
            z = it.sizeHint()
            if h and x + z.width() > r.right() + 1:
                x, y, h = r.x(), y + h + self.gap // 2, 0
            if apply:
                it.setGeometry(QRect(QPoint(x, y), z))
            x, h = x + z.width() + self.gap, max(h, z.height())
        return y + h - r.y()


class Main(QMainWindow):
    faces = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(riki.NAME)
        self.setAcceptDrops(True)
        g = self.screen().availableGeometry()                 # mazā ekrānā logs nedrīkst būt lielāks par ekrānu
        self.resize(min(1500, g.width() - 20), min(900, g.height() - 60))
        self.proj, self.job, self.undo, self.redo, self.sel, self.audio8 = M.Project(), None, [], [], None, None
        self.again, self.keys = False, Keys(self)
        self.prefs = riki.load_prefs()
        self.proj.set.update({k: v for k, v in self.prefs.get("set", {}).items() if k in M.DEFAULTS})
        self.player = skats.Player(self.proj)
        self.view, self.tiles, self.tl = skats.Preview(self.player), skats.Tiles(self.player), skats.Timeline(self.player)
        self._build()
        self.tiles.setToolTip("Visas kameras šajā brīdī. Klikšķis uz bildes: izvēlētais kadrs tiek rādīts no šīs kameras (taustiņi 1–9).")
        self.player.moved.connect(self._moved)
        self.player.state.connect(lambda on: (self.act["play"].setIcon(skats.icon("pause" if on else "play")), self.act["play"].setIconText("Pauze" if on else "Atskaņot")))
        self.tiles.picked.connect(self.set_cam)
        self.tl.seek.connect(self.player.seek)
        self.tl.before.connect(self.push)
        self.tl.selected.connect(self.select)
        self.tl.skip_picked.connect(self.select_skip)
        self.tl.menu.connect(lambda pos: self.tl_menu().exec(pos))
        self.tl.edited.connect(lambda: (self.changed(lists=True), self.enable()))
        self.tl.bounds.connect(self.set_bounds)
        self._keys()
        last = riki.data_dir() / "pedejais.slav"
        if last.exists():
            try:
                self.load(last, quiet=True)
            except Exception:
                riki.log_exc("Pēdējo projektu neizdevās atvērt")
        self.refresh()
        self.faces.connect(self.no_faces)
        threading.Thread(target=self._probe, daemon=True).start()

    def _probe(self):
        """Vai seju meklēšana tiešām strādā: OpenCV ielāde aizņem brīdi, tāpēc ārpus loga pavediena."""
        why = video.faces_why()
        try:
            self.faces.emit(why)
        except RuntimeError:                                   # logs jau aizvērts
            pass

    def no_faces(self, why):
        """Seju meklēšana šajā datorā nestrādā: slēdzis to parāda, nevis klusi neko nedara."""
        self.cv_ok = not why
        if why:
            c = self.fx["smart"]
            c.setEnabled(False)
            c.setToolTip(f"{NO_CV}\n\nIemesls: {why}.")
        self.backs_state()

    def backs_state(self):
        """“Kadri no aizmugures” ir lietojams tikai tad, kad tas kaut ko var mainīt; citādi pelēks un pasaka, kāpēc."""
        ok = self.cv_ok and bool(self.proj.set["smart"])
        self.backs.setEnabled(ok and not self.busy)
        self.backs.setToolTip(BACKS_TIP if ok else BACKS_TIP + "\n\nŠobrīd nedarbojas: " +
                              ("vispirms ieslēdz “Gudrā kadrēšana”." if self.cv_ok else "šajā datorā nav seju meklēšanas daļas (OpenCV)."))

    # ------------------------------------------------------------ logs
    def _build(self):
        def side(w, *fixed):
            """Sānu panelis: saturs ritināms, galvenās soļu pogas (fixed) vienmēr redzamas apakšā, arī mazā ekrānā."""
            s = QScrollArea()
            s.setWidgetResizable(True)
            s.setFrameShape(QFrame.NoFrame)
            s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            s.setWidget(w)
            w.setObjectName("side")
            box = QWidget()
            box.setObjectName("side")
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 6)
            v.setSpacing(0)
            v.addWidget(s, 1)
            foot = QVBoxLayout()
            foot.setContentsMargins(9, 6, 9, 0)
            for x in fixed:
                foot.addWidget(x)
            v.addLayout(foot)
            box.area = s
            return box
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
        self.bsync = btn("1. Sinhronizēt un atrast dziesmas", self.do_sync, "Saliek visas kameras pēc skaņas un atrod dziesmas")
        self.bsync.setObjectName("go")
        l.addWidget(head("2. Montāža"))
        self.mode = combo(["Slavēšana (katra dziesma atsevišķi)", "Koncerts (viens garš video)"], self.proj.set["mode"], lambda v: self.setting("mode", v), ["slavesana", "koncerts"])
        self.mode.setToolTip("Slavēšana: katra dziesma kļūst par atsevišķu video. Koncerts: viss ieraksts vienā garā video, arī runa starp dziesmām.")
        l.addWidget(self.mode)

        def slider(key, tip):
            sl = QSlider(Qt.Horizontal, minimum=0, maximum=100, value=int(self.proj.set[key] * 100), pageStep=25)
            sl.valueChanged.connect(lambda v: self.setting(key, v / 100))
            sl.setFocusPolicy(Qt.NoFocus)
            sl.setToolTip(tip)
            return sl

        def row(text, w, tip, *ends):
            t = QLabel(text)
            t.setToolTip(tip), w.setToolTip(tip)
            l.addWidget(t)
            h = QHBoxLayout()
            for x in ends[:1]:
                h.addWidget(dim(x))
            h.addWidget(w, 1)
            for x in ends[1:]:
                h.addWidget(dim(x))
            l.addLayout(h)
        tip = "Cik bieži mainās kadri. Pa kreisi: garāki, mierīgāki kadri. Pa labi: īsāki kadri un ātrāka montāža. Jau samontētās dziesmas mainās uzreiz."
        self.tempo = slider("tempo", tip)
        row("Griezumu temps", self.tempo, tip, "Mierīgāk", "Ātrāk")
        tip = ("Cik pamanāmi ir pietuvinājumi, panorāmas un tuvplāni un cik bieži tie parādās. Maigi: tik tikko manāmi. "
               "Izteikti: skaidri redzama kustība un vairāk tuvplānu. Mainās uzreiz, arī priekšskatījumā.")
        self.amt = combo(M.AMTS, self.proj.set["fx_amt"], lambda v: self.setting("fx_amt", v))
        row("Efektu stiprums", self.amt, tip)
        self.backs = combo(M.BACKS, self.proj.set["backs"], lambda v: self.setting("backs", v))
        row("Kadri no aizmugures", self.backs, BACKS_TIP)
        tip = "Jo vairāk pa labi, jo mazāk kustīgu un neasu kadru nonāk montāžā (kadri tad var būt garāki). Mainās uzreiz."
        self.strict = slider("strict", tip)
        row("Stingrība pret kratīgiem kadriem", self.strict, tip, "Pielaidīgi", "Stingri")
        self.fx = {}

        def check(k, t, tip, to):
            c = self.fx[k] = QCheckBox(t)
            c.setChecked(bool(self.proj.set[k]))
            c.setFocusPolicy(Qt.NoFocus)
            c.setToolTip(tip)
            c.toggled.connect(lambda v, k=k: self.setting(k, v))
            to.addWidget(c)
            return c
        check("smart", "Gudrā kadrēšana (atrod sejas)", SMART_TIP, l)
        self.cv_ok = video.faces_ok()                          # ātrā pārbaude; īstā (vai OpenCV tiešām strādā) notiek fonā, sk. no_faces
        if not self.cv_ok:
            self.no_faces("OpenCV nav uzstādīts")
        self.fxbtn = btn("", self.fold_fx, "Parādīt vai paslēpt visus efektu un pāreju slēdžus")
        self.fxbtn.setObjectName("fold")
        l.addWidget(self.fxbtn)
        self.fxbox, self.fxopen = QWidget(), bool(self.prefs.get("efekti_vala"))
        v = QVBoxLayout(self.fxbox)
        v.setContentsMargins(14, 0, 0, 4)
        for k, t, tip in FX:
            check(k, t, tip, v)
        self.fxbox.setVisible(self.fxopen)
        l.addWidget(self.fxbox)
        self.fx_title()
        self.soon = QTimer(self, singleShot=True, interval=300)   # slīdni velkot pārmontē tikai vienreiz, kad tas apstājas
        self.soon.timeout.connect(self.reedit)
        self.bedit = btn("2. Montēt", self.do_edit, "Sagatavo video, atmet kratīgos kadrus un samontē visas dziesmas mūzikas ritmā")
        self.bedit.setObjectName("go")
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
        self.bexp = btn("3. Saglabāt video…", self.do_export, "Saglabā gatavos video (un Reels) izvēlētajā mapē")
        self.bexp.setObjectName("go")
        r.addStretch()

        C = QWidget()
        c = QVBoxLayout(C)
        c.setContentsMargins(0, 8, 0, 0)
        sp = QSplitter(Qt.Horizontal)
        sp.addWidget(self.view), sp.addWidget(self.tiles)
        sp.setSizes([900, 260])
        c.addWidget(sp, 1)
        fns = dict(prev=lambda: self.jump(-1), play=self.player.toggle, next=lambda: self.jump(1), split=self.split, remove=self.remove_shot,
                   cut=self.cut_marked, trim_a=lambda: self.trim(0), trim_b=lambda: self.trim(1), undo=self.do_undo, redo=self.do_redo,
                   restore=self.restore, unmark=self.unmark)
        fns["in"], fns["out"] = (lambda: self.set_mark(0)), (lambda: self.set_mark(1))
        self.act, self.tools = {}, {}
        bar, grp = Flow(), None
        for t in TOOLS:
            if t is None:
                grp = None
                continue
            k, under, text, key, tip = t
            a = self.act[k] = QAction(skats.icon(k), text, self)
            a.setIconText(under or text)
            a.setToolTip(tip + (f"  (taustiņš {KEYS.get(key, key)})" if key else ""))
            if key:
                a.setShortcut(QKeySequence(key))
            a.setShortcutContext(Qt.WindowShortcut)
            a.triggered.connect(lambda _=0, f=fns[k]: f())
            self.addAction(a)
            if not under:
                continue
            if grp is None:
                fr = QFrame()
                fr.setObjectName("row")
                grp = QHBoxLayout(fr)
                grp.setContentsMargins(3, 3, 3, 3)
                grp.setSpacing(1)
                bar.addWidget(fr)
            b = self.tools[k] = QToolButton()
            b.setObjectName("tool")
            b.setDefaultAction(a)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIconSize(QSize(28, 28))
            b.setFixedHeight(66)
            b.setFocusPolicy(Qt.NoFocus)
            grp.addWidget(b)
        c.addLayout(bar)
        h = QHBoxLayout()
        self.time = QLabel("0:00.0")
        self.time.setObjectName("time")
        self.time.setToolTip("Kursora vieta ierakstā")
        self.time.setMinimumWidth(64)
        self.b916 = btn("9:16", self.toggle916, "Rādīt, kā kadrs izskatīsies vertikālā klipā", QToolButton)
        self.b916.setCheckable(True)
        self.status = QLabel()
        self.status.setObjectName("dim")
        self.status.setWordWrap(True)                          # garš paziņojums nedrīkst izstumt sānu paneļus
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.status.setFixedHeight(34)
        self.bar = QProgressBar(maximum=1000, textVisible=False)
        self.bar.setFixedWidth(220)
        self.bcancel = btn("Atcelt", lambda: self.job and self.job.stop.cancel())
        self.bskip = btn("Izlaist", lambda: self.job and (setattr(self.job.stop, "skip", True), self.bskip.hide(), self.say("Izlaižu: vēl brīdi…")),
                         "Neskatīties tālāk, kur kadros ir cilvēki (vājā datorā ar gariem ierakstiem tas var būt ilgi). Montāža notiks ar to, kas jau apskatīts; "
                         "pārējo programma apskatīs nākamajā “Montēt” reizē.")
        self.bskip.hide()
        for w in (self.time, self.b916, btn("Viss", lambda: self.tl.fit(), "Rādīt visu laika līniju", QToolButton),
                  btn("Dziesma", self.fit_song, "Rādīt dziesmu, kurā ir kursors", QToolButton)):
            h.addWidget(w)
        h.addWidget(self.status, 1)
        h.addWidget(self.bar), h.addWidget(self.bskip), h.addWidget(self.bcancel)
        c.addLayout(h)
        c.addWidget(self.tl)
        sp = QSplitter(Qt.Horizontal)
        self.left, self.right = side(L, self.bsync, self.bedit), side(R, self.bexp)
        sp.addWidget(self.left), sp.addWidget(C), sp.addWidget(self.right)
        sp.setSizes([320, 880, 300])
        sp.setStretchFactor(1, 1)
        self.setCentralWidget(sp)
        m = self.menuBar().addMenu("Projekts")
        for t, f, k in (("Jauns", self.new, "Ctrl+N"), ("Atvērt…", self.open, "Ctrl+O"), ("Saglabāt kā…", self.save_as, "Ctrl+S"), (None, 0, 0),
                        ("undo", 0, 0), ("redo", 0, 0), (None, 0, 0),
                        ("Iztīrīt pagaidu failus…", self.clean, ""), ("Palīdzība", self.help, "F1"),
                        ("Atvērt kļūdu žurnāla mapi", self.open_log, "")):
            if t is None:
                m.addSeparator()
                continue
            if t in self.act:
                m.addAction(self.act[t])
                continue
            a = QAction(t, self)
            a.triggered.connect(lambda _=0, f=f: f())
            if k:
                a.setShortcut(QKeySequence(k))
            m.addAction(a)

    def _keys(self):
        def key(k, fn):
            QShortcut(QKeySequence(k), self, activated=fn, context=Qt.WindowShortcut)
        key(Qt.Key_Left, lambda: self.step(-1))               # pārējie taustiņi ir pie rīku pogām (TOOLS)
        key(Qt.Key_Right, lambda: self.step(1))
        key("Shift+Left", lambda: self.step(-self.proj.f(5)))
        key("Shift+Right", lambda: self.step(self.proj.f(5)))
        for i in range(9):
            key(str(i + 1), lambda i=i: self.set_cam(i))

    # ------------------------------------------------------------ stāvoklis
    busy = property(lambda s: s.job is not None)

    def say(self, t):
        self.status.setText(t)
        self.status.setToolTip(t)

    def wait(self):
        self.say("Pagaidi, kamēr iesāktais darbs ir pabeigts (vai spied “Atcelt”).")

    def setting(self, k, v):
        if self.proj.set.get(k) == v:
            return
        self.proj.set[k] = v
        self.prefs["set"] = self.proj.set
        riki.save_prefs(self.prefs)
        self.view.update()
        self.autosave()
        if k in self.fx:
            self.fx_title()
        if k == "smart":
            self.backs_state()
        if k == "backs" and any(s["shots"] for s in self.proj.sections) and not video.has_people(self.proj):
            return self.say("Lai šis darbotos, vienreiz jāspiež “Montēt”: programma apskatīs, kur kadros ir cilvēki.")     # citādi nekas nemainītos
        if k in EDIT:
            self.soon.start()

    def fx_title(self):
        n = sum(bool(self.proj.set[k]) for k, *_ in FX)
        self.fxbtn.setText(f"{'▾' if self.fxopen else '▸'}  Efekti un pārejas ({n} no {len(FX)} ieslēgti)")

    def fold_fx(self):
        self.fxopen = not self.fxopen
        self.fxbox.setVisible(self.fxopen)
        self.fx_title()
        self.prefs["efekti_vala"] = self.fxopen
        riki.save_prefs(self.prefs)

    def sync_set(self):
        """Slēdži un slīdņi rāda projekta iestatījumus (pēc projekta ielādes)."""
        st = self.proj.set
        ws = [self.mode, self.tempo, self.strict, self.amt, self.backs, *self.fx.values()]
        for w in ws:
            w.blockSignals(True)
        self.mode.setCurrentIndex(max(0, self.mode.findData(st["mode"])))
        self.tempo.setValue(int(st["tempo"] * 100)), self.strict.setValue(int(st["strict"] * 100))
        self.amt.setCurrentIndex(max(0, self.amt.findData(st["fx_amt"])))
        self.backs.setCurrentIndex(max(0, self.backs.findData(st["backs"])))
        for k, c in self.fx.items():
            c.setChecked(bool(st[k]))
        for w in ws:
            w.blockSignals(False)
        self.fx_title()

    def reedit(self):
        """Pēc tempa, stipruma, efektu vai kameras biežuma maiņas: samontētās dziesmas uzreiz pārmontē ar to pašu variantu.
        Ar roku labotās dziesmas paliek neskartas. Ja dziesmu ir daudz, tas notiek fonā."""
        P = self.proj
        if self.busy:                                          # maiņa darba laikā nepazūd: pārmontē, kad darbs beidzies (sk. run)
            self.again = True
            return
        have = [i for i, s in enumerate(P.sections) if s["shots"]]
        idx = [i for i in have if not P.sections[i].get("manual") and self._ready(i)]
        man = sum(bool(P.sections[i].get("manual")) for i in have)
        if not idx:
            if have:
                self.say("Ar roku labotās dziesmas netiek mainītas: izvēlies dziesmai “Cits montāžas variants” vai spied “Montēt”." if man == len(have) else
                         "Šīm izmaiņām vēl jāsagatavo video: spied “Montēt”.")
            return
        self.push()
        playing = self.player.playing

        def done(_=None):
            self.sel = self.tl.skip_sel = None
            self.changed(lists=True)
            self.enable()
            self.say("Montāža pielāgota jaunajiem iestatījumiem." + (f" Ar roku labotās ({man}) nav mainītas." if man else ""))
            if playing and not self.player.playing:            # fona darbs atskaņošanu apturēja: turpina no tās pašas vietas
                self.player.play()
        if sum(P.sections[i]["b"] - P.sections[i]["a"] for i in idx) <= P.f(INSTANT):
            try:
                montaza.reedit(P, idx, self._audio())
            except Exception as e:
                riki.log_exc()
                return QMessageBox.warning(self, riki.NAME, f"{e}\n\n{WHERE.format(riki.log_path())}")
            done()
        else:
            self.run(lambda progress, stop: montaza.reedit(P, idx, self._audio(), progress, stop), done, "Montāža")

    def autosave(self):
        if self.proj.cams:
            try:
                self.proj.save(riki.data_dir() / "pedejais.slav")
            except OSError:
                pass

    def push(self):
        self.undo.append((self.proj.snapshot(), list(self.tl.mark)))      # atsaukšana atliek arī atzīmes
        del self.undo[:-60]
        self.redo.clear()
        self.tool_state()

    def _swap(self, a, b):
        if not a or self.busy:
            return
        b.append((self.proj.snapshot(), list(self.tl.mark)))
        (self.proj.sections, self.proj.reels), self.tl.mark = a.pop()
        self.sel = self.tl.skip_sel = None
        self.changed(lists=True)
        self.enable()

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
        self.tool_state()
        self.autosave()

    def _moved(self, f):
        self.time.setText(skats.tc(self.proj.t(f)))
        self.tool_state()
        if not self.player.playing or f % 3 == 0:
            self.tiles.ask(f)
        si = self.proj.section_at(f)
        sh = self.proj.sections[si]["shots"] if si is not None else []
        L, _ = M.layers(sh, f)
        self.tiles.active = sh[L[-1][0]]["cam"] if L else None
        if self.player.playing and L and (self.sel != (si, L[-1][0]) or self.tl.skip_sel):
            self.sel, self.tl.skip_sel = (si, L[-1][0]), None
            self.tl.sel = self.sel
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
        self.tl.locked = not free                              # kamēr fonā notiek darbs, projektu mainīt nevar: citādi darbs strādātu ar pusmainītiem datiem
        for w in (self.mode, self.tempo, self.amt, self.backs, self.strict, self.fxbox, self.rlen, self.rper, *(self.cams.itemAt(i).widget() for i in range(self.cams.count())),
                  *(lay.itemAt(i).widget() for lay in (self.secs, self.shot) for i in range(lay.count()))):
            if w:
                w.setEnabled(free)
        self.fx["smart"].setEnabled(free and self.cv_ok)
        self.backs_state()
        if free:
            self.bskip.hide()
        self.bsync.setObjectName("go" if not synced else "")
        self.bedit.setObjectName("go" if synced and not edited else "")
        for b in (self.bsync, self.bedit):
            b.setStyle(b.style())
        self.tool_state()
        n = len(P.reels)
        self.reels.setText(f"Atrasti {n} klipi (sarkanās līnijas laika līnijā). Saglabā tos ar “Saglabāt video”." if n else "")

    def tool_state(self):
        """Rīku pogas ir aktīvas tikai tad, kad tām ir ko darīt."""
        P, free, f = self.proj, not self.busy, self.player.f
        edited = free and any(s["shots"] for s in P.sections)
        sec, sh, i = self._shots(self.cur())
        _, sel, _ = self._shots() if not self._hidden() else (None, None, None)
        mi, mo = self.tl.mark
        on = dict(prev=edited, next=edited, play=bool(P.length), split=sh is not None and f - sh[i]["a"] >= 5 and sh[i]["b"] - f >= 5 and not P.skip_at(f),
                  remove=sel is not None and len(sel) > 1, cut=free and None not in (mi, mo) and any(s["a"] < mo and s["b"] > mi for s in P.sections),
                  trim_a=False, trim_b=False, undo=free and bool(self.undo), redo=free and bool(self.redo),
                  restore=free and bool(self._skip() or P.skip_at(f)), unmark=mi is not None or mo is not None)
        on["in"] = on["out"] = free and bool(P.sections)
        si = P.section_at(f) if free else None
        if si is not None:
            k = M.piece(P.sections[si], f)
            on["trim_a"], on["trim_b"] = bool(k) and f > k[0], bool(k)
        for k, a in self.act.items():
            if a.isEnabled() != bool(on[k]):
                a.setEnabled(bool(on[k]))

    def run(self, fn, done, what):
        if self.busy:
            return
        self.player.pause()
        self.job = j = Job(fn, self)
        j.progress.connect(lambda f, m: (self.bar.setValue(int(f * 1000)), self.say(m), self.bskip.setVisible(j.stop.skippable and not j.stop.skip)))

        def end(res, err=None):
            self.job = None
            if err is None:
                done(res)
            else:
                self.say("Atcelts." if err == "" else "")
                self.refresh()
                if err:
                    QMessageBox.warning(self, riki.NAME, f"{what} neizdevās:\n\n{err}\n\n{WHERE.format(riki.log_path())}")
            self.enable()
            if self.again:                                     # iestatījums mainīts darba laikā
                self.again = False
                self.soon.start()
        j.ok.connect(end)
        j.failed.connect(lambda e: end(None, e))
        self.bar.setValue(0)
        self.enable()
        j.start()

    # ------------------------------------------------------------ kameras
    def fill_cams(self):
        clear(self.cams)
        P, self.freqs = self.proj, []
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
            e.returnPressed.connect(e.clearFocus)              # Enter pabeidz rakstīšanu: pēc tam taustiņi atkal ir rīkiem
            e.installEventFilter(self.keys)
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
            ro = combo(M.ROLES, c.role, lambda v, c=c: (setattr(c, "role", v), self.autosave(), self.soon.start()))
            ro.setToolTip("Ko šī kamera filmē. Solisti: dziedātāji tuvplānā. Mūziķi: bungas, taustiņi, ģitāras. Zāle: plašs kadrs vai skats no aizmugures. "
                          "Neizmantot: šī kamera montāžā neparādās.")
            g.addWidget(ro, 1, 1, 1, 2)
            fq = combo(M.FREQ, c.freq, lambda v, c=c: (setattr(c, "freq", v), self.autosave(), self.soon.start()))
            tip = ("Cik bieži šī kamera parādās montāžā. Retāk: tikai šad tad (piemēram, kamera no aizmugures, kas atkārtojas par bieži). "
                   "Biežāk: šo kameru rāda vairāk. Jau samontētās dziesmas mainās uzreiz.")
            q = dim("Cik bieži rādīt")
            q.setToolTip(tip), fq.setToolTip(tip)
            self.freqs.append(fq)
            hb = QHBoxLayout()
            hb.addWidget(q), hb.addWidget(fq, 1)
            g.addLayout(hb, 2, 1, 1, 2)
            bad = [s for s in c.segs if s.note and not s.ok]
            done = [s for s in P.sections if s["shots"] and str(i) in (s.get("cams") or {})]
            back = bool(done) and 2 * sum(i in s.get("behind", ()) for s in done) >= len(done)      # ko programma secinājusi pēdējā montāžā
            t = QLabel(f"Faili: {len(c.segs)}" + (", galvenā (tās skaņa)" if i == 0 else "") + (" · rāda no aizmugures" if back else "") +
                       (f" · ⚠ {len(bad)} nav salikti" if bad else ""))
            t.setObjectName("dim")
            t.setToolTip("\n".join(f"{Path(s.path).name}: {skats.tc(s.start) + ' · ' if s.ok else ''}{s.note or 'vēl nav sinhronizēts'}" for s in c.segs) +
                         ("\n\nProgramma secināja: šī kamera galvenokārt rāda cilvēkus no aizmugures. Cik bieži tādus kadrus rādīt, nosaka “Kadri no aizmugures” "
                          "(zem “Efektu stiprums”)." if back else ""))
            if bad:
                t.setStyleSheet("color: #ff8a65;")
            g.addWidget(t, 3, 1, 1, 2)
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
        if self.busy:
            return self.wait()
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
        if self.busy:
            return self.wait()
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
        self.sel = self.tl.skip_sel = None
        self.tl.mark = [None, None]
        self.undo.clear(), self.redo.clear()
        self.refresh()
        self.autosave()
        if self.proj.length:
            self.say("Kameras mainītas: spied “Sinhronizēt”.")

    def del_cam(self, i):
        if self.busy:
            return self.wait()
        del self.proj.cams[i]
        if i == 0 or not self.proj.cams:
            self.proj.sections, self.proj.length = [], 0.0
        self.unsync()

    def first_cam(self, i):
        if self.busy:
            return self.wait()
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
        if self.busy:
            return self.wait()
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
                    if M.skips(s):
                        s["skip"] = [[a + d, b + d] for a, b in s["skip"]]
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
        if self.busy:
            return self.wait()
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
                 lambda note: (self.refresh(), self.say((note + " " if note else "") +
                                                        "Samontēts. Noskaties: atstarpe = atskaņot, cipari 1–9 = nomainīt kameru. Lieko izgriez ar pogām zem attēla.")), "Montāža")

    def do_reels(self):
        if self.busy:
            return self.wait()
        self.push()
        L, n = self.rlen.currentData(), self.rper.currentData()
        self.prefs.update(rlen=L, rper=n)
        riki.save_prefs(self.prefs)
        self.run(lambda progress, stop: montaza.find_reels(self.proj, L, n, progress, stop),
                 lambda _: (self.changed(), self.say("Reels brīži atrasti. Ieslēdz “9:16”, lai redzētu, kā tie izskatīsies.")), "Reels meklēšana")

    def do_export(self):
        if self.busy:
            return self.wait()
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
        songs = rendere.exported(P)                            # bez pilnībā izgrieztajām
        if not songs and not P.reels:
            return self.say("Nav ko saglabāt: viss ir izgriezts. Uzklikšķini uz izgrieztās vietas laika līnijā un spied “Atjaunot izgriezto”.")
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
        if mode == "all" and konc and songs:
            files.append((out / f"{safe(Path(P.path).stem if P.path and 'pedejais' not in P.path else 'Koncerts')}.mp4", rendere.jobs(P, songs), False))
        elif mode != "reels":
            k = 0
            for i in songs:
                k += 1
                if mode == "all" or i == cur:
                    files.append((out / f"{k:02} {safe(P.sections[i]['name'])}.mp4", rendere.jobs(P, [i]), False))
        if P.reels and (mode == "reels" or reels.isChecked()):
            files += [(out / f"{safe(r['name'])}.mp4", [rendere.reel_job(r)], True) for r in P.reels]
        held = [f.name for f, *_ in files if not riki.writable(f)]
        if held:
            return QMessageBox.warning(self, riki.NAME, "Šos failus nevar pārrakstīt, jo tie ir atvērti citā programmā (piemēram, video atskaņotājā):\n\n" +
                                       "\n".join(held[:12]) + "\n\nAizver tos un spied “Saglabāt video” vēlreiz.")
        have = [f.name for f, *_ in files if f.exists()]
        if have and QMessageBox.question(self, riki.NAME, "Šie faili jau ir un tiks pārrakstīti:\n\n" + "\n".join(have[:12]) + "\n\nTurpināt?") != QMessageBox.Yes:
            return
        sz, ql = size.currentData(), q.currentIndex()
        total = sum(j[2] - j[1] for _, js, _ in files for j in js)

        black = []

        def go(progress, stop):
            done = 0
            for path, jobs, vert in files:
                n = sum(j[2] - j[1] for j in jobs)
                rendere.render(P, jobs, path, lambda f, m, d=done, n=n: progress((d + f * n) / total, m), stop, size=None if vert else sz, vertical=vert, quality=ql)
                black.extend(f"{path.name}: {skats.tc(P.t(a))} – {skats.tc(P.t(b))} (laika līnijā)" for a, b in rendere.BLACK)
                done += n
            if konc and mode == "all" and songs:
                (out / "YouTube nodalas.txt").write_text(montaza.chapters(P), encoding="utf-8")
            return len(files)

        def done(n):
            self.say(f"Saglabāti {n} video: {out}")
            if black:
                QMessageBox.warning(self, riki.NAME, f"{len(black)} vietās video iznāca melns, lai gan kamerā bilde ir:\n\n" + "\n".join(black[:10]) +
                                    f"\n\nNoskaties šīs vietas. Sīkāk kļūdu žurnālā:\n{riki.log_path()}")
            if QMessageBox.information(self, riki.NAME, f"Gatavs! Saglabāti {n} video mapē:\n{out}", QMessageBox.Open | QMessageBox.Ok) == QMessageBox.Open:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(out)))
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
            e.returnPressed.connect(e.clearFocus)
            e.installEventFilter(self.keys)
            g.addWidget(e, 0, 0, 1, 2)
            b = btn("⋯", lambda: None, cls=QToolButton)
            m = QMenu(b)
            m.addAction("Rādīt", lambda i=i: (self.player.seek(P.sections[i]["a"]), self.tl.fit(P.sections[i]["a"], P.sections[i]["b"])))
            if s["shots"]:
                m.addAction("Cits montāžas variants", lambda i=i: self.variant(i))
            if M.skips(s):
                m.addAction("Atjaunot visu izgriezto", lambda i=i: self.restore_all(i))
            if s["kind"] == "song":
                m.addAction("Sadalīt divās kursora vietā", lambda i=i: self.split_song(i))
                m.addAction("Dzēst dziesmu", lambda i=i: self.del_song(i))
            b.setMenu(m)
            b.setPopupMode(QToolButton.InstantPopup)
            g.addWidget(b, 0, 2)
            cut = sum(b - a for a, b in M.skips(s))
            t = QLabel(f"{skats.tc(P.t(s['a']))} – {skats.tc(P.t(s['b']))}" + (f" · {s['info']}" if s["info"] else "") +
                       ("" if not cut else " · viss izgriezts, netiks saglabāta" if not M.kept(s) else f" · izgriezts {skats.tc(P.t(cut))}"))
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
            riki.log_exc()
            return QMessageBox.warning(self, riki.NAME, f"{e}\n\n{WHERE.format(riki.log_path())}")
        s["manual"], self.sel = False, None
        self.proj.reels = [r for r in self.proj.reels if r["sec"] != i]
        self.changed(lists=True)
        self.enable()

    def set_style(self, i, v):
        if self.busy:
            return self.wait()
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
        if self.busy:
            return self.wait()
        self.push()
        del self.proj.sections[i]
        self._renumber(drop=i)
        self.sel = self.tl.skip_sel = None
        self.changed(lists=True)
        self.enable()

    def split_song(self, i):
        P, f, s = self.proj, self.player.f, self.proj.sections[i]
        if self.busy:
            return self.wait()
        if not s["a"] + P.f(10) < f < s["b"] - P.f(10):
            return self.say("Nostājies vietā, kur dziesma jāsadala (vismaz 10 s no malām).")
        self.push()
        new = dict(s, name=s["name"] + " (2)", a=f, shots=[], info="", manual=False)
        s["b"], s["shots"], s["info"] = f, [], ""
        M.set_skip(new, M.skips(s)), M.set_skip(s, M.skips(s))  # izgriezumi paliek katrs savā daļā
        P.sections.insert(i + 1, new)
        self._renumber(drop=i)
        self._renumber(ins=i + 1)
        self.sel = self.tl.skip_sel = None
        self.changed(lists=True)
        self.enable()
        self.say("Sadalīts. Spied “Montēt”, lai samontētu abas daļas.")

    def set_bounds(self, si, a, b):
        if self.busy:
            return
        s = self.proj.sections[si]
        sh = [x for x in s["shots"] if x["b"] > a + 3 and x["a"] < b - 3]
        if sh:
            sh[0]["a"], sh[-1]["b"] = a, b
            sh[0]["d"], sh[0]["tr"] = 0, "cut"
        s["a"], s["b"], s["shots"] = a, b, M.fix(sh)
        if M.skips(s):
            M.set_skip(s, s["skip"])
        self.sel = self.tl.skip_sel = None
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
        self.tl.skip_sel = None
        self.fill_shot()
        self.tl.update()
        self.tool_state()

    # ------------------------------------------------------------ liekā izgriešana
    def select_skip(self, si, k):
        self.sel = self.tl.sel = None
        self.tl.skip_sel = (si, k)
        self.fill_shot()
        self.tl.update()
        self.tool_state()

    def _skip(self):
        """(posms, izgriezuma nr.) izvēlētajam izgriezumam, ja tas vēl ir."""
        h = self.tl.skip_sel
        if h and h[0] < len(self.proj.sections) and h[1] < len(M.skips(self.proj.sections[h[0]])):
            return self.proj.sections[h[0]], h[1]
        return None

    def _skipped(self, text):
        """Pēc izgriezumu maiņas."""
        self.proj.clean_reels()
        self.sel = self.tl.skip_sel = None
        self.changed(lists=True)
        self.enable()
        self.say(text)

    def step(self, d):
        """Pa kadram; izgrieztajam pārlec pāri (tajā var iekļūt tikai ar klikšķi)."""
        P, f = self.proj, self.player.f + d
        if not P.skip_at(self.player.f):
            while P.skip_at(f):
                si, k = P.skip_at(f)
                f = P.sections[si]["skip"][k][1] if d > 0 else P.sections[si]["skip"][k][0] - 1
        self.player.seek(f)

    def set_mark(self, k):
        P, m, f = self.proj, self.tl.mark, self.player.f
        if self.busy or not P.sections:
            return
        m[k] = f
        if None not in m and m[1] <= m[0]:                     # beigas pirms sākuma: paliek tikai jaunā atzīme
            m[1 - k] = None
        self.tl.update()
        self.tool_state()
        self.say(f"Atzīmēts {skats.tc(P.t(m[0]))} – {skats.tc(P.t(m[1]))} ({skats.tc(P.t(m[1] - m[0]))}). Spied “Izgriezt atzīmēto” (X)." if None not in m else
                 "Sākums atzīmēts. Tagad nostājies liekās daļas beigās un spied “Beigas” (O)." if k == 0 else
                 "Beigas atzīmētas. Tagad nostājies liekās daļas sākumā un spied “Sākums” (I).")

    def unmark(self):
        self.tl.mark = [None, None]
        self.tl.update()
        self.tool_state()

    def cut_marked(self):
        P, (a, b) = self.proj, self.tl.mark
        if self.busy or a is None or b is None:
            return self.say("Vispirms atzīmē liekās daļas sākumu (I) un beigas (O).")
        hit = [s for s in P.sections if s["a"] < b and s["b"] > a]
        if not hit:
            return self.say("Atzīmētajā vietā nav nevienas dziesmas: tur nekas netiek saglabāts arī tāpat.")
        self.push()
        for s in hit:                                          # atzīme pāri vairākām dziesmām: katrā izgriež savu daļu
            M.add_skip(s, max(a, s["a"]), min(b, s["b"]))
        self.tl.mark = [None, None]
        self.player.seek(max(hit[0]["a"], a - 1))
        self._skipped(f"Izgriezts {skats.tc(P.t(b - a))}. Atskaņo, lai pārbaudītu savienojumu. Atjaunot: uzklikšķini uz svītrotās vietas laika līnijā.")

    def trim(self, k):
        """Nogriezt dziesmas sākumu (k=0) līdz kursoram vai beigas (k=1) no kursora."""
        P, f = self.proj, self.player.f
        si = P.section_at(f)
        if self.busy or si is None:
            return self.say("Nostājies dziesmā, kurai jānogriež sākums vai beigas.")
        s = P.sections[si]
        a, b = (s["a"], f) if k == 0 else (f, s["b"])
        if b <= a:
            return
        self.push()
        M.add_skip(s, a, b)
        if k:
            self.player.seek(max(s["a"], f - 1))
        self._skipped(f"“{s['name']}”: {'sākums nogriezts' if k == 0 else 'beigas nogrieztas'} ({skats.tc(P.t(b - a))}). Atjaunot: uzklikšķini uz svītrotās vietas laika līnijā.")

    def restore(self):
        h = self._skip()
        if not h and self.proj.skip_at(self.player.f):
            si, k = self.proj.skip_at(self.player.f)
            h = self.proj.sections[si], k
        if self.busy or not h:
            return self.say("Uzklikšķini uz izgrieztās (svītrotās) vietas laika līnijā, tad spied “Atjaunot izgriezto”.")
        self.push()
        del h[0]["skip"][h[1]]
        self._skipped("Izgrieztā vieta atjaunota.")

    def restore_all(self, i):
        if self.busy:
            return
        self.push()
        self.proj.sections[i]["skip"] = []
        self._skipped("Viss izgrieztais šajā dziesmā atjaunots.")

    def tl_menu(self):
        """Labais klikšķis laika līnijā: galvenās darbības šajā vietā."""
        m = QMenu(self)
        m.setToolTipsVisible(True)
        for k in ("split", "remove", None, "in", "out", "cut", "unmark", None, "trim_a", "trim_b", "restore", None, "undo", "redo"):
            m.addAction(self.act[k]) if k else m.addSeparator()
        return m

    def _shots(self, at=None):
        at = at or self.sel or self.cur()
        if not at or self.busy or at[0] >= len(self.proj.sections) or at[1] >= len(self.proj.sections[at[0]]["shots"]):
            return None, None, None
        return self.proj.sections[at[0]], self.proj.sections[at[0]]["shots"], at[1]

    def _hidden(self):
        """Izvēlēta izgriezta vieta vai kursors tajā bez izvēlēta kadra: kadri tur nav redzami, tāpēc kadru darbības tur nenotiek."""
        return bool(self._skip() or not self.sel and self.proj.skip_at(self.player.f))

    def _touch(self, sec):
        sec["manual"] = True
        M.fix(sec["shots"])
        self.changed()

    def set_cam(self, ci):
        if self._hidden():
            return self.say("Šī vieta ir izgriezta: kadrus tajā mainīt nevar. Lai to atgūtu, spied “Atjaunot izgriezto”.")
        sec, sh, i = self._shots(self.cur() if self.player.playing or not self.sel else self.sel)
        if sh is None or ci >= len(self.proj.cams) or sh[i]["cam"] == ci:
            return
        s, P = sh[i], self.proj
        nd = sh[i + 1]["d"] if i + 1 < len(sh) else 0
        if not P.cams[ci].seg(P.t(s["a"] - M.pre(s["d"])), P.t(s["b"] + M.post(nd)) - .05):
            return self.say(f"{P.cams[ci].name}: šajā vietā šī kamera nefilmēja.")
        self.push()
        s.update(cam=ci, warn=False, cx=None)
        face = montaza.aim(P, s)                               # sejas vieta ir katrai kamerai sava: jaunajai no jauna vai nekāda
        if s["fx"] in ("mirror", "mirror_close", "close") and not P.cams[ci].gopro or s["fx"] == "punch" and not face:
            s["fx"] = ""
        if s["fx"] in ("push", "pull") and not face:
            s["fx"] = "zoom_in" if s["fx"] == "push" else "zoom_out"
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
        if self._hidden():
            return self.say("Šī vieta ir izgriezta: kadrus tajā mainīt nevar. Lai to atgūtu, spied “Atjaunot izgriezto”.")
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
            self.tool_state()
            return self.say("Blakus kadru kameras šajā vietā nefilmēja: nomaini kameru ar cipariem 1–9.")
        del sh[i]
        self.sel = None
        self._touch(sec)

    def jump(self, d):
        P, f = self.proj, self.player.f
        cuts = sorted({x["a"] for s in P.sections for x in s["shots"]} | {r[1] for s in P.sections for r in M.skips(s) if r[1] < s["b"]})
        c = [x for x in cuts if (x > f if d > 0 else x < f) and not P.skip_at(x)]
        if c:
            self.player.seek(c[0] if d > 0 else c[-1])
            at = self.cur()
            at and self.select(*at)

    def fill_shot(self):
        clear(self.shot)
        sec, sh, i = self._shots(self.sel) if self.sel else (None, None, None)
        h = self._skip()
        if h:                                                  # izvēlēta izgriezta vieta
            a, b = h[0]["skip"][h[1]]
            t = QLabel(f"Izgriezta vieta\n{skats.tc(self.proj.t(a))} – {skats.tc(self.proj.t(b))}  ({skats.tc(self.proj.t(b - a))})\n\n"
                       "Šīs vietas gatavajā video nebūs. Malas var pavilkt ar peli skaņas joslā (laika līnijas apakšā).")
            t.setWordWrap(True)
            self.shot.addWidget(t)
            b = btn(" Atjaunot izgriezto", self.restore, "Ielikt šo vietu atpakaļ video")
            b.setIcon(skats.icon("restore"))
            self.shot.addWidget(b)
            return
        if sh is None:
            t = QLabel("Uzklikšķini uz kadra laika līnijā: te parādīsies tā kamera, kustība un pāreja.\n\n"
                       "Kameru nomaina ar cipariem 1–9 vai klikšķi uz kameras bildes blakus priekšskatījumam.\n\n"
                       "Griezt un izgriezt lieko: pogas zem attēla vai labais klikšķis laika līnijā.\n"
                       "I, O  atzīmēt liekās daļas sākumu un beigas\nX  izgriezt atzīmēto\nQ, W  nogriezt dziesmas sākumu / beigas\n"
                       "S  sagriezt kadru    Delete  izņemt kadru\n↑ ↓  iepriekšējais / nākamais griezums\n← →  pa vienam kadram\n\n"
                       "Griezumus un dziesmu robežas var pavilkt ar peli. Izgrieztās vietas ir svītrotas: uzklikšķini, lai atjaunotu.")
            t.setObjectName("dim")
            t.setWordWrap(True)
            self.shot.addWidget(t)
            return
        s, P = sh[i], self.proj

        def put(k, v):
            self.push()
            s[k] = v
            if k == "fx" and v in M.FACE and s.get("px") is None:
                montaza.aim(P, s)
            if k == "tr":
                s["d"] = 0 if v == "cut" else s["d"] or round((.4 if v == "flash" else .8) * P.fps)
            self._touch(sec)
        f = QFormLayout()

        def row(label, w, tip):
            """Saraksti nedrīkst padarīt paneli platāku par tā vietu logā: garš nosaukums tad tiek saīsināts."""
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            w.setMinimumWidth(110)
            l = QLabel(label)
            l.setToolTip(tip), w.setToolTip(tip)
            f.addRow(l, w)
        row("Kamera", combo([f"{k + 1}  {c.name}" for k, c in enumerate(P.cams)], s["cam"], self.set_cam), "No kuras kameras ir šis kadrs (taustiņi 1–9)")
        row("Kustība", combo(list(M.EFFECTS.values()), s["fx"], lambda v: put("fx", v), list(M.EFFECTS)),
            "Kustība vai izgriezums šajā kadrā. “Pietuvinājums uz seju”, “Attālinājums no sejas” un “Tuvplāns uz seju” mērķē uz seju, ko programma atradusi šajā kadrā.")
        if i:
            row("Pāreja", combo(list(M.TRANS.values()), s["tr"], lambda v: put("tr", v), list(M.TRANS)), "Kā iepriekšējais kadrs pāriet šajā kadrā")
            if s["d"]:
                sp = QSpinBox(minimum=2, maximum=int(4 * P.fps), value=s["d"], suffix=" kadri")
                sp.editingFinished.connect(lambda: sp.value() != s["d"] and put("d", sp.value()))
                sp.installEventFilter(self.keys)
                row("Garums", sp, "Cik kadrus ilgst pāreja uz šo kadru")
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
        if s["fx"] in ("push", "pull", "punch") and s.get("px") is None:
            self.shot.addWidget(dim("Šajā kadrā seja nav atrasta: efekts mērķē uz kadra vidu."))
        t = QLabel("Sagriezt vai izņemt šo kadru: pogas zem attēla.")
        t.setObjectName("dim")
        t.setWordWrap(True)
        self.shot.addWidget(t)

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
        self.sel, self.player.f, self.tl.skip_sel, self.tl.mark = None, 0, None, [None, None]
        self.undo.clear(), self.redo.clear()
        self.sync_set()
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
        self.proj, self.sel, self.tl.skip_sel, self.tl.mark = p, None, None, [None, None]
        self.undo.clear(), self.redo.clear()
        self.sync_set()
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
            self.tiles.drop()                                  # Windows neizdzēš failus, kas vēl ir atvērti
            riki.clear_cache()
            left = riki.cache_size()
            self.refresh()
            self.say("Pagaidu faili izdzēsti." if left < 1e6 else
                     f"Daļu pagaidu failu ({left / 1e9:.1f} GB) neizdevās izdzēst, jo tie vēl tiek lietoti: aizver un atver programmu un mēģini vēlreiz.")

    def help(self, show=True):
        """Pamācība ritināmā logā: teksts ir garāks par ekrānu."""
        f = Path(__file__).resolve().parent / "LASI_MANI.txt"
        d = QDialog(self)
        d.setWindowTitle(f"{riki.NAME}: palīdzība")
        v = QVBoxLayout(d)
        t = QPlainTextEdit(f.read_text(encoding="utf-8") if f.exists() else "Pamācības fails LASI_MANI.txt nav atrasts.")
        t.setReadOnly(True)
        v.addWidget(t)
        v.addWidget(dim(f"Ja kaut kas nestrādā: kļūdas tiek pierakstītas failā {riki.log_path()}"))
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.button(QDialogButtonBox.Close).setText("Aizvērt")
        bb.rejected.connect(d.reject)
        v.addWidget(bb)
        g = self.screen().availableGeometry()
        d.resize(min(820, g.width() - 40), min(640, g.height() - 120))
        return d.exec() if show else d

    def open_log(self):
        f = riki.log_path()
        if not f.exists():
            riki.log("Kļūdu žurnāls: šeit programma pieraksta kļūdas, ja tādas notiek.")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(f.parent)))
        self.say(f"Kļūdu žurnāls: {f}")

    def closeEvent(self, e):
        if self.job:
            self.job.stop.cancel()
            self.job.wait(8000)
        self.player.pause()
        self.autosave()
        self.view.stills.end(), self.tiles.end()
        e.accept()


def main():
    if sys.stderr is None or sys.stdout is None:               # pythonw (bez konsoles): viss, kas citādi tiktu izdrukāts, nonāk kļūdu žurnālā
        try:
            sys.stderr = sys.stdout = open(riki.log_path(), "a", encoding="utf-8", buffering=1)
            riki.console = False
        except OSError:
            pass
    sys.excepthook = crash                                     # kļūdas citādi pazustu bez pēdām
    threading.excepthook = lambda a: crash(a.exc_type, a.exc_value, a.exc_traceback)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE.replace("KEKSIS", skats.tick()))
    w = Main()
    w.showMaximized()                                          # arī 1366x768 ekrānā viss ir redzams uzreiz
    for a in sys.argv[1:]:
        if a.lower().endswith(".slav"):
            w.load(a)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
