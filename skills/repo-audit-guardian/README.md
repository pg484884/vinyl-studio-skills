# 代码发布前安全脱敏与体检工具 (`repo-audit-guardian`)

100% 纯 Python 标准库实现，零外部依赖，离线守护代码仓库与 Skill 发布安全。

## 常用命令
```bash
# 常规代码仓库发版前扫描 + 导出 HTML 报告
python scripts/audit.py /path/to/repo --html report.html --strict

# SkillPay 上架包合规体检
python scripts/audit.py /path/to/skill --mode skillpay --strict

# 安装 Git pre-commit 拦截钩子
python scripts/install_hook.py --repo /path/to/repo
```
