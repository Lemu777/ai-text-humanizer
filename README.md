# ai-text-humanizer

> One-click AI-flavor removal & text humanizer. 一键去除 AI 味的文本改写工具包：自训练 0.8B/2B/4B 三档改写模型（自动选档 + GPU + WebGPU）+ Claude Skill。

输入 AI 腔文本（ChatGPT / Claude / Gemini 等生成），输出人味改写。目标是**通过朱雀等 AI 文本检测器，且语义高度保真**（数字、实体、逻辑、结构、深度五维约束）。

## 效果实测

| 指标 | 原稿 | 改写后 | 说明 |
|---|---|---|---|
| AI 峰值词密度 | 253 | **99（-61%）** | 每 100 字归一化命中数，词表见 `skill/references/lexicon.md` |
| 叠加规则层（全词表口径） | 422 | **75（-82%）** | `rules.py` 确定性增强，保真分不变（0.967） |
| 语义保真 | — | **fid ≥ 0.85 才采纳** | 采样门槛，低于门槛自动回退原文 |
| 速度（CPU） | — | 10.6 tok/s（约 9-12 字/秒） | 2 核沙箱实测，无 GPU 依赖 |

保真维度（改写质量评估，`skill/scripts/faithfulness.py` 可复现）：

- **F1 命题**：数字 / 实体 / 时间不得增删改
- **F2 术语**：引号词、缩写、专名拼写不动
- **F3 逻辑**：模态词（可能/必然）与量词（都/有些）逻辑值不变
- **F4 结构**：段落顺序不变，长度比约束 0.72–1.45
- **F5 深度**：句长比 0.75–1.35，词汇丰富度（TTR）差受限

## 模型

自训练改写模型，中英双语平行语料 SFT，q4_k_m 量化 GGUF。三个档位，运行时按设备自动选择：

| 档位 | 底座 | 体积 | 自动选择条件 |
|---|---|---|---|
| main | 0.8B（752M） | 534MB | 可用 RAM <4.5GB（兜底档） |
| e2b | 2B | 3.2GB | RAM ≥4.5GB，或 CUDA 空闲显存 ≥4.5GB |
| e4b | 4B | 4.9GB | RAM ≥7.5GB，或 CUDA 空闲显存 ≥7GB，或 macOS Metal（RAM×0.75 折算） |

全部托管在 Release v1.0（e2b/e4b 为分卷，skill 内 `download_model.py` 自动合并 + md5 校验），也可手动下载：

```bash
curl -LO https://github.com/Lemu777/ai-text-humanizer/releases/download/v1.0/deaimodel_main_v1_q4_k_m.gguf
curl -LO https://github.com/Lemu777/ai-text-humanizer/releases/download/v1.0/deaimodel_e2b_v1_q4_k_m.gguf.part-a
# …part-b/c/d；cat 合并后 md5 校验，清单见 python3 skill/scripts/download_model.py --list
```

## 快速开始

1. 安装推理引擎（CPU 预编译 wheel，约 30 秒，无需编译）：

```bash
pip install --break-system-packages llama-cpp-python \
  --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
```

2. 安装 Skill（把 `skill/` 目录内容复制到你的 skills 目录，如 `~/.claude/skills/deai-rewrite-08b/`）。模型无需手动准备：首次运行自动探测设备选档并从 Release 下载到 `~/.cache/deai-models/`。可选环境变量：

```bash
export DEAI_MODEL=/path/to/xxx.gguf   # 跳过自动选档，直接指定本地 GGUF
export DEAI_THREADS=2                 # 线程数，默认核数-1
export DEAI_NGPU=-1                   # 手动指定 GPU offload 层数
```

3. 一键改写：

```bash
python3 skill/scripts/rewrite.py --in article.md --out human.md --report report.json
```

可选参数：`--temp`（温度，默认低温）、`--lang zh|en`（默认自动）、`--ctx`（上下文长度）、`--dry-run`（只估算耗时）。

改写策略：单段最多 2 轮采样，按综合分（长度 0.30 + 保真 0.30 + 降密度 0.40）取优；全部失败自动回退原文并标记 `fallback`，**宁可少改不会改坏**。

## 质量门（内置）

- 长度比约束：中文按去空白字符计数，英文按词计数
- 保真分数 ≥ 0.85 才采纳，否则回退原文
- 可选规则层 `rules.py`：句首填充词清理、超长句切分、段落参差化
- **检测器自查** `detector.py`：开源 AI 检测器（Hello-SimpleAI/chatgpt-detector-roberta 中文版+英文版）int8 ONNX 导出，段级 `ai_prob` 打分；模型不进 zip，首次运行自动从 Release 下载（单版约 100-125MB），纯 CPU 推理（onnxruntime + tokenizers，无需 torch），0.4s/段
- 评估器 `faithfulness.py`：5 保真维 + 6 风格维（句长 CV、句首熵、模板命中、标点多样性等），输出 JSON 报告

## GPU / 浏览器推理

- **GPU**：检测到 CUDA / Metal / ROCm 时自动全层 offload（`n_gpu_layers=-1`）；wheel 按平台选：CPU→`whl/cpu` 预编译，CUDA→`whl/cu121`，macOS pip 默认 wheel 自带 Metal。
- **浏览器/罕见设备**：`skill/tools/webgpu-demo.html` 用 wllama 经 WebGPU/WASM 直接从 Release 直链加载 GGUF 推理，无需本地安装（实验性；多线程加速需页面带 COOP/COEP 响应头）。

## 适用与不适用

- ✅ 中文为主，英文可用；新闻、报告、论文、营销文等 prose 文本
- ⚠️ 诗歌、代码、法律条文等强格式文本建议不要改写（模型会自动回退，但仍有边缘风险）
- ⚠️ 本工具用于改善个人写作质量，请勿用于学术造假等违规场景

## License

[MIT](LICENSE) © 2026 Lemu777
