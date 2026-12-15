"""Darbību žurnāls: Dokumenti\\Rakstu vietu meistars\\zurnals.log (līdz 4 x 2 MB, vecākie dzēšas paši). Ieraksta darbības, posmus, laikus un kļūdas."""
import logging, logging.handlers, sys, threading
from pathlib import Path

import iestatijumi
FILE = iestatijumi.log_file()
log = logging.getLogger("rvm")


class _Stream:
    """print() un kļūdas no visām programmas daļām arī žurnālā (un konsolē, ja tā ir)."""
    def __init__(self, orig, level):
        self.orig, self.level, self.buf = orig, level, ""

    def write(self, s):
        if self.orig:
            try:
                self.orig.write(s)
            except Exception:
                pass
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if line.strip():
                log.log(self.level, line.rstrip())
        return len(s)

    def flush(self):
        if self.orig:
            try:
                self.orig.flush()
            except Exception:
                pass

    def isatty(self):
        return False


def setup():
    FILE.parent.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(FILE, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(h)
    log.setLevel(logging.INFO)
    log.propagate = False
    sys.stdout = _Stream(sys.stdout, logging.INFO)
    sys.stderr = _Stream(sys.stderr, logging.WARNING)

    def hook(t, v, tb):
        log.error("Neparedzēta kļūda", exc_info=(t, v, tb))
    sys.excepthook = hook
    threading.excepthook = lambda a: log.error("Kļūda fonā", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    log.info("=" * 20 + " programma palaista " + "=" * 20)


def info(msg, *a):
    log.info(msg, *a)
