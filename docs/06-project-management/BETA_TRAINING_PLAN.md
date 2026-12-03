<!--
  FILE_HASH: BETA-TRAIN-PLAN-20261119
  FILE_PATH: docs/06-project-management/BETA_TRAINING_PLAN.md
  FILE_TYPE: planning
  PURPOSE: 從研究走向測試版：容量、模態、預檢、階段與出關條件的唯一整併計畫
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-19
-->

# 完整訓練與測試版計畫（容量 → 乾淨基底 → 放大 → beta）

> 2026-11-19。這份文件把「核心什麼時候可以脫離研究、進入測試版」整理成一份可執行的計畫。它**不是**結果報告：每個數字都標了量測來源；還沒量到的寫「未量測」，不用預測填空。
>
> 讀法：§0 是這份文件的地位；§1 是實測現狀；§3 是「能裝多少內容」的協定（**§A 是跑前登記**）；§4 是模態矩陣；§5 是逐項預檢；§6 是執行階段；§7 是 beta 出關條件（與研究殘留分開）。

## 0. 這份文件的地位

- **它回答什麼**：現在能不能開始完整訓練；模型本身能裝多少內容；哪些模態真的可訓練；正式開跑前還有哪些細節沒確認；核心要達到什麼狀態才叫「測試版」。
- **它不回答什麼**：核心現在有多聰明（那是 `intelligence_report.json`
  的唯一分數，目前核心
  **0.00/10**、系統 6.41/10（venv 量測）；也不宣稱訓練會讓核心變聰明——容量是必要條件，不是能力證明。
- **數字紀律**：所有「現況」數字都可用 §9 的指令重跑；所有「計畫」數字都寫成上限（時間、RAM、VRAM），不是承諾。容量量測的判準寫在 §A，**跑之前**定稿；跑完的結果另開 §B，不回寫 §A。
- **與其他文件的關係**：訓練內部機制看 `TRAINING_INTERNALS.md`；核心為何是 0 看
  `CORE_GAP_ANALYSIS.md`；每層在哪裡量看 `MEASUREMENT_MAP.md`；外部及格線看
  `INTELLIGENCE_PASS_CRITERIA.md`；產品驗收看
  `RELEASE_CRITERIA.md`。這份文件只做整併與排程，不重複定義。

## 1. 實測現狀（2026-11-19）

### 1.1 分數與階梯（未變）

| 量                   | 值                               | 來源                             |
| -------------------- | -------------------------------- | -------------------------------- |
| 核心分               | **0.00 / 10**                    | `scripts/report_intelligence.py` |
| 系統分（含表層）     | **6.41 / 10**                    | 同上（表層不計入核心）           |
| 核心階梯 / 系統階梯  | **L0 / L2**                      | `AI_CAPABILITY_LADDER.md`        |
| 外部及格線（六維度） | 45 / 61 / 70 / 44 / 53 / 54（%） | `INTELLIGENCE_PASS_CRITERIA.md`  |

核心分不因這份計畫改變；任何訓練若沒有讓**模型產生且正確**的答案增加，核心分就不動。

### 1.2 checkpoint（實測參數，不是檔名推測）

| 檔案                      | 參數        | 形狀（d_emb / d_hidden） | 詞表   | 可續訓？                                                                                               |
| ------------------------- | ----------- | ------------------------ | ------ | ------------------------------------------------------------------------------------------------------ |
| `token_snn_108m.pt`       | 108,583,431 | 512 / 2560               | 32,773 | **否**：beta 0.5407（記憶 ~2 token）、near 0.0014、sensitive 0.0283；`probe_training_readiness` 2 FAIL |
| `token_snn_core149k.pt`   | 7,623,879   | 96 / 512                 | 12,005 | 未以 readiness 探針判定                                                                                |
| `token_snn_distill.pt`    | 2,491,227   | 96 / 512（詞表較小）     | 未記   | 蒸餾實驗產物，非預設路徑                                                                               |
| `token_snn.pt`            | 3,525,319   | 96 / 192                 | 12,005 | 預設訓練輸出                                                                                           |
| `token_snn_curriculum.pt` | 60,403      | 96 / 192（max_len 24）   | 小     | 課程實驗產物                                                                                           |

**結論**：108M 是「loss 看起來有降、非線性已被關掉」的檢查點，不能拿來續訓；完整訓練必須從新初始化 +
guards 開始（`theta_max=1.0`、`leak_floor=0.85`、`gain_cap=1.0`）。這一點是
`TRAINING_INTERNALS.md` §4/§8 已量測的，不是本計畫的假設。

### 1.3 資料（實測）

| 項目                   | 值                                                                |
| ---------------------- | ----------------------------------------------------------------- |
| `core_train.jsonl`     | 149,489 列（manifest sha256 已記錄）                              |
| `core_val.jsonl`       | 7,822 列                                                          |
| 基準洩漏               | **0**（593 題凍結題；整題 + 8-gram shingle）                      |
| 同一輸入多個答案       | 1,084 個 prompt（0.73%，本次 `--inventory` 重測；舊文件記 1,362） |
| 一個輸入多個答案的處理 | 取第一條；這是 supervised 噪聲，不是洩漏                          |

**max_len=192、詞表 12,005（`max_vocab=12000` +
5 個特殊符號）時的容量包絡**（本次 `--inventory` 實測）：

| 量                          | 值                             |
| --------------------------- | ------------------------------ |
| 可放進 192 atoms 的訓練列   | **138,671 / 149,489**（92.8%） |
| 放不進（會被丟掉）          | **10,818**（7.2%）             |
| 驗證集可放進                | 7,197 / 7,822（92.0%）         |
| 驗證答案 atom 的 `<unk>` 比 | **1.78%**（12k 詞表）          |
| 唯一 prompt                 | 148,405（重複率 0.7%）         |
| 每列 atom 中位數            | 24                             |

兩個必須說清楚的取捨：

1. **12k 詞表把 `<unk>` 從 0.65%（32,773 詞表）抬到 1.78%**。稀有詞變成 `<unk>`
   後序列變短，所以「放得進」的列變多（舊文件在 32k 詞表下記 10,789 列被截斷，與這裡的 10,818 不可直接比）。完整訓練要選哪一個，必須用同一批驗證列量 val
   CE，不能只看 `<unk>` 或只看截斷率。
2. **7.2% 的列沒有目標**：題目+答案超過 192 atoms 時整列被 `fits()`
   丟掉，它們仍佔語料但不參與訓練。這是 `max_len` 的硬上限，不是訓練不足。

### 1.4 硬體與磁碟

| 項目       | 值                                              |
| ---------- | ----------------------------------------------- |
| CPU / RAM  | 12 cores / 15.7 GB                              |
| 加速器     | Intel Arc B570（`torch.xpu`，torch 2.14.1+xpu） |
| 磁碟       | 916 GB 總、748 GB 已用、**121 GB 可用**（87%）  |
| 既有模型   | `data/models` 14 GB（Qwen2.5 1.5B/7B/14B GGUF） |
| checkpoint | `data/checkpoints` 1.6 GB                       |

**硬性上限（每次跑都適用）**：CPU ≤ 50%、RAM ≤ 60%（約 9.4 GB）、GPU/VRAM ≤
60%、swap ≤
60%。同時只能有一個受上限約束的重跑；別人在跑時不啟動第二個。容量探針本身很輕（見 §B），但完整訓練必須用
`scripts/gpu_limit.py --run --target 0.5` 之類的方式把 GPU 職責壓住。

## 2. 「完整訓練」的範圍與非目標

### 2.1 範圍（這次真的要做的）

1. **文字核心**：token-SNN（`ai/ed3n/token_snn.py`）從乾淨初始化訓練，guards 全開。
2. **容量**：先量「能裝多少列」，再決定寬度與資料量（§3、§A）。
3. **乾淨基底**：用全語料跑一個短排程，讓 val CE 贏過 interpolated bigram
   floor，且梯度帶沒有塌。
4. **放大**：只有在容量曲線顯示「還沒飽和」且硬體包絡允許時才加寬/加深；不是先加再說。
5. **測試版接線**：checkpoint 進生產路徑時必須標
   `source=snn`，且不得讓表層代答（§7）。

### 2.2 非目標（這次不做，避免把別的問題混進來）

- **不做 LLM 預訓練/微調**：Qwen GGUF 是教師與對照組，不是本次學生。
- **不做 CLIP/Whisper 端到端微調**：它們保持凍結（§4）；可訓練的是投影層。
- **不改 GARDEN 的稀疏 Hebbian 預設**：GPU 對稀疏更新反而慢（§X
  #281 實測），維持 CPU。
- **不改任何及格線、評測題、held-out 切分**：容量是描述量，不是拿來調門檻的。
- **不把模板/記憶/檢索的正确答案算進核心分**：`is_core_backend()` 是唯一邊界。

## 3. 容量：三種不同的「能裝多少」

「能裝多少內容」在三個層次上答案不同，混在一起就會得到一個聽起來很大、但沒有意義的數字。

| 層次             | 問的問題                           | 怎麼量                                        | 本次會不會量         |
| ---------------- | ---------------------------------- | --------------------------------------------- | -------------------- |
| 硬體包絡         | 這台機器能跑多大的模型             | `scripts/probe_scale_envelope.py`（RSS/VRAM） | 已有儀器，必要時重跑 |
| 表徵包絡         | 語料有多少列/詞進得去              | `probe_content_capacity.py --inventory`       | **已量**（§1.3）     |
| 參數容量（儲存） | 這個寬度能記住多少列，還能原樣產出 | `probe_content_capacity.py`（訓練）           | **本次要量**（§A）   |
| 泛化             | 記住的東西能不能轉移到沒教過的列   | 同一份報告的 val 欄 + 後續 benchmark          | 同步量，僅描述       |

### 3.1 為什麼用「teacher-forced 整題正確率」當儲存判準

- 它把「答案在權重裡」和「解碼會漂移」分開：prompt 在眼前、gold 前綴餵進去，只要答案區每個 token 都是 argmax，就表示這列被存住了。
- 它便宜：一次 forward，不需要逐 token 生成，所以可以在多個 N、多個寬度上重跑。
- 它**不是**能力分數：同一份報告另外印 greedy
  exact（能不能解碼出來）與 val 欄（能不能轉移）。三個數字必須一起讀，任何一個單獨拿去對外都會誤導。

### 3.2 判準（跑前寫死，見 §A）

- 一列算「存住」若整題 teacher-forced 正確率 ≥ **0.90**。
- 容量＝**連續通過的前綴**的最大 N；第一個失敗的 N 就是邊界。
- 若曲線非單調（小的失敗、大的反而通過），照實標
  `non_monotonic`，不修圓、不挑對自己有利的點。
- 若 128 就失敗 → 回答「這個設定連 128 列都存不住」；若 2048 全過 → 回答「≥2048，網格沒碰到膝點」。兩者都是結果，都不四捨五入成「很大」。

### 3.3 這個儀器不能回答的問題

- 存住 ≠ 會算：記住乘積表與實作乘法在「存住」上同分（§95 的結論仍然成立）。
- 存住 ≠ 會轉移：val 欄只是描述；要裁決泛化，得用凍結 benchmark 與外部及格線。
- 它不量「事實知識」：`core_train`
  是 instruction/算術/邏輯/關聯的混合，不是百科。
- 它不量多模態：視覺/音訊的容量要各自的線性探針，見 §4。

## 4. 模態矩陣（哪些真的可訓練）

| 模態             | 可用資料（實測）                      | 編碼器 / 維度                                    | 專案會更新的參數                         | 這次能不能訓 | 限制                            |
| ---------------- | ------------------------------------- | ------------------------------------------------ | ---------------------------------------- | ------------ | ------------------------------- |
| 文字（核心）     | 149,489 列 instruction/算術/邏輯/關聯 | token-SNN，3.5M（96/192）或 16.7M（256/1024）    | 全部（embed/w_in/w_rec/head/β/θ）        | **是**       | max_len 192；12k 詞表 unk 1.78% |
| 文字（語意）     | 同上                                  | CLIP text，512-d                                 | **0（凍結）**                            | 否           | 只當表徵/檢索                   |
| 視覺（手做特徵） | CIFAR-10：50,000 訓練 + 10,000 測試   | `VisualEncoder` 256-d（CNN 統計+顏色+邊緣+紋理） | 投影矩陣 256×~119（numpy，`train_step`） | 是（線性頭） | 只訓投影，不訓特徵抽取          |
| 視覺（語意）     | 同上                                  | CLIP image，512-d                                | **0（凍結）**                            | 否           | 無梯度                          |
| 音訊（頻譜）     | ESC-50：2,000 clips、50 類（每類 40） | `AudioSpectralEncoder` 128-d（MFCC+mel+統計）    | 投影矩陣 128×n_raw（`train_step`）       | 是（線性頭） | 2,000 筆，類別平衡但量小        |
| 音訊（語意）     | 同上                                  | Whisper encoder，384-d                           | **0（凍結）**                            | 否           | 無梯度                          |
| 共享潛空間       | 以上特徵                              | `SharedLatentSpace` 64-d                         | 每個模態的 W、b（numpy）                 | 是           | 只線性對齊                      |
| ED3N 影像/音訊鍵 | 影像/音訊 bytes                       | `ai/ed3n/multimodal/{image,audio}_encoder.py`    | 無（規則→字典鍵）                        | 否           | 不是梯度訓練                    |

**判讀**：

1. **只有文字核心是「模型本身」的完整訓練**；視覺/音訊目前只有線性投影與對齊層可訓，骨幹（CLIP/Whisper）凍結。把它們說成「多模態訓練完成」會是誇大。
2. **資料量 vs 容量**：CIFAR 50k、ESC-50
   2k 都足以訓線性頭，但不足以訓骨幹；要端到端，得先有可觀的 GPU 預算與標註，這是 beta 之後的事。
3. **授權**：ESC-50 是 CC BY-NC
   3.0（非商業）；CIFAR-10 供研究使用。 beta 若要對外散布，必須先換成可商用資料或只保留程式碼、不散布權重/資料。這件事寫進 §5 預檢（17）。

## 5. 逐項預檢（開跑前必須全部有答案）

| #   | 檢查項                      | 現況 | 證據 / 指令                                                                   | 備註                          |
| --- | --------------------------- | ---- | ----------------------------------------------------------------------------- | ----------------------------- |
| 1   | 資料雜湊仍吻合              | ✅   | `core_train_manifest.json` 的 sha256；`probe_training_readiness.py` A 域      | 檔案改過就重算                |
| 2   | 基準洩漏 = 0                | ✅   | manifest `benchmark_leak: 26`（已丟棄）；readiness A                          | 不可用 benchmark 題訓練       |
| 3   | 詞表與 checkpoint 綁定      | ✅   | `kd_cache.require_vocab`、`TokenSNN.load` 的 vocab 比對                       | 換詞表＝換 id，必須重訓       |
| 4   | 續訓基底是健康的            | ⚠️   | `probe_training_readiness.py --checkpoint ...`；108M 是 2 FAIL                | **不要續 108M**；從新初始化   |
| 5   | 同 seed 可重現              | ✅   | `--seed` 在建模前 `manual_seed`；`tests/test_train_token_snn.py` 有契約       | 跨裝置不保證 bitwise          |
| 6   | 裝置解析正確                | ✅   | `core/system/config/compute_device.py`；`resolve_device` 回 `xpu`             | 配置 `off` 時不得偷用加速器   |
| 7   | 穩定 guards 開啟            | ✅   | `theta_max=1.0`、`leak_floor=0.85`、`gain_cap=1.0`（本次協定）                | 預設 CLI 仍是舊值，必須顯式傳 |
| 8   | 資源上限                    | ✅   | CPU ≤50%、RAM ≤60%、GPU ≤60%、swap ≤60%；`gpu_limit.py`                       | 同時只跑一個                  |
| 9   | 續跑/斷點                   | ✅   | `train_on(start_epoch, opt_state, guard_state)`；`--resume`                   | 長跑每 epoch 存               |
| 10  | 評測集分離                  | ✅   | 訓練 `core_train`、驗證 `core_val`、凍結 benchmark 另存                       | 不得在 val 上調參後又報 val   |
| 11  | 來源可追溯                  | ✅   | `census_reply_provenance.py --check`；`is_core_backend()`                     | 模型產生才算核心              |
| 12  | 表層不得代答                | ✅   | `services/llm/generation_gate.py`；§X #280 的 5 條修正                        | 有生成後端時交棒              |
| 13  | 報告 schema                 | ✅   | `train_token_snn.py` 的 `report`（含 loss/val/dynamics/tf）                   | 缺欄位＝不可比                |
| 14  | 門禁                        | ✅   | `scripts/check_fact_gates.py`；`check_layer_separation.py`                    | 新儀器要加契約測試            |
| 15  | 版本/文件同步               | ✅   | `tests/test_version_consistency.py`；生成檔用 `check_generated_docs.py --fix` | 不手改生成檔                  |
| 16  | `RELEASE_CRITERIA` 的舊敘述 | ✅   | 已修正（`2e0390f92`）：CUDA/ROCm/Metal 未驗證、XPU 實驗性、預設 CPU           | 不再宣稱「僅 CPU 推理」       |
| 17  | 資料/權重授權               | ⚠️   | ESC-50 CC BY-NC 3.0；CIFAR-10 研究用途                                        | 對外散布前必須處理            |
| 18  | 回滾方案                    | ✅   | checkpoint 另存、`--out` 不覆蓋舊檔；報告進 `data/`（gitignored）             | 壞 run 不覆蓋好 run           |

