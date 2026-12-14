<!--
  FILE_PATH: docs/06-project-management/RMT_FACTOR_TABLE_2026-12-13.md
  FILE_TYPE: documentation (factor synthesis)
  PURPOSE: 把 2026-12-10~13 的所有方案（含排除的）拆成因子與強度，列表、計算、選方案
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# RMT 因子與強度總表（2026-12-13）

> 目的：不再把「方案」當成一堆不可比的數字，而是拆成**因子 × 強度**。
> 這是一張粗篩表：同一 lineage 內可加性最高，跨 lineage 只能當假設。
> 三類對外分數不變：**core 0.00／adapted 4.94／system 6.41**。

## 1. 方法

- **因子（factor）**：一個可以獨立開關的機制（寫入規則、讀取選擇、訓練目標、key 來源、容量來源）。
- **強度（strength）**：與**同一 lineage 的對照**比較，Δ 以百分點（pp）計：
  - **強**：|Δ| ≥ 20pp
  - **中**：10pp ≤ |Δ| < 20pp
  - **弱**：|Δ| < 10pp
- **lineage**：起點 adapter 相同的一組實驗。跨 lineage 的數字不可直接相加，因為起點能力不同（例如 read-address lineage 的 R1 是 14，基線是 27）。
- 每個數字都有報告檔；本表只彙整，不重新宣稱。

## 2. 方案 → 因子分解

| 方案（實驗） | lineage | 因子 | 等級 |
| --- | --- | --- | --- |
| 基線 | round-robin | A 寫入規則、B 讀取、C 目標、D key、E 容量 | A1、B0、C0、D0、E0 |
| 唯讀提問 | 基線 | B 讀取副作用 | B0＋read-only |
| content key | 基線 | D key | D2 |
| 位置重排 | 基線 | B 讀取順序 | B4 |
| 只讀最新 | 基線 | B 選擇 | B3 |
| masked-read 訓練 | 基線 | C 目標（部分讀取） | C3 |
| 時態槽＋FIFO | 基線 | A 寫入＋標籤 | A3 |
| 兩層記憶 | 基線 | E 容量 | E1 |
| 兩層＋去重 | 基線 | E1＋版本過濾 | E1＋t |
| 2×2 因子（hot×去重） | 基線 | E1 的兩個細節 | 跑中 |
| read-address 500／1500 | read-address | B 選擇（可訓練） | B1 |
| hard read | read-address | B 選擇（one-hot） | B2 |
| aux(bank) | read-address v3 | C 目標 | C1 |
| aux(write) | read-address v3 | C 目標 | C2 |
| version 進位址 | 基線 | B 選擇＋A 版本 | B5 |
| 非線性投影 | addressing | B 讀出（離線） | B6 |

## 3. 因子 × 強度總表（核心）

Δ 相對於該 lineage 的對照；`-` 表示未量測。**粗體**是強因子。

