# Demos per DECT-Telefon steuern (Eventphone), Stufe 1

## Context

Die Demos sind bisher nur per Tastatur/Joystick bedienbar. Künftig ruft man das Display von einem DECT-Telefon im Eventphone-Netz an, schaltet Demos durch und pustet Wind in die Wassersimulation.

**Vorgaben:** nur Wind und Durchschalten; **keine bestehende Datei wird geändert**, nur neue kommen hinzu. Spiele, Text, Direktwahl und Sprachansagen entfallen vorerst, der Anrufer hört Stille.

## Architektur

```
DECT-Telefon → Eventphone → SIP/RTP → baresip → ctrl_tcp (127.0.0.1) → phone_control.py → Display
```

Das Display meldet sich als SIP-Nebenstelle an, DECT-Hardware ist nicht nötig. **baresip** läuft als Subprozess (Debian: `baresip-core`), keine neue Python-Abhängigkeit. Im Quelltext von 1.1.0 (Debian trixie) geprüft:

- `ctrl_tcp`: JSON in Netstrings (`<len>:<json>,`); Standard `0.0.0.0` → auf `127.0.0.1` festlegen.
- `CALL_DTMF_START`: Taste in `param`.
- `VU_RX_REPORT`: Pegel des Anrufers alle 500 ms in `param` (Modul `vumeter`).
- Am Ende der WAV-Quelle legt baresip auf → 10 min Stille als Quelle, zugleich maximale Gesprächsdauer.

## Bedienung

| Taste | Wirkung |
|---|---|
| `#` / `*` | nächste / vorige Demo |
| Pusten ins Telefonmikrofon | **Windstärke** in der Wassersimulation: je lauter, desto stärker; kein Pusten = kein Wind |
| `4` / `6` | nur Windrichtung links / rechts, bleibt bis zum nächsten Tastendruck, Start: rechts |

Anruf wird automatisch angenommen, ein Anrufer gleichzeitig. Nach dem Auflegen läuft die Demo weiter, der Wind fällt auf 0.

## Neue Dateien

**`phone.py`**, Telefonie
- `Baresip`: erzeugt `config`, `accounts` (`answermode=auto`) und Stille-WAV in einem temporären Verzeichnis (0600), startet baresip, liest `ctrl_tcp` in einem Thread und legt Ereignisse in eine `queue.Queue`.
- Module: `account`, `menu`, `ctrl_tcp`, `g711`, `aufile`, `aubridge` (Player ohne Soundkarte), `vumeter`.
- Beendet sich baresip, beendet sich auch das Programm.
- Zugangsdaten aus `~/.config/flipflapflop/phone.ini` (`server`, `extension`, `password`, `transport`, Windschwellen). Liegt außerhalb des Repos, daher keine Änderung an `configuration_sample.py` oder `.gitignore`.

**`phone_control.py`**, Hauptprogramm
- `PhoneForce(watersim.ForceSource)`: Pegel → 0..1 mit Schwelle und Glättung, Vorzeichen aus `4`/`6`; ohne neue Pegel → 0.
- `PhoneDemoSwitcher(demo_switcher.DemoSwitcher)`: überschreibt nur `handle_input()`. Leert die Queue, gibt ±1 zurück; Tastatur/Joystick über `super()` weiter nutzbar. Setzt `self.fps` auf `min(30, demo.fps)`, damit die Wassersimulation (10 fps) in Echtzeit läuft.
- Demos: `WaterSim(fdd, PhoneForce())` als Start, dann Plasma, Rotating Plasma, Swirl, PingPong, Random Dots, Game of Life, Binary Clock, Lines, Moiré.
- Docstring mit Einrichtung, Beispiel-`phone.ini` und Bedienung (ersetzt vorerst die Sphinx-Doku).

**`deployment/flipflapflop-phone.service`**
- `SDL_VIDEODRIVER=dummy`, `Conflicts=flipflapflop.service` (serielle Schnittstelle nur einmal nutzbar). Installation von Hand: `apt install baresip-core`, Service kopieren.

## Voraussetzungen

- **SIP**-Nebenstelle in GURU3 (nicht DECT). Reservierungsfrist für 40C3 endete laut Blog am 22.12.
- Netzzugang für den Pi per Ethernet, da sein WLAN Access Point ist.
- Zum Testen vorab: EPVPN-Nebenstelle, `hg.eventphone.de`, UDP 5060. Eventnetz ab 26.12. gegen 11 Uhr geplant; der IPv4-Registrar dort war nicht dokumentiert.

## Risiken

- **DTMF-Verfahren** bei Eventphone nicht dokumentiert. Erwartet: RTP-Event (RFC 4733); Inband-Töne erkennt 1.1.0 nicht. Als Erstes mit echtem Anruf prüfen.
- **Rauschunterdrückung** im Telefon kann Pusten dämpfen → Schwellen einstellbar, Pegel im Log.

## Verifikation

- **pytest** in beiden neuen Dateien: Netstring inkl. zerteilter Pakete, Tasten → Demowechsel, `PhoneForce`; mit `DisplayBase` und Fake-Socket.
- **Lokaler Anruf:** `phone_control.py` mit Simulator starten, zweite baresip-Instanz auf dem Mac ruft per `127.0.0.1` an, sendet DTMF und eine Rausch-WAV als „Pusten“. Lokal 4.14.0, auf dem Pi 1.1.0 → dort wiederholen.
- **Ende-zu-Ende:** Anruf vom DECT-Telefon über Eventphone: durchschalten, pusten, auflegen, erneut anrufen.
- `git status`: ausschließlich neue Dateien.
