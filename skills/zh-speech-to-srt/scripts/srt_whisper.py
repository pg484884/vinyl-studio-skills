# -*- coding: utf-8 -*-
"""
================================================================================
 whisper_zh_srt.py  ——  本地音视频 → 中文 SRT 字幕（faster-whisper / CPU 版）
================================================================================

【这个程序能干什么】
    读取本地 mp3 / mp4（也支持 wav、m4a、mkv、flac、mov、avi 等），
    用 large-v3-turbo 模型在 **纯 CPU** 上识别中文语音，
    输出「剪映专业版」可直接导入、时间轴自动对齐的 .srt 字幕文件。

【为什么剪映能自动对齐】
    SRT 里每条字幕都带绝对时间戳（来自语音识别的逐词时间戳），
    剪映导入后按时间戳摆放字幕，所以天然与音频同步；
    本程序还做了三件事保证导入不乱：
      1. 严格顺序递进、绝不重叠的毫秒级时间；
      2. 每句按标点/时长/字数重新切分，避免一屏字幕过长；
      3. UTF-8 with BOM + CRLF 换行（Windows / 剪映最稳的编码组合）。

【环境准备（只需一次）】
    方式 A（推荐）：双击本目录下的  1_安装依赖.bat
    方式 B（手动）：在本目录执行
        venv\\Scripts\\python.exe -m pip install -r requirements.txt
    说明：ffmpeg 不需要单独安装，faster-whisper 通过 PyAV 自带解码器，
          mp4 里的音轨会被自动抽出来识别。

【使用方法】
    1) 拖拽运行（最省事）
         把 mp3/mp4 文件直接拖到  2_拖入文件生成字幕.bat  图标上，
         松开鼠标就开跑，字幕生成在同目录、同名 .srt。
    2) 命令行运行
         venv\\Scripts\\python.exe srt_whisper.py "<LOCAL_WORK_DIR>"
         venv\\Scripts\\python.exe srt_whisper.py a.mp3 b.mp4 c.mkv
         venv\\Scripts\\python.exe srt_whisper.py <LOCAL_WORK_DIR>   （批量：扫目录内所有音视频）
    3) 双击 srt_whisper.py 不带参数运行 → 会提示你粘贴/拖入路径。
    4) 常用可选参数（断句参数默认全是 auto：按这段音频自己推导，不用手动调）
         --model large-v3-turbo   模型（默认 turbo，中文够用且快；想更准可换 large-v3）
         --max-chars auto         单条字幕最多多少字（auto = 语速 × 目标在屏时长，夹在 12~24）
         --gap auto               静音超过多少秒断句（auto = 该音频停顿聚类出的句级停顿）
         --min-chars / --max-duration / --min-duration / --max-line-chars
                                  也都支持 auto；填数字则覆盖自动值（例如 --max-chars 18）
         --no-vad                 关闭静音检测（片头有 BGM 时可试试关闭/开启对比）
         --no-context             不继承上一段的上下文（快约 1.5 倍，但标点会明显变少）
         --txt                    额外输出一份同名 .txt 纯文本
         --overwrite              已存在 .srt 时覆盖（默认跳过）
         --hf-mirror / --no-hf-mirror  模型下载是否走国内镜像（默认走 hf-mirror.com）

    5) 想知道这一条字幕的参数是怎么来的
         设环境变量 WHISPER_DEBUG_ITEMS=路径.json 再跑，会把词级时间戳、停顿段、
         音频画像、推导结果连同逐项依据写进去，方便复核（不设则完全不落盘）。

【首次运行会下载模型】
    large-v3-turbo（int8 量化）约 1.6 GB，下载一次即可，
    权重保存在本目录 models\\ 下（不占用 C 盘），之后离线可用。
    20 核 CPU 实测：识别速度约为音频时长的 0.5~1.2 倍实时。

【常见问题】
    · 识别结果为空 → 音频几乎无人声，或 VAD 判定为噪声；试试 --no-vad。
    · 中英混读出现奇怪空格 → 程序已自动清理中文间空格，保留英文单词间空格。
    · 想改字幕断句风格 → 正常情况下不用动：断句阈值和单条字数都按音频自动推导。
     真有特殊要求再手动指定，例如 --max-chars 16（更碎）或 --gap 1.0（更整）。
   · 想让自动结果更贴合某一段 → 看日志里的 [画像]/[自适应] 两行，它写明了推导依据。
================================================================================
"""

from __future__ import annotations

import argparse
import atexit
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

# ------------------------------------------------------------------ 常量配置 --
BASE_DIR = Path(__file__).resolve().parent          # 程序所在目录（用于放模型）
DEFAULT_MODEL_DIR = Path(os.environ.get("WHISPER_MODEL_DIR") or (Path.home() / ".zh-speech-to-srt" / "models"))
DEFAULT_MODEL = "large-v3-turbo"                    # 中文首选：快 + 准 + 支持词级时间戳
MODEL_FALLBACKS = [                                 # 模型名兼容链（不同版本叫法不同）
    "large-v3-turbo",
    "turbo",
    "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
]
MEDIA_EXTS = {
    ".mp3", ".mp4", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus",
    ".mkv", ".mov", ".avi", ".flv", ".wmv", ".ts", ".webm", ".m4v", ".3gp",
}

# 中文常用字符区间，用于清理“中 文 之 间 的 空 格”
CJK = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"

# Whisper 在中文音频上常见的“幻听”尾巴（多见于片尾静音段），只在短句上丢弃
HALLUCINATION_PATTERNS = [
    r"请不吝点赞", r"订阅.{0,6}转发", r"打赏", r"字幕由.{0,10}(提供|制作)",
    r"字幕组", r"amara\.org", r"谢谢观看", r"感谢观看", r"谢谢大家收看",
    r"明镜与点点", r"下次再见$", r"关注我", r"点个赞",
]
HALLUCINATION_RE = re.compile("|".join(HALLUCINATION_PATTERNS), re.IGNORECASE)

SENTENCE_END = "。！？…!?；;"
CLAUSE_END = "，、,:：。！？…!?；;"


# ---------------------------------------------------------------- 小工具函数 --
# 可选回调：命令行运行时不设置；网页控制面板(webui.py)会接管日志与进度显示
LOG_HOOK = None       # callable(str) -> None
PROGRESS_HOOK = None  # callable(float 百分比, Path 文件) -> None
CANCEL_EVENT = None   # threading.Event，网页面板点“停止”时置位，用于中断识别


def log(msg: str) -> None:
    """统一输出（带刷新，避免进度条与日志串行错乱）。"""
    if LOG_HOOK is not None:
        try:
            LOG_HOOK(msg)
            return
        except Exception:
            pass
    try:
        print(msg, flush=True)          # pythonw 下 sys.stdout 是 None，这里要兜住
    except Exception:
        pass


