# 视觉、像素测绘与电影级高呼吸感排版规范

本规范结合 10 条「𝒚𝒐𝒉𝒐的灵魂独白」样板实测与四轮剪映 11.9.1 实机像素校验定型，直接面向 `1920×1080 @ 30fps`（`ratio="16:9"`）画布。

---

## 1. 坐标系与剪映 `font_size` 实机换算真值

### 1.1 归一化坐标系映射（`[-1, 1]`）
剪映 `clip.transform` 原点 `(0.0, 0.0)` 在画布正中心，`x` 向右为正（`-1` 左缘，`+1` 右缘），`y` 向上为正（`+1` 顶缘，`-1` 底缘）：
- `jy_x = 2.0 * x_norm - 1.0`
- `jy_y = 1.0 - 2.0 * y_norm`
- 逆推屏幕像素位置（1080p）：
  - `x_px = (jy_x + 1.0) * 0.5 * 1920`
  - `y_px = (1.0 - jy_y) * 0.5 * 1080`

### 1.2 剪映 `1920×1080` 实机 `font_size` 换算常数
> **核心避坑实测**：在剪映 11.9.1 的 `1920×1080` 画布下，字体真实像素高度近似 **`≈ 10.0 ~ 10.3 px / font_size 单位`**（例如 `font_size=3.8` ≈ `39.1 px`，`font_size=4.3` ≈ `41.5–43.9 px`，`font_size=11.5` ≈ `105.5 px`）。切勿套用 Pt 字号如 `14`/`32` 直接写入 `font_size`，否则文字会放大 3 倍撑爆屏幕。

---

## 2. 四层 Z-Order 画面规范

### Layer 0 / Z1：底层视频双轨（`Track 0` + `Track 1`）
- **`Track 0`（`flag=0, attribute=0, render_index=0`）**：铺满全片 `[0, TOTAL_DURATION_US]`，`gaps == 0`。对自带底部小号硬字幕的官方 MV（如 `1080p` 宽屏源），按实测字幕高度施加 `scale >= 1.26, transform_y <= -0.06` 将硬字完全推出画布底缘外。
- **`Track 1`（`flag=2, attribute=0, render_index=1`）**：专用于承载 `500ms` 交叉叠化过渡片段，严禁高于黑胶层 `render_index=2`。

### Layer 1 / Z2：左下角常驻黑胶唱片角标（`Track 2`）
- `flag=2, attribute=1, render_index=2`。
- 以 `1920×1080` 白底预合成 `黑胶唱片动画.mp4`（内含正方形封面 `843×843 px`，黑胶右伸至 `1577 px`）为例：
  - `0 ~ 2,100,000 us`：居中满幅出袋与旋转 `transform=(0.0, 0.0), scale=(1.0, 1.0)`；
  - `2,100,000 ~ 4,633,333 us`：三次方缓动（`FreeCurveIn` → `FreeCurveOut`，绑定顶层 `keyframe_graph_list` 4 项 `resource_id="7416288623613448715"`）平滑缩移至**左下角精致角标位**：
    - **`VINYL_FINAL_SCALE = 0.3203`**（封面实际高度 `270 px` / 占高 `25%`）
    - **`VINYL_FINAL_X = -0.7351`**（封面左缘 `56 px`，黑胶最右缘止步 **`452 px` / 23.5% W**）
    - **`VINYL_FINAL_Y = -0.6583`**（封面顶缘 `760 px`，底缘 `1030 px`，留底边距 `50 px`）
  - **结尾缓黑同步淡出**：在 `KFTypeAlpha` 末尾 `[TOTAL_DURATION_US - 2,000,000, TOTAL_DURATION_US]` 从 `1.0` 线性降至 `0.0`。
- 若换用其他尺寸的黑胶素材，只需测量源素材的 `cover_px_h`、`center_x_norm`、`center_y_norm` 与黑胶右突出量，使缩放后封面控制在 `250–280 px`、右缘 `<= 470 px`、底边留 `45–55 px` 即可。

