# 图灵智显图片预设轮换

[English](README.en.md)

这是从 [`mathoudebine/turing-smart-screen-python`](https://github.com/mathoudebine/turing-smart-screen-python) 拓展而来的独立图片编辑与轮播工具。它可以将图片裁切、旋转并保存为预设，再通过串口将选定预设或预设组轮流显示到小屏上。

本软件不是 Turing、XuanFang、Kipye 或其他屏幕品牌的官方软件，也未获得这些品牌的认可或授权。产品名称和商标归其各自所有者所有。

## 支持的硬件与运行要求

| 状态 | 屏幕 |
| --- | --- |
|  支持 | Revision A 通信协议、320 × 480 屏幕；面向 Turing Smart Screen 3.5 英寸型号 |
|  不保证兼容 | 其他硬件修订版、其他分辨率，以及外观相似的 USB 小屏 |

请先确认屏幕使用 Revision A 协议；仅凭品牌、外观或 USB 接口无法判断兼容性。

本发行版不包含上游完整的系统监控器，也没有新增屏幕型号支持。更多上游硬件信息见[硬件修订版文档](https://github.com/mathoudebine/turing-smart-screen-python/wiki/Hardware-revisions)。

## 协议与代码来源

本发行版通过 USB 串口使用 Revision A 通信协议发送图像。驱动及支持模块来自 [`mathoudebine/turing-smart-screen-python`](https://github.com/mathoudebine/turing-smart-screen-python)，具体文件、上游提交和许可证见 [UPSTREAM.md](UPSTREAM.md)。

运行要求：

- Windows 10/11。
- Python 3.11 或更高版本。下面的安装命令以 Python 3.11 为例；若使用其他版本，请将命令中的 `3.11` 换成已安装的 Python 版本。
- 带 Tkinter 的 Python 安装包。
- 屏幕与电脑之间可传输数据的 USB 连接线。

## 安装与启动

下载并解压本发行版，在 PowerShell 中切换到包含 `requirements.txt` 的文件夹，然后创建虚拟环境并安装依赖：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip --no-cache-dir
.\.venv\Scripts\python.exe -m pip install -r requirements.txt --no-cache-dir
```

连接兼容屏幕后，双击 `run.bat` 可启动。也可以在 PowerShell 中运行：

```powershell
.\.venv\Scripts\python.exe image_rotator.py
```

首次启动后，导入图片、设置显示方向并调整裁切区域，保存为预设；选择预设或预设组后点击开始轮换。开始前请退出 UsbMonitor 以及其他正在使用该屏幕或串口的程序。

## 功能

- 导入图片，预览裁切和旋转效果。
- 管理预设及预设组。
- 可通过拖动调整播放顺序。可从空白处出发以进行框选，也可使用 Ctrl+单击或 Ctrl+A 多选预设。
- 调节屏幕亮度、轮换间隔，并选择 `AUTO` 或串口。
- 窗口内的区域可通过拖动调整大小。
- 预设图片丢失、无法读取或尺寸不符时，列表中该行会变灰；轮换时自动跳过，修复文件后重新开始轮换即可恢复。
- 自动记住轮换间隔、串口、上次选中的预设组、窗口位置/大小和分隔条位置。

## 首次运行默认值

下表适用于没有已保存偏好设置的情况。亮度、关闭窗口行为、编辑方向、旋转角度、轮换间隔、串口、上次选中的预设组、窗口位置/大小和分隔条位置会在用户更改或关闭窗口时保存。

| 参数 | 默认值 |
| --- | --- |
| 竖向屏幕尺寸 | 320 × 480 像素 |
| 横向屏幕尺寸 | 480 × 320 像素 |
| 串口 | `AUTO` |
| 轮换间隔 | 60 秒（范围 5–86400 秒） |
| 亮度 | 50%（范围 0–100%） |
| 编辑方向 | 竖向 |
| 编辑旋转角度 | 0° |
| 关闭窗口行为 | 最小化到系统托盘 |
| 选中的预设组 | 全部预设 |
| 初始主窗口大小 | 980 × 650；最小 760 × 560 |
| 主窗口位置 | 居中 |
| 预览初始画布 | 200 × 300 像素；主预览随面板缩放 |

图片预设、偏好设置和日志保存在用户主目录下：`~/.turing-smart-screen-image-rotator`；日志文件位于其中的 `logs/app.log`。也可以点击“设置”里的“打开日志文件夹”。

## 常见问题

- **程序没有启动，并提示先创建虚拟环境：** 在发行版文件夹中按“安装与启动”步骤创建 `.venv` 并安装依赖，再运行 `run.bat`。
- **启动时弹出“缺少依赖”提示：** 按提示在发行版文件夹中运行 `pip install -r requirements.txt` 安装依赖，然后重新运行 `run.bat`。
- **在 PowerShell 中运行 `pip` 后长时间停住：** 按 Ctrl+C 结束，并给 `pip` 命令加上 `--no-cache-dir`（上面的安装命令已包含）。pip 可能在写入 HTTP 缓存时卡住。
- **找不到 Tkinter：** 安装带 Tkinter 的 Python 发行版后，重新创建虚拟环境。
- **预设行变灰：** 该预设的图片文件丢失、无法读取或尺寸不符。程序不会自动删除它，但轮换时会跳过；修复文件后重新启动或再次开始轮换会重新检查。
- **屏幕无法连接：** 确认屏幕是 Revision A、320 × 480 兼容设备，并检查 `AUTO` 是否能检测到串口；必要时在程序中选择正确的串口。
- **串口被占用：** 退出 UsbMonitor 和其他连接屏幕的软件后重试。
- **屏幕发热：** 降低亮度。

上游驱动的排错资料见[上游 Troubleshooting](https://github.com/mathoudebine/turing-smart-screen-python/wiki/Troubleshooting)。本程序的问题反馈和功能建议，请使用本仓库的 **Issues** 页面。

## 贡献与许可证

欢迎通过 Issue 反馈问题，或提交 Pull Request。新增屏幕支持时，请说明设备型号、硬件修订版、协议来源和实机测试结果。

安装依赖后可以用 `.\.venv\Scripts\python.exe -m unittest discover -s tests` 运行自动化测试，测试不需要连接屏幕。

本程序及附带的上游驱动代码按 **GNU GPL-3.0-or-later** 发布。重新分发或修改版本时，请保留相关声明并遵守 GPL 条款。详情见 [LICENSE](LICENSE)、[COPYRIGHT](COPYRIGHT)、[AUTHORS](AUTHORS) 和 [UPSTREAM.md](UPSTREAM.md)。
