# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from turing_rotator.imaging import (
    PresetImageError,
    centered_crop_box,
    decode_preset_frame,
    display_size,
    render_crop,
    validate_preset_image,
)


class ImagingTests(unittest.TestCase):
    def test_display_sizes(self):
        self.assertEqual(display_size("portrait"), (320, 480))
        self.assertEqual(display_size("landscape"), (480, 320))
        self.assertEqual(display_size("unknown"), (320, 480))

    def test_centered_crop_box_has_display_aspect_ratio(self):
        box = centered_crop_box((1000, 1000), "portrait")
        width = box[2] - box[0]
        height = box[3] - box[1]
        self.assertAlmostEqual(width / height, 320 / 480, places=2)

    def test_render_crop_returns_display_size(self):
        image = Image.new("RGB", (640, 480), "red")
        result = render_crop(image, (0, 0, 640, 480), "landscape")
        self.assertEqual(result.size, (480, 320))
        self.assertEqual(result.mode, "RGB")

    def test_validate_missing_corrupt_and_wrong_size(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            missing = root / "missing.png"
            self.assertEqual(validate_preset_image(missing, "portrait"), "图片文件不存在。")

            corrupt = root / "corrupt.png"
            corrupt.write_bytes(b"not a png")
            self.assertTrue(validate_preset_image(corrupt, "portrait").startswith("图片无法读取："))

            wrong = root / "wrong.png"
            Image.new("RGB", (10, 10), "blue").save(wrong)
            self.assertTrue(validate_preset_image(wrong, "portrait").startswith("图片尺寸为"))

            valid = root / "valid.png"
            Image.new("RGB", (320, 480), "green").save(valid)
            self.assertIsNone(validate_preset_image(valid, "portrait"))
            self.assertEqual(validate_preset_image(valid, "bad"), "显示方向无效。")

    def test_decode_rejects_wrong_size(self):
        with tempfile.TemporaryDirectory() as temp:
            image_path = Path(temp) / "small.png"
            Image.new("RGB", (10, 10), "blue").save(image_path)
            with self.assertRaises(PresetImageError):
                decode_preset_frame(image_path, "portrait")


if __name__ == "__main__":
    unittest.main()
