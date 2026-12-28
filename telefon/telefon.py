#!/usr/bin/env python3
"""Kleine Flipdot-Anzeige per Telefon beschriften.

Einrichtung und Bedienung: siehe README.md
"""

import argparse
import configparser
import logging
import os
import queue
import signal
import sys
import threading
import time

import baresip
from multitap import MultiTap

HIER = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.dirname(HIER)
sys.path.append(WURZEL)

import displayprovider
import fffserial
import flipdotfont

log = logging.getLogger(__name__)

BREITE, HOEHE = 28, 13
ZEICHENBREITE, ZEICHENHOEHE = 4, 6
SPALTEN = BREITE // ZEICHENBREITE
ZEILEN_Y = (0, 7)
ANSAGE = os.path.join(HIER, "ansage.wav")
# Spätere Dateien haben Vorrang; die Zugangsdaten stehen in der ersten.
KONFIGURATIONEN = ("~/.config/boled/telefon.ini",
                   "~/.config/flipflapflop/telefon.ini")
NEUSTART = 3  # Sekunden, die der Arduino nach dem Öffnen braucht


class FlipdotDisplay(fffserial.SerialDisplay):
    "Sendet vor jedem Bild die Größe, da die Firmware von 126x16 ausgeht."

    def show(self):
        self._safe_write(bytes([self.DIMENSION, self.width, self.height]))
        super().show()


class Anzeige:
    "Zeichnet Text und Cursor zweizeilig auf ein Display."

    def __init__(self, display, schrift):
        self.display = display
        self._text = flipdotfont.TextScroller(display, "", schrift)
        self._zuletzt = None

    def zeigen(self, text, cursor=False, offen=False):
        """Der Cursor steht unter dem offenen Zeichen, sonst dahinter.
        Gesendet wird nur bei Änderungen."""
        if cursor and not offen:
            text += " "
        zeilen = [text[i:i + SPALTEN] for i in range(0, len(text), SPALTEN)]
        zeilen = zeilen[-len(ZEILEN_Y):]
        if (zeilen, cursor) == self._zuletzt:
            return
        self._zuletzt = (zeilen, cursor)
        self.display.clear()
        for y, zeile in zip(ZEILEN_Y, zeilen):
            self._text.statictext(zeile, (0, y))
        if cursor:
            x = (len(zeilen[-1]) - 1) * ZEICHENBREITE
            y = ZEILEN_Y[len(zeilen) - 1] + ZEICHENHOEHE - 1
            for i in range(ZEICHENBREITE - 1):
                self.display.px(x + i, y, True)
        self.display.show()


class Steuerung:
    "Verbindet Telefonereignisse, Texteingabe und Anzeige."

    def __init__(self, anzeige, pause):
        self.anzeige = anzeige
        self.eingabe = MultiTap(pause)
        self.im_anruf = False
        self.zeichnen()

    def ereignis(self, art, taste, zeit):
        if art == baresip.ANRUF:
            self.eingabe.leeren()
            self.im_anruf = True
        elif art == baresip.TASTE:
            self.eingabe.taste(taste, zeit)
        elif art == baresip.AUFGELEGT:
            self.im_anruf = False
        self.zeichnen()

    def tick(self, zeit):
        self.eingabe.tick(zeit)
        self.zeichnen()

    def zeichnen(self):
        self.anzeige.zeigen(self.eingabe.text, self.im_anruf, self.eingabe.offen)


def anzeige_erstellen(geraet=None, baud=115200, wartezeit=NEUSTART):
    "Ohne Gerät erscheint die Anzeige in der Konsole."
    if geraet:
        display = FlipdotDisplay(BREITE, HOEHE, serial_device=geraet,
                                 baud=baud, buffered=True)
        time.sleep(wartezeit)
        if not display.display_available():
            log.warning("Anzeige antwortet nicht (%s, %d Baud)", geraet, baud)
    else:
        display = displayprovider.DisplayBase(BREITE, HOEHE)
    schrift = flipdotfont.Font(os.path.join(WURZEL, "ressources/fonts/4x6.bdf"),
                               ZEICHENBREITE, ZEICHENHOEHE)
    return Anzeige(display, schrift)


def konfiguration_lesen(pfade):
    "Liefert den Abschnitt [telefon] aus allen vorhandenen Dateien."
    # interpolation=None: Prozentzeichen im Passwort zulassen
    ini = configparser.ConfigParser(interpolation=None)
    ini.read([os.path.expanduser(p) for p in pfade], encoding="utf-8")
    if not ini.has_section("telefon"):
        ini.add_section("telefon")
    return ini["telefon"]


def tastatur_lesen(q):
    "Tasten von stdin: 0-9 * #, a = neuer Anruf, e = auflegen, q = Ende."
    import termios
    import tty
    fd = sys.stdin.fileno()
    vorher = termios.tcgetattr(fd) if os.isatty(fd) else None
    try:
        if vorher:
            tty.setcbreak(fd)
        q.put((baresip.ANRUF, None))
        while (z := os.read(fd, 1).decode("ascii", "ignore")) != "q":
            if vorher is None and z == "":
                break
            if z == "a":
                q.put((baresip.ANRUF, None))
            elif z == "e":
                q.put((baresip.AUFGELEGT, None))
            elif z and z in "0123456789*#":
                q.put((baresip.TASTE, z))
    finally:
        if vorher:
            termios.tcsetattr(fd, termios.TCSADRAIN, vorher)
        q.put((baresip.BEENDET, None))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="nur diese Datei lesen statt "
                        + " und ".join(KONFIGURATIONEN))
    parser.add_argument("--konsole", action="store_true",
                        help="Anzeige in der Konsole statt über die serielle Schnittstelle")
    parser.add_argument("--tastatur", action="store_true",
                        help="Tasten von der Tastatur statt per Anruf")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    conf = konfiguration_lesen([args.config] if args.config else KONFIGURATIONEN)
    if not args.tastatur and not (conf.get("nebenstelle") and conf.get("passwort")):
        sys.exit("Nebenstelle oder Passwort fehlt, gesucht in: "
                 + (args.config or ", ".join(KONFIGURATIONEN)))

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    q = queue.Queue()
    anzeige = anzeige_erstellen(
        None if args.konsole else conf.get("geraet", "/dev/ttyUSB0"),
        conf.getint("baud", 115200))
    steuerung = Steuerung(anzeige, conf.getfloat("pause", 1.0))

    telefon = None
    try:
        if args.tastatur:
            leser = threading.Thread(target=tastatur_lesen, args=(q,), daemon=True)
            leser.start()
        else:
            telefon = baresip.Baresip(
                q, conf.get("server", "voip.eventphone.de"),
                conf["nebenstelle"], conf["passwort"], ansage=ANSAGE)
            telefon.starten()
        while True:
            try:
                art, taste = q.get(timeout=0.1)
            except queue.Empty:
                steuerung.tick(time.monotonic())
                continue
            if art == baresip.BEENDET:
                return 0 if args.tastatur else 1
            steuerung.ereignis(art, taste, time.monotonic())
    except KeyboardInterrupt:
        return 0
    finally:
        if telefon:
            telefon.beenden()


if __name__ == "__main__":
    sys.exit(main())
