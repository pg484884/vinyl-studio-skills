---
name: json-schema-forge
description: JSON 样本一键生成 TS 与 Schema 工具（纯标准库，零依赖，支持 stdio MCP）。粘贴或传入任意嵌套 JSON 响应样本，秒级推导出 TypeScript interface、JSON Schema Draft-07、Python dataclass 与 Pydantic v2 模型。适用于前后端接口联调与文档生成；不适用于 SQL 慢查询优化。
---

# JSON 样本一键生成 TS 与 Schema（JSON Schema Forge）

## 核心能力
1. **四语言/规范同步推导**：一次解析支持 `TypeScript interface`、`JSON Schema Draft-07`、`Python @dataclass` 与 `Pydantic BaseModel`。
2. **嵌套对象与数组联合类型识别**：自动拆分嵌套子结构体与可空字段。
3. **支持 MCP stdio 服务**：`python scripts/schema_forge.py --mcp` 提供 `infer_json_models`。

## 使用方法
```bash
python scripts/schema_forge.py --check
python scripts/schema_forge.py infer "sample.json" --name OrderResp --json
python scripts/launch.py
```
