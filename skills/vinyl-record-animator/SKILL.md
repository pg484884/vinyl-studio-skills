---
name: vinyl-record-animator
description: 一键生成高清不掉帧的黑胶唱片旋转动画 MP4 视频（音乐翻唱、播客封面、歌单视频、短视频片头神器）。内置零依赖本地工作台与 WebCodecs + mp4-muxer 逐帧离线渲染引擎，支持自定义唱片封面、画幅尺寸、转速与背景导出 MP4。适用于制作唱片旋转动画与音乐视觉视频；不适用于视频抽音（请用 video-to-audio）或 AI 人声伴奏分离（请用 vocal-separator）。
---

# 黑胶唱片动画工作台（Vinyl Record Animator）

100% 本地离线生成高清、丝滑不掉帧的黑胶唱片旋转动画 MP4，专为音乐博主、翻唱 UP 主、播客创作者、白噪音/歌单视频制作设计。

## 核心优势
- **零外部依赖**：无需安装 FFmpeg、无需 Node.js、无需任何 Python 第三方库，解压即用。
- **不掉帧逐帧编码**：内嵌 MIT 开源 `mp4-muxer` 与浏览器原生 `WebCodecs (VideoEncoder)`，离线逐帧渲染封装为标准 MP4，彻底解决录屏卡顿掉帧问题。
- **跨平台安全上下文**：通过 `scripts/launch.py` 在 `http://127.0.0.1` 本地安全上下文启动，自动优先唤醒 Chrome / Edge 激活硬解/WebCodecs 导出能力，支持 Windows、macOS、Linux。

## 快速启动

先执行环境检测确认页面资产与可用浏览器：

```bash
python scripts/launch.py --check
```

启动本地黑胶动画工作台并自动打开浏览器：

```bash
python scripts/launch.py
```

可选参数：
- `--port 18802`：指定起始端口（默认 18802，被占用时自动顺延）。
- `--no-browser`：只启动本地 HTTP 服务，输出访问 URL 供用户手动打开。
- `--check`：返回 JSON 环境检查结果（Python 版本、资产文件、检测到的 Chromium/Chrome/Edge 路径）。

## 给用户的使用指引（启动后提示）
1. 在打开的页面中上传一张专辑封面 / 人物图片（支持拖拽）。
2. 选择画幅比例（横屏 16:9 / 竖屏 9:16 / 方形 1:1 等）、旋转速度与唱片/背景样式。
3. 点击导出 **MP4**，浏览器会通过 WebCodecs 离线逐帧渲染并自动保存高清 MP4（若浏览器未弹出系统保存框，请使用最新版 Chrome 或 Edge）。
