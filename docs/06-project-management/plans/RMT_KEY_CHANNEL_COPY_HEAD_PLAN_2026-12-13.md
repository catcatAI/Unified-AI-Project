<!--
  FILE_PATH: docs/06-project-management/plans/RMT_KEY_CHANNEL_COPY_HEAD_PLAN_2026-12-13.md
  FILE_TYPE: planning
  PURPOSE: 訓練過的 key 通道＋copy head 的分階段計畫（K1-K4）
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 計畫：訓練過的 key 通道＋copy head（2026-12-13）

> 前提（`RMT_DIAGNOSTIC_REPORT_2026-12-13.md`）：推理期注入全部失敗；需要的是**訓練過的**
> 通道。這份計畫把兩件事分開驗證，不一次全上。

## 0. 為什麼是這兩個

| 量測 | 缺的東西 | 對應元件 |
| --- | --- | --- |
| 更正時舊值勝出；相似度分不出事實 | 可用的身分訊號 | **key 通道**（K1） |
| 槽選對但值解不出來 | 從記憶內容直接複製的能力 | **copy head**（K2） |
| 版本外置有效但 neither 仍多 | 兩者都缺 | 合併（K3） |

## 1. K1：訓練過的 key 通道

**最小形式（不改 read 長度）**：

- 寫入時：`bank[index, 0] ← fact_key`（用一個記憶向量存 key；32 個中犧牲 1 個）。
- 讀取時：`emb[:, 0] ← emb[:, 0] + fact_key`（問題的第一個 token 帶同一把 key）。
- `fact_key`：由 `fact_id = subject|relation` 經 SHA-256 播種的固定向量（原型），
  或之後換成可學習的 embedding table。
- 訓練資料：合成事實 session（`synthetic_ratio=1.0`），從 user turn 的文字以
  regex 解析 `(subject, relation)`，教導與提問共用同一把 key。

**K1 驗收**：

- CORR ≥ 8 且 R4 ≥ 20（與 delta 同一組門檻）。
- **key ablation**：把讀取端的 key 歸零，表現必須明顯下降；否則模型沒在用通道，
  「成功」也不算。

**K1 停損**：CORR ≤ 5，或 ablation 無差異。

## 2. K2：copy head

**最小形式**：

- `hs` 的記憶段 `[0:read_len]` 是 copy 的來源；每個記憶位置映射到當初寫入的 token id。
- pointer 分數 `p = softmax((hs_answer W_p) · hs_memoryᵀ)`。
- 解碼：`final_logits = lm_logits + λ · scatter_add(p, memory_ids)`；λ 可學。
- 訓練用同一個 next-token CE（copy 的監督來自目標 token 是否出現在記憶中）。

**K2 驗收**：

- R1 ≥ 24，且集合外 ≤ 3。
- copy 權重的 ablation（λ→0）必須使表現下降。

**K2 停損**：R1 沒有比 K1 高 3 以上。

## 3. K3：合併＋版本 store

- K1＋K2＋`FACT_IDENTITY_VERSION_CONTRACT` 的版本化 store。
- 驗收：R1 ≥ 24、R4 ≥ 20、CORR ≥ 15、集合外 ≤ 3。
- 這是唯一能同時檢查三個瓶頸的配置；不過任何一項未過就照實記。

## 4. K4：策略分岔

- 若 K1–K3 成立：把 key 通道與 copy head 接進生產讀取路徑，另立整合計畫。
- 若不成立：證據指向「此 base＋此 adapter 的讀出上限」，轉向規模化／蒸餾或接受診斷。

## 5. 執行紀律

- 每階段一份 prereg、一次跑、固定 seed、同一組題。
- 只改一個變數；CPU／XPU 只換 `--device`。
- 不改門檻、不挑題、不重跑挑 seed。
- 每個正向結果都要有 ablation 才算。

## 6. 進度

| 階段 | 狀態 |
| --- | --- |
| K1 key 通道 | **失敗**（見 §7） |
| K2 copy head | **暫緩**：先做 Oracle slot 解碼診斷；token-ID 對齊契約尚不存在 |
| K3 合併 | **暫緩**：K1 未通過，且值端解碼上限未診斷 |

## 7. K1 結果（2026-12-13）

訓練：500 步、XPU 181 秒、loss 0.14–0.80（比先前幾輪低很多）。
Probe：30 samples，`--key-channel`，以及 `--key-ablate`。

| 指標 | 基線 | key 通道 | key ablation |
| --- | --- | --- | --- |
| R1 | 27 | 11 | 9 |
| R2 | 27 | 11 | 8 |
| R4 | 25 | 2 | 5 |
| R6 | 10 | 6 | 7 |
| CORR | 1 | 5 | 4 |

**判定：失敗**（依 §1：CORR 5 ≤ 5；且 ablation 幾乎沒有變差，代表通道沒有被使用）。

判讀：

- 正常臂與 ablation 的差距很小（R1 11 vs 9、CORR 5 vs 4）→ 模型沒有依賴這條 key 通道。
- 兩臂都遠低於基線（R1 27、R4 25）→ 只用合成資料訓練 500 步，把 adapter 原本的多事實行為覆蓋掉了。
- 低訓練 loss 不代表學到可轉移的東西：它在合成分佈上擬合，probe 上是另一回事。

依停損規則，K1 停止。K2（copy head）仍未被測過，但它解的是值端，不是身分；在 K1 失敗後應先裁決是否值得再開一個大實作，而不是自動往下跑。


## 9. 2026-12-14 路線修正：先 Oracle 診斷，不直接做 Copy Head

版本契約 probe 的 resolved current hit 為 47/120（部分成立），值端解碼仍有 59/120 neither。這不能直接推出 copy head 是正解。

先執行 [RMT Oracle 解碼預登記](RMT_ORACLE_DECODE_PREREG_2026-12-14.md)：比較 zero-memory、full-memory、oracle-slot 三臂，並分開記錄 teacher-forced likelihood 與 free generation。腳本為 `scripts/probe_rmt_oracle_decode.py`。

檢查 `GatedQwenRMT` 的資料路徑後，確認現有 slot state 是固定長度投影 hidden vectors；沒有 source token IDs、有效長度及 memory-position 對應。因此原 K2 的「記憶位置映射回當初 token ID」前提目前不成立。這是實作前置缺口，不可直接加 pointer head 假裝有 token copy source。

**狀態：** harness 與 CPU helper tests 完成；XPU 模型載入／推論尚未執行，等待電腦空閒。Oracle 結果出來前，不啟動 K2／K3 訓練或模型頭實作。
