# Audio Loudness Master · 口播音频一键降噪与响度标准化

`audio-loudness-master` 是黑胶效率工坊出品的离线音频母带与 EBU R128 响度校准工具，同时支持 **本地 Web Audio 工作台**、**CLI 命令行** 与 **MCP stdio 工具协议**。

## 快速开始

```bash
# 1. 环境自检（检查 Python 与本机 FFmpeg 可用性）
python scripts/loudness_engine.py --check

# 2. 离线体检 WAV（纯 Python 标准库，无需任何依赖）
python scripts/loudness_engine.py analyze "voice.wav" --preset bilibili

# 3. 执行降噪 + 双遍响度标准化（需本机 PATH 中有 ffmpeg）
python scripts/loudness_engine.py normalize "voice.wav" -o "voice_master.wav" --preset bilibili --denoise

# 4. 启动黑胶暗房可视化工作台
python scripts/launch.py

# 5. 启动 MCP stdio 服务
python scripts/loudness_engine.py --mcp
```

## 平台响度参考表

| 预设名 | 适用平台 | 目标综合响度 | 真实峰值上限 |
| :--- | :--- | :---: | :---: |
| `bilibili` | B 站 / YouTube | `-14.0 LUFS` | `-1.0 dBTP` |
| `douyin` | 抖音 / 快手 / 视频号 | `-13.0 LUFS` | `-1.0 dBTP` |
| `podcast` | 小宇宙 / Apple Podcasts | `-16.0 LUFS` | `-1.5 dBTP` |
| `broadcast` | 广电与课程母带 | `-23.0 LUFS` | `-2.0 dBTP` |
