# Upstream source notices

This standalone application includes driver and support modules from:

- Project: [mathoudebine/turing-smart-screen-python](https://github.com/mathoudebine/turing-smart-screen-python)
- Upstream revision used for the extracted modules: `36ebc0a87729d7142bde2d3147e6fad5414bd75f`
- License: GNU GPL-3.0-or-later
- Extraction prepared: 2026-12-01
- Local modification: 2026-12-20

The following files are retained from the upstream project with their original copyright and SPDX notices:

- `library/lcd/lcd_comm.py`
- `library/lcd/lcd_comm_rev_a.py`
- `library/lcd/color.py`
- `library/lcd/serialize.py`
- `library/log.py`

The upstream driver modules other than `library/log.py` are included unchanged. `library/log.py` was modified locally on 2026-12-20 to remove import-time logging configuration; the application now configures logging in `turing_rotator/logging_setup.py`. Its original copyright and SPDX notice remain in the file. The GUI and image-preset rotation application is an addition for this standalone release. The upstream project license, copyright notice, and contributor list are included in this folder.

The standalone application uses the Revision A driver for 320 × 480 displays only. The unchanged upstream files were compared with the local checkout at the recorded upstream revision and their SHA-256 hashes matched; `library/log.py` is the intentional local modification described above. The upstream hardware-revision guide is the reference for identifying compatible display models:

- https://github.com/mathoudebine/turing-smart-screen-python/wiki/Hardware-revisions
