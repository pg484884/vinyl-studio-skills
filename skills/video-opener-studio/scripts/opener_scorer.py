#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""爆款短视频 3 秒开场诊断与 5 步复刻分镜模板生成器（纯 Python 标准库）。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

OPENER_PATTERNS = [
    ("反常识冲突", [r"千万别", r"别再", r"其实.*错了", r"90%的人", r"真相", r"越.*越", r"竟然", r"居然"]),
    ("痛点直击", [r"为什么你", r"总是", r"卡顿", r"没流量", r"白忙", r"亏了", r"踩坑", r"掉粉"]),
    ("数字结果承诺", [r"\d+\s*(?:分钟|秒|步|个|招|倍|%|万|块|元)", r"只需", r"一键", r"直接"]),
    ("悬念提问", [r"[？?]", r"到底", r"凭什么", r"怎么做到", r"为什么"]),
    ("对比反差", [r"以前.*现在", r"月薪", r"普通人.*高手", r"别人.*你", r"花了.*只花"]),
    ("权威背书", [r"实测", r"亲测", r"拆解了\d+", r"业内", r"老剪辑", r"源码"]),
    ("紧急避坑", [r"避坑", r"警惕", r"小心", r"立刻", r"马上", r"再不.*就"]),
    ("情绪共鸣", [r"太难了", r"崩溃", r"终于", r"救命", r"绝了", r"熬夜"]),
]

BAD_OPENERS = [
    ("寒暄客套", r"^(?:哈喽|hello|hi|嗨)?\s*(?:大家好|各位好|家人们好|朋友们好|观众朋友们)", -28, "前 1.5 秒严禁寒暄问好，直接抛冲突结论或痛点问题"),
    ("自我介绍", r"(?:我是|欢迎来到|欢迎收看|关注我|今天我来给?大家)", -24, "去掉“今天我来介绍/欢迎来到”，把身份放进角标或结尾"),
    ("废话铺垫", r"^(?:呃+|啊+|嗯+|那么|首先|其实呢|怎么说呢|废话不多说)", -18, "删掉口播气口与“废话不多说”，第一字就切入核心结果"),
]

TS_LINE_RE = re.compile(r"^\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}\s*-->")


def extract_text_from_file(path: Path) -> str:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    if path.suffix.lower() in (".srt", ".vtt"):
        lines: list[str] = []
        for ln in raw.splitlines():
            s = ln.strip()
            if not s or s.isdigit() or TS_LINE_RE.match(s) or s.upper().startswith("WEBVTT"):
                continue
            lines.append(re.sub(r"<[^>]+>", "", s))
        return "\n".join(lines)
    return raw


def first_three_seconds_slice(text: str) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"[。！？!\?\n]+", clean)
    first_sentence = parts[0].strip() if parts else clean
    if len(first_sentence) <= 22:
        return first_sentence
    return clean[:22]


def analyze_script(text: str) -> dict:
    norm = text.strip()
    if not norm:
        return {
            "score": 0,
            "grade": "D",
            "opener_3s": "",
            "matched_openers": [],
            "warnings": ["输入文本为空"],
            "suggestions": ["请输入完整口播台词或 SRT 内容"],
        }

    opener_3s = first_three_seconds_slice(norm)
    chars_len = len(re.sub(r"[^\w\u4e00-\u9fff]", "", opener_3s))

    score = 52
    warnings: list[str] = []
    suggestions: list[str] = []

    if 10 <= chars_len <= 20:
        score += 18
    elif 6 <= chars_len < 10 or 20 < chars_len <= 28:
        score += 8
        warnings.append(f"前 3 秒有效字数为 {chars_len} 字，略偏{'短' if chars_len < 10 else '长'}（黄金区间 10~20 字）")
    else:
        score -= 10
        warnings.append(f"前 3 秒有效字数为 {chars_len} 字，{'信息过少' if chars_len < 6 else '一口气念不完易流失'}")

    matched_openers: list[str] = []
    for label, pats in OPENER_PATTERNS:
        if any(re.search(p, opener_3s, re.I) for p in pats):
            matched_openers.append(label)
    if matched_openers:
        score += min(28, 12 + (len(matched_openers) - 1) * 8)
    else:
        suggestions.append("前 3 秒缺少强吸引信号，建议加入「数字结果」「反常识否定（别再/90%的人）」或「直击痛点问句」")

    for label, pat, penalty, fix in BAD_OPENERS:
        if re.search(pat, opener_3s, re.I):
            score += penalty
            warnings.append(f"命中掉粉开场白【{label}】")
            suggestions.append(fix)

    if len(norm) >= 80 and not re.search(r"(评论区|点赞|收藏|试一下|链接|合集)", norm):
        suggestions.append("结尾可补一句轻量行动号召（如“评论区扣1领清单”或“先点赞收藏防走丢”）拉高互动权重")

    score = max(0, min(100, score))
    grade = "S" if score >= 88 else "A" if score >= 75 else "B" if score >= 60 else "C"

    rewrites = [
        "别再无效努力了！3步直接搞定你的核心痛点",
        "90%的人都踩过这个坑，用对这个方法效率直接翻倍",
        "为什么同样做内容别人爆了你没流量？问题就出在开头这3秒",
    ]
    return {
        "score": score,
        "grade": grade,
        "opener_3s": opener_3s,
        "opener_3s_chars": chars_len,
        "matched_openers": matched_openers,
        "warnings": warnings,
        "suggestions": suggestions or ["开场节奏紧凑且具备留存张力，可直接开拍或微调重点花字！"],
        "rewrite_ideas": rewrites,
        "total_chars": len(norm),
    }


