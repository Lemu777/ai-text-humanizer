#!/usr/bin/env python3
"""开源 AI 文本检测器自查（段级 ai_prob）。纯 CPU，依赖 onnxruntime + tokenizers（无需 torch）。
模型 int8 ONNX 首次运行自动从 Release 下载缓存到 ~/.cache/deai-detector/。
用法:
  python3 detector.py --in 文章.md [--lang zh|en|auto]
输出 JSON: {lang, ai_prob_avg, segments:[{idx, chars, ai_prob, flag}], flagged}
flag 阈值: ai_prob>=0.5 判 AI；0.3-0.5 灰区。
"""
import argparse, hashlib, json, os, subprocess, sys

BASE = os.environ.get("DEAI_BASE_URL",
    "https://github.com/Lemu777/ai-text-humanizer/releases/download/v1.0/")
CACHE = os.path.expanduser(os.environ.get("DEAI_DETECTOR_CACHE", "~/.cache/deai-detector"))

META = {
    "zh": {"onnx": "deai-detector-zh-int8.onnx", "md5": "48e551a4b442a61cf2b1e5e1f640b588",
           "files": {"deai-detector-zh-vocab.txt": "3b5b76c4aef48ecf8cb3abaafe960f09"},
           "type": "bert", "max_len": 510},
    "en": {"onnx": "deai-detector-en-int8.onnx", "md5": "c21b1c511245c37a14f09305fce8dbdd",
           "files": {"deai-detector-en-vocab.json": "e1e93f640ee5b4432c88d00d5263afb3",
                     "deai-detector-en-merges.txt": "75a37753dd7a28a2c5df80c28bf06e4e"},
           "type": "roberta", "max_len": 510},
}


def _fetch(name):
    dest = os.path.join(CACHE, name)
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return dest
    os.makedirs(CACHE, exist_ok=True)
    subprocess.run(["curl", "-fL", "--retry", "3", "-o", dest + ".dl", BASE + name], check=True)
    os.replace(dest + ".dl", dest)
    return dest


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 22), b""):
            h.update(c)
    return h.hexdigest()


def ensure(lang):
    m = META[lang]
    onnx = _fetch(m["onnx"])
    got = md5(onnx)
    if m["md5"] != "TBD" and got != m["md5"]:
        os.remove(onnx)
        raise SystemExit(f"检测器 {lang} md5 不匹配: {got}")
    for f in m["files"]:
        _fetch(f)
    return onnx


def _encode(text, lang, max_len):
    if lang == "zh":
        from tokenizers import BertWordPieceTokenizer
        tok = BertWordPieceTokenizer(os.path.join(CACHE, "deai-detector-zh-vocab.txt"), lowercase=True)
        ids = tok.encode(text).ids[:max_len]
        return ids  # 已含 [CLS]/[SEP]
    from tokenizers import ByteLevelBPETokenizer
    tok = ByteLevelBPETokenizer(os.path.join(CACHE, "deai-detector-en-vocab.json"),
                                os.path.join(CACHE, "deai-detector-en-merges.txt"))
    ids = tok.encode(text, add_special_tokens=False).ids[: max_len - 2]
    return [0] + ids + [2]  # <s> ... </s>


def _softmax_or_sigmoid(logits):
    if len(logits) == 1:
        v = logits[0]
        return 1 / (1 + 2.718281828459045 ** (-v))
    e = [2.718281828459045 ** (x - max(logits)) for x in logits]
    s = sum(e)
    return e[1] / s  # P(ai)


def score(text, lang, sess):
    ids = _encode(text, lang, META[lang]["max_len"])
    if len(ids) < 2:
        return 0.0
    import numpy as np
    ids_arr = np.array([ids], dtype=np.int64)
    mask = np.ones_like(ids_arr)
    feeds = {"input_ids": ids_arr, "attention_mask": mask}
    names = {i.name for i in sess.get_inputs()}
    if "token_type_ids" in names:
        feeds["token_type_ids"] = np.zeros_like(ids_arr)
    out = sess.run(None, feeds)[0][0]
    return round(float(_softmax_or_sigmoid([float(x) for x in out])), 4)


def split_paras(text):
    paras, cur = [], []
    for line in text.splitlines():
        if line.strip():
            cur.append(line)
        elif cur:
            paras.append("\n".join(cur))
            cur = []
    if cur:
        paras.append("\n".join(cur))
    out = []
    for p in paras:
        while len(p) > 2000:  # 超长段硬切
            out.append(p[:2000])
            p = p[2000:]
        out.append(p)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp")
    ap.add_argument("--text")
    ap.add_argument("--lang", default="auto")
    ap.add_argument("--min-chars", type=int, default=20, help="短于该长度段跳过")
    a = ap.parse_args()
    src = a.text if a.text else open(a.inp, encoding="utf-8").read()
    lang = a.lang
    if lang == "auto":
        zh = sum(1 for c in src if "\u4e00" <= c <= "\u9fff")
        lang = "zh" if zh / max(len(src), 1) >= 0.15 else "en"
    onnx = ensure(lang)
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = max(2, (os.cpu_count() or 2) - 1)
    sess = ort.InferenceSession(onnx, so, providers=["CPUExecutionProvider"])
    segs = []
    for i, p in enumerate(split_paras(src)):
        if len(p.strip()) < a.min_chars:
            segs.append({"idx": i, "chars": len(p), "ai_prob": None, "flag": "skip"})
            continue
        pr = score(p, lang, sess)
        segs.append({"idx": i, "chars": len(p), "ai_prob": pr,
                     "flag": "ai" if pr >= 0.5 else ("gray" if pr >= 0.3 else "human")})
    vals = [s["ai_prob"] for s in segs if s["ai_prob"] is not None]
    flagged = [s["idx"] for s in segs if s["flag"] in ("ai", "gray")]
    print(json.dumps({"lang": lang, "ai_prob_avg": round(sum(vals) / len(vals), 4) if vals else None,
                      "segments": segs, "flagged": flagged},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
