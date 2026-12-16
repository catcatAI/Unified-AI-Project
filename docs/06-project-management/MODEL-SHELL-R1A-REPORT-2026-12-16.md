<!--
  FILE_PATH: docs/06-project-management/MODEL-SHELL-R1A-REPORT-2026-12-16.md
  FILE_TYPE: research experiment report (R1-A)
  PURPOSE: measurement-pipeline positive control and text/schema matched-budget baseline results
  STATUS: complete; dry run valid, exploration n=8 completed; no latent arm, no R1-B
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-16
-->

# Model-Shell R1-A 執行報告：量測管線正控制與 Text／Schema 基線（2026-12-16）

> **R1-A ONLY／PROMPT-CONDITIONED TEXT EXPERIMENT／NO LATENT ARM**
>
> 預註冊：[MODEL-SHELL-R1A-PREREG-2026-12-16.md](MODEL-SHELL-R1A-PREREG-2026-12-16.md)。
> 權威計畫：[MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md](MODEL-SHELL-CONTINUOUS-STATE-RESEARCH-PLAN-2026-12-16.md)。
> R0 審計：[MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md](MODEL-SHELL-R0-EVIDENCE-AUDIT-2026-12-16.md)。
>
> 本輪沒有 native latent／RMT 臂；那是 **N/A**，不是負結果。沒有進 R1-B，也沒有升級到正式 n≥30。

## 1. 執行摘要

1. **量測管線有效。** 乾跑 n=4 的七項 gate（V1–V7）在 64 與 128 兩個預算下全部通過；T-full（4/4、平均 rank 1.0）明顯優於 T-zero（0/4、rank 3.5）。
2. **探索 n=8 完成。** T-full、T-summary、S-schema 三臂都是 **8/8 top-1、平均 rank 1.0**；T-zero 2/8（rank 2.25）、T-irrelevant 2/8（rank 2.625）。
3. **主要結論是「管線可用」，不是「某表示較好」。** 三個資訊臂在 5 選 1、3 事實的任務上已經天花板（8/8），本輪**無法排序** text summary 與 schema。S-schema／T-summary 的 gold mean logprob 略高於 T-full（配對差約 +0.94～+0.97），但這是單 seed、天花板下的描述性差異，不能解讀成表示優勢。
4. **預算因子沒有產生差異。** 所有狀態區塊都小於 64 tokens（schema 最大 60），所以 64 與 128 的結果逐位相同；128 不是有效約束。這是設計上的限制，不是「預算不重要」的證據。
5. **負控制在 n=8 沒有完全貼近名目 chance。** T-zero top-1 2/8（25%）、平均 rank 2.25，優於名目 20%／3；T-irrelevant rank 2.625。乾跑的 V4 通過，n=8 的 V4 顯示 `false`。原因是 5 候選本身帶有語言先驗，且候選順序在 n=8 沒有平衡（6/8 的 gold 落在 index 3）。
6. **沒有 EOS 塌縮。** 五臂的第一步 EOS 機率平均約 0，rank 在中位數數千到兩萬。自由生成 exact 全部 0/8，contains 為 T-full 5／T-summary 7／S-schema 7／T-zero 0／T-irrelevant 0；只作診斷。

## 2. 模型與環境身份

| 項目 | 值 |
| --- | --- |
| Model | `Qwen3ForCausalLM`，本地 `data/models/qwen3-0.6b` |
| 參數數 | 596,049,920 |
| dtype／device | `torch.bfloat16`／CPU |
| Config SHA-256 | `660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd` |
| Weights SHA-256 | `f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b` |
| Tokenizer SHA-256 | `aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4` |
| Generation config SHA-256 | `2325da0f15bb848e018c5ae071b7943332e9f871d6b60e2ed22ca97d4cb993d2` |
| Tokenizer | `Qwen2Tokenizer`，vocab 151,643，EOS 151,645 |
| Torch | 2.15.0+cu132（本輪不使用 CUDA／XPU） |

