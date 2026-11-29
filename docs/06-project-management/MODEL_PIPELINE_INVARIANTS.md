<!--
  FILE_PATH: docs/06-project-management/MODEL_PIPELINE_INVARIANTS.md
  FILE_TYPE: documentation
  PURPOSE: 資料→訓練→生成 各階段的底層演算法、合理數值與不變量
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-28
-->

# 模型管線不變量（資料・訓練・生成）

> 這份文件提供**整體一致性**與**微觀細節**：任何階段都必須滿足對應的不變量，數值必須落在合理範圍。修改任一腳本前先對照本文，避免無止盡的單點修補。

## 0. 唯一權威的資料流

```
語料 (data/core_corpus/sessions.jsonl, 477k sessions, 206M tokens)
  → tokenizer (唯一，與模型綁定)
  → train (loss 只在答案 token；EOS 必計；memory write 有監督；BPTT 跨回合)
  → checkpoint (一份 weights + state projection/memory tokens)
  → generate (state 回合內固定；用同一 tokenizer 解碼；EOS 停止)
  → gate (real/zero/random state 消融 + 對話檢查)
```

任何時間點的 tokenizer 只有一個。混用兩個 tokenizer 會讓 pretrained
embedding 收到完全不同語意的 id（我方 BPE id 1=`<bos>`，Qwen id
1=`!`），是致命 bug。

## 1. 資料階段

| 項目             | 合理值                                     | 現況                                               | 判定 |
| ---------------- | ------------------------------------------ | -------------------------------------------------- | ---- |
| sessions         | > 100k                                     | 477,108                                            | ✅   |
| tokens           | > 100M                                     | 206,396,814                                        | ✅   |
| tokenizer 與模型 | **必須同一個**                             | 從頭模型用 32k BPE ✅；Qwen 混用 ❌ → 修           | ⚠️   |
| special tokens   | `<bos>/<eos>/<pad>/<unk>` 各一、id < vocab | BPE: 1/2/0/3；Qwen: 無 bos, eos=151645, pad=151643 | ⚠️   |
| 答案 loss 遮罩   | 只算答案 token，含最後 EOS                 | 已修 off-by-one                                    | ✅   |
| session 截斷     | 每回合 ≤ max_len//2，最多 4–6 turns        | 一致                                               | ✅   |

## 2. 訓練階段

| 不變量            | 合理值／理由                                                       | 現況                  |
| ----------------- | ------------------------------------------------------------------ | --------------------- |
| CE baseline       | ln(vocab)。32k→10.37；151k→11.93。loss 必須低於此才叫有學          | 32k 模型 loss 5–10 ✅ |
| EOS 必須進 loss   | 最後答案 token 不可被切片漏掉                                      | 已修 ✅               |
| write-memory 位置 | **序列尾端**，causal mask 下才看得到整句                           | 已修 ✅               |
| state 跨回合      | BPTT：一 session 一次 backward，梯度回流到 write                   | 已修 ✅               |
| state 回合內      | 固定，不可每 token 覆寫                                            | 已修 ✅               |
| write 監督        | CE(state→被教內容)，不是弱 MSE                                     | 已修 ✅               |
| synthetic 比例    | 0.15–0.2：太低 state 遺忘（0.1→4/30），太高過早 EOS（0.2→1 token） | 0.15 gate 21/30 ✅    |
| LR                | 微調 5e-5–2e-4；從頭 1e-3–2e-3                                     | 一致 ✅               |

## 3. 生成階段

| 不變量   | 合理值                                     | 現況                          |
| -------- | ------------------------------------------ | ----------------------------- |
| decode   | **必須用訓練時的同一 tokenizer**           | Qwen 版本混用 → 修            |
| stop     | 只在該 tokenizer 的 eos id 停              | BPE=2；Qwen=151645            |
| state    | 回合內固定（RMT）                          | 已修 ✅                       |
| 答案品質 | 完整代號 recall ≥ 8/30；自然語言不重複模板 | 代號 21–27/30 ✅；自然語言 ❌ |

## 4. 已發現的真問題與修復狀態

| #   | 問題                                       | 狀態                              |
| --- | ------------------------------------------ | --------------------------------- |
| 1   | state 被 detach，write 梯度斷              | ✅ 修（BPTT）                     |
| 2   | write-memory 放前面看不到整句              | ✅ 修（後置）                     |
| 3   | 雙重 special tokens                        | ✅ 修（add_special_tokens=False） |
| 4   | eval state 格式不符                        | ✅ 修                             |
| 5   | EOS off-by-one（最後 token 未訓練）        | ✅ 修                             |
| 6   | 不停／模板 loop                            | ✅ 修（EOS 進 loss）              |
| 7   | 從頭混語料稀釋 state                       | ✅ 修（curriculum）               |
| 8   | **Qwen RMT 混用 BPE id 與 Qwen embedding** | ❌ 待修                           |
| 9   | 自然語言 mode collapse（「这首歌」）       | ❌ 待查（修 #8 後重測）           |

