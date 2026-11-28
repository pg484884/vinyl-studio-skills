# 黑胶唱片动画 · 离线无损导出 MP4 (`vinyl-record-animator`)

专为音乐博主、播客主理人与短视频创作者打造的离线黑胶唱片动画生成工作台。

## 为什么选择本工作台
- **零依赖即开即用**：纯 Python 标准库本地起服 + 单文件 HTML5 渲染器（内嵌 `mp4-muxer`）。
- **逐帧渲染不掉帧**：通过本地 `http://127.0.0.1` 激活浏览器 `WebCodecs (VideoEncoder)` 逐帧编码为标准 MP4，比传统录屏更清晰流畅。
- **隐私安全**：图片、音频与渲染全程留在本机浏览器内存完成，绝不上传云端。

## 启动方式
```bash
python scripts/launch.py
```
推荐在 **Microsoft Edge** 或 **Google Chrome**（桌面最新版）中打开，以获得最佳的 WebCodecs 硬件编码导出体验。