權重 hash 與 [RMT_ORACLE_DECODE_REPORT_2026-12-14.md](RMT_ORACLE_DECODE_REPORT_2026-12-14.md) 記錄的 base weights hash 相同；本輪沒有接 RMT adapter。

## 3. 執行紀錄

### 3.1 安全前置

```text
branch: main
HEAD:   527411d3f76b1309c29f7ebf45f35681b7288390
staged: none
stash:  none
```

開跑前的 4 個 tracked 修改＋`dsdc_trigger.py` untracked 均保持原樣；受保護檔案的 hash 見 §10。
R0 報告與研究計畫都存在，未被覆寫。

### 3.2 單元測試（不載入模型）

```bash
.venv/bin/python -m pytest tests/research/r1a -q
# 11 passed
```

### 3.3 乾跑（n=4）

- **第 1 輪：harness 在寫 `run_meta_dry.json` 時失敗**（`Path` 不能 JSON 序列化，屬 C 類實作錯誤）。該輪的 manifest／summary 已移到
  `data/intelligence_reports/r1a/round1_meta_failure/` 保存，**不作為證據**。
- 修正只改 isolated harness 的 metadata 序列化，不碰核心檔。
- **第 2 輪：V1–V7 全部通過**（64 與 128），40 筆 records，耗時 427.43 秒。

### 3.4 探索（n=8）

- 80 筆 records，耗時 845.69 秒。
- 與乾跑使用不重疊的 sample IDs：乾跑 100–103，探索 0–7。

### 3.5 實際命令

```bash
.venv/bin/python -m pytest tests/research/r1a -q
.venv/bin/python scripts/research/r1a_representation_baseline.py --split dry
.venv/bin/python scripts/research/r1a_representation_baseline.py --split explore
```

原始輸出：

```text
data/intelligence_reports/r1a/manifests_dry.jsonl
data/intelligence_reports/r1a/summary_dry.json
data/intelligence_reports/r1a/run_meta_dry.json
data/intelligence_reports/r1a/manifests_explore.jsonl
data/intelligence_reports/r1a/summary_explore.json
data/intelligence_reports/r1a/run_meta_explore.json
data/intelligence_reports/r1a/round1_meta_failure/   # 第 1 輪乾跑，不採用
```

`data/` 是 gitignored，這些檔案不進版控；報告內的每個數字都可從上述 JSON 重算。

## 4. 設計落地與匹配

| 項目 | 實際值 |
| --- | --- |
| 臂 | T-full、T-summary、S-schema、T-zero、T-irrelevant |
| 預算 | 64、128（狀態區塊 token 上限） |
| 事實數 | 1 目標＋2 干擾＝3；干擾事實的 subject 與 relation 都不同於目標 |
| 候選 | 目標 relation 的 5 個值；gold 一定在內 |
| 候選順序 | `random.Random(seed+1000+sample_id)` 洗牌並記錄 |
| 主要分數 | 候選 value-token 的平均 log-probability（不含 EOS／prompt） |
| 次要分數 | sum log-probability、margin、MRR |
| 生成診斷 | greedy、最多 8 tokens、EOS 停止 |

**實際狀態區塊大小（n=8，budget 64）**

| 臂 | tokens min／max／mean | bytes min／max／mean |
| --- | --- | --- |
| T-full | 41／47／43.5 | 127／141／133.1 |
| T-summary | 32／39／35.1 | 100／114／106.1 |
| S-schema | 53／60／56.1 | 155／169／161.1 |
| T-zero | 4／4／4.0 | 15／15／15.0 |
| T-irrelevant | 40／46／42.8 | 126／139／130.1 |

- T-full／T-summary／S-schema 的資訊等價：120 筆 records 全部通過 `(subject, relation, value)` 重建核對；S-schema 可 `json.loads`。
- T-irrelevant 與 T-full 的 token 差平均約 −0.7（40–46 vs 41–47），照實報告，不做補白。
- 64 預算對 S-schema 接近上限（最大 60）；128 對所有臂都不是約束。

## 5. 結果

