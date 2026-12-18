# API 与踩坑笔记

依赖技能：`~/.workbuddy/skills/jianying-editor`。脚本必须把它的 `scripts/` 和 `scripts/vendor/` 加进 `sys.path`：

```python
skill_root = os.getenv("JY_SKILL_ROOT") or os.path.expanduser("~/.workbuddy/skills/jianying-editor")
sys.path.insert(0, os.path.join(skill_root, "scripts"))
sys.path.insert(0, os.path.join(skill_root, "scripts", "vendor"))
import pyJianYingDraft as draft
from jy_wrapper import JyProject, get_default_drafts_root
```

## 初始化

```python
p = JyProject(name, width=W, height=H, overwrite=True)
p._ensure_track(draft.TrackType.video, "VideoTrack")
```

`JyProject` 默认 `overwrite=True`；已有草稿损坏会自动修复。分辨率显式给 1920×1080 可避免 4K 素材导致工程跟着变 4K。

## 时间单位

`utils.formatters.safe_tim()`：

- `int` → 微秒
- `float` → 秒
- `"1m2.5s"` / `"00:01:02"` → 秒

脚本里统一用 `int(seconds * 1_000_000)` 最稳。

## 视频片段

```python
mat = draft.VideoMaterial(path)          # duration 单位微秒
seg = draft.VideoSegment(
    mat,
    draft.Timerange(int(cursor * 1e6), int(target_dur * 1e6)),
    source_timerange=draft.Timerange(int(src_start * 1e6), int(src_dur * 1e6)),
    speed=speed,
    volume=0.0,                          # 去原声
)
p.script.add_segment(seg, "VideoTrack")
```

关键：同时给 `source_timerange` 和 `speed` 时，底层执行
`target_timerange = Timerange(start, round(source_timerange.duration / speed))`。
所以**必须用 `seg.target_timerange.duration` 推进 cursor**，不能用自己算的 `target_dur`，否则浮点误差会累积成片段重叠。

## 音频

```python
a = p.add_audio_safe(bgm, start_time=0, duration=int(audio_dur * 1e6), track_name="AudioTrack")
a.volume = 0.85
```

- `add_audio_safe()` 会把请求时长 `min(req, phys_duration)`，不会越界。
- `AudioMaterial.duration` 是微秒。
- BGM 必须在 audio 轨，不要 `add_media_safe()` 到视频轨。

## 字幕

```python
p.add_text_simple(
    text,
    start_time=f"{start}s",
    duration=f"{end - start}s",
    track_name="Subtitles",
    font=draft.FontType.风铃悠悠,
    style=draft.TextStyle(size=8.0, color=(1.0, 0.83, 0.0), bold=True),
    border=draft.TextBorder(color=(0, 0, 0), alpha=1.0, width=50.0),
    clip_settings=draft.ClipSettings(transform_y=-0.78),
)
```

- `add_text_simple()` 只透传 `font/style/clip_settings/border/background/shadow/rich_spans`，动画用 `anim_in/anim_out/anim_loop`。
- `TextBorder.width` 内部会乘 `0.002`，传 50 才接近剪映里的粗描边。
- `transform_y=-0.78` 在底部居中；默认 -0.8 也行。

## 滤镜

```python
seg.add_filter(draft.FilterType.清晰明亮, 85.0)   # 调亮 + 清晰
seg.add_filter(draft.FilterType.复古蓝调, 55.0)   # 天空/整体偏深蓝
```

问题：`pyJianYingDraft` 把滤镜写进 `materials.effects`，剪映 11.9 读 `materials.filters`，且缺 `value` 字段 → 滤镜不生效。

保存后修正（生成器已自动做）：

```python
p = os.path.join(get_default_drafts_root(), name, "draft_info.json")
data = json.load(open(p, encoding="utf-8"))
mats = data["materials"]
for e in list(mats.get("effects", [])):
    if e.get("type") == "filter":
        e["value"] = strength.get(e.get("name"), 1.0)   # 85 -> 0.85
        e["intensity"] = e.get("intensity", 1.0)
        e["intensity_key"] = ""
        e["time_range"] = None
        e["version"] = ""
        e["sub_type"] = "none"
        mats["effects"].remove(e)
        mats.setdefault("filters", []).append(e)
json.dump(data, open(p, "w", encoding="utf-8"), ensure_ascii=False)
```

更稳的做法：用 ffmpeg 先做 `eq + colorbalance + unsharp` 调色并降 1080p，草稿里填 `pregraded_file`、`filters: []`。4K 直接重编码很慢（本机约 1 小时）。

## 转场

```python
seg.add_transition(draft.TransitionType.抖动, duration="0.4s")
```

抖动是剪映 11.9 内置转场，资源 ID 在本地元数据里，不需要额外下载。

## 枚举解析

`FilterType` / `FontType` / `TransitionType` 成员多数可直接 `getattr(枚举, "中文名")`；名字带空格的（如 `Lofi II`）属性是 `Lofi_II`。稳妥写法：

1. `getattr(cls, name)`
2. `getattr(cls, name.replace(" ", "_").replace("-", "_"))`
3. 遍历枚举，比对 `member.value.name`
4. 子串模糊匹配

## 节拍检测

`detect_beats.py` 用 ffmpeg 解成 22050Hz 单声道 f32 PCM，算频谱通量 → 平滑 → 局部峰值 → `strong`（间隔 ≥0.35s）。取 `strong[::4]` 作为小节线。

小节线必须过滤 `t < 1.0` 的异常首拍，否则生成 0.07s 的碎片段，导致后续片段重叠。

## 版本

草稿由 11.9.3 生成/打开。若提示升级，先修版本配置（`Configure.ini` / `JianyingProPacket.xml` / 注册表 `ver` / 桌面快捷方式），不要在升级循环里继续生成草稿。
