"""Priekšskatījums: kadra salikšana ar pārejām un efektiem, atskaņošana, kameru sīkbildes, laika līnija."""
import subprocess
import threading
import time
from collections import OrderedDict
import numpy as np
from PySide6.QtCore import QElapsedTimer, QIODevice, QObject, QPointF, QRect, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QMediaDevices
from PySide6.QtWidgets import QWidget
import modelis as M
import rendere, riki, video

COLORS = [QColor(c) for c in ("#e8a33d", "#4aa3df", "#6cc070", "#c678dd", "#e06c75", "#3fc1b0", "#d4c15a", "#8d8df0", "#e58fb1")]
BG, PANEL, LINE, TEXT, DIM, ACC = (QColor(c) for c in ("#14161a", "#1d2026", "#30343d", "#e6e8ec", "#8a909c", "#e8a33d"))
RED = QColor("#ff6b6b")
AR = rendere.AR


def color(ci):
    return COLORS[ci % len(COLORS)]


def tc(t):
    t = max(0, t)
    return f"{int(t) // 3600}:{int(t) // 60 % 60:02}:{t % 60:04.1f}" if t >= 3600 else f"{int(t) // 60}:{t % 60:04.1f}"


def qimg(a):
    h, w = a.shape[:2]
    return QImage(a.tobytes(), w, h, 3 * w, QImage.Format_RGB888)


def icon(name):
    """Rīku ikonas zīmētas pašu spēkiem: gaišas uz tumša, asas arī palielinātā ekrānā; izslēgtai pogai pelēkas."""
    def pm(col, acc, red):
        m = QPixmap(84, 84)
        m.fill(Qt.transparent)
        p = QPainter(m)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(3, 3)
        if name in ("next", "out", "trim_b", "redo"):      # spoguļattēls
            p.translate(28, 0)
            p.scale(-1, 1)
        line = lambda c, w=2.4: QPen(c, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        tri = lambda c, *pts: (p.setPen(Qt.NoPen), p.setBrush(c), p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts])))
        box = lambda c, x, y, w, h: (p.setPen(Qt.NoPen), p.setBrush(c), p.drawRoundedRect(QRectF(x, y, w, h), 2, 2))
        cross = lambda x, y, r: (p.setPen(line(red, 2.6)), p.drawLine(QPointF(x - r, y - r), QPointF(x + r, y + r)), p.drawLine(QPointF(x - r, y + r), QPointF(x + r, y - r)))
        if name in ("prev", "next"):
            box(col, 5, 6, 3, 16)
            tri(col, (23, 6), (23, 22), (10, 14))
        elif name == "play":
            tri(acc, (8, 4), (8, 24), (24, 14))
        elif name == "pause":
            box(acc, 6, 5, 6, 18), box(acc, 16, 5, 6, 18)
        elif name == "split":
            box(col, 2, 10, 10, 11), box(col, 16, 10, 10, 11)
            p.setPen(line(acc, 2.2))
            p.drawLine(QPointF(14, 8), QPointF(14, 25))
            tri(acc, (10, 2), (18, 2), (14, 9))
        elif name == "remove":
            p.setPen(line(col, 2)), p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(3, 7, 22, 14), 2, 2)
            cross(14, 14, 4)
        elif name in ("in", "out"):
            p.setPen(line(acc, 3)), p.setBrush(Qt.NoBrush)
            p.drawPolyline(QPolygonF([QPointF(12, 4), QPointF(6, 4), QPointF(6, 24), QPointF(12, 24)]))
            box(col, 11, 10, 14, 8)
        elif name == "cut":
            p.setPen(line(acc, 2.6)), p.setBrush(Qt.NoBrush)
            p.drawPolyline(QPolygonF([QPointF(7, 4), QPointF(3, 4), QPointF(3, 24), QPointF(7, 24)]))
            p.drawPolyline(QPolygonF([QPointF(21, 4), QPointF(25, 4), QPointF(25, 24), QPointF(21, 24)]))
            cross(14, 14, 5)
        elif name in ("trim_a", "trim_b"):
            cross(7, 15, 4)
            p.setPen(line(acc, 2.4))
            p.drawLine(QPointF(14.5, 3), QPointF(14.5, 25))
            box(col, 17, 9, 9, 12)
        elif name in ("undo", "redo", "restore"):
            c = acc if name == "restore" else col
            q = QPainterPath(QPointF(9, 22))
            q.lineTo(17, 22)
            q.arcTo(QRectF(11, 10, 12, 12), -90, 180)
            q.lineTo(9, 10)
            p.setPen(line(c, 2.6)), p.setBrush(Qt.NoBrush)
            p.drawPath(q)
            tri(c, (3, 10), (10, 4.5), (10, 15.5))
        elif name == "unmark":
            p.setPen(line(col, 2.4)), p.setBrush(Qt.NoBrush)
            p.drawPolyline(QPolygonF([QPointF(7, 4), QPointF(3, 4), QPointF(3, 24), QPointF(7, 24)]))
            p.drawPolyline(QPolygonF([QPointF(21, 4), QPointF(25, 4), QPointF(25, 24), QPointF(21, 24)]))
            p.drawLine(QPointF(9, 14), QPointF(19, 14))
        p.end()
        m.setDevicePixelRatio(3)
        return m
    ic, dim = QIcon(), QColor("#4d5360")
    ic.addPixmap(pm(TEXT, ACC, RED), QIcon.Normal)
    ic.addPixmap(pm(dim, dim, dim), QIcon.Disabled)
    return ic


