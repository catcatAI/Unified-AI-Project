<!--
  FILE_PATH: docs/06-project-management/ARCHITECTURE_DATA_LIFE_DISTANCE_2026-11-29.md
  FILE_TYPE: documentation
  PURPOSE: 各模型架構的差異，以及它們在「數據生命」方向上的遠近
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-29
-->

# 架構差異，以及誰離「數據生命」更近

## 1. 架構差異（一句話各自）

| 架構                                   | 本質                                                       | 狀態在哪                                                           | 會不會自己生成語言                                        |
| -------------------------------------- | ---------------------------------------------------------- | ------------------------------------------------------------------ | --------------------------------------------------------- |
| **GRU / SSM / TurnStore / TokenCache** | 小型 recurrence，專為「時間作用在 state 上」的合成任務設計 | 活躍記憶張量 `h`（64 維為主），由 `CoreState` 持久化               | **不會**（模組說明明說沒有 core 能生成 open-domain text） |
| **token-SNN / ED3N / GARDEN**          | LIF／神經動力學＋字典表徵／解碼                            | SNN 內部膜電位；**沒有** `CoreState`/`weights_hash`/`al_step` 契約 | 曾嘗試，WordSalad；核心分 0                               |
| **TLN（Phase 0–13）**                  | attention/VAE/CoT/DPO/container 等Task導向對照             | 無持久化 state，`qwen3-finetuned` 是標準 LoRA、0 mem key           | 只分類／格式化，不是 state 模型                           |
| **Qwen + RMT（本模型）**               | 凍結 Qwen3-0.6B ＋ RMT memory/write/read 同一份權重        | 寫入的記憶張量（32×1024），`CoreState` 持久化＋hash 綁定           | **會**，答案由 core logits 解碼（跨回合 8/12 vs 0/12）    |
| **外部 LLM（Qwen2.5-1.5B / GPT 類）**  | 大預trained transformer                                    | KV cache／上下文／外部記憶庫，非模型自有持久化 state               | 會，且能力強（math 67.5／code 90）                        |

## 2. 在「數據生命」方向上的遠近

判準用契約 R1–R5：state 是否模型自有、是否持久化、是否 hash 綁定、是否有
`ai_step`/`al_step`、是否 T1/T4/T5 齊、是否自己產生答案。

| 架構                      | R1 state 模型自有    | 持久化 + hash                                   | 兩 step | T1/T4/T5                      | 自己生成答案                  | 距離                                               |
| ------------------------- | -------------------- | ----------------------------------------------- | ------- | ----------------------------- | ----------------------------- | -------------------------------------------------- |
| GRU / SSM                 | ✅                   | ✅（`CoreState` 最完整，跨進程 restart 也做過） | ✅      | **T1/T4/T5 全過（17 項）**    | ❌                            | **資料生命工程最完整**，但離「會說話」最遠         |
| TokenCache / TurnStore    | ✅                   | ✅                                              | ✅      | 各有量測                      | ❌                            | 工程完整、能力有限                                 |
| Qwen + RMT（本模型）      | ✅                   | ✅                                              | ✅      | T1 ✅、T4 ✅、T5 ✅（τ 校準） | **✅（小集合 fact）**         | **唯一同時有完整 state 生命 + 自己產生答案的架構** |
| token-SNN / ED3N / GARDEN | 部分（SNN 狀態）     | ❌                                              | ❌      | 無                            | ❌（WordSalad）               | 離資料生命遠，也離對話遠                           |
| TLN / 標準 LoRA           | ❌（0 mem key）      | ❌                                              | ❌      | 無                            | 部分（LoRA 會說話但無 state） | 對話尚可、資料生命幾乎沒有                         |
| 外部 LLM                  | ❌（state 不在權重） | 外部記憶，非模型 hash 綁定                      | ❌      | 無此契約                      | ✅ 強                         | 能力最強，但契約意義的資料生命最接近「沒有」       |

## 3. 所以誰比較近？

要分兩個問題，不能混：

1. **純以資料生命工程（state 持久化／hash／T1-T5）**：**GRU/SSM 最完整**——它們是最早為契約做出
   `CoreState`＋跨進程 restart＋T4/T5 的臂。
2. **以「同時有資料生命 + 會自己說話」**：**只有 Qwen+RMT**——
   GRU/SSM 有完整 state 生命但不會生成語言；外部 LLM 會說話但 state 不是模型自有、也沒有 hash 綁定與 T1/T4/T5。本模型是兩者的交集，只是交集裡的語言能力還很弱（小集合 fact、答案重複、核心分仍 0）。

一句話：**GRU/SSM 是資料生命的「工程典範」，Qwen+RMT 是資料生命與語言的「唯一交集」，外部 LLM 是語言的典範但資料生命上反而最不像契約**。

## 4. 因此核心分量測（本輪路 A）

把現成凍結題（knowledge 15／math 40／code 10）直接丟給 `QwenRMTStep`，用同一個
`score_item`——結果記在
`qwen_core_frozen.json`。這不新增自訂題、不改門檻、不改對外 0.00。它回答的是「核心在正式題上能不能答」，而不是「把 fact
gate 當核心分」。
