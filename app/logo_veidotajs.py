"""Programmas logo pēc vienota parauga: lieli programmas burti (piemēram, RVM) un draudzes logo stūrī (1/4).

Lietošana (jebkurai programmai):
    python logo_veidotajs.py RVM             -> logo.png un logo.ico šajā mapē
    python logo_veidotajs.py RVM --ena       -> otrs variants: draudzes logo, kuram viena ceturtdaļa aizēnota un tajā burti
Draudzes logo ņem no draudzes_logo.png (blakus šim failam).
"""
import struct, sys
from pathlib import Path
from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath

HERE = Path(__file__).parent
ZILS = QColor("#1f3a5f")            # burtu krāsa


def _text(p, rect, s, color, weight=QFont.Black):
    """Burti pēc iespējas lielāki, lai ietilpst taisnstūrī."""
    f = QFont("Segoe UI")
    f.setWeight(weight)
    size = rect.height()
    while size > 4:
        f.setPixelSize(int(size))
        p.setFont(f)
        br = p.fontMetrics().tightBoundingRect(s)
        if br.width() <= rect.width() and br.height() <= rect.height():
            break
        size *= .95
    p.setPen(color)
    p.drawText(rect, Qt.AlignCenter, s)


def stura(n, s, src):
    """Burti centrā, draudzes logo apakšējā labajā ceturtdaļā."""
    im = QImage(n, n, QImage.Format_ARGB32)
    im.fill(Qt.transparent)
    p = QPainter(im)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(QRectF(0, 0, n, n), n * .14, n * .14)
    _text(p, QRectF(n * .05, n * .06, n * .9, n * .52), s, ZILS)
    q = n * .46
    p.drawImage(QRectF(n - q - n * .03, n - q - n * .03, q, q), src)
    p.end()
    return im


def ena(n, s, src):
    """Draudzes logo; apakšējā labā ceturtdaļa aizēnota, tajā burti."""
    im = QImage(n, n, QImage.Format_ARGB32)
    im.fill(Qt.transparent)
    p = QPainter(im)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("white"))
    p.drawEllipse(QRectF(0, 0, n, n))
    p.drawImage(QRectF(0, 0, n, n), src)
    path = QPainterPath()
    path.moveTo(n / 2, n / 2)
    path.arcTo(QRectF(0, 0, n, n), 0, -90)
    path.closeSubpath()
    p.setBrush(QColor(31, 58, 95, 235))
    p.drawPath(path)
    _text(p, QRectF(n * .53, n * .56, n * .38, n * .22), s, QColor("white"))
    p.end()
    return im


def ico(make, path):
    blobs = []
    for k in (16, 24, 32, 48, 64, 128, 256):
        b = QBuffer()
        b.open(QIODevice.WriteOnly)
        make(k).save(b, "PNG")
        blobs.append((k, bytes(b.data())))
    off, head, body = 6 + 16 * len(blobs), struct.pack("<HHH", 0, 1, len(blobs)), b""
    for k, d in blobs:
        head += struct.pack("<BBBBHHII", k % 256, k % 256, 0, 0, 1, 32, len(d), off + len(body))
        body += d
    Path(path).write_bytes(head + body)


if __name__ == "__main__":
    app = QGuiApplication([])
    s = sys.argv[1] if len(sys.argv) > 1 else "RVM"
    out = Path(sys.argv[sys.argv.index("--uz") + 1]) if "--uz" in sys.argv else HERE
    src = QImage(str(HERE / "draudzes_logo.png"))
    f = ena if "--ena" in sys.argv else stura
    make = lambda k: f(k, s, src)
    make(256).save(str(out / "logo.png"))
    ico(make, out / "logo.ico")
    print("gatavs:", out / "logo.png", out / "logo.ico")
