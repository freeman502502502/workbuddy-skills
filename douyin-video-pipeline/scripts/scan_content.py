"""抽关键帧 + 生成接触表 —— 轻量内容理解 (不依赖 OCR/字幕)。

用途:
  1. --frames  : 均匀抽 N 张关键帧, 供多模态读图理解画面内容
  2. --sheets   : 生成接触表 (字幕带堆叠图), 仅当需要逐字稿校对时使用
  3. --sub-band : 定位字幕带 y 范围, 供 OCR 环节使用
"""
import os, sys, glob, shutil, subprocess, argparse
import numpy as np
from PIL import Image, ImageDraw


def ffmpeg_exe():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def probe_duration(exe, video):
    r = subprocess.run([exe, "-hide_banner", "-i", video], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    for line in r.stderr.splitlines():
        if "Duration:" in line:
            hms = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = hms.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return 0.0


def find_sub_band(exe, video, dur, n=12):
    """定位字幕带 y 范围。返回 (y_top, y_bottom) 或 None。"""
    votes = []
    for i in range(n):
        t = 5 + int((dur - 10) * i / max(1, n - 1))
        fd, path = __import__("tempfile").mkstemp(suffix=".jpg")
        os.close(fd)
        subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", "-ss", str(t),
                        "-i", video, "-frames:v", "1", "-q:v", "2", path], check=True)
        a = np.array(Image.open(path).convert("L"))
        os.unlink(path)
        rows = (a[800:, ] > 235).sum(axis=1)
        ys = [800 + j for j, c in enumerate(rows) if c > 80]
        if not ys:
            continue
        segs, s, p = [], ys[0], ys[0]
        for y in ys[1:]:
            if y - p > 4:
                segs.append((s, p)); s = y
            p = y
        segs.append((s, p))
        big = max(segs, key=lambda x: x[1] - x[0])
        if big[0] > 850:
            votes.append(big)
    if not votes:
        return None
    top = int(np.median([v[0] for v in votes]))
    bot = int(np.median([v[1] for v in votes]))
    return top, bot


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", default="frames")
    ap.add_argument("--mode", default="frames", choices=["frames", "sheets", "sub-band"])
    ap.add_argument("--count", type=int, default=12)
    ap.add_argument("--every", type=float, default=2.0, help="sheets 模式采样间隔(秒)")
    ap.add_argument("--rows", type=int, default=12, help="sheets 模式每图行数")
    ap.add_argument("--band", default=None, help="sheets 模式字幕带 y0,h, 如 903,62")
    args = ap.parse_args()

    exe = ffmpeg_exe()
    dur = probe_duration(exe, args.video)
    os.makedirs(args.out, exist_ok=True)
    print(f"时长 {dur:.2f}s")

    if args.mode == "sub-band":
        band = find_sub_band(exe, args.video, dur)
        print("字幕带:", band)
        return

    if args.mode == "frames":
        d = os.path.join(args.out, "keyframes")
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d, exist_ok=True)
        for i in range(args.count):
            t = round(dur * (i + 0.5) / args.count, 2)
            subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", "-ss", str(t),
                            "-i", args.video, "-frames:v", "1", "-q:v", "2",
                            os.path.join(d, f"k{i:02d}_t{t:.0f}s.jpg")], check=True)
        print(f"[关键帧] {args.count} 张 -> {d}")
        for f in sorted(glob.glob(os.path.join(d, "*.jpg"))):
            print("  ", f)
        return

    # sheets 模式
    if not args.band:
        band = find_sub_band(exe, args.video, dur)
        if not band:
            print("未定位到字幕带, 无法生成接触表")
            sys.exit(1)
        y0 = max(0, band[0] - 7)
        h = (band[1] - band[0]) + 14
    else:
        y0, h = [int(v) for v in args.band.split(",")]
    print(f"字幕带 crop=1920:{h}:0:{y0}")

    d = os.path.join(args.out, "sheetframes")
    sd = os.path.join(args.out, "sheets")
    shutil.rmtree(d, ignore_errors=True)
    shutil.rmtree(sd, ignore_errors=True)
    os.makedirs(d, exist_ok=True)
    os.makedirs(sd, exist_ok=True)

    subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", "-i", args.video,
                    "-vf", f"fps={1/args.every},crop=1920:{h}:0:{y0},scale=1400:46",
                    "-q:v", "3", os.path.join(d, "s_%05d.jpg")], check=True)
    files = sorted(glob.glob(os.path.join(d, "*.jpg")))
    print(f"帧数 {len(files)}")

    n = 0
    for i in range(0, len(files), args.rows):
        chunk = files[i:i + args.rows]
        sheet = Image.new("RGB", (1460, (46 + 6) * len(chunk) + 12), (25, 25, 28))
        dr = ImageDraw.Draw(sheet)
        for j, f in enumerate(chunk):
            idx = int(os.path.basename(f).split("_")[1].split(".")[0])
            t = (idx - 1) * args.every
            y = j * 52 + 6
            sheet.paste(Image.open(f).convert("RGB"), (66, y))
            dr.text((4, y + 16), f"{int(t//60):02d}:{t%60:04.1f}", fill=(255, 210, 90))
        sheet.save(os.path.join(sd, f"s{n:02d}.jpg"), quality=90)
        n += 1
    print(f"[接触表] {n} 张 -> {sd}")


if __name__ == "__main__":
    main()
