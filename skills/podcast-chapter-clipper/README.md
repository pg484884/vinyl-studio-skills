# 播客长视频金句切条与章节工具 (`podcast-chapter-clipper`)

纯 Python 标准库实现，零第三方依赖，秒级把长视频/播客字幕拆出 B 站章节目录与高光短视频切片方案。

## 使用方式
```bash
# 1. 生成切条方案、B站章节与 FFmpeg 批切脚本
python scripts/clip_planner.py "播客.srt" --top 5 -o "./plan_out"

# 2. 若本机有 ffmpeg，直接一步渲染出 MP4 切片
python scripts/clip_planner.py "播客.srt" --top 5 -o "./clips_out" --render "播客.mp4"

# 3. 启动可视化黑胶工作台
python scripts/launch.py
```
