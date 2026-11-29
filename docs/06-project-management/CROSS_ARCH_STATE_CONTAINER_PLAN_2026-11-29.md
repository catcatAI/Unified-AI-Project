<!--
  FILE_PATH: docs/06-project-management/CROSS_ARCH_STATE_CONTAINER_PLAN_2026-11-29.md
  FILE_TYPE: documentation
  PURPOSE: 跨架構持續狀態容器研究方向與後續計畫（雙層容器 + 功能連續性）
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-29
-->

# 跨架構持續狀態容器：方向與計畫（2026-11-29）

> 來源：使用者引用 GPT 兩段分析（Canonical/Native 雙層狀態、容器化）。本文做兩件事：**對齊專案已有的基礎**（避免重造）、**列出可證偽的小實驗**
> （避免宏大敘事）。所有能力宣稱都用現有判準（`LAYER_SEPARATION`、契約 R1–R5）。

## 1. 核心矛盾（照使用者的話）

希望狀態真正存在模型內部，但 Angela 的存在不該依賴某一特定架構。

- 狀態綁死 Qwen hidden → 換模型就無法繼承。
- 狀態全放外部 DB → 退化成「模型只是被餵狀態資料」。

## 2. 專案已有基礎（不是從零開始）

| 所需能力                             | 已有             | 檔案／機制                                                                                      |
| ------------------------------------ | ---------------- | ----------------------------------------------------------------------------------------------- |
| 狀態容器（持久化、hash、版本、拒絕） | ✅               | `CoreState`：`weights_hash`/`schema_version`/`state_version`/`ticks`/原子 save/load/loader 拒絕 |
| adapter 介面（native ↔ 容器）        | ✅               | `attach_state()` / `export_state()` / `model_kind`；`GRUCore`/`SSMCore`/`QwenRMTStep` 各自實作  |
| 模型可替換的 registry                | ✅（但未接全域） | `CoreStep` protocol + `register_core_step`                                                      |
| 通用／原生分層的語意                 | ✅               | `LAYER_SEPARATION.md` 五層：記憶／知識／思考／學習／表層                                        |
| 模型無損載入的_FORMAT                | 部分             | `safetensors` 保存張量，但不理解語意                                                            |

**缺的不是容器本身，而是**：

1. **通用狀態（跨架構語意層）**——目前 `CoreState.tensors`
   只是原始張量，沒有「誰說的、何時、信心、矛盾證據」這種與架構無關的命题表示。
2. **轉換規則 + 驗證**——`attach_state` 只檢查 `model_kind`/`weights_hash`
   相符，不做「數值→語意」的映射，也不驗證映射後功能是否保留。
3. **功能／行為連續性測試**——目前只有 T1/T4/T5（同一模型內），沒有跨模型測試。

## 3. 雙層容器設計（對齊 GPT 的建議，但用專案術語）

```
Universal State Container（跨架構，共用）
  命题／關係／來源／時間／信心／矛盾        ← 新的：u-state（結構化、可檢索）
  例：「小明 = 使用者自報名字；t=…；confidence=0.9」
        ↓ State Adapter（encode / decode / 相容性檢查 / 驗證）
Native State Container（每架构一份）
  Qwen-RMT：mem/h 張量（32×1024）           ← 已有：CoreState.tensors
  SNN：膜電位／脈衝／突觸權能                ← 已有：GRUCore/SSMCore 的 h
        ↓
  CoreStep（ai_step / al_step / weights_hash）  ← 已有
```

**關鍵限制（照 GPT，且文件化）**：數值相同不等於語意相同。Qwen 的 1024 維 memory 不能直接當 SNN 膜電位。Adapter 必須有明確映射規則，且映射後要通過功能測試才算成功。

## 4. 三種狀態所有權（照 GPT，但標上現況）

| 類型       | 存放                     | 現況                                                  |
| ---------- | ------------------------ | ----------------------------------------------------- |
| 持續性狀態 | 核心容器（跨模型仍存在） | 部分：`CoreState` 已有，但內容是 raw tensor，不是命題 |
| 認知性狀態 | 模型內部                 | ✅ Qwen-RMT mem、SNN h                                |
| 即時性狀態 | 執行中模型               | ✅ 推論當下                                           |

