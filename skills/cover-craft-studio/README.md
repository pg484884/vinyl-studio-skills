# 爆款视频封面排版生成器 (`cover-craft-studio`)

零外部依赖、全浏览器离线渲染导出原分辨率高清 PNG/JPG 视频封面（无水印）。

## 快速启动
```bash
python scripts/launch.py
```
或者直接通过命令行预填文案启动：
```bash
python scripts/launch.py --title "为什么你的视频[没流量]" --subtitle "3个致命排版误区一次看懂" --ratio 9:16 --style douyin-pop
```

## 平台安全区说明
开启左侧「平台防遮挡安全区」后，画布会以虚线标出抖音右侧互动按钮与底部字幕区、B站右下角时长角标区；点击「导出高清图片」时会自动屏蔽参考线，仅导出纯净成品。
