# 剪映 11.9 + pyJianYingDraft 实测坑位（2026-12-05）

场景：清远大镜湖骑行 vlog，4K 3840×2160，裁切前 3 分钟 → 变速对齐 BGM → 去原声 → 配乐字幕 → 调色。

## 1. 滤镜写进草稿但剪映不渲染

**症状**：`materials.filters` 里滤镜材质齐全、`extra_material_refs` 也挂上了、剪映打开草稿不报错，
但预览画面**完全没变化**，时间线上也不出现滤镜条。

**根因**：缺少 `"value"` 字段（= 滤镜强度，0~1）。

剪映自己写的滤镜长这样（用 UI 加一个滤镜然后读 JSON 抄到的）：
```json
{
  "adjust_params": [], "algorithm_artifact_path": "", "apply_target_type": 0,
  "bloom_params": null, "category_id": "", "category_name": "",
  "color_match_info": {...}, "effect_id": "7433813603758722342",
  "enable_skin_tone_comparison": false, "exclusion_group": [], "face_adjust_params": [],
  "formula_id": "", "id": "<uuid>", "intensity_key": "", "multi_language_current": "",
  "name": "清晰明亮", "panel_id": "", "platform": "all",
  "resource_id": "7433813603758722342", "source_platform": 1,
  "sub_type": "none", "time_range": null, "type": "filter",
  "value": 0.85,          // ← 强度, 缺这个剪映不渲染!
  "version": "", "intensity": 1.0
}
```

**pyJianYingDraft 的两个坑**（`Filter.export_json()`）：
1. 滤镜被写进 `materials.effects`，但**剪映读的是 `materials.filters`** → 要手动挪过去
2. `export_json()` **漏了 `value` 字段** → 补上 `value = 强度/100`

修复（生成后处理）：
```python
for e in list(mats.get("effects", [])):
    if e.get("type") == "filter":
        e["value"] = 0.85          # 强度 0~1
        e.setdefault("intensity", 1.0)
        e.setdefault("time_range", None)
        e.setdefault("version", "")
        e.setdefault("sub_type", "none")
        moved.append(e)
        mats["effects"].remove(e)
mats.setdefault("filters", []).extend(moved)
```

## 2. resource_id 可能在新版剪映里失效

`pyJianYingDraft` 的 `FilterType` 元数据是从**某个版本**的剪映资源提取的。
在剪映 11.9 的滤镜面板里搜索「清晰明亮」出来的是「**清新明亮**」—— 名字都不一样，
说明 11.9 的滤镜库与元数据来源版本不一致，`resource_id` 可能对不上，滤镜依然不生效。

**验证方式**：在剪映 UI 里手动加一个滤镜 → 剪映自己会写进 `materials.filters` → 读 JSON 抄结构。
（云端滤镜如「晴天明媚」是预览态，不会落盘；要抄就找**本地**滤镜。）

**稳妥替代**：调色放到素材层用 ffmpeg 做，剪映只负责时间轴/字幕/音频：
```
setpts=<1/speed>*PTS,                      # 变速
eq=brightness=..:contrast=..:saturation=..,  # 提亮/清晰
colorbalance=rs=..:rm=..:rh=..:bs=..:bm=..:bh=..,  # 天空加深蓝
unsharp=5:5:0.45:5:5:0.0                    # 锐化
```

## 3. 素材时长单位

- `VideoMaterial.duration` 是**微秒**
- `ffprobe` 读出来的秒数常与真实值差几十毫秒（正则多匹配）
→ **一律用 `mat.duration / 1e6`**，别信外部探测值

## 4. `VideoSegment` 的 speed/volume 语义

```python
VideoSegment(mat, target_timerange, source_timerange=..., speed=1.8168, volume=0.0)
```
- `source_timerange` = 源素材里截取哪一段（微秒）
- `speed` > 1 = 加速；**`target_timerange` 会被 speed 覆盖**（= source 时长 / speed）
- `volume=0.0` = 静音该片段（去原声）✓

裁 180s 起 + speed 1.8168 → target 自动 = 420.03/1.8168 = 231.19s，正好等于 BGM。

## 5. 轨道要先建

`p.script.add_segment(seg, "VideoTrack")` 前必须 `p._ensure_track(draft.TrackType.video, "VideoTrack")`，
否则 `NameError: 不存在名为 'VideoTrack' 的轨道`。
（`add_audio_safe` / `add_text_simple` 内部会自动建轨。）

## 6. 剪映 11.9 UI 自动化差异

| 项 | 8.9 | 11.9 |
|---|---|---|
| 主窗口标题 | 剪映专业版 | 剪映专业版（另有启动器小窗 JianyingPro，**要取面积最大的**） |
| 草稿列表行 y | ~930 | ~926（但行位置随窗口高度变） |
| 缩略图相对文字左偏移 | 88px | ~113px |
| 工具栏「滤镜」按钮 | — | 实际 x=623（**Read 工具缩放过的截图读数不可靠，要裁原图量**） |

**双击缩略图才打开草稿**（双击名称文字只选中），两个版本都是。

## 7. 剪映 11.9 预览不实时渲染滤镜

播放状态下改滤镜/点滤镜卡片，预览不会立刻更新（要停止播放）。
点滤镜面板的卡片要点在**图片主体**上，右下角是「下载」按钮（点它会下素材，可能要 VIP）。
