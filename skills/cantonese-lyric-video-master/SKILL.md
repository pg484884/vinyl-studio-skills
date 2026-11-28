---
name: cantonese-lyric-video-master
description: >-
  Use this skill when creating, rebuilding, or polishing Cantonese/Chinese lyric-analysis video essays in JianyingPro (剪映专业版) to benchmark broadcast quality (yoho 10-video cinematic standard + v4 character-level locking). Covers 6-agent parallel division of labor, pixel-calibrated 1920x1080 high-breathing layout, LUFS/ducking mixing with soft solo-piano natural outro, zero-punctuation subtitling, reading-white vs explanation word-by-word monotonic highlight locking, Jianying magnetic-track/encryption workarounds, and mandatory live visual QA.
---

# 粤语 / 华语歌词深度拆解视频工业级复刻 Skill（`cantonese-lyric-video-master`）

本 Skill 沉淀自对 10 条「𝒚𝒐𝒉𝒐的灵魂独白」标杆原片（5,751.9 秒 / 11,671 帧实测）及《苦瓜》v4 四轮剪映实机盲测闭环验证的完整工程体系。**任何 AI 严格按本 Skill 与 `references/`、`scripts/` 执行，均可产出同等水准的 16:9 剪映成片草稿。**

---

## 一、输入素材与封闭目录约定

开始前先盘点用户提供的封闭素材目录（严禁擅自引入目录外网络素材或原创装饰）：
1. **视频池**：演唱会 Live（绑定全部原唱段落，保证口型与现场歌声 100% 同步）、官方剧情 MV / 高清氛围空镜（讲解期铺底）。
2. **音频池**：纯净伴奏音轨（`.wav`/`.flac`/`.mp3`）、口播配音干声 + 时间轴（`.mp3`/`.srt`/现有草稿锚点）。
3. **文本与视觉池**：口播逐字文稿、完整歌词文本、底部透明化预合成黑胶唱片动画（或正方形专辑封面+黑胶）、剪映基准草稿目录与目标 UUID。

---

## 二、6 智能体一任务一专员协同流水线

若运行环境支持多智能体调度，严格按「1 人只领 1 项单一任务」拆分；单智能体依次执行以下 3 个阶段：

### Phase 1：并行四路测绘与总谱设计
1. **Agent 1 · 视觉与像素测绘专员** → 参照 [visual-and-layout-spec.md](./references/visual-and-layout-spec.md)
   - 若有参考成片，先抽帧确认画布比例、黑胶归位尺寸/坐标、`Z3/Z4` 字高及双色高亮色值；默认直接采用经实机校验的 **1920×1080 电影级高呼吸感参数**。
2. **Agent 2 · 声学与混音测绘专员** → 参照 [acoustic-and-ending-spec.md](./references/acoustic-and-ending-spec.md)
   - 用 `ffmpeg ebur128` 实测原唱段落、伴奏段落（含 5s/1s RMS 能量图排查高潮循环）及口播有效段 LUFS；按公式换算逐段剪映线性 `volume` 与 `audio_fades`。
3. **Agent 3 · 文稿清洗与逐字高亮总谱专员** → 参照 [kugua-v4-golden-reference.md](./references/kugua-v4-golden-reference.md)
   - 清洗底部简体口播字幕（中位 `8–10` 字/屏、**绝对零标点符号**、句内停顿用单空格）；
   - 将歌词转为标准港台繁体（零标点、单屏不超过 `5–6` 行）；
   - 锁定每轮 **「旁白朗读原歌词期 = 100% 纯白 `#FFFFFF`」** 与 **「进入正式讲解期 = 逐字/逐词精确变色且永久锁定 (`0→1→2`)」** 的 `(group_id, row_no, t_us, substring, level)` 事件表，并校验四态时间配比（同屏 `41.5%–54.5%` / 仅歌词 `23.6%–37.0%` / 仅解说 `16.6%–23.5%` / 留白 `<4%`）。
4. **Agent 4 · 全素材抽帧体检与原型 C 分镜专员**
   - 用 `cv2` 对全部视频生成 `12–15s` 间隔缩略联系表并**亲眼查看**：坚决剔除带不可裁除硬字幕、UP 主水印、低分辨率（`<720p`）的劣质片段；对含底端小号硬字幕的官方 MV 计算安全裁切参数（如 `scale >= 1.26, transform_y <= -0.06`）；
   - 按素材池自动路由三大原型：
     - **原型 A（纯 Live 沉浸）**：舞台 `88.7%–98.3%`；
     - **原型 B（舞台 + 意象空镜）**：空镜约半对冲舞台；
     - **原型 C（MV 叙事 + 舞台双线互切，首选）**：MV 占 **`~64%–68%`**（讲解拆解期）、演唱会舞台占 **`~27%–31%`**（原唱段强绑定 + 少量高潮/尾声呼应）、氛围空镜占 `~3%–5%`，讲解平均镜长 `ASL = 4.5–7.5s`。

