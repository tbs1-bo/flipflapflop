"""
Steuert die Helligkeit einer Lampe, die per PWM an einem ESP32 hängt.
Der ESP32 ist per USB angeschlossen, Sketch: hardware/lampe/lampe.ino

Aufruf: python lampe.py 50
"""

import argparse
import sys
import termios
import time

import serial  # pip install pyserial

BAUD = 115200


class LampeFehler(Exception):
    """Die Lampe ist nicht eingerichtet oder antwortet nicht."""


class Lampe:
    """Lampe am ESP32. Die Helligkeit bleibt nach close() erhalten."""

    WARTEZEIT = 5
    "Sekunden, die der ESP32 insgesamt für eine Antwort hat."

    WIEDERHOLUNG = 1
    "Sekunden, nach denen ein unbeantworteter Befehl erneut gesendet wird."

    def __init__(self, geraet, baud=BAUD):
        self.ser = serial.serial_for_url(geraet, baudrate=baud, timeout=0.2)
        self._neustart_verhindern()

    def _neustart_verhindern(self):
        """HUPCL abschalten: Sonst fallen beim Schließen DTR und RTS ab. Das
        kann den ESP32 neu starten, und die Lampe ginge aus."""
        try:
            attr = termios.tcgetattr(self.ser.fileno())
            attr[2] &= ~termios.HUPCL
            termios.tcsetattr(self.ser.fileno(), termios.TCSANOW, attr)
        except (termios.error, OSError, AttributeError) as e:
            print("WARNUNG: HUPCL nicht abschaltbar:", e, file=sys.stderr)

    def helligkeit(self, prozent):
        """Helligkeit setzen (ganze Zahl, 0 bis 100) und auf die Bestätigung
        warten. Wiederholt den Befehl, da der ESP32 beim Öffnen der
        Schnittstelle neu starten kann."""
        if not isinstance(prozent, int) or not 0 <= prozent <= 100:
            raise ValueError(f"Helligkeit muss ganzzahlig von 0 bis 100 sein: {prozent}")

        ende = time.monotonic() + self.WARTEZEIT
        while time.monotonic() < ende:
            self.ser.reset_input_buffer()
            self.ser.write(b"%d\n" % prozent)
            erneut = min(ende, time.monotonic() + self.WIEDERHOLUNG)
            while time.monotonic() < erneut:
                # andere Zeilen, z. B. Boot-Meldungen, überspringen
                if self.ser.readline().strip() == b"OK %d" % prozent:
                    return
        raise LampeFehler("ESP32 antwortet nicht")

    def close(self):
        self.ser.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def konfiguration():
    """Gerät und Baudrate aus configuration.py lesen."""
    try:
        import configuration
        conf = configuration.lampe
    except (ImportError, AttributeError):
        conf = {}
    return conf.get("serialdevice"), conf.get("serialbaudrate", BAUD)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Helligkeit der Lampe setzen")
    parser.add_argument("prozent", type=int, help="Helligkeit, 0 bis 100")
    parser.add_argument("--geraet", help="serielle Schnittstelle des ESP32, "
                        "sonst aus configuration.py")
    args = parser.parse_args(argv)

    geraet, baud = konfiguration()
    geraet = args.geraet or geraet
    try:
        if not geraet:
            raise LampeFehler("Kein Gerät: --geraet angeben oder 'lampe' in "
                              "configuration.py eintragen")
        with Lampe(geraet, baud) as lampe:
            lampe.helligkeit(args.prozent)
    except (LampeFehler, ValueError, OSError) as e:
        sys.exit(f"Fehler: {e}")


### Tests

class _Esp:
    """Simulierter ESP32 an einem Pseudoterminal. Verschluckt die ersten
    Befehle, wie während eines Neustarts."""

    def __init__(self, verschluckt=0, vorspann=b""):
        import os
        import threading
        import tty
        self.master, self.slave = os.openpty()
        tty.setraw(self.slave)
        self.geraet = os.ttyname(self.slave)
        self.befehle = []

        def lauf():
            with os.fdopen(self.master, "rb", buffering=0) as f:
                while zeile := f.readline():
                    self.befehle.append(zeile)
                    if len(self.befehle) > verschluckt:
                        os.write(self.master, vorspann + b"OK " + zeile.strip() + b"\r\n")
        threading.Thread(target=lauf, daemon=True).start()


def test_helligkeit():
    esp = _Esp()
    with Lampe(esp.geraet) as lampe:
        for prozent in (0, 50, 100):
            lampe.helligkeit(prozent)
    assert esp.befehle == [b"0\n", b"50\n", b"100\n"]


def test_hupcl_aus():
    esp = _Esp()
    attr = termios.tcgetattr(esp.slave)
    attr[2] |= termios.HUPCL
    termios.tcsetattr(esp.slave, termios.TCSANOW, attr)
    Lampe(esp.geraet).close()
    assert not termios.tcgetattr(esp.slave)[2] & termios.HUPCL


def test_neustart(monkeypatch):
    monkeypatch.setattr(Lampe, "WIEDERHOLUNG", 0.1)
    esp = _Esp(verschluckt=2, vorspann=b"rst:0x1\xff\r\nERR\r\n")
    with Lampe(esp.geraet) as lampe:
        lampe.helligkeit(50)
    assert esp.befehle == [b"50\n"] * 3


def test_keine_antwort(monkeypatch):
    import pytest
    monkeypatch.setattr(Lampe, "WARTEZEIT", 0.3)
    esp = _Esp(verschluckt=1000)
    with pytest.raises(SystemExit, match="antwortet nicht"):
        main(["50", "--geraet", esp.geraet])


def test_ungueltige_werte():
    import pytest
    esp = _Esp()
    with Lampe(esp.geraet) as lampe:
        for wert in (-1, 101, 5.5, "50"):
            with pytest.raises(ValueError):
                lampe.helligkeit(wert)
    assert esp.befehle == []


def test_ohne_konfiguration(monkeypatch):
    import types
    import pytest
    monkeypatch.setitem(sys.modules, "configuration", types.ModuleType("configuration"))
    with pytest.raises(SystemExit, match="Kein Gerät"):
        main(["50"])


if __name__ == "__main__":
    main()
