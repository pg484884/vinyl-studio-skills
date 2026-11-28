#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""爆款视频封面批量预填方案生成器（纯标准库）。"""

from __future__ import annotations

import argparse
import html
import json
import sys
import urllib.parse
from pathlib import Path

SAMPLE_ITEMS = [
    {
        "title": "别再瞎剪了！\n[3分钟]搞定专业字幕",
        "subtitle": "剪映导入天然对齐 · 全程离线",
        "badge": "2026实测",
        "ratio": "16:9",
        "style": "bilibili-gold",
        "author": "@效率工坊",
    },
    {
        "title": "为什么你的视频\n[没流量]？",
        "subtitle": "千万别把字放在抖音遮挡区",
        "badge": "避坑必看",
        "ratio": "9:16",
        "style": "douyin-pop",
        "author": "@效率工坊",
    },
    {
        "title": "打工人必看\n[零门槛]离线提音频",
        "subtitle": "不用装任何软件 · 打开即用",
        "badge": "干货分享",
        "ratio": "3:4",
        "style": "xhs-minimal",
        "author": "@效率工坊",
    },
]


def main() -> int:
    parser = argparse.ArgumentParser(description="批量封面标题方案生成与预填导航板")
    parser.add_argument("input_json", nargs="?", default="", help="包含封面列表的 JSON 文件路径")
    parser.add_argument("-o", "--output", default="cover_board.html", help="生成的导航板 HTML 文件")
    parser.add_argument("--port", type=int, default=18804, help="本地封面工作台端口")
    parser.add_argument("--init-sample", default="", help="生成示例 JSON 配置文件后退出")
    parser.add_argument("--check", action="store_true", help="输出自检 JSON")
    args = parser.parse_args()

    if args.check:
        print(json.dumps({"ok": True, "python": sys.version.split()[0], "sample_count": len(SAMPLE_ITEMS)}, ensure_ascii=False, indent=2))
        return 0

    if args.init_sample:
        out_sample = Path(args.init_sample).expanduser().resolve()
        out_sample.parent.mkdir(parents=True, exist_ok=True)
        out_sample.write_text(json.dumps(SAMPLE_ITEMS, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[cover-craft-studio] 示例方案已写入：{out_sample}")
        return 0

    if not args.input_json:
        parser.print_help()
        return 1

    items = json.loads(Path(args.input_json).expanduser().resolve().read_text(encoding="utf-8"))
    cards: list[str] = []
    for idx, item in enumerate(items, 1):
        params = {k: str(item[k]) for k in ("title", "subtitle", "badge", "ratio", "style", "author") if item.get(k)}
        link = f"http://127.0.0.1:{args.port}/cover-studio.html?{urllib.parse.urlencode(params)}"
        cards.append(
            f"<div class='card'><div class='meta'>#{idx} · {html.escape(params.get('ratio','16:9'))} · "
            f"{html.escape(params.get('style','bilibili-gold'))}</div>"
            f"<h3>{html.escape(params.get('title','')).replace(chr(10),'<br>')}</h3>"
            f"<p>{html.escape(params.get('subtitle',''))}</p>"
            f"<a href='{html.escape(link)}' target='_blank'>在封面工坊中打开并导出 →</a></div>"
        )

    doc = (
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='UTF-8'><title>批量封面方案看板</title>"
        "<style>body{background:#101216;color:#e9ebef;font-family:sans-serif;padding:28px;margin:0}"
        "h1{margin:0 0 8px}p.tip{color:#98a1ae;margin:0 0 22px}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:16px}"
        ".card{background:#171a1f;border:1px solid #2c323b;border-radius:12px;padding:16px}"
        ".meta{font-size:12px;color:#e6b455;margin-bottom:8px}h3{margin:0 0 8px;font-size:17px}"
        ".card p{color:#98a1ae;font-size:13px;margin:0 0 14px}"
        "a{display:inline-block;padding:7px 12px;border-radius:7px;background:#e6b455;color:#221a06;text-decoration:none;font-weight:600;font-size:13px}"
        "</style></head><body><h1>批量封面方案导航板</h1>"
        f"<p class='tip'>请先运行 <code>python scripts/launch.py --port {args.port} --no-browser</code>，再点击下方卡片一键预填并导出高清图片。</p>"
        f"<div class='grid'>{''.join(cards)}</div></body></html>"
    )
    out_html = Path(args.output).expanduser().resolve()
    out_html.write_text(doc, encoding="utf-8")
    print(f"[cover-craft-studio] 批量导航板已生成：{out_html}（共 {len(items)} 个方案）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