## 5. 合理數值總表（2026-11-28 快照）

| 量                     | 合理值                          | 量測             |
| ---------------------- | ------------------------------- | ---------------- |
| 核心分（智能定義）     | 0.00/10（未被核心產生正確答案） | 0.00             |
| 系統分                 | 6.41/10（表層聚合，非智能）     | 6.41             |
| state gate real        | ≥ 8/30                          | 21–27/30         |
| state gate zero/random | 0/30                            | 0/0              |
| RMT 參數               | 59M（d512/l4/K32）              | 59M              |
| 語言 loss              | < ln(vocab) 且持續下降          | 5–10（收斂不足） |

## 6. 一份權重裡有 state 與語言，但兩者尚未在同一路徑驗證（2026-11-29）

`train_qwen_rmt.py`：Qwen3-0.6B 預訓練語言能力 + RMT memory
token/write/read 都在**同一份權重**內（base 凍結以省算力；memory 相關參數訓練）。

| 量                              | 結果                                                                                               |
| ------------------------------- | -------------------------------------------------------------------------------------------------- |
| state 消融（訓練時）            | real 23/30、zero 0、random 0，gate pass（recall 仍用硬編碼 id 1/2）                                |
| state 消融（上傳 adapter 重測） | real **26/30**、zero 0、random 0，gate **pass**（正確 Qwen special tokens）                        |
| 對話（**state=None**）          | 「天空為什麼是藍色的?」→ 散射解釋；「法國的首都是哪裡？」→「巴黎」；笑話有內容                     |
| 整合測試（**帶真 state**）      | 教「記住我的名字是小明。」再問「我叫什麼名字？」→ `M1M21` 重複；zero→亂碼；state=None→「我叫小明」 |
| 結論                            | state 只證明能記合成代號；**未證明能影響自然對話**，且真 state 反而破壞自然回答                    |

checkpoint：`data/models/angela_qwen_rmt`（gitignored）。訓練 8,000 步、XPU、每 500 步存 checkpoint；eval 必須用與訓練同一 PEFT 包裝和 Qwen
tokenizer。這是最接近「一份權重裡同時有語言與 state」的里程碑，但**尚非完成**：之前的對話樣本是在
`state=None`
下產生，只證明語言未被破壞；state 影響只在合成代號回想上量到。整合測試顯示真 state 會讓自然問答退化成代號字串，因此
**不能說「state 驅動了對話」**。下一步要把 write 監督從 36 字代號改為自然內容，並用「帶 state」的整合 gate 重新量測。

2026-11-29 續：訓練腳本的 `recall()` 仍硬編碼舊 BPE id `1`/`2`，已改正為 Qwen 的
`<|im_start|>`/`<|im_end|>`。上傳用的小 adapter（LoRA + mem/mem_write/
mem_readout，3,313,664 參數，12.68MB）以 `scripts/verify_qwen_rmt_adapter.py`
在**正確 special tokens** 下重測：real 26/30、zero 0、random 0（gate
pass）。adapter 已上傳 `Lin023/angela-qwen-rmt`；完整 2.3GB
checkpoint 只在本地。

2026-11-29 再糾正：先前引用的對話樣本（`散射解釋`／`巴黎`）生成時傳入的是
`state=None`，不是攜帶 state 的對話。整合探針（教自然事實→帶 state 問）的結果如表：real
state 輸出 `M1M21…`／`1B1A…` 代號循環，zero 為亂碼， `state=None`
反而答對「我叫小明」。代表 `mem_readout`
的 36 字 CE 監督把 state 訓練成「代號暫存器」，尚未成為可用的對話記憶。重現指令：
`python scripts/probe_stateful_dialogue.py`。HF card 已同步更正。

## 7. 修正：自然事實 write 監督 + 整合 gate 通過（2026-11-29）

`scripts/train_qwen_rmt_fact.py`：拿掉 36 字 `mem_readout`
CE；state 只透過語言頭、由 BPTT 從教導回合回流到提問回合學習。跑前登記 gate：real
≥12/30、delta ≥8、zero ≤5/30。

