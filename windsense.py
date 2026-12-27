"""
Windsensor-Steuerung für den Wassersimulator:
Zwei Motoren mit Propeller werden als Generatoren verwendet.
Ein ESP32 misst die indizierte Spannung, bildet die Differenz und mappt sie zu einem Wert zwischen -1 und +1.
Dieser wird kontinuierlich über USB gesendet.
"""

import displayprovider
import watersim
import serial
import threading

# Abgestimmt auf schnelle Reaktion und wenig Rechenzeit (Raspberry Pi).
# Erklärung der Parameter siehe watersim.WaterSim.
PARAMS = {
    'WIND_ACCEL': 200,
    'GRAVITY': 80,
    'PRESSURE_ITERS': 15,
    'PUSH_ITERS': 1,
    'PARTICLE_RADIUS': 0.4,
    'fps': 20,
}

class WindSense(watersim.ForceSource):
    """ Ein ESP32 liefert Windwerte über USB. """
    def __init__(self, serial_windsense_device, baud=115200):
        self.value = 0
        self.ser = serial.Serial(serial_windsense_device, baud, timeout=1)
        threading.Thread(target=self.read_value, daemon=True).start()

    def read_value(self):
        while True:
            line = self.ser.readline()
            try:
                self.value = max(-1.0, min(1.0, float(line.decode())))
            except ValueError:
                # leere Zeile (Timeout) oder unvollständige Übertragung
                continue

    def get_force(self, t):
        return self.value

def main():
    fdd = displayprovider.get_display()
    sim = watersim.WaterSim(fdd, WindSense("/dev/ttyUSB0"), display_factory=displayprovider.get_display)
    sim.force_sources['windsense'] = sim.force_source
    for name, value in PARAMS.items():
        sim.set_param(name, value)
    watersim.serve_controls(sim)
    sim.run()

if __name__ == "__main__":
    main()
