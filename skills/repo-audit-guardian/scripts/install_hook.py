#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为目标 Git 仓库安装或卸载提交前密钥拦截钩子（pre-commit）。"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from pathlib import Path

AUDIT_SCRIPT = Path(__file__).resolve().parent / "audit.py"
MARKER = "# repo-audit-guardian pre-commit hook"


def main() -> int:
    parser = argparse.ArgumentParser(description="安装/卸载 Git pre-commit 安全体检钩子")
    parser.add_argument("--repo", default=".", help="目标 Git 仓库根目录")
    parser.add_argument("--uninstall", action="store_true", help="卸载已安装的钩子")
    parser.add_argument("--check", action="store_true", help="输出自检 JSON")
    args = parser.parse_args()

    if args.check:
        print(json.dumps({"ok": AUDIT_SCRIPT.is_file(), "audit_script": str(AUDIT_SCRIPT)}, ensure_ascii=False, indent=2))
        return 0

    repo = Path(args.repo).expanduser().resolve()
    hooks_dir = repo / ".git" / "hooks"
    if not hooks_dir.is_dir():
        print(f"[错误] 未找到 .git/hooks 目录，请确认 {repo} 为 Git 仓库。", file=sys.stderr)
        return 1

    hook_file = hooks_dir / "pre-commit"
    if args.uninstall:
        if hook_file.is_file() and MARKER in hook_file.read_text(encoding="utf-8", errors="replace"):
            hook_file.unlink()
            print(f"[repo-audit] 已卸载钩子：{hook_file}")
        else:
            print("[repo-audit] 未发现本工具安装的 pre-commit 钩子。")
        return 0

    hook_body = (
        "#!/usr/bin/env sh\n"
        f"{MARKER}\n"
        f'python3 "{AUDIT_SCRIPT.as_posix()}" . --strict || python "{AUDIT_SCRIPT.as_posix()}" . --strict\n'
    )
    hook_file.write_text(hook_body, encoding="utf-8", newline="\n")
    try:
        mode = hook_file.stat().st_mode
        hook_file.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        pass
    print(f"[repo-audit] 已成功安装 Git 提交前安全防线：{hook_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
