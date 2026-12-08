"""Synthesize a calm, royalty-free electronic ambient bed.
usage: python bgm.py OUT.wav SECONDS
Chords Cmaj7 - Am7 - Fmaj7 - G6 at 92 BPM: warm detuned pad, soft plucked
arpeggio, sub bass and a light shaker. Everything is generated here (no samples).
"""
import sys, numpy as np, wave

out, secs = sys.argv[1], float(sys.argv[2])
SR = 44100
N = int(SR * secs)
bpm = 92; beat = 60 / bpm; bar = 4 * beat
t = np.arange(N) / SR
rng = np.random.default_rng(7)

def hz(m): return 440 * 2 ** ((m - 69) / 12)
CH = [[48, 55, 59, 64, 67], [45, 52, 55, 60, 64], [41, 48, 52, 57, 60], [43, 50, 55, 59, 64]]

def lowpass(x, a):  # one-pole
    y = np.empty_like(x); acc = 0.0
    for i in range(0, len(x), 4096):
        seg = x[i:i + 4096]
        from scipy.signal import lfilter  # noqa
        y[i:i + 4096], zi = lfilter([1 - a], [1, -a], seg, zi=[acc * a]) if False else (None, None)
    return y

try:
    from scipy.signal import lfilter
    def lp(x, a): return lfilter([1 - a], [1, -a], x)
except ImportError:
    def lp(x, a):
        k = int(1 / (1 - a)); return np.convolve(x, np.ones(k) / k, mode="same")

L = np.zeros(N); R = np.zeros(N)
nbars = int(np.ceil(secs / bar)) + 1

# pad: detuned saw-ish (few harmonics), slow attack/release per bar, crossfaded
for b in range(nbars):
    s0 = int(b * bar * SR); s1 = min(N, int((b + 1.15) * bar * SR))
    if s0 >= N: break
    n = s1 - s0; tt = np.arange(n) / SR
    env = np.minimum(1, tt / 1.2) * np.minimum(1, (n / SR - tt) / 1.0).clip(0)
    chord = CH[b % 4]
    for m in chord[1:]:
        for det, side in ((-0.06, 0), (0.06, 1)):
            f = hz(m + det)
            w = sum(np.sin(2 * np.pi * f * k * tt + rng.random() * 6) / k ** 1.6 for k in range(1, 5))
            (L if side == 0 else R)[s0:s1] += 0.028 * env * w
    # sub bass
    fb = hz(chord[0] - 12)
    benv = np.minimum(1, tt / 0.05) * np.exp(-tt / (bar * 0.9))
    L[s0:s1] += 0.10 * benv * np.sin(2 * np.pi * fb * tt)
    R[s0:s1] += 0.10 * benv * np.sin(2 * np.pi * fb * tt)

# arpeggio: eighth notes, plucked, ping-pong
step = beat / 2
for k in range(int(secs / step)):
    s0 = int(k * step * SR); b = int(k * step / bar)
    chord = CH[b % 4]; pat = [1, 2, 3, 4, 3, 2, 4, 3]
    m = chord[pat[k % 8]] + 12
    n = min(N - s0, int(SR * 0.9)); tt = np.arange(n) / SR
    tone = (np.sin(2 * np.pi * hz(m) * tt) + 0.3 * np.sin(4 * np.pi * hz(m) * tt)) * np.exp(-tt / 0.22) * np.minimum(1, tt / 0.004)
    g = 0.035 * (0.75 + 0.25 * np.sin(k / 5))
    pan = 0.5 + 0.35 * np.sin(k * 0.7)
    L[s0:s0 + n] += g * (1 - pan) * tone; R[s0:s0 + n] += g * pan * tone

# soft shaker on off-beats + gentle kick on 1 and 3 (enters after the intro bars)
noise = rng.standard_normal(int(SR * 0.08))
hp = noise - lp(noise, 0.7)
for k in range(int(secs / step)):
    if k < 16: continue
    s0 = int((k * step) * SR); n = min(N - s0, len(hp)); tt = np.arange(n) / SR
    g = 0.018 if k % 2 else 0.008
    sh = g * hp[:n] * np.exp(-tt / 0.03)
    L[s0:s0 + n] += sh; R[s0:s0 + n] += sh
for k in range(int(secs / beat)):
    if k < 8 or k % 2: continue
    s0 = int(k * beat * SR); n = min(N - s0, int(SR * 0.3)); tt = np.arange(n) / SR
    f = 50 + 70 * np.exp(-tt / 0.03)
    kick = 0.12 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt / 0.12)
    L[s0:s0 + n] += kick; R[s0:s0 + n] += kick

# simple stereo echo for space
d = int(SR * beat * 0.75)
L[d:] += 0.25 * R[:-d]; R[d:] += 0.25 * L[:-d]

# master: fade in/out, normalize
fade = np.minimum(1, t / 3) * np.minimum(1, (secs - t) / 4).clip(0)
st = np.stack([L, R], 1) * fade[:, None]
st = st / np.abs(st).max() * 0.85
pcm = (st * 32767).astype(np.int16)
with wave.open(out, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
print("bgm", out, secs)
