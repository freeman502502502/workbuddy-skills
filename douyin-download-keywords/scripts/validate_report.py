"""Validate the fixed report format. Mechanical checks only.

Usage: python validate_report.py <keywords.md> [--strict]

Checks:
  - all required field lines present and non-empty
  - video ID 15-20 digits
  - keywords 8-15 items (Chinese or ASCII comma separated)
  - summary 3-5 sentences (split on 。！？)
  - advice exactly 3 items
  - no TODO placeholders left
"""
import argparse
import re
import sys

FIELDS = ["视频ID", "标题", "作者", "话题标签", "时长 / 分辨率", "关键词", "内容梗概", "二创建议"]


def section(text, name):
    m = re.search(r"【%s】\s*(.*?)(?=\n【|\Z)" % name, text, re.S)
    return m.group(1).strip() if m else None


def field(text, name):
    m = re.search(r"^%s：\s*(.*)$" % re.escape(name), text, re.M)
    return m.group(1).strip() if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    args = ap.parse_args()

    text = open(args.report, encoding="utf-8").read()
    errs = []

    if "TODO" in text:
        errs.append("TODO placeholder still present")

    for f in ("视频ID", "标题", "作者", "话题标签", "时长 / 分辨率"):
        v = field(text, f)
        if not v:
            errs.append("missing/empty field: " + f)

    vid = field(text, "视频ID") or ""
    if not re.fullmatch(r"\d{15,20}", vid):
        errs.append("video ID must be 15-20 digits, got: " + vid)

    kw = section(text, "关键词")
    if kw is None:
        errs.append("missing 【关键词】")
    else:
        items = [x.strip() for x in re.split(r"[,，]", kw) if x.strip()]
        if not (8 <= len(items) <= 15):
            errs.append("keywords count %d outside 8-15" % len(items))

    sm = section(text, "内容梗概")
    if sm is None:
        errs.append("missing 【内容梗概】")
    else:
        n = len([s for s in re.split(r"[。！？]", sm) if s.strip()])
        if not (3 <= n <= 5):
            errs.append("summary sentences %d outside 3-5" % n)

    ad = section(text, "二创建议")
    if ad is None:
        errs.append("missing 【二创建议】")
    else:
        lines = [l for l in ad.splitlines() if re.match(r"^\s*(?:\d+[.、)]|[-*])\s*", l)]
        if len(lines) != 3:
            errs.append("advice items %d != 3" % len(lines))

    if errs:
        print("FAIL (%d):" % len(errs))
        for e in errs:
            print("  -", e)
        sys.exit(1)
    print("PASS: report format OK (keywords/summary/advice counts valid)")


if __name__ == "__main__":
    main()
