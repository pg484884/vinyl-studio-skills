#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""人声分离工作台 · 黑胶风 Web 控制面板服务（自动接管隔离 venv，数据外置不写只读 Skill 目录）。"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
from pathlib import Path

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MODEL_NAME = "htdemucs"

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"
DATA_DIR = Path(os.environ.get("VOCAL_SEP_DATA_DIR") or (Path.home() / ".vocal-separator")).expanduser()
DEFAULT_VENV_DIR = Path(os.environ.get("VOCAL_SEP_VENV") or (Path.home() / ".vocal-separator" / "venv")).expanduser()

UPLOAD_DIR = DATA_DIR / "uploads"
OUTPUT_DIR = DATA_DIR / "output"


def _venv_python() -> Path:
    return (DEFAULT_VENV_DIR / "Scripts" / "python.exe") if sys.platform == "win32" else (DEFAULT_VENV_DIR / "bin" / "python")


def ensure_runtime_or_reexec() -> None:
    try:
        import demucs.api  # noqa: F401
        import flask  # noqa: F401
        import torch  # noqa: F401
        return
    except ImportError:
        pass

    vpy = _venv_python()
    if vpy.is_file() and Path(sys.executable).resolve() != vpy.resolve():
        proc = subprocess.run([str(vpy), str(Path(__file__).resolve()), *sys.argv[1:]])
        raise SystemExit(proc.returncode)

    print(
        "[提示] 当前环境尚未安装人声分离工作台依赖（flask/demucs/torch）。\n"
        "请先运行一键安装脚本：\n"
        f"  python \"{Path(__file__).resolve().parent / 'setup_env.py'}\"",
        file=sys.stderr,
    )
    raise SystemExit(2)


