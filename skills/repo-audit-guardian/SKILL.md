---
name: repo-audit-guardian
description: 程序员、独立开发者与 AI Skill 创作者的发布前代码安全脱敏与项目体检工具（纯标准库，零依赖）。支持秒级扫描 25+ 高危密钥泄露（API Key/私钥/数据库密码/JWT/Token）、硬编码本机路径、.env 误提交、Python 语法与 JSON 校验，并内置 SkillPay 上架合规专项模式与可视化 HTML 报告。适用于 GitHub 开源发版前与 SkillPay 上架前体检；不适用于线上运行时渗透测试或二进制逆向。
---

# 代码发布前安全脱敏与体检工具（Repo Audit Guardian）

专为程序员、Vibe Coding 开发者与 Skill 创作者打造的 **“发版前最后一道安全防线”**，100% 本地离线纯 Python 标准库扫描，防止将个人 API Key、商户私钥、数据库密码、本机用户名路径或超大冗余文件提交到 GitHub 或上传到平台。

## 核心能力
1. **25+ 高危密钥与隐私识别（报告自动脱敏打码）**：精准扫描 OpenAI / Anthropic / GitHub PAT / AWS AKIA / Stripe / JWT / RSA-EC-SSH 私钥块 / 带密码数据库连接串 / 通用 Secret 赋值 / 代理端口 / 本机私有路径。
2. **SkillPay 上架专项体检 (`--mode skillpay`)**：一键核验根目录 `SKILL.md`、YAML Frontmatter、单文件 ≤ 512KB、总包 ≤ 3MB、禁止缓存目录与二进制文件。
3. **语法与结构门禁**：零残留编译检查全部 `.py` 文件、校验 `.json` 语法、并支持一键从 `.env` 生成安全无值的 `.env.example`。
4. **Git `pre-commit` 防线**：一条命令挂载本地提交前拦截钩子，写错密钥直接阻断 `git commit`。

## 快速使用

```bash
# 1. 环境自检
python scripts/audit.py --check

# 2. 扫描任意代码仓库（并生成黑胶深色可视化 HTML 安全报告）
python scripts/audit.py ./my-project --html security-report.html --strict

# 3. SkillPay 上架前专项体检（校验 SKILL.md / 512KB / 3MB / 脱敏）
python scripts/audit.py ./my-skill --mode skillpay --strict --html skillpay-check.html

# 4. 自动为含 .env 的项目提取安全的 .env.example（不含任何真实密钥值）
python scripts/audit.py ./my-project --generate-env-example

# 5. 一键挂载 Git 提交前安全拦截钩子（CI/本地通用）
python scripts/install_hook.py --repo ./my-project
```
