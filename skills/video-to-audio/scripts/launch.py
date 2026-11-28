#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""视频分离音频 · 离线黑胶工作台启动器（纯 Python 标准库，跨平台零依赖）。"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import shutil
import socket
import socketserver
import sys
import threading
import webbrowser
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"
HTML_NAME = "video-to-audio.html"
HOST = "127.0.0.1"
DEFAULT_PORT = 18801


def find_ffmpeg() -> str | None:
    """探测系统或 imageio-ffmpeg 提供的 ffmpeg 可执行路径。"""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def pick_port(start: int) -> int:
    for port in range(start, start + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((HOST, port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"端口 {start}~{start + 29} 均已被占用")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        pass


class ThreadedServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def main() -> int:
    parser = argparse.ArgumentParser(description="启动离线视频分离音频黑胶工作台")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="起始监听端口，默认 18801")
    parser.add_argument("--no-browser", action="store_true", help="仅启动服务，不自动打开浏览器")
    parser.add_argument("--check", action="store_true", help="输出环境检查 JSON 后退出")
    args = parser.parse_args()

    html_path = ASSETS_DIR / HTML_NAME
    if args.check:
        info = {
            "ok": html_path.is_file(),
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "html_exists": html_path.is_file(),
            "html_path": str(html_path),
            "ffmpeg_available": find_ffmpeg() is not None,
            "ffmpeg_path": find_ffmpeg() or "",
        }
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0 if html_path.is_file() else 1

    if not html_path.is_file():
        print(f"找不到工作台页面：{html_path}", file=sys.stderr)
        return 1

    port = pick_port(args.port)
    handler = functools.partial(QuietHandler, directory=str(ASSETS_DIR))
    httpd = ThreadedServer((HOST, port), handler)
    url = f"http://{HOST}:{port}/{HTML_NAME}"

    print(f"[video-to-audio] 本地离线工作台已启动：{url}")
    print("[video-to-audio] 提示：所有音频解码均在浏览器本地完成，不会上传任何文件。按 Ctrl+C 停止。")

    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[video-to-audio] 服务已停止。")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
