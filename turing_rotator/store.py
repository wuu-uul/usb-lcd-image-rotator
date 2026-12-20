# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistence for image presets, preset groups, and application settings."""

import json
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from PIL import Image

from .constants import (
    ALL_PRESETS_GROUP,
    DEFAULT_BRIGHTNESS,
    DEFAULT_INTERVAL,
    DEFAULT_SASH_RATIO,
    INTERVAL_RANGE,
    MIN_WINDOW_SIZE,
    PORT_AUTO,
    PRESET_DIRECTORY,
)
from .imaging import validate_preset_image
from .models import ImagePreset, PresetGroup


def default_settings() -> Dict[str, object]:
    return {
        "close_action": "tray",
        "editor_orientation": "portrait",
        "editor_rotation": 0,
        "brightness": DEFAULT_BRIGHTNESS,
        "interval": DEFAULT_INTERVAL,
        "port": PORT_AUTO,
        "selected_group": None,
        "window_geometry": None,
        "sash_ratio": DEFAULT_SASH_RATIO,
    }


def _valid_int(value: object, minimum: int, maximum: int) -> bool:
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and minimum <= value <= maximum
    )


def validate_window_geometry(value: object) -> Optional[Dict[str, int]]:
    if not isinstance(value, dict):
        return None
    try:
        width = value["width"]
        height = value["height"]
        x = value["x"]
        y = value["y"]
    except KeyError:
        return None
    if not all(
        isinstance(number, int) and not isinstance(number, bool)
        for number in (width, height, x, y)
    ):
        return None
    if width < MIN_WINDOW_SIZE[0] or height < MIN_WINDOW_SIZE[1]:
        return None
    return {"x": x, "y": y, "width": width, "height": height}


