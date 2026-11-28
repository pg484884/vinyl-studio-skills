# 剪映专业版 11.x / 11.9+ JSON 工程与自动化实操避坑手册

本手册记录了实战中踩过、定位并已 100% 验证解决的所有剪映桌面版工程坑点。**写工程或实机 QA 前必须逐条核对。**

---

## 1. 草稿双文件与自动加密机制
- 剪映打开草稿后会自动加密 `draft_content.json`（及 `Timelines\<UUID>\draft_content.json`），同时生成/使用运行时备份 `template-2.tmp`、`draft_content.json.bak`；而**未加密完整明文常保留于根目录 `draft_info.json`**（打开新构建草稿前）。
- **正确写入姿势**：
  1. 修改前必须先终止所有剪映进程（`taskkill /IM JianyingPro.exe /F`）并备份 `draft_info.json`；
  2. 将完整明文 JSON **字节级一致地同时写入 3 个路径**：
     - `<draft_dir>\draft_info.json`
     - `<draft_dir>\draft_content.json`
     - `<draft_dir>\Timelines\<DRAFT_UUID>\draft_content.json`
  3. **必须删除**根目录及 `Timelines\<DRAFT_UUID>\` 下残留的 `template-2.tmp`、`template.tmp`、`draft_content.json.bak`（否则剪映会优先读取旧缓存跳过新 JSON）；
  4. **切勿粗暴篡改或破坏已加密的 `draft_meta_info.json`**：保留原合法 `draft_meta_info.json` 让剪映启动时自动刷新元数据。

---

## 2. 【致命坑】`Track 0` 主视频轨磁吸塌缩
- **故障现象**：若把 A/B 轮切镜头交替放到 `Track 0` 与 `Track 1`，导致 `Track 0` 留有空白间隙（哪怕只有零点几秒），剪映打开时会因为主轨默认开启“磁吸”将 `Track 0` 所有片段**强行向左紧缩拼在一起**，造成全片画面提前错位、末尾几分钟直接变黑屏！
- **唯一稳妥解法**：
  - **主轨 `Track 0`（`flag=0, attribute=0, render_index=0`）必须 100% 首尾无缝铺满 `[0, TOTAL_DURATION_US]`（`gaps == 0`）**；
  - 所有 `500ms` 交叉叠化统一放在独立的画中画叠加轨 **`Track 1`（`flag=2, attribute=0, render_index=1`）**：
    - 优先取后镜 `S_{i}` 的前导 `500ms` 预备段 `[t_cut - 500000, t_cut]`，配合 `KFTypeAlpha` 线性 `0.0 → 1.0` 淡入；
    - 若后镜源片起点恰好卡在安全下界（无 `-500ms` 余量），改取前镜 `S_{i-1}` 的延续退场段 `[t_cut, t_cut + 500000]`，配合 `KFTypeAlpha` 线性 `1.0 → 0.0` 淡出。
    - `Track 1` 静音 `volume=0.0`，叠化全过程下层 `Track 0` 保持 `alpha=1.0`，杜绝叠化中点亮度塌陷黑闪。

---

## 3. 【隐形坑】Chroma2 绿幕/白底抠像版本与 11 键结构
- 剪映 11.x 自动升级后（如 `11.8 → 11.9.1.14906`），`chromas[].path` 必须精确指向本机当前剪映安装目录下的 `Resources/Chroma2`（例如 `<LOCAL_WORK_DIR> `check_flag` 必须为 **`62978047`**，否则黑胶外圈白底无法抠除直接变成白方块遮挡屏幕。
- **消除黑胶封面 `1px` 亮边**：将 `MaterialChroma` 11 键参数设为：
  - `color: "#ffffffff"`, `intensity_value: 0.40`, `shadow_value: 0.15`, `edge_smooth_value: 0.20`, `spill_value: 0.15`, `should_transfer_color: true`, `version: "v2"`。
- **黑胶轨层级**：`Track 2` 设 `flag=2, attribute=1, render_index=2`，严格高于 `Track 0 (0)` 与 `Track 1 (1)`。

---

## 4. 【渲染坑】文本底框（`background_*`）、投影与富文本多色 `styles`
- 剪映 11.9.1 外部 JSON 写入文本黑色圆角底框与投影时，必须同步满足：
  1. `materials.texts[].check_flag = 55`（`7 | 16(background) | 32(shadow)`）；
  2. 在 `texts[]` 顶层声明 `background_style=1, background_color="#000000", background_alpha=0.72, background_round_radius=0.12, background_width=0.10, background_height=0.14, background_horizontal_offset=0.0, background_vertical_offset=0.0`；
  3. 投影需同时写入 `texts[]` 顶层（`has_shadow, shadow_color, shadow_alpha, shadow_distance, shadow_smoothing, shadow_point, shadow_angle`）以及 `content.styles[].shadows` 数组；
  4. **同句内逐字多色（白/金/青绿）**：`content.styles` 按字符左闭右开索引 `[start, end]` 拆分为无重叠连续区间，每段 `size` 与顶层 `font_size` 严格保持一致，`font.path` 精确写全路径正斜杠格式。

