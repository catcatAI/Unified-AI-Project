<!--
  FILE_PATH: docs/06-project-management/SLOT_WRITE_FIX_2026-12-01.md
  FILE_TYPE: documentation (experiment record)
  PURPOSE: 用寫入規則修 angela-qwen-rmt 的多筆共存缺陷：實作、對照與判定
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-01
-->

# 分槽寫入修正實驗（2026-12-01）

## 1. 要修的問題

已上傳的 `Lin023/angela-qwen-rmt` 現行檔 `adapter_sweet.pt` 單筆可讀（R1
30/30），但**先教 A 再寫三筆無關事實後回頭問 A**（R4）只有
**6/30**。原因在寫入路徑：

```python
new_state = self.mem_write(hs[:, memory + n :, :])   # 每次覆寫「全部」32 個 memory token
```

也就是說整組 state 每輪被重算一次；舊事實只能靠注意力在單一線性映射裡存活，多筆就掉。這與
`STATE_LAB_RESULTS_2026-12-01.md`
的結論一致：**決定容量的是寫入規則**，會衰減所有 key 的規則容量為 0，非衰減的單槽覆寫容量可達 k。

## 2. 修正內容（程式碼）

`scripts/train_qwen_rmt_gate.py` 的 `GatedQwenRMT` 增加 `slots` 參數（預設 1）：

- `slots=1`：與歷史實作位元等價（state `[B, memory, d]`，舊 adapter 照常載入）。
- `slots=K`：state 為 K 個槽（`[B, K*memory, d]`），每次寫入**只覆寫一個槽**
  （決定性 round-robin 位址，無需學習尋址），其他槽不縮放、不衰減。gate 只作用在讀取，不得縮放已寫入的槽。

`scripts/train_multiwrite.py` 新增 `--slots`，並把 `slots` 寫入 adapter
payload； `scripts/probe_state_accumulation.py` 與
`scripts/verify_qwen_rmt_gate.py` 依 payload 的 `slots` 建構模型。不變量由
`tests/ai/test_qwen_rmt_slot_write.py`（4 測試）鎖住：每次寫入只有一個槽改變、舊槽 delta 為 0、`slots=1`
仍是整組覆寫。

## 3. 跑前登記（先定、未改）

- R1（單筆）≥ 24/30：不得退化
- R4（+3 筆無關寫入）≥ 12/30：優於現行 6/30
- R4 的 out-of-set 答案要下降（現行 1/30）三者皆成立才算修好；任一不成立則如實記，不改門檻。

## 4. 實驗設置（三臂）

同一起點 `adapter_sweet.pt`、同一配方（packed、facts_per_session=3、200 步、lr
1e-4、CPU、synthetic-ratio 0.5、max-len 96），唯一差別是 `slots`：

| 臂   | adapter                                  | slots | 說明                                       |
| ---- | ---------------------------------------- | ----- | ------------------------------------------ |
| 現行 | `adapter_sweet.pt`                       | 1     | 已上傳、`sweet_spot_sweep.json` 量測       |
| 對照 | `angela_qwen_rmt_slots1_control_adapter` | 1     | 同起點同 200 步，隔離「多訓 200 步」的效應 |
| 修正 | `angela_qwen_rmt_slots4_adapter`         | 4     | 同起點同 200 步，只換寫入規則              |

## 5. 結果（`probe_state_accumulation.py --samples 30`，CPU）

| 臂                            | R1    | R2        | R4        | R6    | CORR     | R4 out-of-set |
| ----------------------------- | ----- | --------- | --------- | ----- | -------- | ------------- |
| 現行 sweet（slots=1，原量測） | 30/30 | 12/30     | 6/30      | —     | 7/30     | 1/30          |
| 對照 slots=1（200 步）        | 30/30 | 11/30     | 4/30      | 4/30  | 7/30     | 1/30          |
| 修正 slots=4（200 步）        | 27/30 | **27/30** | **25/30** | 10/30 | **1/30** | **14/30**     |

資料：`data/intelligence_reports/slots1_control_accumulation.json`、
`data/intelligence_reports/slots4_accumulation.json`（sweet 的 R1/R2/R4/CORR 來自
`sweet_spot_sweep.json` 的 `f3_packed` 格）。

