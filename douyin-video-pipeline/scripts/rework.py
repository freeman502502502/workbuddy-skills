"""抖音视频二创一键脚本：去作者水印 + 加「我的水印」+ 生成剪映草稿。

把「下载母版之后」的两步固化成一条命令，下次直接跑：
  ① 去作者角标：有确认的 box 才 delogo，否则 stream copy 无损转封装
  ② 加我的水印：预设6规格（浩然大帝/悠然体/白字/气泡/scale 0.159/右下角等距）
  ③ 生成剪映草稿（视频 + 水印两轨，默认保留原声）

用法（先下载母版 source_raw.mp4 到输出目录）：
  # 标准：无作者角标 / 未确认 box —— stream copy，安全无损
  python rework.py --video <目录>/source_raw.mp4 --name "草稿名"

  # 先扫描定位作者角标（输出四角对照图 + 建议 box，人工 3 倍放大复核）
  python rework.py --video <目录>/source_raw.mp4 --name "草稿名" --scan

  # 确认作者角标 box 后 delogo 去除（x,y,w,h，基于 1920x1080 源分辨率）
  python rework.py --video <目录>/source_raw.mp4 --name "草稿名" --box 1500,40,380,70

  # 关原声（配乐场景；默认保留原声）
  python rework.py --video <目录>/source_raw.mp4 --name "草稿名" --mute

  # 生成后尝试打开剪映（调用工作区已验证的 jy_auto，仅当前机器可用）
  python rework.py --video <目录>/source_raw.mp4 --name "草稿名" --open

产物（都在视频所在目录）：
  source_nowm.mp4      去水印母版
  frames/              扫描对照图（--scan 时）
剪映草稿：
  <草稿名>              JyProject 生成，2 轨（视频 + 水印）

依赖：jianying-editor 技能（vendor/pyJianYingDraft + jy_wrapper）；
      去水印/扫描用本技能的 remove_watermark.py / locate_watermark.py。
"""
import os
import sys
import argparse
import subprocess
import glob

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
PY = sys.executable

# 「我的水印」规格（用户强制默认，2026-12-18）——与 add_watermark.py 保持一致
WM_TEXT = "浩然大帝"
WM_FONT_NAME = "悠然体"
WM_COLOR = (1.0, 1.0, 1.0)
WM_SIZE = 2.4
WM_SCALE = 0.159
WM_TRANSFORM_X = 0.886
WM_TRANSFORM_Y = -0.834
BUBBLE_RES = "6748286155621405191"


def run(cmd, **kw):
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, **kw)


def scan_watermark(video, out_dir):
    """扫描作者角标位置，输出对照图 + 建议 box（不自动应用）。"""
    frames = os.path.join(out_dir, "frames")
    os.makedirs(frames, exist_ok=True)
    run([PY, os.path.join(HERE, "locate_watermark.py"),
         "--video", video, "--out", frames, "--corner", "auto"])
    print("\n[扫描完成] 请人工 3 倍放大复核 frames/corners_bright.jpg：")
    print("  - 若四角是滚动字幕/画面内容 → 不要 delogo，直接跑本脚本（不带 --box）")
    print("  - 若确有固定作者角标 → 按建议 box 加 --box x,y,w,h 重跑\n")


def remove_watermark(video, out_dir, box=None):
    """去作者水印：有 box 才 delogo，否则 stream copy。"""
    dst = os.path.join(out_dir, "source_nowm.mp4")
    cmd = [PY, os.path.join(HERE, "remove_watermark.py"),
           "--src", video, "--dst", dst]
    if box:
        cmd += ["--box", box]
    run(cmd)
    return dst


