<!--
  FILE_PATH: docs/06-project-management/RMT_P5F_POSITION_PREREG_2026-12-14.md
  FILE_TYPE: research preregistration
  PURPOSE: position-balanced single-fact experiment (slot position x content)
  STATUS: frozen before implementation/execution
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT P5-F 位置平衡預註冊（2026-12-14）

> 依據 `RMT_POSITION_AUDIT_AND_LITERATURE_2026-12-14.md`。與 P5-E 分開：P5-E 固定 slot 0，本實驗專門回答位置效應。P5-E 預註冊不修改。

## 1. 研究問題

1. 目標事實的可辨識性是否隨槽位位置改變？
2. 是否存在內容 × 位置交互作用（同一事實換位置，結果是否跟著改變）？
3. 位置效應是「純位置排列」造成，還是「寫入順序」造成？

## 2. 固定條件

| 項目 | 值 |
|---|---|
| Checkpoint／base | 同前（SHA-256 寫入 manifest），不重新初始化任何權重 |
| memory／slots | 32／4 |
| slot rule／key channel | round_robin／true |
| read_address／hard_read | false／false |
| empty_init | zeros |
| seed | 20261214 |
| samples | 8 個獨立 fact/session（每個樣本：1 個目標事實＋3 個干擾事實） |
| 候選集合 | 目標 relation 的 5 個值（固定順序） |
| 問題 token 位置 | 不變：read block 固定 128 位置，問題永遠從 128 開始 |
| position IDs | 不顯式傳入（base 預設 arange），所有條件相同 |

## 3. 操弄（兩種，互相對照）

### 3.1 寫入順序輪換（主要）

對每個位置 p ∈ {0,1,2,3}：以固定規則安排 4 個事實的寫入順序，使**目標事實落在 slot p**。每個 p 都重新初始化 state 與 slot metadata。

限制：寫入時 state 會參與讀取，所以寫入順序可能改變各槽實際內容。這是本操弄的已知混淆，照實記錄（每槽內容雜湊）。

### 3.2 讀取時純排列（交叉檢查）

只用 p=0 的那份 state，在讀取時對槽位做 cyclic roll（r ∈ {0,1,2,3}）。內容完全相同、只改位置排列；用來分離「位置」與「寫入順序」。

### 3.3 對照

- `distractors_only`：4 個干擾事實（無目標），作為位置增益的基準。
- 每樣本另記 `zero` state。

## 4. 指標（固定）

每條件：gold mean logprob、gold rank、MRR、top-1、第一步 EOS 機率、非零槽數、state norm。

主要分析：

- 目標增益 = LP(目標在位置 p) − LP(distractors_only)。
- 位置效應：p=0..3 的增益差、rank 差、EOS 機率差。
- 純排列 vs 寫入順序：同一內容在不同操弄下的差異。
- 樣本層級完整列出，不只平均。

## 5. 判讀規則（先固定）

- 若四位置都維持正增益且 rank 穩定：位置不是主要瓶頸。
- 若只有特定位置有增益、且 roll 也重現：是位置效應，不是寫入順序。
- 若寫入順序與 roll 不一致：內容在寫入時已被改變（記錄內容雜湊為證）。
- 若 EOS 下降但 gold 沒有隨目標事實移動：不得解讀為記憶能力。
- 所有結果 n=8，只作描述性結論。

## 6. 停止條件

- 目標槽位與預定 p 不符 → 該樣本無效。
- 空輸出比例使任何「生成」指標不可用 → 只報排序／EOS，不報生成。
- 裝置錯誤或非有限 logits → 停止並保存。

## 7. 輸出

`data/intelligence_reports/rmt_p5f_position_2026-12-14.json`（不覆寫歷史）。自由生成不在本實驗（已知 EOS 塌縮），EOS 機率取自第一步分布。