| 量            | 訓練時（4,000 步） | 獨立重測（不同種子、讀已存 adapter） |
| ------------- | ------------------ | ------------------------------------ |
| real state    | **30/30**          | **30/30**                            |
| zero state    | 0/30               | 0/30                                 |
| random state  | 0/30               | 0/30                                 |
| no-state 對照 | 0/30               | 2/30（少量先驗，但 state 仍必要）    |
| delta         | +30                | +30                                  |
| gate          | pass               | pass                                 |

- 獨立重測：`scripts/verify_qwen_rmt_fact_adapter.py --device cpu`，記錄
  `data/intelligence_reports/qwen_rmt_fact_adapter_verify.json`。
- 新 adapter：`data/artifacts/angela_qwen_rmt_fact_adapter/adapter.pt`
  （12.68MB，SHA-256 `46fc995a…dfcefe`），已上傳 HF 為 `adapter_fact.pt`，舊
  `adapter.pt` 標為 superseded。
- 限制：事實值是小集合、句子形式接近訓練模板；v1 換句話問（不同關係句式）只有 20/30。尚非通用記憶，核心分也未重測。

## 8. v2：不同關係句式的留出 gate（2026-11-29）

v1 在「表面变化、關係句式相同」的 gate 其實是 30/30——上一輪把「換句話問」測得太弱。v2 每種属性訓練兩套關係句式（「出生在…／來自哪裡」、「最愛吃…／愛吃什麼」等），gate 用**沒訓練過的第三套關係句式**。

跑前登記：real ≥24/30（v1 同 gate 20/30）、delta ≥16、zero ≤5。

| 量                       | 訓練時（2,000 步，從 v1 微調） | 獨立重測（不同種子、讀已存 adapter） |
| ------------------------ | ------------------------------ | ------------------------------------ |
| 留出關係句式 real        | **29/30**                      | **28/30**                            |
| zero / random / no-state | 0/0/0                          | 0/0/0                                |
| 原模板 real（無退化）    | —                              | **30/30**（none 2/30）               |
| 判決                     | pass                           | pass                                 |

- adapter：`data/artifacts/angela_qwen_rmt_fact_para_adapter/adapter.pt`
  （SHA-256 `9a95b60c…bf48`），已上傳 HF 為 `adapter_fact_v2.pt`
  並設為現行；v1 保留為 `adapter_fact.pt`、代號版保留為 `adapter.pt`。
- 獨立重測指令：`python scripts/verify_qwen_rmt_fact_adapter.py --heldout`。
- 仍是小集合、有限關係族；不是通用記憶，核心分未重測。

## 9. 合約介面與 T4/T5（2026-11-29）— 停止刷合成分數

方向檢查：前述 fact gate
26→30→28 是在同一合成任務上加分數，邊際效益遞減；需求錨點是
`AI_AL_SINGLE_CORE_CONTRACT` R1–R5。把 v2 adapter 包成合約
`CoreStep`（`QwenRMTStep`），補上之前缺的兩個 step 與 R4 的 T4/T5：

| 合約                    | 實作                                               | 量測                                                      |
| ----------------------- | -------------------------------------------------- | --------------------------------------------------------- |
| R1 一份權重 + 兩個 step | `ai_step`/`al_step` 共用 `weights_hash`            | `R1_shared_weights_hash=true`                             |
| R3 單一寫入者 + 拒絕    | `CoreState.save/load` 原子寫入；kind/hash 不符拒絕 | `R3_state_refusals=[CoreStateInvalid, CoreStateInvalid]`  |
| R4 T4 restart           | 存→載→同輸入                                       | 答「巴黎巴黎」（有內容但重複）；hash 不符時 load 拒絕     |
| R4 T5 cycle-switch      | `al_step(dt)` vs 不跑                              | 零時間 bitwise identity ✅；dt=7200s：不跑 8/12 → 跑 6/12 |

`al_step` 是**設計的**記憶衰減（向初始 anchors 收斂，`exp(-dt/tau)`），
**不是學到的**。tau 用過 3600/7200/10800/14400/21600/86400 實測：

- τ=3600/7200 → 記憶全洗掉（0/12），過度；
- τ≥14400 → 几乎不衰減（9–11/12），沒梯度；
- **τ=10800（3h）→ 8/12→6/12**，有梯度但不過度，設為預設。

指令：`python scripts/probe_qwen_rmt_contract.py --samples 12`。限制：T4 答案有重複、T5 梯度 2/12 在小樣本波動範圍；al_step 非學得；尚未接聊天路徑、核心分未重測。 Heart: 不再在合成 fact
gate 上刷分。

## 10. 跨回合整合（2026-11-29）— 不硬接全域聊天路徑

`stateful_runtime` 用 hash-bucket 佔位 tokenizer 且故意不寫回覆；把
`QwenRMTStep`
直接塞進去會餵垃圾 token、並可能把表層答案冒名為 core（合約禁止的錯）。因此改做有界的整合形狀驗證：

