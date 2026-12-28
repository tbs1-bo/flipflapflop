"""Nimmt SIP-Anrufe mit baresip an und meldet Tastendrücke."""

import json
import logging
import os
import socket
import subprocess
import tempfile
import threading
import time
import wave

log = logging.getLogger(__name__)

ANRUF, TASTE, AUFGELEGT, BEENDET = "anruf", "taste", "aufgelegt", "beendet"

MODULPFADE = (
    "/usr/lib/baresip/modules",
    "/usr/local/lib/baresip/modules",
)

RATE = 8000  # Abtastrate von G.711

# Sekunden, für die eine Anmeldung gilt; baresip erneuert sie nach 90 %.
# Kurz, damit Router den UDP-Eintrag (NAT) nicht vergessen und Anrufe ankommen.
ANMELDEDAUER = 60

KONFIGURATION = """\
call_max_calls 1
audio_source aufile,{ton}
audio_player aubridge,anrufer
audio_alert aubridge,klingel
ctrl_tcp_listen 127.0.0.1:{port}
module_path {module}
module g711.so
module aufile.so
module aubridge.so
module_app account.so
module_app menu.so
module_app ctrl_tcp.so
{zusatz}
"""


class NetstringLeser:
    "Zerlegt einen Bytestrom aus Netstrings (<Länge>:<Daten>,)."

    def __init__(self):
        self._puffer = b""

    def lesen(self, daten):
        self._puffer += daten
        nachrichten = []
        while b":" in self._puffer:
            laenge, rest = self._puffer.split(b":", 1)
            n = int(laenge)
            if len(rest) < n + 1:
                break
            if rest[n:n + 1] != b",":
                raise ValueError("ungültiger Netstring")
            nachrichten.append(rest[:n])
            self._puffer = rest[n + 1:]
        return nachrichten


class Ereignisfilter:
    "Übersetzt baresip-Ereignisse; beachtet nur den aktuellen Anruf."

    def __init__(self):
        self._id = None

    def uebersetzen(self, ereignis):
        "Liefert (Art, Taste) oder None."
        typ, anruf = ereignis.get("type"), ereignis.get("id")
        if typ == "CALL_ESTABLISHED":
            self._id = anruf
            return ANRUF, None
        if anruf != self._id or anruf is None:
            return None
        if typ == "CALL_DTMF_START":
            return TASTE, ereignis.get("param", "")
        if typ == "CALL_CLOSED":
            self._id = None
            return AUFGELEGT, None
        return None


def _freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _modulpfad():
    for pfad in MODULPFADE:
        if os.path.isdir(pfad):
            return pfad
    raise RuntimeError("baresip-Module nicht gefunden: sudo apt install baresip-core")


def ton_schreiben(ziel, dauer, ansage=None):
    "Schreibt eine WAV-Datei mit `dauer` Sekunden: Ansage, danach Stille."
    daten = b""
    if ansage:
        with wave.open(ansage, "rb") as w:
            if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
                raise ValueError(f"{ansage}: erwartet mono, 16 Bit, {RATE} Hz")
            daten = w.readframes(w.getnframes())
    laenge = 2 * RATE * dauer
    with wave.open(ziel, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(daten[:laenge].ljust(laenge, b"\0"))


class Baresip:
    """Startet baresip und legt (Art, Taste) in die übergebene Queue.

    Der Anrufer hört die Ansage, danach Stille. An deren Ende legt baresip auf, `hoechstdauer`
    (Sekunden) begrenzt damit auch das Gespräch.
    """

    def __init__(self, queue, server, nebenstelle, passwort, hoechstdauer=600,
                 programm="baresip", module=None, kontozusatz="", zusatz="",
                 ansage=None):
        if any(z in passwort for z in ';>" \n'):
            raise ValueError("Passwort enthält für baresip unzulässige Zeichen")
        self.queue = queue
        self._ordner = tempfile.TemporaryDirectory(prefix="flipflapflop-")  # Rechte 0700
        self._port = _freier_port()
        self._prozess = None
        self._angemeldet = None  # unbekannt

        ton = self._pfad("ton.wav")
        ton_schreiben(ton, hoechstdauer, ansage)
        self._schreiben("config", KONFIGURATION.format(
            ton=ton, port=self._port, module=module or _modulpfad(),
            zusatz=zusatz))
        self._schreiben("accounts",
                        f"<sip:{nebenstelle}@{server}>;auth_pass={passwort}"
                        f";answermode=auto;regint={ANMELDEDAUER}"
                        f"{kontozusatz}\n")
        self._schreiben("contacts", "")
        self._programm = programm

    def _pfad(self, name):
        return os.path.join(self._ordner.name, name)

    def _schreiben(self, name, inhalt):
        with open(self._pfad(name), "w", encoding="utf-8") as f:
            f.write(inhalt)

    def starten(self):
        # Ausgabe verwerfen, damit keine Zugangsdaten ins Log geraten
        self._prozess = subprocess.Popen(
            [self._programm, "-f", self._ordner.name],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL)
        threading.Thread(target=self._lauschen, daemon=True).start()

    def _verbinden(self):
        for _ in range(50):
            if self._prozess.poll() is not None:
                raise RuntimeError("baresip hat sich beim Start beendet")
            try:
                return socket.create_connection(("127.0.0.1", self._port))
            except ConnectionRefusedError:
                time.sleep(0.2)
        raise RuntimeError("baresip antwortet nicht")

    def _lauschen(self):
        leser, ereignisse = NetstringLeser(), Ereignisfilter()
        try:
            with self._verbinden() as sock:
                log.info("baresip läuft")
                while daten := sock.recv(4096):
                    for nachricht in leser.lesen(daten):
                        self._verarbeiten(json.loads(nachricht), ereignisse)
        except (OSError, RuntimeError, ValueError) as e:
            log.error("Verbindung zu baresip: %s", e)
        self.queue.put((BEENDET, None))

    def _verarbeiten(self, ereignis, ereignisse):
        typ = ereignis.get("type")
        if typ == "REGISTER_OK":
            if not self._angemeldet:  # Erneuerungen nicht protokollieren
                log.info("angemeldet")
            self._angemeldet = True
        elif typ == "REGISTER_FAIL":
            log.warning("Anmeldung fehlgeschlagen: %s", ereignis.get("param"))
            self._angemeldet = False
        ergebnis = ereignisse.uebersetzen(ereignis)
        if ergebnis:
            log.info("%s %s", ergebnis[0], ergebnis[1] or "")
            self.queue.put(ergebnis)

    def beenden(self):
        if self._prozess and self._prozess.poll() is None:
            self._prozess.terminate()
            try:
                self._prozess.wait(5)
            except subprocess.TimeoutExpired:
                self._prozess.kill()
                self._prozess.wait()
        self._ordner.cleanup()
