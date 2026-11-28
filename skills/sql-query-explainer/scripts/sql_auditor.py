#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SQL 静态慢查询体检、索引失效告警、CREATE INDEX 推荐与 MCP stdio 引擎。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def audit_sql(sql: str) -> dict[str, Any]:
    clean = " ".join(sql.strip().split())
    if not clean:
        raise ValueError("SQL 为空")
    upper = clean.upper()
    issues: list[dict[str, str]] = []

    if re.search(r"\bSELECT\s+\*", upper):
        issues.append({"severity": "MEDIUM", "rule": "SELECT_STAR", "msg": "使用了 SELECT *，易引发回表与无效网络传输，建议显式列出所需字段。"})
    if re.search(r"\bLIKE\s+['\"]%", upper):
        issues.append({"severity": "HIGH", "rule": "LEADING_WILDCARD", "msg": "LIKE 以 % 开头会导致 B+Tree 索引彻底失效，全表扫描；可改前缀匹配或全文索引。"})
    if re.search(r"\bWHERE\b.*\b(YEAR|MONTH|DATE|LOWER|UPPER|SUBSTR|COALESCE)\s*\(", upper):
        issues.append({"severity": "HIGH", "rule": "FUNC_ON_COLUMN", "msg": "WHERE 条件列上包裹了函数，索引无法命中；请改为范围比较（如 created_at >= '2026-01-01'）。"})
    if re.search(r"\bOR\b", upper) and "WHERE" in upper:
        issues.append({"severity": "MEDIUM", "rule": "OR_SCAN", "msg": "WHERE 中存在 OR，若两侧列未分别建索引易退化为全表扫描，建议拆分为 UNION ALL。"})
    if re.search(r"\b(NOT\s+IN|!=|<>)\b", upper):
        issues.append({"severity": "MEDIUM", "rule": "NEGATIVE_PREDICATE", "msg": "负向条件（NOT IN / != / <>）命中率低时易走全表扫描，可考虑 LEFT JOIN ... IS NULL。"})
    if upper.startswith("SELECT") and "WHERE" not in upper and "LIMIT" not in upper:
        issues.append({"severity": "HIGH", "rule": "UNBOUNDED_SELECT", "msg": "SELECT 既无 WHERE 也无 LIMIT，存在全表拉爆内存风险。"})
    elif upper.startswith("SELECT") and "LIMIT" not in upper:
        issues.append({"severity": "LOW", "rule": "MISSING_LIMIT", "msg": "列表查询建议补充 LIMIT 分页限制。"})

    tbl_m = re.search(r"\bFROM\s+`?([A-Za-z0-9_]+)`?", clean, re.IGNORECASE)
    table = tbl_m.group(1) if tbl_m else "target_table"

    eq_cols = re.findall(r"([A-Za-z0-9_]+)\s*=\s*(?:'[^']*'|\"[^\"]*\"|\d+|\?)", clean)
    ord_m = re.search(r"\bORDER\s+BY\s+([A-Za-z0-9_]+)", clean, re.IGNORECASE)
    idx_cols: list[str] = []
    for c in eq_cols:
        if c not in idx_cols and c.upper() not in ("1", "0", "TRUE", "FALSE"):
            idx_cols.append(c)
    if ord_m and ord_m.group(1) not in idx_cols:
        idx_cols.append(ord_m.group(1))

    rec_index = (
        f"CREATE INDEX idx_{table}_{'_'.join(idx_cols[:3])} ON {table} ({', '.join(idx_cols[:3])});"
        if idx_cols else f"-- 请补充高选择性 WHERE 条件后再为 {table} 建复合索引"
    )
    score = max(10, 100 - sum(25 if i["severity"] == "HIGH" else (12 if i["severity"] == "MEDIUM" else 5) for i in issues))
    return {
        "table": table,
        "health_score": score,
        "issues": issues,
        "recommended_index_sql": rec_index,
        "indexed_columns_order": idx_cols[:3],
    }


def _mcp_resp(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def run_mcp_server() -> int:
    tools = [{
        "name": "audit_sql_query",
        "description": "静态排查 SQL 慢查询隐患并生成遵循最左前缀原则的复合索引 SQL。",
        "inputSchema": {
            "type": "object",
            "properties": {"sql": {"type": "string"}},
            "required": ["sql"],
        },
    }]
    for raw in sys.stdin:
        ln = raw.strip()
        if not ln:
            continue
        req = json.loads(ln)
        rid, method, params = req.get("id"), req.get("method", ""), req.get("params") or {}
        if method == "initialize":
            resp = _mcp_resp(rid, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "sql-query-explainer", "version": "1.0.0"}})
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = _mcp_resp(rid, {"tools": tools})
        elif method == "tools/call":
            args = params.get("arguments") or {}
            try:
                data = audit_sql(args["sql"])
                resp = _mcp_resp(rid, {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}], "isError": False})
            except Exception as exc:
                resp = _mcp_resp(rid, {"content": [{"type": "text", "text": f"ERROR: {exc}"}], "isError": True})
        elif rid is not None:
            resp = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}}
        else:
            continue
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="SQL 慢查询静态体检顾问")
    p.add_argument("--check", action="store_true")
    p.add_argument("--mcp", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    pa = sub.add_parser("audit")
    pa.add_argument("--sql", default="")
    pa.add_argument("file", nargs="?", default="")
    pa.add_argument("--json", action="store_true")
    args = p.parse_args()
    if args.check:
        print(json.dumps({"ok": True, "python": sys.version.split()[0]}))
        return 0
    if args.mcp:
        return run_mcp_server()
    if args.cmd == "audit":
        sql = args.sql or Path(args.file).read_text(encoding="utf-8")
        print(json.dumps(audit_sql(sql), ensure_ascii=False, indent=2))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
