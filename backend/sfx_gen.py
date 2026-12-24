"""Generate 24 punchy, copyright-free starter meme/viral SFX organized by vault section."""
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


def _smooth(x: np.ndarray, k: int = 9) -> np.ndarray:
    return np.convolve(x, np.ones(k, dtype=np.float32) / k, mode="same")


# --- SHOCKING ---

def gen_haaa_gasp() -> np.ndarray:
    dur = 0.85
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    noise = np.random.default_rng(1).normal(0, 1, len(t)).astype(np.float32)
    f_pitch = np.linspace(260, 640, len(t)) + 18 * np.sin(2 * np.pi * 6 * t)
    phase = 2 * np.pi * np.cumsum(f_pitch) / SR
    vowel = 0.55 * np.sin(phase) + 0.30 * np.sin(2 * phase) + 0.18 * np.sin(3.05 * phase) + 0.12 * np.sin(4.1 * phase)
    breath = _smooth(noise, 7)
    env = np.sin(np.pi * np.clip(t / dur, 0, 1) ** 0.75) ** 1.3
    return np.tanh((0.68 * vowel + 0.32 * breath) * env * 1.4)


def gen_dun_dun_dun() -> np.ndarray:
    notes = [(0.0, 0.36, 110.0), (0.38, 0.36, 103.8), (0.76, 1.05, 82.4)]
    out = np.zeros(int(SR * 1.9), dtype=np.float32)
    for s, d, f in notes:
        i0, n = int(s * SR), int(d * SR)
        bt = np.linspace(0, d, n, endpoint=False)
        sig = (0.7 * np.sin(2 * np.pi * f * bt) + 0.45 * np.sin(2 * np.pi * 2 * f * bt) + 0.25 * np.sin(2 * np.pi * 3 * f * bt))
        out[i0:i0 + n] += np.tanh(sig * 1.5) * _env(n, 0.015, d * 0.55)
    return out


def gen_shock_alarm() -> np.ndarray:
    dur = 0.9
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    f = 720 + 260 * np.sin(2 * np.pi * 9 * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.tanh((0.7 * np.sin(ph) + 0.25 * np.sin(2 * ph)) * 1.2) * _env(len(t), 0.01, 0.15)


# --- LAUGHING ---

def gen_laugh_pop() -> np.ndarray:
    dur = 1.45
    n = int(SR * dur)
    out = np.zeros(n, dtype=np.float32)
    rng = np.random.default_rng(3)
    bursts = [(0.00, 0.16, 360), (0.19, 0.16, 390), (0.38, 0.17, 345), (0.58, 0.16, 370), (0.78, 0.22, 320), (1.03, 0.26, 290)]
    for start_s, bdur, base_f in bursts:
        s_idx, bn = int(start_s * SR), min(int(bdur * SR), n - int(start_s * SR))
        bt = np.linspace(0, bdur, bn, endpoint=False)
        f = base_f * (1.0 + 0.12 * np.exp(-bt * 12)) * (1.0 - 0.18 * bt / bdur)
        ph = 2 * np.pi * np.cumsum(f) / SR
        tone = 0.6 * np.sin(ph) + 0.32 * np.sin(2 * ph) + 0.18 * np.sin(3 * ph)
        out[s_idx:s_idx + bn] += (tone + rng.normal(0, 0.18, bn)) * (np.sin(np.pi * np.clip(bt / bdur, 0, 1)) ** 1.15)
    return np.tanh(out * 1.35)


def gen_giggle_snicker() -> np.ndarray:
    dur = 1.1
    n = int(SR * dur)
    out = np.zeros(n, dtype=np.float32)
    rng = np.random.default_rng(11)
    for k in range(7):
        s_idx = int((0.04 + k * 0.13) * SR)
        bn = min(int(0.1 * SR), n - s_idx)
        bt = np.linspace(0, bn / SR, bn, endpoint=False)
        f = 540 + (k % 2) * 80 - 120 * bt
        ph = 2 * np.pi * np.cumsum(f) / SR
        out[s_idx:s_idx + bn] += (0.6 * np.sin(ph) + 0.25 * np.sin(2 * ph) + rng.normal(0, 0.16, bn)) * np.sin(np.pi * np.linspace(0, 1, bn))
    return np.tanh(out * 1.3)


def gen_evil_laugh() -> np.ndarray:
    dur = 1.75
    n = int(SR * dur)
    out = np.zeros(n, dtype=np.float32)
    bursts = [(0.0, 0.22, 195), (0.27, 0.24, 185), (0.56, 0.25, 175), (0.86, 0.28, 165), (1.18, 0.42, 145)]
    for s, d, f0 in bursts:
        i0, bn = int(s * SR), min(int(d * SR), n - int(s * SR))
        bt = np.linspace(0, d, bn, endpoint=False)
        f = f0 * (1 - 0.14 * bt / d)
        ph = 2 * np.pi * np.cumsum(f) / SR
        sig = 0.65 * np.sin(ph) + 0.4 * np.sin(2 * ph) + 0.22 * np.sin(3 * ph)
        out[i0:i0 + bn] += np.tanh(sig * 1.7) * _env(bn, 0.02, d * 0.45)
    return out


# --- FAAH / GOOFY ---

def gen_faah_echo() -> np.ndarray:
    """Loud viral 'FAAAH!' shout-like harmonic burst with echo tail."""
    dur = 1.65
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    noise = _smooth(np.random.default_rng(14).normal(0, 1, len(t)).astype(np.float32), 6)
    f = 420 * np.exp(-t * 1.3) + 190
    ph = 2 * np.pi * np.cumsum(f) / SR
    vowel = 0.65 * np.sin(ph) + 0.4 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph) + 0.18 * np.sin(4 * ph)
    core = np.tanh((vowel + 0.28 * noise) * 1.9) * np.exp(-t * 2.5) * _env(len(t), 0.008, 0.35)
    # Add quick slapback echoes
    out = core.copy()
    for delay_s, amp in [(0.22, 0.42), (0.44, 0.24), (0.68, 0.14)]:
        d = int(delay_s * SR)
        if d < len(out):
            out[d:] += core[:-d] * amp
    return np.tanh(out * 1.2)


