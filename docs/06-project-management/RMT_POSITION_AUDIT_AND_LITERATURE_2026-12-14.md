<!--
  FILE_PATH: docs/06-project-management/RMT_POSITION_AUDIT_AND_LITERATURE_2026-12-14.md
  FILE_TYPE: research audit
  PURPOSE: position-mechanism audit and external literature comparison for RMT slot-position effects
  STATUS: complete; informs P5-F preregistration
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
-->

# RMT 位置機制審計與外部文獻對照（2026-12-14）

> 背景：`RMT_P4_EOS_DIAGNOSIS_REPORT_2026-12-14.md` §11。同一 state 只輪換槽位位置，EOS 機率由 0.750 降到約 0，argmax 由 `<|im_end|>` 變成 gold「巴黎」。

## 1. 位置機制審計（程式事實，只讀）

| 項目 | 實際行為 |
|---|---|
| 輸入佈局 | `inputs = cat([read_mem (slots×memory = 128 位置), 輸入 token (n), write_mem (32 位置)])` |
| position_ids | **沒有顯式傳入** → base 使用預設 arange（0…128+n+31） |
| attention_mask | **沒有傳入** → 預設 causal mask |
| 位置編碼 | Qwen3：RoPE、theta 1e6、無 rope scaling、28 層、hidden 1024 |
| 問題 token 位置 | 永遠是 128…128+n−1，**不隨槽位輪換改變** |
| 槽位 k 的位置 | 32k…32k+31；與問題起點的距離 = 128 − 32k（k=0 最遠、k=3 最近） |
| 讀取路徑的槽位參數 | read_address=false、無 version／recency embedding → **沒有槽位專屬參數** |
| write_mem 的可見性 | 位於問題之後，causal mask 下問題看不到它 |

推論：

- **H3（槽位專屬處理）在本架構沒有機制**：同一內容放在不同槽位，唯一差別是絕對位置與相對距離。
- **H1（距離）與 H2（位置編碼）在現行佈局無法分離**：問題永遠從 128 開始，所以「絕對位置」與「距離」完全共變。任何只改變其中一項的操作都會同時改動輸入結構；必須記錄為設計限制。
- **H4（內容×位置交互）可測**：把四個槽位填滿不同事實，交叉交換內容指派。
- 因果 attention 讓問題可見全部 read slots，所以差異不是「看不到」，而是注意力／表示的分布差異。

## 2. 外部文獻（本輪已核對原文摘要頁）

| 文獻 | 來源 | 研究對象 | 與我們的關係 |
|---|---|---|---|
| **Lost in the Middle**（Liu et al., 2023；TACL 2024） | arXiv 2307.03172 | 一般長上下文 LLM；多文件 QA 與 key-value retrieval | 資訊在輸入中的位置會改變取用能力，常呈開頭／結尾較好、中間較差。**不能直接等同**：對象是普通文本上下文，不是可訓練的 slot state |
| **Found in the Middle**（Hsieh et al., ACL Findings 2024） | arXiv 2406.16008 | 一般長上下文 LLM | 把 lost-in-the-middle 連到 **U 形 attention bias**（開頭與結尾注意力較高），並用 calibration 校正。對我們的意義：位置效應可能來自注意力偏壓，而非記憶內容本身 |
| **Mitigate Position Bias in LLMs via Scaling a Single Hidden States Channel**（Yu et al., ACL Findings 2025） | ACL Anthology 2025.findings-acl.316 | 一般長上下文 LLM（RoPE／Alibi／延伸上下文模型） | 位置資訊不只在 position embedding，也表現在 **hidden states 的特定通道**。與我們看到的「位置改變最後幾層表示與輸出競爭」方向一致，但未直接研究 slot memory |
| **Transformer-XL**（Dai et al., 2019） | arXiv 1901.02860 | 片段遞迴記憶架構 | 記憶與位置編碼不能分開看；本專案使用 arange 位置、未對 memory 區塊做特殊位置處理 |
| **Recurrent Memory Transformer**（Bulatov et al., NeurIPS 2022） | arXiv 2207.06881 | memory tokens 加在輸入／輸出、端到端訓練 | 本專案架構家族的來源；但該文沒有研究 EOS 塌縮或槽位位置偏差 |

### 2.1 逐項核對你提出的問題

- **是否研究可訓練的 recurrent state？** 只有 Transformer-XL 與 RMT（Bulatov）是可遞迴記憶架構；Lost／Found／Hidden Channel 都是一般長文本。
- **memory 是否也放在輸入前方？** 三篇長文本研究是「一般上下文中的位置」，不是前置連續記憶區塊；Transformer-XL 是把前段 hidden states 接在前方。
- **是否控制位置、內容與干擾？** Lost in the Middle 系統性改位置；Found in the Middle 另外量 attention；Hidden Channel 操作 hidden state 通道。都沒有人交叉「槽位內容 × 槽位位置」。
- **評估的是辨識、保存還是生成？** 全部是任務表現（QA／retrieval），不是 EOS 行為或記憶欄位保存。

**結論：外部文獻提供方法學參照（位置偏壓真實存在、可能經 attention 與 hidden channel 表現），但沒有任何一篇解釋我們的特定現象（學習式前置 slot state 下的 EOS 塌縮）。**

## 3. 我們的四個現象屬於哪一類

| 現象 | 已知類別 | 是否已被外部文獻解釋 |
|---|---|---|
| 非空 state 改變輸出分布 | memory／context conditioning | 一般性原理成立；不特定 |
| 大範圍 logit 壓低＋EOS 相對上升 | EOS／長度偏壓、注意力稀釋 | **部分類比，未核對到直接文獻** |
| 槽位位置大幅改變結果 | position bias（attention／hidden channel） | **類比成立**（本節 2），但對象不同 |
| 目標固定 slot 0 | 實驗設計缺口 | 本審計確認；需 P5-F |

## 4. 仍無法由外部文獻解釋、必須自家實驗回答

1. 為何非空 slot state 會特別提高 EOS logit（而不是一般 token）。
2. 槽位位置效應在「四個槽位都有內容」時是否仍存在、是否與內容交互。
3. 位置平衡後，目標事實是否仍能穩定被辨識。

## 5. 對後續設計的影響

- **P5-E 保持原預註冊**，但結論只適用 slot 0；暫緩正式數據（本輪裁決）。
- **P5-F 另行預註冊**（見 `RMT_P5F_POSITION_PREREG_2026-12-14.md`）：四槽輪換、內容×位置交叉、每位置重新初始化、固定問題位置與 position IDs。
- 文獻不得被引用成「我們已知道原因」；它只能說明「這類現象有一個已知的研究類別」。