def fmt_ts(seconds: float) -> str:
    """秒 → SRT 时间戳 HH:MM:SS,mmm（剪映只认这种格式）。"""
    if seconds < 0 or seconds != seconds:  # 负数 / NaN 兜底
        seconds = 0.0
    total_ms = int(round(seconds * 1000))
    h, rest = divmod(total_ms, 3_600_000)
    m, rest = divmod(rest, 60_000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


_FULL_WIDTH_CHARS = "，。！？；：、“”‘’（）《》"
_CHAR_WIDTH_FULL = 1.0
_CHAR_WIDTH_HALF = 0.55


def _char_width(ch: str) -> float:
    """单个字符的视觉宽度：中文/全角标点算 1，英文数字算 0.55。"""
    return _CHAR_WIDTH_FULL if ("\u4e00" <= ch <= "\u9fff" or ch in _FULL_WIDTH_CHARS) else _CHAR_WIDTH_HALF


def cjk_len(text: str) -> int:
    """按“视觉宽度”算长度：中文/全角算 1，英文数字算 0.55（用于断句判断）。"""
    n = 0.0
    for ch in text:
        n += _char_width(ch)
    return int(round(n))


def normalize_text(text: str) -> str:
    """清洗识别文本：去多余空格、中文间空格、半角标点转全角。"""
    if not text:
        return ""
    t = text.replace("\u200b", "").replace("\ufeff", "").replace("\xa0", " ")
    t = re.sub(r"\s+", " ", t).strip()
    # 中文字符之间的空格删掉（Whisper 逐词输出常带）
    t = re.sub(rf"(?<=[{CJK}])\s+(?=[{CJK}])", "", t)
    # 标点前的空格删掉
    t = re.sub(rf"\s+(?=[，。！？；：、）】》”’…])", "", t)
    # 左括号后、标点后的空格删掉
    t = re.sub(rf"(?<=[（【《“‘])\s+", "", t)
    # 英文标点 → 中文标点（仅当紧邻中文时，避免影响 3.14 / a.b 这类写法）
    t = re.sub(rf"(?<=[{CJK}]),(?=\s*[{CJK}])", "，", t)
    t = re.sub(rf"(?<=[{CJK}]),(?=\s*$)", "，", t)
    t = re.sub(rf"(?<=[{CJK}])\.(?=\s*$)", "。", t)
    t = re.sub(rf"(?<=[{CJK}])\?(?=\s*$)", "？", t)
    t = re.sub(rf"(?<=[{CJK}])!(?=\s*$)", "！", t)
    # 中英混排：中文字与英文字母之间补一个空格（符合中文排版习惯，"使用 faster-whisper"）
    t = re.sub(rf"(?<=[{CJK}])(?=[A-Za-z])", " ", t)
    t = re.sub(rf"(?<=[A-Za-z])(?=[{CJK}])", " ", t)
    return t.strip()


_JIEBA = None  # 惰性加载：装了 jieba 就用词边界折行，没装也能正常出字幕


def word_bounds(text: str) -> set[int]:
    """返回文本中可安全断行的位置（词边界）；没有 jieba 时返回空集合。"""
    global _JIEBA
    if _JIEBA is None:
        try:
            import logging

            import jieba

            jieba.setLogLevel(logging.CRITICAL)   # 关掉“Building prefix dict”等日志
            _JIEBA = jieba
        except Exception:
            _JIEBA = False
    if _JIEBA is False:
        return set()
    bounds: set[int] = set()
    pos = 0
    for tok in _JIEBA.cut(text):
        pos += len(tok)
        if 0 < pos < len(text):
            bounds.add(pos)
    return bounds


def wrap_text(text: str, max_line_chars: int) -> list[str]:
    """
    把一条字幕折成 1~2 行：优先标点 → 空格 → 词边界 → 硬断。

    硬约束（都来自真实素材上的翻车案例）：
      · 不切开英文单词 / 数字（"Wha|t's Going On"）；
      · 不切进成对符号内部（"《富士山|下》"）；
      · 第二行不以标点开头（"|，才改成了…"），标点必须跟着前一句（同 P-05）；
      · 第一行不以开引号结尾。
    回退时也只在“合法断点”里挑，绝不盲切字符中点。

    返回值恒为 1~2 行：每行都已 strip、不含空串，空输入返回 []。
    **永远不会返回第 3 行**——两行是硬约束，超宽只能让步（见下面 cut is None 分支）。
    """
    text = (text or "").strip()
    if not text:
        return []
    if cjk_len(text) <= max_line_chars:
        return [text]

    n = len(text)
    mid = n // 2
    spans = _pair_spans(text)                          # 成对符号区间只算一次（O(n)）
    legal = [c for c in range(1, n) if _legal_cut(text, c, spans)]
    if not legal:                                     # 极端情况（整句就是一个英文词）
        legal = list(range(1, n))

    # 前缀视觉宽度：让下面每次比较宽度都是 O(1)。
    # 直接在切片上调 cjk_len 是 O(n) 一次，2 万字长句会退化成 O(n²)（实测 20 多秒）。
    acc = [0.0] * (n + 1)
    for i, ch in enumerate(text):
        acc[i + 1] = acc[i] + _char_width(ch)

    def wlen(start: int, end: int) -> int:
        """text[start:end] 的视觉宽度（与 cjk_len 同一套换算）。"""
        return int(round(acc[end] - acc[start]))

    limit = max_line_chars * 1.05

    def fits(cut: int, slack: float = 0.0) -> bool:
        """这个断点折出来的两行都放得下吗（避免“大家好，”后面拖一整行）。

        标点档给 2 字余量：中文排版允许标点悬挂，宁可首行多一个字，
        也不要为了凑宽度把“浪漫”这类词劈开。
        """
        lim = limit + slack
        return wlen(0, cut) <= lim and wlen(cut, n) <= lim

    bounds = word_bounds(text)
    tiers = [
        [c for c in legal if text[c - 1] in CLAUSE_END],          # 断在标点后
        [c for c in legal if text[c - 1] == " " or text[c] == " "],  # 断在空格（英文词间）
        [c for c in legal if c in bounds],                        # 断在 jieba 词边界
        legal,                                                   # 只要合法
    ]
    cut = None
    for idx, cands in enumerate(tiers):
        slack = 2.0 if idx == 0 else 0.0
        ok = [c for c in cands if fits(c, slack)]
        if ok:
            # 第二行别以"的/了/地"这类单字虚词开头 —— "…灵溪自己 / 的富士山" 看起来像
            # 被截断。这只是**偏好**：同档里还有别的合法点就换一个，没有就照旧用。
            clean = [c for c in ok if text[c] not in LINE2_BAD_HEAD]
            cut = min(clean or ok, key=lambda c: abs(c - mid))
            break
    if cut is None:
        # 没有任何合法断点能让两行都放得下（例如整句 34 字且一个可断的标点都没有）。
        # 这里**不放宽 fits() 的正常阈值**，也不折第 3 行：
        # 两行是硬约束，超宽是这条约束下的必然让步，不是 bug。
        # 能在这种局面下做的只有一件事——让两行宽度尽量均衡（34 字 → 17/17，
        # 而不是硬取中点或用远离中点的合法点拼出 5/29 这种畸形组合）。
        cut = min(legal, key=lambda c: (abs(wlen(0, c) - wlen(c, n)), abs(c - mid)))

    first, second = text[:cut].strip(), text[cut:].strip()
    return [ln for ln in (first, second) if ln]


# 折行合法断点判定用的字符集
PAIR_OPEN = "《「『（(【[“‘"
PAIR_CLOSE = "》」』）)】]”’"
LINE_START_FORBIDDEN = "，。！？；：、）》」』）】”’,.!?;:%)]"
# 折行时"第二行开头"尽量避开的单字虚词（只作偏好，不作硬禁）。
LINE2_BAD_HEAD = "的地得了着过们吗呢吧啊呀嘛"


def _pair_spans(text: str) -> list[tuple[int, int]]:
    """返回文本里**确实配上了**的成对符号区间 [(开下标, 闭下标), ...]。

    落单的开符号（`《`、`（`、`「` 找不到闭合）**不产生任何区间**：ASR 漏一个
    右书名号很常见，如果让未闭合符号也去禁止断行，它后面所有位置都会被判非法。
    """
    closing = dict(zip(PAIR_OPEN, PAIR_CLOSE))
    stack: list[tuple[str, int]] = []                 # (期望的闭合符, 开符号下标)
    spans: list[tuple[int, int]] = []
    for i, ch in enumerate(text):
        if ch in closing:
            stack.append((closing[ch], i))
        elif stack and ch == stack[-1][0]:
            _, start = stack.pop()
            spans.append((start, i))
        # 其它字符（含找不到开符号的孤立闭符号）一律忽略，不影响已有层级
    return spans


def _inside_pair(text: str, cut: int, spans: list[tuple[int, int]] | None = None) -> bool:
    """断点 cut 是否落在某个**已配对闭合**的成对符号内部（即拆散了《…》）。

    只看配对关系：未闭合的开符号后面不产生约束，否则 `legal` 会坍缩成开头几个点。
    spans 可由调用方预先算好传入，避免整行折行时对每个断点重复扫全文（O(n²)）。
    """
    if spans is None:
        spans = _pair_spans(text)
    for start, end in spans:
        if start < cut <= end:
            return True
    return False


def _legal_cut(text: str, cut: int, spans: list[tuple[int, int]] | None = None) -> bool:
    """这个位置能不能断行。"""
    if not 0 < cut < len(text):
        return False
    left, right = text[cut - 1], text[cut]
    if left.isascii() and left.isalnum():             # 别把英文单词/数字劈成两半
        return False
    if right.isascii() and right.isalnum():
        return False
    if left in PAIR_OPEN:                             # 开符号后面不换行
        return False
    if right in LINE_START_FORBIDDEN:                 # 标点不能落在行首
        return False
    return not _inside_pair(text, cut, spans)


def collect_inputs(raw_items: Iterable[str]) -> list[Path]:
    """处理用户输入：支持文件、目录、以及拖拽带引号的路径。"""
    results: list[Path] = []
    for item in raw_items:
        item = item.strip().strip('"').strip("'").strip()
        if not item:
            continue
        p = Path(item).expanduser()
        if not p.is_absolute():
            p = (Path.cwd() / p)
        if p.is_dir():
            for child in sorted(p.iterdir()):
                if child.is_file() and child.suffix.lower() in MEDIA_EXTS:
                    results.append(child)
        elif p.is_file():
            results.append(p)
        else:
            log(f"[警告] 找不到路径：{item}")
    # 去重且保持顺序
    seen: set[str] = set()
    unique: list[Path] = []
    for p in results:
        key = str(p.resolve()).lower()
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


# ------------------------------------------------------------ 断句与时间轴 --
class Cue:
    """一条字幕：起止时间 + 文本。"""

    __slots__ = ("start", "end", "text")

    def __init__(self, start: float, end: float, text: str) -> None:
        self.start, self.end, self.text = float(start), float(end), text

    def __repr__(self) -> str:  # 调试用
        return f"Cue({self.start:.2f}, {self.end:.2f}, {self.text!r})"


@dataclass
class Result:
    """单个文件的识别结果（命令行只用 count，网页面板还要拿 cues 做预览）。"""

    media: Path
    srt: Path | None = None
    cues: list = field(default_factory=list)
    duration: float = 0.0
    elapsed: float = 0.0
    skipped: bool = False
    auto: dict = field(default_factory=dict)     # 本次自动推导出的断句参数（给面板展示）

    @property
    def count(self) -> int:
        return len(self.cues)


# ------------------------------------------------------ 音频画像（全自动推导） --
# 设计原则：下面这些「分界线」全部从这段音频自己身上算出来，不接受人工预设。
#   · 有声/静音的界线 → 帧能量直方图上的 Otsu 最大类间方差；
#   · 换气/停顿的界线 → 静音段时长的 1D 二均值聚类（两簇中心的几何均值）；
#   · 语速         → whisper 词级时间戳实测（字/秒，只算发声时长，不含停顿）；
#   · 单条字数     → 实测语速 × 该音频「一口气」的长度，而不是某个常数。
# 仍然保留的只有「排版常识」类护栏（例如单行 10~18 字），它们会在 brief() 里公示。
AUTO = "auto"                    # 参数取这个值 = 由音频自己决定
FRAME_MS = 25.0                  # 能量分析帧长（毫秒）
HOP_MS = 10.0                    # 帧移（毫秒），即静音段的时间分辨率
MIN_PAUSE_S = 0.06               # 短于此的静音不参与统计（那是塞音/唇齿音，不是停顿）
# 语音电平与噪声底至少要拉开这么多 dB，「有声/静音」的划分才可信。
# 纯噪声素材上 Otsu 只是把噪声劈成两半（实测分离度 0.7~0.8dB），产出的停顿全是假的；
# 真实人声实测 40dB、门控单音 57dB，留 6dB 余量足以覆盖底噪偏大的录音。
MIN_SNR_DB = 6.0
MIN_SHOW = 0.04                  # 一条字幕的硬底线显示时长，也是相邻两条之间的最小间隔


@dataclass
class AudioProfile:
    """一段音频的客观画像，全部由 analyze_audio() 从 PCM 算出来。"""

    duration: float = 0.0        # 音频总长（秒）
    speech_ratio: float = 0.0    # 有声帧占比
    noise_db: float = -60.0      # 噪声底（静音帧 P50）
    speech_db: float = -20.0     # 语音电平（有声帧 P90）
    threshold_db: float = -40.0  # Otsu 自动求出的有声/静音分界
    snr_db: float = 0.0          # 语音电平 - 噪声底；太小说明这一段没有可信的停顿
    pauses: list = field(default_factory=list)   # 句间停顿 [(起点秒, 时长秒), ...]

    @property
    def pause_durations(self) -> list:
        return [d for _, d in self.pauses]


def _frame_db(audio, sr: int = 16000, frame_ms: float = FRAME_MS, hop_ms: float = HOP_MS):
    """逐帧算 RMS 并转 dBFS。分块算，长音频不会多留一份 PCM 副本。"""
    import numpy as np

    frame = max(64, int(sr * frame_ms / 1000.0))
    hop = max(16, int(sr * hop_ms / 1000.0))
    n = int(len(audio))
    if n < frame:
        return np.zeros(0, dtype=np.float32), hop
    count = 1 + (n - frame) // hop
    # 注意：sliding_window_view 在一维数组上默认逐"样本"滑窗（步长 = 1 个采样点），
    # 必须再按 hop 抽帧，否则拿到的是开头零点几秒的连续窗口，不是整段音频。
    view = np.lib.stride_tricks.sliding_window_view(audio, frame)[::hop]
    db = np.empty(count, dtype=np.float32)
    step = 4096                                  # 每块约 40 秒，临时内存 ~6 MB
    for s in range(0, count, step):
        e = min(count, s + step)
        block = np.asarray(view[s:e], dtype=np.float32)
        rms = np.sqrt(np.mean(block * block, axis=1) + 1e-12)
        db[s:e] = 20.0 * np.log10(np.maximum(rms, 1e-7))
    return np.clip(db, -80.0, 0.0), hop


def _otsu_threshold(values, lo: float = -80.0, hi: float = 0.0, bins: int = 128) -> float:
    """Otsu 法：在能量直方图上找「两类之间方差最大」的分界，不需要预设阈值。"""
    import numpy as np

    if len(values) == 0:
        return -40.0
    hist, edges = np.histogram(values, bins=bins, range=(lo, hi))
    hist = hist.astype(np.float64)
    total = hist.sum()
    if total <= 0:
        return -40.0
    centers = (edges[:-1] + edges[1:]) / 2.0
    w0 = np.cumsum(hist)
    w1 = total - w0
    m_cum = np.cumsum(hist * centers)
    m_total = m_cum[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        m0 = m_cum / np.maximum(w0, 1.0)
        m1 = (m_total - m_cum) / np.maximum(w1, 1.0)
        between = w0 * w1 * (m0 - m1) ** 2
    between[~np.isfinite(between)] = -1.0
    if float(between.max()) <= 0.0:
        # 能量集中在一格（纯噪声、恒定电平）：没有可分性，Otsu 会退化成 -80dB
        # 把整段判成语音。退回中位数，至少能得到"一半一半"的合理判断。
        return float(np.median(values)) - 1e-3
    return float(centers[int(np.argmax(between))])


def _runs(mask) -> list:
    """把布尔序列压成 [(起点, 长度, 值), ...]。"""
    import numpy as np

    m = np.asarray(mask, dtype=bool)
    if m.size == 0:
        return []
    idx = np.flatnonzero(m[1:] != m[:-1]) + 1
    starts = np.concatenate(([0], idx))
    ends = np.concatenate((idx, [m.size]))
    return [(int(s), int(e - s), bool(m[s])) for s, e in zip(starts, ends)]


def _smooth_mask(mask, hop_s: float, fill_gap_s: float = 0.12, drop_island_s: float = 0.08):
    """清掉两类毛刺，让静音段只留下"人真的换气"的地方。

    · 语音内部 <120ms 的静音（塞音、爆破、齿音）不是停顿 → 补成语音；
    · <80ms 的孤立"有声"碎片是噪声 → 归为静音。
    """
    import numpy as np

    m = np.asarray(mask, dtype=bool).copy()
    if m.size == 0:
        return m
    for _ in range(2):                        # 两趟足够收敛；趟数多了会把真停顿也吃掉
        changed = False
        for start, length, value in _runs(m):
            dur = length * hop_s
            if value and dur < drop_island_s:
                m[start:start + length] = False
                changed = True
            elif (not value) and dur < fill_gap_s and start > 0 and start + length < m.size:
                m[start:start + length] = True
                changed = True
        if not changed:
            break
    return m


def analyze_audio(audio, sr: int = 16000) -> AudioProfile:
    """给一段 PCM 做画像：纯 numpy，不加载模型、不联网、不写盘。"""
    import numpy as np

    prof = AudioProfile(duration=float(len(audio)) / float(sr) if sr else 0.0)
    db, hop = _frame_db(audio, sr)
    if db.size == 0:
        return prof

    prof.threshold_db = _otsu_threshold(db)
    speech = _smooth_mask(db > prof.threshold_db, hop / float(sr))
    if speech.size == 0:
        return prof
    prof.speech_ratio = float(speech.mean())

    voiced = db[speech]
    silent = db[~speech] if (~speech).any() else db
    prof.speech_db = float(np.percentile(voiced, 90)) if voiced.size else -20.0
    prof.noise_db = float(np.percentile(silent, 50)) if silent.size else -60.0
    prof.snr_db = prof.speech_db - prof.noise_db

    # 纯度守卫：噪声底和语音电平拉不开时，Otsu 求到的只是"噪声的中位数"，不是"说话的边界"。
    # 这时它给出的停顿全是假的 —— 按假停顿切会切得比固定参数更碎。
    # 与其瞎切，不如承认这段没有可用停顿信息，退回标点切分（derive_params 会给出安全回退值）。
    if prof.snr_db < MIN_SNR_DB:
        prof.pauses = []
        prof.speech_ratio = 0.0
        return prof

    # 静音段 → 停顿列表。首尾贴着音频边界的静音不是"句间停顿"，不参与统计。
    hop_s = hop / float(sr)
    runs = _runs(~speech)
    for idx, (start, length, is_silence) in enumerate(runs):
        if not is_silence or idx == 0 or idx == len(runs) - 1:
            continue
        dur = length * hop_s
        if dur >= MIN_PAUSE_S:
            prof.pauses.append((start * hop_s, dur))
    return prof


class PauseMap:
    """静音段的时间轴索引：回答"这个词说完之后，人停了多久"。"""

    def __init__(self, profile: "AudioProfile | None") -> None:
        self._starts: list = []
        self._ends: list = []
        if profile:
            for start, dur in sorted(profile.pauses):
                self._starts.append(float(start))
                self._ends.append(float(start) + float(dur))

    def __len__(self) -> int:
        return len(self._starts)

    def gap_after(self, t: float, slack: float = 0.18) -> float:
        """时刻 t（通常是一个词的结束点）之后紧跟的静音时长；0 表示"接着就说下一句"。

        注：主链路已改用 pause_between()（问"两个词之间有没有静音"），因为 whisper 的
        词级时间戳是平铺的、词尾几乎不落在静音里。本方法保留给诊断脚本与单测。

        slack 吸收帧分辨率与词末对齐误差 —— 不这样放宽，词的时间戳永远"擦着"静音开头，
        查询会一直落空。
        """
        import bisect

        if not self._starts:
            return 0.0
        i = bisect.bisect_left(self._starts, t - slack)
        best = 0.0
        while i < len(self._starts) and self._starts[i] <= t + slack:
            if self._ends[i] > t:
                best = max(best, self._ends[i] - t)
            i += 1
        return best

    def pause_between(self, t0: float, t1: float):
        """[t0, t1] 区间里最长的一段静音 → (起点, 时长)；没有则 (None, 0.0)。

        为什么不问"词尾是否正好落在静音里"：faster-whisper 的中文词级时间戳是在
        整个 segment 时长里**平铺**的（实测词时长之和比真实发声时长多 30%，把停顿
        也摊进了词里），所以词尾几乎不会正好压在静音上。改问"这段区间里有没有
        静音"，才对得上真实数据。
        """
        import bisect

        if not self._starts:
            return None, 0.0
        # 起点早于 t0、但还没结束的静音（跨进窗口的那一段）也要算进来，
        # 所以从「最后一个 start <= t0 的段」开始扫，而不是从 t0 之后开始。
        i = max(0, bisect.bisect_right(self._starts, t0) - 1)
        best_start, best_dur = None, 0.0
        while i < len(self._starts) and self._starts[i] <= t1:
            # 只算真正落在窗口里的那一截：整段可能一半在窗口外（前一截属于上一个词）。
            lo = max(self._starts[i], t0)
            hi = min(self._ends[i], t1)
            if hi - lo > best_dur:
                best_start, best_dur = lo, hi - lo
            i += 1
        return best_start, best_dur


@dataclass
class AutoParams:
    """这次识别自动推导出来的参数；source 里记着每个数字的来历，可解释、可复核。"""

    gap: float = 0.55             # 句级停顿阈值：超过它就一定断句
    breathe: float = 0.22         # 句内换气：切分时的"加分项"，不断句也尽量在这里切
    max_chars: int = 20           # 单条字数上限（由实测语速 × 目标在屏时长算出）
    max_line_chars: int = 14      # 单行字数上限（跟随单条上限）
    max_duration: float = 6.5     # 单条最长时长
    min_chars: int = 4            # 单条最少字数（少于它就不单独成条）
    min_duration: float = 0.9     # 单条最短显示时长
    chars_per_sec: float = 4.5    # 实测语速（字/秒，仅发声时长）
    clause_median: float = 10.0   # 稿子分句宽度的中位数（合并目标参考）
    pause_count: int = 0          # 参与推导的停顿样本数
    source: dict = field(default_factory=dict)

    def brief(self) -> str:
        """一行中文说明，直接进日志，也进面板。"""
        return (
            f"语速 {self.chars_per_sec:.1f} 字/秒 · 分句中位 {self.clause_median:.0f} 字 · "
            f"静音断句 {self.gap:.2f}s（换气 {self.breathe:.2f}s）· "
            f"单条 ≤{self.max_chars} 字 / 单行 ≤{self.max_line_chars} 字 / ≤{self.max_duration:.1f}s"
        )

    def as_dict(self) -> dict:
        return {
            "gap": round(self.gap, 3),
            "breathe": round(self.breathe, 3),
            "max_chars": self.max_chars,
            "max_line_chars": self.max_line_chars,
            "max_duration": round(self.max_duration, 2),
            "min_chars": self.min_chars,
            "min_duration": round(self.min_duration, 2),
            "chars_per_sec": round(self.chars_per_sec, 2),
            "clause_median": round(self.clause_median, 2),
            "pause_count": self.pause_count,
            "source": dict(self.source),
            "brief": self.brief(),
        }


def _kmeans2_1d(values):
    """一维二均值聚类：把静音时长分成「句内换气」和「句间停顿」两簇。

    返回 (低簇中心, 高簇中心, 低簇样本数, 高簇样本数)；样本太少或分不开时返回 None。
    """
    import numpy as np

    a = np.asarray(sorted(float(v) for v in values), dtype=np.float64)
    if a.size < 6:
        return None
    # 初始中心用 P10 / P90：用 P30 / P75 时，只要"短换气"占比超过 75%，两个初始中心
    # 会同时落进低簇，看起来"分不开"而直接放弃 —— 但数据其实双峰很明显。
    c = np.array([float(np.percentile(a, 10)), float(np.percentile(a, 90))], dtype=np.float64)
    if c[1] - c[0] < 0.06:                    # 所有停顿差不多长，确实没有双峰可分
        return None
    labels = np.zeros(a.size, dtype=int)
    for _ in range(30):
        new_labels = np.abs(a[:, None] - c[None, :]).argmin(axis=1)
        if np.array_equal(new_labels, labels) and _ > 0:
            break                             # 已收敛，不再空转
        labels = new_labels
        for k in (0, 1):
            if (labels == k).any():
                c[k] = float(a[labels == k].mean())
        if c[0] > c[1]:
            c = c[::-1]
            labels = 1 - labels
    n0, n1 = int((labels == 0).sum()), int((labels == 1).sum())
    if n0 < 2 or n1 < 2 or c[0] >= c[1]:
        return None
    return float(c[0]), float(c[1]), n0, n1


def measure_speech_rate(items) -> float:
    """实测语速：有效字数 ÷ 真正发声的时长（不含停顿）。"""
    chars = 0.0
    speak = 0.0
    for w in items:
        t = normalize_text(getattr(w, "word", ""))
        if not t:
            continue
        chars += max(cjk_len(t), 1)
        speak += max(float(w.end) - float(w.start), 0.04)
    if speak <= 0.2:
        return 4.5
    return chars / speak


def _clause_widths(items) -> list:
    """把词序列按标点切成"分句"，返回每个分句的视觉宽度。

    这是"单条字幕该多长"的直接依据：稿子里的分句本身就是人断句的结果，
    比任何常数都更贴近这份内容。切点用 _punct_level（，、；：。！？都算）。
    """
    out: list = []
    acc = 0
    for w in items:
        t = normalize_text(getattr(w, "word", ""))
        if not t:
            continue
        acc += max(cjk_len(t), 1)
        if _punct_level(t) >= 1:
            if acc >= 2:                    # "嗯，" 这种 1 字分句没有参考价值
                out.append(acc)
            acc = 0
    if acc >= 2:
        out.append(acc)
    return out


def derive_params(profile: "AudioProfile | None", items, opts=None) -> AutoParams:
    """从音频画像 + 词级时间戳推导出这份素材该用的断句参数。

    推导链（每一环都写进 source，可解释、可复核）：
      静音段时长 → 二均值聚类 → 换气 / 句间停顿两个阈值（决定在哪断、能不能合并）
      词级时间戳 → 实测语速（字/秒，只算发声时长）
      稿子的分句宽度 → P85（屏幕放得下多少）/ 中位（合并的目标）
      屏幕容量 与 "3.4 秒能读完的字数" 取较紧者 → 单条字数上限
    """
    import numpy as np

    p = AutoParams()

    # 1) 换气 / 句间停顿的分界（全部从静音段时长的分布里聚类得到）
    pauses = profile.pause_durations if profile else []
    p.pause_count = len(pauses)
    km = _kmeans2_1d(pauses)
    if km:
        lo, hi, n_lo, n_hi = km
        p.breathe = min(max(lo, 0.16), 0.45)          # 句内换气：切分时的加分项
        p.gap = min(max(hi, 0.42), 1.30)              # 句间停顿：超过它一定断句
        p.source["gap"] = (
            f"静音段聚类：换气 {lo:.2f}s（{n_lo} 段）/ 停顿 {hi:.2f}s（{n_hi} 段）"
            f" → 断句阈值 {p.gap:.2f}s"
        )
    else:
        # 退化情形（几乎不停顿、或全是等长停顿）：没有双峰可分，只能给保守值
        p.breathe, p.gap = 0.22, 0.55
        p.source["gap"] = f"可分辨停顿不足（{p.pause_count} 段），退化为保守值 0.55s"

    # 2) 实测语速
    p.chars_per_sec = measure_speech_rate(items)
    p.source["chars_per_sec"] = f"词级时间戳实测：{p.chars_per_sec:.2f} 字/秒（仅发声时长）"

    # 3) 这份稿子的分句宽度（只作参考与解释，不再当上限用）
    widths = _clause_widths(items)
    if widths:
        med = float(np.median(widths))
        p85 = float(np.percentile(widths, 85))
        long_n = sum(1 for w in widths if w > 22)
        clause_info = f"分句 {len(widths)} 个，中位 {med:.0f} 字、P85 {p85:.0f} 字"
    else:
        med = p85 = max(p.chars_per_sec * 2.5, 10.0)
        long_n = 0
        clause_info = "无标点分句，按语速估算"

    # 单条字数 = 实测语速 × 目标在屏时长。
    # 语速是这份素材实测的：说得快就一条多放几个字、说得慢就少放几个字，
    # 而不是所有素材都按同一个 20 字切。护栏 12~24 是"一屏两行"的物理容量。
    target_screen = 3.2
    raw_cap = int(round(p.chars_per_sec * target_screen))
    p.max_chars = min(max(raw_cap, 12), 24)
    p.max_line_chars = min(max(int(round(p.max_chars * 0.7)), 10), 15)
    p.clause_median = med
    p.source["max_chars"] = (
        f"语速 {p.chars_per_sec:.2f} 字/秒 × 目标在屏 {target_screen}s = {raw_cap} 字，"
        f"夹在 12~24（两行物理容量）→ {p.max_chars} 字；{clause_info}"
        + (f"；其中 {long_n} 个分句超长需内部再切" if long_n else "")
    )
    p.source["clause_median"] = f"分句中位 {med:.1f} 字（用于合并目标，不直接当上限）"

    # 单条最长时长：按实测语速折算这条字数要念多久，留 1.5 倍余量
    p.max_duration = min(max(round(p.max_chars / max(p.chars_per_sec, 1.0) * 1.5, 1), 3.5), 9.0)
    # 少于这个字数就不单独成条
    p.min_chars = min(max(int(round(p.max_chars * 0.32)), 4), 8)
    # 最短显示时长：按阅读速度折算，保证这条在屏幕上留够读完的时间
    p.min_duration = min(max(round(p.max_chars / 14.0, 2), 0.6), 2.0)

    p.source["max_line_chars"] = f"= 单条 {p.max_chars} × 0.7（两行折行比例），夹在 10~15 字"
    p.source["max_duration"] = (
        f"= 单条 {p.max_chars} 字 ÷ 语速 {p.chars_per_sec:.2f} × 1.5 余量，夹在 3.5~9.0s"
    )
    p.source["min_chars"] = f"= 单条 {p.max_chars} × 0.32，夹在 4~8 字"
    p.source["min_duration"] = f"= 单条 {p.max_chars} ÷ 14 字/秒（阅读速度），夹在 0.6~2.0s"
    return p


def resolve_auto(opts, profile, items) -> dict:
    """把 opts 里取 AUTO 的字段换成推导出来的数值；手动指定的字段原样保留。

    返回一份说明（给日志和面板），形如 {"applied": True, "auto": [...], "manual": [...], ...}。
    """
    p = derive_params(profile, items, opts)
    auto_keys, manual_keys = [], []
    for key in ("gap", "max_chars", "max_line_chars", "max_duration", "min_chars", "min_duration"):
        value = getattr(opts, key, AUTO)
        if isinstance(value, str) and value.strip().lower() == AUTO:
            setattr(opts, key, getattr(p, key))
            auto_keys.append(key)
        else:
            manual_keys.append(key)
    opts.auto_params = p
    return {
        "applied": bool(auto_keys),
        "auto": auto_keys,
        "manual": manual_keys,
        "params": p.as_dict(),
    }


def split_long_text(text: str, max_chars: int) -> list[str]:
    """把一段没有词级时间戳的文本按标点切开，再按字数硬切。"""
    if not text:
        return []
    pieces = re.split(rf"(?<=[{SENTENCE_END}])", text)
    if len(pieces) == 1:  # 没有句末标点，用逗号切
        pieces = re.split(rf"(?<=[，、；：])", text)
    out: list[str] = []
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        while cjk_len(piece) > max_chars * 1.5:   # 单句过长 → 硬切
            cut = len(piece)
            acc = 0
            for i, ch in enumerate(piece):
                acc += 1 if not ch.isascii() else 0.55
                if acc >= max_chars:
                    cut = i + 1
                    break
            out.append(piece[:cut].strip())
            piece = piece[cut:].strip()
        if piece:
            out.append(piece)
    return out


def cues_from_text_span(start: float, end: float, text: str, opts) -> list[Cue]:
    """没有词级时间戳时的兜底：按字数比例分配时间。"""
    parts = split_long_text(normalize_text(text), opts.max_chars)
    if not parts:
        return []
    total = sum(max(cjk_len(p), 1) for p in parts)
    span = max(end - start, 0.2)
    cues: list[Cue] = []
    cursor = start
    for i, part in enumerate(parts):
        share = span * max(cjk_len(part), 1) / total
        cue_end = end if i == len(parts) - 1 else cursor + share
        cues.append(Cue(cursor, cue_end, part))
        cursor = cue_end
    return cues


def _punct_level(token: str) -> int:
    """词尾标点等级：0 无标点、1 分句（，、；：）、2 句末（。！？…）。"""
    t = (token or "").rstrip()
    while t and t[-1] in "”’）)》」』":
        t = t[:-1]
    if not t:
        return 0
    if t[-1] in SENTENCE_END:
        return 2
    if t[-1] in CLAUSE_END:
        return 1
    return 0


def _word_boundary_ok(text: str, cut: int, spans) -> bool:
    """词与词之间这个位置能不能下刀。

    与字符级 _legal_cut 的区别：这里切的是**整词之间**，中文不会劈开词；
    但英文不同 —— whisper 会把 `What's` 拆成 `What` + `'s` 两个 token，
    按 token 边界切就会切出「What / 's」。所以英文/数字后面只允许在空格处断。
    """
    if not 0 < cut < len(text):
        return False
    left, right = text[cut - 1], text[cut]
    if left.isascii() and left.isalnum() and right not in (" ", ""):
        return False
    tail = text[cut:].lstrip()[:1]
    if tail and tail in LINE_START_FORBIDDEN:
        return False
    return not _inside_pair(text, cut, spans)


class Word:
    """轻量词对象（whisper 的 Word 是 namedtuple，这里需要可变，便于修时间轴）。"""

    __slots__ = ("word", "start", "end")

    def __init__(self, word: str, start: float, end: float) -> None:
        self.word = word
        self.start = float(start)
        self.end = float(end)

    def __repr__(self) -> str:
        return f"Word({self.word!r}, {self.start:.2f}, {self.end:.2f})"


def _boundaries(items, pause_map: "PauseMap"):
    """预计算所有词边界的属性（宽度前缀 / 停顿 / 标点等级 / 是否合法），供切分打分用。

    注意：whisper 对中文常常把每个**字**当成一个 token，所以"词边界"不能只看
    token 边界 —— 那样"粤|语"也会被当成合法断点。这里再用 jieba 的词边界
    （与折行用的是同一套）过滤一遍，避免把词劈开。
    """
    n = len(items)
    raw = [str(getattr(w, "word", "")) for w in items]
    joined = "".join(raw)
    offsets = [0]
    for t in raw:
        offsets.append(offsets[-1] + len(t))
    spans = _pair_spans(joined)
    bounds = word_bounds(joined)          # 没装 jieba 时为空集合，此时不额外约束

    widths = [0] * (n + 1)
    for i, t in enumerate(raw):
        widths[i + 1] = widths[i] + max(cjk_len(normalize_text(t)), 1)

    pause = [0.0] * (n + 1)
    pstart = [None] * (n + 1)
    level = [0] * (n + 1)
    legal = [False] * (n + 1)
    for j in range(1, n):
        # 边界 j 的停顿：看"上一个词开始 → 这个词结束"这一段里有没有静音，
        # 而不是只看上一个词的结束时刻（见 PauseMap.pause_between 的说明）。
        pstart[j], pause[j] = pause_map.pause_between(float(items[j - 1].start), float(items[j].end))
        level[j] = _punct_level(normalize_text(raw[j - 1]))
        cut = offsets[j]
        ok = _word_boundary_ok(joined, cut, spans)
        if ok and bounds and level[j] == 0:
            # 空格两侧（英文词间）天然是词边界；中文要看 jieba
            near_space = joined[cut - 1:cut] == " " or joined[cut:cut + 1] == " "
            ok = near_space or cut in bounds
        legal[j] = ok
    return widths, pause, level, legal, pstart


def _best_cut(widths, pause, level, legal, i: int, b: int, cap: int, p: "AutoParams") -> int:
    """在 [i, b) 里挑一个最像"说话人自己会断"的位置。

    打分项的权重是刻意的：停顿 > 标点 > 长度贴合。也就是说，
    只要附近有个像样的停顿，宁可这条短两三个字，也不切在字中间。
    """
    best_j, best_score = None, None
    total = widths[b] - widths[i]
    # 这一块只微微超上限时（例如 21 字 / 上限 19），"切满 19 留 2 字尾巴"和
    # "切 12 留 8"都不如对半好看。所以对**没有停顿也没有标点**的纯字数切点，
    # 改成按"离对半多近"打分；有停顿/标点支撑的位置仍按"贴上限"打分，
    # 保证真正说话人停顿的地方不会被字数平衡抢走。
    balanced = min(total * 0.5, float(cap))
    for j in range(i + 1, b):
        w = widths[j] - widths[i]
        if w > cap * 1.2:
            break
        if not legal[j]:
            continue
        if pause[j] < p.breathe and level[j] == 0:
            score = -abs(w - balanced) * 0.8
        else:
            score = -abs(w - cap) * 1.0
        score += min(pause[j], 0.9) * 8.0            # 停顿越长越该在这里断
        if pause[j] >= p.breathe:
            score += 2.0                             # 达到该音频的"换气"尺度，加分
        if level[j] == 2:
            score += 5.0
        elif level[j] == 1:
            score += 3.5
        rest = widths[b] - widths[j]
        if rest < p.min_chars:
            score -= 9.0                             # 别留一个孤零零的尾巴
        elif rest < cap * 0.4:
            score -= 2.0
        if w < cap * 0.35:
            score -= 7.0                             # 也不要在开头一点点就断
        if best_score is None or score > best_score:
            best_j, best_score = j, score
    if best_j is not None:
        return best_j
    # 窗口里没有合法断点（超长英文单词、整段被书名号包住等）：按宽度硬让，
    # 但优先继续往右找一个真正合法的位置，避免把词劈开。
    limit = int(cap * 1.6)
    for j in range(i + 1, b):
        if widths[j] - widths[i] > limit:
            break
        if legal[j]:
            return j
    for j in range(i + 1, b):
        if widths[j] - widths[i] >= cap:
            return j
    return min(i + 1, b - 1) if b - 1 > i else b


def segment_words(items, pause_map: "PauseMap", p: AutoParams) -> tuple:
    """把整段词序列切成一屏一条的字幕片段（每段 1~2 行）。

    返回 (片段列表, 每个边界的停顿起点)。片段是下标区间 [(a, b), ...]。

    三步，每一步都用到音频：

      1) **按标点切分句**：稿子里的逗号顿号就是人自己断的句，先照着切。
      2) **按停顿合并**：相邻分句如果都短，就攒到一起，直到攒够"目标长度"；
         但如果中间有一个达到该音频句级阈值的停顿，就不合并 —— 说话人在这里
         明显换了气，硬拼成一条反而别扭。
      3) **超长再切**：单条超过屏幕容量或最长时长时，在内部按"停顿 > 标点 > 长度"
         打分挑一个切点，而不是数到第 N 个字就砍。
    """
    n = len(items)
    if not n:
        return [], [None]          # 必须保持 (ranges, pstart) 的返回契约，见调用处解包
    widths, pause, level, legal, pstart = _boundaries(items, pause_map)
    cap = max(int(p.max_chars), p.min_chars + 1)
    target = max(int(round(cap * 0.8)), p.min_chars)

    def w_of(a: int, b: int) -> int:
        return widths[b] - widths[a]

    def d_of(a: int, b: int) -> float:
        return float(items[b - 1].end) - float(items[a].start)

    # ---- 1) 按标点切成"分句" ----
    pieces: list = []
    start = 0
    for j in range(1, n):
        if level[j] >= 1 and legal[j]:
            pieces.append((start, j))
            start = j
    if start < n:
        pieces.append((start, n))

    # ---- 2) 合并短分句（不跨句末标点、不跨句级停顿）----
    spans: list = []
    for a, b in pieces:
        if not spans:
            spans.append([a, b])
            continue
        pa, pb = spans[-1]
        merged_w = w_of(pa, b)
        can_merge = (
            w_of(pa, pb) < target                     # 上一条还没攒够
            and merged_w <= cap                       # 合起来放得下
            and level[a] != 2                         # 不把句号两侧拼在一起
            and pause[a] < p.gap                      # 中间没有句级停顿
            and d_of(pa, b) <= p.max_duration
        )
        if can_merge:
            spans[-1][1] = b
        else:
            spans.append([a, b])

    # ---- 3) 超长的再切 ----
    groups: list = []
    for a, b in spans:
        i = a
        while i < b:
            if w_of(i, b) <= cap and d_of(i, b) <= p.max_duration:
                groups.append((i, b))
                break
            j = _best_cut(widths, pause, level, legal, i, b, cap, p)
            if j <= i:                                # 兜底：绝不原地打转
                j = min(i + 1, b)
            groups.append((i, j))
            i = j

    return [(a, b) for a, b in groups if b > a], pstart


def cues_from_ranges(items, ranges, pstart=None) -> list[Cue]:
    """下标区间 → Cue 列表。

    · 片段开头是标点的，把标点补给上一条而不是丢掉；
    · 结束时刻对齐到"停顿开始处"：如果这段结尾后面紧跟着静音，字幕就在静音开始时
      收掉，而不是拖到下一个词才消失（观感差别很大）。
    """
    cues: list[Cue] = []
    for a, b in ranges:
        if b <= a:
            continue
        text = normalize_text("".join(str(getattr(w, "word", "")) for w in items[a:b]))
        while text and text[0] in CLAUSE_END:
            if cues:
                cues[-1].text += text[0]
            text = text[1:].lstrip()
        if not text:
            continue
        start = float(items[a].start)
        end = float(items[b - 1].end)
        if pstart is not None and 0 <= b < len(pstart):
            pause_at = pstart[b]
            if pause_at is not None and start < pause_at < end:
                end = float(pause_at)
        cues.append(Cue(start, max(end, start + 0.1), text))
    return cues


def cues_from_words(start: float, end: float, words, opts) -> list[Cue]:
    """兼容入口：只有一段词、拿不到整轨音频画像时用（阈值取 opts 里的值）。

    opts 里的字段可能是 "auto"（由核心按整轨推导），这条路拿不到整轨，只能退默认值；
    正常流程不会走到这里，保留它是为了不破坏老的调用方式。
    """

    def _num(key, default, cast=float):
        value = getattr(opts, key, None)
        if isinstance(value, str) or value is None:
            return default
        try:
            return cast(value)
        except (TypeError, ValueError):
            return default

    items = [w for w in words if normalize_text(getattr(w, "word", ""))]
    if not items:
        return []
    p = AutoParams(
        gap=_num("gap", 0.55),
        breathe=0.22,
        max_chars=_num("max_chars", 20, int),
        max_line_chars=_num("max_line_chars", 14, int),
        max_duration=_num("max_duration", 6.5),
        min_chars=_num("min_chars", 4, int),
        min_duration=_num("min_duration", 0.9),
    )
    ranges, pstart = segment_words(items, PauseMap(None), p)
    return cues_from_ranges(items, ranges, pstart)


def merge_and_clean(cues: list[Cue], opts) -> list[Cue]:
    """合并过短碎句、去重、过滤幻听，得到最终字幕列表。"""
    # 1) 合并 1~3 字的碎片到前一条（同一口气内）
    merged: list[Cue] = []
    for c in cues:
        if (
            merged
            and cjk_len(c.text) <= 2
            and c.start - merged[-1].end <= 0.35
            and cjk_len(merged[-1].text) + cjk_len(c.text) <= opts.max_chars
        ):
            prev = merged[-1]
            joined = normalize_text(prev.text + c.text)
            prev.text, prev.end = joined, c.end
        else:
            merged.append(c)

    # 2) 去掉“幻听”句 + 连续重复句
    out: list[Cue] = []
    for c in merged:
        hits = len(HALLUCINATION_RE.findall(c.text))
        # 命中 2 个以上特征词（如“点赞订阅转发打赏”），或短句命中 1 个 → 判为幻听丢弃
        if hits >= 2 or (hits >= 1 and cjk_len(c.text) <= 12):
            continue
        if out and out[-1].text == c.text and c.start - out[-1].end < 0.5:
            out[-1].end = c.end            # 重复句只保留一条，延长时间
            continue
        out.append(c)

    # 3) 尾巴太短的句子并回上一句，避免出现“不需要 / 手动拖动。”这种断在半句上的观感
    final: list[Cue] = []
    for c in out:
        prev = final[-1] if final else None
        if (
            prev is not None
            and cjk_len(c.text) <= 6
            and cjk_len(prev.text) + cjk_len(c.text) <= opts.max_chars
            and c.start - prev.end <= 0.25
            and not prev.text.endswith(tuple(SENTENCE_END))
        ):
            prev.text = normalize_text(prev.text + c.text)
            prev.end = c.end
            continue
        final.append(c)
    return final


def refine_timings(cues: list[Cue], opts, duration: float | None = None) -> list[Cue]:
    """时间轴整形：不重叠、留间隔、补最短显示时长、不超出音频长度。剪映对齐的关键一步。"""
    if not cues:
        return cues
    # 1) 掐掉重叠（后一句开始时前一句必须结束）
    for i in range(len(cues) - 1):
        latest_end = cues[i + 1].start - 0.02
        if cues[i].end > latest_end:
            cues[i].end = max(cues[i].start + 0.10, latest_end)
    # 2) 补足最短显示时长（受下一句起点限制）
    for i, c in enumerate(cues):
        if c.end - c.start < opts.min_duration:
            limit = (cues[i + 1].start - 0.02) if i + 1 < len(cues) else c.start + opts.min_duration
            c.end = max(c.start + 0.10, min(c.start + opts.min_duration, limit))
    # 3) 微调：每条结尾留 0.05s 呼吸，观感更自然
    for i, c in enumerate(cues):
        if i + 1 < len(cues):
            c.end = min(c.end + 0.05, cues[i + 1].start - 0.02)
        else:
            c.end += 0.05
    # 4) 兜底：时间不得为负、不得超出音频总长（否则剪映时间轴上会出现越界字幕）
    if duration and duration > 0:
        for c in cues:
            # 起点留出 MIN_SHOW 的余量，否则"正好落在音频末尾"的那条会被压成 0 时长
            c.start = max(0.0, min(c.start, max(0.0, duration - MIN_SHOW)))
            c.end = max(c.start, min(c.end, duration))
    # 5) 终局守卫：前三步各自都"脚下留情"，但两条起点几乎相同的时候会互相打架
    #    （例如下一条只晚 0.03s，第 2 步补最短时长必然越界；第 3 步的 +0.05 呼吸
    #    也会把结束推过下一条起点）。这里统一收口，保证无论输入多病态都不重叠：
    #      · 起点单调递增，且相邻至少留 MIN_SHOW；
    #      · 结束点不越过下一条起点，同时不短于 MIN_SHOW。
    for i in range(1, len(cues)):
        floor = cues[i - 1].start + MIN_SHOW
        if cues[i].start < floor:
            cues[i].start = floor
    for i, c in enumerate(cues):
        if i + 1 < len(cues) and c.end > cues[i + 1].start:
            c.end = cues[i + 1].start
        if c.end < c.start + MIN_SHOW:
            c.end = c.start + MIN_SHOW
    if duration and duration > 0 and cues[-1].end > duration:
        # 只有最后一条会被推过音频长度，且只可能是被 MIN_SHOW 顶出去的
        cues[-1].end = duration
        if cues[-1].end < cues[-1].start:
            cues[-1].end = cues[-1].start
    return cues


# ------------------------------------------------------------------ SRT 写出 --
def write_srt(cues: list[Cue], out_path: Path, opts) -> None:
    """写标准 SRT：序号 / 时间行 / 文本行 / 空行，CRLF 换行，可带 BOM。

    正文保持单行横向完整显示，不做折行：直接把整条字幕文本原样写入，
    不再调 wrap_text 拆成两行（用户要求「心理分析师 写歌是副业」这类文本
    必须在同一行内完整显示，不折行）。
    """
    blocks: list[str] = []
    for c in cues:
        text = (c.text or "").strip()
        if not text:                      # 正文为空就不写块，免得产出没有文字的 SRT 条目
            continue
        blocks.append(f"{len(blocks) + 1}\n{fmt_ts(c.start)} --> {fmt_ts(c.end)}\n{text}")
    body = "\n\n".join(blocks) + ("\n" if blocks else "")
    # 统一写成 CRLF：剪映/Windows 记事本/各类播放器最稳（先归一化再转换，避免重复 \r）
    body = body.replace("\r\n", "\n").replace("\n", "\r\n")
    encoding = "utf-8-sig" if opts.bom else "utf-8"
    out_path.write_text(body, encoding=encoding, newline="")


def write_txt(cues: list[Cue], out_path: Path) -> None:
    """额外输出纯文本（便于复制到稿件/文档）。"""
    out_path.write_text("\n".join(c.text for c in cues) + "\n", encoding="utf-8-sig", newline="")


# -------------------------------------------------------------------- 主流程 --
def configure_hf_env(opts) -> None:
    """
    配置 HuggingFace 下载环境（必须在导入 faster-whisper 之前设置）：
      · 走 hf-mirror.com 国内镜像，速度快；
      · 关掉 Xet 传输后端 —— 镜像站不支持 Xet，开着会报 401 Unauthorized；
      · 关掉符号链接警告（Windows 普通账户无权限建软链）。
    """
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    if not opts.hf_mirror:
        return
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    if not os.environ.get("HF_ENDPOINT"):
        # 镜像站探活：6 秒内连不上就退回官方源，避免卡死在下载上
        try:
            import urllib.request
            req = urllib.request.Request("https://hf-mirror.com", method="HEAD")
            urllib.request.urlopen(req, timeout=6).read(0)
            os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
            log("[网络] 模型下载使用国内镜像 hf-mirror.com")
        except Exception:
            log("[网络] 镜像不可用，改用官方源 huggingface.co（可能需要代理）")


def _local_model_ready(model_dir: Path) -> bool:
    """判断某个模型目录里是否已经有可用的权重文件（model.bin / model.ct2 等）。

    只要本地权重完整，加载就不该再联网（联网才是 502/镜像挂掉的元凶）。
    这里只做宽松的存在性判断：目录下能找到 model.bin 就认为「离线可加载」。
    """
    try:
        if not model_dir.is_dir():
            return False
        for root, _dirs, files in os.walk(model_dir):
            for f in files:
                if f in ("model.bin", "model.safetensors", "pytorch_model.bin") \
                        or f.endswith((".ct2", ".bin")):
                    return True
        return False
    except OSError:
        return False


def load_model(model_name: str, opts):
    """加载模型：CPU + int8，权重下载到本地 models 目录。

    优先「纯离线」加载：本地权重完整时直接 local_files_only=True，绝不联网
    （联网校验是 502 Bad Gateway 的根本原因）；本地确实没有权重时才走网络下载。
    """
    from faster_whisper import WhisperModel  # 延迟导入，报错更友好

    DEFAULT_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    candidates = [model_name]
    if model_name == DEFAULT_MODEL:
        candidates += [m for m in MODEL_FALLBACKS if m != model_name]

    last_err: Exception | None = None
    for name in candidates:
        # 本地权重目录：huggingface 缓存命名  models--组织--模型名/snapshots/<hash>/model.bin
        # 只要 models 目录树里能找到权重文件，就认为本机已有模型，可离线加载。
        local_ready = _local_model_ready(DEFAULT_MODEL_DIR)

        for local_only in ([True, False] if local_ready else [False]):
            try:
                log(f"[模型] 加载 {name}（device={opts.device}, compute_type={opts.compute_type}"
                    f"{', 离线' if local_only else ''}）…")
                t0 = time.time()
                model = WhisperModel(
                    name,
                    device=opts.device,
                    compute_type=opts.compute_type,
                    cpu_threads=opts.threads,
                    num_workers=1,
                    download_root=str(DEFAULT_MODEL_DIR),   # 权重落在独立模型目录，不污染系统或 Skill 目录
                    local_files_only=local_only,            # 本地完整就不联网，绕开 502
                )
                log(f"[模型] 就绪，用时 {time.time() - t0:.1f}s（首次含下载）")
                return model
            except Exception as exc:                    # 网络/名称不兼容都会走到这里
                last_err = exc
                log(f"[模型] {name} 加载失败{'（离线）' if local_only else ''}：{exc}")
                if local_only:
                    # 离线失败可能是缓存记录损坏，降级联网再试一次
                    continue
    raise RuntimeError(
        f"模型加载失败，最后错误：{last_err}\n"
        f"  · 检查网络：首次运行需要下载约 1.6GB 模型权重\n"
        f"  · 镜像不通可换官方源：加参数 --no-hf-mirror\n"
        f"  · 权重目录：{DEFAULT_MODEL_DIR}"
    )


# ------------------------------------------------ 解码侧内存优化（长音频） --
# 一小时的 16kHz/float32 PCM ≈ 230 MB。原来「每帧进 list + 最后一次 concatenate」
# 会同时存在 int16 分片 + int16 大数组 + float32 结果，峰值≈3 倍。
# 现在：短音频用按容器时长预分配的 float32 buffer 边解边写（消掉翻倍）；
#       长音频顺序写临时文件，收尾 np.memmap 只读映射，RAM 里只有滑动页。
PCM_MEM_MAX_SECONDS = 600.0                       # 内存缓冲的时长上限（秒），超过则落盘
PCM_MEM_MAX_ENV = "WHISPER_PCM_MEM_MAX_SECONDS"   # 环境变量覆盖阈值（<=0 表示永不落盘）
PCM_TMPDIR_ENV = "WHISPER_PCM_TMPDIR"             # 临时 PCM 放哪（默认系统临时目录）
_PCM_TMP_PREFIX = "whisper_pcm_"
_PCM_TMP_SUFFIX = ".f32"
_PCM_TMP_FILES: set[str] = set()                  # 兜底清理用（正常走 finally）


def _pcm_mem_max_seconds() -> float:
    """内存缓冲的时长上限（秒）。不新增命令行参数，需要时用环境变量调。"""
    raw = os.environ.get(PCM_MEM_MAX_ENV)
    if raw:
        try:
            val = float(raw)
            return val if val > 0 else float("inf")   # <=0：一律走内存，不落盘
        except ValueError:
            pass
    return PCM_MEM_MAX_SECONDS


def _remove_pcm_temp(path) -> bool:
    """尝试删掉一个临时 PCM，返回是否真的删掉了。

    只有**删成功**才从 _PCM_TMP_FILES 注销：删失败（映射还没释放 / 别的进程
    拿着句柄）时若照样注销，atexit 兜底就再也不会重试，等于永久泄漏
    （约 48MB/12 分钟素材、230MB/小时）。所以失败就留在登记表里。
    """
    if path is None:
        return False
    name = str(path)
    try:
        os.unlink(name)
    except OSError:
        return False                                  # 映射/句柄还在：留着，等下次重试
    _PCM_TMP_FILES.discard(name)
    return True


def _cleanup_pcm_temps() -> None:
    """重试删除登记表里的临时 PCM（进程退出兜底，也在每次解码前跑一遍）。

    映射被 numpy 自己释放后（memmap 对象被回收），这里就能删成功；
    删不掉的会继续留在登记表里等下一次。
    """
    for name in list(_PCM_TMP_FILES):
        _remove_pcm_temp(name)


def cleanup_stale_pcm_temps(verbose: bool = False) -> int:
    """扫描临时目录，收掉上个进程被强杀（atexit 没跑）留下的 whisper_pcm_*.f32。

    删不掉（正被别的实例映射/写）就跳过，绝不因为清理失败影响启动。
    返回实际删掉的文件数。
    """
    tmpdir = os.environ.get(PCM_TMPDIR_ENV) or tempfile.gettempdir()
    removed = 0
    try:
        entries = list(os.scandir(tmpdir))
    except OSError:
        return 0
    for entry in entries:
        try:
            if not entry.is_file():                   # 目录/符号链接一律不碰
                continue
        except OSError:
            continue
        name = entry.name
        if not (name.startswith(_PCM_TMP_PREFIX) and name.endswith(_PCM_TMP_SUFFIX)):
            continue
        if _remove_pcm_temp(entry.path):
            removed += 1
    if removed and verbose:
        log(f"[音频] 已清理 {removed} 个上次残留的临时 PCM（{tmpdir}）")
    return removed


atexit.register(_cleanup_pcm_temps)

# 模块导入即扫一次临时目录：webui.py 只 import 本模块、不会走 main()，
# 放在这里两种情况都能生效（main() 开头也会再调一次，单独跑命令行时更及时）。
cleanup_stale_pcm_temps(verbose=True)


class _PcmSink:
    """
    顺序收集 16kHz 单声道 float32 样本，替代「分片 list + np.concatenate」。

    · 内存模式（默认，音频 ≤ 阈值）：按容器时长预分配的 float32 buffer，边解边写，
      返回有效部分的视图，不做整段复制；
    · 磁盘模式（长音频）：顺序写临时文件，收尾 np.memmap(mode="r") 只读映射，
      代价是磁盘占用（约 230 MB/小时），换来常驻内存几乎不随时长增长。

    临时文件的删除由 release_audio() 负责（在 transcribe_one 的 finally 里）；
    创建或写入失败时自动回退内存模式，绝不让识别任务失败。
    """

    def __init__(self, capacity: int, use_disk: bool) -> None:
        import numpy as np

        self._np = np
        self._n = 0
        self._cap = max(int(capacity), 16000)     # 至少留 1 秒，兜住容器时长缺失
        self._buf = None
        self._file = None
        self._path = None
        self._disk = bool(use_disk) and self._open_disk()
        if not self._disk:
            self._buf = np.empty(self._cap, dtype=np.float32)

    # ---------------------------------------------------------- 磁盘模式 --
    def _open_disk(self) -> bool:
        tmpdir = os.environ.get(PCM_TMPDIR_ENV) or None
        try:
            fd, name = tempfile.mkstemp(prefix=_PCM_TMP_PREFIX, suffix=_PCM_TMP_SUFFIX, dir=tmpdir)
            self._file = os.fdopen(fd, "wb")
            self._path = name
            _PCM_TMP_FILES.add(name)
            return True
        except OSError as exc:                    # 磁盘满了/没权限：退回内存
            log(f"[音频] 临时文件创建失败（{exc}），改用内存缓冲")
            return False

    def _fallback_to_memory(self) -> None:
        """磁盘写不进去时，把已落盘的部分读回内存继续，保证识别不中断。"""
        np = self._np
        try:
            if self._file is not None:
                self._file.close()
        except OSError:
            pass
        data = np.zeros(0, dtype=np.float32)
        if self._path is not None:
            try:
                data = np.fromfile(self._path, dtype=np.float32)
            except OSError:
                data = np.zeros(0, dtype=np.float32)
            _remove_pcm_temp(self._path)
        self._file = None
        self._path = None
        self._disk = False
        self._cap = max(self._cap, int(data.size) + 16000)
        self._buf = np.empty(self._cap, dtype=np.float32)
        self._buf[: data.size] = data
        self._n = int(data.size)

    # -------------------------------------------------------------- 写入 --
    def write(self, chunk) -> None:
        """chunk：float32 一维数组（一般是一帧，几十毫秒，体积很小）。"""
        n = int(chunk.size)
        if n == 0:
            return
        if self._disk:
            try:
                self._file.write(memoryview(chunk).cast("B"))
            except OSError as exc:
                log(f"[音频] 临时文件写入失败（{exc}），回退到内存缓冲")
                self._fallback_to_memory()
            else:
                self._n += n
                return
        need = self._n + n
        if need > self._cap:                      # 容器时长估少了才会走到，按 1.5 倍扩容
            np = self._np
            cap = max(need, int(self._cap * 1.5) + 16000)
            buf = np.empty(cap, dtype=np.float32)
            buf[: self._n] = self._buf[: self._n]
            self._buf = buf
            self._cap = cap
        self._buf[self._n:need] = chunk
        self._n = need

    # -------------------------------------------------------------- 收尾 --
    def finish(self):
        """返回解码结果：内存模式是 ndarray 视图，磁盘模式是只读 np.memmap。"""
        np = self._np
        if self._n == 0:
            if self._disk:
                self._close_disk()
                _remove_pcm_temp(self._path)
                self._path = None
            return np.zeros(0, dtype=np.float32)
        if self._disk:
            self._close_disk()
            return np.memmap(self._path, dtype=np.float32, mode="r", shape=(self._n,))
        return self._buf[: self._n]               # 视图，不复制

    def _close_disk(self) -> None:
        try:
            if self._file is not None:
                self._file.close()
        except OSError:
            pass
        self._file = None

    def discard(self) -> None:
        """解码中途抛异常时调用：丢掉半成品并删临时文件，别留在磁盘上。"""
        self._close_disk()
        _remove_pcm_temp(self._path)
        self._path = None
        self._n = 0


def release_audio(audio) -> None:
    """释放 load_audio_16k 占用的临时 PCM：**只试着删文件，绝不 close 映射**。

    为什么不能在这里 mm.close()：np.memmap 的底层映射一旦关掉，之前派生出的
    ndarray 视图仍指向已 munmap 的地址，再读就是 0xC0000005 访问违例——
    **不是可捕获的异常**，进程直接消失；而此刻文件往往已经删掉，现场一点痕迹都不留。
    映射本身在 memmap 对象被回收时由 numpy 自己关，不需要也不能手动干预。

    所以这里只尝试 unlink：Windows 上映射还开着时必然抛 WinError 32（正常现象），
    删不掉就留在 _PCM_TMP_FILES 里，交给 _cleanup_pcm_temps()
    （每次解码前 + 进程退出）在映射自然释放后补删。
    ⚠ 后来者请不要把 mm.close() 加回来。
    """
    import numpy as np

    if not isinstance(audio, np.memmap):
        return
    path = getattr(audio, "filename", None)
    _remove_pcm_temp(path)          # 删成功才注销登记；失败留给兜底重试


def _audio_seconds(container, stream) -> float:
    """尽量从元数据估出音轨时长（秒），估不出来返回 0（那就按未知长度处理，直接落盘）。"""
    try:
        if stream.duration and stream.time_base:
            return float(stream.duration * stream.time_base)
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        pass
    try:
        if container.duration:                    # 单位 1/1000000 秒（AV_TIME_BASE）
            return float(container.duration) / 1_000_000.0
    except (TypeError, ValueError, OverflowError):
        pass
    return 0.0


def load_audio_16k(media_path: Path):
    """
    用 PyAV 自行解码音轨 → 16kHz 单声道 float32 数组。

    为什么不直接用 faster-whisper 的 decode_audio：
      它内部调用 av.open(metadata_errors="ignore")，而 PyAV 新版删掉了该参数，
      会直接报 TypeError。这里自己解码可兼容任意 PyAV 版本，
      mp4/mkv 等容器里的音轨也能自动抽出（无需安装 ffmpeg）。

    内存：短音频写进预分配 float32 buffer（不再是「分片 + concatenate」的 3 倍峰值）；
          超过 PCM_MEM_MAX_SECONDS 的长音频落临时文件并用 np.memmap 返回，
          调用方须在 finally 里调用 release_audio() 清掉临时文件。
    """
    import av
    import numpy as np

    # 上一轮没删掉的临时 PCM：那时映射还没释放，现在（memmap 已被回收）补删一次。
    # 只影响磁盘上残留的 .f32，不改变本次解码行为。
    _cleanup_pcm_temps()

    with av.open(str(media_path)) as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            raise RuntimeError("文件里没有音频轨道")

        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        seconds = _audio_seconds(container, stream)
        limit = _pcm_mem_max_seconds()
        # 容器时长缺失（seconds<=0）时无法预估总大小，直接落盘，避免扩容时的翻倍峰值；
        # 用户用环境变量显式关掉落盘（limit=inf）时，才走可扩容的内存 buffer。
        use_disk = seconds > limit if seconds > 0 else limit != float("inf")
        # 预分配多留 2% + 5 秒，避免容器时长略短导致中途扩容
        capacity = int(seconds * 16000 * 1.02) + 16000 * 5
        sink = _PcmSink(capacity, use_disk=use_disk)

        def take(frames) -> None:
            if frames is None:
                return
            if not isinstance(frames, (list, tuple)):
                frames = [frames]
            for fr in frames:
                if fr is None:
                    continue
                block = fr.to_ndarray().reshape(-1)
                if block.dtype != np.float32:     # s16 → float32（与原实现同样的换算）
                    block = block.astype(np.float32) / 32768.0
                sink.write(block)

        try:
            for frame in container.decode(stream):
                take(resampler.resample(frame))
            take(resampler.resample(None))     # 冲出重采样器里残留的样本
        except av.error.FFmpegError:
            pass                               # 个别坏帧跳过，用已解出的部分继续
        except BaseException:
            sink.discard()                     # 其他异常（含 Ctrl+C）也不留临时文件
            raise

    return sink.finish()


def transcribe_one(model, media_path: Path, opts) -> "Result":
    """识别单个文件并生成同名 .srt，返回识别结果（含字幕列表，供网页面板预览）。"""
    out_dir = getattr(opts, "out_dir", None)
    if out_dir:
        out_dir = Path(str(out_dir))
        out_dir.mkdir(parents=True, exist_ok=True)   # 输出目录不存在就建，绝不因目录缺失失败
        out_srt = out_dir / (media_path.stem + ".srt")
    else:
        out_srt = media_path.with_suffix(".srt")
    if out_srt.exists() and not opts.overwrite:
        log(f"[跳过] 已存在：{out_srt.name}（加 --overwrite 可覆盖）")
        return Result(media_path, None, [], 0.0, 0.0, skipped=True)

    log(f"\n[识别] {media_path.name}  ({media_path.stat().st_size / 1e6:.1f} MB)")
    t0 = time.time()

    audio = load_audio_16k(media_path)
    try:
        return _transcribe_audio(model, media_path, opts, audio, out_srt, t0)
    finally:
        release_audio(audio)          # 长音频的临时 PCM 必须在这里清，任何 return/异常都要清
        # release_audio 只删文件、不 close 映射（原因见其注释），所以此刻文件还删不掉；
        # 丢掉这个唯一引用让 numpy 自己关映射，再补删一次 —— 正常路径下就能当场清干净。
        # 万一还有别处派生出的视图存活，这次 unlink 会安全失败，文件留在登记表里等兜底。
        del audio
        _cleanup_pcm_temps()


def _transcribe_audio(model, media_path: Path, opts, audio, out_srt: Path, t0: float) -> "Result":
    """识别主体。audio 由外部传入，便于统一清理临时文件。

    流程相比旧版有两处结构性变化：
      1) **先画像、后识别**：解码完立刻做音频分析，用它的停顿统计去配 VAD 参数；
      2) **先收齐、后断句**：词级时间戳全部收完再统一切分。旧版是按 whisper 的
         segment 逐段切，segment 边界常落在一句话中间，跨段的半句永远接不回来 ——
         这是"生硬切分"的一个隐蔽来源。
    """
    total = len(audio) / 16000.0
    if total < 0.3:
        log("[警告] 音频为空或过短，已跳过")
        return Result(media_path, None, [], total, time.time() - t0, skipped=True)
    log(f"  时长 {int(total // 60):02d}:{int(total % 60):02d}，开始识别…")

    # 每个文件独立推导参数：auto 字段在推导后会被写成具体数值，
    # 若不复制，批量处理第二个文件时就会被误判成"用户手动指定"。
    opts = argparse.Namespace(**vars(opts))

    # ---- 1) 音频画像：有声/静音分界、停顿分布，全部从这段音频自己算 ----
    profile = analyze_audio(audio)
    pre = derive_params(profile, [])
    vad_silence_ms = int(min(max(pre.gap * 1000 * 0.55, 200), 500))
    vad_pad_ms = int(min(max(pre.gap * 1000 * 0.75, 300), 600))
    log(f"  [画像] 有声占比 {profile.speech_ratio * 100:.0f}%，噪声底 {profile.noise_db:.0f} dB，"
        f"语音电平 {profile.speech_db:.0f} dB（信噪比 {profile.snr_db:.0f} dB），"
        f"切分阈 {profile.threshold_db:.0f} dB，"
        f"停顿 {len(profile.pauses)} 段；VAD 判静音 {vad_silence_ms}ms / 留白 {vad_pad_ms}ms")
    if profile.snr_db < MIN_SNR_DB:
        log(f"  [画像] 信噪比仅 {profile.snr_db:.1f} dB，判不出可信停顿 —— 放弃停顿切分，只按标点断句")
    # VAD 的三个参数跟着该音频的停顿尺度走，不再写死 300/300：
    #   · 判静音的时长 ≈ 句级停顿的一半；
    #   · 前后留白 ≈ 句级停顿的 0.75 倍 —— 这个值太小会把音频切成 1~2 秒的碎片，
    #     而 whisper 对超短片段**根本不写标点**（实测：留白 120ms 时整段无标点，
    #     留白 500ms 时恢复逗号句号），所以它不能省。
    vad_threshold = 0.5
    if profile.speech_db - profile.noise_db >= 12:      # 信噪比够高才敢让 VAD 更严一点
        vad_threshold = 0.45

    segments, info = model.transcribe(
        audio,
        language=opts.lang,              # zh：强制中文，避免误判成日文/英文
        task="transcribe",
        beam_size=opts.beam,
        best_of=opts.beam,
        patience=1.0,
        # 只做一次贪心解码，不走 [0.0, 0.2, … 1.0] 的温度回退梯子。
        # 为什么改：回退链是"某段 compression_ratio 不合格就换温度重解码"，而
        # condition_on_previous_text=True 会把一处偏差传染给后面几十段 —— 实测
        # 同一份 12:29 素材、同一份代码，一次跑 349s/260 条，另一次跑 1001s/262 条，
        # 累计 CPU 相差 2.9 倍，正文还出现了 灵溪→林熙 这类错字。也就是说这 5 级
        # 回退带来的是"耗时与结果都不稳定"，不是稳定的质量提升。
        # 复读风险由 compression_ratio_threshold + 下面 no_speech/对数概率阈值 + VAD 兜底。
        temperature=[0.0],
        vad_filter=opts.vad,                          # 静音检测：切掉长空白与噪声
        vad_parameters=dict(
            threshold=vad_threshold,                  # 由信噪比决定，不再固定 0.5
            min_speech_duration_ms=200,
            min_silence_duration_ms=vad_silence_ms,
            speech_pad_ms=vad_pad_ms,
        ),
        initial_prompt="以下是普通话的句子，请使用简体中文，并添加规范的标点符号。",
        # 必须继承上文：initial_prompt 只作用于**第一段**，把上下文关掉之后，
        # 后面的段落既不带"请加标点"的提示、也不会延续语气，实测 3 分钟素材
        # 标点从 24 个掉到 5 个、正文还少了 68 个字。重复/复读由下面的
        # temperature 回退 + compression_ratio_threshold 兜底，VAD 也切掉了静音段。
        condition_on_previous_text=bool(getattr(opts, "context", True)),
        word_timestamps=True,                         # 关键：词级时间戳，用于精准断句
        no_speech_threshold=0.6,
        compression_ratio_threshold=2.4,
        log_prob_threshold=-1.0,
    )

    total = float(getattr(info, "duration", 0.0) or 0.0) or total
    last_pct = -1
    # 防御式能力探测：pythonw 下 sys.stdout 可能被换成只实现了 write/flush 的假句柄，
    # 直接用 .isatty() 会 AttributeError（P-11）。
    _isatty = getattr(sys.stdout, "isatty", None)
    tty = bool(_isatty()) if callable(_isatty) else False

    # ---- 2) 收齐所有词（时间轴做单调化，修掉 VAD 前后留白造成的段间重叠）----
    items: list[Word] = []
    fallback: list[tuple] = []                        # 没有词级时间戳的段，走文字兜底
    prev_end = 0.0
    for seg in segments:                              # 这里才是真正的计算
        if CANCEL_EVENT is not None and CANCEL_EVENT.is_set():
            log("[取消] 已停止识别")
            return Result(media_path, None, [], total, time.time() - t0, skipped=True)
        words = getattr(seg, "words", None)
        if words:
            for w in words:
                text = str(getattr(w, "word", "") or "")
                if not normalize_text(text):
                    continue
                s, e = float(w.start), float(w.end)
                if s < prev_end:                       # 段间重叠：钳到上一词的结束点
                    s = prev_end
                if e < s + 0.02:
                    e = s + 0.02
                items.append(Word(text, s, e))
                prev_end = e
        else:
            fallback.append((float(seg.start), float(seg.end), seg.text))
        pct = int(min(100.0, seg.end / total * 100)) if total > 0 else 0
        if PROGRESS_HOOK is not None:
            try:
                PROGRESS_HOOK(pct, media_path)
            except Exception:
                pass
        elif tty:
            if pct != last_pct:
                bar = "#" * (pct // 4) + "-" * (25 - pct // 4)
                try:                                  # 句柄可能随时失效，画进度条不能影响识别
                    sys.stdout.write(f"\r  [{bar}] {pct:3d}%")
                    sys.stdout.flush()
                except Exception:
                    tty = False
        elif pct // 10 > last_pct // 10:
            log(f"  … {pct // 10 * 10}%")
        last_pct = pct

    if tty and PROGRESS_HOOK is None:
        try:
            sys.stdout.write("\r" + " " * 45 + "\r")
        except Exception:
            pass

    # ---- 3) 用整段音频的实测语速与停顿分布，定下这次的断句参数 ----
    auto_info = resolve_auto(opts, profile, items)
    p = opts.auto_params
    log(f"  [自适应] {p.brief()}")
    if auto_info.get("manual"):
        log(f"  [自适应] 以下参数由用户指定，未自动推导：{', '.join(auto_info['manual'])}")

    # 调参/复现用的离线快照：设了环境变量才落盘，正常使用不产生任何文件
    dbg = os.environ.get("WHISPER_DEBUG_ITEMS")
    if dbg:
        try:
            import json as _json

            with open(dbg, "w", encoding="utf-8") as fh:
                _json.dump(
                    {
                        "items": [[w.word, w.start, w.end] for w in items],
                        "pauses": [list(x) for x in profile.pauses],
                        "profile": {
                            "duration": profile.duration,
                            "speech_ratio": profile.speech_ratio,
                            "noise_db": profile.noise_db,
                            "speech_db": profile.speech_db,
                            "threshold_db": profile.threshold_db,
                            "snr_db": profile.snr_db,
                        },
                        "params": p.as_dict(),
                    },
                    fh,
                    ensure_ascii=False,
                )
            log(f"  [调试] 词级快照已写出：{dbg}")
        except Exception as exc:                       # 调试功能绝不能影响主流程
            log(f"  [调试] 快照写出失败（忽略）：{exc!r}")

    # ---- 4) 全局断句（跨 segment 的句子能接上）----
    pause_map = PauseMap(profile)
    ranges, pstart = segment_words(items, pause_map, p)
    all_cues: list[Cue] = cues_from_ranges(items, ranges, pstart)
    for start, end, text in fallback:                 # 极少数没有词级时间戳的段
        all_cues.extend(cues_from_text_span(start, end, text, opts))
    all_cues.sort(key=lambda c: (c.start, c.end))

    all_cues = merge_and_clean(all_cues, opts)
    all_cues = refine_timings(all_cues, opts, total)

    if not all_cues:
        log("[警告] 没识别到有效语音，已跳过（可试 --no-vad 或确认音轨有声音）")
        return Result(media_path, None, [], total, time.time() - t0, skipped=True)

    write_srt(all_cues, out_srt, opts)
    if opts.txt:
        write_txt(all_cues, out_srt.with_suffix(".txt"))

    elapsed = time.time() - t0
    log(f"[完成] {out_srt.name}：{len(all_cues)} 条字幕，耗时 {elapsed:.1f}s")
    return Result(media_path, out_srt, all_cues, total, elapsed, auto=auto_info)


def _auto_or_int(text: str):
    """参数既接受 auto（由音频自动推导），也接受具体整数（老用法/手动覆盖）。"""
    t = str(text).strip().lower()
    if t in ("", AUTO, "自动"):
        return AUTO
    return int(float(t))


def _auto_or_float(text: str):
    t = str(text).strip().lower()
    if t in ("", AUTO, "自动"):
        return AUTO
    return float(t)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="faster-whisper 中文语音转 SRT（CPU / 剪映专业版兼容）",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "断句参数默认全部为 auto：由音频自身的声音能量与停顿分布自动推导\n"
            "（有声/静音分界用 Otsu，换气/停顿分界用静音时长聚类，语速用词级时间戳实测）。\n"
            "需要固定值时可显式传数字，例如 --max-chars 18 --gap 0.6。"
        ),
    )
    p.add_argument("inputs", nargs="*", help="音视频文件或目录，可多个；不填则交互输入")
    p.add_argument("--model", default=DEFAULT_MODEL,
                   help=f"模型名（默认 {DEFAULT_MODEL}；可换 large-v3 / medium / small 提速）")
    p.add_argument("--lang", default="zh", help="语言代码，默认 zh（中文）")
    p.add_argument("--device", default="cpu", help="cpu（默认）或 cuda")
    p.add_argument("--compute-type", default="int8",
                   help="int8（CPU 默认，最省内存）/ float32 / float16（GPU 用）")
    p.add_argument("--threads", type=int, default=min(16, os.cpu_count() or 4),
                   help="CPU 线程数，默认 min(16, 核心数)")
    p.add_argument("--beam", type=int, default=5, help="beam_size，默认 5（越大越准越慢）")
    p.add_argument("--max-chars", type=_auto_or_int, default=AUTO,
                   help="单条字幕最大字数；默认 auto（该音频实测语速 × 目标在屏 3.2 秒，夹在 12~24）")
    p.add_argument("--max-line-chars", type=_auto_or_int, default=AUTO,
                   help="每行最大字数；默认 auto（单条上限 × 0.7，夹在 10~15）")
    p.add_argument("--gap", type=_auto_or_float, default=AUTO,
                   help="静音超过该秒数断句；默认 auto（该音频停顿分布的句间簇中心）")
    p.add_argument("--min-chars", type=_auto_or_int, default=AUTO,
                   help="单条最少字数；默认 auto")
    p.add_argument("--min-duration", type=_auto_or_float, default=AUTO,
                   help="单条最短显示时长（秒）；默认 auto")
    p.add_argument("--max-duration", type=_auto_or_float, default=AUTO,
                   help="单条最长时长（秒）；默认 auto")
    p.add_argument("--vad", dest="vad", action="store_true", default=True, help="开启静音检测（默认开）")
    p.add_argument("--no-vad", dest="vad", action="store_false", help="关闭静音检测")
    p.add_argument("--bom", dest="bom", action="store_true", default=True, help="SRT 带 BOM（默认开）")
    p.add_argument("--no-bom", dest="bom", action="store_false", help="SRT 不加 BOM")
    p.add_argument("--no-context", dest="context", action="store_false", default=True,
                   help="关闭跨段上下文继承\n默认开启：长音频后半段才有标点；关掉可快约 1.5 倍，但会丢标点")
    p.add_argument("--txt", action="store_true", help="额外输出同名 .txt")
    p.add_argument("--out-dir", default="", help="输出目录；默认与源文件同目录（不存在会自动创建）")
    p.add_argument("--overwrite", action="store_true", help="覆盖已存在的字幕文件")
    p.add_argument("--hf-mirror", dest="hf_mirror", action="store_true", default=True,
                   help="模型下载走 hf-mirror.com（默认开，国内更快）")
    p.add_argument("--no-hf-mirror", dest="hf_mirror", action="store_false",
                   help="模型下载走 huggingface.co 官方源")
    return p


def main() -> int:
    # Windows 控制台中文输出
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if os.name == "nt":
        os.system("")  # 打开 ANSI 颜色/清屏支持

    opts = build_parser().parse_args()

    cleanup_stale_pcm_temps(verbose=True)        # 收掉上次被强杀留下的临时 PCM

    log("=" * 70)
    log(" faster-whisper 中文 SRT 生成器 （CPU / 剪映专业版兼容）")
    log("=" * 70)

    # 下载源配置（必须在导入 faster-whisper 前生效）
    configure_hf_env(opts)

    raw = list(opts.inputs)
    if not raw:                                  # 交互模式：支持直接把文件拖进窗口
        if sys.stdin is None:                    # pythonw 下没有 stdin，input() 会直接抛错
            log("[错误] 没有传入文件路径，且当前没有可用控制台（pythonw 启动）。")
            log('       请改用：python srt_whisper.py "文件路径"，')
            log("       或把文件拖到 2_拖入文件生成字幕.bat，或打开桌面「中文语音转字幕」面板。")
            return 1
        log("请把 mp3/mp4 文件（或所在文件夹）拖到本窗口，然后回车：")
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt, OSError):
            return 1
        if not line:
            log("没有输入路径，退出。")
            return 1
        raw = [line]

    files = collect_inputs(raw)
    if not files:
        log("没有找到可识别的音视频文件（支持 mp3/mp4/wav/m4a/mkv 等）。")
        return 1

    log(f"待处理 {len(files)} 个文件：")
    for f in files:
        log(f"  · {f}")

    try:
        model = load_model(opts.model, opts)
    except Exception as exc:
        log(f"[错误] {exc}")
        return 2

    total_cues = 0
    failed: list[str] = []
    for f in files:
        try:
            res = transcribe_one(model, f, opts)
            total_cues += res.count
        except KeyboardInterrupt:
            log("\n[中断] 用户取消。")
            return 130
        except Exception as exc:
            log(f"[失败] {f.name}：{exc}")
            failed.append(f.name)

    log("\n" + "=" * 70)
    log(f" 全部结束：成功 {len(files) - len(failed)} 个，字幕共 {total_cues} 条")
    if failed:
        log(" 失败：" + "、".join(failed))
    log(" SRT 已生成在源文件同目录，可直接拖进剪映专业版使用。")
    log("=" * 70)
    return 0 if not failed else 3


if __name__ == "__main__":
    raise SystemExit(main())
