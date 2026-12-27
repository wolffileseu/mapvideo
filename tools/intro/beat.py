"""Wolffiles-Intro-Sound (9 s, 120 BPM), komplett synthetisch.
0–3 s Spannung (Drone, Herzschlag, Riser), 3.0 s Aufprall, 3–7.75 s harter Beat mit Braams, Ausklang."""
import numpy as np
import wave

SR = 48000
DUR = 9.0
N = int(SR * DUR)
L = np.zeros(N); R = np.zeros(N)
rng = np.random.default_rng(7)
BEAT = 0.5          # 120 BPM
T0 = 3.0            # Aufprall (Lichtblitz im Bild)


def t_(d):
    return np.arange(int(SR * d)) / SR


def add(sig, at, gain=1.0, pan=0.0):
    i = int(at * SR)
    if i >= N:
        return
    sig = sig[: N - i] * gain
    L[i:i + len(sig)] += sig * np.sqrt(0.5 * (1 - pan))
    R[i:i + len(sig)] += sig * np.sqrt(0.5 * (1 + pan))


def env(d, a=0.002, decay=0.3):
    t = t_(d)
    e = np.minimum(1, t / max(a, 1e-4)) * np.exp(-t / decay)
    return e


def kick(d=0.45, f0=150, f1=42, punch=1.0):
    t = t_(d)
    f = f1 + (f0 - f1) * np.exp(-t * 28)
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) * env(d, 0.001, 0.22)
    click = rng.standard_normal(len(t)) * np.exp(-t * 400) * 0.25 * punch
    return np.tanh((s + click) * 2.2) * 0.9


def snare(d=0.35):
    t = t_(d)
    body = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30) * 0.5
    noise = rng.standard_normal(len(t))
    noise = np.convolve(noise, np.ones(3) / 3, "same") * np.exp(-t * 14)
    clap = sum(rng.standard_normal(len(t)) * np.exp(-np.maximum(0, t - o) * 60) * (t >= o) for o in (0, 0.011, 0.022)) * 0.3
    return np.tanh((body + noise * 0.7 + clap) * 1.6) * 0.7


def hat(d=0.06, open_=False):
    t = t_(0.25 if open_ else d)
    n = rng.standard_normal(len(t))
    n = n - np.convolve(n, np.ones(8) / 8, "same")      # Hochpass grob
    return n * np.exp(-t * (12 if open_ else 70)) * 0.25


def saw(f, t):
    return 2 * ((f * t) % 1) - 1


def braam(d=1.2, root=36.7, gain=1.0):
    """Tiefer, verzerrter Blechbläser-Stoß (Trailer-„Braam“)."""
    t = t_(d)
    s = np.zeros(len(t))
    for mult, g in ((1, 1), (1.5, 0.6), (2, 0.5), (2.997, 0.25), (4.01, 0.15)):
        for det in (-0.4, 0.0, 0.45):
            s += saw(root * mult + det, t) * g
    # Filter öffnet und schließt (einfacher Tiefpass mit wandernder Glättung)
    cut = np.clip(np.exp(-t * 2.2) * 0.9 + 0.08, 0.05, 1)
    y = np.zeros_like(s); acc = 0.0
    for i in range(len(s)):
        acc += cut[i] * 0.35 * (s[i] - acc); y[i] = acc
    e = np.minimum(1, t / 0.03) * np.exp(-t / (d * 0.45))
    return np.tanh(y * 1.8 * e) * 0.6 * gain


def sub(d, f=36.7):
    t = t_(d)
    return np.sin(2 * np.pi * f * t) * np.minimum(1, t / 0.01) * np.exp(-t / (d * 0.6)) * 0.7


def impact():
    d = 3.0
    t = t_(d)
    boom = np.sin(2 * np.pi * np.cumsum(30 + 80 * np.exp(-t * 6)) / SR) * np.exp(-t * 1.1)
    crack = rng.standard_normal(len(t)) * np.exp(-t * 18) * 0.6
    metal = sum(np.sin(2 * np.pi * f * t) * np.exp(-t * dcy) for f, dcy in ((523, 3), (1187, 4), (1789, 5), (2711, 6))) * 0.08
    return np.tanh((boom * 1.4 + crack + metal) * 1.5) * 0.95