def gen_faah_drop() -> np.ndarray:
    dur = 1.15
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    f = 580 * np.exp(-t * 2.9) + 95
    ph = 2 * np.pi * np.cumsum(f) / SR
    sig = 0.7 * np.sin(ph) + 0.38 * np.sin(2 * ph) + 0.2 * np.sin(3 * ph)
    return np.tanh(sig * 1.6) * _env(len(t), 0.008, 0.3)


def gen_goofy_boing() -> np.ndarray:
    dur = 0.95
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    f = 240 + 180 * np.sin(2 * np.pi * 8.5 * t) * np.exp(-t * 2.4)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.tanh((0.8 * np.sin(ph) + 0.25 * np.sin(2 * ph)) * 1.3) * np.exp(-t * 2.2) * _env(len(t), 0.005, 0.15)


# --- FART ---

def gen_fart_pop() -> np.ndarray:
    dur = 0.68
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    rng = np.random.default_rng(4)
    flutter = 24.0 + 10.0 * np.sin(2 * np.pi * 5.0 * t)
    mod = 0.55 + 0.45 * np.sign(np.sin(2 * np.pi * np.cumsum(flutter) / SR))
    f = 78.0 - 28.0 * (t / dur) + 14.0 * np.sin(2 * np.pi * 29.0 * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    buzz = 0.55 * np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph) + 0.15 * np.sin(4 * ph)
    return np.tanh((buzz * mod + rng.normal(0, 0.28, len(t)) * 0.25 * mod) * 2.1) * _env(len(t), 0.015, 0.14)


