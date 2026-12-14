<!--
  FILE_PATH: docs/06-project-management/RMT_P4_EOS_DIAGNOSIS_REPORT_2026-12-14.md
  FILE_TYPE: research experiment report
  PURPOSE: P4 root-cause localization for immediate EOS under a non-empty RMT state
  STATUS: first isolation complete; deeper origin unresolved
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT P4：立即 EOS 根因診斷報告（2026-12-14）

> 計畫：`RMT_STAGE_PLAN_P4_P7_2026-12-14.md`。
> 原始結果：`data/intelligence_reports/rmt_eos_diagnosis_2026-12-14.json`。
> 只讀診斷；未修改模型、checkpoint、停止條件或歷史 JSON。

## 1. 研究問題

有 state 時，模型為何在第一個生成位置就輸出 `<|im_end|>`？

## 2. 方法

單一事實（teach → ask），4 samples，2 種輸入組裝 × 3 個讀取臂，記錄第一步 next-token 分布：

- 輸入變體：`harness`（`<|im_start|>`＋問題＋`<|im_end|>`，現行 probe）與 `chat_assistant`（含 `user\n` 與 `assistant\n` 角色標記）。
- 讀取臂：`zero_memory`、`full_memory`（帶 fact key）、`full_no_key`（同一 state、不帶 key）。
- 記錄：top-10、EOS 機率與排名、熵、state 最小值／最大值／absmax／NaN／Inf／每槽範數。

## 3. 結果

EOS 機率（`<|im_end|>`）：

| 樣本 | harness zero | harness full | harness full_no_key | chat zero | chat full | chat full_no_key |
|---|---:|---:|---:|---:|---:|---:|
| 0（巴黎） | 0.133（rank 2） | **0.750（rank 1）** | **0.817（rank 1）** | 0.000（rank 219） | **0.597（rank 1）** | **0.736（rank 1）** |
| 1（紫色） | 0.106（rank 3） | 0.006（rank 3） | 0.004（rank 15） | 0.000（rank 355） | **0.391（rank 1）** | **0.622（rank 1）** |
| 2（紅色） | 0.075（rank 3） | **0.891（rank 1）** | **0.886（rank 1）** | 0.000（rank 490） | **0.639（rank 1）** | **0.701（rank 1）** |
| 3（柏林） | 0.010（rank 7） | **0.955（rank 1）** | **0.898（rank 1）** | 0.000（rank 373） | 0.247（rank 2） | **0.772（rank 1）** |

- 有 state 時熵大幅下降（約 0.3–1.7；無 state 為 2–6.4）→ 分布幾乎塌縮。
- 無 state 時 EOS 從未是第一名；有 state 時 10/12 個條件是第一名（其餘 2 個仍在前 3）。
- 改變輸入組裝（補上 assistant 標記）**沒有移除**現象；不帶 fact key 也**沒有移除**（部分樣本更強）。
- 有 state 的 top-10 **從未包含 gold 值的任何 token**；第一名是 `<|im_end|>` 或 `\n`。

State 數值（全樣本）：NaN 0、Inf 0、範圍約 [-30, 29]、absmax 約 27–30；只有已寫入的那一槽非零，範數約 1,155–1,279，其餘三槽為 0。

## 4. 判讀

**根因層級：模型輸出（readout），不是輸入組裝，也不是外部停止控制。**

- 停止條件只有一個：模型自己輸出 `<|im_end|>`；`min_new_tokens=0`、沒有 stop sequences、沒有 generation config。
- 同一 state 在兩種輸入格式下都造成 EOS 塌縮，所以不是 prompt 格式造成的。
- 不帶 key 仍發生，所以不是 key channel 的單獨效果；光是 state 內容就足以驅動。
- 沒有數值異常（NaN／Inf），不能歸因於損壞的 state。

