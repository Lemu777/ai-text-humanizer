#!/usr/bin/env python3
"""按档位自动下载模型到 ~/.cache/deai-models/，分卷自动合并，md5 校验。
用法: python3 download_model.py [--tier main|e2b|e4b] [--list]
不指定 tier 时调 env_detect 自动选择。"""
import argparse, hashlib, json, os, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BASE = os.environ.get("DEAI_BASE_URL",
    "https://github.com/Lemu777/ai-text-humanizer/releases/download/v1.0/")
CACHE = os.path.expanduser(os.environ.get("DEAI_CACHE", "~/.cache/deai-models"))

MANIFEST = {
    "main": {"file": "deaimodel_main_v1_q4_k_m.gguf", "size": 534701696,
             "md5": "68fe846d8095bbf3c08ce402ca256293"},
    "e2b": {"file": "deaimodel_e2b_v1_q4_k_m.gguf", "size": 3416114240,
             "md5": "07804f9bf4632d207e47ac6b1b5a8c63",
             "parts": [f"deaimodel_e2b_v1_q4_k_m.gguf.part-{c}" for c in "abcd"]},
    "e4b": {"file": "deaimodel_e4b_v1_q4_k_m.gguf", "size": 5302268608,
             "md5": "e63a38daf1e51a69ce827031f1bd24a3",
             "parts": [f"deaimodel_e4b_v1_q4_k_m.gguf.part-{c}" for c in "abcdef"]},
}


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url, dest):
    subprocess.run(["curl", "-fL", "--retry", "3", "-o", dest, url], check=True)


def ensure(tier):
    m = MANIFEST[tier]
    final = os.path.join(CACHE, m["file"])
    if os.path.exists(final):
        got = md5(final)
        if got == m["md5"]:
            print(json.dumps({"ok": True, "path": final, "cached": True}))
            return final
        print(f"md5 mismatch ({got}), re-downloading", file=sys.stderr)
        os.remove(final)
    os.makedirs(CACHE, exist_ok=True)
    parts = m.get("parts") or [m["file"]]
    for p in parts:
        dest = os.path.join(CACHE, os.path.basename(p) + ".dl")
        if not (os.path.exists(dest) and os.path.getsize(dest) > 0):
            fetch(BASE + p, dest)
        os.replace(dest, os.path.join(CACHE, os.path.basename(p)))
    with open(final, "wb") as out:
        for p in parts:
            with open(os.path.join(CACHE, os.path.basename(p)), "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 22), b""):
                    out.write(chunk)
    got = md5(final)
    if got != m["md5"]:
        os.remove(final)
        raise SystemExit(f"md5 mismatch after merge: {got}")
    for p in parts:  # 合并成功清分卷
        try:
            os.remove(os.path.join(CACHE, os.path.basename(p)))
        except OSError:
            pass
    print(json.dumps({"ok": True, "path": final, "cached": False}))
    return final


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", choices=list(MANIFEST))
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list:
        print(json.dumps(MANIFEST, indent=2))
        return
    tier = a.tier
    if not tier:
        import env_detect
        tier = env_detect.pick()["tier"]
    ensure(tier)


if __name__ == "__main__":
    main()
