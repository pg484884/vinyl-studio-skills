#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字幕精修工作台 · 离线可视化服务启动器（纯 Python 标准库）。"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import socket
import socketserver
import sys
import threading
import webbrowser
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"
HTML_NAME = "srt-studio.html"
HOST = "127.0.0.1"
DEFAULT_PORT = 18803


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
    parser = argparse.ArgumentParser(description="启动离线字幕精修与去水词黑胶工作台")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="起始监听端口，默认 18803")
    parser.add_argument("--no-browser", action="store_true", help="仅启动服务，不自动打开浏览器")
    parser.add_argument("--check", action="store_true", help="输出环境检查 JSON 后退出")
    args = parser.parse_args()

    html_path = ASSETS_DIR / HTML_NAME
    if args.check:
        print(json.dumps({
            "ok": html_path.is_file(),
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "html_exists": html_path.is_file(),
            "html_path": str(html_path),
        }, ensure_ascii=False, indent=2))
        return 0 if html_path.is_file() else 1

    if not html_path.is_file():
        print(f"找不到页面文件：{html_path}", file=sys.stderr)
        return 1

    port = pick_port(args.port)
    handler = functools.partial(QuietHandler, directory=str(ASSETS_DIR))
    httpd = ThreadedServer((HOST, port), handler)
    url = f"http://{HOST}:{port}/{HTML_NAME}"

    print(f"[subtitle-master-studio] 本地字幕精修工作台已启动：{url}")
    print("[subtitle-master-studio] 所有字幕解析、去水词与导出均在本地完成，按 Ctrl+C 停止。")

    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[subtitle-master-studio] 服务已停止。")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
