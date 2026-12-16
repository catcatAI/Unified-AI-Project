<!--
  FILE_PATH: docs/06-project-management/MODEL-SHELL-R1A2-PILOT-2026-12-16.md
  FILE_TYPE: research pilot report (R1-A2)
  PURPOSE: record the corrected text/schema pilot, its validity gates and the stop decision before any formal exploration
  STATUS: pilot INVALID (positive-control gate); formal exploration NOT executed
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-16
-->

# Model-Shell R1-A2 Pilot 報告（2026-12-16）

> **PILOT ONLY／NO FORMAL RESULT／NO LATENT ARM**
>
> 預註冊：[MODEL-SHELL-R1A2-PREREG-2026-12-16.md](MODEL-SHELL-R1A2-PREREG-2026-12-16.md)。
> 前置：[MODEL-SHELL-R1A-REPORT-2026-12-16.md](MODEL-SHELL-R1A-REPORT-2026-12-16.md)、
> [MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md](MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md)。
>
> **裁決：Pilot 的 P1 正控制 gate 未通過，依預註冊停止。正式 n=30 沒有執行。**
> 這不是「表示方案失敗」，也不是「模型不可用」；是 pilot 的放行條件沒有滿足。

## 1. 執行摘要

1. Pilot 跑完：seed 20261220、4 samples、6 臂、2 預算 = **48 records**，耗時 **877.48 秒**。
2. P2–P8 全部通過；**P1 正控制失敗**：T-full top-1 **2/4**，預註冊要求 ≥3/4。
3. T-full 的平均 rank 是 **2.0**（gate 要求 ≤2.0，剛好壓線），平均 gold score **−1.536** 遠高於 T-zero 的 **−6.418**；所以 state 有強烈的條件效果，只是 top-1 少一題。
4. 兩題失誤是**真實的干擾錯誤**，不是 harness bug：sample 0 的 gold `紅色` 被排到 rank 2，模型選了在兩個干擾事實中都出現的 `藍色`；sample 1 的 gold `臺北` 被排到 rank 4，模型選了重複出現的 `東京`。
5. 依預註冊的修訂空間，另外做了兩個 n=1 的 prompt-format 檢查（不是 pilot 證據）：chat 格式**全部 rank 5**、plain 格式 T-full rank 2。兩者都沒有比 raw 好，所以沒有第二輪 pilot 的正當理由。
6. **因此停止**：不跑正式 n=30，不進 R1-B。阻塞點是「P1 的 top-1 門檻在 n=4 下由一題決定」，不是表示假說被反證。

## 2. 實際執行

```bash
.venv/bin/python -m pytest tests/research/r1a2 -q
# 9 passed

.venv/bin/python scripts/research/r1a2_representation_baseline.py --phase pilot
# seed 20261220, samples 200-203 equivalent (sample_id 0-3), budgets 96/128
# 48 records, 877.48 s

# 兩個格式檢查（n=1，budget 128，scratch；不是 pilot）
.venv/bin/python scripts/research/r1a2_representation_baseline.py \
  --phase pilot --samples 1 --budgets 128 --prompt-format chat \
  --out-dir data/intelligence_reports/r1a2/chat_check
.venv/bin/python scripts/research/r1a2_representation_baseline.py \
  --phase pilot --samples 1 --budgets 128 --prompt-format plain \
  --out-dir data/intelligence_reports/r1a2/plain_check
```

原始資料：

```text
data/intelligence_reports/r1a2/seed_20261220/manifests_pilot_seed20261220.jsonl
data/intelligence_reports/r1a2/seed_20261220/summary_pilot_seed20261220.json
data/intelligence_reports/r1a2/seed_20261220/run_meta_pilot_seed20261220.json
data/intelligence_reports/r1a2/chat_check/seed_20261220/
data/intelligence_reports/r1a2/plain_check/seed_20261220/
```

## 3. 設計落地

| 項目 | 值 |
| --- | --- |
| 模型 | Qwen3-0.6B base，CPU bf16（與 R1-A 同一 checkpoint） |
| 任務 | 7 個同 relation、相似 subject 的事實；目標在 index 3；5 候選值 |
| 候選長度 | 同一 relation 內固定（顏色／城市各 2 tokens；水果各 1 token）；P6 通過 |
| 候選位置 | 分層：sample i 的 gold 在 index `i % 5`；pilot 為 0、1、2、3 |
| 臂 | T-full、T-summary、S-schema、T-zero、T-irrelevant、T-mismatched |
| 預算 | 96、128（狀態區塊 token 上限；整事實截斷） |
| 截斷 | 96：schema 全部截斷、full 3/4 截斷、summary 不截斷；128：schema 2/4 截斷、full／summary 不截斷 |
| 目標保留 | 所有 utility records 的 `target_retained=true` |

