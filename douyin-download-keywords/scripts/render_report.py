"""Render the fixed keyword-report skeleton from meta.json.

Usage:
  python render_report.py --meta <dir>/meta.json --vid <ID> --out <dir>/keywords.md

Fills ID/title/author/tags/duration/resolution; leaves keyword/summary/advice
asTODO placeholders for the agent to complete after reading keyframes.
"""
import argparse
import json
import os


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", required=True)
    ap.add_argument("--vid", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    meta = json.load(open(args.meta, encoding="utf-8"))
    title = meta.get("标题") or ""
    author = meta.get("作者") or ""
    tags = meta.get("话题") or []
    tag_str = " ".join("#" + t.lstrip("#") for t in tags) if tags else "无"
    dur = meta.get("时长秒")
    dur_str = ("%.1fs" % dur) if isinstance(dur, (int, float)) else "未知"
    res = meta.get("参数") or "未知"

    text = (
        "视频ID：%s\n"
        "标题：%s\n"
        "作者：%s\n"
        "话题标签：%s\n"
        "时长 / 分辨率：%s / %s\n"
        "\n"
        "【关键词】TODO：8~15 个，逗号分隔\n"
        "\n"
        "【内容梗概】TODO：3~5 句\n"
        "\n"
        "【二创建议】TODO：3 条，每条一句\n"
    ) % (args.vid, title, author, tag_str, dur_str, res)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(text)
    print("skeleton ->", args.out)
    print("Next: read 8-12 keyframes, then replace the three TODO lines.")


if __name__ == "__main__":
    main()
