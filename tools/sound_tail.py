"""The hiss of a render over time: rms, the energy above 9 kHz and below 300 Hz,
every 0.25 s, in dBFS.  For `app/tools/sound-check.mjs ... repeat` (three keys
struck together, eight times, five a second: the owner's "123, 123, 123"):
whether the hiss after the last chord is more than after one chord.

    python tools/sound_tail.py <render.wav>
"""
import sys

import numpy as np
from scipy.io import wavfile

rate, x = wavfile.read(sys.argv[1])
x = x.astype(float).mean(axis=1) if x.ndim == 2 else x.astype(float)
for t in np.arange(0, len(x) / rate - 0.25, 0.25):
    seg = x[int(t * rate):int((t + 0.25) * rate)]
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
    f = np.fft.rfftfreq(len(seg), 1 / rate)
    high = 10 * np.log10(spec[(f > 9000) & (f < 16000)].sum() / len(seg) + 1e-20)
    low = 10 * np.log10(spec[(f > 20) & (f < 300)].sum() / len(seg) + 1e-20)
    print(f"{t:5.2f}  rms {20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-12):6.1f}  >9k {high:6.1f}  <300 {low:6.1f}")
