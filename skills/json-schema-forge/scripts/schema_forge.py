#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""JSON 样本推导 TypeScript / JSON Schema / dataclass / Pydantic v2 模型与 MCP 引擎。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def _pascal(name: str) -> str:
    parts = re.split(r"[^A-Za-z0-9]+", name)
    res = "".join(p[:1].upper() + p[1:] for p in parts if p)
    return res or "Item"


def _infer_schema(val: Any) -> dict[str, Any]:
    if val is None:
        return {"type": "null"}
    if isinstance(val, bool):
        return {"type": "boolean"}
    if isinstance(val, int):
        return {"type": "integer"}
    if isinstance(val, float):
        return {"type": "number"}
    if isinstance(val, str):
        return {"type": "string"}
    if isinstance(val, list):
        if not val:
            return {"type": "array", "items": {}}
        return {"type": "array", "items": _infer_schema(val[0])}
    if isinstance(val, dict):
        props = {str(k): _infer_schema(v) for k, v in val.items()}
        req = [str(k) for k, v in val.items() if v is not None]
        return {"type": "object", "properties": props, "required": req}
    return {"type": "string"}


def _to_ts(val: Any, root_name: str) -> str:
    if not isinstance(val, dict):
        return f"export type {root_name} = {type(val).__name__};"
    lines = [f"export interface {root_name} {{"]
    for k, v in val.items():
        if isinstance(v, bool):
            t = "boolean"
        elif isinstance(v, (int, float)):
            t = "number"
        elif isinstance(v, str):
            t = "string"
        elif v is None:
            t = "unknown | null"
        elif isinstance(v, list):
            t = "unknown[]" if not v else (f"{_pascal(k)}Item[]" if isinstance(v[0], dict) else f"{type(v[0]).__name__.replace('str','string').replace('int','number').replace('float','number').replace('bool','boolean')}[]")
        elif isinstance(v, dict):
            t = "Record<string, unknown>"
        else:
            t = "unknown"
        lines.append(f"  {k}: {t};")
    lines.append("}")
    return "\n".join(lines)


def _py_type(v: Any) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        return f"list[{_py_type(v[0])}]" if v else "list[Any]"
    if isinstance(v, dict):
        return "dict[str, Any]"
    return "Any | None = None"


def _to_python(val: Any, root_name: str, pydantic: bool = False) -> str:
    if not isinstance(val, dict):
        return f"{root_name} = Any"
    header = "from pydantic import BaseModel\nfrom typing import Any\n\nclass " if pydantic else "from dataclasses import dataclass\nfrom typing import Any\n\n@dataclass\nclass "
    base = "(BaseModel):" if pydantic else ":"
    lines = [f"{header}{root_name}{base}"]
    if not val:
        lines.append("    pass")
    for k, v in val.items():
        safe_k = re.sub(r"[^A-Za-z0-9_]", "_", str(k))
        lines.append(f"    {safe_k}: {_py_type(v)}")
    return "\n".join(lines)


def infer_all(raw_json: str, root_name: str = "ApiPayload") -> dict[str, Any]:
    data = json.loads(raw_json)
    schema = {"$schema": "http://json-schema.org/draft-07/schema#", "title": root_name}
    schema.update(_infer_schema(data if not isinstance(data, list) else (data[0] if data else {})))
    sample_obj = data[0] if isinstance(data, list) and data and isinstance(data[0], dict) else data
    return {
        "root_name": root_name,
        "typescript": _to_ts(sample_obj, root_name),
        "json_schema": schema,
        "python_dataclass": _to_python(sample_obj, root_name, pydantic=False),
        "pydantic_v2": _to_python(sample_obj, root_name, pydantic=True),
    }


def _mcp_resp(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def run_mcp_server() -> int:
    tools = [{
        "name": "infer_json_models",
        "description": "从 JSON 样本一键推导 TypeScript interface、JSON Schema Draft-07、dataclass 与 Pydantic v2。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "json_text": {"type": "string"},
                "root_name": {"type": "string", "default": "ApiPayload"},
            },
            "required": ["json_text"],
        },
    }]
    for raw in sys.stdin:
        ln = raw.strip()
        if not ln:
            continue
        req = json.loads(ln)
        rid, method, params = req.get("id"), req.get("method", ""), req.get("params") or {}
        if method == "initialize":
            resp = _mcp_resp(rid, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "json-schema-forge", "version": "1.0.0"}})
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = _mcp_resp(rid, {"tools": tools})
        elif method == "tools/call":
            args = params.get("arguments") or {}
            try:
                data = infer_all(args["json_text"], args.get("root_name", "ApiPayload"))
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
    p = argparse.ArgumentParser(description="JSON 样本生成 TS 与 Schema")
    p.add_argument("--check", action="store_true")
    p.add_argument("--mcp", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    pi = sub.add_parser("infer")
    pi.add_argument("input", nargs="?", default="")
    pi.add_argument("--text", default="")
    pi.add_argument("--name", default="ApiPayload")
    pi.add_argument("--json", action="store_true")
    args = p.parse_args()
    if args.check:
        print(json.dumps({"ok": True, "python": sys.version.split()[0]}))
        return 0
    if args.mcp:
        return run_mcp_server()
    if args.cmd == "infer":
        raw = args.text if args.text else Path(args.input).read_text(encoding="utf-8")
        res = infer_all(raw, args.name)
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else res["typescript"])
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
