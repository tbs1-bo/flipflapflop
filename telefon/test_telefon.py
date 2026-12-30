import os
import queue
import tempfile
import time
import types
import unittest
import wave
from unittest import mock

import baresip
import telefon
from multitap import MultiTap


def tippen(m, tasten, abstand=0.2, start=0.0):
    for i, t in enumerate(tasten):
        m.taste(t, start + i * abstand)


class MultiTapTest(unittest.TestCase):
    def setUp(self):
        self.m = MultiTap(pause=1.0)

    def test_durchlauf(self):
        for anzahl, zeichen in enumerate("ABC2ÄA", 1):
            self.m.leeren()
            tippen(self.m, "2" * anzahl)
            self.assertEqual(self.m.text, zeichen)

    def test_andere_taste_legt_fest(self):
        tippen(self.m, "4426")
        self.assertEqual(self.m.text, "HAM")

    def test_pause_legt_fest(self):
        tippen(self.m, "22", abstand=1.0)
        self.assertEqual(self.m.text, "AA")

    def test_raute_legt_fest(self):
        tippen(self.m, "2#22")
        self.assertEqual(self.m.text, "AB")

    def test_stern_loescht(self):
        tippen(self.m, "23*2")
        self.assertEqual(self.m.text, "AA")
        tippen(self.m, "****")
        self.assertEqual(self.m.text, "")

    def test_unbekannte_taste(self):
        tippen(self.m, ["2", "A", ""])
        self.assertEqual(self.m.text, "A")


class BaresipTest(unittest.TestCase):
    def test_netstring_zerteilt(self):
        leser = baresip.NetstringLeser()
        empfangen = []
        for b in b"5:hallo,0:,12:a:b,c:d,e:f,,":
            empfangen += leser.lesen(bytes([b]))
        self.assertEqual(empfangen, [b"hallo", b"", b"a:b,c:d,e:f,"])

    def test_fremder_anruf_wird_ignoriert(self):
        f = baresip.Ereignisfilter()
        self.assertEqual(f.uebersetzen({"type": "CALL_ESTABLISHED", "id": "x"}),
                         (baresip.ANRUF, None))
        self.assertIsNone(f.uebersetzen({"type": "CALL_CLOSED", "id": "y"}))
        self.assertEqual(
            f.uebersetzen({"type": "CALL_DTMF_START", "id": "x", "param": "5"}),
            (baresip.TASTE, "5"))
        self.assertEqual(f.uebersetzen({"type": "CALL_CLOSED", "id": "x"}),
                         (baresip.AUFGELEGT, None))


    def test_anmeldung(self):
        with tempfile.TemporaryDirectory() as module:
            b = baresip.Baresip(queue.Queue(), "server", "1", "geheim",
                                hoechstdauer=1, module=module)
        self.addCleanup(b.beenden)
        with open(b._pfad("accounts"), encoding="utf-8") as f:
            self.assertIn(";regint=60", f.read())
        with self.assertLogs(baresip.log, "INFO") as logs:
            for typ in ("OK", "OK", "FAIL", "OK"):
                b._verarbeiten({"type": "REGISTER_" + typ, "param": "x"},
                               baresip.Ereignisfilter())
        self.assertEqual([r.getMessage() for r in logs.records],
                         ["angemeldet", "Anmeldung fehlgeschlagen: x", "angemeldet"])


