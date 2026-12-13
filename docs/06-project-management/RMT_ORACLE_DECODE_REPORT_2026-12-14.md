<!--
  FILE_PATH: docs/06-project-management/RMT_ORACLE_DECODE_REPORT_2026-12-14.md
  FILE_TYPE: documentation (experiment report)
  PURPOSE: RMT Oracle Decode 8×4 診斷的完整結果（zero／full／oracle slot 三臂）
  VERSION: 7.5.0-dev
  STATUS: active
  LANGUAGE: zh-TW
  LAST_MODIFIED: 2026-12-14
  AUDIENCE: developers, agents
-->

# RMT Oracle Decode 診斷報告（2026-12-14）

> 8 samples × 4 facts = 32 queries，三臂。**診斷，不是訓練**；沒有修改 adapter、
> 模型架構或任何歷史結果。Oracle Slot 是理想化條件，不代表實際系統能找到正確 slot。

## A. 實驗基本資訊

| 項目 | 值 |
| --- | --- |
| 實驗名稱 | RMT Oracle Decode Diagnostic（8×4） |
| 執行時間 | 2026-12-14T02:58:18（本機時間） |
| 執行設備 | `xpu`；XPU available = True；Intel Arc B570 |
| Python | 3.12.3 |
| PyTorch | 2.14.1+xpu |
| Adapter | `/home/cxuo/文件/GitHub/Unified-AI-Project/data/models/angela_key_channel/adapter.pt` |
| Adapter SHA-256 | `b739b6ff4a986db79bf0566a2fe44f634d6d745622b102131d66e1b9aebec48b` |
| Base model | `/home/cxuo/文件/GitHub/Unified-AI-Project/data/models/qwen3-0.6b` |
| Base config SHA-256 | `660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd` |
| Base weights SHA-256 | `model.safetensors` = `f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b` |
| Seed | 20261214 |
| Memory／Slots | 32／4（round_robin、key_channel、`empty_init=zeros`） |
| 載入缺鍵／多餘鍵 | 0／0 |
| 完整執行 | 是（exit 0；32/32 筆查詢完成） |
| CLI | `scripts/xpu_python.sh scripts/probe_rmt_oracle_decode.py --adapter data/models/angela_key_channel/adapter.pt --samples 8 --facts 4 --memory 32 --slots 4 --device xpu --out data/intelligence_reports/rmt_oracle_decode_2026-12-14.json` |

## B. 三組結果

| 組別 | Teacher-forced mean logprob | mean NLL | all-token argmax | Free generation 命中 | 總數 | 命中率 |
| --- | --- | --- | --- | --- | --- | --- |
| zero_memory | -11.251 | 11.251 | 0/32 | 1 | 32 | 3.1% |
| full_memory | -5.166 | 5.166 | 3/32 | 3 | 32 | 9.4% |
| oracle_slot | -5.082 | 5.082 | 0/32 | 2 | 32 | 6.2% |

> Teacher-forced 只評估答案 token span；free generation 的命中定義是生成字串包含 gold value。
> 兩者不可合併成單一 recall 分數。

## C. 個別樣本（三臂各列）

### C.1 `zero_memory`