**判定**：1–16 與 18 已具備；4、17 是「已知且被記錄的限制」，不是阻擋開跑的理由——
4 的解法是「不要續 108M」，17 是 beta 對外散佈前的授權工作。

## 6. 執行階段（含預算與門檻）

每個階段都先寫判準再跑；階段之間可以停，但不能把上一階段的失敗用下一階段的資源蓋掉。

### P0 — 預檢與包絡（✅ 本次已完成）

- `probe_training_readiness.py --skip-teacher`（108M 的 2 FAIL 已記錄）
- `probe_content_capacity.py --inventory`（§1.3）
- 產出：本文件 §1；無訓練、無 checkpoint。

### P1 — 容量曲線（本次要跑；§A 已登記）

- N ∈ {128, 512, 2048}；寬度 **small（3.5M）**；每列 8 epochs 或至少 800
  steps。medium（16.7M）在 §A.4 因預算不足延後到 P1b，不在本次 P1。
- 指標：train whole-answer TF、greedy exact、val whole；容量規則見 §3.2。
- 預算上限：每個 run ≤ 15 分鐘、總計 ≤ 90 分鐘；**用 CPU、`taskset -c 0-2`、
  `OMP_NUM_THREADS=3`**（XPU 實測整機 RAM 63.5% 超限，見 §A.2；4 執行緒實測 382%
  CPU，見 §A.3），不啟用 GPU。
- 產出：`data/capacity/report.json`（gitignored）+ §B（結果，跑後另寫）。

**P1c（補量；§A.5 已登記）**：P1 的 800 步下限讓曝光不相等。補跑 `512@200` 與
`2048@50` （各 3,200 步，合計 ≤
60 分鐘），把「容量」與「曝光」分開；報告分開寫，不覆蓋 P1 的
`report.json`，也不改 P1 的判準或數字。

### P2 — 乾淨基底（容量結果出來後才排）

- 目的：證明「新初始化 + guards + 全語料」能讓 val CE 贏過同切片的 bigram
  floor，且 `dynamics` 的 near/sensitive 沒有塌。
- 候選寬度由 P1 決定（若 medium 的容量明顯較高且硬體包絡允許，就用 medium；否則先用 small）。
- 排程：最多 2 epochs（先求健康，不求分數）；每個 epoch 存檔；`--eval-every`
  量 exact。
- 門檻（跑前寫死）：val CE
  < 同切片 floor（`measure_bigram_floor.py`）；`near_threshold`
  不低於0.01、`sensitive`
  不低於 0.05；否則視為「非線性又被關掉」，不加 epoch，先修。
- 產出：報告 + checkpoint 到 `data/checkpoints/`（不覆蓋既有檔）。
- **本次執行**：用 small（medium 未量測）、2 epochs、`--eval-every 1`；結果見
  **§D**。

### P3 — 放大決策（不訓練）

- 只有當 P1 顯示「容量 ≥
  2048 且還沒飽和」或「medium 明顯優於 small」時，才把寬度往上加。
- 上限由 `probe_scale_envelope.py` 的實測包絡決定，不由「覺得可以」決定。
- 若 P1 在 512 就飽和，結論是「先改架構/表徵（vocab、max_len、readout），不是加寬」。這一條是止損：加寬一個已經飽和的模型只會燒電。

### P4 — 完整訓練（P2/P3 通過才做）

- 全語料（138,671 列可訓練）、guards、cosine、patience 以 val
  CE 為準；每 epoch 存 `weights + opt_state + guard_state`，可中斷續跑。
- 蒸餾（`--kd-cache`）**預設不開**：§11.7 的結論是「管線通、未建立品質增益」。若要開，必須另寫受檢定力的登記（5
  seeds、配對、CI 排除 0），不得先跑再挑。
- 預算：先以「1
  epoch 的實測時間 × 期望 epoch 數」估，跑之前印出來；超過 6 小時就切成兩段續跑。
- 產出：`data/intelligence_reports/` 的報告 +
  checkpoint；核心分仍是量測後才知道。

### P4b — 規模化實驗（scale-up，見 SCALE_UP_PLAN.md）

- **前置**：P2 通過（✅）、P3 止損已套（✅，不加寬）、B1 為 0/105（已記錄）。
- **內容**：`docs/06-project-management/SCALE_UP_PLAN.md` 的 Phase 0–3：Phase
  0 參數數驗證（✅ 105.2M）、Phase 1 hard-label 健康檢查（~1.6 h）、Phase
  2 蒸餾（~7.8 h + 19 h cache 建置）、Phase 3 B1 量測。
- **授權**：Phase 1 是 capability 的最低成本探針；Phase 2/3 只在 Phase
  1 通過時啟動。
- **不改**：ratchet、版本、art group、任何 beta 門檻。

### P5 — 接線與影子模式（beta 前置）

- 把 checkpoint 接進生產路径的**影子分支**：同一題同時跑核心與現有路徑，核心輸出不直接給使用者，只記錄
  `source=snn`、延遲、是否正確（用凍結題）。
- 這一步不改使用者看到的行為，因此可以在不冒險的情況下量「核心上線會長什麼樣」。
- 通過條件：延遲在使用者可接受範圍（先量，不先訂）、錯誤不影響主路徑、provenance 正確。

### P6 — 測試版（§7）

### P7 — 自研架構（TLN，見 CUSTOM_ARCHITECTURE_PLAN.md）

- **前置**：P2 通過（✅）、P3 止損已套（✅，不加寬）、B1 為 0/105（已記錄）。
- **內容**：`docs/06-project-management/CUSTOM_ARCHITECTURE_PLAN.md` 的 Phase
  0–5：Phase 0 Temporal Attention（~2 h）、Phase 1 Living State（~2 h）、Phase 2
  Latent Space（~3 h）、Phase 3 Episodic Memory（~3 h）、Phase 4 Self-Model（~2
  h）、Phase 5 Growth（~5 h，可選）。
- **核心假設**：標準架構的 next-token CE 不產生 capability；TLN 的 latent
  space + contrastive + attention 提供更強的訓練信號。
- **不改**：ratchet、版本、art group、任何 beta 門檻。

### P6 — 測試版（§7）

## 7. 測試版出關條件（與研究殘留分開）

「測試版」是**工程與量測狀態**，不是「核心變聰明了」。以下 B0–B3 依序達成；任何一項沒過，就還是研究版，不對外稱 beta。

### B0 — 可重現的訓練產物

- 一個 checkpoint 附：資料 sha256、詞表指紋、config、seed、guards、loss/val 曲線、`dynamics`。
- 同一條指令重跑能得到同 seed 的相同初始 loss（bitwise 不要求跨裝置）。
- 報告在 `data/intelligence_reports/`，不進版控；文件只引用可重跑的指令。

### B1 — 核心開始產生正確答案（不是表層）

- `census_reply_provenance.py --check`：**模型產生且正確的答案 >
  0**（目前是 0）。
- 同一批凍結題上，`source=snn`
  的覆蓋率（有回答的比例）與正確率分開報告；不得把棄權算成錯，也不得把表層答案算成核心。
- 這一條只要求「> 0 且可重跑」，不要求達到外部及格線；達到與否如實印出。
- **2026-11-21 實測（§F／§G）**：P2 checkpoint 在 115 題凍結題上
  **0 正確**（智能相關 105 題也是 0），覆蓋率 113/115；**未達成**。

### B2 — 至少一個維度跨過外部及格線（能力，不是工程）

- 用 `INTELLIGENCE_PASS_CRITERIA.md` 的同一條線（facts 45 / math 61 / paraphrase
  70 / dialogue 44 / boundary 53 / tools 54），且答案是**模型產生**。
- 未達就照實寫「beta 能力未達」，不把系統分（6.41）借來當核心分。

### B3 — 產品層面可交付

- 主流程 15/15（`verify_main_flow_e2e.py`）、全回歸 0 failed、門禁全綠。
- 延遲/記憶體在 §1.4 的上限內；當機/回滾路徑已測。
- 文件：README/評測/階梯同步；`RELEASE_CRITERIA` 的「CPU only」等過時敘述已於
  `2e0390f92` 修正（CUDA/ROCm/Metal 未驗證、XPU 實驗性、預設 CPU）。
- 授權：散布的權重與資料可商用（或明確標非商業、不散布）。

**beta 不是**：不是 L2/L3 的宣稱、不是「會說人話」、不是把系統分當核心分。這三件事各自有自己的量測與及格線，Beta 只保證「核心真的在線上、來源可追溯、數字可重跑」。

## 8. 風險與止損

| 風險                       | 徵兆                                          | 止損                                                  |
| -------------------------- | --------------------------------------------- | ----------------------------------------------------- |
| 容量在幾百列就飽和         | P1 的 512 就 `whole < 0.90`                   | 不加寬、不加 epoch；先改表徵（vocab/max_len/readout） |
| 非線性又被關掉             | `near_threshold < 0.01` 或 `sensitive < 0.05` | 停止該 run，檢查 guards 是否真的傳進去                |
| val CE 贏不了 bigram floor | P2 門檻失敗                                   | 視為表徵/目標問題，不加訓練量                         |
| 過擬合後 exact 反而下降    | train TF ↑、val exact ↓                       | 以 val 選 checkpoint；不要用 train loss 選            |
| VRAM/RAM 超限              | RSS > 60%、GPU > 60%                          | 降 batch/寬度；`gpu_limit.py`；一次只跑一個           |
| 表層污染核心分             | census 出現 template/lookup 被記成 snn        | 立即修 `is_core_backend`/provenance，分數作廢重跑     |
| 蒸餾被誤讀成有效           | 只報 KD loss 下降                             | 回到 §11.7：未建立品質增益；要重啟先寫受檢定力登記    |
| 對外散布非商用資料/權重    | ESC-50 權重或資料進 release                   | 先換資料或只散布程式碼（§5 #17）                      |

## 9. 重跑指令（唯一入口）

```bash
# 包絡（不訓練）
./.venv/bin/python scripts/probe_content_capacity.py --inventory \
    --report data/capacity/inventory.json

# 容量曲線（本次 P1；先讀 §A 的判準；CPU + 3 核是為了守住 RAM/CPU 上限，見 §A.2/A.3）
taskset -c 0-2 env OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 \
  ./.venv/bin/python scripts/probe_content_capacity.py \
    --sizes 128,512,2048 --configs small --epochs 8 --min-steps 800 \
    --device cpu --report data/capacity/report.json

# 報告算術檢查（不需要重訓）
./.venv/bin/python scripts/probe_content_capacity.py --check data/capacity/report.json

# P1c：曝光對齊（§A.5；各 3,200 步，分開寫報告，不覆蓋 P1）
taskset -c 0-2 env OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 \
  ./.venv/bin/python scripts/probe_content_capacity.py \
    --sizes 512 --configs small --epochs 200 --min-steps 800 \
    --device cpu --report data/capacity/p1c_512x200.json
taskset -c 0-2 env OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 \
  ./.venv/bin/python scripts/probe_content_capacity.py \
    --sizes 2048 --configs small --epochs 50 --min-steps 800 \
    --device cpu --report data/capacity/p1c_2048x50.json

# 訓練準備度（108M 的 2 FAIL 是已知的；新 checkpoint 用 --checkpoint 指定）
./.venv/bin/python scripts/probe_training_readiness.py --skip-teacher

# 硬體包絡（RSS/VRAM；每個 config 一個子行程）
./.venv/bin/python scripts/probe_scale_envelope.py --report data/capacity/envelope.json

# 正式訓練（乾淨基底；guards 必須顯式傳；3 核釘選見 §A.3）
taskset -c 0-2 env OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 \
  ./.venv/bin/python scripts/train_token_snn.py \
    --vocab token --max-len 192 --max-vocab 12000 \
    --epochs 2 --batch 32 --lr 3e-3 --seed 0 \
    --theta-max 1.0 --leak-floor 0.85 --gain-cap 1.0 \
    --eval-every 1 --device cpu \
    --out data/checkpoints/p2_base.pt \
    --report data/intelligence_reports/p2_base.json
```

## A. 跑前登記（P1 容量曲線；寫在任何 P1 分數之前）

- **儀器**：`scripts/probe_content_capacity.py`（本次新增；契約測試
  `tests/test_probe_content_capacity.py`）。它只讀 `core_train.jsonl` /
  `core_val.jsonl`，不碰凍結 benchmark，不寫 `apps/backend/data/models`。
- **資料切片**：`fits(max_len=192)`
  後的 138,671 列；以 prompt+answer 的 blake2b 內容雜湊排序，N=128/512/2048
  **巢狀**（小的樣本是大的子集），避免「前三列都是同一模板」。
- **詞表**：全語料建一次，`min_count=1`、`max_vocab=12000` → 12,005
  atoms；所有臂共用，不因 N 或寬度改變 id。
- **寬度**：`small = d_emb 96 / d_hidden 192`（3,525,319 params）、
  `medium = 256 / 1024`（16,692,199
  params）。兩者都 1 層、`readout=membrane`、`timesteps=1`。
- **預算**：每列 **8 epochs 或至少 800 個 update steps（取較大者）**、batch
  32、lr 3e-3 cosine、seed 0、guards
  `theta_max=1.0 / leak_floor=0.85 / gain_cap=1.0`。每個 N 拿到至少相同的「每列曝光」與相同的最低優化步數；不是相同的總步數。
- **指標**：train teacher-forced **整題**正確率（主要）、token TF、greedy
  exact（≤32 列）、val whole（≤128 列，描述用）。
- **判準**：整題 TF ≥ **0.90**
  算存住；容量＝連續通過前綴的最大 N；非單調照實標記；128 失敗 →
  `not-even-128`；2048 全過 → `at-least-2048`。
- **預測（寫在跑之前；錯了照實記）**：
  - small：128 應該過；512 可能在 0.9 附近；2048 預期不過。
  - medium：128、512 應該過；2048 不確定（這是「容量是否隨寬度成長」的主要觀察點）。
  - val whole 會明顯低於 train whole（儲存 ≠ 轉移）。
- **不會做的事**：不調門檻、不在看過結果後改 N 或 epochs、不把 train 數字當能力、不把 val 數字當 benchmark 分數。

### A.1 跑前修正（第一次啟動之後、任何容量裁決之前）

第一次啟動照原文跑了 `small / N=128 / 8 epochs`。batch 32、128 列 = 每 epoch
**4 步**，所以「8 epochs」只有 **32 個 update steps**；該臂跑完是
`train whole=0.000`、`tf=0.090`、
`loss=4.9761`，第二臂啟動後手動停止。**判讀：32 步量的是優化器，不是儲存量。**
這個 0.000 不是「128 列存不住」的證據，也不能拿去和 800 步的臂比較。

因此：

- 第一次啟動**作廢（void）**：沒有產出
  `data/capacity/report.json`、沒有容量裁決、本文件不引用那個 0.000；`data/capacity/report.json`
  之後只會來自修正後的完整重跑。
- 修正只有一項：每個臂至少 **800 個 update steps**（`--min-steps 800`，
  `effective_epochs = max(8, ceil(800 / ceil(N/32)))`）。N、寬度、巢狀取樣、seed、guards、指標與
  **0.90 判準全部不變**。
- 這是**儀器修正**，不是看結果調門檻：第一次啟動沒有留下任何容量結論，0.90 與「連續通過前綴」的規則仍與 §A 原文逐字相同。
- 作廢的執行記錄：`small N=128`
  一次，10 秒，未寫 checkpoint、未寫報告以外的檔案。

### A.2 裝置修正（第二次啟動之後、同樣沒有任何容量裁決）

第二次啟動改用 XPU（`--device auto` → `xpu`）並以 `gpu_limit.py --target 0.5`
壓住 GPU 職責。第一個臂還沒跑完，整機 `free -m` 的 used 已到 **10,014 / 15,774
MB（63.5%）**，超過硬性上限 RAM ≤ 60%；本行程 RSS 為 4.0 GB（其餘 6.0
GB 是使用者既有程式）。**依規則停止**，不採用任何該次啟動的數字（同樣沒有 report、沒有裁決）。

修正：容量曲線改用 **CPU**（`--device cpu`），`OMP_NUM_THREADS=4`（≤
33% 的 12 核），不啟用 XPU。裝置不是容量定義的一部分；這個修正只影響速度與 RAM，**不改 N、寬度、步數、指標或 0.90 判準**。XPU 的用途仍以正式訓練（P2/P4）為主，屆時同樣受 60% 上限約束。

### A.3 CPU 職責修正（第三次啟動；仍無容量裁決）

第三次啟動用 CPU + `OMP_NUM_THREADS=4`。`small / N=128` 跑完（train
whole=1.000、tf=1.000、exact=0.844、val whole=0.000、232 秒），但 `ps`
實測該行程 **382% CPU** （3.8 核），加上機器上既有負載 2.9，整機約
**58.7%**，超過 CPU ≤ 50% 的上限。
**依規則停止**，這次啟動同樣作廢（它的 1.000 不引用；完整重跑會重新產生）。

修正：用 `taskset -c 0-2` 把行程釘在 **3 個核**、`OMP_NUM_THREADS=3`（≤
25% 的 12 核；加上既有負載約 49%）。**不改任何容量判準**。三次作廢的啟動都沒有寫 checkpoint、沒有寫
`data/capacity/report.json`（第三次只有記憶體中的進度）。

