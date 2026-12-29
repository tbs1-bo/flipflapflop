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
from lampe import Lampe

log = logging.getLogger(__name__)

BREITE, HOEHE = 28, 13
ZEICHENBREITE, ZEICHENHOEHE = 4, 6
SPALTEN = BREITE // ZEICHENBREITE
ZEILEN_Y = (0, 7)
ANSAGE = os.path.join(HIER, "ansage.wav")
KONFIGURATION = "~/.config/flipflapflop/telefon.ini"
NEUSTART = 3  # Sekunden, die der Arduino nach dem Öffnen braucht
# Mindestabstand zwischen Bildern in Sekunden. Kommen während des Umklappens
# neue Daten, bricht die Firmware ab und zeichnet das nächste Bild nur ab der
# Abbruchstelle. Alle Punkte umzuklappen dauert bei 24 V rund 0,1 s.
BILDPAUSE = 0.15


class FlipdotDisplay(fffserial.SerialDisplay):
    "Sendet vor jedem Bild die Größe, da die Firmware von 126x16 ausgeht."

    _letztes_bild = float("-inf")

    def show(self):
        rest = self._letztes_bild + BILDPAUSE - time.monotonic()
        if rest > 0:
            time.sleep(rest)
        self._safe_write(bytes([self.DIMENSION, self.width, self.height]))
        super().show()
        self._letztes_bild = time.monotonic()

    def auffrischen(self):
        """Schaltet jeden Punkt an und wieder aus. Die Firmware schaltet sonst
        nur geänderte Punkte, hängengebliebene blieben falsch."""
        for an in (True, False):
            self.buffer = [an] * len(self.buffer)
            self.show()


class Anzeige:
    "Zeichnet Text und Cursor zweizeilig auf ein Display."

    def __init__(self, display, schrift):
        self.display = display
        self._text = flipdotfont.TextScroller(display, "", schrift)
        self._zuletzt = None

    def zeigen(self, text, cursor=False, offen=False, neu=False):
        """Der Cursor steht unter dem offenen Zeichen, sonst dahinter.
        Gesendet wird nur bei Änderungen oder mit `neu`, dann schaltet das
        Flipdot-Display vorher alle Punkte um."""
        if cursor and not offen:
            text += " "
        zeilen = [text[i:i + SPALTEN] for i in range(0, len(text), SPALTEN)]
        zeilen = zeilen[-len(ZEILEN_Y):]
        if (zeilen, cursor) == self._zuletzt and not neu:
            return
        self._zuletzt = (zeilen, cursor)
        sichtbar = "\n".join(zeilen)
        if cursor and not offen:
            sichtbar = sichtbar[:-1]  # Leerstelle für den Cursor
        log.info("Anzeige: %r", sichtbar)
        auffrischen = neu and isinstance(self.display, FlipdotDisplay)
        if auffrischen:
            self.display.auffrischen()
        self.display.clear()
        for y, zeile in zip(ZEILEN_Y, zeilen):
            self._text.statictext(zeile, (0, y))
        if cursor:
            x = (len(zeilen[-1]) - 1) * ZEICHENBREITE
            y = ZEILEN_Y[len(zeilen) - 1] + ZEICHENHOEHE - 1
            for i in range(ZEICHENBREITE - 1):
                self.display.px(x + i, y, True)
        self.display.show()
        if auffrischen:
            # Ging das Bild verloren oder wurde es nur teilweise gezeichnet,
            # bliebe die Anzeige sonst bis zum nächsten Buchstaben schwarz.
            self.display.show()


