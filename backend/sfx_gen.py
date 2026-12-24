"""Generate 8 punchy, copyright-free starter meme SFX as WAV files using numpy."""
from pathlib import Path
import json
import wave
import numpy as np

SR = 44100


def _save_wav(path: Path, samples: np.ndarray) -> float:
    samples = np.asarray(samples, dtype=np.float32)
    peak = float(np.max(np.abs(samples))) if samples.size else 1.0
    if peak > 0:
        samples = samples / max(peak, 1e-6) * 0.92
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return round(len(samples) / SR, 2)


def _env(n: int, attack: float = 0.01, release: float = 0.15) -> np.ndarray:
    e = np.ones(n, dtype=np.float32)
    a = max(1, int(attack * SR))
    r = max(1, int(release * SR))
    if a < n:
        e[:a] = np.linspace(0.0, 1.0, a)
    if r < n:
        e[-r:] = np.linspace(1.0, 0.0, r)
    return e


def gen_haaa_gasp() -> np.ndarray:
    """Rising shocked 'HAAA?!' breathy formant gasp."""
    dur = 0.85
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    rng = np.random.default_rng(1)
    # Breathy noise shaped with rising resonant band approximation
    noise = rng.normal(0, 1, len(t)).astype(np.float32)
    f_pitch = np.linspace(260, 640, len(t)) + 18 * np.sin(2 * np.pi * 6 * t)
    phase = 2 * np.pi * np.cumsum(f_pitch) / SR
    vowel = (
        0.55 * np.sin(phase)
        + 0.30 * np.sin(2 * phase)
        + 0.18 * np.sin(3.05 * phase)
        + 0.12 * np.sin(4.1 * phase)
    )
    # Simple moving average smoothing on noise for airy inhale feel
    k = np.ones(7) / 7.0
    breath = np.convolve(noise, k, mode="same")
    # Fast inhale swell then sharp cutoff
    env = np.sin(np.pi * np.clip(t / dur, 0, 1) ** 0.75) ** 1.3
    out = (0.68 * vowel + 0.32 * breath) * env
    return np.tanh(out * 1.4)


def gen_vine_boom() -> np.ndarray:
    """Deep sub-bass comedic boom drop."""
    dur = 1.65
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    freq = 92.0 * np.exp(-t * 2.2) + 34.0
    phase = 2 * np.pi * np.cumsum(freq) / SR
    sub = np.sin(phase) * np.exp(-t * 2.1)
    punch = np.sin(2 * np.pi * (140 * np.exp(-t * 18) + 45) * t) * np.exp(-t * 12)
    click = np.random.default_rng(2).normal(0, 0.35, len(t)) * np.exp(-t * 60)
    out = np.tanh((sub * 1.7 + punch * 0.9 + click * 0.4) * 1.8)
    return out * _env(len(t), 0.002, 0.35)


def gen_laugh_pop() -> np.ndarray:
    """Comedic rapid chuckle / 'ha-ha-ha-ha!' burst."""
    dur = 1.45
    n = int(SR * dur)
    out = np.zeros(n, dtype=np.float32)
    rng = np.random.default_rng(3)
    bursts = [(0.00, 0.16, 360), (0.19, 0.16, 390), (0.38, 0.17, 345), (0.58, 0.16, 370), (0.78, 0.22, 320), (1.03, 0.26, 290)]
    for start_s, bdur, base_f in bursts:
        s_idx = int(start_s * SR)
        bn = int(bdur * SR)
        if s_idx + bn > n:
            bn = n - s_idx
        bt = np.linspace(0, bdur, bn, endpoint=False)
        f = base_f * (1.0 + 0.12 * np.exp(-bt * 12)) * (1.0 - 0.18 * bt / bdur)
        ph = 2 * np.pi * np.cumsum(f) / SR
        tone = 0.6 * np.sin(ph) + 0.32 * np.sin(2 * ph) + 0.18 * np.sin(3 * ph)
        breath = rng.normal(0, 0.18, bn)
        b_env = np.sin(np.pi * np.clip(bt / bdur, 0, 1)) ** 1.15
        out[s_idx:s_idx + bn] += (tone + breath) * b_env
    return np.tanh(out * 1.35)


def gen_fart_pop() -> np.ndarray:
    """Goofy comedic bass buzz / cartoon 'faat' sound."""
    dur = 0.68
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    rng = np.random.default_rng(4)
    # Fluttering low frequency sawtooth-like buzz
    flutter = 24.0 + 10.0 * np.sin(2 * np.pi * 5.0 * t)
    mod = 0.55 + 0.45 * np.sign(np.sin(2 * np.pi * np.cumsum(flutter) / SR))
    f = 78.0 - 28.0 * (t / dur) + 14.0 * np.sin(2 * np.pi * 29.0 * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    buzz = (0.55 * np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph) + 0.15 * np.sin(4 * ph))
    noise = rng.normal(0, 0.28, len(t))
    out = (buzz * mod + noise * 0.25 * mod) * _env(len(t), 0.015, 0.14)
    # Slight pitch tail drop
    return np.tanh(out * 2.1)


