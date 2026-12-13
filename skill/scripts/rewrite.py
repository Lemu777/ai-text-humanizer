#!/usr/bin/env python3
"""0.8B 去AI味改写引擎：分段 → 采样 → 硬门校验 → 长度补偿 → 回退。
用法:
  python3 rewrite.py --in article.md --out out.md [--report r.json] [--temp 0.82] [--workers 1]
  python3 rewrite.py --text "要改写的文字" --out out.md
"""
import argparse, json, os, re, sys, time
from concurrent.futures import ProcessPoolExecutor

MODEL = os.environ.get('DEAI_MODEL', '')  # 空则走自动选档（env_detect + download_model）

# ---- 统一计数规范（全项目一致）----
def cnt(text, lang='zh'):
    if lang == 'zh':
        return len(re.sub(r'\s', '', text))
    return len(text.split())

AI_WORDS_ZH = ['随着', '至关重要', '值得注意的是', '综上所述', '赋能', '抓手', '闭环', '沉淀', '底层逻辑',
    '助力', '全新升级', '一站式', '全方位', '深入探讨', '显著提升', '在很大程度上', '不仅', '而且',
    '首先', '其次', '最后', '总而言之', '与此同时', '毋庸置疑', '不可否认', '日益', '极大地', '进一步']
AI_WORDS_EN = ['pivotal', 'crucial', 'delve', 'foster', 'underscore', 'landscape', 'moreover',
    'furthermore', 'in conclusion', 'it is worth noting', 'stakeholders', 'paradigm', 'leverage',
    'seamless', 'robust', 'holistic', 'testament', 'navigate', 'realm', 'tapestry']

def ai_density(text, lang):
    words = AI_WORDS_ZH if lang == 'zh' else AI_WORDS_EN
    t = text.lower()
    hits = sum(t.count(w.lower()) for w in words)
    n = max(cnt(text, lang), 1)
    return hits * 100.0 / (n / (100 if lang == 'zh' else 1))

SENT_SPLIT = re.compile(r'(?<=[。！？!?；;])')
def sentences(t):
    return [s for s in SENT_SPLIT.split(t) if s.strip()]

def split_paras(text, max_chars=520):
    """按空行分段；超长段按句切到 <=max_chars。返回段落列表（保留顺序）。"""
    raw = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]
    out = []
    for p in raw:
        if re.match(r'^#{1,6}\s', p) or p.startswith('```') or p.startswith('>'):
            out.append(('keep', p)); continue
        if cnt(p) <= max_chars:
            out.append(('body', p)); continue
        buf = ''
        for s in sentences(p):
            if cnt(buf + s) > max_chars and buf:
                out.append(('body', buf)); buf = s
            else:
                buf += s
        if buf.strip(): out.append(('body', buf))
    return out

# ---- 保真硬门：数字/英文专名/年份必须保留 ----
NUM_RE = re.compile(r'\d+(?:[.,]\d+)*%?|[A-Za-z][A-Za-z0-9\-_.]{1,}')
def fidelity(src, out):
    keys = set(NUM_RE.findall(src))
    if not keys: return 1.0
    kept = sum(1 for k in keys if k in out)
    return kept / len(keys)

WIKI_ART = [(' @-@ ', '-'), (' @,@ ', ', '), (' @.@ ', '. ')]
def postfix(t):
    for a, b in WIKI_ART:
        t = t.replace(a, b)
    t = re.sub(r'[ \t]{2,}', ' ', t)
    t = re.sub(r'\s+([,.;:!?])', r'\1', t)
    t = re.sub(r'\(\s*', '(', t); t = re.sub(r'\s*\)', ')', t)
    return t.strip()

def gen(llm, text, temp, max_tokens):
    o = llm.create_chat_completion(messages=[{'role': 'user', 'content': text}],
                                   max_tokens=max_tokens, temperature=temp, top_p=0.92,
                                   repeat_penalty=1.08)
    return postfix(o['choices'][0]['message']['content'].strip())

def _sample(llm, src, text, lang, src_n, base_dens, n_try, temp0):
    cands = []
    for i in range(n_try):
        temp = temp0 + 0.06 * i
        try:
            out = gen(llm, text, temp, int(src_n * 2.4) + 64)
        except Exception:
            continue
        n = cnt(out, lang)
        if n == 0: continue
        ratio = n / max(src_n, 1)
        fid = fidelity(src, out)          # 始终对最初的原文保真
        dens = ai_density(out, lang)
        ok = 0.72 <= ratio <= 1.45 and fid >= 0.85
        score = 0.30 * min(ratio / 0.95, 1.0) + 0.30 * fid + 0.40 * (1 - min(dens / max(base_dens, 0.1), 1))
        cands.append({'text': out, 'ratio': ratio, 'fid': fid, 'dens': dens, 'ok': ok, 'score': score})
    return [c for c in cands if c['ok']] or cands