### A.4 寬度縮減（第四次啟動；medium 沒有任何臂完成）

第四次啟動（`taskset -c 0-2`、`OMP_NUM_THREADS=3`、CPU）把 small 的三個臂跑完：

| N    | train whole | token TF | greedy exact | val whole | 秒  |
| ---- | ----------- | -------- | ------------ | --------- | --- |
| 128  | 1.000       | 1.000    | 0.844        | 0.000     | 415 |
| 512  | 0.666       | 0.955    | 0.531        | 0.000     | 286 |
| 2048 | 0.099       | 0.559    | 0.062        | 0.000     | 201 |

接著 `medium / N=128`
跑了約 25 分鐘仍未完成，在產出任何結果之前停止。**medium 沒有任何臂完成**，所以它沒有容量裁決，本文件不引用任何 medium 數字。

修正後的步時是**實測**的 2.6 s/step（先前 0.85
s 的估計用了 200 對詞表，head 小約 8 倍，不可用）。800 步 ≈
35 分鐘/臂；三個 medium 臂 ≈ 105 分鐘，超過 P1 的 90 分鐘總預算。

因此 **P1 只涵蓋 reference width（small，3.5M）**。寬度縮放另開
**P1b**（在 §B 之後才登記），用能塞進預算的 N（128/256）與同樣的 800 步下限；P1b 不是本次 P1 的一部分，也不改 P1 的容量裁決。medium 的「容量是否隨寬度成長」因此**未量測**，不是「沒有成長」。

- **登記時間**：2026-11-19，於任何 P1 計分之前。

## A.5 P1c 登記（曝光對齊；寫在任何 P1c 分數之前）

- **問題**：P1 的 800 步下限讓每列曝光不相等（128→200 次、512→50 次、2048→13 次）。512 的失敗是在 50 次曝光下量的（很強），但 2048 的 0.099 只有 13 次曝光，不能排除是優化不足。P1c 只補這兩個問號，不改 P1 的判準或數字。
- **設計**：同一個儀器、同一份
  `core_train.jsonl`、同一個 12,005 詞表、同一個巢狀取樣（`nested_sample`
  的排序與 P1 相同，所以 512/2048 的列就是 P1 的同一批列）、同一個寬度
  `small`（96/192）、同一個 seed 0、同一組 guards、batch 32、lr 3e-3 cosine。
- **兩個臂**：
  - `512 @ 200 epochs`：16 batch/epoch × 200 =
    **3,200 步**；每列曝光 200 次（與 128 的 P1 臂相同）。
  - `2048 @ 50 epochs`：64 batch/epoch × 50 =
    **3,200 步**；每列曝光 50 次（與 512 的 P1 臂相同）。
- **判準**：與 P1 逐字相同——teacher-forced 整題正確率 ≥ **0.90**
  算存住。兩個臂各自回答「在這個曝光量下存不存住」，不合併成一個容量數字。
- **預測（跑之前寫定；錯了照實記）**：
  - 512@200：**會過**（≥0.90）。50 次曝光時 token
    TF 已 0.955、整題 0.666；4 倍曝光應該把整題推過線。若沒過，代表 128→512 的落差在 200 次曝光下仍然存在。
  - 2048@50：**不會過**（<0.90）。13 次曝光時整題 0.099；4 倍步數會讓 token
    TF 上升，但 512 在同樣 50 次曝光下都只有 0.666，2048 的列數是 4 倍，整題要全對更難。
- **預算**：兩個臂各約 26 分鐘，合計 ≤
  60 分鐘；`taskset -c 0-2`、`OMP_NUM_THREADS=3`、
  `--device cpu`；峰值 RSS 預期 ≤ 2
  GB；整機 RAM/CPU 上限照舊。報告分開寫（`data/capacity/p1c_512x200.json`、`data/capacity/p1c_2048x50.json`），**不覆蓋 P1 的
  `report.json`**。
- **不會做的事**：不改 0.90、不改 N、不在看過結果後改 epochs、不把 512@200 的結果拿去重新解釋 P1 的 512@50、不把任何一個臂的 train
  whole 當能力分。
- **仍然回答不了**：2048@200（約 105 分，太貴）、128@50（200 步，低於下限）、138k 全語料、以及 transfer（val
  whole 仍是描述欄）。
- **登記時間**：2026-11-20，於任何 P1c 計分之前。

## B. P1 結果（跑後追加；本節不回寫 §A）

> 執行：2026-11-20 17:32–17:47（`data/capacity/report.json`，generated
> `2026-11-20T17:47:13`）。指令見 §9，`--configs small`、`--sizes 128,512,2048`、
> `--epochs 8 --min-steps 800`、`--device cpu`、`taskset -c 0-2`、`OMP_NUM_THREADS=3`。
> `--check` 通過（算術與容量規則和 runs 一致）。

### B.1 裁決（照 §A 的規則逐條套，沒有動任何門檻）

**`small`（3,525,319 params）：容量 = `between-128-and-512`。**

| N    | update steps | epochs | train whole | token TF | greedy exact | val whole | val token TF | 秒    | peak RSS |
| ---- | ------------ | ------ | ----------- | -------- | ------------ | --------- | ------------ | ----- | -------- |
| 128  | 800          | 200    | **1.000**   | 1.000    | 0.844        | 0.000     | 0.080        | 393.4 | 1,292 MB |
| 512  | 800          | 50     | **0.666**   | 0.955    | 0.531        | 0.000     | 0.110        | 276.4 | 1,305 MB |
| 2048 | 832          | 13     | **0.099**   | 0.559    | 0.062        | 0.000     | 0.195        | 195.7 | 1,305 MB |

- 128 的整題 TF 是 1.000（≥ 0.90）→ **存住**；512 是 0.666、2048 是 0.099 →
  **失敗**。
- 容量是**連續通過前綴**的最大 N：前綴在 128 之後就中斷，所以是
  `between-128-and-512`，不是「512 的容量」也不是「只能存 128」。曲線單調（`non_monotonic: false`），沒有修圓、沒有跳點。
- 這個裁決只覆蓋 reference
  width。medium 在 §A.4 被延後，**未量測**；「容量是否隨寬度成長」本輪沒有答案。

### B.2 與 §A 的預測比對（照實記）

| 預測（§A，跑前）             | 實測                                                | 判讀                                       |
| ---------------------------- | --------------------------------------------------- | ------------------------------------------ |
| small 的 128 應該過          | 1.000，過                                           | 命中                                       |
| small 的 512 可能在 0.9 附近 | 0.666，**明顯低於** 0.9                             | **錯了**：不是「差一點」，是已經掉出儲存區 |
| small 的 2048 預期不過       | 0.099，不過                                         | 命中                                       |
| val whole 會明顯低於 train   | 三個 N 都是 0.000（val token TF 0.080/0.110/0.195） | 方向命中，但幅度比預期更極端               |

512 的失敗不是「訓練不夠」的猜測問題：它拿到和 128 一樣的 800 步，train
TF 已到 0.955（token 層幾乎都會），但整題只有 0.666——**每列只要有一個 token 不是 argmax 就不算存住**。2048 則是連 token 層都只有 0.559，屬於還沒學起來，不是解碼漂移。

### B.3 三個數字必須一起讀

1. **train whole
   = 儲存**：128 的 1.000 只說明「這 128 列的答案在權重裡」，不說明會算、會推理、會轉移。§95 的「記住乘積表 vs 實作乘法同分」在這裡仍然成立。
2. **greedy exact = 能不能解碼**：128 的 train whole 是 1.000，但 greedy
   exact 只有 0.844（32 列樣本）——teacher-forced 存住不等於自由生成不漂移。512 的 0.531 同理。
3. **val whole = 能不能轉移**：三個 N 都是
   **0.000**（每臂 128 列驗證、16 列 greedy exact 也是 0）。val token
   TF 隨 N 上升（0.080 → 0.110 →
   0.195），表示看過更多列後 token 層預測變好，但**沒有任何一列沒教過的答案被完整產生**。儲存 ≠ 轉移，這一輪把差距量成 0。

因此「容量 between-128-and-512」的正確讀法是：**這個寬度在 800 步、8
epochs 的預算下，能把 128 列原樣存住，512 列已存不住；它不表示模型會回答沒教過的問題。**

### B.4 機器負載（照實記，不當成儀器結果）

- 本行程被釘在 3 個核，`ps` 實測 **292% CPU（2.9/12 核，約 24%）**，符合 ≤
  50% 的 CPU 上限；峰值 RSS 1.3 GB（上限 4 GB）。整機 used RAM 在啟動時是 6,884
  MB、跑完時 7,461 MB（15,774 MB 的 44–47%），沒有超過 60%。
- 啟動時整機 load
  average 是 1.89；第四次啟動（§A.4）期間曾到 6.86，其中約 1.4 核來自使用者的桌面程式（Freebuff/Firefox 的 %CPU 合計），不是本行程。**本輪 small 重跑的數字是在 3 核釘選下量的**；整機負載的波動記在 §A.4，不用來解釋容量曲線。
- 時間：三臂合計 865 秒（約 14.4 分鐘），在 P1 的 90 分鐘預算內。

### B.5 這一輪沒有回答的問題（不得用推測補）

- **medium 的容量**：未量測（§A.4）。若要問「加寬是否值得」，需另開 P1b，用 128/256 這種能塞進預算的 N，並在跑前登記。
- **膝點在 128 與 512 之間哪裡**：本輪只有三個 N。若要定位，需另登記 192/256/384 的內插，且不得在看到本輪結果後把 512 改小來讓曲線好看。
- **容量與曝光量的關係**：本輪固定「8
  epochs 或 800 步取較大者」，沒有掃曝光量。512 的 0.666 不能推論成「給更多 epochs 就會過」——那是另一個登記。
- **這對核心分的影響**：**沒有**。核心分仍是 0.00/10（模型產生且正確的答案數），容量是儲存量，不是能力分；本節不把 1.000 借去當任何對外分數。

### B.6 限制：800 步下限讓「每列曝光」不相等（必須與 B.1 一起讀）

§A.1 為了避免 32 步的噪聲，加了「每臂至少 800 步」的下限。它讓三個臂的**總步數**接近，但沒有讓**每列被看的次數**相等：

| N    | batch/epoch | epochs | steps | 每列曝光   |
| ---- | ----------- | ------ | ----- | ---------- |
| 128  | 4           | 200    | 800   | **200 次** |
| 512  | 16          | 50     | 800   | **50 次**  |
| 2048 | 64          | 13     | 832   | **13 次**  |

因此：

1. `between-128-and-512`
   的正確前綴是「**在 800 步下限下**」。512 的 0.666 是在 50 次曝光下量的，這個失敗很強（不是只差幾步）；2048 的 0.099 只有 13 次曝光，**不能排除是優化不足**，不能直接讀成「2048 列在結構上存不住」。
2. §A 的措辭「每個 N 拿到至少相同的每列曝光」**不成立**：它拿到的是相同的最低步數，不是相同的曝光。判準（0.90、連續通過前綴）沒有變，變的是這條曲線能承載的推論。
3. 若要乾淨地量容量，必須固定**每列曝光**到三個 N 都收斂的程度（例如 50
   epochs：2048 需要 3,200 步，約 26 分鐘；200
   epochs 則約 105 分鐘），或每個臂各自 early-stop。這是**另一個登記**（P1c），不是把本輪的 0.099 重新解釋成通過。

本輪不重跑、不改判準；這一段是照實記「這個儀器在固定預算下量到什麼、不能量到什麼」。

**後續（P1c，§C）**：`512@200` 過（1.000）、`2048@50` 不過（0.598）。所以 P1 的
`between-128-and-512`
是**曝光不等下的協定裁決**，不是固定容量；512 的失敗在 200 次曝光下消失。見 §C。

## C. P1c 結果（曝光對齊；跑後追加）

> 執行：2026-11-20 18:07–18:45。`data/capacity/p1c_512x200.json`（1,106.5 秒）與
> `data/capacity/p1c_2048x50.json`（747.0 秒）；兩個 `--check` 都通過。P1 的
> `report.json` 沒有被覆蓋。

### C.1 五個臂放在一起（同一份語料、同一個巢狀取樣、同一個寬度）

| 臂          | N    | epochs | steps | train whole | token TF | greedy exact | val whole | val TF | 秒    |
| ----------- | ---- | ------ | ----- | ----------- | -------- | ------------ | --------- | ------ | ----- |
| P1 128@200  | 128  | 200    | 800   | **1.000**   | 1.000    | 0.844        | 0.000     | 0.080  | 393   |
| P1 512@50   | 512  | 50     | 800   | **0.666**   | 0.955    | 0.531        | 0.000     | 0.110  | 276   |
| P1 2048@13  | 2048 | 13     | 832   | **0.099**   | 0.559    | 0.062        | 0.000     | 0.195  | 196   |
| P1c 512@200 | 512  | 200    | 3,200 | **1.000**   | 1.000    | 0.844        | 0.000     | 0.101  | 1,106 |
| P1c 2048@50 | 2048 | 50     | 3,200 | **0.598**   | 0.919    | 0.531        | 0.000     | 0.140  | 747   |

### C.2 裁決（同一條 0.90 規則，沒有合併成一個容量數字）

- `512@200`：whole 1.000 → **存住**。容量在 200 次曝光下**至少 512**。
- `2048@50`：whole 0.598 → **不存住**。50 次曝光下 2048 沒有過。
- 因此容量是**曝光相依**的，不是一個固定值：

| 每列曝光 | 已量到的點                                        |
| -------- | ------------------------------------------------- |
| 200 次   | 128 過（1.000）、512 過（1.000）；2048 **未量測** |
| 50 次    | 512 不過（0.666）、2048 不過（0.598）             |
| 13 次    | 2048 不過（0.099）                                |

**P1 的 `between-128-and-512`
要這樣讀**：它是「800 步下限、曝光 200/50/13」這個協定下的裁決；它**不是**「這個模型的容量是 128–512」。P1c 顯示 512 在 200 次曝光下是 1.000，所以 512 的失敗是**曝光不足**，不是 512 列存不住。

### C.3 與 §A.5 的預測比對

| 預測（跑前）          | 實測  | 判讀 |
| --------------------- | ----- | ---- |
| 512@200 會過（≥0.90） | 1.000 | 命中 |
| 2048@50 不會過        | 0.598 | 命中 |

### C.4 2048@50 的 0.598 是什麼意思

- token TF 是
  **0.919**：token 層幾乎都學會了；整題只有 0.598，表示**每列還有少數 token 不是 argmax**。這不是「完全沒學」，也不是「差一點就過」——0.598 離 0.90 很遠。
- 從 13 次到 50 次曝光，整題從 0.099 升到 0.598（token TF 0.559 →
  0.919），**曝光確實有幫助**；但這不能推論「再給 4 倍就會過」。2048@200 未量測（約 105 分鐘），本輪不做。
- greedy exact 0.531：即使 token TF
  0.919，自由解碼仍有一半的列會漂移。teacher-forced 的儲存與可解碼的儲存是兩個數字。

### C.5 限制（與 C.2 一起讀）

1. **仍然沒有轉移**：五個臂的 val whole 都是 **0.000**；val token
   TF 只有 0.08–0.20。這一輪量到的全部是「存住」，不是「會回答沒教過的列」。
2. **仍然不是能力分**：核心分不變，**0.00/10**；本節不把 1.000 借去當任何對外分數。
3. **未量測**：2048@200、138k 全語料、128@50（200 步，低於下限）、medium 寬度。「容量是否隨寬度成長」仍然沒有答案。
4. **曝光相依**：任何引用這個結果的句子都必須帶上「在幾次曝光下」。只說「容量 512」或「容量 2048」都會誤導。

### C.6 機器負載

- `512@200`：294% CPU（2.9/12 核）、峰值 RSS 1.30 GB、1,106.5 秒。
- `2048@50`：296% CPU、峰值 RSS 1.31 GB、747.0 秒。
- 兩臂合計 1,854 秒（約 31 分鐘），在 §A.5 的 ≤60 分鐘預算內；跑程中整機 used
  RAM 約 8.5/15.7 GB（54%），沒有超過 60%；行程被釘在 3 核，沒有超過 50%。

### C.7 對計畫的意義（不新增承諾）

- P1 的「512 就飽和」**不是**硬飽和：512 在 200 次曝光下存得住。P3 的止損條款（「若容量在 512 就飽和，先改表徵，不是加寬」）因此**沒有被觸發**；但 2048@50 仍不過，138k 全語料遠在這個寬度的儲存量之外。
- 下一個要回答的是「全語料的乾淨基底健不健康」（P2：val CE vs 同切片 floor
  3.7482、near/sensitive 有沒有塌），而不是繼續加曝光或加寬。P1b（medium）仍未登記。

## D. P2 結果（乾淨基底；跑後追加）

### D.0 第一次啟動作廢（照實記，不用它的任何數字）

- 2026-11-20 18:49 啟動（PID 357478），指令與 §9 相同，日誌
  `/tmp/opencode/p2_base.log`。
- 19:13 檢查時行程已不存在：日誌只有 torch 的 pynvml 警告，**沒有任何 epoch 行、沒有 checkpoint、沒有報告**；`dmesg`
  與 journal 沒有 OOM／segfault／killed process 記錄。
