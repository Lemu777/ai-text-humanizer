#!/usr/bin/env python3
"""保真 + 风格 双维评估器（去AI味改写验收用）。
保真 5 维借 deai-kit 加病硬约束反转：命题/术语/逻辑/结构/深度；语义保真用可选 embedding。
风格 6 维：AI词密度、句长CV、句首熵、模板n-gram、标点多样、段落参差。
用法: python3 faithfulness.py --src a.md --out b.md [--json r.json] [--cos]
"""
import argparse, json, math, re, sys

AI_ZH = ['随着','至关重要','值得注意的是','综上所述','赋能','抓手','闭环','沉淀','底层逻辑','助力','全新升级',
 '一站式','全方位','深入探讨','显著提升','在很大程度上','不仅','而且','首先','其次','最后','总而言之','与此同时',
 '毋庸置疑','不可否认','日益','极大地','进一步','亟待','据悉','扎实推进','切实','稳步','蓬勃发展']
AI_EN = ['pivotal','crucial','delve','foster','underscore','landscape','moreover','furthermore','in conclusion',
 'it is worth noting','stakeholders','paradigm','leverage','seamless','robust','holistic','testament','navigate','realm','tapestry']
TPL = [r'随着.{2,20}的(快速|不断)?发展', r'不仅.{0,20}而且', r'首先.{0,40}其次', r'一方面.{0,30}另一方面',
 r'在当今.{2,15}的(时代|背景下)', r'具有重要的?(理论|实践)意义', r'总的来说|综合来看|由此可见']
MODAL = {'可能':['可能','也许','或许','大概','大致','恐怕'], '必然':['必然','一定','必须','肯定','势必'],
         '全量':['所有','全部','都','任何','一切'], '部分':['部分','有些','一些','某些','多数']}
NEG = ['不','没','未','无','别','莫','勿']

def cnt(t, lang='zh'):
    return len(re.sub(r'\s', '', t)) if lang == 'zh' else len(t.split())

def lang_of(t):
    return 'en' if sum(1 for c in t if '\u4e00' <= c <= '\u9fff') / max(len(t), 1) < 0.15 else 'zh'

def sents(t):
    return [s.strip() for s in re.split(r'(?<=[。！？!?；;])|\n', t) if s.strip()]

def paras(t):
    return [p.strip() for p in re.split(r'\n\s*\n', t) if p.strip()]

NUM = re.compile(r'\d+(?:[.,]\d+)*%?|[A-Za-z][A-Za-z0-9\-_.]{1,}')
QUOTED = re.compile(r'[「『“"]([^」』”"]{2,30})[」』”"]')
ABBR = re.compile(r'\b[A-Z]{2,6}\b')

def f1_prop(src, out):
    ks = set(NUM.findall(src))
    if not ks: return 1.0
    return sum(1 for k in ks if k in out) / len(ks)

def f2_term(src, out):
    ks = set(QUOTED.findall(src)) | set(ABBR.findall(src))
    if not ks: return 1.0
    return sum(1 for k in ks if k in out) / len(ks)