def render_markdown_report(result: dict, source_text: str) -> str:
    openers = "、".join(result["matched_openers"]) if result["matched_openers"] else "暂未命中强开场模式"
    warns = "\n".join(f"- ⚠️ {w}" for w in result["warnings"]) or "- ✅ 未发现掉粉废话开场白"
    sugs = "\n".join(f"- 💡 {s}" for s in result["suggestions"])
    rewrites = "\n".join(f"{i}. {r}" for i, r in enumerate(result["rewrite_ideas"], 1))
    return (
        f"# 短视频三秒开场诊断与五步复刻方案\n\n"
        f"- **综合评分**：**{result['score']} / 100**（评级：**{result['grade']}**）\n"
        f"- **黄金 3 秒截取**：`{result['opener_3s']}`（{result['opener_3s_chars']} 字）\n"
        f"- **命中开场模式**：{openers}\n\n"
        f"## 1. 风险告警\n{warns}\n\n"
        f"## 2. 编导优化建议\n{sugs}\n\n"
        f"## 3. 备选爆款开头改写参考\n{rewrites}\n\n"
        f"## 4. 同款换题五步复刻分镜模板\n"
        f"| 时间段 | 景别与画面 | 口播台词 | 重点花字 | 音效/转场 |\n"
        f"| :--- | :--- | :--- | :--- | :--- |\n"
        f"| 0-3s | 特写/强视觉反差 | （填入优化后的黄金3秒开头） | 高亮大字红黄撞色 | 叮/重低音冲击 |\n"
        f"| 3-12s | 痛点实拍/录屏对比 | （抛出现状痛点与错误示范） | 标红踩坑点 | 划过音效 |\n"
        f"| 12-35s | 步骤演示 1-2-3 | （分条给出可复制解法） | 步骤序号卡片 | 轻快节奏BGM |\n"
        f"| 35-45s | 成果展示+收口 | （结果对比 + 引导收藏/评论互动） | 行动指令提示 | 收尾定格 |\n\n"
        f"## 5. 原文参考\n```text\n{source_text.strip()[:1200]}\n```\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="爆款短视频三秒开场评分与复刻分镜生成器")
    parser.add_argument("--check", action="store_true", help="输出自检 JSON")
    sub = parser.add_subparsers(dest="cmd")

    p_ana = sub.add_parser("analyze", help="分析口播台词或 SRT 字幕")
    p_ana.add_argument("input", nargs="?", default="", help="输入文本或 .srt/.vtt 路径")
    p_ana.add_argument("--text", default="", help="直接传入台词文本")
    p_ana.add_argument("-o", "--out", default="", help="可选：导出 Markdown 诊断与复刻方案")

    args = parser.parse_args()
    if args.check:
        print(json.dumps({
            "ok": True,
            "python": sys.version.split()[0],
            "opener_patterns": len(OPENER_PATTERNS),
            "bad_openers": len(BAD_OPENERS),
        }, ensure_ascii=False, indent=2))
        return 0

    if args.cmd != "analyze":
        parser.print_help()
        return 1

    if args.text:
        src_text = args.text
    elif args.input:
        src_text = extract_text_from_file(Path(args.input).expanduser().resolve())
    else:
        print("[错误] 请提供输入文件路径或 --text 参数。", file=sys.stderr)
        return 1

    res = analyze_script(src_text)
    if args.out:
        out_path = Path(args.out).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(render_markdown_report(res, src_text), encoding="utf-8")
        res["markdown_report"] = str(out_path)

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
