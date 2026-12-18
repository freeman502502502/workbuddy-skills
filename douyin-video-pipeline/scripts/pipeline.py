"""抖音视频处理流水线 —— 一键编排。

    python pipeline.py <视频ID或URL> --out <输出目录> [--watermark auto|X,Y,W,H|none]

默认流程 (轻量, 不做字幕):
    下载 -> 元数据 -> 水印定位 -> 去水印 -> 抽关键帧 -> 剪映草稿
"""
import os, re, sys, argparse, subprocess, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def run(script, *args, check=True):
    cmd = [PY, os.path.join(HERE, script)] + [str(a) for a in args]
    print(f"\n>>> {script} {' '.join(str(a) for a in args)}", flush=True)
    r = subprocess.run(cmd)
    if check and r.returncode != 0:
        raise SystemExit(f"步骤失败: {script}")
    return r.returncode


def parse_vid(s):
    m = re.search(r"(\d{15,})", s)
    if m:
        return m.group(1)
    raise SystemExit(f"无法解析视频ID: {s}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url_or_id")
    ap.add_argument("--out", default=None)
    ap.add_argument("--watermark", default="auto",
                    help="auto | none | 'x,y,w,h' (delogo 区域)")
    ap.add_argument("--corner", default="auto",
                    choices=["auto", "rt", "rb", "lt", "lb"])
    ap.add_argument("--jianying", action="store_true", help="生成剪映草稿")
    ap.add_argument("--draft-name", default=None)
    ap.add_argument("--srt", default=None, help="字幕文件(可选)")
    ap.add_argument("--frames", type=int, default=12, help="关键帧数量")
    args = ap.parse_args()

    vid = parse_vid(args.url_or_id)
    out = args.out or os.path.join(os.getcwd(), f"douyin_{vid}")
    os.makedirs(out, exist_ok=True)
    print(f"视频ID {vid}\n输出   {out}")

    # 1. 下载
    run("fetch_video.py", vid, "--out", out)

    src = os.path.join(out, "source_raw.mp4")
    if not os.path.isfile(src):
        raise SystemExit("下载失败")
    dst = os.path.join(out, "source_nowm.mp4")

    # 2. 水印
    if args.watermark.lower() == "none":
        print("\n>>> 跳过水印环节")
        shutil.copy2(src, dst)
    else:
        frames = os.path.join(out, "frames")
        os.makedirs(frames, exist_ok=True)
        run("locate_watermark.py", "--video", src, "--out", frames,
            "--corner", args.corner)
        box = None
        if args.watermark.lower() != "auto":
            box = args.watermark
        if box:
            run("remove_watermark.py", "--src", src, "--dst", dst, "--box", box)
        else:
            print("\n>>> 水印区域未确定, 请人工复核 frames/corners_bright.jpg 后重跑")
            print(f"    确认后执行: python {os.path.join(HERE,'remove_watermark.py')} "
                  f"--src {src} --dst {dst} --box 'x,y,w,h'")
            shutil.copy2(src, dst)

    # 3. 关键帧 (内容理解素材)
    run("scan_content.py", "--video", dst, "--out", os.path.join(out, "frames"),
        "--mode", "frames", "--count", args.frames)

    # 4. 剪映草稿
    if args.jianying:
        name = args.draft_name or f"抖音-{vid}"
        cmd = ["make_draft.py", "--video", dst, "--name", name]
        if args.srt:
            cmd += ["--srt", args.srt]
        run(*cmd)

    print(f"\n{'='*56}\n完成\n{'='*56}")
    print(f"视频   {dst}")
    print(f"元数据 {os.path.join(out, 'meta.json')}")
    print(f"关键帧 {os.path.join(out, 'frames', 'keyframes')}")
    if args.jianying:
        print(f"剪映   首页顶部即见「{args.draft_name or f'抖音-{vid}'}」")


if __name__ == "__main__":
    main()
