import unittest

from backend.audio.language_detector import detect_language_from_text
from backend.audio.speech_recognizer import clean_text, estimate_confidence


class LanguageTests(unittest.TestCase):
    def test_script_detection(self):
        cases = [
            ("Your bank account will be blocked", "en"),
            ("आपका बैंक खाता बंद हो जाएगा", "hi"),
            ("உங்கள் வங்கி கணக்கு முடக்கப்படும்", "ta"),
            ("Please tell me OTP உடனே சொல்லுங்கள்", "mixed"),
            ("मुझे OTP बताइए", "hi"),  # one borrowed acronym does not make a turn mixed
            ("12345 ...", "unknown"),
        ]
        for text, lang in cases:
            with self.subTest(text=text):
                self.assertEqual(detect_language_from_text(text), lang)


class TextCleanupTests(unittest.TestCase):
    def test_repetition_loops_collapse_in_any_script(self):
        self.assertEqual(clean_text("आदा आदा आदा आदा आदा"), "आदा")
        self.assertEqual(clean_text("tell me tell me tell me the code"), "tell me the code")

    def test_silence_hallucination_dropped(self):
        self.assertEqual(clean_text("Thank you."), "")

    def test_confidence_heuristic(self):
        self.assertEqual(estimate_confidence("", 2.0), 0.0)
        self.assertLess(estimate_confidence("आदा आदा आदा आदा आदा", 2.0), 0.6)
        self.assertGreater(estimate_confidence("I have sent you the code", 2.0), 0.9)


if __name__ == "__main__":
    unittest.main()
