"""水印定位: 四角扫描 + 提亮增强 + 跨帧差分三重验证, 输出候选水印包围盒。

用法:
    python locate_watermark.py --video source_raw.mp4 --out frames/
    # 纯自动模式只给建议值, 最终边界建议人工复核
"""
import os, sys, argparse, subprocess
import numpy as np
from PIL import Image

CORNERS = {
    "rt": (1500, 0, 420, 170),
    "rb": (1500, 910, 420, 170),
    "lt": (0, 0, 420, 170),
    "lb": (0, 910, 420, 170),
}


def ffmpeg_exe():
    """定位可用的 ffmpeg。优先 imageio_ffmpeg, 否则用系统里已装的完整版。"""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    candidates = [
        r"C:\Users\Administrator\AppData\Local\Temp\ccbin\ffmpeg.exe",
        r"C:\Program Files\EVCapture\ffmpeg.exe",
    ]
    import shutil
    found = shutil.which("ffmpeg")
    if found:
        candidates.insert(0, found)
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    raise SystemExit("未找到可用的 ffmpeg (需要含 delogo/libx264 的完整版)")


def grab(exe, video, t, crop=None, extra=""):
    """抽一帧, 可选裁切+缩放。返回 PIL Image。"""
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    vf = []
    if crop:
        vf.append(f"crop={crop}")
    if extra:
        vf.append(extra)
    cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-ss", str(t),
           "-i", video, "-frames:v", "1"]
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += ["-q:v", "2", path]
    subprocess.run(cmd, check=True)
    im = Image.open(path).convert("RGB")
    os.unlink(path)
    return im


def corner_sheet(exe, video, dur, out_dir, bright=False):
    """四角对照图。bright=True 时提亮暗部。"""
    ts = [3, int(dur * 0.25), int(dur * 0.5), int(dur * 0.75), int(dur - 4)]
    tiles = []
    for t in ts:
        row = []
        for tag, (x, y, w, h) in CORNERS.items():
            im = grab(exe, video, t, crop=f"{w}:{h}:{x}:{y}")
            if bright:
                a = np.array(im).astype("float32")
                a = np.clip((a - 8) * 3.2, 0, 255).astype("uint8")
                im = Image.fromarray(a)
            row.append(im.resize((420, 170)))
        tiles.append(row)
    sheet = Image.new("RGB", (420 * 4 + 30, 170 * len(ts) + 30), (28, 28, 30))
    for i, row in enumerate(tiles):
        for j, im in enumerate(row):
            sheet.paste(im, (j * 420 + 10, i * 170 + 10))
    p = os.path.join(out_dir, "corners_bright.jpg" if bright else "corners.jpg")
    sheet.save(p, quality=90)
    return p, ts


def detect_fixed_overlay(exe, video, dur, corner, bright_th=200, diff_th=8):
    """像素级固定亮块检测: 在指定角落找「跨帧几乎不变且够亮」的像素集合。

    水印是固定叠加层 -> 在移动画面中表现为亮度高且帧间差异极小的像素。
    取多帧交集 -> 排除恰好静止的画面元素。返回 (x, y, w, h) 或 None。
    """
    x0, y0, cw, ch = CORNERS[corner]
    ts = [3, int(dur*0.25), int(dur*0.5), int(dur*0.75), int(dur-4)]
    prev = None
    acc = None
    for t in ts:
        a = np.array(grab(exe, video, t).convert("L")).astype("float32")
        if prev is not None:
            d = np.abs(a - prev)[y0:y0+ch, x0:x0+cw]
            c = a[y0:y0+ch, x0:x0+cw]
            m = (c > bright_th) & (d < diff_th)
            acc = m if acc is None else (acc & m)
        prev = a
    if acc is None:
        return None
    ys, xs = np.where(acc)
    if len(xs) < 120:
        return None
    bx0, bx1, by0, by1 = xs.min(), xs.max(), ys.min(), ys.max()
    if bx1 - bx0 < 15 or by1 - by0 < 8:
        return None
    return (bx0 + x0, by0 + y0, bx1 - bx0 + 1, by1 - by0 + 1, len(xs))


