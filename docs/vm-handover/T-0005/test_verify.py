"""Deterministic codec fixtures. All data stays in the test directory."""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from verify import sha


def run(*args, code=0):
    proc = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("verify.py")), *args],
                          capture_output=True, text=True)
    data = json.loads(proc.stdout)
    assert proc.returncode == code, data
    return data


def test_cli():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        y, x = np.indices((271, 481))
        patterns = [(x//32 + y//32) % 2, ((x-240)**2 + (y-135)**2 < 104**2),
                    (x + 2*y) % 120 < 45]
        for i, pattern in enumerate(patterns):
            rgb = np.where(pattern[..., None], [230, 211, 176], [27, 52, 72])
            png = root / f"{i}.png"
            Image.fromarray(rgb.astype("uint8")).save(png)
            with Image.open(png) as im:
                im.save(root / f"{i}.jpg", quality=85, subsampling=0)
                im.save(root / f"sub{i}.jpg", quality=85, subsampling=2)
                im.save(root / f"alt{i}.jpg", quality=90, subsampling=0)
        pos = [[f"{i}.png", f"{i}.jpg"] for i in range(3)]
        neg = [[f"{i}.png", f"{j}.jpg"] for i in range(3) for j in range(3) if i != j]
        manifest = root / "pairs.json"
        def fit(positive, negative, code):
            manifest.write_text(json.dumps(dict(positive=positive, negative=negative)))
            return run("calibrate", manifest, code=code)
        sub = fit([[f"{i}.png", f"sub{i}.jpg"] for i in range(3)], [[a, "sub"+b] for a,b in neg], 1)
        print("420", [r["score"] for r in sub["positive"]], sub["negative_max"], sub["gap"], sub["status"])
        good = fit(pos, neg, 0)
        assert good["status"] == "CANDIDATE"
        print("positive", [r["score"] for r in good["positive"]])
        print("negative", [r["score"] for r in good["negative"]])
        print("gap", good["gap"], "test threshold", good["threshold"])
        bad = fit(pos, neg + [["0.png", "alt0.jpg"]], 1)
        assert bad["threshold"] is None and bad["gap"] < 0.10
        print("overlap", bad["gap"], bad["status"])
        assert fit(pos[:2], neg, 1)["status"] == "REJECT"
        assert fit(pos, neg[:1]*3, 1)["status"] == "REJECT"
        policy = root / "policy.json"
        policy.write_text(json.dumps(good))
        pin = sha(policy.read_bytes())
        a, b = root / "0.png", root / "0.jpg"
        digest = sha(a.read_bytes())
        assert run("measure", a, b)["status"] == "MEASURED"
        assert run("verify", a, b, digest, policy, pin)["status"] == "IMAGE_PASS"
        def hold(image=b, pre=digest, expected=pin):
            return run("verify", a, image, pre, policy, expected, code=1)["reason"]
        assert hold(root / "1.jpg") == "low_score"
        assert hold(pre="0"*64) == "pre_sha_mismatch"
        assert hold(pre="") == "invalid_pre_sha"
        assert hold(expected="") == "policy_hash_mismatch"
        small = root / "small.jpg"
        Image.new("RGB", (480, 271)).save(small)
        assert hold(small) == "size_mismatch"
        assert run("measure", a, a, code=2)["status"] == "ERROR"
        policy.write_text(json.dumps(bad))
        assert hold(expected=sha(policy.read_bytes())) == "invalid_policy"
        print("CLI tests passed")


if __name__ == "__main__":
    test_cli()
