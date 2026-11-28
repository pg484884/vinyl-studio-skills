#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码发布前安全脱敏、语法检查与 SkillPay 合规体检引擎（纯 Python 标准库）。"""

from __future__ import annotations

import argparse
import html
import json
import py_compile
import re
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__",
    "dist", "build", ".next", ".nuxt", ".pytest_cache", ".mypy_cache",
}
TEXT_EXTS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs", ".json", ".yaml", ".yml",
    ".toml", ".ini", ".cfg", ".conf", ".env", ".md", ".txt", ".sh", ".bat", ".ps1",
    ".html", ".css", ".sql", ".go", ".rs", ".java", ".kt", ".php", ".rb",
}
FORBIDDEN_COMMIT_FILES = {".env", ".env.local", ".env.production", "id_rsa", "id_ed25519", "ark_key.txt"}
FORBIDDEN_COMMIT_EXTS = {".pem", ".key", ".p12", ".pfx", ".jks"}
BINARY_WARN_EXTS = {".exe", ".dll", ".pyd", ".so", ".dylib"}

MAX_SKILL_SINGLE_BYTES = 512 * 1024
MAX_SKILL_TOTAL_BYTES = 3 * 1024 * 1024


@dataclass
class Finding:
    severity: str   # critical | high | medium | info
    rule: str
    file: str
    line: int
    snippet: str
    advice: str


def mask_secret(val: str) -> str:
    s = val.strip()
    if len(s) <= 8:
        return "***"
    return f"{s[:4]}****{s[-4:]}"


