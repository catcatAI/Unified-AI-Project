<!--
  FILE_PATH: docs/06-project-management/FACT_IDENTITY_VERSION_CONTRACT_2026-12-13.md
  FILE_TYPE: documentation (architecture design)
  PURPOSE: V3/V4：fact identity／version／supersedes／valid-time 的資料契約與讀寫架構
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# 事實身分與版本契約（V3／V4，2026-12-13）

> 這是設計文件，不是已驗證的能力。它把目前為止的證據收斂成一個**多因子方案**，
> 並定義最小驗證。對外分數不變：**core 0.00／adapted 4.94／system 6.41**。

## 1. 設計所依據的三個量測

1. **相似度不能當身分**：更正句與原句 cos 0.928、與無關事實 0.933；MLP key 也一樣
   （0.923／0.922）。任何 cosine 閾值都會把不同事實併掉。
2. **讀出需要多槽混合**：hard read、只讀最新、masked 後只讀最新全部崩塌。
3. **容量可以外置但版本要有人管**：two-tier 保住了 R1 27／R4 22／R6 13，但 CORR
   不動，因為新舊兩版都還在 hot，而檢索去重沒有身分可依據。

## 2. 資料契約（最小欄位）

```json
{
  "fact_id": "subject_id|relation_id",
  "versions": [
    {
      "version": 3,
      "value": "檔案管理員",
      "supersedes": 2,
      "valid_from": "2026-12-13T16:00:00Z",
      "valid_to": null,
      "source": "dialogue",
      "confidence": 0.9
    }
  ]
}
```

- **identity**＝`(subject_id, relation_id)`；**絕不**由 hidden-state 相似度決定。
- **version** 單調遞增；更正＝新增一版並設 `supersedes`，舊版不刪除，只關閉
  `valid_to`。
- **current**＝`valid_to is null` 且 version 最大的那一版。
- 問題若問歷史（「我之前說的是什麼？」），回傳被 supersede 的版本。

## 3. 誰擁有什麼

| 元件 | 擁有 | 不擁有 |
| --- | --- | --- |
| Runtime／API | 解析 `(subject, relation)`、指派 `fact_id`、寫入版本 | 不決定讀出的權重 |
| Versioned store | 所有版本、時間、supersedes、來源 | 不產生語言 |
| Model state（hot） | 目前工作集的記憶向量、指向 `fact_id` 的標籤 | 不保存完整歷史 |
| Model readout | 讀 hot slots（完整混合） | 不判斷身分 |

關鍵：**身分由 runtime 給，版本由 store 給，模型只負責讀。** 這符合既有契約的
memory／state／context 分工，也避開我們已證明不可行的「用 hidden state 猜身分」。

## 4. 讀寫流程

**寫入（使用者說「更正：…」）**

1. runtime 解析出 `(subject, relation)` 與新值。
2. store 追加 version，關閉舊版 `valid_to`。
3. 新版本的記憶向量寫入 hot slot（必要時淘汰最舊的熱點；舊版本已在 store）。

**提問（「X 的 attr 是什麼？」）**

1. runtime 解析 `(subject, relation)` → `fact_id`。
2. store 取 current version（或指定版本）。
3. 把 current 的記憶向量放進 read slot；hot slots 的其他事實照常保留
   （完整混合讀出，不遮罩）。
4. 模型產生答案。

**沒有 cosine 閾值、沒有年齡 embedding、沒有 hard top-1。**

## 5. 多因子組合（每個因子對應一個量測）

| 因子 | 等級 | 依據 |
| --- | --- | --- |
| 非衰減分槽寫入 | 開 | R4 25/30 可重現 |
| 完整混合讀出 | 開（不可遮） | 單槽全部崩塌 |
| 外部版本化 store | 開 | two-tier 保住 R1/R4/R6 |
| 身分由 runtime 提供 | 開 | key 幾何不可辨識 |
| 版本過濾 | 用 `fact_id`＋`version`，不用 Jaccard | Jaccard 誤判同模板事實（R2 26→7） |
| 學習式讀取加權 | 可選 | 500 步 R1 0→15，但多筆未解 |
| 年齡／位置訊號 | 關 | 兩種形式都失敗 |

## 6. 最小驗證（尚未執行）

- **實作範圍**：一個 probe，不改 adapter。用既有的 `TaughtFacts`／字典層解析
  `(subject, relation)`，加上一個版本化 store；hot slots 用現有 adapter。
- **題目**：先教多個事實（含重複更正同一事實 2–3 次），再問 current 與歷史。
- **指標**：CORR 的 old／new／neither、R4、R1，以及「版本選對但值解碼錯」的比例。
- **成功條件（先定）**：CORR ≥ 20/30，且 R1 ≥ 24、R4 ≥ 20。
- **否證條件**：若版本選對但值仍解不出（neither 為主），代表瓶頸在值端，
  應轉向 V5，而不是再加版本機制。

## 7. 明確不做

- 不用 hidden-state 相似度當身分。
- 不再把年齡向量塞進內容或 softmax 權重。
- 不用 hard top-1 或只讀最新。
- 不把這份設計算進核心分。
