# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded in-memory cache of decoded preset frames."""

from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .constants import DEFAULT_FRAME_CACHE_BYTES
from .imaging import PresetImageError, decode_preset_frame
from .models import ImagePreset


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    evictions: int = 0


@dataclass
class _CacheEntry:
    image: Image.Image
    mtime_ns: int
    size: int
    nbytes: int


class FrameCache:
    """Per-run cache. Intended to be used from a single worker thread."""

    def __init__(self, max_bytes: int = DEFAULT_FRAME_CACHE_BYTES):
        if max_bytes <= 0:
            raise ValueError("缓存上限必须大于 0。")
        self.max_bytes = max_bytes
        self._entries: "OrderedDict[str, _CacheEntry]" = OrderedDict()
        self._bytes = 0
        self.stats = CacheStats()

    @staticmethod
    def _image_bytes(image: Image.Image) -> int:
        # Frames are decoded to RGB by decode_preset_frame().
        return image.width * image.height * 3

    def _drop(self, identifier: str):
        entry = self._entries.pop(identifier, None)
        if entry is not None:
            self._bytes -= entry.nbytes

    def clear(self):
        self._entries.clear()
        self._bytes = 0

    def get_or_load(self, preset: ImagePreset, path: Path) -> Image.Image:
        try:
            file_stat = path.stat()
        except OSError as exc:
            self._drop(preset.identifier)
            raise PresetImageError("图片文件不存在。") from exc

        entry = self._entries.get(preset.identifier)
        if (
            entry is not None
            and entry.mtime_ns == file_stat.st_mtime_ns
            and entry.size == file_stat.st_size
        ):
            self._entries.move_to_end(preset.identifier)
            self.stats.hits += 1
            return entry.image

        if entry is not None:
            self._drop(preset.identifier)

        self.stats.misses += 1
        image = decode_preset_frame(path, preset.orientation)
        nbytes = self._image_bytes(image)
        if nbytes > self.max_bytes:
            return image

        while self._entries and self._bytes + nbytes > self.max_bytes:
            _, evicted = self._entries.popitem(last=False)
            self._bytes -= evicted.nbytes
            self.stats.evictions += 1

        self._entries[preset.identifier] = _CacheEntry(
            image=image,
            mtime_ns=file_stat.st_mtime_ns,
            size=file_stat.st_size,
            nbytes=nbytes,
        )
        self._bytes += nbytes
        return image
