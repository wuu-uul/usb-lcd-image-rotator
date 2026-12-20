# Turing Smart Screen Image Preset Rotator

[简体中文](README.md)

This is a standalone image editing and rotation tool extended from [`mathoudebine/turing-smart-screen-python`](https://github.com/mathoudebine/turing-smart-screen-python). It can crop, rotate, and save images as presets, then display selected presets or preset groups in turn on a small screen over a serial connection.

This software is not official software for Turing, XuanFang, Kipye, or other screen brands, and has not been endorsed or authorized by these brands. Product names and trademarks belong to their respective owners.

## Supported hardware and requirements

| Status | Screen |
| --- | --- |
| Supported | Revision A protocol, 320 × 480 screen; intended for the Turing Smart Screen 3.5-inch models |
| Compatibility not guaranteed | Other hardware revisions, other resolutions, and visually similar USB screens |

First confirm that the screen uses the Revision A protocol; brand, appearance, or the USB interface alone cannot determine compatibility.

This release does not include the full upstream system monitor and does not add support for additional screen models. For more upstream hardware information, see the [hardware revisions documentation](https://github.com/mathoudebine/turing-smart-screen-python/wiki/Hardware-revisions).

## Protocol and code source

This release sends images over the USB serial port using the Revision A communication protocol. The driver and support modules come from [`mathoudebine/turing-smart-screen-python`](https://github.com/mathoudebine/turing-smart-screen-python). For the specific files, upstream commit, and license, see [UPSTREAM.md](UPSTREAM.md).

Requirements:

- Windows 10/11.
- Python 3.11 or later. The installation commands below use Python 3.11 as an example; if you use another version, replace `3.11` in the commands with the Python version you have installed.
- A Python installation that includes Tkinter.
- A USB cable that can transfer data between the screen and the computer.

## Installation and startup

Download and extract this release, switch to the folder containing `requirements.txt` in PowerShell, then create a virtual environment and install the dependencies:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip --no-cache-dir
.\.venv\Scripts\python.exe -m pip install -r requirements.txt --no-cache-dir
```

After connecting a compatible screen, double-click `run.bat` to start the program. You can also run the following command in PowerShell:

```powershell
.\.venv\Scripts\python.exe image_rotator.py
```

On first launch, import images, set the display orientation, and adjust the crop area, then save them as presets; select a preset or preset group and click to start rotation. Before starting, exit UsbMonitor and any other programs that are using the screen or the serial port.

## Features

- Import images and preview the crop and rotation results.
- Manage presets and preset groups.
- Drag to adjust the playback order. Start a marquee selection from blank space, or multi-select presets with Ctrl+click or Ctrl+A.
- Adjust the screen brightness and rotation interval, and select `AUTO` or a serial port.
- Areas within the window can be resized by dragging.
- When a preset image is missing, unreadable, or has the wrong dimensions, its row is shown in gray; rotation skips it automatically, and it becomes usable again after the file is repaired and rotation is restarted.
- The rotation interval, serial port, last selected preset group, window position/size, and pane position are remembered automatically.

## Defaults on first run

The table below applies when there are no saved preferences. Brightness, close-window behavior, editor orientation, rotation angle, rotation interval, serial port, last selected preset group, window position/size, and pane position are saved when the user changes them or closes the window.

| Parameter | Default value |
| --- | --- |
| Portrait screen size | 320 × 480 pixels |
| Landscape screen size | 480 × 320 pixels |
| Serial port | `AUTO` |
| Rotation interval | 60 seconds (range 5–86400 seconds) |
| Brightness | 50% (range 0–100%) |
| Editor orientation | Portrait |
| Editor rotation | 0° |
| Close-window behavior | Minimize to the system tray |
| Selected preset group | All presets |
| Initial main window size | 980 × 650; minimum 760 × 560 |
| Main window position | Centered on screen |
| Initial preview canvas | 200 × 300 pixels; the main preview scales with its panel |

Image presets, preferences, and logs are stored under the user's home directory: `~/.turing-smart-screen-image-rotator`; the log file is `logs/app.log` inside that directory. You can also click "Open log folder" in Settings.

## FAQ

- **The program does not start and prompts you to create a virtual environment first:** In the release folder, follow the "Installation and startup" steps to create `.venv` and install the dependencies, then run `run.bat`.
- **A "missing dependencies" prompt appears at startup:** Install the dependencies by running `pip install -r requirements.txt` in the release folder as instructed, then run `run.bat` again.
- **`pip` appears to hang in PowerShell:** Press Ctrl+C and add `--no-cache-dir` to the pip command (the install commands above already include it). Pip can stall while writing its HTTP cache.
- **Tkinter not found:** Install a Python distribution that includes Tkinter, then recreate the virtual environment.
- **A preset row is gray:** Its image file is missing, unreadable, or has the wrong dimensions. The program does not delete the preset automatically and skips it during rotation; after repairing the file, restart the program or start rotation again to recheck it.
- **The screen cannot connect:** Confirm that the screen is a Revision A, 320 × 480 compatible device, and check whether `AUTO` can detect the serial port; if necessary, select the correct serial port in the program.
- **The serial port is in use:** Exit UsbMonitor and other software connected to the screen, then try again.
- **The screen gets hot:** Lower the brightness.

For troubleshooting information for the upstream driver, see [upstream Troubleshooting](https://github.com/mathoudebine/turing-smart-screen-python/wiki/Troubleshooting). For problem reports and feature suggestions about this program, please use this repository's **Issues** page.

## Contributions and license

Issues and Pull Requests are welcome. When adding screen support, please provide the device model, hardware revision, protocol source, and physical-device test results.

After installing the dependencies, run `.\.venv\Scripts\python.exe -m unittest discover -s tests` to run the automated tests; no screen connection is required.

This program and the included upstream driver code are released under **GNU GPL-3.0-or-later**. When redistributing or modifying copies, retain the relevant notices and comply with the GPL terms. See [LICENSE](LICENSE), [COPYRIGHT](COPYRIGHT), [AUTHORS](AUTHORS), and [UPSTREAM.md](UPSTREAM.md) for details.
