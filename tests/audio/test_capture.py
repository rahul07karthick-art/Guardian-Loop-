import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

from backend.audio.capture import (float_to_pcm16_bytes, iter_chunks, load_wav, normalize,
                                   pcm16_bytes_to_float, resample)
from audio_test_helpers import SAMPLES


class CaptureTests(unittest.TestCase):
    def test_resample_length_and_tone(self):
        sr = 44_100
        x = np.sin(2 * np.pi * 440 * np.arange(sr) / sr).astype(np.float32)
        y = resample(x, sr, 16_000)
        self.assertEqual(len(y), 16_000)
        peak_hz = np.argmax(np.abs(np.fft.rfft(y))) * 16_000 / len(y)
        self.assertLess(abs(peak_hz - 440), 2)

    def test_normalize_removes_dc_and_sets_peak(self):
        x = (0.1 * np.sin(np.linspace(0, 50, 8000)) + 0.3).astype(np.float32)
        y = normalize(x)
        self.assertLess(abs(float(np.mean(y))), 1e-3)
        self.assertLess(abs(float(np.max(np.abs(y))) - 0.9), 0.01)

    def test_normalize_does_not_amplify_near_silence_wildly(self):
        noise = 1e-4 * np.random.default_rng(0).standard_normal(1000).astype(np.float32)
        self.assertLessEqual(float(np.max(np.abs(normalize(noise)))), 0.01)

    def test_pcm16_roundtrip(self):
        x = np.linspace(-0.5, 0.5, 1600, dtype=np.float32)
        self.assertTrue(np.allclose(x, pcm16_bytes_to_float(float_to_pcm16_bytes(x)), atol=1e-4))

    def test_pcm16_stereo_and_8k_input(self):
        stereo = np.stack([np.ones(800), -np.ones(800)], axis=1).reshape(-1) * 0.25
        y = pcm16_bytes_to_float(float_to_pcm16_bytes(stereo), sample_rate=8000, channels=2)
        self.assertEqual(len(y), 1600)
        self.assertLess(float(np.max(np.abs(y))), 0.01)

    def test_odd_byte_count_is_tolerated(self):
        self.assertEqual(len(pcm16_bytes_to_float(b"\x01\x00\x02")), 1)

    def test_load_wav_any_rate_to_16k_mono(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.wav"
            sf.write(p, np.random.default_rng(1).uniform(-0.2, 0.2, (22_050, 2)), 22_050)
            clip = load_wav(p)
        self.assertEqual(clip.sample_rate, 16_000)
        self.assertEqual(clip.samples.ndim, 1)
        self.assertLessEqual(abs(len(clip.samples) - 16_000), 1)
        self.assertEqual(clip.channels.shape[0], 2)

    def test_stereo_demo_keeps_channels(self):
        clip = load_wav(SAMPLES / "scam_otp_en_stereo.wav")
        self.assertIsNotNone(clip.channels)
        self.assertEqual(clip.channels.shape[0], 2)

    def test_iter_chunks_covers_everything(self):
        x = np.arange(16_050, dtype=np.float32)
        self.assertEqual(sum(len(c) for c in iter_chunks(x, 0.1)), len(x))


if __name__ == "__main__":
    unittest.main()
