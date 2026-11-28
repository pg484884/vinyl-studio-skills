#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字幕精修、口播去水词与多格式转换核心引擎（100% 纯 Python 标准库）。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
TS_RE = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
)

# 中文口播高频水词与语气词正则
DEFAULT_FILLER_PATTERNS = [
    r"(?:^|[，。！？、\s])(?:呃+|啊+|嗯+|哦+|哎呀+|唉+|那个+|这个+|就是说|怎么说呢|然后呢|其实吧|对吧|对不对|是不是|也就是说)(?=[，。！？、\s]|$)",
    r"^(?:呃|啊|嗯|哦|那个|就是|然后)[，,、\s]+",
    r"[，,、\s]+(?:对吧|是不是|啊|呢|吧)$",
]

ASS_PRESETS = {
    "cinema-white": (
        "Style: Default,Microsoft YaHei,54,&H00FFFFFF,&H000000FF,&H00121212,&H64000000,"
        "-1,0,0,0,100,100,0,0,1,2.6,1.2,2,40,40,56,1"
    ),
    "yellow-pop": (
        "Style: Default,Microsoft YaHei,60,&H0045D6FF,&H000000FF,&H000D0D0D,&H80000000,"
        "-1,0,0,0,100,100,0,0,1,3.4,1.8,2,40,40,72,1"
    ),
}


@dataclass
class Cue:
    start_ms: int
    end_ms: int
    text: str


def parse_ts(h: str, m: str, s: str, ms: str) -> int:
    ms_val = int(ms.ljust(3, "0")[:3])
    return ((int(h) * 3600) + (int(m) * 60) + int(s)) * 1000 + ms_val


