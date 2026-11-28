#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""人声分离工作台 · AI 命令行批量分离脚本（自动调用隔离 venv，支持 2轨/4轨与 WAV/MP3）。"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MEDIA_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".mp4", ".mov", ".mkv"}
DEFAULT_VENV_DIR = Path(
    os.environ.get("VOCAL_SEP_VENV") or (Path.home() / ".vocal-separator" / "venv")
).expanduser()

STEM_CN = {
    "vocals": "人声",
    "drums": "鼓",
    "bass": "贝斯",
    "other": "其他",
}


def _venv_python() -> Path:
    return (DEFAULT_VENV_DIR / "Scripts" / "python.exe") if sys.platform == "win32" else (DEFAULT_VENV_DIR / "bin" / "python")


def ensure_runtime_or_reexec() -> None:
    """若当前 Python 缺乏 demucs/torch 且隔离 venv 已就绪，自动切入隔离 venv 透明执行。"""
    try:
        import demucs.api  # noqa: F401
        import torch  # noqa: F401
        return
    except ImportError:
        pass

    vpy = _venv_python()
    if vpy.is_file() and Path(sys.executable).resolve() != vpy.resolve():
        env = os.environ.copy()
        env["VOCAL_SEP_REEXEC"] = "1"
        proc = subprocess.run([str(vpy), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
        raise SystemExit(proc.returncode)

    print(
        "[提示] 当前环境尚未安装 Demucs 人声分离引擎。\n"
        "请先执行一键初始化：\n"
        f"  python \"{Path(__file__).resolve().parent / 'setup_env.py'}\"",
        file=sys.stderr,
    )
    raise SystemExit(2)


def find_ffmpeg() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def resolve_device(req: str) -> str:
    import torch
    if req != "auto":
        return req
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def write_audio(tensor, dst: Path, sample_rate: int, fmt: str) -> Path:
    """将分离音轨写入 WAV 或 MP3（带防削波归一化；MP3 缺失编码器时用 ffmpeg 兜底）。"""
    import numpy as np
    import soundfile as sf

    wav = tensor.detach().cpu().numpy().T.astype(np.float64)
    peak = float(np.abs(wav).max()) or 1.0
    if peak > 0.99:
        wav = wav * (0.99 / peak)
    wav = np.clip(wav, -1.0, 1.0)
    pcm16 = (wav * 32767.0).astype(np.int16)

    if fmt == "wav":
        sf.write(str(dst), pcm16, sample_rate, format="WAV", subtype="PCM_16")
        return dst

    # 优先尝试 soundfile 直接写 MP3
    try:
        sf.write(str(dst), pcm16, sample_rate, format="MP3", subtype="MPEG_LAYER_III")
        return dst
    except Exception:
        pass

    ffmpeg = find_ffmpeg()
    if ffmpeg:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_wav = Path(tmp.name)
        try:
            sf.write(str(tmp_wav), pcm16, sample_rate, format="WAV", subtype="PCM_16")
            proc = subprocess.run(
                [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_wav), "-b:a", "192k", str(dst)],
                capture_output=True,
                text=True,
            )
            if proc.returncode == 0 and dst.exists():
                return dst
        finally:
            tmp_wav.unlink(missing_ok=True)

    # 最后兜底降级为 WAV，保证产物可用
    fallback = dst.with_suffix(".wav")
    sf.write(str(fallback), pcm16, sample_rate, format="WAV", subtype="PCM_16")
    print(f"[警告] 本机编码器不支持 MP3，已自动降级保存为无损 WAV：{fallback}", file=sys.stderr)
    return fallback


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


def main() -> int:
    parser = argparse.ArgumentParser(description="离线 AI 人声与伴奏分离 CLI（Demucs）")
    parser.add_argument("inputs", nargs="+", help="音频/视频文件或目录路径")
    parser.add_argument("-o", "--output-dir", default="", help="输出目录（默认与源文件同目录）")
    parser.add_argument("-f", "--format", choices=["wav", "mp3"], default="wav", help="输出格式（默认 wav）")
    parser.add_argument("--stems", type=int, choices=[2, 4], default=2, help="2=人声+伴奏（默认），4=人声+鼓+贝斯+其他")
    parser.add_argument("--model", default="htdemucs", help="Demucs 模型名，默认 htdemucs")
    parser.add_argument("--device", choices=["auto", "cpu", "cuda", "mps"], default="auto", help="运算设备，默认 auto")
    parser.add_argument("-r", "--recursive", action="store_true", help="目录模式时递归子目录")
    parser.add_argument("--overwrite", action="store_true", help="覆盖已存在的结果文件")
    args = parser.parse_args()

    ensure_runtime_or_reexec()

    from demucs.api import Separator

    files = collect_inputs(args.inputs, args.recursive)
    if not files:
        print("[提示] 未找到可处理的音频/视频文件。", file=sys.stderr)
        return 1

    device = resolve_device(args.device)
    print(f"[vocal-separator] 加载模型：{args.model} | 设备：{device} | 待处理：{len(files)} 个文件")
    separator = Separator(model=args.model, device=device, progress=False)

    out_root = Path(args.output_dir).expanduser().resolve() if args.output_dir else None
    if out_root:
        out_root.mkdir(parents=True, exist_ok=True)

    ext = args.format
    ok_count = 0
    for idx, src in enumerate(files, 1):
        target_dir = out_root or src.parent
        stem_name = src.stem
        if args.stems == 2:
            expected = [target_dir / f"{stem_name}_伴奏.{ext}", target_dir / f"{stem_name}_人声.{ext}"]
        else:
            expected = [target_dir / f"{stem_name}_{cn}.{ext}" for cn in STEM_CN.values()]

        if not args.overwrite and all(p.exists() for p in expected):
            print(f"[{idx}/{len(files)}] 跳过（结果已存在）：{src.name}")
            ok_count += 1
            continue

        print(f"[{idx}/{len(files)}] 正在分离：{src.name} ...")
        _, separated = separator.separate_audio_file(str(src))
        sr = separator.samplerate

        if args.stems == 2:
            vocals = separated.get("vocals")
            if vocals is None:
                raise RuntimeError("模型未返回 vocals 轨")
            accompaniment = None
            for name, tensor in separated.items():
                if name != "vocals":
                    accompaniment = tensor if accompaniment is None else accompaniment + tensor
            out_a = write_audio(accompaniment, target_dir / f"{stem_name}_伴奏.{ext}", sr, ext)
            out_v = write_audio(vocals, target_dir / f"{stem_name}_人声.{ext}", sr, ext)
            print(f"  -> 伴奏：{out_a}")
            print(f"  -> 人声：{out_v}")
        else:
            for name, cn in STEM_CN.items():
                if name in separated:
                    out_p = write_audio(separated[name], target_dir / f"{stem_name}_{cn}.{ext}", sr, ext)
                    print(f"  -> {cn}：{out_p}")
        ok_count += 1

    print(f"[vocal-separator] 全部完成：共处理 {ok_count}/{len(files)} 个文件。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