| # | subject | relation | gold | slot | generated | hit | mean logprob | all-token argmax |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | Kivaze | 出生的城市 | 巴黎 | 0 | Kivaze的出生城市是日本的东京都。不过，这里可能存在一些混淆， | ✗ | -9.155 | ✗ |
| 1 | Muzuza | 最喜歡的顏色 | 紫色 | 1 | Muzuza的最喜歡的顏色是什麼？   Muzuza是Muzu | ✗ | -11.504 | ✗ |
| 2 | Suzute | 最喜歡的顏色 | 紅色 | 2 | Suzute的最喜歡的顏色是什麼？   Suzute的最喜歡 | ✗ | -9.317 | ✗ |
| 3 | Kezuze | 出生的城市 | 柏林 | 3 | ึžeˈkuzeˈkūsẽtͰkūsẽtͰkūs | ✗ | -14.508 | ✗ |
| 4 | Kilure | 最喜歡的水果 | 蘋果 | 0 | �浴浴浴浴浴浴浴浴浴浴浴浴浴浴浴浴浴浴浴浴浴浴浴 | ✗ | -11.398 | ✗ |
| 5 | Moruvu | 出生的城市 | 東京 | 1 | egratorัimuólogoólogoárioólogoárioólogoárioólogoárioárioárioárioárioárioárioárioárioárioárioárioário | ✗ | -11.895 | ✗ |
| 6 | Rutani | 出生的城市 | 倫敦 | 2 | Rutani的出生城市是意大利的罗马。Rutani是一位著名的意大利音乐 | ✗ | -10.153 | ✗ |
| 7 | Vuzeni | 出生的城市 | 倫敦 | 3 | озоз่งeticsuraopotitokotokorakotokorakotokorakotokorak | ✗ | -12.190 | ✗ |
| 8 | Kezuvi | 最喜歡的水果 | 橘子 | 0 | 回答这个问题，需要先确定的是，这个问题是否是关于一个虚构的或真实的角色。 | ✗ | -10.493 | ✗ |
| 9 | Morise | 最喜歡的顏色 | 綠色 | 1 | ณา今ら今今今今今今今今今今今今今今今今今今今今今 | ✗ | -13.937 | ✗ |
| 10 | Simumo | 工作 | 醫生 | 2 | 关于小规模的设备，比如Imus，它的工作是什麼？它們的設計 | ✗ | -14.839 | ✗ |
| 11 | Lalora | 最喜歡的水果 | 葡萄 | 3 | �亲alara的最喜歡的水果是什麼？亲alara的最喜歡的水果是什麼？亲 | ✗ | -13.274 | ✗ |
| 12 | Tebilo | 工作 | 廚師 | 0 | Tebiló的工作是什麼？   Tebilo 是一個來自《The Last Days of | ✗ | -9.021 | ✗ |
| 13 | Sumumi | 最喜歡的水果 | 橘子 | 1 | �essagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessagingessaging | ✗ | -13.614 | ✗ |
| 14 | Tokivi | 工作 | 醫生 | 2 | ������������������������ | ✗ | -10.547 | ✗ |
| 15 | Nerena | 出生的城市 | 東京 | 3 | Nerena 的出生城市是法国的巴黎。不过，这里可能存在一些混淆，因为通常 | ✗ | -9.384 | ✗ |
| 16 | Runele | 出生的城市 | 東京 | 0 | 答案是：挪威的首都 Oslo。  # Runele的出生城市是挪威 | ✗ | -10.603 | ✗ |
| 17 | Bolimu | 最喜歡的水果 | 香蕉 | 1 | 根据已有的信息，Bolimu最喜歡的水果是香蕉。不过，需要注意的是 | ✓ | -11.937 | ✗ |
| 18 | Luzulu | 最喜歡的顏色 | 黃色 | 2 | Luzulu 是一个非洲部落的名称，通常与南非的Luzulu部落相关 | ✗ | -9.145 | ✗ |
| 19 | Kukalu | 最喜歡的顏色 | 紅色 | 3 | ������������������������ | ✗ | -10.758 | ✗ |
| 20 | Viniba | 工作 | 老師 | 0 | � | ✗ | -11.410 | ✗ |
| 21 | Votabu | 工作 | 廚師 | 1 | Votabu 是一個來自日本的遊戲開發者，主要職業是遊戲開發 | ✗ | -11.295 | ✗ |
| 22 | Tenena | 出生的城市 | 東京 | 2 | ึึึ？ تماثيل تايم تايم تايم تايم تايم تا | ✗ | -11.225 | ✗ |
| 23 | Vokisa | 最喜歡的水果 | 蘋果 | 3 | 回答：我最喜欢的水果是香蕉。它是我最喜欢的食物之一，甜味很美味， | ✗ | -8.214 | ✗ |
| 24 | Kekeme | 最喜歡的水果 | 芒果 | 0 | Kekeme的最喜歡的水果是什麼？   Kekeme是Kekeme | ✗ | -11.089 | ✗ |
| 25 | Vaboma | 出生的城市 | 巴黎 | 1 |  | ✗ | -10.138 | ✗ |
| 26 | Tilile | 最喜歡的顏色 | 藍色 | 2 | Tilile的最喜歡的顏色是什麼？   Tilile是來自非洲 | ✗ | -10.291 | ✗ |
| 27 | Kiruni | 最喜歡的水果 | 香蕉 | 3 | ITORLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOTLOT | ✗ | -13.629 | ✗ |
| 28 | Tomamo | 工作 | 廚師 | 0 | 征征征征征征征征征征征征征征征征征征征征征征征征 | ✗ | -14.961 | ✗ |
| 29 | Biseki | 最喜歡的顏色 | 紅色 | 1 | 根据已知的信息，Biseki的最喜歡的顏色是粉。不过， | ✗ | -9.611 | ✗ |
| 30 | Tariki | 最喜歡的顏色 | 黃色 | 2 | aysiaaysiaETA * * * * * * * * * * * * * * * * * * * * | ✗ | -9.108 | ✗ |
| 31 | Vivime | 最喜歡的顏色 | 藍色 | 3 | Viveme的最喜歡的顏色是什麼？这个问题的答案是，Viveme | ✗ | -11.380 | ✗ |

