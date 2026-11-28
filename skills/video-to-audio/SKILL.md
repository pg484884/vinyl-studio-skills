---
name: video-to-audio
description: 从视频中离线提取纯净音频（MP3/WAV/M4A/FLAC）。提供零依赖浏览器黑胶工作台与AI命令行批量提取双模式：无需上传云端、无需安装重型软件即可秒级抽音。适用于视频提伴奏、播客/口播抽干声、多视频批量转音频、按起止时间截取音频片段；不适用于分离人声与背景伴奏（请用 vocal-separator）或语音转文字字幕（请用 zh-speech-to-srt）。
---

# 视频分离音频（Video to Audio）

100% 本地离线运行的视频抽音频技能，支持 **零依赖可视化工作台** 与 **命令行批量提取** 两种模式，适合短视频剪辑、播客制作、歌曲素材提取与自媒体后期。

## 模式一：零依赖浏览器工作台（极简开箱即用，无需 FFmpeg）

当用户需要拖拽操作、试听波形、或本机尚未安装 `ffmpeg` 时，直接启动内置离线 HTML5 工作台（基于浏览器原生 `AudioContext` 离线解码，零外部依赖）：

```bash
python scripts/launch.py
```

常用参数：
- `--check`：仅返回当前环境状态 JSON（端口、HTML 资产、FFmpeg 可用性），不启动服务。
- `--port 18801`：指定起始端口（端口占用时自动顺延）。
- `--no-browser`：只启动本地 HTTP 服务，不自动弹出浏览器。

## 模式二：AI 一句话命令行批量提取（支持 MP3 / WAV / M4A / FLAC 与片段截取）

当用户指定了明确的本地视频文件或文件夹，要求直接产出音频文件时，先检查 FFmpeg 环境：

```bash
python scripts/extract_cli.py --check
```

若 `ffmpeg_available` 为 `true`，执行批量提取：

```bash
python scripts/extract_cli.py "输入视频.mp4" -f mp3
python scripts/extract_cli.py "素材目录/" -f wav -o "输出目录/"
python scripts/extract_cli.py "长视频.mp4" -f mp3 --start 00:01:10 --duration 30
```

参数说明：
- `inputs`：一个或多个视频/音频文件或文件夹路径。
- `-f, --format`：导出格式，可选 `mp3`（默认）、`wav`、`m4a`、`flac`。
- `-o, --output-dir`：输出目录（默认输出到原文件同级目录）。
- `--bitrate`：有损格式码率，默认 `192k`。
- `--sample-rate`：采样率，默认保持原音轨或 `44100`。
- `--channels`：声道数（`1` 单声道 / `2` 立体声）。
- `--start` / `--duration`：按起始时间与持续时长截取音频片段。
- `--overwrite`：覆盖已存在的同名音频文件。

> **兜底机制**：如果 `extract_cli.py --check` 显示当前机器没有安装 `ffmpeg` 且没有 `imageio-ffmpeg`，不要报错卡死，请直接提示用户并运行 `python scripts/launch.py` 打开零依赖离线浏览器工作台完成提取，或引导安装 `pip install imageio-ffmpeg`。
