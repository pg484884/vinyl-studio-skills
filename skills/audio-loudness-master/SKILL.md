---
name: audio-loudness-master
description: 口播音频一键降噪与响度标准化工具（纯标准库分析 + 可选 FFmpeg EBU R128 双遍标准化 + stdio MCP 服务）。支持检测 WAV 峰值削波、RMS 响度、静音片段并生成 B站(-14 LUFS)/抖音(-13 LUFS)/播客(-16 LUFS)/广电(-23 LUFS) 处理方案。适用于自媒体口播、播客音频后期与命令行自动化；不适用于人声伴奏四轨分离（请用 vocal-separator）。
---

# 口播音频一键降噪与响度标准化（Audio Loudness Master）

专为 B 站 UP 主、播客主理人与抖音口播创作者打造的 **100% 本地离线音频母带工具**，彻底解决“实拍人声忽大忽小、底噪嗡嗡响、发布后被平台二次压缩变闷”三大痛点。

## 一、核心能力

1. **纯标准库 WAV 声学体检（零第三方依赖）**：直接解析 PCM WAV 文件，秒级输出采样率、声道、峰值（dBFS）、RMS 均方根响度、削波（Clipping）帧数、动态范围与过长静音区间。
2. **四大平台响度预设（EBU R128 双遍精准校准）**：
   - `bilibili`：`-14.0 LUFS` / True Peak `-1.0 dBTP` / LRA `9.0`
   - `douyin`：`-13.0 LUFS` / True Peak `-1.0 dBTP` / LRA `7.0`
   - `podcast`：`-16.0 LUFS` / True Peak `-1.5 dBTP` / LRA `10.0`
   - `broadcast`：`-23.0 LUFS` / True Peak `-2.0 dBTP` / LRA `7.0`
3. **可选语音降噪链**：开启 `--denoise` 自动串联 `highpass=f=80`（切除喷麦与空调低频轰鸣）+ `afftdn`（频谱自适应人声降噪）。
4. **双模式运行**：支持本地黑胶声学工作台（Web Audio 波形与指标实时预览），以及标准 **MCP stdio JSON-RPC 2.0** 工具接入（`Machine Pay` / AI Agent 直接调用）。

## 二、三种使用方式

### 1. 黑胶暗房可视化工作台
```bash
python scripts/launch.py
```
浏览器打开 `http://127.0.0.1:18808`，可直接拖入本地音频试听波形、查看峰值与建议预设，一键复制可执行的 `FFmpeg` 双遍标准化命令。

### 2. AI 命令行分析与批处理
```bash
# 环境自检
python scripts/loudness_engine.py --check

# 分析本地 WAV 响度与削波情况
python scripts/loudness_engine.py analyze "demo.wav" --preset bilibili --json

# 使用内置 FFmpeg 执行降噪 + EBU R128 响度标准化输出
python scripts/loudness_engine.py normalize "raw.wav" -o "master.wav" --preset bilibili --denoise
```

### 3. MCP Server 模式（Agent / Machine Pay 调用）
```bash
python scripts/loudness_engine.py --mcp
```
提供 `analyze_wav_loudness`、`build_loudnorm_command` 两个标准 MCP 工具。