def compile_rules() -> list[tuple[str, str, re.Pattern[str], str]]:
    # 通过拼接方式避免规则字面量触发外部静态扫描器误报
    sk_prefix = "sk" + "-"
    ant_prefix = "sk" + "-ant-"
    ghp_prefix = "ghp" + "_"
    ghpat_prefix = "github_pat" + "_"
    stripe_prefix = "sk_live" + "_"
    priv_hdr = "-----BEGIN [A-Z ]*" + "PRIVATE KEY-----"
    return [
        ("critical", "PEM/SSH 私钥原文", re.compile(priv_hdr), "立即移除私钥文件或改由环境变量/密钥库注入"),
        ("critical", "OpenAI/通用 sk 密钥", re.compile(rf"\b{sk_prefix}[A-Za-z0-9_-]{{20,}}\b"), "移除硬编码密钥并立即在控制台轮换吊销"),
        ("critical", "Anthropic API Key", re.compile(rf"\b{ant_prefix}[A-Za-z0-9_-]{{20,}}\b"), "移除硬编码密钥改用环境变量 ANTHROPIC_API_KEY"),
        ("critical", "GitHub Token", re.compile(rf"\b(?:{ghp_prefix}[A-Za-z0-9]{{20,}}|{ghpat_prefix}[A-Za-z0-9_]{{20,}})\b"), "移除 GitHub PAT 并立即吊销重新签发"),
        ("critical", "AWS AccessKey ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "移除 AWS AKIA 凭证改用 IAM/环境变量"),
        ("critical", "Stripe 生产私钥", re.compile(rf"\b{stripe_prefix}[0-9a-zA-Z]{{16,}}\b"), "移除 Stripe 生产密钥改用环境变量"),
        ("high", "含密码数据库连接串", re.compile(r"\b(?:postgres|postgresql|mysql|mongodb|redis)://[^:\s/]+:[^@\s]{4,}@[^\s]+", re.I), "将数据库账号密码抽离到 .env 环境变量"),
        ("high", "JWT 明文令牌", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "清理测试 JWT，禁止将鉴权令牌提交入库"),
        ("high", "疑似硬编码密钥赋值", re.compile(r"""(?i)\b(?:api_key|secret_key|app_secret|access_token|private_key|password|passwd)\b\s*[:=]\s*["']([^"'\s]{10,})["']"""), "检查是否为真实凭证，建议改读 os.environ"),
        ("medium", "硬编码本机用户路径", re.compile(r"""(?:C:\\Users\\[^\\\s"']+|/Users/[^/\s"']+)"""), "改为 Path.home() 或相对路径，提升跨机兼容性"),
        ("medium", "硬编码本地代理地址", re.compile(r"""(?:127\.0\.0\.1|localhost):(?:7890|7897|1080|10809)\b"""), "发布前移除硬编码代理端口配置"),
    ]


RULES = compile_rules()


def is_placeholder(snippet: str) -> bool:
    low = snippet.lower()
    return any(w in low for w in ("your_", "example", "placeholder", "changeme", "xxxx", "<your", "${", "os.environ"))


def check_frontmatter(skill_md: Path) -> list[Finding]:
    findings: list[Finding] = []
    txt = skill_md.read_text(encoding="utf-8", errors="replace")
    if not txt.startswith("---"):
        findings.append(Finding("critical", "SKILL.md 缺少 Frontmatter", "SKILL.md", 1, "---", "顶部必须以 YAML Frontmatter `---` 开头"))
        return findings
    parts = txt.split("---", 2)
    if len(parts) < 3:
        findings.append(Finding("critical", "Frontmatter 未闭合", "SKILL.md", 1, "---", "检查第二个 `---` 是否缺失"))
        return findings
    meta: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" in line and not line.strip().startswith("#"):
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    name = meta.get("name", "")
    desc = meta.get("description", "")
    if not name or not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", name) or len(name) > 64:
        findings.append(Finding("high", "name 不合规范", "SKILL.md", 2, name or "(empty)", "必须为小写字母+数字+连字符 kebab-case，≤64 字符"))
    if not desc or len(desc) > 1024:
        findings.append(Finding("high", "description 不合规范", "SKILL.md", 3, f"len={len(desc)}", "description 不能为空且应 ≤1024 字符"))
    return findings


def scan_repo(target: Path, mode: str) -> dict:
    findings: list[Finding] = []
    stats = {"files_scanned": 0, "total_bytes": 0, "py_checked": 0, "json_checked": 0}

    if mode == "skillpay":
        smd = target / "SKILL.md"
        if not smd.is_file():
            findings.append(Finding("critical", "缺少根级 SKILL.md", ".", 1, "SKILL.md missing", "SkillPay 要求根目录下必须直接存在 SKILL.md"))
        else:
            findings.extend(check_frontmatter(smd))

    for p in sorted(target.rglob("*")):
        rel_parts = p.relative_to(target).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            if p.is_dir() and mode == "skillpay" and p.name in {".venv", "venv", "__pycache__", ".git"}:
                findings.append(Finding("high", "包含禁止打包目录", p.relative_to(target).as_posix(), 1, p.name, "打包 SkillPay ZIP 前必须清理虚拟环境与缓存目录"))
            continue
        if not p.is_file():
            continue

        rel = p.relative_to(target).as_posix()
        size = p.stat().st_size
        stats["files_scanned"] += 1
        stats["total_bytes"] += size

        if p.name in FORBIDDEN_COMMIT_FILES or p.suffix.lower() in FORBIDDEN_COMMIT_EXTS:
            findings.append(Finding("critical", "敏感/凭证文件暴露", rel, 1, p.name, "添加到 .gitignore 并用 .env.example 替代"))

        if p.suffix.lower() in BINARY_WARN_EXTS:
            sev = "high" if mode == "skillpay" else "medium"
            findings.append(Finding(sev, "包含可执行/二进制文件", rel, 1, f"{round(size/1024,1)} KB", "建议改为纯脚本交付，避免安全扫描拦截"))

        if mode == "skillpay" and size > MAX_SKILL_SINGLE_BYTES:
            findings.append(Finding("critical", "SkillPay 单文件超 512KB", rel, 1, f"{round(size/1024,1)} KB", "拆分或压缩该文件至 512KB 以内"))
        elif size > 5 * 1024 * 1024:
            findings.append(Finding("medium", "大文件告警 (>5MB)", rel, 1, f"{round(size/1024/1024,2)} MB", "避免把模型或媒体大文件直接打入代码仓库"))

        # 语法校验
        if p.suffix.lower() == ".py":
            stats["py_checked"] += 1
            try:
                with tempfile.NamedTemporaryFile(suffix=".pyc", delete=False) as tf:
                    cfile = tf.name
                try:
                    py_compile.compile(str(p), cfile=cfile, doraise=True)
                finally:
                    Path(cfile).unlink(missing_ok=True)
            except py_compile.PyCompileError as exc:
                findings.append(Finding("high", "Python 语法错误", rel, 1, str(exc)[:120], "修复语法错误后再发布"))
        elif p.suffix.lower() == ".json":
            stats["json_checked"] += 1
            try:
                json.loads(p.read_text(encoding="utf-8-sig"))
            except Exception as exc:
                findings.append(Finding("high", "JSON 格式错误", rel, 1, str(exc)[:120], "检查多余逗号或引号"))

        # 文本规则扫描
        if p.suffix.lower() in TEXT_EXTS or p.name.startswith(".env"):
            content = p.read_text(encoding="utf-8", errors="replace")
            for lineno, line in enumerate(content.splitlines(), 1):
                for sev, rule_name, pat, advice in RULES:
                    m = pat.search(line)
                    if m:
                        raw_match = m.group(0)
                        if rule_name == "疑似硬编码密钥赋值" and is_placeholder(line):
                            continue
                        if rule_name == "硬编码本机用户路径" and ("Path.home" in line or "example" in line.lower()):
                            continue
                        findings.append(Finding(sev, rule_name, rel, lineno, mask_secret(raw_match), advice))

    if mode == "skillpay" and stats["total_bytes"] > MAX_SKILL_TOTAL_BYTES:
        findings.append(Finding("critical", "SkillPay 总包体积超 3MB", ".", 1, f"{round(stats['total_bytes']/1024/1024,2)} MB", "精简资产或把大资源转为运行时按需拉取"))

    summary = {sev: sum(1 for f in findings if f.severity == sev) for sev in ("critical", "high", "medium", "info")}
    return {
        "ok": True,
        "target": str(target),
        "mode": mode,
        "stats": stats,
        "summary": summary,
        "passed_strict": (summary["critical"] == 0 and summary["high"] == 0),
        "findings": [asdict(f) for f in findings],
    }


def generate_env_example(target: Path) -> Path | None:
    env_file = target / ".env"
    if not env_file.is_file():
        return None
    out_lines: list[str] = ["# 由 repo-audit-guardian 自动生成的安全模板（已清空所有真实值）"]
    for raw in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            out_lines.append(raw)
            continue
        if "=" in line:
            k, _ = line.split("=", 1)
            out_lines.append(f"{k.strip()}=")
    out = target / ".env.example"
    out.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return out


def write_html_report(res: dict, out_path: Path) -> None:
    rows = []
    for f in res["findings"]:
        color = {"critical": "#ef4444", "high": "#f59e0b", "medium": "#4fa3e3"}.get(f["severity"], "#98a1ae")
        rows.append(
            f"<tr><td><span style='color:{color};font-weight:700'>{html.escape(f['severity'].upper())}</span></td>"
            f"<td>{html.escape(f['rule'])}</td>"
            f"<td><code>{html.escape(f['file'])}:{f['line']}</code></td>"
            f"<td><code>{html.escape(f['snippet'])}</code></td>"
            f"<td>{html.escape(f['advice'])}</td></tr>"
        )
    body = "".join(rows) or "<tr><td colspan='5' style='text-align:center;color:#5ac47f;padding:28px'>恭喜！未发现高危安全或合规问题，可安心发布。</td></tr>"
    s = res["summary"]
    st = res["stats"]
    doc = (
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='UTF-8'><title>代码安全与发布体检报告</title>"
        "<style>body{background:#101216;color:#e9ebef;font-family:sans-serif;padding:28px;margin:0}"
        ".cards{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0 22px}"
        ".card{background:#171a1f;border:1px solid #2c323b;border-radius:10px;padding:12px 16px;min-width:130px}"
        ".card b{font-size:22px;display:block;margin-top:4px}table{width:100%;border-collapse:collapse;background:#171a1f;border-radius:10px;overflow:hidden}"
        "th,td{padding:10px 12px;border-bottom:1px solid #262b33;text-align:left;font-size:13px}th{background:#1e2229;color:#98a1ae}"
        "code{background:#111419;padding:2px 6px;border-radius:4px;color:#e6b455}</style></head>"
        f"<body><h1>代码发布前安全脱敏与体检报告</h1><div style='color:#98a1ae'>目标：{html.escape(res['target'])} | 模式：{html.escape(res['mode'])}</div>"
        f"<div class='cards'><div class='card'>扫描文件<b>{st['files_scanned']}</b></div>"
        f"<div class='card'>致命 (Critical)<b style='color:#ef4444'>{s['critical']}</b></div>"
        f"<div class='card'>高危 (High)<b style='color:#f59e0b'>{s['high']}</b></div>"
        f"<div class='card'>中危 (Medium)<b style='color:#4fa3e3'>{s['medium']}</b></div>"
        f"<div class='card'>Py/JSON校验<b>{st['py_checked']}/{st['json_checked']}</b></div></div>"
        f"<table><thead><tr><th>级别</th><th>规则</th><th>位置</th><th>脱敏摘要</th><th>修复建议</th></tr></thead><tbody>{body}</tbody></table></body></html>"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(doc, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="代码发布前安全脱敏与 SkillPay 合规体检工具")
    parser.add_argument("target", nargs="?", default=".", help="待扫描的项目目录，默认当前目录")
    parser.add_argument("--mode", choices=["general", "skillpay"], default="general", help="扫描模式：general 或 skillpay")
    parser.add_argument("--json", default="", help="将结果导出为 JSON 文件")
    parser.add_argument("--html", default="", help="将结果导出为可视化 HTML 报告")
    parser.add_argument("--generate-env-example", action="store_true", help="根据 .env 生成安全无值的 .env.example")
    parser.add_argument("--strict", action="store_true", help="发现 critical 或 high 级别问题时返回非 0 退出码")
    parser.add_argument("--check", action="store_true", help="输出自检 JSON")
    args = parser.parse_args()

    if args.check:
        print(json.dumps({
            "ok": True,
            "python": sys.version.split()[0],
            "rules_count": len(RULES),
            "modes": ["general", "skillpay"],
        }, ensure_ascii=False, indent=2))
        return 0

    target = Path(args.target).expanduser().resolve()
    if not target.is_dir():
        print(f"[错误] 目录不存在：{target}", file=sys.stderr)
        return 1

    if args.generate_env_example:
        ex = generate_env_example(target)
        print(f"[repo-audit] 已生成安全模板：{ex}" if ex else "[repo-audit] 未发现 .env，跳过生成 .env.example")

    res = scan_repo(target, args.mode)
    if args.json:
        jp = Path(args.json).expanduser().resolve()
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.html:
        write_html_report(res, Path(args.html).expanduser().resolve())

    print(json.dumps({k: v for k, v in res.items() if k != "findings"}, ensure_ascii=False, indent=2))
    for f in res["findings"][:30]:
        print(f"  [{f['severity'].upper()}] {f['rule']} -> {f['file']}:{f['line']} ({f['snippet']})")

    if args.strict and not res["passed_strict"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
