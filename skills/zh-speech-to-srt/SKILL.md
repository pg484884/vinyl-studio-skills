---
name: zh-speech-to-srt
description: 本地离线中文语音转剪映专业版兼容 SRT 字幕神器（基于 faster-whisper + 词级时间戳 + jieba 自适应断句 + 片尾幻听过滤 + 深色控制面板 + 可选 AI 字幕校对）。无需单独装 FFmpeg，支持单文件/目录批量识别与可视化拖拽界面。适用于短视频口播加字幕、剪映自动对齐时间轴；不适用于视频抽音（请用 video-to-audio）或人声分离（请用 vocal-separator）。
---

# 中文语音转字幕（ZH Speech to SRT）

100% 本地离线运行的中文语音识别与字幕断句工作台，专为剪映专业版、口播短视频、课程录屏、播客转写打造。基于 `faster-whisper` 词级时间戳 + `jieba` 语义/停顿自适应断句，输出 **UTF-8 BOM + CRLF** 标准 `.srt` 字幕，导入剪映时间轴天然精准对齐。

## 核心亮点
- **无需手动装 FFmpeg**：通过 `PyAV` 自动解码 MP4 / MP3 / MKV / MOV / WAV / M4A / FLAC 等常见音视频。
- **剪映专业版直导对齐**：严格不重叠毫秒级时间轴 + 智能按标点/语速/停顿切分单屏字数 + 自动剔除片尾幻听（如“请不吝点赞”）。
- **国内镜像一键就绪**：自动检测与创建 `~/.zh-speech-to-srt/venv` 隔离环境，并通过 `hf-mirror.com` 国内镜像拉取模型到 `~/.zh-speech-to-srt/models`。
- **可选豆包 AI 校对**：主转写 100% 离线免费；如用户自备火山方舟 `ARK_API_KEY`，还可在面板或 CLI 结合原版文稿做同音错别字智能纠错。

## 第一步：自动检测与一键初始化

先检查隔离环境与本地模型状态：

```bash
python scripts/setup_env.py --check
```

若返回 JSON 中 `"ready"` 为 `false`，运行一键安装（默认创建 `~/.zh-speech-to-srt/venv`，不污染系统 Python）：

```bash
python scripts/setup_env.py
```

可选预拉取 `large-v3-turbo` 模型权重（约 1.6GB，或换 `small` / `medium` 更轻量）：

```bash
python scripts/setup_env.py --download-model large-v3-turbo
```

## 第二步：三种使用模式

### 模式 A：AI 一句话批量转字幕（无需手动激活虚拟环境）

`transcribe.py` 会自动定位隔离虚拟环境并透传执行：

```bash
# 单文件转字幕（在同目录生成同名 .srt）
python scripts/transcribe.py "视频.mp4"

# 批量处理整个文件夹，并额外导出纯文本 .txt
python scripts/transcribe.py "素材文件夹/" --txt

# 低配电脑可选轻量模型，或指定覆盖已有字幕
python scripts/transcribe.py "音频.mp3" --model medium --overwrite
```

常用参数：`--model large-v3-turbo|medium|small`、`--max-chars auto`、`--gap auto`、`--no-vad`、`--no-context`、`--txt`、`--overwrite`、`--hf-mirror / --no-hf-mirror`。

### 模式 B：可视化深色字幕工作台（拖拽文件 + 实时进度 + 字幕预览）

```bash
python scripts/launch_panel.py
```

自动启动本地服务并在浏览器打开 `http://127.0.0.1:18765`（端口占用自动顺延），支持多选文件/文件夹、拖拽上传、参数调节、实时进度日志与在线字幕预览。

### 模式 C：可选大模型字幕纠错（需用户自配 `ARK_API_KEY`）

```bash
python scripts/doubao_fix.py "字幕.srt"
```
> 未配置 `ARK_API_KEY` 时完全不影响模式 A/B 的本地离线转写。
