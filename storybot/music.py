"""Original background music, composed fresh for every video by code.

Nothing is downloaded, so there is zero copyright / Content ID risk. The mood of the story picks
the key, chords, tempo and instruments, with random variation so no two tracks are the same.
"""
import random
import wave

import numpy as np

SR = 32000
NOTE = {n: i for i, n in enumerate(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])}

MOODS = {
    #           scale  progressions (scale degrees, 0-based)          bpm      arpeggio
    "sad":       ("minor", [[0, 5, 2, 6], [0, 3, 5, 4], [5, 3, 0, 4]], (60, 72), 0.5),
    "suspense":  ("minor", [[0, 0, 5, 4], [0, 1, 0, 6], [0, 5, 0, 4]], (70, 84), 0.7),
    "mysterious": ("minor", [[0, 5, 3, 4], [0, 6, 5, 4], [0, 2, 5, 6]], (64, 78), 0.6),
    "tense":     ("minor", [[0, 1, 0, 1], [0, 6, 0, 5], [0, 4, 5, 4]], (84, 100), 0.9),
    "hopeful":   ("major", [[0, 4, 5, 3], [3, 0, 4, 5], [0, 5, 3, 4]], (70, 86), 0.6),
    "happy":     ("major", [[0, 3, 4, 0], [0, 5, 3, 4], [0, 4, 5, 3]], (88, 108), 0.9),
    "warm":      ("major", [[0, 5, 3, 4], [3, 4, 0, 5], [0, 2, 3, 4]], (66, 80), 0.5),
    "epic":      ("minor", [[0, 5, 2, 6], [0, 6, 5, 6], [5, 6, 0, 0]], (76, 92), 0.8),
}
SCALES = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10]}


def _freq(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def _chord(root_midi, scale, degree):
    s = SCALES[scale]
    notes = []
    for k in (0, 2, 4):
        idx = degree + k
        notes.append(root_midi + s[idx % 7] + 12 * (idx // 7))
    return notes


def _lowpass(x, cutoff):
    a = np.exp(-2 * np.pi * cutoff / SR)
    try:
        from scipy.signal import lfilter
        return lfilter([1 - a], [1, -a], x)
    except ImportError:
        pass
    y = np.empty_like(x)
    acc = 0.0
    # vectorised one-pole filter in blocks would be faster; this is fine for < 70 s
    for i in range(len(x)):
        acc = (1 - a) * x[i] + a * acc
        y[i] = acc
    return y


def _pad(freqs, n, bright):
    t = np.arange(n) / SR
    out = np.zeros(n)
    for f in freqs:
        for det in (-0.18, 0.0, 0.21):
            ff = f * 2 ** (det / 12)
            ph = random.random() * 6.28
            out += np.sin(2 * np.pi * ff * t + ph) + bright * 0.35 * np.sin(4 * np.pi * ff * t + ph)
    env = np.minimum(1, np.minimum(t / 1.2, (t[-1] - t + 1e-3) / 1.2))
    return out * env / (len(freqs) * 3)


def _pluck(f, n):
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t)) * np.exp(-t * 4.5)


def _reverb(x):
    ir_len = int(SR * 2.2)
    ir = np.random.randn(ir_len) * np.exp(-np.linspace(0, 7, ir_len))
    ir[0] = 1.0
    n = len(x) + ir_len
    size = 1 << (n - 1).bit_length()
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[:len(x)]
    return 0.55 * x + 0.45 * y / (np.max(np.abs(y)) or 1) * np.max(np.abs(x))


def compose(mood, seconds, path):
    scale, progs, (lo, hi), arp_amount = MOODS.get(mood, MOODS["warm"])
    root = random.choice(list(NOTE.values())) + 48  # C3..B3
    prog = random.choice(progs)
    bpm = random.uniform(lo, hi)
    beat = 60 / bpm
    bar = int(SR * beat * 4)
    total = int(SR * (seconds + 1))
    mix = np.zeros(total + bar * 2)
    bright = random.uniform(0.2, 1.0)
    pos, k = 0, 0
    while pos < total:
        notes = _chord(root, scale, prog[k % len(prog)])
        seg = _pad([_freq(m) for m in notes], bar + int(SR * 1.2), bright)
        mix[pos:pos + len(seg)] += seg * 0.55
        # bass
        bt = np.arange(bar) / SR
        mix[pos:pos + bar] += 0.35 * np.sin(2 * np.pi * _freq(notes[0] - 12) * bt) * np.minimum(1, bt * 8)
        # gentle arpeggio
        if random.random() < arp_amount:
            step = int(SR * beat / 2)
            pattern = random.choice([[0, 1, 2, 1], [0, 2, 1, 2], [2, 1, 0, 1], [0, 1, 2, 3]])
            for j in range(8):
                m = notes[pattern[j % 4] % 3] + 12 + (12 if pattern[j % 4] == 3 else 0)
                p = _pluck(_freq(m), step * 2)
                s = pos + j * step
                mix[s:s + len(p)] += p * 0.12
        pos += bar
        k += 1
    mix = mix[:total]
    mix = _lowpass(mix, random.uniform(2500, 5000))
    mix = _reverb(mix)
    fade = int(SR * 2)
    mix[:fade] *= np.linspace(0, 1, fade)
    mix[-fade:] *= np.linspace(1, 0, fade)
    mix = mix / (np.max(np.abs(mix)) or 1) * 0.8
    pcm = (mix * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path
