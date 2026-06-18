# test_video.py — юнит-тесты видео-движка (без сети, без ffmpeg, без Groq-ключа).
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from video import groq_transcribe as gt
from video import utils as vu


class TestGroqToWhisper(unittest.TestCase):
    def test_top_level_words(self):
        # Groq verbose_json с timestamp_granularities=["word"] кладёт слова в top-level "words"
        groq = {
            "task": "transcribe", "language": "russian", "text": "привет мир",
            "segments": [{"id": 0, "start": 0.0, "end": 1.2, "text": "привет мир"}],
            "words": [
                {"word": "привет", "start": 0.0, "end": 0.6},
                {"word": "мир", "start": 0.6, "end": 1.2},
            ],
        }
        out = gt.to_whisper_json(groq)
        self.assertEqual(out["language"], "russian")
        self.assertEqual(len(out["segments"]), 1)
        ws = out["segments"][0]["words"]
        self.assertEqual([w["word"] for w in ws], ["привет", "мир"])
        self.assertEqual(ws[0]["start"], 0.0)
        self.assertEqual(ws[-1]["end"], 1.2)
        # сегмент покрывает весь диапазон слов
        self.assertEqual(out["segments"][0]["start"], 0.0)
        self.assertEqual(out["segments"][0]["end"], 1.2)

    def test_nested_segment_words_fallback(self):
        # если слов нет на верхнем уровне, берём из segments[].words[]
        groq = {"language": "ru", "text": "да",
                "segments": [{"start": 0.0, "end": 0.5, "text": "да",
                              "words": [{"word": "да", "start": 0.0, "end": 0.5}]}]}
        out = gt.to_whisper_json(groq)
        self.assertEqual(len(out["segments"][0]["words"]), 1)
        self.assertEqual(out["segments"][0]["words"][0]["word"], "да")

    def test_consumed_by_make_subs(self):
        # ключевая проверка: формат реально едят load_words() из make_subs
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        groq = {"language": "ru", "text": "привет мир",
                "words": [{"word": "привет", "start": 0.0, "end": 0.6},
                          {"word": "мир", "start": 0.6, "end": 1.2}]}
        out = gt.to_whisper_json(groq)
        import json, tempfile
        p = os.path.join(tempfile.mkdtemp(), "t.json")
        json.dump(out, open(p, "w", encoding="utf-8"), ensure_ascii=False)
        import make_subs
        words = make_subs.load_words(p)
        self.assertEqual([w["text"] for w in words], ["привет", "мир"])

    def test_empty_words(self):
        out = gt.to_whisper_json({"language": "ru", "text": "", "words": []})
        self.assertEqual(out["segments"][0]["words"], [])


class TestEncoder(unittest.TestCase):
    def test_windows_uses_nvenc(self):
        args = vu.get_encoder_args(os_name="nt")
        self.assertIn("h264_nvenc", args)

    def test_linux_uses_libx264(self):
        args = vu.get_encoder_args(os_name="posix")
        self.assertIn("libx264", args)
        self.assertNotIn("h264_nvenc", args)

    def test_cfg_override(self):
        # явный энкодер из конфига перекрывает авто-выбор
        args = vu.get_encoder_args(os_name="nt", cfg_encoder="libx264")
        self.assertIn("libx264", args)
        self.assertNotIn("h264_nvenc", args)


if __name__ == "__main__":
    unittest.main(verbosity=2)