def fmt_srt_ts(ms: int) -> str:
    ms = max(0, int(round(ms)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, millis = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{millis:03d}"


def fmt_vtt_ts(ms: int) -> str:
    return fmt_srt_ts(ms).replace(",", ".")


def fmt_ass_ts(ms: int) -> str:
    ms = max(0, int(round(ms)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, millis = divmod(rem, 1000)
    cs = millis // 10
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def fmt_lrc_ts(ms: int) -> str:
    ms = max(0, int(round(ms)))
    total_s, millis = divmod(ms, 1000)
    m, s = divmod(total_s, 60)
    cs = millis // 10
    return f"[{m:02d}:{s:02d}.{cs:02d}]"


def fmt_chapter_ts(ms: int) -> str:
    total_s = max(0, int(round(ms / 1000)))
    h, rem = divmod(total_s, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def load_subtitles(path: Path) -> list[Cue]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n{2,}", raw.strip())
    cues: list[Cue] = []
    for blk in blocks:
        lines = [ln.strip() for ln in blk.split("\n") if ln.strip()]
        if not lines:
            continue
        if lines[0].upper().startswith("WEBVTT") or lines[0].upper().startswith("NOTE"):
            continue
        ts_idx = -1
        m = None
        for idx, ln in enumerate(lines[:3]):
            m = TS_RE.search(ln)
            if m:
                ts_idx = idx
                break
        if m is None:
            continue
        start_ms = parse_ts(m.group(1), m.group(2), m.group(3), m.group(4))
        end_ms = parse_ts(m.group(5), m.group(6), m.group(7), m.group(8))
        if end_ms <= start_ms:
            end_ms = start_ms + 300
        body = " ".join(lines[ts_idx + 1 :]).strip()
        body = re.sub(r"<[^>]+>", "", body)
        cues.append(Cue(start_ms=start_ms, end_ms=end_ms, text=body))
    return cues


def normalize_timeline(cues: list[Cue]) -> list[Cue]:
    """确保时间轴严格单调递增不重叠（兼容剪映专业版导入）。"""
    ordered = sorted(cues, key=lambda c: (c.start_ms, c.end_ms))
    out: list[Cue] = []
    prev_end = 0
    for c in ordered:
        s = max(c.start_ms, prev_end)
        e = max(c.end_ms, s + 200)
        out.append(Cue(start_ms=s, end_ms=e, text=c.text))
        prev_end = e
    return out


def write_srt(cues: list[Cue], path: Path) -> None:
    fixed = normalize_timeline(cues)
    lines: list[str] = []
    for i, c in enumerate(fixed, 1):
        lines.append(f"{i}\r\n{fmt_srt_ts(c.start_ms)} --> {fmt_srt_ts(c.end_ms)}\r\n{c.text}\r\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\r\n".join(lines), encoding="utf-8-sig", newline="")


def clean_text(text: str, custom_dict: dict[str, str], strip_fillers: bool = True) -> str:
    t = text.strip()
    for src, dst in custom_dict.items():
        if src:
            t = t.replace(src, dst)
    if strip_fillers:
        for pat in DEFAULT_FILLER_PATTERNS:
            t = re.sub(pat, "", t)
        # 清理口吃叠词，如“我我我”或“就是就是”
        t = re.sub(r"([\u4e00-\u9fff]{1,2})\1{1,2}(?=[，。！？\s\u4e00-\u9fff]|$)", r"\1", t)
    # 清理中文间多余空格与首尾孤立标点
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", t)
    t = re.sub(r"[，,、]{2,}", "，", t)
    t = re.sub(r"^[，,、。；;：:\s]+", "", t)
    t = re.sub(r"[，,、\s]+$", "", t)
    return t.strip()


def split_sentence_smart(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    # 优先按标点切分
    tokens = [p for p in re.split(r"([，。！？；：、,.!?;:])", text) if p]
    chunks: list[str] = []
    buf = ""
    for tok in tokens:
        if tok in "，。！？；：、,.!?;:":
            buf += tok
            continue
        if buf and len(buf) + len(tok) > max_chars:
            chunks.append(buf.strip("，,、 "))
            buf = tok
        else:
            buf += tok
    if buf.strip():
        chunks.append(buf.strip("，,、 "))

    final: list[str] = []
    for ch in chunks:
        if len(ch) <= max_chars:
            final.append(ch)
        else:
            for i in range(0, len(ch), max_chars):
                seg = ch[i : i + max_chars].strip()
                if seg:
                    final.append(seg)
    return [s for s in final if s] or [text]


def reflow_cues(cues: list[Cue], max_chars: int, min_chars: int, max_gap_ms: int) -> list[Cue]:
    # 先对长句做拆分（按字符比例插值时间戳）
    split_list: list[Cue] = []
    for c in cues:
        parts = split_sentence_smart(c.text, max_chars=max_chars)
        if len(parts) == 1:
            split_list.append(c)
            continue
        total_len = max(sum(len(p) for p in parts), 1)
        dur = max(c.end_ms - c.start_ms, 200 * len(parts))
        cur = c.start_ms
        for idx, p in enumerate(parts):
            if idx == len(parts) - 1:
                nxt = max(c.end_ms, cur + 200)
            else:
                share = max(200, int(round(dur * (len(p) / total_len))))
                nxt = cur + share
            split_list.append(Cue(start_ms=cur, end_ms=nxt, text=p))
            cur = nxt

    # 再将过短且间隔较小的邻近条合并
    merged: list[Cue] = []
    for c in split_list:
        if (
            merged
            and len(merged[-1].text) < min_chars
            and (c.start_ms - merged[-1].end_ms) <= max_gap_ms
            and len(merged[-1].text) + 1 + len(c.text) <= max_chars
        ):
            sep = "" if CJK_RE.search(merged[-1].text[-1:]) and CJK_RE.search(c.text[:1]) else " "
            merged[-1] = Cue(
                start_ms=merged[-1].start_ms,
                end_ms=max(merged[-1].end_ms, c.end_ms),
                text=f"{merged[-1].text}{sep}{c.text}".strip(),
            )
        else:
            merged.append(c)
    return normalize_timeline(merged)


def convert_to_format(cues: list[Cue], fmt: str, preset: str) -> str:
    fixed = normalize_timeline(cues)
    if fmt == "srt":
        return "\r\n".join(
            f"{i}\r\n{fmt_srt_ts(c.start_ms)} --> {fmt_srt_ts(c.end_ms)}\r\n{c.text}\r\n"
            for i, c in enumerate(fixed, 1)
        )
    if fmt == "vtt":
        body = "\n\n".join(f"{fmt_vtt_ts(c.start_ms)} --> {fmt_vtt_ts(c.end_ms)}\n{c.text}" for c in fixed)
        return f"WEBVTT\n\n{body}\n"
    if fmt == "lrc":
        return "\n".join(f"{fmt_lrc_ts(c.start_ms)}{c.text}" for c in fixed) + "\n"
    if fmt == "txt":
        return "\n".join(c.text for c in fixed) + "\n"
    if fmt == "chapters":
        chapters: list[str] = []
        last_ms = -999999
        for c in fixed:
            if not chapters or (c.start_ms - last_ms) >= 15000:
                title = c.text[:24].rstrip("，。！？,.!?")
                chapters.append(f"{fmt_chapter_ts(c.start_ms)} {title}")
                last_ms = c.start_ms
        return "\n".join(chapters) + "\n"
    if fmt == "ass":
        style_line = ASS_PRESETS.get(preset, ASS_PRESETS["cinema-white"])
        header = (
            "[Script Info]\n"
            "Title: Subtitle Master Studio Export\n"
            "ScriptType: v4.00+\n"
            "PlayResX: 1920\n"
            "PlayResY: 1080\n"
            "WrapStyle: 0\n\n"
            "[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
            "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"{style_line}\n\n"
            "[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        )
        events = "\n".join(
            f"Dialogue: 0,{fmt_ass_ts(c.start_ms)},{fmt_ass_ts(c.end_ms)},Default,,0,0,0,,{c.text}"
            for c in fixed
        )
        return header + events + "\n"
    raise ValueError(f"不支持的输出格式：{fmt}")


def cmd_stats(args: argparse.Namespace) -> int:
    src = Path(args.input).expanduser().resolve()
    cues = load_subtitles(src)
    overlaps = 0
    long_lines = 0
    total_chars = 0
    for i, c in enumerate(cues):
        total_chars += len(c.text)
        if len(c.text) > args.max_chars:
            long_lines += 1
        if i > 0 and c.start_ms < cues[i - 1].end_ms:
            overlaps += 1
    dur_s = round((cues[-1].end_ms - cues[0].start_ms) / 1000.0, 2) if cues else 0.0
    cps = round(total_chars / max(dur_s, 0.1), 2) if cues else 0.0
    print(json.dumps({
        "file": str(src),
        "cue_count": len(cues),
        "total_chars": total_chars,
        "duration_sec": dur_s,
        "chars_per_sec": cps,
        "overlaps": overlaps,
        "long_lines_over_limit": long_lines,
        "max_chars_threshold": args.max_chars,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    src = Path(args.input).expanduser().resolve()
    out = Path(args.output).expanduser().resolve() if args.output else src.with_name(f"{src.stem}.cleaned.srt")
    custom_dict: dict[str, str] = {}
    if args.dict:
        custom_dict = json.loads(Path(args.dict).expanduser().resolve().read_text(encoding="utf-8"))

    cues = load_subtitles(src)
    result: list[Cue] = []
    changed = 0
    dropped = 0
    for c in cues:
        new_t = clean_text(c.text, custom_dict, strip_fillers=not args.no_filler)
        if new_t != c.text:
            changed += 1
        if not new_t and args.drop_empty:
            dropped += 1
            continue
        result.append(Cue(start_ms=c.start_ms, end_ms=c.end_ms, text=new_t or c.text))

    write_srt(result, out)
    print(json.dumps({
        "ok": True,
        "output": str(out),
        "input_cues": len(cues),
        "output_cues": len(result),
        "changed_cues": changed,
        "dropped_empty": dropped,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_reflow(args: argparse.Namespace) -> int:
    src = Path(args.input).expanduser().resolve()
    out = Path(args.output).expanduser().resolve() if args.output else src.with_name(f"{src.stem}.reflow.srt")
    cues = load_subtitles(src)
    res = reflow_cues(cues, max_chars=args.max_chars, min_chars=args.min_chars, max_gap_ms=int(args.max_gap * 1000))
    write_srt(res, out)
    print(json.dumps({"ok": True, "output": str(out), "input_cues": len(cues), "output_cues": len(res)}, ensure_ascii=False, indent=2))
    return 0


def cmd_shift(args: argparse.Namespace) -> int:
    src = Path(args.input).expanduser().resolve()
    out = Path(args.output).expanduser().resolve() if args.output else src.with_name(f"{src.stem}.shifted.srt")
    cues = load_subtitles(src)
    speed = args.speed if args.speed > 0 else 1.0
    shifted = [
        Cue(
            start_ms=max(0, int(round(c.start_ms / speed)) + args.offset_ms),
            end_ms=max(200, int(round(c.end_ms / speed)) + args.offset_ms),
            text=c.text,
        )
        for c in cues
    ]
    write_srt(shifted, out)
    print(json.dumps({"ok": True, "output": str(out), "cues": len(shifted), "offset_ms": args.offset_ms, "speed": speed}, ensure_ascii=False, indent=2))
    return 0


def cmd_convert(args: argparse.Namespace) -> int:
    src = Path(args.input).expanduser().resolve()
    ext = "txt" if args.to == "chapters" else args.to
    out = Path(args.output).expanduser().resolve() if args.output else src.with_suffix(f".{ext}")
    cues = load_subtitles(src)
    content = convert_to_format(cues, args.to, args.preset)
    out.parent.mkdir(parents=True, exist_ok=True)
    enc = "utf-8-sig" if args.to in ("srt", "ass", "txt", "chapters") else "utf-8"
    out.write_text(content, encoding=enc, newline="" if args.to == "srt" else "\n")
    print(json.dumps({"ok": True, "output": str(out), "format": args.to, "cues": len(cues)}, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="字幕精修、口播去水词与多格式转换工具")
    parser.add_argument("--check", action="store_true", help="输出环境自检 JSON")
    sub = parser.add_subparsers(dest="cmd")

    p_stats = sub.add_parser("stats", help="分析字幕健康指标")
    p_stats.add_argument("input", help="输入 SRT/VTT 文件")
    p_stats.add_argument("--max-chars", type=int, default=18, help="超长告警字数阈值")
    p_stats.set_defaults(func=cmd_stats)

    p_clean = sub.add_parser("clean", help="清除口播水词与自定义词典替换")
    p_clean.add_argument("input", help="输入 SRT/VTT 文件")
    p_clean.add_argument("-o", "--output", default="", help="输出 SRT 文件路径")
    p_clean.add_argument("--dict", default="", help="自定义替换 JSON 词典路径")
    p_clean.add_argument("--no-filler", action="store_true", help="仅做词典替换，不去水词")
    p_clean.add_argument("--drop-empty", action="store_true", help="丢弃清洗后为空的字幕条")
    p_clean.set_defaults(func=cmd_clean)

    p_reflow = sub.add_parser("reflow", help="重排单屏断句与合并短句")
    p_reflow.add_argument("input", help="输入 SRT/VTT 文件")
    p_reflow.add_argument("-o", "--output", default="", help="输出 SRT 文件路径")
    p_reflow.add_argument("--max-chars", type=int, default=16, help="单条最大字符数")
    p_reflow.add_argument("--min-chars", type=int, default=4, help="触发合并的最小字符数")
    p_reflow.add_argument("--max-gap", type=float, default=0.5, help="允许合并的最大间隔秒数")
    p_reflow.set_defaults(func=cmd_reflow)

    p_shift = sub.add_parser("shift", help="整体平移时间轴与倍速校准")
    p_shift.add_argument("input", help="输入 SRT/VTT 文件")
    p_shift.add_argument("-o", "--output", default="", help="输出 SRT 文件路径")
    p_shift.add_argument("--offset-ms", type=int, default=0, help="平移毫秒数（正数推迟，负数提前）")
    p_shift.add_argument("--speed", type=float, default=1.0, help="视频倍速因子（如 1.25 表示加快 1.25x）")
    p_shift.set_defaults(func=cmd_shift)

    p_conv = sub.add_parser("convert", help="导出为 ASS / VTT / LRC / TXT / B站章节目录")
    p_conv.add_argument("input", help="输入 SRT/VTT 文件")
    p_conv.add_argument("--to", required=True, choices=["srt", "vtt", "ass", "lrc", "txt", "chapters"], help="目标格式")
    p_conv.add_argument("--preset", choices=sorted(ASS_PRESETS), default="yellow-pop", help="ASS 字幕预设样式")
    p_conv.add_argument("-o", "--output", default="", help="输出文件路径")
    p_conv.set_defaults(func=cmd_convert)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.check:
        print(json.dumps({
            "ok": True,
            "python": sys.version.split()[0],
            "zero_dependency": True,
            "supported_exports": ["srt", "vtt", "ass", "lrc", "txt", "chapters"],
        }, ensure_ascii=False, indent=2))
        return 0
    if not hasattr(args, "func"):
        parser.print_help()
        return 1
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