def gen_fart_squeak() -> np.ndarray:
    dur = 0.52
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    f = 195 + 140 * np.sin(np.pi * t / dur) + 22 * np.sin(2 * np.pi * 38 * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    mod = 0.6 + 0.4 * np.sin(2 * np.pi * 42 * t)
    return np.tanh((0.7 * np.sin(ph) + 0.35 * np.sin(2 * ph)) * mod * 1.9) * _env(len(t), 0.01, 0.12)


def gen_fart_bass_rip() -> np.ndarray:
    dur = 1.05
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    rng = np.random.default_rng(19)
    flutter = 17 + 8 * np.cos(2 * np.pi * 3.5 * t)
    mod = 0.48 + 0.52 * np.sign(np.sin(2 * np.pi * np.cumsum(flutter) / SR))
    f = 62 - 20 * (t / dur) + 9 * np.sin(2 * np.pi * 22 * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    buzz = 0.65 * np.sin(ph) + 0.42 * np.sin(2 * ph) + 0.28 * np.sin(3 * ph)
    noise = _smooth(rng.normal(0, 0.35, len(t)).astype(np.float32), 5)
    return np.tanh((buzz + noise * 0.45) * mod * 2.2) * _env(len(t), 0.02, 0.2)


# --- CRYING / SAD ---

def gen_sad_drop() -> np.ndarray:
    notes = [(0.00, 0.32, 293.66), (0.34, 0.32, 277.18), (0.68, 0.32, 261.63), (1.02, 0.85, 246.94)]
    out = np.zeros(int(SR * 1.95), dtype=np.float32)
    for i, (s, d, f0) in enumerate(notes):
        s_idx, bn = int(s * SR), int(d * SR)
        bt = np.linspace(0, d, bn, endpoint=False)
        freq = (f0 * (1.0 - 0.14 * (bt / d)) + 5.5 * np.sin(2 * np.pi * 6.5 * bt)) if i == 3 else (f0 + 3.0 * np.sin(2 * np.pi * 6.0 * bt))
        ph = 2 * np.pi * np.cumsum(freq) / SR
        brass = 0.6 * np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.20 * np.sin(3 * ph) + 0.10 * np.sin(4 * ph)
        out[s_idx:s_idx + bn] += brass * _env(bn, 0.03, 0.09 if i < 3 else 0.32)
    return np.tanh(out * 1.15)


def gen_cry_whimper() -> np.ndarray:
    dur = 1.55
    n = int(SR * dur)
    out = np.zeros(n, dtype=np.float32)
    for i, (s, d, f0) in enumerate([(0.0, 0.45, 520), (0.52, 0.46, 485), (1.04, 0.48, 430)]):
        i0, bn = int(s * SR), min(int(d * SR), n - int(s * SR))
        bt = np.linspace(0, d, bn, endpoint=False)
        f = f0 * (1 - 0.2 * bt / d) + 14 * np.sin(2 * np.pi * 7.5 * bt)
        ph = 2 * np.pi * np.cumsum(f) / SR
        sig = 0.65 * np.sin(ph) + 0.28 * np.sin(2 * ph)
        out[i0:i0 + bn] += sig * _env(bn, 0.05, 0.18)
    return np.tanh(out * 1.2)


def gen_sad_violin() -> np.ndarray:
    notes = [(0.0, 0.55, 392.0), (0.55, 0.55, 349.23), (1.1, 0.85, 329.63)]
    out = np.zeros(int(SR * 2.0), dtype=np.float32)
    for s, d, f0 in notes:
        i0, bn = int(s * SR), int(d * SR)
        bt = np.linspace(0, d, bn, endpoint=False)
        f = f0 + 4.5 * np.sin(2 * np.pi * 5.8 * bt)
        ph = 2 * np.pi * np.cumsum(f) / SR
        bow = 0.55 * np.sin(ph) + 0.30 * np.sin(2 * ph) + 0.18 * np.sin(3 * ph) + 0.10 * np.sin(4 * ph)
        out[i0:i0 + bn] += bow * _env(bn, 0.1, 0.22)
    return np.tanh(out * 1.1)


# --- MEMES ---

def gen_vine_boom() -> np.ndarray:
    dur = 1.65
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    freq = 92.0 * np.exp(-t * 2.2) + 34.0
    phase = 2 * np.pi * np.cumsum(freq) / SR
    sub = np.sin(phase) * np.exp(-t * 2.1)
    punch = np.sin(2 * np.pi * (140 * np.exp(-t * 18) + 45) * t) * np.exp(-t * 12)
    click = np.random.default_rng(2).normal(0, 0.35, len(t)) * np.exp(-t * 60)
    return np.tanh((sub * 1.7 + punch * 0.9 + click * 0.4) * 1.8) * _env(len(t), 0.002, 0.35)


def gen_error_buzz() -> np.ndarray:
    dur = 0.55
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    chord = np.sin(2 * np.pi * 190 * t) + 0.8 * np.sin(2 * np.pi * 202 * t) + 0.45 * np.sin(2 * np.pi * 380 * t)
    return np.tanh(chord * 1.4) * _env(len(t), 0.005, 0.08)


def gen_bonk_hit() -> np.ndarray:
    dur = 0.42
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    f = 340 * np.exp(-t * 11) + 170
    ph = 2 * np.pi * np.cumsum(f) / SR
    wood = np.sin(ph) * np.exp(-t * 9.5) + 0.35 * np.sin(2.4 * ph) * np.exp(-t * 16)
    return np.tanh(wood * 2.0) * _env(len(t), 0.002, 0.12)


# --- VOICE FX ---

def gen_robot_glitch() -> np.ndarray:
    dur = 0.9
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    carrier = np.sign(np.sin(2 * np.pi * (140 + 40 * np.sin(2 * np.pi * 12 * t)) * t))
    mod = np.sin(2 * np.pi * 45 * t)
    stutter = (np.sin(2 * np.pi * 14 * t) > -0.2).astype(np.float32)
    return _smooth(carrier * mod * stutter, 4) * _env(len(t), 0.01, 0.12)


def gen_chipmunk_squeak() -> np.ndarray:
    dur = 0.62
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    f = 880 + 420 * np.sin(2 * np.pi * 6 * t) * np.exp(-t * 1.5)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.tanh((0.7 * np.sin(ph) + 0.25 * np.sin(2 * ph)) * 1.3) * _env(len(t), 0.01, 0.16)


def gen_monster_growl() -> np.ndarray:
    dur = 1.25
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    rng = np.random.default_rng(27)
    f = 68 - 18 * t + 6 * np.sin(2 * np.pi * 14 * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    grit = _smooth(rng.normal(0, 0.45, len(t)).astype(np.float32), 6)
    return np.tanh((0.7 * np.sin(ph) + 0.4 * np.sin(2 * ph) + grit) * 2.1) * _env(len(t), 0.06, 0.28)


# --- IMPACT / TRANSITION ---

def gen_whoosh_cut() -> np.ndarray:
    dur = 0.45
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    noise = np.random.default_rng(5).normal(0, 1, len(t)).astype(np.float32)
    sweep = np.sin(2 * np.pi * np.cumsum(np.linspace(220, 1600, len(t))) / SR)
    return (0.85 * _smooth(noise, 11) + 0.15 * sweep * 0.35) * (np.sin(np.pi * t / dur) ** 2.1)


def gen_ding_idea() -> np.ndarray:
    dur = 0.95
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    bell = (
        1.0 * np.sin(2 * np.pi * 1568 * t) * np.exp(-t * 4.2)
        + 0.45 * np.sin(2 * np.pi * 3136 * t) * np.exp(-t * 6.5)
        + 0.25 * np.sin(2 * np.pi * 4704 * t) * np.exp(-t * 9.0)
    )
    return bell * _env(len(t), 0.002, 0.25)


def gen_bruh_thud() -> np.ndarray:
    dur = 0.55
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    freq = 165.0 * np.exp(-t * 9.0) + 52.0
    ph = 2 * np.pi * np.cumsum(freq) / SR
    return np.tanh((0.75 * np.sin(ph) + 0.28 * np.sin(2 * ph)) * np.exp(-t * 5.2) * 1.8) * _env(len(t), 0.004, 0.18)


VAULT_CATEGORIES = [
    {"id": "Laughing", "label": "Laughing", "emoji": "😂", "pixabay": "https://pixabay.com/sound-effects/search/laughing/"},
    {"id": "Faah", "label": "Faah", "emoji": "😱", "pixabay": "https://pixabay.com/sound-effects/search/fah/"},
    {"id": "Fart", "label": "Fart", "emoji": "💨", "pixabay": "https://pixabay.com/sound-effects/search/fart/"},
    {"id": "Shocking", "label": "Shocking", "emoji": "⚡", "pixabay": "https://pixabay.com/sound-effects/search/shock/"},
    {"id": "Crying", "label": "Crying", "emoji": "😭", "pixabay": "https://pixabay.com/sound-effects/search/crying/"},
    {"id": "Memes", "label": "Memes", "emoji": "🔥", "pixabay": "https://pixabay.com/sound-effects/search/memes/"},
    {"id": "VoiceFX", "label": "Voice FX", "emoji": "🤖", "pixabay": "https://pixabay.com/sound-effects/search/voice%20effect/"},
    {"id": "Impact", "label": "Impact", "emoji": "💥", "pixabay": "https://pixabay.com/sound-effects/search/whoosh/"},
    {"id": "Custom", "label": "Custom", "emoji": "⭐", "pixabay": "https://pixabay.com/sound-effects/"},
]

STARTER_SFX = [
    # Laughing
    ("laugh_pop", "Ha-Ha-Ha Laugh", "Laughing", gen_laugh_pop),
    ("giggle_snicker", "Giggle Snicker", "Laughing", gen_giggle_snicker),
    ("evil_laugh", "Evil Villain Laugh", "Laughing", gen_evil_laugh),
    # Faah
    ("faah_echo", "FAAAH! Echo Shout", "Faah", gen_faah_echo),
    ("faah_drop", "Faah Pitch Drop", "Faah", gen_faah_drop),
    ("goofy_boing", "Goofy Boing Slide", "Faah", gen_goofy_boing),
    # Fart
    ("fart_pop", "Faat Classic Buzz", "Fart", gen_fart_pop),
    ("fart_squeak", "Squeaky Toot", "Fart", gen_fart_squeak),
    ("fart_bass_rip", "Deep Bass Rip", "Fart", gen_fart_bass_rip),
    # Shocking
    ("haaa_gasp", "HAAA?! Shock Gasp", "Shocking", gen_haaa_gasp),
    ("dun_dun_dun", "Dun-Dun-DUN!", "Shocking", gen_dun_dun_dun),
    ("shock_alarm", "Plot Twist Siren", "Shocking", gen_shock_alarm),
    # Crying
    ("sad_drop", "Sad Trombone Wah", "Crying", gen_sad_drop),
    ("cry_whimper", "Sobbing Cry Burst", "Crying", gen_cry_whimper),
    ("sad_violin", "Dramatic Sad Violin", "Crying", gen_sad_violin),
    # Memes
    ("vine_boom", "Vine Boom Drop", "Memes", gen_vine_boom),
    ("error_buzz", "Error Glitch Buzz", "Memes", gen_error_buzz),
    ("bonk_hit", "Cartoon Bonk Hit", "Memes", gen_bonk_hit),
    # Voice FX
    ("robot_glitch", "Robot Voice Glitch", "VoiceFX", gen_robot_glitch),
    ("chipmunk_squeak", "Chipmunk Squeak", "VoiceFX", gen_chipmunk_squeak),
    ("monster_growl", "Deep Monster Growl", "VoiceFX", gen_monster_growl),
    # Impact
    ("whoosh_cut", "Whoosh Transition", "Impact", gen_whoosh_cut),
    ("ding_idea", "Ding Punchline", "Impact", gen_ding_idea),
    ("bruh_thud", "Deadpan Thud", "Impact", gen_bruh_thud),
]

LEGACY_TAG_MAP = {
    "Shock": "Shocking",
    "Laugh": "Laughing",
    "Comedy": "Memes",
    "Fail": "Crying",
    "Reaction": "Memes",
    "Transition": "Impact",
    "Recorded": "Custom",
}


def ensure_starter_sfx(sfx_dir: Path, meta_path: Path) -> list[dict]:
    sfx_dir.mkdir(parents=True, exist_ok=True)
    items: list[dict] = []
    if meta_path.exists():
        try:
            items = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            items = []

    starter_tag_by_id = {sid: tag for sid, _, tag, _ in STARTER_SFX}
    starter_name_by_id = {sid: name for sid, name, _, _ in STARTER_SFX}
    changed = False

    # Normalize existing tags into vault sections without touching user custom sounds!
    for item in items:
        if item["id"] in starter_tag_by_id:
            if item.get("tag") != starter_tag_by_id[item["id"]] or item.get("name") != starter_name_by_id[item["id"]]:
                item["tag"] = starter_tag_by_id[item["id"]]
                item["name"] = starter_name_by_id[item["id"]]
                changed = True
        elif item.get("tag") in LEGACY_TAG_MAP:
            item["tag"] = LEGACY_TAG_MAP[item["tag"]]
            changed = True

    existing_ids = {item["id"] for item in items}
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
        meta_path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    return items
