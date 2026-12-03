<!--
  FILE_PATH: docs/06-project-management/UPLOAD_REGISTRY_2026-11-29.md
  FILE_TYPE: documentation
  PURPOSE: 過程／研究／實作／結果 對照，與 GitHub / Hugging Face 上傳現況
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-29
-->

# 上傳與產出登錄表（2026-11-29）

> 目的：把「過程、研究、實作、結果」分清楚，並標明每一項**在哪裡**（GitHub、Hugging
> Face、或只在本地）。所有數值以可重跑的指令為準，不引用口頭結論。

## 0. 一句話現況

- **GitHub**：同步狀態是會變動的快照，**不在文件裡寫死 hash 或 ahead 數**。用
  `git rev-list --count origin/main..main`（0 = 已同步）與
  `git ls-remote origin HEAD`
  即時重算（§2）。本檔最近一次建立時落後遠端若干提交；使用者會自行 push，無須代理判斷。
- **Hugging Face**：帳號
  `Lin023`；`Lin023/tln-qwen3-finetuned`（舊 LoRA）已上傳；
  `Lin023/angela-qwen-rmt`（本輪 RMT adapter）見 §3。
- **本地 only**：2.3GB fp32 完整 checkpoint、477k
  session 語料、base 模型——體積大或可由公開來源重建，**不上傳**（見 §4）。

## 1. 過程／研究／實作／結果 對照

| 類別     | 內容                                                                       | 檔案 / 提交                                                                                        | 位置                             |
| -------- | -------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------- | -------------------------------- |
| **過程** | 資源盤點、語料下載與正規化（477,108 sessions / 206M tokens / 32k BPE）     | `MODEL_AND_LLM_PROGRESS_2026-11-26.md`；`scripts/prepare_core_corpus.py`；`2af672192`、`ca9e07155` | GitHub                           |
| **過程** | 各階段底層演算法、合理數值、bug 清單                                       | `MODEL_PIPELINE_INVARIANTS.md`；`3259a417c`                                                        | GitHub                           |
| **過程** | 完整研究歷史與負結果                                                       | `CORE_MODEL_SYNTHESIS_2026-11-27.md`                                                               | GitHub                           |
| **研究** | 為何 state 沒被用：detach 梯度、write 位置、EOS off-by-one、tokenizer 混用 | `CORE_GAP_ANALYSIS.md`；`e521d370c`、`449368370`、`b93105710`、`3259a417c`                         | GitHub                           |
| **研究** | 從頭訓練五次皆未證明 state 使用；規模上界 304M                             | `07d4e0159`、`7655f39c7`、`253cfe511`                                                              | GitHub                           |
| **實作** | RMT + BPTT、write CE 監督、固定 state、curriculum                          | `fe0a1bb73`、`8ed82e86d`、`b48197373`、`a4d1fc7c5`                                                 | GitHub                           |
| **實作** | 最終「一份模型」訓練腳本、凍結 base + 小瓶頸、定期 checkpoint、eval 驗證器 | `scripts/train_qwen_rmt.py`、`scripts/verify_qwen_rmt_adapter.py`；`12907659b`、`b31ce5918`        | GitHub                           |
| **結果** | state gate 突破（真 state 遠高於零/隨機）                                  | `7a0ab661c`、`b3f6cd567`、`3b55dd7bf`；`MODEL_PIPELINE_INVARIANTS.md` §6                           | GitHub                           |
| **結果** | 原始量測 JSON（含 ablation 與樣本）                                        | `data/intelligence_reports/qwen_rmt.json`、`qwen_rmt_adapter_verify.json`                          | 本地 only（資料目錄 gitignored） |
| **結果** | 可下載的小體積 adapter（LoRA + memory 參數）                               | `Lin023/angela-qwen-rmt`                                                                           | Hugging Face                     |

## 2. GitHub 提交與同步狀態

| 項目                                     | 值                                                   |
| ---------------------------------------- | ---------------------------------------------------- |
| remote                                   | `https://github.com/catcatAI/Unified-AI-Project.git` |
| 本地 HEAD                                | 本文件所在的提交（見 `git rev-parse HEAD`）          |
| `origin/main`（遠端實際）                | 用 `git ls-remote origin HEAD` 即時查（不寫死）      |
| `git rev-list --count origin/main..main` | 每次提交後重算；為 0 才代表完全同步                  |
| `git ls-remote origin HEAD`              | 與 `origin/main` 一致                                |

> 同步狀態是會變動的快照，文件不寫死 hash／ahead 數。歷史上先後是 `3b55dd7bf` →
> `9336a457d`
> → 更晚的提交，都是已被使用者 push 推過的快照；保留此註記只是記錄「曾經落後」，不是現況。局限：本環境仍無 credential
> helper／`gh`／SSH key／token，代理不自行 push。

