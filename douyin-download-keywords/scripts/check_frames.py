"""Validate that extracted keyframe count is in the required 8-12 range.

Usage:
  python check_frames.py --dir <output>/frames/keyframes
  python check_frames.py --count N
"""
import argparse
import glob
import os
import sys

MIN_N, MAX_N = 8, 12


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir")
    ap.add_argument("--count", type=int)
    args = ap.parse_args()

    if args.dir:
        files = glob.glob(os.path.join(args.dir, "*.jpg")) + glob.glob(os.path.join(args.dir, "*.png"))
        n = len(files)
        print("frames: %d in %s" % (n, args.dir))
    elif args.count is not None:
        n = args.count
        print("frames: %d (declared)" % n)
    else:
        print("ERROR: provide --dir or --count", file=sys.stderr)
        sys.exit(1)

    if MIN_N <= n <= MAX_N:
        print("OK: %d is within %d-%d" % (n, MIN_N, MAX_N))
    else:
        print("FAIL: %d is outside %d-%d. Re-extract with --count 10." % (n, MIN_N, MAX_N),
              file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
