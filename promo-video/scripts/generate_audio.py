"""Synthesize a warm, low-pass filtered 33-second 125 BPM deep-house / Apple-reveal BGM
and crisp, restrained iOS-style UI micro-SFX using Python stdlib only.

Dynamic arc:
  - 0.0–4.0s  Intro: lush low-passed Rhodes pad swell + gentle heartbeat pulse
  - 4.0–15.0s Groove: velvety 125 BPM soft house kick, brushed hi-hat/shaker, rounded sub-bass
  - 15.0–27.0s Main Lift: filter opens gently, richer Rhodes voicings & crisp offbeat shimmer
  - 27.0–33.0s Resolve: drums pull back cleanly, warm sustained chord glow + 1.5s fade-out
"""
from __future__ import annotations
import math
import os
import random
import struct
import wave

SAMPLE_RATE = 44100
BPM = 125.0
BEAT_SEC = 60.0 / BPM  # 0.48s per beat
DURATION_SEC = 33.0
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'public')


def midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def save_wav_stereo(path: str, left: list[float], right: list[float], target_peak: float = 0.86) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    n = len(left)
    peak = max(max((abs(x) for x in left), default=1e-6), max((abs(x) for x in right), default=1e-6))
    gain = min(1.5, target_peak / max(peak, 1e-6))
    raw = bytearray(n * 4)
    for i in range(n):
        # Soft analog tape saturation
        l = max(-1.0, min(1.0, math.tanh(left[i] * gain)))
        r = max(-1.0, min(1.0, math.tanh(right[i] * gain)))
        struct.pack_into('<hh', raw, i * 4, int(l * 32767), int(r * 32767))
    with wave.open(path, 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(bytes(raw))


def apply_biquad_lpf(samples: list[float], cutoff_fn) -> list[float]:
    """Smooth time-varying 2-pole Butterworth low-pass filter (updated every 128 samples)."""
    out = [0.0] * len(samples)
    x1 = x2 = y1 = y2 = 0.0
    b0 = b1 = b2 = a1 = a2 = 0.0
    q = 0.72
    two_pi = 2.0 * math.pi
    for i, x0 in enumerate(samples):
        if i % 128 == 0:
            fc = max(120.0, min(12000.0, cutoff_fn(i / SAMPLE_RATE)))
            w0 = two_pi * fc / SAMPLE_RATE
            cos_w = math.cos(w0)
            alpha = math.sin(w0) / (2.0 * q)
            a0 = 1.0 + alpha
            b0 = ((1.0 - cos_w) * 0.5) / a0
            b1 = (1.0 - cos_w) / a0
            b2 = b0
            a1 = (-2.0 * cos_w) / a0
            a2 = (1.0 - alpha) / a0
        y0 = b0 * x0 + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        out[i] = y0
        x2, x1 = x1, x0
        y2, y1 = y1, y0
    return out


def add_velvet_kick(left: list[float], right: list[float], start_sec: float, amp: float = 0.52) -> None:
    """Warm, round deep-house kick — punchy 46Hz low-end, zero harsh high click."""
    start = int(start_sec * SAMPLE_RATE)
    length = int(0.28 * SAMPLE_RATE)
    phase = 0.0
    for i in range(length):
        idx = start + i
        if idx >= len(left):
            break
        t = i / SAMPLE_RATE
        freq = 45.0 + 78.0 * math.exp(-t * 34.0)
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        env = math.exp(-t * 11.5) * (1.0 - math.exp(-t * 420.0))
        # Subtle muted wooden transient (480Hz, NOT sharp 2kHz click)
        thump = math.sin(2.0 * math.pi * 420.0 * t) * math.exp(-t * 110.0) * 0.09
        val = (math.sin(phase) * env + thump) * amp
        left[idx] += val
        right[idx] += val


def add_soft_shaker(left: list[float], right: list[float], start_sec: float, amp: float = 0.065,
                    decay: float = 65.0, pan: float = 0.25, rng: random.Random = None) -> None:
    """Silky band-passed shaker/brushed hi-hat (warm airy texture, zero metallic ringing)."""
    start = int(start_sec * SAMPLE_RATE)
    length = int(0.085 * SAMPLE_RATE)
    lp = 0.0
    hp_prev = 0.0
    l_gain = math.sqrt(0.5 * (1.0 - pan))
    r_gain = math.sqrt(0.5 * (1.0 + pan))
    for i in range(length):
        idx = start + i
        if idx >= len(left):
            break
        t = i / SAMPLE_RATE
        n = rng.uniform(-1.0, 1.0)
        # Band-pass roughly 3.5kHz..8.5kHz for soft organic shaker
        hp = n - hp_prev * 0.72
        hp_prev = n
        lp = lp + 0.42 * (hp - lp)
        env = math.exp(-t * decay) * (1.0 - math.exp(-t * 450.0))
        val = lp * env * amp
        left[idx] += val * l_gain
        right[idx] += val * r_gain


def add_soft_rim(left: list[float], right: list[float], start_sec: float, amp: float = 0.14,
                 rng: random.Random = None) -> None:
    """Muted organic rim/clap pulse on beats 2 & 4."""
    start = int(start_sec * SAMPLE_RATE)
    length = int(0.09 * SAMPLE_RATE)
    lp = 0.0
    for i in range(length):
        idx = start + i
        if idx >= len(left):
            break
        t = i / SAMPLE_RATE
        n = rng.uniform(-1.0, 1.0)
        lp = lp + 0.18 * (n - lp)
        wood = math.sin(2.0 * math.pi * 680.0 * t) * math.exp(-t * 95.0) * 0.45
        env = math.exp(-t * 45.0) * (1.0 - math.exp(-t * 700.0))
        val = (lp * env * 0.75 + wood) * amp
        left[idx] += val * 0.96
        right[idx] += val * 1.04


def add_sub_bass(left: list[float], right: list[float], start_sec: float, midi: float,
                 dur_sec: float, amp: float = 0.25) -> None:
    """Warm, rounded Moog-style sub bass with soft harmonic warmth."""
    start = int(start_sec * SAMPLE_RATE)
    length = int(dur_sec * SAMPLE_RATE)
    f = midi_to_hz(midi)
    for i in range(length):
        idx = start + i
        if idx >= len(left):
            break
        t = i / SAMPLE_RATE
        att = 1.0 - math.exp(-t * 90.0)
        rel = min(1.0, max(0.0, (dur_sec - t) / 0.055))
        env = att * math.exp(-t * 2.4) * rel
        sig = (
            math.sin(2.0 * math.pi * f * t) * 0.84
            + math.sin(2.0 * math.pi * f * 2.0 * t) * 0.14 * math.exp(-t * 5.0)
            + math.sin(2.0 * math.pi * f * 3.0 * t) * 0.04 * math.exp(-t * 10.0)
        )
        val = sig * env * amp
        left[idx] += val
        right[idx] += val


def add_warm_pad_chord(pad_l: list[float], pad_r: list[float], start_sec: float, notes: list[float],
                       dur_sec: float, amp: float = 0.15, sidechain: bool = True) -> None:
    """Lush detuned analog saw/sine pad (sent through dynamic LPF bus afterward)."""
    start = int(start_sec * SAMPLE_RATE)
    length = int(dur_sec * SAMPLE_RATE)
    freqs = [midi_to_hz(m) for m in notes]
    n_notes = len(freqs)
    for i in range(length):
        idx = start + i
        if idx >= len(pad_l):
            break
        t = i / SAMPLE_RATE
        abs_t = start_sec + t
        att = min(1.0, t / 0.16)
        rel = min(1.0, max(0.0, (dur_sec - t) / 0.35))
        env = att * rel
        if sidechain:
            beat_pos = (abs_t % BEAT_SEC) / BEAT_SEC
            # Gentle modern house pump
            duck = 0.48 + 0.52 * min(1.0, (beat_pos / 0.42) ** 0.75)
            env *= duck
        l_acc = 0.0
        r_acc = 0.0
        for j, f in enumerate(freqs):
            # Subtle lush analog chorus detuning
            f_a = f * (1.0 - 0.0018)
            f_b = f * (1.0 + 0.0018)
            # Soft warm harmonic blend (1st + 2nd + gentle 3rd, then LPF sculpts it!)
            va = math.sin(2.0 * math.pi * f_a * t) + 0.32 * math.sin(2.0 * math.pi * f_a * 2.0 * t) + 0.12 * math.sin(2.0 * math.pi * f_a * 3.0 * t)
            vb = math.sin(2.0 * math.pi * f_b * t + 0.7) + 0.32 * math.sin(2.0 * math.pi * f_b * 2.0 * t + 0.3)
            voice = (va + vb) * 0.44
            pan = -0.45 + (j / max(1, n_notes - 1)) * 0.90
            l_acc += voice * math.sqrt(0.5 * (1.0 - pan))
            r_acc += voice * math.sqrt(0.5 * (1.0 + pan))
        scale = env * amp / (n_notes ** 0.7)
        pad_l[idx] += l_acc * scale
        pad_r[idx] += r_acc * scale


def add_rhodes_stab(pad_l: list[float], pad_r: list[float], start_sec: float, notes: list[float],
                    dur_sec: float = 0.55, amp: float = 0.085, pan: float = 0.0) -> None:
    """Warm electric piano (Rhodes-like) chord stab — mellow tine decay, ZERO chiptune edge."""
    start = int(start_sec * SAMPLE_RATE)
    length = int(dur_sec * SAMPLE_RATE)
    freqs = [midi_to_hz(m) for m in notes]
    l_gain = math.sqrt(0.5 * (1.0 - pan))
    r_gain = math.sqrt(0.5 * (1.0 + pan))
    for i in range(length):
        idx = start + i
        if idx >= len(pad_l):
            break
        t = i / SAMPLE_RATE
        env = (1.0 - math.exp(-t * 160.0)) * math.exp(-t * 4.8)
        tine = math.exp(-t * 28.0)
        s = 0.0
        for f in freqs:
            s += math.sin(2.0 * math.pi * f * t) * 0.82 + math.sin(2.0 * math.pi * f * 2.0 * t) * 0.16 * tine
        val = (s / len(freqs)) * env * amp
        pad_l[idx] += val * l_gain
        pad_r[idx] += val * r_gain


def build_bgm() -> None:
    n = int(DURATION_SEC * SAMPLE_RATE)
    drums_l = [0.0] * n
    drums_r = [0.0] * n
    pad_l = [0.0] * n
    pad_r = [0.0] * n
    rng = random.Random(20261224)

    # Warm sunlit jazz-house progression (Fmaj9 -> G13sus4 -> Am9 -> Bbmaj9)
    bars_data = [
        ([53, 57, 60, 64, 67], 41),  # Fmaj9
        ([55, 60, 62, 65, 69], 43),  # G13sus4
        ([57, 60, 64, 67, 71], 45),  # Am9
        ([58, 62, 65, 69, 72], 46),  # Bbmaj9
    ]

    total_bars = int(math.ceil(DURATION_SEC / (BEAT_SEC * 4)))
    for bar in range(total_bars):
        bar_t = bar * BEAT_SEC * 4
        chord_notes, bass_midi = bars_data[bar % len(bars_data)]

        is_intro = bar_t < 3.84
        is_main = 15.0 <= bar_t < 27.0
        is_outro = bar_t >= 27.0

        # Lush warm pad across every bar (runs through dynamic low-pass filter!)
        pad_amp = 0.17 if is_intro else (0.21 if is_main else (0.19 if is_outro else 0.18))
        add_warm_pad_chord(
            pad_l, pad_r, bar_t, chord_notes, BEAT_SEC * 4.18,
            amp=pad_amp, sidechain=not (is_intro or is_outro),
        )

        # Outro (27.0–33.0s): drums drop out, leave warm glowing Rhodes chord resolve
        if is_outro:
            if bar_t < 30.8:
                add_rhodes_stab(pad_l, pad_r, bar_t, chord_notes[1:], dur_sec=1.9, amp=0.11, pan=-0.12)
            continue

        # Intro (0.0–3.84s): gentle rising Rhodes warmth + soft muted pulse on second bar
        if is_intro:
            add_rhodes_stab(pad_l, pad_r, bar_t, chord_notes[1:], dur_sec=1.2, amp=0.075, pan=-0.18)
            add_rhodes_stab(pad_l, pad_r, bar_t + BEAT_SEC * 2.5, chord_notes[1:], dur_sec=0.85, amp=0.06, pan=0.18)
            if bar >= 1:
                for beat in range(4):
                    t_b = bar_t + beat * BEAT_SEC
                    add_velvet_kick(drums_l, drums_r, t_b, amp=0.22 + beat * 0.05)
                    add_soft_shaker(drums_l, drums_r, t_b + BEAT_SEC * 0.5, amp=0.04, pan=0.2, rng=rng)
            continue

        # Groove (4.0–15.0s) & Main Lift (15.0–27.0s)
        lift = 1.12 if is_main else 0.96
        for beat in range(4):
            t_b = bar_t + beat * BEAT_SEC
            if t_b >= 27.0:
                break

            # Smooth 125 BPM deep-house 4-on-the-floor kick
            add_velvet_kick(drums_l, drums_r, t_b, amp=0.48 * lift)

            # Soft organic rim/clap on beats 2 & 4
            if beat in (1, 3):
                add_soft_rim(drums_l, drums_r, t_b, amp=0.13 * lift, rng=rng)

            # Off-beat brushed shaker (plus silky 16th ghost groove during Main Lift 15–27s!)
            add_soft_shaker(drums_l, drums_r, t_b + BEAT_SEC * 0.5, amp=0.08 * lift, decay=58.0, pan=0.28, rng=rng)
            if is_main:
                add_soft_shaker(drums_l, drums_r, t_b + BEAT_SEC * 0.25, amp=0.036, decay=95.0, pan=-0.28, rng=rng)
                add_soft_shaker(drums_l, drums_r, t_b + BEAT_SEC * 0.75, amp=0.045, decay=82.0, pan=0.16, rng=rng)

            # Warm rounded sub-bass groove
            if beat == 0:
                add_sub_bass(drums_l, drums_r, t_b + BEAT_SEC * 0.5, bass_midi, BEAT_SEC * 0.95, amp=0.23 * lift)
            elif beat == 2:
                add_sub_bass(drums_l, drums_r, t_b + BEAT_SEC * 0.5, bass_midi, BEAT_SEC * 0.75, amp=0.21 * lift)
            elif beat == 3 and is_main:
                add_sub_bass(drums_l, drums_r, t_b + BEAT_SEC * 0.75, bass_midi + 2, BEAT_SEC * 0.35, amp=0.15)

        # Warm syncopated Rhodes chord stabs (classic refined Apple product groove)
        stab_amp = 0.115 if is_main else 0.082
        add_rhodes_stab(pad_l, pad_r, bar_t + BEAT_SEC * 0.75, chord_notes[1:], dur_sec=0.58, amp=stab_amp, pan=-0.24)
        add_rhodes_stab(pad_l, pad_r, bar_t + BEAT_SEC * 2.5, chord_notes[1:], dur_sec=0.68, amp=stab_amp * 0.92, pan=0.24)
        if is_main:
            # Extra warm upper octave Rhodes lift during 00:15–00:27
            upper = [m + 12 for m in chord_notes[2:]]
            add_rhodes_stab(pad_l, pad_r, bar_t + BEAT_SEC * 1.5, upper, dur_sec=0.52, amp=0.062, pan=0.34)
            add_rhodes_stab(pad_l, pad_r, bar_t + BEAT_SEC * 3.25, upper, dur_sec=0.48, amp=0.056, pan=-0.34)

    # Dynamic warm low-pass filter sweep on the harmonic pad/Rhodes bus:
    # Intro (0-4s): 600 -> 1050Hz | Groove (4-15s): 1100 -> 1450Hz | Main (15-27s): 1950Hz | Outro (27-33s): 1650 -> 520Hz
    def pad_cutoff(sec: float) -> float:
        if sec < 4.0:
            return 600.0 + (sec / 4.0) * 450.0
        if sec < 15.0:
            return 1050.0 + ((sec - 4.0) / 11.0) * 400.0
        if sec < 27.0:
            return 1920.0 + 180.0 * math.sin((sec - 15.0) * 0.6)
        return max(480.0, 1650.0 - ((sec - 27.0) / 6.0) * 1150.0)

    filt_l = apply_biquad_lpf(pad_l, pad_cutoff)
    filt_r = apply_biquad_lpf(pad_r, pad_cutoff)

    # Mix drums + filtered harmonic bus
    left = [drums_l[i] + filt_l[i] for i in range(n)]
    right = [drums_r[i] + filt_r[i] for i in range(n)]

    # Smooth 0.4s fade-in and velvety 1.5s fade-out (31.5s -> 33.0s)
    fade_in_n = int(0.40 * SAMPLE_RATE)
    fade_out_n = int(1.50 * SAMPLE_RATE)
    for i in range(fade_in_n):
        g = (i / fade_in_n) ** 1.2
        left[i] *= g
        right[i] *= g
    for i in range(fade_out_n):
        idx = n - 1 - i
        g = (i / fade_out_n) ** 1.5
        left[idx] *= g
        right[idx] *= g

    save_wav_stereo(os.path.join(OUT_DIR, 'bgm-generated.wav'), left, right, target_peak=0.84)


def build_sfx() -> None:
    """Crisp, restrained, ultra-short iOS-style micro-SFX (softened & trimmed decay)."""
    rng = random.Random(91)

    # 1. Restrained iOS tactile glass click (55 ms)
    n = int(0.055 * SAMPLE_RATE)
    l, r = [0.0] * n, [0.0] * n
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t * 145.0) * (1.0 - math.exp(-t * 2800.0))
        sig = (math.sin(2.0 * math.pi * 1180.0 * t) * 0.72 + math.sin(2.0 * math.pi * 2360.0 * t) * 0.22) * env * 0.42
        l[i] = r[i] = sig
    save_wav_stereo(os.path.join(OUT_DIR, 'sfx-click.wav'), l, r, target_peak=0.52)

    # 2. Silky short air-whoosh (175 ms, gentle LPF)
    n = int(0.175 * SAMPLE_RATE)
    l, r = [0.0] * n, [0.0] * n
    lp = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        p = t / 0.175
        env = (math.sin(math.pi * p) ** 1.8)
        noise = rng.uniform(-1.0, 1.0)
        alpha = 0.03 + 0.14 * math.sin(math.pi * p)
        lp = lp + alpha * (noise - lp)
        val = lp * env * 0.42
        l[i] = val * (1.0 - 0.18 * p)
        r[i] = val * (0.82 + 0.18 * p)
    save_wav_stereo(os.path.join(OUT_DIR, 'sfx-whoosh.wav'), l, r, target_peak=0.48)

    # 3. Clean frosted-glass optical scan micro-chime (230 ms, restrained)
    n = int(0.23 * SAMPLE_RATE)
    l, r = [0.0] * n, [0.0] * n
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t * 17.5) * (1.0 - math.exp(-t * 500.0))
        f1 = 740.0 + 140.0 * (1.0 - math.exp(-t * 18.0))
        f2 = 1110.0
        sig = (math.sin(2.0 * math.pi * f1 * t) * 0.65 + math.sin(2.0 * math.pi * f2 * t) * 0.25) * env * 0.35
        l[i] = sig * 0.96
        r[i] = sig * 1.04
    save_wav_stereo(os.path.join(OUT_DIR, 'sfx-scan.wav'), l, r, target_peak=0.45)

    # 4. Crisp short iOS bubble pop (75 ms)
    n = int(0.075 * SAMPLE_RATE)
    l, r = [0.0] * n, [0.0] * n
    phase = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        freq = 490.0 + 360.0 * math.exp(-t * 52.0)
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        env = math.exp(-t * 68.0) * (1.0 - math.exp(-t * 2200.0))
        val = math.sin(phase) * env * 0.38
        l[i] = r[i] = val
    save_wav_stereo(os.path.join(OUT_DIR, 'sfx-pop.wav'), l, r, target_peak=0.48)


if __name__ == '__main__':
    build_bgm()
    build_sfx()
    print('Upgraded warm 125 BPM house BGM & crisp iOS micro-SFX in', OUT_DIR)
