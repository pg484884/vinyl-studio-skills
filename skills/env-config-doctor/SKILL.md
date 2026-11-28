---
name: env-config-doctor
description: 项目环境变量体检与模板生成器（纯标准库，零依赖，支持 stdio MCP）。离线扫描 Python/JS/TS 代码中的环境变量引用并对比 .env 文件，精准揪出缺失变量、冗余配置、硬编码密钥与危险默认值，一键生成安全脱敏的 .env.example。适用于新项目交接、开源发布前体检与 CI 校验；不适用于 Git 密钥深度清理（请用 repo-audit-guardian）。
---

# 项目环境变量体检与模板生成器（Env Config Doctor）

## 核心能力
1. **代码与 `.env` 双向比对**：自动识别 `os.getenv` / `os.environ` / `process.env` / `import.meta.env` 引用的环境变量，对照 `.env` 发现缺失项与孤立项。
2. **硬编码与风险扫描**：排查常见 API Token / 密钥疑似明文写死及危险默认回退值。
3. **自动脱敏生成 `.env.example`**：输出带分组说明的零泄密模板。
4. **支持 MCP stdio 服务**：`python scripts/env_doctor.py --mcp` 提供 `audit_env_config` 工具。

## 使用方法
```bash
python scripts/env_doctor.py --check
python scripts/env_doctor.py audit "." --write-example --json
python scripts/launch.py
```
