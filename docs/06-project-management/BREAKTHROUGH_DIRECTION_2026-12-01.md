<!--
  FILE_PATH: docs/06-project-management/BREAKTHROUGH_DIRECTION_2026-12-01.md
  FILE_TYPE: documentation (research direction)
  PURPOSE: 整理 bottleneck → 文獻對應 → 最小可試突破點（2026-12-01）
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-01
-->

# 突破方向：把瓶頸對到文獻（2026-12-01）

> 用户要求「搜尋並參考其他 AI 研究，找、試出突破方向」。本文不做或錯過猜測，先把已查證文獻映射到我們的三個瓶頸，再選**最小可試**的一條。

## 1. 三個瓶頸（盤點）

| 瓶頸             | 證據                                                                     | 已排除                                   |
| ---------------- | ------------------------------------------------------------------------ | ---------------------------------------- |
| B1 容器容量/詞彙 | `state_adapter` 16 固定槽 + 共享 universe，未知值略過（章程 §12.2、§18） | —                                        |
| B2 state 不可讀  | 人格 C 0/8、fact R4 6/30、state 輸 BM25（7 vs 11）                       | 容量、覆蓋、增量重疊、training 量、scale |
| B3 跨模型續命    | 序列化可攜已證，但真模型讀取/行為連續未證                                | 直接 attach（R3 設計性拒絕）             |

分數：core 0.00 / adapted 4.94 / system 6.41，不變。

## 2. 已查證文獻 → 對應瓶頸

| 論文                                                         | 核心（查證所得）                                                                            | 對應                                    |
| ------------------------------------------------------------ | ------------------------------------------------------------------------------------------- | --------------------------------------- |
| Compressive Transformer (Rae et al., 2019, arXiv:1911.05507) | 把**舊記憶壓縮**成粗粒度表示，而非固定槽直接覆蓋；WikiText-103 17.1 ppl                     | **B1**：16 槽不够 → 分層/壓縮記憶       |
| MEMORYLLM (Wang et al., ICML 2024)                           | 固定容量 latent memory pool + 自我更新；近百萬次更新不退化                                  | B1/B3：pool 而非槽                      |
| RMT (Bulatov 2022)                                           | memory tokens + 模型學會控制寫/讀                                                           | B2：門控（已做 read gate）              |
| LRT (Huang et al., MSR 2026)                                 | 重用 hidden state + interleaved parallel training（+0.3% 參數）                             | B2：最小版失敗，需規模                  |
| Always-On Agents (Ding et al., 2026)                         | 六治理軸 + write/validate/organize/retrieve/update/**forget/rollback**                      | B3 + 治理（u-state/rollback 已有雛型）  |
| MemoryAgentBench (Hu et al., 2025)                           | 四能力：retrieval/test-time learning/long-range/selective forgetting；外部系統誠實分 20–30% | 對照口徑（state 7/30 不丟人但不是進步） |

查證但**不採**：猜錯的 arxiv id（2004.11828＝Fano plane、2308.12950＝Code
Llama、2004.11828/2307.03134 量子）——不應該猜 id，已如實記。

## 3. 最小可試突破點（選一，不貪多）

**選 B1 的「壓縮記憶槽」**：把 `state_adapter` 從 16 固定 pair 槽改成
**分層表示**——近期 N 筆用精細槽（值可見），舊的合併成一個壓縮向量（Recall 時只能判「約略語意」）。理由：

- 它是唯一「尚未試過、文獻有現成方法、且不需 GPU 大訓練」的方向
- B2 的 read gate / LRT 都試過失敗；B3 被容器限制卡住（§18）——兩者都要先解 B1
- Compressive Transformer 明確示範「固定記憶 + 壓縮」可行

跑前登記（若做）：

- 容器能編碼**未見過**的 value（不再略過）——直接修 §12.2 限制
- 同一 u-state 映射到兩個 native 格式，解回的 item 集合一致（可攜性不退化）
- 不在這輪碰 B2 的「模型可讀性」（那是已試失敗的 read gate/LRT）

## 4. 一句話

突破方向不是再刷 state 回想分數，而是**把容器從「16 個死槽」改成「近期精細＋舊記憶壓縮」**——文獻（Compressive
Transformer /
MEMORYLLM）有現成方法，且直接解我們卡住的 B1，讓 B3 的跨模型續命第一次可被測試。

用户裁決 D1-D5 後執行（PENDING_DECISIONS）。本文件是方向，不默默開工。

## 5. B1 最小突破已實作（2026-12-01）

`ai/core/tiered_state.py`（LAYER:
state-container，只 stdlib+numpy+core_state）：

- 近期 16 精細槽存 hash(key,value) + provenance bits；
- 超出 16 的舊項累積進 64 維壓縮區（Compressive Transformer 概念）；
- **無固定 universe**——任何未見過的 value 都能 hash 編碼（修 state_adapter 的「未知值略過」缺陷）；codebook 隨 encode 成長，像 tokenizer 是容器規格。

跑前兩項（`tests/ai/test_tiered_state.py` 4 條）：

- 未見過的 value round-trip ✅
- 不同 native 格式（dim 192/320、weights_hash 不同）解回同一組 item ✅
- provenance 保留、壓縮區不報錯 ✅

38 測試（含既有 state_adapter/ustate/rollback/core_state）+ 分層 gate + fact
gates 全過。這解了章程 §18 的「容器撐不起跨模型測試」前置瓶頸——下一步才第一次能真正測「換模型後 u-state 能否被不同引擎使用」。

**沒有做**：B2 模型可讀性（read
gate/LRT 已試失敗）、B3 行為連續（需先有 B1）。分數不變：core 0.00 / adapted
4.94 / system 6.41。