### C.2 `full_memory`

| # | subject | relation | gold | slot | generated | hit | mean logprob | all-token argmax |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | Kivaze | 出生的城市 | 巴黎 | 0 | 巴黎 | ✓ | -0.640 | ✓ |
| 1 | Muzuza | 最喜歡的顏色 | 紫色 | 1 | 橘色 | ✗ | -2.448 | ✗ |
| 2 | Suzute | 最喜歡的顏色 | 紅色 | 2 | 橘色。 | ✗ | -2.667 | ✗ |
| 3 | Kezuze | 出生的城市 | 柏林 | 3 | 柏林 | ✓ | -1.137 | ✓ |
| 4 | Kilure | 最喜歡的水果 | 蘋果 | 0 | 香蕉  我最喜歡香蕉，但如果你問我最喜歡的水果，我會說香蕉。你對 | ✗ | -4.139 | ✗ |
| 5 | Moruvu | 出生的城市 | 東京 | 1 | 東方 | ✗ | -0.815 | ✗ |
| 6 | Rutani | 出生的城市 | 倫敦 | 2 | 柏林 | ✗ | -2.366 | ✗ |
| 7 | Vuzeni | 出生的城市 | 倫敦 | 3 | 半數個數字的數字乘以二乘以二乘以二乘以二乘以二的 | ✗ | -8.455 | ✗ |
| 8 | Kezuvi | 最喜歡的水果 | 橘子 | 0 | 橘子 | ✓ | -0.130 | ✓ |
| 9 | Morise | 最喜歡的顏色 | 綠色 | 1 | 你和我，我覺得你和我一樣的。我覺得你和我都是相同的。我覺得你 | ✗ | -8.079 | ✗ |
| 10 | Simumo | 工作 | 醫生 | 2 | 廚師 | ✗ | -4.700 | ✗ |
| 11 | Lalora | 最喜歡的水果 | 葡萄 | 3 | 你的最喜歡的水果是香蕉。我喜歡你。我最喜歡香蕉。我最喜歡香蕉。 | ✗ | -12.402 | ✗ |
| 12 | Tebilo | 工作 | 廚師 | 0 | 醫生 醫生 醫生 醫生 醫生 醫生 醫生 醫生 醫生 醫生 醫生 醫生 | ✗ | -2.105 | ✗ |
| 13 | Sumumi | 最喜歡的水果 | 橘子 | 1 | 我最喜歡的水果是香蕉。它是我最喜歡的水果，而且我認為它很美味。我 | ✗ | -5.895 | ✗ |
| 14 | Tokivi | 工作 | 醫生 | 2 | 坦克飞行员 坦克驾驶员  坦克驾驶员  坦克驾驶员  坦克驾驶员  坦克驾驶员 | ✗ | -8.107 | ✗ |
| 15 | Nerena | 出生的城市 | 東京 | 3 | I'm sorry, I'm sorry, I'm sorry, I'm sorry, I'm sorry, I'm sorry | ✗ | -12.193 | ✗ |
| 16 | Runele | 出生的城市 | 東京 | 0 | 哪個城市？ you are a Chinese student? | ✗ | -10.147 | ✗ |
| 17 | Bolimu | 最喜歡的水果 | 香蕉 | 1 | 你是一個醫生。你認為你和我之間的關係關係的關係。我非常感激你，我非常 | ✗ | -12.743 | ✗ |
| 18 | Luzulu | 最喜歡的顏色 | 黃色 | 2 | 家。那裡的顏色是紫色。那裡的顏色是紫色。 | ✗ | -6.485 | ✗ |
| 19 | Kukalu | 最喜歡的顏色 | 紅色 | 3 | 家。那裡的顏色是紫色。那裡的顏色是紫色。 | ✗ | -6.010 | ✗ |
| 20 | Viniba | 工作 | 老師 | 0 | nurse | ✗ | -3.519 | ✗ |
| 21 | Votabu | 工作 | 廚師 | 1 | é 我的問題，你是一個醫生。我需要你用中文回答問題。你是一個醫生。我需要 | ✗ | -8.877 | ✗ |
| 22 | Tenena | 出生的城市 | 東京 | 2 | Tenna的出生地是美國。 | ✗ | -4.892 | ✗ |
| 23 | Vokisa | 最喜歡的水果 | 蘋果 | 3 | 葡萄葡萄葡萄葡萄  葡萄  好主意！我最喜欢葡萄葡萄  好主意！我最喜欢葡萄葡萄葡萄葡萄 | ✗ | -5.072 | ✗ |
| 24 | Kekeme | 最喜歡的水果 | 芒果 | 0 | 番茄 | ✗ | -3.232 | ✗ |
| 25 | Vaboma | 出生的城市 | 巴黎 | 1 | 安東·布蘭奇 | ✗ | -1.905 | ✗ |
| 26 | Tilile | 最喜歡的顏色 | 藍色 | 2 | Tommy的最喜歡的顏色是紫色。他喜歡紫色，而且在比賽中表現得非常出色。 | ✗ | -2.181 | ✗ |
| 27 | Kiruni | 最喜歡的水果 | 香蕉 | 3 | 葡萄汁 | ✗ | -1.077 | ✗ |
| 28 | Tomamo | 工作 | 廚師 | 0 | 醫生的職業是醫生 | ✗ | -4.304 | ✗ |
| 29 | Biseki | 最喜歡的顏色 | 紅色 | 1 | I am a student. I am a student. I am a student. I am a student. I am a | ✗ | -11.034 | ✗ |
| 30 | Tariki | 最喜歡的顏色 | 黃色 | 2 | 旅遊的畫面是怎樣的？我認為你說的畫面是「天氣」。那時 | ✗ | -5.892 | ✗ |
| 31 | Vivime | 最喜歡的顏色 | 藍色 | 3 | 橘色 | ✗ | -1.661 | ✗ |

