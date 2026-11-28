# 人声分离工作台 (`vocal-separator`)

输入歌曲（MP3/WAV/FLAC/M4A 等），使用 AI 深度学习模型（Demucs `htdemucs`）在本地离线高质量分离**「纯伴奏」**和**「纯人声」**，或拆分人声/鼓/贝斯/其他四轨。

## 快速开始

### 1. 首次准备隔离环境（仅一次）
```bash
python scripts/setup_env.py
```
依赖将安装到独立目录 `~/.vocal-separator/venv`，完全不污染系统 Python；模型权重首次分离时自动下载（约 80MB），之后永久离线可用。

### 2. 命令行批量分离
```bash
python scripts/separate_cli.py "你的歌曲.mp3"
python scripts/separate_cli.py "./music_dir" -f mp3 -o "./output" --stems 2
```

### 3. 启动黑胶风可视化工作台
```bash
python scripts/workbench.py
```
浏览器打开工作台后拖入音频，点击分离即可试听与下载。
