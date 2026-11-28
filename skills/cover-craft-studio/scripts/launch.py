#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""爆款视频封面排版生成器 · 启动器（纯标准库，支持 URL 参数预填文案）。"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import socket
import socketserver
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"
HTML_NAME = "cover-studio.html"
HOST = "127.0.0.1"
DEFAULT_PORT = 18804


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
    parser = argparse.ArgumentParser(description="启动爆款视频封面排版工作台")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="起始端口，默认 18804")
    parser.add_argument("--no-browser", action="store_true", help="仅启动服务不自动打开浏览器")
    parser.add_argument("--check", action="store_true", help="输出环境检查 JSON")
    parser.add_argument("--title", default="", help="预填主标题（可用 [高亮词] 语法）")
    parser.add_argument("--subtitle", default="", help="预填副标题")
    parser.add_argument("--badge", default="", help="预填角标")
    parser.add_argument("--author", default="", help="预填底部作者水印")
    parser.add_argument("--ratio", choices=["16:9", "9:16", "3:4", "1:1"], default="", help="预选画幅比例")
    parser.add_argument(
        "--style",
        choices=["bilibili-gold", "douyin-pop", "xhs-minimal", "tech-neon", "vinyl-podcast", "alert-red"],
        default="",
        help="预选视觉风格",
    )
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
        print(f"找不到封面工作台页面：{html_path}", file=sys.stderr)
        return 1

    port = pick_port(args.port)
    params = {k: v for k, v in (
        ("title", args.title),
        ("subtitle", args.subtitle),
        ("badge", args.badge),
        ("author", args.author),
        ("ratio", args.ratio),
        ("style", args.style),
    ) if v}
    qs = f"?{urllib.parse.urlencode(params)}" if params else ""
    url = f"http://{HOST}:{port}/{HTML_NAME}{qs}"

    handler = functools.partial(QuietHandler, directory=str(ASSETS_DIR))
    httpd = ThreadedServer((HOST, port), handler)

    print(f"[cover-craft-studio] 封面排版工作台已启动：{url}")
    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[cover-craft-studio] 服务已停止。")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
