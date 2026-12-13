---
name: deai-rewrite-08b
description: 用本地 0.8B 专用模型把 AI 腔文章改写为更自然的人类文风，离线可跑。当用户要求"去AI味/降AI率/改写文章/让人读着不像AI写的/润色成真人语气"，或需要对 md/txt 长文批量去AI化时使用。触发词：去AI味、降AI率、改写文章、humanize、像人写的、本地改写。
---

# 去AI味改写（0.8B 本地一键）

## 用途与边界
- **做什么**：输入一篇文章（md/txt/字符串）→ 逐段改写为更低 AI 腔的版本，输出正文 + 质量报告。
- **不做什么**：不扩写新内容、不改事实、不做翻译、不保证通过任何检测器。
- **能力上限（实测）**：0.8B 对"赋能/不仅…而且/亟待"等高频 AI 词只有 50–70% 清除率；单段改写 2 轮后收益趋平。顽固句会在报告中标记 `residual_ai`，建议人工收尾。

## 前置自检（每次开跑先做，10 秒）
```bash
python3 -c "import llama_cpp; print(llama_cpp.__version__)"   # 缺失→E1（按探测到的 backend 装 wheel）
python3 scripts/env_detect.py                                  # 设备探测：输出档位/内存/GPU/backend/安装提示
python3 -c "import onnxruntime, tokenizers"                    # 检测器依赖，缺失→E7（可跳过自查）
```
自检失败按「异常处理」对应条目处置；`env_detect` 会给出本机档位与 wheel 安装命令。

## 一键工作流
| 步骤 | 动作 | 输入 → 输出 |
|---|---|---|
| 1 | 确认输入与预期 | 用户给文件路径或原文；确认语言（auto/zh/en）与目标长度（默认保持原长 ±10%） |
| 2 | 干跑预估 | `--dry-run` 打印段数/字数/预计耗时（实测 9–12 字/秒），超 10 分钟先告知用户 |
| 3 | 执行改写 | `python3 scripts/rewrite.py --in <文件> --out out/<名>.md --report out/<名>.json` |
| 4 | 读报告验收 | 检查 `rewritten/paras` ≥0.8、`ai_out < ai_in`、无大面积 fallback；不达标看步骤 5 |
| 5 | 检测器自查 | `python3 scripts/detector.py --in out/<名>.md --lang <lang>`（首次自动下载 int8 模型 ~100MB 到 ~/.cache/deai-detector/，中英双模型）；实测 zh：改写前 0.1603 → 改写后 0.0731（-54%）；`ai_prob_avg` 仍 >0.5 或某段 `flag=ai` → 对该段回步骤 6 定向补救 |
| 6 | 定向补救 | 对报告中 `action=fallback`、`residual_ai` 或检测器 flag=ai 段，用 `--text "<该段>"` 单独跑 2 轮；仍差则交付并标注建议人工润色 |
| 7 | 交付 | 正文文件 + 报告文件，正文用 `computer://` 链接给出；报告里给出 AI 密度前后对比 + 检测器概率 |

**长文**（>3000 字）：自动分段串行处理，约 5–6 分钟/千字；超过 10 分钟用后台运行并轮询报告文件。

## 命令与参数
```bash
python3 scripts/rewrite.py --in a.md --out out/a.md --report out/a.json   # 标准用法
python3 scripts/rewrite.py --text "一段话" --out out/t.md                 # 短文本
python3 scripts/rewrite.py --in a.md --dry-run                            # 只预估不生成
```
| 参数 | 默认 | 说明 |
|---|---|---|
| `--tier` | auto | 强制模型档位 main/e2b/e4b（默认按 env_detect 自动选档+下载） |
| `--lang` | auto | zh/en；auto 按中文字符占比 <15% 判 en |
| `--ctx` | 2048 | 上下文；单段上限 520 字，无需更大 |
| `--temp` | 0.82 | 采样温度，越高改写越大胆但保真下降 |
| `DEAI_MODEL` | 空 | 直接指定 GGUF 路径；设了则跳过自动选档 |
| `DEAI_THREADS` | 核数-1 | 线程数；沙箱 2 核固定 2 |
| `DEAI_NGPU` | 自动 | GPU offload 层数；CUDA/Metal 自动 -1，CPU 为 0 |

## 模型档位与设备适配
`env_detect.py` 每次运行自动探测可用内存与 GPU 并选档（`--tier` 可强制覆盖，模型均从 Release 直链自动下载）：

| 档位 | 内容 | 大小 | 选择条件 |
|---|---|---|---|
| main | 0.8B q4_k_m | 534MB | 兜底档：可用 RAM <4.5GB（小内存设备/容器） |
| e2b | 2B q4 | 3.2GB | 可用 RAM ≥4.5GB，或 CUDA 空闲显存 ≥4.5GB |
| e4b | 4B q4 | 4.9GB | 可用 RAM ≥7.5GB，或 CUDA 空闲显存 ≥7GB，或 macOS Metal（RAM×0.75 折算） |

