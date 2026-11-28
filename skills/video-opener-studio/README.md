# 爆款短视频三秒开场拆解编导 (`video-opener-studio`)

纯 Python 标准库实现，零第三方依赖，离线提升抖音/快手/B站视频前 3 秒完播率。

## 快速开始
- **启动可视化工作台**：`python scripts/launch.py`
- **命令行诊断文案或 SRT**：`python scripts/opener_scorer.py analyze "台词.txt" -o "复刻脚本.md"`
- **单句快速测分**：`python scripts/opener_scorer.py analyze --text "你的开头第一句话"`