> **阻塞原因（如實記）**：此環境沒有 credential helper、`gh`、SSH
> key 或任何 GitHub token，`git push origin main` 回
> `could not read Username for 'https://github.com'`。已提供
> `scripts/push_github.sh`：取得有 repo 權限的 PAT 後執行
> `GITHUB_TOKEN=<token> ./scripts/push_github.sh`，token 不會寫入 `.git/config`
> 或 remote URL。上傳後本節的 committed/ahead 數字須重算。驗證指令見 §5。

## 3. Hugging Face 狀態

### 3.0 雙向可達（GitHub ↔ HF）

- GitHub → HF：本文件與
  [`HF_MODEL_RELEASES.md`](../03-technical-architecture/HF_MODEL_RELEASES.md)
  都有兩個 repo 的可點 URL。
- HF → GitHub：兩個 model card 都連結回
  `https://github.com/catcatAI/Unified-AI-Project`
  的相對應源檔（訓練腳本、驗證器、上傳登錄表）。
- 差異對照表：
  [`HF_MODEL_RELEASES.md` §0](../03-technical-architecture/HF_MODEL_RELEASES.md)；
  **HF 上傳時間／commit 與 GitHub 提交的成對關係**見同文件 §3（例如 `tln`
  的上傳比產生腳本提交晚 39 秒；`angela`
  的 card 更新比 adapter 驗證完成晚 19 秒）。
  **兩者基底同為 Qwen3-0.6B，但不是同一個模型**：前者是標準 PEFT
  LoRA（無 state），後者才有 RMT 內部 state。

### 3.1 [`Lin023/tln-qwen3-finetuned`](https://huggingface.co/Lin023/tln-qwen3-finetuned)（已上傳，2026-11-25）

由 `docs/03-technical-architecture/HF_MODEL_RELEASES.md` 登錄並逐檔比對過：
`README.md`、`adapter_config.json`、`adapter_model.safetensors`(18.4M)、
`chat_template.jinja`、`tokenizer.json`(11.4M)、`tokenizer_config.json`、`.gitattributes`。

### 3.2 [`Lin023/angela-qwen-rmt`](https://huggingface.co/Lin023/angela-qwen-rmt)（本輪）

| 檔案                                                               | 來源                                                          | 說明                                                                                                                                                                                                                              |
| ------------------------------------------------------------------ | ------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **`adapter_sweet.pt`**（現行）                                     | `data/artifacts/sweep/f3_packed/adapter.pt`                   | 甜蜜點 `f3_packed`：fact 留出 29/30、正式題 65/65 非空、32/65 正確（knowledge 11/15、math 18/40、code 3/10）； `f3_packed_verify.json` 兩面 gate PASS；SHA-256 `852066b41d09336278a4f09f1306761d00597231075ce6f508f20a6942409eb8` |
| `adapter_slots4.pt`（**實驗，非現行**）                            | `data/artifacts/angela_qwen_rmt_slots4_adapter/adapter.pt`    | 寫入規則修正（`slots=4`）：R4 6→25/30、R2 12→27，但 CORR 7→1、R4 out-of-set 1→14，預登記未全過；SHA-256 `14eaf94d1bf808adee7055393545275eba58a1ca94d69ad041d81b9298139d91`；記錄見 `SLOT_WRITE_FIX_2026-12-01.md`                 |
| `adapter_fact_v2.pt`（superseded）                                 | `data/artifacts/angela_qwen_rmt_fact_para_adapter/adapter.pt` | 自然事實＋不同關係句式：原模板 30/30、留出關係句式 28/30（v1 20/30）；SHA-256 `9a95b60c4221cc68da84783ae5f13a58eba015498d4e0d265494b8a5b881bf48`                                                                                  |
| `adapter_fact.pt`（superseded）                                    | `data/artifacts/angela_qwen_rmt_fact_adapter/adapter.pt`      | 自然事實單一關係句式；整合 gate 30/30、留出 20/30；SHA-256 `46fc995af0fd2480521b4d9d8a5ba7516f315dfcf6d6896cf160c8e554dfcefe`                                                                                                     |
| `adapter.pt`（superseded）                                         | `data/artifacts/angela_qwen_rmt_adapter/adapter.pt`           | 36 字代號 CE 版：合成回想 26/30，但真 state 破壞自然問答；SHA-256 `671421def69cdb1ebac9b38f9d63911ce3c86634ee2c2ac5711c7079d2ced1e4`                                                                                              |
| `README.md`                                                        | 本 repo 的 model card                                         | 載入配方、實測 gate、誠實限制                                                                                                                                                                                                     |
| `tokenizer.json` / `tokenizer_config.json` / `chat_template.jinja` | Qwen3-0.6B tokenizer                                          | 與訓練時一致，避免再次混用 tokenizer                                                                                                                                                                                              |