def gen_whoosh_cut() -> np.ndarray:
    """Crisp fast transition whoosh."""
    dur = 0.45
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    rng = np.random.default_rng(5)
    noise = rng.normal(0, 1, len(t)).astype(np.float32)
    # Swept tonal hiss + envelope
    sweep = np.sin(2 * np.pi * np.cumsum(np.linspace(220, 1600, len(t))) / SR)
    k = np.ones(11) / 11.0
    smooth = np.convolve(noise, k, mode="same")
    env = np.sin(np.pi * t / dur) ** 2.1
    return (0.85 * smooth + 0.15 * sweep * 0.35) * env


def gen_ding_idea() -> np.ndarray:
    """Bright comedy punchline / idea bell ding."""
    dur = 0.95
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    bell = (
        1.0 * np.sin(2 * np.pi * 1568 * t) * np.exp(-t * 4.2)
        + 0.45 * np.sin(2 * np.pi * 3136 * t) * np.exp(-t * 6.5)
        + 0.25 * np.sin(2 * np.pi * 4704 * t) * np.exp(-t * 9.0)
    )
    return bell * _env(len(t), 0.002, 0.25)


def gen_sad_drop() -> np.ndarray:
    """Descending comedic wah-wah-wah-wahh slide."""
    notes = [(0.00, 0.32, 293.66), (0.34, 0.32, 277.18), (0.68, 0.32, 261.63), (1.02, 0.85, 246.94)]
    dur = 1.95
    out = np.zeros(int(SR * dur), dtype=np.float32)
    for i, (s, d, f0) in enumerate(notes):
        s_idx = int(s * SR)
        bn = int(d * SR)
        bt = np.linspace(0, d, bn, endpoint=False)
        if i == 3:
            freq = f0 * (1.0 - 0.14 * (bt / d)) + 5.5 * np.sin(2 * np.pi * 6.5 * bt)
        else:
            freq = f0 + 3.0 * np.sin(2 * np.pi * 6.0 * bt)
        ph = 2 * np.pi * np.cumsum(freq) / SR
        brass = 0.6 * np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.20 * np.sin(3 * ph) + 0.10 * np.sin(4 * ph)
        out[s_idx:s_idx + bn] += brass * _env(bn, 0.03, 0.09 if i < 3 else 0.32)
    return np.tanh(out * 1.15)


def gen_bruh_thud() -> np.ndarray:
    """Low comedic deadpan thud / record-stop punch."""
    dur = 0.55
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    freq = 165.0 * np.exp(-t * 9.0) + 52.0
    ph = 2 * np.pi * np.cumsum(freq) / SR
    tone = (0.75 * np.sin(ph) + 0.28 * np.sin(2 * ph)) * np.exp(-t * 5.2)
    return np.tanh(tone * 1.8) * _env(len(t), 0.004, 0.18)


STARTER_SFX = [
    ("haaa_gasp", "HAAA?! Shock Gasp", "Shock", gen_haaa_gasp),
    ("laugh_pop", "Ha-Ha-Ha Laugh", "Laugh", gen_laugh_pop),
    ("fart_pop", "Faat / Goofy Pop", "Comedy", gen_fart_pop),
    ("vine_boom", "Vine Boom Drop", "Impact", gen_vine_boom),
    ("whoosh_cut", "Whoosh Transition", "Transition", gen_whoosh_cut),
    ("ding_idea", "Ding Punchline", "Comedy", gen_ding_idea),
    ("sad_drop", "Sad Trombone Wah", "Fail", gen_sad_drop),
    ("bruh_thud", "Deadpan Thud", "Reaction", gen_bruh_thud),
]


def ensure_starter_sfx(sfx_dir: Path, meta_path: Path) -> list[dict]:
    sfx_dir.mkdir(parents=True, exist_ok=True)
    items = []
    if meta_path.exists():
        try:
            items = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            items = []
    existing_ids = {item["id"] for item in items}
    changed = False
    for sid, name, tag, fn in STARTER_SFX:
        wav_path = sfx_dir / f"{sid}.wav"
        if sid not in existing_ids or not wav_path.exists():
            dur = _save_wav(wav_path, fn())
            entry = {
                "id": sid,
                "name": name,
                "tag": tag,
                "filename": wav_path.name,
                "duration": dur,
                "builtin": True,
            }
            if sid in existing_ids:
                items = [entry if x["id"] == sid else x for x in items]
            else:
                items.append(entry)
            changed = True
    if changed or not meta_path.exists():
        meta_path.write_text(json.dumps(items, indent=2), encoding="utf-8")
    return items