## 4. Pilot 結果（n=4，seed 20261220）

### 4.1 Budget 128

| 臂 | top-1 | 平均 rank | MRR | margin | gold score | state tokens／original | retained facts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T-full | 2/4 | 2.000 | 0.688 | +0.116 | −1.418 | 104.5／104.5 | 7.0 |
| T-summary | 2/4 | 2.000 | 0.688 | +0.592 | −1.246 | 83.5／83.5 | 7.0 |
| S-schema | 2/4 | 2.000 | 0.667 | −0.163 | −1.232 | 119.0／128.5 | 6.5 |
| T-zero | 1/4 | 2.750 | 0.508 | −0.796 | −6.418 | 4.0／4.0 | 0.0 |
| T-irrelevant | 1/4 | 3.250 | 0.446 | −1.123 | −6.184 | 108.8／108.8 | 7.0 |
| T-mismatched | 0/4 | 3.250 | 0.312 | −3.486 | −3.917 | 104.5／104.5 | 7.0 |

### 4.2 Budget 96

| 臂 | top-1 | 平均 rank | MRR | margin | gold score | state tokens／original | retained facts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T-full | 2/4 | 2.000 | 0.688 | −0.075 | −1.536 | 89.2／104.5 | 6.0 |
| T-summary | 2/4 | 2.000 | 0.688 | +0.592 | −1.246 | 83.5／83.5 | 7.0 |
| S-schema | 2/4 | 1.750 | 0.708 | +0.481 | −0.830 | 83.5／128.5 | 4.5 |
| T-zero | 1/4 | 2.750 | 0.508 | −0.796 | −6.418 | 4.0／4.0 | 0.0 |
| T-irrelevant | 1/4 | 3.250 | 0.446 | −1.153 | −6.397 | 89.2／108.8 | 5.8 |
| T-mismatched | 0/4 | 3.250 | 0.312 | −3.457 | −3.842 | 92.8／104.5 | 6.2 |

### 4.3 Gate 表

| Gate | 96 | 128 | 判定 |
| --- | --- | --- | --- |
| **P1 正控制** | **false** | **false** | T-full 2/4 < 3/4 |
| P2 非天花板／地板 | true | true | 2/4 在 1–3 |
| P3 負控制 | true | true | 三個控制平均 rank ≥2.5 |
| P4 預算真實 | true | true | 有截斷也有未截斷 |
| P5 目標保留 | true | true | 全部 true |
| P6 長度校準 | true | true | 候選等長、mean／sum 排名一致 |
| P7 Manifest | true | true | 欄位完整 |
| P8 洩漏 | true | true | 無 gold 洩漏 |

### 4.4 配對差值（gold mean logprob）

| 配對 | 96 | 128 |
| --- | ---: | ---: |
| T-full − T-zero | +4.882 | +5.000 |
| T-full − T-mismatched | +2.306 | +2.499 |
| T-full − T-irrelevant | +4.861 | +4.766 |
| T-summary − T-full | +0.290 | +0.172 |
| S-schema − T-full | +0.705 | +0.186 |

n=4；只描述，不做統計宣稱。

## 5. 為何 P1 失敗，以及它意味什麼

### 5.1 不是管線 bug

- T-full 的兩個失誤都是模型把重複出現的干擾值排到第一：
  - sample 0：gold `紅色` rank 2；`藍色` rank 1，而 `藍色` 在兩個干擾事實中出現。
  - sample 1：gold `臺北` rank 4；`東京` rank 1，而 `東京` 在兩個干擾事實中出現。
- 候選 continuation、EOS 排除、mean／sum 一致、manifest 重算都通過。
- 因此這是**任務干擾**造成的真實錯誤，不是測試器走錯路徑。

### 5.2 是 gate 的設計問題

- P1 把「量測管線有效」與「困難任務本身達到 3/4」綁在一起。R1-A2 的任務刻意變難，這個 gate 就變得低統計力：n=4 時一題翻轉就從 pass 變 fail。
- 但 P1 是預註冊的，不能在看到結果後改成「gold score 有分離就好」。那樣就是事後移動門檻。
- 正確的修法是**另設一個容易的正控制臂**（例如只放目標事實的 T-single），而不是放寬 T-full 的門檻；這需要新的預註冊（R1-A3），不在本輪範圍。

### 5.3 Prompt-format 檢查（n=1，非 pilot 證據）

| 格式 | T-full rank | T-zero rank | 觀察 |
| --- | ---: | ---: | --- |
| raw（pilot 用） | 2 | 3 | 目前最好 |
| chat template | 5 | 5 | 全部塌到 rank 5；不採用 |
| plain（無 instruction） | 2 | 3 | 與 raw 同；沒有改善 |

