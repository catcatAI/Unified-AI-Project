# 記錄層召回選擇性修正（GARDEN `_retrieval_targets`）

- 日期：2026-12-05
- 範圍：`apps/backend/src/ai/garden/garden_engine.py::_retrieval_targets`
- 依據：`docs/06-project-management/LEARNING_CAUSAL_DIAGNOSIS_RESULTS.md`（Phase
  3–5 凍結協議）
- 測試：`tests/ai/garden/test_recall_selectivity.py`

## 1. 症狀（`OBSERVED`）

凍結協議（`scripts/run_learning_causal_protocol.py`，5 seeds × 3
facts）量到：教了三個事實之後， **與教學無關的問題也會把三個物件一起吐出來**。

| 問題                                         | 修正前答案                                         |
| -------------------------------------------- | -------------------------------------------------- |
| `Zephyria 的首都是哪裡？`（未教主詞）        | `的首都是 哪裡 問號 osmira。 kestrel。 orrin。`    |
| `Vantrel 的語言是什麼？`（同主詞、不同關係） | `vantrel 的語言是 什麼 osmira。 kestrel。 orrin。` |

控制題與干擾題各 15/15 洩漏（`leaks`
分類）。這不是「記錯」，是**把重疊到的記錄全部合併輸出**。

## 2. 根因（`OBSERVED` 行為 + `INFERRED` 機制）

`_retrieval_targets` 的候選來自 `_learned_index`
的反向索引，但錄取條件只有「有重疊」，再用 `overlap / len(in_set)`
當權重；**沒有任何門檻要求重疊足以識別該記錄**。因此：

- 只共用通用概念（關係助詞、`r2` 之類）的問題，仍然會讓多筆記錄同時入選，輸出被
  `acc` 合併；
- 單一記錄的 store 更嚴重：所有概念都只屬於那筆記錄，任何部分重疊都會入選。

## 3. 修正

兩層，都是「哪些記錄有資格回答」，輸出强度計算維持原樣，decode
gate／分類器／教學語意未動：

**(a) 記錄身分（第一優先）**：教學時 `learn_from_interaction`
把這次學習實際長出的概念（`new_keys`）傳給 `_record_learned`，存成
`_learned_identifying`＝（`new_keys` ∩ 記錄輸入概念）− 目標概念。

- 目標側必須扣掉：答案的 token 也在敘述裡，若算進身分，任何問句都不會含它。
- 查詢必須包含**全部**識別概念才可召回；這在單一記錄時仍然有效，因為身分來自那筆記錄自己，不靠跨記錄統計。
- 身分隨 checkpoint 存檔／還原（`learned_identifying`），與 `learned_recall`
  同序。

**(b) 無身分記錄的退回規則**：只接受**資訊性重疊**至少兩個概念的記錄。

- `generic`＝出現在**每一筆**記錄的概念（例如 `r2`）；這類概念不帶記錄身分。
- `overlap - generic` 少於 2 個概念 → 該記錄不得提供輸出。
- 這條仍覆蓋 batch 路徑與沒有 `learned_identifying` 的舊 checkpoint。

**(c) 關係身分（表面證據）**：教學寫入時再快照識別概念的表面 form（`_learned_identifying_spans`）。有身分的記錄必須同時滿足：

- 查詢含全部識別概念（(a) 的 key 規則）；且
- 每個識別概念都有**表面證據**：表面詞原樣出現在問句，或問句以連續字串覆蓋它至少一半且不少於兩個字。

這是必要的，因為字典的相似度路徑會把**不同關係**也接到同一個 key（`Vantrel 的語言是什麼？`
仍命中
`的首都是`，相似度 0.353），key 在位性無法區分它與同關係改寫（0.549）。比較字面而不是比較分數：`的首都叫做`
覆蓋 `的首都`（3/4）→ 召回；`的語言是` 只覆蓋 `的`（1/4）→ 不召回。

- 快照隨 checkpoint 存檔／還原（`learned_identifying_spans`，與 `learned_recall`
  同序），FIFO 淘汰同步清除。
- 舊 checkpoint 沒有此欄位、或 batch 路徑沒有身分時，維持 (a)(b) 的原有行為，不會因為缺欄位而拒絕召回。

這不是把門檻調鬆或調緊以求通過：改的是「哪些記錄有資格回答」。

## 4. 量測（修正前 → 修正後，同一協議、同一組 seed）

| 指標                                     | 修正前      | 修正後        |
| ---------------------------------------- | ----------- | ------------- |
| 控制題洩漏（C full）                     | 15/15       | **0/15**      |
| 干擾題洩漏（C full）                     | 15/15       | **0/15**      |
| base 精確命中（C full）                  | 15/15       | 15/15         |
| paraphrase 精確命中（C full）            | 15/15       | 15/15         |
| form_change 精確命中（C full）           | 15/15       | 15/15         |
| 權重臂 base 命中（D）                    | 0/15        | 0/15          |
| 單一記錄：未教主詞洩漏                   | —（無此臂） | **0/5**       |
| 單一記錄：同主詞、不同關係洩漏           | —           | **0/5**       |
| 單一記錄：base／paraphrase／form_change  | —           | 5/5、5/5、5/5 |
| 單一記錄：存檔重載後 control／distractor | —           | **0/5／0/5**  |

判定不變：L2 成立、L3 未成立、L5 在權重層 `INVALID`、記錄層因果成立。

## 5. 測試

- `tests/ai/garden` 全套：**376 passed, 4 skipped**（0 failed、0 xfailed）
- `tests/ai` 全套：**3,990 passed, 107 skipped**（0 failed、0 xfailed）
- `tests/ai/garden/test_recall_selectivity.py`：10 個測試全數通過，含原本兩個 strict
  xfail 情境（未教主詞、同主詞不同關係）與「key 命中但不是表面證據」的對照。
- flake8／black／isort：乾淨；complexity 預算 20 = 20。

## 6. 缺口狀態

兩個已知缺口都已收掉，且沒有任何 XFAIL 留在測試套件裡：

- **單一記錄回答未教主詞** → §3(a) 記錄身分，協議 control 0/5（live 與重載）。
- **單一記錄 + 同主詞 + 不同關係** → §3(c) 關係表面證據，協議 distractor
  0/5（live 與重載）。原本的 strict xfail 已改成真正斷言。

仍有限制（不是缺口，是未覆蓋面）：

- 表面證據只比較字面（原樣或連續字串覆蓋一半），同義改寫（例如把「首都」寫成「首府」）不會被當成同一關係；那需要詞彙層的同義對應，而不是記錄層判斷。
- 沒有 `_learned_identifying_spans`
  的舊 checkpoint 仍走 key 規則，因此該情境的選擇性與第二輪相同（不會因為缺欄位而失去召回）。

## 7. 未測

- 正式聊天管線（本修正只驗 GARDEN 直呼路徑）。
- 其他語料、其他語言（英文句構的關係助詞分布不同）。
- `_learned_recall` 上限 5000 之後的淘汰行為對選擇性的影響。
