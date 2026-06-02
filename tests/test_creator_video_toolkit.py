import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from creator_video_toolkit import build_voice_segments, clean_fillers, clean_srt_text, format_timestamp


class CreatorVideoToolkitTest(unittest.TestCase):
    def test_format_timestamp(self):
        self.assertEqual(format_timestamp(62.345), "00:01:02,345")

    def test_build_voice_segments(self):
        silences = [{"start": 1.0, "end": 2.0}, {"start": 4.0, "end": 5.0}]
        segments = build_voice_segments(silences, 6.0, padding=0.1)
        self.assertEqual(segments[0], {"start": 0.0, "end": 1.1})
        self.assertEqual(segments[1], {"start": 1.9, "end": 4.1})
        self.assertEqual(segments[2], {"start": 4.9, "end": 6.0})

    def test_clean_fillers(self):
        self.assertEqual(clean_fillers("えっと、今日はテストです。"), "今日はテストです。")

    def test_clean_srt_text_preserves_timing(self):
        source = "1\n00:00:00,000 --> 00:00:01,000\nあの、こんにちは\n"
        cleaned = clean_srt_text(source)
        self.assertIn("00:00:00,000 --> 00:00:01,000", cleaned)
        self.assertIn("こんにちは", cleaned)
        self.assertNotIn("あの", cleaned)


if __name__ == "__main__":
    unittest.main()