兩個檢查都沒有提供第二輪 pilot 的正當理由。依預註冊「最多一次 prompt 修訂」的精神，修訂空間已用完。

## 6. 歷史問題對照表（Stage 1）

> 只列本輪實際讀到、可連到文件或程式的項目。`有效性` 是歷史研究的證據等級與分類，不是對模型的評價。

| 歷史問題 | 曾用方法／證據 | 有效性或失效原因 | 可沿用的修正 | 本輪設計 |
| --- | --- | --- | --- | --- |
| 表示臂天花板 | R1-A：3 事實、5 候選，三個資訊臂 8/8（[R1-A 報告](MODEL-SHELL-R1A-REPORT-2026-12-16.md)） | F／D：任務太容易，無法排序 | 增加事實數、相似干擾、固定長度候選 | 7 個同 relation、相似 subject；pilot T-full 2/4 |
| 候選位置不平衡 | R1-A gold index `[0,0,2,6,0]`；P5-F 位置設計（[P5-F](RMT_P5F_POSITION_PREREG_2026-12-14.md)）；位置審計（[審計](RMT_POSITION_AUDIT_AND_LITERATURE_2026-12-14.md)）；`probe_emergence_boundary.py` 的 rotation 控制；`train_pantry_selection.py` 的 row rotation | D／B：小 n 下固定 seed 洗牌會集中 | 分層排列，讓每個 gold 位置均衡 | sample i 的 gold 固定在 `i % 5`；同 sample 各臂共用 |
| 預算非約束 | R1-A：64／128 都大於所有狀態；RMT 容器審計量的是容量（[容器審計](RMT_CONTAINER_ARCHITECTURE_AUDIT_2026-12-14.md)） | E：名義預算不等於有效預算 | 先量實際長度，再選會截斷的預算 | 96／128；schema 在兩檔都截斷，full 在 96 截斷 |
| 候選長度偏差 | R1-A 相關 +0.73～+0.89；[DUTY_CONTINUITY_V2 預註冊](plans/DUTY_CONTINUITY_PROBE_V2_PREREG_2026-12-10.md) 已用「長度正規化，避免短選項佔便宜」；RMT P3 用 mean logprob | D：mean logprob 偏好長候選 | 固定候選長度；mean／sum 並報並要求排名一致 | 同一 relation 內候選等長；P6 通過 |
| 負控制不是 chance | R1-A T-zero rank 2.25；RMT P2 `zero_memory` TF −15.89；P2 報告（[P2](RMT_P2_INIT_AB_REPORT_2026-12-14.md)） | F：zero 仍有語言先驗 | 把 zero 當先驗估計；增加無關與錯置控制 | T-zero＋T-irrelevant＋T-mismatched |
| 單 seed／小 n | RMT P2 n=32、P3 n=8、P4 n=4；R0 標 D | D：只能描述 | 多 seed、每 seed 獨立事實集 | 正式設計 3 seeds × 10 samples（本輪未執行） |
| 控制臂退化 | P5-A：單一事實只寫 slot 0（[P5 控制](RMT_P5_CONTROLS_PREREG_2026-12-14.md)） | C：oracle≡full、random≡zero | 先寫滿槽位或多事實 | 本輪不接 RMT state；N/A |
| EOS／停止條件 | P3 有 state 7/8 空輸出；P4 EOS 診斷（[P4](RMT_P4_EOS_DIAGNOSIS_REPORT_2026-12-14.md)） | C：生成在第一 token 停止 | 把自由生成降為診斷；記 EOS | 主要終點是候選排序；EOS 只記錄 |
| Teacher-forced 與自由生成混淆 | RMT 根因排程（[排程](RMT_ROOT_CAUSE_AND_EXPERIMENT_SCHEDULE_2026-12-14.md)） | C／F：兩者回答不同問題 | 分開報告 | 排序主要；free exact／contains／empty 只診斷 |
| 格式轉換當跨模型 | SSCE cross-model reader 30/30 後自我更正（[SSCE](SSCE_RESEARCH_CHARTER_2026-11-30.md) §12.1） | B：同一 adapter、固定 universe | 必須載入真正不同模型 | 本輪不做跨模型；N/A |
| 已見組合 vs 未見 | Tiered codebook seen 30/30、unseen 0/30（[STATE_LAB](STATE_LAB_RESULTS_2026-12-01.md)） | F／A（窄）：查表不是泛化 | 只用 unseen 宣稱泛化 | 本輪是 prompt 內讀取，不是 codebook；但仍區分 seen／unseen 候選 |
| 位置／槽位混淆 | P4 位置輪換；容器審計 | B／D：絕對位置與距離共變 | 固定事實位置、平衡候選位置、報告位置效應 | 目標固定在 index 3；候選位置分層 |
| Session metadata 共享 | RC-12；[SESSION_STATE_OWNERSHIP](SESSION_STATE_OWNERSHIP_2026-12-13.md) | C：跨 session 污染 | per-session metadata | 本輪是無狀態 base forward；N/A |
| P5-E／P5-F | [P5-E 預註冊](RMT_P5E_FORMAL_PREREG_2026-12-14.md)、[P5-F 預註冊](RMT_P5F_POSITION_PREREG_2026-12-14.md) | E4：未執行 | 不得當結果 | 本輪不引用為能力證據 |

