---
name: douyin-download-keywords
description: 下载抖音视频、去除作者角标水印、提取关键词与二创建议的一站式技能。当用户直接甩抖音链接（含 modal_id 链接、v.douyin.com 短链）、说「下载这个视频去水印提取关键词」「处理这个链接」「这个抖音视频给我扒一下关键词/梗概/二创建议」「下载去水印并打开剪映」时使用。默认不做字幕、不出逐字稿、不做 OCR；只在用户明确要「逐字稿/转成文字」时才走文字提取。
agent_created: true
---

# 抖音下载 + 去水印 + 关键词（一站式）

## 用途

把一条抖音链接变成「**无角标的本地视频 + 结构化关键词稿**」。覆盖最高频请求：甩个链接就要下载、去水印、提关键词、给二创建议。

**不做的事**（除非用户明确要求）：字幕、逐字稿、OCR、接触表、SRT、剪映草稿。

## 触发条件

### 常见触发说法
- 「下载这个视频，去水印，提取关键词」
- 「处理这个链接的视频，去水印，提取关键词」
- 「帮我扒一下这个抖音的关键词和梗概」
- 「这个视频给点二创建议」
- 「下载去水印，并打开剪映编辑」
- 直接发一条 `https://www.douyin.com/...modal_id=<ID>` 或 `https://v.douyin.com/...` 短链
- 直接发一串 15~20 位视频 ID

### 不要触发本技能的情况
| 请求 | 改用 |
|---|---|
| 筛选爆款 / 查互动数据 / 提取逐字稿 | `douyin-video-fetch` |
| 方法论（钩子公式、爆款结构、拍摄技法） | `short-video-production-line` |
| 配乐 / 卡点 / 剪映草稿编辑 | `jianying-music-draft-builder` / `jianying-editor` |

## 执行前必做（沟通约定）

先列 2~3 个方案让用户选，再动手。用户常用单字回复（"1" "A" "2" "继续执行"）。不要一上来就全流程跑完。

方案示例：
```
A. 下载 + 去水印 + 关键词（默认，不出字幕）
B. A + 生成剪映草稿
C. 只下载母版，不做关键词
```

## 工作流

### 步骤 1 · 解析视频 ID

用 `scripts/parse_input.py <输入>` 从 URL / 短链 / 纯 ID 提取视频 ID。
短链需展开：用一次网络请求取 `Location`，不要猜。

### 步骤 2 · 下载母版

复用 `douyin-video-pipeline/scripts/fetch_video.py`：
```bash
python <pipeline_scripts>/fetch_video.py <VID> --out <输出目录>
```
产出 `source_raw.mp4` + `meta.json` + `douyin_detail.json`。

**铁律**：web 端 `play_addr` 母版**不含抖音水印**（水印是客户端保存时叠加的）。要处理的只有作者账号角标。下载必须用 Playwright 的 `ctx.request.get()` 带 Cookie + Referer，**httpx 直连会 403**。

### 步骤 3 · 水印定位与去除

**先扫再决定要不要去**——不是每条视频都有水印。

```bash
python <pipeline_scripts>/locate_watermark.py --video source_raw.mp4 --out <目录>/frames --corner auto
```

三重验证：四角扫描（5 时间点 × 4 角）→ 暗场提亮 `(a-8)*3.2` → 像素级固定亮块 `(亮度>200)&(帧间差<8)` 多帧交集。

判定与处理用 `scripts/check_watermark.py` 辅助：
- 检出框 → delogo（框比实测包围盒**各边大 5~8px**），音频 `-c:a copy`
- 未检出 → `ffmpeg -c copy` 无损转封装，跳过 delogo

