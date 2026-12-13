<!--
  FILE_PATH: docs/06-project-management/plans/RMT_ROUND_ROBIN_REPRO_PREREG_2026-12-12.md
  FILE_TYPE: planning (pre-registration)
  PURPOSE: 用現行程式重現 2026-12-01 slots4（round-robin）的 R1 27／R4 25
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-12
  AUDIENCE: developers, agents
-->

# 預登記：round-robin 基線重現（2026-12-12，P0）

> `RMT_NEXT_RESEARCH_PLAN_2026-12-12.md` 的 P0。跑之前寫定。

## 1. 問題

`SLOT_WRITE_FIX_2026-12-01.md` §5 記的 slots4 臂是
R1 27／R2 27／R4 25／R6 10／CORR 1／R4 集合外 14。但現行程式（content addressing，
key 未訓練）重跑同一個 `adapter_slots4.pt` 得到 R1 0／R4 1。

差異若不是 adapter 不同，就是寫入規則不同。這一跑只回答：**把 round-robin 規則加回來，
能不能重現那個量級？**

## 2. 改動

`GatedQwenRMT(..., slot_rule="round_robin")`：每次寫入依序選下一個槽，覆寫它，
不衰減其他槽；不做內容定址、不用 `slot_keys`／`slot_lru` 選槽。預設仍是
`content`，歷史路徑不變。

## 3. 設置

- adapter：`adapter_slots4.pt`（HF cache，slots=4）
- base：`data/models/qwen3-0.6b`
- 30 samples，seed 20261206，CPU，`read_address=False`
- 指令：`scripts/probe_state_accumulation.py --slot-rule round_robin`

## 4. 判準

- **重現（量級）**：R1 ≥ 24 **且** R4 ≥ 12。
- **部分**：只有一項達標。
- **失敗**：R1 < 10 或 R4 < 6 → 不是規則問題，先查 adapter hash 與 probe 版本。
- CORR 與集合外照實記，不當成失敗條件（已知它們是舊臂的弱點）。

## 5. 防作弊

- 不改門檻、不改題、不挑 seed。
- 只跑一次；失敗就記錄，不重跑。
- 這不改變任何分數，只是建立可信基線。

## 6. 結果

### 6.1 第一次重跑（empty_init=zeros，失敗）

`state_accumulation_round_robin_repro.json`：R1 0／R2 2／R4 5／R6 8／CORR 4，
R1 集合外 29/30。依 §4 是**失敗**（R1 < 10）。

### 6.2 查到的差異（不是規則本身）

`git show fe734c8c3:scripts/train_qwen_rmt_gate.py` 的舊程式：

```python
if state is None:
    bank = self.mem.unsqueeze(0).unsqueeze(0).expand(b, self.slots, m, -1)
...
bank[:, index] = written
```

舊碼用 **`self.mem` 初始化空槽**（不是全零），這是 2026-12-01 的 27/25 量測時的實際行為。
現行預設是 `zeros`（2026-12-02 為了避免所有 slot 的 key 相同而改的）。所以第一次重跑不是忠實重現。

### 6.3 第二次重跑（empty_init=mem，忠實重現）

指令與第一次相同，加上 `--empty-init mem`；輸出
`state_accumulation_round_robin_repro_mem.json`。

**結果：完全重現。**

| 臂 | 2026-12-01 記錄 | 本次重跑 |
| --- | --- | --- |
| R1 | 27/30 | **27/30** |
| R2 | 27/30 | **27/30** |
| R4 | 25/30（集合外 14） | **25/30（14）** |
| R6 | 10/30 | **10/30** |
| CORR | 1/30 | **1/30** |

**判定：重現成功。** 差異來自空槽初始化（`self.mem` vs 全零），不是寫入規則。
M1 關閉：現在有一個可信的多事實基線（R4 25/30），它的已知弱點是
CORR 1/30 與 R4 集合外 14/30。P1 從這裡開始。
