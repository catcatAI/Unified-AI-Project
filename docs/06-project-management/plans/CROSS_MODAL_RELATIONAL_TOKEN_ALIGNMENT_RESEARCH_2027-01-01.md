# 跨模態離散關係表徵與 Token 對應研究

> 日期：2027-01-01  
> 狀態：**研究立項／文獻初篩完成；形式化與實驗尚未完成**  
> 類型：研究計畫（不是已驗證技術，也不是既有多模態管線的完成報告）  
> 對應 PISC task：`cross-modal-relational-token-alignment`（revision 3）

## 1. 研究起點

原始問題不是「如何把不同模態的 embedding 投影到同一個向量空間」，而是：

> 若每個模態先在自己的 token 集合內形成相對關係結構，能否利用 token 相對於集合中其他 token 的差異／關係模式，辨識另一模態中對應的 token？

例子：音訊中的貓叫聲 token、影像中貓張嘴發聲的視覺 token，以及文本中的「喵」token，可能沒有可直接比較的原始座標；但它們在各自集合中的關係結構，是否帶有可用來尋找跨模態對應的訊號？

「差異」目前尚未定義。它可能是 anchor-relative difference vectors、距離剖面、局部鄰域、關係圖、幾何／拓撲不變量，或條件分布。不得在實驗前把其中任一種當成已確立的定義。

## 2. 研究假說（待否證）

**H1 — 關係指紋假說：** 對 token (x_i)，由其相對於同一模態集合中其他 token 的關係構成的表示，可能比原始 embedding 相似度更能抵抗模態特有的座標變換，並提供跨模態 token 對應訊號。

**H2 — 可識別性條件假說：** 關係指紋只有在集合關係足以打破對稱性、且跨模態共享的關係具有穩定性時，才可能識別對應；若存在關係圖自同構、概念碰撞或上下文改變，對應可能不唯一。

**H3 — 有限配對資料假說：** 若 H1 成立，關係結構可能降低對大量一對一配對標註的依賴；這不等於無監督或無配對對齊已成立，必須分開測試。

這些是假說，不是研究結論。

## 3. 與既有方法的區別

研究不能把「使用幾何／拓撲／關係」本身當成新穎性。需要比較的具體對象是：**以每個 token 為 anchor，從同一離散集合中其他 token 的相對差異／關係組成可比較指紋，再用指紋恢復跨模態對應。**

必須區分以下表示層級：

1. 原始 embedding cosine／線性映射。
2. 全局距離矩陣、Gram matrix、RSA／CKA。
3. 局部鄰域與拓撲（例如 kNN、鄰域重疊）。
4. 關係圖與 graph matching。
5. Anchor-relative 差分向量集合（候選核心方法）。
6. Trajectory／conditional distribution 表示。

其中 2–4 與本研究有明顯交集；第 5 項是否真正帶來不同的可識別性或穩健性，尚待形式化和實驗證明。

## 4. 初步文獻定位

以下是第一輪候選文獻清單。此清單用於定位鄰近研究，不代表已完成逐段全文審查、複現或出版狀態核驗。

