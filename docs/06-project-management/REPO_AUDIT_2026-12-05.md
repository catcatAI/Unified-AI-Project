# Unified-AI-Project — 靜態命中與誤報分流審查

**日期：** 2026-12-05  
**範圍：** Git 追蹤檔案（4,289 files）；重點核對 backend
AI、streaming、GARDEN、autonomous agent、狀態矩陣與測試入口  
**方法：** `git grep`
限定追蹤程式碼、逐段閱讀命中上下文、檢查實際呼叫路徑與對應測試

## 結果摘要

- 本輪抽查的高風險／高疑慮候選中，**未確認需要修改的功能性缺陷**。
- 已排除多類字面掃描誤報；不把 `pass`、`NotImplementedError`
  或註解中的 TODO 單獨視為缺陷。
- `python scripts/gen_status_matrix.py check`：通過（30 條目、pipeline
  10 階段、tree 11 節點、lifecycle 33 項）。
- 測試分兩批完成：`tests/ apps/backend/tests/` **11,165 passed、194 skipped、8
  warnings**；`apps/game-rpg/tests scripts/` **340 passed、5 skipped**。合計
  **11,505 passed、199 skipped、8 warnings，0 failed**。
- 本文件只記錄本輪已核對的範圍，不代表對 4,289 個追蹤檔案逐行完成形式化驗證。

## 已核對並排除的候選

| 候選                                                                    | 判定                             | 證據／原因                                                                                                                                                          |
| ----------------------------------------------------------------------- | -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AngelaAutonomousAgent._execute_reflex()` 的 `pass`                     | Intentional no-op                | 同一 agent 的動作由 `PollingBridge` 持有佇列；bridge 的 `handle_poll()` 將 queued actions 回傳遊戲端並清空佇列。agent 將 reflex 動作送入 bridge，無需在此重複執行。 |
| `BaseLevelProducer.fast_pass/slow_pass()` 的 `pass`                     | False positive                   | 兩者是 `@abstractmethod` 契約；Section／Paragraph／Sentence／Token concrete producer 均提供實作。                                                                   |
| `TokenProducer.slow_pass()` 回傳 `None`                                 | Intentional no-op                | token 級 slow pass 不改變可見文字，只提供內部信心語意；現有 `tests/ai/test_streaming_pipeline.py` 明確驗證此回傳契約。                                              |
| `_ChromaEncoder.fit()` 的 `pass`                                        | Intentional no-op                | ChromaDB 在 `encode()` 寫入 collection 時自動索引；`fit()` 不需要另建訓練步驟。                                                                                     |
| `StatefulCore.modules()`、`_modules_by_name()` 的 `NotImplementedError` | Base-class contract              | 基底類別文件要求具體 core arm 提供 modules 與名稱映射；這不是聲稱已完成的具體實作。                                                                                 |
| 自訂 Exception 類別中的 `pass`                                          | False positive                   | 空類別本身即為例外型別宣告。                                                                                                                                        |
| async task cancellation 後吞掉預期的 `CancelledError`                   | False positive（需按上下文判斷） | 相關程式註解明示只忽略剛取消 task 的預期取消結果，並非廣泛吞掉一般執行錯誤。                                                                                        |

## 文件與狀態檢查

- `docs/STATUS_MATRIX.md` 的權威來源是 `docs/status_matrix.yaml`；應使用生成器的
  `check` 模式核對，不應手動修改生成文件。
- 本次矩陣檢查全綠，沒有因此修改狀態矩陣。
- **DOC-001：`docs/ARCHITECTURE_AUDIT.md` 是過期快照。**
  文件仍把 pipeline 未傳遞 `_math_result`、Router 未讀取該狀態及 `REFLEX_MAP`
  當成現況；但目前 `router.py::_pipeline_math_response()` 已讀取
  `context["_math_result"]`，追蹤程式碼也已無
  `REFLEX_MAP`。已在該文件頂端加上歷史快照警告，保留舊紀錄，不把過時內容當作當前架構描述。
- 倉庫目前存在使用者原有工作區變更：`CHANGELOG.md`
  已修改、`docs/06-project-management/PROGRESS_2026-12-04.md`
  未追蹤。本次審查不改動、不納入本次提交。

## 尚未宣稱完成的事項

- 本輪是有目標的靜態候選審查，不等同全倉安全審計或逐行人工 code review。
- Angela 的學習泛化、狀態持續性、模型訓練品質等研究指標，不因本輪掃描通過而視為完成；應依各自的 hold-out／probe 門檻判斷。
- `VisualEncoder` 已接到目前的 screen-capture 路徑；文件仍標示 Luanti poller 的
  `/api/frame`
  尚未提供。這是特定資料來源缺口，不代表整個視覺編碼器未接線。部分硬體／模型 runtime 整合亦仍屬已知缺口，不是本輪掃描誤報，也不應標為已完成。

## 本次變更

- 新增本審查文件；本輪未修改 Angela 生產程式碼。
