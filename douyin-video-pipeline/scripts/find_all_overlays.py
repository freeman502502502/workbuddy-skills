"""全画面固定叠加物检测 —— 找出画面中所有位置的水印。

原理: 水印是固定叠加层, 在移动画面中表现为「局部对比度异常」的像素持续出现在同一位置;
画面内容虽会局部异常, 但不会持续在同一位置以同样的形态出现。
对 N 帧统计「局部异常」的像素出现比例, 高比例区域 = 固定叠加物。

用法:
    python find_all_overlays.py --video in.mp4 --out frames/ [--frames 30] [--ratio 0.3]
"""
import os, sys, argparse, subprocess, tempfile
import numpy as np
from PIL import Image


def ffmpeg_exe():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def box_blur(a, r=4):
    """快速盒式模糊 (滑动和), 估计局部背景。保持原尺寸 HxW。"""
    k = 2 * r + 1
    H, W = a.shape
    # 右侧多补 1 列, 使 c[:, k:] 与 c[:, :-k] 长度均为 W
    pad = np.pad(a, ((0, 0), (r, r + 1)), mode="edge")
    c = np.cumsum(pad, axis=1)
    out = (c[:, k:] - c[:, :-k]) / k          # (H, W)
    pad = np.pad(out, ((r, r + 1), (0, 0)), mode="edge")
    c = np.cumsum(pad, axis=0)
    out = (c[k:, :] - c[:-k, :]) / k          # (H, W)
    return out[:H, :W]


def grab(exe, video, t, w=480):
    fd, p = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", "-ss", str(t),
                    "-i", video, "-frames:v", "1",
                    "-vf", f"scale={w}:-2", "-q:v", "3", p], check=True)
    a = np.array(Image.open(p).convert("L")).astype("float32")
    os.unlink(p)
    return a


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", default="frames")
    ap.add_argument("--frames", type=int, default=30)
    ap.add_argument("--ratio", type=float, default=0.30)
    ap.add_argument("--width", type=int, default=480)
    ap.add_argument("--min-pixels", type=int, default=80)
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
    print(f"时长 {dur:.1f}s, 采样 {args.frames} 帧 @ {args.width}px 宽")

    acc = None
    for i in range(args.frames):
        t = dur * (i + 0.5) / args.frames
        a = grab(exe, args.video, t, args.width)
        bg = box_blur(a, 4)
        m = np.abs(a - bg) > 18
        acc = m.astype("float32") if acc is None else acc + m
        print(f"  {i+1}/{args.frames} t={t:.0f}s", flush=True)

    ratio = acc / args.frames
    core = ratio >= args.ratio
    print(f"\n固定叠加像素数: {int(core.sum())} (占比阈值 {args.ratio})")

    # 找出成片的连通区域 (粗网格聚合)
    h, w = core.shape
    bs = 8
    gh, gw = h // bs, w // bs
    blocks = core[:gh * bs, :gw * bs].reshape(gh, bs, gw, bs).sum(axis=(1, 3))
    thr = max(args.min_pixels * bs * bs / (args.width / 480) ** 2, 400)
    hits = np.argwhere(blocks >= thr / (bs * bs) * 1.0)
    print(f"候选网格块: {len(hits)}")

    # 合并相邻块
    if len(hits):
        seen = set()
        clusters = []
        for gy, gx in hits:
            if (gy, gx) in seen:
                continue
            stack = [(gy, gx)]
            seen.add((gy, gx))
            cells = []
            while stack:
                cy, cx = stack.pop()
                cells.append((cy, cx))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < gh and 0 <= nx < gw and (ny, nx) not in seen:
                            if blocks[ny, nx] >= thr / (bs * bs):
                                seen.add((ny, nx))
                                stack.append((ny, nx))
            ys = [c[0] for c in cells]
            xs = [c[1] for c in cells]
            clusters.append((min(ys), max(ys), min(xs), max(xs), len(cells)))
        clusters.sort(key=lambda c: -c[4])
        scale = 1920.0 / args.width
        print("\n=== 固定叠加物候选 (换算回 1920 宽) ===")
        for y0, y1, x0, x1, n in clusters[:12]:
            X0, X1 = int(x0 * bs * scale), int((x1 + 1) * bs * scale)
            Y0, Y1 = int(y0 * bs * scale), int((y1 + 1) * bs * scale)
            print(f"  x[{X0},{X1}] y[{Y0},{Y1}]  块数 {n}  ({X1-X0}x{Y1-Y0})")

    # 存 mask 供目视
    vis = (np.clip(ratio * 3, 0, 1) * 255).astype("uint8")
    Image.fromarray(vis).resize((args.width, int(args.width * h / w))).save(
        os.path.join(args.out, "overlay_ratio.png"))
    print(f"\n热力图 -> {os.path.join(args.out, 'overlay_ratio.png')}")


if __name__ == "__main__":
    main()
