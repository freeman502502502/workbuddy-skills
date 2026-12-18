# 工作流细则

## 配置字段

```jsonc
{
  "name": "草稿名",                 // 必填
  "video": "C:/.../video.mp4",      // 必填，源视频
  "bgm": "C:/.../music.flac",       // 可空；有则进音频轨
  "width": 1920, "height": 1080,    // 不填取源视频；4K 建议 1920x1080
  "drafts_root": null,              // 可指定草稿根目录；null=剪映默认目录
  "cut_start": 0,                   // 裁掉前 N 秒
  "cut_end": null,                  // 保留到 N 秒；null=视频末尾
  "pregraded_file": null,           // ffmpeg 预调色/降分辨率成片；有则跳过草稿内滤镜
  "fit_to_audio": true,             // true => 目标时长 = 音频时长
  "audio_duration": null,           // 不填自动探测
  "speed": null,                    // 不填自动算 = 保留时长 / 目标时长
  "target_duration": null,          // fit_to_audio=false 时可用
  "mute_original": true,            // 视频原声静音
  "bgm_volume": 0.85,
  "filters": [                      // 草稿内滤镜；pregraded_file 有就写 []
    {"name": "清晰明亮", "intensity": 85.0},
    {"name": "复古蓝调", "intensity": 55.0}
  ],
  "subtitles": [                    // 没有字幕就写 []
    {"text": "出发，往湖的方向", "start": 0, "end": 11}
  ],
  "subtitle_style": {
    "font": "风铃悠悠",
    "size": 8.0,
    "color": [1.0, 0.83, 0.0],
    "bold": true,
    "border_color": [0.0, 0.0, 0.0],
    "border_width": 50.0,
    "transform_y": -0.78
  },
  "beat": {
    "enabled": false,
    "beats_json": null,             // detect_beats.py 输出
    "group_size": 4,                // 每 4 个强拍一小节
    "min_cut": 1.0,                 // 过滤异常首拍
    "shuffle": true,
    "shuffle_seed": 20261207,
    "transition": "抖动",
    "transition_duration": "0.4s"
  },
  "manifest": null                  // 不填 = 配置文件同名.manifest.json
}
```

## 命令模板

本机托管 Python：

```bash
PY="C:/Users/Administrator/.workbuddy/binaries/python/versions/3.13.12/python.exe"
```

生成草稿：

```bash
"$PY" build_music_draft.py config.json
```

节拍检测：

```bash
"$PY" detect_beats.py --audio "music.flac" --out "beats.json"
```

验证草稿：

```bash
"$PY" "E:/WorkBuddy/2026-10-24-14-56-05/work/jy.py" inspect "草稿名"
```

## 案例 A：大镜湖骑行·配乐版

需求：裁掉前 3 分钟、去原声、配《硬币》、黄色忽悠字体字幕、视频加速到音频等长、调亮清晰 + 天空调深蓝、先不导出。

关键配置：

```jsonc
{
  "name": "大镜湖骑行·配乐版",
  "video": "C:/Users/Administrator/Desktop/AI编辑/保留 (8).mp4",
  "bgm": "C:/Users/Administrator/Desktop/AI编辑/汪峰+-+硬币.flac",
  "width": 1920, "height": 1080,
  "cut_start": 180,
  "fit_to_audio": true,
  "mute_original": true,
  "bgm_volume": 0.85,
  "filters": [
    {"name": "清晰明亮", "intensity": 85},
    {"name": "复古蓝调", "intensity": 55}
  ],
  "subtitle_style": {
    "font": "风铃悠悠", "size": 8.0,
    "color": [1.0, 0.83, 0.0], "bold": true,
    "border_width": 50.0, "transform_y": -0.78
  },
  "subtitles": [ /* 13 条，按加速后时间轴 */ ]
}
```

参数：源 600.13s，裁 180s 后 420.13s，音频 231.19s，`speed ≈ 1.8171`。
最终因 4K 重编码过慢，先用 ffmpeg 降 1080p 并调色成 `调色_大镜湖.mp4`，草稿里改填 `pregraded_file`，`filters: []`。

## 案例 B：MJ-卡点打乱版

需求：原视频加速到音频时长、按音乐踩点切分、随机打乱、加抖动转场。

关键配置：

```jsonc
{
  "name": "MJ-卡点打乱版",
  "video": "C:/Users/Administrator/Desktop/100MEDIA/REC-0025-A.mp4",
  "bgm": "C:/Users/Administrator/AppData/Local/JianyingPro/User Data/Cache/music/1862334781c8b4915461793ce8734472.mp3",
  "width": 3840, "height": 2160,
  "cut_start": 0,
  "fit_to_audio": true,
  "mute_original": true,
  "filters": [],
  "subtitles": [],
  "beat": {
    "enabled": true,
    "beats_json": "E:/WorkBuddy/2026-10-24-14-56-05/work/mj_beats.json",
    "group_size": 4,
    "min_cut": 1.0,
    "shuffle": true,
    "shuffle_seed": 20261207,
    "transition": "抖动",
    "transition_duration": "0.4s"
  }
}
```

参数：视频 541.23s，音频 322.59s，`speed ≈ 1.6778`；115 段；每段 `source_start = t * speed`，`source_dur = (t_next - t) * speed`；用实际 `seg.target_timerange.duration` 推进游标。

## 验收清单

- 草稿目录存在：`get_default_drafts_root()/<name>/draft_info.json`
- 视频轨 ≥1 段；BGM 在 `audio` 轨；字幕在 `text` 轨
- 总时长 ≈ 目标时长（误差 < 0.5s）
- 剪映 11.9.3 能打开，无「升级」提示
- 未导出（除非用户明确要求）
