#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中文语音转字幕 · 智能 CLI 入口（自动路由到隔离虚拟环境运行 srt_whisper.py）。"""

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
        import srt_whisper
        return srt_whisper.main()
    except ImportError:
        pass

    vpy = _venv_python()
    target = SCRIPT_DIR / "srt_whisper.py"
    if vpy.is_file():
        proc = subprocess.run([str(vpy), str(target), *sys.argv[1:]])
        return proc.returncode

    if any(arg in ("-h", "--help") for arg in sys.argv[1:]):
        print(
            "中文语音转字幕 CLI 入口（调用 srt_whisper.py）。\n"
            "当前隔离虚拟环境尚未初始化，请先执行：\n"
            f"  python \"{SCRIPT_DIR / 'setup_env.py'}\"\n"
            "初始化后即可直接运行：\n"
            "  python scripts/transcribe.py \"视频.mp4\" [--model large-v3-turbo] [--txt] [--overwrite]"
        )
        return 0

    print(
        "[提示] 当前环境尚未安装 faster-whisper / jieba。\n"
        "请先执行一键初始化：\n"
        f"  python \"{SCRIPT_DIR / 'setup_env.py'}\"",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
