# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistent data models and runtime preset health."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class ImagePreset:
    identifier: str
    name: str
    source: str
    filename: str
    orientation: str = "portrait"
    # Derived at runtime from the preset image file. Never written to presets.json.
    broken_reason: Optional[str] = field(default=None, compare=False, repr=False)

    def to_dict(self) -> Dict[str, object]:
        return {
            "identifier": self.identifier,
            "name": self.name,
            "source": self.source,
            "filename": self.filename,
            "orientation": self.orientation,
        }


@dataclass
class PresetGroup:
    identifier: str
    name: str
    preset_ids: List[str]

    def to_dict(self) -> Dict[str, object]:
        return {
            "identifier": self.identifier,
            "name": self.name,
            "preset_ids": list(self.preset_ids),
        }