**現行／superseded（2026-11-30 起）**：現行為
`adapter_sweet.pt`；`adapter_gate.pt`、`adapter_fact_v2.pt`、`adapter_fact.pt`、`adapter.pt`
均保留供對照。本地另有 `data/artifacts/angela_qwen_rmt_multiwrite_adapter/`（R2
12、R4 7）與 `angela_qwen_rmt_multiwrite5_adapter/`（R4 4，退步），經
`EXPERIMENT_AUDIT_RESULTS_2026-12-01.md`
判 OK 但皆未上傳——多筆共存仍 6/30，非現行最佳。

**為什麼只傳 adapter**：完整 checkpoint `data/models/angela_qwen_rmt/model.pt`
是 2.3GB fp32 `state_dict`，其中 ~2.87GB 是未訓練的 Qwen
base。base 可公開下載，上傳完整檔只会造成重複與混亂。

## 4. 只在本地、不上傳的產出

| 路徑                                             | 大小   | 原因                                              |
| ------------------------------------------------ | ------ | ------------------------------------------------- |
| `data/models/angela_qwen_rmt/model.pt`           | 2.3GB  | 含未訓練 base；已由 adapter + 公開 base 取代      |
| `data/models/qwen3-0.6b/`                        | ~2.4GB | 公開模型 `Qwen/Qwen3-0.6B` 可直接下載             |
| `data/core_corpus/`（477k sessions + tokenizer） | 數 GB  | 衍生資料，`scripts/prepare_core_corpus.py` 可重建 |
| `data/intelligence_reports/*.json`               | 小     | 量測紀錄；追蹤用的是 `docs/` 內的摘要             |

## 5. 驗證指令（可機械重驗）

```bash
# GitHub：本地與遠端一致
git rev-list --count origin/main..main     # 0
git ls-remote origin HEAD                   # == git rev-parse HEAD

# Hugging Face：列出 repo 檔案
hf models list Lin023/angela-qwen-rmt --tree

# Hugging Face：只更新 model card（不必重傳 66MB adapter；需已 hf auth login）
hf upload Lin023/angela-qwen-rmt data/artifacts/hf_upload/angela-qwen-rmt/README.md README.md \
  --commit-message "Refresh model card: adapter_sweet.pt current; write-rule limitation"
hf models list Lin023/tln-qwen3-finetuned --tree

# 舊 adapter：合成代號 state 消融（真 / 零 / 隨機）
python scripts/verify_qwen_rmt_adapter.py --samples 30

# 現行 adapter_fact_v2.pt：整合 gate（state 真的開啟，含 no-state 對照）
python scripts/verify_qwen_rmt_fact_adapter.py --device cpu
# 留出關係句式 gate（訓練沒看過的說法）
python scripts/verify_qwen_rmt_fact_adapter.py --device cpu --heldout
```

最後一次 adapter 驗證（2026-11-29T14:01:15，記錄於
`data/intelligence_reports/qwen_rmt_adapter_verify.json`）：real **26/30**、zero
0、random 0、delta +26，gate **pass**。這是在**已上傳的 adapter.pt**
上、用同 repo 的 tokenizer 與 Qwen special
tokens 重跑的結果（不是引用訓練時舊紀錄）。

## 6. 誠實限制（不要混淆）

- state
  gate 是**自訂的 held-out 代號回憶**，不是外部智能及格線；不能說成「模型智能 6 分」。
- 一份模型 = Qwen 預訓練語言 + RMT
  state 在同一份權重；**base 凍結**是為了省算力，不是「兩個模型接力」。
- **糾正**：先前引用的自然對話樣本（散射解釋、「巴黎」、笑話）是在 `state=None`
  下產生，只證明語言未被破壞。帶真 state 的整合測試會輸出 `M1M21…`／`1B1A…`
  代號循環，zero state 為亂碼——**這是舊 `adapter.pt` 的限制**。現行
  `adapter_fact.pt` 已用自然事實監督修掉代號循環，整合 gate
  30/30；但仍非通用記憶，換句話問的穩定性只有部分。
- 官方核心分仍 **0.00/10**，系統分
  **6.41/10**（表層聚合）——這兩個數字來自既有報表路徑，**尚未把新 adapter 接進量測**，不是對新模型的重新評分。
