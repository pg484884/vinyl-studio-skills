---
name: podcast-chapter-clipper
description: 播客、B站长视频与直播录屏的高光金句切条及章节目录生成器（纯标准库，零依赖）。导入 .srt 或 .vtt 字幕，离线自动识别话题转折与金句高光，生成 B站/YouTube 00:00 章节目录、Top-N 切片时间表（CSV/MD）、一键 FFmpeg 切条脚本（本机有 FFmpeg 时支持直接切出多条独立 MP4），并附可视化黑胶工作台。适用于中长视频分发矩阵切片；不适用于语音识别生字幕（请用 zh-speech-to-srt）。
---

# 播客长视频金句切条与章节工具（Podcast Chapter Clipper）

专为 B 站 UP 主、播客主理人、访谈号与知识直播切片团队打造的 **100% 离线零依赖中长视频分发引擎**，把 1 小时访谈/播客在 3 秒内拆成「B 站进度条章节目录 + N 条高传播短视频切片时间点」。

## 核心亮点
1. **完整语义边界对齐**：严格对齐句首句尾与自然停顿时间，绝不把说话切在半截。
2. **B 站 / YouTube 章节一键出**：自动输出符合 `00:00 章节标题` 规范的简介目录。
3. **直出 FFmpeg 批切脚本（有 FFmpeg 可直接出成片）**：生成跨平台 `cut_clips.bat` 与 `cut_clips.sh`，若传入 `--render "原视频.mp4"` 且本机检测到 `ffmpeg`/`imageio-ffmpeg`，直接切出多条独立短视频 MP4。

## 模式一：AI 命令行一键策划与切条（纯标准库）

```bash
# 环境自检
python scripts/clip_planner.py --check

# 分析长视频字幕，生成 Top-5 高光切条清单 + B站章节目录 + FFmpeg 脚本
python scripts/clip_planner.py "一小时播客.srt" --top 5 --min-sec 25 --max-sec 75 -o "./clips_plan"

# 如果本机已装 ffmpeg / imageio-ffmpeg，直接一步切出真实 MP4 短视频切片
python scripts/clip_planner.py "一小时播客.srt" --top 5 -o "./clips_out" --render "一小时播客.mp4"
```

## 模式二：黑胶深色可视化切条工作台

```bash
python scripts/launch.py
```
拖入 `.srt`/`.vtt` 字幕即可预览全部章节时间轴与高光金句片段，点击一键复制 B 站简介章节或下载切条清单。
