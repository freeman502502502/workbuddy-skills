---
name: douyin-video-pipeline
display_name: 抖音视频处理流水线
display_name_en: Douyin Video Pipeline
description_zh: >-
  抖音视频「生成剪映草稿」专用流水线：下载无水印母版、逐帧定位去除账号水印、建剪映草稿工程。
  仅在用户明确要求「剪到剪映里 / 打开剪映编辑 / 生成剪映草稿 / 做成可编辑的剪映工程」时触发。
  只要「下载去水印提取关键词 / 处理这个链接 / 扒关键词梗概二创建议」而无剪映要求时，一律用 douyin-download-keywords，不要触发本技能。
  与 short-video-production-line（方法论层）配套：本技能是执行层。
description_en: >-
  Douyin video pipeline for JianYing (CapCut CN) draft generation ONLY: download clean master, locate and remove author watermark frame-by-frame, build editable JianYing draft.
  Trigger only on explicit "put it into JianYing / generate JianYing draft / editable project" requests. For plain "download + remove watermark + keywords" or bare links, use douyin-download-keywords instead.
version: "1.0.0"
agent_created: "true"
---

# 抖音视频处理流水线（执行层）

把一条抖音视频变成「**可编辑的本地素材 + 结构化信息 + 剪映工程**」。

> **与 `short-video-production-line` 的分工**：那个技能是**方法论层**（钩子公式、爆款结构、拍摄技法、平台规则、合规清单）；本技能是**执行层**（真的把视频下载下来、去水印、建草稿）。两者配套使用。

---

## 默认请求处理卡（先看这里）

> **触发分流（2026-12-12）**：只有用户**明确要剪映草稿**才走本技能。
> 纯「下载 + 去水印 + 提取关键词 / 处理这个链接」请求已由 `douyin-download-keywords` 接管，不要在本技能里执行。
> 下面这张卡描述的是**进入本技能后**的默认行为（含剪映要求时的执行细节）。

用户最常说的原话：
- 「下载这个视频，去水印，提取关键词」
- 「处理这个链接的视频，去水印，提取关键词，打开剪映编辑」
- 或直接甩一条 `douyin.com/...modal_id=<ID>` 链接

**这类请求按以下默认执行，不要再逐条问用户：**

| 项 | 默认值 | 备注 |
|---|---|---|
| 下载 | web `play_addr` 无水印母版 | 抖音水印是客户端保存时才叠加，母版本身没有 |
| 去水印 | 只处理作者账号角标 | 每条视频位置不同，必须重新定位 |
| 关键词 | 标题 + 话题标签 + 8~12 张均匀关键帧读图 | 见下方固定产出格式 |
| 字幕/逐字稿 | **不做** | 不抽帧 OCR、不做接触表校对、不出 SRT、剪映草稿不挂字幕轨 |
| 剪映草稿 | 仅当用户明说「打开剪映/剪到剪映里」才加 `--jianying` | |
| **个人水印（2026-12-18 强制）** | **凡加"我的水印"，一律用预设文本6规格、缩一半、放右下角** | 见下方「个人水印规则」；默认不加，用户说"加我的水印"才加 |
| 执行前 | 先列 2~3 个方案让用户选 | 用户常用单字（"1" "A" "继续执行"）回复 |

### 个人水印规则（用户强制默认，2026-12-18 起）

用户说「加我的水印 / 加入我的水印 / 加水印」时，**不要再问样式**，直接套用：

| 项 | 值 |
|---|---|
| 内容 | `浩然大帝` |
| 字体 | 悠然体（`FontType.悠然体`） |
| 颜色 | 白字 `#ffffff` |
| 气泡 | `add_bubble("6748286155621405191", "6748286155621405191")` |
| 缩放 | **预设的一半**：`scale_x = scale_y = 0.159`（预设6 原为 0.318） |
| 位置 | **右下角，气泡边缘距底/距右等长**：`clip_settings = ClipSettings(transform_x=0.886, transform_y=-0.834)`（边距约 13px；气泡横向矩形宽>高，x 需比 y 更靠边补偿，不能 x/y 同值） |
| 时长 | 覆盖全片 |

