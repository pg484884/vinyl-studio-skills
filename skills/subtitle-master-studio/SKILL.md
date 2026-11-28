---
name: subtitle-master-studio
description: 本地离线字幕精修、口播去水词与多格式转换工作台（纯 Python 标准库，零依赖）。支持一键清除中文口播语气词与结巴重复词、单屏字数重排断句、时间轴整体平移与倍速重算、自定义同音词纠错词典，以及一键导出剪映兼容 SRT / WebVTT / 爆款 ASS 特效字幕 / LRC 歌词 / B站章节目录。适用于口播视频、播客与长视频字幕后期；不适用于语音识别生字幕（请用 zh-speech-to-srt）。
---

# 字幕精修去水词与剪映双语工具（Subtitle Master Studio）

专为抖音、快手、B站口播博主与播客剪辑师打造的 **100% 离线零依赖字幕后期精修工坊**，彻底解决 AI 转写字幕满屏“呃/啊/那个”、单屏过长遮挡画面、倍速剪辑后时间轴错位、多平台格式转换繁琐等痛点。

## 模式一：黑胶深色可视化精修工作台（零依赖开箱即用）

```bash
python scripts/launch.py
```

打开本地工作台（`http://127.0.0.1:18803`），支持拖入或粘贴 `.srt` / `.vtt` 文件：
- 一键去除口播水词与气口重复，右侧实时显示清洗高亮 Diff；
- 一键调整单屏最大字数、整体平移时间轴或按倍速缩放；
- 支持双击单条文本就地精修，并导出剪映兼容 SRT、ASS 特效字幕、VTT、LRC 或纯文稿 TXT。

## 模式二：AI 一句话命令行批处理（全纯标准库，无需安装任何包）

```bash
# 1. 环境自检
python scripts/srt_polish.py --check

# 2. 字幕健康体检（条数、时长、平均字速、超长行与时间轴重叠告警）
python scripts/srt_polish.py stats "原字幕.srt"

# 3. 清除口播水词/语气词并应用自定义替换词典（支持通配批量）
python scripts/srt_polish.py clean "原字幕.srt" -o "精修.srt" --drop-empty --dict custom_terms.json

# 4. 按竖屏/横屏重排断句（按字符比例精确插值时间戳）
python scripts/srt_polish.py reflow "精修.srt" -o "竖屏断句.srt" --max-chars 14 --min-chars 4

# 5. 剪辑加片头或1.25倍速后同步校准时间轴
python scripts/srt_polish.py shift "竖屏断句.srt" -o "同步.srt" --offset-ms 1500 --speed 1.25

# 6. 一键转出 ASS 特效字幕 / VTT / LRC / B站章节目录 / 口播文稿
python scripts/srt_polish.py convert "同步.srt" --to ass --preset yellow-pop -o "成片.ass"
python scripts/srt_polish.py convert "同步.srt" --to chapters -o "B站章节.txt"
```

> 所有输出 `.srt` 均默认采用 **UTF-8 with BOM + CRLF** 并强制保证时间戳毫秒级严格递增不重叠，剪映专业版、PR、FCPX 导入零乱码零错位。
