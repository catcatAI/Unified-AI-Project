<!--
  FILE_PATH: docs/06-project-management/plans/RMT_ADDRESSING_NONLINEAR_PREREG_2026-12-10.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 非線性投影＋更多 session 能否把 RMT addressing 拉過門檻
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-10
  AUDIENCE: developers, agents
-->

# 預登記：RMT addressing 的非線性投影（2026-12-10）

> 接續 `RMT_ADDRESSING_PROJECTION_PREREG_2026-12-10.md` 的停損結論：線性 rank-16
> 投影把查詢 0.442→0.717、重述 0.575→0.833，但未過 0.75／0.90。本檔在跑之前寫定，
> 門檻沿用同一組，**不因上一輪接近而放寬**。

## 1. 問題

線性投影不足，是因為「模型不夠非線性」，還是「30 個 session 的估計變異太大」？

## 2. 設計

- 資料：同一 adapter／seed，**60 sessions**（前 30 與上一輪逐位元相同，RNG 序列決定性）。
- 切分：LOSO（60 折）。
- 臂（全部同一個訓練預算與正則化）：

| 臂 | 映射 |
| --- | --- |
| identity | 無 |
| linear | `P = I + ABᵀ`，rank 16（上一輪的勝者，作基線） |
| MLP-256 | `2-layer MLP(d→256→d)`，GELU，殘差 `x + f(x)` |
| MLP-64 | 同上，hidden 64 |

- 損失：symmetric InfoNCE（溫度 0.1），同一 session 的 4 個事實互為負例。
- 優化：Adam lr 1e-3、weight decay 1e-2、400 步、全批次；固定 seed。
- 初始化：最後一層零初始化（殘差從恆等開始），避免死梯度。

## 3. 判準（與前兩份 prereg 相同）

- 重述 top-1 ≥ 0.90
- 跨事實平均 cos ≤ 0.50
- 查詢 top-1 ≥ 0.75

成功＝某一臂三條全過。部分＝查詢 ≥ 0.75 但另一條不過。失敗＝查詢 < 0.75。

## 4. 對照與防作弊

- shuffle 標籤對照（同上一輪）：≥ 0.50 則該臂作廢。
- 不以 held-out 結果選超參；四個臂全部照實記，包含 identity。
- 60 sessions 與 30 sessions 的結果並列，用來看變異，不是挑好看的。

## 5. 停損

- 若 MLP 臂的查詢 < 線性臂：記為「非線性沒有幫助」，停止此路線。
- 若 MLP 臂 ≥ 0.75 但重述 < 0.90：部分成立，下一步是寫入端正則化，另立任務。
- 若 MLP 臂三條全過：進 stage 2（內容定址＋命中覆寫），但仍不宣稱智能。

## 6. 結果（2026-12-10，跑完照實記）

報告：`data/intelligence_reports/rmt_addressing_nonlinear.json`（LOSO，60 sessions ×
4 facts，rank 16，400 步，CPU，669 秒）。shuffle 對照另存
`/tmp/opencode/rmt_addressing_nonlinear_shuffle.json`（同一腳本 `--mlp-shuffle`）。

| 臂 | 重述 | 查詢 | 跨事實 cos | 三條全過 |
| --- | --- | --- | --- | --- |
| identity | 0.542 | 0.404 | 0.108 | 否 |
| H1 查詢端中心化 | 0.542 | 0.517 | 0.108 | 否 |
| H2 白化 16／64／256 | 0.542 | 0.438／0.354／0.342 | 0.108 | 否 |
| H3 線性 | 0.863 | 0.792 | −0.004 | 否 |
| H3 shuffle | 0.454 | 0.342 | −0.010 | 對照 |
| MLP-64 | 0.892 | 0.846 | −0.008 | 否（重述差 0.008） |
| MLP-64 shuffle | 0.400 | 0.412 | 0.002 | 對照 |
| **MLP-256** | **0.900** | **0.825** | **−0.003** | **是** |
| MLP-256 shuffle | 0.458 | 0.342 | 0.008 | 對照（< 0.50，不作廢） |

**判定：MLP-256 依登記規則通過，但不穩健。** 三條門檻都成立（重述剛好
0.900 = 216/240），且 shuffle 對照沒有跟著上升（查詢 0.342），所以不是靠
session 內泄漏。

**Bootstrap（10,000 次，重抽 60 個 session；同日補跑）**：

| 臂 | 重述 95% 區間 | 查詢 95% 區間 |
| --- | --- | --- |
| H3 線性 | [0.821, 0.900] | [0.746, 0.838] |
| MLP-64 | [0.854, 0.925] | [0.800, 0.888] |
| **MLP-256** | **[0.871, 0.929]** | **[0.783, 0.863]** |

MLP-256 的**查詢**下界 0.783 > 0.75（穩健）；**重述**下界 0.871 < 0.90
（不穩健）——點估計剛好壓線，換一批 session 就可能不過。線性臂的查詢下界 0.746
也剛好低於 0.75。

照實記的限制：

- **重述剛好壓線**：216/240；少一題就不過。每個 session 只有 4 題，變異很大
  （查詢 per-session 0.5–1.0）。
- 與 30 sessions 的線性結果（0.833／0.717）相比，增加 session 數也讓線性臂變好
  （0.863／0.792）——一部分「非線性贏」可能只是樣本變多。
- 這是**凍結表徵上的讀出投影**，不是模型能力：它證明資訊在 hidden states 裡可被
  非線性讀出，不證明模型會用、也不改變核心分。
- entity／attribute 池有限，held-out session 可能與訓練 session 共用 entity；
  對「全新 entity」的泛化沒有量。

**下一步（不自動做）**：bootstrap 顯示重述不穩健，所以先改善寫入端不變性
（更強的 w1–w2 正例、更多 session），再談把 key 接進 adapter 重訓；查詢端已穩健
（下界 0.783 > 0.75），是唯一值得投入的部分。