def rewrite_para(llm, para, lang, rounds=2):
    """两轮：R1 采样3次取优；R2 以 R1 最优稿再采2次（仅当 AI 词仍残留）。长度/保真门全程盯原文。"""
    src_n = cnt(para, lang)
    base_dens = ai_density(para, lang)
    pool = _sample(llm, para, para, lang, src_n, base_dens, 3, 0.78)
    if not pool:
        return para, {'action': 'fallback', 'reason': 'gen_failed', 'ratio': 1.0, 'fid': 1.0,
                      'dens_before': round(base_dens, 2), 'dens_after': round(base_dens, 2), 'rounds': 0}
    best = max(pool, key=lambda c: c['score'])
    used_rounds = 1
    if rounds >= 2 and best['ok'] and best['dens'] > 0:
        pool2 = _sample(llm, para, best['text'], lang, src_n, base_dens, 2, 0.88)
        if pool2:
            b2 = max(pool2, key=lambda c: c['score'])
            if b2['ok'] and b2['score'] > best['score'] + 0.02:
                best = b2; used_rounds = 2
    if best['ok']:
        return best['text'], {'action': 'rewritten', 'ratio': round(best['ratio'], 3), 'fid': round(best['fid'], 3),
                              'dens_before': round(base_dens, 2), 'dens_after': round(best['dens'], 2), 'rounds': used_rounds}
    return para, {'action': 'fallback', 'reason': 'gate_fail', 'ratio': round(best['ratio'], 3),
                  'fid': round(best['fid'], 3), 'dens_before': round(base_dens, 2),
                  'dens_after': round(best['dens'], 2), 'rounds': used_rounds}

def _worker(args):
    idx, para, lang = args
    from llama_cpp import Llama
    llm = _worker.llm
    txt, info = rewrite_para(llm, para, lang)
    return idx, txt, info

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp'); ap.add_argument('--text'); ap.add_argument('--out')
    ap.add_argument('--report'); ap.add_argument('--temp', type=float, default=0.82)
    ap.add_argument('--lang', default='auto'); ap.add_argument('--ctx', type=int, default=2048)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--tier', choices=['main', 'e2b', 'e4b'], help='强制模型档位（默认按设备自动）')
    a = ap.parse_args()
    src = a.text if a.text else open(a.inp, encoding='utf-8').read()
    lang = a.lang if a.lang != 'auto' else ('en' if sum(1 for c in src if '\u4e00' <= c <= '\u9fff') / max(len(src), 1) < 0.15 else 'zh')
    segs = split_paras(src)
    todo = [(i, p, lang) for i, (k, p) in enumerate(segs) if k == 'body']
    if a.dry_run:
        n_chars = sum(cnt(p, lang) for _, p, _ in todo)
        print(json.dumps({'dry_run': True, 'lang': lang, 'chars': n_chars, 'paras': len(todo),
                          'est_secs': round(n_chars / 10.5 + len(todo) * 3, 0)}, ensure_ascii=False))
        return
    if not a.out:
        ap.error('非 dry-run 时必须给 --out')
    t0 = time.time()
    model_path = MODEL
    n_gpu = int(os.environ.get('DEAI_NGPU', 0))
    if not model_path:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import env_detect, download_model
        dev = env_detect.pick()
        model_path = download_model.ensure(a.tier or dev['tier'])
        n_gpu = dev['n_gpu_layers']
        if n_gpu != 0:
            print(f"backend={dev['backend']} tier={dev['tier']} n_gpu_layers={n_gpu}", file=sys.stderr)
    from llama_cpp import Llama
    _worker.llm = Llama(model_path=model_path, n_ctx=a.ctx, n_gpu_layers=n_gpu,
                        n_threads=int(os.environ.get('DEAI_THREADS', max(2, (os.cpu_count() or 2) - 1))),
                        n_batch=256, verbose=False)
    results = {}
    for args in todo:  # 串行（沙箱 3G 内存，多进程会 OOM）
        i, txt, info = _worker(args)
        results[i] = (txt, info)
        print(f'[{i}] {info["action"]} ratio={info["ratio"]} fid={info["fid"]} ai={info["dens_before"]}->{info["dens_after"]}', file=sys.stderr, flush=True)
    out_parts = []
    for i, (k, p) in enumerate(segs):
        out_parts.append(p if k == 'keep' else results[i][0])
    out = '\n\n'.join(out_parts)
    open(a.out, 'w', encoding='utf-8').write(out + '\n')
    body = [results[i][1] for i, (k, _) in enumerate(segs) if k == 'body']
    n_rw = sum(1 for b in body if b['action'] == 'rewritten')
    rep = {'lang': lang, 'chars_in': cnt(src, lang), 'chars_out': cnt(out, lang),
           'paras': len(body), 'rewritten': n_rw,
           'ai_in': round(sum(b['dens_before'] for b in body) / max(len(body), 1), 2),
           'ai_out': round(sum(b['dens_after'] for b in body) / max(len(body), 1), 2),
           'secs': round(time.time() - t0, 1), 'detail': body}
    if a.report: json.dump(rep, open(a.report, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in rep.items() if k != 'detail'}, ensure_ascii=False))

if __name__ == '__main__':
    main()
