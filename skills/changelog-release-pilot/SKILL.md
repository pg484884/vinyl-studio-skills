---
name: changelog-release-pilot
description: Git 提交自动生成双语发版日志工具（纯标准库，零依赖，支持 stdio MCP）。支持直连本地 Git 仓库读取提交范围或粘贴 Commit 列表，自动按 Conventional Commits 分类、推算语义化版本号（SemVer），并同步输出中英文 GitHub Release Notes、CHANGELOG.md 区块与即刻/小红书发版短文案。适用于独立开发者周更发版与开源项目维护；不适用于仓库密钥安全体检（请用 repo-audit-guardian）。
---

# Git 提交自动生成双语发版日志（Changelog Release Pilot）

专为独立开发者与开源作者打造的 **100% 本地离线发版助手**，把杂乱的 `git log` 一键变成体面的 **中英双语 GitHub Release Notes + CHANGELOG.md + 宣发短文案**。

## 一、核心能力

1. **Git 仓库直读 / 纯文本离线解析**：自动调用本地 `git log` 指定区间（如 `v1.0.0..HEAD` 或 `--since "7 days ago"`），也可直接粘贴提交记录离线解析。
2. **Conventional Commits 智能分组 + SemVer 建议**：识别 `feat` / `fix` / `perf` / `refactor` / `docs` / `chore` 与 `BREAKING CHANGE` / `!:`，给出 `major / minor / patch` 升级判断与下一个建议版本号。
3. **三合一同步导出**：
   - 中英双语 GitHub Release Notes（Markdown）
   - 标准 `CHANGELOG.md` 增量区块
   - 独立开发者发版宣发文案（可直接发 X / 朋友圈 / 开源社区）
4. **支持 MCP stdio 服务（Agent / Machine Pay 调用）**：提供 `generate_bilingual_release` 工具。

## 二、三种使用方式

### 1. 黑胶暗房可视化发版工作台
```bash
python scripts/launch.py
```
浏览器打开 `http://127.0.0.1:18809`，粘贴 `git log --oneline` 即可实时渲染中英双语 Release Notes 与宣发文案。

### 2. AI 命令行一键生成
```bash
# 环境自检
python scripts/changelog_engine.py --check

# 读取本地 Git 仓库最近提交生成双语发版日志
python scripts/changelog_engine.py generate --repo "." --version "v1.2.0" -o "RELEASE_NOTES.md"

# 直接从文本解析
python scripts/changelog_engine.py generate --text "feat: 新增离线音频体检\nfix: 修复中文路径编码" --json
```

### 3. MCP Server 模式
```bash
python scripts/changelog_engine.py --mcp
```