**最合理解釋（待驗證，不是定論）**：state 是在 teach 回合（結尾為「記住囉！<|im_end|>」）寫入的，讀取時模型把「回合已結束」的資訊解出來，於是下一步最可能就是回合結束符。這與「state 承載的是粗略關聯／上下文，而不是可精確解碼的值」一致，但不能區分是寫入內容、readout head 或訓練資料分布的哪一段造成。

## 5. 未解問題

1. 若 teach 不含結尾的確認與 `<|im_end|>`，EOS 偏壓是否下降？（下一個最小隔離）
2. readout head 的訓練目標是否讓「有 state → 結束」成為常態？
3. 為什麼 sample 1 的 harness/full 沒有塌縮（0.006）？是否與槽位內容、relation 或 token 長度有關？
4. 在 EOS 塌縮下，P3 的候選排序 3/8 是怎麼得來的？（候選評分是 teacher-forced，不受生成停止影響。）

## 6. 下一步（唯一 NEXT）

P4 第二隔離：同一樣本，比較「teach 完整回合」vs「teach 不含確認句」兩種 state 的第一步 EOS 機率；仍只讀、不修模型。若確認是回合結尾寫入造成，後續才討論 readout 或訓練資料的修法（P4 之後）。

## 7. P4-B：Teach 終止語義隔離（已完成）

> 程式：`scripts/diagnose_rmt_state_semantics.py`；原始資料：`data/intelligence_reports/rmt_state_semantics_2026-12-14.json`。
> 設計：同一 checkpoint、4 樣本、同 fact key／value、同寫入與讀取路徑、每組重新初始化 state。

| 組別 | Teach 結尾 |
|---|---|
| A_original | 「記住囉！」（不含最後結束符，P4 原基準） |
| A_full | 同文字，但把最後結束符餵入 |
| B_no_ack | 無確認句（序列止於 teach 回合結束符） |
| C_neutral | 「好的，我知道了。」（5 tokens，與 A 等長） |
| D_negated | 「我忘記了！」（5 tokens，語義相反） |

執行前已檢查程式：寫入的是固定的 `memory=32` 個 write-memory 位置（`hs[:, read_len+n:]`），不是輸入 token 本身，所以改變確認句長度不會破壞寫入形狀；fact key 只由 teach 主句計算，五組完全相同。

### 7.1 第一步 EOS 機率

| 樣本 | A_original | A_full | B_no_ack | C_neutral | D_negated |
|---|---:|---:|---:|---:|---:|
| 0 | 0.750 | 0.691 | 0.728 | 0.706 | 0.553 |
| 1 | 0.006 | 0.357 | 0.585 | 0.349 | 0.598 |
| 2 | 0.891 | 0.430 | 0.874 | 0.558 | 0.768 |
| 3 | 0.955 | 0.832 | 0.878 | 0.910 | 0.934 |
| 平均 | 0.651 | 0.578 | 0.766 | 0.630 | 0.713 |

- 移除確認句（B）、中性替換（C）、反義替換（D）都**沒有**讓 EOS 偏好消失；平均反而都不低於 A_full。
- 各組 state 與 A_full 的 cosine 為 0.907–0.973、L2 距離存在但方向幾乎相同 → 確認句的語義只造成很小的 state 差異。
- Gold token 在所有組別都沒有進入 top-10；gold teacher-forced logprob 全部很差（-7.4 到 -15.1）。

### 7.2 確定性檢查

XPU 重複執行**不是 bitwise 相同**：A_full 樣本 0 的 EOS 機率 0.6909654 vs 0.6909646（差約 1e-6），state 也不同。之後只能宣稱數量級一致，不能宣稱逐位一致。

### 7.3 判讀

確認句的**語義與長度都不是原因**。所有變體仍然保留至少一個回合結束符，所以還不能完全排除「回合邊界」；但方向一致指向 readout 退化（假說 C）。下一個隔離（P4-C）直接測內容獨立性與量級劑量反應。

## 8. P4-C：State 內容與量級隔離（已完成）