脚本：`scripts/add_watermark.py`（生成含该水印的草稿，或往已有草稿加水印轨）。预设文件：`Presets/Text_V2/预设文本6.textpreset`（内容/字体/气泡来源）。**不再用预设文本1。**

#### 一键脚本 `scripts/rework.py`（去水印 + 加我的水印，优先用）

「下载视频去水印 + 加入我的水印 + 剪映编辑」这类请求，母版下载后**直接跑一条命令**，不要手动分步：

```bash
# 无作者角标（或未确认）——stream copy 无损，安全默认
python scripts/rework.py --video <目录>/source_raw.mp4 --name "草稿名"

# 先扫描定位作者角标（输出对照图 + 建议 box，人工 3 倍放大复核后再定）
python scripts/rework.py --video <目录>/source_raw.mp4 --name "草稿名" --scan

# 确认有固定作者角标 → delogo（box 基于源分辨率，x,y,w,h）
python scripts/rework.py --video <目录>/source_raw.mp4 --name "草稿名" --box 1500,40,380,70

# 配乐场景关原声；默认保留原声
python scripts/rework.py --video <目录>/source_raw.mp4 --name "草稿名" --mute
```

- 产出：`source_nowm.mp4`（去水印母版）+ 剪映草稿（视频轨保留原声 + 水印轨）。
- **铁律**：作者角标不能盲信自动检测——滚动字幕/画面内容常被误报为 lt/rt 角标。默认不加 `--box` 即 stream copy；只有人工确认四角对照图里确有固定角标，才加 `--box` delogo。
- 用户要「打开剪映」时再单独打开草稿（UI 自动化易碎，未内置到脚本）。

**固定产出格式**（每次都按这个交付，不要换版式）：

```markdown
视频ID：<ID>
标题：<desc 原文>
作者：<nickname>
话题标签：<从 desc 提取的 #xxx>
时长 / 分辨率：<from ffprobe>

【关键词】<8~15 个，逗号分隔，名词/梗/领域词优先>

【内容梗概】<3~5 句，基于标题+标签+关键帧读图>

【二创建议】<3 条，钩子/结构/切入点，参考 short-video-production-line>
```

**只有用户明确说「要逐字稿 / 提取文案 / 转成文字」时**，才走完整 OCR 链路；本机原生 ML 库（faster-whisper / torch / onnxruntime）全部 segfault，OCR 只能用 WinRT（见第 4 节）。

---

## 快速开始

```bash
# 一条命令跑完整条流水线
python scripts/pipeline.py <视频ID或URL> --out <输出目录> [--watermark auto|lt|rt|lb|rb|none]
```

常用参数：

| 参数 | 说明 |
|---|---|
| `--out` | 输出目录（默认 `./douyin_<视频ID>`） |
| `--watermark` | `auto`（默认，自动扫描）/ 手动指定角落 / `none`（跳过） |
| `--no-watermark` | 直接跳过整个水印环节 |
| `--keep-subtitles` | **默认关闭**。需要逐字稿/SRT 时才加 |
| `--jianying` | 生成剪映草稿（需要则加） |

---

## 五个环节

### 1. 下载（`fetch_video.py`）

**关键**：抖音 web 端 `play_addr` 母版**本来就不含抖音水印**（抖音水印是客户端「保存到本地」时才叠加渲染的）。所以要处理的只有**作者自带的账号角标**。

实现要点：
1. Playwright 打开 `https://www.douyin.com/video/<VID>`，反自动化补丁 + 执行 JS 挑战
2. 拦截 `aweme/v1/web/aweme/detail/` 响应，拿 `aweme_detail`
3. 用 `ctx.request.get()` 下载（带完整 Cookie + 正确 Referer），**不要用 httpx 直连**
4. 落盘 `source_raw.mp4` + `douyin_detail.json`

> 直连 httpx 会 403；必须复用浏览器上下文。

### 2. 水印定位（`locate_watermark.py`）