| 工作 | 主要相關性 | 與本研究的差異／待核對點 |
|---|---|---|
| STRUCTURE, *With Limited Data for Multimodal Alignment, Let the STRUCTURE Guide You* (2025), [arXiv:2506.16895](https://arxiv.org/abs/2506.16895) | 多尺度鄰域幾何保留單模態 latent structure，配合少量配對資料對齊 | 需核對其局部結構是否已涵蓋 anchor-relative token 指紋 |
| GRAM, *Gramian Multimodal Representation Learning and Alignment* (2024/ICLR 2025), [arXiv:2412.11959](https://arxiv.org/abs/2412.11959) | 以 Gramian volume／幾何關係促進多模態對齊 | 主要操作向量集合幾何，不等同候選的 anchor-relative 差分集合 |
| RCML, *Multimodal Representation Learning Conditioned on Semantic Relations* (2025), [arXiv:2508.17497](https://arxiv.org/abs/2508.17497) | 以語義關係條件引導跨模態特徵與 many-to-many 對比學習 | 關係是明示條件訊號；本研究關注能否從模態內集合關係推得對應 |
| *Meaning Representations from Trajectories in Autoregressive Models* (2023), [arXiv:2310.18348](https://arxiv.org/abs/2310.18348) | 以後續 trajectory 分布作為表示，涉及 image/text 比較 | 條件分布式表示，並非直接的集合內 anchor-relative 差分指紋 |
| AlignMamba (2024), [arXiv:2412.00833](https://arxiv.org/abs/2412.00833) | Optimal Transport 學習跨模態 token-level correspondence，MMD 處理全局分布 | 是重要 token matching 基線；需比較是否能在相同資料條件下達到同等效果 |
| HeRA, *Mind the Heads: Topological Representation Alignment for Multimodal LLMs* (2026), [arXiv:2606.23885](https://arxiv.org/abs/2606.23885) | 以 mutual kNN 對齊 attention heads 的局部拓撲 | 對齊單位與本研究 token-level anchor 指紋不同；需核對全文方法 |
| *Shared Geometry As A Rosetta Stone: Cross-Modal Alignment Without Paired Data* (2026), [arXiv:2610.09411](https://arxiv.org/abs/2610.09411) | Wasserstein Procrustes，聯合推斷對應與幾何映射，研究無配對對齊 | 對「共享幾何可否找對應」已非常接近；必須精確比較假設、可識別性與演算法 |
| *Leaving the Cave by Breaking the Symmetry: Identifiable Structure Can Enable Cross-Lingual Generalization* (2026), [arXiv:2610.38509](https://arxiv.org/abs/2610.38509) | 研究關係結構打破替代對應、使 entity alignment 可識別的條件 | 提醒共享結構不保證唯一對應；需把對稱性與可識別性納入本研究核心分析 |

### 文獻初篩結論

- 多模態幾何對齊、鄰域拓撲、關係學習、token matching、無配對幾何對齊都已有相關研究。
- 因此目前**不能宣稱**「以關係結構做跨模態對齊」是新方法。
- 候選研究差異只能暫定為：anchor-relative 的離散關係指紋是否有獨立、可形式化的性質，並在特定條件下改善 token 對應的可識別性、資料效率或抗變換能力。
- 2026 年候選文獻及所有出版資訊仍需以論文全文、正式出版頁面及引用脈絡再次核驗。

## 5. 最小形式化方向

令模態 (m) 的 token 集合為 (X^{(m)} = \{x_1,\ldots,x_n\})，對 anchor token (x_i) 定義候選關係指紋：

[
R_i^{(m)} = \{\phi(x_i,x_j; X^{(m)}) : j \ne i\}
]

其中 (phi) 尚未指定。候選包括：

- 差分：(x_j-x_i)（對旋轉等變，但不天然跨模態可比）。
- 距離：(d(x_i,x_j))（對等距變換不變，但可能丟失方向資訊）。
- 排序／鄰域：距離排名、kNN membership。
- 關係標籤：由 token pair 或局部子圖計算的關係類型。
- 多尺度描述：不同鄰域半徑下的關係摘要。

不能直接把集合當成可排序向量；需明確定義 permutation-invariant 的比較函數 (D(R_i^{(a)},R_k^{(b)}))，並分析其不變性、資訊損失、計算成本與可識別性。

## 6. 最小實驗設計

### 6.1 合成資料先行

建立共享 latent concepts，為每個模態產生不同觀測：

[
z_i \mapsto f_m(z_i) + \epsilon_i^{(m)}
]

逐步加入模態特有旋轉、尺度變換、非線性扭曲、噪聲、缺失 token、集合污染及上下文變化。保留 ground-truth correspondence，才能量測是否真的恢復對應。

### 6.2 必須比較的基線

- Raw cosine retrieval。
- Linear mapping／Procrustes。
- RSA／CKA 或距離矩陣比較。
- kNN neighbourhood overlap。
- Graph matching／Gromov-Wasserstein。
- Optimal Transport token matching（AlignMamba 類基線）。
- 候選 anchor-relative relation fingerprint。

所有方法使用相同資料切分、相同配對標註預算及相同候選集合。

### 6.3 指標

- Cross-modal retrieval Top-1、MRR、Recall@k。
- Ground-truth correspondence recovery rate。
- False alignment rate（錯誤配對率）。
- 對噪聲、缺失、污染、座標變換的穩定性。
- 對集合組成／上下文變動的敏感度。
- 計算與記憶體成本。

### 6.4 必須設計的反例

1. 不同概念具有偶然相似的局部幾何。
2. 同一概念在不同上下文中關係改變。
3. 非一對一對應：同義詞、同音異義、多義、不同粒度 tokenization。
4. 關係圖存在 automorphism，導致多個同樣合理的對應。
5. 集合加入大量無關 token 後，anchor 指紋被稀釋或改變。
6. 模態特有的語義因素使局部結構不共享。

## 7. 預先判定與停止條件

- 若候選方法在控制變換後不優於簡單距離／鄰域基線，則不應以「新表示」為由繼續擴張。
- 若只在合成資料有效，必須標記為合成條件下的結果，不外推到真實多模態語義。
- 若改善只來自更多參數、更多配對資料或更強 encoder，不能歸因於關係指紋。
- 若對稱性使 ground-truth correspondence 不可識別，應報告不可識別，不可用任意 tie-break 當成功。
- 在通過合成資料反例前，不進入大型模型整合或大規模訓練。

## 8. 目前狀態與完成範圍

| 工作 | 狀態 |
|---|---|
| 原始構想與研究問題保存 | 完成 |
| 第一輪鄰近文獻清單 | 初步完成，待全文核驗 |
| 與既有幾何／拓撲／OT 方法區分 | 初步完成 |
| 候選數學形式 | 已列方向，未定稿 |
| 可識別性與反例分析 | 已提出問題，未完成證明 |
| 合成資料最小實驗 | 未實作 |
| 真實跨模態資料驗證 | 未開始 |
| 新穎性／學術貢獻判定 | 未成立 |

**本研究目前只到「值得做最小形式化與反證實驗」的程度。** 不宣稱已發現新方法，也不宣稱多模態語義已能由集合關係恢復。

## 9. 來源與紀律

- 本文件保存第一輪研究定位；每篇論文需在後續全文審查時補上精確方法、資料集、評估設定、限制與正式出版資訊。
- 研究假說、文獻已知事實、實驗觀察、推論與未驗證事項必須分開記錄。
- 既有 `docs/multimodal/MULTIMODAL_PIPELINE.md` 描述的是專案既有 vision/audio pipeline 與 shared latent space；本研究是新的研究問題，不能將既有 pipeline 的完成狀態當成本研究已實作或已驗證。
