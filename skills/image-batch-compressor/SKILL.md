---
name: image-batch-compressor
description: 自媒体多平台封面裁剪与尺寸体检工具（纯标准库二进制头解析，零 Pillow 依赖，支持 stdio MCP）。离线读取 PNG/JPEG/GIF/WEBP 宽高、长宽比与体积，对照 B站(16:9)/抖音(9:16)/小红书(3:4)/公众号(2.35:1) 合规标准输出体检报告，并自动生成 FFmpeg 无损裁剪压缩脚本。适用于多平台分发运营；不适用于从零绘制封面图（请用 cover-craft-studio）。
---

# 自媒体多平台封面裁剪与尺寸体检（Image Batch Compressor）

## 核心能力
1. **零 Pillow 纯标准库解析图片二进制头**：毫秒级读取 `PNG`、`JPEG`、`GIF`、`WEBP` 真实分辨率、比例与体积。
2. **四大平台尺寸合规校验**：`bilibili` (`16:9`, <=5MB)、`douyin` (`9:16`, <=10MB)、`xiaohongshu` (`3:4`, <=10MB)、`wechat` (`2.35:1`, <=5MB)。
3. **自动生成 FFmpeg 裁剪与 WebP/JPEG 瘦身命令**，支持 MCP stdio (`audit_media_dimensions`)。

## 使用方法
```bash
python scripts/image_auditor.py --check
python scripts/image_auditor.py audit "./covers" --platform xiaohongshu --json
python scripts/launch.py
```