### Phase 2：总控工程师装配（Agent 5 · 「大头」）
- 终止占用草稿的剪映进程并备份旧明文 `draft_info.json`；
- 将 Phase 1 四路成果汇编为标准 JSON 配置，调用 [build_jianying_draft_template.py](./scripts/build_jianying_draft_template.py) 构建 **14 轨 `1920×1080 @ 30fps`** 剪映工程，同步写入 `draft_info.json`、`draft_content.json` 与 `Timelines\<UUID>\draft_content.json` 并清理 `.tmp`/`.bak`。
- 所有剪映底层坑点严格遵循 [jianying-json-pitfalls.md](./references/jianying-json-pitfalls.md)。

### Phase 3：程序化门禁 + 实机盲测双轨验收（Agent 6）
1. **程序化硬门禁**：在打开剪映前执行 [qa_audit_draft.py](./scripts/qa_audit_draft.py)，必须 **`0` 异常**（三份 JSON SHA-256 同步、`Track 0` `gaps==0`、全文本 0 标点、原唱 0 重叠、Gate A 念词期纯白、Gate B 单字符 `0→1→2` 锁定、`ffmpeg ebur128` 混音压低 `14–18 dB`）。
2. **剪映实机视觉盲测**：打开剪映专业版确认零弹窗与准确总时长，**使用全屏播放器进度条安全跳转**（严禁 `Type(clear=True)`），截取至少 4 帧（开篇标题卡、纯唱舞台、旁白念词纯白瞬间、讲解逐字变色瞬间、尾声衰减与波形）并用 `read_file` 亲眼核验；若存在任何挡人、字距异常、底框失效或结尾炸响问题，立刻打回 Agent 5 返工直至 **`APPROVED`**。

---

## 三、不可妥协的 8 条质量铁律

1. **全片零标点符号**：字幕、繁体歌词、标题卡、概念卡禁止一切中英文标点（停顿统一用空格，连标题卡也不加 `《》`）。
2. **零唱讲重叠与黑胶先落位**：伴奏 `0s` 先行播放 → 黑胶出袋旋转后完全滑落归位左下角（如 `4.633s`）→ 口播才起播；原唱片段播放期间，口播音轨、伴奏轨与底部字幕交集严格等于 `0 us`。
3. **念词不变色，讲解逐字锁定**：原唱与旁白朗读原词期间歌词 `100%` 纯白；进入讲解后讲到哪几个字/词才精确点亮金黄 `#FFFFA7` 或薄荷青绿 `#94FFBE`，且一旦变色即永久锁定至清场。
4. **电影级高呼吸感 16:9 排版**：`1920×1080` 下，黑胶居左下角（`scale=0.3203, tx=-0.7351, ty=-0.6583`）；繁体楷体歌词居右四分之一中轴（`tx=+0.5000`, `size=4.3`）；底部解说居底中（`ty=-0.7700`, `size=3.8`）配轻透圆角黑框（`alpha=0.72`）。
5. **素材 100% 抽帧净选**：未亲眼查看联系表核验前，不得直接引用未知视频源。
6. **声学 16 dB Ducking 与自然尾奏**：口播配平 `-16.0 LUFS`（`fade=50ms` 防吞字）；伴奏压在 `-32.0 LUFS`；片尾必须切换柔和间奏/前奏与原曲纯器乐尾奏交叉淡化，旁白结束后留 `3–4s` 纯琴声自然衰减至静音 + `2s` 画面缓黑（严禁放着高潮副歌突然截断）。
7. **剪映主轨防磁吸与亮边控制**：`Track 0` 必须首尾无缝 `gaps == 0`；`500ms` 交叉叠化全部放在独立 `Track 1`（`flag=2, render_index=1`）用 `KFTypeAlpha` 过渡；Chroma2 保留 11 键结构并设 `intensity_value=0.40, edge_smooth_value=0.20, check_flag=62978047`。
8. **实机操控安全红线**：严禁向剪映窗口发送 `Ctrl+A`、`Delete`、`Backspace` 或 `Type(clear=True)`，防止误清空时间轴触发自动保存覆盖。
