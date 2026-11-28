---
name: vocal-separator
description: 本地离线 AI 人声与伴奏高质量分离工作台（基于 Demucs htdemucs 深度学习模型）。支持一键分离人声与纯伴奏（2轨）或人声/鼓/贝斯/其他（4轨），导出无损 WAV 或 MP3，提供 AI 命令行批量分离与黑胶风浏览器拖拽工作台双模式。适用于消音做伴奏、提取纯人声翻唱/二创、音乐分轨处理；不适用于仅从视频抽原音（请用 video-to-audio）或语音转字幕（请用 zh-speech-to-srt）。
---

# 人声分离工作台（Vocal Separator）

基于 Meta 开源 **Demucs (`htdemucs`)** 深度学习模型的本地离线人声/伴奏分离技能，支持 **AI 命令行批量分离** 与 **黑胶风浏览器工作台** 两种模式，音频全程不出本机。

## 第一步：自动环境检测与一键准备

本技能自带隔离虚拟环境管理器（默认安装于 `~/.vocal-separator/venv`，不污染系统 Python），使用国内镜像加速安装：

```bash
python scripts/setup_env.py --check
```

若返回的 JSON 中 `"ready"` 为 `false`，立即执行自动安装（首次需下载依赖及约 80MB `htdemucs` 开源权重，之后永久离线可用）：

```bash
python scripts/setup_env.py
```

- 如本机有 NVIDIA GPU，可加 `--cuda` 启用 GPU 加速安装。
- 可选 `--download-model` 提前预拉取模型权重。

## 第二步：两种使用模式

### 模式 A：AI 命令行静默批量分离（无需手动激活虚拟环境）

`separate_cli.py` 会自动定位 `~/.vocal-separator/venv` 并透明执行：

```bash
# 提取人声 + 纯伴奏（默认 2 轨，输出 WAV 到原文件同级目录）
python scripts/separate_cli.py "歌曲.mp3"

# 批量处理整个文件夹，导出 MP3 格式到指定目录
python scripts/separate_cli.py "歌曲文件夹/" -f mp3 -o "输出伴奏/"

# 拆分 4 轨（人声 / 鼓 / 贝斯 / 其他）
python scripts/separate_cli.py "歌曲.wav" --stems 4
```

参数说明：
- `inputs`：一个或多个音频/视频文件或文件夹（支持 MP3/WAV/FLAC/M4A/AAC/OGG）。
- `-o, --output-dir`：输出目录（默认与源文件同目录）。
- `-f, --format`：`wav`（默认无损 16-bit）或 `mp3`。
- `--stems`：`2`（输出 `_伴奏` 与 `_人声`，默认）或 `4`（输出 `_人声`、`_鼓`、`_贝斯`、`_其他`）。
- `--device`：`auto`（自动选择 CUDA/MPS/CPU，默认）、`cpu`、`cuda`、`mps`。
- `--overwrite`：覆盖已存在的同名结果文件。

### 模式 B：可视化黑胶工作台（拖拽上传 + 在线试听 + 下载）

```bash
python scripts/workbench.py
```

启动后自动在默认浏览器打开 `http://127.0.0.1:8765`（端口占用时自动顺延），支持拖拽音频、实时进度条、网页端下载纯伴奏或纯人声。常用参数：`--port 8765`、`--no-browser`、`--device auto`、`--output-dir <目录>`。
