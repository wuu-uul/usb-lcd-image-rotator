# SPDX-License-Identifier: GPL-3.0-or-later
"""Image loading, crop rendering, and preset image validation."""

from pathlib import Path
from typing import Optional, Tuple

from PIL import Image, ImageOps

from .constants import DISPLAY_SIZE, LANDSCAPE_SIZE


class PresetImageError(Exception):
    """Raised when a saved preset image cannot be used for display."""


def load_rgb_image(path: Path) -> Image.Image:
    with Image.open(path) as source:
        source = ImageOps.exif_transpose(source)
        if "A" in source.getbands():
            rgba = source.convert("RGBA")
            background = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
            background.alpha_composite(rgba)
            return background.convert("RGB")
        return source.convert("RGB")


def display_size(orientation: str) -> Tuple[int, int]:
    return LANDSCAPE_SIZE if orientation == "landscape" else DISPLAY_SIZE


def centered_crop_box(
    size: Tuple[int, int],
    orientation: str = "portrait",
) -> Tuple[int, int, int, int]:
    width, height = size
    target_width, target_height = display_size(orientation)
    target_ratio = target_width / target_height
    if width / height > target_ratio:
        crop_width = max(1, round(height * target_ratio))
        left = (width - crop_width) // 2
        return left, 0, left + crop_width, height

    crop_height = max(1, round(width / target_ratio))
    top = (height - crop_height) // 2
    return 0, top, width, top + crop_height


def render_crop(
    image: Image.Image,
    crop_box: Tuple[int, int, int, int],
    orientation: str = "portrait",
) -> Image.Image:
    left, top, right, bottom = crop_box
    if left < 0 or top < 0 or right > image.width or bottom > image.height:
        raise ValueError("裁切区域超出图片范围。")
    if right <= left or bottom <= top:
        raise ValueError("裁切区域太小，请重新拖动选择区域。")

    return ImageOps.fit(
        image.crop(crop_box).convert("RGB"),
        display_size(orientation),
        method=Image.Resampling.LANCZOS,
    )


def validate_preset_image(path: Path, orientation: str) -> Optional[str]:
    """Return a user-facing reason when the image is unusable, otherwise None."""
    if orientation not in ("portrait", "landscape"):
        return "显示方向无效。"
    if not path.is_file():
        return "图片文件不存在。"
    try:
        with Image.open(path) as source:
            size = source.size
            source.verify()
    except Exception as exc:  # Pillow raises several format-specific errors.
        return f"图片无法读取：{exc}"
    expected = display_size(orientation)
    if size != expected:
        return (
            f"图片尺寸为 {size[0]} × {size[1]}，"
            f"应为 {expected[0]} × {expected[1]}。"
        )
    return None


def decode_preset_frame(path: Path, orientation: str) -> Image.Image:
    """Decode a preset image for display or raise PresetImageError."""
    if orientation not in ("portrait", "landscape"):
        raise PresetImageError("显示方向无效。")
    if not path.is_file():
        raise PresetImageError("图片文件不存在。")
    try:
        image = load_rgb_image(path)
    except Exception as exc:
        raise PresetImageError(f"图片无法读取：{exc}") from exc
    expected = display_size(orientation)
    if image.size != expected:
        raise PresetImageError(
            f"图片尺寸为 {image.width} × {image.height}，"
            f"应为 {expected[0]} × {expected[1]}。"
        )
    return image
