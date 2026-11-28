#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""评论区四维意图聚类、痛点关键词加权、选题生成与 MCP stdio 引擎。"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

INTENT_RULES = [
    ("催更需求", ["求", "下一期", "催更", "能不能", "出一期", "链接", "源码", "怎么买", "安装包", "脚本", "网盘", "上架"]),
    ("吐槽痛点", ["报错", "失败", "太贵", "卡顿", "听不清", "声音小", "杂音", "底噪", "慢", "复杂", "麻烦", "不行", "闪退", "踩坑"]),
    ("求助提问", ["怎么", "如何", "请问", "为什么", "为啥", "哪里", "在哪", "适合", "支持吗", "mac", "Mac", "Windows", "?", "？"]),
    ("夸赞高光", ["牛", "实用", "收藏", "三连", "清晰", "救命", "太强", "干货", "丝滑", "好听", "省时间"]),
]

STOPWORDS = {
    "这个", "那个", "还是", "就是", "可以", "什么", "怎么", "为什么", "一下", "我们", "你们", "大家",
    "感觉", "觉得", "真的", "非常", "有点", "已经", "没有", "不是", "一个", "请问", "有没有", "谢谢",
}

TOKEN_RE = re.compile(r"[A-Za-z0-9_\-]{2,}|[\u4e00-\u9fff]{2,5}")


def parse_comments_payload(raw_text: str, ext: str = ".txt") -> list[dict[str, Any]]:
    ext = ext.lower()
    items: list[dict[str, Any]] = []
    if ext == ".json":
        obj = json.loads(raw_text)
        rows = obj if isinstance(obj, list) else obj.get("comments", obj.get("items", []))
        for r in rows:
            if isinstance(r, str):
                items.append({"text": r.strip(), "likes": 1})
            elif isinstance(r, dict):
                txt = str(r.get("text") or r.get("content") or r.get("comment") or "").strip()
                likes = int(r.get("likes") or r.get("like") or r.get("digg_count") or 1)
                if txt:
                    items.append({"text": txt, "likes": max(0, likes)})
        return items

    if ext == ".csv":
        reader = csv.DictReader(io.StringIO(raw_text))
        if reader.fieldnames:
            for r in reader:
                txt = ""
                likes = 1
                for k, v in r.items():
                    kl = (k or "").lower()
                    if any(w in kl for w in ("text", "content", "comment", "评论", "内容")):
                        if v:
                            txt = str(v).strip()
                    elif any(w in kl for w in ("like", "digg", "赞", "热度")):
                        if v and re.search(r"\d+", str(v)):
                            likes = int(re.search(r"\d+", str(v)).group(0))
                if not txt:
                    vals = [str(v).strip() for v in r.values() if v]
                    txt = max(vals, key=len, default="")
                if txt:
                    items.append({"text": txt, "likes": max(0, likes)})
            return items

    for raw in raw_text.splitlines():
        ln = raw.strip()
        if not ln:
            continue
        likes = 1
        m = re.match(r"^\[(\d+)\s*赞?\]\s*(.+)$", ln)
        if m:
            likes = int(m.group(1))
            ln = m.group(2).strip()
        items.append({"text": ln, "likes": likes})
    return items


def classify_intent(text: str) -> str:
    for intent, kws in INTENT_RULES:
        if any(k in text for k in kws):
            return intent
    return "一般讨论"


def extract_keywords(text: str) -> list[str]:
    out = []
    for tok in TOKEN_RE.findall(text):
        if tok in STOPWORDS or len(tok) < 2:
            continue
        out.append(tok)
    return out


def analyze_comments(items: list[dict[str, Any]], top_n: int = 10) -> dict[str, Any]:
    if not items:
        raise ValueError("评论为空，无法分析")

    intent_counts: Counter[str] = Counter()
    intent_samples: dict[str, list[dict[str, Any]]] = defaultdict(list)
    kw_weights: Counter[str] = Counter()
    kw_examples: dict[str, str] = {}

    for it in items:
        txt = it["text"]
        likes = int(it.get("likes", 1))
        weight = 1.0 + math.log1p(max(0, likes))
        intent = classify_intent(txt)
        intent_counts[intent] += 1
        intent_samples[intent].append({"text": txt, "likes": likes, "weight": round(weight, 2)})

        # 提问/吐槽/催更类对选题价值赋予更高加权
        topic_mult = 1.6 if intent in ("求助提问", "吐槽痛点", "催更需求") else 0.7
        for kw in set(extract_keywords(txt)):
            kw_weights[kw] += weight * topic_mult
            if kw not in kw_examples or likes > 0:
                kw_examples.setdefault(kw, txt[:90])

    for k in intent_samples:
        intent_samples[k].sort(key=lambda x: x["likes"], reverse=True)

    topics: list[dict[str, Any]] = []
    seen_kw: list[str] = []
    for kw, score in kw_weights.most_common(30):
        if any(kw in prev or prev in kw for prev in seen_kw):
            continue
        seen_kw.append(kw)
        ex = kw_examples.get(kw, "")
        topics.append({
            "keyword": kw,
            "heat_score": round(score, 2),
            "suggested_title": f"评论区呼声最高！彻底解决「{kw}」的离线实战方案",
            "hook_3s": f"很多人问「{kw}」总是踩坑，其实 1 分钟就能离线一次搞定！",
            "sample_comment": ex,
        })
        if len(topics) >= top_n:
            break

    top_ask = (intent_samples.get("求助提问") or intent_samples.get("催更需求") or [{"text": "大家关心的问题"}])[0]["text"][:40]
    pinned_reply = (
        f"感谢大家反馈！看到很多朋友关心「{top_ask}…」，"
        f"高频问题和对应离线工具清单我已经整理好了，下期直接出实操拆解，欢迎评论区继续留言！"
    )

    return {
        "total_comments": len(items),
        "intent_distribution": dict(intent_counts),
        "top_pain_keywords": [{"keyword": t["keyword"], "score": t["heat_score"]} for t in topics],
        "recommended_topics": topics,
        "pinned_reply_template": pinned_reply,
        "high_value_quotes": {k: v[:3] for k, v in intent_samples.items()},
    }