class SteuerungTest(unittest.TestCase):
    def setUp(self):
        # loop:// ist eine Schleife in pyserial, kein echtes Gerät
        pause = mock.patch.object(telefon, "BILDPAUSE", 0)
        pause.start()
        self.addCleanup(pause.stop)
        self.anzeige = telefon.anzeige_erstellen("loop://", wartezeit=0)
        self.addCleanup(self.anzeige.display.close)
        self.s = telefon.Steuerung(self.anzeige, 1.0)
        self.gesendet()

    def gesendet(self):
        ser = self.anzeige.display.ser
        return ser.read(ser.in_waiting)

    def test_anruf_ablauf(self):
        self.s.ereignis(baresip.ANRUF, None, 0)
        self.gesendet()
        self.s.ereignis(baresip.TASTE, "2", 0)
        bild = self.gesendet()
        self.assertEqual(bild[:4], bytes([0x90, 28, 13, 0x81]))
        self.assertEqual(len(bild), 4 + 28 * 13 // 7)
        self.assertTrue(all(b < 0x80 for b in bild[4:]))

        self.s.ereignis(baresip.AUFGELEGT, None, 1)
        self.assertEqual(self.s.eingabe.text, "A")
        self.assertTrue(any(self.gesendet()[4:]))

        self.s.ereignis(baresip.ANRUF, None, 2)
        self.assertEqual(self.s.eingabe.text, "")

    def test_sendet_nur_bei_aenderung(self):
        self.s.tick(1)
        self.assertEqual(self.gesendet(), b"")

    def bilder(self):
        "Gesendete Bilder: 'an', 'aus' oder 'text'."
        laenge = 4 + 28 * 13 // 7
        daten = self.gesendet()
        self.assertEqual(len(daten) % laenge, 0)
        arten = {b"\x7f" * 52: "an", b"\0" * 52: "aus"}
        return [arten.get(daten[i + 4:i + laenge], "text")
                for i in range(0, len(daten), laenge)]

    def test_auffrischen_nach_einbuchen(self):
        self.s.ereignis(baresip.ANRUF, None, 0)
        self.assertEqual(self.bilder(), ["text"])
        for zeit in (0, 0.2):  # durchschalten
            self.s.ereignis(baresip.TASTE, "2", zeit)
            self.assertEqual(self.bilder(), ["text"])
        self.s.ereignis(baresip.TASTE, "3", 0.4)  # andere Taste
        self.assertEqual(self.bilder(), ["an", "aus", "text", "text"])
        self.s.tick(1.5)  # Pause
        self.assertEqual(self.bilder(), ["an", "aus", "text", "text"])
        self.s.tick(1.6)
        self.assertEqual(self.bilder(), [])
        self.s.ereignis(baresip.TASTE, "4", 2)
        self.assertEqual(self.bilder(), ["text"])
        self.s.ereignis(baresip.TASTE, "#", 2.1)
        self.assertEqual(self.bilder(), ["an", "aus", "text", "text"])
        self.s.ereignis(baresip.TASTE, "*", 2.2)
        self.assertEqual(self.bilder(), ["text"])
        self.s.ereignis(baresip.ANRUF, None, 3)
        self.assertEqual(self.bilder(), ["text"])

    def test_auffrischen_nach_auflegen(self):
        self.s.ereignis(baresip.ANRUF, None, 0)
        self.s.ereignis(baresip.TASTE, "2", 0)
        self.s.ereignis(baresip.AUFGELEGT, None, 0.5)
        self.gesendet()
        self.s.tick(1)
        self.assertEqual(self.bilder(), ["an", "aus", "text", "text"])

    def test_log(self):
        with self.assertLogs(telefon.log, "INFO") as logs:
            self.s.ereignis(baresip.ANRUF, None, 0)
            self.s.ereignis(baresip.TASTE, "2", 0)
            self.s.ereignis(baresip.TASTE, "3", 0.2)
        self.assertEqual([r.getMessage() for r in logs.records],
                         ["Anzeige: ''", "Anzeige: 'A'",
                          "eingebucht: 'A'", "Anzeige: 'AD'"])

    def test_mindestabstand(self):
        with mock.patch.object(telefon, "BILDPAUSE", 0.05):
            self.anzeige.display.show()
            start = time.monotonic()
            self.anzeige.display.auffrischen()
        self.assertGreaterEqual(time.monotonic() - start, 0.09)

    def punkte(self, text, **kw):
        "Leuchtende Punkte als Menge von (x, y)."
        self.anzeige.zeigen(text, **kw)
        return {(i % 28, i // 28)
                for i, an in enumerate(self.anzeige.display.buffer) if an}

    def cursor(self, text, offen=False):
        return (self.punkte(text, cursor=True, offen=offen)
                - self.punkte(text))

    def test_umbruch(self):
        a = self.punkte("A")
        self.assertEqual(self.punkte(" " * 6 + "A"), {(x + 24, y) for x, y in a})
        self.assertEqual(self.punkte(" " * 7 + "A"), {(x, y + 7) for x, y in a})

    def test_dritte_zeile_scrollt(self):
        self.assertEqual(self.punkte("A" * 7 + "B" * 7 + "C"),
                         self.punkte("B" * 7 + "C"))

    def test_cursor(self):
        self.assertEqual(self.cursor(""), {(0, 5), (1, 5), (2, 5)})
        self.assertEqual(self.cursor("A", offen=True), {(0, 5), (1, 5), (2, 5)})
        self.assertEqual(self.cursor("A"), {(4, 5), (5, 5), (6, 5)})
        self.assertEqual(self.cursor("A" * 7), {(0, 12), (1, 12), (2, 12)})
        self.assertEqual(self.cursor("A" * 14, offen=True),
                         {(24, 12), (25, 12), (26, 12)})


class LampeTest(unittest.TestCase):
    def setUp(self):
        self.werte = queue.Queue()
        self.fehler = 0  # Anzahl der Versuche, die scheitern

    def oeffnen(self, geraet):
        if self.fehler:
            self.fehler -= 1
            raise OSError("nicht angeschlossen")
        return mock.Mock(helligkeit=self.werte.put)

    def wert(self):
        return self.werte.get(timeout=2)

    def test_anruf_schaltet(self):
        lampe = mock.Mock()
        s = telefon.Steuerung(mock.Mock(), 1.0, lampe)
        for art, taste in ((baresip.ANRUF, None), (baresip.TASTE, "2"),
                           (baresip.AUFGELEGT, None)):
            s.ereignis(art, taste, 0)
        self.assertEqual(lampe.schalten.mock_calls,
                         [mock.call(True), mock.call(False)])

    def test_schalten(self):
        s = telefon.Lampenschalter("x", self.oeffnen)
        self.assertEqual(self.wert(), 0)
        s.schalten(True)
        self.assertEqual(self.wert(), 100)
        s.beenden()
        self.assertEqual(self.wert(), 0)
        self.assertFalse(s._thread.is_alive())

    def test_neuer_versuch_nach_fehler(self):
        self.fehler = 3
        with mock.patch.object(telefon.Lampenschalter, "ERNEUT", 0.01), \
                self.assertLogs(telefon.log) as logs:
            s = telefon.Lampenschalter("x", self.oeffnen)
            self.assertEqual(self.wert(), 0)
            s.beenden()
        self.assertEqual(len([z for z in logs.output if "WARNING" in z]), 1)

    def test_beenden_ohne_lampe(self):
        self.fehler = 1000
        s = telefon.Lampenschalter("x", self.oeffnen)
        s.beenden()
        self.assertFalse(s._thread.is_alive())


class KonfigurationTest(unittest.TestCase):
    def starten(self, conf, *argumente):
        "Startet main() mit Attrappen, liefert die Attrappe von Baresip."
        def ende(q, *args, **kw):
            q.put((baresip.BEENDET, None))
            return mock.DEFAULT
        with mock.patch.object(telefon, "configuration", conf), \
                mock.patch.object(telefon.sys, "argv", ["telefon.py", *argumente]), \
                mock.patch.object(telefon.signal, "signal"), \
                mock.patch.object(telefon.logging, "basicConfig"), \
                mock.patch.object(telefon.lampenmodul, "konfiguration",
                                  return_value=(None, 115200)), \
                mock.patch.object(telefon, "anzeige_erstellen") as self.anzeige, \
                mock.patch.object(baresip, "Baresip", side_effect=ende) as b:
            telefon.main()
        return b

    def test_werte_aus_configuration(self):
        conf = types.SimpleNamespace(
            flipdotdisplay={"serialdevice": "/dev/x", "serialbaudrate": 9600},
            telefon={"server": "s", "extension": "1", "password": "a%b"})
        b = self.starten(conf)
        self.assertEqual(b.call_args.args[1:], ("s", "1", "a%b"))
        self.anzeige.assert_called_once_with("/dev/x", 9600)

    def test_ohne_abschnitt(self):
        with self.assertRaisesRegex(SystemExit, "configuration.py"):
            self.starten(types.SimpleNamespace())


class TonTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ziel = os.path.join(ordner.name, "ton.wav")

    def lesen(self, pfad):
        with wave.open(pfad, "rb") as w:
            return w.readframes(w.getnframes())

    def test_ansage_dann_stille(self):
        ansage = self.lesen(telefon.ANSAGE)
        baresip.ton_schreiben(self.ziel, 60, telefon.ANSAGE)
        ton = self.lesen(self.ziel)
        self.assertEqual(len(ton), 2 * baresip.RATE * 60)
        self.assertTrue(any(ansage))
        self.assertEqual(ton[:len(ansage)], ansage)
        self.assertFalse(any(ton[len(ansage):]))

    def test_falsches_format(self):
        with wave.open(self.ziel, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(44100)
        with self.assertRaises(ValueError):
            baresip.ton_schreiben(self.ziel + "2", 1, self.ziel)


if __name__ == "__main__":
    unittest.main()
