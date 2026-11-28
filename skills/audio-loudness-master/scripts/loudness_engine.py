#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""口播音频离线声学体检、FFmpeg EBU R128 标准化与 MCP stdio 工具引擎。"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

PRESETS: dict[str, dict[str, float | str]] = {
    "bilibili": {"label": "B站 / YouTube", "i": -14.0, "tp": -1.0, "lra": 9.0},
    "douyin": {"label": "抖音 / 快手 / 视频号", "i": -13.0, "tp": -1.0, "lra": 7.0},
    "podcast": {"label": "小宇宙 / 播客", "i": -16.0, "tp": -1.5, "lra": 10.0},
    "broadcast": {"label": "广电 / 课程母带", "i": -23.0, "tp": -2.0, "lra": 7.0},
}


def find_ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def _db(linear: float) -> float:
    if linear <= 1e-9:
        return -90.0
    return round(20.0 * math.log10(linear), 2)


def analyze_wav(wav_path: Path, preset: str = "bilibili") -> dict[str, Any]:
    """纯标准库读取 8/16/24/32-bit PCM WAV，计算峰值、RMS、削波率与静音建议。"""
    if preset not in PRESETS:
        raise ValueError(f"未知预设: {preset}，可选: {', '.join(PRESETS)}")
    if not wav_path.is_file():
        raise FileNotFoundError(f"找不到音频文件: {wav_path}")

    with wave.open(str(wav_path), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)

    if sampwidth not in (1, 2, 3, 4):
        raise ValueError(f"暂不支持的 PCM 位深: {sampwidth * 8}-bit")

    total_samples = nframes * channels
    if total_samples == 0:
        raise ValueError("音频为空文件（0 帧）")

    max_int = float((1 << (8 * sampwidth - 1)) - 1) if sampwidth > 1 else 127.0
    sum_sq = 0.0
    peak_abs = 0.0
    clipped = 0
    window_size = max(1, int(framerate * 0.2) * channels)
    silent_windows = 0
    total_windows = 0

    # 为避免超长音频占用过多纯 Python 循环时间，步长采样保持精准估算
    step_samples = 1
    if total_samples > 2_000_000:
        step_samples = max(1, total_samples // 1_000_000)

    win_sq = 0.0
    win_count = 0
    sampled = 0

    for idx in range(0, total_samples, step_samples):
        offset = idx * sampwidth
        chunk = raw[offset : offset + sampwidth]
        if len(chunk) < sampwidth:
            break
        if sampwidth == 1:
            val = float(chunk[0] - 128)
        elif sampwidth == 2:
            val = float(struct.unpack("<h", chunk)[0])
        elif sampwidth == 3:
            b0, b1, b2 = chunk[0], chunk[1], chunk[2]
            ival = b0 | (b1 << 8) | (b2 << 16)
            if ival & 0x800000:
                ival -= 0x1000000
            val = float(ival)
        else:
            val = float(struct.unpack("<i", chunk)[0])

        norm = abs(val) / max_int
        if norm > peak_abs:
            peak_abs = norm
        if norm >= 0.99:
            clipped += 1
        sum_sq += norm * norm
        sampled += 1

        win_sq += norm * norm
        win_count += 1
        if win_count >= max(1, window_size // step_samples):
            total_windows += 1
            if math.sqrt(win_sq / win_count) < 0.01:
                silent_windows += 1
            win_sq = 0.0
            win_count = 0

    rms = math.sqrt(sum_sq / max(1, sampled))
    peak_dbfs = _db(peak_abs)
    rms_dbfs = _db(rms)
    crest_db = round(peak_dbfs - rms_dbfs, 2)
    silence_ratio = round(silent_windows / max(1, total_windows) * 100.0, 1)
    duration_sec = round(nframes / max(1, framerate), 2)

    p_cfg = PRESETS[preset]
    target_i = float(p_cfg["i"])
    # 使用经验值估算口播 RMS 与综合响度差异，提示需要增益补偿范围
    est_delta_db = round(target_i - rms_dbfs, 1)

    issues: list[str] = []
    if clipped > 0:
        issues.append(f"检测到 {clipped} 个抽样接近/达到 0 dBFS 削波失真，需启用限制器 (-1 dBTP)。")
    if rms_dbfs < -24.0:
        issues.append(f"人声偏小（RMS {rms_dbfs} dBFS），建议约 +{abs(est_delta_db)} dB 响度拉升。")
    elif rms_dbfs > -10.5:
        issues.append(f"整体偏响且压缩过重（RMS {rms_dbfs} dBFS），建议回调防平台压扁。")
    if silence_ratio >= 25.0:
        issues.append(f"低音量/停顿窗口占比 {silence_ratio}%，建议顺手做去气口与降噪处理。")
    if not issues:
        issues.append("动态范围与电平健康，可直接按目标平台预设做 EBU R128 微调。")

    return {
        "file": str(wav_path),
        "preset": preset,
        "preset_label": p_cfg["label"],
        "target_lufs": target_i,
        "target_tp": float(p_cfg["tp"]),
        "duration_sec": duration_sec,
        "sample_rate": framerate,
        "channels": channels,
        "bit_depth": sampwidth * 8,
        "peak_dbfs": peak_dbfs,
        "rms_dbfs": rms_dbfs,
        "crest_factor_db": crest_db,
        "clipped_samples": clipped,
        "silence_ratio_pct": silence_ratio,
        "estimated_gain_delta_db": est_delta_db,
        "issues": issues,
        "recommended_command": build_command_string(str(wav_path), f"{wav_path.stem}_{preset}.wav", preset, denoise=True),
    }


def build_command_string(input_file: str, output_file: str, preset: str = "bilibili", denoise: bool = True) -> str:
    cfg = PRESETS.get(preset, PRESETS["bilibili"])
    filters = []
    if denoise:
        filters.extend(["highpass=f=80", "afftdn=nf=-25"])
    filters.append(f"loudnorm=I={cfg['i']}:TP={cfg['tp']}:LRA={cfg['lra']}")
    af = ",".join(filters)
    return f'ffmpeg -y -i "{input_file}" -af "{af}" -ar 48000 -c:a pcm_s16le "{output_file}"'


def normalize_audio(input_path: Path, output_path: Path, preset: str = "bilibili", denoise: bool = True) -> dict[str, Any]:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("本机未检测到 ffmpeg，可先安装 FFmpeg 或使用工作台复制标准命令执行。")
    if not input_path.is_file():
        raise FileNotFoundError(f"找不到输入音频: {input_path}")
    cfg = PRESETS[preset]

    pre_filters = ["highpass=f=80", "afftdn=nf=-25"] if denoise else []
    pass1_af = ",".join(pre_filters + [f"loudnorm=I={cfg['i']}:TP={cfg['tp']}:LRA={cfg['lra']}:print_format=json"])
    p1 = subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-i", str(input_path), "-af", pass1_af, "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if p1.returncode != 0:
        raise RuntimeError(f"FFmpeg Pass 1 探测失败: {p1.stderr[-400:]}")

    # 尝试解析 Pass 1 JSON 做精确双遍校准；若不可解析则退化单遍 loudnorm
    stderr = p1.stderr
    l_start = stderr.rfind("{")
    l_end = stderr.rfind("}")
    measured = {}
    if l_start != -1 and l_end > l_start:
        try:
            measured = json.loads(stderr[l_start : l_end + 1])
        except json.JSONDecodeError:
            measured = {}

    if {"input_i", "input_tp", "input_lra", "input_thresh", "target_offset"} <= set(measured.keys()):
        ln = (
            f"loudnorm=I={cfg['i']}:TP={cfg['tp']}:LRA={cfg['lra']}:"
            f"measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
            f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
            f"offset={measured['target_offset']}:linear=true:print_format=summary"
        )
        mode = "dual_pass_linear"
    else:
        ln = f"loudnorm=I={cfg['i']}:TP={cfg['tp']}:LRA={cfg['lra']}"
        mode = "single_pass"

    pass2_af = ",".join(pre_filters + [ln])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    p2 = subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-i", str(input_path), "-af", pass2_af, "-ar", "48000", str(output_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if p2.returncode != 0:
        raise RuntimeError(f"FFmpeg Pass 2 导出失败: {p2.stderr[-400:]}")

    return {
        "ok": True,
        "mode": mode,
        "preset": preset,
        "denoise": denoise,
        "input": str(input_path),
        "output": str(output_path),
        "measured_pass1": measured,
    }


def _format_markdown(res: dict[str, Any]) -> str:
    lines = [
        f"# 声学体检报告 · {Path(res['file']).name}",
        "",
        f"- **目标平台预设**：`{res['preset']}`（{res['preset_label']} / `{res['target_lufs']} LUFS`）",
        f"- **音频规格**：{res['duration_sec']}s · {res['sample_rate']} Hz · {res['channels']} ch · {res['bit_depth']}-bit",
        f"- **峰值电平**：`{res['peak_dbfs']} dBFS`（削波抽样：`{res['clipped_samples']}`）",
        f"- **RMS 均方根响度**：`{res['rms_dbfs']} dBFS`（动态波峰因数 `{res['crest_factor_db']} dB`）",
        f"- **低音量静音窗口占比**：`{res['silence_ratio_pct']}%`",
        "",
        "## 诊断与处理建议",
    ]
    for item in res["issues"]:
        lines.append(f"- {item}")
    lines.extend([
        "",
        "## 一键标准化命令（含低切 + 降噪）",
        "```bash",
        res["recommended_command"],
        "```",
    ])
    return "\n".join(lines)


def _mcp_response(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def run_mcp_server() -> int:
    """标准 JSON-RPC 2.0 MCP stdio 服务（兼容按行 JSON-RPC）。"""
    tools = [
        {
            "name": "analyze_wav_loudness",
            "description": "离线解析本地 WAV 音频峰值、RMS 响度、削波与静音占比，并生成平台响度建议。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "wav_path": {"type": "string", "description": "本地 WAV 文件路径"},
                    "preset": {"type": "string", "enum": list(PRESETS.keys()), "default": "bilibili"},
                },
                "required": ["wav_path"],
            },
        },
        {
            "name": "build_loudnorm_command",
            "description": "生成支持高通滤波、FFmpeg 降噪与 EBU R128 标准化的可执行命令。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "input_file": {"type": "string"},
                    "output_file": {"type": "string"},
                    "preset": {"type": "string", "enum": list(PRESETS.keys()), "default": "bilibili"},
                    "denoise": {"type": "boolean", "default": True},
                },
                "required": ["input_file", "output_file"],
            },
        },
    ]

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "initialize":
            resp = _mcp_response(req_id, {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "audio-loudness-master", "version": "1.0.0"},
            })
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = _mcp_response(req_id, {"tools": tools})
        elif method == "tools/call":
            tname = params.get("name")
            args = params.get("arguments") or {}
            try:
                if tname == "analyze_wav_loudness":
                    data = analyze_wav(Path(args["wav_path"]), args.get("preset", "bilibili"))
                elif tname == "build_loudnorm_command":
                    data = {
                        "command": build_command_string(
                            args["input_file"], args["output_file"], args.get("preset", "bilibili"), bool(args.get("denoise", True))
                        )
                    }
                else:
                    raise ValueError(f"未知工具: {tname}")
                resp = _mcp_response(req_id, {
                    "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}],
                    "isError": False,
                })
            except Exception as exc:
                resp = _mcp_response(req_id, {
                    "content": [{"type": "text", "text": f"ERROR: {exc}"}],
                    "isError": True,
                })
        elif req_id is not None:
            resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
        else:
            continue

        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="口播音频降噪与 EBU R128 响度标准化引擎")
    parser.add_argument("--check", action="store_true", help="输出运行环境自检 JSON")
    parser.add_argument("--mcp", action="store_true", help="以 MCP stdio 服务模式启动")
    sub = parser.add_subparsers(dest="cmd")

    p_ana = sub.add_parser("analyze", help="离线体检本地 WAV 文件")
    p_ana.add_argument("input", help="WAV 文件路径")
    p_ana.add_argument("--preset", default="bilibili", choices=list(PRESETS.keys()))
    p_ana.add_argument("--json", action="store_true", help="输出 JSON 格式")
    p_ana.add_argument("-o", "--output", help="保存 Markdown 报告路径")

    p_norm = sub.add_parser("normalize", help="执行降噪与双遍 EBU R128 标准化")
    p_norm.add_argument("input", help="输入音视频路径")
    p_norm.add_argument("-o", "--output", required=True, help="输出音频路径")
    p_norm.add_argument("--preset", default="bilibili", choices=list(PRESETS.keys()))
    p_norm.add_argument("--denoise", action="store_true", help="启用 80Hz 高通去轰鸣 + afftdn 降噪")

    args = parser.parse_args()

    if args.check:
        ff = find_ffmpeg()
        print(json.dumps({
            "ok": True,
            "python": sys.version.split()[0],
            "ffmpeg_available": bool(ff),
            "ffmpeg_path": ff,
            "presets": list(PRESETS.keys()),
        }, ensure_ascii=False, indent=2))
        return 0

    if args.mcp:
        return run_mcp_server()

    if args.cmd == "analyze":
        res = analyze_wav(Path(args.input), args.preset)
        md = _format_markdown(res)
        if args.output:
            Path(args.output).write_text(md, encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else md)
        return 0

    if args.cmd == "normalize":
        res = normalize_audio(Path(args.input), Path(args.output), args.preset, args.denoise)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