def format_markdown(res: dict[str, Any]) -> str:
    lines = [
        f"# 评论区痛点洞察与下期选题报告（共 {res['total_comments']} 条）",
        "",
        "## 一、四维意图分布",
    ]
    for k, v in res["intent_distribution"].items():
        pct = round(v / max(1, res["total_comments"]) * 100.0, 1)
        lines.append(f"- **{k}**：{v} 条（{pct}%）")

    lines.extend(["", "## 二、Top 下期爆款选题与 3 秒开头 Hook"])
    for idx, t in enumerate(res["recommended_topics"], 1):
        lines.extend([
            f"### {idx}. {t['suggested_title']}（热度分 {t['heat_score']}）",
            f"- **痛点核心词**：`{t['keyword']}`",
            f"- **建议前 3 秒 Hook**：{t['hook_3s']}",
            f"- **代表原评论**：> {t['sample_comment']}",
            "",
        ])

    lines.extend([
        "## 三、评论区置顶高转化回复模板",
        f"> {res['pinned_reply_template']}",
    ])
    return "\n".join(lines)


def _mcp_response(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def run_mcp_server() -> int:
    tools = [
        {
            "name": "analyze_comments",
            "description": "离线分析导出的 CSV/JSON/TXT 评论区数据，输出意图分布、痛点聚类与 Top-N 下期选题。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "评论文件绝对或相对路径（与 raw_text 二选一）"},
                    "raw_text": {"type": "string", "description": "直接传入的评论文本（按行一条）"},
                    "top_n": {"type": "integer", "default": 10},
                },
            },
        }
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
                "serverInfo": {"name": "bili-comment-insight", "version": "1.0.0"},
            })
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = _mcp_response(req_id, {"tools": tools})
        elif method == "tools/call":
            tname = params.get("name")
            args = params.get("arguments") or {}
            try:
                if tname != "analyze_comments":
                    raise ValueError(f"未知工具: {tname}")
                if args.get("raw_text"):
                    items = parse_comments_payload(str(args["raw_text"]), ".txt")
                else:
                    fp = Path(args["file_path"])
                    items = parse_comments_payload(fp.read_text(encoding="utf-8", errors="replace"), fp.suffix)
                data = analyze_comments(items, int(args.get("top_n", 10)))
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
    parser = argparse.ArgumentParser(description="评论区用户痛点聚类与选题挖掘引擎")
    parser.add_argument("--check", action="store_true", help="输出运行环境自检 JSON")
    parser.add_argument("--mcp", action="store_true", help="以 MCP stdio 服务模式启动")
    sub = parser.add_subparsers(dest="cmd")

    p_ana = sub.add_parser("analyze", help="分析评论文件或文本")
    p_ana.add_argument("input", nargs="?", default="", help="评论文件路径（.csv/.json/.txt）")
    p_ana.add_argument("--text", default="", help="直接传入评论文本（可用 \\n 分行）")
    p_ana.add_argument("--top", type=int, default=10, help="生成 Top-N 选题，默认 10")
    p_ana.add_argument("--json", action="store_true", help="输出 JSON")
    p_ana.add_argument("-o", "--output", help="保存 Markdown 报告路径")

    args = parser.parse_args()
    if args.check:
        print(json.dumps({
            "ok": True,
            "python": sys.version.split()[0],
            "supported_formats": [".csv", ".json", ".txt"],
        }, ensure_ascii=False, indent=2))
        return 0

    if args.mcp:
        return run_mcp_server()

    if args.cmd == "analyze":
        if args.text:
            items = parse_comments_payload(args.text.replace("\\n", "\n"), ".txt")
        elif args.input:
            fp = Path(args.input)
            if not fp.is_file():
                raise FileNotFoundError(f"找不到评论文件: {fp}")
            items = parse_comments_payload(fp.read_text(encoding="utf-8", errors="replace"), fp.suffix)
        else:
            raise SystemExit("请提供评论文件路径或 --text 参数")

        res = analyze_comments(items, args.top)
        md = format_markdown(res)
        if args.output:
            Path(args.output).write_text(md, encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else md)
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
