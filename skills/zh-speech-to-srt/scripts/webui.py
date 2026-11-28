# -*- coding: utf-8 -*-
"""
================================================================================
 webui.py  ——  字幕工厂 · 本地控制面板（深色界面 / 浏览器操作 / 零额外依赖）
================================================================================

【它是什么】
    给 srt_whisper.py 套一个本地面板：左边选文件、调参数、点开始；
    右边拖拽区、实时进度、识别日志、字幕预览。
    整个界面跑在 127.0.0.1 上（只有本机能访问），识别仍在本地 CPU 上完成，
    音频不出本机、不上传任何服务器。

【怎么启动】
    · 双击桌面「中文语音转字幕」快捷方式（推荐）
    · 或双击本目录 3_启动字幕面板.bat
    · 或命令行：venv\\Scripts\\python.exe webui.py
    启动后会自动打开浏览器 http://127.0.0.1:18765

【和命令行的关系】
    复用 srt_whisper.py 的全部识别/断句/写 SRT 逻辑（含词级时间戳、剪映兼容），
    只是把 print 换成推送到网页。命令行用法完全不受影响。

【接口一览（前端调用）】
    GET  /                 面板页面
    GET  /api/ping         健康检查（用于避免重复启动）
    GET  /api/state        模型/忙闲状态
    POST /api/pick         弹出系统文件选择框 {kind:"files"|"dir"}
    POST /api/pick_outdir  弹出文件夹选择框，选字幕输出目录
    POST /api/pick_ref     弹出选择框选「原版文稿」{kind:"file"|"dir"}
    POST /api/add_paths    粘贴的路径 {paths:[...]}
    POST /api/upload?name= 拖拽上传（原始字节流）
    POST /api/start        开始识别 {files:[...], model, max_chars, ...}
    GET  /api/stream?job=  服务端推送（SSE）：日志 / 进度 / 结果
    POST /api/cancel       停止当前任务
    POST /api/open         在资源管理器里打开目录 {path}
    GET  /api/history      最近 N 条已完成记录（jobs.json 里的 history）
    GET  /api/srt?path=    按需读取某个 SRT 并解析成字幕列表（历史回看用）

【任务落盘】
    任务的文件列表、参数、每个文件的识别结果都写进项目根目录的 jobs.json，
    刷新页面、甚至进程被杀再启动，GET /api/state 的 restore 字段都能把上次的
    文件列表与结果带回来。jobs.json 只存 SRT 路径，不存字幕正文（避免膨胀）。
================================================================================
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlparse

# 让脚本无论从哪里启动都能 import 到同目录的 srt_whisper
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import srt_whisper as core  # noqa: E402

# 豆包纠错（可选依赖，纯标准库 + urllib，跟核心转写解耦）。
# 导入失败（比如打包时漏了）也绝不拖垮面板：置 None，纠错功能静默降级为"跳过"。
try:
    import doubao_fix as fixer  # noqa: E402
except Exception:  # pragma: no cover - 打包环境兜底
    fixer = None

_ASSETS_PANEL = BASE_DIR.parent / "assets" / "panel.html"
PANEL_FILE = _ASSETS_PANEL if _ASSETS_PANEL.is_file() else (BASE_DIR / "panel.html")
DATA_DIR = Path(os.environ.get("ZH_SRT_DATA_DIR") or (Path.home() / ".zh-speech-to-srt")).expanduser()
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR = DATA_DIR / "uploads"
LOG_FILE = DATA_DIR / "panel.log"
JOBS_FILE = DATA_DIR / "jobs.json"      # 任务与历史记录（原子写入，见 atomic_write_json）
HISTORY_LIMIT = 50                      # 历史里最多保留多少条（一个文件算一条）
DEFAULT_PORT = 18765
HOST = "127.0.0.1"
APP_ID = "whisper-zh-srt-panel"

# 命令行默认参数作为面板默认值（保持两边行为一致）
BASE_OPTS = core.build_parser().parse_args([])


# ------------------------------------------------------------------ 日志到文件 --
_log_lock = threading.Lock()


def file_log(text: str) -> None:
    """面板是用 pythonw 无窗口启动的，出问题只能靠这个日志排查。"""
    try:
        with _log_lock:
            with LOG_FILE.open("a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")
    except Exception:
        pass


# ---------------------------------------------- "客户端已断开" 的异常判定 --
# Windows 上浏览器/代理中途断开抛的是 ConnectionAbortedError（WinError 10053），
# 少数情况直接抛裸 OSError（winerror 才有信息，errno 可能没有）。这类错误对
# pythonw 下的面板没有任何可做的补救，若让它冒到 http.server，会往 panel.log
# 灌一整段 traceback —— 而 panel.log 是唯一的诊断通道，不能被这种噪声淹掉。
_CLIENT_GONE_WINERRORS = {
    10053,   # WSAECONNABORTED  本机软件导致的中止
    10054,   # WSAECONNRESET    对端强制重置
    10058,   # WSAESHUTDOWN     已经 shutdown 过的套接字
    10038,   # WSAENOTSOCK      句柄已不是套接字（连接已被关闭）
    109,     # ERROR_BROKEN_PIPE（管道写入端已关闭）
    232,     # ERROR_NO_DATA
}


def _is_client_gone(exc: BaseException) -> bool:
    """这个写失败是不是"对端走了"？是的话吞掉，别记 traceback。"""
    if isinstance(exc, (BrokenPipeError, ConnectionAbortedError, ConnectionResetError)):
        return True
    return isinstance(exc, OSError) and getattr(exc, "winerror", None) in _CLIENT_GONE_WINERRORS


# ------------------------------------------------------- 无控制台下的假 stdout --
class _FileWriter:
    """
    pythonw 启动时没有控制台，sys.stdout / sys.stderr 为 None。

    这里给一个"像文件"的假句柄：任何 print / log 都不会把进程崩掉。
    必须实现完整的文件协议（isatty / writable / fileno / reconfigure），
    否则调用方一旦做能力探测（如 `sys.stdout.isatty()`）就会 AttributeError
    —— 这正是 P-11 崩溃的根因，改动时不要删这几个方法。
    """

    encoding = "utf-8"
    errors = "replace"

    def write(self, text):
        if text and text.strip():
            file_log(str(text).rstrip())

    def flush(self):
        pass

    def isatty(self):
        return False

    def writable(self):
        return True

    def readable(self):
        return False

    def seekable(self):
        return False

    def fileno(self):
        raise OSError("no console")

    def reconfigure(self, **kwargs):        # srt_whisper.main() 会调用
        return None


def install_null_console() -> bool:
    """把 None 的 stdout/stderr 换成 _FileWriter，返回是否替换过。"""
    replaced = False
    if sys.stdout is None:
        sys.stdout = _FileWriter()
        replaced = True
    if sys.stderr is None:
        sys.stderr = _FileWriter()
        replaced = True
    return replaced


# ------------------------------------------------------------------ 任务模型 --
class Job:
    """一次识别任务：状态、事件队列、取消标志。"""

    def __init__(self, files: list[Path], opts) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.files = files
        self.opts = opts
        self.events: queue.Queue = queue.Queue()
        self.cancel = threading.Event()
        self.finished = False

    def emit(self, **payload) -> None:
        self.events.put(payload)


JOB_LOCK = threading.Lock()
CURRENT_JOB: "Job | None" = None
MODEL_CACHE: dict[str, object] = {}
MODEL_LOCK = threading.Lock()


def get_model(model_name: str):
    """模型只加载一次，之后复用（加载一次约 2~4 秒）。"""
    with MODEL_LOCK:
        if model_name in MODEL_CACHE:
            return MODEL_CACHE[model_name]
        # core.load_model 只用到 device / compute_type / threads 三个字段
        model = core.load_model(model_name, SimpleNamespace(device="cpu", compute_type="int8",
                                                            threads=BASE_OPTS.threads))
        MODEL_CACHE[model_name] = model
        return model


def _auto_param(value, cast, default):
    """断句参数可能来自面板的「自动」：空串 / auto / 自动 都表示交给核心自己推导。

    核心（srt_whisper）的默认值已经是 auto，所以这里原样透传即可；
    显式传数字时仍按老行为当"手动指定"，一键回退到固定参数的用法不丢。
    """
    if value is None:
        return default
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("", core.AUTO, "自动"):
            return core.AUTO
    try:
        return cast(value)
    except (TypeError, ValueError):
        return default


def make_opts(payload: dict):
    """把前端传来的参数合并到命令行默认值上。"""
    opts = argparse.Namespace(**vars(BASE_OPTS))
    opts.model = str(payload.get("model") or BASE_OPTS.model)
    opts.max_chars = _auto_param(payload.get("max_chars"), int, BASE_OPTS.max_chars)
    opts.max_line_chars = _auto_param(payload.get("max_line_chars"), int, BASE_OPTS.max_line_chars)
    opts.gap = _auto_param(payload.get("gap"), float, BASE_OPTS.gap)
    opts.max_duration = _auto_param(payload.get("max_duration"), float, BASE_OPTS.max_duration)
    opts.min_chars = _auto_param(payload.get("min_chars"), int, BASE_OPTS.min_chars)
    opts.min_duration = _auto_param(payload.get("min_duration"), float, BASE_OPTS.min_duration)
    opts.vad = bool(payload.get("vad", True))
    opts.txt = bool(payload.get("txt", False))
    opts.overwrite = bool(payload.get("overwrite", True))
    opts.lang = str(payload.get("lang") or BASE_OPTS.lang)
    opts.polish = bool(payload.get("polish", True))   # 生成后自动纠错开关
    # 「原版文稿」二次校对：use_ref 是开关，ref_path 可以是文件、也可以是文件夹
    # （文件夹时在识别完成后按文件名/扩展名自己找）。留空 + 有输出目录时，
    # 收尾阶段会在输出目录里自动找 .txt/.md/.docx。
    opts.use_ref = bool(payload.get("use_ref", True))
    opts.ref_path = str(payload.get("ref_path") or "").strip()
    out_dir = str(payload.get("out_dir") or "").strip()
    opts.out_dir = out_dir if out_dir else None       # 空则回退到「源文件同目录」
    return opts


# ------------------------------------------------- 任务落盘（jobs.json 读写） --
STORE_VERSION = 1
STORE_LOCK = threading.RLock()          # 可重入：save_locked 里还会调 load_store
_STORE_CACHE: "dict | None" = None
STORE_READONLY = False                  # 认领失败（另一实例持有）时只读不写
_READONLY_LOGGED = False


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _is_file(p) -> bool:
    """判存在；路径畸形（空字节等）也只是 False，绝不抛给上层。"""
    try:
        return bool(p) and Path(str(p)).is_file()
    except (OSError, ValueError):
        return False


def atomic_write_json(path: Path, obj) -> None:
    """
    先写同目录的 .tmp，再 os.replace 覆盖。

    同一分区内 replace 是原子操作：要么是旧的完整内容，要么是新的完整内容，
    不会出现"写了半截的 jobs.json"——这是刷新/断电后还能读回来的前提。

    临时文件名带上 pid 与线程号：两个面板进程、或进程内多线程裸调（不持
    STORE_LOCK 的调用方）时，同名 .tmp 会互相抢占，Windows 上表现为成片的
    PermissionError。带上 pid/tid 后各自写各自的，互不影响。

    最后的 replace 仍可能被"目标文件正被别人/杀软打开"卡一下（WinError 5），
    所以短重试几次；真正持久的权限问题还是会抛出去，由 save_store_locked 记日志。
    """
    tmp = path.parent / f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    text = json.dumps(obj, ensure_ascii=False, indent=2)
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())       # 落盘再替换，避免只写进系统缓存
        last: "PermissionError | None" = None
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                return
            except PermissionError as exc:
                last = exc
                time.sleep(0.02 * (attempt + 1))
        raise last
    except BaseException:
        try:                            # 写失败别在项目目录里留垃圾
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _pid_alive(pid: int) -> bool:
    """pid 对应的进程还活着吗？（查不到句柄且不是"拒绝访问"按已退出处理）"""
    if pid <= 0 or pid == os.getpid():
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return ctypes.get_last_error() == 5      # 5=拒绝访问：进程在，只是不属于我们
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def _proc_cmdline(pid: int) -> str:
    """取进程命令行（只用来确认"是不是另一个 webui.py"）；取不到返回空串。

    powershell 在前、wmic 在后：Win11 已经默认移除 wmic，而且有些安全软件会
    直接拦 wmic 的进程创建。两条都取不到就返回空串，由调用方按"身份不明"处理。
    """
    if os.name != "nt":
        try:
            return Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", "replace")
        except OSError:
            return ""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    cmds = (
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         f"(Get-CimInstance Win32_Process -Filter \"ProcessId={int(pid)}\").CommandLine"],
        ["wmic", "process", "where", f"processid={int(pid)}", "get", "commandline", "/value"],
    )
    for cmd in cmds:
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=10, creationflags=flags)
        except (OSError, subprocess.SubprocessError):
            continue
        raw = out.stdout or b""
        text = ""
        for enc in ("utf-8", "mbcs"):       # powershell 默认按本地代码页输出
            try:
                text = raw.decode(enc).strip()
                break
            except (UnicodeDecodeError, LookupError):
                continue
        else:
            text = raw.decode("utf-8", "replace").strip()
        if text and "No Instance" not in text:     # wmic 没这个 pid 时的固定文案
            return text
    return ""


def claim_store_ownership() -> None:
    """
    认领 jobs.json 的写入权（启动时调一次）。

    18765 被别的程序占着时 pick_port() 会换端口起第二个面板，两个进程各持有
    一份内存缓存、整包覆盖同一个文件 → 后写者把前写者的记录冲掉。
    这里在 jobs.json 里记 owner_pid + owner_started_at：启动时若持有者仍存活
    且命令行确实是 webui.py，本进程就只读不写（前端行为不变，只是不再落盘）。
    """
    global STORE_READONLY
    owner = 0
    try:
        data = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            owner = int(data.get("owner_pid") or 0)
    except (OSError, ValueError, TypeError):
        owner = 0

    if owner and owner != os.getpid() and _pid_alive(owner):
        cmd = _proc_cmdline(owner)
        if "webui.py" in cmd.lower():
            STORE_READONLY = True
            file_log(f"jobs.json 已被另一实例持有（pid {owner}），本实例只读不写：{cmd[:200]}")
            return
        if cmd:
            file_log(f"jobs.json 里的 owner_pid={owner} 还活着但不像 webui.py"
                     f"（pid 被回收？），接管写入权：{cmd[:200]}")
        else:
            # 查不到命令行（权限/工具不可用）：宁可只读，也不能两个实例互相覆盖
            STORE_READONLY = True
            file_log(f"jobs.json 的持有者 pid {owner} 仍存活但查不到命令行，保守按只读处理")
            return

    STORE_READONLY = False
    with STORE_LOCK:
        store = load_store()
        store["owner_pid"] = os.getpid()
        store["owner_started_at"] = _now()
        save_store_locked()
    file_log(f"jobs.json 写入权：{owner or '无'} → 本进程 pid {os.getpid()}")


def release_store_ownership() -> None:
    """正常退出时把 owner_pid 清零，免得下次启动把回收后的 pid 当成活着的持有者。"""
    if STORE_READONLY:
        return
    with STORE_LOCK:
        store = load_store()
        if int(store.get("owner_pid") or 0) != os.getpid():
            return
        store["owner_pid"] = 0
        store["owner_started_at"] = ""
        save_store_locked()


def load_store() -> dict:
    """
    读 jobs.json（带进程内缓存）。

    文件不存在是正常情况；文件损坏也按空记录处理——记录坏了不能把面板拖崩。
    """
    global _STORE_CACHE
    with STORE_LOCK:
        if _STORE_CACHE is None:
            data = None
            try:
                data = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
            except FileNotFoundError:
                pass
            except Exception as exc:
                file_log(f"jobs.json 解析失败，按空记录处理：{exc!r}")
            if not isinstance(data, dict):
                data = {}
            if not isinstance(data.get("last"), dict):
                data["last"] = {}
            if not isinstance(data.get("history"), list):
                data["history"] = []
            data["version"] = STORE_VERSION
            _STORE_CACHE = data
        return _STORE_CACHE


def save_store_locked() -> None:
    """调用前必须已经持有 STORE_LOCK；写盘失败只记日志，不能打断识别。"""
    global _READONLY_LOGGED
    if STORE_READONLY:
        if not _READONLY_LOGGED:        # 只记一次，别刷屏
            _READONLY_LOGGED = True
            file_log("store 只读模式：拒绝写入 jobs.json（另一实例持有写入权）")
        return
    try:
        atomic_write_json(JOBS_FILE, load_store())
    except Exception as exc:
        file_log(f"jobs.json 写入失败：{exc!r}")


def snapshot_store() -> dict:
    """给 HTTP 接口用的只读快照（深拷贝，避免边写边读读到半截结构）。"""
    with STORE_LOCK:
        return json.loads(json.dumps(load_store(), ensure_ascii=False))


def opts_brief(opts) -> dict:
    """只留人看得懂、能复现的参数，别把 argparse 里的大对象塞进 JSON。"""
    keys = ("model", "max_chars", "max_line_chars", "gap", "vad", "txt",
            "overwrite", "lang", "polish", "use_ref", "ref_path")
    return {k: getattr(opts, k, None) for k in keys}


# 落盘只留这几个"能复现"的数值；source 是一大段中文推导依据，只在
# /api/stream 的实时事件里给前端看，不进 jobs.json（每条历史会多几百字节）
_AUTO_RECORD_KEYS = ("gap", "max_chars", "max_line_chars", "max_duration",
                     "chars_per_sec", "clause_median")


def auto_brief(res) -> dict:
    """
    core.Result.auto → 落盘/接口用的精简版。

    原结构是 {applied, auto[], manual[], params{... source{...}}}；跳过或失败的
    结果里 Result.auto 可能是空字典，这里统一返回 {} 让前端不必判空。
    """
    info = getattr(res, "auto", None)
    if not isinstance(info, dict) or not info:
        return {}
    params = info.get("params") or {}
    if not isinstance(params, dict) or not params:
        return {}
    item = {k: params[k] for k in _AUTO_RECORD_KEYS if params.get(k) is not None}
    item["brief"] = str(params.get("brief") or "")
    item["applied"] = bool(info.get("applied"))
    return item


def result_record(res) -> dict:
    """core.Result → 落盘用的一条记录（不存 cues，字幕正文以 SRT 文件为准）。"""
    srt = getattr(res, "srt", None)
    return {
        "name": res.media.name,
        "path": str(res.media),
        "srt": str(srt) if srt else "",
        "count": int(getattr(res, "count", 0) or 0),
        "duration": round(float(getattr(res, "duration", 0.0) or 0.0), 2),
        "elapsed": round(float(getattr(res, "elapsed", 0.0) or 0.0), 1),
        "skipped": bool(getattr(res, "skipped", False)),
        "auto": auto_brief(res),        # 本次自动推导出的断句参数（空字典 = 没推导/跳过）
        "ended_at": _now(),
    }


def decorate_record(rec: dict) -> dict:
    """
    出接口前补上"现在还在不在"。

    SRT 被删/被移动、原音频不在了，都是历史里的常态，只做标记（srt_exists /
    audio_exists），不让前端因为一条失效记录整页报错。
    """
    item = dict(rec or {})
    item["srt_exists"] = _is_file(item.get("srt"))
    item["audio_exists"] = _is_file(item.get("path"))
    # 老记录（自动断句上线之前写的）没有 auto 字段，统一补成空字典，
    # 前端一行 `if (!a) return ""` 就够，不用到处判 undefined
    if not isinstance(item.get("auto"), dict):
        item["auto"] = {}
    return item


def store_begin_job(job: "Job") -> None:
    """任务一开跑就落盘：文件列表 + 参数先写下来，崩溃后至少知道在跑什么。"""
    with STORE_LOCK:
        store = load_store()
        store["last"] = {
            "job": job.id,
            "status": "running",
            "started_at": _now(),
            "ended_at": "",
            "files": [str(p) for p in job.files],
            "opts": opts_brief(job.opts),
            "results": [],
        }
        save_store_locked()


def store_add_result(job: "Job", record: dict) -> None:
    """每识别完一个文件立刻落盘——进程被杀最多丢"当前这一个"。"""
    with STORE_LOCK:
        store = load_store()
        last = store.get("last") or {}
        if last.get("job") != job.id:   # 记录已被别的任务顶掉，不覆盖
            return
        last.setdefault("results", []).append(record)
        save_store_locked()


def store_finish_job(job: "Job", status: str) -> None:
    """收尾：标记状态与结束时间，并把本次结果推到 history 最前面（截断到上限）。"""
    with STORE_LOCK:
        store = load_store()
        last = store.get("last") or {}
        if last.get("job") != job.id:
            return
        last["status"] = status
        last["ended_at"] = _now()
        rows = []
        for rec in last.get("results") or []:
            item = dict(rec)
            item["job"] = job.id
            item["job_status"] = status
            rows.append(item)
        if rows:
            store["history"] = (rows + list(store.get("history") or []))[:HISTORY_LIMIT]
        save_store_locked()


# ------------------------------------------------------------ SRT 解析与读取 --
_CUE_TIME_RE = re.compile(
    r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})"
)


def _ts_to_sec(h, m, s, ms) -> float:
    """00:01:02,500 → 62.5；毫秒位不足三位时左补零（SRT 标准是三位）。"""
    return int(h) * 3600 + int(m) * 60 + int(s) + int(str(ms).ljust(3, "0")) / 1000.0


def parse_srt_text(text: str, limit: int = 5000) -> list[dict]:
    """把 SRT 正文解析成 [{s, e, t}]，字段名和 SSE 的 file_done.cues 保持一致。"""
    cues: list[dict] = []
    clean = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    for block in re.split(r"\n\s*\n", clean):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        tm = None
        for i, ln in enumerate(lines):
            tm = _CUE_TIME_RE.search(ln)
            if tm:
                lines = lines[i + 1:]            # 时间行之后才是正文
                break
        if not tm:
            continue                             # 没有时间行的块直接丢弃（可能是文件头/尾）
        cues.append({
            "s": round(_ts_to_sec(*tm.group(1, 2, 3, 4)), 3),
            "e": round(_ts_to_sec(*tm.group(5, 6, 7, 8)), 3),
            "t": " ".join(ln.strip() for ln in lines).strip(),
        })
        if len(cues) >= limit:                   # 病态文件兜底，别把整个响应撑爆
            break
    return cues


def _norm_path(p) -> str:
    """统一成可比较的形式（Windows 大小写不敏感，用 normcase）。"""
    try:
        return os.path.normcase(str(Path(str(p)).expanduser().resolve()))
    except (OSError, ValueError):
        return os.path.normcase(str(p or ""))


def _within_project(p) -> bool:
    """归一化后是否落在项目目录 / uploads 目录内。"""
    key = _norm_path(p)
    for root in (BASE_DIR, UPLOAD_DIR):
        root_key = _norm_path(root)
        try:
            if os.path.commonpath([key, root_key]) == root_key:
                return True
        except ValueError:                       # 跨盘符时 commonpath 会抛，继续看下一条
            continue
    return False


def _hardlink_names(path: str) -> list[str]:
    """
    枚举同一文件（inode）的所有硬链接名（Windows FindFirstFileNameW）。

    symlink/junction 会被 resolve() 展开，但硬链接不会——同一个 inode 有多个
    目录项，每个都是"真的"路径。要判断它是否把项目外文件带了进来，得把全部
    名字找齐。非 Windows 或枚举失败时退回 [path]，宁可少拒也不误杀普通文件。
    """
    if os.name != "nt":
        return [path]
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:                            # noqa: BLE001
        return [path]
    kernel32 = ctypes.windll.kernel32
    kernel32.FindFirstFileNameW.restype = ctypes.c_void_p
    kernel32.FindFirstFileNameW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR,
    ]
    kernel32.FindNextFileNameW.restype = wintypes.BOOL
    kernel32.FindNextFileNameW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR,
    ]
    kernel32.FindClose.restype = wintypes.BOOL
    kernel32.FindClose.argtypes = [ctypes.c_void_p]
    invalid = ctypes.c_void_p(-1).value
    length = wintypes.DWORD(32768)
    buf = ctypes.create_unicode_buffer(32768)
    handle = kernel32.FindFirstFileNameW(path, 0, ctypes.byref(length), buf)
    if not handle or handle == invalid:
        return [path]
    names = [buf.value]
    try:
        while True:
            length.value = 32768
            buf = ctypes.create_unicode_buffer(32768)
            if not kernel32.FindNextFileNameW(handle, ctypes.byref(length), buf):
                break
            names.append(buf.value)
    finally:
        kernel32.FindClose(handle)
    return names or [path]


def _hardlink_leaks_outside(target: Path) -> bool:
    """
    target 的路径已确认落在项目内。硬链接不改变 resolve() 的结果，所以还得按
    inode 找齐它的全部硬链接名：只要有一个名解析后落在项目外，读这个路径就等
    于读了项目外文件，判定越界。
    """
    try:
        st = target.stat()
    except OSError:
        return False                              # 不存在：存在性交给调用方后面判
    if getattr(st, "st_nlink", 1) <= 1:
        return False                              # 普通文件，只有一个目录项
    for name in _hardlink_names(str(target)):
        if not _within_project(name):
            return True
    return False


def known_srt_paths() -> set[str]:
    """jobs.json 里记录过的所有 SRT（归一化后），用于"是我们自己产出的"判定。"""
    with STORE_LOCK:
        store = load_store()
    out: set[str] = set()
    for rec in (store.get("last") or {}).get("results") or []:
        out.add(_norm_path(rec.get("srt") or ""))
    for rec in store.get("history") or []:
        out.add(_norm_path(rec.get("srt") or ""))
    out.discard("")
    return out


def resolve_srt_read(raw: str, require_exists: bool = True) -> "Path | None":
    """
    校验 /api/srt 要读的路径，通过才返回 Path。

    白名单只有两种：
      · 项目目录 / uploads 目录内的 .srt（本工具自己的产物）；
      · jobs.json 里记录过的那个 SRT 绝对路径（用户视频在别处，字幕就生成在视频旁）。
    这既支持历史回看，又不会把接口变成任意文件读取。

    require_exists=False 时只做白名单判定、不碰磁盘：调用方要"先判权限、再判
    存在"，否则"不存在→200 / 存在但越界→403"的差异就成了路径存在性探针。
    """
    if not raw or "\x00" in raw:
        return None
    try:
        target = Path(raw).expanduser().resolve()
    except (OSError, ValueError):
        return None
    if target.suffix.lower() != ".srt" or (require_exists and not target.is_file()):
        return None
    key = os.path.normcase(str(target))
    for root in (BASE_DIR, UPLOAD_DIR):
        root_key = _norm_path(root)
        try:
            if os.path.commonpath([key, root_key]) == root_key:
                # 路径落在项目内还不够：硬链接（同 inode）可能指向项目外，
                # resolve 对硬链接不展开，这里按 inode 查全部硬链接名兜底。
                if _hardlink_leaks_outside(target):
                    return None
                return target
        except ValueError:                       # 跨盘符时 commonpath 会抛，继续看下一条
            continue
    return target if key in known_srt_paths() else None


# 交给核心自动推导的六个断句字段（与 core.resolve_auto 处理的是同一批）
_AUTO_KEYS = ("gap", "max_chars", "max_line_chars", "max_duration", "min_chars", "min_duration")


def _log_opts_auto(job: "Job") -> None:
    """
    任务开跑时记一条「哪些断句参数是自动、哪些被手填覆盖」。

    pythonw 下没有控制台，页面日志跟着 SSE 走（刷新即丢），排查"为什么这次断句
    是这个密度"时先看 panel.log 的这一行；真正的推导数值由核心的 [自适应] 日志给。
    """
    auto, manual = [], []
    for key in _AUTO_KEYS:
        value = getattr(job.opts, key, None)
        if isinstance(value, str) and value.strip().lower() == core.AUTO:
            auto.append(key)
        else:
            manual.append(f"{key}={value}")
    file_log(f"job {job.id} 断句参数：自动 [{'/'.join(auto) or '无'}]；手动 [{', '.join(manual) or '无'}]")


def run_job(job: Job) -> None:
    """后台线程：按文件顺序识别，把日志/进度/结果推进事件队列。"""
    core.LOG_HOOK = lambda m: job.emit(type="log", text=str(m))
    core.PROGRESS_HOOK = lambda pct, f: job.emit(type="progress", pct=int(pct), file=f.name)
    core.CANCEL_EVENT = job.cancel
    results = []
    status = "done"
    try:
        store_begin_job(job)            # 先把文件列表/参数落盘，页面刷新也不丢
        _log_opts_auto(job)
        job.emit(type="phase", text="加载模型")
        model = get_model(job.opts.model)
        job.emit(type="model_ready", text=job.opts.model)

        for idx, f in enumerate(job.files):
            if job.cancel.is_set():
                job.emit(type="log", text="[取消] 任务已停止")
                break
            job.emit(type="file_start", index=idx, name=f.name, total=len(job.files))
            res = core.transcribe_one(model, f, job.opts)
            results.append(res)
            store_add_result(job, result_record(res))   # 一个文件一落盘
            job.emit(
                type="file_done",
                index=idx,
                name=f.name,
                srt=str(res.srt) if res.srt else "",
                folder=str((res.srt or f).parent),
                count=res.count,
                duration=round(res.duration, 2),
                elapsed=round(res.elapsed, 1),
                skipped=bool(res.skipped),
                auto=getattr(res, "auto", None) or {},   # 完整推导说明：卡片上的悬浮 title 用它
                cues=[{"s": round(c.start, 3), "e": round(c.end, 3), "t": c.text} for c in res.cues[:500]],
            )
            # 生成完收尾：同音字纠错 →（有原稿时）按原稿校对 → 去标点 → 只留一份 srt。
            # 失败只降级，ASR 那份 srt 保持可用，不拖垮整个转写任务。
            if res.srt and not job.cancel.is_set():
                _finalize_srt(Path(res.srt), Path(f), job, idx)
        job.emit(
            type="done",
            files=len(results),
            total_cues=sum(r.count for r in results),
            cancelled=job.cancel.is_set(),
        )
    except Exception as exc:            # 任何异常都回传给页面，避免静默失败
        status = "error"
        file_log(f"job error: {exc!r}")
        job.emit(type="error", text=f"{exc}")
    finally:
        core.LOG_HOOK = None
        core.PROGRESS_HOOK = None
        core.CANCEL_EVENT = None
        job.finished = True
        # 收尾落盘：把状态和本次结果推进历史（取消也算一次记录，带 skipped/空字幕）
        store_finish_job(job, "cancelled" if job.cancel.is_set() else status)
        job.emit(type="end")
        global CURRENT_JOB
        with JOB_LOCK:
            if CURRENT_JOB is job:
                CURRENT_JOB = None


def _resolve_reference(opts, media_path: Path, srt_path: Path, sample: str = ""):
    """找这次要用的「原版文稿」。返回 (路径 | None, 说明文字)。

    优先级：用户指定的文件 > 用户指定的文件夹 > 输出目录 > srt 所在目录。
    后两档是自动找，并且用字幕正文做内容比对——文件夹里躺着几份稿子时，只有
    真跟这段音频对得上的那份才会被选中，都不像就跳过（照错稿子改比不改更糟）。
    """
    stem = Path(media_path).stem
    raw = str(getattr(opts, "ref_path", "") or "").strip()
    if raw:
        p = Path(raw)
        if p.is_file():
            return p, ""
        if p.is_dir():
            found = fixer.find_reference(p, prefer_stem=stem, sample=sample)
            if found:
                return found, ""
            return None, f"{p.name} 里没有和这段音频对得上的 .txt / .md / .docx"
        return None, f"原稿路径不存在：{raw}"
    for folder in (getattr(opts, "out_dir", None), Path(srt_path).parent):
        if not folder:
            continue
        found = fixer.find_reference(folder, prefer_stem=stem, sample=sample)
        if found:
            return found, ""
    return None, "没找到和这段音频对得上的原版文稿（.txt / .md / .docx），这次只做同音字纠错"


def _finalize_srt(srt_path: Path, media_path: Path, job: Job, index: int = -1) -> None:
    """识别后的收尾：同音字纠错 →（有原稿时）按原稿校对 → 去标点 → 只留一份 srt。

    写盘方式是**原地覆盖**（先写 .tmp 再 os.replace）：用户只要一份最终字幕，
    不再另存「xxx.纠错.srt」。所以这里任何一步失败都只降级——ASR 那份 srt 仍
    在原位可用，不会出现"两份都没有"。
    """
    if fixer is None:
        job.emit(type="log", text="[纠错] 纠错组件未就绪，跳过")
        return

    opts = job.opts
    do_polish = bool(getattr(opts, "polish", True))
    want_ref = bool(getattr(opts, "use_ref", True))

    try:
        cues = fixer.read_srt(srt_path)
    except Exception as exc:
        job.emit(type="polish_error", name=srt_path.name, text=f"读字幕失败：{exc}")
        return
    if not cues:
        job.emit(type="polish_skip", name=srt_path.name, reason="这份 srt 里没有字幕条目")
        return
    sample = "\n".join(c.text for c in cues)

    ref_path, ref_note = None, ""
    if want_ref:
        try:
            ref_path, ref_note = _resolve_reference(opts, media_path, srt_path, sample)
        except Exception as exc:
            ref_note = f"查原稿出错：{exc}"
    if not do_polish and not ref_path:
        if ref_note:
            job.emit(type="ref_skip", name=srt_path.name, reason=ref_note)
        return

    try:
        key = fixer.load_key()
    except Exception:
        key = None
    if not key:
        job.emit(type="polish_skip", name=srt_path.name,
                 reason="未配置豆包 API Key，已跳过纠错（原字幕可直接用）")
        return

    def _stop():
        return job.cancel.is_set()

    applied = lines = stripped = 0
    cost = 0.0
    elapsed = 0.0
    try:
        model = fixer.load_model()

        if do_polish:
            job.emit(type="polish_start", name=srt_path.name)
            res = fixer.polish_cues(
                cues, key, model=model, should_stop=_stop,
                on_event=lambda e: job.emit(type="log",
                                            text=f"[纠错] 第 {e['batch']}/{e['batches']} 批完成")
                if e.get("stage") == "batch" else None,
            )
            applied += int(res.get("applied") or 0)
            cost += float(res.get("cost") or 0.0)
            elapsed += float(res.get("elapsed") or 0.0)
            stripped += fixer.strip_punctuation(cues)
        else:
            job.emit(type="polish_skip", name=srt_path.name, reason="未勾选自动纠错")
            stripped += fixer.strip_punctuation(cues)

        if ref_path:
            try:
                ref_text = fixer.read_reference(ref_path)
            except Exception as exc:
                job.emit(type="ref_skip", name=srt_path.name, reason=f"{exc}")
                ref_text = ""
            if ref_text:
                ov = fixer.content_overlap(sample, ref_text)
                if ov < 0.15:
                    # 用户手点的稿子仍然照用（他要的就是"一切以原稿为准"），
                    # 但把这个数字摊开写进日志，对不上时一眼能看出来。
                    job.emit(type="log",
                             text=f"[原稿] 注意：{Path(ref_path).name} 与字幕重合度仅 {ov:.0%}，"
                                  f"可能不是同一个视频的稿子")
                job.emit(type="log", text=f"[原稿] 用 {Path(ref_path).name} 校对（重合度 {ov:.0%}）")
                batches = max(1, -(-len(cues) // fixer.REF_BATCH_CUES))
                job.emit(type="ref_start", name=srt_path.name,
                         cues=len(cues), chunks=batches)
                r2 = fixer.proofread_cues(
                    cues, ref_text, key, model=model, should_stop=_stop,
                    on_event=lambda e: job.emit(type="log",
                                                text=f"[原稿] 第 {e['batch']}/{e['batches']} 段完成")
                    if e.get("stage") == "batch" else None,
                )
                applied += int(r2.get("applied") or 0)
                lines += int(r2.get("lines_applied") or 0)
                cost += float(r2.get("cost") or 0.0)
                elapsed += float(r2.get("elapsed") or 0.0)
                fixer.strip_punctuation(cues)      # 原稿里带引号/句号，清一遍
                job.emit(type="ref_done", name=srt_path.name,
                         applied=int(r2.get("applied") or 0),
                         lines=int(r2.get("lines_applied") or 0),
                         cost=fixer.fmt_money(r2.get("cost") or 0.0),
                         elapsed=round(float(r2.get("elapsed") or 0.0), 1))
        elif ref_note:
            job.emit(type="ref_skip", name=srt_path.name, reason=ref_note)

        if _stop():
            job.emit(type="polish_skip", name=srt_path.name, reason="已取消，保留识别原稿")
            return

        # 原地覆盖：先写同目录 .tmp 再原子替换，避免写到一半断电留下半份 srt
        tmp = srt_path.with_name(srt_path.name + ".tmp")
        fixer.write_srt(cues, tmp)
        os.replace(tmp, srt_path)

        job.emit(type="polish_done", name=srt_path.name, out=str(srt_path),
                 applied=applied, lines=lines, stripped=stripped,
                 cost=fixer.fmt_money(cost), elapsed=round(elapsed, 1))
        # 预览面板上还是识别原文，覆盖后把最终文本推回前端刷新一次
        job.emit(type="file_refresh", index=index, name=srt_path.name,
                 srt=str(srt_path), count=len(cues),
                 cues=[{"s": round(c.start, 3), "e": round(c.end, 3), "t": c.text}
                       for c in cues[:500]])
    except Exception as exc:
        job.emit(type="polish_error", name=srt_path.name, text=f"{exc}")


# ------------------------------------------------------------- 系统文件对话框 --
def _bring_dialog_to_front(root) -> None:
    """把 tkinter 弹窗强制拉到最前并抢焦点。

    pythonw 无控制台启动时，对话框经常落在浏览器后面，用户看不到就以为没反应。
    这里在 root 上叠几层保险：置顶、去图标、lift、focus_force，再加一个延迟后
    再 lift 一次（等对话框真正创建出来），尽量保证它盖在最上面。
    """
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    try:
        root.overrideredirect(False)
    except Exception:
        pass
    try:
        root.lift()
        root.focus_force()
    except Exception:
        pass
    try:
        root.update_idletasks()
        root.update()
    except Exception:
        pass
    try:
        root.after(120, lambda: (root.lift(), root.focus_force()))
    except Exception:
        pass


def pick_with_dialog(kind: str) -> dict:
    """调用 Windows 原生选择框（tkinter 自带，无需装任何东西）。"""
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    _bring_dialog_to_front(root)
    try:
        if kind == "dir":
            folder = filedialog.askdirectory(title="选择包含音频/视频的文件夹", parent=root)
            if not folder:
                return {"files": []}
            files = [str(p) for p in sorted(Path(folder).iterdir())
                     if p.is_file() and p.suffix.lower() in core.MEDIA_EXTS]
            return {"files": files}
        picked = filedialog.askopenfilenames(
            title="选择音频或视频（可多选）",
            filetypes=[("音视频文件", "*.mp3 *.mp4 *.wav *.m4a *.mkv *.mov *.avi *.flac *.aac *.webm"),
                       ("所有文件", "*.*")],
            parent=root,
        )
        return {"files": [str(p) for p in picked]}
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def pick_reference_dialog(kind: str) -> dict:
    """选「原版文稿」：kind=file 选单个文稿；kind=dir 选文件夹并顺手把里面的稿子找出来。

    选文件夹这一路是给用户的真实用法留的：原稿和视频丢在一起，选文件夹就够了，
    不用每次记得点了哪个 txt。找不到只是 ref 为空，前端会提示"不会按原稿校对"。
    """
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    _bring_dialog_to_front(root)
    try:
        if kind == "dir":
            folder = filedialog.askdirectory(title="选择放原版文稿的文件夹", parent=root)
            if not folder:
                return {"ok": True, "dir": "", "ref": ""}
            found = None
            if fixer is not None:
                try:
                    found = fixer.find_reference(Path(folder))
                except Exception:
                    found = None
            return {"ok": True, "dir": str(folder), "ref": str(found) if found else ""}
        picked = filedialog.askopenfilenames(
            title="选择原版文稿（txt / md / docx）",
            filetypes=[("原版文稿", "*.txt *.md *.markdown *.docx"),
                       ("所有文件", "*.*")],
            parent=root,
        )
        return {"ok": True, "file": str(picked[0]) if picked else ""}
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def pick_output_dir() -> dict:
    """弹出系统文件夹选择框，选一个字幕输出目录。"""
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    _bring_dialog_to_front(root)
    try:
        folder = filedialog.askdirectory(title="选择字幕输出文件夹", parent=root)
        if not folder:
            return {"dir": ""}
        return {"dir": str(folder)}
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def safe_upload_path(name: str) -> Path:
    """把上传的文件名清理成安全文件名，重名自动加序号。"""
    name = unquote(name or "").replace("\\", "/").split("/")[-1].strip()
    if not name:
        name = f"upload_{int(time.time())}.bin"
    bad = '<>:"/\\|?*\0'
    name = "".join("_" if ch in bad else ch for ch in name)[:120]
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target = UPLOAD_DIR / name
    stem, suffix = target.stem, target.suffix
    i = 1
    while target.exists():
        target = UPLOAD_DIR / f"{stem}({i}){suffix}"
        i += 1
    return target


# ------------------------------------------------------------------- HTTP 服务 --
class PanelHTTPServer(ThreadingHTTPServer):
    """
    客户端在读请求阶段就断开时（浏览器被关、代理掐断），socketserver 默认会
    把整段 traceback 打到 stderr —— pythonw 下 stderr 就是 panel.log。
    这类断开不是故障，静默即可；真正的代码错误照旧交给父类打出来。
    """

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if exc is not None and _is_client_gone(exc):
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    server_version = "SRTPanel/1.0"

    # 关掉逐请求的控制台日志，避免刷屏
    def log_message(self, fmt, *args):  # noqa: D401
        pass

    # ---- 统一响应 ----
    def _send(self, body: bytes, ctype: str = "application/json; charset=utf-8", code: int = 200):
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except OSError as exc:
            # 对端断开（含 Windows 的 WinError 10053 ConnectionAbortedError）：
            # 到这里已经没东西可发，回什么都没有意义，静默收场。
            # 只有"不像断开"的写错误才留一行日志，绝不往 panel.log 灌 traceback。
            if not _is_client_gone(exc):
                file_log(f"send error: {exc!r}")

    def _json(self, obj, code: int = 200):
        self._send(json.dumps(obj, ensure_ascii=False).encode("utf-8"), code=code)

    def _body(self) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        return self.rfile.read(length) if length else b""

    def _json_body(self) -> dict:
        raw = self._body()
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    # ---- GET ----
    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html", "/panel.html"):
            try:
                body = PANEL_FILE.read_bytes()
            except FileNotFoundError:
                body = "<h1>panel.html 缺失</h1>".encode("utf-8")
            self._send(body, "text/html; charset=utf-8")
            return
        if path == "/api/ping":
            self._json({"ok": True, "app": APP_ID})
            return
        if path == "/api/state":
            with JOB_LOCK:
                busy = CURRENT_JOB is not None
                job_id = CURRENT_JOB.id if CURRENT_JOB else ""
            store = snapshot_store()
            last = store.get("last") or {}
            # restore：刷新页面 / 进程重启后把上次的文件列表与结果带回来
            restore = {}
            if last.get("files"):
                restore = {
                    "job": last.get("job", ""),
                    "status": last.get("status", ""),
                    "started_at": last.get("started_at", ""),
                    "ended_at": last.get("ended_at", ""),
                    "opts": last.get("opts") or {},
                    "files": last.get("files") or [],
                    "results": [decorate_record(r) for r in (last.get("results") or [])],
                }
            self._json({
                "ok": True,
                "busy": busy,
                "job": job_id,
                "models": sorted(MODEL_CACHE.keys()),
                "device": "CPU",
                "threads": BASE_OPTS.threads,
                "version": core.__name__ and "1.0",
                "restore": restore,
                "history_count": len(store.get("history") or []),
                "history_limit": HISTORY_LIMIT,
                # 同目录起了第二个面板时，后起的那个只读不写（避免互相覆盖 jobs.json）
                "store_readonly": STORE_READONLY,
            })
            return
        if path == "/api/history":
            store = snapshot_store()
            items = [decorate_record(r) for r in (store.get("history") or [])]
            self._json({"ok": True, "items": items, "limit": HISTORY_LIMIT})
            return
        if path == "/api/key_state":
            # 豆包纠错的 Key 状态：有没有配、模型、脱敏后的形态。前端据此显示提示。
            if fixer is None:
                self._json({"ok": True, "available": False, "reason": "纠错组件未就绪"})
                return
            try:
                info = fixer.key_info()
            except Exception as exc:
                self._json({"ok": True, "available": False, "reason": f"{exc}"})
                return
            self._json({"ok": True, "available": bool(info.get("key")),
                        "masked": info.get("masked", ""),
                        "source": info.get("source", ""),
                        "model": fixer.load_model()})
            return
        if path == "/api/srt":
            self._serve_srt()
            return
        if path == "/api/stream":
            self._stream()
            return
        self._json({"ok": False, "error": "not found"}, 404)

    def _serve_srt(self):
        """按需把某个 SRT 解析成字幕列表——历史回看只靠它，jobs.json 不存正文。"""
        query = parse_qs(urlparse(self.path).query)
        raw = (query.get("path") or [""])[0].strip()
        if not raw:
            self._json({"ok": False, "error": "缺少 path 参数"}, 400)
            return
        # 顺序要紧：先过白名单，再判存在。反过来的话"不存在→200 missing /
        # 存在但越界→403"的差异就等于允许探测任意路径是否存在。
        target = resolve_srt_read(raw, require_exists=False)
        if target is None:
            self._json({"ok": False, "error": "只允许读取本工具生成的 .srt 文件"}, 403)
            return
        if not _is_file(target):
            # 能走到这里的只可能是白名单内的路径（本项目产物 / jobs.json 记录过的）：
            # 历史项失效是常态，不是服务端错误，回 200 + missing 让前端标"已不在"
            self._json({"ok": False, "missing": True, "path": raw,
                        "error": "字幕文件不存在（可能被移动或删除）"})
            return
        try:
            text = target.read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            file_log(f"srt read error: {exc!r}")
            self._json({"ok": False, "missing": True, "error": f"字幕读取失败：{exc}"})
            return
        cues = parse_srt_text(text)
        self._json({"ok": True, "path": str(target), "count": len(cues), "cues": cues})

    # ---- POST ----
    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/pick":
            data = self._json_body()
            try:
                self._json(pick_with_dialog(str(data.get("kind") or "files")))
            except Exception as exc:
                file_log(f"pick error: {exc!r}")
                self._json({"ok": False, "error": f"文件对话框打不开：{exc}"})
            return

        if path == "/api/pick_outdir":
            try:
                self._json(pick_output_dir())
            except Exception as exc:
                file_log(f"pick_outdir error: {exc!r}")
                self._json({"ok": False, "error": f"文件夹对话框打不开：{exc}"})
            return

        if path == "/api/pick_ref":
            data = self._json_body()
            try:
                self._json(pick_reference_dialog(str(data.get("kind") or "file")))
            except Exception as exc:
                file_log(f"pick_ref error: {exc!r}")
                self._json({"ok": False, "error": f"选择框打不开：{exc}"})
            return

        if path == "/api/add_paths":
            data = self._json_body()
            raw = data.get("paths") or []
            if isinstance(raw, str):
                raw = [ln for ln in raw.replace("\n", ";").split(";")]
            files = core.collect_inputs([str(x) for x in raw])
            self._json({"ok": True, "files": [str(p) for p in files]})
            return

        if path == "/api/upload":
            query = parse_qs(parsed.query)
            name = (query.get("name") or ["upload"])[0]
            target = safe_upload_path(name)
            raw = self._body()
            if not raw:
                self._json({"ok": False, "error": "空文件"}, 400)
                return
            target.write_bytes(raw)
            self._json({"ok": True, "path": str(target), "name": target.name})
            return

        if path == "/api/start":
            data = self._json_body()
            raw_files = data.get("files") or []
            files = core.collect_inputs([str(x) for x in raw_files])
            if not files:
                self._json({"ok": False, "error": "没有可识别的音视频文件"})
                return
            global CURRENT_JOB
            with JOB_LOCK:
                if CURRENT_JOB is not None:
                    self._json({"ok": False, "error": "已有任务在跑，先等它结束或点停止"})
                    return
                job = Job(files, make_opts(data))
                CURRENT_JOB = job
            threading.Thread(target=run_job, args=(job,), daemon=True).start()
            self._json({"ok": True, "job": job.id, "count": len(files)})
            return

        if path == "/api/cancel":
            with JOB_LOCK:
                job = CURRENT_JOB
            if job:
                job.cancel.set()
            self._json({"ok": True})
            return

        if path == "/api/set_key":
            data = self._json_body()
            key = str(data.get("key") or "").strip()
            if fixer is None:
                self._json({"ok": False, "error": "纠错组件未就绪"})
                return
            if not key:
                self._json({"ok": False, "error": "Key 不能为空"})
                return
            try:
                cfg = fixer.set_key(key, None)   # model 留空，用已有/默认
                info = fixer.key_info()
                self._json({"ok": True, "masked": info.get("masked", ""),
                            "model": fixer.load_model()})
            except Exception as exc:
                self._json({"ok": False, "error": f"{exc}"})
            return

        if path == "/api/clear_cache":
            if fixer is None:
                self._json({"ok": False, "error": "纠错组件未就绪"})
                return
            try:
                r = fixer.clear_cache()
                self._json({"ok": True, "files": r.get("files", 0),
                            "bytes": r.get("bytes", 0)})
            except Exception as exc:
                self._json({"ok": False, "error": f"{exc}"})
            return

        if path == "/api/open":
            data = self._json_body()
            target = Path(str(data.get("path") or "")).expanduser()
            if target.is_file():
                target = target.parent
            if target.exists():
                try:
                    if sys.platform == "win32":
                        os.startfile(str(target))       # 资源管理器打开
                    elif sys.platform == "darwin":
                        subprocess.Popen(["open", str(target)])
                    else:
                        subprocess.Popen(["xdg-open", str(target)])
                    self._json({"ok": True})
                    return
                except Exception as exc:
                    self._json({"ok": False, "error": str(exc)})
                    return
            self._json({"ok": False, "error": "路径不存在"})
            return

        self._json({"ok": False, "error": "not found"}, 404)

    # ---- SSE 推送 ----
    def _stream(self):
        query = parse_qs(urlparse(self.path).query)
        job_id = (query.get("job") or [""])[0]
        with JOB_LOCK:
            job = CURRENT_JOB
        if job is None or job.id != job_id:
            self._json({"ok": False, "error": "任务不存在"}, 404)
            return

        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
        except OSError as exc:
            # 连 SSE 头都没发出去就已经断了：直接收工，SSE 线程不能因此挂掉
            if not _is_client_gone(exc):
                file_log(f"sse header error: {exc!r}")
            return

        def send(payload: dict) -> bool:
            try:
                self.wfile.write(b"data: " + json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n\n")
                self.wfile.flush()
                return True
            except OSError as exc:
                if not _is_client_gone(exc):
                    file_log(f"sse send error: {exc!r}")
                return False

        send({"type": "hello", "job": job.id})
        while True:
            try:
                ev = job.events.get(timeout=15)
            except queue.Empty:
                if job.finished:
                    send({"type": "end"})
                    break
                if not send({"type": "ping"}):
                    break
                continue
            if not send(ev):
                break
            if ev.get("type") == "end":
                break


def port_in_use_by_us(port: int) -> bool:
    """端口上已经跑着本面板？是的话直接开浏览器，不再重复启动。"""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/api/ping", timeout=1.2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return bool(data.get("ok")) and data.get("app") == APP_ID
    except Exception:
        return False


def pick_port(start: int) -> int:
    import socket
    for port in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((HOST, port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"{start}~{start + 19} 端口都被占用，无法启动面板")


def boost_process() -> str:
    """把面板进程从"后台进程"待遇里拉出来：提优先级 + 关电源节流。

    实测背景：同一份代码、同一段 12:29 素材，命令行跑 323s，而由资源管理器快捷方式
    拉起的隐藏 pythonw 面板跑了 810~1001s —— 同样的总 CPU 时间（约 4300 核·秒），
    只是并行度只有一半（5.4 核 vs 13 核）。任务管理器把这种隐藏进程当后台应用，
    Windows 会倾向于降它的调度权重。这里显式声明"我要算力"，比让用户等 3 倍强。

    全部失败都不影响功能，只影响速度，所以每步都单独 try。
    """
    notes = []
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        # 句柄/参数类型必须显式声明：GetCurrentProcess 返回伪句柄 -1，
        # 不声明 restype 会被截成 int32，后面 SetPriorityClass 直接 OverflowError。
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.SetPriorityClass.restype = wintypes.BOOL
        k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                              ctypes.c_void_p, wintypes.DWORD]
        k32.SetProcessInformation.restype = wintypes.BOOL
        h = k32.GetCurrentProcess()
        # 1) 高优先级（不设 REALTIME，那会饿死其它程序）
        if k32.SetPriorityClass(h, 0x00008000):      # HIGH_PRIORITY_CLASS
            notes.append("priority=high")
        # 2) 主动退出电源节流（EcoQoS / 效率模式）
        class State(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG),
                        ("ControlMask", wintypes.ULONG),
                        ("StateMask", wintypes.ULONG)]

        st = State(Version=1,
                   ControlMask=0x1,          # PROCESS_POWER_THROTTLING_EXECUTION_SPEED
                   StateMask=0x0)            # 0 = 不启用该限制
        if k32.SetProcessInformation(h, 4,       # ProcessPowerThrottling
                                     ctypes.byref(st), ctypes.sizeof(st)):
            notes.append("ecoos=off")
    except Exception as exc:                     # 非 Windows 或权限不足都只是没加速
        notes.append(f"boost skipped: {exc!r}")
    return ", ".join(notes) or "none"


def main() -> int:
    # pythonw 启动时 sys.stdout/stderr 为 None，先换成写日志文件的假句柄，
    # 避免任何 print 把进程崩掉（P-07 / P-11）。
    if install_null_console():
        file_log("no console (pythonw), stdout/stderr redirected to panel.log")
    file_log(f"process boost: {boost_process()}")

    parser = argparse.ArgumentParser(description="字幕工厂 · 本地控制面板")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="监听端口，默认 18765")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()

    if port_in_use_by_us(args.port):
        if not args.no_browser:
            webbrowser.open(f"http://{HOST}:{args.port}/")
        file_log("already running, open browser only")
        return 0

    # 收掉上个进程被强杀（atexit 没跑）留在临时目录里的 whisper_pcm_*.f32。
    # 放在"已经有一个实例在跑就直接退出"之后：别去动正在工作的实例的临时文件。
    try:
        cleaned = core.cleanup_stale_pcm_temps(verbose=False)
        if cleaned:
            file_log(f"cleanup stale pcm temps: {cleaned}")
    except Exception as exc:
        file_log(f"cleanup stale pcm temps failed: {exc!r}")

    port = pick_port(args.port)
    url = f"http://{HOST}:{port}/"
    try:
        httpd = PanelHTTPServer((HOST, port), Handler)
    except OSError as exc:
        file_log(f"bind failed: {exc!r}")
        return 2

    # 端口抢到了再认领 jobs.json：认领失败（另一个实例持有）就只读不写
    claim_store_ownership()

    file_log(f"panel start {url}")
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        release_store_ownership()
        file_log("panel stop")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
