#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用剪映草稿只读程序化硬门禁与混音审计工具（兼容《苦瓜》v4 与任意按本 Skill 构建的新歌草稿）。

用法:
  python qa_audit_draft.py --draft-dir "<草稿路径>" --media-dir "<封闭素材目录>"
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

PUNCT_RE = re.compile(r"[，。、；：！？“”‘’\"\"''（）()《》—…·,.;:!?]")


def find_ffmpeg(user_ffmpeg: str = None) -> str:
    if user_ffmpeg and os.path.isfile(user_ffmpeg):
        return user_ffmpeg
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.isfile(p):
            return p
    except Exception:
        pass
    for root in (r"<LOCAL_WORK_DIR>", r"C:\Program Files\JianyingPro"):
        if os.path.isdir(root):
            for dirpath, _, files in os.walk(root):
                if "ffmpeg.exe" in files:
                    return os.path.join(dirpath, "ffmpeg.exe")
    return "ffmpeg"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def norm_p(p: str) -> str:
    return os.path.normcase(os.path.normpath(p.replace("/", "\\")))


def probe_duration_us(ffmpeg_exe: str, path: str) -> int:
    res = subprocess.run([ffmpeg_exe, "-hide_banner", "-i", path], capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
    if not m:
        return -1
    hh, mm, ss = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return int(round((hh * 3600 + mm * 60 + ss) * 1_000_000))


def measure_ebur128(ffmpeg_exe: str, filter_args: list) -> dict:
    res = subprocess.run([ffmpeg_exe, "-hide_banner"] + filter_args + ["-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    stderr = res.stderr
    m_i = re.findall(r"Integrated loudness:\s*\n\s*I:\s*([-\d.]+)\s*LUFS", stderr)
    m_tp = re.findall(r"True peak:\s*\n\s*Peak:\s*([-\d.]+)\s*dBFS", stderr)
    return {"I": float(m_i[-1]) if m_i else None, "TP": float(m_tp[-1]) if m_tp else None}


def intervals_overlap_us(a_list, b_list):
    total = 0
    overlaps = []
    for a0, a1, a_lbl in a_list:
        for b0, b1, b_lbl in b_list:
            ov = min(a1, b1) - max(a0, b0)
            if ov > 0:
                total += ov
                overlaps.append((a_lbl, b_lbl, ov))
    return total, overlaps


def color_to_level(col):
    if len(col) != 3:
        return -1
    r, g, b = col
    if abs(r - 1.0) < 0.02 and abs(g - 1.0) < 0.02 and abs(b - 1.0) < 0.02:
        return 0
    if abs(r - 1.0) < 0.02 and abs(g - 1.0) < 0.02 and abs(b - 0.6549) < 0.03:
        return 1
    if abs(r - 0.5804) < 0.03 and abs(g - 1.0) < 0.02 and abs(b - 0.7451) < 0.03:
        return 2
    return -1


def main():
    parser = argparse.ArgumentParser(description="通用剪映歌词拆解草稿只读硬门禁审计")
    parser.add_argument("--draft-dir", required=True, help="剪映草稿目录路径")
    parser.add_argument("--media-dir", required=True, help="允许的封闭素材目录路径")
    parser.add_argument("--expected-duration-us", type=int, default=None, help="期望总时长(微秒)，省略则取 draft_info.json duration")
    parser.add_argument("--forbidden-patterns", nargs="*", default=["4K_2.6-BV1zGnz6FEoF", "4K_Hi-Res-BV1Twx1e8Egk", "2011-Ha3I2QinK6E"], help="需排查的禁用文件名子串")
    parser.add_argument("--vinyl-tx", type=float, default=-0.7351)
    parser.add_argument("--vinyl-ty", type=float, default=-0.6583)
    parser.add_argument("--vinyl-scale", type=float, default=0.3203)
    parser.add_argument("--reading-windows-json", default=None, help="可选：JSON 数组 [[start_us, end_us, [line1, ...]], ...] 用于 Gate A")
    parser.add_argument("--ffmpeg", default=None, help="ffmpeg 可执行文件路径")
    parser.add_argument("--skip-audio-mix", action="store_true", help="跳过 ffmpeg 混音响度实测")
    args = parser.parse_args()

    ffmpeg_exe = find_ffmpeg(args.ffmpeg)
    allowed_media = norm_p(args.media_dir)
    info_path = os.path.join(args.draft_dir, "draft_info.json")
    content_path = os.path.join(args.draft_dir, "draft_content.json")

    with open(info_path, "r", encoding="utf-8") as f:
        d = json.load(f)
    draft_uuid = d["id"]
    timeline_content_path = os.path.join(args.draft_dir, "Timelines", draft_uuid, "draft_content.json")

    issues = []
    print("=" * 72)
    print(f"剪映草稿只读硬门禁审计 | draft_id={draft_uuid}")
    print("=" * 72)

    # 1. 三份 JSON 同步检查
    parsed = {}
    hashes = {}
    for fp in (info_path, content_path, timeline_content_path):
        if not os.path.isfile(fp):
            issues.append(f"缺失 JSON 文件: {fp}")
            continue
        hashes[fp] = sha256_file(fp)
        try:
            with open(fp, "r", encoding="utf-8") as f:
                parsed[fp] = json.load(f)
            print(f"  OK {os.path.relpath(fp, args.draft_dir)} | sha256={hashes[fp][:16]}...")
        except Exception as e:
            print(f"  INFO {os.path.relpath(fp, args.draft_dir)} 可能已被剪映加密: {e}")

    if len(set(hashes.values())) == 1 and len(hashes) == 3:
        print("  PASS 三份 JSON 字节级完全同步")
    elif len(parsed) >= 1:
        print("  INFO draft_content.json 若已打开加密则以 draft_info.json 明文真值为准")

    mats = d.get("materials", {})
    tracks = d.get("tracks", [])
    cc = d.get("canvas_config", {})
    fps = d.get("fps")
    dur = d.get("duration")
    exp_dur = args.expected_duration_us if args.expected_duration_us is not None else dur
    print(f"\n[2] 画布={cc}, fps={fps}, duration={dur} us ({dur/1e6:.3f}s)")
    if cc.get("width") != 1920 or cc.get("height") != 1080:
        issues.append(f"画布非 1920x1080: {cc}")
    if fps != 30:
        issues.append(f"帧率非 30: {fps}")
    if dur != exp_dur:
        issues.append(f"总时长偏差: {dur} != {exp_dur}")

    # 3. 白名单与物理边界
    media_durations = {}
    for cat in ("videos", "audios"):
        for item in mats.get(cat, []):
            p = item.get("path", "")
            for pat in args.forbidden_patterns:
                if pat.lower() in p.lower():
                    issues.append(f"命中禁用素材: {p}")
            if not norm_p(p).startswith(allowed_media + "\\"):
                issues.append(f"越界非白名单路径: {p}")
            if not os.path.isfile(p):
                issues.append(f"物理文件缺失: {p}")
            elif p not in media_durations:
                media_durations[p] = probe_duration_us(ffmpeg_exe, p)

    # 4. 文本零标点
    texts = mats.get("texts", [])
    tmap = {x["id"]: x for x in texts}
    punct_hits = []
    for t in texts:
        try:
            plain = json.loads(t.get("content", "{}")).get("text", "")
        except Exception:
            plain = str(t.get("content", ""))
        m = PUNCT_RE.findall(plain)
        if m:
            punct_hits.append((t["id"], plain, m))
    print(f"\n[3-4] 素材白名单探测完成 ({len(media_durations)}个物理文件) | 文本数={len(texts)}, 标点命中={len(punct_hits)}")
    if punct_hits:
        issues.append(f"存在标点违规 {len(punct_hits)} 条: {punct_hits[:3]}")

    # 5. Track 0 零间隙 + 7 唱 vs Z4/BGM/VO 0 重叠
    t0_segs = tracks[0].get("segments", [])
    t0_gaps = []
    prev_end = 0
    for si, seg in enumerate(t0_segs):
        tr = seg["target_timerange"]
        if tr["start"] != prev_end:
            t0_gaps.append((si, prev_end, tr["start"]))
        prev_end = tr["start"] + tr["duration"]
    if t0_gaps or prev_end != dur:
        issues.append(f"Track 0 存在间隙或未铺满: gaps={t0_gaps[:5]}, end={prev_end}")

    sing_segs = [(s["target_timerange"]["start"], s["target_timerange"]["start"] + s["target_timerange"]["duration"], f"T0_seg{si}")
                 for si, s in enumerate(t0_segs) if s.get("volume", 0.0) > 0]

    def tr_ivs(ti, name):
        return [(s["target_timerange"]["start"], s["target_timerange"]["start"] + s["target_timerange"]["duration"], f"{name}_seg{si}")
                for si, s in enumerate(tracks[ti].get("segments", []))]

    for ti, label in [(3, "Z4字幕")] + [(ti, f"Audio_T{ti}") for ti, tr in enumerate(tracks) if tr.get("type") == "audio"]:
        ov_us, _ = intervals_overlap_us(sing_segs, tr_ivs(ti, label))
        if ov_us > 0:
            issues.append(f"原唱与 {label} 交集非零: {ov_us} us")

    # 6. 黑胶与 Chroma2
    vmap = {x["id"]: x for x in mats.get("videos", [])}
    amap = {x["id"]: x for x in mats.get("audios", [])}
    vseg = tracks[2]["segments"][0]
    vmat = vmap[vseg["material_id"]]
    if vmat.get("check_flag") != 62978047:
        issues.append(f"黑胶 check_flag 非 62978047: {vmat.get('check_flag')}")
    vtx, vsc = vseg["clip"]["transform"], vseg["clip"]["scale"]
    if abs(vtx["x"] - args.vinyl_tx) > 1e-3 or abs(vtx["y"] - args.vinyl_ty) > 1e-3 or abs(vsc["x"] - args.vinyl_scale) > 1e-3:
        issues.append(f"黑胶坐标/缩放偏离设定: tx={vtx}, sc={vsc}")
    if not any(c.get("id") in vseg.get("extra_material_refs", []) and "Resources/Chroma2" in c.get("path", "") for c in mats.get("chromas", [])):
        issues.append("黑胶未正确挂载 Chroma2")

    # 7. 物理切片边界
    for ti, tr in enumerate(tracks):
        ttype = tr.get("type")
        if ttype not in ("video", "audio"):
            continue
        for si, seg in enumerate(tr.get("segments", [])):
            mobj = vmap.get(seg["material_id"]) if ttype == "video" else amap.get(seg["material_id"])
            pdur = media_durations.get(mobj["path"], -1)
            sr = seg.get("source_timerange", {})
            if pdur < 0 or sr.get("start", 0) < 0 or sr.get("start", 0) + sr.get("duration", 0) > pdur + 1000:
                issues.append(f"物理越界 T{ti} seg{si} ({os.path.basename(mobj['path'])})")

    # 8. Gate B 单字符级颜色等级单调锁定 + Gate A 可选念词纯白验证
    mono_bad = []
    z3_blocks = []
    for ti in range(4, 9):
        segs = sorted(tracks[ti].get("segments", []), key=lambda x: x["target_timerange"]["start"])
        groups = []
        for s in segs:
            tr = s["target_timerange"]
            cobj = json.loads(tmap[s["material_id"]].get("content", "{}"))
            txt = cobj.get("text", "")
            lvls = [0] * len(txt)
            for st in cobj.get("styles", []):
                lv = color_to_level(st["fill"]["content"]["solid"]["color"])
                for p in range(st["range"][0], st["range"][1]):
                    lvls[p] = lv
            item = (txt, tr["start"], tr["start"] + tr["duration"], lvls)
            z3_blocks.append((ti, *item))
            if groups and groups[-1][-1][0] == txt and groups[-1][-1][2] == tr["start"]:
                groups[-1].append(item)
            else:
                groups.append([item])
        for grp in groups:
            prev = [0] * len(grp[0][0])
            for txt, st, en, lvls in grp:
                for p, (ov, nv) in enumerate(zip(prev, lvls)):
                    if nv < ov or nv < 0:
                        mono_bad.append((ti, txt, p, ov, nv, st / 1e6))
                prev = lvls
    if mono_bad:
        issues.append(f"[Gate B] 逐字颜色等级退白/降级 {len(mono_bad)} 处: {mono_bad[:3]}")

    if args.reading_windows_json and os.path.isfile(args.reading_windows_json):
        with open(args.reading_windows_json, "r", encoding="utf-8") as f:
            r_wins = json.load(f)
        rw_bad = []
        for rw_s, rw_e, lines in r_wins:
            for ti, txt, seg_s, seg_e, lvls in z3_blocks:
                if txt in lines and min(rw_e, seg_e) > max(rw_s, seg_s) and any(v != 0 for v in lvls):
                    rw_bad.append((ti, txt, seg_s / 1e6))
        if rw_bad:
            issues.append(f"[Gate A] 念词期提前变色 {len(rw_bad)} 处: {rw_bad[:3]}")

    print(f"[5-8] Track0_gaps={len(t0_gaps)} | 原唱段={len(sing_segs)} | Gate B 退白违规={len(mono_bad)}")

    # 9. 可选离线混音压低实测
    audio_tracks = [ti for ti, tr in enumerate(tracks) if tr.get("type") == "audio"]
    if not args.skip_audio_mix and len(audio_tracks) >= 2:
        bgm_segs = tracks[audio_tracks[0]].get("segments", [])
        vo_segs = tracks[audio_tracks[-1]].get("segments", [])
        # 查找首对重叠且时长 >= 10s 的 BGM + VO 对
        pair = None
        for vs in vo_segs:
            vt = vs["target_timerange"]
            for bs in bgm_segs:
                bt = bs["target_timerange"]
                os_t, oe_t = max(vt["start"], bt["start"]), min(vt["start"] + vt["duration"], bt["start"] + bt["duration"])
                if oe_t - os_t >= 10_000_000:
                    pair = (bs, vs, os_t, oe_t)
                    break
            if pair:
                break
        if pair:
            bs, vs, os_t, oe_t = pair
            w_dur = min(40.0, (oe_t - os_t) / 1e6)
            b_ss = (bs["source_timerange"]["start"] + (os_t - bs["target_timerange"]["start"])) / 1e6
            v_ss = (vs["source_timerange"]["start"] + (os_t - vs["target_timerange"]["start"])) / 1e6
            b_path, v_path = amap[bs["material_id"]]["path"], amap[vs["material_id"]]["path"]
            bgm_lufs = measure_ebur128(ffmpeg_exe, ["-ss", f"{b_ss:.3f}", "-t", f"{w_dur:.3f}", "-i", b_path, "-af", f"volume={bs['volume']},ebur128=peak=true"])["I"]
            vo_lufs = measure_ebur128(ffmpeg_exe, ["-ss", f"{v_ss:.3f}", "-t", f"{w_dur:.3f}", "-i", v_path, "-af", f"volume={vs['volume']},ebur128=peak=true"])["I"]
            if bgm_lufs is not None and vo_lufs is not None:
                diff = vo_lufs - bgm_lufs
                print(f"[9] 混音抽检 ({w_dur:.1f}s): VO={vo_lufs:.1f} LUFS, BGM={bgm_lufs:.1f} LUFS, Ducking差值={diff:.2f} dB")
                if not (-17.5 <= vo_lufs <= -14.0):
                    issues.append(f"口播响度偏离 [-17.5, -14.0]: {vo_lufs}")
                if not (13.0 <= diff <= 22.0):
                    issues.append(f"VO-BGM 差值异常: {diff:.2f} dB")

    print("\n" + "=" * 72)
    print(f"审计完成 | 异常总计: {len(issues)}")
    for idx, iss in enumerate(issues, 1):
        print(f"  [{idx}] {iss}")
    print("=" * 72)
    return 0 if not issues else 2


if __name__ == "__main__":
    sys.exit(main())
