# Angela 神經學習因果診斷計畫

- 日期：2026-12-05
- 狀態：Phase 0–5 已執行（凍結協議 v2026-12-05.2，5
  seeds）。L0–L2 成立、L3 未成立、參數層泛化無起點、記錄層因果成立（見 §9；尚未宣稱學習成立）
- 研究對象：`scripts/probe_neural_learning.py`、GARDENEngine 與其實際學習／儲存／載入路徑
- 上位目標：數據生命（Data Life）
- 工程主線：系統化狀態容器工程（SSCE）
- 原則：先定位因果斷點，再決定修哪一層；不得為了得到非零分數而改門檻或改答案判定。

## 1. 問題定義

目前學習探針以 invented facts 測試 cold → teach → taught recall → checkpoint →
weights-only reload → wiped
recall。先前觀察到 cold、taught、wiped 指標均為 0%，因此目前不能確認：

1. 教學輸入是否進入預期的學習入口；
2. 學習入口是否真的更新神經參數或其他可持續狀態；
3. 更新後的狀態是否被推理路徑讀取；
4. 狀態是否只在原程序／文字記憶中有效；
5. 探針的問題、分類器、checkpoint 過濾是否正確量到宣稱的能力。

**0% 是待解釋的觀測，不是根因。**
本計畫不預設「模型不會學習」，也不預設「只要改訓練就會學會」。

## 2. 現有基線與已知限制

目前已讀取的探針：`scripts/probe_neural_learning.py`。

- 使用 Vantrel 等不存在於語料的合成實體。
- cold 階段直接呼叫 `GARDENEngine.process()`。
- teach 階段先呼叫 `process(statement)`，再把 `(statement, reply)` 傳給
  `learn_from_interaction()`。
- checkpoint 後只複製 `PARAMETER_FILES` 列出的檔案，再載入新引擎。
- 掃描文字殘留時，record store 目前只特別檢查
  `dictionary.json`、`engine_meta.json`；這不等於已證明其他文字／索引／快取路徑不存在。
- `passes_learning`
  目前主要依賴 wiped 命中率及 record-store 命中；cold、taught、控制題、參數變化與消融並未共同構成完整因果驗收。

因此，現有探針可以作為 falsifier 的起點，但不能單獨作為完整的神經學習證明。尤其要先查清楚
`learn_from_interaction(statement, reply)`
的語意：它可能學到的是輸入與引擎回覆的配對，而不是輸入敘述本身的事實內容。

## 3. 核心假設與可區分故障

| 假設                         | 可觀測現象                                        | 判定方向                       |
| ---------------------------- | ------------------------------------------------- | ------------------------------ |
| H1：入口未執行或被 gate 擋住 | 呼叫未發生、被拒絕、提前 return                   | 修入口／呼叫條件               |
| H2：入口執行但沒有有效更新   | 權重、optimizer step、可持續狀態均無可驗證差異    | 查訓練目標、梯度、更新條件     |
| H3：有更新但推理未讀取       | 狀態／權重變化，輸出與 cold 無可重複差異          | 查 forward、參數綁定、載入路徑 |
| H4：只有文字記憶生效         | 同程序或完整 checkpoint 可答；weights-only 不可答 | 分類為記憶／檢索，不稱神經學習 |
| H5：有參數學習但未泛化       | 訓練措辭可答，改寫／組合題失敗                    | 查表示能力與訓練目標           |
| H6：探針量測失真             | 答案存在但分類器判錯，或控制題洩漏                | 修量測，不改模型結論           |

## 4. 執行階段

### Phase 0 — 固定實驗與安全邊界

- [x] 保存目前探針、相關設定、測試資料與基線 JSON；不覆寫歷史結果。
- [x] 每輪使用獨立 temporary directory，不讀寫正式使用者記憶或生產資料。
- [x] 固定 seed、模型設定、引擎版本、題目集合、執行命令。
- [x] 記錄執行環境、裝置、耗時、例外與所有 fallback。
- [x] 先確認測試不會啟動無界訓練、下載大型模型或消耗未受限資源。

**產出：** 可重跑的 baseline manifest。沒有 baseline manifest，不開始調參。

### Phase 1 — 追蹤實際學習呼叫鏈（只讀調查）

從 `probe_neural_learning.py` 向下追蹤：

