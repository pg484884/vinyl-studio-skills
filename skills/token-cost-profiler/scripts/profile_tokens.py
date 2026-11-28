#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 编程上下文瘦身与 Token 成本诊断工具（纯 Python 标准库）。"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HARD_SKIP_DIRS = {".git", ".hg", ".svn", "__pycache__", ".pytest_cache", ".mypy_cache"}
BLOAT_DIR_NAMES = {
    "node_modules", ".venv", "venv", "dist", "build", ".next", ".nuxt",
    "coverage", "target", "vendor", ".cache", "logs", "tmp",
}
BLOAT_FILE_NAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "Cargo.lock", "composer.lock", "Pipfile.lock",
}
TEXT_EXTS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs", ".json", ".yaml", ".yml",
    ".toml", ".md", ".txt", ".html", ".css", ".scss", ".sql", ".go", ".rs", ".java",
    ".kt", ".c", ".cpp", ".h", ".hpp", ".sh", ".bat", ".ps1", ".xml", ".csv", ".svg",
}

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

# 参考输入单价（美元 / 百万 Tokens，仅用于相对量级评估）
MODEL_RATES_USD_PER_1M = {
    "DeepSeek / Qwen-Plus": 0.28,
    "Gemini Flash / Haiku": 0.50,
    "GPT-4o / Sonnet": 3.00,
    "Opus 旗舰": 15.00,
}

DEFAULT_AIIGNORE = """# 由 token-cost-profiler 自动生成的上下文瘦身忽略建议
node_modules/
.venv/
venv/
__pycache__/
dist/
build/
.next/
.nuxt/
coverage/
*.log
*.min.js
*.min.css
*.map
package-lock.json
yarn.lock
pnpm-lock.yaml
"""


def estimate_tokens(text: str) -> int:
    cjk = len(CJK_RE.findall(text))
    other = max(0, len(text) - cjk)
    return int(round(cjk * 1.5 + other * 0.28))


def is_bloat(rel_parts: tuple[str, ...], file_path: Path, tokens: int) -> tuple[bool, str]:
    for part in rel_parts[:-1]:
        if part in BLOAT_DIR_NAMES:
            return True, f"冗余目录 ({part})"
    name = file_path.name
    if name in BLOAT_FILE_NAMES or name.endswith((".min.js", ".min.css", ".map", ".log")):
        return True, "锁文件/构建压缩产物/日志"
    if tokens >= 25_000 and file_path.suffix.lower() in {".json", ".csv", ".svg", ".sql", ".txt"}:
        return True, "超大静态数据文件 (>25K tokens)"
    return False, ""


def scan_project(target: Path, top_n: int, budget: int) -> dict:
    files_info: list[dict] = []
    dir_tokens: dict[str, int] = defaultdict(int)
    total_tokens = 0
    bloat_tokens = 0

    for p in sorted(target.rglob("*")):
        rel_parts = p.relative_to(target).parts
        if any(part in HARD_SKIP_DIRS for part in rel_parts):
            continue
        if not p.is_file() or p.suffix.lower() not in TEXT_EXTS:
            continue
        if p.stat().st_size > 8 * 1024 * 1024:
            bloat_tokens += 500_000
            total_tokens += 500_000
            files_info.append({
                "file": p.relative_to(target).as_posix(),
                "tokens": 500_000,
                "size_kb": round(p.stat().st_size / 1024, 1),
                "bloat": True,
                "reason": "超大文本资产 (>8MB)",
            })
            continue

        txt = p.read_text(encoding="utf-8", errors="replace")
        tok = estimate_tokens(txt)
        bloat, reason = is_bloat(rel_parts, p, tok)
        total_tokens += tok
        if bloat:
            bloat_tokens += tok
        top_dir = rel_parts[0] if len(rel_parts) > 1 else "."
        dir_tokens[top_dir] += tok
        files_info.append({
            "file": p.relative_to(target).as_posix(),
            "tokens": tok,
            "size_kb": round(p.stat().st_size / 1024, 1),
            "bloat": bloat,
            "reason": reason,
        })

    files_info.sort(key=lambda x: x["tokens"], reverse=True)
    lean_tokens = max(0, total_tokens - bloat_tokens)
    saved_pct = round((bloat_tokens / total_tokens * 100.0), 1) if total_tokens else 0.0
    cost_est = {
        model: {
            "before_usd": round(total_tokens / 1_000_000 * rate, 4),
            "after_usd": round(lean_tokens / 1_000_000 * rate, 4),
        }
        for model, rate in MODEL_RATES_USD_PER_1M.items()
    }
    return {
        "ok": True,
        "target": str(target),
        "files_count": len(files_info),
        "total_tokens": total_tokens,
        "bloat_tokens": bloat_tokens,
        "lean_tokens": lean_tokens,
        "saved_percent": saved_pct,
        "budget": budget,
        "over_budget_before": total_tokens > budget,
        "over_budget_after": lean_tokens > budget,
        "top_dirs": sorted(dir_tokens.items(), key=lambda kv: kv[1], reverse=True)[:10],
        "top_files": files_info[:top_n],
        "cost_estimates": cost_est,
    }


