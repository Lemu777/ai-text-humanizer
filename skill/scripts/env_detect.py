#!/usr/bin/env python3
"""设备探测与模型档位选择。输出 JSON，供 rewrite.py / download_model.py / 人工诊断用。

档位（按可用内存/显存，q4 权重+KV cache 约 1.4x 权重体积）：
  main 0.8B 534MB  : 可用 <4.5GB（沙箱/旧机）
  e2b  3.2GB       : 可用 4.5-7.5GB
  e4b  4.9GB       : 可用 >=7.5GB
GPU 优先：CUDA free VRAM>=7GB→e4b、>=4.5GB→e2b；Metal（mac 统一内存按 0.75 折算）同档；
CPU 兜底按 RAM 分档。GPU 后端同时给出 llama-cpp-python 对应 wheel 安装提示。
"""
import json, os, platform, shutil, subprocess, sys


def _ram_total_gb():
    try:
        out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout
        return int(out) / 2**30
    except (OSError, ValueError):
        pass
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    return int(line.split()[1]) / 2**20
    except OSError:
        pass
    return 0


def ram_avail_gb():
    try:
        import psutil
        return psutil.virtual_memory().available / 2**30
    except ImportError:
        pass
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable"):
                    return int(line.split()[1]) / 2**20
    except OSError:
        pass
    if platform.system() == "Darwin":
        return _ram_total_gb() * 0.6  # macOS 无 available 概念，保守估计
    return 0


def gpu():
    sysname = platform.system()
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.total,memory.free",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=10).stdout.strip()
            tot, free = (float(x) for x in out.splitlines()[0].split(","))
            return {"type": "cuda", "vram_total_gb": round(tot / 1024, 1),
                    "vram_free_gb": round(free / 1024, 1)}
        except Exception:
            return {"type": "cuda", "vram_total_gb": 0, "vram_free_gb": 0}
    if sysname == "Darwin":
        tot = _ram_total_gb()
        return {"type": "metal", "vram_total_gb": round(tot * 0.75, 1),
                "vram_free_gb": round(ram_avail_gb() * 0.75, 1)}
    if shutil.which("rocm-smi") or os.path.isdir("/opt/rocm"):
        return {"type": "rocm", "vram_total_gb": 0, "vram_free_gb": 0}
    return {"type": "cpu", "vram_total_gb": 0, "vram_free_gb": 0}


def pick():
    g = gpu()
    avail = ram_avail_gb()
    vram = g.get("vram_free_gb", 0)
    backend = "cpu"
    if g["type"] == "cuda" and vram >= 4.5:
        backend = "cuda"
        tier = "e4b" if vram >= 7 else "e2b"
    elif g["type"] == "metal" and vram >= 4.5:
        backend = "metal"
        tier = "e4b" if vram >= 7 else "e2b"
    elif g["type"] == "rocm" and avail >= 4.5:
        backend = "rocm"  # llama.cpp 需 Vulkan/HIP 自编译，先按 CPU 内存分档
        tier = "e4b" if avail >= 7.5 else ("e2b" if avail >= 4.5 else "main")
    else:
        tier = "e4b" if avail >= 7.5 else ("e2b" if avail >= 4.5 else "main")
    # CPU 内存兜底收紧一档：GPU 分档失败时权重仍要驻留 RAM
    if backend == "cpu":
        need = {"e4b": 7.5, "e2b": 4.5}.get(tier, 0)
        if avail < need:
            tier = "e2b" if avail >= 4.5 else "main"
    n_gpu = -1 if backend in ("cuda", "metal") else 0
    install_hint = {
        "cpu": ("pip install llama-cpp-python --break-system-packages "
                "--extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu"),
        "cuda": ("pip install llama-cpp-python --extra-index-url "
                 "https://abetlen.github.io/llama-cpp-python/whl/cu121"),
        "metal": "pip install llama-cpp-python  # macOS wheel 自带 Metal",
        "rocm": "源码编译: cmake -B build -DGGML_VULKAN=ON / HIP；或用 CPU 路径",
    }[backend]
    return {
        "ram_avail_gb": round(avail, 1),
        "ram_total_gb": round(_ram_total_gb(), 1),
        "gpu": g,
        "backend": backend,
        "tier": tier,
        "n_gpu_layers": n_gpu,
        "llama_install": install_hint,
    }


if __name__ == "__main__":
    print(json.dumps(pick(), ensure_ascii=False, indent=2))
