#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""播客/长视频高光金句切条规划、B站章节生成与 FFmpeg 批切工具（纯标准库）。"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

TS_RE = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
)

HIGHLIGHT_SIGNALS = [
    (r"(?:最核心|关键在于|真相是|本质上|一句话总结|说白了|核心逻辑)", 18),
    (r"(?:千万别|绝对不要|90%的人|最大的坑|避坑|一定要记住)", 16),
    (r"(?:第一|第二|第三|三个方法|三个步骤|四个建议|\d+个技巧)", 12),
    (r"[？?！!]", 8),
    (r"(?:其实|但是|反而|结果|没想到|为什么)", 6),
]

CHAPTER_SIGNALS = re.compile(r"(?:首先|第一|第二|第三|接下来|下面聊|另一个|最后|总结一下|关于|为什么)")


@dataclass
class Cue:
    start_ms: int
    end_ms: int
    text: str


def parse_ts(h: str, m: str, s: str, ms: str) -> int:
    return ((int(h) * 3600) + (int(m) * 60) + int(s)) * 1000 + int(ms.ljust(3, "0")[:3])


def fmt_hms(ms: int) -> str:
    sec = max(0, int(round(ms / 1000)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def fmt_chapter(ms: int) -> str:
    sec = max(0, int(round(ms / 1000)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def load_subtitles(path: Path) -> list[Cue]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n{2,}", raw.strip())
    cues: list[Cue] = []
    for blk in blocks:
        lines = [ln.strip() for ln in blk.split("\n") if ln.strip()]
        if not lines or lines[0].upper().startswith("WEBVTT"):
            continue
        m = None
        ts_idx = -1
        for i, ln in enumerate(lines[:3]):
            m = TS_RE.search(ln)
            if m:
                ts_idx = i
                break
        if m is None:
            continue
        s = parse_ts(m.group(1), m.group(2), m.group(3), m.group(4))
        e = max(s + 200, parse_ts(m.group(5), m.group(6), m.group(7), m.group(8)))
        text = re.sub(r"<[^>]+>", "", " ".join(lines[ts_idx + 1 :])).strip()
        if text:
            cues.append(Cue(start_ms=s, end_ms=e, text=text))
    return sorted(cues, key=lambda c: c.start_ms)


def score_window(window: list[Cue]) -> tuple[float, list[str]]:
    joined = " ".join(c.text for c in window)
    dur_s = max((window[-1].end_ms - window[0].start_ms) / 1000.0, 1.0)
    score = min(30.0, len(joined) / dur_s * 3.5)
    reasons: list[str] = []
    for pat, weight in HIGHLIGHT_SIGNALS:
        hits = len(re.findall(pat, joined))
        if hits:
            score += min(weight * 1.5, hits * weight)
            reasons.append(pat.replace("(?:", "").replace(")", "")[:14])
    return round(score, 1), reasons[:3]


def build_chapters(cues: list[Cue], max_chapters: int) -> list[dict]:
    if not cues:
        return []
    total_ms = cues[-1].end_ms - cues[0].start_ms
    min_gap_ms = max(20_000, int(total_ms / max(max_chapters, 1) * 0.75))
    chapters: list[dict] = [{"time": "00:00", "ms": 0, "title": cues[0].text[:20].rstrip("，。！？,.!?") or "开场引入"}]
    last_ms = 0
    for idx, c in enumerate(cues[1:], 1):
        gap = c.start_ms - cues[idx - 1].end_ms
        since_last = c.start_ms - last_ms
        if since_last >= min_gap_ms and (gap >= 1200 or CHAPTER_SIGNALS.search(c.text)):
            title = c.text[:22].rstrip("，。！？,.!?")
            chapters.append({"time": fmt_chapter(c.start_ms), "ms": c.start_ms, "title": title})
            last_ms = c.start_ms
            if len(chapters) >= max_chapters:
                break
    return chapters


def pick_top_clips(cues: list[Cue], top_n: int, min_sec: int, max_sec: int) -> list[dict]:
    if not cues:
        return []
    candidates: list[dict] = []
    min_ms, max_ms = min_sec * 1000, max_sec * 1000
    n = len(cues)
    for i in range(n):
        win: list[Cue] = []
        for j in range(i, n):
            win.append(cues[j])
            dur = cues[j].end_ms - cues[i].start_ms
            if dur >= min_ms:
                if dur <= max_ms or len(win) == 1:
                    sc, reasons = score_window(win)
                    title = win[0].text[:20].rstrip("，。！？,.!?")
                    candidates.append({
                        "start_ms": cues[i].start_ms,
                        "end_ms": cues[j].end_ms,
                        "start": fmt_hms(cues[i].start_ms),
                        "end": fmt_hms(cues[j].end_ms),
                        "duration_sec": round(dur / 1000.0, 1),
                        "score": sc,
                        "title": title,
                        "reasons": reasons,
                        "transcript": " ".join(x.text for x in win),
                    })
                break

    # 按分数降序，贪心去重（防止选出高度重叠的时间段）
    candidates.sort(key=lambda x: x["score"], reverse=True)
    picked: list[dict] = []
    for cand in candidates:
        overlaps = any(
            not (cand["end_ms"] <= p["start_ms"] + 3000 or cand["start_ms"] >= p["end_ms"] - 3000)
            for p in picked
        )
        if not overlaps:
            picked.append(cand)
            if len(picked) >= top_n:
                break
    picked.sort(key=lambda x: x["start_ms"])
    for idx, p in enumerate(picked, 1):
        p["index"] = idx
    return picked


def find_ffmpeg() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="播客/长视频金句切条规划与 B站章节目录生成器")
    parser.add_argument("input", nargs="?", default="", help="输入 .srt 或 .vtt 字幕文件路径")
    parser.add_argument("--top", type=int, default=5, help="提取的高光切片数量，默认 5")
    parser.add_argument("--min-sec", type=int, default=25, help="单条切片最短秒数，默认 25")
    parser.add_argument("--max-sec", type=int, default=75, help="单条切片最长秒数，默认 75")
    parser.add_argument("--chapters", type=int, default=10, help="最多生成的章节数，默认 10")
    parser.add_argument("-o", "--output-dir", default="./clips_output", help="输出目录")
    parser.add_argument("--render", default="", help="可选：提供原视频路径，若本机有 ffmpeg 则直接切出 MP4")
    parser.add_argument("--check", action="store_true", help="输出环境检查 JSON")
    args = parser.parse_args()

    if args.check:
        ff = find_ffmpeg()
        print(json.dumps({
            "ok": True,
            "python": sys.version.split()[0],
            "ffmpeg_available": ff is not None,
            "ffmpeg_path": ff or "",
        }, ensure_ascii=False, indent=2))
        return 0

    if not args.input:
        parser.print_help()
        return 1

    src = Path(args.input).expanduser().resolve()
    cues = load_subtitles(src)
    if not cues:
        print("[错误] 字幕中未解析到有效时间轴条目。", file=sys.stderr)
        return 1

    out_dir = Path(args.output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    chapters = build_chapters(cues, args.chapters)
    clips = pick_top_clips(cues, args.top, args.min_sec, args.max_sec)

    # 1. B站/YouTube 章节目录
    chap_txt = "\n".join(f"{c['time']} {c['title']}" for c in chapters) + "\n"
    (out_dir / "chapters_bilibili.txt").write_text(chap_txt, encoding="utf-8-sig")

    # 2. Markdown 切片策划案
    md_lines = [f"# 长视频高光切片与章节方案（源文件：{src.name}）\n", "## 一、B站 / YouTube 简介章节目录\n```text\n" + chap_txt.strip() + "\n```\n", "## 二、Top 高光短视频切片清单\n"]
    for c in clips:
        md_lines.append(
            f"### 切片 #{c['index']}：{c['title']}（{c['start']} → {c['end']} · {c['duration_sec']}s · 推荐指数 {c['score']}）\n"
            f"> {c['transcript']}\n"
        )
    (out_dir / "clips_plan.md").write_text("\n".join(md_lines), encoding="utf-8")

    # 3. CSV 剪辑表
    with (out_dir / "clips_plan.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["序号", "开始时间", "结束时间", "时长(秒)", "推荐分", "建议标题", "片段台词"])
        for c in clips:
            w.writerow([c["index"], c["start"], c["end"], c["duration_sec"], c["score"], c["title"], c["transcript"]])

    # 4. FFmpeg 批切脚本（Windows .bat + Unix .sh）
    video_arg = args.render or "INPUT_VIDEO.mp4"
    bat_lines = ["@echo off", "chcp 65001 >nul"]
    sh_lines = ["#!/usr/bin/env bash", "set -e"]
    for c in clips:
        out_mp4 = f"clip_{c['index']:02d}.mp4"
        bat_lines.append(f'ffmpeg -y -ss {c["start"]} -to {c["end"]} -i "{video_arg}" -c copy "{out_mp4}"')
        sh_lines.append(f'ffmpeg -y -ss {c["start"]} -to {c["end"]} -i "{video_arg}" -c copy "{out_mp4}"')
    (out_dir / "cut_clips.bat").write_text("\r\n".join(bat_lines) + "\r\n", encoding="utf-8")
    (out_dir / "cut_clips.sh").write_text("\n".join(sh_lines) + "\n", encoding="utf-8")

    rendered: list[str] = []
    if args.render:
        vid = Path(args.render).expanduser().resolve()
        ff = find_ffmpeg()
        if ff and vid.is_file():
            for c in clips:
                dst_mp4 = out_dir / f"clip_{c['index']:02d}.mp4"
                proc = subprocess.run(
                    [ff, "-y", "-hide_banner", "-loglevel", "error", "-ss", c["start"], "-to", c["end"], "-i", str(vid), "-c", "copy", str(dst_mp4)],
                    capture_output=True, text=True,
                )
                if proc.returncode == 0 and dst_mp4.is_file():
                    rendered.append(str(dst_mp4))
        elif not ff:
            print("[提示] 未检测到本机 ffmpeg，已生成 cut_clips.bat / cut_clips.sh 供后续执行。", file=sys.stderr)

    print(json.dumps({
        "ok": True,
        "output_dir": str(out_dir),
        "chapters_count": len(chapters),
        "clips_count": len(clips),
        "rendered_mp4": rendered,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