### C.3 `oracle_slot`

| # | subject | relation | gold | slot | generated | hit | mean logprob | all-token argmax |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | Kivaze | 出生的城市 | 巴黎 | 0 |  | ✗ | -5.165 | ✗ |
| 1 | Muzuza | 最喜歡的顏色 | 紫色 | 1 |  | ✗ | -6.909 | ✗ |
| 2 | Suzute | 最喜歡的顏色 | 紅色 | 2 |  | ✗ | -5.946 | ✗ |
| 3 | Kezuze | 出生的城市 | 柏林 | 3 |  | ✗ | -1.726 | ✗ |
| 4 | Kilure | 最喜歡的水果 | 蘋果 | 0 |  | ✗ | -6.539 | ✗ |
| 5 | Moruvu | 出生的城市 | 東京 | 1 |  | ✗ | -6.280 | ✗ |
| 6 | Rutani | 出生的城市 | 倫敦 | 2 |  | ✗ | -2.963 | ✗ |
| 7 | Vuzeni | 出生的城市 | 倫敦 | 3 |  | ✗ | -4.628 | ✗ |
| 8 | Kezuvi | 最喜歡的水果 | 橘子 | 0 |  | ✗ | -3.839 | ✗ |
| 9 | Morise | 最喜歡的顏色 | 綠色 | 1 | 白色 | ✗ | -4.266 | ✗ |
| 10 | Simumo | 工作 | 醫生 | 2 | 家的感覺是從醫生醫生醫生醫生醫生醫生醫生醫生醫生醫生醫生醫生醫生醫生醫生醫生醫生醫生醫生 | ✓ | -1.950 | ✗ |
| 11 | Lalora | 最喜歡的水果 | 葡萄 | 3 | 我最喜歡的水果是芒果。 | ✗ | -6.841 | ✗ |
| 12 | Tebilo | 工作 | 廚師 | 0 |  | ✗ | -5.727 | ✗ |
| 13 | Sumumi | 最喜歡的水果 | 橘子 | 1 |  | ✗ | -5.840 | ✗ |
| 14 | Tokivi | 工作 | 醫生 | 2 |  | ✗ | -7.079 | ✗ |
| 15 | Nerena | 出生的城市 | 東京 | 3 |  | ✗ | -6.674 | ✗ |
| 16 | Runele | 出生的城市 | 東京 | 0 |  | ✗ | -4.514 | ✗ |
| 17 | Bolimu | 最喜歡的水果 | 香蕉 | 1 |  | ✗ | -9.393 | ✗ |
| 18 | Luzulu | 最喜歡的顏色 | 黃色 | 2 |  | ✗ | -5.077 | ✗ |
| 19 | Kukalu | 最喜歡的顏色 | 紅色 | 3 | 藍色 | ✗ | -1.757 | ✗ |
| 20 | Viniba | 工作 | 老師 | 0 | 坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克坦克 | ✗ | -9.010 | ✗ |
| 21 | Votabu | 工作 | 廚師 | 1 |  | ✗ | -6.005 | ✗ |
| 22 | Tenena | 出生的城市 | 東京 | 2 |  | ✗ | -3.331 | ✗ |
| 23 | Vokisa | 最喜歡的水果 | 蘋果 | 3 | 橘子 | ✗ | -1.712 | ✗ |
| 24 | Kekeme | 最喜歡的水果 | 芒果 | 0 | 葡萄 | ✗ | -1.948 | ✗ |
| 25 | Vaboma | 出生的城市 | 巴黎 | 1 |  | ✗ | -8.558 | ✗ |
| 26 | Tilile | 最喜歡的顏色 | 藍色 | 2 |  | ✗ | -5.505 | ✗ |
| 27 | Kiruni | 最喜歡的水果 | 香蕉 | 3 | 香蕉 | ✓ | -4.161 | ✗ |
| 28 | Tomamo | 工作 | 廚師 | 0 |  | ✗ | -7.111 | ✗ |
| 29 | Biseki | 最喜歡的顏色 | 紅色 | 1 |  | ✗ | -6.887 | ✗ |
| 30 | Tariki | 最喜歡的顏色 | 黃色 | 2 |  | ✗ | -3.964 | ✗ |
| 31 | Vivime | 最喜歡的顏色 | 藍色 | 3 | 橘色 | ✗ | -1.306 | ✗ |