> 程式：`scripts/diagnose_rmt_state_content.py`；原始資料：`data/intelligence_reports/rmt_state_content_2026-12-14.json`。
> 同一樣本、同一 ask 前綴與 fact key；只改變讀取時的 state。縮放是讀取輸入的操作，不是修改模型。

### 8.1 第一步 EOS 機率

| 樣本 | fact×1 | ×0.5 | ×0.25 | ×0.1 | wrong_fact | neutral_key | zero |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | 0.691 | 0.687 | 0.536 | 0.716 | 0.791 | 0.748 | 0.133 |
| 1 | 0.430 | 0.174 | 0.272 | 0.163 | 0.330 | 0.625 | 0.075 |
| 2 | 0.916 | 0.461 | 0.107 | 0.069 | 0.049 | 0.093 | 0.000 |
| 3 | 0.464 | 0.030 | 0.233 | 0.576 | 0.311 | 0.736 | 0.118 |
| 平均 | 0.625 | 0.338 | 0.287 | 0.381 | 0.370 | 0.551 | 0.082 |

（wrong_fact＝教別的事實；neutral_key＝教中性句但寫入時帶同一 ask key。）

### 8.2 觀察

1. **沒有單調劑量反應**：×0.1（norm 約 107–132）的平均 EOS 仍為 0.381，且樣本 0、3 反而比 ×0.25 高（樣本 3 是 U 形）。不能說「訊號越強越容易 EOS」。
2. **不是特定事實內容**：錯誤事實（0.370）與中性文字（0.551）都遠高於零 state（0.082）。寫入的內容不需要是正確事實，也能提高 EOS。
3. **零 state 基準**：EOS 0–13%，與 P4 一致。
4. Gold token 在所有條件都沒有進入 top-10；gold logprob 全部很差。
5. 樣本間變異很大（同一條件 0.05–0.92），顯示 EOS 偏壓取決於 state 與 ask 上下文的交互作用，不是單一因素。

### 8.3 判讀

- 確認句語義、文字長度、state 量級、事實內容都**不是**充分解釋。
- 最受支持的假說是 **C：readout 退化**——非空 state 經由讀取路徑就能把首 token 推向回合結束，與 state 是否含正確事實無關。
- 仍不能完全排除 A／B：wrong_fact 與 neutral_key 的寫入仍含回合結束符。要完全分離，需要無回合標記的寫入或 readout head 的直接檢查（P4-D）。
- **未解的核心問題**：readout 為何把「有 state」映射成「回合結束」？這需要檢查 readout head 的訓練目標與訓練資料分布，不是再增加生成實驗。

### 8.4 P4 結論（可回答的部分）

立即 EOS 已定位在**模型輸出（readout）層**，不是輸入組裝或停止控制；且不是由確認句或正確事實內容驅動。下一步是 P4-D（readout 與 Gold token 分布）或直接進 P5 修復控制臂；不得先修改模型或訓練參數。

## 9. P4-D：Readout 機制與訓練證據審計（已完成）

> 只讀架構、訓練程式、語料、checkpoint 與既有 logits。沒有訓練、沒有修改模型。

### 9.1 用詞修正（先於結論）

先前寫「readout head 退化」過於精確。實際證明的是：

**非空 state 經過現行讀取路徑後，會使首 token 分布偏向 EOS。**

這不等於 readout head 本身有缺陷（見 9.2：本 probe 根本沒有 readout head）。

### 9.2 第一部分：程式與架構追蹤

