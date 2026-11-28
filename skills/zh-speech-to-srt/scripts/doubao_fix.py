"""字幕纠错：把 whisper 听错的同音字、人名、歌名，交给豆包大模型只改字，时间轴一律不动。

为什么只做"改字"这件事
--------------------
whisper 负责"听"，它听不出"林夕"还是"灵溪"——这两个词发音完全一样，
任何语音识别都会错。但大模型"认识"林夕是谁，这是它擅长的。

所以分工是：
    本地 whisper  →  出文字 + 时间轴（音频不出本机）
    豆包大模型    →  只指出"哪个字错了、该改成什么"（不看音频）

时间轴由本地生成，豆包碰不到，因此不可能把对齐搞坏。

用法
----
    python doubao_fix.py 字幕.srt                 # 纠错，输出 字幕.纠错.srt
    python doubao_fix.py 字幕.srt --apply         # 直接覆盖原文件（自动备份）
    python doubao_fix.py 字幕.srt --dry-run       # 只显示会发什么，不联网、不花钱
    python doubao_fix.py --clear-cache            # 清本地缓存（响应缓存 + 临时解压目录）

Key 的存放位置（重要）
--------------------
    权威位置：%LOCALAPPDATA%\\SubtitleFix\\config.json 的 "api_key" 字段
    这个位置永远是第一优先级，界面里改 Key 只改这里，改完立刻生效。

    兼容的旧位置（只读，优先级更低）：
        环境变量 ARK_API_KEY
        程序同级的 ark_key.txt
        用户主目录的 .ark_key.txt
        程序同级 config.json 的 "ark_api_key"

    以前的 bug：旧文件优先级比界面保存的位置高，于是旧的错 Key 永远压住新的，
    界面里改了也没用。现在 config.json 排第一，这个坑被堵死了。
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import html as htmllib
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

# ---------------------------------------------------------------- 配置

ARK_URL = "https://ark.cn-beijing.volces.com/api/v3/chat/completions"
ARK_MODELS_URL = "https://ark.cn-beijing.volces.com/api/v3/models"

# 方舟的模型名必须带版本尾巴，例如 doubao-seed-2-1-lite-260915。
# 定价页上写的 doubao-seed-2.1-lite 只是展示名，直接拿去调接口会 404。
# 这里只给一个"族名"，真实 ID 由 resolve_model() 现查，不写死版本号。
DEFAULT_MODEL = "doubao-seed-2-1-lite-260915"

# 元 / 百万 token：(输入, 输出)。改价只改这里，界面会自动跟着算。
# 键写成族名即可，带日期尾巴的 ID 会按前缀自动对上来。
PRICE_TABLE = {
    "doubao-seed-2-1-lite": (0.80, 2.70),
    "doubao-seed-2-1-turbo": (3.00, 15.00),
    "doubao-seed-2-1-pro": (6.00, 30.00),
    "doubao-seed-2-0-lite": (0.60, 3.60),
    "doubao-seed-2-0-mini": (0.20, 2.00),
}
FALLBACK_PRICE = (0.80, 2.70)

# 一次请求发多少条字幕。分批的目的：
#   ① 进度条能按批推进，速度是真的，不是猜的；
#   ② 单次响应短，不容易被 max_tokens 截断；
#   ③ 某一批失败不影响其他批，可以单独重试。
BATCH_CUES = 60
MAX_TOKENS = 4000

# PyInstaller 打包后 __file__ 指向临时解压目录，必须用 exe 自己所在的目录，
# 否则用户放在 exe 旁边的 ark_key.txt 永远读不到。
if getattr(sys, "frozen", False):
    HERE = Path(sys.executable).resolve().parent
else:
    HERE = Path(__file__).resolve().parent

# 时间轴形如 00:01:23,456
TS_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})")


class Cue:
    """一条字幕。只存起止时间与文本，文本可含换行（最多两行）。"""

    __slots__ = ("start", "end", "text")

    def __init__(self, start: float, end: float, text: str) -> None:
        self.start = float(start)
        self.end = float(end)
        self.text = text

    def __repr__(self) -> str:
        return f"Cue({self.start:.2f}, {self.end:.2f}, {self.text!r})"


class AuthError(RuntimeError):
    """Key 无效／无权限。界面收到这个直接弹 Key 编辑框，而不是让用户干瞪眼。"""


class ModelNotFound(RuntimeError):
    """模型名不对。方舟要求带版本尾巴，写错就 404。"""


class ModelNotOpen(RuntimeError):
    """名字是对的，但这个账号没开通这个模型。也是 404，但两回事。"""


def _norm(s: str) -> str:
    """把 doubao-seed-2.1-lite-260915 和 doubao_seed_2_1_lite 归成同一串。"""
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def clean_key(k: str) -> str:
    """去掉 Key 里所有空白。控制台复制经常带首尾空格，甚至中间夹换行。"""
    return re.sub(r"\s+", "", k or "")


class Cancelled(RuntimeError):
    """用户主动取消。"""


# ---------------------------------------------------------------- 路径

def data_dir() -> Path:
    """放配置和缓存的地方。exe 在桌面，不能把缓存写到桌面上去。

    设了 SUBTITLE_FIX_HOME 就用它（跑测试时用，别碰真配置）。
    """
    override = os.environ.get("SUBTITLE_FIX_HOME", "").strip()
    if override:
        d = Path(override)
        d.mkdir(parents=True, exist_ok=True)
        return d
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    d = (Path(base) / "SubtitleFix") if base else (Path.home() / ".subtitle_fix")
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_file() -> Path:
    return data_dir() / "config.json"


def cache_dir() -> Path:
    d = data_dir() / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------- 读写 SRT


def _to_sec(h: str, m: str, s: str, ms: str) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def _fmt_ts(sec: float) -> str:
    if sec < 0:
        sec = 0.0
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def read_srt(path: Path) -> list[Cue]:
    """读 SRT。兼容 BOM、CRLF、多行文本；格式异常的块直接跳过，不抛错。"""
    # newline="" 关掉 Python 的自动换行转换，否则 \r\r\n 在读进来的瞬间
    # 就被摊成两个 \n，后面再怎么补救都晚了。
    raw = path.read_text(encoding="utf-8-sig", newline="")
    # 统一换行：SRT 正文里不该出现 \r，直接删掉最稳。
    raw = raw.replace("\r", "")
    cues: list[Cue] = []
    for block in re.split(r"\r?\n\r?\n", raw.strip()):
        lines = [x for x in block.splitlines() if x.strip()]
        if len(lines) < 3:
            continue
        m = TS_RE.search(lines[1])
        if not m:
            continue
        g = m.groups()
        cues.append(Cue(_to_sec(*g[:4]), _to_sec(*g[4:]), "\n".join(lines[2:])))
    return cues


def write_srt(cues: list[Cue], path: Path) -> None:
    """写 SRT。UTF-8 带 BOM，剪映认这个。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    out = []
    for i, c in enumerate(cues, 1):
        # read_srt 里把 \r 全删了、正文换行是裸 \n；这里写回 SRT 必须转回 \r\n，
        # 否则多行字幕会混入裸 LF，剪映可能不认（实测抓出 137 处）。
        text = c.text.replace("\n", "\r\n")
        out.append(f"{i}\r\n{_fmt_ts(c.start)} --> {_fmt_ts(c.end)}\r\n{text}\r\n")
    path.write_text("\r\n".join(out), encoding="utf-8-sig", newline="")