1. `GARDENEngine.process()` 對 statement 的處理及回傳內容；
2. `learn_from_interaction()` 的完整實作與所有分支；
3. 實際被更新的模組、參數、詞典、模板、recall、reflex、快取；
4. optimizer／gradient／step counter（若存在）的真實執行條件；
5. `save()` 寫出的完整檔案清單與格式；
6. `load()` 對缺檔、預設值、preset、自動初始化的處理；
7. 推理 `process()` 是否讀取剛才更新的參數，以及載入後是否仍讀取隱藏文字來源。

每個節點記錄：輸入、輸出、狀態副作用、檔案副作用、例外處理、呼叫者與消費者。

**停損條件：**
若入口實際上只寫詞典／模板／配對資料，先如實分類，不得把它包裝成神經權重學習。

### Phase 2 — 建立狀態差分儀器

在不改變學習語意的前提下，為實驗增加可觀測性：

- [x] teach 前後參數逐 tensor 的 shape、dtype、norm、checksum／差分摘要。
- [x] optimizer step、更新次數、有效梯度數量（若該路徑有 optimizer）。
- [ ] 各文字 store、索引、快取、vocabulary、preset 的檔案清單與 hash。
- [x] checkpoint 前後的完整檔案 manifest。
- [x] weights-only 載入後的參數 hash，確認實際載入而非重新初始化。
- [x] 對每個狀態來源標註「可持續／非持續」「推理是否消費」。

不得把單純的參數 checksum 改變當成學會事實；它只證明參數有變化。

### Phase 3 — 拆開記憶與參數學習

建立同一題目、同一模型設定的隔離實驗臂：

| 實驗臂            | 保留內容                   | 要回答的問題                 |
| ----------------- | -------------------------- | ---------------------------- |
| A Cold            | 只有初始模型與必要固定設定 | 未教時是否能猜中／洩漏       |
| B In-session      | 教學後原程序               | 當前程序是否能回想           |
| C Full checkpoint | 完整 checkpoint，新程序    | 持久化記憶是否可恢復         |
| D Weights-only    | 僅經審核的神經參數檔       | 能力是否依賴參數而非文字記憶 |
| E Ablation        | 從 D 移除或還原指定更新    | 該更新是否對行為具有因果作用 |
| F Restore         | 還原更新後參數             | 效果是否可恢復               |

要求：

- 各臂使用相同模型、相同 tokenizer、相同生成設定與相同題目。
- 除指定狀態外，所有條件一致。
- weights-only 的白名單必須依 Phase
  1 實際檔案語意建立，不能沿用未經審核的固定檔名猜測。
- 不可把完整 checkpoint 的結果冒充權重學習。

### Phase 4 — 驗證是否學到，而不只是記住題面

對每個合成事實，至少分開測量：

1. 原句重複；
2. 同義改寫；
3. 主詞／問句形式改變；
4. 關係反向或相近干擾項；
5. 未教過的控制事實；
6. 多事實組合題（只在單事實讀取成立後加入）。

答案分類不得只用「輸出包含 object 字串」作唯一依據。應分開記錄：

- exact / semantic correct；
- wrong；
- abstain；
- echo；
- malformed / empty；
- control leakage。

人工抽查分類器邊界案例；答案判定規則在正式執行前凍結。

### Phase 5 — 因果驗證與重複性

只有 Phase 1–4 的儀器有效後才執行：

- [x] 至少多個獨立 seed 重跑。
- [ ] Cold 不應命中未教事實；控制題不應因教學而一起變好。
- [x] 教學後能觀察到明確、可定位的更新。
- [ ] 權重獨立載入後，未見措辭仍能穩定回想。
- [x] Ablation 移除特定更新後，對應能力下降。
- [x] Restore 後能力回復。
- [ ] 未教控制題維持原狀，排除普遍輸出偏移。

門檻須在正式實驗前登記，依題目數、chance
baseline、分類器誤差與 seed 數決定；不得事後為了 PASS 放寬。

## 5. 驗收層級

