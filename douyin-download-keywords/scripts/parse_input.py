"""Parse a Douyin video ID from a URL / short link / bare ID.

Usage: python parse_input.py <input> [--expand]
Prints the 15-20 digit video ID to stdout, errors to stderr.
"""
import argparse
import re
import sys
import urllib.request

PAT = re.compile(r"(?<!\d)(\d{15,20})(?!\d)")


def expand_short(url):
    try:
        req = urllib.request.Request(url, method="HEAD",
                                     headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.geturl()
    except Exception as e:
        print("[warn] short link expand failed: %s" % e, file=sys.stderr)
        return url


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("value")
    ap.add_argument("--expand", action="store_true", help="follow v.douyin.com short links")
    args = ap.parse_args()
    s = args.value.strip()

    if "v.douyin.com" in s and args.expand:
        s = expand_short(s)

    ids = PAT.findall(s)
    # modal_id / video id usually the longest numeric run
    if not ids:
        print("ERROR: cannot find video ID (15-20 digits) in input", file=sys.stderr)
        sys.exit(1)
    vid = max(ids, key=len)
    print(vid)


if __name__ == "__main__":
    main()