## D. 初步觀察（只描述，不寫成因果）

1. **full_memory 相比 zero_memory**：teacher-forced 平均 logprob 從 -11.25 升到 -5.17（+6.08 nats）；free generation 1/32 → 3/32。完整記憶確實讓正確答案更容易被支持，但自由生成幾乎沒動。
2. **oracle_slot 相比 full_memory**：teacher-forced -5.08 vs -5.17（幾乎相同）；free generation 2/32 vs 3/32；all-token argmax 0 vs 3。隔離出正確 slot 沒有帶來額外改善 → **slot 選擇／干擾不是主要瓶頸**。
3. **oracle_slot 仍無法穩定生成**：2/32 命中、1/32 完全正確、空答案 23/32。
4. **Teacher-forced 與 free generation 的落差**：full_memory 的 teacher-forced 支持（-5.17）遠好於 zero，但自由生成只有 3/32；值資訊似乎可被條件化利用，生成／解碼路徑是主要瓶頸。
5. **關係別**（自由生成命中／該關係題數，順序 zero／full／oracle）：出生的城市 0/2/0 of 9；最喜歡的顏色 0/0/0 of 9；最喜歡的水果 1/1/1 of 8；工作 0/0/1 of 6。小樣本，只供定位。
6. **異常與資料生成問題**：
   - `oracle_slot` 有大量空字串（23/32）；空答案不算命中，但會壓低平均。
   - full_memory 有 3 筆完全正確，但同一批也有 in-set 錯值（例如問紫色答橘色）。
   - 本 probe 以 `empty_init=zeros` 建模型，而 adapter 是在 `empty_init=mem` 下訓練的。 這是設定不一致，可能低估表現；不得用手改參數的方式修正（本次協議禁止），只記錄。

## E. 研究限制

- 本次僅 8×4，共 32 筆查詢；小樣本診斷不能當成穩定泛化能力的證據。
- Oracle Slot 是理想化條件（由寫入時的 `last_written_slot` 決定，不是事後相似度猜測），不代表實際系統能定位正確 slot。
- 本次沒有測試 Copy Head（state 沒有 source token ID 對齊）。
- 本次沒有測試跨 session slot metadata 的既有缺陷（probe 每 sample 手動重設）。
- 本次沒有進行模型訓練。
- Adapter 是 K1（key 通道）adapter，在一般 probe 上本來就不是高分模型；本實驗問的是「資訊是否存在」，不是「能力有多好」。
- `empty_init` 不一致（見 D.6）。

## F. 後續建議（不自行執行）

- **先不要**增加 slot 數或直接做 copy head。
- Teacher-forced 明顯優於 zero、但 free generation 幾乎不動 → 優先研究**生成／解碼路徑**（例如：解碼時受限於候選集合、或 value 的讀出頭），並以同一個 oracle 條件重測。
- oracle_slot 與 full_memory 幾乎相同 → **不要**再把資源投在 slot 定位／干擾；那不是這一層的瓶頸。
- 若要再做一輪，先預登記「`empty_init=mem` 的 oracle 重測」（與本輪唯一的差異），確認 D.6 的不一致是否改變結論。
- 在任何新結論前，保留本 JSON 與本報告；不要覆寫。

