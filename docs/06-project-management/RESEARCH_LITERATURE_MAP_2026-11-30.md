<!--
  FILE_PATH: docs/06-project-management/RESEARCH_LITERATURE_MAP_2026-11-30.md
  FILE_TYPE: documentation
  PURPOSE: 把我們踩過的問題對應到可查證的論文，標出可參考與找不到之處
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-30
-->

# 研發路線 vs 文獻對照（2026-11-30 查證）

> 我們這段歷程很像在重走 AI 記憶研究路線：memory token
> → 門控 → 多筆覆蓋 → 容量甜蜜點 → 資料特徵 → 狀態治理。以下逐項對應到**已 webfetch 查證**的論文，標清楚哪些有現成參考、哪些沒有，避免再自己摸索或错误宣稱原創。

## 1. 已查證論文（全文連結 + 技術核心）

| 論文             | 出處                                           | 技術核心（查證所得）                                                                                                                                                                                    |
| ---------------- | ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| RMT              | Bulatov et al., NeurIPS 2022, arXiv:2207.06881 | segment-level memory tokens，梯度經 memory state 跨段回流；模型**學會**控制 memory 操作                                                                                                                 |
| MEMORYLLM        | Wang et al., ICML 2024, PMLR 235:50453         | Transformer + 固定容量 latent memory pool，可自我更新，近百萬次更新不退化                                                                                                                               |
| MemoryAgentBench | Hu et al., 2025/2026, arXiv:2507.05257         | 四能力：精確檢索／測試時學習／遠距理解／**選擇性遺忘**；現有方法都沒同時 mastery                                                                                                                        |
| LRT              | Huang et al., Microsoft Research, May 2026     | 重用前 token 的 high-level hidden state 當 recurrent memory；**interleaved parallel training** 讓 recurrence 被訓練；僅 +0.3% 參數                                                                      |
| Always-On Agents | Ding et al., 2026, arXiv:2606.30306            | 435 篇：六診斷軸（authority/scope/mutability/provenance/recoverability/actionability）＋生命週期（write/validate/organize/retrieve/act/update/**forget/audit/rollback**）；文献偏重累積檢索，輕治理恢復 |

## 2. 我們踩過的問題 → 文献對應

| 我們的现象                                   | 對應文献                                                      | 找到的參考                                            | 還缺的                             |
| -------------------------------------------- | ------------------------------------------------------------- | ----------------------------------------------------- | ---------------------------------- |
| mem anchor 對一般題 first-EOS 15/15          | RMT 的「學會控制 memory 操作」                                | read gate 的設計（我們已做）                          | 無                                 |
| 單次用 state 比 context 貴，重用 ≥8 次才划算 | MEMORYLLM 的自我更新                                          | 攤提模型 E1b                                          | 大容量 pool training 我們沒做      |
| LRT hidden state 不重訓 0/30                 | LRT 的 interleaved parallel training                          | **修正 E1c 結論：不是不值得，是沒訓練**               | 專門訓練 recurrence，我們沒做      |
| 多筆寫入互相干擾（R2 1/30、CORR 2/30）       | MemoryAgentBench 的 test-time learning / selective forgetting | CORR 随 multiwrite 上升到 11/30                       | 未達共存門檻 R4                    |
| 覆蓋 vs 共存似乎取捨                         | 甜蜜點曲線（我們自己的資料）                                  | iter-1 兩維皆升 → 有甜蜜點                            | 需掃描定位（進行中）               |
| 訓練語料沒有多特徵句子                       | 使用者直覺 + LRT reused hidden                                | 合成 packed data                                      | 掃描中                             |
| 狀態的來源/信心/矛盾/ rollback               | Always-On Agents 六軸                                         | 我們 u-state 法位已含 source/confidence/contradiction | recoverability/rollback **尚未做** |
| 核心分口徑分裂                               | 我們自己的統一智能定義                                        | 改裝模型分 sibling                                    | 核心分仍 0.00（人為決定）          |

## 3. 修正過早結論

1. **E1c「candidate_worth_training:
   false」**：我當初訂「不重訓 ≥8/30 才值得」，但 LRT 論文示範 recurrence 需**專門訓練**才有能力（+0.3% 參數、interleaved
   parallel
   training）。所以 0/30 的正確解讀是「需訓練」，不是「不值得」。此結論已過早，修正。
2. **§20「覆蓋 vs 共存是架構取捨」**：三點曲線顯示 iter-1 兩維皆升，是劑量甜蜜點不是必然取捨（已於 §21 修正）。

## 4. 明確找不到的（不要假裝有參考）

- **跨架構（Transformer→SNN）state 無損遷移**：查到的文献都沒提供通用解法，MEMORYLLM/LRT 都是同一架構內。这是我们真正原創的難題，须自己驗證。
- **主觀意識／身份連續**：Always-On
  Agents 明確只談功能連續性，不談意識。我們也不該宣称。
- **本地 0.6B + 32×1024 state 的甜蜜點具體數值**：文献沒有，須自己掃。

## 5. 下一步對應文献的行動

| 行動                                | 文献依據                          | 狀態                     |
| ----------------------------------- | --------------------------------- | ------------------------ |
| 甜蜜點掃描（facts × packed）        | 我們自己的曲線 + 使用者直覺       | 進行中                   |
| 若掃描找到甜蜜點，升級 adapter      | iter-1 已接近                     | 待掃描                   |
| LRT recurrence 訓練（若甜蜜點不足） | LRT interleaved parallel training | 候選，不開大訓練前先小測 |
| u-state 補 recoverability/rollback  | Always-On Agents 六軸             | 待做（非訓練）           |
| Core score 要不要計入改裝模型分     | 人為定義決定                      | 待裁決                   |

## 6. 已補上：Always-On 的 recoverability / rollback

文獻對照 §2 指出「來源/信心/矛盾已有 u-state 法位，但 recoverability/rollback 尚未做」。现已補：`apps/backend/src/ai/core/state_rollback.py`：

- `save_with_history(state, dir, keep=3)`：save 前先快照当前有效 state 到
  `history/v<n>/`，再走原本 `CoreState.save`（**不改變「save 只寫兩檔」合約**）
- `rollback(dir, to_version=None, expected_weights_hash=None)`：載入最近/指定快照，沿用 CoreState 的 checksum/weights 拒絕規則；沒有 history 或損毀即拒絕
- `keep` 限制磁碟成長（最舊先丟）

測試 `tests/ai/test_state_rollback.py`
8 條：回滾上一版／指定版／keep 上限／無 history 拒絕／未知版拒絕／損毀快照拒絕／weights
hash 檢查／正常 save 合約不變。連同既有 contract test 共 23 passed。

這是 opt-in 模組，不進全域聊天路徑；與 `QwenRMTStep`/`CoreState`
可組合。核心分 0.00、改裝分 4.31 不變。

## 7. 付諸實作：最小 LRT latent 訓練（2026-11-30）

文獻 §2 說 LRT「不重訓 0/30 是需訓練不是不值得」。據此做最小版：

- `train_lrt_latent.py`：在 sweet adapter 上加
  `latent_proj: d→d`（1,048,576 可訓參數），其餘全凍結；用 packed multi-fact
  session 訓練。
- 關鍵實作細節（踩過的坑）：
  1. frozen base 的 hidden 沒有 grad_fn →
     latent_proj 拿不到梯度。解法：latent 走可訓的
     `mem_write(hidden)`，保留計算圖。
  2. latent 若不接進 logits，loss 到不了 latent_proj。解法：LRTGatedRMT.forward 把 projected
     latent 加到第一個 token embedding（無額外 memory
     token，序列=prompt 長度）。
  3. loss 49→12（60 步），收斂正常。
- `probe_lrt_accumulation.py`：同一 probe、種子 20261206，跑前門檻
  **R4≥12（從 sweet 6）、R1≥24、fact≥24**。訓練 300 步在跑。

若過，LRT 就同時拿到「省 token（無 memory
token）」與「多筆共存」；若不過，如實記「LRT 最小版仍不足」，不無限調。核心分 0.00、改裝分 4.94 不變。

### 7.1 LRT 訓練完成（待裁決）

300 步完成：`trainable params 1048576`、loss
49→12→10→4.5→12→4.6（有波動但整體下降）、checkpoint 每 100 步。adapter 119
keys 含 `latent_proj.weight`，recipe 標
`LRT latent projection trained on multi-fact sessions`。

`probe_lrt_accumulation.py`（同種子 20261206）裁決在跑，門檻不改：R4
≥12（sweet 現行 6）、R1 ≥24、fact ≥24。 **注意**：LRT
adapter 結構不同（多 latent_proj），即使過了也不能直接替換 HF 現行
`adapter_sweet.pt`
的載入方式——需在新 card 明確標 LRTGatedRMT。核心分 0.00、改裝分 4.94 不變。

### 7.2 LRT 最小版裁決：失敗（2026-11-30）

300 步訓練 + 同 probe／種子 20261206：

| 量             | sweet 現行 | LRT 最小版 | 跑前門檻        |
| -------------- | ---------- | ---------- | --------------- |
| R4 多筆共存    | 6/30       | 10/30      | ≥12 ❌          |
| R1 單次寫入    | 30/30      | **8/30**   | ≥24 ❌          |
| fact 留出      | 29/30      | **8/30**   | ≥24 ❌          |
| 問題序列 token | 72.4       | **11.5**   | (省 token 確認) |

LRT 確認省 token（11.5 vs 72.4），但 latent 注入破壞基本語言/回想能力（R1
30→8、fact 29→8）。R4 6→10 是用基本能力換多筆，不是淨改善。三項門檻全不過 →
**LRT 最小版失敗**，不降門檻、不無限調、不上傳為現行。adapter 保留為負結果對照（119
keys 含 latent_proj）。

## 8. 研發路線邊界（總結）

文獻能參考的路全部試過：

- RMT 的 memory 門控 → read gate ✅（已上線 sweet adapter）
- MEMORYLLM 的自我更新/攤提 → E1b crossover 7.9 ✅
- 甜蜜點（自訂曲線 + 使用者多特徵直覺）→ f3_packed ✅（已上線）
- Always-On 治理 → u-state 法位 + rollback ✅
- LRT 專門訓練 → ❌ 最小版失敗（本節）

文獻沒答案、也沒繞過的：

- **跨架構 state 無損遷移**（Transformer→SNN）：查到的文献都在同架構內
- 主觀意識／身份連續：文献只談功能連續
- R4 多筆共存 ≥12：甜蜜點掃描最好 8/30、LRT 10/30 → **已知限制**

所以「直到計畫完成，或遇上沒法參考也沒法跳過或繞過的」——到此遇到後者：跨架構遷移沒参考、R4 上限是甜蜜點給的誠實邊界。仍可人為決定是否投入更大規模（非文獻可指點的純資源賭注），但不默默做。

分數不變：core 0.00 / adapted 4.94 / system 6.41。

## 9. GPT 抓到 LRT probe/training 的核心 bug — 舊結果作廢

GPT 查 code 發現 `probe_lrt_accumulation.py::teach(latent, ...)` 接受 `latent`
但**沒用**，每次從當前輸入重算 hidden →
R4 的「4 筆累積」其實只反映最後一筆。我查證：**完全正確**，而且
`train_lrt_latent.py` 的 teaching
path 也一樣——訓練本身就沒教到跨回合 recurrence，只教了單回合 hidden→state。

所以 §7.2 的「LRT 失敗（R1 8/30、R4 10/30、fact
8/30）」**作廢**：不是 LRT 方向失敗，是 probe 和 training 根本沒实现 LRT 的跨回合累積。我把舊檔備份為
`*_v1_void.py`，保留作廢痕跡。

修正（v2）：

- probe teach 把 carried latent 注入第一個 token embedding；
- training 改用 `packed=False`（每筆一個 teaching turn，latent 逐筆傳遞）；
- teaching
  path 注入前一個 latent，且不再重複呼叫 model.forward（避免雙重注入）；
- smoke loss 66（比舊 49 高，因為真的在學跨回合，更難），收斂待觀察。

重訓 300 步在跑，完成後用修正 probe 量，門檻不改 R4≥12/R1≥24/fact≥24。
**這是「外部 review 抓到我自己沒看出的 bug」的實例**——避免走錯沒發現。

### 9.1 LRT v2（修正 probe 後）裁決：最小版失敗

用修正過的 probe（§9 的 bug 已修）量 v2 adapter，同種子 20261206：

| 量         | v1（作廢） | v2（可信） | 門檻          |
| ---------- | ---------- | ---------- | ------------- |
| R1         | 8/30       | **5/30**   | ≥24 ❌        |
| R2         | 10/30      | 4/30       | —             |
| R4         | 10/30      | **5/30**   | ≥12 ❌        |
| fact       | 8/30       | **5/30**   | ≥24 ❌        |
| 序列 token | 11.5       | 11.5       | 省 token 確認 |

修好「latent 真的跨回合傳遞」後結果反而更差 → 真正跨回合累積的 latent，這個最小版學不起來。序列仍 11.5
token（省成本是真的），但完全答不出。

**精確結論**：這是「最小版失敗」（1M
latent_proj、300 步、凍結 base），不是「LRT 方向不可能」——LRT 論文用 interleaved
parallel training 且是 pretrain
scale，我們只用了資源可行的最小规模。不降門檻、不無限調、不上傳為現行。adapter 保留為負結果對照。

## 10. 最終邊界（2026-11-30）

所有文獻可參考的路都試過：RMT 門控 ✅、MEMORYLLM 攤提 ✅、甜蜜點 ✅、Always-On
rollback ✅、LRT 最小版 ❌（本節）。剩下沒有文獻參考也沒绕路的：

- 跨架構 state 無損轉移（文献都在同架構內）
- R4 多筆共存 ≥12（甜蜜點最好 8、LRT 5 → 已知限制）
- 主觀意識／身份連續（文献只談功能連續）

分數不變：core 0.00 / adapted 4.94 / system 6.41。現行 HF adapter 仍是
`adapter_sweet.pt`，LRT 不替換。

**主線提醒（GPT）**：RMT/LRT 都只是手段，主線是「數據生命如何持續存在」，瓶頸在狀態治理（累積／更正／衝突／過濾／換模型接續），不是分數。
