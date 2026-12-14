"""Pipeline behaviour with no model files (mock ASR + energy VAD)."""

import unittest

import numpy as np

from backend.audio.audio_streamer import AudioSession, SpeechEngine
from backend.audio.capture import float_to_pcm16_bytes, iter_chunks, load_wav
from audio_test_helpers import SAMPLES, load_script, mock_settings


def run(name, chunk_s=0.1, partials=True):
    script = load_script(name)
    engine = SpeechEngine(mock_settings(), mock_script=script)
    got = []
    session = AudioSession(engine, "test_session", on_event=got.append, emit_partials=partials)
    for chunk in iter_chunks(load_wav(SAMPLES / f"{name}.wav").samples, chunk_s):
        session.process_chunk(chunk)
    session.close()
    return script, got, session


class MockStreamerTests(unittest.TestCase):
    def test_one_final_per_turn_with_script_text_and_speaker(self):
        script, events, _ = run("scam_otp_en")
        finals = [e for e in events if e["is_final"]]
        self.assertEqual([e["text"] for e in finals], [t["text"] for t in script["turns"]])
        self.assertEqual([e["speaker"] for e in finals], [t["speaker"] for t in script["turns"]])

    def test_sequence_strictly_increases_over_partials_and_finals(self):
        _, events, _ = run("scam_otp_en")
        self.assertTrue(any(not e["is_final"] for e in events), "long turns should produce partials")
        self.assertEqual([e["sequence"] for e in events], list(range(1, len(events) + 1)))

    def test_partials_share_the_turn_timestamp_of_their_final(self):
        _, events, _ = run("scam_otp_en")
        pending = []
        for e in events:
            if e["is_final"]:
                self.assertTrue(all(p["timestamp"] == e["timestamp"] for p in pending))
                pending = []
            else:
                pending.append(e)
        self.assertEqual(pending, [])

    def test_timestamps_never_go_backwards(self):
        _, events, _ = run("normal_family_en", partials=False)
        ts = [e["timestamp"] for e in events]
        self.assertEqual(ts, sorted(ts))

    def test_chunk_size_does_not_change_turns(self):
        _, a, _ = run("normal_family_en", chunk_s=0.02, partials=False)
        _, b, _ = run("normal_family_en", chunk_s=0.37, partials=False)
        self.assertEqual([e["text"] for e in a], [e["text"] for e in b])

    def test_close_clears_audio_from_memory(self):
        _, _, session = run("normal_family_en")
        self.assertTrue(session.closed)
        self.assertEqual(len(session._hist), 0)
        self.assertIsNone(session._hist_ch)

    def test_silence_produces_no_events(self):
        engine = SpeechEngine(mock_settings(), mock_script={"turns": []})
        s = AudioSession(engine, "quiet")
        self.assertEqual(s.process_chunk(np.zeros(16_000 * 3, dtype=np.float32)), [])
        self.assertEqual(s.close(), [])

    def test_required_interfaces_accept_pcm_bytes(self):
        import backend.audio as audio
        audio._engine = None
        engine = audio.load_speech_model("en", settings=mock_settings())
        engine.recognizer.turns = load_script("normal_family_en")["turns"]
        pcm = float_to_pcm16_bytes(load_wav(SAMPLES / "normal_family_en.wav").samples)
        events = []
        for i in range(0, len(pcm), 3200):
            events += audio.process_audio_chunk(pcm[i:i + 3200], session_id="iface")
        events += audio.end_session()
        self.assertEqual(sum(e["is_final"] for e in events), 6)
        self.assertIsInstance(audio.detect_language(pcm[:32000]), str)
        self.assertEqual(audio.identify_speaker(pcm[:32000]), "UNKNOWN")  # no embeddings in mock mode
        self.assertEqual(set(audio.transcribe(pcm[:32000], language="en")), {"text", "language", "confidence"})
        audio._engine = None


if __name__ == "__main__":
    unittest.main()
