<!--
  FILE_PATH: docs/06-project-management/plans/VERSION_CONTRACT_PROBE_PREREG_2026-12-13.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 驗證 FACT_IDENTITY_VERSION_CONTRACT 的最小主張：身分／版本在模型外解析後，更正與多筆同時成立
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 預登記：版本契約 probe（2026-12-13）

> 跑之前寫定。這是 `FACT_IDENTITY_VERSION_CONTRACT_2026-12-13.md` §6 的最小驗證。

## 1. 問題

如果 `(subject, relation)` 的身分與版本由 runtime／store 決定，而不是由 hidden-state
相似度猜，模型是否就能在**多筆**設定下答對更正後的值，同時不再洩漏舊值？

## 2. 設計（不改 adapter、不訓練）

每個樣本 4 個事實，每個事實先教 v1 再更正為 v2。兩個臂，同一 adapter、同一題：

| 臂 | 寫入的內容 |
| --- | --- |
| `raw` | v1 與 v2 都寫進 slot（現況） |
| `resolved` | store 保存兩個版本；**只寫 current（v2）** |

Store：`fact_id = subject|relation` → versions list；current = 最後一版
（契約的具體化）。

Quiz：對 4 個事實各問一次「X 的 attr 是什麼？」。另問一次歷史
「之前 X 的 attr 是什麼？」（只在 resolved 臂，描述性）。

## 3. 指標與判準

每個臂 120 題（30 樣本 × 4 事實）：

- **current hit**：答案含 v2。
- **old leak**：含 v1 且不含 v2。
- **neither**：兩者都沒有。
- **out-of-set**：答案不在該屬性的候選集合。

判準（先定）：

- **成立**：resolved current hit ≥ 80/120 **且** raw current hit ≤ 20/120
  **且** resolved old leak ≤ 10/120。
- **部分**：resolved 40–79/120。
- **失敗**：resolved < 40/120，或 old leak > 30/120。

歷史題只記錄，不設門檻（先前沒有任何歷史回想的證據）。

## 4. 防作弊與限制

- 不改門檻、不改題、不挑 seed（20261213）、不重跑。
- store 是 Python dict、身分由 probe 直接給；這驗證的是機制，不是「模型學會了身分」。
- 4 個事實剛好填滿 4 個 slot；更長的工作集不在這輪。
- 這是表層／記憶的系統測試，不改變核心分。

## 5. 結果（2026-12-13，跑完照實記）

報告：`data/intelligence_reports/version_contract.json`（30 samples × 4 facts = 120 題／臂）。

| 指標 | `raw`（v1＋v2 都寫） | `resolved`（store 只給 current） |
| --- | --- | --- |
| current hit | 26/120 | **47/120** |
| 舊值洩漏 | 24/120 | **14/120** |
| neither | 70/120 | 59/120 |
| 集合外 | 72/120 | **32/120** |
| 歷史題命中（resolved） | — | 19/120 |

**判定：部分**（§3：resolved 40–79/120）。不是成立（< 80），也不是失敗（≥ 40、舊值洩漏 ≤ 30）。

讀法：

- 把身分／版本移到 store 之後，current hit 26→47、舊值洩漏 24→14、集合外 72→32。
  **方向是對的**：版本競爭確實被削弱。
- 但離目標還很遠。原因不是版本選錯，而是**值解不出來**：neither 59/120、集合外 32/120。
  這與先前所有「讀出需要混合、單槽不可解」的結果一致。
- 另一個細節：既有 R4 指標每 4 筆只問**一個**目標（25/30 ≈ 83%），這裡問**全部 4 個**，
  平均只有 39%。所以 R4 25/30 會高估「每個事實都可回想」的程度。
- 歷史題 19/120 只算描述：模型有時吐出舊值，但那比較像混淆，不是版本化回想。

結論：契約的方向成立（版本外置有效），但**值端讀出仍是主要瓶頸**；要再往上，得解
「單一事實的解碼」，不是再加版本機制。