# ---------------------------------------------------------------- Key 管理


def _mask(key: str) -> str:
    k = (key or "").strip()
    if len(k) <= 12:
        return "****"
    return f"{k[:6]}…{k[-4:]}"


def _read_key_file(f: Path) -> str | None:
    try:
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                return line
    except OSError:
        pass
    return None


def _read_config() -> dict:
    f = config_file()
    if not f.exists():
        return {}
    try:
        obj = json.loads(f.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def key_info() -> dict:
    """当前生效的 Key 来自哪里。用来解释"为什么我改了还是报错"。"""
    cfg = _read_config()
    k = (cfg.get("api_key") or "").strip()
    if k:
        return {"key": k, "masked": _mask(k), "source": "程序设置",
                "path": str(config_file()), "editable": True}

    env = os.environ.get("ARK_API_KEY", "").strip()
    if env:
        return {"key": env, "masked": _mask(env),
                "source": "环境变量 ARK_API_KEY", "path": "", "editable": False}

    for f, label in ((HERE / "ark_key.txt", "程序目录 ark_key.txt"),
                     (Path.home() / ".ark_key.txt", "主目录 .ark_key.txt")):
        v = _read_key_file(f)
        if v:
            return {"key": v, "masked": _mask(v), "source": label,
                    "path": str(f), "editable": True}

    f = HERE / "config.json"
    if f.exists():
        try:
            v = (json.loads(f.read_text(encoding="utf-8")).get("ark_api_key") or "").strip()
            if v:
                return {"key": v, "masked": _mask(v), "source": "程序目录 config.json",
                        "path": str(f), "editable": True}
        except Exception:
            pass

    return {"key": "", "masked": "", "source": "未设置", "path": "", "editable": True}


def load_key() -> str | None:
    """按优先级找 Key。config.json 排第一，保证界面里改过的 Key 一定生效。"""
    return key_info()["key"] or None


# 老版本配置里存过的短名。方舟不认这种写法，读出来时顺手换掉，
# 免得界面上还挂着那个必然 404 的名字。真名仍以账号返回为准。
MODEL_ALIASES = {
    "doubaoseed21lite": DEFAULT_MODEL,
    "doubaoseed21turbo": "doubao-seed-2-1-turbo-260628",
    "doubaoseed21pro": "doubao-seed-2-1-pro-260915",
}


def load_model() -> str:
    raw = (_read_config().get("model") or "").strip() or DEFAULT_MODEL
    return MODEL_ALIASES.get(_norm(raw), raw)


def set_key(key: str, model: str | None = None) -> Path:
    """保存 Key（空字符串＝清除已保存的 Key）。返回配置文件路径。

    只写自己的配置文件，不去碰可能存在的 ark_key.txt —— 那些是用户自己的文件，
    而且配置文件优先级最高，已经能压住它们。
    """
    cfg = _read_config()
    k = clean_key(key)
    if k:
        cfg["api_key"] = k
    else:
        cfg.pop("api_key", None)
    if model:
        cfg["model"] = model.strip()
    f = config_file()
    f.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return f


# ---------------------------------------------------------------- 缓存

def _cache_key(prompt: str, model: str) -> str:
    h = hashlib.sha256((model + "\x00" + prompt).encode("utf-8")).hexdigest()
    return h[:32]


def cache_get(prompt: str, model: str) -> dict | None:
    f = cache_dir() / f"{_cache_key(prompt, model)}.json"
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return None


def cache_put(prompt: str, model: str, content: str, usage: dict) -> None:
    f = cache_dir() / f"{_cache_key(prompt, model)}.json"
    try:
        f.write_text(json.dumps({"model": model, "content": content, "usage": usage,
                                 "ts": time.time()}, ensure_ascii=False),
                     encoding="utf-8")
    except OSError:
        pass


def cache_stats() -> dict:
    files, size = 0, 0
    for f in cache_dir().glob("*.json"):
        try:
            size += f.stat().st_size
            files += 1
        except OSError:
            pass
    return {"files": files, "bytes": size}


def clear_cache() -> dict:
    """清缓存。两样东西：① 已缓存的模型响应；② 打包程序每次运行留下的临时解压目录。

    不碰 Key —— 那是配置，不是缓存。要改 Key 用"修改 API Key"。
    """
    d = cache_dir()
    files, size = 0, 0
    for f in d.glob("*.json"):
        try:
            size += f.stat().st_size
            f.unlink()
            files += 1
        except OSError:
            pass

    # onefile 的 exe 每次启动会把自身解压到 %TEMP%\_MEIxxxx，
    # 正常退出会删，被强杀就留下了；跑很多次能堆到几百 MB。
    cur = getattr(sys, "_MEIPASS", None)
    mei = 0
    try:
        for p in Path(tempfile.gettempdir()).glob("_MEI*"):
            if not p.is_dir() or (cur and os.path.normcase(str(p)) == os.path.normcase(cur)):
                continue
            try:
                shutil.rmtree(p)
                mei += 1
            except OSError:
                pass
    except OSError:
        pass

    return {"files": files, "bytes": size, "mei_dirs": mei}


# ---------------------------------------------------------------- 价格

def price_of(model: str) -> tuple[float, float]:
    """带版本尾巴的 ID（doubao-seed-2-1-lite-260915）按族名对价，不用逐版本登记。"""
    if model in PRICE_TABLE:
        return PRICE_TABLE[model]
    n = _norm(model)
    if n:
        for fam, price in PRICE_TABLE.items():
            fn = _norm(fam)
            if fn and n.startswith(fn):
                return price
    return FALLBACK_PRICE


def cost_of(usage: dict, model: str = DEFAULT_MODEL) -> float:
    """按 token 用量算钱。单价见 PRICE_TABLE（元/百万 token）。"""
    pin, pout = price_of(model)
    tin = float(usage.get("prompt_tokens") or 0)
    tout = float(usage.get("completion_tokens") or 0)
    return tin / 1e6 * pin + tout / 1e6 * pout


def fmt_money(v: float) -> str:
    if v <= 0:
        return "¥0"
    if v < 0.0001:
        return "<¥0.0001"
    if v < 0.01:
        return f"¥{v:.4f}"
    return f"¥{v:.3f}"


def estimate_usage(prompt: str, content: str) -> dict:
    """接口没回 usage 时的兜底估算。中文约 1 字 ≈ 0.6 token，这里取保守的 1/1.6。"""
    return {
        "prompt_tokens": max(1, int(len(prompt) / 1.6)),
        "completion_tokens": max(1, int(len(content) / 1.6)),
        "estimated": True,
    }


# ---------------------------------------------------------------- 提示词


def build_prompt_items(items: list[tuple[int, str]]) -> str:
    """items 是 (全局序号, 正文)。序号用全文的，模型返回的序号直接能对回原文件。"""
    body = []
    for idx, text in items:
        body.append(f"{idx}|{text.replace(chr(10), ' ')}")
    numbered = "\n".join(body)

    scope = ""
    if items:
        scope = (f"\n注意：这只是全文的第 {items[0][0]}~{items[-1][0]} 条，"
                 f"序号保持原样，不要重新编号。\n")

    return f"""你是中文口播稿的校对员。下面是一段字幕，每行格式是「序号|正文」。
{scope}
这些文字来自语音识别，存在**同音字错误**，尤其是人名、歌名、片名、专有名词。

任务：只找出听错字的地方，输出修改清单。

规则（务必遵守）：
1. 只改同音字/近音字造成的人名、歌名、片名、专有名词错误；不改变语序、不删句、不增句、不改断句、不改标点习惯。
2. 每条修改写成"把 from 换成 to"，from 必须在对应序号的原文里**原样出现**。
3. **书名号加错也要一起改**：如果一个人名/专名被误加了《》，就把 from 写成带书名号的完整形式（如 "《灵溪》"），to 写成正确的不带书名号的形式（如 "林夕"）。但真正的作品名（歌名、书名、片名）保留《》。
   **特别注意**：「作词」「作曲」「编曲」「演唱」「歌手」「演员」「导演」后面跟的是**人名**，绝对不能加书名号——看到「作词《某某》」「作曲《某某》」这种，就把《》摘掉，写成「作词 某某」。
4. 把握不大就不要改。宁可漏改，绝不能改错——改错比不改更糟。
5. 只输出 JSON，不要解释、不要 markdown 代码块。
6. why 写一句最短的话（不超过 15 字），不要展开解释。理由不是给你写论文。

输出格式：
{{"fixes":[{{"i":5,"from":"灵溪","to":"林夕","why":"《富士山下》作词人是林夕"}}]}}

没有需要修改的，输出：
{{"fixes":[]}}

字幕正文：
{numbered}
"""


def build_prompt(cues: list[Cue]) -> str:
    """兼容旧调用：把整份字幕拼成提示词。"""
    return build_prompt_items([(i + 1, c.text) for i, c in enumerate(cues)])


# ---------------------------------------------------------------- 调用 API


def request_ark(api_key: str, prompt: str, model: str = DEFAULT_MODEL,
                timeout: int = 180, max_tokens: int = MAX_TOKENS,
                retries: int = 2) -> dict:
    """调豆包。返回 {"content", "usage", "elapsed", "retries"}。

    网络抖动自动重试（最多 retries 次）；401/403 立刻抛 AuthError，不重试。
    """
    if not (api_key or "").strip():
        raise AuthError("没有 API Key")

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "thinking": {"type": "disabled"},   # 这个任务不需要推理链，关掉更快更省
        "temperature": 0.0,                 # 确定性，同一份字幕两次结果一致
        "max_tokens": max_tokens,
    }
    data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    last: Exception | None = None
    t0 = time.time()
    for attempt in range(retries + 1):
        req = urllib.request.Request(
            ARK_URL, data=data_bytes,
            headers={"Authorization": f"Bearer {clean_key(api_key)}",
                     "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:400]
            if exc.code in (401, 403):
                # 服务端对"长得就不像 Key"和"Key 是真的但失效"给的是两句话，
                # 分开说，用户才知道是去改 Key 还是去重新复制一遍。
                low = detail.lower()
                if "format is incorrect" in low or "格式" in detail:
                    tail = (
                        "这个字符串不像方舟的 API Key。真正的 Key 很长：\n"
                        "  · 新版以「ark」开头\n"
                        "  · 旧版是一长串字符（32 位上下）\n"
                        "常见原因：只选中了一半就复制；或者复制成了「资源 ID」「项目 ID」。\n\n"
                        "正确做法：方舟控制台 →「API Key 管理」→ 点那行 Key 右边的复制按钮。\n"
                        "注意控制台的复制有时会带首尾空格，粘进来后程序会自动去掉。"
                    )
                elif exc.code == 403:
                    tail = ("Key 本身能识别，但没有调用这个模型的权限。\n\n"
                            "请到方舟控制台确认这个模型已「开通」，或换一个已开通的。")
                else:
                    tail = "请点「修改 API Key」重新填一次。"
                raise AuthError(
                    f"Key 验证没通过（HTTP {exc.code}）。\n\n"
                    f"服务端原话：{detail}\n\n{tail}"
                ) from exc
            if exc.code == 404:
                # 同样是 404，但"名字写错了"和"你没开通"要分开说，
                # 不然用户会一直改名字，改到崩溃也没用。
                if "ModelNotOpen" in detail or "has not activated" in detail:
                    raise ModelNotOpen(
                        f"这个模型你账号还没开通：{model}\n\n"
                        f"服务端原话：{detail}"
                    ) from exc
                raise ModelNotFound(
                    f"模型名不对（HTTP 404）：{model}\n\n"
                    f"服务端原话：{detail}"
                ) from exc
            if exc.code == 429 or exc.code >= 500:
                last = RuntimeError(f"接口临时不可用（HTTP {exc.code}）：{detail}")
                if attempt < retries:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise last from exc
            raise RuntimeError(f"接口返回 HTTP {exc.code}：{detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            last = RuntimeError(f"连不上方舟接口（检查网络）：{reason}")
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise last from exc
    else:  # pragma: no cover - 循环必然 break 或 raise
        raise last or RuntimeError("请求失败")

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as exc:
        raise RuntimeError(f"接口返回格式不对：{json.dumps(data, ensure_ascii=False)[:400]}") from exc

    usage = data.get("usage") or {}
    if not usage.get("prompt_tokens") and not usage.get("completion_tokens"):
        usage = estimate_usage(prompt, content)

    return {"content": content, "usage": usage,
            "elapsed": time.time() - t0, "retries": attempt}


def call_ark(api_key: str, prompt: str, model: str = DEFAULT_MODEL,
             timeout: int = 180) -> str:
    """兼容旧调用：只要文本。"""
    return request_ark(api_key, prompt, model, timeout=timeout)["content"]


# ---------------------------------------------------------------- 找模型名

_MODEL_LIST_CACHE: dict[str, list[str]] = {}


def list_models(api_key: str, timeout: int = 15, use_cache: bool = True) -> list[str]:
    """问方舟：这个账号能用的模型都有哪些。查不到就返回空表，绝不抛异常。

    有了这张表，就不必再去猜版本尾巴是哪一天。
    成功的结果在本次运行内缓存，失败不缓存（网络抖一下不该记一辈子）。
    """
    if not (api_key or "").strip():
        return []
    ck = hashlib.sha256(clean_key(api_key).encode("utf-8")).hexdigest()[:16]
    if use_cache and ck in _MODEL_LIST_CACHE:
        return _MODEL_LIST_CACHE[ck]

    req = urllib.request.Request(
        ARK_MODELS_URL,
        headers={"Authorization": f"Bearer {clean_key(api_key)}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []

    # 返回结构各家不一，这里把常见的几种都认一遍
    rows = None
    if isinstance(data, list):
        rows = data
    else:
        for k in ("data", "models", "items", "result"):
            if isinstance(data.get(k), list):
                rows = data[k]
                break
    if rows is None:
        return []

    out: list[str] = []
    for r in rows:
        if isinstance(r, str):
            out.append(r)
        elif isinstance(r, dict):
            for k in ("id", "model", "name", "model_id"):
                v = r.get(k)
                if isinstance(v, str) and v.strip():
                    out.append(v.strip())
                    break
    if out:
        _MODEL_LIST_CACHE[ck] = out
    return out


def _rank_match(cand: str, want: str) -> tuple:
    """越像 want 排越前：完全一致 > 同族（带版本尾巴）> 只能算近似。"""
    nc, nw = _norm(cand), _norm(want)
    if nc == nw:
        return (0, len(nc), cand)
    if nw and nc.startswith(nw):
        return (1, len(nc), cand)     # 同族带尾巴，尾巴越长版本越新
    if nw and nw.startswith(nc):
        return (2, -len(nc), cand)
    return (3, len(nc), cand)


def resolve_model(api_key: str, wanted: str = "", *, timeout: int = 15) -> str:
    """把用户写的模型名（可能是展示名、可能少个版本号）换成账号里真能用的那个。

    查得到就返回真名；查不到就把原样返回，让调用方照旧去试（并报 404）。
    """
    want = (wanted or "").strip() or DEFAULT_MODEL
    ids = list_models(api_key, timeout=timeout)
    if not ids:
        return want
    if want in ids:
        return want

    # 先在同族里找
    ranked = sorted(ids, key=lambda c: _rank_match(c, want))
    best = ranked[0]
    if _rank_match(best, want)[0] <= 2:
        return best

    # 同族一个都没有，就退一步：找账号里名字带 lite 的豆包，别让用户彻底卡死
    for kw in ("lite", "mini", "turbo", "pro"):
        pool = [c for c in ids if kw in _norm(c) and "doubao" in _norm(c)]
        if pool:
            pool.sort(key=lambda c: (len(_norm(c)), c))
            return pool[-1]
    return want


def verify_key(api_key: str, model: str = DEFAULT_MODEL, timeout: int = 20,
               autofix: bool = True) -> dict:
    """花一次极小的请求确认 Key 到底能不能用。约 30 token，成本可忽略。

    好处：错在 Key 还是错在模型名，当场分清，不用等跑完 260 条才发现。
    autofix=True 时，模型名不对会自动去账号里查正确的名字并重试一次。
    """
    t0 = time.time()
    model = (model or "").strip() or DEFAULT_MODEL
    fixed_from = None

    try:
        r = request_ark(api_key, "回复一个字：好", model, timeout=timeout, max_tokens=4, retries=0)
    except ModelNotOpen as exc:
        # 名字是对的，账号没开通。这时候去改名只会越改越乱，直接给开通指引。
        return {"ok": False, "kind": "not_open", "model": model,
                "msg": (f"模型名是对的，但这个账号还没开通它。\n\n"
                        f"当前模型：{model}\n\n"
                        f"去方舟控制台 →「模型广场」→ 找到这个模型 → 点「开通」。\n"
                        f"开通本身不收费，按实际用量付费。开通后回来再点一次验证。"),
                "elapsed": time.time() - t0}
    except ModelNotFound:
        if not autofix:
            return {"ok": False, "kind": "model", "model": model,
                    "msg": f"模型名不对：{model}", "elapsed": time.time() - t0}
        real = resolve_model(api_key, model, timeout=timeout)
        if not real or real == model:
            return {"ok": False, "kind": "model", "model": model,
                    "msg": (f"模型名不对：{model}\n\n"
                            f"我查了你账号里的模型列表也没找到相近的。\n"
                            f"请到方舟控制台「模型广场」看准确名字（一般带 -260915 这类尾巴）。"),
                    "elapsed": time.time() - t0}
        fixed_from = model
        model = real
        try:
            r = request_ark(api_key, "回复一个字：好", model, timeout=timeout, max_tokens=4, retries=0)
        except ModelNotOpen:
            return {"ok": False, "kind": "not_open", "model": model,
                    "msg": (f"换成 {model} 后名字对了，但这个账号还没开通它。\n\n"
                            f"去方舟控制台 →「模型广场」→ 找到 {model} → 点「开通」。"),
                    "elapsed": time.time() - t0}
        except Exception as exc:
            return {"ok": False, "kind": "other", "model": model,
                    "msg": f"换成 {model} 后仍然失败：{exc}", "elapsed": time.time() - t0}
    except AuthError as exc:
        return {"ok": False, "kind": "auth", "model": model,
                "msg": str(exc), "elapsed": time.time() - t0}
    except Exception as exc:
        return {"ok": False, "kind": "other", "model": model,
                "msg": str(exc), "elapsed": time.time() - t0}

    return {"ok": True, "kind": "ok", "msg": (r["content"] or "").strip()[:20],
            "model": model, "fixed_from": fixed_from,
            "elapsed": r["elapsed"], "usage": r["usage"]}


def parse_fixes(text: str) -> list[dict]:
    """从模型输出里抠出 JSON。模型有时会套 ```json 代码块，一并容忍。"""
    s = (text or "").strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    try:
        obj = json.loads(s)
    except json.JSONDecodeError:
        i, j = s.find("{"), s.rfind("}")
        if i < 0 or j <= i:
            raise RuntimeError(f"模型没返回 JSON：{(text or '')[:300]}")
        obj = json.loads(s[i: j + 1])
    fixes = obj.get("fixes", [])
    return fixes if isinstance(fixes, list) else []


# ---------------------------------------------------------------- 应用补丁

# 身份词：作词/作曲/编曲等，后面跟的是人名。书名号被摘掉后常与名字粘连
# （如「作曲《择日生》」→ 摘书名号 →「作曲泽日生」），apply_fixes 里据此补空格。
_ROLE_WORDS = re.compile(r"(作词|作曲|编曲|演唱|歌手|演员|导演|兼制|监制|制片|作词人|作曲人)")


def apply_fixes(cues: list[Cue], fixes: list[dict],
                max_delta: int = 3) -> tuple[int, list[str]]:
    """把补丁打到字幕上。返回 (成功条数, 被跳过的原因列表)。

    校验很严：
      · 序号必须在范围内
      · from 必须能在该条文本的某一行里原样找到
      · 改动前后字数差不超过 max_delta（默认 3，防止模型趁机改写整句；
        照原稿校对那一遍要允许补漏字，传 8）
    注意：补丁结构里根本没有时间字段，所以时间轴物理上改不到。
    """
    applied = 0
    skipped: list[str] = []
    for fx in fixes:
        try:
            idx = int(fx["i"]) - 1
            frm = str(fx["from"])
            to = str(fx["to"])
        except (KeyError, TypeError, ValueError):
            skipped.append(f"格式不全，跳过：{fx}")
            continue

        if not (0 <= idx < len(cues)):
            skipped.append(f"序号越界 {fx.get('i')}，跳过")
            continue
        if not frm or frm == to:
            continue
        if abs(len(to) - len(frm)) > max_delta:
            skipped.append(f"「{frm}」→「{to}」字数差太大，疑为改写，跳过")
            continue

        cue = cues[idx]
        lines = cue.text.split("\n")
        hit = False
        for k, line in enumerate(lines):
            pos = line.find(frm)
            if pos < 0:
                continue
            # 书名号摘除后，身份词常与名字粘连（「作曲《择日生》」→「作曲泽日生」）。
            # 若被替换的原文带书名号、且前面紧邻身份词（作曲/作词/编曲…），替换时补一个空格，
            # 得到「作曲 泽日生」。这样就不用在 strip 阶段用宽泛正则补空格，避免误伤「作曲比赛」。
            prefix = line[:pos]
            if frm.startswith("《") and not to.startswith("《"):
                m = _ROLE_WORDS.search(prefix)
                if m and m.end() == len(prefix):
                    to = " " + to
            lines[k] = line.replace(frm, to, 1)
            hit = True
            break
        if not hit:
            skipped.append(f"第 {idx + 1} 条里找不到「{frm}」，跳过")
            continue

        cue.text = "\n".join(lines)
        applied += 1
    return applied, skipped


# 标点分两类处理，规则来自用户（「尾句不加标点、句中可加标点」）：
#   ① 句末型标点 —— 一律删掉（原位换空格）：句号、问号、感叹号、分号、冒号、
#      省略号、破折号、间隔号，以及对应的半角 . ; : ! ?。不管出现在行尾还是行中，
#      这类标点都代表「一句话说完/语气终结」，字幕里不需要。
#   ② 停顿型标点（逗号、顿号 ，、 ,）—— 只保留「一行文字中间」的，即真正夹在
#      两个字符之间的句中停顿（如「雪落应飞，山不可疑」）；凡落在「一行末尾」的
#      逗号/顿号（字幕被拆成多行后，半句话断在逗号上的尾巴）一律删掉，避免行尾
#      挂着一串逗号。用户明确确认：行尾逗号也删。
# 书名号《》〈〉保留——真正的歌名/书名要留着；错加在人名上的《》由模型在
# 纠错时（规则3）输出 from="《灵溪》" to="林夕" 摘掉。
_STRIP_END_PUNCT = re.compile(r"[。；：？！…—·\.;:!?]+")

# 行尾（一行文字末尾）的停顿标点：逗号/顿号。这些是半句话被拆行后甩在结尾的
# 尾巴，不参与「句中停顿」语义，删掉。逐行处理后用它剥掉每行行尾的停顿标点。
_TRAILING_PAUSE = re.compile(r"[，、,]+$")

# 包裹型符号：引号、括号。原稿里用「」括台词、用（）补注，照原稿校对时模型容易
# 连引号一起抄进字幕。字幕里这些符号没有意义（也不影响读音），一律去掉；
# 《》〈〉是例外——真歌名/书名要留着，只去掉错加在人名上的（那由模型改）。
_STRIP_WRAP = re.compile(r"[「」『』“”‘’\"'（）()【】\[\]]")


def strip_punctuation(cues: list[Cue]) -> int:
    """按「句末去标点、句中留停顿」规则清洗字幕。返回改动的条数。

    删句末型标点（。；：？！… 及半角等价，行尾或行中都删），原位换空格；
    逗号/顿号只保留一行文字中间（句中停顿），行尾的逗号/顿号一并删掉；
    书名号《》〈〉保留。这是确定性规则，用代码做比让模型做可靠得多
    （模型会漏、会错、还会乱加书名号）。

    身份词后的空格在 apply_fixes 阶段已精准补好（书名号摘除处），这里不再用
    宽泛正则补空格，以免误伤「作曲比赛」「编曲上」这类「身份词+普通词」。
    """
    changed = 0
    for cue in cues:
        new = _STRIP_END_PUNCT.sub(" ", _STRIP_WRAP.sub(" ", cue.text))
        # 逐行：先剥掉行尾的停顿标点（逗号/顿号），再压缩连续空格、去行首行尾空格
        lines = []
        for line in new.split("\n"):
            line = _TRAILING_PAUSE.sub("", line)
            lines.append(" ".join(line.split()))
        new = "\n".join(lines).strip()
        if new != cue.text:
            cue.text = new
            changed += 1
    return changed


# ---------------------------------------------------------------- 主流程


def polish_cues(
    cues: list[Cue],
    api_key: str,
    *,
    model: str = DEFAULT_MODEL,
    batch_size: int = BATCH_CUES,
    on_event=None,
    should_stop=None,
    use_cache: bool = True,
) -> dict:
    """分批纠错，每批完成回调一次进度。返回汇总结果（含 token 用量与花费）。

    on_event 收到 dict：
        {"stage": "batch", "done": 已处理条数, "total": 总条数,
         "batch": 第几批, "batches": 总批数,
         "elapsed": 秒, "cost": 累计花费, "cached": 本批是否命中缓存}
    """
    total = len(cues)
    if total == 0:
        raise RuntimeError("没有可处理的内容")

    # 模型名先跟账号对齐一次。否则用户跳过"验证"直接点开始，
    # 会跑到第 3 批才因 404 炸掉，前面白花钱。
    real = resolve_model(api_key, model, timeout=8)
    if real:
        model = real

    batch_size = max(1, int(batch_size))
    batches = math.ceil(total / batch_size)
    t0 = time.time()

    usage_sum = {"prompt_tokens": 0, "completion_tokens": 0}
    estimated_any = False
    all_fixes: list[dict] = []
    cached_batches = 0

    for bi in range(batches):
        if should_stop and should_stop():
            raise Cancelled("已取消")

        a = bi * batch_size
        b = min(total, a + batch_size)
        items = [(i + 1, cues[i].text) for i in range(a, b)]
        prompt = build_prompt_items(items)

        if on_event:
            on_event({"stage": "calling", "done": a, "total": total,
                      "batch": bi + 1, "batches": batches,
                      "elapsed": time.time() - t0,
                      "cost": cost_of(usage_sum, model)})

        hit = cache_get(prompt, model) if use_cache else None
        if hit:
            raw = hit.get("content", "")
            usage = hit.get("usage") or estimate_usage(prompt, raw)
            cached_batches += 1
        else:
            r = request_ark(api_key, prompt, model)
            raw, usage = r["content"], r["usage"]
            if use_cache:
                cache_put(prompt, model, raw, usage)

        if usage.get("estimated"):
            estimated_any = True
        usage_sum["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
        usage_sum["completion_tokens"] += int(usage.get("completion_tokens") or 0)

        try:
            all_fixes.extend(parse_fixes(raw))
        except Exception:
            # 某一批返回的不是 JSON，不拖垮整体：跳过这批，继续下一批
            pass

        if on_event:
            on_event({"stage": "batch", "done": b, "total": total,
                      "batch": bi + 1, "batches": batches,
                      "elapsed": time.time() - t0,
                      "cost": cost_of(usage_sum, model),
                      "cached": bool(hit)})

    applied, skipped = apply_fixes(cues, all_fixes)
    return {
        "cues": total,
        "batches": batches,
        "fixes": all_fixes,
        "applied": applied,
        "skipped": skipped,
        "usage": usage_sum,
        "cost": cost_of(usage_sum, model),
        "cost_estimated": estimated_any,
        "cached_batches": cached_batches,
        "model": model,
        "elapsed": time.time() - t0,
    }


def default_out_path(srt_path: Path) -> Path:
    return srt_path.with_name(srt_path.stem + ".纠错" + srt_path.suffix)


def polish_file(
    srt_path: Path,
    *,
    apply: bool = False,
    dry_run: bool = False,
    model: str = DEFAULT_MODEL,
    out_path: Path | None = None,
    on_event=None,
) -> dict:
    """纠错入口。返回结果摘要，供界面显示。"""
    srt_path = Path(srt_path)
    if not srt_path.exists():
        raise FileNotFoundError(f"找不到文件：{srt_path}")

    cues = read_srt(srt_path)
    if not cues:
        raise RuntimeError(f"{srt_path.name} 里没有解析出任何字幕条目")

    prompt = build_prompt(cues)

    if dry_run:
        return {
            "ok": True, "dry_run": True, "cues": len(cues),
            "prompt_chars": len(prompt), "prompt": prompt,
            "applied": 0, "skipped": [], "changes": [],
            "cost": 0.0, "usage": {}, "out": None,
        }

    key = load_key()
    if not key:
        raise AuthError("没有找到 API Key。请点「修改 API Key」填一个。")

    res = polish_cues(cues, key, model=model, on_event=on_event)

    changes = [{"i": fx.get("i"), "from": fx.get("from"),
                "to": fx.get("to"), "why": fx.get("why", "")}
               for fx in res["fixes"]]

    if out_path is None:
        if apply:
            backup = srt_path.with_suffix(srt_path.suffix + ".bak")
            shutil.copy2(srt_path, backup)
            out_path = srt_path
        else:
            out_path = default_out_path(srt_path)

    out_path = Path(out_path)
    # 纠错完成后，去掉所有标点（原位换空格），书名号保留。这是确定性后处理，
    # 放在 write 之前，保证落盘的字幕就是"无标点、空格隔开"的形态。
    stripped = strip_punctuation(cues)
    write_srt(cues, out_path)

    return {
        "ok": True, "dry_run": False, "cues": res["cues"],
        "prompt_chars": len(prompt), "applied": res["applied"],
        "skipped": res["skipped"], "changes": changes,
        "stripped": stripped,
        "cost": res["cost"], "usage": res["usage"],
        "elapsed": res["elapsed"], "out": str(out_path),
    }


# ---------------------------------------------------------------- 原稿校对
# 第一遍（polish_cues）只看字幕上下文猜错字，人名/专名还可能有系统性偏差。
# 用户手上有「原版文稿」时，它才是唯一权威——这一遍的活儿就是把字幕逐条校到
# 与原稿逐字一致。仍然只改文字：补丁结构里没有时间字段，时间轴物理上碰不到。

REF_EXTS = (".txt", ".md", ".markdown", ".docx")
REF_BATCH_CUES = 32                     # 每批发给模型的字幕条数
REF_MAX_WINDOW = 7000                   # 单次喂进去的原稿字符上限（控 token）
REF_MIN_CHARS = 50                      # 原稿有效字数低于这个就当没读到东西

_PLAIN_RE = re.compile(r"[^0-9A-Za-z\u3400-\u4dbf\u4e00-\u9fff]+")
_SRT_META = re.compile(r"^\s*(?:\d+\s*$|[\d:,.>\-\s]{12,}$)")


def _plain(s: str) -> str:
    """只留汉字/字母/数字：比对时把标点、空格、换行全抹掉。"""
    return _PLAIN_RE.sub("", s or "")


def _decode_text(raw: bytes) -> str:
    """原稿可能是 UTF-8 也可能是 GBK（记事本另存的），逐个试。"""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def _docx_text(raw: bytes) -> str:
    """从 .docx 里抠正文。只为读原稿，不引第三方库：段落按 </w:p> 断行、去标签。"""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    xml = re.sub(r"</w:p\s*>", "\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", " ", xml)
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    return htmllib.unescape(xml)


def _strip_srt_meta(text: str) -> str:
    """原稿本身是 .srt 时，把序号行和时间轴行去掉，只留正文。"""
    keep = []
    for line in text.split("\n"):
        s = line.strip()
        if not s or _SRT_META.match(s) or " --> " in s:
            continue
        keep.append(s)
    return "\n".join(keep)


def read_reference(path) -> str:
    """读原稿，返回清洗过的纯文本。读不出东西就抛错，让调用方降级跳过。"""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"找不到原稿：{p}")
    raw = p.read_bytes()
    suffix = p.suffix.lower()
    if suffix == ".docx":
        text = _docx_text(raw)
    elif suffix == ".doc":
        raise RuntimeError("不支持 .doc（老格式），请另存为 .docx 或 .txt")
    else:
        text = _decode_text(raw)
    if suffix in (".srt", ".vtt"):
        text = _strip_srt_meta(text)

    # 全角空格、零宽、BOM 一并清掉；每行压成一个空格，空行丢掉——窗口是按
    # 字符比例切的，多余空白只会让比例算歪。
    text = (text.replace("\r", "")
                .replace("\u3000", " ")
                .replace("\ufeff", "")
                .replace("\u200b", ""))
    lines = [" ".join(x.split()) for x in text.split("\n")]
    text = "\n".join(x for x in lines if x)
    if len(_plain(text)) < REF_MIN_CHARS:
        raise RuntimeError(f"{p.name} 里没有读到足够的正文（{len(_plain(text))} 字）")
    return text


def _grams(s: str, n: int = 4) -> set:
    s = _plain(s)
    if len(s) < n:
        return {s} if s else set()
    return {s[i:i + n] for i in range(len(s) - n + 1)}


def content_overlap(sample: str, ref_text: str) -> float:
    """字幕和原稿有多少重合（4-gram 覆盖率）。

    一个文件夹里常有几份稿子（不同视频的），选错了比不校对更糟。用这个比例
    判断"这份稿子说的是不是这段话"：同一个视频的稿子一般 ≥0.6，毫不相干的
    接近 0。
    """
    a = _grams(sample)
    if not a:
        return 0.0
    return len(a & _grams(ref_text)) / len(a)


def find_reference(folder, prefer_stem: str = "", sample: str = "") -> "Path | None":
    """在文件夹里找原稿：同名优先 → 内容最贴合 → .txt>.md>.docx → 最新。

    给了 sample（字幕正文）就按内容选：文件夹里有几份稿子时，只有重合度够高
    的那份才会被选中，都不像就返回 None（宁可不校对，也不能照错的稿子改）。
    不带 .srt：本工具的输出就是 .srt，混进来会把"上次的成品"当原稿用。
    """
    d = Path(folder)
    if d.is_file():
        return d if d.suffix.lower() in REF_EXTS or d.suffix.lower() in (".srt", ".vtt") else None
    if not d.is_dir():
        return None
    order = {".txt": 0, ".md": 1, ".markdown": 2, ".docx": 3}
    cands = []
    try:
        for p in d.iterdir():
            if not p.is_file():
                continue
            if p.suffix.lower() not in order:
                continue
            if ".纠错" in p.name or "字幕" in p.name:   # 自己产出的副本不收
                continue
            try:
                mtime = p.stat().st_mtime
            except OSError:
                mtime = 0.0
            cands.append((order[p.suffix.lower()], -mtime, p.name, p))
    except OSError:
        return None
    if not cands:
        return None
    if prefer_stem:
        for _, _, _, p in cands:
            if p.stem == prefer_stem:
                return p
    if sample:
        best, best_score = None, 0.0
        for _, _, _, p in cands:
            try:
                score = content_overlap(sample, read_reference(p))
            except Exception:
                continue
            if score > best_score:
                best, best_score = p, score
        if best is not None and best_score >= 0.15:
            return best
        return None
    cands.sort()
    return cands[0][3]


def _ref_slice(ref_text: str, lo: float, hi: float, pad: float = 0.18) -> str:
    """按比例从原稿里切一段，前后留余量。

    字幕与原文是同一段话、顺序一致，只是被断句切成了一堆短行，所以「第 a~b 条
    字幕」大致就落在原文的第 lo~hi 比例处。多给一点余量，让模型自己找对应句，
    比精确对齐更抗断句差异。
    """
    n = len(ref_text)
    if n == 0:
        return ""
    span = max(hi - lo, 0.02)
    lo = max(0.0, lo - span * pad)
    hi = min(1.0, hi + span * pad)
    a, b = int(lo * n), int(hi * n)
    if a > 0:
        nl = ref_text.find("\n", a)
        if 0 <= nl - a <= 120:
            a = nl + 1
    if b < n:
        nl = ref_text.rfind("\n", max(0, b - 120), b)
        if nl > a:
            b = nl
        else:
            nl = ref_text.find("\n", b)
            if 0 <= nl - b <= 120:
                b = nl
    if b - a < 240:                      # 太窄就补宽，免得切掉刚好要用的那句
        a, b = max(0, a - 240), min(n, b + 240)
    if b - a > REF_MAX_WINDOW:
        b = a + REF_MAX_WINDOW
    return ref_text[a:b]


def build_reference_prompt(items: list[tuple[int, str]], ref_chunk: str) -> str:
    """items 是 (全局序号, 正文)，ref_chunk 是这批判对用的原稿片段。"""
    body = []
    for idx, text in items:
        body.append(f"{idx}|{text.replace(chr(10), ' ')}")
    numbered = "\n".join(body)
    scope = ""
    if items:
        scope = (f"\n这一批是全文第 {items[0][0]}~{items[-1][0]} 条，序号保持原样，"
                 f"不要重新编号。\n")
    return f"""你在给一条中文口播视频的字幕做「照原稿校对」。字幕是语音识别出来的，
和下面的原稿说的是同一段话，但识别结果会有同音字错、漏字、多字、断词错位。原稿是唯一权威。
{scope}
【原稿（同一段，前后可能多几句）】
{ref_chunk}

【识别出的字幕（序号|正文）】
{numbered}

任务：把字幕逐条校到与原稿逐字一致。

规则（务必遵守）：
1. 只改字词；原稿里没有的内容不要加，字幕里多出来的字删掉，漏掉的补上。
2. 不改时间轴、不改条目数量、不合并、不拆分，每条仍然是原来的序号。
3. 个别字不对 → 用 from/to，from 必须是该条正文里**原样出现**的连续片段，to 是替换后的文字。
4. 整条几乎全错或错位严重 → 用 line 给整条新正文（取自原稿对应那一句），不要换行、不要带标点。
5. 原稿里找不到对应句子时，这一条保持原样、不要输出；把握不大就不要改。
6. 只输出 JSON，不要解释、不要 markdown 代码块。why 一句最短的话（≤15 字）。

输出格式：
{{"fixes":[{{"i":12,"from":"灵溪","to":"林夕","why":"原稿作林夕"}}],"lines":[{{"i":30,"text":"整条正确的正文"}}]}}

没有需要改的，输出：
{{"fixes":[],"lines":[]}}
"""


def parse_ref_output(text: str) -> tuple[list[dict], list[dict]]:
    """解析原稿校对的返回，得到 (fixes, lines)。格式不对就抛，由调用方按批跳过。"""
    s = (text or "").strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    try:
        obj = json.loads(s)
    except json.JSONDecodeError:
        i, j = s.find("{"), s.rfind("}")
        if i < 0 or j <= i:
            raise RuntimeError(f"模型没返回 JSON：{(text or '')[:300]}")
        obj = json.loads(s[i: j + 1])
    fixes = obj.get("fixes") or []
    lines = obj.get("lines") or []
    return (fixes if isinstance(fixes, list) else [],
            lines if isinstance(lines, list) else [])


def _coverage(needle: str, hay: str) -> float:
    """needle 有多大比例能作为连续片段在原稿里找到（用最长公共子串近似）。"""
    if not needle:
        return 0.0
    if not hay:
        return 0.0
    if needle in hay:
        return 1.0
    m = difflib.SequenceMatcher(None, needle, hay, autojunk=False)
    blk = m.find_longest_match(0, len(needle), 0, len(hay))
    return blk.size / len(needle)


def apply_lines(cues: list[Cue], lines: list[dict], window: str = "") -> tuple[int, list[str]]:
    """整行替换。防线比 apply_fixes 更硬：新正文必须在原稿里找得到（覆盖率≥0.8）。"""
    applied, skipped = 0, []
    window_plain = _plain(window)
    for item in lines:
        try:
            idx = int(item["i"]) - 1
            new = str(item.get("text") or "").strip()
        except (KeyError, TypeError, ValueError):
            skipped.append(f"格式不全，跳过：{item}")
            continue
        new = " ".join(new.split())
        if not (0 <= idx < len(cues)):
            skipped.append(f"序号越界 {item.get('i')}，跳过")
            continue
        if not new:
            skipped.append(f"第 {idx + 1} 条整行内容为空，跳过")
            continue
        old_plain = _plain(cues[idx].text)
        new_plain = _plain(new)
        if old_plain and not (0.3 <= len(new_plain) / len(old_plain) <= 3.0):
            skipped.append(f"第 {idx + 1} 条长度差太大，疑为改写，跳过")
            continue
        if window_plain and _coverage(new_plain, window_plain) < 0.8:
            skipped.append(f"第 {idx + 1} 条新正文在原稿里找不到，跳过")
            continue
        cues[idx].text = new
        applied += 1
    return applied, skipped


def proofread_cues(
    cues: list[Cue],
    ref_text: str,
    api_key: str,
    *,
    model: str = DEFAULT_MODEL,
    batch_size: int = REF_BATCH_CUES,
    on_event=None,
    should_stop=None,
    use_cache: bool = True,
) -> dict:
    """按原稿逐批校对。返回结构与 polish_cues 对齐，外加 lines/chunks。"""
    total = len(cues)
    if total == 0:
        raise RuntimeError("没有可处理的内容")
    ref_text = (ref_text or "").strip()
    if len(_plain(ref_text)) < REF_MIN_CHARS:
        raise RuntimeError("原稿内容太少，无法用于校对")

    real = resolve_model(api_key, model, timeout=8)
    if real:
        model = real

    batch_size = max(1, int(batch_size))
    batches = math.ceil(total / batch_size)
    t0 = time.time()

    looks = [_plain(c.text) or " " for c in cues]
    cum = [0]
    for s in looks:
        cum.append(cum[-1] + len(s))
    grand = max(1, cum[-1])
    ref_len = max(1, len(ref_text))

    usage_sum = {"prompt_tokens": 0, "completion_tokens": 0}
    estimated_any = False
    cached_batches = 0
    all_fixes: list[dict] = []
    all_lines: list[dict] = []
    windows: list[tuple[int, int, str]] = []      # (起始序号, 结束序号, 原文窗口)

    for bi in range(batches):
        if should_stop and should_stop():
            raise Cancelled("已取消")
        a = bi * batch_size
        b = min(total, a + batch_size)
        chunk = _ref_slice(ref_text, cum[a] / grand, cum[b] / grand)
        items = [(i + 1, cues[i].text) for i in range(a, b)]
        prompt = build_reference_prompt(items, chunk)
        windows.append((a, b, chunk))

        if on_event:
            on_event({"stage": "calling", "done": a, "total": total,
                      "batch": bi + 1, "batches": batches,
                      "elapsed": time.time() - t0,
                      "cost": cost_of(usage_sum, model)})

        hit = cache_get(prompt, model) if use_cache else None
        if hit:
            raw = hit.get("content", "")
            usage = hit.get("usage") or estimate_usage(prompt, raw)
            cached_batches += 1
        else:
            r = request_ark(api_key, prompt, model)
            raw, usage = r["content"], r["usage"]
            if use_cache:
                cache_put(prompt, model, raw, usage)

        if usage.get("estimated"):
            estimated_any = True
        usage_sum["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
        usage_sum["completion_tokens"] += int(usage.get("completion_tokens") or 0)

        try:
            fx, ln = parse_ref_output(raw)
            all_fixes.extend(fx)
            all_lines.extend(ln)
        except Exception:
            pass                      # 某批返回不是 JSON，跳过这批，不拖垮整体

        if on_event:
            on_event({"stage": "batch", "done": b, "total": total,
                      "batch": bi + 1, "batches": batches,
                      "elapsed": time.time() - t0,
                      "cost": cost_of(usage_sum, model),
                      "cached": bool(hit)})

    applied, lines_applied, skipped = 0, 0, []
    # 整行替换按「批」判：每行只认它那一批的原文窗口，避免跨批串味
    for a, b, chunk in windows:
        part = [x for x in all_fixes
                if isinstance(x, dict) and a + 1 <= _safe_idx(x.get("i")) <= b]
        if part:
            got, skip = apply_fixes(cues, part, max_delta=8)
            applied += got
            skipped.extend(skip)
        wl = [x for x in all_lines
              if isinstance(x, dict) and a + 1 <= _safe_idx(x.get("i")) <= b]
        if wl:
            got, skip = apply_lines(cues, wl, chunk)
            lines_applied += got
            skipped.extend(skip)

    return {
        "cues": total,
        "batches": batches,
        "fixes": all_fixes,
        "lines": all_lines,
        "applied": applied,
        "lines_applied": lines_applied,
        "skipped": skipped,
        "usage": usage_sum,
        "cost": cost_of(usage_sum, model),
        "cost_estimated": estimated_any,
        "cached_batches": cached_batches,
        "model": model,
        "elapsed": time.time() - t0,
    }


def _safe_idx(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return -1


def proofread_file(
    srt_path: Path,
    ref_path: Path,
    *,
    out_path: Path | None = None,
    model: str = DEFAULT_MODEL,
    on_event=None,
    should_stop=None,
) -> dict:
    """一次完整的「读字幕 → 按原稿校对 → 去标点 → 写回」流程，供命令行/独立调用。"""
    srt_path = Path(srt_path)
    cues = read_srt(srt_path)
    if not cues:
        raise RuntimeError(f"{srt_path.name} 里没有解析出任何字幕条目")
    key = load_key()
    if not key:
        raise AuthError("没有找到 API Key。请先配一个。")
    ref_text = read_reference(ref_path)
    res = proofread_cues(cues, ref_text, key, model=model,
                         on_event=on_event, should_stop=should_stop)
    strip_punctuation(cues)
    target = Path(out_path) if out_path else srt_path
    tmp = target.with_name(target.name + ".tmp")
    write_srt(cues, tmp)
    os.replace(tmp, target)
    res["out"] = str(target)
    res["ref"] = str(ref_path)
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="用豆包大模型纠正字幕里的同音错字（不动时间轴）")
    ap.add_argument("srt", nargs="?", help="要纠错的 .srt 文件")
    ap.add_argument("--apply", action="store_true", help="直接覆盖原文件（自动备份 .bak）")
    ap.add_argument("--dry-run", action="store_true", help="只显示会发什么，不联网不花钱")
    ap.add_argument("--model", default=None, help=f"方舟模型名，默认 {DEFAULT_MODEL}")
    ap.add_argument("-o", "--out", help="输出路径")
    ap.add_argument("--no-cache", action="store_true", help="不使用本地响应缓存")
    ap.add_argument("--clear-cache", action="store_true", help="清掉本地缓存后退出")
    ap.add_argument("--set-key", help="保存 API Key 到程序设置（会覆盖旧的）")
    args = ap.parse_args(argv)

    if args.clear_cache:
        r = clear_cache()
        print(f"已清缓存：{r['files']} 个文件 / {r['bytes'] / 1024:.1f} KB，"
              f"临时目录 {r['mei_dirs']} 个")
        return 0

    if args.set_key:
        f = set_key(args.set_key, args.model)
        print(f"已保存 Key（{_mask(args.set_key)}）→ {f}")
        return 0

    if not args.srt:
        ap.print_help()
        return 2

    def _ev(e: dict) -> None:
        if e["stage"] == "batch":
            print(f"  第 {e['batch']}/{e['batches']} 批完成：{e['done']}/{e['total']} 条，"
                  f"{e['elapsed']:.1f}s，累计 {fmt_money(e['cost'])}")

    try:
        res = polish_file(
            Path(args.srt),
            apply=args.apply,
            dry_run=args.dry_run,
            model=args.model or load_model(),
            out_path=Path(args.out) if args.out else None,
            on_event=None if args.dry_run else _ev,
        )
    except Exception as exc:
        print(f"[失败] {exc}", file=sys.stderr)
        return 1

    if res["dry_run"]:
        print(f"共 {res['cues']} 条，提示词 {res['prompt_chars']} 字。以下是会发给豆包的内容：\n")
        print(res["prompt"][:1500])
        print("\n（--dry-run 不联网，去掉这个参数才会真的调用）")
        return 0

    print(f"共 {res['cues']} 条，模型建议修改 {len(res['changes'])} 处，实际应用 {res['applied']} 处")
    for c in res["changes"]:
        print(f"  第 {c['i']} 条：{c['from']} → {c['to']}    {c['why']}")
    if res["skipped"]:
        print("\n跳过：")
        for s in res["skipped"]:
            print(f"  · {s}")
    u = res.get("usage") or {}
    print(f"\n花费 {fmt_money(res['cost'])}（输入 {u.get('prompt_tokens', 0)} tok / "
          f"输出 {u.get('completion_tokens', 0)} tok，用时 {res.get('elapsed', 0):.1f}s）")
    print(f"已写入：{res['out']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