**绝对不能犯的错**（历史上返工过）：
1. **不要套用上次的水印坐标**。同一作者不同视频位置都可能不同，每条必须重扫。
2. **不要只用一个固定框处理漂移水印**。同一视频水印在两档位置来回跳时，「位置聚类推时段」必漏（实测漏过 8 秒）。正解：把所有可能位置的框**全片启用**（`enable='between(t,0,总时长)'`），框在 y 上首尾相接不重叠。
3. **不要把画面自带标注当水印删**。素材原图注（如机构署名、数据来源）不是水印。
4. **不要直接用自动检测结果**。浅色渐变背景的压缩噪声、转场帧的局部对比度都会被误判成水印。必须 3 倍放大目视复核 + 手动扩边。
5. **间歇水印**要用亮度占比统计（采样 16 点，`min_ratio=0.30`），不要用帧间交集；边缘暗笔画会被滤掉，需人工扩边。
6. 去水印后**必须三重复核**：`track_watermark.py` 跑成品检出帧数降到个位数 + 4 倍放大拼图目视 + 原片/成品并排比对。

### 步骤 4 · 抽关键帧

```bash
python <pipeline_scripts>/scan_content.py --video source_nowm.mp4 --out <目录>/frames --mode frames --count 10
```
均匀抽 8~12 张。用 `scripts/check_frames.py --count N` 校验数量落在区间内。

**不要**额外做 OCR、接触表、字幕带定位、SRT——那是逐字稿模式，默认不做。

### 步骤 5 · 读图 + 读元数据 → 产出关键词稿

多模态读 8~12 张关键帧，结合 `meta.json` 的标题、作者、话题标签，按下面**固定格式**输出。

用 `scripts/render_report.py` 生成骨架、用 `scripts/validate_report.py` 校验字段与字数。

**固定产出格式**（不要换版式）：

```markdown
视频ID：<19位数字>
标题：<desc 原文>
作者：<nickname>
话题标签：<#标签1 #标签2>
时长 / 分辨率：<NN.NNs / 1920x1080>

【关键词】<8~15 个，逗号分隔，名词/梗/领域词优先，不要动词短语>

【内容梗概】<3~5 句，基于标题+标签+关键帧读图>

【二创建议】<3 条，每条一句，给钩子/结构/切入点>
```

**格式铁律**：
- 关键词 8~15 个；梗概 3~5 句；二创建议恰好 3 条。脚本会校验，不合规会拦下。
- 标题、作者用 `meta.json` 原文，不要改写、不要编造。
- 关键帧读图看不清的内容，写「画面未显示」——不要脑补。
- 二创建议要具体可执行，不要「可以从多个角度切入」这种废话。

### 步骤 6 · 交付

默认交付：
- `source_nowm.mp4`（或 `source_raw.mp4` 若无水印）
- `frames/keyframes/*.jpg`
- 关键词稿（正文直接给用户 + 落盘 `keywords.md`）

只有用户明说才加剪映草稿（`--jianying`）。

## 本机环境与依赖

| 项 | 说明 |
|---|---|
| 脚本复用 | 下载/定位/去水印/抽帧脚本在 `douyin-video-pipeline/scripts/`，本技能直接调用，不重复实现 |
| Python | 托管 Python `C:\Users\Administrator\.workbuddy\binaries\python\versions\3.13.12\python.exe` |
| Shell | Bash 缺 coreutils（`ls`/`head`/`tail`/`dirname`），管道会失败；文件操作用 Python |
| 原生 ML | `faster-whisper` / `torch` / `onnxruntime` 本机 segfault；逐字稿用 WinRT OCR（见 pipeline 的 `references/winrt-ocr-notes.md`） |
| 网络 | ccMixter 等外站在本机常不可用，不要依赖外部 BGM/API |

## 脚本清单

| 脚本 | 用途 |
|---|---|
| `scripts/parse_input.py` | 从 URL / 短链 / 纯 ID 解析视频 ID |
| `scripts/check_watermark.py` | 校验检出框、生成 delogo 参数与复核清单 |
| `scripts/check_frames.py` | 校验关键帧数量在 8~12 |
| `scripts/render_report.py` | 从 meta.json 生成关键词稿骨架 |
| `scripts/validate_report.py` | 校验固定格式（字段齐全、数量、字数） |

## 参考

- `references/mistakes.md` —— 历史纠正过的错误清单（已脱敏，不含具体人名/项目名）
- `references/format.md` —— 输出格式逐字段说明与校验规则
- 复用脚本与更深层踩坑见 `douyin-video-pipeline`
