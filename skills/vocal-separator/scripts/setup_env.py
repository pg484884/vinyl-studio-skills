#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""人声分离工作台 · 一键环境检测与隔离虚拟环境安装器（纯标准库）。"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

REQUIRED_MODULES = ["torch", "torchaudio", "demucs", "flask", "soundfile", "numpy"]
DEFAULT_VENV_DIR = Path(
    os.environ.get("VOCAL_SEP_VENV") or (Path.home() / ".vocal-separator" / "venv")
).expanduser()

PYPI_MIRRORS = [
    "https://pypi.tuna.tsinghua.edu.cn/simple",
    "https://mirrors.aliyun.com/pypi/simple",
    "https://pypi.org/simple",
]


def venv_python_path(venv_dir: Path) -> Path:
    if sys.platform == "win32":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def probe_python(py_exe: Path) -> dict:
    if not py_exe.is_file():
        return {"exists": False, "missing": list(REQUIRED_MODULES), "device": "none"}
    code = (
        "import importlib.util, json\n"
        f"mods = {REQUIRED_MODULES!r}\n"
        "missing = [m for m in mods if importlib.util.find_spec(m) is None]\n"
        "dev = 'cpu'\n"
        "if 'torch' not in missing:\n"
        "    import torch\n"
        "    if torch.cuda.is_available(): dev = 'cuda'\n"
        "    elif getattr(torch.backends, 'mps', None) and torch.backends.mps.is_available(): dev = 'mps'\n"
        "ffmpeg_ok = importlib.util.find_spec('imageio_ffmpeg') is not None\n"
        "print(json.dumps({'missing': missing, 'device': dev, 'imageio_ffmpeg': ffmpeg_ok}))\n"
    )
    proc = subprocess.run([str(py_exe), "-c", code], capture_output=True, text=True)
    if proc.returncode != 0:
        return {"exists": True, "missing": list(REQUIRED_MODULES), "device": "none", "error": proc.stderr.strip()}
    try:
        data = json.loads(proc.stdout.strip())
        data["exists"] = True
        return data
    except Exception:
        return {"exists": True, "missing": list(REQUIRED_MODULES), "device": "none"}


def check_status(venv_dir: Path) -> dict:
    sys_py = Path(sys.executable)
    vpy = venv_python_path(venv_dir)
    venv_info = probe_python(vpy)
    cur_info = probe_python(sys_py)

    active_py = ""
    ready = False
    missing = venv_info["missing"]
    device = venv_info.get("device", "none")

    if venv_info["exists"] and not venv_info["missing"]:
        ready = True
        active_py = str(vpy)
    elif not cur_info["missing"]:
        ready = True
        active_py = str(sys_py)
        missing = []
        device = cur_info.get("device", "cpu")

    return {
        "ok": True,
        "ready": ready,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "venv_dir": str(venv_dir),
        "venv_python": str(vpy),
        "active_python": active_py,
        "missing_packages": missing,
        "torch_device": device,
        "ffmpeg_available": bool(shutil.which("ffmpeg") or venv_info.get("imageio_ffmpeg") or cur_info.get("imageio_ffmpeg")),
    }


def pip_install(py_exe: Path, packages: list[str], extra_args: list[str] | None = None) -> bool:
    for idx, mirror in enumerate(PYPI_MIRRORS):
        cmd = [str(py_exe), "-m", "pip", "install", "--upgrade", "-i", mirror]
        if extra_args:
            cmd.extend(extra_args)
        cmd.extend(packages)
        print(f"[setup] 执行（源 {idx + 1}/{len(PYPI_MIRRORS)}）：{' '.join(cmd)}")
        proc = subprocess.run(cmd)
        if proc.returncode == 0:
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="检测或一键安装人声分离工作台隔离环境")
    parser.add_argument("--check", action="store_true", help="仅检测环境并输出 JSON")
    parser.add_argument("--venv-dir", default=str(DEFAULT_VENV_DIR), help="指定虚拟环境路径")
    parser.add_argument("--cuda", action="store_true", help="安装支持 CUDA GPU 的 PyTorch 版本（默认安装轻量 CPU 版）")
    parser.add_argument("--download-model", action="store_true", help="安装完成后预拉取 Demucs htdemucs 模型权重（约 80MB）")
    args = parser.parse_args()

    venv_dir = Path(args.venv_dir).expanduser().resolve()
    if args.check:
        print(json.dumps(check_status(venv_dir), ensure_ascii=False, indent=2))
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
        print(f"[错误] 虚拟环境创建失败，未找到：{vpy}", file=sys.stderr)
        return 1

    subprocess.run([str(vpy), "-m", "pip", "install", "--upgrade", "pip", "-i", PYPI_MIRRORS[0]], check=False)

    # 1) 安装 torch + torchaudio
    if args.cuda:
        ok_torch = pip_install(vpy, ["torch", "torchaudio"])
    else:
        print("[setup] 安装 PyTorch CPU 版（避免拉取数 GB CUDA 包）...")
        proc = subprocess.run([
            str(vpy), "-m", "pip", "install", "torch", "torchaudio",
            "--index-url", "https://download.pytorch.org/whl/cpu",
        ])
        ok_torch = proc.returncode == 0
        if not ok_torch:
            ok_torch = pip_install(vpy, ["torch", "torchaudio"])
    if not ok_torch:
        print("[错误] PyTorch 安装失败，请检查网络连接。", file=sys.stderr)
        return 2

    # 2) 安装 demucs 与辅助包
    if not pip_install(vpy, ["demucs>=4.0.0", "flask>=3.0.0", "soundfile>=0.12.1", "numpy>=1.24.0", "imageio-ffmpeg>=0.4.9"]):
        print("[错误] Demucs 及相关依赖安装失败。", file=sys.stderr)
        return 2

    if args.download_model:
        print("[setup] 正在预拉取 htdemucs 模型权重（约 80MB）...")
        dl_proc = subprocess.run([
            str(vpy), "-c",
            "from demucs.api import Separator; Separator(model='htdemucs', device='cpu'); print('MODEL_READY')",
        ])
        if dl_proc.returncode != 0:
            print("[警告] 模型预拉取未成功，首次分离时仍会自动重试下载。", file=sys.stderr)

    status = check_status(venv_dir)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0 if status["ready"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