def riser(d=2.9):
    t = t_(d)
    n = rng.standard_normal(len(t))
    # Rauschen, das heller und lauter wird
    y = np.zeros_like(n); acc = 0.0
    a = 0.004 + 0.22 * (t / d) ** 3
    for i in range(len(n)):
        acc += a[i] * (n[i] - acc); y[i] = acc
    tone = np.sin(2 * np.pi * np.cumsum(110 + 660 * (t / d) ** 2) / SR) * 0.15
    return (y * 0.5 + tone) * (t / d) ** 2.2


def drone(d=3.4):
    t = t_(d)
    s = (np.sin(2 * np.pi * 55 * t) + 0.5 * np.sin(2 * np.pi * 82.4 * t + 0.3 * np.sin(2 * np.pi * 0.3 * t))
         + 0.25 * saw(110.3, t) * 0.3)
    return s * np.minimum(1, t / 1.2) * np.minimum(1, (d - t) / 0.4) * 0.22


def reverse_swell(d=0.9):
    t = t_(d)
    n = rng.standard_normal(len(t)) * np.exp(-(d - t) * 0.0)
    return n * (t / d) ** 3 * 0.35


# ------------------------------------------------------------ Arrangement
add(drone(), 0.0, 1.0)
for k in range(6):                                # Herzschlag 0–3 s
    add(kick(0.4, 90, 38, 0.2), 0.05 + k * BEAT, 0.45 + 0.08 * k)
    add(kick(0.3, 80, 36, 0.1), 0.05 + k * BEAT + 0.16, 0.25 + 0.05 * k)
add(riser(), 0.1, 0.55)
add(reverse_swell(), T0 - 0.9, 1.0, -0.2); add(reverse_swell(), T0 - 0.9, 1.0, 0.2)
add(impact(), T0, 1.0)
add(sub(2.2, 30.9), T0, 1.0)

# Harter Teil: 3.5–7.75 s
start, end = T0 + BEAT, 7.75
b = start
i = 0
while b < end - 1e-6:
    beat_in_bar = i % 4
    if beat_in_bar in (0, 2) or (i % 8 == 7):
        add(kick(), b, 1.0)
        add(sub(0.45), b, 0.8)
    if beat_in_bar in (1, 3):
        add(snare(), b, 0.9)
    for h in range(4):                            # 16tel-Hats, leicht variiert
        add(hat(), b + h * BEAT / 4, 0.3 if h % 2 else 0.5, pan=0.3 if h % 2 else -0.3)
    if i % 8 == 6:                                # Trap-Wirbel
        for r in range(6):
            add(hat(0.03), b + BEAT / 2 + r * BEAT / 12, 0.6)
    b += BEAT; i += 1

# Braams genau auf die Texteinblendungen
for at, root, g in ((3.5, 36.7, 1.0), (5.0, 32.7, 1.0), (6.5, 41.2, 0.9)):
    add(braam(1.3, root, g), at, 0.9, -0.15); add(braam(1.3, root * 1.002, g), at, 0.9, 0.15)
for at in (6.75, 7.0, 7.25):                      # Dienste: kurze Treffer
    add(kick(0.25, 200, 60, 1.0), at, 0.5)
# Schluss-Treffer und Ausklang
add(impact(), 7.75, 0.85)
add(braam(1.6, 36.7, 1.1), 7.75, 0.9)
add(sub(1.5, 36.7), 7.75, 0.9)

# ------------------------------------------------------------ Hall + Mastering
ir_t = np.arange(int(SR * 1.8)) / SR
ir = rng.standard_normal(len(ir_t)) * np.exp(-ir_t * 3.2)
ir[0] = 0
def reverb(x):
    from numpy.fft import rfft, irfft
    n = len(x) + len(ir)
    y = irfft(rfft(x, n) * rfft(ir, n), n)[: len(x)]
    return y / np.max(np.abs(y)) * np.max(np.abs(x))
L2 = L + 0.15 * reverb(L); R2 = R + 0.15 * reverb(R)
mix = np.stack([L2, R2], 1)
mix /= np.max(np.abs(mix)) + 1e-9
mix = np.tanh(mix * 1.4) / np.tanh(1.4)           # sanfte Sättigung
fade = np.ones(N); fl = int(0.5 * SR); fade[-fl:] = np.linspace(1, 0, fl) ** 1.5
mix *= fade[:, None]
pcm = (mix * 0.95 * 32767).astype("<i2")
with wave.open("beat.wav", "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
print("ok")