## 7. 有效性審查（避免舊錯誤）

| 舊錯誤 | 本輪是否避免 | 證據 |
| --- | --- | --- |
| 天花板 | **是** | T-full 2/4，不是 4/4 |
| 地板／全崩潰 | **是** | T-full 2/4，gold score 遠高於 zero |
| 候選位置集中 | **是** | gold index 0、1、2、3 各一次（n=4） |
| 預算非約束 | **是** | 96／128 都有截斷與未截斷臂 |
| 候選長度不一致 | **是** | P6 通過；每 sample 候選等長 |
| 只有一個負控制 | **是** | zero、irrelevant、mismatched |
| 單 seed 正式結論 | **未執行正式** | 正式設計是多 seed；本輪只 pilot |
| 控制臂退化 | **N/A** | 沒有 RMT slot state |
| EOS 混淆 | **是（分開）** | EOS 只記錄；排序為主要 |
| 把 TF 當生成 | **是（分開）** | 排序與 free 分開 |

## 8. 失敗分類

| 類別 | 本輪判定 | 理由 |
| --- | --- | --- |
| **A 真正反證** | 無 | 沒有任何窄命題被反證；P1 不過不是表示假說的反證 |
| **B 方法／任務不匹配** | **有** | 把「困難任務 T-full」當成正控制，混淆了管線有效性與任務難度 |
| **C 實作／管線錯誤** | 無（pilot） | continuation、EOS 排除、manifest、rank 重算都通過；先前的 chat 檢查不是 bug |
| **D 樣本／統計力不足** | **有** | n=4，top-1 是二元 gate，一題決定；pilot 只能描述 |
| **E 結果不確定** | **有** | T-full 的真實 top-1 率未知（2/4 的區間很寬）；只有一個模型 |
| **F 僅支持窄命題** | **有** | 支持「此任務有干擾、state 有強烈 gold-score 效果」；不支持表示排序 |

**不得寫成**：「text／schema 表示失敗」、「RMT 方向失敗」、「模型不能使用狀態」。B／D／E 都不是 A。

## 9. 決策與阻塞點

- **正式 n=30：不執行。** 原因是 P1 未過，且預註冊允許的 prompt-format 修訂已檢查完（chat 更差、plain 無改善）。
- **R1-B：不進。** 沒有 runtime tensor 注入、沒有 held-out decoder、沒有可審計注入路徑。
- **阻塞點的精確描述**：R1-A2 的 P1 用 T-full top-1 ≥3/4 當正控制；在刻意困難的 7 事實任務上，這個 gate 在 n=4 下不穩定。要繼續，需新的預註冊（建議 R1-A3）把「容易的正控制臂（例如只給目標事實）」與「困難的主要臂」分開，而不是事後放寬 P1。
- 本輪不自行改 R1-A2 預註冊，也不自行開 R1-A3。

## 10. 模型身份、資源與 Git

模型身份（pilot run metadata）：Qwen3-0.6B，596,049,920 參數，bf16，CPU；weights SHA-256 `f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b`；config `660db3b7…`；tokenizer `aeb13307…`。

| 項目 | 值 |
| --- | --- |
| Pilot wall time | 877.48 秒 |
| Chat 檢查 | 127.97 秒（6 records） |
| Plain 檢查 | 106.37 秒（6 records） |
| 裝置 | CPU |
| 外部服務 | 無 |

Git：branch `main`、HEAD `527411d3f76b1309c29f7ebf45f35681b7288390`；沒有 stage／commit／push。五個受保護工作檔的 SHA-256 在執行前後相同（見最終回報的 `sha256sum -c`）。本輪新增的都是隔離檔案：`scripts/research/r1a2_representation_baseline.py`、`tests/research/r1a2/test_r1a2_scoring.py`、本報告、R1-A2 預註冊，以及 `data/intelligence_reports/r1a2/` 的 gitignored 輸出。