class Lampenschalter:
    """Schaltet die Lampe in einem eigenen Thread, damit ein langsamer oder
    fehlender ESP32 die Texteingabe nicht aufhält. Nach Fehlern wird der
    gewünschte Zustand erneut geschaltet."""

    ERNEUT = 5  # Sekunden bis zum nächsten Versuch

    def __init__(self, geraet, oeffnen=Lampe):
        self._geraet = geraet
        self._oeffnen = oeffnen
        self._soll = False
        self._ende = False
        self._geaendert = threading.Condition()
        self._thread = threading.Thread(target=self._lauf, daemon=True)
        self._thread.start()

    def schalten(self, an):
        with self._geaendert:
            self._soll = an
            self._geaendert.notify()

    def beenden(self):
        "Schaltet die Lampe aus und wartet darauf."
        with self._geaendert:
            self._soll = False
            self._ende = True
            self._geaendert.notify()
        self._thread.join(2 * Lampe.WARTEZEIT + 1)

    def _lauf(self):
        lampe, ist, gestoert = None, None, False
        while True:
            with self._geaendert:
                self._geaendert.wait_for(lambda: self._ende or self._soll != ist)
                soll, ende = self._soll, self._ende
            if soll != ist:
                try:
                    if lampe is None:
                        lampe = self._oeffnen(self._geraet)
                    lampe.helligkeit(100 if soll else 0)
                    ist, gestoert = soll, False
                    log.info("Lampe %s", "an" if soll else "aus")
                except Exception as e:  # Lampe darf das Telefon nie stören
                    if not gestoert:
                        log.warning("Lampe: %s", e)
                    ist, gestoert = None, True
                    if lampe:
                        lampe.close()
                        lampe = None
            if ende:
                if lampe:
                    lampe.close()
                return
            if gestoert:
                with self._geaendert:
                    self._geaendert.wait_for(
                        lambda: self._ende or self._soll != soll, self.ERNEUT)


class Steuerung:
    "Verbindet Telefonereignisse, Texteingabe, Anzeige und Lampe."

    def __init__(self, anzeige, pause, lampe=None):
        self.lampe = lampe
        self.anzeige = anzeige
        self.eingabe = MultiTap(pause)
        self.im_anruf = False
        self._fest = 0  # Anzahl der eingebuchten Zeichen
        self.zeichnen()

    def ereignis(self, art, taste, zeit):
        if art == baresip.ANRUF:
            self.eingabe.leeren()
            self.im_anruf = True
        elif art == baresip.TASTE:
            self.eingabe.taste(taste, zeit)
        elif art == baresip.AUFGELEGT:
            self.im_anruf = False
        if self.lampe and art in (baresip.ANRUF, baresip.AUFGELEGT):
            self.lampe.schalten(self.im_anruf)
        self.zeichnen()

    def tick(self, zeit):
        self.eingabe.tick(zeit)
        self.zeichnen()

    def zeichnen(self):
        text, offen = self.eingabe.text, self.eingabe.offen
        fest = len(text) - offen
        eingebucht = fest > self._fest
        self._fest = fest
        if eingebucht:
            log.info("eingebucht: %r", text[fest - 1])
        self.anzeige.zeigen(text, self.im_anruf, offen, neu=eingebucht)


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


def konfiguration_lesen(pfad):
    "Liefert den Abschnitt [telefon], leer bei fehlender Datei."
    # interpolation=None: Prozentzeichen im Passwort zulassen
    ini = configparser.ConfigParser(interpolation=None)
    ini.read(os.path.expanduser(pfad), encoding="utf-8")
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
    parser.add_argument("--config", default=KONFIGURATION)
    parser.add_argument("--konsole", action="store_true",
                        help="Anzeige in der Konsole statt über die serielle Schnittstelle")
    parser.add_argument("--tastatur", action="store_true",
                        help="Tasten von der Tastatur statt per Anruf")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    conf = konfiguration_lesen(args.config)
    if not args.tastatur and not (conf.get("nebenstelle") and conf.get("passwort")):
        sys.exit(f"Nebenstelle oder Passwort fehlt in {args.config} "
                 "(Vorlage: telefon.beispiel.ini)")

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    q = queue.Queue()
    anzeige = anzeige_erstellen(
        None if args.konsole else conf.get("geraet", "/dev/ttyUSB0"),
        conf.getint("baud", 115200))
    pause = conf.getfloat("pause", 1.0)

    telefon = None
    lampe = Lampenschalter(conf["lampe"]) if conf.get("lampe") else None
    try:
        steuerung = Steuerung(anzeige, pause, lampe)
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
        if lampe:
            lampe.beenden()
        if telefon:
            telefon.beenden()


if __name__ == "__main__":
    sys.exit(main())
