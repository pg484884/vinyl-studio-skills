# Bili Comment Insight · 评论区用户痛点聚类与选题挖掘器

纯 Python 标准库零依赖离线工具，从导出或复制的 B站/抖音/小红书评论中，按点赞权重自动提炼用户痛点、四维意图分布、Top-10 下期选题与置顶互动话术。

## 快速开始

```bash
# 环境自检
python scripts/comment_insight.py --check

# 解析评论文件（支持 .csv / .json / .txt）
python scripts/comment_insight.py analyze "comments.csv" -o "insight_report.md"

# 启动可视化黑胶工作台（端口 18810）
python scripts/launch.py

# 启动 MCP stdio 服务
python scripts/comment_insight.py --mcp
```
