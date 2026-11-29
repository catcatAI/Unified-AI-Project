<!--
  FILE_PATH: docs/06-project-management/RMT_LITERATURE_FIX_2026-11-29.md
  FILE_TYPE: documentation
  PURPOSE: RMT/MEMORYLLM 論文對照我們 root cause → 具體修法方向
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-29
-->

# RMT／MEMORYLLM 對照：我們的 bug 是「沒學會門控 memory」

## 1. 兩篇論文（2026-11-29 webfetch 查證）

### RMT — Recurrent Memory Transformer (Bulatov et al., NeurIPS 2022)

arXiv:2207.06881

- 在 Transformer 輸入**或輸出**序列加特殊 memory tokens。
- 模型處理完一段後把 memory state 傳到下一段。
- **模型被訓練去控制 memory 操作與序列表徵處理**——即「寫什麼、何時讀」是學出來的。
- 不需改 Transformer 結構；平均表現與 Transformer-XL 相當，長序列任務更好。

### MEMORYLLM (Wang et al., ICML 2024)

PMLR 235:50453-50466

- Transformer + **固定容量 latent memory pool**。
- 模型能用文字知識**自我更新**同時保留先前知識。
- 模型編輯、長期保留、近百萬次更新不退化。

## 2. 對照我們 root cause（見 `CORE_SCORE_DECISION` §6）

|                 | RMT 論文                 | 我們目前                       | 差距                                        |
| --------------- | ------------------------ | ------------------------------ | ------------------------------------------- |
| memory 由誰控制 | **模型學會**寫/讀/何時用 | 固定 `mem` anchors，每題都注入 | 缺**門控**                                  |
| memory 初始化   | 學出來的                 | 訓練出的 anchor 常數           | anchor 內容對一般題是噪聲 → first-EOS 15/15 |
| 自我更新        | 段落間 recurrence        | 只跨回合，且只對合成 fact      | 未學到「何時不更新」                        |
| 長期保留        | 長序列測試               | 小集合 fact、30 題             | 規模與多樣性都不足                          |

**核心判断**：RMT 架構本身沒錯。錯在我們只訓練了 write/read 的**內容**，沒訓練**何時讓 memory 介入生成**。結果是同一份 state 對 fact 題有用、對一般題直接觸發 EOS——正是「門控缺失」的症狀。

## 3. 候選修法（多方案，不一次押單一）

| 方案                             | 做法                                                                                     | 代價／風險                                               |
| -------------------------------- | ---------------------------------------------------------------------------------------- | -------------------------------------------------------- |
| **A. memory gate（最貼近 RMT）** | 加一個學到的標量/向量 gate，由問題表徵決定讀取哪些 memory 位置；一般題 gate→0 等於不注入 | 要改模型 + 重訓；但直接對應論文「學會控制 memory 操作」  |
| **B. neutral-state 對一般題**    | detect 非 fact 題時用 zero state（診斷顯示 zero → 15/15 非空）                           | 但 zero 答案是字詞湯，不是解答；只修「全空」不修「答對」 |
| **C. MEMORYLLM 式更新**          | memory pool 用寫入更新而非固定 anchor，保留舊知識                                        | 大改；但長期目標（自我更新）最接近                       |
| **D. 蒸餾／更大的 base**         | 不凍結 base、或在更大模型上做 RMT                                                        | 資源需求高；GPT 指出這是「狀態能否真正有內容」的瓶頸     |

## 4. 我傾向的順序（先便宜可證偽）

1. **先做 A 的最小版**：在 `QwenRMT.forward` 加一個學到的 read
   gate，用一般題＋fact 題混合訓練，量兩件事同時不退化：
   - fact 整合 gate（原本 28/30 留出）不能掉；
   - 正式凍結題從 0/65 非空率上升。若兩者同時成立，才算真的修好，不是把一面換另一面。
2. B 只當診斷對照（已知只換字詞湯），不作正式修法。
3. C/D 留到 A 驗證後——若 gate 仍不夠，才需要更大改動或資源。

## 5. 與 GPT 分析的對齊與修正

GPT 的分析（2026-11-29）定位準確的部分：RMT
vs 標準 LoRA 是兩條路線、SNN 記憶≠學習的否證、28/30 的限制、核心分與系統分要分開。但它的快照比我們最新診斷舊：它說 28/30 是「最值得關注」、核心 0.00「比較舊」；而我們已發現同一份 adapter 在正式題 0/65 且全空，根因是 anchor 內容而非規模。因此 GPT 的「下一步看記憶能否不同問法取出」已部分完成（28/30），真正下一步是**門控：讓 memory 不干擾一般題**——這剛好也是它列的第 1、2 題（狀態是否真正有內容／是否持續演化）的前置條件。
