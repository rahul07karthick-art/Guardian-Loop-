"""Real-model tests (Silero VAD, Whisper, speaker embeddings). Skipped when models are missing."""

import unittest

from audio_test_helpers import HAVE_SMALL, NO_MODELS_REASON, SAMPLES, load_script, speech_available

KEYWORDS = {
    "scam_otp_en": ["bank", "blocked", "urgent", "password", "son", "confidential"],
    "scam_remote_access_en": ["police", "warrant", "arrested", "play store", "transfer", "account"],
    "normal_family_en": ["market", "vegetable", "train", "saturday"],
}


@unittest.skipUnless(speech_available(), NO_MODELS_REASON)
class RealModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from backend.audio.audio_streamer import SpeechEngine
        from backend.audio.settings import AudioSettings
        cls.engine = SpeechEngine(AudioSettings())

    def run_file(self, name, enrollment="elderly_enrollment.wav", partials=False):
        from backend.audio.audio_streamer import AudioSession
        from backend.audio.capture import iter_chunks, load_wav
        self.engine.speakers.enrolled.clear()
        self.engine.speakers.enroll("ELDERLY_USER", load_wav(SAMPLES / enrollment).samples)
        clip = load_wav(SAMPLES / f"{name}.wav")
        session = AudioSession(self.engine, name, emit_partials=partials)
        events, step = [], 1600
        for i, chunk in enumerate(iter_chunks(clip.samples, 0.1)):
            ch = clip.channels[:, i * step:(i + 1) * step] if clip.channels is not None else None
            events += session.process_chunk(chunk, ch)
        events += session.close()
        return [e for e in events if e["is_final"]], events

    def test_silero_finds_each_turn(self):
        from backend.audio.capture import load_wav
        from backend.audio.settings import AudioSettings
        from backend.audio.vad import split_segments
        for name in KEYWORDS:
            with self.subTest(name=name):
                script = load_script(name)
                segs = split_segments(load_wav(SAMPLES / f"{name}.wav").samples, AudioSettings())
                self.assertEqual(len(segs), len(script["turns"]))
                for seg, turn in zip(segs, script["turns"]):
                    self.assertLess(abs(seg.start_s - turn["start_s"]), 0.5)

    def test_speaker_labels_match_script(self):
        for name in ["scam_otp_en", "scam_otp_en_stereo", "scam_remote_access_en", "normal_family_en"]:
            with self.subTest(name=name):
                script = load_script(name.replace("_stereo", ""))
                finals, _ = self.run_file(name)
                self.assertEqual([e["speaker"] for e in finals], [t["speaker"] for t in script["turns"]])

    def test_english_transcripts_keep_scam_keywords(self):
        for name, words in KEYWORDS.items():
            with self.subTest(name=name):
                finals, _ = self.run_file(name)
                text = " ".join(e["text"].lower() for e in finals)
                self.assertEqual([k for k in words if k not in text], [], text)
                self.assertTrue(all(e["language"] == "en" for e in finals))

    def test_digits_spoken_by_elderly_come_through_for_redaction(self):
        finals, _ = self.run_file("scam_otp_en")
        self.assertTrue(any("458291" in e["text"].replace(" ", "").replace("-", "") for e in finals))

    def test_partials_are_emitted_and_sequence_increases(self):
        finals, events = self.run_file("scam_otp_en", partials=True)
        self.assertTrue(any(not e["is_final"] for e in events))
        self.assertEqual(len(finals), len(load_script("scam_otp_en")["turns"]))
        self.assertEqual([e["sequence"] for e in events], list(range(1, len(events) + 1)))

    @unittest.skipUnless(HAVE_SMALL, "Whisper small not downloaded (download_models --with-small)")
    def test_hindi_detected_and_devanagari_output(self):
        finals, _ = self.run_file("scam_otp_hi", enrollment="elderly_enrollment_hi.wav")
        script = load_script("scam_otp_hi")
        self.assertEqual(len(finals), len(script["turns"]))
        self.assertGreaterEqual(sum(e["language"] == "hi" for e in finals), len(finals) - 1)
        self.assertIn("खाता", " ".join(e["text"] for e in finals))
        self.assertEqual([e["speaker"] for e in finals], [t["speaker"] for t in script["turns"]])


if __name__ == "__main__":
    unittest.main()
