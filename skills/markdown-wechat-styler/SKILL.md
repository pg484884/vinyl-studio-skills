---
name: markdown-wechat-styler
description: Markdown 转公众号暗黑排版器（纯标准库，零依赖，支持 stdio MCP）。把普通 Markdown 一键转换成带内联 CSS 样式的富文本 HTML，支持黑胶暗黑/极简纸感/科技蓝三大主题，复制即粘进微信公众号、知乎与掘金编辑器不丢样式。适用于技术博主与自媒体发文；不适用于学术 Word 排版。
---

# Markdown 转公众号暗黑排版器（Markdown WeChat Styler）

## 核心能力
1. **纯标准库 Markdown 解析 + 内联样式注入**：标题、加粗、行内代码、代码块、引用块、列表全部转成微信公众平台兼容的内联 `style` HTML。
2. **三大主题预设**：`vinyl-dark`（黑胶流金暗调）、`paper-minimal`（极简暖纸）、`tech-blue`（技术蓝）。
3. **支持 MCP stdio 服务**：`python scripts/wechat_styler.py --mcp` 提供 `render_wechat_html`。

## 使用方法
```bash
python scripts/wechat_styler.py --check
python scripts/wechat_styler.py render "post.md" --theme vinyl-dark -o "post_wechat.html"
python scripts/launch.py
```
