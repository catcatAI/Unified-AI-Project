<!--
  =============================================================================
  FILE_PATH: docs/user_guide/hardware.md
  FILE_TYPE: documentation
  PURPOSE: 硬體需求與推理限制
  VERSION: 1.0.0
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: users
  =============================================================================
-->

# 硬體指南（Hardware Guide）

## 需求

| 項目   | 最低             | 建議                             |
| ------ | ---------------- | -------------------------------- |
| Python | 3.10             | 3.10+                            |
| RAM    | 4GB              | 8GB+（GARDEN/SNN 訓練建議 16GB） |
| 磁碟   | 2GB              | 10GB+（模型、字典、資料集）      |
| GPU    | 無（可全程 CPU） | 非必要——Intel XPU 為實驗性，見下 |

## 推理裝置：預設 CPU，XPU 為實驗性

> **正式版不承諾硬體加速推理**：硬體加速推理（CUDA/ROCm/Metal）未驗證、列為不支援項；Intel
> XPU 是**實驗性**路徑，實測可用但不在支援範圍內。預設設定可在純 CPU 上完整執行。

- 裝置由 `core/system/config/compute_device.py` 的 `resolve_torch_device()`
  解析（明確可用的裝置 → `xpu` > `cuda` > `cpu`），每個功能再由
  `compute.<feature>.mode`（`auto`／`on`／`off`）決定是否使用加速器；`off`
  一律回 CPU，不會因為偵測到加速器就擅自使用。
- 2026-11-05 實測（Intel Arc B570，torch 2.14.1+xpu）：token-SNN 訓練以
  `device=xpu` 可跑；CLIP 文字編碼 64 條 0.013s（CPU 0.125s）、影像 0.028s（CPU
  0.165s），輸出 cosine
  1.000000；GARDEN 的稀疏 Hebbian 更新在 XPU 上反而慢約 7 倍，因此預設仍為 CPU。
- 本地 LLM（Ollama/llama.cpp）本身的 GPU
  offload 由該服務自行管理，不受本專案控制；本專案對其僅做 HTTP 呼叫。
- 專案內的 SNN／多模態訓練依「硬體規格自適應」自動調整 batch
  size、詞彙量與背景循環頻率（`backbone/hardware.py`＋`hardware/unified_hardware_center.py`，純規格驅動：RAM/VRAM/CPU 核心數）。
- 訓練類腳本有 RAM 門檻保護（預設 85%），避免 OOM。

### Intel XPU 軟體堆疊（Arc，2026-12-13）

> **遇到「GPU 看起來不支援」時，先查軟體堆疊，不要直接判不支援。**
> Intel 的 compute runtime 正式列 Arc B 系列（Battlemage）為 Production；
> 常見失敗其實是版本不匹配或 ICD 設定。

要讓 PyTorch 真的用到 Intel Arc，需要**四層都匹配**：

| 層 | 需要的東西 | 常見錯誤 |
| --- | --- | --- |
| 核心驅動 | `xe`（kernel 7.x） | 無 |
| Level Zero | `libze_loader.so.1`＋`libze_intel_gpu.so.1`（Intel compute runtime） | 版本太舊（如 Ubuntu 24.04 內建的 23.43 早於 Battlemage） |
| OpenCL ICD | 能看見同一張 GPU 的 `libigdrcl.so` | oneDNN 報 `... OpenCL device not found` 後 `could not create a primitive` |
| PyTorch | **XPU build**（`torch==2.14.1+xpu`，index `https://download.pytorch.org/whl/xpu`） | 預設 PyPI 是 CUDA build，`torch.xpu` 不存在或 0 devices |

工作環境範例（不必動專案 `.venv`，可另建隔離 venv）：

```bash
python -m venv ~/.venvs/angela-xpu
~/.venvs/angela-xpu/bin/pip install torch==2.14.1+xpu \
  --index-url https://download.pytorch.org/whl/xpu
~/.venvs/angela-xpu/bin/pip install transformers peft numpy
```

若系統的 OpenCL ICD 太舊，可把 Intel 官方 release 的 user-space 套件解壓到使用者目錄，
再用環境變數指過去（不需要 root）：