### 5.1 分臂摘要（budget 64；budget 128 逐項相同）

| 臂 | n | top-1 | 平均 rank | MRR | 平均 margin | 平均 gold score | 平均 state tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T-full | 8 | 8/8 | 1.000 | 1.000 | +2.837 | −1.283 | 43.5 |
| T-summary | 8 | 8/8 | 1.000 | 1.000 | +3.829 | −0.312 | 35.1 |
| S-schema | 8 | 8/8 | 1.000 | 1.000 | +3.770 | −0.340 | 56.1 |
| T-zero | 8 | 2/8 | 2.250 | 0.542 | −1.064 | −5.638 | 4.0 |
| T-irrelevant | 8 | 2/8 | 2.625 | 0.515 | −1.443 | −5.624 | 42.8 |

名目 chance：top-1 20%、平均 rank 3、MRR 約 0.4567。

### 5.2 逐題 gold rank（budget 64）

| Sample | T-full | T-summary | S-schema | T-zero | T-irrelevant |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 1 | 1 | 1 | 3 | 4 |
| 1 | 1 | 1 | 1 | 2 | 2 |
| 2 | 1 | 1 | 1 | 3 | 5 |
| 3 | 1 | 1 | 1 | 3 | 3 |
| 4 | 1 | 1 | 1 | 2 | 1 |
| 5 | 1 | 1 | 1 | 3 | 3 |
| 6 | 1 | 1 | 1 | 1 | 2 |
| 7 | 1 | 1 | 1 | 1 | 1 |

### 5.3 配對差值（T-summary／S-schema 等 − 對照，gold mean logprob；n=8）

| 配對 | 平均差 | paired bootstrap 95% 區間 |
| --- | ---: | --- |
| T-full − T-zero | +4.355 | [+3.227, +5.678] |
| T-summary − T-zero | +5.326 | [+4.312, +6.561] |
| S-schema − T-zero | +5.298 | [+4.318, +6.495] |
| T-irrelevant − T-zero | +0.014 | [−0.380, +0.418] |
| T-summary − T-full | +0.970 | [+0.408, +1.805] |
| S-schema − T-full | +0.942 | [+0.340, +1.834] |

單 seed、n=8、天花板效應；區間只作描述，不宣稱泛化或顯著性。

### 5.4 正／負控制

- **正控制（乾跑，預註冊 gate）**：T-full top-1 4/4、rank 1.0、gold score 高於 T-zero → **通過**。
- **負控制（乾跑）**：T-zero 0/4、rank 3.5；T-irrelevant 1/4、rank 2.75 → **通過**（top-1 ≤1、rank ≥2.5）。
- **負控制（探索 n=8，非乾跑 gate）**：T-zero 2/8、rank 2.25；T-irrelevant 2/8、rank 2.625 → T-zero 的平均 rank 低於 2.5，`V4_negative_controls=false`。
  - 判讀：模型在沒有任何事實時仍有語言先驗（某些候選值本來就比較可能），所以名目 20%／3 不是實際 zero-state 分布。這不影響 T-full vs T-zero 的差距，但限制了「8/8 完全來自 state」的強度。
- **T-irrelevant − T-zero 差值**：+0.014（區間跨 0）→ 無關文本沒有提供可測的額外優勢。

### 5.5 Gate 表

| Gate | 乾跑 n=4（64／128） | 探索 n=8（64／128） |
| --- | --- | --- |
| V1 預算 | true | true |
| V2 可評分 | true | true |
| V3 正控制 | true | true |
| V4 負控制 | true | **false**（T-zero rank 2.25） |
| V5 無 prompt 洩漏 | true | true |
| V6 Manifest 完整 | true | true |
| V7 重算一致 | true | true |

V4 在預註冊中是**乾跑**的有效性 gate；它在 n=8 的 false 是探索性描述，不是把 n=8 判成 INVALID。報告不隱藏它。

### 5.6 候選長度與順序偏差

