<!--
  FILE_PATH: docs/06-project-management/MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md
  FILE_TYPE: research audit (R0)
  PURPOSE: evidence inventory and executability audit for the Model-Shell / parameterized persistent-state research plan; no model run
  STATUS: R0 complete; no experiment executed, no code changed
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-16
-->

# Model-Shell R0 證據盤點與研究可執行性審計（2026-12-16）

> **R0 ONLY／DOCUMENT AUDIT／NOT A MODEL RESULT**
>
> 本報告只做三件事：核對權威研究計畫、把既有證據分級、找出測試類型錯誤與假陽性風險，並提出正式執行協定與 R1 預註冊草案。
>
> 本輪**沒有**載入模型、沒有訓練、沒有重跑任何歷史實驗、沒有修改程式、沒有碰硬體、沒有擴大其他 repository 的工作，也沒有修改
> [MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md](MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md)。
>
> 證據分級沿用原計畫 §0：
> **E1** 真實模型實驗直接證明；**E2** 程式測試證明；**E3** 設計／推論；**E4** 未證明／待驗證。
>
> 一條規則先寫在前面：**E2 的「測試通過」不是 E1 的「模型會」；E1 的「輸出有變」也不是「狀態可解碼或有用」。**

---

## 0. 範圍、方法與工作樹快照

### 0.1 權威輸入

- 研究計畫：[MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md](MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md)（617 行，讀完全文）。
- 跨專案協調：[THREE_REPO_RESEARCH_PROGRAM_2026-12-14.md](THREE_REPO_RESEARCH_PROGRAM_2026-12-14.md)。
- RMT 證據鏈：[RMT_EXPERIMENT_READY_2026-12-14.md](RMT_EXPERIMENT_READY_2026-12-14.md)、[RMT_EVIDENCE_INDEX_2026-12-13.md](RMT_EVIDENCE_INDEX_2026-12-13.md)、[RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md](RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md)、[RMT_P0_P1_EXECUTION_REPORT_2026-12-14.md](RMT_P0_P1_EXECUTION_REPORT_2026-12-14.md)、[RMT_P2_INIT_AB_PREREG_2026-12-14.md](RMT_P2_INIT_AB_PREREG_2026-12-14.md)、[RMT_P2_INIT_AB_REPORT_2026-12-14.md](RMT_P2_INIT_AB_REPORT_2026-12-14.md)、[RMT_P3_SINGLE_FACT_PREREG_2026-12-14.md](RMT_P3_SINGLE_FACT_PREREG_2026-12-14.md)、[RMT_P3_SINGLE_FACT_REPORT_2026-12-14.md](RMT_P3_SINGLE_FACT_REPORT_2026-12-14.md)、[RMT_P4_EOS_DIAGNOSIS_REPORT_2026-12-14.md](RMT_P4_EOS_DIAGNOSIS_REPORT_2026-12-14.md)、[RMT_P5_CONTROLS_PREREG_2026-12-14.md](RMT_P5_CONTROLS_PREREG_2026-12-14.md)、[RMT_P5E_FORMAL_PREREG_2026-12-14.md](RMT_P5E_FORMAL_PREREG_2026-12-14.md)、[RMT_P5F_POSITION_PREREG_2026-12-14.md](RMT_P5F_POSITION_PREREG_2026-12-14.md)、[RMT_ROOT_CAUSE_AND_EXPERIMENT_SCHEDULE_2026-12-14.md](RMT_ROOT_CAUSE_AND_EXPERIMENT_SCHEDULE_2026-12-14.md)、[RMT_FACTOR_TABLE_2026-12-13_v2.md](RMT_FACTOR_TABLE_2026-12-13_v2.md)、[RMT_DIAGNOSTIC_REPORT_2026-12-13.md](RMT_DIAGNOSTIC_REPORT_2026-12-13.md)、[RMT_ORACLE_DECODE_REPORT_2026-12-14.md](RMT_ORACLE_DECODE_REPORT_2026-12-14.md)、[RMT_POSITION_AUDIT_AND_LITERATURE_2026-12-14.md](RMT_POSITION_AUDIT_AND_LITERATURE_2026-12-14.md)。
- 核心契約與研究主線：[AI_AL_SINGLE_CORE_CONTRACT.md](AI_AL_SINGLE_CORE_CONTRACT.md)、[SESSION_STATE_OWNERSHIP_2026-12-13.md](SESSION_STATE_OWNERSHIP_2026-12-13.md)、[MODEL_PIPELINE_INVARIANTS.md](MODEL_PIPELINE_INVARIANTS.md)、[CROSS_ARCH_STATE_CONTAINER_PLAN_2026-11-29.md](CROSS_ARCH_STATE_CONTAINER_PLAN_2026-11-29.md)、[SSCE_RESEARCH_CHARTER_2026-11-30.md](SSCE_RESEARCH_CHARTER_2026-11-30.md)、[RESEARCH_LITERATURE_MAP_2026-11-30.md](RESEARCH_LITERATURE_MAP_2026-11-30.md)、[DUTY_LIFE_PLAN_2026-11-29.md](DUTY_LIFE_PLAN_2026-11-29.md)、[LAYER_SEPARATION.md](LAYER_SEPARATION.md)、[STATE_LAB_RESULTS_2026-12-01.md](STATE_LAB_RESULTS_2026-12-01.md)。
- 程式與測試（只讀）：[core_state.py](../../apps/backend/src/ai/core/core_state.py)、[qwen_rmt_step.py](../../apps/backend/src/ai/core/qwen_rmt_step.py)、[stateful_runtime.py](../../apps/backend/src/ai/core/stateful_runtime.py)、[stateful_decoder.py](../../apps/backend/src/ai/core/stateful_decoder.py)、[dsdc_trigger.py](../../apps/backend/src/ai/core/dsdc_trigger.py)、[ustate.py](../../apps/backend/src/ai/core/ustate.py)、[state_adapter.py](../../apps/backend/src/ai/core/state_adapter.py)、[state_rollback.py](../../apps/backend/src/ai/core/state_rollback.py)、[test_stateful_runtime.py](../../tests/ai/test_stateful_runtime.py)、[test_qwen_rmt_slot_write.py](../../tests/ai/test_qwen_rmt_slot_write.py)。

### 0.2 方法

1. 對每個計畫 claim 找實際文件／程式／測試，不從檔名推斷內容。
2. 每個證據保留它的任務、模型、狀態表示、decoder、樣本、seed、指標、門檻、控制與限制。
3. 先問「這個測試類型是否可能回答這個問題」，再問「結果是什麼」。
4. 無法追溯的欄位標 `unknown`，不補值。
5. 不重跑歷史實驗；本報告的所有數字都是引用，不是新量測。

### 0.3 工作樹快照（R0 寫入前）

```text
branch: main
HEAD:   527411d3f76b1309c29f7ebf45f35681b7288390
```

`git status --porcelain=v1`：

```text
 M apps/backend/src/ai/core/qwen_rmt_step.py
 M apps/backend/src/ai/core/stateful_decoder.py
 M apps/backend/src/ai/core/stateful_runtime.py
 M tests/ai/test_stateful_runtime.py
?? apps/backend/src/ai/core/dsdc_trigger.py
?? docs/06-project-management/MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md
```

前五項是使用者既有工作，本輪只讀取，未格式化、未 stage、未覆蓋、未刪除。受保護檔案的 SHA-256 見附錄 A。
`MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md` 在寫入前不存在（`ABSENT`）。

---

## 1. 研究計畫可執行性審計

### 1.1 整體判定

| 問題 | 判定 | 理由 |
| --- | --- | --- |
| 研究命題是否清楚？ | **是，但有一個命題的虛無假設不成立** | H1–H7 都有明確比較對象；H8 的 H0 寫成「壓縮率越高，utility 必然越低或越高」，不是可檢定的單一虛無假設。 |
| 假說是否可反駁？ | **大部分可，但多數缺事前數值門檻** | H1–H7 有方向性否證條件；「明顯」、「顯著」、「改善」沒有定義。 |
| R0 是否可操作？ | **是** | 只要求分級、來源與 unknown；本報告即為產物。 |
| R1 是否可操作？ | **有條件** | text／schema 臂可執行；latent 臂只有在 runtime 真能注入 tensor 時才可執行，否則必須標 N/A。 |
| R2 是否可操作？ | **部分** | bootstrap vs no-state 可做；bootstrap vs model-initiated 需要 `model_request` producer，目前不存在。 |
| R3 是否可操作？ | **有條件** | 需要成對的 `(state, 目標行為)` 與可訓練 decoder；目前只有部分容器介面。 |
| R4 是否可操作？ | **是，但需先定義 restore 門檻** | `CoreState` 的拒絕／版本契約已有 E2；E1 的 restore 效用未測。 |
| R5 是否可操作？ | **是，但先要隔離 RC-12** | 已知 slot metadata 跨 session 共用；不先隔離，交錯 A/B 的結果不可解釋。 |
| R6 是否可操作？ | **目前不可** | 沒有跨模型功能測試；Universal/Native adapter 只有設計與部分資料連續性。 |
| R7 是否可操作？ | **目前不可** | R1–R6 尚未各有可判讀結果；且 R2 的請求通道未存在。 |
| G0 是否可宣告通過？ | **有條件通過** | 核心 claim 已分級；但原計畫有一個數字需修正（見 D-05），修正前不得把它當已定案。 |

