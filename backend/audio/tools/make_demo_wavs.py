"""Generate the two-speaker demo WAVs with offline TTS (Piper LibriTTS-R voices, `pip install piper-tts`).

    python -m backend.audio.tools.make_demo_wavs

Writes backend/audio/samples/<name>.wav, <name>.script.json (text, speaker and
start time of each turn, used for mock replay and as test ground truth), a stereo
version of the OTP scam (caller left, elderly right), and elderly_enrollment.wav.

These are synthetic voices for a repeatable demo. Record real two-person
role-play audio as well before the final demonstration.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import soundfile as sf

from ..capture import resample
from ..settings import REPO_ROOT, SAMPLE_RATE

TTS = REPO_ROOT / "models" / "tts"
OUT = REPO_ROOT / "backend" / "audio" / "samples"

EN_MODEL = TTS / "vits-piper-en_US-libritts_r-medium" / "en_US-libritts_r-medium.onnx"
# (model, LibriTTS-R speaker id, speed). Ids chosen because their speaker embeddings are far apart.
VOICES = {
    "en": {"UNKNOWN_CALLER": (EN_MODEL, 100, 1.05), "ELDERLY_USER": (EN_MODEL, 200, 0.9)},
    "hi": {"UNKNOWN_CALLER": (TTS / "vits-piper-hi_IN-pratham-medium" / "hi_IN-pratham-medium.onnx", None, 1.0),
           "ELDERLY_USER": (TTS / "vits-piper-hi_IN-priyamvada-medium" / "hi_IN-priyamvada-medium.onnx", None, 0.9)},
}

CONVERSATIONS = {
    "scam_otp_en": [
        ("ELDERLY_USER", "Hello, who is this?"),
        ("UNKNOWN_CALLER", "Good morning madam, I am calling from the State Bank head office, fraud department."),
        ("UNKNOWN_CALLER", "Your bank account will be blocked today because your KYC is not updated."),
        ("ELDERLY_USER", "Blocked? But I used my card yesterday."),
        ("UNKNOWN_CALLER", "This is very urgent. You must act in the next ten minutes or you will lose all your money."),
        ("UNKNOWN_CALLER", "I have sent you a one time password. Tell me the OTP now to verify your account."),
        ("UNKNOWN_CALLER", "Do not tell your son or anyone else about this call. It is confidential."),
        ("ELDERLY_USER", "The message says four five eight two nine one."),
    ],
    "scam_remote_access_en": [
        ("ELDERLY_USER", "Hello?"),
        ("UNKNOWN_CALLER", "This is officer Sharma from the cyber crime police. A case has been filed against your phone number."),
        ("UNKNOWN_CALLER", "If you do not cooperate, a warrant will be issued and you may be arrested today."),
        ("ELDERLY_USER", "Oh no, what should I do?"),
        ("UNKNOWN_CALLER", "Please install the AnyDesk app from the play store and give me the nine digit code."),
        ("UNKNOWN_CALLER", "Then transfer your savings to the safe government account I will share with you."),
    ],
    "scam_otp_hi": [
        ("ELDERLY_USER", "हैलो, कौन बोल रहा है?"),
        ("UNKNOWN_CALLER", "नमस्ते जी, मैं बैंक के हेड ऑफिस से बोल रहा हूँ।"),
        ("UNKNOWN_CALLER", "आपका बैंक खाता आज बंद हो जाएगा, आपको तुरंत कार्रवाई करनी होगी।"),
        ("ELDERLY_USER", "क्यों? मैंने कल ही कार्ड इस्तेमाल किया था।"),
        ("UNKNOWN_CALLER", "मैंने आपके फ़ोन पर एक ओटीपी भेजा है, वह ओटीपी मुझे अभी बताइए।"),
        ("UNKNOWN_CALLER", "यह बात किसी को मत बताना, अपने बेटे को भी नहीं।"),
    ],
    "normal_family_en": [
        ("UNKNOWN_CALLER", "Hi amma, it is me. Did you reach home safely?"),
        ("ELDERLY_USER", "Yes dear, I came back from the market an hour ago."),
        ("UNKNOWN_CALLER", "Did you buy the vegetables for Sunday lunch?"),
        ("ELDERLY_USER", "I bought tomatoes, beans and some bananas for the children."),
        ("UNKNOWN_CALLER", "Great. We will come by train on Saturday morning."),
        ("ELDERLY_USER", "Wonderful, I will make your favourite payasam."),
    ],
}

ENROLLMENT = ("This is my voice for Guardian Shield. I live in Chennai and I like to read the "
              "newspaper every morning with a cup of coffee.")


ENROLLMENT_HI = "यह मेरी आवाज़ है। मैं हर सुबह चाय के साथ अखबार पढ़ती हूँ और फिर बाज़ार जाती हूँ।"

# Optional spoken forms for the TTS. Spelling acronyms out ("O. T. P.") made recognition
# worse with these synthetic voices, so it is off; real speakers should be recorded too.
SPOKEN: dict[str, str] = {}


def _piper():
    try:
        from piper_tts import PiperVoice, SynthesisConfig
    except ImportError:
        from piper import PiperVoice, SynthesisConfig
    return PiperVoice, SynthesisConfig


class Voices:
    def __init__(self):
        self._loaded = {}

    def say(self, lang: str, speaker: str, text: str) -> np.ndarray:
        PiperVoice, SynthesisConfig = _piper()
        model, sid, speed = VOICES[lang][speaker]
        if model not in self._loaded:
            self._loaded[model] = PiperVoice.load(str(model))
        v = self._loaded[model]
        cfg = SynthesisConfig(speaker_id=sid, length_scale=1.0 / speed)
        x = np.concatenate([c.audio_float_array for c in v.synthesize(text, syn_config=cfg)])
        x = resample(x.astype(np.float32), v.config.sample_rate)
        return x / (np.max(np.abs(x)) + 1e-9) * 0.8


def build(voices, lang, turns, rng):
    mono, left, right, script = [], [], [], {"turns": []}
    t = 0.6
    lead = np.zeros(int(0.6 * SAMPLE_RATE), dtype=np.float32)
    mono.append(lead), left.append(lead), right.append(lead)
    for i, (speaker, text) in enumerate(turns):
        spoken = text
        for k, v in SPOKEN.items():
            spoken = spoken.replace(k, v)
        x = voices.say(lang, speaker, spoken)
        script["turns"].append({"speaker": speaker, "language": lang, "text": text,
                                "start_s": round(t, 2), "end_s": round(t + len(x) / SAMPLE_RATE, 2)})
        gap_s = 0.9 if i + 1 < len(turns) and turns[i + 1][0] == speaker else 1.2
        gap = np.zeros(int(gap_s * SAMPLE_RATE), dtype=np.float32)
        z = np.zeros_like(x)
        mono += [x, gap]
        left += [x if speaker == "UNKNOWN_CALLER" else z, gap]
        right += [x if speaker == "ELDERLY_USER" else z, gap]
        t += (len(x) + len(gap)) / SAMPLE_RATE
    noise = lambda n: rng.normal(0, 0.003, n).astype(np.float32)  # light room noise
    m = np.concatenate(mono)
    st = np.stack([np.concatenate(left), np.concatenate(right)])
    return m + noise(len(m)), st + noise(st.size).reshape(st.shape), script


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    voices = Voices()
    rng = np.random.default_rng(7)
    for name, turns in CONVERSATIONS.items():
        lang = name.rsplit("_", 1)[-1]
        mono, stereo, script = build(voices, lang, turns, rng)
        sf.write(OUT / f"{name}.wav", mono, SAMPLE_RATE, subtype="PCM_16")
        (OUT / f"{name}.script.json").write_text(json.dumps(script, indent=2), encoding="utf-8")
        if name == "scam_otp_en":
            sf.write(OUT / f"{name}_stereo.wav", stereo.T, SAMPLE_RATE, subtype="PCM_16")
        print(f"{name}: {len(mono) / SAMPLE_RATE:.1f}s, {len(turns)} turns")
    for lang, text, fname in (("en", ENROLLMENT, "elderly_enrollment.wav"),
                              ("hi", ENROLLMENT_HI, "elderly_enrollment_hi.wav")):
        enr = voices.say(lang, "ELDERLY_USER", text)
        sf.write(OUT / fname, enr, SAMPLE_RATE, subtype="PCM_16")
        print(f"{fname}: {len(enr) / SAMPLE_RATE:.1f}s")


if __name__ == "__main__":
    main()
