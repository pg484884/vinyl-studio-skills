#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""纯标准库 PNG/JPEG/GIF/WEBP 尺寸解析、平台合规体检与 MCP stdio 引擎。"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path
from typing import Any

PLATFORMS = {
    "bilibili": {"ratio": 16 / 9, "w": 1920, "h": 1080, "max_mb": 5.0, "label": "B站 16:9"},
    "douyin": {"ratio": 9 / 16, "w": 1080, "h": 1920, "max_mb": 10.0, "label": "抖音 9:16"},
    "xiaohongshu": {"ratio": 3 / 4, "w": 1080, "h": 1440, "max_mb": 10.0, "label": "小红书 3:4"},
    "wechat": {"ratio": 2.35, "w": 900, "h": 383, "max_mb": 5.0, "label": "公众号头图 2.35:1"},
}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def read_image_size(path: Path) -> tuple[int, int, str]:
    data = path.read_bytes()
    if len(data) < 24:
        raise ValueError("图片文件过小")
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        return w, h, "PNG"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", data[6:10])
        return w, h, "GIF"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return w, h, "WEBP"
        if chunk == b"VP8 " and len(data) >= 30:
            w, h = struct.unpack("<HH", data[26:30])
            return w & 0x3FFF, h & 0x3FFF, "WEBP"
    if data[:2] == b"\xff\xd8":
        idx = 2
        while idx + 4 < len(data):
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3) and idx + 9 <= len(data):
                h, w = struct.unpack(">HH", data[idx + 5 : idx + 9])
                return w, h, "JPEG"
            if idx + 4 > len(data):
                break
            seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
            if seg_len < 2:
                break
            idx += 2 + seg_len
    raise ValueError(f"无法识别图片尺寸头: {path.name}")


def audit_images(target: Path, platform: str = "xiaohongshu") -> dict[str, Any]:
    if platform not in PLATFORMS:
        raise ValueError(f"未知平台: {platform}")
    cfg = PLATFORMS[platform]
    files = [target] if target.is_file() else sorted(p for p in target.iterdir() if p.is_file() and p.suffix.lower() in IMG_EXTS)
    results: list[dict[str, Any]] = []
    for f in files:
        mb = round(f.stat().st_size / (1024 * 1024), 2)
        try:
            w, h, fmt = read_image_size(f)
            ratio = w / max(1, h)
            ratio_ok = abs(ratio - cfg["ratio"]) <= 0.08
            size_ok = mb <= cfg["max_mb"]
            cmd = f'ffmpeg -y -i "{f.name}" -vf "scale={cfg["w"]}:{cfg["h"]}:force_original_aspect_ratio=increase,crop={cfg["w"]}:{cfg["h"]}" "{f.stem}_{platform}.jpg"'
            results.append({
                "file": f.name, "format": fmt, "width": w, "height": h, "size_mb": mb,
                "ratio_ok": ratio_ok, "size_ok": size_ok, "ok": ratio_ok and size_ok, "ffmpeg_cmd": cmd,
            })
        except Exception as exc:
            results.append({"file": f.name, "size_mb": mb, "ok": False, "error": str(exc)})
    return {"platform": platform, "target": cfg, "count": len(results), "items": results}


def _mcp_resp(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def run_mcp_server() -> int:
    tools = [{
        "name": "audit_media_dimensions",
        "description": "离线检查目录或单张封面图片分辨率、比例与体积是否符合平台标准，并输出 FFmpeg 裁剪压缩命令。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_path": {"type": "string"},
                "platform": {"type": "string", "enum": list(PLATFORMS.keys()), "default": "xiaohongshu"},
            },
            "required": ["target_path"],
        },
    }]
    for raw in sys.stdin:
        ln = raw.strip()
        if not ln:
            continue
        req = json.loads(ln)
        rid, method, params = req.get("id"), req.get("method", ""), req.get("params") or {}
        if method == "initialize":
            resp = _mcp_resp(rid, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "image-batch-compressor", "version": "1.0.0"}})
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = _mcp_resp(rid, {"tools": tools})
        elif method == "tools/call":
            args = params.get("arguments") or {}
            try:
                data = audit_images(Path(args["target_path"]), args.get("platform", "xiaohongshu"))
                resp = _mcp_resp(rid, {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}], "isError": False})
            except Exception as exc:
                resp = _mcp_resp(rid, {"content": [{"type": "text", "text": f"ERROR: {exc}"}], "isError": True})
        elif rid is not None:
            resp = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}}
        else:
            continue
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="自媒体多平台封面尺寸体检器")
    p.add_argument("--check", action="store_true")
    p.add_argument("--mcp", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    pa = sub.add_parser("audit")
    pa.add_argument("target")
    pa.add_argument("--platform", default="xiaohongshu", choices=list(PLATFORMS.keys()))
    pa.add_argument("--json", action="store_true")
    args = p.parse_args()
    if args.check:
        print(json.dumps({"ok": True, "platforms": list(PLATFORMS.keys())}))
        return 0
    if args.mcp:
        return run_mcp_server()
    if args.cmd == "audit":
        print(json.dumps(audit_images(Path(args.target), args.platform), ensure_ascii=False, indent=2))
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