## 5. 三層連續性（可證偽的判準）

| 層         | 測試                             | 現況                                  |
| ---------- | -------------------------------- | ------------------------------------- |
| 資料連續性 | 換模型後狀態檔還在、可讀         | ✅ T4 restart / `CoreState.load` 已證 |
| 功能連續性 | 換模型後能用同一狀態完成同一任務 | ❌ 未測                               |
| 行為連續性 | 決策／偏好／長期目標仍一致       | ❌ 未測（也最難）                     |

## 6. 後續計畫（由小而大，每一步可證偽）

### P0 — read gate（不是新方向，是目前瓶頸）

- 2,000 步訓練完成（in-memory 雙向過：fact
  27/30、正式題非空 15/15、正確 10/15；`qwen_rmt_gate.json`），小 adapter 已抽出（`angela_qwen_rmt_gate_adapter/adapter.pt`，12.68MB、118
  keys 含 `mem_gate`）。
- **獨立驗證在跑**（`verify_qwen_rmt_gate.py`，不同種子
  `20261201`、讀已存adapter）；兩面都穩才算修好，若只一面過就如實記未過。
- **理由**：若模型對一般題連 answer 都沒有，做跨架構容器只是把問題搬來搬去。

### P1 — u-state 的最小定義（同架構內先驗證）

- 把「教過的事實」抽成與架構無關的命题：
  `subject / relation / value / source / timestamp / confidence / contradiction`。
- 存進 `data/core_state` 旁邊的 `ustate.json`，由 `CoreState`
  的 checksum 一起守。
- 量測：從 u-state 重建 fact 問答，與 native state 對照（不是取代，是互補）。

### P2 — 同架構的「換 adapter 不重新教」實驗（GPT 建議的第一步）

- 模型 A = `QwenRMTStep`（v2/gate）；模型 B = 同 base 但不同 LoRA
  seed 或不同 memory 大小。
- A 教一組虛構人物 → 導出 u-state + native state → B 用 adapter 接收 → 直接問。
- 判準：B 在不重新教學下，對同一組 fact 的正確率 ≥ 某個跑前登記的門檻。
- 這比 Transformer→SNN 實際得多，先證明「狀態可交接」本身成立。

### P3 — 跨架構（Qwen-RMT → SNN/GRU）

- 定義 native→u-state 的 encode 與 u-state→native 的 decode 規則。
- 三層連續性一起量；功能連續性是必要條件，行為連續性是長期目標。
- **不預期無損**：失敗時如實記錄「哪些命題可轉、哪些丟失」。

### P4 — 容器化（可選，最後）

- 借鏡 OCI/ONNX/safetensors/MCP，但認清：Docker 不轉換認知狀態、ONNX 不保證內部狀態等價、safetensors 不懂語意。
- 只有在 P1–P3 證明語意可交接後，容器化才有意義。

## 7. 紅線（避免跑偏）

- 不把「狀態遷移成功」說成「主觀意識／個體身份連續」——GPT 也明確保留這限制。
- 不把 P1 的 u-state 當成「知識層」冒充學習（`LAYER_SEPARATION`
  第一問：刪來源還答得出來嗎）。
- 不為了做容器而把 RMT 的 read gate 中斷——P0 未完成前不開新訓練主線。
- 不默認跨架構可無損；映射規則和驗證結果都要寫進容器 metadata。

## 8. 與 GPT 分析的對齊與修正

- 對齊：雙層狀態、三種所有權、三層連續性、先做小實驗、容器不是模型本身、數值≠語意。
- 修正：GPT 的快照仍停在 28/30、核心 0.00「比較舊」；我們已有更新——同 adapter 在正式題 0/65 全空，根因是 mem
  anchor，read gate
  smoke 已雙向過。因此 P0（把一般題修好）是 P1–P4 的前置，不是可選。
- GPT 列的五篇論文（RMT/MEMORYLLM/SNN
  plasticity/MemoryAgentBench/SELF-PARAM）中，RMT 與 MEMORYLLM 已查證並寫入
  `RMT_LITERATURE_FIX`；其餘留作 P2/P3 的參考。