def tick():
    """Ķeksīša bilde izvēles rūtiņām (stila lapai vajag failu). Atgriež ceļu ar / zīmēm."""
    f = riki.data_dir() / "keksis.png"
    try:
        im = QImage(36, 36, QImage.Format_ARGB32)
        im.fill(Qt.transparent)
        p = QPainter(im)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#14161a"), 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(8, 19), QPointF(15, 26), QPointF(28, 10)])
        p.end()
        im.save(str(f))
    except Exception:
        riki.log_exc()
    return f.as_posix()


class Composer:
    """Zīmē gatavo kadru f tieši tā, kā to darīs gala video."""
    def __init__(self, proj):
        self.proj, self.rd = proj, video.Reader(proj)

    def raw(self, cam, t):
        a = self.rd.frame(cam, t)
        if a is None:
            return None
        if any(abs(g - 1) > .004 for g in cam.gain):
            a = a.copy()
            for k in range(3):
                a[..., k] = video.curve(cam.gain[k]).astype(np.uint8)[a[..., k]]
        return qimg(a)

    def draw(self, p, box, f, vertical=False):
        """Atgriež False, ja mazā kopija vēl nav gatava."""
        P = self.proj
        p.fillRect(box, Qt.black)
        si = P.section_at(f)
        sh = P.sections[si]["shots"] if si is not None else []
        if sh and M.skips(P.sections[si]):                 # pie izgriezuma kadri beidzas tāpat kā gala video: bez pārejas uz izgriezto
            k = M.piece(P.sections[si], f)
            sh = M.clip(sh, *k) if k else sh
        L, tr = M.layers(sh, f)
        if not L:
            cam = next((c for c in P.cams if c.seg(P.t(f))), None)
            im = cam and self.raw(cam, P.t(f))
            if im:
                p.drawImage(QRectF(box), im)
            return im is not None or cam is None
        ok = True
        p.save()
        p.setClipRect(box)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        for n, (i, w) in enumerate(L):
            s = sh[i]
            nd = sh[i + 1]["d"] if i + 1 < len(sh) else 0
            e0, e1 = s.get("e0", s["a"] - M.pre(s["d"])), s.get("e1", s["b"] + M.post(nd))
            t = P.t(f)
            if s["slow"]:
                t = P.t(e0) + (t - P.t(e0)) / 2
            cam = P.cams[s["cam"]]
            im = self.raw(cam, t)
            if im is None:
                ok = ok and cam.seg(t) is None
                continue
            x0, y0, x1, y1, mir = M.rect(s, min(1, (f - e0) / max(1, e1 - e0 - 1)), vertical, M.amt(P.set))
            W, H, X = im.width(), im.height(), 0
            if vertical:
                X, W = M.vcx(s) * W - H * 9 / 32, H * 9 / 16
            src = QRectF(X + x0 * W, y0 * H, (x1 - x0) * W, (y1 - y0) * H)
            p.save()
            if tr == "add":
                p.setCompositionMode(QPainter.CompositionMode_Plus)
                w = min(1, 2 * w)
            elif tr == "flash":
                w = 1.0 if (n == 0) == (L[1][1] < .5) else 0.0
            elif n == 0:
                w = 1.0
            p.setOpacity(w)
            if mir:
                p.translate(box.x() * 2 + box.width(), 0)
                p.scale(-1, 1)
            if w > 0:
                p.drawImage(QRectF(box), im, src)
            p.restore()
        if tr == "flash":
            p.fillRect(box, QColor(255, 255, 255, int(255 * (1 - abs(2 * L[1][1] - 1)))))
        if P.set["contrast"]:
            g = QRadialGradient(QPointF(box.center()), box.width() * .62)
            g.setColorAt(.45, QColor(0, 0, 0, 0))
            g.setColorAt(1, QColor(0, 0, 0, 110))
            p.fillRect(box, g)
        if P.set["glow"]:
            p.setCompositionMode(QPainter.CompositionMode_Screen)
            p.fillRect(box, QColor(255, 244, 225, 14))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        e, d = rendere.edges(P, si), 0                      # melnais tikai gatavā faila īstajā sākumā un beigās
        if e and e[2] and e[0] <= f < e[0] + e[2]:
            d = 1 - (f - e[0]) / e[2]
        if e and e[3] and e[1] - e[3] <= f < e[1]:
            d = max(d, 1 - (e[1] - f) / e[3])
        if d > 0:
            p.fillRect(box, QColor(0, 0, 0, int(255 * min(1, d))))
        p.restore()
        return ok