### 1.2 假說逐條審計（H1–H8）

| ID | 命題是否清楚 | 否證條件是否可操作 | R0 判定 | 需要補什麼 |
| --- | --- | --- | --- | --- |
| **H1 Bootstrap** | 是：bootstrap 首接觸 vs 模型自行檢索 | 部分。「bootstrap ≤ model-initiated」需指定指標（utility 或回合數）與非劣性邊界 | **部分可操作** | 先定義主要終點；model-initiated 臂目前缺請求通道，只能先做 bootstrap vs no-state |
| **H2 Representation** | 是：matched information／budget 下比較表示 | 部分。資訊量如何匹配未定義，容易循環 | **有條件可操作** | 用「名目資訊」與「實際可重建資訊」雙軌；實際資訊需由獨立 probe 估計 |
| **H3 Decoder necessity** | 是：任意 latent 需要 decoder／adapter 或架構支援 | 是。「凍結任意向量在沒有 decoder 下仍高於 chance 且 ablations 成立」可測 | **可操作** | 需先定義 chance、任意向量的分布與 held-out 切分 |
| **H4 Continuity** | 是：state vs append-only summary | 部分。「restore 後掉到 baseline」可測；「summary 同等或更好」需門檻 | **有條件可操作** | 定義 restore 門檻、遺忘曲線與 baseline |
| **H5 Portability** | 是：Universal+Native vs text | 部分。否證條件「只有 bytes 可載入但 utility 0」是失敗的一種，不是完整比較 | **有條件可操作** | 需 matched task／budget 與 held-out 組合；目前無跨模型功能測試 |
| **H6 Separation** | 是：層間契約可分離、失敗可歸因 | 部分。「同一個錯誤無法判定來源」需故障注入矩陣 | **可操作（設計層）** | 定義 store／decoder／runtime／host 的可區分錯誤簽章 |
| **H7 Request channel** | 是：DSDC observation 能否區分模型請求與普通回傳 | **不對稱**。目前只能證明「普通回傳不被當請求」；「請求可被攜帶」需要 producer | **單邊可操作** | H0 應改寫成「在沒有 producer 時，不得從 observation 推論模型請求」 |
| **H8 Compression vs information** | 概念是：壓縮率不是中介變數，資訊損失才是 | **否**。H0 不是單一虛無假設；兩個否證條件方向互相重疊 | **不可操作** | 改寫成「在固定資訊量下，壓縮率對 utility 的中介效果為 0」並定義資訊損失的操作化 |

### 1.3 階段與閘門審計（R0–R7、G0–G7）

| 階段 | 依賴 | 放行條件（原文摘要） | 是否可操作 | 問題 |
| --- | --- | --- | --- | --- |
| **R0** | 無 | G0：所有核心 claim 已分級；沒有重跑歷史實驗 | **是** | 本報告完成分級；但需先修正 D-05 的數字。 |
| **R1** | R0 | G1：至少兩個表示可比；沒有 budget 不匹配；門檻已凍結 | **有條件** | 「至少兩個表示可比」不要求正控制通過，可能讓無效量測放行。 |
| **R2** | R0 | G2：bootstrap 改善 utility 或減少回合，且不增加 stale 錯誤 | **部分** | model-initiated 臂缺 producer；「改善」無數值門檻。 |
| **R3** | R1 | G3：held-out 顯著高於 random 與 zero-state | **有條件** | 「顯著」未定義檢定、n、效果量；需事前凍結。 |
| **R4** | R3、R2（圖上未明示） | G4：restore 高於事前門檻；沒有靜默重置；衝突被拒絕 | **有條件** | restore 門檻尚未訂；依賴圖沒有畫出 R3→R4，但 decoder 是 R4 讀回的前提，需澄清。 |
| **R5** | R4 | G5：交錯結果等於單獨結果 | **是** | 與 §F.2「R5 必須先解決或隔離」措辭循環；隔離測試本身就是 R5。 |
| **R6** | R5 | G6：held-out functional continuity 過門檻 | **目前不可** | 沒有跨模型 adapter 與功能測試；門檻未訂。 |
| **R7** | R1–R6 | G7：事前門檻；每個 claim 標 E1–E4 | **目前不可** | 若 R2 包含請求通道，R7 會被永久阻塞；應允許「該臂 N/A」但有明確理由。 |

### 1.4 原計畫的缺陷清單（只提出，不改寫原計畫）

| ID | 位置 | 問題 | 為何重要 | 建議修正 |
| --- | --- | --- | --- | --- |
| **D-01** | 原計畫 §A.3 H8 | H0 寫成「壓縮率越高，utility 必然越低或越高」，不是單一虛無假設 | 無法判定何時否證 | 改成「在固定實際資訊量下，壓縮率不預測 utility；utility 差異由資訊損失解釋」 |
| **D-02** | §G G1–G7 | 多數門檻是「明顯」、「顯著」、「事前門檻」 | 事後容易移動標準 | 每階段預註冊一個主要終點、一個效果量、n、seed 與判定規則 |
| **D-03** | §G R2、§E.1 DSDC | 把「bootstrap vs model-initiated」與「接收點 observation」放在同一階段 | 模型請求通道目前沒有 producer，會讓 R2 無法結案 | R2a：bootstrap vs no-state；R2b：通道負控制；R2c：等 producer 存在後才做模型請求 |
| **D-04** | §F.2 | 「R5 必須先解決或隔離 SESSION_STATE_OWNERSHIP」 | 循環：隔離測試就是 R5 | 改成「R5 第一子階段是先建立 per-session 隔離測試；未隔離前不得宣稱多 session 延續」 |
| **D-05** | §E.1 LRT 列 | 寫「v2 … R4 `10/30` < 門檻 12」 | 10/30 是**已作廢的 v1**；可信的 v2 是 R4 **5/30**。結論（最小版失敗）不變，但數字錯誤 | 改成「v2：R1 5/30、R4 5/30、fact 5/30；門檻 R4≥12／R1≥24／fact≥24」 |
| **D-06** | §M.2 第 2 條 | 「有 state vs 無 state 造成可重現的運算差異」 | 只證明「有影響」，仍可能把 EOS／位置效應當成有用狀態 | 增加「差異必須在 task utility 或預先指定的 probe 上重現，且排除 EOS／位置／模板」 |
| **D-07** | §H.2 資訊匹配 | 用同一組 frozen probe「從每個表示都能回答相同問題」來匹配資訊 | 若 probe 本身需要 decoder，就把待測能力放進匹配條件，形成循環 | 分開「名目資訊」（輸入的事實集合）與「實際可重建資訊」（獨立 encoder＋decoder 的 held-out probe） |
| **D-08** | §A.3 H7 | H0「目前即可區分」 | 目前只有 observation，沒有 request producer；H0 無法被測 | 改寫成單邊命題：「沒有 producer 時，observation 不得被解讀為模型請求」 |
| **D-09** | §M.1 第 3 條 | 「held-out 可辨識」未定義切分單位 | 同一 session／同一事實的相鄰樣本會洩漏 | 明定 session-level 或 fact-level split，並先凍結 |
| **D-10** | §M.3 功能連續性 | 「不是靠重新提示或重算」 | 無法從結果區分是否偷偷重算 | 要求保存載入、注入、prompt 與計算預算的 audit log |

---

## 2. 歷史研究證據清單（Ledger）

> 以下只列本 Session 實際讀到、能連到文件的證據。`local` 表示報告在本機、未版控；乾淨 clone 可能不存在（見 [RMT_EVIDENCE_INDEX_2026-12-13.md](RMT_EVIDENCE_INDEX_2026-12-13.md)）。分類 A–F 的定義見 §5。

### 2.1 模型實驗（E1）