class PresetStore:
    def __init__(self, directory: Path = PRESET_DIRECTORY):
        self.directory = directory
        self.images_directory = directory / "images"
        self.index_path = directory / "presets.json"
        self.last_import_directory = None
        self.groups: List[PresetGroup] = []
        self.settings: Dict[str, object] = default_settings()
        self.load_warnings: List[str] = []

    def image_path(self, preset: ImagePreset) -> Path:
        if Path(preset.filename).name != preset.filename:
            raise ValueError("预设图片文件名无效。")
        return self.images_directory / preset.filename

    def _health_reason(self, preset: ImagePreset) -> Optional[str]:
        try:
            path = self.image_path(preset)
        except ValueError as exc:
            return f"预设图片文件名无效：{exc}"
        return validate_preset_image(path, preset.orientation)

    def refresh_preset_health(self, preset: ImagePreset) -> Optional[str]:
        preset.broken_reason = self._health_reason(preset)
        return preset.broken_reason

    def _validate_settings(
        self,
        raw: Dict[str, object],
        group_ids: set,
    ) -> Dict[str, object]:
        settings = default_settings()

        close_action = raw.get("close_action", settings["close_action"])
        if close_action in ("tray", "taskbar", "exit"):
            settings["close_action"] = close_action

        editor_orientation = raw.get(
            "editor_orientation", settings["editor_orientation"]
        )
        if editor_orientation in ("portrait", "landscape"):
            settings["editor_orientation"] = editor_orientation

        editor_rotation = raw.get("editor_rotation", settings["editor_rotation"])
        if _valid_int(editor_rotation, 0, 270) and editor_rotation % 90 == 0:
            settings["editor_rotation"] = editor_rotation

        brightness = raw.get("brightness", settings["brightness"])
        if _valid_int(brightness, 0, 100):
            settings["brightness"] = brightness

        interval = raw.get("interval", settings["interval"])
        if _valid_int(interval, INTERVAL_RANGE[0], INTERVAL_RANGE[1]):
            settings["interval"] = interval

        port = raw.get("port", settings["port"])
        if isinstance(port, str):
            port = port.strip()
            if port:
                settings["port"] = (
                    PORT_AUTO if port.upper() == PORT_AUTO else port
                )

        selected_group = raw.get("selected_group")
        if isinstance(selected_group, str) and selected_group in group_ids:
            settings["selected_group"] = selected_group

        window_geometry = validate_window_geometry(raw.get("window_geometry"))
        if window_geometry is not None:
            settings["window_geometry"] = window_geometry

        sash_ratio = raw.get("sash_ratio", settings["sash_ratio"])
        if (
            isinstance(sash_ratio, (int, float))
            and not isinstance(sash_ratio, bool)
            and 0.1 <= float(sash_ratio) <= 0.9
        ):
            settings["sash_ratio"] = float(sash_ratio)

        return settings

    def load(self) -> List[ImagePreset]:
        self.load_warnings = []
        self.last_import_directory = None
        self.groups = []
        self.settings = default_settings()

        if not self.index_path.exists():
            return []

        try:
            document = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"无法读取图片预设文件：{exc}") from exc

        if not isinstance(document, dict) or document.get("version") not in (1, 2):
            raise ValueError("图片预设文件格式不受支持。")

        entries = document.get("presets")
        if not isinstance(entries, list):
            raise ValueError("图片预设列表格式无效。")

        last_directory = document.get("last_import_directory")
        if last_directory is not None and not isinstance(last_directory, str):
            self.load_warnings.append("上次导入目录设置无效，已忽略。")
            last_directory = None
        self.last_import_directory = last_directory

        presets: List[ImagePreset] = []
        known_ids = set()
        for number, entry in enumerate(entries, start=1):
            if not isinstance(entry, dict):
                self.load_warnings.append(f"预设记录 #{number} 格式无效，已忽略。")
                continue
            try:
                identifier = entry["identifier"]
                name = entry["name"]
                source = entry["source"]
                filename = entry["filename"]
            except KeyError as exc:
                self.load_warnings.append(
                    f"预设记录 #{number} 缺少字段 {exc}，已忽略。"
                )
                continue
            if not all(
                isinstance(value, str)
                for value in (identifier, name, source, filename)
            ):
                self.load_warnings.append(
                    f"预设记录 #{number} 含无效字段类型，已忽略。"
                )
                continue
            if not identifier or not name:
                self.load_warnings.append(
                    f"预设记录 #{number} 的名称或标识为空，已忽略。"
                )
                continue
            if identifier in known_ids:
                self.load_warnings.append(
                    f"预设标识 {identifier} 重复，第 {number} 条记录已忽略。"
                )
                continue
            orientation = entry.get("orientation", "portrait")
            if not isinstance(orientation, str):
                orientation = "invalid"
            preset = ImagePreset(
                identifier=identifier,
                name=name,
                source=source,
                filename=filename,
                orientation=orientation,
            )
            self.refresh_preset_health(preset)
            presets.append(preset)
            known_ids.add(identifier)

        group_entries = document.get("groups", [])
        if not isinstance(group_entries, list):
            self.load_warnings.append("预设组列表格式无效，已忽略。")
            group_entries = []

        group_ids = set()
        group_names = {ALL_PRESETS_GROUP}
        groups: List[PresetGroup] = []
        for number, entry in enumerate(group_entries, start=1):
            if not isinstance(entry, dict):
                self.load_warnings.append(f"预设组记录 #{number} 格式无效，已忽略。")
                continue
            try:
                identifier = entry["identifier"]
                name = entry["name"]
            except KeyError as exc:
                self.load_warnings.append(
                    f"预设组记录 #{number} 缺少字段 {exc}，已忽略。"
                )
                continue
            preset_ids = entry.get("preset_ids")
            if (
                not isinstance(identifier, str)
                or not isinstance(name, str)
                or not isinstance(preset_ids, list)
            ):
                self.load_warnings.append(
                    f"预设组记录 #{number} 字段类型无效，已忽略。"
                )
                continue
            if not identifier or not name:
                self.load_warnings.append(
                    f"预设组记录 #{number} 的名称或标识为空，已忽略。"
                )
                continue
            if (
                identifier in group_ids
                or name in group_names
                or name == ALL_PRESETS_GROUP
            ):
                self.load_warnings.append(
                    f"预设组“{name}”的名称或标识重复，已忽略。"
                )
                continue
            group = PresetGroup(
                identifier=identifier,
                name=name,
                preset_ids=[
                    str(preset_id)
                    for preset_id in preset_ids
                    if str(preset_id) in known_ids
                ],
            )
            groups.append(group)
            group_ids.add(identifier)
            group_names.add(name)
        self.groups = groups

        settings = document.get("settings", {})
        if not isinstance(settings, dict):
            self.load_warnings.append("程序设置格式无效，已恢复默认设置。")
            settings = {}
        self.settings = self._validate_settings(settings, group_ids)

        return presets

    def save(self, presets: List[ImagePreset]):
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary_path = self.index_path.with_suffix(".json.tmp")
        document = {
            "version": 2,
            "last_import_directory": self.last_import_directory,
            "presets": [preset.to_dict() for preset in presets],
            "groups": [group.to_dict() for group in self.groups],
            "settings": dict(self.settings),
        }
        try:
            temporary_path.write_text(
                json.dumps(document, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temporary_path.replace(self.index_path)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()

    def add(
        self,
        existing: List[ImagePreset],
        name: str,
        source: Path,
        image: Image.Image,
        orientation: str = "portrait",
        group: Optional[PresetGroup] = None,
    ) -> List[ImagePreset]:
        self.images_directory.mkdir(parents=True, exist_ok=True)
        preset = ImagePreset(
            identifier=uuid.uuid4().hex,
            name=name,
            source=str(source),
            filename=f"{uuid.uuid4().hex}.png",
            orientation=orientation,
        )
        output_path = self.image_path(preset)
        image.save(output_path, format="PNG")

        updated = existing + [preset]
        previous_group_ids = list(group.preset_ids) if group is not None else []
        if group is not None:
            group.preset_ids.append(preset.identifier)
        try:
            self.save(updated)
        except Exception:
            if group is not None:
                group.preset_ids = previous_group_ids
            output_path.unlink(missing_ok=True)
            raise
        return updated

    def remove_image(self, preset: ImagePreset):
        try:
            path = self.image_path(preset)
        except ValueError:
            return
        if path.exists():
            path.unlink()