class Feed(QIODevice):
    def __init__(self, data, pos, parent=None):
        super().__init__(parent)
        self.data, self.pos_ = data, pos
        self.open(QIODevice.ReadOnly)

    def readData(self, n):
        k = n // 4
        a = self.data[self.pos_:self.pos_ + k]
        self.pos_ += len(a)
        return np.asarray(a).tobytes()

    def writeData(self, *_):
        return 0

    def bytesAvailable(self):
        return max(0, (len(self.data) - self.pos_) * 4) + super().bytesAvailable()

    def isSequential(self):
        return True


class Player(QObject):
    """Pulkstenis ir skaņa: video seko tai, tāpēc priekšskatījums neaizpeld."""
    moved, state = Signal(int), Signal(bool)

    def __init__(self, proj):
        super().__init__()
        self.proj, self.f, self.playing, self.master, self.stop_at = proj, 0, False, None, None
        self.sink = self.feed = None
        self.timer = QTimer(self, interval=15, timerType=Qt.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.clock = QElapsedTimer()

    def seek(self, f):
        f = max(0, min(self.proj.f(self.proj.length) - 1, int(f)))
        on = self.playing
        if on:
            self.pause()
        self.f = f
        self.moved.emit(f)
        if on:
            self.play()

    def play(self, stop_at=None):
        self.pause()
        g = self.proj.play_from(self.f)                    # no izgrieztas vietas: uzreiz uz tās beigām
        if g >= self.proj.f(self.proj.length):
            return
        if g != self.f:
            self.f = g
            self.moved.emit(g)
        self.stop_at = stop_at
        self._start()
        self.playing = True
        self.timer.start()
        self.state.emit(True)

    def _quiet(self):
        if self.sink:
            self.sink.stop()
            self.sink.deleteLater()
            self.feed.close()
            self.sink = self.feed = None

    def _start(self):
        """Skaņa un pulkstenis no kadra self.f (arī pēc lēciena pāri izgrieztajam)."""
        self._quiet()
        self.base, self.last_us, self.last_ms = self.f, 0, 0
        dev = QMediaDevices.defaultAudioOutput()
        if self.master is not None and not dev.isNull():
            fmt = QAudioFormat()
            fmt.setSampleRate(AR), fmt.setChannelCount(2), fmt.setSampleFormat(QAudioFormat.Int16)
            self.feed = Feed(self.master, int(self.f / self.proj.fps * AR), self)
            self.sink = QAudioSink(dev, fmt, self)
            self.sink.setBufferSize(AR * 4 // 5)
            self.sink.start(self.feed)
        self.clock.start()

    def pause(self):
        if not self.playing:
            return
        self.timer.stop()
        self.playing = False
        self._quiet()
        self.state.emit(False)

    def toggle(self):
        self.pause() if self.playing else self.play()

    def _tick(self):
        ms = self.clock.elapsed()
        t = ms / 1000
        if self.sink and self.sink.error() == QAudio.NoError:
            us = self.sink.processedUSecs()
            if us != self.last_us:
                self.last_us, self.last_ms = us, ms
            t = self.last_us / 1e6 + min(.12, (ms - self.last_ms) / 1000)      # starp skaņas gabaliem - vienmērīgi
        f = self.base + int(t * self.proj.fps)
        end = self.proj.f(self.proj.length)
        if f >= end or (self.stop_at and f >= self.stop_at):
            return self.pause()
        if f > self.f:
            g = self.proj.play_from(f)
            if g >= end:
                return self.pause()
            self.f = g
            if g != f:                                     # izgriezta vieta: pārlec, skaņa turpinās no jaunās vietas
                self._start()
            self.moved.emit(g)


class Stills(QThread):
    """Kamēr mazo kopiju vēl nav: viens kadrs no oriģināla, kad atskaņošana apturēta."""
    ready = Signal(str, float, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.want, self.ev, self.quit_ = None, threading.Event(), False
        self.start(QThread.LowPriority)

    def ask(self, path, t):
        self.want = (path, t)
        self.ev.set()

    def end(self):
        self.quit_ = True
        self.ev.set()
        self.wait(4000)

    def run(self):
        while not self.quit_:
            self.ev.wait()
            self.ev.clear()
            time.sleep(.15)
            w, self.want = self.want, None
            if not w or self.quit_:
                continue
            try:
                raw = riki.run(["-ss", f"{w[1]:.3f}", "-i", w[0], "-frames:v", "1", "-vf", "scale=960:540:force_original_aspect_ratio=decrease,pad=960:540:-1:-1",
                                "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
                if len(raw) == 960 * 540 * 3:
                    self.ready.emit(w[0], w[1], QImage(raw, 960, 540, 2880, QImage.Format_RGB888).copy())
            except (RuntimeError, OSError):
                pass


class Preview(QWidget):
    def __init__(self, player):
        super().__init__()
        self.player, self.comp, self.vertical, self.still, self.msg = player, Composer(player.proj), False, None, ""
        self.setMinimumSize(480, 270)
        self.setFocusPolicy(Qt.ClickFocus)                 # klikšķis paņem taustiņus no nosaukuma lauka: tad atkal strādā I, O, X, atstarpe...
        self.stills = Stills(self)
        self.stills.ready.connect(self._still)
        player.moved.connect(lambda f: self.update())

    def set_project(self, proj):
        self.comp.rd.close()
        self.comp, self.still = Composer(proj), None
        self.update()

    def _still(self, path, t, im):
        self.still = (path, t, im)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0c0d10"))
        r = 9 / 16 if self.vertical else 16 / 9
        w = min(self.width(), int(self.height() * r))
        h = int(w / r)
        box = QRect((self.width() - w) // 2, (self.height() - h) // 2, w, h)
        P = self.player.proj
        if not P.length:
            p.setPen(DIM)
            p.setFont(QFont(self.font().family(), 13))
            p.drawText(self.rect(), Qt.AlignCenter, "Ievelc šeit visu kameru video failus")
            return
        if self.comp.draw(p, box, self.player.f, self.vertical):
            if P.skip_at(self.player.f):
                p.fillRect(box, QColor(12, 13, 16, 150))
                p.setPen(RED)
                p.setFont(QFont(self.font().family(), 13))
                p.drawText(box.adjusted(8, 0, -8, 0), Qt.AlignCenter | Qt.TextWordWrap, "Izgriezts:\nšīs vietas gatavajā video nebūs")
            return
        t = P.t(self.player.f)
        cam = next((c for c in P.cams if c.seg(t)), None)
        s = cam and cam.seg(t)
        if s and self.still and self.still[0] == s.path and abs(self.still[1] - s.src(t)) < .6:
            p.drawImage(box, self.still[2])
        elif s and not self.player.playing:
            self.stills.ask(s.path, s.src(t))
        p.setPen(DIM)
        p.drawText(box.adjusted(0, 0, 0, -10), Qt.AlignHCenter | Qt.AlignBottom, "Kustīgs priekšskatījums būs pēc “Montēt”")


class Tiles(QWidget):
    """Visu kameru sīkbildes; klikšķis = šis kadrs no šīs kameras."""
    picked = Signal(int)
    got = Signal(object)

    def __init__(self, player):
        super().__init__()
        self.player, self.im, self.active = player, {}, None
        self.setMinimumWidth(170)
        self.setFocusPolicy(Qt.ClickFocus)
        self.want, self.ev, self.quit_, self.free = None, threading.Event(), False, None
        self.got.connect(self._got)
        self.th = threading.Thread(target=self._loop, daemon=True)
        self.th.start()

    def ask(self, f):
        self.want = (self.player.proj, f)
        self.ev.set()

    def drop(self):
        """Aizver visas atvērtās mazās kopijas un sagaida, kamēr tas izdarīts. Vajadzīgs pirms pagaidu failu dzēšanas:
        Windows neļauj izdzēst vai pārrakstīt failu, kas vēl ir atvērts."""
        self.want, self.free = None, threading.Event()
        self.ev.set()
        if self.th.is_alive():
            self.free.wait(4)

    def end(self):
        self.quit_ = True
        self.ev.set()
        self.th.join(3)

    def _loop(self):
        rd = None

        def shut():
            try:
                rd and rd.close()
            except Exception:
                pass
        while not self.quit_:
            self.ev.wait()
            self.ev.clear()
            fr, w = self.free, self.want
            if fr:
                shut()
                rd = self.free = None
                fr.set()
            if not w or self.quit_:
                continue
            if rd is None or rd.proj is not w[0]:
                shut()
                rd = video.Reader(w[0], keep=12, size=(320, 180))
            try:
                self.got.emit({i: rd.frame(c, w[0].t(w[1])) for i, c in enumerate(w[0].cams)})
            except Exception:                              # kopija tiek pārrakstīta: nākamreiz
                shut()
                rd = None
            time.sleep(.12)
        shut()

    def _got(self, d):
        self.im = {i: None if a is None else qimg(a) for i, a in d.items()}
        self.update()

    def cells(self):
        n = len(self.player.proj.cams)
        if not n:
            return []
        best = max(((min(self.width() / c, self.height() / -(-n // c) * 16 / 9), c) for c in range(1, n + 1)))
        w, c = best
        w = int(w) - 4
        return [QRect(2 + i % c * (w + 4), 2 + i // c * (w * 9 // 16 + 4), w, w * 9 // 16) for i in range(n)]

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i, r in enumerate(self.cells()):
            c = self.player.proj.cams[i]
            p.fillRect(r, QColor("#0c0d10"))
            if self.im.get(i):
                p.drawImage(r, self.im[i])
            else:
                p.setPen(DIM)
                p.drawText(r, Qt.AlignCenter, "nav video")
            p.setPen(Qt.NoPen)
            p.setBrush(color(i))
            lab = f"{i + 1}  {c.name}" if r.width() > 120 else f"{i + 1}"
            w = p.fontMetrics().horizontalAdvance(lab) + 12
            p.drawRect(r.x(), r.bottom() - 18, min(w, r.width()), 19)
            p.setPen(QColor("#14161a"))
            p.drawText(QRect(r.x() + 6, r.bottom() - 18, r.width() - 8, 19), Qt.AlignVCenter, lab)
            if i == self.active:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(color(i), 3))
                p.drawRect(r.adjusted(1, 1, -1, -1))

    def mousePressEvent(self, e):
        for i, r in enumerate(self.cells()):
            if r.contains(e.position().toPoint()):
                self.picked.emit(i)


class Timeline(QWidget):
    seek, before, menu = Signal(int), Signal(), Signal(object)
    selected, skip_picked, edited, bounds = Signal(int, int), Signal(int, int), Signal(), Signal(int, int, int)
    R, S, V = 20, 24, 50                                   # lineāls, dziesmas, kadri; pārējais - skaņa

    def __init__(self, player):
        super().__init__()
        self.player, self.peaks, self.x0, self.pps, self.sel, self.drag, self.hover = player, None, 0.0, 0.0, None, None, None
        self.mark, self.skip_sel = [None, None], None      # atzīmētais sākums / beigas (kadri); izvēlētais izgriezums (posms, nr.)
        self.locked = False                                # kamēr fonā notiek darbs, griezumus un robežas pavilkt nevar
        self.setFocusPolicy(Qt.ClickFocus)
        self.setMinimumHeight(self.R + self.S + self.V + 56)
        self.setMouseTracking(True)
        player.moved.connect(self._follow)

    def set_master(self, m):
        self.peaks = None
        if m is not None and len(m):
            k = AR // 25
            n = len(m) // k
            v = np.zeros(n, np.float32)
            for i in range(0, n, 5000):
                b = np.asarray(m[i * k:min(n, i + 5000) * k, 0])
                v[i:i + 5000] = np.abs(b.reshape(-1, k)[:, ::8].astype(np.int32)).max(1) / 32768
            self.peaks = v / max(.05, float(np.quantile(v, .995)))
        self.update()

    def fit(self, a=None, b=None):
        P = self.player.proj
        a, b = (0, P.length) if a is None else (P.t(a), P.t(b))
        self.pps = self.width() / max(1, (b - a) * 1.04)
        self.x0 = a - (b - a) * .02
        self._clamp()

    def _clamp(self):
        P = self.player.proj
        lo = self.width() / max(1, P.length) if P.length else 1
        self.pps = max(lo, min(400, self.pps))
        self.x0 = max(0, min(max(0, P.length - self.width() / self.pps), self.x0))
        self.update()

    def resizeEvent(self, e):
        self._clamp()

    def X(self, f):
        return (self.player.proj.t(f) - self.x0) * self.pps

    def F(self, x):
        return self.player.proj.f(self.x0 + x / self.pps) if self.pps else 0

    def _follow(self, f):
        x = self.X(f)
        if self.pps and not self.drag and (x < 0 or x > self.width() - 30):
            self.x0 = self.player.proj.t(f) - (40 / self.pps if x > 0 else self.width() / 2 / self.pps)
            self._clamp()
        self.update()

    def paintEvent(self, e):
        p, P, W, H = QPainter(self), self.player.proj, self.width(), self.height()
        p.fillRect(self.rect(), PANEL)
        if not P.length or not self.pps:
            return
        f0, f1 = self.F(0), self.F(W)
        step = next((s for s in (1, 2, 5, 10, 30, 60, 120, 300, 600, 1800) if s * self.pps > 70), 3600)
        p.setPen(DIM)
        for k in range(int(self.x0 / step), int((self.x0 + W / self.pps) / step) + 2):
            x = int((k * step - self.x0) * self.pps)
            p.drawLine(x, self.R - 5, x, self.R)
            p.drawText(x + 4, self.R - 5, f"{k * step // 60}:{k * step % 60:02}")
        y0, y1, y2 = self.R, self.R + self.S, self.R + self.S + self.V
        if self.peaks is not None:
            t = self.x0 + np.arange(W + 1) / self.pps
            i = np.clip((t * 25).astype(int), 0, len(self.peaks) - 1)
            m, h = (y2 + H) // 2, (H - y2) // 2 - 3
            v = np.maximum.reduceat(self.peaks, np.minimum(i[:-1], len(self.peaks) - 1)) if (np.diff(i) > 0).all() else self.peaks[i[:-1]]
            p.setPen(QColor("#5d6675"))
            for x in range(W):
                k = int(min(1, v[x]) * h)
                p.drawLine(x, m - k, x, m + k)
        for si, s in enumerate(P.sections):
            if s["b"] < f0 or s["a"] > f1:
                continue
            a, b = self.X(s["a"]), self.X(s["b"])
            song = s["kind"] == "song"
            r = QRectF(a, y0 + 2, b - a, self.S - 4)
            p.fillRect(r, QColor("#4a3a1c") if song else QColor("#2a2e36"))
            p.setPen(QColor("#ffd48a") if song else DIM)
            p.drawText(r.intersected(QRectF(0, 0, W, H)).adjusted(8, 0, -8, 0), Qt.AlignVCenter, s["name"])
            p.fillRect(QRectF(a, y0, 2, H - y0), ACC if song else LINE)
            p.fillRect(QRectF(b - 2, y0, 2, H - y0), ACC if song else LINE)
            for i, h in enumerate(s["shots"]):
                if h["b"] < f0 or h["a"] > f1:
                    continue
                x, z = self.X(h["a"]), self.X(h["b"])
                c = color(h["cam"])
                r = QRectF(x, y1 + 2, max(1, z - x - 1), self.V - 4)
                p.fillRect(r, c if self.sel == (si, i) else c.darker(165))
                if self.sel == (si, i):
                    p.setPen(QPen(Qt.white, 2))
                    p.drawRect(r.adjusted(1, 1, -1, -1))
                if h["warn"]:
                    p.fillRect(QRectF(x, y1 + 2, z - x - 1, 4), QColor("#ff5555"))
                if z - x > 16:
                    p.setPen(QColor("#14161a") if self.sel == (si, i) else TEXT)
                    p.drawText(r.adjusted(6, 4, -2, 0), Qt.AlignTop, str(h["cam"] + 1))
                    if z - x > 70 and (h["fx"] or h["slow"]):
                        p.drawText(r.adjusted(6, 0, -2, -4), Qt.AlignBottom, p.fontMetrics().elidedText(
                            M.EFFECTS[h["fx"]] if h["fx"] else "Palēnināts", Qt.ElideRight, int(z - x - 10)))
                if h["d"]:
                    q0, q1 = self.X(h["a"] - M.pre(h["d"])), self.X(h["a"] + M.post(h["d"]))
                    q = QPainterPath(QPointF(q0, y1 + 2))
                    q.lineTo(q1, y1 + 2), q.lineTo(q0, y2 - 2), q.lineTo(q1, y2 - 2), q.closeSubpath()
                    p.fillPath(q, QColor(255, 255, 255, 110))
        for r in P.reels:
            p.fillRect(QRectF(self.X(r["a"]), y2 + 1, self.X(r["b"]) - self.X(r["a"]), 4), QColor("#e06c75"))
        for si, s in enumerate(P.sections):                # izgrieztās vietas: tumšas, svītrotas
            for k, (a, b) in enumerate(M.skips(s)):
                if b < f0 or a > f1:
                    continue
                r = QRectF(self.X(a), y1, max(2, self.X(b) - self.X(a)), H - y1)
                on = self.skip_sel == (si, k)
                p.fillRect(r, QColor(12, 13, 16, 150 if on else 195))
                p.fillRect(r, QBrush(RED if on else QColor(255, 107, 107, 150), Qt.BDiagPattern))
                p.fillRect(QRectF(r.x(), y0 + self.S - 5, r.width(), 3), RED)
                p.setPen(QPen(Qt.white if on else RED, 2 if on else 1))
                p.drawRect(r.adjusted(1, 1, -1, -1) if on else r.adjusted(0, 0, -1, 0))
                if r.width() > 76:
                    t = QRectF(r.center().x() - 34, y2 + 4, 68, 18).intersected(QRectF(0, 0, W, H))
                    p.fillRect(t, QColor(12, 13, 16, 220))
                    p.setPen(QColor("#ffb0b0"))
                    p.drawText(t, Qt.AlignCenter, "izgriezts")
        mi, mo = self.mark                                 # atzīmes: sākums un beigas
        if mi is not None and mo is not None:
            p.fillRect(QRectF(self.X(mi), self.R, self.X(mo) - self.X(mi), H - self.R), QColor(232, 163, 61, 46))
        for k, f in enumerate(self.mark):
            if f is None:
                continue
            x, d = self.X(f), (9 if k == 0 else -9)
            p.fillRect(QRectF(x - 1, 0, 2, H), ACC)
            p.setPen(Qt.NoPen), p.setBrush(ACC)
            p.drawPolygon(QPolygonF([QPointF(x, 1), QPointF(x + d, 1), QPointF(x + d, 7), QPointF(x, 13)]))
        x = self.X(self.player.f)
        p.fillRect(QRectF(x - 1, 0, 2, H), Qt.white)

    def _hit(self, pos):
        """Kas ir zem peles: ("cut", posms, kadrs) | ("edge", posms, 0/1) | ("shot", posms, kadrs) |
        ("skipedge", posms, izgriezums, 0/1) - tikai skaņas joslā | ("skip", posms, izgriezums) | None"""
        x, y, P = pos.x(), pos.y(), self.player.proj
        y1 = self.R + self.S
        for si, s in enumerate(P.sections):
            if not s["a"] - 9 / max(self.pps, .001) * 60 <= self.F(x) <= s["b"] + 9 / max(self.pps, .001) * 60:
                continue
            if self.R <= y < y1:
                for k, e in enumerate((s["a"], s["b"])):
                    if abs(self.X(e) - x) < 6:
                        return "edge", si, k
            elif y1 <= y < y1 + self.V:
                for i, h in enumerate(s["shots"]):
                    if i and abs(self.X(h["a"]) - x) < 5:
                        return "cut", si, i
            if y >= y1 + self.V:
                for k, r in enumerate(M.skips(s)):
                    for side in (0, 1):
                        if abs(self.X(r[side]) - x) < 5:
                            return "skipedge", si, k, side
            if y >= y1:
                for k, (a, b) in enumerate(M.skips(s)):
                    if self.X(a) <= x < self.X(b):
                        return "skip", si, k
            if y1 <= y < y1 + self.V:
                for i, h in enumerate(s["shots"]):
                    if self.X(h["a"]) <= x < self.X(h["b"]):
                        return "shot", si, i
        return None

    def mousePressEvent(self, e):
        P = self.player.proj
        if not P.length:
            return
        h = self._hit(e.position())
        if e.button() == Qt.RightButton:                   # izvēlne ar galvenajām darbībām šajā vietā
            self.pick(self.F(e.position().x()), h)
            return self.menu.emit(e.globalPosition().toPoint())
        if h and h[0] in ("cut", "edge", "skipedge") and not self.locked:
            self.before.emit()
            self.drag = h
            return
        self.drag = ("seek",)
        self.pick(self.F(e.position().x()), h)

    def pick(self, f, h):
        self.seek.emit(f)
        if h and h[0] in ("skip", "skipedge"):
            self.skip_picked.emit(h[1], h[2])
        elif h and h[0] in ("shot", "cut"):
            self.selected.emit(h[1], h[2])

    def mouseMoveEvent(self, e):
        P, f = self.player.proj, self.F(e.position().x())
        if not self.drag:
            h = self._hit(e.position()) if P.length else None
            self.setCursor(Qt.SizeHorCursor if h and h[0] in ("cut", "edge", "skipedge") and not self.locked else Qt.ArrowCursor)
            return
        if self.drag[0] == "seek":
            self.seek.emit(f)
        elif self.drag[0] == "cut":
            _, si, i = self.drag
            a, b = P.sections[si]["shots"][i - 1:i + 1]
            f = max(a["a"] + M.post(a["d"]) + 5, min(b["b"] - 5, f))
            t0, t1, tf = P.t(a["a"]), P.t(b["b"]), P.t(f)
            if P.cams[a["cam"]].seg(t0, tf) and P.cams[b["cam"]].seg(tf, t1) or a["b"] == f:
                a["b"] = b["a"] = f
            self.seek.emit(f)
        elif self.drag[0] == "skipedge":
            _, si, k, side = self.drag
            s = P.sections[si]
            sk, r = s["skip"], s["skip"][k]
            if side == 0:
                r[0] = max(sk[k - 1][1] + M.MINK if k else s["a"], min(r[1] - 1, f))
            else:
                r[1] = min(sk[k + 1][0] - M.MINK if k + 1 < len(sk) else s["b"], max(r[0] + 1, f))
            self.seek.emit(r[side] - (side == 0 and r[0] > s["a"]))
        else:
            _, si, k = self.drag
            s = P.sections[si]
            lo = P.sections[si - 1]["b"] if si else 0
            hi = P.sections[si + 1]["a"] if si + 1 < len(P.sections) else P.f(P.length) - 1
            f = max(lo, min(s["b"] - P.f(5), f)) if k == 0 else min(hi, max(s["a"] + P.f(5), f))
            self.bounds.emit(si, *((f, s["b"]) if k == 0 else (s["a"], f)))
            self.seek.emit(f if k == 0 else f - 1)
        self.update()

    def mouseReleaseEvent(self, e):
        d, self.drag = self.drag, None
        if d and d[0] != "seek":
            P = self.player.proj
            if d[0] == "cut":
                M.fix(P.sections[d[1]]["shots"])
            if d[0] == "skipedge":
                M.set_skip(P.sections[d[1]], P.sections[d[1]]["skip"])
                P.clean_reels()
                self.skip_sel = None
            self.edited.emit()

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ShiftModifier or not e.angleDelta().y():
            self.x0 -= d / 120 * 80 / self.pps
        else:
            x = e.position().x()
            t = self.x0 + x / self.pps
            self.pps *= 1.25 ** (d / 120)
            self._clamp()
            self.x0 = t - x / self.pps
        self._clamp()