| ID | 來源／實驗 ID | 任務與被測能力 | 模型／state／decoder | 條件、n、seed | 指標與實際結果 | 正／負控制 | 限制 | 等級／分類 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **EV-01** | RMT P2 初始化 A/B（[報告](RMT_P2_INIT_AB_REPORT_2026-12-14.md)／[預註冊](RMT_P2_INIT_AB_PREREG_2026-12-14.md)） | 單一事實 teach→ask；初始化敏感度 | Qwen3-0.6B＋RMT adapter `angela_key_channel`；state `[1,128,1024]`；base LM head；`mem_gate` 純量 | 8 samples×4 facts=32 queries／臂；seed 20261214；XPU；`empty_init` zeros vs mem；輸出 `rmt_oracle_decode_init_{zeros,mem}_2026-12-14.json`（local） | TF value mean logprob：zero_memory −15.89（兩臂相同）；full_memory −4.63（zeros）／−5.63（mem）；EOS 在 mem 下更差；free contains 0–7/32 | 正：zero→full 有大幅 TF 差；負：zero_memory／random_slot；Oracle 多臂 | n=32、單 seed、單 adapter；checkpoint 未記錄訓練 `empty_init`（RC-10）；F1、F3、F6、F7 仍成立 | **E1／F＋D**：支持「此 adapter 下初始化不是主要解釋」，不支持一般能力 |
| **EV-02** | RMT P3 單事實辨識性（[報告](RMT_P3_SINGLE_FACT_REPORT_2026-12-14.md)／[預註冊](RMT_P3_SINGLE_FACT_PREREG_2026-12-14.md)） | 單一事實寫入後，5 候選值排序；自由生成 | 同上；`empty_init=zeros`；候選評分為 teacher-forced value tokens（不含 EOS） | n=8；seed 20261214；輸出 `rmt_single_fact_ranking_2026-12-14.json`（local） | full top-1 3/8（隨機 20%）、平均 rank 2.375；zero 0/8、rank 3.125；有 state 兩臂 free 空輸出 7/8 | 正：zero；負：oracle_raw、random_slot（但兩者退化） | n=8、單 seed；單事實只寫 slot 0 → oracle≡full、random≡zero；無統計檢定 | **E1／F＋C＋D**：弱正向訊號；控制臂退化是設計錯誤，不是表示失敗 |
| **EV-03** | RMT P4 立即 EOS 診斷（[報告](RMT_P4_EOS_DIAGNOSIS_REPORT_2026-12-14.md)） | 有 state 時首 token 為何是回合結束符 | 同上；只看第一步 next-token；多種輸入組裝與 state 變體 | 4 samples；輸出 `rmt_eos_diagnosis_2026-12-14.json`、`rmt_state_semantics_2026-12-14.json`、`rmt_state_content_2026-12-14.json`、`rmt_numeric_boundary_2026-12-14.json`（local） | EOS 機率 0.75–0.955；10/12 條件 rank 1；熵 0.3–1.7 vs 2–6.4；無 NaN／Inf；確認句語義、長度、state 量級、事實內容都不是充分解釋；位置輪換 EOS 0.750→約 0 | 正：zero state；負：wrong fact、neutral key、scaled state、slot roll | 4 samples；位置與距離共變；adapter 訓練來源不可追溯；只定位到 readout 交互作用，未定位根因 | **E1／F＋D**：支持「非空 state 經現行讀取路徑提高 EOS」，不支持值可解碼 |
| **EV-04** | RMT Oracle decode 8×4（[報告](RMT_ORACLE_DECODE_REPORT_2026-12-14.md)） | 在理想 slot 身分下，state 是否保留值資訊；TF vs free | 同上；Oracle 臂保留正確 slot、其餘歸零 | 8×4=32 queries／臂；seed 20261214；`empty_init=zeros`；輸出 `rmt_oracle_decode_2026-12-14.json`（local） | TF mean logprob zero −11.251、full −5.166、oracle −5.082；free 命中 1／3／2 of 32；oracle 空答案 23/32 | 正：zero；負：oracle、random（P2 才有 random） | 小樣本、單 seed；oracle 無量級匹配（F1）；歸零 OOD（F7）；`empty_init` 不一致 | **E1／F＋D**：支持「state 改變 TF 機率」，不支持「slot 選擇是主要瓶頸」或「值可解碼」 |
| **EV-05** | 版本契約 probe（[RMT_EXPERIMENT_READY](RMT_EXPERIMENT_READY_2026-12-14.md) §1） | 版本競爭：raw（v1+v2 都寫） vs resolved（只寫 current） | Qwen RMT adapter；state 為 memory slots；store 是 Python dict | 30 samples×4 facts=120 題／臂；輸出 `version_contract.json`（歷史 local） | current hit 26/120→47/120；舊值洩漏 24→14；集合外 72→32；neither 59；預登記門檻 80/120 | 正：raw vs resolved；無 zero-state 臂 | 系統原型：fact identity 已知、store 是 dict；不是模型學會身分解析 | **E1／F**：只支持「版本外置可減少競爭」，不支援模型記憶能力 |
| **EV-06** | 槽位位置審計（[位置審計](RMT_POSITION_AUDIT_AND_LITERATURE_2026-12-14.md)、[P4 §11](RMT_P4_EOS_DIAGNOSIS_REPORT_2026-12-14.md)） | 同一內容換 slot 位置對輸出的影響 | 同上；read block 固定 128 位置；無顯式 position_ids | 單一固定樣本（巴黎、slot 0）＋ cyclic roll 0/1/2/3 | EOS 機率 0.750／0.611／0.354／1.39e-5；shift 3 時 argmax 變 gold | 正：shift 0；負：其他 shift | 單樣本；絕對位置與相對距離共變（H1／H2 不可分） | **E1／F＋D＋B**：支持「位置效應很強」，不支持一般化到四槽都有內容 |
| **EV-07** | P5-A 控制組退化（[P5 控制預註冊](RMT_P5_CONTROLS_PREREG_2026-12-14.md) §1） | 為何 oracle／random 與 full／zero 相同 | 同上 | 8/8 樣本 `nonzero_slots=1`；引用 EV-02 的 JSON | 單一事實只寫 slot 0；oracle_raw 遮罩唯一非零槽≡full；random 遮罩空槽≡zero；名次 8/8 相同；分數差約 8e-5（XPU 非確定性） | 無新控制 | 是設計造成，不是模型結果 | **E1／C**：控制退化不能當表示失敗 |
| **EV-08** | P5 乾跑（[P5 控制預註冊](RMT_P5_CONTROLS_PREREG_2026-12-14.md) §6） | 四槽都有內容時，目標事實是否可辨識 | 同上；目標＋3 干擾，四槽寫滿 | 4 samples；XPU；輸出 `rmt_single_fact_controls_dryrun_2026-12-14.json`（local） | top-1：zero 0/4、target_only 3/4、target+distractors 3/4、oracle 3/4、random 2/4、distractors_only 2/4；gold lp −14.09／−8.02／−2.06／−8.02／−8.26／−3.88；target_only／oracle／random free 空輸出 4/4 | 正：非退化檢查通過；負：zero、random | n=4；`target_only` 與遮罩臂自由生成無效；`distractors_only` 的 gold lp 明顯高於 zero → 非空 state 的通用效果需當主要對照 | **E1／F**：支持「控制設計可非退化」，不支援能力結論 |
| **EV-09** | MODEL_PIPELINE_INVARIANTS 的 state gate 與整合（[文件](MODEL_PIPELINE_INVARIANTS.md) §5–§6） | 同一份權重內 state 是否能影響合成代號回想；是否影響自然對話 | Qwen3-0.6B＋RMT；`mem`／`mem_write`／`mem_readout` | 30 題 gate；adapter 重測不同 seed；輸出見文件記載 | state gate real 26/30、zero 0/30、random 0/30；真實 state 下自然問答退化成代號字串（`M1M21…`），`state=None` 反而答對「我叫小明」 | 正：real；負：zero、random、no-state | 合成代號集合、封閉模板；不是通用記憶；`mem_readout` 36 字 CE 把 state 變成代號暫存器 | **E1／F**：支持「state 可影響合成回想」，同時是「state 反而傷害自然對話」的直接線索 |
| **EV-10** | BM25 鏡子（[SSCE 章程](SSCE_RESEARCH_CHARTER_2026-11-30.md) §13） | 多事件 fact 題：完整歷史 vs BM25 檢索 vs 內部 RMT state | 同一批題、同種子；RMT state vs 外部檢索 | 30 題 | A 完整歷史 27/30；B BM25 11/30；C 內部 state 7/30；`state_beats_bm25:false` | 跑前規則：C≤B 則 state 價值不在檢索正確率 | 單一任務、n=30；不代表跨 session／跨模型 | **E1／F（窄命題可視為 A）**：在此任務上 state 沒有勝過簡單檢索；不能推論 latent state 家族不可能 |
| **EV-11** | Tiered State codebook（[STATE_LAB_RESULTS](STATE_LAB_RESULTS_2026-12-01.md) §36–§41） | 可學習離散碼／hash codebook 能否泛化到未見配對 | `TieredAdapter`；codebook 在 adapter 私有 dict；tensor 是指標 | seen 30 抽樣、unseen 30 抽樣；chance 0.25 | seen 30/30；unseen 0/30；裁決 lookup-table | 正：seen；負：unseen | 固定 vocabulary；不是模型語意能力 | **E1／A（窄命題）＋F**：對「hash codebook 能內容泛化」是真正反證；對「容器可保存 provenance」只支持窄命題 |
| **EV-12** | LRT 未訓練（[DUTY_LIFE_PLAN](DUTY_LIFE_PLAN_2026-11-29.md) §203–204） | 重用 hidden state 當 recurrent memory，不展開 memory token | RMT vs LRT 投影；未訓練 | 同一 probe；30 題 | RMT 25/30、序列 72.8；LRT 0/30、序列 8.8 | 正：RMT；負：LRT 未訓練 | 未訓練不是架構上限；文獻說需要 interleaved parallel training | **E1／F**：支持「未訓練 LRT 不可用」，不支持 LRT 方向失敗 |
| **EV-13** | LRT v1（[RESEARCH_LITERATURE_MAP](RESEARCH_LITERATURE_MAP_2026-11-30.md) §9） | 最小 LRT latent 訓練 v1 | 1M `latent_proj`、300 步、凍結 base | 同 probe、seed 20261206 | R1 8/30、R4 10/30、fact 8/30 | 門檻 R4≥12、R1≥24、fact≥24 | **probe 與 training 都沒真正跨回合傳遞 latent** | **E1／C**：方法無效，數字作廢，不得引用為 LRT 失敗 |
| **EV-14** | LRT v2（[RESEARCH_LITERATURE_MAP](RESEARCH_LITERATURE_MAP_2026-11-30.md) §9.1） | 修正跨回合傳遞後的最小 LRT | 同上；v2 probe | 同 probe、seed 20261206 | R1 5/30、R2 4/30、R4 5/30、fact 5/30、序列 11.5；門檻 R4≥12／R1≥24／fact≥24 | 正：sweet adapter（R1 30/30、R4 6/30）；無 matched 大算力臂 | 1M 參數、300 步、單一 probe；不是 LRT 論文規模 | **E1／F＋D**：最小版不足；不是「LRT 方向不可能」 |
| **EV-15** | 跨模型 reader（[SSCE 章程](SSCE_RESEARCH_CHARTER_2026-11-30.md) §11–§12.1） | 同一 canonical state 序列化成兩個 native 格式，reader 能否讀出 | `UStateAdapter`；同一 dim 256；「gru/ssm」只是格式標籤 | 4 key×4 value；held-out 只換抽樣順序；400 步 | A 30/30、B 30/30、gap 0 | 門檻 A≥24、B≥24、gap≤3 | 不是兩個神經架構；固定 universe；後續 §12.1 已自我更正 | **E1／B＋F**：只支持「小型 reader 能讀固定格式」，不支持跨模型功能連續 |
| **EV-16** | 可定址 slot memory（[AI_AL 契約](AI_AL_SINGLE_CORE_CONTRACT.md) §46） | 同一個 state 開可寫槽，查詢用位址讀 | `SlotMemoryCore`；4 slots；134,124 參數 | 同一份切分；dev／held-out | dev exact 0.0007、held-out 0.0000；read probe 0.589／0.593 字元；`distinct_read_slot_rate` 0.0000／0.0003；`read_cosine_between_asks` 0.9998；store 消融臂 held-out 0.1233 | 正：單組 state content 0.995（不同模型版本／設定）不是同臂；負：store ablation | 選取與接線壞；不是「沒寫進去」 | **E1／F＋C**：支持「此結構選不出來」，不是「可定址記憶不可能」 |

