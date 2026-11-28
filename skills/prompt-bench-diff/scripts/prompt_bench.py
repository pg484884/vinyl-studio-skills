#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""System Prompt A/B 评分对比、模糊指令体检与 MCP stdio 引擎。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

WEASEL_WORDS = ["尽量", "适当", "合理", "最好", "等等", "酌情", "尽可能", "maybe", "try to", "if possible", "etc"]
ROLE_KWS = ["你是", "作为", "扮演", "You are", "Act as"]
FORMAT_KWS = ["JSON", "Markdown", "格式", "字段", "表格", "Schema", "返回", "output"]
CONSTRAINT_KWS = ["严禁", "禁止", "不要", "必须", "只", "NEVER", "MUST", "ONLY", "Do not"]
EDGE_KWS = ["如果", "异常", "报错", "失败", "缺少", "为空", "fallback", "error", "empty"]


def estimate_tokens(text: str) -> int:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    other = max(0, len(text) - cjk)
    return int(round(cjk * 1.35 + other / 3.8))


def score_prompt(text: str) -> dict[str, Any]:
    tokens = estimate_tokens(text)
    has_role = any(k in text for k in ROLE_KWS)
    has_fmt = any(k in text for k in FORMAT_KWS)
    has_con = any(k in text for k in CONSTRAINT_KWS)
    has_edge = any(k in text for k in EDGE_KWS)
    weasels = [w for w in WEASEL_WORDS if w in text]

    score = 20
    if has_role:
        score += 20
    if has_fmt:
        score += 20
    if has_con:
        score += 20
    if has_edge:
        score += 20
    score = max(0, score - len(weasels) * 5)

    tips: list[str] = []
    if not has_role:
        tips.append("缺少明确角色身份定位（建议开头一句写清职责边界）。")
    if not has_fmt:
        tips.append("未约定结构化输出格式（建议明确 JSON 字段或 Markdown 模板）。")
    if not has_con:
        tips.append("缺少硬性禁止项（用「严禁/只」替代软建议）。")
    if not has_edge:
        tips.append("缺少异常兜底分支（未说明输入缺失或报错时的返回策略）。")
    if weasels:
        tips.append(f"检测到模糊弱约束词：{', '.join(weasels)}，建议改为确定性动作。")
    if not tips:
        tips.append("提示词四维约束完整且清晰，可直接用于线上压测。")

    return {
        "chars": len(text),
        "estimated_tokens": tokens,
        "rubric_score": score,
        "dimensions": {"role": has_role, "format": has_fmt, "constraints": has_con, "edge_cases": has_edge},
        "weasel_words": weasels,
        "suggestions": tips,
    }


def compare_prompts(prompt_a: str, prompt_b: str) -> dict[str, Any]:
    ra = score_prompt(prompt_a)
    rb = score_prompt(prompt_b)
    token_delta = rb["estimated_tokens"] - ra["estimated_tokens"]
    score_delta = rb["rubric_score"] - ra["rubric_score"]
    winner = "B" if (score_delta > 0 or (score_delta == 0 and token_delta < 0)) else ("A" if (score_delta < 0 or token_delta > 0) else "TIE")
    return {
        "winner": winner,
        "token_delta_b_minus_a": token_delta,
        "score_delta_b_minus_a": score_delta,
        "A": ra,
        "B": rb,
    }


def _mcp_resp(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def run_mcp_server() -> int:
    tools = [{
        "name": "compare_prompts",
        "description": "离线对比 A/B 两版 System Prompt 的 Token 消耗与四维约束完整性得分。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt_a": {"type": "string"},
                "prompt_b": {"type": "string"},
            },
            "required": ["prompt_a", "prompt_b"],
        },
    }]
    for raw in sys.stdin:
        ln = raw.strip()
        if not ln:
            continue
        req = json.loads(ln)
        rid, method, params = req.get("id"), req.get("method", ""), req.get("params") or {}
        if method == "initialize":
            resp = _mcp_resp(rid, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "prompt-bench-diff", "version": "1.0.0"}})
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = _mcp_resp(rid, {"tools": tools})
        elif method == "tools/call":
            args = params.get("arguments") or {}
            try:
                data = compare_prompts(args["prompt_a"], args["prompt_b"])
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
    p = argparse.ArgumentParser(description="AI 提示词 A/B 对比压测器")
    p.add_argument("--check", action="store_true")
    p.add_argument("--mcp", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    pc = sub.add_parser("compare")
    pc.add_argument("--a", default="")
    pc.add_argument("--b", default="")
    pc.add_argument("--text-a", default="")
    pc.add_argument("--text-b", default="")
    pc.add_argument("--json", action="store_true")
    args = p.parse_args()
    if args.check:
        print(json.dumps({"ok": True, "python": sys.version.split()[0]}))
        return 0
    if args.mcp:
        return run_mcp_server()
    if args.cmd == "compare":
        pa = args.text_a or Path(args.a).read_text(encoding="utf-8")
        pb = args.text_b or Path(args.b).read_text(encoding="utf-8")
        res = compare_prompts(pa, pb)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