---

## 5. 【Windows / PowerShell 环境坑】
1. **OpenCV 中文路径**：Windows 下 `cv2.imread(path)` 与 `cv2.imwrite(path)` 无法读写含中文路径（如 `（无密码）`、`苦瓜`）；**一律改用 `cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)` 与 `cv2.imencode('.jpg', img)[1].tofile(p)`**。
2. **PowerShell 5.1 命令串联**：Windows 默认 PowerShell 5.1 不识别 bash 的 `&&`，且 `python -c "..."` 易被吞引号；多步执行请用 `; if ($LASTEXITCODE -eq 0) { ... }` 或写独立 `.py` 文件执行。
3. **FFmpeg 路径缺失**：若系统 `PATH` 未配置 `ffmpeg`，优先通过 Python `imageio_ffmpeg.get_ffmpeg_exe()` 获取，或读取剪映安装目录 `<JianyingPro_Ver>\ffmpeg.exe`。
4. **简转繁无三方库兜底**：当环境未安装 `opencc`/`zhconv` 时，必须在脚本中内建覆盖全歌词语境的精准港台繁体映射（尤其注意一简对多繁：`乾杯` 非 `幹杯`、`透著` 非 `透着`、`裡木紋`、`忽爾明瞭了`、`什麼`），并逐行静态校验。

---

## 6. 【实机 QA 致命操作坑】禁用 `Type(clear=True)` 与预览错帧甄别
- **严禁误删时间轴**：剪映播放器下方的时间码框单击后**不会自动进入可编辑态**。如果使用 GUI 工具执行 `Type(clear=True)`，发送的 `Ctrl+A` + `Backspace/Delete` 会直接作用于时间轴面板，瞬间**清空全片所有轨道**并触发自动保存覆盖 `draft_content.json`！
  - **正确安全跳转方式**：点击播放器右下角“全屏预览”按钮，直接按时间比例点击底部横向蓝色进度条 + 左/右方向键逐帧微调；或者拖动顶部空白标尺游标，绝对不发送任何清空/删除按键。
- **预览解码缓存滞后**：连续大幅度拖动时间轴后，剪映预览窗偶发滞后 1 帧或显示上一跳底图的 GPU 缓存，判断底层画面归属应以静止 1–2 秒刷新后、以及 `draft_info.json` 与原片 `ffmpeg` 抽帧对照为准。

---

## 7. 【零 VIP 免费导出必做规范】消除剪映 11.9+ 会员权益锁
剪映 11.9+ 导出弹窗底部若出现 `会员权益: N 项 | 限时折扣，立即开通`，则必须消除全部隐藏 VIP 权益才能免费导出 MP4。经实机验证，以下 3 项为高发触发点，**生成草稿时须直接采用零 VIP 等效实现**：
1. **替代 `Chroma2` 色度抠图 → 预抠透明通道 RGBA `qtrle` `.mov`**：
   - 使用 Python（`cv2` 四向边框泛洪 `mn >= 196` 且 `max-min <= 18` + `1px` 腐蚀与 `3x3` 羽化）从白底黑胶源视频提取精确 Alpha 遮罩，通过 FFmpeg 编码为 **`-c:v qtrle -pix_fmt argb` `.mov`**（分段生成 `0–6s` 滑出开场段 + `225 帧 = 7.500s` 循环转动段并无缝拼接平铺全片至 `TOTAL_DURATION_US`）。
   - `materials.chromas` 保持为空 `[]`，剪映 11.9.1 原生支持 `qtrle` Alpha 通道且完全免费无白边黑框。
2. **替代云端缓动曲线 `三次方缓动`（`resource_id: 7416288623613448715`）→ 16 步密集线性采样**：
   - `keyframe_graph_list` 保持为空 `[]`；对 `KFTypePositionX/Y`、`KFTypeScaleX/Y` 在 `[2100000, 4633333] us` 之间按 `s(u) = 3u^2 - 2u^3`（`u = k/16, k=0..16`）采样写入 `curveType="Line"` 关键帧，视觉顺滑度一致且零 VIP 依赖。
3. **替代贴纸入/出场动画 `渐显`/`渐隐`（`6724916044072227332` / `6724919382104871427`）→ 原生 `KFTypeAlpha` 关键帧**：
   - `materials.material_animations[]` 仅保留空壳 `{"id": uuid, "type": "sticker_animation"}`（不挂 `animations` 数组）；
   - 文本淡入淡出改在所属 segment 的 `common_keyframes` 中直接写入线性 `KFTypeAlpha`（`0.0 → 1.0` 与 `1.0 → 0.0`，注意首尾时间戳严格递增且不超越段长）。
