<!--
  FILE_PATH: docs/06-project-management/RMT_DIAGNOSTIC_REPORT_2026-12-13.md
  FILE_TYPE: documentation (final diagnostic report)
  PURPOSE: RMT／多事實／更正／職務／定址的診斷收束：確定了什麼、排除了什麼、剩下什麼
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-13
  AUDIENCE: developers, agents
-->

# RMT 診斷報告（2026-12-13）

> 對外分數不變：**core 0.00／adapted 4.94／system 6.41**。
> 本報告只彙整已有證據；每個數字都可在 `RMT_EVIDENCE_INDEX_2026-12-13.md` 指到的報告重算。

## 1. 結論

這條線不是「記憶容量不足」，而是**讀出無法隔離並解碼單一事實**。
最強的可重現配置是 round-robin＋`empty_init=mem`：

| R1 | R2 | R4 | R6 | CORR | R4 集合外 |
| --- | --- | --- | --- | --- | --- |
| 27/30 | 27/30 | 25/30 | 10/30 | 1/30 | 14/30 |

它證明單筆與多筆可以並存，也暴露真正未解的部分：**更正**與**答案凝聚**。

## 2. 已確定

1. **完整多槽混合是必要條件**：hard read、只讀最新、masked 後只讀最新全部崩塌。
2. **讀取 top-1 正確 ≠ 值可解碼**：R1 只有一筆寫入時 top-1 30/30，答案 14/30。
3. **相似度不能當身分**：更正句 vs 原句 cos 0.928、vs 無關 0.933（MLP 0.923／0.922）。
4. **版本的推理期修法全部無效**：位置重排、年齡進內容、年齡進位址、命中覆寫、
   delta、身分 key 注入，各自失敗或換邊。
5. **版本外置有效但不夠**：store 解析版本後 current 26→47/120、舊值 24→14、
   集合外 72→32，但 neither 仍 59。
6. **R4 會高估**：每組只問一個目標（25/30）vs 四個全問（47/120）。

## 3. 已排除

| 假設 | 為何排除 |
| --- | --- |
| 容量不足 | two-tier 保住能力但 CORR 不動；集合外與 neither 才是主體 |
| 相似度可當事實身分 | key 幾何（§2.3） |
| 只讀最新 | 單槽不可解碼 |
| 年齡／位置／版本權重 | 逐項量測，無改善或崩壞 |
| Delta 無條件可用 | 抹除有效（舊值 28→11）但把其他事實一起抹掉 |
| 推論期注入新機制 | 沒有一次成功（唯讀／content key 甚至逐位元相同） |

## 4. 尚未回答

- **值端**：選中事實後，如何可靠解碼？（copy head／獨立 readout／輔助重建）
- **身分通道**：key 必須是訓練過的通道，不是 hidden state。怎麼訓練它？
- **職務連續性**：三版 probe 都不可裁決（history 上限 65% < 80%）。
- **跨模型延續**：容器可攜，但新模型讀不懂未見組合（unseen 0/30）。

## 5. 方法學上的收穫（不只對這個專案）

- **先驗證探針可解，再解讀模型**：職務 probe 若 history 都做不到 80%，state 的低分沒有意義。
- **指標要拆（old／new／neither）**：只報「命中」會把「讀到舊值」與「亂答」混成一件事。
- **單一目標的 R4 會高估**：每組問一個 vs 全問差了一倍。
- **跨 adapter 的分數差不是因子效果**：先確認同一起點。
- **推理期注入必須先問「這個機制訓練過嗎」**：沒有，就只是在擾動。

## 6. 相關文件

- `RMT_FACTOR_TABLE_2026-12-13_v2.md`：修正後的因子與可比較性分級（v1 已被取代）。
- `RMT_READOUT_LITERATURE_2026-12-13.md`：對應的文獻與推導。
- `FACT_IDENTITY_VERSION_CONTRACT_2026-12-13.md`：身分／版本的資料契約。
- `SESSION_STATE_OWNERSHIP_2026-12-13.md`：session 狀態的所有權缺陷。
- `RMT_EVIDENCE_INDEX_2026-12-13.md`：每個數字的來源與 unknown 欄位。