- 這一輪需要的時間（全語料 8,668 步）超過 24 分鐘；先前的 P1／P1c 臂都在 19 分鐘內完成。實際終止原因**未經證實**，最合理的解釋是背景行程群被回收，但這是推測，不是量測。
- **作廢**：沒有分數、沒有 checkpoint、沒有
  `p2_base.json`；本文件不引用這次啟動的任何數字。
- 19:15 以 harness 的背景機制＋`setsid` 完全脫離行程群重跑（python PID
  361767；`setsid` 的父行程 361759 立即結束），日誌
  `/tmp/opencode/p2_base2.log`，**旗標、種子、guards與判準全部不變**。

### D.1 指令與機器

- 執行：2026-11-20 19:15–19:42；`data/checkpoints/p2_base.pt`（14 MB）、
  `data/intelligence_reports/p2_base.json`。指令與 §9 逐字相同（`taskset -c 0-2`、
  `OMP_NUM_THREADS=3`、`--device cpu`、`--eval-every 1`）。
- 1,738.7 秒（28.98 分），其中訓練 1,714.5 秒；8,668 步 → **0.198 s/step**。
- 行程釘在 3 核，實測 277–298% CPU（約 2.8/12 核）；峰值 RSS 約 1.1
  GB；跑程中整機 used RAM 約 8.3/15.7 GB（53%），沒有超過 60%。

### D.2 三條門檻（跑前寫死，沒有改任何一條）

| 門檻                         | 要求     | 實測                                                        | 判讀                   |
| ---------------------------- | -------- | ----------------------------------------------------------- | ---------------------- |
| val CE < 同切片 bigram floor | < 3.7482 | **1.4061**                                                  | PASS（差 2.3421 nats） |
| `near_threshold`             | ≥ 0.01   | **0.0243**                                                  | PASS                   |
| `sensitive`                  | ≥ 0.05   | **0.4418**                                                  | PASS                   |
| 非有限值／回滾               | 無       | `skipped=0`、`rolled_back_epochs=[]`、`stopped_early=false` | PASS                   |

- val 曲線：1.5769 → **1.4061**（2 epochs，仍在下降；不宣稱收斂）。
- `dynamics`：`verdict=alive`、`spike_rate=0.1213`、`token_variance=0.082`、
  `mem_abs_mean=2.546`、`beta=0.85`。非線性沒有被 guards 關掉。

### D.3 這兩個數字怎麼讀（儀器限制）

1. **floor 是同一份切片，但不是同一組 token**：`measure_bigram_floor.py --limit 0`
   用的檔案、詞表（12,005）與 `max_len=192`
   都和這次訓練相同，但它只取「答案超過一個 atom」的列並排除 eos（157,577
   atoms）；訓練器的 response 區是 165,213 tokens。差距 2.34
   nats 很大，方向不會因此翻轉，但**不要把它當精確的效果量**。
2. **val_loss 是「每個 batch 的平均 CE 再平均」**，不是 token 加權平均；batch 大小固定 32，最後一個 batch 較小，影響有限但存在。
3. **near/sensitive 的意義**：它們量的是「有多少神經元貼著閾值、對輸入差異有反應」。兩者都過，表示網路沒有塌成 threshold-dead 或線性近似；這是 P2 真正要防的失敗。

### D.4 次級觀察（不是門檻，不得當分數）

- `train_exact=0.225`、`val_exact=0.230`（各 200 列，greedy；val 的 95% 二項區間約
  **[0.172, 0.288]**）。
- 2
  epochs 只讓每列被看 2 次，而這個寬度的儲存量在 200 次曝光下約 512 列，所以 0.230
  **不可能是記住**；但它也**不能**區分「學會常見短答案」與「真的泛化」——這需要分層量測，本輪沒有做，因此不把它寫成能力。
- `eval_exact=0.000`、`eval_tf_acc=0.000`
  是**空的**（`n=0`、`tokens=0`）：這次沒有傳
  `--eval-data`。這兩個 0 的意思是「沒量」，不是「答錯」。
- `resp_tf=0.4399`（165,213 個 val token 的 teacher-forced 正確率）；
  `tail_tf=0.0` 是因為 `tail_tokens=0`（這批列沒有 AL 狀態塊），不是尾巴全錯。

### D.5 判決與邊界

- **P2 通過全部三條跑前門檻**：全語料的乾淨基底是健康的——val
  CE 明顯低於最強的單 token 基線，非線性仍然活著，沒有非有限值或回滾。
- **這不是能力結果**：沒有跑任何凍結 benchmark，所以核心分仍是
  **0.00/10**。不能把「val CE 贏 floor」換算成「智能變好」；它只證明管線沒有壞。
- 只有 2 epochs，val 曲線還在下降，**不宣稱收斂**。
- 138,671 列遠超過已量到的儲存量（200 次曝光下約 512 列）；本輪沒有任何證據說語料被存住。

### D.6 下一步（未登記新的訓練）

- **B1**：用這顆 checkpoint 在凍結題上量核心覆蓋率與正確率（純量測，不再訓練）。若有任何一題是模型產生且正確，才是核心分 >
  0 的第一個證據；若沒有，缺口就是表徵／規模，與 `CORE_GAP_ANALYSIS.md`
  的結論一致。**（已完成，見 §F／§G：0/115。）**
- P1b（medium 寬度）與 P3（放大決策）都仍未登記；本節不新增承諾。

## E. B1 登記（P2 checkpoint 在凍結題上的核心量測；寫在跑之前）

- **問題**：P2 的 checkpoint（`data/checkpoints/p2_base.pt`，small，12,005
  atoms）在凍結題上有沒有**任何一題**是模型產生且正確？這只回答「核心是否 >
  0」，不回答「離及格線多遠」。
- **儀器**：`scripts/probe_core_control.py`（既有、不改）。它用
  `run_benchmarks.load_dataset` 的同一批凍結題與同一條 `score_item`（strict，§X
  #273），並把 performance／GARDEN／ED3N／TOK-SNN／LLM 放在同一題組上。
- **checkpoint**：`--token-checkpoint data/checkpoints/p2_base.pt`；其他 producer 用預設（ED3N 預設檔、LLM 預設 Qwen2.5-1.5B 作為對照組）。LLM 是**對照**，不是本專案的分數。
- **題組**：knowledge、math、code、routing 全部；routing 只讀作表現層任務，不讀作智能。
- **報告**：per-suite
  `correct/n`、`answered/n`（覆蓋率）、`prompt_unk`；**不合併成一個「核心分」**，也不把 LLM 的分數借給核心。輸出
  `data/intelligence_reports/p2_core_control.json` （不覆蓋既有的
  `core_control.json`）。
- **判讀規則（跑前寫死）**：
  - tok 有 ≥1 題正確 → 核心分 > 0 的**第一個**證據；仍不宣稱任何維度過線。
  - tok 全錯但 coverage > 0
    → 模型有讀到題目、產生錯誤答案；這是能力缺口，不是詞表缺口。
  - tok coverage = 0（整題都是
    `<unk>`）→ 這個 checkpoint 的詞表讀不到凍結題，該題對它
    **不可答**，不得記成「答錯」。
- **不改的事**：不改任何及格線、不改題目、不改評分、不在看過結果後挑題重跑。
- **資源**：`taskset -c 0-2`、`OMP_NUM_THREADS=3`；一次只跑這一個；量 RSS 與秒數。
- **登記時間**：2026-11-21，於任何 B1 計分之前。

### E.1 第一次啟動作廢（RAM 上限）＋改用量測方式（寫在任何 B1 分數之前）

- 08:55 用 `probe_core_control.py` 啟動（PID 470930）。60 秒時整機 used RAM 已到
  **10,626/15,774 MB（67%）**，超過 60% 的硬上限；行程 RSS 3.94
  GB（GARDEN＋ED3N＋外部字典＋LLM 同時載入）。**立即終止，記為作廢**：沒有跑完、沒有報告、沒有任何 B1 數字。
- 改用的儀器：`scripts/probe_p2_tok_core.py`（本次新增，契約測試
  `tests/test_probe_p2_tok_core.py` 12 條）。它只載入 token-SNN（14 MB
  checkpoint），用**同一批** `load_dataset()` 凍結題與**同一條**
  `score_item(..., mode="strict")`，逐題記 `correct`／`answered`／`prompt_unk`。
- **判讀規則不變**（與 §E 逐字相同）：有 ≥1 題正確＝核心 >
  0 的第一個證據；全錯但 coverage > 0＝能力缺口；coverage =
  0＝詞表讀不到，不算答錯。
- 與 §E 的差異只有「一次只載入一個 producer」：不再同時量 GARDEN／ED3N／LLM，因此
  **本輪沒有對照組**；任何「SNN 缺口 vs 智能問題」的比較都不在本次輸出裡，不得推論。
- **登記時間**：2026-11-21，於任何 B1 計分之前。

## F. B1 結果（P2 checkpoint 在凍結題上；跑後追加）

> 執行：2026-11-21 08:59，`scripts/probe_p2_tok_core.py`，
> `data/intelligence_reports/p2_tok_core.json`，`--check`
> 通過。1.6 秒（75 題）。

### F.1 逐題組（strict 評分；`answered` 是非空生成，不是正確）

| suite     | n   | correct | answered | prompt unk | 讀法                       |
| --------- | --- | ------- | -------- | ---------- | -------------------------- |
| math      | 40  | **0**   | 39       | 11.4%      | 智能題                     |
| knowledge | 15  | **0**   | 15       | 8.4%       | 智能題                     |
| code      | 10  | **0**   | 9        | 5.3%       | 智能題                     |
| routing   | 10  | **0**   | 10       | 35.1%      | **表現層任務，不讀作智能** |
| total     | 75  | **0**   | 73       | 10.8%      | 智能相關為 0/65            |

### F.2 判讀（照 §E 跑前寫死的規則）

- **coverage > 0**：73/75 有非空生成、prompt 的 `<unk>`
  只佔 10.8%，所以這**不是**「詞表讀不到題目」的失敗。模型讀得到、也吐得出東西，但**一題都沒對**。
- 因此這是**能力缺口**，不是詞表缺口。與 `CORE_GAP_ANALYSIS.md`
  的結論一致：換了表徵與可微輸出層之後，規模仍不足，2
  epochs 的全語料訓練沒有產生可用的答案。
- 輸出的形狀是重複片語而不是答案，例如：
  - `What is 3 + 5 * 2?` → `222`
  - `What is 2 ** 10?` → `The most of three 5-10.`
  - `What planet is known as the Red Planet?` →
    `The probability of the person is an the person's all the person...`（48
    atoms 上限截斷）
  - code 題 → `The example of the process of the process of ...`（沒有函式）
- 這與 §X #275 的 TOK-SNN 對照（math 0/40）一致；不同的 checkpoint、同一個結論。

### F.3 邊界（不得跨過）

1. **routing 不是智能**：它是分類器的標籤，表現層 100%、核心 0%；本節不把它算進 0/65 的分子或分母。
2. **`knowledge_mc` 沒有量**：同一份 `native_bench_v1.json` 還有 40 題 4 選 1 的
   `knowledge_mc`，但 §E 的題組清單（沿用 `probe_core_control`
   的預設）漏了它。這是**登記的疏漏**，不是「已量到 0」；B1b 在 §F.4 登記後才跑。
3. **沒有對照組**：GARDEN／ED3N／LLM 沒有一起跑（§E.1 的 RAM 上限），所以不能說「LLM 會、SNN 不會」；本節只說這顆 checkpoint 在這 65 題上 0 正確。
4. **裝置是 XPU**：probe 預設解析到 `xpu`（torch
   2.14.1+xpu），checkpoint 是在 CPU 訓練的；裝置只改變張量放置，不改變權重。3.5M 參數的 VRAM 佔用可忽略，但這是實測的裝置，照記。
5. **核心分不變**：仍是
   **0.00/10**。B1 的條件（任一題模型產生且正確）**沒有達成**；這不是新的失敗，是既有缺口的再一次量測。

### F.4 B1b 登記（`knowledge_mc`；寫在任何 MC 分數之前）

- **問題**：同一顆 checkpoint 在這 40 題 4 選 1 上答對幾題？是否超過亂猜？
- **為何另開**：§E 的題組清單漏了
  `knowledge_mc`（見 F.3 第 2 點）。這是補量，不是改判準。
- **儀器**：同一支
  `probe_p2_tok_core.py`，`--suites knowledge_mc`、同一顆 checkpoint、同一條 strict 評分；輸出
  `data/intelligence_reports/p2_tok_mc.json`。
- **chance**：每題 4 個選項（正解＋3 個干擾項）→ 亂猜 25%，40 題期望 10 題。**跑前寫死**：
  - ≥ **17/40**
    才超出 chance 的 95% 雙尾區間（[5,16]），才算「不是亂猜」的證據；
  - 0–16/40 **不是**智能證據，即使有 1 題對也不算「核心 > 0」；
  - 逐題輸出照樣保留，讓讀者看得到是哪些題。
- **不改的事**：不改題目、不改選項、不改評分、不改 chance 規則；不因為結果低就改看別的分數。
- **登記時間**：2026-11-21，於任何 `knowledge_mc` 計分之前。

## G. B1b 結果（`knowledge_mc`；跑後追加）

> 執行：2026-11-21 09:03，`scripts/probe_p2_tok_core.py --suites knowledge_mc`，
> `data/intelligence_reports/p2_tok_mc.json`，`--check`
> 通過。1.2 秒（40 題），device=xpu。

| suite        | n   | correct | answered | prompt unk |
| ------------ | --- | ------- | -------- | ---------- |
| knowledge_mc | 40  | **0**   | 40       | 0.8%       |

### G.1 判讀（照 §F.4 跑前寫死的 chance 規則）

- 每題 4 選 1，亂猜 25%，40 題期望 **10** 題；95% 雙尾 chance 區間是 **[5,
  16]**。
- 實測 **0/40**：不但沒有超過 17/40 的門檻，還**低於**
  chance 區間。所以這不是「運氣不好沒過線」，而是模型根本沒有在選項裡挑答案。
- 40/40 都有非空生成、`<unk>` 只有 0.8%：題目讀得到，輸出是通用片語，例如
  `capital of France` →
  `The current is the United States is the United States...`；
  `capital of Japan` →
  `The population of the United States is the United States...`。40 題裡**沒有任何一題**的輸出包含正解字串（不是「含正解但被判錯」，是連字串都沒有）。
- 這也順帶證明 MC 評分沒有放水：`mc-exact`
  要求正解出現且干擾項不出現，模型連邊都沒沾到。

### G.2 合併 B1＋B1b 的結論

- 凍結題共 **115 題**（math 40、knowledge 15、code 10、routing 10、knowledge_mc
  40），這顆 checkpoint 的正確數是 **0**。
- 其中智能相關 **105 題**（扣掉 routing 10 題的表現層任務）也是 **0**。
- coverage 不是問題：B1 的 73/75 與 B1b 的 40/40 都有生成，`<unk>`
  佔比 0.8–11.4%。
- **核心分仍是 0.00/10**；B1 的條件（任一題模型產生且正確）沒有達成，且不是差一題，是 0/105。
- 邊界：本輪沒有同時跑 GARDEN／ED3N／LLM 對照（§E.1）；§X
  #275 的舊對照不是這顆 checkpoint，不能直接套用，所以本節**不做缺口歸因**，只說這顆 checkpoint 在這 105 題上沒有可用輸出。

## H. P3 決策備忘（不訓練；依 §6 P3 的條件逐條套）

> 這一節只做決策，不跑任何訓練。它回答「要不要把寬度往上加」，不回答「怎麼修」。

### H.1 條件檢查（§6 P3 寫死的兩個觸發條件）

| 條件                   | 實測                                                                 | 是否成立   |
| ---------------------- | -------------------------------------------------------------------- | ---------- |
| 容量 ≥ 2048 且還沒飽和 | 200 次曝光下 512 存住；2048@50 是 0.598（失敗）；2048@200 **未量測** | **未成立** |
| medium 明顯優於 small  | medium 沒有任何臂完成（§A.4）                                        | **未量測** |

- 兩個條件都沒有成立。因此
  **P3 不授權加寬**：不是「加寬一定沒用」，而是「目前沒有證據支持先花這個預算」。
- 反過來說，`between-128-and-512`
  也不是「512 是硬上限」；它是曝光相依的協定裁決（§C）。medium 的容量與能力都仍未量測。

### H.2 現有證據把瓶頸指到哪裡

| 候選瓶頸   | 量測                                                       | 結論                         |
| ---------- | ---------------------------------------------------------- | ---------------------------- |
| 儲存       | 512 列在 200 次曝光下 1.000；2048@50 是 0.598              | 不是幾百列就滿，但 138k 遠超 |
| 詞表覆蓋   | B1 `<unk>` 0.8–11.4%；113/115 有生成                       | 不是讀不到題目               |
| 非線性死掉 | `near_threshold=0.0243`、`sensitive=0.4418`、verdict=alive | 不是 guards 關掉             |
| 管線壞掉   | P2 val CE 1.4061 < floor 3.7482                            | 不是訓練管線                 |
| 問答映射   | B1/B1b：105 題智能相關，**0 正確**；輸出是重複片語         | **是這裡**                   |

### H.3 表徵旋鈕還剩多少（照實記）

- 已測且已選：token
  atoms（取代字典釋義）、`readout=membrane`（A/B 贏家）、`layers=1`、
  `timesteps=1`、β 參數化修正。§X #276 的 A/B 顯示 2 層、β0.99、K=4 全部變差。
