#!/usr/bin/env python3
"""
Synthesize Scene 8 dedicated audio track: promo-video/public/sfx-url-typing.wav
- Exact duration: 4.000 s (240 frames @ 60 fps), 48 kHz stereo 16-bit PCM.
- 11 restrained MacBook-style soft keystrokes aligned strictly to Scene 8 local frames:
    [25, 31, 37, 43, 49, 55, 61, 67, 73, 79, 85] -> "tyellow.me/"
- Crisp Enter press + warm two-note confirmation chime at local frame 95 (1.5833 s),
  decaying cleanly to silence well before 4.000 s.
"""

from __future__ import annotations

import math
import os
import random
import struct
import wave

SAMPLE_RATE = 48000
DURATION_SEC = 4.0
NUM_SAMPLES = int(SAMPLE_RATE * DURATION_SEC)  # 192,000 samples exact
FPS = 60.0

# Exact local frames matching Scene8UrlCta.tsx KEYSTROKE_FRAMES
KEYSTROKE_FRAMES = [25, 31, 37, 43, 49, 55, 61, 67, 73, 79, 85]
CHARS = "tyellow.me/"
# Subtle QWERTY-inspired stereo pan (-0.09 left to +0.09 right)
CHAR_PANS = {
    "t": -0.02,
    "y": 0.02,
    "e": -0.06,
    "l": 0.07,
    "o": 0.06,
    "w": -0.08,
    ".": 0.07,
    "m": 0.04,
    "/": 0.09,
}

ENTER_FRAME = 95


def add_keystroke(
    buf_l: list[float],
    buf_r: list[float],
    start_sec: float,
    rng: random.Random,
    pan: float,
    is_enter: bool = False,
) -> None:
    """Layer a warm, crisp MacBook scissor-switch key tap."""
    start_idx = int(round(start_sec * SAMPLE_RATE))
    length = int((0.055 if is_enter else 0.042) * SAMPLE_RATE)

    # Slight organic per-key timbre variation
    body_freq = (245.0 if is_enter else 355.0) * rng.uniform(0.92, 1.09)
    click_freq = (2050.0 if is_enter else 2950.0) * rng.uniform(0.90, 1.12)
    air_freq = (4400.0 if is_enter else 5200.0) * rng.uniform(0.92, 1.08)
    gain = (0.31 if is_enter else 0.25) * rng.uniform(0.90, 1.08)

    # Simple 1-pole low-pass state for filtered tactile micro-noise
    lp1 = 0.0
    lp2 = 0.0
    alpha = 0.34 if is_enter else 0.42

    pan_l = math.sqrt(0.5 * (1.0 - pan))
    pan_r = math.sqrt(0.5 * (1.0 + pan))

    for i in range(length):
        idx = start_idx + i
        if idx >= NUM_SAMPLES:
            break
        t = i / SAMPLE_RATE

        # 0.7 ms fast attack to prevent harsh DC pop
        attack = min(1.0, t / 0.0007)

        # 1. Warm chassis body thock (damped low-mid resonance with gentle pitch drop)
        body_env = math.exp(-t / (0.0072 if is_enter else 0.0052))
        body_phase = 2.0 * math.pi * (body_freq * t - 28.0 * t * t)
        body = (0.62 * math.sin(body_phase) + 0.18 * math.sin(2.0 * body_phase)) * body_env

        # 2. Crisp keycap tactile click transient
        click_env = math.exp(-t / (0.0020 if is_enter else 0.0014))
        click = (
            0.48 * math.sin(2.0 * math.pi * click_freq * t)
            + 0.20 * math.sin(2.0 * math.pi * air_freq * t)
        ) * click_env

        # 3. Subtle band-limited switch air tick
        raw_n = rng.uniform(-1.0, 1.0)
        lp1 += alpha * (raw_n - lp1)
        lp2 += (alpha * 0.6) * (lp1 - lp2)
        band_n = lp1 - lp2
        noise_env = math.exp(-t / 0.0024)
        tick_noise = 0.42 * band_n * noise_env

        sample = gain * attack * (body + click + tick_noise)
        buf_l[idx] += sample * pan_l
        buf_r[idx] += sample * pan_r


