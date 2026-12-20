# SPDX-License-Identifier: GPL-3.0-or-later
import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from turing_rotator.cache import FrameCache
from turing_rotator.imaging import PresetImageError
from turing_rotator.models import ImagePreset


class FrameCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.preset = ImagePreset(
            identifier="one",
            name="One",
            source="source.png",
            filename="one.png",
            orientation="portrait",
        )
        self.image_path = self.root / self.preset.filename
        Image.new("RGB", (320, 480), (1, 2, 3)).save(self.image_path)

    def tearDown(self):
        self.temp.cleanup()

    def test_cache_hit_and_file_change_invalidation(self):
        cache = FrameCache(max_bytes=1024 * 1024)
        first = cache.get_or_load(self.preset, self.image_path)
        second = cache.get_or_load(self.preset, self.image_path)
        self.assertIs(first, second)
        self.assertEqual(cache.stats.hits, 1)
        self.assertEqual(cache.stats.misses, 1)

        old_stat = self.image_path.stat()
        Image.new("RGB", (320, 480), (9, 8, 7)).save(self.image_path)
        os.utime(
            self.image_path,
            ns=(old_stat.st_atime_ns + 5_000_000_000, old_stat.st_mtime_ns + 5_000_000_000),
        )
        third = cache.get_or_load(self.preset, self.image_path)
        self.assertIsNot(third, first)
        self.assertEqual(third.getpixel((0, 0)), (9, 8, 7))
        self.assertEqual(cache.stats.misses, 2)

    def test_eviction_respects_byte_budget(self):
        second_preset = ImagePreset(
            identifier="two",
            name="Two",
            source="source.png",
            filename="two.png",
            orientation="portrait",
        )
        second_path = self.root / second_preset.filename
        Image.new("RGB", (320, 480), (4, 5, 6)).save(second_path)
        frame_bytes = 320 * 480 * 3
        cache = FrameCache(max_bytes=frame_bytes + 1)
        cache.get_or_load(self.preset, self.image_path)
        cache.get_or_load(second_preset, second_path)
        self.assertEqual(cache.stats.evictions, 1)
        cache.get_or_load(self.preset, self.image_path)
        self.assertEqual(cache.stats.misses, 3)

    def test_oversized_frame_is_not_retained(self):
        frame_bytes = 320 * 480 * 3
        cache = FrameCache(max_bytes=frame_bytes - 1)
        cache.get_or_load(self.preset, self.image_path)
        cache.get_or_load(self.preset, self.image_path)
        self.assertEqual(cache.stats.hits, 0)
        self.assertEqual(cache.stats.misses, 2)

    def test_missing_or_bad_file_raises(self):
        cache = FrameCache()
        self.image_path.unlink()
        with self.assertRaises(PresetImageError):
            cache.get_or_load(self.preset, self.image_path)


if __name__ == "__main__":
    unittest.main()
