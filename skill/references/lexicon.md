# AI 腔词表与判据

> 来源：`deai-kit/prompts/add_disease.md` 的 9 型加病谱（T1 学术AI腔、T2 对冲平衡腔、T3 列表癖、T4 营销软文腔等），取每型最高频标记词。

## 中文标记词（代码内 `AI_WORDS_ZH` 与本文须同步）
随着、至关重要、值得注意的是、综上所述、赋能、抓手、闭环、沉淀、底层逻辑、助力、全新升级、一站式、全方位、深入探讨、显著提升、在很大程度上、不仅、而且、首先、其次、最后、总而言之、与此同时、毋庸置疑、不可否认、日益、极大地、进一步

## 英文标记词（`AI_WORDS_EN`）
pivotal, crucial, delve, foster, underscore, landscape, moreover, furthermore, in conclusion, it is worth noting, stakeholders, paradigm, leverage, seamless, robust, holistic, testament, navigate, realm, tapestry

## 密度公式
`ai_density = 命中总数 × 100 / (字数/100)`（zh 字数=去空白含标点；en 字数=空格切词）
> 该指标是**相对量**：只用于同段前后对比与候选排序，不跨文本比较（短文本会被放大）。

## 句式级判据（人工复核用，不进自动门）
- 连续 3 句以上同构开头（"首先/其次/最后"）
- 每段都以总结句收尾
- 名词化堆叠（"的的"链）、四字并列 ≥4 个
- 中英混排的全角/半角括号不统一

## 验收口径
- 相对降幅 = (ai_in − ai_out) / max(ai_in, 0.1)；样例文章实测 61%
- 保真 = 数字/年份/英文专名保留率；门槛 0.85
- 长度比 = 改写后字数 / 原字数；区间 [0.72, 1.45]
