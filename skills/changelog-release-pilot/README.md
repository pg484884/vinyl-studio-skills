# Changelog Release Pilot · Git 提交自动生成双语发版日志

纯 Python 标准库零依赖离线运行，支持读取本地 Git 仓库或提交文本，按 Conventional Commits 分组、推算语义化版本号，并同步生成中英文 Release Notes、CHANGELOG 区块与宣发短文案。

## 快速开始

```bash
# 环境自检
python scripts/changelog_engine.py --check

# 从当前 Git 仓库生成双语发版日志
python scripts/changelog_engine.py generate --repo "." --last 20 -o RELEASE_NOTES.md

# 启动本地可视化工作台（端口 18809）
python scripts/launch.py

# 启动 MCP stdio 服务
python scripts/changelog_engine.py --mcp
```
