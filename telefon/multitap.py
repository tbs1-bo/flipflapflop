"""Texteingabe über Telefontasten wie bei alten Handys (Multi-Tap)."""

ZEICHEN = {
    "0": " 0",
    "1": ".,!?-:/1",
    "2": "ABC2Ä",
    "3": "DEF3",
    "4": "GHI4",
    "5": "JKL5",
    "6": "MNO6Ö",
    "7": "PQRS7ß",
    "8": "TUV8Ü",
    "9": "WXYZ9",
}


class MultiTap:
    """Reine Eingabelogik. Zeiten (Sekunden) werden von außen übergeben."""

    def __init__(self, pause=1.0):
        self.pause = pause
        self.leeren()

    def leeren(self):
        self.text = ""
        self._festlegen()

    def _festlegen(self):
        self._taste = None  # Taste des noch offenen Zeichens
        self._zeit = 0.0

    @property
    def offen(self):
        "True, solange das letzte Zeichen noch weitergeschaltet werden kann."
        return self._taste is not None

    def tick(self, zeit):
        "Legt das offene Zeichen fest, wenn die Pause abgelaufen ist."
        if self.offen and zeit - self._zeit >= self.pause:
            self._festlegen()

    def taste(self, taste, zeit):
        self.tick(zeit)
        if taste == "#":
            self._festlegen()
        elif taste == "*":
            self.text = self.text[:-1]
            self._festlegen()
        elif taste in ZEICHEN:
            auswahl = ZEICHEN[taste]
            if taste == self._taste:
                index = (auswahl.index(self.text[-1]) + 1) % len(auswahl)
                self.text = self.text[:-1] + auswahl[index]
            else:
                self.text += auswahl[0]
            self._taste = taste
            self._zeit = zeit
