# WinRT OCR 调用细节（Windows 内置引擎）

用于在 `faster-whisper` / `onnxruntime` / `torch` 会 segfault 的机器上做硬字幕识别。

## 安装

```bash
pip install winrt-Windows.Media.Ocr winrt-Windows.Globalization \
            winrt-Windows.Graphics.Imaging winrt-Windows.Storage.Streams \
            winrt-Windows.Foundation
```

只装 `winrt-runtime` + `winrt-Windows.Foundation` 不够，必须装 `winrt-windows-foundation-collections`（winrt-runtime 会自动带上）。

## 可用语言

```python
from winrt.windows.media.ocr import OcrEngine
langs = OcrEngine.available_recognizer_languages
print([str(l.language_tag) for l in langs])   # 通常只有 ['zh-Hans-CN']
```

**只有简体中文可用**，英文/繁体需要另想办法。

## 完整调用链

```python
import io, asyncio
import numpy as np
from PIL import Image

from winrt.windows.media.ocr import OcrEngine
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapDecoder
from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream


async def _await(coro):
    async def _run():
        return await coro
    return asyncio.run(_run())


def make_bitmap(path):
    img = Image.open(path).convert("RGBA")
    arr = np.array(img)
    rgb, a = arr[:, :, :3], arr[:, :, 3:4]
    gray = rgb.mean(axis=2, keepdims=True)
    inv = np.clip(255 - gray, 0, 255).astype("uint8")
    binv = np.where(inv > 160, 255, 0).astype("uint8")   # 反相 + 二值化
    out = np.dstack([binv, binv, binv, a])

    pad = 18                                        # 四周留白边, 否则贴边的字被裁
    canvas = np.full((out.shape[0]+pad*2, out.shape[1]+pad*2, 4), 255, dtype="uint8")
    canvas[pad:pad+out.shape[0], pad:pad+out.shape[1]] = out

    buf = io.BytesIO()
    Image.fromarray(canvas).save(buf, format="PNG")

    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(buf.getvalue())
    _await(writer.store_async())
    stream.seek(0)

    decoder = _await(BitmapDecoder.create_async(stream))
    return _await(decoder.get_software_bitmap_async())


engine = OcrEngine.try_create_from_language(Language("zh-Hans-CN"))
bmp = make_bitmap("frame.jpg")
res = _await(engine.recognize_async(bmp))
text = "".join(res.lines[0].text.split())   # WinRT 会在汉字间插空格
```

## 踩坑清单

| 坑 | 症状 | 解法 |
|---|---|---|
| 枚举大小写 | `AttributeError: bgra8` | 实际是 `BitmapPixelFormat.BGRA8` / `RGBA8` |
| 不可用接口 | `SoftwareBitmap.create_copy_from_buffer` → `OSError [WinError -2147467262] 不支持此接口` | 改用 `BitmapDecoder.create_async(stream)` + `get_software_bitmap_async()` |
| 异步等待 | `coro.completed` 返回 None → `TypeError: 'NoneType' object is not callable` | winrt-python 已内置 `__await__`，用 `asyncio.run(await coro)` |
| 无效导入 | `ImportError: cannot import name 'DataReaderLoadOptions'` | 该枚举不存在，删掉即可 |
| 识别 0 行 | 字幕贴边被裁掉 | 反相 + 二值化 + 四周留 18px 白边 + 阈值 160 |
| 汉字间空格 | `太 阳 有 一 颗` | `"".join(text.split())` |
| 误判为噪声 | 单句里多个候选行 | 取 `max(cands, key=len)`；或按行位置排序 |
| 时间轴放大 | 字幕时间戳是实际时长的 N 倍 | `step = 视频总时长 / 帧数`（写反是高频坑） |

## 质量优化

1. **反相**：硬字幕是白字黑底，OCR 引擎偏好黑字白底
2. **二值化阈值 160**：字幕抗锯齿边缘会干扰，阈值太低噪点多
3. **留白边**：字高若接近裁切带高度，上下会被切掉
4. **选暗背景帧**：定位字幕带时用暗帧，避免背景亮元素干扰
5. **多帧投票**：同一字幕会出现多次，取编辑距离最近的多数派可纠正个别错字

## 性能参考

约 15~25 帧/秒（1920 宽裁切带缩放到 1400 宽）。8 分钟视频 4fps 采样 = 1920 帧 ≈ 1.5 分钟。
