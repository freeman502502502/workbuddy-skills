"""给剪映草稿加「个人水印」——用户强制默认规格（预设文本6 / 缩一半 / 右下角）。

规则（2026-12-18 起，用户强制）：
  内容「浩然大帝」/ 悠然体 / 白字 #ffffff / 气泡 / scale 0.159(预设一半) / 右下角 (0.75,-0.82)

用法：
  # 直接给视频建一个带水印草稿
  python add_watermark.py --video path.mp4 --name "草稿名"

  # 给已有草稿（JyProject 可打开的明文 draft_info.json）加水印轨
  python add_watermark.py --patch "草稿名" --duration 1591.1

依赖：jianying-editor 技能（vendor/pyJianYingDraft + jy_wrapper）。
"""
import os
import sys
import argparse

SKILL_ROOT = os.path.join(os.path.expanduser("~"), ".workbuddy", "skills", "jianying-editor")
sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts"))
sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts", "vendor"))

import pyJianYingDraft as draft
from jy_wrapper import JyProject

# === 水印默认规格（用户强制，勿随意改） ===
WM_TEXT = "浩然大帝"
WM_FONT = draft.FontType.悠然体
WM_COLOR = (1.0, 1.0, 1.0)          # #ffffff
WM_SIZE = 2.4                       # 预设6 font_size 15 × 0.318 × 0.5
WM_SCALE = 0.159                    # 预设6 缩放一半
WM_TRANSFORM_X = 0.886
WM_TRANSFORM_Y = -0.834             # 右下角, 气泡边缘距右/距底等长(约13px); 气泡宽>高, x需比y更靠边
BUBBLE_RES = "6748286155621405191"


def add_watermark(project, duration):
    seg = project.add_text_simple(
        WM_TEXT,
        start_time="0s",
        duration=f"{duration}s",
        track_name="Watermark",
        font=WM_FONT,
        style=draft.TextStyle(size=WM_SIZE, color=WM_COLOR, bold=False, align=1),
        border=draft.TextBorder(color=(0.0, 0.0, 0.0), alpha=1.0, width=50.0),
        clip_settings=draft.ClipSettings(
            transform_x=WM_TRANSFORM_X, transform_y=WM_TRANSFORM_Y,
            scale_x=WM_SCALE, scale_y=WM_SCALE,
        ),
    )
    try:
        seg.add_bubble(BUBBLE_RES, BUBBLE_RES)
    except Exception as e:
        print(f"[警告] 气泡未挂上: {e}")
    return seg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", help="视频路径（新建带水印草稿时用）")
    ap.add_argument("--name", help="草稿名")
    ap.add_argument("--duration", type=float, help="视频时长秒（新建时可从素材读；patch 时必填）")
    ap.add_argument("--patch", action="store_true", help="给已有草稿加水印轨")
    ap.add_argument("--keep-audio", action="store_true", help="保留视频原声（默认关原声，配乐场景用；仅下载+加水印时加此参数）")
    args = ap.parse_args()

    if not args.name:
        ap.error("需要 --name")

    if args.patch:
        if not args.duration:
            ap.error("--patch 需要 --duration")
        p = JyProject(args.name)
        add_watermark(p, args.duration)
        p.save()
        print(f"[OK] 水印已加到草稿「{args.name}」({args.duration}s)")
        return

    if not args.video:
        ap.error("新建草稿需要 --video")
    vm = draft.VideoMaterial(args.video)
    dur = args.duration or vm.duration / 1_000_000.0
    w, h = vm.width, vm.height
    p = JyProject(args.name, width=w, height=h, overwrite=True)
    seg = draft.VideoSegment(args.video, draft.Timerange(0, int(dur * 1_000_000)))
    seg.volume = 1.0 if args.keep_audio else 0.0
    p._ensure_track(draft.TrackType.video, "VideoTrack")
    p.script.add_segment(seg, "VideoTrack")
    add_watermark(p, dur)
    p.save()
    print(f"[OK] 草稿「{args.name}」已生成: 视频(去原声) + 水印 | {w}x{h} | {dur:.2f}s")


if __name__ == "__main__":
    main()
