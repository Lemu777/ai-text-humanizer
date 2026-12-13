#!/usr/bin/env python3
"""规则层增强（确定性、可回滚）：填充词清理 → 句长打散 → 段落参差。
只做语义无损操作；每步可单独关闭。
用法: python3 rules.py --in a.md --out b.md [--no-split] [--no-para]
"""
import argparse, re

# 纯填充式提示词：整句/句首删除不影响命题（白名单，宁缺毋滥）
FILLER_PREFIX = ['综上所述，', '综上所述,', '总而言之，', '总的来说，', '由此可见，', '毋庸置疑，',
                 '不可否认，', '值得注意的是，', '需要指出的是，', '值得一提的是，', '显而易见，']
FILLER_STANDALONE = ['综上所述。', '总而言之。', '由此可见。']
# 高置信等价替换（语义不变、仅降 AI 腔）
REPLACE = [
    ('在很大程度上', '基本'), ('显著提升', '明显提高'), ('极大地', '大大'),
    ('深入探讨', '细究'), ('至关重要', '很关键'), ('亟待', '急需'),
    ('赋能', '帮到'), ('助力', '帮助'), ('全方位', '各个层面'),
    ('一站式', '一条龙'), ('底层逻辑', '根本原因'), ('抓手', '入手点'),
    ('闭环', '完整流程'), ('全新的可能性', '新可能'), ('蓬勃发展', '发展得很快'),
    ('扎实推进', '推进'), ('切实', '实际'), ('稳步', '稳定地'),
]
# "首先/其次/最后" 序列去标记
SEQ_WORDS = [('首先，', ''), ('其次，', ''), ('再次，', ''), ('最后，', ''),
             ('首先,', ''), ('其次,', ''), ('再次,', ''), ('最后,', '')]

def clean_filler(t):
    for s in FILLER_STANDALONE:
        t = t.replace(s, '')
    for p in FILLER_PREFIX:
        t = re.sub(r'(^|\n)' + re.escape(p), r'\1', t)
    for a, b in REPLACE:
        t = t.replace(a, b)
    for a, b in SEQ_WORDS:
        t = t.replace(a, b)
    t = re.sub(r'\n{3,}', '\n\n', t)
    return t

SENT_SPLIT = re.compile(r'(?<=[。！？!?])')
def split_long(t, max_len=62):
    """超长句在逗号处切成两句，提升句长 CV（人类节奏）。仅中文正文。"""
    out_lines = []
    for line in t.split('\n'):
        if line.startswith('#') or line.startswith('```') or line.startswith('>'):
            out_lines.append(line); continue
        ss = [s for s in re.split(r'(?<=[。！？!?])', line) if s.strip()]
        new = []
        for s in ss:
            if len(re.sub(r'\s', '', s)) <= max_len:
                new.append(s); continue
            parts = s.split('，')
            buf = ''
            for i, p in enumerate(parts):
                piece = p + ('，' if i < len(parts) - 1 else '')
                if len(re.sub(r'\s', '', buf + piece)) > max_len * 0.75 and buf:
                    new.append(buf.rstrip('，') + '。'); buf = piece
                else:
                    buf += piece
            if buf.strip(): new.append(buf)
        out_lines.append(''.join(new))
    return '\n'.join(out_lines)

def vary_paras(t, max_chars=340):
    """段落过长时在句界一分为二，制造段落长度参差。"""
    ps = [p for p in re.split(r'\n\s*\n', t) if p.strip()]
    new = []
    for p in ps:
        if len(re.sub(r'\s', '', p)) > max_chars and not p.startswith('#'):
            ss = [s for s in re.split(r'(?<=[。！？!?])', p) if s.strip()]
            half, buf = len(re.sub(r'\s', '', p)) // 2, ''
            for s in ss:
                buf += s
                if len(re.sub(r'\s', '', buf)) >= half:
                    new.append(buf); buf = ''
            if buf.strip(): new.append(buf)
        else:
            new.append(p)
    return '\n\n'.join(new)

def apply_rules(t, split=True, para=True):
    t = clean_filler(t)
    if split: t = split_long(t)
    if para: t = vary_paras(t)
    return re.sub(r'\n{3,}', '\n\n', t).strip() + '\n'

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--no-split', action='store_true'); ap.add_argument('--no-para', action='store_true')
    a = ap.parse_args()
    src = open(a.inp, encoding='utf-8').read()
    open(a.out, 'w', encoding='utf-8').write(apply_rules(src, not a.no_split, not a.no_para))
    print('rules applied ->', a.out)
