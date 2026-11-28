#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""项目环境变量双向体检、脱敏 .env.example 生成与 MCP stdio 引擎。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next"}
CODE_EXTS = {".py", ".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"}

ENV_PATTERNS = [
    re.compile(r"""os\.getenv\(\s*['"]([A-Z0-9_]{2,})['"]"""),
    re.compile(r"""os\.environ(?:\.get)?\(\s*['"]([A-Z0-9_]{2,})['"]|os\.environ\[\s*['"]([A-Z0-9_]{2,})['"]\s*\]"""),
    re.compile(r"""process\.env\.([A-Z0-9_]{2,})"""),
    re.compile(r"""import\.meta\.env\.([A-Z0-9_]{2,})"""),
]
SENSITIVE_NAME_RE = re.compile(r"(KEY|SECRET|TOKEN|PASSWORD|PASS|PWD|CREDENTIAL|AUTH)", re.IGNORECASE)


def parse_env_file(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        ln = raw.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        k, v = ln.split("=", 1)
        k = k.strip().removeprefix("export ").strip()
        values[k] = v.strip().strip('"').strip("'")
    return values


def audit_repo(repo_dir: Path, write_example: bool = False) -> dict[str, Any]:
    if not repo_dir.is_dir():
        raise FileNotFoundError(f"目录不存在: {repo_dir}")

    referenced: dict[str, list[str]] = {}
    for p in repo_dir.rglob("*"):
        if any(part in SKIP_DIRS for part in p.relative_to(repo_dir).parts):
            continue
        if p.is_file() and p.suffix.lower() in CODE_EXTS and p.stat().st_size < 512 * 1024:
            txt = p.read_text(encoding="utf-8", errors="replace")
            rel = p.relative_to(repo_dir).as_posix()
            for pat in ENV_PATTERNS:
                for m in pat.finditer(txt):
                    key = next((g for g in m.groups() if g), "")
                    if key:
                        referenced.setdefault(key, [])
                        if rel not in referenced[key]:
                            referenced[key].append(rel)

    env_vals = parse_env_file(repo_dir / ".env")
    ref_keys = sorted(referenced.keys())
    env_keys = sorted(env_vals.keys())
    missing = [k for k in ref_keys if k not in env_vals]
    unused = [k for k in env_keys if k not in referenced]
    all_keys = sorted(set(ref_keys) | set(env_keys))

    ex_lines = ["# Auto-generated sanitized .env.example by env-config-doctor"]
    for k in all_keys:
        if SENSITIVE_NAME_RE.search(k):
            ex_lines.append(f"{k}=<YOUR_{k}>")
        else:
            val = env_vals.get(k, "")
            ex_lines.append(f"{k}={val if val and len(val) < 40 else ''}")
    example_text = "\n".join(ex_lines) + "\n"
    example_path = repo_dir / ".env.example"
    if write_example:
        example_path.write_text(example_text, encoding="utf-8")

    return {
        "repo": str(repo_dir),
        "referenced_count": len(ref_keys),
        "env_defined_count": len(env_keys),
        "missing_in_env": missing,
        "unused_in_code": unused,
        "references": referenced,
        "example_text": example_text,
        "wrote_example": write_example,
    }


def _mcp_resp(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def run_mcp_server() -> int:
    tools = [{
        "name": "audit_env_config",
        "description": "离线扫描项目源码环境变量引用与 .env 差异，输出缺失/冗余键及脱敏 .env.example。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "default": "."},
                "write_example": {"type": "boolean", "default": False},
            },
        },
    }]
    for raw in sys.stdin:
        ln = raw.strip()
        if not ln:
            continue
        req = json.loads(ln)
        rid, method, params = req.get("id"), req.get("method", ""), req.get("params") or {}
        if method == "initialize":
            resp = _mcp_resp(rid, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "env-config-doctor", "version": "1.0.0"}})
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = _mcp_resp(rid, {"tools": tools})
        elif method == "tools/call":
            args = params.get("arguments") or {}
            try:
                data = audit_repo(Path(args.get("repo_path", ".")), bool(args.get("write_example", False)))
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
    p = argparse.ArgumentParser(description="环境变量体检与 .env.example 生成器")
    p.add_argument("--check", action="store_true")
    p.add_argument("--mcp", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    pa = sub.add_parser("audit")
    pa.add_argument("repo", nargs="?", default=".")
    pa.add_argument("--write-example", action="store_true")
    pa.add_argument("--json", action="store_true")
    args = p.parse_args()
    if args.check:
        print(json.dumps({"ok": True, "python": sys.version.split()[0]}, ensure_ascii=False))
        return 0
    if args.mcp:
        return run_mcp_server()
    if args.cmd == "audit":
        res = audit_repo(Path(args.repo), args.write_example)
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else res["example_text"])
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