```bash
export OCL_ICD_VENDORS="$HOME/.local/share/angela-xpu"   # 內含 intel.icd
export LD_LIBRARY_PATH="$HOME/.local/lib/angela-xpu:$LD_LIBRARY_PATH"
```

`intel.icd` 的一行內容就是 `libigdrcl.so` 的絕對路徑。

repo 根目錄新增統一入口 `scripts/xpu_python.sh`，避免每次手動設定環境變數：
```bash
scripts/xpu_python.sh -c 'import torch; print(torch.__version__, torch.xpu.is_available(), torch.xpu.device_count())'
scripts/xpu_python.sh scripts/<probe>.py --device xpu
```
此入口只設定使用者層級的 ICD／library 路徑並呼叫 `~/.venvs/angela-xpu/bin/python`；
不安裝套件、不修改專案 `.venv`，也不更動系統 runtime。

**驗證要測到 gradient 路徑**，只測 `x @ x` 會漏掉 oneDNN 的 primitive 錯誤：

```bash
python - <<'EOF'
import torch
print(torch.__version__, torch.xpu.is_available(), torch.xpu.device_count())
x = torch.randn(1, 10, 1024, device='xpu', requires_grad=True)
w = torch.randn(2048, 1024, device='xpu', requires_grad=True)
torch.nn.functional.linear(x, w).sum().backward()
print('grad path OK')
EOF
```

2026-12-13 實測（Arc B570、torch 2.14.1+xpu、Intel 26.44 user-space stack）：
上述 gradient 測試通過；RMT 訓練 5 步在 XPU 上約 22 秒（含模型載入），
CPU 約每步 9 秒。

### 工作負載分配：CPU vs XPU

> 原則：**先量再選**。XPU 贏的是「大而密的矩陣運算」與「長序列 transformer」；
> 小而碎的張量、稀疏更新、I/O 與測試留 CPU。以下 `xpu-python` 指
> `~/.venvs/angela-xpu/bin/python`（XPU build），`python` 指專案 `.venv`。

| 工作負載 | 跑哪裡 | 怎麼跑 | 依據 |
| --- | --- | --- | --- |
| 單元測試、fact gates、lint | **CPU** | `.venv/bin/python -m pytest …`／`scripts/check_fact_gates.py` | 張量小，GPU 啟動成本更高 |
| addressing 投影分析（離線） | **CPU** | `scripts/probe_rmt_addressing_projection.py` | 小張量＋多次 eigensolve |
| 0.6B adapter 推論 probe（Rk／CORR） | **兩者都可** | CPU：`--device cpu`；XPU：`xpu-python <script> --device xpu` | 結果需一致；GPU 對長序列生成較快 |
| RMT adapter 訓練 | **XPU** | 見下方指令 | CPU 500 步約 78 分鐘；XPU 實測快數倍 |
| GARDEN 稀疏 Hebbian 更新 | **CPU** | 預設 | 2026-11-05 實測 XPU 反而慢約 7 倍 |
| CLIP／Whisper 編碼 | **XPU（若開）** | `compute.<feature>.mode=on` | 實測 0.013s vs CPU 0.125s |
| 向量檢索／HAM／檔案 I/O | **CPU** | 預設 | 小規模、I/O-bound |
| 大型 LLM 推論 | 外部服務 | Ollama／llama.cpp 自行管理 GPU | 本專案只做 HTTP 呼叫 |

RMT 訓練在 XPU 上的跑法（`--device xpu`，其餘參數不變）：

```bash
export OCL_ICD_VENDORS="$HOME/.local/share/angela-xpu"
export LD_LIBRARY_PATH="$HOME/.local/lib/angela-xpu:$LD_LIBRARY_PATH"
~/.venvs/angela-xpu/bin/python scripts/train_qwen_rmt_gate.py \
  --device xpu --steps 500 --batch 2 --slots 4 --read-address --empty-init mem \
  --init-adapter <adapter.pt> --save-dir <out>
```

同一個 probe 要比較 CPU／XPU 時，**只換 `--device`**，其餘參數、seed、adapter
完全相同；不一致就代表有裝置相關的數值問題，不能把兩個結果混用。

## 省電與低階裝置

- 硬體 profile 會在低 RAM／低功耗規格自動降載（例如關聯生成 100K→50K）。
- 啟動時的硬體偵測結果寫入 `system_status.json`，Tier 判定見 bootstrap log。