### 2.2 程式、契約與設計（E2–E4）

| ID | 來源 | 證明了什麼 | 條件與範圍 | 限制 | 等級／分類 |
| --- | --- | --- | --- | --- | --- |
| **EC-01** | RMT 容器審計（[文件](RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md)） | state `[1,128,1024]` FP32=512 KiB；`slot_keys` 16 KiB；`slot_lru` 32 B；每樣本約 528 KiB＋計數器；`mem_readout` 未在 probe 路徑呼叫；`mem_gate` 是純量縮放；`use_cache=False` | 只讀程式與 checkpoint | 容量≠有效資訊量；1024 維能否表達事實未知 | **E2／F**：支持容器事實，不支持能力 |
| **EC-02** | Session 狀態所有權（[文件](SESSION_STATE_OWNERSHIP_2026-12-13.md)） | `slot_keys`／`slot_lru`／`_write_count` 掛在 model instance；交錯／並行 session 共享；`_write_count` 永不重置；嚴格 xfail 測試存在 | 靜態追蹤＋測試規格 | 未修；不能把 xfail 當 pass | **E2／F＋C**：真正的生命週期缺陷，但不是模型能力失敗 |
| **EC-03** | T0-C／T0-D／T0-E（[測試](../../tests/ai/test_stateful_runtime.py) 589、728、826 行起） | runtime 每回合一次 `ai_step`、gap 先 `al_step`；observation schema；普通回傳不是 trigger；replacement core 的回傳 state 會被保存；非法回傳被拒絕且舊 state 保留 | instrumented `SSMCore`＋monkeypatch replacement wrapper | 不是真實 `QwenRMTStep` 的模型語義；`al_step` 回傳在 snapshot 前被接受（[stateful_runtime.py](../../apps/backend/src/ai/core/stateful_runtime.py) 610 vs 616） | **E2／F**：契約有效，但不是模型證據 |
| **EC-04** | DSDC observation（[dsdc_trigger.py](../../apps/backend/src/ai/core/dsdc_trigger.py)、[測試](../../tests/ai/test_stateful_runtime.py) 728 行起） | observation 記錄 receiver、claim、session/task/step、state_version、logits 形狀、state 是否同一物件、`model_request` | 接收點日誌 | `model_request` 永遠 `None`（[dsdc_trigger.py](../../apps/backend/src/ai/core/dsdc_trigger.py) 64）；`CLAIM_MODEL_REQUESTED` 沒有 producer；無 admission、無 memory I/O | **E2／F**：不支持「模型內部主動觸發記憶」；該命題是 **E4** |
| **EC-05** | `state_update_mode`（[qwen_rmt_step.py](../../apps/backend/src/ai/core/qwen_rmt_step.py) 34、[stateful_decoder.py](../../apps/backend/src/ai/core/stateful_decoder.py) 93、[stateful_runtime.py](../../apps/backend/src/ai/core/stateful_runtime.py) 299） | `QwenRMTStep` 宣告 `replacement`；`StatefulCore` 預設 `in_place`；runtime 讀取該宣告並拒絕未知值 | 程式契約 | 不是模型能力；`QwenRMTStep` 的宣告沒有專屬 runtime 測試 | **E2／F** |
| **EC-06** | `CoreState`（[core_state.py](../../apps/backend/src/ai/core/core_state.py)） | `schema_version`／`weights_hash`／`state_version`／`ticks`；checksum；原子 save／load；版本或 hash 不符就拒絕 | 程式契約＋測試 | 容器正確不代表模型能讀內容 | **E2／F** |
| **EC-07** | AI+AL 單核心契約（[文件](AI_AL_SINGLE_CORE_CONTRACT.md)） | 同一份權重、同一個 state、`ai_step`／`al_step`；R1–R5；T1–T6 要先預登記 | 契約 | 契約不是已達成能力；核心分仍 0.00/10 | **E3／F** |
| **EC-08** | 跨架構容器（[文件](CROSS_ARCH_STATE_CONTAINER_PLAN_2026-11-29.md)） | Universal State（命題／來源／時間／信心／矛盾）＋Native State（模型張量）；資料連續性已區分，功能／行為連續性未測 | 設計＋部分容器證據 | 沒有跨模型功能測試；不能把 tensor 載入當語意理解 | **E3＋部分 E1/E2／F** |
| **EC-09** | SSCE 章程（[文件](SSCE_RESEARCH_CHARTER_2026-11-30.md)） | Data Life 是目標、SSCE 是工程主線、RMT/LRT/SNN 是手段；五問（保存／運算／演化／遷移／生命週期） | 研究章程 | 不是實驗結果 | **E3／F** |
| **EC-10** | RMT 因子表 v2＋診斷報告（[v2](RMT_FACTOR_TABLE_2026-12-13_v2.md)、[診斷](RMT_DIAGNOSTIC_REPORT_2026-12-13.md)） | 跨 lineage 不可加總；C0–C3 分級；強中弱標籤暫停；目前最強配置 round-robin＋mem 的 R1 27／R2 27／R4 25／R6 10／CORR 1；讀取 top-1 正確≠值可解碼 | 綜合既有資料 | 不是新實驗；部分原始 JSON local | **E3／F** |
| **EC-11** | 證據索引（[文件](RMT_EVIDENCE_INDEX_2026-12-13.md)） | 每個數字應追到報告／預登記／adapter／seed；缺項 unknown；大量 local | provenance | 多數 adapter hash unknown | **E3／F** |
| **EC-12** | P5-E 預註冊（[文件](RMT_P5E_FORMAL_PREREG_2026-12-14.md)） | 四槽 matched controls 的正式條件已凍結 | 預註冊 | **未見正式執行報告**；不得當結果 | **E4／待補資料** |
| **EC-13** | P5-F 預註冊（[文件](RMT_P5F_POSITION_PREREG_2026-12-14.md)、[容器審計 §9／§12](RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md)） | 位置平衡設計；寫入順序 vs 純排列；內容×位置 | 預註冊＋程式乾跑 | 容器審計明寫 **P5-F 未執行**；n=2 乾跑只記錄不結論 | **E4／待補資料** |