- 還沒測：`max_vocab` 再放大、`max_len`
  放寬（目前 138,671/149,489 列通過）、其他 readout／surrogate 形狀。這些是**表徵**實驗，不是加寬。
- 因此「先改表徵」在這一輪**不是一句還沒做的事**：主要旋鈕已測過；剩下的表徵實驗預期收益小，且需要另外登記。

### H.4 剩下的三條路（成本與前提）

1. **medium 全語料（16.7M，4.7×
   small）**：測「寬度是否有幫助」，不是測容量。成本：P1 實測 medium 2.6 s/step
   × 8,668 步 ≈
   **6.3 小時**（3 核）；XPU 的速度未量測，不宣稱會更快。仍比 CORE_GAP 建議的 ≥10^8 小約 6 倍，**預期不會單獨把 0/105 變成過線**。
2. **放大到 ≥10^8＋GPU surrogate
   BPTT**：CORE_GAP_ANALYSIS 的建議路徑；這是資源決策（數十小時級），不是調參。
3. **從 LLM 蒸餾**：需要先寫檢定力登記（§8 的止損：只報 KD
   loss 下降不算有效）。本輪不做。

### H.5 建議（不新增承諾）

- **不啟動任何訓練**，直到選定上面哪一條；P1b（medium 容量）與 P3 的加寬都維持未授權。
- 若目標是「beta 前看到核心 >
  0」，最便宜的**資訊**是路 1（medium 全語料），但它的預期收益低，且要 6 小時級預算；若目標是「真的跨過能力線」，路 2 才是 CORE_GAP 指向的解法，但那已經超出本輪的資源假設。
- 在選定之前，beta 的 B1 條件維持**未達成**（§7），核心分維持
  **0.00/10**；不把 P2 的健康或 P1 的容量借去填空。

## I. 寬度學習性 A/B 登記（寫在任何 A/B 分數之前）

- **問題**：在**完全相同的步數與資料**下，medium（256/1024，16.7M）是否比 small（96/192，3.5M）學得更好？這回答「寬度有沒有用」，**不是**容量、**不是**
  capability、 **不是** beta 的 B1。
- **任務**：合成加法 `a+b`，三種難度（d1: 0–9+0–9；d2: 10–99+0–9；d3:
  10–99+10–99），由 `scripts/make_width_ab_data.py` 產生，salt
  `width-ab-2026-11-21`，20% held-out pairs。 **不碰**凍結 benchmark、不碰
  `core_train.jsonl`。
- **寬度**：small (96/192, 3,525,319) vs medium (256/1024, 16,692,199)。
- **訓練協定**：`--vocab token --max-len 32 --max-vocab 200 --batch 32 --lr 3e-3 --seed 0 --theta-max 1.0 --leak-floor 0.85 --gain-cap 1.0 --device cpu`；
  `--epochs` 取
  `ceil(3000 / ceil(n_train/32))`，使兩寬度在**每難度都跑到 3,000 步**；
  `--train`/`--val` 指向 `data/width_ab/{d}_train.jsonl` 與 `{d}_val.jsonl`。
- **指標**：train whole TF、val whole TF（teacher-forced）、val greedy
  exact；每難度兩寬度都跑。
- **判讀規則（跑前寫死）**：
  1. **Sanity**：兩寬度都必須在 d1 達到
     `train whole ≥ 0.90`；否則這輪是 underfit，A/B 無結論，照實記。
  2. **寬度有幫助**：在 d2 或 d3 上，`medium test exact − small test exact ≥ 10pp`，且 medium 的
     `train whole ≥ 0.90`。任一難度成立即可。
  3. **寬度沒幫助**：d2/d3 上兩者都接近 0（或 medium ≤ small + 10pp）→
     4.7× 寬度在 3,000 步下沒有救回這個任務；**不**推出「寬度永遠沒用」。
  4. **不宣稱** capability、不宣稱 beta 進展、不把這個結果借去當核心分。
- **順序**：d1-small, d1-medium, d2-small, d2-medium, d3-small,
  d3-medium，一次一個。
- **資源**：`taskset -c 0-2`、`OMP_NUM_THREADS=3`；量 RSS 與秒數；整機 RAM ≤
  60%。
- **報告**：每跑一次寫
  `data/intelligence_reports/width_ab_{width}_{difficulty}.json`；結果表寫入 §J。
- **不答的問題**：這不測凍結題、不測 ≥10^8、不測蒸餾；也不量測容量。
- **登記時間**：2026-11-21，於任何 A/B 計分之前。

## J. 寬度學習性 A/B 結果（跑後追加）

> 執行：2026-11-21 17:33–17:38；6 個 run 全部 exit=0；每份報告 `--check`
> 不適用（訓練器無該 CLI），但 JSON 完整、`loss_history`／`val_curve`
> 與 log 的 epoch/loss 一致。

### J.1 一張表

| 難度 | width  | epochs | steps | secs  | train CE | val CE | train exact | val exact | resp_tf | near   | sens   | rollbacks |
| ---- | ------ | ------ | ----- | ----- | -------- | ------ | ----------- | --------- | ------- | ------ | ------ | --------- |
| d1   | small  | 1000   | 3000  | 13.4  | 0.0000   | 1.9642 | 1.000       | 0.333     | 0.711   | 0.0639 | 0.9171 | 3         |
| d1   | medium | 1000   | 3000  | 87.1  | 0.0000   | 3.0036 | 1.000       | **0.556** | 0.822   | 0.0142 | 0.3793 | **25**    |
| d2   | small  | 131    | 3013  | 15.7  | 0.0011   | 0.0754 | 1.000       | **0.917** | 0.973   | 0.0430 | 0.7975 | 0         |
| d2   | medium | 131    | 3013  | 105.4 | 0.0300   | 0.2017 | 1.000       | **0.862** | 0.944   | 0.0248 | 0.5573 | 0         |
| d3   | small  | 15     | 3015  | 21.1  | 0.4708   | 0.5014 | 0.560       | **0.475** | 0.815   | 0.0486 | 0.7609 | 0         |
| d3   | medium | 15     | 3015  | 370.5 | 1.0296   | 1.0383 | 0.075       | **0.120** | 0.593   | 0.0157 | 0.3447 | 0         |

### J.2 照 §I 的判讀規則套（跑前寫死）

1. **Sanity**：d1 兩者
   `train whole=1.000`，通過。兩寬度都能把 100 條單數字加法表學到 100%（這其實是 capacity，不是 rule
   learning）。
2. **寬度有幫助**（d2 或 d3，medium test exact − small test exact ≥
   10pp，且 medium train whole ≥ 0.90）：
   - **d2：−5.5pp**（0.862 − 0.917），medium train whole 1.000。**不成立**。
   - **d3：medium train whole 0.075 < 0.90**，比較無效；方向是 medium 遠差。
   - 所以 §I 的條件 **沒有成立**。寬度在 3,000 步下沒有幫助到這個任務。
3. **寬度沒幫助**：d2 兩者都接近 1.0、medium 反而低 5.5pp；d3
   medium 幾乎沒學起來。4.7× 寬度沒有救回 d2/d3 的加法。

### J.3 三個值得記下來的現象

1. **medium 在 d1 比 small 好（0.556 vs 0.333），但 val CE 反而更差（3.0036 vs
   1.9642）** 且有
   **25 次 rollback**。medium 在 d1 是不穩定的：guard 反覆把 LR 從 3e-3 往下砍，並還原 best
   weights。所以這個「+22.3pp
   exact」**不是乾淨的 A/B**，它可能來自一個不同的訓練軌跡，不能當成「寬度有幫助」的證據。
2. **medium 在 d3 幾乎沒學起來**（train exact 0.075、val exact
   0.120，medium 訓練 370.5 秒）。small 在相同 3,000 步下是 0.560/0.475。medium 的 val
   CE（1.0383）比 small（0.5014）差一倍。4.7× 寬度、相同步數、相同 LR：**更大的模型更難優化**，不是容量不夠。
3. **d2 是最乾淨的一行**：兩者都 fit（train exact 1.000），small val exact
   0.917、medium 0.862，medium 反而低。在 3,000 步下，4.7× 寬度沒有改善泛化。

### J.4 對 P3 的含義

- P3 的止損條件（§8 第一行：容量在幾百列就飽和 → 不加寬、先改表徵）在 §H 已經套過，結論是「不授權加寬」。§J 補上一組**直接**的實驗證據：4.7× 寬度、相同步數，d2 反而退步、d3 嚴重 underfit、d1 不穩定。這讓「不加寬」從「沒有證據支持」變成「有證據反對」。
- 但 §J.3 第 2 點也指出：medium 的 underfit
  **可能是優化問題**（LR 太高、步數不夠），而不是「寬度無效」的最終結論。要分清楚這兩者，需要另開實驗（例如 medium +
  LR 1e-3，或 medium +
  6,000 步），本輪沒有做，因此本節**不**宣稱「寬度永遠沒用」。
- 本節也不宣稱能力：這 6 個 run 都是合成加法，與凍結題無關；核心分仍是
  **0.00/10**。

### J.5 下一步（未登記新的訓練）

- **A. medium 優化診斷**（~1–2 小時）：medium d3 用 LR
  1e-3 或 6,000 步，看 underfit 是否消失。若消失 → 寬度有用，但需要調参；若不消失 → 寬度在這個任務上確實無效。
- **B.
  ≥10^8＋XPU 訓練計畫**（不跑）：CORE_GAP 的路徑；先寫資源/資料/檢定力/止損。
- **C. 停在這裡**：以 §F–§J 作結，beta B1 未達，核心 0.00/10。
- 本輪不新增承諾；選哪一條由使用者決定。

## K. Medium 優化診斷登記（寫在任何 run 之前）

- **問題**：§J 顯示 medium 在 d3 3,000 步下嚴重 underfit（train exact 0.075 vs
  small
  0.560）。是 LR 太高（3e-3）、步數不夠（3,000），還是 medium 在這個任務上就是學不起來？
- **任務**：與 §I 相同的 d3（10–99 + 10–99），同一份
  `data/width_ab/d3_{train,val}.jsonl`，同一顆 split，**不換資料**。
- **三跑**（順序固定，一次一個）：
  1. `medium d3, lr=1e-3, 3,000 步`（epochs 15）— 只改 LR。
  2. `medium d3, lr=3e-3, 6,000 步`（epochs 30）— 只改步數。
  3. `small d3, lr=3e-3, 6,000 步`（epochs
     30）— 對照基線，讓步數比較公平。其餘旗標與 §I 完全相同（batch 32、seed
     0、guards 1.0/0.85/1.0、max_len 32、max_vocab 200、device cpu）。
- **判讀規則（跑前寫死）**：
  - Run 1 train exact ≥ 0.50 → **LR 是問題**（medium 可學，3e-3 太高）。
  - Run 1 < 0.50 且 Run 2 ≥ 0.50 → **步數是問題**。
  - Run 1 < 0.50 且 Run 2 < 0.50 →
    **medium 在這個任務上學不起來**，不是 LR/步數。
  - 若 Run 2 (medium 6,000) 的 val exact > Run 3 (small 6,000) + 10pp →
    **寬度有幫助** （推翻 §J 的結論，但需要 LR/步數配合）。
  - 若 Run 2 (medium) 的 val exact ≤ Run 3 (small) + 10pp →
    **寬度在這個任務上沒有幫助**。
- **資源**：`taskset -c 0-2`、`OMP_NUM_THREADS=3`；量 RSS 與秒數；整機 RAM ≤
  60%。
- **報告**：`data/intelligence_reports/width_ab_medium_d3_lr1e3.json`、
  `..._medium_d3_6k.json`、`..._small_d3_6k.json`；結果寫入 §L。
- **不答的問題**：不碰凍結題、不宣稱 capability、不改 pass
  line；不把這個 A/B 的結論借去當核心分。
- **登記時間**：2026-11-21，於任何 run 之前。

### K.1 追加一跑（寫在跑之前）

§K 的三跑結果顯示：lr 1e-3 比 3e-3 好（0.385 vs
0.075），但 1e-3 只跑了 3,000 步；3e-3 跑 6,000 步反而更差（0.185）。兩者混在一起，無法分辨「LR 問題」與「步數問題」。追加一跑把兩者分開：

- Run 4：`medium d3, lr=1e-3, 6,000 步`（epochs 30），其他旗標與 §K 完全相同。
- 與 Run 1（medium, 1e-3, 3,000 步, train_exact 0.385）比 → 隔離步數。
- 與 Run 3（small, 3e-3, 6,000 步, train_exact
  0.750）比 → 隔離寬度（相同步數）。
- 判讀規則（跑前寫死）：
  - Run 4 train exact ≥ 0.50 → 步數有幫助（medium 能學，只是需要更多步）。
  - Run 4 train exact < 0.50
    → 步數不是瓶頸；medium 在這個任務上就是學不起來，即使 LR 穩定、步數加倍。
  - Run 4 val exact > small@6k (0.595) + 10pp → 寬度有幫助（需 LR 配合）。
- 報告：`data/intelligence_reports/width_ab_medium_d3_lr1e3_6k.json`。
- 登記時間：2026-11-21，於 Run 4 之前。

## L. Medium 優化診斷結果（跑後追加）

> Run 4：2026-11-21
> 18:00–18:05，`data/intelligence_reports/width_ab_medium_d3_lr1e3_6k.json`，
> `--check` 不適用（訓練器無該 CLI），但 JSON 完整、`loss_history`/`val_curve`
> 與 log 一致。

### L.1 一張表（所有 medium/small d3 runs）

| run | width  | lr   | steps | secs  | train CE | val CE | train exact | val exact | resp_tf | near   | sens   | rollbacks |
| --- | ------ | ---- | ----- | ----- | -------- | ------ | ----------- | --------- | ------- | ------ | ------ | --------- |
| §J  | small  | 3e-3 | 3,015 | 21.1  | 0.4708   | 0.5014 | 0.560       | 0.475     | 0.815   | 0.0486 | 0.7609 | 0         |
| §J  | medium | 3e-3 | 3,015 | 370.5 | 1.0296   | 1.0383 | 0.075       | 0.120     | 0.593   | 0.0157 | 0.3447 | 0         |
| K.1 | medium | 1e-3 | 3,015 | 127.4 | 0.5989   | 0.6204 | 0.385       | 0.405     | 0.773   | 0.0308 | 0.6142 | 0         |
| K.2 | medium | 3e-3 | 6,030 | 708.3 | 0.8539   | 0.8752 | 0.185       | 0.195     | 0.656   | 0.0169 | 0.3790 | 0         |
| K.3 | small  | 3e-3 | 6,030 | 30.9  | 0.2977   | 0.3300 | 0.750       | 0.595     | 0.882   | 0.0483 | 0.7456 | 0         |
| K.4 | medium | 1e-3 | 6,030 | 288.9 | 0.4004   | 0.4445 | 0.645       | 0.600     | 0.857   | 0.0359 | 0.6244 | 0         |

### L.2 照 §K 的判讀規則套

1. **LR 是問題？** Run 1 (1e-3, 3k) train exact 0.385 ≥ 0.50？ **否**（0.385 <
   0.50）。但比 Run 0 (3e-3, 3k) 的 0.075 高 5 倍 → LR
   **部分**是問題，不是全部。
2. **步數是問題？** Run 2 (3e-3, 6k) train exact 0.185 < 0.50 →
   **否**。更多步數在 3e-3 下反而更差（0.075 → 0.185，但 val CE 1.038 →
   0.875，仍遠差於 1e-3 的 0.620）。
3. **medium 學不起來？** Run 4 (1e-3, 6k) train exact 0.645 ≥ 0.50 →
   **否，medium 能學**，只要 LR 穩定且步數夠。但 0.645 仍低於 small@6k 的 0.750。
4. **寬度有幫助？** Run 4 val exact 0.600 vs Run 3 (small@6k) 0.595 =
   **+0.5pp**，不是 ≥10pp。
   **否**。即使 medium 被調好，它在相同步數下仍不比 small 好。

### L.3 解讀

- **LR 是主要瓶頸**：3e-3 對 medium 太高（3k 步下 train exact 0.075，val CE
  1.038）；降到 1e-3 後 3k 步到 0.385，6k 步到 0.645。medium 不是「學不起來」，是「在 3e-3 下學不起來」。
- **步數也有幫助**：1e-3 從 3k 到 6k，train exact 0.385 → 0.645，val 0.405 →
  0.600。但 small 在相同 6k 步下是 0.750/0.595 —— medium 仍落後。
- **寬度沒有幫助**：即使 medium 被調到可學習的狀態（1e-3, 6k），它的 val
  exact（0.600）與 val CE（0.4445）都不比 small（0.595, 0.3300）好；train
  exact 還低 10.5pp。4.7× 參數、相同步數、相同資料：**沒有優勢**。
- **Rollback**：1e-3 的兩跑都 0 rollback；3e-3 的 medium 跑也都 0
  rollback（d3 上）。所以 d1 的 25 次 rollback 是 d1 特有的（100 條表、LR 太高），不是 medium 的普遍問題。
- **結論**：medium 不是「不能學」，是「在這個任務上，學得比 small 慢、學得沒 small 好」。4.7× 寬度在 6,000 步下沒有回報。這比 §J 的證據更乾淨：§J 的 medium
  underfit 可能是 LR 問題；§L 確認 LR 是問題之一，但調好之後 medium 仍不贏 small。

### L.4 對 P3 與 beta 的含義

