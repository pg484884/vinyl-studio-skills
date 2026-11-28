#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中文语音转字幕 · 一键环境检测、隔离虚拟环境安装与模型预拉取脚本（纯标准库）。"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import venv
from pathlib import Path

REQUIRED_MODULES = ["faster_whisper", "jieba"]
DEFAULT_VENV_DIR = Path(
    os.environ.get("ZH_SRT_VENV") or (Path.home() / ".zh-speech-to-srt" / "venv")
).expanduser()
DEFAULT_MODEL_DIR = Path(
    os.environ.get("WHISPER_MODEL_DIR") or (Path.home() / ".zh-speech-to-srt" / "models")
).expanduser()

PYPI_MIRRORS = [
    "https://pypi.tuna.tsinghua.edu.cn/simple",
    "https://mirrors.aliyun.com/pypi/simple",
    "https://pypi.org/simple",
]


def venv_python_path(venv_dir: Path) -> Path:
    return (venv_dir / "Scripts" / "python.exe") if sys.platform == "win32" else (venv_dir / "bin" / "python")


def probe_python(py_exe: Path) -> dict:
    if not py_exe.is_file():
        return {"exists": False, "missing": list(REQUIRED_MODULES)}
    code = (
        "import importlib.util, json\n"
        f"mods = {REQUIRED_MODULES!r}\n"
        "missing = [m for m in mods if importlib.util.find_spec(m) is None]\n"
        "print(json.dumps({'missing': missing}))\n"
    )
    proc = subprocess.run([str(py_exe), "-c", code], capture_output=True, text=True)
    if proc.returncode != 0:
        return {"exists": True, "missing": list(REQUIRED_MODULES), "error": proc.stderr.strip()}
    try:
        data = json.loads(proc.stdout.strip())
        data["exists"] = True
        return data
    except Exception:
        return {"exists": True, "missing": list(REQUIRED_MODULES)}


def list_local_models(model_dir: Path) -> list[str]:
    found: list[str] = []
    if not model_dir.is_dir():
        return found
    for root, _dirs, files in os.walk(model_dir):
        if "model.bin" in files:
            found.append(str(Path(root)))
    return found


def check_hf_mirror() -> bool:
    import urllib.request
    try:
        req = urllib.request.Request("https://hf-mirror.com", method="HEAD")
        with urllib.request.urlopen(req, timeout=3):
            return True
    except Exception:
        return False


def check_status(venv_dir: Path, model_dir: Path) -> dict:
    vpy = venv_python_path(venv_dir)
    sys_py = Path(sys.executable)
    venv_info = probe_python(vpy)
    cur_info = probe_python(sys_py)

    ready = False
    active_py = ""
    missing = venv_info["missing"]
    if venv_info["exists"] and not venv_info["missing"]:
        ready = True
        active_py = str(vpy)
    elif not cur_info["missing"]:
        ready = True
        active_py = str(sys_py)
        missing = []

    return {
        "ok": True,
        "ready": ready,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "venv_dir": str(venv_dir),
        "venv_python": str(vpy),
        "active_python": active_py,
        "missing_packages": missing,
        "model_dir": str(model_dir),
        "local_models": list_local_models(model_dir),
        "hf_mirror": check_hf_mirror(),
    }


def pip_install(py_exe: Path, packages: list[str]) -> bool:
    for idx, mirror in enumerate(PYPI_MIRRORS):
        cmd = [str(py_exe), "-m", "pip", "install", "--upgrade", "-i", mirror, *packages]
        print(f"[setup] 执行（源 {idx + 1}/{len(PYPI_MIRRORS)}）：{' '.join(cmd)}")
        proc = subprocess.run(cmd)
        if proc.returncode == 0:
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="检测或一键安装中文语音转字幕隔离环境")
    parser.add_argument("--check", action="store_true", help="仅检测环境与模型状态并输出 JSON")
    parser.add_argument("--venv-dir", default=str(DEFAULT_VENV_DIR), help="指定虚拟环境路径")
    parser.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR), help="指定模型权重缓存目录")
    parser.add_argument("--download-model", default="", help="可选：预下载指定模型（例如 large-v3-turbo / medium / small）")
    args = parser.parse_args()

    venv_dir = Path(args.venv_dir).expanduser().resolve()
    model_dir = Path(args.model_dir).expanduser().resolve()

    if args.check:
        print(json.dumps(check_status(venv_dir, model_dir), ensure_ascii=False, indent=2))
        return 0

    if sys.version_info < (3, 9):
        print(f"[错误] 需要 Python 3.9+，当前为 {sys.version.split()[0]}", file=sys.stderr)
        return 1

    vpy = venv_python_path(venv_dir)
    if not vpy.is_file():
        print(f"[setup] 创建隔离虚拟环境：{venv_dir}")
        venv_dir.parent.mkdir(parents=True, exist_ok=True)
        venv.EnvBuilder(with_pip=True).create(str(venv_dir))

    if not vpy.is_file():
        print(f"[错误] 虚拟环境创建失败：{vpy}", file=sys.stderr)
        return 1

    subprocess.run([str(vpy), "-m", "pip", "install", "--upgrade", "pip", "-i", PYPI_MIRRORS[0]], check=False)

    pkgs = ["faster-whisper>=1.1.0", "jieba>=0.42.1"]
    if sys.platform == "win32":
        pkgs.append("pywin32>=306")

    if not pip_install(vpy, pkgs):
        print("[错误] 依赖安装失败，请检查网络连接。", file=sys.stderr)
        return 2

    if args.download_model:
        model_dir.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["WHISPER_MODEL_DIR"] = str(model_dir)
        if check_hf_mirror():
            env["HF_ENDPOINT"] = "https://hf-mirror.com"
        print(f"[setup] 正在预拉取模型 {args.download_model} 到 {model_dir} ...")
        dl_code = (
            "from faster_whisper import WhisperModel; "
            f"WhisperModel({args.download_model!r}, device='cpu', compute_type='int8', download_root={str(model_dir)!r}); "
            "print('MODEL_READY')"
        )
        dl_proc = subprocess.run([str(vpy), "-c", dl_code], env=env)
        if dl_proc.returncode != 0:
            print("[警告] 模型预拉取失败，首次识别时仍会自动重试。", file=sys.stderr)

    status = check_status(venv_dir, model_dir)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0 if status["ready"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
