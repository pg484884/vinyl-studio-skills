#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Git 提交离线分组、SemVer 推算、双语发版日志生成与 MCP stdio 引擎。"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

TYPE_META = [
    ("breaking", "破坏性变更 / Breaking Changes", "⚠️"),
    ("feat", "新增功能 / New Features", "✨"),
    ("perf", "性能优化 / Performance", "⚡"),
    ("fix", "问题修复 / Bug Fixes", "🐛"),
    ("refactor", "代码重构 / Refactor", "♻️"),
    ("docs", "文档与示例 / Documentation", "📝"),
    ("chore", "工程与杂项 / Chores & Build", "🔧"),
]

COMMIT_RE = re.compile(
    r"^(?:(?P<sha>[0-9a-f]{6,40})\s+)?(?P<type>[a-zA-Z]+)(?:\((?P<scope>[^)]+)\))?(?P<bang>!)?:\s*(?P<msg>.+)$"
)
SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)")


def find_git() -> str | None:
    return shutil.which("git")


def read_git_commits(repo: Path, rev_range: str = "", last_n: int = 30) -> tuple[list[str], str]:
    git_exe = find_git()
    if not git_exe:
        raise RuntimeError("系统 PATH 中未找到 git 命令")
    if not (repo / ".git").exists():
        # 允许子目录向上查找 git 根
        p_chk = subprocess.run([git_exe, "-C", str(repo), "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
        if p_chk.returncode != 0:
            raise ValueError(f"指定目录不是有效的 Git 仓库: {repo}")

    tag_proc = subprocess.run([git_exe, "-C", str(repo), "describe", "--tags", "--abbrev=0"], capture_output=True, text=True)
    latest_tag = tag_proc.stdout.strip() if tag_proc.returncode == 0 else "v0.1.0"

    cmd = [git_exe, "-C", str(repo), "log", f"-n{last_n}", "--pretty=format:%h %s"]
    if rev_range:
        cmd.append(rev_range)
    elif tag_proc.returncode == 0 and latest_tag:
        # 检查最新 tag 到 HEAD 是否有提交；若无则退化取最近 N 条
        cnt_p = subprocess.run([git_exe, "-C", str(repo), "rev-list", "--count", f"{latest_tag}..HEAD"], capture_output=True, text=True)
        if cnt_p.returncode == 0 and cnt_p.stdout.strip().isdigit() and int(cnt_p.stdout.strip()) > 0:
            cmd = [git_exe, "-C", str(repo), "log", f"{latest_tag}..HEAD", "--pretty=format:%h %s"]

    p_log = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p_log.returncode != 0:
        raise RuntimeError(f"读取 git log 失败: {p_log.stderr.strip()}")
    lines = [ln.strip() for ln in p_log.stdout.splitlines() if ln.strip()]
    return lines, latest_tag


def bump_semver(current: str, bump_kind: str) -> str:
    m = SEMVER_RE.match(current.strip())
    if not m:
        return "v0.2.0" if bump_kind == "minor" else ("v1.0.0" if bump_kind == "major" else "v0.1.1")
    maj, mino, pat = int(m.group(1)), int(m.group(2)), int(m.group(3))
    prefix = "v" if current.strip().startswith("v") else ""
    if bump_kind == "major":
        return f"{prefix}{maj + 1}.0.0"
    if bump_kind == "minor":
        return f"{prefix}{maj}.{mino + 1}.0"
    return f"{prefix}{maj}.{mino}.{pat + 1}"


def generate_changelog(lines: list[str], current_tag: str = "v0.1.0", target_version: str = "", project_name: str = "Project") -> dict[str, Any]:
    buckets: dict[str, list[dict[str, str]]] = {k: [] for k, _, _ in TYPE_META}
    has_breaking = False
    has_feat = False

    for raw in lines:
        ln = raw.strip()
        if not ln:
            continue
        m = COMMIT_RE.match(ln)
        if m:
            ctype = m.group("type").lower()
            scope = (m.group("scope") or "").strip()
            bang = bool(m.group("bang")) or ("BREAKING CHANGE" in ln)
            msg = m.group("msg").strip()
            sha = (m.group("sha") or "").strip()
            if bang:
                has_breaking = True
                buckets["breaking"].append({"sha": sha, "scope": scope, "msg": msg})
            elif ctype in buckets:
                if ctype == "feat":
                    has_feat = True
                buckets[ctype].append({"sha": sha, "scope": scope, "msg": msg})
            else:
                buckets["chore"].append({"sha": sha, "scope": scope or ctype, "msg": msg})
        else:
            parts = ln.split(" ", 1)
            sha = parts[0] if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{6,40}", parts[0]) else ""
            msg = parts[1] if sha and len(parts) == 2 else ln
            buckets["chore"].append({"sha": sha, "scope": "", "msg": msg})

    bump_kind = "major" if has_breaking else ("minor" if has_feat else "patch")
    next_ver = target_version.strip() or bump_semver(current_tag, bump_kind)
    today = dt.date.today().isoformat()

    md_lines = [
        f"# {project_name} {next_ver} 发布日志 / Release Notes ({today})",
        "",
        f"> 基线版本 `{current_tag}` → 建议 SemVer 升级策略：**`{bump_kind.upper()}`**（共梳理 {sum(len(v) for v in buckets.values())} 条提交）",
        "",
    ]

    highlights: list[str] = []
    for key, title, icon in TYPE_META:
        items = buckets[key]
        if not items:
            continue
        md_lines.append(f"## {icon} {title}")
        for it in items:
            sc = f"**{it['scope']}**: " if it["scope"] else ""
            sha_txt = f" (`{it['sha']}`)" if it["sha"] else ""
            md_lines.append(f"- {sc}{it['msg']}{sha_txt}")
            if key in ("feat", "perf", "fix") and len(highlights) < 3:
                highlights.append(it["msg"])
        md_lines.append("")

    hl_str = "；".join(highlights) if highlights else "常规体验优化与稳定性提升"
    social_cn = f"🚀 {project_name} {next_ver} 正式发布！本次重点更新：{hl_str}。欢迎升级体验与反馈建议～"
    social_en = f"🚀 {project_name} {next_ver} is out! Highlights: {hl_str}. Upgrade now and share your feedback!"

    md_lines.extend([
        "---",
        "## 📣 双语发版短文案（可直接复制宣发）",
        f"- **中文**：{social_cn}",
        f"- **EN**：{social_en}",
    ])

    markdown = "\n".join(md_lines)
    counts = {k: len(v) for k, v in buckets.items() if v}
    return {
        "project": project_name,
        "current_tag": current_tag,
        "suggested_bump": bump_kind,
        "next_version": next_ver,
        "date": today,
        "commit_count": sum(len(v) for v in buckets.values()),
        "counts": counts,
        "social_cn": social_cn,
        "social_en": social_en,
        "markdown": markdown,
    }


def _mcp_response(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def run_mcp_server() -> int:
    tools = [
        {
            "name": "generate_bilingual_release",
            "description": "读取本地 Git 仓库或提交列表文本，输出双语 Release Notes、SemVer 建议与宣发文案。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string", "description": "本地 Git 仓库路径（与 commits_text 二选一）"},
                    "commits_text": {"type": "string", "description": "粘贴的 git log 文本"},
                    "project_name": {"type": "string", "default": "Project"},
                    "version": {"type": "string", "default": ""},
                },
            },
        }
    ]

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "initialize":
            resp = _mcp_response(req_id, {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "changelog-release-pilot", "version": "1.0.0"},
            })
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = _mcp_response(req_id, {"tools": tools})
        elif method == "tools/call":
            tname = params.get("name")
            args = params.get("arguments") or {}
            try:
                if tname != "generate_bilingual_release":
                    raise ValueError(f"未知工具: {tname}")
                if args.get("commits_text"):
                    lines = [x for x in str(args["commits_text"]).splitlines() if x.strip()]
                    tag = "v0.1.0"
                else:
                    lines, tag = read_git_commits(Path(args.get("repo_path", ".")))
                data = generate_changelog(lines, tag, args.get("version", ""), args.get("project_name", "Project"))
                resp = _mcp_response(req_id, {
                    "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}],
                    "isError": False,
                })
            except Exception as exc:
                resp = _mcp_response(req_id, {
                    "content": [{"type": "text", "text": f"ERROR: {exc}"}],
                    "isError": True,
                })
        elif req_id is not None:
            resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
        else:
            continue
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Git 提交自动生成中英双语发版日志引擎")
    parser.add_argument("--check", action="store_true", help="输出环境检查 JSON")
    parser.add_argument("--mcp", action="store_true", help="以 MCP stdio 服务模式启动")
    sub = parser.add_subparsers(dest="cmd")

    p_gen = sub.add_parser("generate", help="生成双语发版日志")
    p_gen.add_argument("--repo", default="", help="本地 Git 仓库路径")
    p_gen.add_argument("--range", default="", help="Git 提交范围，例如 v1.0.0..HEAD")
    p_gen.add_argument("--last", type=int, default=30, help="最多读取最近提交数")
    p_gen.add_argument("--text", default="", help="直接传入提交记录文本（可用 \\n 分行）")
    p_gen.add_argument("--project", default="Project", help="项目名称")
    p_gen.add_argument("--version", default="", help="显式指定发布版本号，如 v1.2.0")
    p_gen.add_argument("--json", action="store_true", help="输出 JSON")
    p_gen.add_argument("-o", "--output", help="保存 Markdown 输出路径")

    args = parser.parse_args()
    if args.check:
        git_exe = find_git()
        print(json.dumps({
            "ok": True,
            "python": sys.version.split()[0],
            "git_available": bool(git_exe),
            "git_path": git_exe,
        }, ensure_ascii=False, indent=2))
        return 0

    if args.mcp:
        return run_mcp_server()

    if args.cmd == "generate":
        if args.text:
            raw_text = args.text.replace("\\n", "\n")
            lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
            tag = "v0.1.0"
        elif args.repo:
            lines, tag = read_git_commits(Path(args.repo), args.range, args.last)
        else:
            raise SystemExit("请至少提供 --repo 或 --text 参数")

        res = generate_changelog(lines, tag, args.version, args.project)
        if args.output:
            Path(args.output).write_text(res["markdown"], encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else res["markdown"])
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
