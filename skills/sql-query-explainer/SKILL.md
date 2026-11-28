---
name: sql-query-explainer
description: SQL 慢查询体检与索引优化顾问（纯标准库，零依赖，支持 stdio MCP）。静态解析 SELECT/JOIN/WHERE/ORDER BY 语句，精准定位 SELECT *、左模糊 LIKE '%x'、无 WHERE/LIMIT 全表扫描、列函数包裹与隐式 OR 索引失效，直接给出可执行的复合 CREATE INDEX 建议。适用于后端排查慢 SQL 与代码评审；不适用于直接连接生产数据库执行压测。
---

# SQL 慢查询体检与索引优化顾问（SQL Query Explainer）

## 核心能力
1. **7 大慢查询反模式离线检测**：`SELECT *`、左模糊通配符 `LIKE '%...'`、`WHERE` 列上套函数导致索引失效、`OR` 跨列全表扫描、缺少 `LIMIT`、`NOT IN / !=` 负向扫描与隐式笛卡尔积。
2. **复合索引自动推荐**：按等值列优先、范围/排序列居后的最左前缀原则生成 `CREATE INDEX`。
3. **支持 MCP stdio 服务**：`python scripts/sql_auditor.py --mcp` 提供 `audit_sql_query`。

## 使用方法
```bash
python scripts/sql_auditor.py --check
python scripts/sql_auditor.py audit --sql "SELECT * FROM orders WHERE YEAR(created_at)=2026 AND status='paid' ORDER BY id DESC" --json
python scripts/launch.py
```
