"""Offline PNG/JPEG comparison for Camp Gear Lab."""
import argparse
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, __version__ as pillow_version

VERSION = "cgl-rgb-ssim8-v1"
MIN_GAP = 0.10
FLOOR = 0.95


def sha(data):
    return hashlib.sha256(data).hexdigest()


def decode(path, expected):
    data = Path(path).read_bytes()
    with Image.open(io.BytesIO(data)) as im:
        if im.format != expected or getattr(im, "n_frames", 1) != 1:
            raise ValueError("unexpected_format_or_animation")
        if im.getexif().get(274, 1) != 1 or im.width * im.height > 20000000:
            raise ValueError("unsupported_orientation_or_size")
        im.load()
        if im.convert("RGBA").getchannel("A").getextrema()[0] != 255:
            raise ValueError("transparent_image")
        return im.convert("RGB"), dict(format=im.format, size=im.size, sha256=sha(data))


def blocks(im, y):
    # Replicate edge pixels to include partial 8x8 blocks.
    a = np.asarray(im.crop((0, y, im.width, min(y + 256, im.height))), dtype=float)
    a = np.pad(a, ((0, -len(a) % 8), (0, -im.width % 8), (0, 0)), mode="edge")
    return a.reshape(len(a) // 8, 8, -1, 8, 3)


def similarity(a, b):
    total = count = 0
    c1, c2 = 2.55**2, 7.65**2
    for y in range(0, a.height, 256):
        x, z = blocks(a, y), blocks(b, y)
        mx, mz = x.mean((1, 3), keepdims=True), z.mean((1, 3), keepdims=True)
        luminance = (2 * mx * mz + c1) / (mx**2 + mz**2 + c1)
        x -= mx
        z -= mz
        structure = (2 * (x*z).mean((1, 3)) + c2) / ((x*x + z*z).mean((1, 3)) + c2)
        scores = luminance[:, 0, :, 0, :] * structure
        total += float(scores.sum())
        count += scores.size
    return round(total / count, 9)


def measure(png, jpeg):
    a, approved = decode(png, "PNG")
    b, delivered = decode(jpeg, "JPEG")
    same = a.size == b.size
    return dict(version=VERSION, approved=approved, x=delivered, dimensions_match=same,
                score=similarity(a, b) if same else None)


def calibrate(path):
    path = Path(path)
    manifest = json.loads(path.read_bytes())
    rows = {}
    for label in ("positive", "negative"):
        rows[label] = [measure(path.parent / a, path.parent / b) for a, b in manifest[label]]
    pos, neg = rows.values()
    result = dict(version=VERSION, pillow=pillow_version, numpy=np.__version__,
                  status="REJECT", threshold=None, **rows)
    pairs = [(r["approved"]["sha256"], r["x"]["sha256"]) for r in pos + neg]
    if (len(pos) != 3 or len(neg) < 3 or len(set(pairs)) != len(pairs)
            or any(len({p[i] for p in pairs[:3]}) != 3 for i in (0, 1))
            or any(r["score"] is None for r in pos + neg)):
        return dict(result, reason="invalid_samples")
    low = min(r["score"] for r in pos)
    high = max(r["score"] for r in neg)
    gap = round(low - high, 9)
    result.update(positive_min=low, negative_max=high, gap=gap)
    if gap < MIN_GAP or low < FLOOR:
        return dict(result, reason="insufficient_separation_or_quality")
    return dict(result, status="CANDIDATE", threshold=max(FLOOR, round((low + high)/2, 9)))


def verify(row, buffer_sha, policy, pin):
    if len(buffer_sha) != 64 or set(buffer_sha) - set("0123456789abcdef"):
        return dict(row, status="HOLD", reason="invalid_pre_sha", pre_match=False)
    out = dict(row, status="HOLD", buffer_pre_sha256=buffer_sha,
               pre_match=buffer_sha == row["approved"]["sha256"])
    if not out["pre_match"]:
        return dict(out, reason="pre_sha_mismatch")
    if not row["dimensions_match"]:
        return dict(out, reason="size_mismatch")
    raw = Path(policy).read_bytes()
    out["policy_sha256"] = sha(raw)
    if sha(raw) != pin:
        return dict(out, reason="policy_hash_mismatch")
    p = json.loads(raw)
    if (p["status"] != "CANDIDATE" or p["version"] != VERSION
            or p["pillow"] != pillow_version or p["numpy"] != np.__version__
            or not FLOOR <= p["threshold"] <= 1):
        return dict(out, reason="invalid_policy")
    out["threshold"] = p["threshold"]
    if row["score"] < p["threshold"]:
        return dict(out, reason="low_score")
    return dict(out, status="IMAGE_PASS", reason="matched")


def main():
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="mode", required=True)
    subs.add_parser("calibrate").add_argument("manifest")
    for name in ("measure", "verify"):
        sub = subs.add_parser(name)
        sub.add_argument("png")
        sub.add_argument("jpeg")
        if name == "verify":
            for key in ("buffer_sha", "policy", "pin"):
                sub.add_argument(key)
    args = parser.parse_args()
    try:
        if args.mode == "calibrate":
            result = calibrate(args.manifest)
        else:
            row = measure(args.png, args.jpeg)
            result = (dict(row, status="MEASURED") if args.mode == "measure"
                      else verify(row, args.buffer_sha, args.policy, args.pin))
    except Exception as exc:
        result = dict(version=VERSION, status="ERROR", reason=type(exc).__name__)
    print(json.dumps(result, allow_nan=False, sort_keys=True))
    return {"ERROR": 2, "REJECT": 1, "HOLD": 1}.get(result["status"], 0)


if __name__ == "__main__":
    raise SystemExit(main())
