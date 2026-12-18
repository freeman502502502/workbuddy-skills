"""水印位置漂移追踪 + 分段 delogo 方案生成。

问题: 抖音账号名水印在一条视频内可能随素材切换而移动 (本例实测 y 从 5 漂到 125),
单个固定 delogo 框覆盖不全, 大框又会抹掉画面内容。

解法:
  1. 密集扫描 -> 每个时点定位水印框 (用局部对比度找"暗底亮字")
  2. 把时间序列按"框位置相近"切成连续段
  3. 每段生成一个 delogo 框 + ffmpeg enable=between(t,start,end) 限定生效时段
  4. 输出可直接执行的 ffmpeg 滤镜链

用法:
    python track_watermark.py --video in.mp4 --corner rt --out frames/ --emit-filters
"""
import os, sys, json, argparse, subprocess, tempfile
import numpy as np
from PIL import Image

CORNERS = {
    "rt": (1620, 0, 300, 180),
    "rb": (1620, 900, 300, 180),
    "lt": (0, 0, 300, 180),
    "lb": (0, 900, 300, 180),
}


def ffmpeg_exe():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def grab(exe, video, t, crop=None):
    fd, p = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-ss", str(t), "-i", video]
    if crop:
        cmd += ["-vf", crop]
    cmd += ["-frames:v", "1", "-q:v", "2", p]
    subprocess.run(cmd, check=True)
    a = np.array(Image.open(p).convert("L")).astype("float32")
    os.unlink(p)
    return a