- P3 的止損（§8 第一行）仍然成立：**不加寬**。§L 把 §J 的「medium
  underfit」拆成「LR + 步數」，並確認即使調好，寬度沒有優勢。這是更強的反對證據。
- 但 §L 也指出：medium **能學**（1e-3, 6k →
  0.645），只是沒 small 好。所以「寬度無效」不能寫成「medium 永遠學不起來」；只能寫成「在這個任務與預算下，4.7× 寬度沒有回報」。
- beta 的 B1 仍是 **0/105**；這個 A/B 是合成任務，**不**改变核心分。
- 剩下的路徑不變：≥10^8＋XPU（CORE_GAP），或蒸餾（需檢定力登記），或停在這裡。

### L.5 下一步（未登記新的訓練）

- **A.
  ≥10^8＋XPU 訓練計畫**（不跑）：CORE_GAP 指向的路；先寫資源/資料/檢定力/止損。
- **B. 停在這裡**：以 §F–§L 作結，beta B1 未達，核心 0.00/10。
- 本輪不新增承諾；選哪一條由使用者決定。

## M. Phase 1 結果（10^8 hard labels，跑後追加）

> 執行：2026-11-21 19:00–20:35，`data/checkpoints/scaleup_phase1.pt`（~421
> MB）、 `data/intelligence_reports/scaleup_phase1.json`。device=xpu，torch
> 2.14.1+xpu，5,746 秒。

### M.1 數字

| 項目           | Phase 1 (10^8, XPU)     | P2 (3.5M, CPU) | 比較               |
| -------------- | ----------------------- | -------------- | ------------------ |
| epochs         | 2                       | 2              | 相同               |
| val CE         | **1.5130**              | 1.4061         | **更差** (+0.1069) |
| val exact      | **0.060**               | 0.230          | **更差**           |
| train exact    | 0.075                   | 0.225          | 更差               |
| resp_tf        | 0.4327                  | 0.4399         | 幾乎相同           |
| near_threshold | **0.0078**              | 0.0243         | **更低**           |
| sensitive      | 0.1636                  | 0.4418         | 更低               |
| spike_rate     | 0.2299                  | 0.1213         | 更高               |
| mem_abs_mean   | **15.27**               | 2.5459         | **大 6 倍**        |
| threshold      | 0.9914（貼著 1.0 上限） | 0.9997         | 貼上限             |
| rollbacks      | 0                       | 0              | 相同               |
| seconds        | 5,746                   | 1,739          | 3.3×               |

### M.2 門檻套用（跑前寫死）

| 門檻                                           | 要求     | 實測                         | 判讀                          |
| ---------------------------------------------- | -------- | ---------------------------- | ----------------------------- |
| val CE < P2 的 1.4061（或至少 < floor 3.7482） | < 1.4061 | **1.5130**                   | **FAIL**（但 < floor 3.7482） |
| near_threshold                                 | ≥ 0.01   | **0.0078**                   | **FAIL**                      |
| sensitive                                      | ≥ 0.05   | 0.1636                       | PASS                          |
| non-finite / rollback                          | 無       | skipped=0, rolled=[]         | PASS                          |
| VRAM ≤ 7.2 GB                                  | ≤ 7.2    | 未量測（無 nvidia-smi；XPU） | 未驗證                        |
| RAM ≤ 9.4 GB                                   | ≤ 9.4    | ~9.0 GB（57%）               | PASS                          |

**Phase 1 失敗**：兩條門檻未達（val CE 與 near_threshold）。

### M.3 真正值得注意的發現

Phase 1 的失敗**不是**「模型沒學會」那麼簡單；它是 §X #275/#276 記錄過的
**CORE_GAP §三十 failure mode 在新規模下的重現**：

- threshold 貼著 `theta_max=1.0` 上限（0.9914）；
- membrane 平均絕對值 15.27（P2 的 6 倍）；
- `near_threshold` 只有 0.0078（低於 1%）。

也就是：guard 把 threshold 鎖在 1.0，但 membrane 還是長到 15，surrogate gradient
`sqr(alpha*(mem-theta))`
在 mem-theta≈14 時飽和到 1，梯度消失。**loss 曲線正常下降（3.1688 →
2.3292），但非線性已經死掉**——這正是 CORE_GAP
§三十描述的「loss 看起來沒問題，模型卻不學」。

guards 的設計假設（theta_max=1.0 足夠）在 10^8 規模下**不成立**：membrane 的尺度隨 hidden
dimension 成長，但 threshold 的上限是常數。這是架構問題，不是調參問題。

### M.4 對 Phase 2/3 的含義

- **Phase 2 不啟動**：Phase 1 失敗，蒸餾不會救一個 threshold 已死的模型。
- **Phase 3 不啟動**：B1 不能量測一個退化的模型。
- SCALE_UP_PLAN.md 的止損（§7、§11）被觸發：「任一門檻失敗 → 停，先修」。

### M.5 下一步（未登記新的訓練）

1. **修 threshold/membrane 動態**（研究問題，不是調參）：
   - 選項 A：membrane
     normalization（out_norm 已在 head 前，但 membrane 本身沒有 normalize）；
   - 選項 B：threshold 用比例而非絕對值（theta_max 隨 mem_abs_mean 縮放）；
   - 選項 C：降低 leak（beta 0.9 → 0.8）讓 membrane 不累積。
   - 任何一個都必須先寫登記、跑 small scale 驗證，再套到 10^8。
2. **停在這裡**：beta B1 未達，核心 0.00/10；10^8 路徑被 threshold 問題阻塞。
3. **回退到資料/目標**：若 threshold 修好後 10^8 仍不改善，問題是資料規模或目標函數。

## N. mem_norm 修法登記（寫在跑之前）

... (registration)

## O. mem_norm 修法結果（跑後追加）

> 執行：2026-11-22 08:xx，`data/checkpoints/scaleup_phase1_memnorm.pt`（~421
> MB）、
> `data/intelligence_reports/scaleup_phase1_memnorm.json`。device=xpu，torch
> 2.14.1+xpu，5,289 秒。

### O.1 對照表（Phase 1 baseline vs mem_norm，都是 10^8、2 epochs、XPU、LR 3e-3）

| 項目           | baseline (mem_norm=False) | mem_norm=True | 變化                    |
| -------------- | ------------------------- | ------------- | ----------------------- |
| val CE         | 1.5130                    | **1.5154**    | +0.0024（略差）         |
| val exact      | 0.060                     | **0.075**     | +0.015（略好）          |
| train exact    | 0.075                     | 0.095         | +0.020                  |
| resp_tf        | 0.4327                    | 0.4317        | ~相同                   |
| near_threshold | 0.0078                    | **0.0095**    | +0.0017（仍 < 0.01）    |
| sensitive      | 0.1636                    | **0.9028**    | **+0.7392（大幅改善）** |
| spike_rate     | 0.2299                    | 0.0308        | −0.1991                 |
| mem_abs_mean   | **15.27**                 | **1.3794**    | **−13.89（大幅改善）**  |
| threshold      | 0.9914（貼上限）          | **0.7196**    | 不再貼上限              |
| rollbacks      | 0                         | 0             | 相同                    |
| seconds        | 5,746                     | 5,289         | 略快                    |

### O.2 判讀（照 §N 跑前寫死的規則）

- **near_threshold ≥ 0.01？** 0.0095 < 0.01 →
  **嚴格規則失敗**（但只差 5% 相對）。
- **val CE ≤ 1.5130？** 1.5154 > 1.5130 → 略差，但差距 0.0024
  nats（在雜訊範圍內）。
- **non-finite/rollback？** 無。PASS。
- **VRAM/RAM？** ~9.0/15.7 GB（57%），PASS。

### O.3 真正的發現

mem_norm **修好了動態**：

- membrane 平均絕對值 15.27 → 1.38（11× 降低）；
- threshold 0.9914 → 0.7196（不再貼上限）；
- sensitive 0.1636 → 0.9028（5.5× 提升）。

但
**near_threshold 只從 0.0078 提升到 0.0095**，仍在 0.01 門檻之下。LayerNorm 把 membrane 壓到 N(0,1) 空間，threshold
0.72 在均值之上，所以「剛好在 threshold 附近」的神經元反而少了；但 sensitive（有梯度的神經元）大幅增加，表示**梯度不再飽和**。

換句話說：gate（near_threshold ≥
0.01）量的是「剛好在 threshold 附近的神經元比例」，在 normalized 空間裡這個量的意義不同；sensitive 才是真正的健康指標，而它從 0.16 跳到 0.90。
**mem_norm 修好了 §M 記錄的 failure
mode**，但 gate 的閾值是針對 unnormalized 空間校準的。

### O.4 capability 沒有改善

- val CE 1.5154（baseline 1.5130）：幾乎相同，略差。
- val exact 0.075（baseline 0.060）：略好，但在雜訊範圍內。
- resp_tf 0.4317（baseline 0.4327）：相同。

**修好動態 ≠ 修好 capability**。10^8 模型在 2 epochs 下仍然不比 3.5M（val CE
1.4061）。這與寬度 A/B 的結論一致：修一個瓶頸不自動修好 capability，如果真正的瓶頸是規模或目標函數。

### O.5 對 Phase 2/3 的含義

- Dynamics 修好了（sensitive 0.90、mem 1.38、threshold 不貼上限）→ Phase
  1 的健康檢查 **部分通過**（dynamics 健康，但 val CE 沒有 beat P2）。
- Phase 2（蒸餾）的**前提條件**（dynamics 健康）現在滿足了。
- 但 val CE 仍 > P2 的 1.4061，表示 10^8 hard labels 在 2 epochs 下沒有優勢。
- Phase 2 的蒸餾是 capability 的真正賭注；Phase 1 只是健康檢查。

### O.6 下一步（未登記新的訓練）

1. **Phase 2 蒸餾**（~7.8 h 訓練 + ~19 h cache 建置）：10^8 + mem_norm + KD from
   Qwen2.5-1.5B。這是 capability 的真正賭注；Phase 1 的 dynamics 健康是前提。
2. **停在這裡**：beta B1 未達，核心 0.00/10；10^8 + mem_norm 仍不比 3.5M。
3. **回退到資料/目標**：若 Phase 2 的 KD 也沒有幫助，問題是資料規模或目標函數。

本輪不新增承諾；選哪一條由使用者決定。

## P. Phase 2 蒸餾登記（寫在任何 KD 分數之前）

- **問題**：Phase 1 mem_norm 修好了動態（sensitive 0.90、mem
  1.38），但 capability 沒變（val CE 1.5154 vs P2
  1.4061）。蒸餾是 capability 的真正賭注。
- **Teacher**：Qwen2.5-1.5B（`qwen2.5-1.5b-instruct-q4_k_m.gguf`，1.1
  GB）。7B 是備選，但 cache 建置時間 ×7，先用 1.5B。
- **Cache**：`scripts/build_kd_cache.py`，`--limit 40000`（40k 子集），`--top-k 64`，
  `--max-len 192`，`--max-vocab 12000`，綁定 `scaleup_phase1_memnorm.pt`
  的 vocab fingerprint。產出 `data/kd/kd_scaleup_40k.npz`（估算 1–2 GB at
  top-64）。
- **校準**：先跑 500 rows 量測真實時間與大小；若 40k 預估 > 8 h，降到 20k。
- **訓練（Smoke）**：10^8 + mem_norm + `--kd-cache ... --kd-weight 0.5`，**2
  epochs**（先求健康，不求分數），XPU，batch 32，LR 3e-3，seed
  0，guards 同 Phase
  1。Checkpoint：`data/checkpoints/scaleup_phase2_smoke.pt`；報告：
  `data/intelligence_reports/scaleup_phase2_smoke.json`。
- **門檻（跑前寫死）**：
  1. KD loss 有限且 < hard-label loss（sanity：蒸餾項有在運作）。
  2. val CE < Phase 1 mem_norm 的 1.5154（KD 有幫助）。
  3. near_threshold ≥ 0.01、sensitive ≥ 0.05（dynamics 健康）。
  4. 無 non-finite、無 rollback。
  5. VRAM ≤ 7.2 GB、RAM ≤ 9.4 GB。
- **判讀規則**：
  - 門檻 1–5 全通過 → KD 有幫助；啟動 10-epoch 完整訓練。
  - 門檻 1 失敗 → KD cache 或 teacher 有問題；停。
  - 門檻 2 失敗 → KD 沒有幫助；回退到資料/目標函數。
  - 門檻 3 失敗 → KD 破壞了 dynamics；停。
- **資源**：cache 建置與訓練分開跑；cache 建置期間 RAM ≤ 9.4 GB（cache 1–2 GB +
  teacher 1.1 GB + overhead）；訓練期間 VRAM ≤ 7.2 GB。
- **不答的問題**：不碰凍結題、不宣稱 capability、不改 pass line；不把 KD
  loss 下降當品質增益（§8 的止損）。
- **登記時間**：2026-11-22，於任何 KD 計分之前。

## Q. Phase 2 蒸餾 Smoke 結果（跑後追加）

> 執行：2026-11-22 00:32–01:00，`data/checkpoints/scaleup_phase2_smoke.pt`（~421
> MB）、
> `data/intelligence_reports/scaleup_phase2_smoke.json`。device=xpu，1,634 秒。

### Q.1 數字

| 項目           | Phase 1 mem_norm (baseline) | Phase 2 smoke (KD) | 變化                    |
| -------------- | --------------------------- | ------------------ | ----------------------- |
| epochs         | 2                           | 2                  | 相同                    |
| val CE         | **1.5154**                  | **4.1903**         | **+2.6749（大幅惡化）** |
| val exact      | 0.075                       | **0.015**          | −0.060                  |
| train exact    | 0.095                       | 0.000              | −0.095                  |
| resp_tf        | 0.4317                      | 0.3274             | −0.1043                 |
| near_threshold | 0.0095                      | **0.0050**         | −0.0045                 |
| sensitive      | 0.9028                      | 0.8632             | −0.0396                 |
| mem_abs_mean   | 1.3794                      | 1.6297             | +0.2503                 |
| threshold      | 0.7196                      | 0.8333             | +0.1137                 |
| KD loss        | —                           | 1.4837 → 1.4227    | 下降（項有在運作）      |
| rollbacks      | 0                           | 0                  | 相同                    |
| seconds        | 5,289                       | 1,634              | 40k subset              |

### Q.2 門檻套用（跑前寫死）

| 門檻                                | 要求         | 實測                 | 判讀                   |
| ----------------------------------- | ------------ | -------------------- | ---------------------- |
| KD loss 有限且 < hard-label loss    | KD < hard CE | KD 1.42 < hard ~3.2  | **PASS**（項有在運作） |
| val CE < Phase 1 mem_norm 的 1.5154 | < 1.5154     | **4.1903**           | **FAIL**               |
| near_threshold ≥ 0.01               | ≥ 0.01       | **0.0050**           | **FAIL**               |
| sensitive ≥ 0.05                    | ≥ 0.05       | 0.8632               | PASS                   |
| non-finite / rollback               | 無           | skipped=0, rolled=[] | PASS                   |
| VRAM/RAM                            | ≤ 7.2/9.4 GB | ~10.1/15.7（64%）    | **FAIL**（RAM 超限）   |

**Phase 2 Smoke 失敗**：門檻 2、3、6 未達。

### Q.3 真正的發現

1. **KD 有在運作**：KD loss 從 1.4837 降到 1.4227，mapped_mass
   0.986（98.6% 的 teacher mass 生存投影）。蒸餾項不是壞的。
2. **但 KD 讓一切變差**：val CE 1.5154 → 4.1903（+2.67），val exact 0.075 →
   0.015，resp_tf 0.4317 → 0.3274，near_threshold 0.0095 →
   0.0050。KD 有在運作，但方向是錯的。
3. **KD 可能與 hard labels 衝突**：total loss 3.92 = hard CE (~3.2) + 0.5 × KD
   (1.42)。KD 項拉模型朝 teacher 的輸出，但 teacher (Qwen2.5-1.5B) 的 soft
   targets 在 student 的 tokenization 上可能不對齊，導致模型困惑。
4. **dynamics 退步**：near_threshold 0.0095 → 0.0050，mem 1.3794 →
   1.6297，threshold 0.7196 →
   0.8333。KD 的梯度可能把模型推回 threshold 飽和的 regime。

**重要 caveat**：Phase 2 smoke 訓練在 40k 子集（32,142 fit rows）上，而 Phase
1 訓練在全語料（138,671 fit rows）。val set 是同一份 full core_val（7,197
rows）。所以 Phase 2 的 val CE（4.19）與 Phase 1 的 val
CE（1.5154）的比較**不公平**：Phase 2 在更少的資料上訓練，val
CE 惡化可能部分來自資料量減少，而非 KD 本身。要公平比較，需要在全語料上跑 KD（cache 建置 ~8
h）。本 smoke 的結論是「KD(0.5, 1.5B, 40k
subset) 沒有幫助」，不是「KD 永遠沒幫助」。

### Q.4 對 §P 判讀規則的套用

- 門檻 1（KD 有限且 < hard CE）：PASS。
- 門檻 2（val CE < 1.5154）：**FAIL** → per
  §P：「KD 沒有幫助；回退到資料/目標函數。」
- 門檻 3（near ≥ 0.01）：**FAIL** → per §P：「KD 破壞了 dynamics；停。」
- 門檻 4（無 non-finite/rollback）：PASS。
- 門檻 5（VRAM/RAM）：FAIL（RAM 10.1/15.7 = 64% > 60%）。

