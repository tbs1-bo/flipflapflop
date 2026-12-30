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

Steht ein Buchstabe fest, blitzt die Anzeige kurz gelb auf: Dabei werden alle Punkte neu geschaltet, damit keine hängen bleiben.

Zu Beginn erklärt eine Ansage (`ansage.wav`) die Bedienung. Tippen geht schon währenddessen. Nach dem Auflegen bleibt der Text stehen, ein neuer Anruf beginnt mit leerer Anzeige. Ein Anruf dauert höchstens 10 Minuten.

## Ansage

Text von `ansage.wav`, erzeugt mit [Piper](https://github.com/OHF-Voice/piper1-gpl), Stimme „Thorsten“ (CC0):

> Willkommen bei der Flip-Dot-Anzeige! Schreibe mit den Telefontasten einen Text, er erscheint sofort. Drücke die Tasten zwei bis neun mehrfach, um den Buchstaben zu wählen: Einmal die Zwei ist A, zweimal ist B, dreimal ist C. Null ist ein Leerzeichen, Eins ein Satzzeichen. Stern löscht das letzte Zeichen. Für zwei Buchstaben auf derselben Taste warte kurz, oder drücke Raute. Zum Schluss einfach auflegen, der Text bleibt stehen. Viel Spaß!

Ersetzen durch eine eigene Aufnahme (mono, 16 Bit, 8000 Hz):

    sox aufnahme.wav -r 8000 -c 1 -b 16 ansage.wav

## Einrichtung

    sudo apt install baresip-core python3-serial
    make -C .. configuration.py

**Nicht mit baresip 1.1.0 (Debian trixie) verwenden:** Diese Version verwirft wiederholte gleiche Tasten, `333` ergibt D statt F. Version anzeigen: `baresip -h 2>&1 | head -1`. Abhilfe ist ein selbst gebautes baresip, erprobt mit 4.14.0:

    sudo apt remove baresip-core
    sudo apt install git cmake build-essential pkg-config libssl-dev zlib1g-dev
    mkdir -p ~/src && cd ~/src
    git clone --depth 1 -b v4.14.0 https://github.com/baresip/re
    git clone --depth 1 -b v4.14.0 https://github.com/baresip/baresip
    cmake -S re -B re/build -DCMAKE_BUILD_TYPE=Release
    cmake --build re/build -j2
    sudo cmake --install re/build
    sudo ldconfig
    cmake -S baresip -B baresip/build -DCMAKE_BUILD_TYPE=Release
    cmake --build baresip/build -j2
    sudo cmake --install baresip/build
    sudo ldconfig

Das Paket `baresip-core` darf nicht installiert bleiben, sonst werden dessen Module geladen.

Die Konfiguration liegt in `configuration.py` im Hauptverzeichnis (nicht im Repo, Vorlage: `configuration_sample.py`). Bei `telefon` die Nebenstelle (`extension`) und das Passwort (`password`) eintragen, bei `flipdotdisplay` die serielle Schnittstelle der Anzeige. Wegen des Passworts:

    chmod 600 ../configuration.py

Optional leuchtet während eines Anrufs eine [Lampe am ESP32](../docgen/lampe.rst): bei `lampe` als `serialdevice` ihren Pfad aus `/dev/serial/by-id/` eintragen. Dann auch für die Anzeige (`flipdotdisplay`) den dortigen Pfad verwenden, da sich die Nummern von `/dev/ttyUSB*` ändern können.

Eine Nebenstelle darf nur einmal angemeldet sein: **Bei gemeinsamer Nebenstelle die BoLED und diese Anzeige nicht gleichzeitig betreiben.**

Standard sind 115200 Baud (Firmware `fffarduino_nano_v2`), die ältere `fffarduino_nano` braucht bei `flipdotdisplay` `"serialbaudrate": 9600`.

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
