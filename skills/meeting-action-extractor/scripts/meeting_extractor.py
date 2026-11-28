#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""会议纪要决议/行动项/风险拆解、CSV 排期导出与 MCP stdio 引擎。"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from pathlib import Path
from typing import Any

OWNER_RE = re.compile(r"@([\w\u4e00-\u9fff]{1,16})|(?:负责人|由|请)\s*[:：]?\s*([\u4e00-\u9fffA-Za-z]{2,8})")
DATE_RE = re.compile(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}月\d{1,2}日|周[一二三四五六日天]|今天|明天|本周[一二三四五]?|下周[一二三四五]?)")


def extract_meeting(text: str) -> dict[str, Any]:
    decisions: list[str] = []
    actions: list[dict[str, str]] = []
    risks: list[str] = []

    for raw in text.splitlines():
        ln = raw.strip().lstrip("-*•0123456789.、 ")
        if not ln:
            continue
        if any(k in ln for k in ("风险", "阻塞", "卡点", "注意", "延期", "待确认")):
            risks.append(ln)
        if any(k in ln for k in ("决定", "敲定", "一致同意", "确认采用", "定稿", "结论")):
            decisions.append(ln)
        if any(k in ln for k in ("负责", "需要", "完成", "提交", "上线", "准备", "跟进", "TODO", "@")) or DATE_RE.search(ln):
            om = OWNER_RE.search(ln)
            owner = next((g for g in om.groups() if g), "待认领") if om else "待认领"
            dm = DATE_RE.search(ln)
            due = dm.group(1) if dm else "待定"
            prio = "P0" if any(w in ln for w in ("紧急", "立刻", "今天", "明天", "P0", "优先")) else "P1"
            actions.append({"task": ln, "owner": owner, "due": due, "priority": prio})

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Priority", "Owner", "Due", "Task"])
    for a in actions:
        writer.writerow([a["priority"], a["owner"], a["due"], a["task"]])

    mermaid = ["flowchart LR"]
    for idx, a in enumerate(actions[:6], 1):
        safe_t = a["task"].replace('"', "'")[:24]
        mermaid.append(f'  T{idx}["{a["owner"]} | {a["due"]} | {safe_t}"]')
        if idx > 1:
            mermaid.append(f"  T{idx - 1} --> T{idx}")

    return {
        "decisions": decisions,
        "actions": actions,
        "risks": risks,
        "csv": buf.getvalue(),
        "mermaid": "\n".join(mermaid),
    }


def _mcp_resp(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def run_mcp_server() -> int:
    tools = [{
        "name": "extract_meeting_actions",
        "description": "从零散会议纪要提取核心决议、带责任人与截止日的行动项 CSV 与风险提示。",
        "inputSchema": {
            "type": "object",
            "properties": {"notes_text": {"type": "string"}},
            "required": ["notes_text"],
        },
    }]
    for raw in sys.stdin:
        ln = raw.strip()
        if not ln:
            continue
        req = json.loads(ln)
        rid, method, params = req.get("id"), req.get("method", ""), req.get("params") or {}
        if method == "initialize":
            resp = _mcp_resp(rid, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "meeting-action-extractor", "version": "1.0.0"}})
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = _mcp_resp(rid, {"tools": tools})
        elif method == "tools/call":
            args = params.get("arguments") or {}
            try:
                data = extract_meeting(args["notes_text"])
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
    p = argparse.ArgumentParser(description="会议纪要行动项提取器")
    p.add_argument("--check", action="store_true")
    p.add_argument("--mcp", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    pe = sub.add_parser("extract")
    pe.add_argument("input", nargs="?", default="")
    pe.add_argument("--text", default="")
    pe.add_argument("--json", action="store_true")
    args = p.parse_args()
    if args.check:
        print(json.dumps({"ok": True, "python": sys.version.split()[0]}))
        return 0
    if args.mcp:
        return run_mcp_server()
    if args.cmd == "extract":
        txt = args.text.replace("\\n", "\n") if args.text else Path(args.input).read_text(encoding="utf-8")
        print(json.dumps(extract_meeting(txt), ensure_ascii=False, indent=2))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