- 首 token logits 完全由 base 的 LM head 產生：`logits = lm_head(hs[:, read_len : read_len+n, :])`。
- 輸入序列是 `[read_mem（slots×32 位置）, 輸入 token embeddings, write_mem（32 位置）]`；`read_mem` 是 state 經 slot 組合與 `mem_gate`（sigmoid 純量）縮放後接在最前面。
- state 影響首 token 的方式是 **self-attention 讀取 read_mem**，改變讀取位置的隱藏狀態；讀路徑沒有額外正規化、遮罩或殘差注入。
- `readout_head` 是另一個可選分支（`logits += sigmoid(readout_gate) · lm_head(ctx)`）；**probe 建模型時沒有啟用**（預設 False）。
- Adapter 的 state_dict 只有 `mem_readout.*`、`mem_gate.*` 等舊 QwenRMT 參數，**完全沒有 `readout_q`、`readout_k`、`readout_gate`**。

### 9.3 第二部分：訓練資料與目標審計

可由程式與語料直接確認：

| 項目 | 事實 |
|---|---|
| 損失目標 | 答案 span 的 cross-entropy，答案 = assistant tokens **＋ EOS** → 目標包含 EOS |
| state 出現比例 | 每個 session 第 1 回合 state=None，第 2–4 回合有 state（session 上限 4） |
| 語料 | 5,000 sessions，全部 ≥2 回合；1,719 個 ≥4 回合 |
| 答案 | 前 4 回合共 15,074 個答案，**0 個空答案**；平均 1,420 字元（中位 1,270） |
| 截斷 | 13,447/15,074 超過 128-token 上限 → 訓練時是**截斷答案後接 EOS** |
| Checkpoint metadata | 只有 memory=32、slots=4；無資料版本、seed、empty_init、CLI、commit、訓練紀錄 |

**不可追溯的部分**：`data/models/angela_key_channel/` 內只有 adapter.pt 與 tokenizer 檔。這顆 adapter 不是 `--readout-head` 那次訓練的產物（沒有對應參數），但究竟來自哪一次訓練、哪一份資料快照，**無法從檔案判定**。依指示標記為不可追溯，不補猜。

### 9.4 第三部分：輸出分布診斷（既有 JSON）

`logit_eos`／`logit_max` 在零 state 與非空 state 的差：

| 樣本 | ΔEOS logit | Δmax logit | 判讀 |
|---|---:|---:|---|
| 0 | +1.96 | +0.37 | EOS 特定上升 |
| 1 | -5.41 | -2.10 | 例外（此樣本 EOS 未塌縮） |
| 2 | +1.44 | -0.86 | EOS 上升且最大值下降 |
| 3 | +9.87 | +6.77 | EOS 上升幅度大於整體 |

- 多數樣本是 **EOS logit 特定上升**，不只是整體 logit 縮放；樣本 1 例外。
- **Gold token logit：未記錄 → 無資料**（不事後補造）。
- **中間層輸出：模型有 `output_hidden_states`，但尚未記錄 → 無資料**。

### 9.5 第四部分：因果判斷分類

| 分類 | 內容 |
|---|---|
| 已定位 | 首 token 分布由 base LM head 產生；非空 state 經讀取路徑會提高 EOS logit（多數樣本） |
| 高度懷疑 | state 經 attention 使讀取位置隱藏狀態落入 lm_head 偏 EOS 的區域；與「訓練目標含 EOS、答案幾乎都是長文截斷後接 EOS」一致 |
| 尚無資料 | 異常從哪個中間層開始；gold token logit 的變化；正確 vs 錯誤 state 的隱藏狀態差異 |
| 無法判定 | 這顆 adapter 的實際訓練 run 與資料版本（checkpoint 無紀錄） |

### 9.6 P4-D 裁決與停止條件

- Readout 機制本身**沒有**發現額外投影或遮罩異常；state 是經由 base attention 影響輸出。
- 因為 adapter 訓練來源不可追溯，依指示**停止追查**，將此列為歷史研究限制，轉入 P5。
- 不得根據程式碼猜測訓練時發生了什麼；不得為了補齊報告而假設不存在的訓練資訊。

## 10. P4 正式結論（結案）

