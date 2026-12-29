Lampe
=====

Eine Lampe lässt sich vom Raspberry Pi aus dimmen. Sie hängt über eine
Transistorschaltung an einem ESP32, der per USB mit dem Pi verbunden ist und
das PWM-Signal erzeugt.

Anschluss
---------

- GPIO 25 des ESP32 über einen Vorwiderstand an Basis bzw. Gate des
  Transistors. HIGH schaltet die Lampe an.
- 10 kΩ von Basis bzw. Gate nach GND, damit die Lampe beim Booten aus bleibt.
- GND des ESP32 und des Lampennetzteils verbinden.
- Ein MOSFET muss bei 3,3 V voll durchschalten (Logic-Level).

Die Schaltung ist nur für Kleinspannung gedacht, nicht für 230 V.

Einrichtung
-----------

1. :download:`lampe.ino <../hardware/lampe/lampe.ino>` mit der Arduino-IDE
   auf den ESP32 laden (Board „NodeMCU-32S“, ESP32-Core ab 3.0).
2. Auf dem Pi den Gerätepfad ermitteln::

     $ ls /dev/serial/by-id/

3. Den vollständigen Pfad in ``configuration.py`` eintragen::

     lampe = {
         "serialdevice": "/dev/serial/by-id/...",
         "serialbaudrate": 115200
     }

Bedienung
---------

Helligkeit in Prozent auf der Kommandozeile setzen::

  $ poetry run python lampe.py 50

Oder in Python:

.. code-block:: python

   from lampe import Lampe

   with Lampe("/dev/serial/by-id/...") as lampe:
       lampe.helligkeit(50)

Die Lampe behält ihre Helligkeit nach dem Ende des Programms.

Protokoll
---------

Textzeilen mit 115200 Baud, 8N1. Der Pi sendet die Helligkeit von 0 bis 100,
z. B. ``50``. Der ESP32 antwortet mit ``OK 50`` oder bei ungültiger Eingabe
mit ``ERR``. Das funktioniert auch im seriellen Monitor der Arduino-IDE.