def detect_intermittent_overlay(exe, video, dur, corner, bright_th=100, min_ratio=0.30):
    """间歇水印检测: 水印只在部分时段出现时的定位法。

    思路: 采样多个时点, 统计每个像素「亮」的次数占比;
    只有在 >= min_ratio 比例的时点都亮的像素, 才是水印 (画面内容不会反复同位置同亮度出现)。
    再用列直方图切出文字的实际横向范围, 避免把画面里的零散亮元素框进去。

    ⚠️ 已知局限: 间歇水印的**边缘笔画偏暗**, 占比会低于 min_ratio 被滤掉 -> 检测框偏窄。
       必须用 3 倍放大复核边界, 必要时手动扩边。

    返回 (x, y, w, h, 命中时点数) 或 None。
    """
    x0, y0, cw, ch = CORNERS[corner]
    n = 16
    ts = [3 + int((dur - 7) * i / max(1, n - 1)) for i in range(n)]
    masks = []
    for t in ts:
        a = np.array(grab(exe, video, t).convert("L")).astype("float32")
        masks.append(a[y0:y0+ch, x0:x0+cw] > bright_th)
    acc = np.mean(masks, axis=0)
    core = acc >= min_ratio
    if core.sum() < 60:
        return None
    # 列直方图切出连续文字列 (切掉画面里零散的亮元素)
    cols = core.sum(axis=0)
    thr = max(2, int(core.shape[0] * 0.02))
    runs, s = [], None
    for i, c in enumerate(cols):
        if c >= thr:
            if s is None:
                s = i
        else:
            if s is not None:
                runs.append((s, i - 1)); s = None
    if s is not None:
        runs.append((s, len(cols) - 1))
    runs = [r for r in runs if r[1] - r[0] >= 12]
    if not runs:
        return None
    bx0 = min(r[0] for r in runs)
    bx1 = max(r[1] for r in runs)
    sub = core[:, bx0:bx1+1]
    ys, _ = np.where(sub)
    by0, by1 = ys.min(), ys.max()
    hits = int((acc[:, bx0:bx1+1] >= min_ratio).sum())
    return (bx0 + x0, by0 + y0, bx1 - bx0 + 1, by1 - by0 + 1, hits)


def detect_by_vote(exe, video, dur, corner, bright_th=120, n_times=26, min_votes=4):
    """多时点投票定位 (最稳的方法, 优先用这个)。

    思路: 对每个采样时点独立做阈值检测 + 列直方图, 得到一个候选文字框;
    水印位置固定 -> 多个时点会给出几乎相同的框; 画面元素则位置随机。
    把所有候选框按中心位置聚类, 取票数最多的簇作为水印。

    对「暗背景上亮度不高的半透明水印」尤其有效 —— 单帧检测不到,
    但多个时点里总有几个背景较亮、水印对比度足够, 能被检出。

    返回 (x, y, w, h, 票数) 或 None。
    """
    x0, y0, cw, ch = CORNERS[corner]
    cands = []
    for i in range(n_times):
        t = 3 + int((dur - 7) * i / max(1, n_times - 1))
        a = np.array(grab(exe, video, t).convert("L")).astype("float32")
        reg = a[y0:y0+ch, x0:x0+cw]
        m = reg > bright_th
        if m.sum() < 120:
            continue
        cols = m.sum(axis=0)
        runs, s = [], None
        for j, c in enumerate(cols):
            if c >= 2:
                if s is None:
                    s = j
            else:
                if s is not None:
                    runs.append((s, j - 1)); s = None
        if s is not None:
            runs.append((s, len(cols) - 1))
        runs = [r for r in runs if r[1] - r[0] >= 10]
        if not runs:
            continue
        bx0 = min(r[0] for r in runs)
        bx1 = max(r[1] for r in runs)
        sub = m[:, bx0:bx1+1]
        ys, _ = np.where(sub)
        if ys.max() - ys.min() < 6:
            continue
        cands.append((bx0 + x0, ys.min() + y0, bx1 - bx0 + 1, ys.max() - ys.min() + 1))

    if len(cands) < min_votes:
        return None

    # 聚类: 中心距离 < 25px 视为同一水印
    clusters = []
    for c in cands:
        cx, cy = c[0] + c[2] / 2, c[1] + c[3] / 2
        placed = False
        for cl in clusters:
            if abs(cl["cx"] - cx) < 25 and abs(cl["cy"] - cy) < 25:
                cl["items"].append(c)
                cl["cx"] = sum(i[0] + i[2] / 2 for i in cl["items"]) / len(cl["items"])
                cl["cy"] = sum(i[1] + i[3] / 2 for i in cl["items"]) / len(cl["items"])
                placed = True
                break
        if not placed:
            clusters.append({"cx": cx, "cy": cy, "items": [c]})

    best = max(clusters, key=lambda cl: len(cl["items"]))
    if len(best["items"]) < min_votes:
        return None
    bx0 = min(i[0] for i in best["items"])
    by0 = min(i[1] for i in best["items"])
    bx1 = max(i[0] + i[2] for i in best["items"])
    by1 = max(i[1] + i[3] for i in best["items"])
    return (bx0, by0, bx1 - bx0, by1 - by0, len(best["items"]))