| 臂 | 候選平均 tokens | 平均 score | corr(token 數, mean logprob) |
| --- | ---: | ---: | ---: |
| T-full | 1.65 | −6.24 | +0.731 |
| T-summary | 1.65 | −5.98 | +0.735 |
| S-schema | 1.65 | −6.15 | +0.736 |
| T-zero | 1.65 | −7.71 | +0.888 |
| T-irrelevant | 1.65 | −7.21 | +0.847 |

- 平均分數對較長的候選有偏好；這是 mean logprob 的已知長度偏差。所有臂共用同一候選集，配對比較受部分控制，但單題 rank 仍可能受影響。sum logprob 已一併保存。
- **候選順序未平衡**：n=8 的 gold index 分布是 `[0, 0, 2, 6, 0]`，6/8 在 index 3。T-zero 的兩個 top-1 都恰好是 index 3 的 gold。固定 seed 洗牌在小 n 下沒有達到平衡；下一輪應改用分層排列。

### 5.7 手算核對（sample 0、T-full、budget 64）

```text
gold = Kilure / 最喜歡的顏色 / 黃色
候選：
  紅色 rank 3  tokens=2  token_lp=[-7.349219, -0.149742] mean=-3.749480
  綠色 rank 4  tokens=2  token_lp=[-9.724219, -0.068955] mean=-4.896587
  紫色 rank 5  tokens=1  token_lp=[-6.849219]               mean=-6.849219
  黃色 rank 1  tokens=2  token_lp=[-0.911719, -0.170876] mean=-0.541298
  藍色 rank 2  tokens=2  token_lp=[-6.974219, -0.115440] mean=-3.544829
gold_rank=1  margin=3.003532  mrr=1.0
重算：mean = sum(token_lp)/token_count；margin = gold − 最佳非 gold = -0.541298 − (-3.544829) = 3.003531
```

與 manifest 一致。EOS 機率 `1.96e-07`、rank 11,266；自由生成 `黃色\n\n根據上述事實，正確`（contains=true、exact=false）。

### 5.8 自由生成（診斷）

| 臂 | exact | contains | empty |
| --- | ---: | ---: | ---: |
| T-full | 0/8 | 5/8 | 0/8 |
| T-summary | 0/8 | 7/8 | 0/8 |
| S-schema | 0/8 | 7/8 | 0/8 |
| T-zero | 0/8 | 0/8 | 0/8 |
| T-irrelevant | 0/8 | 0/8 | 0/8 |

自由生成從未 exact 命中；contains 只表示黃金值出現在輸出中。它不替代 §5.1 的排序結果。

## 6. 判讀

### 6.1 可支持的結論

- 在 5 候選、3 事實、Qwen3-0.6B base、CPU bf16 的條件下，**文字與 schema 都足以讓模型把 gold 排到第一**（n=8，單 seed）。
- 量測管線有可診斷的正控制與可運作的 likelihood scoring；候選分數、rank、margin 可由 manifest 重算。
- 無關文本本身（T-irrelevant）沒有提供可測優勢；T-zero 與 T-irrelevant 都遠低於資訊臂。

### 6.2 不能支持的結論

- **不能說 S-schema 或 T-summary 比 T-full 好。** 三者都 8/8；分數差是天花板下的格式／長度描述。
- **不能說 64 與 128 預算有差異。** 所有狀態都小於 64。
- **不能說 latent／native 表示較差。** 本輪沒有 latent 臂（N/A）。
- **不能說模型「理解」或「有一般記憶」。** 這是合成事實、5 候選、單一模型。
- **不能說持續狀態成立。** 本輪沒有跨回合 state、沒有 restore、沒有跨 session。

### 6.3 失敗分類

