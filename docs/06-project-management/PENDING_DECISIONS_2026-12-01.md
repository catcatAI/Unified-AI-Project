<!--
  FILE_PATH: docs/06-project-management/PENDING_DECISIONS_2026-12-01.md
  FILE_TYPE: documentation (decision log — NOT a plan to auto-execute)
  PURPOSE: 關鍵決策點集中記錄，待使用者裁決；代理不默默選
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-01
-->

# 待決策清單（後續討論，不自動執行）

> 这些是方向/定義層的選擇，不是 bug。每條寫清楚「現況、選項、我的建議、為什麼不默默做」。用户裁決後才執行。

## D1. 核心分要不要計入改裝模型分

- 現況：core 0.00、adapted 4.94、system 6.41。改裝分是 sibling、定義已寫進
  `INTELLIGENCE_ASSESSMENT` §0a。
- 選項：(a) 維持現狀（對外只認 core，adapted 只供對照）；(b) 正式把 adapted 列為第三類對外分數；(c) 訓練核心讓 census
  produced>0。
- 建議：(a) 直到跨模型/職務有实证，再考慮 (b)。
- 為何不默默做：改對外數字=定義變更，须人為決定（登錄簿 core-score-still-zero）。

## D2. state 是否值得繼續投入

- 現況：state 必要性成立（A2=0），但同會話回想 25%、連 BM25 都輸、序列比完整歷史還長；唯一可能價值是跨會話/換模型延續。write
  representation 不可讀（人格/fact 都 0，直到 v3 確認）。
- 選項：(a) 繼續修 state 可讀性（scale 正則化/addressing）；(b) 把資源全部轉到實驗 B 跨模型延續；(c) 接受 state 上限、當已知限制記錄。
- 建議：等 v3 + 審計完成再定；目前傾向 (b)，但先不默默開。

## D3. 七日職務測試時機

- 現況：一日 smoke B 8-9/36 vs A 34/36，沒過；而且「職務」probe 實為 fact
  recall（§26），真正職務連續性從未測。
- 選項：(a) 先修一日到 B≥A；(b) 直接做真正職務 probe（身份/承諾/無指令活動）的一日版；(c) 七日往後。
- 建議：(b) 先建真正的職務 probe，因為目前一日量的是別的東西。

## D4. LRT / SNN 是否繼續

- 現況：LRT 最小版 5/30 失敗（文献用 pretrain scale）；SNN 學習 0%。
- 選項：(a) 按登錄簿驗收條件保留、不投入；(b) 更大規模 training（資源賭注）。
- 建議：(a) — 最小版失败不等於方向不行，但沒有文獻可指的低成本下一步。

## D5. 對外文件的口徑

- 現況：FRAMEWORK_OVERVIEW
  §5.5.6 已加 2026-11-30 註記。MemoryAgentBench 映射（把自建門檻映射到四能力）尚未做。
- 選項：(a) 不加映射（自建指標自己用）；(b) 映射以取得外部可比性。
- 建議：(b) 成本低、能讓數字被外人檢驗，但须人為決定。

## D6. 審計後如何處理無效實驗

- 現況：人格 v1/v2 已撤回；其他報告未審計（見 EXPERIMENT_AUDIT_PLAN）。
- 選項：(a) 無效報告標作廢、保留痕跡、重跑可行者；(b) 直接刪除。
- 建議：(a) 保留作廢痕跡是研究紀律（與既有 `*_v1_void.py` 一致）。

## 一句話

这些决策不需要立即答案；记录在此避免「做著做著就默默選了」。代理在審計完成前不推進 D1-D5。
