# 中文语音转字幕 · 剪映专业版直导 SRT (`zh-speech-to-srt`)

本地离线中文音视频识别转 `.srt` 字幕工具，专为剪映专业版时间轴对齐、自媒体口播、播客与课程视频设计。

## 快速开始

### 1. 一键初始化环境（仅首次）
```bash
python scripts/setup_env.py
```
依赖将安装到独立隔离目录 `~/.zh-speech-to-srt/venv`，模型默认缓存在 `~/.zh-speech-to-srt/models`（自动优先走 `hf-mirror.com` 国内镜像）。

### 2. 命令行转字幕
```bash
python scripts/transcribe.py "你的视频.mp4"
python scripts/transcribe.py "./素材目录" --txt --overwrite
```

### 3. 启动可视化深色面板
```bash
python scripts/launch_panel.py
```
启动后浏览器自动打开控制面板，拖入视频/音频即可一键出字幕，之后在剪映专业版「文本 -> 智能字幕 -> 导入字幕」中导入生成的 `.srt` 即可精准对齐。