| 層級          | 可以宣稱                              | 不可以宣稱                 |
| ------------- | ------------------------------------- | -------------------------- |
| L0 呼叫成立   | 學習入口確實被執行                    | 學習已發生                 |
| L1 狀態更新   | 可持續狀態／參數確實改變              | 更新具有能力價值           |
| L2 狀態被使用 | 推理路徑消費更新後狀態                | 已泛化                     |
| L3 持續回想   | 切斷原文字記憶後仍可回想              | 已形成通用學習             |
| L4 泛化       | 未見措辭／組合題表現優於對照          | 已具自主學習或數據生命     |
| L5 因果成立   | Ablation 降低、Restore 恢復，且可重複 | 超出實驗範圍的通用智能宣稱 |

## 6. 明確禁止的捷徑

- 不把 0% 直接改成非零門檻或修改分類器以求通過。
- 不把詞典、模板、完整 checkpoint 的命中稱為神經參數學習。
- 不只檢查 `dictionary.json` 就宣稱沒有文字記憶殘留。
- 不把參數有變化當成模型學會事實。
- 不把訓練題原句命中當成泛化。
- 不同時更換模型、題目、學習入口、生成長度與判分規則。
- 不在本計畫階段大規模重構 GARDEN、替換 SNN 或引入新架構。

## 7. 產出與記錄

預定產出：

- `docs/06-project-management/LEARNING_CAUSAL_DIAGNOSIS_RESULTS.md`：呼叫鏈與故障定位。
- `data/intelligence_reports/neural_learning_causal_baseline.json`：基線與執行 manifest。
- `data/intelligence_reports/neural_learning_state_diff.json`：參數／狀態差分。
- 後續只有在根因明確後，才另立最小修正計畫。

每次結果必須標記：`OBSERVED`、`INFERRED`、`NOT_TESTED`、`INVALID`；失敗與無效實驗都保留。

## 8. 第一個實際任務

**先完成 Phase 1：讀碼追蹤 `learn_from_interaction` → 更新點 → save/load →
process 消費點。**

在這條鏈畫清楚之前，不修改訓練演算法、不調參、不宣稱根因。這是讓 Angela 脫離 0% 的最低成本、最高資訊量起點。

## 9. 執行記錄

- 2026-12-05：完成 Phase 0（基線 manifest）與 Phase 1（呼叫鏈追蹤），並以 A
  cold／B in-session／C full
  checkpoint／D 現行白名單／D2 依語意白名單／G（事實當目標，診斷用）六個隔離臂做初步定位。
- 結果：`docs/06-project-management/LEARNING_CAUSAL_DIAGNOSIS_RESULTS.md`
- 基線：`data/intelligence_reports/neural_learning_causal_baseline.json`
- 狀態差分：`data/intelligence_reports/neural_learning_state_diff.json`
- 可重跑：`./.venv/bin/python scripts/diagnose_neural_learning_chain.py`
- 本輪判為 `INVALID` 的實驗：以現行 wiped 臂（只複製
  `snn.*`）主張「參數沒有學會事實」——該臂同時刪掉解碼器。
- Phase 2–5 追加（同日）：`scripts/run_learning_causal_protocol.py`
  以凍結協議 v2026-12-05.2 跑 5 個 `PYTHONHASHSEED` seed，結果寫入
  `data/intelligence_reports/neural_learning_causal_protocol.json`。
- 判定：L2 成立（in-session base precise 15/15）；L3 未成立（權重臂 base
  0/15）；參數層泛化無起點（`NOT_TESTED`）；記錄層因果成立（full 3 → 去掉記錄 0
  → 還原 3，5/5
  seeds）；記錄層最初對干擾／控制題洩漏 15/15（選擇性缺陷），已由後續選擇性修正降到 0/15（見
  `fixes/FACT_RECALL_SELECTIVITY_FIX.md`）；多事實組合題全為 echo。
- 選擇性修正後追加（同日）：單一記錄 store 的未教主詞洩漏 0/5、同主詞不同關係洩漏 0/5（live 與存檔重載皆然），教過的主詞／paraphrase／form_change 各 5/5 精確；三事實臂維持控制／干擾 0/15、base／paraphrase／form_change
  15/15。關係身分靠教學時快照的表面 form（連續字串覆蓋一半即算同一關係），不是相似度門檻；兩個原本的 strict
  xfail 都已改成真正斷言，`tests/ai` 不再有 xfail。
- 未通過而保留未勾選的 Phase 5 項目：權重獨立回想、控制題維持原狀。
- 本輪未修改 GARDEN 訓練演算法、未調整任何門檻或答案判定。
