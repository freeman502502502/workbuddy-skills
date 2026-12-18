"""配置驱动的剪映配乐草稿生成器。

用法：
    python build_music_draft.py config.json

复制到项目根目录后运行。依赖用户级 jianying-editor 技能。
默认只生成草稿，不导出。
"""
import argparse
import json
import os
import random
import subprocess
import sys

# ---------- 环境 ----------
SKILL_ROOT = os.getenv("JY_SKILL_ROOT") or os.path.join(
    os.path.expanduser("~"), ".workbuddy", "skills", "jianying-editor"
)
for sub in ("scripts", os.path.join("scripts", "vendor")):
    path = os.path.join(SKILL_ROOT, sub)
    if path not in sys.path:
        sys.path.insert(0, path)

FFMPEG_DIR = os.getenv("FFMPEG_DIR") or os.path.join(
    os.path.expanduser("~"), ".workbuddy", "binaries", "ffmpeg"
)
if os.path.isdir(FFMPEG_DIR) and FFMPEG_DIR not in os.environ.get("PATH", ""):
    os.environ["PATH"] = FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")

import pyJianYingDraft as draft
from jy_wrapper import JyProject, get_default_drafts_root
from pyJianYingDraft.time_util import Timerange

US = 1_000_000


def us(seconds):
    return int(round(float(seconds) * US))


def probe_duration(path, audio=False):
    """探测媒体时长（秒）。优先用 pyJianYingDraft 的 Material，失败回退 ffprobe。"""
    try:
        mat = draft.AudioMaterial(path) if audio else draft.VideoMaterial(path)
        if mat.duration and mat.duration > 0:
            return mat.duration / US
    except Exception as exc:
        print(f"   [提示] Material 解析失败({os.path.basename(path)}): {exc}")
    try:
        out = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", path,
            ],
            capture_output=True, text=True, timeout=10,
        )
        return float(out.stdout.strip())
    except Exception as exc:
        print(f"   [警告] ffprobe 也失败({os.path.basename(path)}): {exc}")
        return 0.0


def resolve_enum(enum_cls, name):
    """解析中文枚举名，兼容空格/连字符和 value.name。"""
    if not name:
        return None
    name = str(name)
    candidates = (name, name.replace(" ", "_").replace("-", "_"))
    for cand in candidates:
        if hasattr(enum_cls, cand):
            return getattr(enum_cls, cand)
    for member in enum_cls:
        meta = getattr(member, "value", None)
        if meta is not None and getattr(meta, "name", None) == name:
            return member
    low = name.lower()
    for member in enum_cls:
        meta = getattr(member, "value", None)
        n = str(getattr(meta, "name", "")).lower()
        if n and (low in n or n in low):
            return member
    raise ValueError(f"找不到枚举 {enum_cls.__name__}.{name}")


def fix_filters(project_name, strength_map, drafts_root=None):
    """把滤镜从 materials.effects 挪到 materials.filters 并补 value。"""
    root = drafts_root or get_default_drafts_root()
    path = os.path.join(root, project_name, "draft_info.json")
    if not os.path.isfile(path):
        print("   [警告] 未找到 draft_info.json，跳过滤镜修正")
        return
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    mats = data.setdefault("materials", {})
    moved = []
    for e in list(mats.get("effects", [])):
        if e.get("type") != "filter":
            continue
        e["value"] = strength_map.get(e.get("name"), 1.0)
        e.setdefault("intensity", 1.0)
        e["intensity_key"] = ""
        e.setdefault("time_range", None)
        e.setdefault("version", "")
        e.setdefault("sub_type", "none")
        mats["effects"].remove(e)
        moved.append(e)
    if moved:
        mats.setdefault("filters", []).extend(moved)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    print(f"   滤镜修正: {len(moved)} 个 -> materials.filters")


