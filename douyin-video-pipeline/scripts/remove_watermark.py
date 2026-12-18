"""去水印: 有水印用 delogo 修复, 无水印用 stream copy 无损转封装。"""
import os, sys, argparse, subprocess, time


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--dst", required=True)
    ap.add_argument("--box", default=None,
                    help="delogo 区域 x,y,w,h —— 留空则做无损 stream copy")
    ap.add_argument("--crf", default="18")
    args = ap.parse_args()

    exe = ffmpeg_exe()
    t0 = time.time()

    if not args.box:
        print("[去水印] 无水印 -> stream copy 无损转封装")
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-i", args.src,
               "-c", "copy", args.dst]
    else:
        x, y, w, h = [int(v) for v in args.box.split(",")]
        print(f"[去水印] delogo x={x} y={y} w={w} h={h}")
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-i", args.src,
               "-vf", f"delogo=x={x}:y={y}:w={w}:h={h}:show=0",
               "-c:v", "libx264", "-preset", "medium", "-crf", args.crf,
               "-pix_fmt", "yuv420p", "-c:a", "copy", args.dst]

    r = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print("ERR", r.stderr[-1500:], file=sys.stderr)
        sys.exit(1)

    sz = os.path.getsize(args.dst) / 1048576
    print(f"[完成] {args.dst}  ({sz:.1f} MB, {time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()