### 2.3 證據等級統計

| 等級 | 數量（本表） | 可支持 |
| --- | ---: | --- |
| E1 | 16 | 特定模型／資料／prompt／seed 下的直接結果 |
| E2 | 7 | 程式契約、拒絕路徑、序列化、生命週期 |
| E3 | 4 | 設計、綜合、責任邊界 |
| E4 | 2 | 待執行：P5-E、P5-F；DSDC 的正向請求通道亦為 E4 |

**沒有任何一項是對「Model Shell／持續狀態」這個整體方向的 A 級反證。** 最接近的反證都是窄命題（hash codebook 不泛化、相似度不能當事實身分、此任務下 state 輸給 BM25），不是整個表示家族。

---

## 3. 假陰性風險審計（把有效方法誤判成失敗）

> 判準：如果一個實驗的任務類型、測試器或介入路徑，本來就不可能回答它被拿來回答的問題，那它的負結果**不是**方向失敗的證據。

| ID | 風險 | 實際出現處 | 判定 | 為什麼 | 最小修正 |
| --- | --- | --- | --- | --- | --- |
| **FN-01** | 任務要求表示本來就不能完成的能力 | P3 用自由生成評估 state；P2／Oracle 用 free generation 當能力訊號 | **存在** | state 被訓練成條件化讀取，不是自由生成；P3 的排序與生成是兩個終點 | 排序／分類為主要終點；自由生成另列診斷，不併分 |
| **FN-02** | 測試器沒有走過預定注入／解碼路徑 | LRT v1 probe 的 `teach(latent)` 未使用 latent；Oracle 的 `mem_readout` 未被呼叫 | **存在（C）** | 路徑不是名稱保證的；必須 assert 實際 tensor 有進入 forward | 加路徑斷言（read_mem 非零、hook 計數、decoder 被呼叫）與 AST／行為測試 |
| **FN-03** | 用自由生成測只承諾可讀取／分類的介面 | P3、P4 | **存在** | 候選 likelihood 與生成停止條件是不同機制 | 分開報告 TF／ranking／free；不互相代替 |
| **FN-04** | 拿未訓練的連續向量要求語意解碼 | LRT v2；任意 latent；RMT state 直接接 base LM head | **存在（B／F）** | 沒有 decoder 時，低分是「不可解」的預期，不是「表示家族不可能」 | 先做 trained decoder vs random／zero，held-out 組合；沒有 decoder 就標 N/A |
| **FN-05** | 把格式轉換當跨模型功能遷移 | cross-model reader 30/30；tiered codebook 的目錄級可攜 | **存在（B）** | 同一 adapter、同一 dim、固定 universe；標籤不是架構 | 真正載入第二個模型；unseen 組合；同一任務的 functional test |
| **FN-06** | 把讀取位置正確當成值解碼成功 | read-address top-1 30/30 但答案低（[因子表](RMT_FACTOR_TABLE_2026-12-13_v2.md) L02） | **存在（F）** | 定址與內容解碼是不同終點 | 兩個指標分開；值端另設 decoder 測試 |
| **FN-07** | 把模型輸出改變當成狀態有用 | P2 的 state 條件效果；P4 的 EOS；Oracle 的 TF vs free | **存在（F）** | 輸出分布改變可來自 EOS、位置、模板或一般擾動 | 加 task utility、state ablation、EOS／位置控制 |
| **FN-08** | 單一事實只寫 slot 0 的控制組退化被誤判成表示失敗 | P3／P5-A | **存在（C）** | oracle≡full、random≡zero，對照沒有資訊 | 先寫滿所有槽位或多事實，再比 oracle／random |
| **FN-09** | 混淆 teacher-forcing、oracle、free-generation | P2、P3、P4、Oracle | **存在（C／F）** | 三者回答不同問題；Oracle 是上限不是一般能力 | 證據登錄表固定三個欄位；禁止合併成單一分數 |
| **FN-10** | probe／訓練資料洩漏 | 歷史 session split 未逐項記錄；P3 的 ask prefix 只含問題（已核對 `scripts/probe_rmt_single_fact.py` 184–188），但其他 probe 未逐一核對 | **不確定（E）** | 同一 session 的 teach 與 ask 若共用上下文，答案可從 context 而非 state 來 | 每個 probe 記錄 session-level split、prompt 是否含 teach 文字、canary |
| **FN-11** | 索引查表被當成內容泛化 | tiered codebook seen 30/30 vs unseen 0/30 | **存在（F）** | 容器存的是指向 codebook 的 hash | 只用 unseen 組合宣稱泛化；seen 只作 sanity |
| **FN-12** | position／slot confound | P4 位置輪換；P5-F 未執行 | **存在（D／B）** | 絕對位置與相對距離共變；單樣本 | 執行位置平衡設計；四槽都有內容；多樣本 |
| **FN-13** | EOS／停止條件 | P3 有 state 7/8 空輸出；P4 EOS 塌縮 | **存在（C）** | 生成在第一個 token 就停止，後面的能力都沒被測到 | 先診斷停止條件，再談生成能力 |
| **FN-14** | 樣本量／統計力不足 | P2 n=32、P3 n=8、P4 n=4、P5 乾跑 n=4、多為單 seed | **存在（D）** | 小樣本只能描述，不能區分小效果與噪聲 | 事前登記主要終點與 n；multi-seed；區間報告 |
| **FN-15** | 模型／adapter 版本不可追溯 | checkpoint 缺 manifest（RC-10）；base hash 與實際權重不同（容器審計 §7） | **存在（E）** | 無法重建或比較 | `weight_identity` 區塊；adapter hash 為準 |

**規則**：FN-02／03／08／09／13 屬於 C；FN-04／05／12 屬於 B；FN-14 屬於 D；FN-10／15 屬於 E。**以上都不得寫成「研究方向不成立」。**

---

## 4. 假陽性風險審計（把無效或太容易的方法誤判成成功）

| ID | 風險 | 實際出現處 | 判定 | 為什麼 | 最小修正 |
| --- | --- | --- | --- | --- | --- |
| **FP-01** | 測試太容易 | P3 只有 5 候選（chance 20%）；tiered seen 30/30；cross-model reader 固定 4×4 | **存在** | 小候選集與已見組合很容易高分 | 增加干擾項、unseen 組合、chance-matched 分析 |
| **FP-02** | 答案洩漏 | P3 ask prefix 已核對不含 teach 文字；其他 probe 未逐一核對 | **部分已排除／部分不確定** | `scripts/probe_rmt_single_fact.py` 184–188 只放問題；但 fact key 仍被提供 | 每個 probe 記錄 prompt 全文與 split；canary 測試 |
| **FP-03** | Teacher forcing 過度 | P2／Oracle 的 TF 遠好於 free | **存在** | TF 提供正確前綴，會高估實際可用性 | TF 與 free 分開；TF 只當上界診斷 |
| **FP-04** | Oracle 上限被當一般能力 | Oracle 8×4 的 2/32 | **存在** | Oracle 是理想 slot 身分，不是系統能力 | 明確標 upper bound；不得寫成 recall |
| **FP-05** | 已見 key／value 組合 | tiered seen；cross-model reader 固定 universe | **存在** | 可能只是查表 | unseen-only 作為能力結論 |
| **FP-06** | Prompt 暗示 | 候選集合包含 gold；關係詞在問題中 | **存在（設計上必要）** | 5 選 1 的 chance 已提高 | 報告 chance；加 open-ended 診斷 |
| **FP-07** | 同一 reader／adapter 被標成不同架構 | cross-model reader 的 A/B 都是同一 `UStateAdapter`、同 dim 256 | **存在** | 「gru/ssm」只是標籤 | 載入真正不同的模型；weights hash 不同 |
| **FP-08** | 未匹配 token／byte／資訊量／計算預算 | 沒有 matched-budget 的 text／schema／latent 對照 | **存在** | 目前無法說「壓縮更好」或「latent 更差」 | R1 固定 token／byte／FLOPs，並分開報告 |
| **FP-09** | 選擇性報告／多重比較 | 單 seed、多臂、沒有校正 | **存在** | 挑最好的一臂很容易 | 每臂獨立輸出；全部報告；不挑最好 |
| **FP-10** | 模型自述冒充證據 | 目前未見用「模型說我記得」當證據；但 R2／R7 有風險 | **設計風險** | 自述不是行為證據 | 只當假說；需 ablation 與行為 probe |