def build(config_path):
    with open(config_path, encoding="utf-8") as f:
        cfg = json.load(f)

    name = cfg.get("name")
    video = cfg.get("video")
    if not name or not video:
        raise ValueError("配置必须包含 name 和 video")
    if not os.path.isfile(video):
        raise FileNotFoundError(video)

    bgm = cfg.get("bgm") or None
    if bgm and not os.path.isfile(bgm):
        raise FileNotFoundError(bgm)

    width = int(cfg.get("width") or 1920)
    height = int(cfg.get("height") or 1080)
    pregraded = cfg.get("pregraded_file") or None
    if pregraded and not os.path.isfile(pregraded):
        raise FileNotFoundError(pregraded)

    # ---- 时长计算 ----
    beat_cfg = cfg.get("beat") or {}
    beats_json = beat_cfg.get("beats_json") or None
    beats_data = None
    if beat_cfg.get("enabled") and beats_json:
        with open(beats_json, encoding="utf-8") as f:
            beats_data = json.load(f)

    if cfg.get("audio_duration") not in (None, ""):
        audio_dur = float(cfg["audio_duration"])
    elif bgm:
        audio_dur = probe_duration(bgm, audio=True)
    elif beats_data:
        audio_dur = float(beats_data.get("duration") or 0.0)
    else:
        audio_dur = 0.0

    mat_source = draft.VideoMaterial(pregraded) if pregraded else draft.VideoMaterial(video)
    phys_dur = mat_source.duration / US

    cut_start = float(cfg.get("cut_start") or 0.0)
    cut_end_cfg = cfg.get("cut_end")
    cut_end = float(cut_end_cfg) if cut_end_cfg not in (None, "") else phys_dur
    cut_end = min(cut_end, phys_dur)
    kept = max(0.1, cut_end - cut_start)

    if cfg.get("target_duration") not in (None, ""):
        target = float(cfg["target_duration"])
    elif cfg.get("fit_to_audio", True) and audio_dur > 0:
        target = audio_dur
    else:
        target = kept

    speed_cfg = cfg.get("speed")
    speed = float(speed_cfg) if speed_cfg not in (None, "") else kept / target if target > 0 else 1.0

    if pregraded:
        speed = 1.0
        cut_start, cut_end = 0.0, phys_dur
        if audio_dur > 0 and abs(phys_dur - audio_dur) > 0.25:
            print(f"   [警告] 预调色素材 {phys_dur:.2f}s 与音频 {audio_dur:.2f}s 相差较大")
        target = min(phys_dur, target if target > 0 else phys_dur)

    print(f"素材 {phys_dur:.2f}s | 保留 {cut_start:.2f}~{cut_end:.2f}s ({kept:.2f}s)")
    print(f"目标 {target:.2f}s | speed={speed:.4f}x | 原声={'关' if cfg.get('mute_original', True) else '开'}")

    # ---- 建工程 ----
    p = JyProject(
        name, width=width, height=height, overwrite=True,
        drafts_root=cfg.get("drafts_root") or None,
    )
    p._ensure_track(draft.TrackType.video, "VideoTrack")

    volume = 0.0 if cfg.get("mute_original", True) else 1.0
    filters = cfg.get("filters") or []
    filter_enums = []
    for f in filters:
        enum_name = f.get("name") if isinstance(f, dict) else str(f)
        intensity = float(f.get("intensity", 100.0)) if isinstance(f, dict) else 100.0
        filter_enums.append((resolve_enum(draft.FilterType, enum_name), intensity))

    built = []
    order = None
    bar = None

    if beat_cfg.get("enabled") and beats_data:
        strong = beats_data.get("strong") or beats_data.get("onsets") or []
        group_size = int(beat_cfg.get("group_size") or 4)
        min_cut = float(beat_cfg.get("min_cut") or 1.0)
        max_cut = max(min_cut + 0.5, target - 0.5)
        bar = strong[::group_size]
        bar = [t for t in bar if min_cut < t < max_cut]
        bar = sorted(set(round(float(t), 3) for t in [0.0] + bar + [target]))

        segs = []
        for i in range(len(bar) - 1):
            t0, t1 = bar[i], bar[i + 1]
            target_dur = t1 - t0
            src_start = cut_start + t0 * speed
            src_dur = target_dur * speed
            if src_start + src_dur > cut_end:
                src_dur = cut_end - src_start
                target_dur = src_dur / speed
            if src_dur <= 0.05:
                continue
            segs.append({
                "src_start": src_start, "src_dur": src_dur,
                "target_dur": target_dur, "audio_t": t0,
            })

        order = list(range(len(segs)))
        if beat_cfg.get("shuffle", True):
            random.seed(int(beat_cfg.get("shuffle_seed") or 20261207))
            random.shuffle(order)

        trans_type = None
        if beat_cfg.get("transition"):
            trans_type = resolve_enum(draft.TransitionType, beat_cfg["transition"])
        trans_dur = str(beat_cfg.get("transition_duration") or "0.4s")

        cursor = 0.0
        for idx in order:
            s = segs[idx]
            seg = draft.VideoSegment(
                mat_source,
                Timerange(us(cursor), us(s["target_dur"])),
                source_timerange=Timerange(us(s["src_start"]), us(s["src_dur"])),
                speed=speed,
                volume=volume,
            )
            seg.target_timerange.start = us(cursor)  # 防止浮点误差累积
            for ftype, intensity in filter_enums:
                seg.add_filter(ftype, intensity)
            if trans_type is not None:
                seg.add_transition(trans_type, duration=trans_dur)
            p.script.add_segment(seg, "VideoTrack")
            actual = seg.target_timerange.duration / US
            built.append({
                "timeline_start": round(cursor, 4),
                "timeline_dur": round(actual, 4),
                "source_start": round(s["src_start"], 4),
                "audio_t": round(s["audio_t"], 4),
            })
            cursor += actual
        total = cursor
    else:
        seg = draft.VideoSegment(
            mat_source,
            Timerange(0, us(target)),
            source_timerange=Timerange(us(cut_start), us(cut_end - cut_start)),
            speed=speed,
            volume=volume,
        )
        for ftype, intensity in filter_enums:
            seg.add_filter(ftype, intensity)
        p.script.add_segment(seg, "VideoTrack")
        total = seg.target_timerange.duration / US
        built.append({
            "timeline_start": 0.0,
            "timeline_dur": round(total, 4),
            "source_start": round(cut_start, 4),
            "source_dur": round(cut_end - cut_start, 4),
        })

    # ---- BGM ----
    if bgm:
        a = p.add_audio_safe(bgm, start_time=0, duration=us(audio_dur or target), track_name="AudioTrack")
        if a is not None:
            a.volume = float(cfg.get("bgm_volume", 0.85))
            print(f"BGM: {os.path.basename(bgm)} | 音量 {a.volume}")
        else:
            print("[警告] BGM 未能写入音频轨")
    else:
        print("未配置 BGM，跳过音频轨")

    # ---- 字幕 ----
    subs = cfg.get("subtitles") or []
    if subs:
        style_cfg = cfg.get("subtitle_style") or {}
        font_type = resolve_enum(draft.FontType, style_cfg.get("font") or "风铃悠悠")
        text_style = draft.TextStyle(
            size=float(style_cfg.get("size") or 8.0),
            color=tuple(style_cfg.get("color") or [1.0, 0.83, 0.0]),
            bold=bool(style_cfg.get("bold", True)),
        )
        border = draft.TextBorder(
            color=tuple(style_cfg.get("border_color") or [0.0, 0.0, 0.0]),
            alpha=1.0,
            width=float(style_cfg.get("border_width") or 50.0),
        )
        clip = draft.ClipSettings(transform_y=float(style_cfg.get("transform_y") or -0.78))
        for item in subs:
            text = item.get("text") if isinstance(item, dict) else str(item)
            start = float(item.get("start") or 0.0) if isinstance(item, dict) else 0.0
            if isinstance(item, dict) and item.get("end") is not None:
                dur = float(item["end"]) - start
            elif isinstance(item, dict) and item.get("duration") is not None:
                dur = float(item["duration"])
            else:
                dur = 3.0
            if dur <= 0:
                continue
            p.add_text_simple(
                text, start_time=f"{start}s", duration=f"{dur}s",
                track_name="Subtitles", font=font_type,
                style=text_style, border=border, clip_settings=clip,
            )
        print(f"字幕: {len(subs)} 条 | {style_cfg.get('font') or '风铃悠悠'}")

    # ---- 保存 ----
    result = p.save()
    strength = {}
    for f in filters:
        if isinstance(f, dict) and f.get("name"):
            strength[f["name"]] = float(f.get("intensity", 100.0)) / 100.0
    fix_filters(name, strength, cfg.get("drafts_root"))

    manifest_path = cfg.get("manifest") or os.path.splitext(config_path)[0] + ".manifest.json"
    manifest = {
        "name": name,
        "video": video,
        "bgm": bgm,
        "pregraded_file": pregraded,
        "source_duration": round(phys_dur, 4),
        "audio_duration": round(audio_dur, 4),
        "cut_start": round(cut_start, 4),
        "cut_end": round(cut_end, 4),
        "speed": round(speed, 6),
        "target_duration": round(target, 4),
        "timeline_duration": round(total, 4),
        "beat_enabled": bool(beat_cfg.get("enabled")),
        "bar_cuts": bar,
        "shuffle_order": order,
        "segments": built,
        "saved": result,
    }
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(f"\n草稿已保存: {name}")
    print(f"总时长 {total:.2f}s | 片段 {len(built)} | manifest: {manifest_path}")
    print("下一步：在剪映 11.9.3 打开验证。未导出。")


def main():
    ap = argparse.ArgumentParser(description="剪映配乐草稿生成器")
    ap.add_argument("config", nargs="?", help="配置 JSON 路径")
    ap.add_argument("--config", dest="config_opt", help="配置 JSON 路径（另一种写法）")
    args = ap.parse_args()
    config_path = args.config_opt or args.config
    if not config_path:
        ap.error("需要提供配置 JSON 路径")
    build(os.path.abspath(config_path))


if __name__ == "__main__":
    main()
