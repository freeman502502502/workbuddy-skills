---
name: jianying-music-draft-builder
description: 把本地视频配 BGM 生成剪映草稿时使用。触发场景：裁掉片头、调亮调清晰、天空加深蓝、配背景音乐、按音频时长变速、加黄色/指定字体字幕、按音乐节拍切分打乱并加抖动转场。只生成草稿，默认不导出。依赖本地 jianying-editor 技能与剪映 11.9.3。
agent_created: true
---

# 配乐视频草稿生成器

## Overview

把「视频 + 音乐 + 字幕/调色/节拍打乱」的要求转成一份可复用的 JSON 配置，调用 `pyJianYingDraft` 生成剪映草稿。解决每次重新交代裁切、调色、变速、字幕样式、踩点打乱的问题。

## When to use

用户出现以下任一表述时触发：

- 「把这段视频裁到 X 分之后，配这首 BGM，生成剪映草稿」
- 「调亮调清晰，天空加深蓝，配乐，加字幕，先不导出」
- 「视频加速到和音频一样长」
- 「按音乐踩点切分、随机打乱、加抖动转场」
- 「用忽悠字体、黄色字幕」

不触发：纯导出、纯去水印、抖音产线（走 `douyin-video-pipeline`）、剪映版本修复（单独处理）。

## Hard constraints

1. **默认不导出**。只有用户明确说「导出」才执行导出。
2. **素材用本地绝对路径**。BGM 必须是音频文件，不能把视频当音频轨。
3. **本地剪映固定 11.9.3**。草稿打不开先处理版本，不要靠反复升级。
4. **业务脚本放项目根目录**，不要写进 `jianying-editor` 技能目录。
5. 4K 素材在剪映里变速/预览会卡；优先用 ffmpeg 预降到 1080p 或预调色，再生成草稿。MJ 那种「只变速不重编码」可直接在草稿内设 `speed`。
6. 本机托管 Python 已装 `numpy` / `pymediainfo` / `uiautomation`。换机器先补：`pip install numpy pymediainfo uiautomation`。

## Workflow

### 1. 收集参数

最少需要：

- `video`：源视频路径
- `bgm`：音乐路径
- `cut_start`：裁掉前多少秒
- 目标：通常「加速到与音频等长」
- 字幕：用户提供 SRT/文本才加；没给就问，不要凭空编

可选：

- `pregraded_file`：已由 ffmpeg 调色/降分辨率的成片，有它就跳过草稿内滤镜
- `filters`：默认 `清晰明亮 85` + `复古蓝调 55`
- `beat`：踩点切分/打乱/转场
- `width` / `height`：默认取源视频，4K 建议显式写 1920×1080

### 2. 写配置

复制 `assets/config.example.json` 到项目根目录，按参数改写。字段含义见 `references/workflow.md`。

### 3. 检测节拍（需要打乱时）

复制 `assets/detect_beats.py` 到项目根目录，运行：

```bash
python detect_beats.py --audio "音乐路径" --out "beats.json"
```

读取输出的 `strong` 时间数组，填进配置的 `beat.beats_json`。

### 4. 生成草稿

复制 `assets/build_music_draft.py` 到项目根目录，运行：

```bash
python build_music_draft.py 配置.json
```

脚本会：

- 自动探测视频/音频时长
- 计算 `speed = 保留视频时长 / 音频时长`
- 建视频轨、音频轨、字幕轨
- 写入滤镜并修正 `materials.filters`
- 保存草稿并输出 manifest

### 5. 验证

```bash
python work/jy.py inspect "草稿名"
```

或在剪映 11.9.3 里打开确认：视频轨有片段、BGM 在音频轨、字幕轨存在、时长正确。**不导出**。

## Decision rules

| 用户要求 | 配置 |
|---|---|
| 裁掉前 3 分钟 | `cut_start: 180` |
| 加速到与音频一样长 | `fit_to_audio: true` |
| 去原声 | `mute_original: true` |
| 调亮清晰 + 深蓝天空 | `filters: [清晰明亮 85, 复古蓝调 55]` |
| 已有 ffmpeg 调色成片 | `pregraded_file` 填路径，`filters: []` |
| 黄色忽悠字体字幕 | `subtitle_style.font: 风铃悠悠`，`color: [1, 0.83, 0]` |
| 每小节切分打乱 | `beat.enabled: true`，`group_size: 4`，`shuffle_seed` 固定 |
| 抖动转场 | `beat.transition: 抖动`，`transition_duration: 0.4s` |

## Resources

- `references/workflow.md`：完整字段说明、两条实际案例（大镜湖 / MJ）、命令模板
- `references/api-notes.md`：`pyJianYingDraft` 关键 API、滤镜修复、变速游标、踩坑
- `assets/config.example.json`：配置模板
- `assets/build_music_draft.py`：配置驱动的草稿生成器
- `assets/detect_beats.py`：频谱通量节拍检测

## Pitfalls

- `speed` 与 `source_timerange` 同时给时，底层会用 `source.duration / speed` 覆盖 `target_timerange.duration`；游标必须按 `seg.target_timerange.duration` 推进，否则片段重叠。
- 小节线里 `<1s` 的异常首拍要过滤，否则第 1 段只有 0.07s。
- `pyJianYingDraft.add_filter()` 把滤镜写进 `materials.effects`，剪映读的是 `materials.filters`；生成器保存后会自动修正。
- `add_text_simple()` 的 `start_time` / `duration` 传浮点秒即可；`int` 会被当成微秒。
- 字幕 `transform_y` 取 -0.78 左右才在画面底部；默认 -0.8。