| # | 因子 | 等級／強度 | lineage 對照 | R1 | R4 | CORR | Δ 摘要 | 判定 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | 非衰減分槽寫入 | **強 +** | sweet 單槽 | 27 | 25 | 1 | R4 6→25（+63pp）、R1 −3 | 保留（基線） |
| A2 | 相似度命中覆寫 | **強 −** | A1 | 29 | 3 | 5 | R4 −73pp | 排除 |
| A3 | 容器內時態＋FIFO | **強 −** | A1 | 26 | 4 | 4 | R4 −70pp | 排除（推論期） |
| A4 | 兩層記憶（hot2＋取回） | 中 ± | A1 | 27 | 22 | 2 | R4 −10pp、R6 +10pp、CORR +3 | 保留（候選） |
| A5 | 版本去重（store 內） | 弱 0 | A4 | 27 | 22 | 1 | 0 | 無效 |
| A6 | hot=1 | 弱 0 | A4 | 29 | 23 | 2 | R1 +7pp、R4 +3pp、CORR 0 | 無改善 |
| A7 | hot=1＋去重 hot | 中 ±（交互作用） | A4 | 29 | 23 | 5 | CORR +10pp、R2 −63pp、neither 21/30 | 有作用但未達標 |
| B0 | 完整混合讀取 | **強 +（必要）** | 任何遮罩 | 27 | 25 | 1 | 遮罩後全崩 | 保留（不可動） |
| B1 | 可訓練軟權重 | **強 +** | 歷史 slots4（R1 0） | 14 | 7 | 4 | R1 +47pp | 保留（唯讀出） |
| B2 | 硬 top-1 | **強 −** | B1 | 5 | 4 | 0 | R1 −30pp、CORR −13pp | 排除 |
| B3 | 只讀最新 | **強 −** | A1 | 7 | 2 | 0 | R1 −67pp | 排除 |
| B4 | 位置重排 | 弱 0 | A1 | 27 | 25 | 2 | 0 | 無效 |
| B5 | 版本進位址 key | **強 −**（R4） | A1 | 12 | 4 | 4 | R4 −70pp、舊值 −47pp | 排除 |
| B6 | 非線性讀出投影 | **強 +**（查詢） | identity | — | — | — | 查詢 +42pp、重述 +36pp | 保留（診斷） |
| C1 | aux 重建 bank | **強 +**（R1） | B1 1500 | 29 | 5 | 3 | R1 +50pp、R4 −7pp | 只留單筆 |
| C2 | aux 重建 write | **強 −**（R1） | B1 1500 | 6 | 8 | 6 | R1 −27pp、CORR +7pp | 只留多筆／更正 |
| C3 | slot dropout | **強 −**（R4） | A1 | 21 | 12 | 6 | R4 −43pp、CORR +17pp | 換邊 |
| D0 | hidden mean key | 不可辨識 | — | — | — | — | 更正 vs 無關 cos 0.928／0.933（gap −0.005） | 不可用作身分 |
| D1 | MLP key | 不可辨識 | — | — | — | — | 0.923／0.922（gap +0.001） | 不可用作身分 |
| D2 | content key | 弱 0 | A1 | 27 | 25 | 1 | 逐位元相同 | 無效 |
| E0 | 4 slot 內容量 | 基線 | — | 27 | 25 | 1 | — | 基線 |
| E1 | 外部 store 容量 | 中 ± | A1 | 27 | 22 | 2 | R4 −10pp、R6 +10pp | 候選 |

## 4. 被排除的方案與它們的因子判定

| 被排除的方案 | 抽出的因子 | 為什麼排除 |
| --- | --- | --- |
| 從 0 訓練 SNN／小模型 | 模型規模、預訓練資料量 | 需 10¹¹–10¹² token；本地規模差 3–4 個數量級（`CORE_MODEL_SYNTHESIS`） |
| LRT 最小版 | 潛在狀態重用 | 1M 參數＋300 步不足；文獻用預訓練規模 |
| 人格／fact 存在固定槽 | 狀態可讀性 | 人格 0/8、fact R4 6/30 |
| 衰減所有 key 的寫入 | A 寫入規則 | 容量 0（state_lab） |
| additive rebind | A 寫入規則 | 0.516–0.561 ≈ 丟硬幣 |
| 相似度命中覆寫 | A2 | R4 −22pp（本表） |
| 硬 one-hot 讀取 | B2 | R1 −9pp、CORR −4pp |
| 只讀最新 | B3 | R1 −20pp |

## 5. 衝突結構（這才是取捨的本體）

| 想要 | 可用的因子 | 但同時發生 | 淨結果 |
| --- | --- | --- | --- |
| CORR ↑ | A2（+13）、C3（+17）、B5（+10）、C2（+7） | A2 R4 −73、C3 R4 −43、B5 R4 −70、C2 R1 −27 | 每條都是換邊 |
| R1 ↑ | C1（+50）、B1（+47） | C1 R4 −7（同 lineage）；B1 R4 +20（對歷史） | C1 小代價、B1 是正向 |
| R4 ↑ | A1（+63） | CORR 停在 1 | 基線 |

