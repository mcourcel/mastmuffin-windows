#!/usr/bin/env python3
"""
make_sounds.py - builds MastMuffin's alert sounds into the sounds folder.

Run it again after changing a pitch, length or volume below. Each sound is a
short run of soft bell-like notes: a pure tone with a little of its octave
mixed in, a quick start and a smooth fade.
"""
import math
import os
import struct
import wave

RATE = 48000
SOUNDS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sounds")

# Each sound: (file name, volume 0-1, [(pitch in Hz, seconds), ...])
SOUNDS = [
    # New post: one low, quick ping.
    ("new-post.wav", 0.30, [(523, 0.25)]),
    # Mention: two notes going up.
    ("mention.wav", 0.40, [(587, 0.12), (784, 0.22)]),
    # Direct message: three notes coming down.
    ("direct-message.wav", 0.40, [(784, 0.10), (659, 0.10), (523, 0.24)]),
]

def note(pitch, seconds, volume):
    samples = []
    count = int(RATE * seconds)
    attack = int(RATE * 0.005)  # 5 ms, so the note doesn't click on
    for i in range(count):
        t = i / RATE
        envelope = min(1.0, i / attack) * math.exp(-5.0 * t / seconds)
        tone = 0.85 * math.sin(2 * math.pi * pitch * t) + 0.15 * math.sin(4 * math.pi * pitch * t)
        samples.append(volume * envelope * tone)
    return samples

def write(name, volume, notes):
    samples = []
    for pitch, seconds in notes:
        samples.extend(note(pitch, seconds, volume))
    with wave.open(os.path.join(SOUNDS_DIR, name), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(s * 32767)) for s in samples))

if __name__ == "__main__":
    os.makedirs(SOUNDS_DIR, exist_ok=True)
    for name, volume, notes in SOUNDS:
        write(name, volume, notes)
        print("made", name)
