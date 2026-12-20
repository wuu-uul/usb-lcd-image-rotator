# SPDX-License-Identifier: GPL-3.0-or-later
"""System tray wrapper.

Tray callback threads never touch Tk. They only put requests on the shared
event queue, which the main thread polls.
"""

import queue
from typing import Optional

from PIL import Image, ImageDraw

from library.log import logger

from .events import ExitRequested, RestoreWindow


class TrayController:
    def __init__(self, events: "queue.Queue"):
        self.events = events
        self.icon = None
        self.last_error: Optional[str] = None

    def _request_restore(self, icon=None, item=None):
        self.events.put(RestoreWindow())

    def _request_exit(self, icon=None, item=None):
        self.events.put(ExitRequested())

    def ensure_icon(self) -> bool:
        if self.icon is not None:
            return True
        try:
            import pystray

            tray_image = Image.new("RGBA", (64, 64), (35, 115, 180, 255))
            draw = ImageDraw.Draw(tray_image)
            draw.rectangle((16, 8, 48, 56), fill=(240, 245, 250, 255))
            draw.rectangle((21, 14, 43, 48), fill=(35, 115, 180, 255))
            icon = pystray.Icon(
                "TuringImageRotator",
                tray_image,
                "图灵智显图片轮换",
                menu=pystray.Menu(
                    pystray.MenuItem("显示窗口", self._request_restore, default=True),
                    pystray.MenuItem("退出程序", self._request_exit),
                ),
            )
            icon.run_detached()
            self.icon = icon
            self.last_error = None
            return True
        except Exception as exc:
            self.last_error = str(exc)
            logger.warning("Cannot create tray icon: %s", exc)
            self.icon = None
            return False

    def stop(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception as exc:
                logger.warning("Cannot stop tray icon: %s", exc)
            self.icon = None
