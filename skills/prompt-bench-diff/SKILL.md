---
name: prompt-bench-diff
description: AI 提示词 A/B 对比与精简压测器（纯标准库，零依赖，支持 stdio MCP）。离线对比两版 System Prompt 的预估 Token 差值、角色定义、约束边界、输出格式规范与模糊词密度，精准找出冗余废话与冲突规则并生成精简重构建议。适用于 Agent 提示词工程与降本调优；不适用于代码仓库 Token 统计（请用 token-cost-profiler）。
---

# AI 提示词 A/B 对比与精简压测器（Prompt Bench Diff）

## 核心能力
1. **双版本 A/B 评分与 Token 差值对比**：评估角色设定、边界约束、输出格式、反例兜底四大维度（0–100 分）。
2. **模糊词与高耗废话预警**：识别「尽量 / 适当 / 合理 / 最好 / 等等」等弱约束词与重复强调句。
3. **支持 MCP stdio 服务**：`python scripts/prompt_bench.py --mcp` 提供 `compare_prompts`。

## 使用方法
```bash
python scripts/prompt_bench.py --check
python scripts/prompt_bench.py compare --a "v1.txt" --b "v2.txt" --json
python scripts/launch.py
```
