# Kleine Flipdot-Anzeige per Telefon beschriften

Nimmt SIP-Anrufe an (z. B. von einem DECT-Telefon im Eventphone-Netz) und zeigt getippten Text sofort auf der kleinen Anzeige (28×13): zwei Zeilen mit je 7 Zeichen. Bei längerem Text bleiben die letzten zwei Zeilen sichtbar.

Übernommen aus [BoLED](https://github.com/tbs1-bo/BoLED).

| Taste | Wirkung |
|---|---|
| `2`–`9` | Buchstaben durch mehrfaches Drücken: `2` = A, `22` = B, `222` = C |
| `1` | Satzzeichen `. , ! ? - : /` |
| `0` | Leerzeichen |
| `*` | letztes Zeichen löschen |
| `#` | Buchstaben sofort festlegen, sonst nach 1 s Pause |

Zu Beginn erklärt eine Ansage (`ansage.wav`) die Bedienung. Tippen geht schon währenddessen. Nach dem Auflegen bleibt der Text stehen, ein neuer Anruf beginnt mit leerer Anzeige. Ein Anruf dauert höchstens 10 Minuten.

## Einrichtung

    sudo apt install baresip-core python3-serial
    make -C .. configuration.py

Server, Nebenstelle und Passwort werden aus `~/.config/boled/telefon.ini` gelesen, der Konfiguration der BoLED. Auf einem anderen Rechner diese Datei dorthin kopieren (`chmod 600`).

Die Nebenstelle darf nur einmal angemeldet sein: **BoLED und diese Anzeige nicht gleichzeitig betreiben.**

Abweichende Werte (Gerät, Baudrate, Pause) stehen optional in `~/.config/flipflapflop/telefon.ini`, Vorlage: `telefon.beispiel.ini`. Standard sind 115200 Baud (Firmware `fffarduino_nano_v2`), die ältere `fffarduino_nano` braucht `baud = 9600`.

## Starten

    python3 telefon.py                        # Anruf → Anzeige
    python3 telefon.py --tastatur             # Tastatur → Anzeige
    python3 telefon.py --konsole              # Anruf → Terminal
    python3 telefon.py --konsole --tastatur   # ohne Telefon und Anzeige
    python3 -m unittest                       # Tests

Mit `--tastatur`: `0`–`9`, `*`, `#`, `a` = neuer Anruf, `e` = auflegen, `q` = Ende.

## Dauerbetrieb auf dem Raspberry Pi

Der Pi braucht Zugang zum SIP-Server, z. B. per Ethernet, wenn sein WLAN als Access Point läuft. Der Dienst beendet beim Start `flipflapflop` und `boled-telefon`, da serielle Schnittstelle und Nebenstelle nur einmal nutzbar sind. Pfade und Benutzer in der Unit anpassen:

    sudo cp flipflapflop-telefon.service /etc/systemd/system/
    sudo systemctl disable --now flipflapflop
    sudo systemctl enable --now flipflapflop-telefon