def detect_box(exe, video, t, corner, bright_th=110, min_pixels=70):
    """在角落区域找"暗底亮字"的文字框。

    局部对比度法: 用 9x9 邻域中值做背景估计, 差值大的像素 = 笔画。
    这样暗背景上亮度不高的半透明水印也能检出。
    """
    x0, y0, cw, ch = CORNERS[corner]
    a = grab(exe, video, t, crop=f"crop={cw}:{ch}:{x0}:{y0}")
    # 背景估计: 每一行/列的滑动均值 (简单 15 宽核)
    k = 15
    pad = np.pad(a, ((0, 0), (k // 2, k // 2)), mode="edge")
    bg = np.zeros_like(a)
    for i in range(a.shape[0]):
        bg[i] = np.convolve(pad[i], np.ones(k) / k, mode="valid")[:a.shape[1]]
    # 半透明水印: 暗背景上呈亮色, 亮背景上呈暗色 -> 用绝对值双向检测
    diff = np.abs(a - bg)
    m = diff > 28
    if m.sum() < min_pixels:
        return None
    ys, xs = np.where(m)
    x_lo, x_hi = xs.min(), xs.max()
    y_lo, y_hi = ys.min(), ys.max()
    # 收紧: 只保留文字行 (行直方图里连续的行)
    rows = m.sum(axis=1)
    rys = [i for i, c in enumerate(rows) if c >= 3]
    if not rys:
        return None
    segs, s, p = [], rys[0], rys[0]
    for y in rys[1:]:
        if y - p > 3:
            segs.append((s, p)); s = y
        p = y
    segs.append((s, p))
    segs = [g for g in segs if g[1] - g[0] >= 6]
    if not segs:
        return None
    y_lo = min(g[0] for g in segs)
    y_hi = max(g[1] for g in segs)
    return (x0 + x_lo, y0 + y_lo, x_hi - x_lo + 1, y_hi - y_lo + 1)


def segments(boxes, tol_x=30, tol_y=18):
    """把逐时点检测结果按位置相近切成连续段。"""
    if not boxes:
        return []
    segs = []
    cur = {"items": [boxes[0]], "t0": boxes[0][0], "t1": boxes[0][0]}
    for t, x, y, w, h in boxes[1:]:
        last = cur["items"][-1]
        lx, ly = last[1] + last[3] / 2, last[2] + last[4] / 2
        nx, ny = x + w / 2, y + h / 2
        if abs(nx - lx) <= tol_x and abs(ny - ly) <= tol_y:
            cur["items"].append((t, x, y, w, h))
            cur["t1"] = t
        else:
            segs.append(cur)
            cur = {"items": [(t, x, y, w, h)], "t0": t, "t1": t}
    segs.append(cur)
    return segs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--corner", default="rt", choices=list(CORNERS))
    ap.add_argument("--out", default="frames")
    ap.add_argument("--step", type=float, default=2.0)
    ap.add_argument("--emit-filters", action="store_true")
    ap.add_argument("--per-segment", action="store_true")
    ap.add_argument("--exact", action="store_true")
    ap.add_argument("--pad", type=int, default=6)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    exe = ffmpeg_exe()
    r = subprocess.run([exe, "-hide_banner", "-i", args.video], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    dur = 0.0
    for line in r.stderr.splitlines():
        if "Duration:" in line:
            hms = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = hms.split(":")
            dur = int(h) * 3600 + int(m) * 60 + float(s)

    boxes = []
    t = 1.0
    while t < dur - 1:
        b = detect_box(exe, args.video, t, args.corner)
        if b:
            boxes.append((round(t, 1), b[0], b[1], b[2], b[3]))
        t += args.step

    print(f"时长 {dur:.1f}s, 采样 {int(dur/args.step)} 点, 检出 {len(boxes)} 个水印帧")
    segs = segments(boxes)
    print(f"\n=== 位置分段 ({len(segs)} 段) ===")
    for s in segs:
        its = s["items"]
        x = min(i[1] for i in its); y = min(i[2] for i in its)
        xe = max(i[1] + i[3] for i in its); ye = max(i[2] + i[4] for i in its)
        pad = args.pad
        X = max(0, x - pad); Y = max(0, y - pad)
        W = min(xe - X + pad, 1920 - X); H = min(ye - Y + pad, 1080 - Y)
        print(f"  t {s['t0']:>6.1f}~{s['t1']:>6.1f}  框 x[{X},{X+W-1}] y[{Y},{Y+H-1}]  "
              f"({len(its)}点)")

    json.dump([{"t0": float(s["t0"]), "t1": float(s["t1"]), "n": len(s["items"]),
                "boxes": [[int(i[1]), int(i[2]), int(i[3]), int(i[4])] for i in s["items"]]}
               for s in segs],
              open(os.path.join(args.out, f"wm_track_{args.corner}.json"), "w",
                   encoding="utf-8"), ensure_ascii=False, indent=1)

    if args.emit_filters:
        if args.exact:
            # 精确模式: 逐时点判定水印在哪个位置, 生成两个框各自的精确 enable 列表
            # 解决「位置聚类把过渡段判给错误簇」导致的水印漏清
            P2_MAX_Y = 75   # y 中心低于此值 -> 位置 P2 (上部)
            clusters = {"P2": [], "P1": []}
            for t, x, y, w, h in boxes:
                cy = y + h / 2
                key = "P2" if cy < P2_MAX_Y else "P1"
                clusters[key].append((t, x, y, w, h))

            chains = []
            print("\n=== 精确模式 (逐时点归类) ===")

            def merge_spans(spans, gap=1.0):
                spans = sorted(spans)
                out = []
                for a, b in spans:
                    if out and a <= out[-1][1] + gap:
                        out[-1][1] = max(out[-1][1], b)
                    else:
                        out.append([a, b])
                return out

            def to_set(spans):
                s = set()
                for a, b in spans:
                    s.update(range(int(a), int(b) + 1))
                return s

            boxes_by = {}
            spans_by = {}
            for key in ("P1", "P2"):
                items = clusters[key]
                if not items:
                    continue
                # 过滤离群时点 (框异常大 = 误检)
                good = [i for i in items if i[3] <= 250 and i[4] <= 100]
                if len(good) < 3:
                    good = items
                # 中位数定框 (抗离群); 再按 90/10 分位兜住两端的边缘笔画
                def med(vals):
                    s = sorted(vals)
                    return s[len(s) // 2]
                def q10(vals):
                    s = sorted(vals)
                    return s[max(0, int(len(s) * 0.10))]
                def q90(vals):
                    s = sorted(vals)
                    return s[min(len(s) - 1, int(len(s) * 0.90))]
                x = min(med([i[1] for i in good]), q10([i[1] for i in good]))
                xe = max(med([i[1] + i[3] for i in good]), q90([i[1] + i[3] for i in good]))
                y = min(med([i[2] for i in good]), q10([i[2] for i in good]))
                ye = max(med([i[2] + i[4] for i in good]), q90([i[2] + i[4] for i in good]))
                pad = args.pad
                X = max(0, int(x) - pad); Y = max(0, int(y) - pad)
                W = min(int(xe) - X + pad, 1920 - X); H = min(int(ye) - Y + pad, 1080 - Y)
                ts = sorted(i[0] for i in good)
                spans = []
                for t in ts:
                    a, b = max(0, t - args.step), min(dur, t + args.step)
                    if spans and a <= spans[-1][1] + 0.5:
                        spans[-1][1] = max(spans[-1][1], b)
                    else:
                        spans.append([a, b])
                boxes_by[key] = (X, Y, W, H)
                spans_by[key] = merge_spans(spans)
                print(f"  {key}: 框 x[{X},{X+W-1}] y[{Y},{Y+H-1}]  {len(good)}/{len(items)}个时点")
                print(f"      原始时段 {[(int(a), int(b)) for a, b in spans_by[key]]}")

            # 真实"洞" = 连续包络内, 两个位置都没覆盖的部分 (水印肯定存在但检测漏了)
            all_spans = merge_spans([s for v in spans_by.values() for s in v], gap=15)
            exact_union = merge_spans([s for v in spans_by.values() for s in v], gap=1)
            cov = to_set(all_spans)
            union_set = to_set(exact_union)
            holes = sorted(cov - union_set)
            hole_spans = merge_spans([[t, t] for t in holes], gap=1.0) if holes else []
            print(f"  连续包络: {[(int(a), int(b)) for a, b in all_spans]}")
            print(f"  真实空洞 (两位置均未覆盖): {[(int(a), int(b)) for a, b in hole_spans]}")

            for key, (X, Y, W, H) in boxes_by.items():
                final = merge_spans(spans_by[key] + hole_spans, gap=1.0)
                expr = "+".join(f"between(t,{a:.0f},{b:.0f})" for a, b in final)
                chains.append(f"delogo=x={X}:y={Y}:w={W}:h={H}:show=0:enable='{expr}'")
            print("\n=== ffmpeg 滤镜链 ===")
            print(",".join(chains))
            return
            print("\n=== ffmpeg 滤镜链 ===")
            print(",".join(chains))
            return

        if args.per_segment:
            # 每段一个独立框 + enable (最精确, 只在该段生效, 不误伤其他画面)
            chains = []
            print("\n=== 逐段 delogo (最精确) ===")
            for s in segs:
                its = s["items"]
                x = min(i[1] for i in its); y = min(i[2] for i in its)
                xe = max(i[1] + i[3] for i in its); ye = max(i[2] + i[4] for i in its)
                pad = args.pad
                X = max(0, x - pad); Y = max(0, y - pad)
                W = min(xe - X + pad, 1920 - X); H = min(ye - Y + pad, 1080 - Y)
                a = max(0, s["t0"] - args.step)
                b = min(dur, s["t1"] + args.step)
                chains.append(f"delogo=x={X}:y={Y}:w={W}:h={H}:show=0:"
                              f"enable='between(t,{a:.0f},{b:.0f})'")
                print(f"  t {a:>6.0f}~{b:>6.0f}  x[{X},{X+W-1}] y[{Y},{Y+H-1}] ({len(its)}点)")
            print("\n=== ffmpeg 滤镜链 ===")
            print(",".join(chains))
            return

        # 按位置把分段归并成若干组, 每组用一个框 + 合并后的 enable 表达式
        groups = []
        for s in segs:
            its = s["items"]
            x = min(i[1] for i in its); y = min(i[2] for i in its)
            xe = max(i[1] + i[3] for i in its); ye = max(i[2] + i[4] for i in its)
            cx, cy = (x + xe) / 2, (y + ye) / 2
            hit = None
            for g in groups:
                if abs(g["cx"] - cx) < 40 and abs(g["cy"] - cy) < 25:
                    hit = g; break
            if hit:
                hit["segs"].append(s)
                hit["x"] = min(hit["x"], x); hit["y"] = min(hit["y"], y)
                hit["xe"] = max(hit["xe"], xe); hit["ye"] = max(hit["ye"], ye)
                hit["cx"] = (hit["x"] + hit["xe"]) / 2
                hit["cy"] = (hit["y"] + hit["ye"]) / 2
            else:
                groups.append({"cx": cx, "cy": cy, "x": x, "y": y, "xe": xe, "ye": ye,
                               "segs": [s]})

        chains = []
        print("\n=== 按位置归并后的 delogo 组 ===")
        for g in sorted(groups, key=lambda g: -sum(len(s['items']) for s in g['segs'])):
            pad = args.pad
            X = max(0, g["x"] - pad); Y = max(0, g["y"] - pad)
            W = min(g["xe"] - X + pad, 1920 - X); H = min(g["ye"] - Y + pad, 1080 - Y)
            # 合并相邻/重叠时段
            spans = sorted((max(0, s["t0"] - args.step),
                            min(dur, s["t1"] + args.step)) for s in g["segs"])
            merged = []
            for a, b in spans:
                if merged and a <= merged[-1][1] + 1:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            expr = "+".join(f"between(t,{a:.0f},{b:.0f})" for a, b in merged)
            chains.append(f"delogo=x={X}:y={Y}:w={W}:h={H}:show=0:enable='{expr}'")
            print(f"  框 x[{X},{X+W-1}] y[{Y},{Y+H-1}]  时段 {merged}")
        print("\n=== ffmpeg 滤镜链 ===")
        print(",".join(chains))


if __name__ == "__main__":
    main()