def _find_ffmpeg() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _pick_port(start: int) -> int:
    for port in range(start, start + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((HOST, port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"端口 {start}~{start + 29} 均已被占用")


def create_app(device_req: str = "auto", out_dir: Path | None = None):
    from flask import Flask, jsonify, request, send_file, send_from_directory
    import numpy as np
    import torch

    try:
        import soundfile as sf
    except Exception:
        sf = None

    effective_out = out_dir or OUTPUT_DIR
    effective_out.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    if device_req == "auto":
        if torch.cuda.is_available():
            device = "cuda"
        elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            device = "mps"
        else:
            device = "cpu"
    else:
        device = device_req

    app = Flask(__name__)

    jobs: dict = {}
    jobs_lock = threading.Lock()
    sep_holder = {"sep": None}
    sep_lock = threading.Lock()
    active_job = {"id": None}
    active_job_lock = threading.Lock()

    def update_job(job_id: str, **fields) -> None:
        with jobs_lock:
            job = jobs.get(job_id)
            if job is not None:
                job.update(fields)
                job["updated_at"] = time.time()

    def demucs_callback(info: dict) -> None:
        if info.get("state") != "end":
            return
        job_id = active_job["id"]
        if job_id is None:
            return
        length = max(int(info.get("audio_length", 0)), 1)
        offset = int(info.get("segment_offset", 0))
        p = 0.10 + 0.78 * min(1.0, offset / length)
        update_job(job_id, progress=round(p, 4), message="分离中")

    def get_separator():
        if sep_holder["sep"] is None:
            with sep_lock:
                if sep_holder["sep"] is None:
                    from demucs.api import Separator
                    sep_holder["sep"] = Separator(
                        model=MODEL_NAME,
                        device=device,
                        progress=False,
                        callback=demucs_callback,
                    )
        return sep_holder["sep"]

    def sanitize_stem(raw: str) -> str:
        stem = Path(raw).stem
        stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", stem).strip()
        return stem or "audio"

    def write_audio(tensor, path: Path, sample_rate: int, fmt: str) -> str:
        if sf is None:
            raise RuntimeError("缺少 soundfile，无法导出音频")
        wav = tensor.detach().cpu().numpy().T.astype(np.float64)
        peak = float(np.abs(wav).max()) or 1.0
        if peak > 0.99:
            wav = wav * (0.99 / peak)
        wav = np.clip(wav, -1.0, 1.0)
        pcm16 = (wav * 32767.0).astype(np.int16)

        if fmt == "mp3":
            try:
                sf.write(str(path), pcm16, sample_rate, format="MP3", subtype="MPEG_LAYER_III")
                return path.name
            except Exception:
                ffmpeg = _find_ffmpeg()
                if ffmpeg:
                    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                        tmp_wav = Path(tmp.name)
                    try:
                        sf.write(str(tmp_wav), pcm16, sample_rate, format="WAV", subtype="PCM_16")
                        proc = subprocess.run(
                            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_wav), "-b:a", "192k", str(path)],
                            capture_output=True,
                        )
                        if proc.returncode == 0 and path.exists():
                            return path.name
                    finally:
                        tmp_wav.unlink(missing_ok=True)
                wav_path = path.with_suffix(".wav")
                sf.write(str(wav_path), pcm16, sample_rate, format="WAV", subtype="PCM_16")
                return wav_path.name

        sf.write(str(path), pcm16, sample_rate, format="WAV", subtype="PCM_16")
        return path.name

    def run_separate(job_id: str, src: Path, stem: str, out_fmt: str) -> None:
        try:
            update_job(job_id, status="processing", progress=0.03, message="加载模型")
            sep = get_separator()
            update_job(job_id, progress=0.10, message="解码音频")

            with active_job_lock:
                active_job["id"] = job_id
            try:
                _, separated = sep.separate_audio_file(str(src))
            finally:
                with active_job_lock:
                    active_job["id"] = None

            update_job(job_id, progress=0.90, message="写入文件")
            sr = sep.samplerate
            vocals = separated.get("vocals")
            if vocals is None:
                raise RuntimeError("模型未输出 vocals 轨")

            accompaniment = None
            for name, tensor in separated.items():
                if name != "vocals":
                    accompaniment = tensor if accompaniment is None else accompaniment + tensor

            ext = "mp3" if out_fmt == "mp3" else "wav"
            accomp_file = write_audio(accompaniment, effective_out / f"{stem}_伴奏.{ext}", sr, out_fmt)
            vocals_file = write_audio(vocals, effective_out / f"{stem}_人声.{ext}", sr, out_fmt)

            update_job(
                job_id,
                status="done",
                progress=1.0,
                message="完成",
                outputs={"accompaniment": accomp_file, "vocals": vocals_file},
            )
        except Exception as exc:
            update_job(job_id, status="error", progress=0.0, message=f"分离失败: {exc}")
        finally:
            try:
                src.unlink(missing_ok=True)
            except OSError:
                pass

    @app.after_request
    def add_cors(resp):
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        return resp

    @app.route("/")
    def index():
        return send_from_directory(str(ASSETS_DIR), "index.html")

    @app.route("/api/health", methods=["GET"])
    def health():
        return jsonify({
            "status": "ok",
            "model": MODEL_NAME,
            "device": device,
            "model_loaded": sep_holder["sep"] is not None,
        })

    @app.route("/api/separate", methods=["POST", "OPTIONS"])
    def separate():
        if request.method == "OPTIONS":
            return ("", 204)
        f = request.files.get("file")
        if f is None or not f.filename:
            return jsonify({"error": "缺少上传文件，字段名应为 file"}), 400
        out_fmt = (request.form.get("format") or "wav").strip().lower()
        if out_fmt not in ("wav", "mp3"):
            out_fmt = "wav"

        job_id = uuid.uuid4().hex
        stem = sanitize_stem(f.filename)
        src = UPLOAD_DIR / f"{job_id}_{Path(f.filename).name}"
        f.save(str(src))

        with jobs_lock:
            jobs[job_id] = {
                "status": "queued",
                "progress": 0.0,
                "message": "已排队",
                "outputs": {},
                "created_at": time.time(),
            }

        threading.Thread(target=run_separate, args=(job_id, src, stem, out_fmt), daemon=True).start()
        return jsonify({"job_id": job_id})

    @app.route("/api/status/<job_id>", methods=["GET"])
    def status(job_id: str):
        with jobs_lock:
            job = jobs.get(job_id)
        if job is None:
            return jsonify({"error": "任务不存在"}), 404
        return jsonify({
            "status": job["status"],
            "progress": job["progress"],
            "message": job.get("message", ""),
            "outputs": job.get("outputs", {}),
        })

    @app.route("/api/download/<job_id>", methods=["GET"])
    def download(job_id: str):
        with jobs_lock:
            job = jobs.get(job_id)
        if job is None or job.get("status") != "done":
            return jsonify({"error": "任务未完成或不存在"}), 404
        stem = request.args.get("stem", "accompaniment")
        filename = job.get("outputs", {}).get(stem)
        if not filename:
            return jsonify({"error": f"无 {stem} 输出"}), 404
        path = effective_out / filename
        if not path.exists():
            return jsonify({"error": "文件不存在"}), 404
        return send_file(str(path), as_attachment=True, download_name=filename)

    return app, effective_out, device


def main() -> int:
    parser = argparse.ArgumentParser(description="启动离线人声分离黑胶工作台")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="起始监听端口，默认 8765")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    parser.add_argument("--device", choices=["auto", "cpu", "cuda", "mps"], default="auto", help="推理设备")
    parser.add_argument("--output-dir", default="", help="指定分离输出目录")
    args = parser.parse_args()

    ensure_runtime_or_reexec()

    out_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else None
    app, effective_out, device = create_app(device_req=args.device, out_dir=out_dir)
    port = _pick_port(args.port)
    url = f"http://{HOST}:{port}"

    print(f"[vocal-separator] 黑胶工作台已启动：{url}")
    print(f"[vocal-separator] 模型：{MODEL_NAME} | 设备：{device}（首次分离自动下载约 80MB）")
    print(f"[vocal-separator] 输出目录：{effective_out}")

    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    app.run(host=HOST, port=port, threaded=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
