---
name: token-cost-profiler
description: AI编程上下文瘦身与Token成本诊断工具（面向 Claude Code / Cursor / Codex / Antigravity 开发者，纯标准库零依赖）。本地离线秒扫整个代码仓库，精准定位最耗 Token 的黑洞文件与目录，估算各大模型单次全仓上下文成本，并一键生成优化版 .aiignore 规则与黑胶深色 HTML 诊断仪表盘。适用于降低 AI 编程 API 账单与防止上下文爆窗；不适用于代码密钥安全审计（请用 repo-audit-guardian）。
---

# AI 编程上下文瘦身与 Token 体检（Token Cost Profiler）

专为高频使用 Claude Code、Cursor、Windsurf、Codex 等 AI 编程工具的程序员打造的 **100% 本地离线省钱刚需插件**，解决“随便问个小问题却烧掉几十万 Token、上下文爆窗降智”痛点。

## 核心功能
1. **中英+代码混合 Token 精准估算**：离线快速扫描全仓库所有源码与配置文件，按目录聚合体积与 Token 消耗排行。
2. **上下文黑洞雷达**：自动抓出拖垮模型预算的元凶（`package-lock.json`/`yarn.lock`、构建产物 `dist/`、未压缩大 JSON/CSV、日志与二进制残留）。
3. **立省比例与模型费率对比**：直观对比瘦身前后的 Token 数及主流模型单次全仓读取预估费用。
4. **一键生成瘦身规则与可视化报告**：支持输出黑胶深色 HTML 成本体检仪表盘，以及一键生成安全的 `.aiignore` 规则（不覆盖已有文件）。

## 使用方法（纯标准库零依赖）

```bash
# 1. 环境自检
python scripts/profile_tokens.py --check

# 2. 扫描当前项目并输出黑胶深色 HTML 诊断报告
python scripts/profile_tokens.py ./my-project --html token-report.html

# 3. 检查是否超出 128K 上下文窗口并一键生成 .aiignore 瘦身规则
python scripts/profile_tokens.py ./my-project --budget 128000 --write-ignore
```
