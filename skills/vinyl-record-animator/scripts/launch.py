#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""黑胶唱片动画工作台启动器（纯 Python 标准库，跨平台本地安全上下文伺服）。"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"
HTML_NAME = "vinyl-studio.html"
HOST = "127.0.0.1"
DEFAULT_PORT = 18802


def find_chromium_browser() -> str | None:
    """优先查找支持 WebCodecs 逐帧导出的 Edge / Chrome 浏览器路径。"""
    candidates: list[str] = []
    if sys.platform == "win32":
        for root in (
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            os.environ.get("LOCALAPPDATA", ""),
        ):
            if not root:
                continue
            candidates.extend([
                str(Path(root) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
                str(Path(root) / "Google" / "Chrome" / "Application" / "chrome.exe"),
            ])
    elif sys.platform == "darwin":
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ])
    else:
        for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                return found
    for c in candidates:
        if c and Path(c).is_file():
            return c
    return None


def open_preferred_browser(url: str) -> None:
    browser_exe = find_chromium_browser()
    if browser_exe:
        try:
            kwargs: dict = {"close_fds": True}
            if sys.platform == "win32":
                kwargs["creationflags"] = (
                    getattr(subprocess, "DETACHED_PROCESS", 0)
                    | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
            subprocess.Popen([browser_exe, url], **kwargs)
            return
        except Exception:
            pass
    webbrowser.open(url)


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
    parser = argparse.ArgumentParser(description="启动离线黑胶唱片动画 MP4 生成工作台")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="起始监听端口，默认 18802")
    parser.add_argument("--no-browser", action="store_true", help="仅启动服务，不自动打开浏览器")
    parser.add_argument("--check", action="store_true", help="输出环境检查 JSON 后退出")
    args = parser.parse_args()

    html_path = ASSETS_DIR / HTML_NAME
    browser_exe = find_chromium_browser()
    if args.check:
        print(json.dumps({
            "ok": html_path.is_file(),
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "html_exists": html_path.is_file(),
            "html_path": str(html_path),
            "chromium_browser": browser_exe or "",
        }, ensure_ascii=False, indent=2))
        return 0 if html_path.is_file() else 1

    if not html_path.is_file():
        print(f"找不到工作台页面：{html_path}", file=sys.stderr)
        return 1

    port = pick_port(args.port)
    handler = functools.partial(QuietHandler, directory=str(ASSETS_DIR))
    httpd = ThreadedServer((HOST, port), handler)
    url = f"http://{HOST}:{port}/{HTML_NAME}"

    print(f"[vinyl-record-animator] 本地工作台已启动：{url}")
    print("[vinyl-record-animator] 提示：通过 http://127.0.0.1 本地访问以启用 WebCodecs 高清不掉帧 MP4 导出。按 Ctrl+C 停止。")

    if not args.no_browser:
        threading.Timer(0.4, lambda: open_preferred_browser(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[vinyl-record-animator] 服务已停止。")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