def locate_box(exe, video, dur, corner, out_dir):
    """在指定角落做阈值定位, 返回 (x, y, w, h) 建议 delogo 参数。"""
    x0, y0, cw, ch = CORNERS[corner]
    best = None
    for t in [3, int(dur * 0.25), int(dur * 0.5), int(dur * 0.75), int(dur - 4)]:
        im = grab(exe, video, t, crop=f"{cw}:{ch}:{x0}:{y0}")
        a = np.array(im.convert("L"))
        for th in (200, 210, 220, 230):
            ys, xs = np.where(a > th)
            if len(xs) < 150:
                continue
            bx0, bx1, by0, by1 = xs.min(), xs.max(), ys.min(), ys.max()
            if bx1 - bx0 < 20 or by1 - by0 < 8:
                continue
            cand = (bx0 + x0, by0 + y0, bx1 - bx0 + 1, by1 - by0 + 1)
            if best is None or cand[2] * cand[3] < best[2] * best[3]:
                best = cand
            break
    if not best:
        return None
    x, y, w, h = best
    return (max(0, x - 6), max(0, y - 6), min(w + 12, 1920 - x + 6),
            min(h + 12, 1080 - y + 6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", default="frames")
    ap.add_argument("--corner", default="auto",
                    choices=["auto", "rt", "rb", "lt", "lb"])
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    exe = ffmpeg_exe()
    import subprocess as sp
    r = sp.run([exe, "-hide_banner", "-i", args.video], capture_output=True,
               text=True, encoding="utf-8", errors="replace")
    dur = 0.0
    for line in r.stderr.splitlines():
        if "Duration:" in line:
            hms = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = hms.split(":")
            dur = int(h) * 3600 + int(m) * 60 + float(s)
    print(f"时长 {dur:.2f}s")

    p1, ts = corner_sheet(exe, args.video, dur, args.out, bright=False)
    p2, _ = corner_sheet(exe, args.video, dur, args.out, bright=True)
    print(f"[1] 四角扫描  -> {p1}")
    print(f"[2] 提亮增强  -> {p2}")

    print("[3] 多时点投票检测 (最稳, 优先)")
    found = {}
    for cn in ("rt", "rb", "lt", "lb"):
        r = detect_by_vote(exe, args.video, dur, cn)
        if r:
            x, y, w, h, n = r
            found[cn] = r
            print(f"    {cn}: x[{x},{x+w-1}] y[{y},{y+h-1}]  票数 {n}")

    print("[3b] 像素级固定亮块检测")
    for cn in ("rt", "rb", "lt", "lb"):
        if cn in found:
            continue
        r = detect_fixed_overlay(exe, args.video, dur, cn)
        if r:
            x, y, w, h, n = r
            found[cn] = r
            print(f"    {cn}: x[{x},{x+w-1}] y[{y},{y+h-1}]  固定亮像素 {n}")

    print("[3c] 间歇水印检测 (水印只在部分时段出现时)")
    for cn in ("rt", "rb", "lt", "lb"):
        if cn in found:
            continue
        r = detect_intermittent_overlay(exe, args.video, dur, cn)
        if r:
            x, y, w, h, n = r
            found[cn] = r
            print(f"    {cn}: x[{x},{x+w-1}] y[{y},{y+h-1}]  命中 {n}")

    corner = args.corner
    if corner == "auto":
        if not found:
            print("    未检出固定水印 —— 请人工看 corners_bright.jpg 确认")
            print("    若确有水印请加 --corner rt|rb|lt|lb 指定位置")
            return
        corner = list(found)[0]
        print(f"    疑似角落: {corner}")
    elif corner not in found:
        print(f"[警告] {corner} 角落未检出固定亮块, 该区域高亮很可能是画面内容(误报风险高)")

    r = found.get(corner)
    if r:
        x, y, w, h, n = r
        pad = 6
        X = max(0, x - pad); Y = max(0, y - pad)
        W = min(w + pad*2, 1920 - X); H = min(h + pad*2, 1080 - Y)
        print(f"[4] 建议 delogo=x={X}:y={Y}:w={W}:h={H}   (区域 {corner})")
        print("    提示: 请用 3 倍放大复核边界后再执行去水印")
    else:
        print("[4] 未定位到明显水印")


if __name__ == "__main__":
    main()
