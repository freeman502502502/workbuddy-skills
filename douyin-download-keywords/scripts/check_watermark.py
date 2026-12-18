"""Validate detected watermark boxes and produce delogo params + review checklist.

Usage:
  python check_watermark.py --box X,Y,W,H --width 1920 --height 1080 [--duration 90.5]
  python check_watermark.py --boxes 'X,Y,W,H;X2,Y2,W2,H2' ...   # drifting watermark
  python check_watermark.py --none                              # no watermark: stream copy

Prints a ready-to-use ffmpeg filter string and a mandatory manual-review checklist.
"""
import argparse
import sys


def parse_boxes(s):
    out = []
    for part in s.split(";"):
        part = part.strip()
        if not part:
            continue
        v = [int(float(x)) for x in part.replace(" ", "").split(",")]
        if len(v) != 4:
            raise ValueError("box must be X,Y,W,H: " + part)
        out.append(v)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--box", help="single box X,Y,W,H")
    ap.add_argument("--boxes", help="multiple boxes separated by ';'")
    ap.add_argument("--none", action="store_true", help="no watermark detected")
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--duration", type=float, default=0.0)
    args = ap.parse_args()

    if args.none:
        print("DECISION: no watermark -> stream copy (lossless)")
        print('CMD: ffmpeg -i source_raw.mp4 -c copy source_nowm.mp4')
        print("NOTE: still do one visual pass to confirm no corner badge exists.")
        return

    raw = args.boxes or args.box
    if not raw:
        print("ERROR: provide --box / --boxes / --none", file=sys.stderr)
        sys.exit(1)

    boxes = parse_boxes(raw)
    filters = []
    for i, (x, y, w, h) in enumerate(boxes):
        # sanity: inside frame
        if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > args.width or y + h > args.height:
            print("ERROR: box %d out of frame bounds" % (i + 1), file=sys.stderr)
            sys.exit(1)
        if args.duration > 0:
            filters.append("delogo=x=%d:y=%d:w=%d:h=%d:show=0:enable='between(t,0,%.2f)'" %
                           (x, y, w, h, args.duration))
        else:
            filters.append("delogo=x=%d:y=%d:w=%d:h=%d:show=0" % (x, y, w, h))

    print("DECISION: %d box(es)" % len(boxes))
    if len(boxes) > 1:
        print("DRIFTING WATERMARK: all boxes enabled for the whole video; "
              "do NOT map boxes to time ranges (position/time is not 1:1).")
        ys = sorted((b[1], b[1] + b[3]) for b in boxes)
        for a, b in zip(ys, ys[1:]):
            if a[1] > b[0]:
                print("WARN: y ranges overlap (%d-%d vs %d-%d)" % (a[0], a[1], b[0], b[1]))
    print("FILTER: " + ",".join(filters))
    print("\nMANDATORY MANUAL REVIEW (do not skip):")
    print("  1. 3x zoom the detected corners; confirm bright pixels are a badge, not noise/annotation.")
    print("  2. Each box is expanded 5-8px beyond the measured bbox.")
    print("  3. After removal: automated detection drops to single digits.")
    print("  4. 4x zoom contact sheet: no residual, no obvious smear.")
    print("  5. Original/result side-by-side: no content annotation was removed.")


if __name__ == "__main__":
    main()
