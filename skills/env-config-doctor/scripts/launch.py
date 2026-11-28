#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Env Config Doctor 黑胶工作台启动器（纯标准库）。"""

from __future__ import annotations

import argparse, functools, http.server, json, socket, socketserver, sys, threading, webbrowser
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
HTML_NAME = "studio.html"
HOST = "127.0.0.1"
DEFAULT_PORT = 18811


def pick_port(start: int) -> int:
    for port in range(start, start + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((HOST, port))
                return port
            except OSError:
                continue
    raise RuntimeError("无可用端口")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        pass


class ThreadedServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    hp = ASSETS_DIR / HTML_NAME
    if args.check:
        print(json.dumps({"ok": hp.is_file(), "python": sys.version.split()[0]}, ensure_ascii=False))
        return 0 if hp.is_file() else 1
    port = pick_port(args.port)
    httpd = ThreadedServer((HOST, port), functools.partial(QuietHandler, directory=str(ASSETS_DIR)))
    url = f"http://{HOST}:{port}/{HTML_NAME}"
    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
