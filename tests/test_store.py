# SPDX-License-Identifier: GPL-3.0-or-later
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from turing_rotator.models import PresetGroup
from turing_rotator.store import PresetStore, default_settings


class PresetStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = PresetStore(self.root)
        self.images = self.root / "images"
        self.images.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.temp.cleanup()

    def write_image(self, filename, size=(320, 480), color="red"):
        path = self.images / filename
        Image.new("RGB", size, color).save(path)
        return path

    def write_document(self, document):
        (self.root / "presets.json").write_text(
            json.dumps(document, ensure_ascii=False),
            encoding="utf-8",
        )

    def preset_entry(self, identifier, filename, orientation="portrait", source="source.png"):
        return {
            "identifier": identifier,
            "name": identifier,
            "source": source,
            "filename": filename,
            "orientation": orientation,
        }

    def test_missing_file_returns_empty_with_defaults(self):
        self.assertEqual(self.store.load(), [])
        self.assertEqual(self.store.settings, default_settings())

    def test_add_saves_settings_groups_and_does_not_persist_health(self):
        self.store.add(
            [],
            "First",
            Path("source.png"),
            Image.new("RGB", (320, 480), "blue"),
            "portrait",
        )
        preset = self.store.load()[0]
        group = PresetGroup("group-1", "My group", [preset.identifier])
        self.store.groups.append(group)
        self.store.settings.update(
            {
                "interval": 30,
                "port": "COM7",
                "brightness": 25,
                "selected_group": group.identifier,
                "window_geometry": {
                    "x": -50,
                    "y": 20,
                    "width": 1000,
                    "height": 700,
                },
                "sash_ratio": 0.6,
            }
        )
        self.store.last_import_directory = "C:/images"
        self.store.save([preset])

        loaded = PresetStore(self.root)
        presets = loaded.load()
        self.assertEqual(len(presets), 1)
        self.assertEqual(presets[0].name, "First")
        self.assertEqual(loaded.settings["interval"], 30)
        self.assertEqual(loaded.settings["port"], "COM7")
        self.assertEqual(loaded.settings["brightness"], 25)
        self.assertEqual(loaded.settings["selected_group"], "group-1")
        self.assertEqual(
            loaded.settings["window_geometry"],
            {"x": -50, "y": 20, "width": 1000, "height": 700},
        )
        self.assertAlmostEqual(loaded.settings["sash_ratio"], 0.6)
        self.assertEqual(loaded.last_import_directory, "C:/images")
        self.assertEqual(loaded.groups[0].preset_ids, [preset.identifier])

        raw = json.loads((self.root / "presets.json").read_text(encoding="utf-8"))
        self.assertNotIn("broken_reason", raw["presets"][0])

    def test_missing_image_is_kept_and_marked(self):
        path = self.write_image("broken.png")
        self.write_document(
            {
                "version": 2,
                "presets": [self.preset_entry("p1", "broken.png")],
            }
        )
        path.unlink()
        presets = self.store.load()
        self.assertEqual(len(presets), 1)
        self.assertEqual(presets[0].broken_reason, "图片文件不存在。")
        self.store.save(presets)
        raw = (self.root / "presets.json").read_text(encoding="utf-8")
        self.assertNotIn("broken_reason", raw)

        # The image is restored: revalidation clears the runtime health state.
        self.write_image("broken.png")
        self.store.refresh_preset_health(presets[0])
        self.assertIsNone(presets[0].broken_reason)

    def test_wrong_size_and_corrupt_images_are_marked(self):
        self.write_image("small.png", size=(10, 10))
        (self.images / "corrupt.png").write_bytes(b"not an image")
        self.write_document(
            {
                "version": 2,
                "presets": [
                    self.preset_entry("small", "small.png"),
                    self.preset_entry("corrupt", "corrupt.png"),
                ],
            }
        )
        presets = self.store.load()
        self.assertIn("图片尺寸为", presets[0].broken_reason)
        self.assertTrue(presets[1].broken_reason.startswith("图片无法读取："))

    def test_missing_source_is_not_a_damaged_preset(self):
        self.write_image("ok.png")
        self.write_document(
            {
                "version": 2,
                "presets": [
                    self.preset_entry(
                        "ok",
                        "ok.png",
                        source="C:/does/not/exist/source.jpg",
                    )
                ],
            }
        )
        presets = self.store.load()
        self.assertIsNone(presets[0].broken_reason)

    def test_bad_entries_are_skipped_with_warnings(self):
        self.write_image("ok.png")
        self.write_document(
            {
                "version": 2,
                "presets": [
                    "not a dict",
                    {"identifier": "missing-fields"},
                    self.preset_entry("ok", "ok.png"),
                ],
            }
        )
        presets = self.store.load()
        self.assertEqual([preset.identifier for preset in presets], ["ok"])
        self.assertEqual(len(self.store.load_warnings), 2)

    def test_duplicate_ids_are_skipped(self):
        self.write_image("one.png")
        self.write_image("two.png")
        self.write_document(
            {
                "version": 2,
                "presets": [
                    self.preset_entry("same", "one.png"),
                    self.preset_entry("same", "two.png"),
                ],
            }
        )
        presets = self.store.load()
        self.assertEqual(len(presets), 1)
        self.assertEqual(presets[0].filename, "one.png")
        self.assertTrue(any("重复" in warning for warning in self.store.load_warnings))

    def test_invalid_settings_use_defaults(self):
        self.write_document(
            {
                "version": 2,
                "presets": [],
                "groups": [],
                "settings": {
                    "close_action": "invalid",
                    "editor_orientation": "sideways",
                    "editor_rotation": 45,
                    "brightness": 200,
                    "interval": 1,
                    "port": 123,
                    "selected_group": "missing",
                    "window_geometry": {"x": 0, "y": 0, "width": 10, "height": 10},
                    "sash_ratio": 2,
                },
            }
        )
        self.store.load()
        self.assertEqual(self.store.settings, default_settings())

    def test_valid_groups_filter_unknown_ids(self):
        self.write_image("ok.png")
        self.write_document(
            {
                "version": 2,
                "presets": [self.preset_entry("ok", "ok.png")],
                "groups": [
                    {
                        "identifier": "g1",
                        "name": "Group",
                        "preset_ids": ["ok", "missing"],
                    }
                ],
                "settings": {"selected_group": "g1"},
            }
        )
        self.store.load()
        self.assertEqual(self.store.groups[0].preset_ids, ["ok"])
        self.assertEqual(self.store.settings["selected_group"], "g1")

    def test_invalid_or_duplicate_group_records_are_ignored(self):
        self.write_document(
            {
                "version": 2,
                "presets": [],
                "groups": [
                    "not a group",
                    {"identifier": "g1", "name": "全部预设", "preset_ids": []},
                    {"identifier": "g2", "name": "Same", "preset_ids": []},
                    {"identifier": "g3", "name": "Same", "preset_ids": []},
                    {"identifier": "g4", "name": "Good", "preset_ids": []},
                ],
            }
        )
        self.store.load()
        self.assertEqual([group.identifier for group in self.store.groups], ["g2", "g4"])
        self.assertGreaterEqual(len(self.store.load_warnings), 3)


if __name__ == "__main__":
    unittest.main()
