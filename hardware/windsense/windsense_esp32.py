import time
from machine import ADC, Pin

PINA = 34
PINB = 35
OFFSET = 142000 # in uV
SAMPLES = 10
SENDFREQ = 10 # samples per second
V_MAX = 0.7 # in V

adc_a = ADC(Pin(PINA))
adc_b = ADC(Pin(PINB))

adc_a.atten(ADC.ATTN_11DB)
adc_b.atten(ADC.ATTN_11DB)

step_ms = 1000 // SENDFREQ // SAMPLES
next_t = time.ticks_ms()

while True:
    sum_a = 0
    sum_b = 0
    for _ in range(SAMPLES):
        sum_a += adc_a.read_uv()-OFFSET
        sum_b += adc_b.read_uv()-OFFSET
        next_t = time.ticks_add(next_t, step_ms)
        time.sleep_ms(max(0, time.ticks_diff(next_t, time.ticks_ms())))
    v_a = sum_a / SAMPLES / 1000000
    v_b = sum_b / SAMPLES / 1000000
    force = (v_a - v_b) / V_MAX
    force = max(-1.0, min(1.0, force))
    print(force)