**觀察：在這張表裡，CORR 與 R4／R1 是負相關的。**沒有單一因子（或表中任何組合的線性相加）能同時把兩者往上推。這不是「方案太多難以取捨」，而是因子空間在這個讀出下是退化的。

## 6. 組合計算

**目標（先定）：** 在 `R1 ≥ 24`、`R4 ≥ 20` 的約束下最大化 CORR。

線性粗篩（同 lineage 才可加）：

- 起點 A1：R1 27、R4 25、CORR 1。
- 加 A4（兩層）：R1 0、R4 −3、CORR +1 → 27／22／2。
- 再加 A5（去重）：CORR −1 → 27／22／1（實測）。
- 若 A6（hot=1）：預測 R4 −4 至 −10、CORR +0 至 +4 → 24–28／12–18／2–5。
- 若 A7（hot=1＋去重 hot）：預測 CORR +4 至 +10 → 24–28／10–18／6–11。
- 加 C3（dropout）：R4 −13 → 若從 A4 起算 R4 ≈ 9，違反 R4 ≥ 20。
- 加 C2（aux(write)）：R1 −8 → 若從 A7 起算 R1 ≈ 16–20，違反 R1 ≥ 24。

**2×2 實測（R1／R4／CORR；CORR 的舊值／新值／都沒有）**：

| hot | 去重 hot | R1 | R4 | R6 | CORR | 舊／新／無 |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | 關 | 27 | 22 | 13 | 2 | 25／2／3 |
| 2 | 開 | 27 | 22 | 12 | 1 | 26／1／3 |
| 1 | 關 | 29 | 23 | 15 | 2 | 24／2／4 |
| 1 | 開 | 29 | 23 | 15 | **5** | **4／5／21** |

**在 R1 ≥ 24、R4 ≥ 20 的約束下，最佳可行組合：**

| 排序 | 組合 | 實測 R1／R4／CORR | 問題 |
| --- | --- | --- | --- |
| 1 | A7（兩層、hot=1、去重 hot） | 29／23／5 | CORR 仍 < 8；R2 只剩 7 |
| 2 | A6／A4 | 29／23／2 或 27／22／2 | CORR ≈ 基線 |
| 3 | A1（基線） | 27／25／1 | 最均衡 |

**沒有任何格子達到 CORR ≥ 8 且 R4 ≥ 20。** 粗篩的結論成立，但最佳方案的 CORR 仍不足以稱為「更正修好」。

## 7. 路線預測：驗證

| # | 預測 | 實測 | 判定 |
| --- | --- | --- | --- |
| 1 | A7 CORR 比 A4 高 4–9pp | +10pp（2→5） | **方向對，略高於區間** |
| 2 | A6 R4 低於 A4 | 23 vs 22 | **錯（略高）** |
| 3 | A7 R4 < 20 | 23 | **錯** |
| 4 | 最終選 A4 或 A1 | A7 在約束下 CORR 最高（5） | **錯** |

**哪做錯了？**

1. **我把 R4 想得太脆**：hot=1 沒有讓多筆崩掉（23），因為 3 個 retrieval slot 補回了容量。這是好消息，但不在我的預測裡。
2. **去重對「同一模板、不同實體」過度過濾**：Jaccard 0.8 把只是句型相同的不同事實也當成版本，所以 R2 從 26 掉到 7、CORR 的「都沒有」衝到 21。標籤判斷用的是字面重疊，不是身分。
3. **最根本的**：A7 把舊值從 28 壓到 4，證明版本過濾有效；但新值只答對 5，其餘 21 是「兩者都沒有」。**競爭移除之後剩下的是解碼失敗**，不是版本選擇失敗。這與所有單槽實驗一致。