---

## 5. 失敗分類（A–F）

| 類別 | 定義 | 可以說什麼 | 不可以說什麼 | 本 Session 的例子 |
| --- | --- | --- | --- | --- |
| **A 真正反證** | 對一個明確、可測的窄命題有直接反證，且方法無誤 | 「這個窄命題在此條件下不成立」 | 「整個表示家族／研究方向不可能」 | hash codebook 不能內容泛化（EV-11）；相似度不能當事實身分（EC-10）；此任務下 state 沒勝過 BM25（EV-10） |
| **B 方法／任務不匹配** | 任務要求的不是該表示承諾的能力 | 「這個測試不能回答那個問題」 | 「方向失敗」 | 用自由生成測讀取介面（FN-01／03）；格式轉換當跨模型（FN-05）；位置混淆（FN-12） |
| **C 實作／管線錯誤** | probe、訓練或控制有 bug | 「這輪結果無效／需重跑」 | 「模型不行」 | LRT v1 latent 未傳遞（EV-13）；P3 控制退化（EV-07）；EOS 停止（FN-13） |
| **D 樣本或統計力不足** | 小樣本、單 seed、無區間 | 「目前無法判定」 | 「沒有觀察到＝不存在」 | P2 n=32、P3 n=8、P4 n=4、P5 乾跑 n=4 |
| **E 結果不確定** | 資料缺失、版本不明、provenance 不足 | 「unknown，需補資料」 | 「失敗」 | adapter hash unknown；checkpoint 缺 manifest；部分 probe 洩漏未核對 |
| **F 僅支持較窄命題** | 結果有效，但範圍窄 | 「在此模型／任務／條件下支持 X」 | 「一般能力已成立」 | RMT TF 條件效果；state gate 合成回想；容器容量；契約測試 |

**硬規則**：B、C、D、E 不得寫成「研究方向不成立」。A 也只能寫成窄命題的反證，不能外推到整個家族。

---

## 6. 參數化研究執行協定（Protocol）

### 6.1 建構（construct）與能力定義

| 建構 | 操作定義 | 可接受的證據 | 不可接受的替代 |
| --- | --- | --- | --- |
| **可檢測性（detectability）** | 有 state vs zero／random state，在同一 prompt、同一模型下，輸出或內部讀數有可重現差異 | E1，含 ablation 與重複 | 「輸出有變」單獨一項 |
| **可辨識性（identifiability）** | 在固定候選集合中，gold 的 rank／top-1 高於 chance | E1，含 zero／random／shuffled 對照 | 只有 teacher-forced loss 下降 |
| **解碼忠實度（decoding fidelity）** | 從 state 重建 key／value／relation／時間的 exact／token F1 | E1，held-out 組合 | 只重建訓練看過的 pair |
| **任務效用（task utility）** | 凍結任務上的 exact／contains／score | E1，x/n＋區間 | 只用 token 數或壓縮率 |
| **更新能力（update）** | read-modify-write、版本單調、idempotent replay、衝突拒絕 | E2 契約＋E1 整合 | 只測一次寫入 |
| **延續（continuity）** | 同 session 第 N 回合仍能完成同任務 | E1 | 只測第一回合 |
| **跨 session restore** | 新程序／新 session 載入後恢復任務 | E1 | 只證明 bytes 可載入 |
| **跨模型功能連續** | 同一 Universal State 在模型 B 上完成同任務 | E1，A/B 對照 | 只證明 tensor 形狀可載入 |
| **成本／延遲** | tokens、bytes、wall time、peak memory 分開報告 | E1 | 只看 token 數 |
| **復原能力（recovery）** | crash／corruption／stale／未授權後拒絕或 rollback | E2＋E1 | 「沒有崩潰」 |

### 6.2 表示 × 合理測試類型（不可用同一種解碼測試硬套全部）

| 表示 | 合理的主要測試 | 必要前提 | 必要正控制 | 無效的測試 |
| --- | --- | --- | --- | --- |
| **文本摘要** | prompt-conditioned QA；paraphrase；token budget 曲線 | 同一模型、同一 prompt 模板 | 原文 vs 摘要 vs zero；已知答案 | 要求「latent 注入」；用 hidden-state ablation 當主要證據 |
| **Schema** | parser 正確性；欄位缺漏；schema 版本；同資訊量 QA | 固定 schema、parser | 合法 schema vs 缺欄 vs 亂序 | 把 JSON 當 latent；只測格式轉換 |
| **離散碼** | codebook 覆蓋；seen vs unseen code；tokenizer／embedding ablation；decoder | codebook 版本、tokenizer | seen code 應可解；unseen 應如實失敗 | 用一般文字 probe 測特殊 token；沒有 codebook 就宣稱離散碼 |
| **連續 latent** | 注入路徑斷言；linear probe（診斷）；trained adapter（能力）；zero／random／shuffled；capacity-matched | runtime 真能注入 tensor；有 decoder 或架構支援 | 已知可解的合成 state；random decoder 應失敗 | 把 float list 當記憶；沒有 decoder 就宣稱語意；只報 TF likelihood |
| **原生 tensor（RMT／SNN）** | state ablation；restart；cycle-switch；slot／position 平衡；TF vs free 分開 | 模型與 adapter 版本可追溯；session 隔離 | zero／random state；已知可讀的 synthetic state | 把 EOS 塌縮當記憶；把 read top-1 當值解碼；把 oracle 當一般能力 |
| **Hybrid（Universal＋Native）** | 兩層映射；provenance；版本相容；functional continuity；native 過期偵測 | 兩層都存在且可驗證 | Universal 可讀＋Native 可跑；只給一層應失敗 | 只有 bytes 可載入就宣稱 hybrid；只有 Universal 文字就宣稱 native |

### 6.3 通用協定模板（每個研究臂都必須先填）

| 欄位 | 要求 |
| --- | --- |
| **Construct／能力** | 從 §6.1 選一個；不可同時用「記憶」、「理解」、「智能」這種未操作化的詞。 |
| **操作化** | 具體題型、輸入、輸出、評分；主要終點只有一個。 |
| **適用範圍** | 模型、adapter、資料集、語言、session 邊界。 |
| **必要前提** | 注入路徑已驗證？decoder 存在？session 隔離？版本可追溯？ |
| **可觀測訊號** | logits、rank、exact、EOS 機率、state norm、read 權重、版本計數、wall time、memory。 |
| **正控制** | 一個已知可解的案例；如果正控制失敗，本輪判無效，不得判負結果。 |
| **負控制** | zero、random、shuffled、wrong-session、stale version。 |
| **Oracle／上限** | 只在能清楚定義時使用；標 upper bound，不當一般能力。 |
| **Sanity checks** | shape／dtype／NaN／Inf；prompt 不含答案；decoder 實際被呼叫；tokenizer 一致；session 重置。 |
| **樣本量與 seeds** | 乾跑 n≥4；探索 n≥8；正式比較需事前登記 n 與多 seed；不作 post-hoc 擴樣。 |
| **停止規則** | 正控制失敗、注入路徑失敗、資料洩漏、EOS 塌縮使生成指標不可用、device 錯誤、預算不足。 |
| **失敗診斷** | 依 §5 分類；先查 B／C／D／E，再談 A。 |
| **重測條件** | 只在修正可指出的 B／C／D 後重測；不得只因結果不好就重跑。 |
| **結果分級** | pass／weak signal／inconclusive／invalid round／fail（見 §6.7）。 |

### 6.4 每個研究臂能回答與不能回答的問題

