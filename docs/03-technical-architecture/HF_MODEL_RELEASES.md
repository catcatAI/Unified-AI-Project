# 模型釋放索引：Hugging Face（GitHub ↔ HF 雙向可達）

> 備註：存在於 Hugging
> Face 上的模型檔案、repo 與來源目錄，均在本文件檢索。兩個 HF
> repo 都連結回本文件與 `UPLOAD_REGISTRY`，因此從任一邊都能找到另一邊。

## 0. 兩個 repo 不一樣（不是同一個模型換標題）

|              | [`Lin023/tln-qwen3-finetuned`](https://huggingface.co/Lin023/tln-qwen3-finetuned) | [`Lin023/angela-qwen-rmt`](https://huggingface.co/Lin023/angela-qwen-rmt)                  |
| ------------ | --------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| 機制         | 標準 PEFT LoRA（r=16、alpha=32、q/k/v/o_proj），**無 state**                      | LoRA（r=8、q/v_proj）＋ `mem`/`mem_write`/`mem_readout`，**state 在權重內**                |
| 上傳權重大小 | 18.4MB（`adapter_model.safetensors`）                                             | 12.68MB（`adapter.pt`）                                                                    |
| key 數       | 224 個 lora key、0 個 mem key                                                     | 118 個 tensor（lora＋mem＋`mem_gate`），3,314,689 參數（pre-gate 版 116／3,313,664）       |
| 載入方式     | `PeftModel.from_pretrained`                                                       | 必須用 `GatedQwenRMT` wrapper（`scripts/train_qwen_rmt_gate.py`；pre-gate 檔用 `QwenRMT`） |
| 建立時間     | 2026-11-25（HF 頁面的「Updated / 22」是修改時間與下載數，不是版本）               | 2026-11-29                                                                                 |
| 用途         | 早期一般 LoRA 微調                                                                | 一份模型＋state 的里程碑；現行 sweet held-out 29/30 vs 零/隨機 0                           |

> 兩者都用同一個 base
> `Qwen/Qwen3-0.6B`，所以**容易誤以為是同一個東西**；差別在於有沒有 RMT
> state 機制，以及是否為標準 PEFT 格式。

## 1. `Lin023/tln-qwen3-finetuned`（PEFT LoRA adapter，Qwen3-0.6B 微調）

| 項目                                                          | 內容                                                                                                                                  |
| ------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| HF repo                                                       | [`Lin023/tln-qwen3-finetuned`](https://huggingface.co/Lin023/tln-qwen3-finetuned)（public）                                           |
| HF model card                                                 | [`README.md`](https://huggingface.co/Lin023/tln-qwen3-finetuned/blob/main/README.md)（2026-11-29 改為如實內容）                       |
| 建立時間                                                      | 2026-11-25T09:24:55+00:00                                                                                                             |
| 基底模型                                                      | `Qwen/Qwen3-0.6B`（`library_name: peft`）                                                                                             |
| 產生腳本（GitHub）                                            | [`scripts/finetune_qwen.py`](https://github.com/catcatAI/Unified-AI-Project/blob/main/scripts/finetune_qwen.py)（commit `61d155cb1`） |
| 本地來源（GitHub 版本控制內；`data/` 目錄為 gitignored 資料） | `data/models/qwen3-0.6b-finetuned/`                                                                                                   |

### 檔案清單（驗證日 2026-11-29：`hf models list Lin023/tln-qwen3-finetuned --tree`）

| 檔案                        | 大小（Hub） | 本地相同？                                   |
| --------------------------- | ----------- | -------------------------------------------- |
| `README.md`                 | 2.2K        | 2026-11-29 重寫（原為 5,235 bytes 空白模板） |
| `adapter_config.json`       | 1.2K        | 是（1,203 bytes）                            |
| `adapter_model.safetensors` | 18.4M       | 是（18,380,008 bytes）                       |
| `chat_template.jinja`       | 4.2K        | 是（4,168 bytes）                            |
| `tokenizer.json`            | 11.4M       | 是（11,422,928 bytes）                       |
| `tokenizer_config.json`     | 693.0       | 是（693 bytes）                              |
| `.gitattributes`            | 1.6K        | 由 HF Hub 自動管理（本地無需對應）           |

### 檔案存在確認（無遺漏）

- `hf download Lin023/tln-qwen3-finetuned --dry-run` → 「Will download 7 files
  (out of 7) totalling 29.8M」；上表 6 個本地檔全部存在於 repo 上。

### 下載

```bash
hf auth login                        # 需先登入（目前帳號：Lin023）
hf download Lin023/tln-qwen3-finetuned --local-dir data/models/tln-qwen3-finetuned
```

> **2026-12-01 修正**：上傳的 `adapter_config.json` 原本把
> `base_model_name_or_path`
> 寫成本機絕對路徑（`/home/cxuo/…/data/models/qwen3-0.6b`），其他機器用
> `PeftModel.from_pretrained` 會解析失敗。已改為 `Qwen/Qwen3-0.6B`
> 並重新上傳（commit `d9c88e97`，README 同步
> `fae24b55`）；以 hub 檔案重新載入驗證 224 個 LoRA key 已就位。

## 2. `Lin023/angela-qwen-rmt`（RMT adapter，Qwen3-0.6B 同一份模型內的 state）

| 項目               | 內容                                                                                                                                                                                                                                                     |
| ------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| HF repo            | [`Lin023/angela-qwen-rmt`](https://huggingface.co/Lin023/angela-qwen-rmt)（public）                                                                                                                                                                      |
| HF model card      | [`README.md`](https://huggingface.co/Lin023/angela-qwen-rmt/blob/main/README.md)（含 GitHub 回_link）                                                                                                                                                    |
| 建立時間           | 2026-11-29                                                                                                                                                                                                                                               |
| 基底模型           | `Qwen/Qwen3-0.6B`（base 凍結；LoRA `r=8, alpha=16, target=q_proj/v_proj`）                                                                                                                                                                               |
| 本地來源           | 現行 `data/artifacts/sweep/f3_packed/adapter.pt`（上傳為 `adapter_sweet.pt`）；舊代號版 `data/artifacts/angela_qwen_rmt_adapter/adapter.pt`（皆 12.68MB）                                                                                                |
| 完整 checkpoint    | `data/models/angela_qwen_rmt/model.pt`（2.3GB，本地 only，不上傳）                                                                                                                                                                                       |
| 產生腳本（GitHub） | 現行 [`scripts/train_qwen_rmt_fact.py`](https://github.com/catcatAI/Unified-AI-Project/blob/main/scripts/train_qwen_rmt_fact.py)；舊版 [`scripts/train_qwen_rmt.py`](https://github.com/catcatAI/Unified-AI-Project/blob/main/scripts/train_qwen_rmt.py) |

### 檔案清單

| 檔案                                                               | 說明                                                                                                                                                                                                                              |
| ------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **`adapter_sweet.pt`**（現行）                                     | 甜蜜點 adapter（sweep `f3_packed`）；fact 留出 29/30、正式題 65/65 非空、32/65 正確（knowledge 11/15、math 18/40、code 3/10）；SHA-256 `852066b4…2409eb8`                                                                         |
| `adapter_gate.pt`（superseded）                                    | 學到的 read gate；正式題 65/65 非空、26/65 正確，fact 留出 26/30；SHA-256 `38220408…e37617aeb2`                                                                                                                                   |
| `adapter_slots4.pt`（**實驗，非現行**）                            | 分槽寫入（`slots=4`）修正多筆共存：R4 6→**25/30**、R2 12→27；但 CORR 7→1/30、R4 out-of-set 1→14/30，預登記第三條不成立，故不取代 sweet；SHA-256 `14eaf94d…139d91`；詳見 `docs/06-project-management/SLOT_WRITE_FIX_2026-12-01.md` |
| `adapter_fact_v2.pt`（superseded）                                 | 自然事實＋不同關係句式；原模板 30/30、留出關係句式 28/30；SHA-256 `9a95b60c…bf48`                                                                                                                                                 |
| `adapter_fact.pt`（superseded）                                    | 自然事實單一句式；整合 gate 30/30、留出 20/30                                                                                                                                                                                     |
| `adapter.pt`（superseded）                                         | 36 字代號 CE 版；合成回想 26/30，但真 state 破壞自然問答                                                                                                                                                                          |
| `README.md`                                                        | model card：載入配方、實測 gate、限制                                                                                                                                                                                             |
| `tokenizer.json` / `tokenizer_config.json` / `chat_template.jinja` | 訓練時使用的 Qwen tokenizer（不可與專案 32k BPE 混用）                                                                                                                                                                            |

> 2026-11-30 起 HF 現行為 `adapter_sweet.pt`（甜蜜點
> `f3_packed`，`f3_packed_verify.json` 兩面 gate PASS）；`adapter_gate.pt`
> 與 fact 系列皆 superseded，保留供對照。改裝模型分 4.31→4.94 見
> `docs/06-project-management/ADAPTED_MODEL_SCORE_2026-11-29.md` §7。

### 載入配方（必須照做，否則 state 失效）

```python
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer
import torch
from train_qwen_rmt_gate import GatedQwenRMT  # scripts/ 在 sys.path（pre-gate 檔用 train_qwen_rmt.QwenRMT）

base = AutoModelForCausalLM.from_pretrained("Qwen/Qwen3-0.6B", dtype=torch.float32)
base = get_peft_model(base, LoraConfig(r=8, lora_alpha=16,
    target_modules=("q_proj", "v_proj"), task_type="CAUSAL_LM"))
model = GatedQwenRMT(base, 32)  # 現行 sweet/gate 具 mem_gate；pre-gate 檔才用 QwenRMT
payload = torch.load("adapter_sweet.pt", map_location="cpu", weights_only=False)
model.load_state_dict(payload["state_dict"], strict=False)  # base 由公開 checkpoint 提供
tok = AutoTokenizer.from_pretrained("<repo 本地目錄>")  # 用同一 tokenizer 編解碼
```

### 驗證

```bash
python scripts/verify_qwen_rmt_adapter.py --samples 30
```

2026-11-29 實測（在已上傳的 `adapter.pt` 上重跑）：real **26/30**、zero
0、random 0、delta +26，gate **pass**；上傳檔 SHA-256
`671421def69cdb1ebac9b38f9d63911ce3c86634ee2c2ac5711c7079d2ced1e4` 與本地一致。

**糾正（2026-11-29）**：上面的 gate 是合成代號回想；自然對話樣本是在
`state=None` 下產生。帶真 state 的整合測試會退化成代號循環，所以舊 `adapter.pt`
已標為 superseded。

**現行
`adapter_fact.pt`**：拿掉 36 字 CE，改由語言頭 BPTT 監督自然事實；整合 gate（state 真的開啟，含 no-state 對照）訓練時 real
**30/30**、zero 0、random 0、none 0；獨立重測（不同種子、讀已存 adapter）real
**30/30**、zero 0、random 0、none **2/30**、delta +30，gate pass。SHA-256
`46fc995af0fd2480521b4d9d8a5ba7516f315dfcf6d6896cf160c8e554dfcefe` 與本地一致。

**現行 v2
`adapter_fact_v2.pt`**：每種属性訓練兩套關係句式，gate 用沒訓練過的第三套。跑前登記 real
≥24/30（v1 同 gate 20/30）、delta ≥16、zero ≤5。訓練時 real
29/30；獨立重測（不同種子、讀已存 adapter）留出 real **28/30**、zero/random/none
0/0/0，原模板 real **30/30**（無退化）。SHA-256
`9a95b60c4221cc68da84783ae5f13a58eba015498d4e0d265494b8a5b881bf48`
與本地一致。詳情見 HF card 與 `MODEL_PIPELINE_INVARIANTS.md` §8。

> 量測結果與誠實限制見
> `docs/06-project-management/UPLOAD_REGISTRY_2026-11-29.md` §5。

## 3. 時間與 commit 對應（HF ↔ GitHub，不是巧合）

HF API 回傳 UTC；GitHub `git log --date=iso-strict`
為 +08:00。換算後可見 **「程式碼提交 → 產出 → HF 上傳 →
GitHub 索引／card 更新」**是成對發生的。

### 3.1 `tln-qwen3-finetuned`

| 時間（+08:00）                 | 事件                                                  | 對應                                                                                                        |
| ------------------------------ | ----------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| 2026-11-25 17:24:16            | GitHub `61d155cb1` 加入 `scripts/finetune_qwen.py` 等 | `LoraConfig(r=16, alpha=32, dropout=0.05, target=[q,k,v,o]_proj)`、輸出 `data/models/qwen3-0.6b-finetuned/` |
| 2026-11-25 17:24:55            | HF initial commit `d1a943ded2`（= 09:24:55Z）         | **距上一個提交 39 秒**                                                                                      |
| 2026-11-25 17:25:26            | HF `44afd84fde` 上傳整目錄                            | 上傳的 `adapter_config.json` 與上述腳本逐欄一致（224 個 lora key、0 個 mem key）                            |
| 2026-11-26 08:17:17            | GitHub `54ea1f0dc` 新增本索引                         | 隔天從 GitHub 反查該 HF repo                                                                                |
| 2026-11-29 14:09:47 / 14:15:35 | HF card `1476136b7f` / `27f538dbad`                   | 補上如實內容與產生腳本 provenance                                                                           |

### 3.2 `angela-qwen-rmt`

| 時間（+08:00）                 | 事件                                                       | 對應                                           |
| ------------------------------ | ---------------------------------------------------------- | ---------------------------------------------- |
| 2026-11-28 15:37:57            | GitHub `3259a417c` 首次納入 `scripts/train_qwen_rmt.py`    | RMT 訓練配方（trailing write、CE write、BPTT） |
| 2026-11-29 05:28:16            | `data/intelligence_reports/qwen_rmt.json` 產生（8,000 步） | real 23/30、zero 0、random 0                   |
| 2026-11-29 05:32:43            | GitHub `3b55dd7bf` 記錄里程碑                              | 上述量測寫入 `MODEL_PIPELINE_INVARIANTS.md` §6 |
| 2026-11-29 13:38:18            | 抽出小 adapter（12.68MB）                                  | 由 2.3GB checkpoint 取出 lora＋mem 參數        |
| 2026-11-29 13:42:00            | HF initial commit `23e5694c56de`（= 05:42:00Z）            | 同日接續里程碑                                 |
| 2026-11-29 13:43:29–34         | HF 上傳 `adapter.pt`＋tokenizer                            | 與本地 SHA-256 一致                            |
| 2026-11-29 14:01:15            | `qwen_rmt_adapter_verify.json` 完成                        | 正確 special tokens 下 real 26/30              |
| 2026-11-29 14:01:34            | HF card `2bfa36fdf149`                                     | **距驗證完成 19 秒**                           |
| 2026-11-29 14:02:44            | GitHub `face36c7e` 上傳登錄表                              | 標明 HF/GitHub/本地 only                       |
| 2026-11-29 14:09:49 / 14:11:52 | HF card `70598b60a471`、GitHub `38ab390fa`                 | 雙向 cross-link 與差異對照                     |

> 所以兩個 HF
> repo 各自都對應到 GitHub 的特定提交與本地產出；把它們當成「只是進度不同的同一個模型」會誤判——機制（有無 state）與產生腳本都不同。
