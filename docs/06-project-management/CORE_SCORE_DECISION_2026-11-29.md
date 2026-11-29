<!--
  FILE_PATH: docs/06-project-management/CORE_SCORE_DECISION_2026-11-29.md
  FILE_TYPE: documentation
  PURPOSE: 核心分是否能提升的明確決定點（不是接線 bug，是人為量測定義決定）
  VERSION: 1.0.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-11-29
-->

# 核心分提升：先講清楚這是什麼決定

> 一句話：**目前不直接提升核心分**，因為那需要改量測定義（人為決定），不是接線或訓練 bug。本文把兩條可能的路、各自的代價寫清楚，供裁決。

## 1. 核心分現在怎麼算（`report_intelligence.py`）

核心分只認**核心自己產生且正確**的答案，分母是全部題目：

| 維度                 | 來源                                                                                                         | 現況                                                                                       |
| -------------------- | ------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------ |
| facts / math / tools | `census` 的 `correct_provenance`（neural/snn/llm）或 `core_control.json` 的 probe（只認 `snn`/`ed3n`/`tok`） | 全 0：census produced=0；probe snn/ed3n/tok 各 0.0（math n=40、knowledge n=15、code n=10） |
| paraphrase           | 硬編碼 0（encoder＋確定性組合不是核心）                                                                      | 0                                                                                          |
| dialogue / boundary  | `dialogue.turn_details` 每題的 `backend` + `passed`，`is_core_backend()` 判定                                | 對話 468/492 等由表層／verifier 產生，核心計 0                                             |

`qwen` 雖在 `is_core_backend()` 的 `CORE_BACKENDS` 裡，但：

- `core_control.json` 的 probe 只讀 `snn`/`ed3n`/`tok`
  三個 key，**沒有 qwen 欄位**；
- 跨回合 Qwen+RMT probe 是獨立報告，不在 `turn_details` 或 `core_control` 的
  `suites` 裡。

因此目前核心分 **0.00/10** 是定義下正確的結果，不是漏接。

## 2. 兩條可能讓核心分動的路（都要人為裁決）

### 路 A：把 Qwen+RMT 做成 core_control 的第四個 producer

- 改 `report_intelligence._core_from_probe()` 認 `qwen`（或新增
  `qwen_rmt`）欄位；
- 用**同一批凍結題目**（math 40／knowledge 15／code 10）直接丟給 `QwenRMTStep`
  量。
- **代價／風險**：
  - 目前 adapter 只會小集合 fact（顏色／城市／水果／工作）與合成代號；拿去答 math/knowledge/code 凍結題很可能全 0
    → 核心分仍 0.00，只是多一個誠實的 0。
  - 等於把「自訂 fact 題」引入正式評測——這是項目歷史上反覆糾正的「自己出題自己答」（`INTELLIGENCE_PASS_CRITERIA`
    的協定等價性警告）。若要走這條，必須用**現成凍結題**、不新增自訂題，且跑前登記。

### 路 B：把跨回合 core 答案做成 dialogue 的 turn_details 臂

- 讓 `probe_native_dialogue` 的某些回合由 `QwenRMTStep` 回答並標
  `backend=qwen`；那些回合若在 `is_core_backend()` 下
  `passed=true`，dialogue 核心分就非零。
- **代價／風險**：
  - 要改對話探針的路由與 provenance 追蹤（較大）；
  - 1096 題標準集裡大多不是「教 fact→問 fact」，core 能答的題很少；真實提升可能只有幾個百分點，且要證明不是表層先答再冒名 core。

## 3. 我的建議（不默默做）

先走**路 A 的誠實版本**：不改門檻、不新增自訂題，把**現成凍結題**直接丟給
`QwenRMTStep`
量一次。如果全 0，核心分維持 0.00，但我們得到一個可重跑的「核心在正式題上也不能答」的證據，把 0.00 從「沒量」升成「量了還是 0」。如果非零，才需要你決定是否把它寫進
`core_control.json` 並改 `_core_from_probe`。

## 4. 路 A 誠實量測已跑（2026-11-29）

`scripts/probe_qwen_core_frozen.py`：用 `load_dataset()` 的**現成凍結題** （math
40／knowledge 15／code 10）與 `score_item()` 的同一評分，只把 producer 換成
`QwenRMTStep`。不新增自訂題、不改門檻、不改對外分數。

| suite     | n   | correct | accuracy |
| --------- | --- | ------- | -------- |
| math      | 40  | 0       | 0.0      |
| knowledge | 15  | 0       | 0.0      |
| code      | 10  | 0       | 0.0      |

**所有答案都是空字串**——不是答錯，是 core 直接 stop。報告記
`core_score_changed=false`、`qwen_core_frozen.json`。

意義：核心分維持
**0.00/10**，但從「沒量」升成「量了還是 0，且連答案都沒產生」。這比把合成 fact
gate 當核心分誠實得多——後者會把自訂題冒充正式能力。

## 5. 一句話

核心分提升不是「改個開關」，是量測定義的人為決定。路 A 已誠實跑完：核心在正式凍結題上
**0/65 且全空**。要讓分數真的動，得先讓核心能對正式題產生非空答案——那是訓練工作，不是評測工作。

## 6. 全空根因診斷（2026-11-29）

`scripts/diagnose_qwen_empty.py` + `scripts/diagnose_mem_ablation.py`：

**(A) 三 arm 對照（15 題 knowledge）**

| arm                          | train 格式 first-EOS | train 格式非空 | bare 格式非空 |
| ---------------------------- | -------------------- | -------------- | ------------- |
| full（QwenRMT + mem + LoRA） | **15/15**            | **0/15**       | 15/15         |
| lora（LoRA，無 mem）         | 0/15                 | 14/15          | 15/15         |
| base（裸 Qwen）              | 0/15                 | 14/15          | 15/15         |

裸 Qwen 用同一 train 格式答得很好（"Plants absorb carbon dioxide…"）→
**不是能力、不是規模、不是 LoRA 蓋掉語言**。

**(B) state 消融（同題、同伴隨格式，單次生成記首 token）**

| state                    | first-EOS | 非空     | 答案品質                                        |
| ------------------------ | --------- | -------- | ----------------------------------------------- |
| real（訓練出的 anchors） | **15/15** | **0/15** | 空                                              |
| zero                     | 0/15      | 15/15    | **字詞湯**（"plant absorb absorb carbonable…"） |
| random                   | 0/15      | 15/15    | 字詞湯                                          |
| none（退回 self.mem）    | **15/15** | **0/15** | 空                                              |

根因：**訓練出的 `mem` anchor 內容**，在 `<|im_start|>…<|im_end|>`
格式下直接觸發 EOS。拿掉 anchor（zero/random）只換來字詞湯——不是正確答案。

**因此**：核心 0/65 的根因已定位，但最小修法（neutral
state）只把「全空」換成「亂答」，核心分仍 0。真正要解決的是「讓 mem
state 對一般題中性、不干擾語言，同時保留 fact 回想能力」——那是訓練目標的設計問題，仍須人為決定，且不能靠改門檻或把合成 fact
gate 冒充核心分。