> 在現行 RMT probe 中，State 經由前置 memory slots 與 self-attention 影響讀取位置的隱藏狀態，最終由 base LM head 產生首 token logits。非空 State 在已測樣本中普遍提高 EOS logit，造成首 token 分布偏向回合結束。異常已定位至 State-conditioned hidden representation 與 base LM head 的交互作用，但具體起因尚未確定。

保留三個界線：

1. 已定位路徑，不等於已定位根因。
2. 訓練語料的長文截斷與 EOS 分布是值得懷疑的背景因素，不是已證明的直接原因。
3. Adapter 的訓練來源不可追溯，不能把已知語料統計直接歸因到這顆 adapter。

保留的歷史發現：訓練資料中第 1 回合無 State、第 2–4 回合有 State，State 存在與回合位置可能相關。未來若重建訓練，必須避免這個混淆。

P4 結案，不再追查此 adapter 的訓練來源；下一階段為 P5。

## 11. 數值與行為機制界線檢查（P5-E 前置，2026-12-14）

> 程式：`scripts/diagnose_rmt_numeric_boundary.py`；原始資料：`data/intelligence_reports/rmt_numeric_boundary_2026-12-14.json`。
> 單一固定樣本（巴黎、slot 0）、同一 checkpoint、fp32；只讀。

### 11.1 五項檢查結果

| 檢查 | 結果 |
|---|---|
| 同一 state、XPU 重複計算 | max abs logit diff **7.9e-5**、mean 1.4e-5；EOS logit 23.5336 vs 23.5336；argmax 相同 |
| 同一 state、CPU vs XPU | max abs diff **6.1e-5**、mean 1.0e-5；EOS 機率 **0.75007 vs 0.75008**；兩邊 argmax 都是 `<\|im_end\|>` |
| 固定表示、lm_head 反應（逐層 logit lens） | 重建與 forward 一致（max diff 6.8e-5）；EOS logit 在 zero 與 full 兩條件下都從第 21 層左右才快速上升，第 27→28 層才由 rank 約一萬變成 1–2；state 造成的差異只在最後層（+1.96）把 rank 2 推成 1 |
| 同一內容、不同槽位位置（cyclic roll） | shift 0/1/2/3 → EOS 機率 **0.750 / 0.611 / 0.354 / 0.0000139**；shift 3 時 argmax 是 gold「巴黎」 |
| State 有無、完整 logits | 詞表 151,936 個 token：48,810 上升、103,126 下降；平均 Δlogit -1.40、中位 -1.48；EOS Δ=+1.96（第 85.7 百分位） |

### 11.2 分層結論

- **數值層（已證實）**：XPU 非逐位確定，誤差約 1e-4；CPU 與 XPU 在同等誤差內一致。**EOS 偏好在 CPU 上完整重現**，不是硬體計算路徑造成的。
- **輸出行為層（已證實於現行條件）**：非空 state 使多數 token logits 被壓低（平均 -1.4），同時 EOS 上升（+1.96，前 15%）；最終 EOS 成為 argmax。位置效應很大：同一內容放在 slot 3 時 EOS 幾乎消失，gold 成為 argmax。
- **學習機制層（未證實）**：模型只是讓 EOS logit 成為最大；沒有證據顯示它「理解任務已完成」。訓練目標含 EOS 與答案截斷是背景假設，不是已證明的原因；adapter 訓練來源不可追溯。

### 11.3 不得寫成的結論

- 不得寫「顯卡算錯造成 EOS」：數值誤差比 EOS 機率變化小 3–4 個數量級，且 CPU 重現。
- 不得寫「模型學會判斷任務完成」：只觀察到結束符偏好。
- 不得把 slot 0 的結果當一般多槽結論：位置效應已顯示很強。

### 11.4 對 P5-E 的意義

P5-E 預註冊保持鎖定、未修改。位置效應是新的限制：P5-E 的目標固定在 slot 0，結論只適用於該位置。建議照原預註冊執行 P5-E，另行為「位置平衡」實驗另行預註冊。
