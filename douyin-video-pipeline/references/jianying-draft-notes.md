# 剪映 (JianYing) 草稿文件结构

剪映专业版 8.9 的草稿机制，官方无文档，这里是实测结论。

## 目录结构

```
C:\Users\<user>\AppData\Local\JianyingPro\User Data\Projects\com.lveditor.draft\
├── root_meta_info.json          ← 明文索引, 所有草稿的列表
├── 抖音-某某\                    ← 每个草稿一个文件夹
│   ├── draft_content.json       ← 草稿主体 (明文或加密)
│   ├── draft_meta_info.json     ← 草稿元信息 (剪映会重写)
│   ├── draft_cover.jpg          ← 封面
│   ├── draft_settings
│   ├── draft_agency_config.json
│   ├── draft_biz_config.json
│   └── attachment_pc_common.json
└── ...

C:\Users\<user>\AppData\Local\JianyingPro\User Data\Log\draft_acion_watch.json  ← 操作日志 (JSONL)
```

## 关键结论

### 1. `draft_content.json` 保存时才加密，但加载明文草稿完全可行

用 pyJianYingDraft 生成**明文** JSON 放进草稿文件夹，剪映能正常加载、编辑、保存。
不需要去逆向剪映的加密算法。

### 2. `root_meta_info.json` 是明文索引

新草稿必须写进 `all_draft_store` 数组才能被剪映发现。直接 `insert(0, entry)` 即可。

```python
rm = os.path.join(DRAFT_ROOT, "root_meta_info.json")
data = json.load(open(rm, encoding="utf-8"))
data["all_draft_store"].insert(0, entry)   # entry 见 scripts/make_draft.py
json.dump(data, open(rm, "w", encoding="utf-8"), ensure_ascii=False)
```

### 3. `draft_acion_watch.json` 是 JSONL，不是整体 JSON

每行一个独立 JSON 对象。**按行读、逐行 parse**，直接 `json.load` 整个文件会失败。

```python
for line in open(path, encoding="utf-8", errors="replace"):
    line = line.strip()
    if not line: continue
    try: d = json.loads(line)
    except Exception: continue
    ndi = d.get("new_draft_info") or {}
    if ndi.get("draft_name") == "抖音-某某":
        print(d.get("type"), d.get("suc"))
```

### 4. 判断剪映是否接管草稿

两个信号：
- `draft_acion_watch.json` 里出现该 `draft_name` 的 `copy_draft_external` 事件且 `suc: true`
- 剪映**重写了** `draft_meta_info.json`（内容变成剪映自己的格式）

`copy_draft_external` 表示剪映从外部目录复制/接管了这个草稿 —— 正是我们这种「外部生成明文草稿」的场景。

## pyJianYingDraft API 要点

```python
import pyJianYingDraft as draft

folder = draft.DraftFolder(DRAFT_ROOT)
script = folder.create_draft(NAME, 1920, 1080, 30)

track = script.append_track(draft.TrackSpec(draft.TrackType.video))

mat = draft.VideoMaterial(SRC_PATH)        # 先取素材真实时长
dur_us = min(int(duration_s * 1_000_000), mat.duration)
tr = draft.Timerange(0, dur_us)
script.add_segment(draft.VideoSegment(mat, tr, source_timerange=tr), track)

script.import_srt(SRT_PATH, "字幕")        # track_name 必填!
script.dump(os.path.join(FOLDER, "draft_content.json"))
```

### 坑

| 坑 | 症状 | 解法 |
|---|---|---|
| `import_srt` 缺参 | `TypeError: missing 1 required positional argument: 'track_name'` | 传第二个参数，轨道不存在会自动创建 |
| DRAFT_ROOT 用 APPDATA | `FileNotFoundError: 根文件夹 ...\AppData\Roaming\JianyingPro\... 不存在` | 剪映在 **AppData\Local**，用 `LOCALAPPDATA` |
| 素材时长为 0 | VideoSegment 异常 | 先 `VideoMaterial(path).duration` 读真实时长 |

## 启动剪映

```powershell
$exe = "$env:LOCALAPPDATA\JianyingPro\Apps\JianyingPro.exe"
```

**本机已知问题**：首次启动可能只起 1 个进程且无窗口（GUI session 隔离）。
处理：检测进程数 < 5 则 `Stop-Process` + 等 3 秒 + 重启，最多 2 次。
草稿在启动前就已落盘，即使剪映起不来也不影响交付。

## 实测流程（7 条抖音视频验证通过）

```
pyJianYingDraft 生成明文 draft_content.json
  → 写入草稿文件夹
  → 补齐 draft_settings / draft_agency_config.json 等伴随文件
  → 生成 draft_cover.jpg (ffmpeg 抽第 60 秒帧缩放到 640)
  → 写 draft_meta_info.json
  → root_meta_info.json insert(0)
  → 启动剪映
  → 剪映接管 (copy_draft_external, suc:true)
```