| 臂 | 能回答 | 不能回答 |
| --- | --- | --- |
| **Text summary** | 模型在文字條件下能否使用該資訊；token 成本；摘要漂移 | 任何 latent 或 native 能力 |
| **Schema** | 結構化欄位是否比自由文本更省 token／更少遺漏 | 是否進入 hidden state；是否跨模型 |
| **Discrete code** | codebook 是否存在、是否可解、是否只查表 | 未見組合的語意泛化（除非有 unseen 測試） |
| **Continuous latent（有注入＋decoder）** | 在 matched budget 下，latent 是否保留可辨識資訊；decoder 是否忠實 | 跨模型可攜；模型是否「理解」 |
| **Continuous latent（無注入）** | 只能回答「不可執行」 | 不能回答任何表示優劣 |
| **Native tensor（RMT／SNN）** | state 是否改變運算；是否可更新／restore；位置與 EOS 的干擾 | 是否能生成自然語言；是否能跨模型 |
| **Hybrid** | Universal 語意是否可映射到 Native；哪一層失敗 | 只有一層時的「hybrid」宣稱 |

### 6.5 正控制與 sanity checks（R1 前必須先過）

1. **Text positive control**：把答案直接放在 prompt 的文字臂，必須明顯高於 zero-state／無資訊臂。若沒有，任務或評估器無效。
2. **Known-answer calibration**：人工構造 3–5 題可解題，確認評分器會給正確答案高分。
3. **Injection assertion**：latent 臂必須 assert read tensor 非零、進入 forward、且 decoder 被呼叫；`mem_readout` 這類「在 checkpoint 但不在路徑」的參數不得算注入。
4. **Ablation assertion**：zero／random／shuffled 必須真的改變輸入；不能只是換檔名。
5. **Prompt leak check**：ask prompt 不得含 teach 文字或 gold；用 canary。
6. **Budget check**：token、byte、FLOPs 分開記；同一比較不得讓一臂有更多預算。
7. **Session reset check**：每個樣本重置 state 與 slot metadata；或明確使用 per-session 隔離。

### 6.6 樣本量、seeds 與停止

- **乾跑**：n=4，只驗證管線與正控制，不報能力。
- **探索**：n=8，單 seed；只報描述性結果與逐題資料。
- **正式比較（建議）**：n≥30 個獨立 fact／session，至少 2 個 seeds；事前凍結主要終點與判定規則。若成本不允許，就明說這是探索性，不升格。
- **獨立單位**：fact／session，不是同一樣本的重複推論。
- **停止**：正控制失敗、注入路徑失敗、洩漏、EOS 塌縮讓生成指標不可用、資源 gate 不過、manifest 不完整。
- **不停止也不得解釋**：小樣本不顯著時，只能說「目前無法判定」，不能說「沒有差異」。

### 6.7 結果分級

| 分級 | 條件 |
| --- | --- |
| **Pass** | 正控制通過、主要終點達事前門檻、負控制如預期、manifest 完整 |
| **Weak signal** | 方向正確但未達門檻，或 n 小、區間寬 |
| **Inconclusive** | 控制不穩、樣本不足、結果互相矛盾 |
| **Invalid round** | 正控制失敗、注入路徑未走、洩漏、EOS／停止條件使指標不可用 |
| **Fail** | 正控制通過且方法有效，主要終點明確未達；只能對該臂的窄命題說 fail |

---

## 7. 研究命題 × 表示 × 任務類型 × 測試器 × 必要能力 × 可得結論矩陣

> 目的：防止 category error。每一列只能得到「可得結論」欄的結論；「不可得結論」欄是常見誤讀。

| # | 命題 | 表示 | 任務類型 | 測試器／注入 | 必要能力 | 可得結論 | 不可得結論 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | **PC-TEXT** 正控制 | 文字摘要 | 單一事實 5 選 1 | prompt tokens | 模型能讀文字 | 評估器與任務可解 | 任何 latent 能力 |
| 2 | **PC-SCHEMA** 正控制 | Schema | 同資訊量 QA | prompt tokens＋parser | parser 正確 | schema 可被讀 | latent 注入 |
| 3 | **PC-CODE** 正控制 | 離散碼（有 codebook） | seen code 解碼 | special token／embedding | codebook＋decoder | 解碼路徑可運作 | unseen 泛化 |
| 4 | **PC-LATENT** 正控制 | 原生 tensor | 已知可解 synthetic state | runtime 注入＋ablation | 真注入路徑 | 注入與讀出路徑可運作 | 一般能力 |
| 5 | **MS-02-T** | Text vs Schema | matched-budget QA | prompt | 同資訊、同預算 | 哪種文本形式較省／較準 | latent 優勢 |
| 6 | **MS-02-D** | Discrete code | seen／unseen code | codebook | 解碼器 | code 是否只是查表 | 跨模型語意 |
| 7 | **MS-02-L** | Continuous latent | 候選排序／重建 | hidden／slot／adapter | 注入＋decoder | matched budget 下 latent 是否保留資訊 | 跨模型可攜 |
| 8 | **MS-03-N** | Latent（無 decoder） | 任意向量問答 | 直接餵入 | 無 | 應如實失敗／N/A | 「latent 不行」 |
| 9 | **MS-03-T** | Latent＋trained adapter | held-out 組合 | adapter | 訓練過 decoder | 是否高於 random／zero | 一般化到新模型 |
| 10 | **MS-04** | Native state | 多回合 update／restore | `ai_step`／`al_step`＋save／load | 版本、鎖、原子寫入 | restore 是否保留 task state | 跨 session／跨模型 |
| 11 | **MS-05** | Native state | 交錯／並行 session | per-session 隔離 | 無共享 metadata | 隔離是否成功 | 長期延續 |
| 12 | **MS-06** | Universal＋Native | 換模型同任務 | adapter 映射 | 兩層映射＋功能測試 | functional continuity 是否成立 | 行為連續／意識 |
| 13 | **MS-01a** | Text／state | bootstrap vs no-state | shell 首接觸 | 預算匹配 | bootstrap 是否改善 utility／回合 | 模型主動請求 |
| 14 | **MS-01b** | Text／state | bootstrap vs model-initiated | 需 `model_request` producer | 請求通道 | 目前**不可執行** | 不得用 observation 代替 |
| 15 | **MS-07** | DSDC observation | 接收點日誌 | runtime | 無 producer | 普通回傳不被當請求 | 模型內部主動觸發 |
| 16 | **MS-09** | 各表示 | 成本／延遲 | 量 tokens／bytes／time／memory | 同任務 | 攤提曲線 | 智能或能力 |
| 17 | **MS-10** | Native state | crash／corruption／stale | 故障注入 | 拒絕／rollback | 復原契約 | 模型理解 |
| 18 | **H8** | 各表示 | 壓縮率 vs 資訊損失 vs utility | probe＋task | 獨立資訊量估計 | 壓縮是否中介 | 單看壓縮率排名 |
| 19 | **M.2** | Native | state vs zero／random | ablation＋restart | 注入可審計 | 狀態是否參與運算 | 狀態是否有用／可解碼 |
| 20 | **M.3** | State store | data／functional／behavioral continuity | 三層測試 | 版本、audit log | 到哪一層連續 | 意識／身份 |

**矩陣規則**：
- 第 8 列（無 decoder）只能得到「不可執行」或「如實失敗」，不得放進表示排名。
- 第 4、7、9 列必須先有第 1–3 列的正控制；否則該輪無效。
- 第 12 列不得用第 11 列的資料代替。
- 第 14 列在 producer 存在前不得執行；第 15 列最多支持負控制。

---

## 8. 歷史實驗標記與 R1 建議

### 8.1 標記

| 標記 | 證據 ID | 理由 |
| --- | --- | --- |
| **可直接引用** | EV-01 的初始化裁決（在該 adapter／n 下）；EV-03 的 EOS 讀出定位（在 4 samples 下）；EC-01 容器事實；EC-03／EC-04／EC-05／EC-06 契約 | 有明確來源、條件與限制；不放大 |
| **只支持窄命題** | EV-01、EV-02、EV-03、EV-04、EV-05、EV-06、EV-08、EV-09、EV-11、EV-12、EV-14、EV-16、EC-10、EC-11 | 結果有效但範圍窄 |
| **需修正解讀** | EV-13（作廢，不得引用）；EV-15（不是跨模型）；原計畫 §E.1 的 LRT v2 R4 數字（應為 5/30，不是 10/30）；EV-04 的「slot 選擇不是瓶頸」（oracle 未量級匹配） | 數字或結論被用錯 |
| **方法無效／不可比較** | EV-07（控制退化）、EV-13（latent 未傳遞）、跨 lineage 的因子排序（[v2](RMT_FACTOR_TABLE_2026-12-13_v2.md) 已撤回） | 不能當作方向證據 |
| **待補資料** | P5-E、P5-F（預註冊，未執行）；DSDC 正向請求；跨模型功能連續；位置平衡；session 隔離修復 | E4 |

### 8.2 R1 建議預註冊草案（只寫設計，不執行）

> 名稱：**R1-A：量測管線正控制與 text／schema matched-budget 基線**。
> 目的不是證明 latent 較好，而是先證明「這條測試管線能測出已知有效案例」，並在沒有 latent 注入的情況下建立可比較的文本基線。

