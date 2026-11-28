---
name: bili-comment-insight
description: 评论区用户痛点聚类与选题挖掘器（纯标准库，零依赖，支持 stdio MCP）。支持离线解析导出的 CSV / JSON / TXT 评论数据，按「求助提问 / 吐槽痛点 / 催更需求 / 夸赞高光」四维归类并结合点赞加权提炼高频痛点关键词，直接生成 Top-10 下期爆款选题、3 秒钩子标题与置顶回复模板。适用于 B站/抖音/小红书运营选品；不适用于自动爬虫抓站。
---

# 评论区用户痛点聚类与选题挖掘器（Bili Comment Insight）

专为知识区 UP 主、产品经理与自媒体编导打造的 **100% 离线评论金矿挖掘机**，把上千条凌乱评论一键转化成**高转化下期选题库 + 置顶评论区互动模板**。

## 一、核心能力

1. **多格式离线导入（零联网、零爬虫违规）**：原生支持 `CSV`、`JSON` 与纯文本 `TXT` 评论文件。
2. **四维意图分桶 + 点赞加权聚类**：
   - `求助提问`（教程步骤/环境报错/参数怎么调）
   - `吐槽痛点`（卡顿/太贵/不清晰/没声音）
   - `催更需求`（下一期/求源码/能不能做某某功能）
   - `夸赞高光`（收藏/干货/丝滑，适合做评论区置顶背书）
3. **直出 Top-10 下期爆款选题 + 3 秒开场 Hook + 置顶回复话术**。
4. **支持 MCP stdio 服务**：提供 `analyze_comments` 标准工具接入。

## 二、三种使用方式

### 1. 黑胶暗房评论洞察工作台
```bash
python scripts/launch.py
```
浏览器打开 `http://127.0.0.1:18810`，直接拖入或粘贴评论文本，即时查看四维意图分布柱状图、痛点热词与可复制的下期选题清单。

### 2. AI 命令行分析导出
```bash
# 环境自检
python scripts/comment_insight.py --check

# 分析导出的评论 CSV/TXT，输出选题报告
python scripts/comment_insight.py analyze "comments.csv" -o "next_topics.md" --json
```

### 3. MCP Server 模式
```bash
python scripts/comment_insight.py --mcp
```