| 類別 | 本輪實例 | 判定 |
| --- | --- | --- |
| **A 真正反證** | 無 | 沒有任何窄命題被本輪反證 |
| **B 方法／任務不匹配** | 未把自由生成當主要終點；未用 latent 臂 | 本輪沒有 B 類結論 |
| **C 實作／管線錯誤** | 乾跑第 1 輪的 `Path` JSON 序列化錯誤 | 已修正；該輪資料不採用 |
| **D 樣本或統計力不足** | n=8、單 seed、天花板、候選順序不平衡 | 只能描述，不能排序表示 |
| **E 結果不確定** | T-zero 先驗來源未定位；128 預算非約束；peak RSS 未量 | 標 unknown，不判失敗 |
| **F 僅支持較窄命題** | 「Qwen3-0.6B 在合成文字任務上可使用提供的 fact」 | 不推到其他模型或 latent |

沒有 A 級反證。C 已修。D／E 不得寫成「表示方案失敗」。

## 7. 資源與成本

| 項目 | 值 |
| --- | --- |
| 乾跑 wall time | 427.43 秒（40 records） |
| 探索 wall time | 845.69 秒（80 records） |
| 模型載入 | 約 2.33 秒 |
| 每次 forward | 未逐筆量；總時間已記錄 |
| Peak RSS | **本輪未量測**；先前同模型同 dtype 的載入檢查 Maximum RSS 約 2.16 GB |
| 裝置 | CPU；未使用 XPU／CUDA |
| 外部服務 | 無 |

## 8. 限制

1. 單一模型（Qwen3-0.6B base）、單一 dtype／device、單 seed。
2. 5 候選、3 事實的合成題；不是自然語言使用者任務。
3. 三個資訊臂已天花板，無法區分表示好壞。
4. Token budget 128 非約束；64 只對 schema 接近上限。
5. 候選平均 logprob 有長度偏差；候選順序在 n=8 未平衡。
6. T-zero 不是均勻 chance；它有語言先驗。
7. 沒有 latent／native 臂、沒有跨回合 state、沒有 restore、沒有跨 session、沒有跨模型。
8. 沒有做 RMT adapter 的比較；本輪刻意使用 base model，避免把 RMT 的 EOS／位置問題混進來。

## 9. 是否可進下一階段

- **R1-A：完成。**
- **R1-B：不進。** 預定 gate 是 (a) 真實 runtime tensor 注入、(b) decoder 對 held-out 高於 random／zero、(c) 可審計注入路徑；本輪三項都沒有建立。
- **R2 及之後：未開始。** 需要使用者另行授權，且 R2 的 model-initiated 臂仍缺 `model_request` producer。
- 若要繼續，最有資訊量的下一步是把任務難度提高（更多干擾、開放式候選、或更長的事實集），並用多 seed 與分層候選排列重跑 R1-A；這需要新的預註冊，不在本輪自行開始。

## 10. 受保護檔案與 Git

受保護的五個工作檔在開跑前後都只被讀取。SHA-256（開跑前）：

```text
10742146da25e603667aad8cddf6312191658f9b2a2dfaded7bfd98eacb3754a  apps/backend/src/ai/core/qwen_rmt_step.py
d7859cdf6f93d18de1efc326ac003e6b558ad22d8f4d49d3afa8dbceea44ab8d  apps/backend/src/ai/core/stateful_decoder.py
e478f499f6c227119eb942a0000b5e5777f15881d58db558ab8b7251cf4dd09a  apps/backend/src/ai/core/stateful_runtime.py
6e2275351a89e97416913435f93d55b3fa5fafd1ffd8beba68a5ae93b7e8b745  tests/ai/test_stateful_runtime.py
729bd46d7603fb98d0d7a97754d4086aae321f97e582c4bdbe352a04a15e4e18  apps/backend/src/ai/core/dsdc_trigger.py
```

本輪新增（全部是新的、未覆蓋既有檔）：

```text
docs/06-project-management/MODEL-SHELL-R1A-PREREG-2026-12-16.md
docs/06-project-management/MODEL-SHELL-R1A-REPORT-2026-12-16.md
scripts/research/r1a_representation_baseline.py
tests/research/r1a/test_r1a_scoring.py
data/intelligence_reports/r1a/            (gitignored 輸出)
```

branch／HEAD 未變；沒有 stage、commit 或 push。
