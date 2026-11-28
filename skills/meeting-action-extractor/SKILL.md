---
name: meeting-action-extractor
description: 会议纪要行动项与甘特排期提取器（纯标准库，零依赖，支持 stdio MCP）。把零散会议转写文本或聊天纪要一键拆解成「核心决议 / 行动项 Action Items（负责人+截止日+优先级）/ 阻塞风险」，并同步导出 Markdown 纪要、CSV 任务表与 Mermaid 甘特排期图。适用于团队周会与项目推进；不适用于长视频播客切片（请用 podcast-chapter-clipper）。
---

# 会议纪要行动项与甘特排期提取器（Meeting Action Extractor）

## 核心能力
1. **三类结论自动拆解**：`核心决议（Decisions）`、`可执行行动项（Owner / Deadline / Priority）`、`阻塞与风险（Risks）`。
2. **三件套一键导出**：Markdown 纪要、Excel 兼容 CSV 排期表、Mermaid `flowchart LR` 阶段推进图。
3. **支持 MCP stdio 服务**：`python scripts/meeting_extractor.py --mcp` 提供 `extract_meeting_actions`。

## 使用方法
```bash
python scripts/meeting_extractor.py --check
python scripts/meeting_extractor.py extract "notes.txt" --json
python scripts/launch.py
```