**每条视频的水印位置都不同，绝不能套用上次的参数。**

三重验证法：

| 手段 | 做法 | 适用 |
|---|---|---|
| ① 四角扫描 | 5 个时间点 × 4 个角，拼成一张对照图目视 | 通用 |
| ② 提亮增强 | `(a-8)*3.2` 拉伸暗部后再拼图 | 暗场视频 |
| ③ 像素级固定亮块 | `(亮度>200) & (帧间差<8)` 多帧取交集求包围盒 | 实心 logo |

> **③ 为什么不用「整块不变比例」**：logo 只占角落面积约 20%，整块比例永远达不到阈值。必须逐像素判定再求包围盒。

**间歇水印**（水印只在部分时段出现）会让 ③ 失效 —— 改用 `detect_intermittent_overlay()`（亮度占比统计，min_ratio=0.30）。**注意其边界偏窄，末字偏暗会被滤掉，必须人工扩边。**

**漂移水印**（同一视频内位置随段落切换）—— 单帧检测只会命中其中一个位置，必然残留。定位用：

```bash
python scripts/track_watermark.py --video in.mp4 --corner rt --step 1 --exact
```

> **⚠️ 但不要用它的分段 enable 输出直接去水印。** 水印位置与时段**不是一一对应**的 —— 同一秒附近位置会来回跳，
> 「位置聚类推时段」会漏掉错配的段落（实测漏过 390-412s 和 481s）。
> **正解：把每个位置的框都全片启用**（`enable='between(t,0,总时长)'`），靠大框覆盖换取零漏网。
> 框要比实测边界各边留 5~10px；多个 y 档的框首尾相接不重叠。

定位技巧：选暗背景帧 + 水平连续段分析 + 3 倍放大目视确认。
**画面自带标注**（如 NASA 素材的「轨迹数据 喷气推进实验室」）不是水印，不要删。

> **通用铁律**：单一固定框去水印 = 大概率残留。位置聚类推时段 = 仍会漏。漂移水印只有「多档全片框」能零漏网。
> 去水印后**必须**三重复核：① `track_watermark.py` 跑成品，检出帧数应降到个位数 ② 4 倍放大拼图目视 ③ 原片/成品并排对比看痕迹。

→ 完整实测记录见 `references/watermark-cases.md`

### 3. 去水印（`remove_watermark.py`）

| 情况 | 处理 |
|---|---|
| 有账号水印 | `delogo=x=X:y=Y:w=W:h=H` + `libx264 -crf 18 -pix_fmt yuv420p -c:a copy` |
| 无水印 | **`-c copy` stream copy 无损转封装**（画质零损失、秒级） |

- delogo 覆盖框比实测包围盒**大 5~8px**，避免边缘残留
- 音频永远 `-c:a copy`
- 深色背景下 delogo 会有轻微插值痕迹，肉眼几乎不可辨

### 4. 内容提取（`scan_content.py`）

**默认不做逐字稿**（2026-11-18 起的用户规则）。轻量模式：抽 8~12 张关键帧（均匀分布）→ 多模态读图 → 结合标题/话题标签/元数据 → 按「默认请求处理卡」的固定格式产出关键词、梗概、二创建议。**不要额外抽帧做接触表校对、不要 OCR、不要生成 SRT。**

> 分工提示：`douyin-video-fetch`（市场包）只会采集 + 逐字稿，不会去水印，且其 faster-whisper 兜底在本机会 segfault。**默认请求一律用本技能**；只在用户明确要「筛选爆款 / 互动数据 / 逐字稿」时才考虑 fetch，且逐字稿改走本技能的 WinRT OCR。

需要逐字稿时才走完整 OCR 链路（见下）。

**字幕带定位**（做 OCR 时才需要）：每条视频位置都不同，实测样本 `909~958 / 948~995 / 905~974 / 911~957 / 910~958 / 1000~1032`。
检测法：`(a[800:,]>235).sum(axis=1)` 找高亮行连续段。