def write_html_report(res: dict, out_path: Path) -> None:
    rows = "".join(
        f"<tr><td><code>{html.escape(f['file'])}</code></td>"
        f"<td>{f['tokens']:,}</td><td>{f['size_kb']} KB</td>"
        f"<td>{'<span style=\"color:#e2605f;font-weight:700\">黑洞: ' + html.escape(f['reason']) + '</span>' if f['bloat'] else '<span style=\"color:#5ac47f\">有效源码</span>'}</td></tr>"
        for f in res["top_files"]
    )
    cost_rows = "".join(
        f"<tr><td>{html.escape(m)}</td><td>${v['before_usd']}</td><td style='color:#5ac47f;font-weight:700'>${v['after_usd']}</td></tr>"
        for m, v in res["cost_estimates"].items()
    )
    doc = (
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='UTF-8'><title>AI 编程 Token 上下文体检报告</title>"
        "<style>body{background:#101216;color:#e9ebef;font-family:sans-serif;padding:28px;margin:0}"
        ".cards{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0 22px}"
        ".card{background:#171a1f;border:1px solid #2c323b;border-radius:10px;padding:12px 16px;min-width:160px}"
        ".card b{font-size:22px;display:block;margin-top:4px;color:#e6b455}"
        "table{width:100%;border-collapse:collapse;background:#171a1f;border-radius:10px;overflow:hidden;margin-bottom:22px}"
        "th,td{padding:10px 12px;border-bottom:1px solid #262b33;text-align:left;font-size:13px}th{background:#1e2229;color:#98a1ae}"
        "code{background:#111419;padding:2px 6px;border-radius:4px;color:#4fa3e3}</style></head>"
        f"<body><h1>AI 编程上下文瘦身与 Token 体检报告</h1>"
        f"<div style='color:#98a1ae'>项目路径：{html.escape(res['target'])}</div>"
        f"<div class='cards'>"
        f"<div class='card'>扫描文本文件<b>{res['files_count']}</b></div>"
        f"<div class='card'>原始全仓 Tokens<b>{res['total_tokens']:,}</b></div>"
        f"<div class='card'>冗余黑洞 Tokens<b style='color:#e2605f'>{res['bloat_tokens']:,}</b></div>"
        f"<div class='card'>瘦身后 Tokens<b style='color:#5ac47f'>{res['lean_tokens']:,}</b></div>"
        f"<div class='card'>立省上下文<b>{res['saved_percent']}%</b></div></div>"
        f"<h3>主流模型单次全仓上下文参考成本（USD）</h3>"
        f"<table><thead><tr><th>模型档位</th><th>瘦身前</th><th>瘦身后</th></tr></thead><tbody>{cost_rows}</tbody></table>"
        f"<h3>Top {len(res['top_files'])} 消耗大户文件明细</h3>"
        f"<table><thead><tr><th>文件</th><th>估算 Tokens</th><th>大小</th><th>诊断结论</th></tr></thead><tbody>{rows}</tbody></table></body></html>"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(doc, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="AI 编程上下文瘦身与 Token 成本诊断器")
    parser.add_argument("target", nargs="?", default=".", help="目标代码仓库目录")
    parser.add_argument("--top", type=int, default=20, help="展示消耗前 N 名文件，默认 20")
    parser.add_argument("--budget", type=int, default=128_000, help="上下文窗口预警阈值，默认 128000")
    parser.add_argument("--html", default="", help="输出可视化 HTML 报告路径")
    parser.add_argument("--json", default="", help="输出 JSON 报告路径")
    parser.add_argument("--write-ignore", action="store_true", help="在目标目录写入建议版 .aiignore")
    parser.add_argument("--force", action="store_true", help="覆盖已存在的 .aiignore")
    parser.add_argument("--check", action="store_true", help="输出自检 JSON")
    args = parser.parse_args()

    if args.check:
        print(json.dumps({
            "ok": True,
            "python": sys.version.split()[0],
            "zero_dependency": True,
            "model_rates": len(MODEL_RATES_USD_PER_1M),
        }, ensure_ascii=False, indent=2))
        return 0

    target = Path(args.target).expanduser().resolve()
    if not target.is_dir():
        print(f"[错误] 目录不存在：{target}", file=sys.stderr)
        return 1

    res = scan_project(target, args.top, args.budget)
    if args.html:
        write_html_report(res, Path(args.html).expanduser().resolve())
    if args.json:
        jp = Path(args.json).expanduser().resolve()
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.write_ignore:
        ig = target / ".aiignore"
        if ig.exists() and not args.force:
            print(f"[提示] 已存在 {ig}，未覆盖（如需覆盖请加 --force）。")
        else:
            ig.write_text(DEFAULT_AIIGNORE, encoding="utf-8")
            print(f"[token-cost-profiler] 已生成瘦身规则：{ig}")

    print(json.dumps({k: v for k, v in res.items() if k != "top_files"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