def build_draft(nowm, name, keep_audio=True):
    """生成剪映草稿：视频 + 我的水印两轨。"""
    sys.path.insert(0, os.path.join(os.path.expanduser("~"), ".workbuddy",
                                    "skills", "jianying-editor", "scripts"))
    sys.path.insert(0, os.path.join(os.path.expanduser("~"), ".workbuddy",
                                    "skills", "jianying-editor", "scripts", "vendor"))
    import pyJianYingDraft as draft
    from jy_wrapper import JyProject

    vm = draft.VideoMaterial(nowm)
    dur = vm.duration / 1_000_000.0
    w, h = vm.width, vm.height
    proj = JyProject(name, width=w, height=h, overwrite=True)

    seg = draft.VideoSegment(nowm, draft.Timerange(0, int(dur * 1_000_000)))
    seg.volume = 1.0 if keep_audio else 0.0
    proj._ensure_track(draft.TrackType.video, "VideoTrack")
    proj.script.add_segment(seg, "VideoTrack")

    wm = proj.add_text_simple(
        WM_TEXT, start_time="0s", duration=f"{dur}s", track_name="Watermark",
        font=draft.FontType.悠然体,
        style=draft.TextStyle(size=WM_SIZE, color=WM_COLOR, bold=False, align=1),
        border=draft.TextBorder(color=(0.0, 0.0, 0.0), alpha=1.0, width=50.0),
        clip_settings=draft.ClipSettings(
            transform_x=WM_TRANSFORM_X, transform_y=WM_TRANSFORM_Y,
            scale_x=WM_SCALE, scale_y=WM_SCALE,
        ),
    )
    try:
        wm.add_bubble(BUBBLE_RES, BUBBLE_RES)
    except Exception as e:
        print(f"[警告] 气泡未挂上: {e}")

    proj.save()
    print(f"[草稿] 「{name}」已生成: 视频({'原声' if keep_audio else '静音'}) + 我的水印 | {w}x{h} | {dur:.2f}s")
    return name


def open_in_jy(name):
    """尝试在当前机器打开剪映草稿（依赖工作区 jy_auto，可移植性差，失败不阻断）。"""
    work = r"E:\WorkBuddy\2026-10-24-14-56-05\work"
    exe = r"C:\Users\Administrator\AppData\Local\JianyingPro\Apps\11.9.3.14945\JianyingPro.exe"
    try:
        if os.path.isfile(exe):
            import time
            if not any("JianyingPro.exe" in p for p in _proc_list()):
                subprocess.Popen([exe], cwd=os.path.dirname(exe))
                time.sleep(16)
        sys.path.insert(0, work)
        import jy_auto
        ok = jy_auto.open_draft(name)
        print(f"[剪映] 打开{'成功' if ok else '失败（请手动在剪映里双击草稿缩略图）'}")
    except Exception as e:
        print(f"[剪映] 自动打开不可用: {e}；请在剪映里手动打开草稿「{name}」")


def _proc_list():
    try:
        import subprocess as sp
        out = sp.run(["tasklist"], capture_output=True).stdout.decode("gbk", errors="ignore")
        return out.splitlines()
    except Exception:
        return []


def main():
    ap = argparse.ArgumentParser(description="去作者水印 + 加我的水印 + 生成剪映草稿")
    ap.add_argument("--video", required=True, help="源视频路径（web play_addr 母版）")
    ap.add_argument("--name", required=True, help="剪映草稿名")
    ap.add_argument("--scan", action="store_true", help="先扫描定位作者角标（输出对照图和建议 box）")
    ap.add_argument("--box", default=None, help="确认的作者角标区域 x,y,w,h（基于 1920x1080 源）")
    ap.add_argument("--mute", action="store_true", help="关原声（默认保留原声）")
    ap.add_argument("--open", action="store_true", help="生成后尝试打开剪映草稿")
    args = ap.parse_args()

    video = args.video
    if not os.path.isfile(video):
        raise SystemExit(f"视频不存在: {video}")
    out_dir = os.path.dirname(os.path.abspath(video))

    if args.scan:
        scan_watermark(video, out_dir)
        # 只扫描：确认后再决定 --box 或直接跑，避免误把滚动字幕当水印
        if not args.box:
            print("[提示] 扫描完成。无作者角标 → 去掉 --scan 重跑；确有角标 → 加 --box x,y,w,h 重跑。")
            return

    nowm = remove_watermark(video, out_dir, args.box)
    build_draft(nowm, args.name, keep_audio=not args.mute)
    if args.open:
        open_in_jy(args.name)


if __name__ == "__main__":
    main()