`scripts/probe_qwen_rmt_cross_turn.py`：

- 回合 1：真 Qwen token 教新事實 → `ai_step` → `CoreState.save`
  （prompt 不含事實）。
- 回合 2：`CoreState.load`（weights_hash 檢查）→ `attach` → 真 token 問 →
  **由 core 自己的 logits 解碼答案**（不是模板、不是查表）。
- 結果（12 題，留出關係句式）：帶 state **8/12**、無 state 對照
  **0/12**、state 持久化 `true`。
- provenance 如實記
  `reply_produced_by=core logits`、`counted_in_intelligence_score=false`。

限制：答案有重複（「紅紅色的」「巴黎巴黎」）；尚未計入核心分、未接全域聊天路由。下一步只在「能安全歸因給 core 且不傷生產回覆」的條件下考慮計入。

### 10.1 為什麼不自動計入核心分（需人為決定）

`is_core_backend()` 已含 `qwen`，且跨回合答案由 core
logits 自己產生，表面上看可以計入。但 `report_intelligence.py`
的核心分只認 benchmark `details` 裡每題的 `backend` +
`passed`（dialogue/boundary 維度）；獨立 probe 不在那個 path 上。要計入就必須把它做成正規 benchmark 臂，這會把對外核心分從 0.00 改成非零——是量測定義的改動，不是接線 bug，因此不默默做。留下明確決定點給人為裁決。

## 11. 2026-11-29 晚：28/30 不是終點，read gate 才是

更新（不改寫前面時間軸）：

1. **同一份 28/30
   adapter 在正式凍結題（math/knowledge/code）0/65，且答案全空。**
   不是答錯，是 core 直接 stop（`qwen_core_frozen.json`）。
2. 診斷定位（`qwen_empty_diagnosis.json`、`qwen_mem_ablation.json`）：裸 Qwen/LoRA-only 用同一 prompt 格式非空 14–15/15 且答案正確；只有加上訓練出的
   `mem` anchors 才 first-EOS 15/15。zero/random
   state 會開口但吐字詞湯——不是解答。→
   **根因是固定 anchor 每題都注入、模型沒學會「何時讓 memory 介入」**，不是規模、不是 LoRA 蓋語言、不是 prompt 單獨造成。
3. RMT 論文（NeurIPS 2022）與 MEMORYLLM（ICML 2024）查證後，修法 A
   = 學到的 sigmoid read
   gate（`scripts/train_qwen_rmt_gate.py`）。跑前登記雙向門檻：fact 留出 ≥24/30
   **且** 正式題非空>0 **且**
   正確>0（防止「全空→字詞湯」被當成修好）。1 步 smoke：fact
   **27/30**、正式題非空 **15/15**、正確
   **9/15**，三項皆過。2,000 步訓練在跑，完成後要獨立驗證才算數。
4. 跨架構狀態容器方向見
   `CROSS_ARCH_STATE_CONTAINER_PLAN_2026-11-29.md`；P0（把一般題修好）是 P1–P4 的前置，不是可選。

**因此**：28/30 仍是正确的合成 fact 泛化結果，但**不能再被當成「模型已可用」的證據**；它只證明 state 能記小集合 fact。核心分未改，仍是 0.00。

## 12. Read gate 獨立驗證通過（2026-11-29）

2,000 步訓練（in-memory）與**獨立驗證**（不同種子 `20261201`、讀已存12.68MB
adapter、gate ON）兩面都過：

| 量                | v2（舊） | gate 訓練          | gate 獨立驗證                            |
| ----------------- | -------- | ------------------ | ---------------------------------------- |
| fact 留出關係句式 | 28/30    | 27/30              | **26/30**                                |
| 正式題非空        | **0/65** | 15/15（knowledge） | **65/65**                                |
| 正式題正確        | 0/65     | 10/15（knowledge） | **26/65**（knowledge 10/math 13/code 3） |

跑前登記的雙向門檻（fact ≥24 且非空>0 且正確>0）全過。HF 現行改為
`adapter_gate.pt`（SHA-256
`38220408d61bccc88b28499586042289285089591e39aea97f46d9e37617aeb2`，下載 hash 比對一致）；v2/fact/代號版皆標 superseded。

**誠實限制**：26/65 正確率仍低；這修的是「全空」，不是核心分。核心分仍
**0.00/10**——`report_intelligence` 只認 benchmark
details 的 backend+passed，獨立 adapter 沒接進去，且改它屬人為量測定義決定。是否計入待裁決，見
`CORE_SCORE_DECISION.md`。
