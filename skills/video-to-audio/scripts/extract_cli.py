#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""视频分离音频 · 命令行批量提取脚本（支持单文件与目录递归/直属扫描）。"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

MEDIA_EXTS = {
    ".mp4", ".mov", ".mkv", ".avi", ".flv", ".wmv", ".webm", ".m4v", ".ts",
    ".3gp", ".mpeg", ".mpg", ".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg",
}

FORMAT_CODECS = {
    "mp3": ("libmp3lame", ".mp3"),
    "wav": ("pcm_s16le", ".wav"),
    "m4a": ("aac", ".m4a"),
    "flac": ("flac", ".flac"),
}


def find_ffmpeg() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def collect_inputs(raw_inputs: list[str], recursive: bool) -> list[Path]:
    items: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_inputs:
        p = Path(raw).expanduser().resolve()
        if p.is_file():
            if p not in seen:
                seen.add(p)
                items.append(p)
        elif p.is_dir():
            it = p.rglob("*") if recursive else p.iterdir()
            for child in sorted(it):
                if child.is_file() and child.suffix.lower() in MEDIA_EXTS and child not in seen:
                    seen.add(child)
                    items.append(child)
        else:
            print(f"[警告] 路径不存在，已跳过：{raw}", file=sys.stderr)
    return items


def build_ffmpeg_cmd(
    ffmpeg: str,
    src: Path,
    dst: Path,
    fmt: str,
    bitrate: str,
    sample_rate: int | None,
    channels: int | None,
    start: str | None,
    duration: str | None,
) -> list[str]:
    codec, _ = FORMAT_CODECS[fmt]
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    if start:
        cmd.extend(["-ss", start])
    cmd.extend(["-i", str(src)])
    if duration:
        cmd.extend(["-t", duration])
    cmd.extend(["-vn", "-acodec", codec])
    if fmt in ("mp3", "m4a"):
        cmd.extend(["-b:a", bitrate])
    if sample_rate:
        cmd.extend(["-ar", str(sample_rate)])
    if channels:
        cmd.extend(["-ac", str(channels)])
    cmd.append(str(dst))
    return cmd


def main() -> int:
    parser = argparse.ArgumentParser(description="从视频批量离线提取纯净音频")
    parser.add_argument("inputs", nargs="*", help="输入视频/音频文件或文件夹路径")
    parser.add_argument("-f", "--format", choices=sorted(FORMAT_CODECS), default="mp3", help="导出格式，默认 mp3")
    parser.add_argument("-o", "--output-dir", default="", help="输出文件夹，默认与源文件同目录")
    parser.add_argument("--bitrate", default="192k", help="MP3/M4A 码率，默认 192k")
    parser.add_argument("--sample-rate", type=int, default=0, help="采样率（例如 44100），0 表示保持原采样率")
    parser.add_argument("--channels", type=int, choices=[1, 2], default=0, help="声道数（1 或 2）")
    parser.add_argument("--start", default="", help="起始时间（如 00:01:10 或 70）")
    parser.add_argument("--duration", default="", help="截取时长（如 30 或 00:00:30）")
    parser.add_argument("-r", "--recursive", action="store_true", help="目录模式时递归子目录")
    parser.add_argument("--overwrite", action="store_true", help="覆盖已存在的输出文件")
    parser.add_argument("--check", action="store_true", help="检查 FFmpeg 可用性并返回 JSON")
    args = parser.parse_args()

    ffmpeg = find_ffmpeg()
    if args.check:
        print(json.dumps({
            "ok": True,
            "ffmpeg_available": ffmpeg is not None,
            "ffmpeg_path": ffmpeg or "",
            "fallback_workbench": str(Path(__file__).resolve().parent / "launch.py"),
        }, ensure_ascii=False, indent=2))
        return 0

    if not args.inputs:
        parser.print_help()
        return 1

    if ffmpeg is None:
        print(
            "[提示] 当前环境未检测到 ffmpeg 或 imageio-ffmpeg。\n"
            "您可以：\n"
            "  1) 直接运行 `python scripts/launch.py` 打开零依赖浏览器黑胶工作台离线提取；\n"
            "  2) 或安装 `pip install imageio-ffmpeg` 后重新执行本命令。",
            file=sys.stderr,
        )
        return 2

    files = collect_inputs(args.inputs, args.recursive)
    if not files:
        print("[提示] 未找到可处理的音视频文件。", file=sys.stderr)
        return 1

    out_root = Path(args.output_dir).expanduser().resolve() if args.output_dir else None
    if out_root:
        out_root.mkdir(parents=True, exist_ok=True)

    _, ext = FORMAT_CODECS[args.format]
    ok_count = 0
    skip_count = 0
    fail_count = 0

    for idx, src in enumerate(files, 1):
        target_dir = out_root or src.parent
        dst = target_dir / f"{src.stem}{ext}"
        if dst.resolve() == src.resolve():
            dst = target_dir / f"{src.stem}_audio{ext}"
        if dst.exists() and not args.overwrite:
            print(f"[{idx}/{len(files)}] 跳过（已存在）：{dst}")
            skip_count += 1
            continue

        cmd = build_ffmpeg_cmd(
            ffmpeg=ffmpeg,
            src=src,
            dst=dst,
            fmt=args.format,
            bitrate=args.bitrate,
            sample_rate=args.sample_rate or None,
            channels=args.channels or None,
            start=args.start or None,
            duration=args.duration or None,
        )
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode == 0 and dst.exists():
            print(f"[{idx}/{len(files)}] 完成：{dst}")
            ok_count += 1
        else:
            err = (proc.stderr or proc.stdout or "").strip()
            print(f"[{idx}/{len(files)}] 失败：{src.name} -> {err}", file=sys.stderr)
            fail_count += 1

    print(f"处理汇总：成功 {ok_count} 个，跳过 {skip_count} 个，失败 {fail_count} 个。")
    return 0 if fail_count == 0 else 3


if __name__ == "__main__":
    raise SystemExit(main())
