# SPDX-License-Identifier: GPL-3.0-or-later
"""Revision A display connection with failures reported instead of exiting."""

import serial

from library.lcd.lcd_comm_rev_a import LcdCommRevA

from .constants import PORT_AUTO


class SafeLcdCommRevA(LcdCommRevA):
    """Open the serial port once and report failures instead of exiting Python."""

    def openSerial(self):
        com_port = self.com_port
        if com_port.upper() == PORT_AUTO:
            com_port = self.auto_detect_com_port()
            if not com_port:
                raise RuntimeError(
                    "未检测到图灵智显设备。请检查 USB 连接，或手动选择 COM 端口。"
                )

        self.com_port = com_port
        try:
            self.lcd_serial = serial.Serial(com_port, 115200, timeout=1, rtscts=True)
        except (serial.SerialException, OSError) as exc:
            raise RuntimeError(
                f"无法打开 {com_port}。请退出 UsbMonitor 和其他正在使用屏幕的程序。"
                f"\n\n系统错误：{exc}"
            ) from exc