def f3_logic(src, out):
    hits = tot = 0
    for grp, ws in MODAL.items():
        cs, co = sum(src.count(w) for w in ws), sum(out.count(w) for w in ws)
        tot += 1
        if cs == 0 and co == 0: hits += 1
        elif cs and abs(cs - co) <= max(1, cs // 2): hits += 1
    ns, no = sum(src.count(w) for w in NEG), sum(out.count(w) for w in NEG)
    tot += 1
    if ns == 0 and no == 0: hits += 1
    elif ns and abs(ns - no) <= max(1, ns // 2): hits += 1
    return hits / tot

def f4_struct(src, out):
    ps, po = paras(src), paras(out)
    par_score = 1.0 if abs(len(ps) - len(po)) <= max(1, len(ps) * 0.3) else 0.6
    lang = lang_of(src)
    ratio = cnt(out, lang) / max(cnt(src, lang), 1)
    len_score = 1.0 if 0.72 <= ratio <= 1.45 else max(0.0, 1 - abs(ratio - 1) * 2)
    order = 1.0
    if ps and po:
        n = min(len(ps), len(po))
        sims = []
        for i in range(n):
            a, b = set(ps[i][:40]), set(po[i][:40])
            sims.append(len(a & b) / max(len(a | b), 1))
        order = sum(sims) / n
    return round(0.4 * par_score + 0.3 * len_score + 0.3 * min(order * 2.2, 1.0), 3)

def f5_depth(src, out, lang):
    sl = lambda t: sum(cnt(s, lang) for s in sents(t)) / max(len(sents(t)), 1)
    d1, d2 = sl(src), sl(out)
    depth = 1.0 if 0.75 <= d2 / max(d1, 1) <= 1.35 else 0.5
    ttr = lambda t: len(set(t)) / max(len(t), 1)
    ttr_gap = abs(ttr(src) - ttr(out))
    lex = 1.0 if ttr_gap <= 0.12 else (0.7 if ttr_gap <= 0.2 else 0.4)
    return round(0.5 * depth + 0.5 * lex, 3)

def s1_ai(t, lang):
    ws = AI_ZH if lang == 'zh' else AI_EN
    hits = sum(t.lower().count(w.lower()) for w in ws)
    return round(hits * 100 / (cnt(t, lang) / 100), 1)

def s2_cv(t, lang):
    ls = [cnt(s, lang) for s in sents(t)]
    if len(ls) < 2: return 0.0
    m = sum(ls) / len(ls)
    return round(math.sqrt(sum((x - m) ** 2 for x in ls) / len(ls)) / max(m, 1e-9), 3)

def s3_entropy(t, lang):
    ss = sents(t)
    if len(ss) < 3: return 0.0
    keys = [s[:2] if lang == 'zh' else s.split()[0].lower() for s in ss]
    freq = {}
    for k in keys: freq[k] = freq.get(k, 0) + 1
    n = len(keys)
    H = -sum(c / n * math.log(c / n + 1e-12) for c in freq.values())
    return round(H / math.log(n), 3)

def s4_tpl(t):
    n = sum(1 for p in TPL if re.search(p, t))
    return n

def s5_punct(t):
    marks = sum(t.count(c) for c in '—…？！?!')
    return round(marks * 100 / max(cnt(t), 1), 2)

def s6_paravar(t, lang):
    ls = [cnt(p, lang) for p in paras(t)]
    if len(ls) < 2: return 0.0
    m = sum(ls) / len(ls)
    return round(math.sqrt(sum((x - m) ** 2 for x in ls) / len(ls)) / max(m, 1e-9), 3)

def cos_sim(a, b):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        return None
    m = cos_sim.model if hasattr(cos_sim, 'model') else SentenceTransformer('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')
    cos_sim.model = m
    from sentence_transformers.util import cos_sim as cs
    import torch
    with torch.no_grad():
        e = m.encode([a[:2000], b[:2000]], convert_to_tensor=True, normalize_embeddings=True)
    return round(float(cs(e[0], e[1])), 4)

def evaluate(src, out, use_cos=False):
    lang = lang_of(src)
    fid = {'F1_命题': f1_prop(src, out), 'F2_术语': f2_term(src, out), 'F3_逻辑': f3_logic(src, out),
           'F4_结构': f4_struct(src, out), 'F5_深度': f5_depth(src, out, lang)}
    sty = {'S1_AI词密度': s1_ai(out, lang), 'S2_句长CV': s2_cv(out, lang), 'S3_句首熵': s3_entropy(out, lang),
           'S4_模板命中': s4_tpl(out), 'S5_标点多样': s5_punct(out), 'S6_段落参差': s6_paravar(out, lang)}
    r = {'lang': lang, 'chars_in': cnt(src, lang), 'chars_out': cnt(out, lang), 'fidelity': fid, 'style': sty}
    if use_cos:
        c = cos_sim(src, out)
        r['sem_cos'] = c if c is not None else 'unavailable(sentence-transformers 未装)'
    # 保真总分（5 维均值，命题与术语双权重）
    r['fid_score'] = round((fid['F1_命题'] * 1.5 + fid['F2_术语'] * 1.5 + fid['F3_逻辑'] + fid['F4_结构'] + fid['F5_深度']) / 6, 3)
    # 风格达标（人类特征带）
    sty_ok = (sty['S2_句长CV'] >= 0.45) + (sty['S3_句首熵'] >= 0.55) + (sty['S4_模板命中'] <= 1) + (sty['S5_标点多样'] >= 0.8)
    r['sty_score'] = round(sty_ok / 4, 3)
    return r

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--json'); ap.add_argument('--cos', action='store_true')
    a = ap.parse_args()
    src = open(a.src, encoding='utf-8').read(); out = open(a.out, encoding='utf-8').read()
    r = evaluate(src, out, a.cos)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    if a.json: json.dump(r, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

if __name__ == '__main__':
    main()