**OCR 方案（仅在需要逐字稿时）**：
- 首选 **Windows 内置 OCR**：`pip install winrt-Windows.Media.Ocr winrt-Windows.Globalization winrt-Windows.Graphics.Imaging winrt-Windows.Storage.Streams winrt-Windows.Foundation`
- 仅 `zh-Hans-CN` 可用
- WinRT 调用细节见 `references/winrt-ocr-notes.md`

### 5. 剪映草稿（`make_draft.py`）

剪映 8.9 草稿机制（关键，官方无文档）：

- `draft_content.json` **保存时才加密**，但**加载明文草稿完全可行**
- `root_meta_info.json` 是**明文索引**，新草稿 `insert(0)` 即可注册
- `User Data/Log/draft_acion_watch.json` 是 **JSONL**（每行一个 JSON，不是整体 JSON），用 `new_draft_info.draft_name` 判断剪映是否接管了草稿
- 剪映重写 `draft_meta_info.json` = 剪映已成功解析该草稿

pyJianYingDraft API：
```python
import pyJianYingDraft as draft
script = draft.DraftFolder(ROOT).create_draft(NAME, 1920, 1080, 30)
track = script.append_track(draft.TrackSpec(draft.TrackType.video))
mat  = draft.VideoMaterial(SRC_PATH)
tr   = draft.Timerange(0, min(dur_us, mat.duration))
script.add_segment(draft.VideoSegment(mat, tr, source_timerange=tr), track)
script.import_srt(SRT_PATH, "字幕")   # track_name 必填
script.dump(os.path.join(FOLDER, "draft_content.json"))
```

---

## 环境依赖

| 依赖 | 用途 | 备注 |
|---|---|---|
| `playwright` + chromium | 下载 | `playwright install chromium` |
| `httpx` | 下载 | |
| `imageio_ffmpeg` | 视频处理 | 自带 ffmpeg 二进制，**无需单独装** |
| `PIL` + `numpy` | 水印定位/关键帧 | |
| `pyJianYingDraft` | 剪映草稿 | 仅生成草稿时需要 |
| `winrt-*` | OCR | **仅逐字稿模式需要** |

**⚠️ 本机已知问题**：`faster-whisper` / `ctranslate2` / `torch` / `onnxruntime` 在部分机器上会 segfault（exit 139）。出现此问题时不要重试安装，改用 WinRT OCR 或跳过字幕。

---

## 常见坑速查

| 现象 | 原因 | 解法 |
|---|---|---|
| 直连下载 403 | 缺 Cookie/Referer | 用 `ctx.request.get()` |
| 拿不到 detail | JS 挑战未过 | 加反自动化补丁，多等几轮 |
| 水印检测全空 | 水印只在部分时段出现 | 用 `detect_intermittent_overlay()`；边界偏窄要人工扩边 |
| 检测框漏字 | 末字笔画暗、占比低 | 3 倍放大复核 + 手动扩边 10~50px |
| OCR 返回 0 行 | 字幕贴边被裁 | 反相+二值化+四周留 18px 白边 |
| OCR 汉字间有空格 | WinRT 特性 | `''.join(text.split())` |
| 时间戳放大数倍 | 公式写反 | `step = 总时长 / 帧数` |
| `create_copy_from_buffer` 报 0x80004001 | 接口不支持 | 改用 `BitmapDecoder.create_async` |
| WinRT 枚举 AttributeError | 大小写 | 实际是 `BGRA8` / `RGBA8` |
| 剪映不显示草稿 | 未注册索引 | 写 `root_meta_info.json` |
| 剪映 `FileNotFoundError` 根文件夹 | 路径用错 | 用 `LOCALAPPDATA` 不是 `APPDATA` |
| 剪映进程启动后自退 | GUI session 隔离 | 草稿已落盘，不影响交付；重试启动即可 |

---

## 参考

- `references/winrt-ocr-notes.md` —— WinRT OCR 完整调用细节
- `references/jianying-draft-notes.md` —— 剪映草稿文件结构详解
- `references/watermark-cases.md` —— 水印定位实测记录（8 条视频的形态/位置/参数）