- GPU 推理：检测到 CUDA/Metal/ROCm 时 `n_gpu_layers=-1` 全层 offload；纯 CPU 档为 0。
- wheel 选择：CPU→abetlen whl/cpu 预编译；CUDA→whl/cu121；macOS→pip 默认 wheel 自带 Metal。
- 浏览器/罕见设备：打开 `tools/webgpu-demo.html`，wllama 经 WebGPU/WASM 直接从 Release 直链加载模型推理（实验性；多线程需 COOP/COEP 响应头）。

## 质量门（硬规则，代码内已实现）
1. **长度**：改写后/原文 ∈ [0.72, 1.45]（统一计数：zh 去空白含标点 `len(re.sub(r"\s","",t))`，en `len(t.split())`）。
2. **保真**：原文中的数字、年份、英文专名保留率 ≥0.85，否则该候选作废。
3. **AI 词密度**：词表见 `references/lexicon.md`；密度 = 命中数 ×100 / (字数/100)。选优按 0.30 长度 + 0.30 保真 + 0.40 降密度加权。
4. **回退**：3+2 次采样全不达标 → 原段原样输出并标 `fallback`，**绝不交付劣化文本**。
5. **两轮上限**：第二轮仅在 AI 词仍残留时触发，且需分数提升 >0.02 才采纳。

## 输出格式
- `out/<名>.md`：与输入同结构的正文（标题/代码块/引用块原样保留，仅改写正文段落）。
- `out/<名>.json`：`{lang, chars_in, chars_out, paras, rewritten, ai_in, ai_out, secs, detail:[{action,ratio,fid,dens_before,dens_after,rounds}]}`。
- 终端一行摘要：`{"lang":"zh","chars_in":308,"chars_out":279,...,"ai_in":253.16,"ai_out":98.77}`。

## 异常处理
| 编号 | 场景 | 处置 |
|---|---|---|
| E1 | 缺 llama_cpp | 按 `env_detect.py` 输出的 `llama_install` 装：CPU=`--extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu`（预编译 30 秒）；CUDA=whl/cu121；macOS=pip 默认 wheel 自带 Metal；不要源码编译 |
| E2 | 模型缺失 | 自动处理：`rewrite.py` 无 `DEAI_MODEL` 时经 `download_model.py` 按档位自动下载+分卷合并+md5 校验（永久直链；`DEAI_BASE_URL` 换镜像、`DEAI_CACHE` 换缓存目录）；也可手动 `python3 scripts/download_model.py --tier main|e2b|e4b`。网络不可达时让用户提供本地 GGUF 路径并 `export DEAI_MODEL=<路径>`，不伪造结果 |
| E3 | 内存不足/OOM | 关掉其他进程；`--ctx 1024`；仍失败则 `--text` 分小段跑 |
| E4 | 单段生成超时/异常 | 该段记 `fallback` 继续后续段，末尾汇总失败段号 |
| E5 | 全部段落 fallback | 停手报告「模型对该文体无效」，附 1 段原始输出样例供判断，不硬交付 |
| E6 | 中断 | 重跑即从头开始（幂等，不追加）；已有 out 文件先备份为 `.bak` |
| E7 | 检测器缺依赖 | `pip install onnxruntime tokenizers`（纯 CPU 轻量包，无需 torch）；装不上则跳过检测器自查，以 faithfulness.py 报告替代并在交付时注明 |
| E8 | 检测器下载失败 | 换源：`export DEAI_BASE_URL=<镜像 Release 直链前缀>`；仍失败同 E7 降级，不阻塞主流程 |

## 检查点
- 执行前：字数 >3000 或预计 >10 分钟 → 先告知用户并确认。
- 交付前：`rewritten/paras <0.8` 或 `ai_out ≥ ai_in` → 先说明原因再交付，不静默。
- 用户拒绝某段改写：该段用回退原文，其余保留。

## 文件
```
scripts/rewrite.py        引擎（分段/采样/质量门/两轮/回退/计数/自动选档）
scripts/env_detect.py     设备探测（RAM/GPU/backend → 档位 + n_gpu_layers + wheel 提示）
scripts/download_model.py 按档位从 Release 下载 GGUF（分卷合并 + md5 校验）
scripts/detector.py       AI 检测器自查（int8 ONNX，运行时自动下载到 ~/.cache）
scripts/faithfulness.py   保真/风格维度评估
scripts/rules.py          规则层（模型输出后可叠加）
references/lexicon.md     AI 词表（中英）与判据来源
tools/webgpu-demo.html    浏览器推理 demo（wllama，WebGPU/WASM，实验性）
tests/                    验收样例（AI 腔中文样例 + 期望）
```

## 实测基线（2 核 CPU / 3GB 内存，main 档）
- 速度：10.6 tok/s ≈ 9–12 汉字/秒；308 字文章 45 秒（含两轮采样）。
- 三维对比（faithfulness.py 全词表口径，tests/sample_ai_zh.md）：AI 词密度 原稿 422 → 模型 186（-56%）→ **模型+规则层 75（-82%）**；保真 fid_score 0.967 不变；句长 CV 0.335→0.49；模板命中 3→1。
- rewrite.py 内置词表口径：ai_in 253 → ai_out 99。
- 已知弱项：英文输出可能残留 wikitext 伪 token（已由 `postfix` 清理 ` @-@ ` 等）；哲学/抒情类文本改写幅度小。
