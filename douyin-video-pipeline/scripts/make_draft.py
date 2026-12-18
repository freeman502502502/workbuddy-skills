"""生成剪映 (JianYing) 明文草稿并注册到 root_meta_info.json。

剪映 8.9 草稿机制:
  - draft_content.json 保存时才加密, 但加载明文草稿完全可行
  - root_meta_info.json 是明文索引, insert(0) 即可注册
  - 剪映重写 draft_meta_info.json = 已成功解析该草稿
"""
import os, sys, json, time, uuid, shutil, subprocess, argparse

DRAFT_ROOT = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~\\AppData\\Local")),
                          "JianyingPro", "User Data", "Projects", "com.lveditor.draft")


def now_us():
    return int(time.time() * 1_000_000)


def ffmpeg_exe():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def register_in_root(name, folder, draft_id, duration_us):
    rm = os.path.join(DRAFT_ROOT, "root_meta_info.json")
    with open(rm, "r", encoding="utf-8") as f:
        data = json.load(f)
    stores = [x for x in data.get("all_draft_store", []) if x.get("draft_name") != name]
    fp = folder.replace("\\", "/")
    entry = {
        "draft_cloud_last_action_download": False,
        "draft_cloud_purchase_info": "",
        "draft_cloud_template_id": "",
        "draft_cloud_tutorial_info": "",
        "draft_cloud_videocut_purchase_info": "",
        "draft_cover": fp + "/draft_cover.jpg",
        "draft_fold_path": fp,
        "draft_id": draft_id,
        "draft_is_ai_shorts": False,
        "draft_is_invisible": False,
        "draft_json_file": fp + "/draft_content.json",
        "draft_name": name,
        "draft_new_version": "",
        "draft_root_path": DRAFT_ROOT.replace("/", "\\"),
        "draft_timeline_materials_size": 0,
        "draft_type": "",
        "tm_draft_cloud_completed": False,
        "tm_draft_cloud_modified": 0,
        "tm_draft_create": now_us(),
        "tm_draft_modified": now_us(),
        "tm_draft_removed": 0,
        "tm_duration": duration_us,
    }
    stores.insert(0, entry)
    data["all_draft_store"] = stores
    with open(rm, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return entry


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True, help="视频素材路径")
    ap.add_argument("--name", required=True, help="草稿名")
    ap.add_argument("--srt", default=None, help="字幕文件(可选)")
    ap.add_argument("--duration", type=float, default=None, help="视频时长秒")
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--fps", type=int, default=30)
    args = ap.parse_args()

    import pyJianYingDraft as draft

    dur = args.duration
    if dur is None:
        r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", args.video],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        for line in r.stderr.splitlines():
            if "Duration:" in line:
                hms = line.split("Duration:")[1].split(",")[0].strip()
                h, m, s = hms.split(":")
                dur = int(h) * 3600 + int(m) * 60 + float(s)

    folder = draft.DraftFolder(DRAFT_ROOT)
    script = folder.create_draft(args.name, args.width, args.height, args.fps)
    track = script.append_track(draft.TrackSpec(draft.TrackType.video))

    mat = draft.VideoMaterial(args.video)
    dur_us = min(int(dur * 1_000_000), mat.duration)
    tr = draft.Timerange(0, dur_us)
    script.add_segment(draft.VideoSegment(mat, tr, source_timerange=tr), track)
    print(f"[OK] 视频片段已加入, 使用 {dur_us/1e6:.2f}s")

    if args.srt and os.path.isfile(args.srt):
        try:
            script.import_srt(args.srt, "字幕")
            print("[OK] 字幕已导入")
        except Exception as e:
            print(f"[警告] 字幕导入失败: {e}")

    out_dir = os.path.join(DRAFT_ROOT, args.name)
    os.makedirs(out_dir, exist_ok=True)
    script.dump(os.path.join(out_dir, "draft_content.json"))
    print(f"[OK] 明文草稿 -> {out_dir}")

    for fn, content in [
        ("draft_settings", json.dumps({"version": 360000, "source": "default"}, ensure_ascii=False)),
        ("draft_agency_config.json", "{}"),
        ("draft_biz_config.json", ""),
        ("attachment_pc_common.json", "{}"),
    ]:
        p = os.path.join(out_dir, fn)
        if not os.path.isfile(p):
            with open(p, "w", encoding="utf-8") as f:
                f.write(content)

    draft_id = str(uuid.uuid4()).upper()
    meta = {"draft_id": draft_id, "draft_name": args.name, "draft_fold_path": out_dir,
            "draft_json_file": os.path.join(out_dir, "draft_content.json"),
            "draft_root_path": DRAFT_ROOT, "draft_timeline_materials_size": 0,
            "draft_type": "", "tm_draft_create": now_us(), "tm_draft_modified": now_us(),
            "tm_draft_removed": 0, "tm_duration": int(dur * 1_000_000)}
    with open(os.path.join(out_dir, "draft_meta_info.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)

    cover = os.path.join(out_dir, "draft_cover.jpg")
    if not os.path.isfile(cover):
        tmp = os.path.join(os.path.dirname(args.video), "_cover_tmp.jpg")
        subprocess.run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
                        "-ss", "60", "-i", args.video, "-frames:v", "1",
                        "-vf", "scale=640:-2", "-q:v", "2", tmp], check=True)
        shutil.copy2(tmp, cover)

    register_in_root(args.name, out_dir, draft_id, meta["tm_duration"])
    print(f"[OK] 已注册到 root_meta_info.json: {args.name}")
    print(f"     draft_id = {draft_id}")


if __name__ == "__main__":
    main()
