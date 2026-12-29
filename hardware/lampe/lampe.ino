/*
 * Lampe per PWM dimmen. Gegenstück auf dem Raspberry Pi: lampe.py
 *
 * Board: NodeMCU-ESP32, ESP32-Core ab 3.0
 * Protokoll (115200 Baud, 8N1, Textzeilen):
 *   Helligkeit in Prozent, z. B. "50\n"  ->  "OK 50\n"
 *   ungültige Eingabe                    ->  "ERR\n", Helligkeit bleibt
 */

const uint8_t LAMPE_PIN = 25;  // HIGH = an
const uint32_t PWM_FREQ = 1000;  // Hz
const uint8_t PWM_BITS = 8;
const uint32_t PWM_MAX = (1 << PWM_BITS) - 1;

const size_t MAX_ZEICHEN = 3;  // "100"
char zeile[MAX_ZEICHEN + 1];
size_t laenge = 0;
bool gueltig = true;

void zeileAuswerten() {
  if (laenge == 0 && gueltig) return;  // Leerzeile

  zeile[laenge] = '\0';
  int prozent = atoi(zeile);
  if (gueltig && prozent <= 100) {
    ledcWrite(LAMPE_PIN, prozent * PWM_MAX / 100);
    Serial.printf("OK %d\n", prozent);
  } else {
    Serial.println("ERR");
  }
  laenge = 0;
  gueltig = true;
}

void setup() {
  ledcAttach(LAMPE_PIN, PWM_FREQ, PWM_BITS);
  ledcWrite(LAMPE_PIN, 0);
  Serial.begin(115200);
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      zeileAuswerten();
    } else if (c == '\r') {
      // Zeilenende "\r\n" des seriellen Monitors
    } else if (c >= '0' && c <= '9' && laenge < MAX_ZEICHEN) {
      zeile[laenge++] = c;
    } else {
      gueltig = false;
    }
  }
}
