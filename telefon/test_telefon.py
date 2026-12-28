import os
import tempfile
import unittest
import wave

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


class SteuerungTest(unittest.TestCase):
    def setUp(self):
        # loop:// ist eine Schleife in pyserial, kein echtes Gerät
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


class KonfigurationTest(unittest.TestCase):
    def test_eigene_datei_hat_vorrang(self):
        with tempfile.TemporaryDirectory() as ordner:
            boled, eigene = (os.path.join(ordner, n) for n in ("b.ini", "e.ini"))
            with open(boled, "w", encoding="utf-8") as f:
                f.write("[telefon]\nnebenstelle = 1\npasswort = a%b\npause = 1\n")
            with open(eigene, "w", encoding="utf-8") as f:
                f.write("[telefon]\npause = 2\n")
            conf = telefon.konfiguration_lesen([boled, eigene, ordner + "/fehlt"])
        self.assertEqual((conf["nebenstelle"], conf["passwort"], conf["pause"]),
                         ("1", "a%b", "2"))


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