因此重組方案 A7 **沒有優於分解前的基線**（R2 7、CORR 5、R4 23 vs 27/1/25），不能採用；它只證明「版本過濾有效、解碼才是瓶頸」。

## 8. 2026-12-14 Oracle decode 診斷（連結）

報告：`RMT_ORACLE_DECODE_REPORT_2026-12-14.md`
（JSON：`data/intelligence_reports/rmt_oracle_decode_2026-12-14.json`）。

adapter `angela_key_channel`、8 samples × 4 facts、三臂：

| 臂 | Free generation 命中 | Teacher-forced mean logprob |
| --- | --- | --- |
| zero_memory | 1/32 | −11.25 |
| full_memory | 3/32 | −5.17 |
| oracle_slot | 2/32 | −5.08 |

判讀：oracle ≈ full > zero 只出現在 teacher-forced；oracle 仍幾乎不能生成。
→ slot 選擇／干擾不是此層瓶頸，生成／解碼才是。
**這不是 K1 通過，也不是 RMT 記憶研究成功。**

## 9. 更新紀錄

- 2026-12-13：初版；A6／A7 跑中。
- 2026-12-13：2×2 完成並填入；路線預測 1 對、3 錯，錯誤原因已寫在 §7。
  最終選擇：**A1 基線**（最均衡）；A7 只作「版本過濾有效、解碼失敗」的診斷，不採用。
- 2026-12-14：新增 [RMT 實驗準備與執行計畫](RMT_EXPERIMENT_READY_2026-12-14.md)：修正 K1 評估漏傳 key，整理電腦空閒後的重現順序；本次未啟動訓練。

- 2026-12-14：版本契約 probe 完成（120 題／臂）：resolved current hit 47/120，判定部分成立；瓶頸收斂到值端解碼。XPU 環境已由隔離 venv 在 Arc B570 上重新驗證；下一步改為單一事實 Oracle 解碼診斷。詳見 [實驗就緒計畫](RMT_EXPERIMENT_READY_2026-12-14.md)。
- 2026-12-14：新增 [Oracle 解碼預登記](plans/RMT_ORACLE_DECODE_PREREG_2026-12-14.md) 與 `scripts/probe_rmt_oracle_decode.py`；只完成 CPU helper tests，尚未載入模型或使用 XPU。確認現有 state 沒有 token-ID 對齊，Copy Head 暫緩。
- Oracle probe 已有 zero-memory／full-memory／oracle-slot 三臂，teacher-forced 與 free-generation 分開；先做 8×4 小型診斷，不做訓練。等待電腦空閒與使用者允許。


## 10. 根因診斷與實驗排程（2026-12-14）

新增 [RMT 根因診斷與實驗排程](RMT_ROOT_CAUSE_AND_EXPERIMENT_SCHEDULE_2026-12-14.md)，將後續工作改為 P0→P1→P2→P3→P4/P5 的依賴式排程，而非每次通知才啟動單一實驗。

目前優先級：
- P0：舊 K2 readout 訓練程序 PID 292520 仍以約 100% CPU 執行；可用 RAM 約 3.5 GiB、swap 壓力仍高。禁止啟動新 XPU 工作。
- P1：修正 Oracle probe 的實驗條件與指標。已要求明確指定 empty_init，並拆分 value-token 與 EOS likelihood、保存 exact／空輸出／停止原因。
- P2：P0、P1 完成且資源 gate 通過後，才以同一 Adapter 做 empty_init=mem vs zeros 的 matched A/B。
- P3：再分離單事實候選值可辨識性與 free-generation 能力。

CPU-only 驗證：tests/ai/test_qwen_rmt_slot_write.py 為 34 passed、1 xfailed；py_compile、CLI help、git diff --check 通過。沒有啟動模型載入、XPU 推論或訓練。