def add_chime_note(
    buf_l: list[float],
    buf_r: list[float],
    start_sec: float,
    freq: float,
    amp: float,
    decay_sec: float,
    pan: float,
) -> None:
    """Warm, glassy Apple-style harmonic confirmation note (zero harshness)."""
    start_idx = int(round(start_sec * SAMPLE_RATE))
    length = int(min(DURATION_SEC - start_sec, decay_sec * 6.5) * SAMPLE_RATE)

    pan_l = math.sqrt(0.5 * (1.0 - pan))
    pan_r = math.sqrt(0.5 * (1.0 + pan))

    for i in range(length):
        idx = start_idx + i
        if idx >= NUM_SAMPLES:
            break
        t = i / SAMPLE_RATE

        # Smooth 4.5 ms cosine-shaped attack
        if t < 0.0045:
            attack = 0.5 * (1.0 - math.cos(math.pi * t / 0.0045))
        else:
            attack = 1.0

        # Fundamental + warm sub-octave + quickly-damped crystalline 2nd & 3rd partials
        env_fund = math.exp(-t / decay_sec)
        env_sub = math.exp(-t / (decay_sec * 0.85))
        env_h2 = math.exp(-t / (decay_sec * 0.34))
        env_h3 = math.exp(-t / (decay_sec * 0.16))

        tone = (
            0.70 * math.sin(2.0 * math.pi * freq * t) * env_fund
            + 0.22 * math.sin(2.0 * math.pi * (freq * 0.5) * t) * env_sub
            + 0.15 * math.sin(2.0 * math.pi * (freq * 2.0) * t) * env_h2
            + 0.05 * math.sin(2.0 * math.pi * (freq * 3.0) * t) * env_h3
        )

        # Gentle tail window near the very end of the 4s clip
        tail = 1.0
        if idx > NUM_SAMPLES - int(0.25 * SAMPLE_RATE):
            tail = max(0.0, (NUM_SAMPLES - idx) / (0.25 * SAMPLE_RATE))

        sample = amp * attack * tone * tail
        buf_l[idx] += sample * pan_l
        buf_r[idx] += sample * pan_r


def main() -> None:
    rng = random.Random(20260808)
    buf_l = [0.0] * NUM_SAMPLES
    buf_r = [0.0] * NUM_SAMPLES

    # 1. 11 keystrokes strictly aligned to Scene 8 local frames 25..85
    for frame_num, ch in zip(KEYSTROKE_FRAMES, CHARS):
        add_keystroke(buf_l, buf_r, frame_num / FPS, rng, CHAR_PANS.get(ch, 0.0), is_enter=False)

    # 2. Enter key tactile thock at frame 95 (1.5833 s)
    enter_sec = ENTER_FRAME / FPS
    add_keystroke(buf_l, buf_r, enter_sec, rng, pan=0.05, is_enter=True)

    # 3. Clean warm two-note major-fifth chime blooming gently after Enter (C6 -> G6)
    add_chime_note(buf_l, buf_r, enter_sec + 0.014, freq=1046.50, amp=0.22, decay_sec=0.24, pan=-0.06)
    add_chime_note(buf_l, buf_r, enter_sec + 0.078, freq=1567.98, amp=0.20, decay_sec=0.40, pan=0.06)
    # Subtle warm pad harmonic root (E6 very soft) for refined Apple sheen
    add_chime_note(buf_l, buf_r, enter_sec + 0.078, freq=1318.51, amp=0.08, decay_sec=0.34, pan=0.0)

    # Safety peak check (target <= 0.45 so it sits cleanly and never clips)
    peak = max(max(abs(x) for x in buf_l), max(abs(x) for x in buf_r), 1e-9)
    scale = min(1.0, 0.44 / peak)

    out_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "public",
        "sfx-url-typing.wav",
    )
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames_bytes = bytearray(NUM_SAMPLES * 4)
        for i in range(NUM_SAMPLES):
            sl = max(-32767, min(32767, int(round(buf_l[i] * scale * 32767.0))))
            sr = max(-32767, min(32767, int(round(buf_r[i] * scale * 32767.0))))
            struct.pack_into("<hh", frames_bytes, i * 4, sl, sr)
        wf.writeframes(frames_bytes)

    final_peak_db = 20.0 * math.log10(peak * scale)
    tail_peak = max(
        max(abs(x) for x in buf_l[int(3.6 * SAMPLE_RATE) :]),
        max(abs(x) for x in buf_r[int(3.6 * SAMPLE_RATE) :]),
        1e-9,
    )
    tail_db = 20.0 * math.log10(tail_peak * scale)
    print(f"Wrote {out_path}")
    print(f"Duration: {NUM_SAMPLES / SAMPLE_RATE:.3f}s | Peak: {final_peak_db:.1f} dBFS | Tail(3.6-4.0s): {tail_db:.1f} dBFS")


if __name__ == "__main__":
    main()
