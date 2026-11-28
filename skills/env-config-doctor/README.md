# Env Config Doctor · 项目环境变量体检与模板生成器

纯 Python 标准库零依赖运行，双向核对源码环境变量与 `.env`，自动生成脱敏 `.env.example`，并支持 stdio MCP 服务（`--mcp`）与黑胶工作台（端口 `18811`）。

```bash
python scripts/env_doctor.py audit "." --write-example
python scripts/launch.py
python scripts/env_doctor.py --mcp
```
