"""检测音频节拍（onset / 强拍），输出供草稿生成器使用的 beats.json。

用法：
    python detect_beats.py --audio "music.flac" --out "beats.json"

依赖 numpy + ffmpeg。只检测，不改动音频。
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

FFMPEG_DIR = os.getenv("FFMPEG_DIR") or os.path.join(
    os.path.expanduser("~"), ".workbuddy", "binaries", "ffmpeg"
)
if os.path.isdir(FFMPEG_DIR) and FFMPEG_DIR not in os.environ.get("PATH", ""):
    os.environ["PATH"] = FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")


def decode_pcm(audio_path, pcm_path, sr):
    cmd = [
        "ffmpeg", "-y", "-v", "error", "-i", audio_path,
        "-ac", "1", "-ar", str(sr), "-f", "f32le", pcm_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg 解码失败: {result.stderr.strip()}")


def peak_pick(y, times, pre=0.12, post=0.12, delta=0.05, min_gap=0.18):
    picked = []
    thr = np.percentile(y, 70)
    for i in range(1, len(y) - 1):
        if y[i] < thr or y[i] <= y[i - 1] or y[i] < y[i + 1]:
            continue
        lo = np.searchsorted(times, times[i] - pre)
        hi = np.searchsorted(times, times[i] + post)
        if y[i] < np.max(y[lo:hi]) - delta * (y.max() - y.min()):
            continue
        t = float(times[i])
        if picked and t - picked[-1] < min_gap:
            if y[i] > y[np.searchsorted(times, picked[-1])]:
                picked[-1] = t
            continue
        picked.append(t)
    return picked


def detect(audio_path, sr=22050, hop=512, nfft=1024, strong_gap=0.35):
    with tempfile.TemporaryDirectory() as td:
        pcm = os.path.join(td, "audio.pcm")
        decode_pcm(audio_path, pcm, sr)
        x = np.fromfile(pcm, dtype="<f4")
    if len(x) < nfft:
        raise ValueError("音频太短")

    n_frames = 1 + (len(x) - nfft) // hop
    idx = np.arange(nfft)[None, :] + (np.arange(n_frames) * hop)[:, None]
    win = np.hanning(nfft).astype(np.float32)
    frames = x[idx] * win[None, :]

    spec = np.abs(np.fft.rfft(frames, axis=1))
    flux = np.sum(np.maximum(np.diff(spec, axis=0), 0), axis=1)
    k = 5
    flux_s = np.convolve(flux, np.ones(k) / k, mode="same")
    times = (np.arange(len(flux_s)) * hop + nfft / 2) / sr

    onsets = peak_pick(flux_s, times)
    diffs = np.diff(onsets)
    diffs = diffs[(diffs > 0.2) & (diffs < 1.5)]
    bpm = 0.0
    if len(diffs):
        hist, edges = np.histogram(diffs, bins=np.arange(0.2, 1.5, 0.01))
        peak_idx = int(np.argmax(hist))
        beat_dur = (edges[peak_idx] + edges[peak_idx + 1]) / 2
        bpm = round(60.0 / beat_dur, 2)

    strong = []
    for t in onsets:
        if not strong or t - strong[-1] >= strong_gap:
            strong.append(t)

    return {
        "audio": os.path.abspath(audio_path),
        "duration": round(len(x) / sr, 4),
        "sample_rate": sr,
        "bpm_estimate": bpm,
        "onsets": [round(t, 4) for t in onsets],
        "strong": [round(t, 4) for t in strong],
    }


def main():
    ap = argparse.ArgumentParser(description="音频节拍检测")
    ap.add_argument("--audio", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--sr", type=int, default=22050)
    ap.add_argument("--hop", type=int, default=512)
    ap.add_argument("--nfft", type=int, default=1024)
    ap.add_argument("--strong-gap", type=float, default=0.35)
    args = ap.parse_args()

    if not os.path.isfile(args.audio):
        ap.error(f"音频不存在: {args.audio}")

    data = detect(args.audio, args.sr, args.hop, args.nfft, args.strong_gap)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"音频 {data['duration']}s | BPM≈{data['bpm_estimate']}")
    print(f"onset {len(data['onsets'])} 个 | 强拍 {len(data['strong'])} 个")
    print(f"已保存: {os.path.abspath(args.out)}")
    print("前 20 个强拍:", [round(t, 2) for t in data["strong"][:20]])


if __name__ == "__main__":
    main()