## 6. 判定（照跑前登記）

- R1 27/30 ≥ 24：**通過**
- R4 25/30 ≥ 12：**通過**（對照組 4/30 → 增益來自寫入規則，不是多訓 200 步）
- R4 out-of-set 要下降：**不成立**（1/30 → 14/30）

**結論：部分成立，不能當作修好。**
分槽寫入確實把多筆共存（R2/R4）從個位數拉上來，但兩個副作用使它不能取代現行檔：

1. **更正失效**：CORR 7/30 →
   1/30。round-robin 把「更正」寫到新槽，舊值仍留在原槽，模型沒有「哪個較新」的機制；這與
   `oracle_addressing` 的結果一致（學習式尋址沒學起來）。
2. **答案不凝聚**：R4 有 14/30 的答案不在集合內（正確值以子字串命中，但整句不是規範值）。

因此 `adapter_slots4.pt` 只作為**實驗檔**上傳，`adapter_sweet.pt`
維持現行；card 明確標示。

## 7. 未跑與限制（如實記）

- **已補跑**（2026-12-01T19:53，`verify_qwen_rmt_gate.py --adapter adapter_slots4.pt`，seed
  20261201，1146 秒，資料
  `data/intelligence_reports/slots4_gate_verify.json`）：
  - held-out 事實（不同關聯措辭）：**11/30**（預登記線 24/30）
  - 凍結題：**65/65 非空、18/65 正確**（knowledge 8/15、math 8/40、code 2/10）
  - 同一 gate 的對照：`adapter_sweet.pt` 29/30、65/65 非空、32/65 正確
  - **兩面 gate 不通過**（`two_sided_gate_pass: false`）。注意它不是「全空」那種失敗：非空 65/65，只是正確率低。真正致命的是 held-out 措辭從 29/30 掉到 11/30——多訓 200 步＋分槽寫入把「換一種說法還記得」的能力吃掉了，而
    `probe_state_accumulation` 的 R1 27/30 用的是訓練措辭，看不到這個損失。
  - 結論：`adapter_slots4.pt` 在任何一項上都不優於
    `adapter_sweet.pt`，維持實驗檔身分。
- 30 樣本/臂，單一隨機種子；R2/R4 的差距（27 vs 11、25 vs
  4）遠大於樣本噪音，但 CORR 與 out-of-set 的落差只有一個種子。
- 未實作「內容尋址的 delta 寫入」；那才是同時保住多筆與更正的下一步，但
  `oracle_addressing` 顯示尋址本身沒學起來，需先解決尋址再談 delta。

## 8. 下一步（內容定址）的前置已被否証

`CONTENT_ADDRESS_PREREG_2026-12-01.md`
§2.5 的實測（`scripts/probe_rmt_addressing.py`，30 樣本 ×
4 事實，103 秒）：四組 key 全不過預登記門檻。

- 未中心化：跨事實 cos 0.857、間隙 0.028 → cosine 不是位址空間。
- 中心化後：跨事實 0.048、τ =
  0.155 存在、重述 0.75，但查詢端只有 0.50（門檻 0.75）。

依預登記，內容定址的 stage 2 **不執行**。所以本檔的 CORR 1/30 與集合外 14/30
**沒有**已實作的修正路徑；下一步是學習式查詢投影或容器側帳本，兩者都是新任務。

## 9. 重跑指令

```bash
# 修正臂
./.venv/bin/python -u scripts/train_multiwrite.py --sessions 3000 --steps 200 --batch 1 \
  --memory 32 --slots 4 --max-len 96 --lr 1e-4 --device cpu --synthetic-ratio 0.5 \
  --facts-per-session 3 --packed --save-every 0 \
  --init-adapter data/artifacts/hf_upload/angela-qwen-rmt/adapter_sweet.pt \
  --save-dir data/models/slots4 --adapter-dir data/artifacts/angela_qwen_rmt_slots4_adapter \
  --out data/intelligence_reports/slots4_train.json
./.venv/bin/python scripts/probe_state_accumulation.py \
  --adapter data/artifacts/angela_qwen_rmt_slots4_adapter/adapter.pt --samples 30 \
  --out data/intelligence_reports/slots4_accumulation.json
```
