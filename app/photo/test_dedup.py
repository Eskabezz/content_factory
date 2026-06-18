# test_dedup.py — юнит-тесты Дедуп-стража (без сети, без секретов).
# Запуск:  python -m unittest photo.test_dedup   (из каталога app/)
#     или: python "<...>\app\photo\test_dedup.py"
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageDraw

from photo import dedup, store


def _grad(path, invert=False, seed=0):
    """Детерминированная картинка-градиент для тестов перцептивного хэша."""
    img = Image.new("RGB", (256, 256))
    px = img.load()
    for y in range(256):
        for x in range(256):
            v = (x + y + seed) % 256
            if invert:
                v = 255 - v
            px[x, y] = (v, (v * 2) % 256, (v * 3) % 256)
    img.save(path)
    return path


class TestHash(unittest.TestCase):
    def test_hamming_basic(self):
        self.assertEqual(dedup.hamming(0b1011, 0b1001), 1)
        self.assertEqual(dedup.hamming(0, 0), 0)
        self.assertEqual(dedup.hamming(0xFFFFFFFFFFFFFFFF, 0), 64)

    def test_dhash_is_64bit(self):
        d = tempfile.mkdtemp()
        p = _grad(os.path.join(d, "a.png"))
        h = dedup.dhash(p)
        self.assertIsInstance(h, int)
        self.assertTrue(0 <= h < (1 << 64))

    def test_dhash_identical_images_distance_zero(self):
        d = tempfile.mkdtemp()
        a = _grad(os.path.join(d, "a.png"))
        b = _grad(os.path.join(d, "b.png"))  # тот же контент, другой файл
        self.assertEqual(dedup.hamming(dedup.dhash(a), dedup.dhash(b)), 0)

    def test_dhash_different_images_large_distance(self):
        d = tempfile.mkdtemp()
        a = _grad(os.path.join(d, "a.png"))
        b = _grad(os.path.join(d, "b.png"), invert=True)
        self.assertGreater(dedup.hamming(dedup.dhash(a), dedup.dhash(b)), 10)

    def test_dhash_missing_file_returns_none(self):
        self.assertIsNone(dedup.dhash("nope_does_not_exist_zzz.png"))


class TestText(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(dedup.normalize_text("Привет, МИР!!!  ёжик"),
                         "привет мир ежик")

    def test_shingles(self):
        self.assertEqual(dedup.shingles("кот пес лев тигр", k=2),
                         {"кот пес", "пес лев", "лев тигр"})

    def test_shingles_strips_stopwords(self):
        # стоп-слова («и», «на») выкидываются — остаются только значимые
        self.assertEqual(dedup.shingles("кот и пес на крыше", k=2),
                         {"кот пес", "пес крыше"})

    def test_shingles_short_text_falls_back_to_tokens(self):
        self.assertEqual(dedup.shingles("слово", k=3), {"слово"})

    def test_jaccard(self):
        self.assertEqual(dedup.jaccard({1, 2, 3}, {1, 2, 3}), 1.0)
        self.assertEqual(dedup.jaccard({1, 2}, {3, 4}), 0.0)
        self.assertAlmostEqual(dedup.jaccard({1, 2, 3, 4}, {1, 2}), 0.5)
        self.assertEqual(dedup.jaccard(set(), set()), 0.0)

    def test_text_signature_jsonable_list(self):
        sig = dedup.text_signature("борщ со сметаной и зеленью")
        self.assertIsInstance(sig, list)
        self.assertTrue(all(isinstance(x, str) for x in sig))


class TestDuplicateMatchers(unittest.TestCase):
    def test_image_duplicate_finds_near(self):
        cands = [("old1", 0b1010), ("old2", 0xFFFF)]
        hit = dedup.image_duplicate(0b1011, cands, max_dist=2)
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0], "old1")

    def test_image_duplicate_none_when_far(self):
        cands = [("old1", 0x0F0F0F0F0F0F0F0F)]
        self.assertIsNone(dedup.image_duplicate(0xF0F0F0F0F0F0F0F0, cands, max_dist=4))

    def test_text_duplicate_finds_similar(self):
        a = dedup.text_signature("как ставить личные границы с родителями")
        b = dedup.text_signature("как ставить личные границы с родителями сегодня")
        hit = dedup.text_duplicate(a, [("old", b)], min_sim=0.5)
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0], "old")

    def test_text_duplicate_none_when_different(self):
        a = dedup.text_signature("рецепт борща с говядиной")
        b = dedup.text_signature("медитация на каждый день для спокойствия")
        self.assertIsNone(dedup.text_duplicate(a, [("old", b)], min_sim=0.6))


class TestStoreAndFind(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        store.DATA_DIR = self.d
        store.DB_PATH = os.path.join(self.d, "photo.db")
        store.MEDIA_DIR = os.path.join(self.d, "media")
        store.init_db()

    def test_remember_and_find_text_duplicate(self):
        sig = dedup.text_signature("как ставить границы с близкими людьми")
        store.add_content_sig("c1", "psy_ru", "psychology", None, sig)
        # почти тот же текст в том же канале → дубль
        cand = dedup.text_signature("как ставить границы с близкими людьми и не виноватиться")
        dup = dedup.find_duplicate("psy_ru", "psychology", None, cand,
                                   c={"photo": {"dedup": {"text_jaccard_min": 0.5}}})
        self.assertIsNotNone(dup)
        self.assertEqual(dup["dup_of"], "c1")

    def test_high_bit_phash_roundtrips(self):
        # dHash беззнаковый 64-битный; со старшим битом не должен ронять SQLite
        big = (1 << 64) - 1            # все 64 бита = 1
        store.add_content_sig("c1", "psy_ru", "psychology", big, [])
        rows = store.recent_content_sigs(channel="psy_ru")
        self.assertEqual(rows[0]["phash"], big)

    def test_find_image_duplicate_with_high_bit_phash(self):
        big = (1 << 64) - 2            # отличается от big-1 на 1 бит
        store.add_content_sig("c1", "psy_ru", "psychology", (1 << 64) - 1, [])
        dup = dedup.find_duplicate("psy_ru", "psychology", big, [],
                                   c={"photo": {"dedup": {"image_hamming_max": 2}}})
        self.assertIsNotNone(dup)
        self.assertEqual(dup["by"], "image")

    def test_find_scopes_to_channel(self):
        sig = dedup.text_signature("один и тот же текст про границы")
        store.add_content_sig("c1", "psy_ru", "psychology", None, sig)
        # другой канал — не должен находить дубль
        dup = dedup.find_duplicate("recipes_ru", "recipes", None, sig,
                                   c={"photo": {"dedup": {"text_jaccard_min": 0.3}}})
        self.assertIsNone(dup)


if __name__ == "__main__":
    unittest.main(verbosity=2)
