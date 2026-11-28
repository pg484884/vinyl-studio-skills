#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Markdown 转微信公众号兼容内联 CSS HTML 引擎与 MCP stdio 服务。"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

THEMES = {
    "vinyl-dark": {"bg": "#111218", "fg": "#eceef4", "accent": "#f59e0b", "quote_bg": "#1a1c26", "code_bg": "#1c1f2b"},
    "paper-minimal": {"bg": "#fffdf9", "fg": "#1f2329", "accent": "#d97706", "quote_bg": "#f7f3eb", "code_bg": "#f3f4f6"},
    "tech-blue": {"bg": "#ffffff", "fg": "#1e293b", "accent": "#2563eb", "quote_bg": "#eff6ff", "code_bg": "#0f172a"},
}


def _inline(text: str, accent: str, code_bg: str) -> str:
    s = html.escape(text)
    s = re.sub(r"\*\*([^*]+)\*\*", rf'<strong style="color:{accent};font-weight:700;">\1</strong>', s)
    s = re.sub(r"`([^`]+)`", rf'<code style="background:{code_bg};padding:2px 6px;border-radius:4px;font-family:Consolas,monospace;font-size:13px;">\1</code>', s)
    return s


def render_markdown(md_text: str, theme: str = "vinyl-dark") -> str:
    if theme not in THEMES:
        raise ValueError(f"未知主题: {theme}")
    t = THEMES[theme]
    blocks: list[str] = []
    in_code = False
    code_buf: list[str] = []

    for raw in md_text.splitlines():
        if raw.strip().startswith("```"):
            if not in_code:
                in_code = True
                code_buf = []
            else:
                in_code = False
                code_html = html.escape("\n".join(code_buf))
                blocks.append(
                    f'<pre style="background:{t["code_bg"]};color:#e2e8f0;padding:14px;border-radius:10px;overflow-x:auto;font-size:13px;line-height:1.55;"><code>{code_html}</code></pre>'
                )
            continue
        if in_code:
            code_buf.append(raw)
            continue
        s = raw.strip()
        if not s:
            continue
        if s.startswith("# "):
            blocks.append(f'<h1 style="font-size:22px;color:{t["accent"]};border-bottom:2px solid {t["accent"]};padding-bottom:6px;margin:18px 0 12px;">{_inline(s[2:], t["accent"], t["code_bg"])}</h1>')
        elif s.startswith("## "):
            blocks.append(f'<h2 style="font-size:18px;color:{t["accent"]};border-left:4px solid {t["accent"]};padding-left:10px;margin:16px 0 10px;">{_inline(s[3:], t["accent"], t["code_bg"])}</h2>')
        elif s.startswith("> "):
            blocks.append(f'<blockquote style="margin:12px 0;padding:10px 14px;background:{t["quote_bg"]};border-left:4px solid {t["accent"]};border-radius:6px;font-size:14.5px;">{_inline(s[2:], t["accent"], t["code_bg"])}</blockquote>')
        elif s.startswith("- ") or s.startswith("* "):
            blocks.append(f'<p style="margin:6px 0;padding-left:10px;font-size:15px;line-height:1.75;">• {_inline(s[2:], t["accent"], t["code_bg"])}</p>')
        else:
            blocks.append(f'<p style="margin:10px 0;font-size:15.5px;line-height:1.8;">{_inline(s, t["accent"], t["code_bg"])}</p>')

    body = "\n".join(blocks)
    return (
        f'<section style="background:{t["bg"]};color:{t["fg"]};padding:22px;border-radius:12px;'
        f'font-family:-apple-system,BlinkMacSystemFont,PingFang SC,Segoe UI,sans-serif;">\n{body}\n</section>'
    )


def _mcp_resp(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def run_mcp_server() -> int:
    tools = [{
        "name": "render_wechat_html",
        "description": "将 Markdown 渲染为兼容微信公众号后台的带内联样式 HTML。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "markdown": {"type": "string"},
                "theme": {"type": "string", "enum": list(THEMES.keys()), "default": "vinyl-dark"},
            },
            "required": ["markdown"],
        },
    }]
    for raw in sys.stdin:
        ln = raw.strip()
        if not ln:
            continue
        req = json.loads(ln)
        rid, method, params = req.get("id"), req.get("method", ""), req.get("params") or {}
        if method == "initialize":
            resp = _mcp_resp(rid, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "markdown-wechat-styler", "version": "1.0.0"}})
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = _mcp_resp(rid, {"tools": tools})
        elif method == "tools/call":
            args = params.get("arguments") or {}
            try:
                html_out = render_markdown(args["markdown"], args.get("theme", "vinyl-dark"))
                resp = _mcp_resp(rid, {"content": [{"type": "text", "text": html_out}], "isError": False})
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
    p = argparse.ArgumentParser(description="Markdown 转公众号暗黑排版器")
    p.add_argument("--check", action="store_true")
    p.add_argument("--mcp", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    pr = sub.add_parser("render")
    pr.add_argument("input", nargs="?", default="")
    pr.add_argument("--text", default="")
    pr.add_argument("--theme", default="vinyl-dark", choices=list(THEMES.keys()))
    pr.add_argument("-o", "--output", default="")
    args = p.parse_args()
    if args.check:
        print(json.dumps({"ok": True, "themes": list(THEMES.keys())}, ensure_ascii=False))
        return 0
    if args.mcp:
        return run_mcp_server()
    if args.cmd == "render":
        md = args.text.replace("\\n", "\n") if args.text else Path(args.input).read_text(encoding="utf-8")
        out_html = render_markdown(md, args.theme)
        if args.output:
            Path(args.output).write_text(out_html, encoding="utf-8")
        print(out_html)
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