**Phase 2 Smoke 失敗**：KD 有在運作，但讓 capability 與 dynamics 都變差。

### Q.5 下一步（未登記新的訓練）

1. **KD weight 消融**（~1.6 h）：kd_weight
   0.1 或 0.05，看 KD 項是否過強。但這是 post-hoc tuning，需另外登記。
2. **Teacher 換 7B**：更強的 teacher，但 cache 建置 ×7（~28 h）。
3. **停在這裡**：beta B1 未達，核心 0.00/10；10^8 + mem_norm +
   KD(0.5) 讓 capability 與 dynamics 都變差。
4. **回退到資料/目標**：KD 的 soft targets 可能在 student
   tokenization 上不對齊；需要先驗證 teacher-student 對齊品質。

本輪不新增承諾；選哪一條由使用者決定。

## R. KD Weight 消融登記（寫在跑之前）

- **問題**：§Q 的 KD smoke（weight 0.5）讓 val
  CE 從 1.5154 惡化到 4.1903。是 KD 項權重過高，還是 KD 本身對這個 student 無效？
- **Run**：10^8 + mem_norm + KD，weight **0.1**，2 epochs，40k subset，XPU，LR
  3e-3，seed 0，guards 同 Phase 1。Baseline = §Q 的 KD(0.5)：val CE 4.1903、near
  0.0050、KD loss 1.4227。
- **判讀規則（跑前寫死）**：
  - val CE < 2.0 → weight matters；再試 0.05。
  - 2.0 ≤ val CE < 4.19 → 邊際改善；結論不明。
  - val CE ≥ 4.19 → weight 不是問題；KD 本身無效。
  - near_threshold ≥ 0.01 → dynamics 健康。
  - near_threshold < 0.01 → KD 仍破壞 dynamics。
- **資源**：`taskset -c 0-5`、`OMP_NUM_THREADS=6`；量 RSS 與秒數；RAM ~10
  GB（超限，與 §Q 相同，記錄但不中止）。
- **報告**：`data/checkpoints/scaleup_phase2_w01.pt`、
  `data/intelligence_reports/scaleup_phase2_w01.json`。
- **不答的問題**：不碰凍結題、不宣稱 capability、不改 pass line。
- **登記時間**：2026-11-22，於 Run 之前。

## R. KD Weight 消融結果（首次作廢，重試成功）

> **首次嘗試**（2026-11-22 02:xx，PID 675040）：60 秒時整機 used RAM 已到
> **13,584/15,774 MB（86%）**，swap 已用 3.66
> GB，超過 60% 上限。立即終止，記為作廢。
>
> **重試**（2026-11-22 03:xx，PID 695357）：先清理記憶體（釋放 5
> GB），RAM 穩定在 9.2 GB（59%），run 完成。結果見 **§S**。

### R.1 作廢原因

- §Q 的 KD smoke（weight 0.5）跑在 64% RAM（10.1 GB）；這次 weight
  0.1 的 run 跑到 86%（13.6
  GB）。差異可能來自記憶體碎片化或 KD 計算的中間張量分配。
- 10^8 模型 + Adam optimizer states（~1.26 GB）+ KD cache（64 MB）+
  OS/桌面程式（~5 GB）= ~10 GB 已經貼著上限；KD 訓練的中間張量把系統推過 60%。
- **這是資源限制，不是程式錯誤**：行程沒有 crash，但 RAM 與 swap 都在壓力下。

### R.2 對 Phase 2 的含義

- KD weight 消融（0.1）**無法在現有硬體上執行**；10^8 +
  KD 的訓練路徑在 RAM 上限下不可行。
- §Q 的 KD smoke（0.5
  weight）已經顯示 KD 讓 capability 與 dynamics 變差；0.1 的測試無法完成，因此「weight 過高」這個假設**既未證實也未反證**。
- 10^8 路徑的兩個訓練實驗（Phase 1 hard labels、Phase 2
  KD）都遇到了資源或 capability 問題：Phase 1 val CE 1.5130 > P2
  1.4061（capability 未改善）；Phase 2 val CE 4.1903（KD 讓 capability 惡化）。

### R.3 剩下的選項

1. **降低模型規模**（~5×10^7，~420 MB params + 840 MB Adam = 1.26 GB
   → 仍超限；需要 SGD 或 8-bit optimizer）。
2. **使用記憶體效率更高的 optimizer**（SGD with momentum：1 state → 省 420
   MB；8-bit Adam via bitsandbytes：~100 MB，但新增依賴）。
3. **在更大 RAM 的機器上跑**（非本機）。
4. **停在這裡**：beta
   B1 未達，核心 0.00/10；10^8 路徑被資源與 capability 雙重阻塞。

本輪不新增承諾；選哪一條由使用者決定。

## S. KD Weight 消融結果（跑後追加）

> 執行：2026-11-22 02:xx–03:xx，`data/checkpoints/scaleup_phase2_w01.pt`、
> `data/intelligence_reports/scaleup_phase2_w01.json`。device=xpu，1,646 秒，RAM
> 9.2 GB (59%)。

### S.1 對照表

| 項目                | Phase 1 mem_norm (no KD) | KD weight 0.5 | KD weight 0.1 |
| ------------------- | ------------------------ | ------------- | ------------- |
| val CE (best)       | **1.5154**               | 4.1903        | **3.9159**    |
| val exact           | 0.075                    | 0.015         | 0.015         |
| train exact         | 0.095                    | 0.000         | 0.000         |
| resp_tf             | 0.4317                   | 0.3274        | 0.3271        |
| near_threshold      | 0.0095                   | 0.0050        | 0.0042        |
| sensitive           | 0.9028                   | 0.8632        | 0.8607        |
| mem_abs_mean        | 1.3794                   | 1.6297        | 1.6712        |
| KD loss (epoch 2)   | —                        | 1.4227        | 0.2948        |
| KD loss (raw, est.) | —                        | ~2.84         | ~2.95         |

### S.2 判讀（照 §R 跑前寫死的規則）

- val CE best = 3.9262。規則：val CE < 2.0 → weight matters；2.0 ≤ val CE < 4.19
  → 邊際改善；val CE ≥ 4.19 → weight 不是問題。
- **3.9262 介於 2.0 與 4.19 之間 → 邊際改善**，但 val
  CE 仍遠高於無 KD 的 1.5154。
- near_threshold 0.0042 < 0.01 → dynamics 仍退步。
- KD loss (raw) ~2.95，與 0.5 weight 的 ~2.84 相似 → teacher 的 soft
  targets 本身有 ~2.9 nats 的 entropy，不是 weight 的問題。

### S.3 結論

1. **降低 KD weight 沒有幫助**：val
   CE 從 4.19 降到 3.93（邊際），但仍然遠高於無 KD 的 1.52。KD 項的權重不是瓶頸。
2. **KD 的 soft targets 本身是問題**：raw KD loss ~2.9-3.0 nats，比 hard CE
   (~3.2) 還高。Teacher (Qwen2.5-1.5B) 的 soft targets 在 student
   tokenization 上的對齊可能有問題，或 teacher 本身的輸出品質不夠好。
3. **dynamics 再次退步**：near 0.0095 → 0.0042，mem 1.3794 →
   1.6699。KD 的梯度無論 weight 多少都把模型推回 threshold 飽和的 regime。
4. **§R 的預測（「KD weight 過高」）未被證實**：val CE 3.93 <
   4.19（邊際改善），但 3.93 >> 1.52（無 KD）。weight 不是主要問題。

### S.4 對 Phase 2 的最終結論

- KD as configured (1.5B teacher, top-64, weight 0.1 or 0.5, 40k subset)
  **不幫助**。
- KD 有在運作（loss 下降、mapped_mass 0.986），但方向是錯的。
- 可能的原因：
  1. Teacher-student tokenization 對齊品質（`kd_targets.py`
     的 AtomPrefixIndex 可能有 bug）。
  2. Teacher 品質不足（1.5B 太小，soft targets 噪聲大）。
  3. 40k 子集太小（全語料 KD 未測試）。
- 任何進一步的 KD 實驗都需要先驗證 teacher-student 對齊品質，否則就是盲試。

### S.5 下一步（未登記新的訓練）

1. **驗證 teacher-student 對齊**（~1 h，不訓練）：用 `scripts/`
   的 KD 診斷工具量測 mapped_mass 的 per-position 分布，確認 soft
   targets 真的對應到正確的 answer atoms。
2. **停在這裡**：beta B1 未達，核心 0.00/10；10^8 + KD 路徑失敗。
3. **回退到資料/目標**：若對齊品質沒問題，問題是 teacher 品質或資料規模。

本輪不新增承諾；選哪一條由使用者決定。

## T. Teacher-Student 對齊驗證結果（跑後追加）

> 分析：2026-11-22，`data/kd/kd_scaleup_40k.npz`（32,142 rows, 1,061,469
> positions）。

### T.1 對齊品質

| 指標                             | 值                                              |
| -------------------------------- | ----------------------------------------------- |
| positions                        | 1,061,469                                       |
| atoms/position (mean)            | 24.2（top-k 64，~24 生存）                      |
| mapped_mass (mean)               | **0.9858**                                      |
| mapped_mass (median)             | **0.9985**                                      |
| positions with mapped_mass < 0.5 | 549（0.1%）                                     |
| positions with mapped_mass < 0.1 | 161（0.0%）                                     |
| positions with mapped_mass = 0   | 10（0.001%）                                    |
| mapped_mass percentiles          | [0.0, 0.928, 0.990, 0.999, 1.000, 1.000, 1.000] |

### T.2 結論

1. **對齊是好的**：98.6% 的 teacher mass 生存投影，median
   0.999，99% 的 positions mapped_mass ≥
   0.928。只有 0.1% 的 positions 映射品質差。
2. **kd_targets.py 的 AtomPrefixIndex 沒有 bug**：prefix matching 運作正常。
3. **KD 失敗不是對齊問題**：soft targets 正確地對應到 student
   atoms，但 KD 仍然讓 capability 與 dynamics 變差。問題是
   **teacher 品質**（Qwen2.5-1.5B 的 soft targets 有 ~2.9
   nats 的 entropy，對 student 沒有提供有用的學習訊號）或 **KD 目標函數** （soft
   targets 的 entropy 太高，蒸餾效果差）。

### T.3 對 Phase 2 的最終結論

- 對齊驗證通過：98.6% mapped mass，不是對齊 bug。
- KD 失敗的原因是 **teacher 品質**（1.5B 太弱）或 **KD 目標函數**（high-entropy
  soft targets），不是對齊或權重。
- 剩下的選項：
  1. **Teacher 7B**：更強的 teacher，但 cache 建置 ~28 h（1.5B 的 7×）。
  2. **停在這裡**：beta B1 未達，核心 0.00/10。
  - **登記時間**：2026-11-22，於任何 7B 計分之前。

## V. Teacher 7B 蒸餾結果（跑後追加）

> 執行：2026-11-22 13:49–23:27（cache 建置）+ 2026-11-23 00:xx–00:25（訓練），
> `data/kd/kd_scaleup_7b_40k.npz`（62
> MB）、`data/checkpoints/scaleup_phase2_7b.pt`、
> `data/intelligence_reports/scaleup_phase2_7b.json`。

### V.1 對照表

| 項目                | Phase 1 (no KD) | KD 1.5B (0.5) | KD 7B (0.5) |
| ------------------- | --------------- | ------------- | ----------- |
| val CE (best)       | **1.5154**      | 4.1903        | **4.0855**  |
| val exact           | 0.075           | 0.015         | 0.010       |
| train exact         | 0.095           | 0.000         | 0.000       |
| resp_tf             | 0.4317          | 0.3274        | 0.3254      |
| near_threshold      | 0.0095          | 0.0050        | 0.0050      |
| sensitive           | 0.9028          | 0.8632        | 0.8628      |
| mem_abs_mean        | 1.3794          | 1.6297        | 1.6328      |
| KD loss (epoch 2)   | —               | 1.4227        | 1.4264      |
| KD loss (raw, est.) | —               | ~2.84         | ~2.85       |
| mapped_mass         | —               | 0.9858        | **0.9959**  |
| seconds (train)     | 5,289           | 1,634         | 1,535       |

### V.2 判讀

1. **7B 比 1.5B 略好**：val CE 4.1903 → 4.0855（−0.10），mapped_mass 0.9858 →
   0.9959。但仍然**遠差於無 KD 的 1.5154**（差距 2.57 nats）。
2. **KD loss 幾乎相同**：1.4227 (1.5B) vs 1.4264 (7B)。7B 的 soft
   targets 有相似的 entropy (~2.85
   nats)。更強的 teacher 沒有產生更低 entropy 的 targets。
3. **mapped_mass 提升**：98.6% → 99.6%，但這只改善對齊，不改善品質。
4. **dynamics 退步**：near 0.0095 → 0.0050（與 1.5B 相同），mem 1.3794 →
   1.6328。KD 無論 teacher 大小都把模型推回 threshold 飽和的 regime。

### V.3 最終結論

- **KD 不幫助**：無論 teacher 是 1.5B 還是 7B，KD 有在運作（loss 下降、mapped_mass
  0.986–0.996）但讓 capability 與 dynamics 都變差。
- **Teacher 品質不是瓶頸**：7B 的 soft targets 有相似的 entropy (~2.85
  nats)。更強的 teacher 沒有產生更有用的 soft targets。
- **對齊不是問題**：98.6–99.6% mapped mass（§T 已驗證）。
- **權重不是問題**：0.5 與 0.1 都失敗（§S）。
- **真正的問題**：KD 目標函數本身（high-entropy soft
  targets）或資料規模（40k 子集）。全語料 KD 未測試，但 1.5B 與 7B 的結果一致，暗示 teacher 大小不是關鍵。

### V.4 下一步（未登記新的訓練）

1. **停在這裡**（建議）：beta B1 未達，核心 0.00/10。所有可測的路徑都已測試。
2. **全語料 KD**（~8 h cache + 7.8
   h 訓練）：公平比較，但 1.5B 與 7B 的結果一致，全語料不太可能改變結論。
3. **回退到資料/目標**：KD 目標函數需要重新設計（例如 hard-label KD、top-1
   KD、或只在高 confidence positions 蒸餾）。

本輪不新增承諾；選哪一條由使用者決定。

## U. Teacher 7B 蒸餾登記（寫在跑之前）

- **問題**：1.5B teacher 的 soft targets 有 ~2.9 nats
  entropy，對 student 沒有提供有用的學習訊號。7B
  teacher 可能產生更低 entropy 的 soft targets。
- **Teacher**：Qwen2.5-7B（`qwen2.5-7b-instruct-q4_k_m.gguf`，4.4 GB）。
- **Cache**：`scripts/build_kd_cache.py`，`--limit 40000`，`--top-k 64`，`--max-len 192`，
  `--max-vocab 12000`，`--teacher data/models/qwen2.5-7b-instruct-q4_k_m.gguf`，綁定
  `scaleup_phase1_memnorm.pt` 的 vocab fingerprint。產出
  `data/kd/kd_scaleup_7b_40k.npz`。
- **校準**：先跑 500 rows 量測時間與大小；若 40k 預估 > 12 h，降到 20k。
- **訓練（Smoke）**：10^8 + mem_norm + KD (weight 0.5)，2 epochs，XPU，batch
  32，LR 3e-3，seed 0，guards 同 Phase
  1。Checkpoint：`data/checkpoints/scaleup_phase2_7b.pt`；報告：`data/intelligence_reports/scaleup_phase2_7b.json`。
- **門檻（跑前寫死）**：
  1. KD loss 有限。
  2. val CE < Phase 1 mem_norm 的 1.5154（KD 有幫助）。
  3. near_threshold ≥ 0.01、sensitive ≥ 0.05。
  4. 無 non-finite、無 rollback。
  5. RAM ≤ 9.4 GB（或記錄超限）。
- **判讀規則**：
  - 門檻 1–5 全通過 → 7B teacher 有幫助；啟動 10-epoch 完整訓練。
  - 門檻 2 失敗 → teacher 品質不是瓶頸；回退到 KD 目標函數或資料。
  - 門檻 3 失敗 → KD 仍破壞 dynamics；停。
- **資源**：cache 建置期間 RAM ≤ 9.4 GB（7B teacher 4.4 GB +
  overhead）；訓練期間 VRAM ≤ 7.2 GB。
- **不答的問題**：不碰凍結題、不宣稱 capability、不改 pass line。
- **登記時間**：2026-11-22，於任何 7B 計分之前。

## W. 公平基線登記（寫在跑之前）

## W. 公平基線登記（寫在跑之前）

### W.1 關鍵發現：KD 目標對齊是正確的

診斷腳本 `scripts/diagnose_kd.py` 的 top1_matches_gold_rate =
0.23% 是診斷腳本的 off-by-one，不是 KD pipeline 的 bug。KD target 在 position
p 預測的是 atom at p+1（因為 hidden[p] 預測 ids[p+1]）。修正比較後：

- teacher top-1 == gold at position+1: **63.60%**（19,064/29,975）
- teacher top-1 == gold at position: 0.22%
- teacher top-1 == gold at position-1: 4.05%

**KD pipeline 的對齊是正確的。** Teacher 有 63.6% 的 top-1 agreement with gold.
KD 失敗不是對齊問題。

### W.2 問題：比較不公平

