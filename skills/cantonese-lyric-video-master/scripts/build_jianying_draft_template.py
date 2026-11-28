#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用 1920x1080 @ 30fps 粤/华语歌词拆解剪映草稿构建器（基于《苦瓜》v4 实机验证模板）。

用法:
  python build_jianying_draft_template.py --config project_config.json
  python build_jianying_draft_template.py --print-schema
"""

import argparse
import hashlib
import json
import os
import re
import uuid
from collections import defaultdict
from PIL import ImageFont

PUNCT_RE = re.compile(r"[^\w\s\u4e00-\u9fff]|_", re.UNICODE)

DEFAULT_STYLE = {
    "canvas_width": 1920,
    "canvas_height": 1080,
    "fps": 30,
    "font_kaiti": "C:/Windows/Fonts/STKAITI.TTF",
    "font_sans": "<LOCAL_WORK_DIR>",
    "chroma_path": "<LOCAL_WORK_DIR>",
    "anim_text_in_path": "",
    "anim_text_out_path": "",
    "font_size_z3_lyrics": 4.3,
    "font_size_z4_narration": 3.8,
    "z3_x": 0.5000,
    "z3_y_4lines": [0.5200, 0.3200, 0.1200, -0.0800],
    "z3_y_5lines": [0.5800, 0.4000, 0.2200, 0.0400, -0.1400],
    "z3_safe_left_px": 820.0,
    "z3_safe_right_px": 1860.0,
    "z4_x": 0.0,
    "z4_y": -0.7700,
    "z4_bg_color": "#000000",
    "z4_bg_alpha": 0.72,
    "z4_bg_style": 1,
    "z4_bg_round_radius": 0.12,
    "z4_bg_width": 0.10,
    "z4_bg_height": 0.14,
    "color_white_hex": "#FFFFFF",
    "color_white_rgb": [1.0, 1.0, 1.0],
    "color_gold_hex": "#FFFFA7",
    "color_gold_rgb": [1.0, 1.0, 0.6549],
    "color_mint_hex": "#94FFBE",
    "color_mint_rgb": [0.5804, 1.0, 0.7451],
    "vinyl_final_x": -0.7351,
    "vinyl_final_y": -0.6583,
    "vinyl_final_scale": 0.3203,
    "vinyl_open_hold_us": 2100000,
    "vinyl_dock_end_us": 4633333,
    "vinyl_end_fade_us": 2000000,
    "chroma_intensity": 0.40,
    "chroma_edge_smooth": 0.20,
}


def new_uuid() -> str:
    return str(uuid.uuid4()).upper()


def md5_str(s: str) -> str:
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def check_no_punct(label: str, text: str) -> None:
    if PUNCT_RE.search(text):
        raise ValueError(f"[零标点红线违规] {label}: {text!r}")


def build_shadow_dict(alpha: float = 0.72, distance: float = 4.0, smoothing: float = 0.38, angle: float = -45.0) -> dict:
    return {
        "thickness_projection_angle": int(angle),
        "thickness_projection_enable": False,
        "diffuse": smoothing / 6.0,
        "alpha": alpha,
        "distance": distance,
        "content": {"render_type": "solid", "solid": {"color": [0.0, 0.0, 0.0]}},
        "angle": angle,
        "thickness_projection_distance": 0,
    }


def make_text_material(
    text: str,
    font_path: str,
    font_size: float,
    styles_ranges: list,
    *,
    mat_type: str = "text",
    alignment: int = 1,
    text_color: str = "#FFFFFF",
    has_shadow: bool = True,
    shadow_alpha: float = 0.72,
    shadow_distance: float = 4.0,
    shadow_smoothing: float = 0.38,
    shadow_angle: float = -45.0,
    border_width: float = 0.0,
    background: dict = None,
    group_id: str = None,
    add_type: int = None,
) -> dict:
    """构造标准剪映 11.9+ 富文本素材条目（支持单字符级多色 styles 与黑色底框）。"""
    styles = []
    for rng_start, rng_end, rgb in styles_ranges:
        st = {
            "fill": {"alpha": 1.0, "content": {"render_type": "solid", "solid": {"alpha": 1.0, "color": list(rgb)}}},
            "font": {"id": "", "path": font_path},
            "range": [rng_start, rng_end],
            "size": font_size,
            "bold": False,
            "italic": False,
            "underline": False,
            "strokes": [],
        }
        if has_shadow:
            st["shadows"] = [build_shadow_dict(shadow_alpha, shadow_distance, shadow_smoothing, shadow_angle)]
        styles.append(st)

    check_flag = 7
    if border_width > 0:
        check_flag |= 8
    if background is not None:
        check_flag |= 16
    if has_shadow:
        check_flag |= 32

    mat = {
        "id": new_uuid(),
        "type": mat_type,
        "content": json.dumps({"styles": styles, "text": text}, ensure_ascii=False),
        "words": {},
        "current_words": {},
        "combo_info": {},
        "caption_template_info": {"resource_id": "", "path": ""},
        "layer_weight": 1,
        "line_spacing": 0.02,
        "letter_spacing": 0.0,
        "line_feed": 1,
        "line_max_width": 0.82,
        "force_apply_line_max_width": False,
        "typesetting": 0,
        "alignment": alignment,
        "text_color": text_color,
        "font_size": font_size,
        "font_path": font_path,
        "initial_scale": 1.0,
        "global_alpha": 1.0,
        "border_width": border_width,
        "has_shadow": has_shadow,
        "shadow_color": "#000000",
        "shadow_alpha": shadow_alpha if has_shadow else 0.0,
        "shadow_smoothing": shadow_smoothing if has_shadow else 0.0,
        "shadow_distance": shadow_distance if has_shadow else 0.0,
        "shadow_point": {"x": 0.6363961030678928, "y": -0.6363961030678928},
        "shadow_angle": shadow_angle,
        "check_flag": check_flag,
        "lyrics_template": {"resource_id": "", "path": ""},
    }
    if group_id is not None:
        mat["group_id"] = group_id
    if add_type is not None:
        mat["add_type"] = add_type
    if background is not None:
        mat.update(background)
    return mat


def make_text_animation_entry(in_path: str, out_path: str, anim_in_us: int = 0, anim_out_us: int = 0, seg_dur_us: int = 0) -> dict:
    anims = []
    if anim_in_us > 0 and in_path:
        anims.append({
            "id": "6724916044072227332", "type": "in", "duration": anim_in_us, "path": in_path,
            "resource_id": "6724916044072227332", "third_resource_id": "6724916044072227332",
            "source_platform": 1, "name": "渐显", "category_id": "ruchang", "category_name": "入场",
            "material_type": "sticker", "request_id": "20261128000000LYRIC0000000000001",
        })
    if anim_out_us > 0 and out_path:
        anims.append({
            "id": "6724919382104871427", "type": "out", "start": max(0, seg_dur_us - anim_out_us), "duration": anim_out_us,
            "path": out_path, "resource_id": "6724919382104871427", "third_resource_id": "6724919382104871427",
            "source_platform": 1, "name": "渐隐", "category_id": "chuchang", "category_name": "出场",
            "material_type": "sticker", "request_id": "20261128000000LYRIC0000000000001",
        })
    entry = {"id": new_uuid(), "type": "sticker_animation"}
    if anims:
        entry["animations"] = anims
    return entry


def make_text_segment(material_id: str, anim_id: str, start_us: int, dur_us: int, tx: float, ty: float, render_idx: int, track_render_idx: int) -> dict:
    return {
        "id": new_uuid(),
        "target_timerange": {"start": start_us, "duration": dur_us},
        "render_timerange": {},
        "clip": {
            "alpha": 1.0,
            "scale": {"x": 1.0, "y": 1.0},
            "transform": {"x": tx, "y": ty},
            "flip": {"horizontal": False, "vertical": False},
            "rotation": 0.0,
        },
        "uniform_scale": {"on": True, "value": 1.0},
        "material_id": material_id,
        "extra_material_refs": [anim_id],
        "render_index": render_idx,
        "enable_lut": False, "enable_adjust": False, "enable_hsl": False,
        "track_render_index": track_render_idx,
        "responsive_layout": {},
        "enable_adjust_mask": False,
        "source": "segmentsourcenormal",
    }


def make_alpha_keyframes(kf_points: list) -> dict:
    return {
        "id": new_uuid(),
        "material_id": "",
        "property_type": "KFTypeAlpha",
        "keyframe_list": [
            {
                "id": new_uuid(), "curveType": "Line", "graphID": "",
                "left_control": {"x": 0.0, "y": 0.0}, "right_control": {"x": 0.0, "y": 0.0},
                "time_offset": int(t_off), "values": [float(val)],
            }
            for t_off, val in kf_points
        ],
    }


def states_to_styles(char_states: list, cfg: dict) -> list:
    cmap = {0: cfg["color_white_rgb"], 1: cfg["color_gold_rgb"], 2: cfg["color_mint_rgb"]}
    if not char_states:
        return []
    styles = []
    cur_s = 0
    cur_v = char_states[0]
    for i, val in enumerate(char_states[1:], 1):
        if val != cur_v:
            styles.append((cur_s, i, cmap[cur_v]))
            cur_s = i
            cur_v = val
    styles.append((cur_s, len(char_states), cmap[cur_v]))
    return styles


def build_draft(project_cfg: dict) -> dict:
    """根据标准项目配置构建 14 轨 1920x1080 剪映草稿并同步写入三份目标 JSON。"""
    cfg = {**DEFAULT_STYLE, **project_cfg.get("style", {})}
    draft_dir = project_cfg["draft_dir"]
    draft_uuid = project_cfg["draft_uuid"]
    media_dir = project_cfg["media_dir"].replace("\\", "/").rstrip("/")
    total_dur_us = int(project_cfg["total_duration_us"])
    asset_meta = project_cfg["asset_meta"]

    base_meta = {}
    if project_cfg.get("base_draft_json") and os.path.isfile(project_cfg["base_draft_json"]):
        with open(project_cfg["base_draft_json"], "r", encoding="utf-8") as f:
            base_meta = json.load(f)

    materials = {k: [] for k in (
        "ai_translates", "audio_balances", "audio_effects", "audio_fades", "audio_track_indexes",
        "audios", "beats", "canvases", "chromas", "color_curves", "common_mask", "digital_humans",
        "drafts", "effects", "flowers", "green_screens", "handwrites", "hsl", "images", "log_color_wheels",
        "loudnesses", "manual_deformations", "masks", "material_animations", "material_colors",
        "multi_language_refs", "placeholders", "placeholder_infos", "plugin_effects", "primary_color_wheels",
        "realtime_denoises", "shapes", "smart_crops", "smart_relights", "sound_channel_mappings",
        "speeds", "stickers", "tail_leaders", "text_templates", "texts", "time_marks", "transitions",
        "video_effects", "video_trackings", "videos", "vocal_beautifys", "vocal_separations"
    )}

    def add_video_mat(src_file: str) -> str:
        m = asset_meta[src_file]
        mid = new_uuid()
        materials["videos"].append({
            "id": mid,
            "unique_id": m.get("unique_id", md5_str(src_file)),
            "type": "video",
            "duration": m["duration"],
            "path": f"{media_dir}/{src_file}",
            "width": m["width"], "height": m["height"],
            "category_name": "local", "material_id": "", "material_name": src_file,
            "crop": {}, "stable": {"time_range": {}}, "matting": {"path": ""},
            "check_flag": 62978047,
            "video_algorithm": {"path": "", "story_video_modify_video_config": {}},
            "is_unified_beauty_mode": True, "is_set_beauty_mode": True,
            "local_material_id": m.get("local_material_id", str(uuid.uuid5(uuid.NAMESPACE_DNS, src_file))),
            "beauty_face_auto_preset": {},
            "video_mask_stroke": {"resource_id": "", "path": "", "type": ""},
            "video_mask_shadow": {"resource_id": "", "path": ""},
        })
        return mid

    def add_video_refs(fade_in_out=None, chroma_obj=None) -> list:
        sp = new_uuid(); materials["speeds"].append({"id": sp, "type": "speed", "speed": 1.0, "mode": 0, "curve_speed": None})
        ph = new_uuid(); materials["placeholder_infos"].append({"id": ph, "type": "placeholder_info", "meta_type": "none"})
        cv = new_uuid(); materials["canvases"].append({"id": cv, "type": "canvas_color"})
        an = new_uuid(); materials["material_animations"].append({"id": an, "type": "sticker_animation"})
        sc = new_uuid(); materials["sound_channel_mappings"].append({"id": sc, "type": "none"})
        mc = new_uuid(); materials["material_colors"].append({"id": mc})
        vs = new_uuid(); materials["vocal_separations"].append({"id": vs, "type": "vocal_separation"})
        refs = [sp, ph, cv, an, sc, mc, vs]
        if chroma_obj is not None:
            materials["chromas"].append(chroma_obj)
            refs.append(chroma_obj["id"])
        if fade_in_out is not None:
            fd = new_uuid()
            materials["audio_fades"].append({"id": fd, "type": "audio_fade", "fade_in_duration": fade_in_out[0], "fade_out_duration": fade_in_out[1]})
            refs.append(fd)
        return refs

    # 1. Track 0 (无缝铺满) + Track 1 (500ms 交叉叠化)
    edl = project_cfg["edl"]
    t0_segs, t1_segs = [], []
    for i, shot in enumerate(edl):
        ts, te = shot["target_start_us"], shot["target_end_us"]
        ss, se = shot["source_start_us"], shot["source_end_us"]
        dur = te - ts
        assert dur == se - ss == shot["target_duration_us"]
        vmin, vmax = asset_meta[shot["source_file"]]["valid_range"]
        assert ss >= vmin and se <= vmax, f"Track 0 out of valid_range: {shot.get('shot_id', i)}"
        vol = float(shot.get("volume", 0.0))
        fade_cfg = tuple(shot["audio_fade_us"]) if shot.get("audio_fade_us") else ((150000, 250000) if vol > 0 else None)
        ccfg = shot.get("clip_1920x1080", {"scale_x": 1.0, "scale_y": 1.0, "transform_x": 0.0, "transform_y": 0.0})

        seg = {
            "id": new_uuid(),
            "source_timerange": {"start": ss, "duration": dur},
            "target_timerange": {"start": ts, "duration": dur},
            "render_timerange": {},
            "clip": {"alpha": 1.0, "scale": {"x": ccfg["scale_x"], "y": ccfg["scale_y"]}, "transform": {"x": ccfg["transform_x"], "y": ccfg["transform_y"]}, "flip": {"horizontal": False, "vertical": False}, "rotation": 0.0},
            "uniform_scale": {"on": True, "value": 1.0},
            "material_id": add_video_mat(shot["source_file"]),
            "extra_material_refs": add_video_refs(fade_in_out=fade_cfg),
            "volume": vol, "render_index": 0, "track_render_index": 0, "track_attribute": 0,
            "enable_hsl": False, "hdr_settings": {"mode": 1}, "responsive_layout": {}, "enable_adjust_mask": False, "source": "segmentsourcenormal",
        }
        if shot.get("fade_out_us"):
            fo = int(shot["fade_out_us"])
            seg["common_keyframes"] = [make_alpha_keyframes([(dur - fo, 1.0), (dur, 0.0)])]
        t0_segs.append(seg)

        if i < len(edl) - 1 and shot.get("transition_out") == "dissolve_500ms":
            t_cut = te
            nxt = edl[i + 1]
            nxt_vmin = asset_meta[nxt["source_file"]]["valid_range"][0]
            if nxt["source_start_us"] - 500000 >= nxt_vmin:
                ov_ts, ov_ss, ov_file, ov_clip, pts = t_cut - 500000, nxt["source_start_us"] - 500000, nxt["source_file"], nxt["clip_1920x1080"], [(0, 0.0), (500000, 1.0)]
            elif se + 500000 <= vmax:
                ov_ts, ov_ss, ov_file, ov_clip, pts = t_cut, se, shot["source_file"], ccfg, [(0, 1.0), (500000, 0.0)]
            else:
                raise RuntimeError(f"No 500ms margin for dissolve at shot {i}")
            t1_segs.append({
                "id": new_uuid(),
                "source_timerange": {"start": ov_ss, "duration": 500000},
                "target_timerange": {"start": ov_ts, "duration": 500000},
                "render_timerange": {},
                "clip": {"alpha": 1.0, "scale": {"x": ov_clip["scale_x"], "y": ov_clip["scale_y"]}, "transform": {"x": ov_clip["transform_x"], "y": ov_clip["transform_y"]}, "flip": {"horizontal": False, "vertical": False}, "rotation": 0.0},
                "uniform_scale": {"on": True, "value": 1.0},
                "material_id": add_video_mat(ov_file),
                "extra_material_refs": add_video_refs(),
                "volume": 0.0, "render_index": 1, "track_render_index": 1, "track_attribute": 0,
                "common_keyframes": [make_alpha_keyframes(pts)],
                "enable_hsl": False, "hdr_settings": {"mode": 1}, "responsive_layout": {}, "enable_adjust_mask": False, "source": "segmentsourcenormal",
            })

    # 2. Track 2 左下角黑胶 + Chroma2 + 结尾渐隐
    vinyl_file = project_cfg["vinyl_source_file"]
    chroma_obj = {
        "id": new_uuid(), "type": "chroma", "color": "#ffffffff",
        "intensity_value": cfg["chroma_intensity"], "shadow_value": 0.15,
        "edge_smooth_value": cfg["chroma_edge_smooth"], "spill_value": 0.15,
        "should_transfer_color": True, "path": cfg["chroma_path"], "resource_id": "", "version": "v2",
    }
    graph_ids = [new_uuid() for _ in range(4)]
    keyframe_graph_list = [{"id": gid, "resource_id": "7416288623613448715", "resource_name": "三次方缓动", "source_platform": 1} for gid in graph_ids]
    t_hold, t_dock = cfg["vinyl_open_hold_us"], cfg["vinyl_dock_end_us"]

    def cubic_kf(ptype, sv, ev, gid):
        return {
            "id": new_uuid(), "material_id": "", "property_type": ptype,
            "keyframe_list": [
                {"id": new_uuid(), "curveType": "FreeCurveIn", "time_offset": t_hold, "left_control": {"x": 0.0, "y": 0.0}, "right_control": {"x": 1671999.0, "y": 0.0}, "values": [sv]},
                {"id": new_uuid(), "curveType": "FreeCurveOut", "time_offset": t_dock, "left_control": {"x": -1672000.0, "y": 0.0}, "right_control": {"x": 0.0, "y": 0.0}, "values": [ev], "graphID": gid},
            ],
        }

    vinyl_kfs = [
        cubic_kf("KFTypePositionX", 0.0, cfg["vinyl_final_x"], graph_ids[0]),
        cubic_kf("KFTypePositionY", 0.0, cfg["vinyl_final_y"], graph_ids[1]),
        cubic_kf("KFTypeScaleX", 1.0, cfg["vinyl_final_scale"], graph_ids[2]),
        cubic_kf("KFTypeScaleY", 1.0, cfg["vinyl_final_scale"], graph_ids[3]),
        {"id": new_uuid(), "material_id": "", "property_type": "KFTypeRotation", "keyframe_list": [{"id": new_uuid(), "time_offset": t_hold, "left_control": {"x": 0.0, "y": 0.0}, "right_control": {"x": 0.0, "y": 0.0}, "values": [0.0]}]},
        make_alpha_keyframes([(0, 1.0), (total_dur_us - cfg["vinyl_end_fade_us"], 1.0), (total_dur_us, 0.0)]),
    ]
    vinyl_seg = {
        "id": new_uuid(),
        "source_timerange": {"start": 0, "duration": total_dur_us},
        "target_timerange": {"start": 0, "duration": total_dur_us},
        "render_timerange": {},
        "clip": {"alpha": 1.0, "scale": {"x": cfg["vinyl_final_scale"], "y": cfg["vinyl_final_scale"]}, "transform": {"x": cfg["vinyl_final_x"], "y": cfg["vinyl_final_y"]}, "flip": {"horizontal": False, "vertical": False}, "rotation": 0.0},
        "uniform_scale": {"on": True, "value": 1.0},
        "material_id": add_video_mat(vinyl_file),
        "extra_material_refs": add_video_refs(chroma_obj=chroma_obj),
        "volume": 0.0, "render_index": 2, "track_render_index": 2, "track_attribute": 1,
        "common_keyframes": vinyl_kfs, "enable_hsl": False, "hdr_settings": {"mode": 1}, "responsive_layout": {}, "enable_adjust_mask": False, "source": "segmentsourcenormal",
    }

    # 3. Track 3 Z4 底部解说字幕（零标点 + 半透明黑框）
    z4_bg = {
        "background_style": cfg["z4_bg_style"], "background_color": cfg["z4_bg_color"],
        "background_alpha": cfg["z4_bg_alpha"], "background_round_radius": cfg["z4_bg_round_radius"],
        "background_height": cfg["z4_bg_height"], "background_width": cfg["z4_bg_width"],
        "background_horizontal_offset": 0.0, "background_vertical_offset": 0.0,
    }
    z4_segs = []
    for idx, item in enumerate(project_cfg["z4_subtitles"]):
        txt = item["text"]
        check_no_punct(f"Z4#{idx+1}", txt)
        t_mat = make_text_material(
            txt, cfg["font_sans"], cfg["font_size_z4_narration"], [(0, len(txt), cfg["color_white_rgb"])],
            mat_type="subtitle", alignment=1, text_color=cfg["color_white_hex"],
            has_shadow=True, shadow_alpha=0.65, shadow_distance=4.0, shadow_smoothing=0.35, background=z4_bg,
        )
        materials["texts"].append(t_mat)
        anim = make_text_animation_entry(cfg["anim_text_in_path"], cfg["anim_text_out_path"], 0, 0)
        materials["material_animations"].append(anim)
        z4_segs.append(make_text_segment(t_mat["id"], anim["id"], item["start_us"], item["end_us"] - item["start_us"], cfg["z4_x"], cfg["z4_y"], 14000 + idx, 3))

    # 4. Tracks 4..8 Z3 繁体歌词 + 单字符级 0->1->2 累加锁定
    pil_z3 = ImageFont.truetype(cfg["font_kaiti"], int(round(cfg["font_size_z3_lyrics"] * 10.5)))
    wh_events = project_cfg["word_highlight_events"]
    z3_tracks = {t: [] for t in (3, 4, 5, 6, 7)}
    t_render_map = {3: 4, 4: 5, 5: 6, 6: 7, 7: 8}
    rc = 14300
    for grp in project_cfg["lyrics_rounds"]:
        gid = grp["group_id"]
        y_tab = cfg["z3_y_4lines"] if grp["row_count"] == 4 else cfg["z3_y_5lines"]
        for row in grp["rows"]:
            rno, t_no, txt = row["row_no"], row["track"], row["text"]
            check_no_punct(f"Z3_{gid}_R{rno}", txt)
            bbox = pil_z3.getbbox(txt)
            w_px = bbox[2] - bbox[0]
            cx = (cfg["z3_x"] + 1.0) * 0.5 * cfg["canvas_width"]
            assert cx - w_px / 2.0 >= cfg["z3_safe_left_px"] and cx + w_px / 2.0 <= cfg["z3_safe_right_px"], f"Z3 out of bounds: {txt}"

            s0, e0 = row["start_us"], row["end_us"]
            ev_list = wh_events.get(f"{gid}|{rno}", [])
            by_t = defaultdict(list)
            for t_us, substr, lvl in ev_list:
                pos = txt.find(substr)
                assert pos != -1, f"Substring {substr!r} missing in {gid}|R{rno}: {txt!r}"
                assert s0 <= t_us < e0, f"Event {t_us} out of [{s0}, {e0})"
                by_t[t_us].append((pos, pos + len(substr), int(lvl)))

            c_states = [0] * len(txt)
            raw_iv = []
            ts_sorted = sorted(by_t.keys())
            if not ts_sorted:
                raw_iv.append((s0, e0, tuple(c_states)))
            else:
                if ts_sorted[0] > s0:
                    raw_iv.append((s0, ts_sorted[0], tuple(c_states)))
                for idx_t, t_cur in enumerate(ts_sorted):
                    for ps, pe, lvl in by_t[t_cur]:
                        for p in range(ps, pe):
                            c_states[p] = max(c_states[p], lvl)
                    t_nxt = ts_sorted[idx_t + 1] if idx_t + 1 < len(ts_sorted) else e0
                    if t_nxt > t_cur:
                        raw_iv.append((t_cur, t_nxt, tuple(c_states)))

            merged_iv = []
            for st, en, cst in raw_iv:
                if en <= st:
                    continue
                if merged_iv and merged_iv[-1][2] == cst and merged_iv[-1][1] == st:
                    merged_iv[-1] = (merged_iv[-1][0], en, cst)
                else:
                    merged_iv.append((st, en, cst))

            ty = y_tab[rno - 1]
            for ki, (ss, se, cst) in enumerate(merged_iv):
                sd = se - ss
                styles_rng = states_to_styles(list(cst), cfg)
                col_hex = cfg["color_gold_hex"] if any(v > 0 for v in cst) else cfg["color_white_hex"]
                t_mat = make_text_material(txt, cfg["font_kaiti"], cfg["font_size_z3_lyrics"], styles_rng, text_color=col_hex)
                materials["texts"].append(t_mat)
                anim = make_text_animation_entry(cfg["anim_text_in_path"], cfg["anim_text_out_path"], 300000 if ki == 0 else 0, 300000 if ki == len(merged_iv) - 1 else 0, sd)
                materials["material_animations"].append(anim)
                z3_tracks[t_no].append(make_text_segment(t_mat["id"], anim["id"], ss, sd, cfg["z3_x"], ty, rc, t_render_map[t_no]))
                rc += 1

    # 5. Tracks 9..10 标题/概念卡
    card_m_segs, card_s_segs = [], []
    for ci, card in enumerate(project_cfg.get("cards", [])):
        for role, seg_list, tr_idx, base_ri in (("main", card_m_segs, 9, 14600), ("sub", card_s_segs, 10, 14700)):
            txt = card[f"{role}_text"]
            check_no_punct(f"Card_{ci}_{role}", txt)
            mat = make_text_material(
                txt, cfg["font_kaiti"], card[f"{role}_size"], [(0, len(txt), cfg["color_white_rgb"])],
                text_color=cfg["color_white_hex"], shadow_alpha=0.85, shadow_distance=6.0, shadow_smoothing=0.40,
            )
            materials["texts"].append(mat)
            anim = make_text_animation_entry(cfg["anim_text_in_path"], cfg["anim_text_out_path"], card.get("fade_in_us", 300000), card.get("fade_out_us", 300000), card["dur_us"])
            materials["material_animations"].append(anim)
            seg_list.append(make_text_segment(mat["id"], anim["id"], card["start_us"], card["dur_us"], card["tx"], card[f"{role}_ty"], base_ri + ci, tr_idx))

    # 6. 音频三轨：Track 11 BGM_A + Track 12 BGM_B + Track 13 VO
    def build_audio_track(slices: list, track_render_idx: int) -> list:
        out = []
        for sl in slices:
            fn = sl["source_file"]
            m = asset_meta[fn]
            mid = new_uuid()
            materials["audios"].append({
                "id": mid, "unique_id": m.get("unique_id", md5_str(fn)), "type": "extract_music",
                "name": fn, "duration": m["duration"], "path": f"{media_dir}/{fn}", "category_name": "local",
                "music_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, fn)), "resource_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, fn)),
                "local_material_id": m.get("local_material_id", str(uuid.uuid5(uuid.NAMESPACE_DNS, fn + "_loc"))),
                "similiar_music_info": {}, "tts_benefit_info": {"benefit_type": "none"},
            })
            fd = new_uuid(); materials["audio_fades"].append({"id": fd, "type": "audio_fade", "fade_in_duration": sl["fade_in_us"], "fade_out_duration": sl["fade_out_us"]})
            sp = new_uuid(); materials["speeds"].append({"id": sp, "type": "speed", "speed": 1.0, "mode": 0, "curve_speed": None})
            ph = new_uuid(); materials["placeholder_infos"].append({"id": ph, "type": "placeholder_info", "meta_type": "none"})
            bt = new_uuid(); materials["beats"].append({"id": bt, "type": "beats", "user_beats": [], "user_delete_ai_beats": None, "ai_beats": {"beats_path": "", "beats_url": "", "melody_path": "", "melody_url": "", "melody_percents": [0.0]}, "enable_ai_beats": False, "gear": 404, "gear_count": 0, "mode": 404})
            sc = new_uuid(); materials["sound_channel_mappings"].append({"id": sc, "type": "none"})
            vs = new_uuid(); materials["vocal_separations"].append({"id": vs, "type": "vocal_separation"})
            out.append({
                "id": new_uuid(),
                "source_timerange": {"start": sl["source_start_us"], "duration": sl["duration_us"]},
                "target_timerange": {"start": sl["target_start_us"], "duration": sl["duration_us"]},
                "render_timerange": {}, "clip": {}, "uniform_scale": {}, "material_id": mid,
                "extra_material_refs": [fd, sp, ph, bt, sc, vs], "volume": float(sl["volume"]),
                "enable_hsl": False, "track_render_index": track_render_idx, "responsive_layout": {}, "enable_adjust_mask": False, "source": "segmentsourcenormal",
            })
        return out

    bgm_a_segs = build_audio_track(project_cfg["bgm_a_slices"], 11)
    bgm_b_segs = build_audio_track(project_cfg.get("bgm_b_slices", []), 12)
    vo_segs = build_audio_track(project_cfg["vo_slices"], 13)

    tracks = [
        {"id": new_uuid(), "type": "video", "flag": 0, "attribute": 0, "segments": t0_segs},
        {"id": new_uuid(), "type": "video", "flag": 2, "attribute": 0, "segments": t1_segs},
        {"id": new_uuid(), "type": "video", "flag": 2, "attribute": 1, "segments": [vinyl_seg]},
        {"id": new_uuid(), "type": "text", "flag": 1, "segments": z4_segs},
        {"id": new_uuid(), "type": "text", "segments": z3_tracks[3]},
        {"id": new_uuid(), "type": "text", "segments": z3_tracks[4]},
        {"id": new_uuid(), "type": "text", "segments": z3_tracks[5]},
        {"id": new_uuid(), "type": "text", "segments": z3_tracks[6]},
        {"id": new_uuid(), "type": "text", "segments": z3_tracks[7]},
        {"id": new_uuid(), "type": "text", "segments": card_m_segs},
        {"id": new_uuid(), "type": "text", "segments": card_s_segs},
        {"id": new_uuid(), "type": "audio", "segments": bgm_a_segs},
        {"id": new_uuid(), "type": "audio", "segments": bgm_b_segs},
        {"id": new_uuid(), "type": "audio", "segments": vo_segs},
    ]

    draft = {
        "id": draft_uuid,
        "version": base_meta.get("version", 360000),
        "new_version": base_meta.get("new_version", "191.0.0"),
        "duration": total_dur_us,
        "fps": cfg["fps"],
        "color_space": base_meta.get("color_space", 0),
        "config": base_meta.get("config", {"zoom_info_params": {}}),
        "canvas_config": {"width": cfg["canvas_width"], "height": cfg["canvas_height"], "ratio": "16:9"},
        "tracks": tracks,
        "materials": materials,
        "keyframes": {},
        "keyframe_graph_list": keyframe_graph_list,
        "platform": base_meta.get("platform", {}),
        "last_modified_platform": base_meta.get("last_modified_platform", {}),
        "render_index_track_mode_on": True,
        "path": base_meta.get("path", ""),
        "uneven_animation_template_info": base_meta.get("uneven_animation_template_info", {}),
        "smart_ads_info": base_meta.get("smart_ads_info", {}),
        "function_assistant_info": base_meta.get("function_assistant_info", {}),
    }

    # 硬门禁校验 + 同步写入三份 JSON 并清除 .tmp/.bak
    assert t0_segs and t0_segs[0]["target_timerange"]["start"] == 0
    for a, b in zip(t0_segs, t0_segs[1:]):
        assert a["target_timerange"]["start"] + a["target_timerange"]["duration"] == b["target_timerange"]["start"]
    assert t0_segs[-1]["target_timerange"]["start"] + t0_segs[-1]["target_timerange"]["duration"] == total_dur_us

    os.makedirs(os.path.join(draft_dir, "Timelines", draft_uuid), exist_ok=True)
    payload = json.dumps(draft, ensure_ascii=False)
    for out_p in (
        os.path.join(draft_dir, "draft_info.json"),
        os.path.join(draft_dir, "draft_content.json"),
        os.path.join(draft_dir, "Timelines", draft_uuid, "draft_content.json"),
    ):
        with open(out_p, "w", encoding="utf-8") as f:
            f.write(payload)

    for cf in (
        os.path.join(draft_dir, "template-2.tmp"), os.path.join(draft_dir, "template.tmp"), os.path.join(draft_dir, "draft_content.json.bak"),
        os.path.join(draft_dir, "Timelines", draft_uuid, "template-2.tmp"), os.path.join(draft_dir, "Timelines", draft_uuid, "template.tmp"),
        os.path.join(draft_dir, "Timelines", draft_uuid, "draft_content.json.bak"),
    ):
        if os.path.exists(cf):
            os.remove(cf)

    return {"draft_uuid": draft_uuid, "duration_us": total_dur_us, "tracks": len(tracks), "texts": len(materials["texts"])}


def main():
    parser = argparse.ArgumentParser(description="通用 1920x1080 歌词拆解剪映草稿构建器")
    parser.add_argument("--config", help="项目 JSON 配置文件路径")
    parser.add_argument("--print-schema", action="store_true", help="打印最小输入配置字段示意")
    args = parser.parse_args()

    if args.print_schema:
        sample = {
            "draft_dir": "<LOCAL_WORK_DIR> Drafts/新歌工程名",
            "draft_uuid": "UUID-UPPERCASE",
            "media_dir": "C:/Videos/新歌素材目录",
            "total_duration_us": 600000000,
            "vinyl_source_file": "黑胶唱片动画.mp4",
            "asset_meta": {"example.mp4": {"width": 1920, "height": 1080, "duration": 270000000, "valid_range": [0, 270000000]}},
            "edl": [{"shot_id": "S01", "source_file": "example.mp4", "target_start_us": 0, "target_end_us": 5000000, "target_duration_us": 5000000, "source_start_us": 0, "source_end_us": 5000000, "volume": 0.0, "transition_out": "dissolve_500ms"}],
            "z4_subtitles": [{"start_us": 5000000, "end_us": 7000000, "text": "没有标点的解说短句"}],
            "lyrics_rounds": [{"group_id": "R1", "row_count": 4, "rows": [{"row_no": 1, "track": 7, "start_us": 20000000, "end_us": 80000000, "text": "繁體歌詞原文"}]}],
            "word_highlight_events": {"R1|1": [[35000000, "歌詞", 2]]},
            "cards": [{"main_text": "歌名", "sub_text": "詞 作者", "start_us": 10000000, "end_us": 15000000, "dur_us": 5000000, "tx": 0.5, "main_ty": 0.34, "sub_ty": 0.1, "main_size": 11.5, "sub_size": 4.0}],
            "bgm_a_slices": [{"source_file": "bgm.wav", "target_start_us": 0, "source_start_us": 0, "duration_us": 20000000, "volume": 0.25, "fade_in_us": 400000, "fade_out_us": 700000}],
            "bgm_b_slices": [],
            "vo_slices": [{"source_file": "vo.mp3", "target_start_us": 5000000, "source_start_us": 0, "duration_us": 15000000, "volume": 2.0, "fade_in_us": 50000, "fade_out_us": 50000}],
        }
        print(json.dumps(sample, ensure_ascii=False, indent=2))
        return

    if not args.config:
        parser.error("请提供 --config <project_config.json> 或使用 --print-schema")

    with open(args.config, "r", encoding="utf-8") as f:
        pcfg = json.load(f)
    res = build_draft(pcfg)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
