# 视频分离音频 · 离线黑胶工作台 (`video-to-audio`)

无需上传文件到任何服务器，100% 本机离线从视频提取纯净音频。

## 两种用法

1. **可视化工作台（零依赖，无需安装任何第三方库或 FFmpeg）**
   ```bash
   python scripts/launch.py
   ```
   浏览器会自动打开本地工作台，拖入 MP4/MOV/MKV/WEBM 等视频即可离线导出音频。

2. **命令行批量抽音（需系统 `ffmpeg` 或 Python `imageio-ffmpeg`）**
   ```bash
   # 提取单个视频为 MP3
   python scripts/extract_cli.py demo.mp4 -f mp3

   # 批量提取整个文件夹为无损 WAV
   python scripts/extract_cli.py ./videos -f wav -o ./audios

   # 截取第 30 秒起的 15 秒音频片段
   python scripts/extract_cli.py demo.mp4 --start 30 --duration 15
   ```

## 系统要求
- Python 3.8+（工作台模式仅依赖 Python 标准库 + 现代浏览器）。
- 命令行批量模式自动识别系统 PATH 中的 `ffmpeg` 或可选包 `imageio-ffmpeg`。