**研究問題**：在相同事實集合、相同 token budget、相同模型與 prompt 下，text summary 與 schema 的候選值排序是否有可重現差異？此管線的正控制是否通過？

**為何這是 R1 的最小且最有判別力的版本**：
- 它不依賴尚未存在的 latent 注入；可現在設計。
- 它有正控制（text 直接含答案），若失敗，整個量測無效。
- 它建立 chance、候選集、EOS 診斷與 per-sample 記錄，供 R1-B 使用。
- 它不把「latent 不能注入」誤判成「latent 較差」。

**任務**：單一事實 teach→ask，5 候選值，目標事實＋3 干擾事實（四槽都寫滿，避免 P5-A 的控制退化）；同一 fact key 與同一 ask 模板。

**臂**：

| 臂 | 表示 | 注入 | 用途 |
| --- | --- | --- | --- |
| T-full | 目標事實的完整文字 | prompt | 正控制 |
| T-summary | 目標事實的短摘要 | prompt | 主要文本臂 |
| S-schema | 同資訊 JSON（短欄位） | prompt | 主要 schema 臂 |
| T-zero | 無事實文字 | prompt | 負控制 |
| T-irrelevant | 無關事實文字 | prompt | 負控制 |
| L-native | RMT native state | runtime | **只在注入路徑被證明後**；否則 N/A |

**匹配**：同一模型／checkpoint／dtype／device；同一 seed；同一 instruction；同一候選集合；token budget 固定（例如 64、128 兩檔）；byte、token、FLOPs 分開報告。

**主要終點**：gold 的平均 rank 與 top-1（候選值 teacher-forced value-token likelihood，不含 EOS）。
**次要終點**：margin（gold − 最佳非 gold）、MRR、free-generation exact／contains／empty（只作診斷）。
**正控制**：T-full 必須明顯優於 T-zero；否則本輪無效。
**負控制**：T-zero、T-irrelevant 應接近 chance（top-1 20%、平均 rank 3）。
**Oracle／上限**：只在 native 臂使用；保留正確 slot，其餘歸零，並同時報量級。

**樣本量**：乾跑 n=4；探索 n=8；正式 n≥30，至少 2 seeds。每一樣本一個獨立 fact／session。同一樣本重複推論只量數值變異，不增加 n。

**停止規則**：
- T-full 沒有優於 T-zero → 管線無效，停止，不判表示失敗。
- 任何一臂 budget 不匹配 → 該比較無效。
- EOS 空輸出率 > 0.5 → 生成指標無效，只報排序。
- 注入路徑 assert 失敗 → L 臂標 N/A，不模擬。
- 洩漏（ask prompt 含 teach 文字或 gold）→ 該輪作廢。

**分析**：逐題列出；平均、中位數、最小／最大；paired bootstrap 95% 區間（事前固定 10,000 次、seed）。n=8 不報 p 值、不宣稱泛化。

**它能回答**：text vs schema 在固定預算下是否有差異；評估器是否有效；後續 latent 比較的 baseline 與 chance。
**它不能回答**：latent 是否較好；跨模型；跨 session；模型是否「理解」。

**R1-B（條件式，不在本輪）**：只有在 (a) runtime 能真注入 tensor、(b) 有 trained decoder 在 held-out 勝過 random／zero、(c) session 隔離可被 assert 之後，才加入 native／latent 臂；否則保持 N/A。

### 8.3 R1 不放行條件與待決問題

- 若使用者要求 R1 必須同時包含 latent 臂，而 runtime 尚未支援，則 R1 應判為**不可執行**，不是「latent 失敗」。
- 若 R1-A 的正控制失敗，先修任務／評估器，不進 R2。
- R1 的樣本量與預算需使用者批准；本報告只提設計。

---

## 9. 待決問題（需使用者或後續階段裁決）

| ID | 問題 | 為何需要裁決 | 預設建議 |
| --- | --- | --- | --- |
| **DQ-01** | R1 是否接受「先做 text／schema 基線，latent 臂等注入證據」？ | 決定 R1 是否可以現在執行 | 建議接受；避免把不可執行誤判成負結果 |
| **DQ-02** | 是否要先修 RC-12 session metadata 共享，才做 R4／R5？ | 不修則多 session 結果不可解釋 | 建議 R5 前先做最小隔離 |
| **DQ-03** | R2 的 model-initiated 臂是否等 `model_request` producer？ | 沒有 producer 時無法測 | 建議 R2a／R2b／R2c 拆開 |
| **DQ-04** | 是否要在 R1 使用 8 samples 或 30 samples？ | 成本 vs 統計力 | 乾跑 4、探索 8、正式 30；由使用者定 |
| **DQ-05** | adapter／base 的版本身分是否以 `weight_identity` 為準？ | base hash 與實際權重不同 | 是；adapter checkpoint hash 為主 |
| **DQ-06** | H8 是否改寫成中介假設？ | 目前的 H0 不可檢定 | 是；見 D-01 |
| **DQ-07** | 是否把 P5-E／P5-F 排入後續 RMT 硬體預算？ | 它們是未執行的 E4 | 不在本輪；由使用者決定 |
| **DQ-08** | 是否允許在 R1 使用現有 RMT adapter 作為 native 臂？ | 它已知有 EOS 塌縮與位置混淆 | 只在 EOS 診斷與位置平衡後；否則是 B/C |
| **DQ-09** | 「模型可解的壓縮狀態」是否需要跨模型測試才成立？ | 原計畫 M.1 沒有要求跨模型 | 區分「同模型可解」與「跨模型可解」兩種標籤 |
| **DQ-10** | R7 是否允許 N/A 臂？ | 否則 R7 永遠被 R2 請求通道阻塞 | 建議允許，但必須列出理由與缺口 |

---

## 10. R0 結論

1. **研究計畫的方向與分層是清楚的**：Shell、Representation、Decoder／Adapter、Runtime、Store、Host 分開，且明說「工具文本不是 latent」。
2. **可執行性不是全部成立**：R0 可做；R1 只有 text／schema 臂可先做；R2 的 model-initiated 臂缺 producer；R3 需 decoder；R4 需 restore 門檻；R5 需先處理 RC-12；R6／R7 目前不可執行。
3. **歷史證據裡沒有任何一項是「Model Shell／持續狀態」整體方向的 A 級反證**。真正的反證都在窄命題：hash codebook 不泛化、相似度不能當事實身分、此任務下 state 沒勝過 BM25。
4. **最常見的錯誤是 B／C／D／E 被寫成 A**：自由生成測讀取介面、單一事實只寫 slot 0、LRT v1 的 latent 未傳遞、小樣本、版本不可追溯。
5. **原計畫有一個數字錯誤需要修正（D-05）**：LRT v2 的 R4 是 5/30，不是 10/30；10/30 是已作廢的 v1。結論仍是「最小版失敗」，不是「LRT 方向不可能」。
6. **R1 的最小建議是 R1-A**：先驗證量測管線與 text／schema matched-budget 基線；latent 臂在注入與 decoder 被證明前標 N/A。
7. **本輪沒有重跑任何歷史實驗，沒有修改原計畫。**

---

## 附錄 A：受保護工作檔案的 SHA-256（R0 寫入前）

```text
10742146da25e603667aad8cddf6312191658f9b2a2dfaded7bfd98eacb3754a  apps/backend/src/ai/core/qwen_rmt_step.py
d7859cdf6f93d18de1efc326ac003e6b558ad22d8f4d49d3afa8dbceea44ab8d  apps/backend/src/ai/core/stateful_decoder.py
e478f499f6c227119eb942a0000b5e5777f15881d58db558ab8b7251cf4dd09a  apps/backend/src/ai/core/stateful_runtime.py
6e2275351a89e97416913435f93d55b3fa5fafd1ffd8beba68a5ae93b7e8b745  tests/ai/test_stateful_runtime.py
729bd46d7603fb98d0d7a97754d4086aae321f97e582c4bdbe352a04a15e4e18  apps/backend/src/ai/core/dsdc_trigger.py
```

與本 Session 先前記錄的 `/tmp/opencode/pre_hashes.txt` 五項完全相同。本報告寫入後再比對一次；只有新增本報告，沒有其他檔案變動。

## 附錄 B：本報告的引用邊界

- 文件數字是引用，不是本輪新量測。
- 沒有開啟模型、沒有載入 adapter、沒有跑 pytest、沒有重跑 probe。
- 程式與測試的引用來自靜態閱讀；E2 的細節仍需以實際測試輸出為準。
- 沒有核對的外部元件（OpenCode-Bridge、State-Memory-MCP）只以責任邊界定義，不宣稱其能力。
