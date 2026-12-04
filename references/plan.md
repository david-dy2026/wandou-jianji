# 配置清单

这是本条视频的内容清单，AI 根据素材填写。所有字幕、图片、场景时间均相对于传入 `video` 的变速前时间线。原片已变速或未要求再变速时设 `speed: 1.0`。占位路径必须替换，示例台词不能当作用户内容。

```json
{
  "video": "<主视频或cut.mp4路径>",
  "output": "<素材文件夹>/成片预览.mp4",
  "work_dir": "<scratch工作目录>",
  "speed": 1.0,
  "volume": 1.3,
  "sfx": true,
  "subtitles": [
    [0.16, 3.40, "最近看到一句话\n我觉得所有用 AI 的人**都应该记住**"]
  ],
  "hooks": [
    {"start": 4.6, "end": 9.6, "text": "别从零写 · 先搜开源", "y": 240}
  ],
  "capsules": [
    {"start": 0.0, "end": 20.0, "cn": "中文模块", "en": "skill-name"}
  ],
  "images": [
    {"start": 10.0, "end": 12.5, "paths": ["<图片路径>"], "mode": "single", "crop_phone": true, "blur_preset": "auto_wechat"}
  ],
  "cards": [
    {"start": 4.6, "end": 9.6, "type": "compare", "bad": "从零开始写代码", "good": "先搜现成「开源项目」", "good_sub": "成熟轮子 · 拿来即改", "strike_bad": true},
    {"start": 11.0, "end": 15.8, "type": "terminal", "title": "debug.log", "lines": ["Round 1: TypeError...", "Round 8: 依然报错"]},
    {"start": 16.0, "end": 24.5, "type": "github", "repo": "owner/project", "stars": "18.4k", "badge": "MIT 开源", "desc": "成熟稳定", "bullets": ["上万人验证", "免费直接改"]},
    {"start": 25.0, "end": 32.0, "type": "list", "title": "常见场景", "items": ["自动整理表单", "自动汇总日报"], "highlight_idx": 1},
    {"start": 32.2, "end": 43.0, "type": "stat", "left_label": "从零手写", "left_val": "折腾一晚上", "right_label": "开源微调", "right_val": "十几分钟跑通"},
    {"start": 44.0, "end": 51.5, "type": "formula", "badge": "两步公式", "step1": "先搜同类高星开源", "step2": "拿来微调跑通"}
  ]
}
```

图片支持 `single`、`dual`、`scroll_left`；打码使用归一化 `blur_boxes` 或 `auto_wechat` 预设，但预设不能保证任意截图布局都遮挡准确，必须核对。卡片支持 compare、terminal、github、list、stat、formula。