### Layer 2 / Z3：右四分之一高呼吸感繁体歌词与标题卡（`Tracks 4–10`）
- **字体**：统一使用港台繁体字形全覆盖的书法楷体（Windows 已实测 **`C:/Windows/Fonts/STKAITI.TTF`** 对全部港台繁体无缺字），`alignment = 1`（居中对齐），`border_width = 0.0`，柔和黑影（`has_shadow=True, shadow_color="#000000", shadow_alpha=0.72, shadow_distance=4.0, shadow_smoothing=0.38, shadow_angle=-45.0`）。
- **字号与空间定位**：
  - `FONT_SIZE_Z3_LYRICS = 4.3`（实机 `~42–44 px`，文本视觉总占比控制在 `<= 15%` 消除拥堵）；
  - **`Z3_X = +0.5000`**（对应画布 `1440 px` 右四分之一中轴）：短句（7 字）左界退至 `~1276 px`，彻底离开居中歌手头肩；最长 15–17 字句左右边界落在 `[1121, 1771] px`，右缘留足 `149–192 px`（`7.8%–10%`）安全白边；
  - 纵向严格预留 **`21%–24%` 顶部空间**与 **`43%–46%` 底部视口空间**（绝不与底部解说或左下角黑胶碰撞）：
    - 4 行：`Z3_Y_4LINES = [0.5200, 0.3200, 0.1200, -0.0800]`（对应 `y_norm = [0.24, 0.34, 0.44, 0.54]`）
    - 5 行：`Z3_Y_5LINES = [0.5800, 0.4000, 0.2200, 0.0400, -0.1400]`（对应 `y_norm = [0.21, 0.30, 0.39, 0.48, 0.57]`）
  - **PIL 自动化边界硬检**：出片前用 `ImageFont.truetype(FONT_KAITI, int(round(4.3 * 10.5)))` 校验全歌词每行 `left_px >= 820.0` 且 `right_px <= 1860.0`。
- **三态色值与单字符级状态机**：
  - `level 0` 常态白：**`#FFFFFF`**（`[1.0, 1.0, 1.0]`）
  - `level 1` 讲解金黄：**`#FFFFA7`**（`[1.0, 1.0, 0.6549]`）
  - `level 2` 词眼薄荷青绿：**`#94FFBE`**（`[0.5804, 1.0, 0.7451]`）
  - **单调锁定逻辑**：对每行维护 `char_states = [0] * len(txt)`。在原唱期与旁白朗读原歌词期间保持全 `0`（纯白）；进入正式讲解后，每到达事件 `(t_us, substring, level)`，只更新 `char_states[p] = max(char_states[p], level)`，再通过 `states_to_styles()` 将相邻同色字符压成剪映富文本 `styles[]` 区间（合并相邻相同全行状态以消除闪烁）。
- **标题卡与中段/尾声概念卡（`Tracks 9–10`）**：
  - 与 `Z3` 歌词严格 `0 us` 交集，统一居中于 `tx = +0.5000`（零标点、无 `《》`，强化阴影 `shadow_alpha=0.85, shadow_distance=6.0, shadow_smoothing=0.40`）：
    - 开篇歌名卡：`main_size=11.5, main_ty=0.34` / `sub_size=4.0, sub_ty=0.10`
    - 中段/尾声概念卡：`main_size=9.2~10.5, main_ty=0.30` / `sub_size=3.8, sub_ty=0.08`

### Layer 3 / Z4：底部居中简体解说条（`Track 3`, `flag=1`）
- **字体**：现代无衬线简体黑体（`<LOCAL_WORK_DIR> = 3.8`**（实机 `~39 px`），`alignment = 1`。
- **坐标**：`Z4_X = 0.0`, **`Z4_Y = -0.7700`**（`y_norm = 0.885`，水平净空远避左下黑胶）。
- **通透半透明圆角黑框**（`check_flag = 55`）：
  ```json
  {
    "background_style": 1,
    "background_color": "#000000",
    "background_alpha": 0.72,
    "background_round_radius": 0.12,
    "background_width": 0.10,
    "background_height": 0.14,
    "background_horizontal_offset": 0.0,
    "background_vertical_offset": 0.0
  }
  ```
- **文案纪律**：单句中位 `8–10` 字（尽量 `<= 15` 字），严禁任何标点，句内气口用单个半角空格替代；物理口播停止而需视觉衔接时，`display_end_us` 可平滑延至下句启口（不超过原唱边界）。
