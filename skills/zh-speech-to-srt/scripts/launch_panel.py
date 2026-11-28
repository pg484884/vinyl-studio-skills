#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中文语音转字幕 · 可视化深色面板智能启动入口（自动路由到隔离虚拟环境）。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_VENV_DIR = Path(
    os.environ.get("ZH_SRT_VENV") or (Path.home() / ".zh-speech-to-srt" / "venv")
).expanduser()


def _venv_python() -> Path:
    return (DEFAULT_VENV_DIR / "Scripts" / "python.exe") if sys.platform == "win32" else (DEFAULT_VENV_DIR / "bin" / "python")


def main() -> int:
    try:
        import faster_whisper  # noqa: F401
        import jieba  # noqa: F401
        sys.path.insert(0, str(SCRIPT_DIR))
        import webui
        return webui.main()
    except ImportError:
        pass

    vpy = _venv_python()
    target = SCRIPT_DIR / "webui.py"
    if vpy.is_file():
        proc = subprocess.run([str(vpy), str(target), *sys.argv[1:]])
        return proc.returncode

    print(
        "[提示] 当前环境尚未安装 faster-whisper / jieba。\n"
        "请先执行一键初始化：\n"
        f"  python \"{SCRIPT_DIR / 'setup_env.py'}\"",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