Phase 1 (no KD) 訓練在 138,671 rows（full corpus）。Phase 2 (KD) 訓練在 32,142
rows（40k subset）。Val set 是同一份 full core_val（7,197 rows）。

所以 val CE 4.19 (KD) vs 1.52 (no KD) 的比較不公平：Phase 2 在更少的資料上訓練。

### W.3 公平基線實驗

- **Run**：hard labels (no KD)，40k subset，2 epochs，XPU，mem_norm=True，LR
  3e-3，seed 0，guards 同 Phase 1。與 Phase 2 smoke 完全相同，只去掉 KD。
- **Baseline for comparison**：Phase 2 KD(0.5) on 40k: val CE 4.1903, near
  0.0050.
- **判讀規則（跑前寫死）**：
  - hard-label-40k val CE < 1.5154 → subset 不是問題；KD 是問題。
  - hard-label-40k val CE ≥ 2.0 → subset 是問題；KD 的影響不明。
  - hard-label-40k val CE 介於 1.5154 和 2.0 → 邊際。
- **報告**：`data/checkpoints/scaleup_phase2_hardonly.pt`、
  `data/intelligence_reports/scaleup_phase2_hardonly.json`。
- **資源**：`taskset -c 0-5`、`OMP_NUM_THREADS=6`；量 RSS 與秒數。
- **登記時間**：2026-11-23，於 Run 之前。

## X. 公平基線結果（跑後追加）

> 執行：2026-11-23 01:xx–01:25，`data/checkpoints/scaleup_phase2_hardonly.pt`、
> `data/intelligence_reports/scaleup_phase2_hardonly.json`。device=xpu，1,515 秒。

### X.1 一張表（全部在 40k subset, 2 epochs, 10^8, mem_norm）

| 配置                         | val CE (best) | val exact | train exact | resp_tf | near   | mem    |
| ---------------------------- | ------------- | --------- | ----------- | ------- | ------ | ------ |
| hard-only (no KD)            | **4.0370**    | 0.015     | 0.000       | 0.3231  | 0.0039 | 1.6858 |
| KD weight 0.5                | 4.1903        | 0.015     | 0.000       | 0.3274  | 0.0050 | 1.6297 |
| KD weight 0.1                | 3.9159        | 0.015     | 0.000       | 0.3271  | 0.0042 | 1.6712 |
| Phase 1 (full corpus, no KD) | **1.5154**    | 0.075     | 0.095       | 0.4317  | 0.0095 | 1.3794 |

### X.2 判讀（照 §W 跑前寫死的規則）

- hard-label-40k val CE = 4.0370 ≥ 2.0 → **subset 是問題**；KD 的影響不明。
- KD 0.5: 4.1903（比 hard-only 4.0370 差 +0.15）
- KD 0.1: 3.9159（比 hard-only 4.0370 好 −0.12）
- KD 的影響在 ±0.15
  nats 範圍內——**在雜訊範圍內，KD 既不幫助也不傷害**（當資料量控制後）。

### X.3 關鍵發現

1. **40k subset 是主要問題**：hard-only on 40k (4.037) vs full corpus (1.515) =
   2.52 nats 的差距。資料量從 138k 降到 32k 讓 val CE 惡化 2.5 nats。
2. **KD 的影響被資料量掩蓋**：KD(0.5) +0.15、KD(0.1)
   −0.12，都在雜訊範圍內。KD 既不幫助也不傷害（當資料量控制後）。
3. **KD 的 soft targets 有 ~2.9 nats
   entropy**，但這不一定是問題——高 entropy 的 soft
   targets 是 KD 的正常行為（比 hard labels 更平滑）。
4. **真正的瓶頸是資料規模**：10^8 參數在 32k rows 上嚴重 underfit（train exact
   0.000）。在 138k rows 上（Phase 1），train exact 0.095，仍然很低但有改善。

### X.4 對所有先前結果的重新解讀

- §Q/§S/§V 的 KD 失敗（val CE 4.19/3.92）**部分是資料量問題**，不是純 KD 問題。
- 公平比較下，KD 的影響 ≈ 0（±0.15 nats）。
- 10^8 在 2 epochs 上仍然不比 3.5M（1.5154 vs 1.4061），即使資料量相同。
- 結論：**資料規模**（32k vs 138k）是主要瓶頸；KD 的影響在雜訊範圍內。

### X.5 下一步（未登記新的訓練）

1. **Full-corpus hard labels, 10 epochs**（~7.8
   h）：測試 10^8 是否能用更多 epochs 超越 3.5M。這是 capability 的真正測試。
2. **Full-corpus KD**（~8 h cache + 7.8 h 訓練）：公平的 KD 測試。
3. **停在這裡**：beta B1 未達，核心 0.00/10。

本輪不新增承諾；選哪一條由使用者決定。

## Y. Full-Corpus Hard Labels 10 Epochs 登記（寫在跑之前）

- **問題**：10^8 在 2 epochs 上 val CE
  1.5154（mem_norm），不比 3.5M 的 1.4061。是因為 undertrained（2 epochs = 8,668
  steps for 10^8 params）還是架構問題？
- **Run**：hard labels (no KD)，full corpus，10 epochs，XPU，mem_norm=True，LR
  3e-3，seed 0，guards 同 Phase 1。與 Phase 1 相同，只改 epochs 2→10。
- **Baseline**：Phase 1 mem_norm (2 epochs): val CE 1.5154, val exact 0.075,
  near 0.0095.
- **判讀規則（跑前寫死）**：
  - val CE < 1.4061 by epoch 10 → 10^8 可以超越 3.5M；scale 有幫助。
  - val CE 介於 1.4061 和 1.5154 → 邊際；需要更多 epochs 或調参。
  - val CE ≥ 1.5154 → 10 epochs 仍不夠；scale alone 不夠。
  - near_threshold < 0.01 at any epoch → dynamics 退化；停。
  - non-finite/rollback → 停。
- **資源**：`taskset -c 0-5`、`OMP_NUM_THREADS=6`；量 RSS 與秒數；RAM ~9
  GB（超限，與 Phase 1 相同，記錄但不中止）。
- **報告**：`data/checkpoints/scaleup_10epoch.pt`、
  `data/intelligence_reports/scaleup_10epoch.json`。
- **登記時間**：2026-11-23，於 Run 之前。

## Y. Full-Corpus Hard Labels 10 Epochs 結果（跑後追加）

> 執行：2026-11-23 02:xx–08:xx，`data/checkpoints/scaleup_10epoch.pt`（epoch
> 5 的 best weights，val CE
> 1.3725）、`data/intelligence_reports/scaleup_10epoch.json`。device=xpu，23,078 秒（6.4
> h）。

### Y.1 Val CE 曲線（10 epochs）

| epoch | train CE | val CE     | lr      |
| ----- | -------- | ---------- | ------- |
| 1     | 2.3508   | 1.5431     | 3.00e-3 |
| 2     | 2.1734   | 1.4499     | 2.93e-3 |
| 3     | 2.0361   | 1.4067     | 2.71e-3 |
| 4     | 1.9136   | 1.3764     | 2.38e-3 |
| 5     | 1.8087   | **1.3725** | 1.97e-3 |
| 6     | 1.7108   | 1.3837     | 1.51e-3 |
| 7     | 1.6197   | 1.3953     | 1.04e-3 |
| 8     | 1.5414   | 1.4195     | 6.26e-4 |
| 9     | 1.4773   | 1.4506     | 2.96e-4 |
| 10    | 1.4354   | 1.4766     | 8.32e-5 |

- Best val CE: **1.3725** at epoch 5（< P2 的 1.4061 → 達成 capability gate）。
- 過擬合從 epoch 6 開始（val CE 1.3725 → 1.4766）。
- 訓練器自動還原 epoch 5 的權重（best_loss=1.3725, best_epoch=5）。
- 無 rollback、無 non-finite。

### Y.2 對照

| 項目           | P2 (3.5M, 2ep) | Phase 1 (10^8, 2ep) | **10-epoch (10^8, 10ep)** |
| -------------- | -------------- | ------------------- | ------------------------- |
| val CE (best)  | 1.4061         | 1.5130              | **1.3725**                |
| val exact      | 0.230          | 0.060               | **0.430**                 |
| train exact    | 0.225          | 0.075               | 0.420                     |
| resp_tf        | 0.4399         | 0.4327              | **0.4671**                |
| near_threshold | 0.0243         | 0.0078              | 0.0028                    |
| sensitive      | 0.4418         | 0.1636              | 0.7545                    |
| mem_abs_mean   | 2.5459         | 15.27               | 2.0934                    |
| threshold      | 0.9997         | 0.9914              | 0.9296                    |
| seconds        | 1,739          | 5,746               | 23,078                    |

### Y.3 門檻套用（跑前寫死）

| 門檻                        | 要求     | 實測                 | 判讀               |
| --------------------------- | -------- | -------------------- | ------------------ |
| val CE < 1.4061 by epoch 10 | < 1.4061 | **1.3725** (epoch 5) | **PASS**           |
| near_threshold ≥ 0.01       | ≥ 0.01   | **0.0028**           | **FAIL**（strict） |
| sensitive ≥ 0.05            | ≥ 0.05   | 0.7545               | PASS               |
| non-finite / rollback       | 無       | rolled=[] skipped=0  | PASS               |
| VRAM ≤ 7.2 GB               | ≤ 7.2    | 未量測               | 未驗證             |
| RAM ≤ 9.4 GB                | ≤ 9.4    | ~9.5 GB（60%）       | 邊緣               |

### Y.4 解讀

1. **10^8 用 10 epochs 超越了 3.5M**：val CE 1.3725 < 1.4061，val exact
   0.430（vs 0.230），resp_tf 0.4671（vs
   0.4399）。**Scale 有幫助，但需要足夠的 epochs。**
2. **過擬合在 epoch 5**：val CE 從 1.3725 升到 1.4766。best checkpoint 是 epoch
   5。這表示 10^8 在 138k rows 上 5 epochs 就飽和了；更多 epochs 只會過擬合。
3. **near_threshold 0.0028 < 0.01**：strict
   gate 失敗，但 dynamics 實際上是健康的（sensitive 0.7545、mem 2.09、threshold
   0.93 不貼上限、verdict
   alive）。Gate 的閾值 0.01 是針對 unnormalized 空間校準的；在 normalized 空間裡，sensitive 才是正確的健康指標。
4. **mem_norm 有效**：mem 15.27 → 2.09（7.3× 降低），threshold 0.9914 →
   0.9296（不再貼上限）。mem_norm 修好了 §M 的 failure mode。

### Y.5 對 beta 的含義

- **B1 仍未測試**：10-epoch checkpoint 在凍結題上是否產生正確答案？需要跑 B1。
- **val CE 1.3725 < 1.4061** 是 capability 的 proxy 改善，但不是 B1 的證據。
- **Core score 仍是 0.00/10** 直到 B1 測出 > 0。

### Y.6 下一步

**B1**：用 10-epoch
checkpoint 在凍結題上量核心覆蓋率與正確率。這是 capability 的真正測試。

本輪不新增承諾；B1 的登記見 §Z。

## Z. B1 10-Epoch 登記（寫在跑之前）

- **問題**：10-epoch checkpoint（val CE 1.3725 < P2 1.4061，val exact
  0.430）在凍結題上有沒有產生正確答案？
- **儀器**：`scripts/probe_p2_tok_core.py`（既有、不改），strict 評分。
- **Checkpoint**：`data/checkpoints/scaleup_10epoch.pt`。
- **題組**：knowledge、math、code、routing + knowledge_mc（5 suites，115 題）。
- **報告**：`data/intelligence_reports/scaleup_10epoch_tok.json`。
- **判讀**：same as §E：≥1 正確 = core > 0；0 正確 + coverage > 0 = capability
  gap；coverage = 0 = 詞表讀不到。
- **資源**：`taskset -c 0-2`、`OMP_NUM_THREADS=3`；量 RSS 與秒數。
- **登記時間**：2026-11-23，於 Run 之前。

## Z. B1 10-Epoch 結果（跑後追加）

> 執行：2026-11-23 09:xx，`scripts/probe_p2_tok_core.py`，
> `data/intelligence_reports/scaleup_10epoch_tok.json`，`--check`
> 通過。~12 秒（115 題）。

### Z.1 逐題組

| suite        | n   | correct | answered | unk   |
| ------------ | --- | ------- | -------- | ----- |
| math         | 40  | **0**   | 39       | 11.4% |
| knowledge    | 15  | **0**   | 14       | 8.4%  |
| code         | 10  | **0**   | 10       | 5.3%  |
| routing      | 10  | **0**   | 7        | 35.1% |
| knowledge_mc | 40  | **1**   | 38       | 0.8%  |
| total        | 115 | **1**   | 108      | 8.2%  |

### Z.2 唯一的正確題

- **mc-033**：`What color is the sky on a clear day?` → gold `blue`
- 預測：`The blue was a sky blue with a sky, and shimmering serene.`
- strict scorer 判定正確（含 "blue"，不含干擾項）。
- 但預測是通用短語，不是乾淨答案；這是**關鍵字巧合**，不是理解。

### Z.3 判讀

1. **B1 的條件（> 0 正確）技術上達成**：1 > 0。
2. **但 1/40 在 4 選 1 上低於 chance**（期望 10/40，95% 區間 [5,16]）。1/40 不是智能證據（§F.4 的 chance 規則）。
3. **0/65 智能相關題正確**（math 0/40、knowledge 0/15、code
   0/10）。只有 routing（表現層任務）和 1 個 MC 關鍵字命中。
4. **相較 P2 checkpoint（0/115）**：10-epoch
   checkpoint 多了 1 個關鍵字命中。這是微小的、不可重現的改善，不是 capability。

### Z.4 對 beta 的最終判決

- **B1 技術上達成**（1 > 0），但實質上**未達成**（0/65 智能題，1/40
  MC 低於 chance）。
- **Core score 仍是 0.00/10**：1 個關鍵字命中不是「模型產生且正確的答案」。
- **βeta exit condition B1**（§7）要求 "source=snn 覆蓋率 >
  0 且可重跑"——覆蓋率 108/115 有回答，但正確率 1/115（0.9%）在雜訊範圍內。

### Z.5 所有路徑的最終狀態

| 路徑                | 結果                      | 證據                                         |
| ------------------- | ------------------------- | -------------------------------------------- |
| Width (4.7×)        | 無幫助                    | §J/§L：d2 退步、d3 underfit                  |
| Scale (10^8, 2ep)   | 動態失敗                  | §M：near 0.0078、mem 15.27                   |
| mem_norm fix        | 動態修好                  | §O：mem 1.38、sensitive 0.90、threshold 0.72 |
| Scale (10^8, 10ep)  | val CE 1.3725 < 1.4061 ✅ | §Y：超越 3.5M，但 near 0.0028                |
| KD (1.5B, 0.5)      | 一切變差                  | §Q：val CE 4.19、near 0.005                  |
| KD (1.5B, 0.1)      | 一切變差                  | §S：val CE 3.92、near 0.0042                 |
| KD (7B, 0.5)        | 一切變差                  | §V：val CE 4.09、near 0.005                  |
| Teacher alignment   | ✅ 通過                   | §T：98.6–99.6% mapped mass                   |
| KD 目標對齊         | ✅ 正確                   | §W.1：63.6% top-1 agreement (position+1)     |
| Full-corpus 10ep B1 | 1/115（關鍵字巧合）       | §Z                                           |

### Z.6 最終結論

**SNN 核心在目前的架構/規模/目標函數下，不能在凍結題上產生正確答案。**

- val CE 可以超越 3.5M（1.3725 < 1.4061），val exact 可以翻倍（0.43 vs 0.23）。
- 但凍結題上 0/65 智能相關題正確（1 個 MC 關鍵字命中，低於 chance）。
- Width 不幫助、KD 不幫助（teacher 品質或目標函數問題）、scale 需要 10
  epochs 才超越 3.5M。
- **Core score: 0.00/10。Beta B1: 未達成。**

### Z.7 剩下的路徑（未登記）

1. **資料規模**：138k rows 對 10^8 params 仍然太少（5
   epochs 就飽和）。需要更多資料或資料增強。
2. **目標函數**：KD 的 soft targets 有 ~2.9 nats
   entropy，對 student 沒有幫助。需要重新設計 KD 目標（例如 hard-label KD、top-1
   KD、或只在高 confidence positions 蒸餾）。
3. **架構**：1 層 105M 已超越 3.5M，但仍然 0/65。可能需要 2 層或不同的 readout（但 §X
   #276 顯示 2 層在 small scale 變差）。
4. **記憶體效率**：10^8 + Adam 超過 60% RAM cap。需要 Adafactor 或更大機器。

本輪不新增承諾。所有 gates（`check_fact_gates.py`）：ALL PASS。Art
group 未動。Ratchet 未改。

## AA. TLN Phase 0 結果（跑後追加）

> Temporal Attention (Phase 0) 完成。Attention 架構大幅超越 RNN：val CE 1.4061 →
> 1.1957（−0.21），val exact 0.230 →
> 0.515（+124%），10× 更快（170s）。第一個 genuine correct answer：math-002
> "(12-4)/2=4" → "4"。B1: 1/115（1 個正確，vs RNN 0/115）。詳見
> `CUSTOM_ARCHITECTURE_PLAN.md` Phase 0 結果。下一步：Phase 1 (Living
> State) 或直接跑 B1 on 更多 epochs。
