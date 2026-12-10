# 全局架构评审：doc2md 统一解析 → GraphRAG 图谱构建 → 混合检索召回

> 角色：全局架构师（评审视角，不写实现）。
> 日期：2026-11-16。
> 依据：`docs/design/doc2md-incremental-graphrag/`、`docs/design/unified-documents-v2/` 两套设计包 + `services/rag-alg/index_data_service/` 实现代码（file:line 引用）。
> 纪律：事实 / 推断 / 判断三者分离；不把「设计文档写的东西」当作「已实现的运行态」；所有差距均给证据或明确标注为推断。

---

## 0. 范围与方法

评审三条链路的**架构设计**是否达到最佳、并给出「最佳离线设计」基准与逐项差距：

1. **解析层**：doc2md 统一文档解析 → 标准 IR；
2. **图谱层**：面向分散、复杂关系文档的 GraphRAG 图谱构建（实体/关系抽取、增量、社区）；
3. **检索层**：混合检索与召回（lexical + dense + graph，融合 + 重排 + 引用溯源）。

方法：以两套设计包为主权威（已评审、含诚实边界与自证清单），对照 `graph_engine_adapter/` 实际实现，判断「设计 vs 实现」的成熟度差与架构级缺陷。

---

## 1. 总体结论

**一句话：这是少见的「设计纪律远高于实现完成度」的工程——设计层在诚实地做正确的事（同源、fail-closed、可替换引擎、引用闭环、可复现、不宣称未实现），但实现层有三处架构级缺口未闭合：① 图增量本质是「增量抽取 + 全量重建图」、不可扩展；② 混合检索的三路 RRF 融合与统一 embedding 尚未真正落地；③ 增量路径的「检索等价性」未验证且已有排序漂移证据。另外「离线」语境下，rerank 依赖 LLM 打分而非交叉编码器、PDF 解析依赖本机不可用的 MinerU，是直接的离线可部署性风险。**

评级（分三层，5 分制）：

| 层 | 设计成熟度 | 实现完成度 | 备注 |
|---|---|---|---|
| 解析层（doc2md） | 4.5/5 | 3/5 | 证据基准 + IR + 幂等设计成熟；PDF 与表格语义落地有缺口 |
| 图谱层（GraphRAG） | 4/5 | 3/5 | 可替换引擎 + 诚实增量边界很好；增量不可扩展 + global 语义弱 |
| 检索层（混合检索） | 4/5 | 2/5 | 目标（三路 RRF by pk + 相对阈值）正确；融合/统一向量基本未落地 |

---

## 2. 现状架构事实（三层，压缩）

### 2.1 解析层

- **统一标准输入 = doc2md 产物**：三件套 `parsed_text.md`（不可变证据字符基准）/ `parsed_metadata.json` / `parse_manifest.json` + `document_ir.json`（document-ir/1.0，13 顶层键、8 类 block、6 类 content_ref、确定性 `document_uid`）+ `assets`（`06_STANDARD_INPUT_AND_GRAPH_ENGINE.md:28-43`、`01_UNIFIED_DESIGN_V2.md:71-82`）。
- **平台封装 `ParseArtifact`** = 不可变清单 + SHA256 + `read_set_digest` + `parser_profile/adapter_version`，不复制正文（`06...:84-90`）。
- **幂等键 = `read_set_digest`（产物摘要）**，不是源文件哈希；`generated_at` 复现问题已处理（`v2_ingest_doc2md.py:61-106`、`kb_pipeline.py:171-187`）。
- 解析器治理：doc2md 入口可复用 DeepDoc / MinerU / MarkItDown / 原生 Office / OCR/VLM，产出同一合同（`01_UNIFIED_DESIGN_V2.md:69`）。

### 2.2 图谱层

- **选型 HippoRAG 2.0.0a4 为首个图检索引擎**，经 `GraphEnginePort` 隔离（可替换引擎；平台持身份/权限/断言/来源，引擎持内部索引）（`06...:8-10,92-103`）。
- **构建**：OpenIE 抽取三元组 → 实体-实体无向图（相似边，非业务关系）→ PPR 检索（`engine_hipporag.py:114-247`；PPR 在第三方 hipporag 包内）。
- **增量**：`rebuild_delta` = `copytree(上一快照)` + `apply_delta(按文本差集：删旧块 + 只对新块抽取)` + `_promote`；**图结构仍全量重建**（`engine_hipporag.py:76-101`、`rebuild.py:248-294`）。
- **断言层**：平台权威业务事实（方向/单位/生效期/可见范围），与引擎算法图分离（`assertions.py:1-58`）。
- **社区/报告**：确定性标签传播（`community.py:61-101`）+ `global_report` 逐条带来源、`bigram` 重合度筛选、非空转引用校验（`global_report.py:91-121,150-215`）。

### 2.3 检索层

- **目标**（`11_VECTOR_STORE_AND_HYBRID_RETRIEVAL.md`）：三路并行（Milvus dense + ES lexical + graph）→ RRF by `pk`（k=60）→ rerank 相对阈值；统一 pk 身份（废除 `chunk-<md5>`）；统一 embedding bge-m3（1024）。
- **实现现状**：`api.py /v2/graph/query` 是**图检索单路**（`engine_hipporag.retrieve` 内部分叉 graph/dense），`retrieval_shim` 只做形状转换转发（`retrieval_shim.py:435-459`）；`merged.py`(RRF)/`merged_rerank.py`(LLM 打分) 是「跨可见范围」场景专用，**未接入主查询路径**；dense/lexical 融合仍在 legacy 检索服务。
- **引用溯源闭环**：build 写 `sources.json` → 查询映射回来源 → `answer.verify_citations` 逐字核验（`api.py:317-331,592-598`、`answer.py:138-166`）。

---

## 3. 最佳离线设计基准

以下为业界可复现的最佳实践，按三层给出（「离线」= 无外网 API、LLM/embedding 本地化、成本可控、结果确定可复现）。

### 3.1 解析层

- 单一解析入口，多格式适配器（PDF 布局感知 MinerU/Docling，Office MarkItDown/原生）；产出**不可变正文 + 结构化 IR + 精确 span 证据坐标**。
- **内容寻址 + 幂等**（产物摘要为键，重复解析零副作用）。
- 表格结构化（表头路径/单位/脚注）、图片 VLM 理解作为**可选增强伴随物**，不污染原始 IR。
- 离线：解析器与模型全本地化。

### 3.2 图谱层

- **图引擎端口抽象**（可替换），平台持身份/来源/权限/断言，引擎持私有索引。
- 抽取：本地 LLM 三元组抽取（或开放 KG）。
- 构建增量：**优先真增量（边级 upsert，O(变更)）**；若引擎不支持，则「增量抽取 + 全量重建图」并**显式标注 + 规模分片**，不把 O(全库) 当增量。
- **块身份稳定**：身份与内容哈希分离（改内容不换 id）；同文异源用多来源映射而非合并。
- 社区/报告：独立能力，**LLM 社区摘要（Microsoft GraphRAG Leiden + map-reduce）或语义检索**，而非纯字符重合度。
- 检索：实体链接 + PPR 个性化 + 事实重排。

### 3.3 检索层

- 多路召回：lexical(BM25) + dense(统一 embedding 本地模型) + graph，**三路真正并行**。
- 融合：RRF **by 稳定 pk**（身份稳定、跨尺度可比）。
- rerank：**交叉编码器（bge-reranker 类，本地、确定、快）**为主；LLM rerank 仅可选增强。
- 引用溯源：候选→来源映射 + 逐字核验 + 失效拒绝。
- 过滤：权限/生效期/可见域，fail-closed/fail-open 按风险定方向。
- 检索等价性：增量构建前后，**固定 query 的召回/排序必须可量化校验**（这是增量的价值前提）。

---

## 4. 逐项差距与缺陷对比

### A. 解析层

| # | 维度 | 本项目现状 | 最佳设计 | 差距/缺陷 | 严重度 |
|---|---|---|---|---|---|
| A-1 | 证据基准 | `parsed_text.md` 不可变 + content_ref 精确 span | 同 | ✅ 达标（业界领先） | — |
| A-2 | 幂等 | `read_set_digest` 产物摘要 | 同 | ✅ 达标 | — |
| A-3 | PDF 解析 | 依赖 MinerU(`magic_pdf`)；**本机实测 import 失败 → PDF 无法重建四件套**（STEP2 会话证据） | 离线本地化 PDF 解析器 | ❌ **离线可部署性缺口**：PDF 是金融文档主力，当前不可用 | 高 |
| A-4 | 表格语义 | `TableSemantics`(表头路径/单位/脚注) 为**增强候选**；表格通道投影**未补齐**（`00-DESIGN.md:112`、`IMPLEMENTATION-QUEUE-V2.md:105-106` 明令「未补齐前 snapshot 不得切换」） | 表格结构化落地 | ❌ 表格是金融问答关键载体，语义未落地使切读被卡 | 高 |
| A-5 | 图片 VLM | `ImageUnderstanding` 候选，未落地 | 可选增强伴随物 | ⚠️ 可后置，非阻塞 | 低 |

### B. 图谱层

| # | 维度 | 本项目现状 | 最佳设计 | 差距/缺陷 | 严重度 |
|---|---|---|---|---|---|
| B-1 | **增量本质** | 「增量抽取 + **全量重建图**」：`add_fact_edges` 全量遍历 + `add_synonymy_edges` 全量 KNN（`engine_hipporag.py:82-84` 自认） | 真增量（边级 upsert，O(变更)）或规模分片 | ❌ **最核心可扩展性缺陷**：kb_1004 4520 doc 全量约 3.5h（`00-DESIGN.md:42`），增量只省 LLM 抽取、不省图结构重建；图越大越慢 | 高 |
| B-2 | 块身份 | `chunk-<md5(text)>`：同文异源合并、改内容=删旧+加新、引用靠 `sources.json` 1:N 兜底 | 身份与内容哈希分离、多来源映射 | ⚠️ 身份不稳定，导致 B-4 的等价性问题 | 中 |
| B-3 | 社区/global 语义 | 标签传播（确定性）+ **bigram 字符重合度**筛选事实、只逐条拼装不做综合（`06...:138-139` 自认） | LLM 社区摘要 / 语义检索 | ❌ **global 答案质量弱**：bigram 无语义，会把无关但字符重合的事实拼进来；相对 GraphRAG map-reduce 差距明显 | 中 |
| B-4 | **检索等价性** | 设计自认「增量路径可能改变未变更内容排序，top1 0.667 / ordered 0.5 / jaccard 0.75，3 条 DIFF，原因待查」（`00-DESIGN.md:447`） | 增量前后召回/排序可量化一致 | ❌ **增量正确性缺陷**：增量重建会漂移检索结果，动摇增量方案的价值前提；T-D2MD-18 的 50 条 query 对照未做 | 高 |
| B-5 | 引擎可替换 | `GraphEnginePort` 抽象 + 不存 native id | 同 | ✅ 达标 | — |

### C. 检索层

| # | 维度 | 本项目现状 | 最佳设计 | 差距/缺陷 | 严重度 |
|---|---|---|---|---|---|
| C-1 | **三路融合** | 目标「并行 RRF by pk」；**现状 dense 空转 + BM25 + graph 串行 append（score=None）**（`11...:25-32`）；`merged.py` 未接主查询路径 | 三路真并行 + RRF by pk | ❌ **融合未落地**：混合检索的核心价值未实现 | 高 |
| C-2 | 统一 embedding | 目标 Milvus `kb_<name>` bge-m3；**现状 ES 无 dense_vector、Milvus 无 kb_9/kb_1004、HippoRAG 私有 parquet** | 统一本地 embedding 写 Milvus | ❌ dense 检索未平台统一 | 高 |
| C-3 | rerank | 目标相对阈值；现状写死 0.001；`merged_rerank` 用 **LLM 打分** | 交叉编码器（本地/确定/快）+ LLM 可选 | ❌ ① 阈值未落地 ② LLM rerank 在**离线**场景成本高、非确定；交叉编码器更优 | 中 |
| C-4 | 引用溯源 | `sources.json` + 逐字核验 + 失效拒绝 | 同 | ✅ 达标（业界领先） | — |
| C-5 | 过滤 | fence 代次 + 生效期/可见域，fail-closed/open 分向 | 同 | ✅ 达标 | — |

### D. 跨层工程/治理

| # | 维度 | 现状 | 缺陷 | 严重度 |
|---|---|---|---|---|
| D-1 | 双副本漂移 | 发布树/运行树 `graph_engine_adapter/api.py` md5 不同；`bin/` 双副本无校验（P6-BACKLOG #7） | 「代码合入 ≠ 线上生效」反复发生 | 中 |
| D-2 | 切读开关 | `INGEST_READ_MODE/INGEST_READ_KBS` 标准 snapshot 切读**未实现**，靠「改 env + 重启」 | 与设计承诺的按库灰度不符 | 中 |
| D-3 | 部署定义 | `kb-ingest.env` 缺失、18096 无正式 unit/watchdog | 摄取服务不可自愈（窗口内靠手动拉起） | 中 |
| D-4 | pk 迁移 | 换解析器 pk 全变，需影子双写 + 别名原子切换 | 重工程，未完成；是「彻底抛弃 12340」的隐藏成本 | 中 |

---

## 5. 严重度排序与改进优先级

按「正确性 > 可扩展性 > 质量 > 治理」排序：

1. **B-4 检索等价性（P0）**：增量是核心卖点，但增量会漂移排序。先闭环 T-D2MD-18 的 50 条固定 query full vs delta 召回/排序对照，找出漂移根因（推断：块身份不稳定 + 增量只重算部分导致 `sources.json`/社区重算与未变块交互）。**这是放量前必须证明的**。
2. **B-1 增量可扩展性（P0）**：显式建模「全量重建图」的成本，评估 kb_1004 规模下 DELTA 的实际收益；若不可接受，评估真增量图引擎（NebulaGraph 边级 upsert）或按 kb 分片重建。至少要把 O(全库图重建) 从「诚实标注」推进到「规模化方案」。
3. **C-1 + C-2 混合检索落地（P1）**：把 `merged.py` 的 RRF 接入主查询路径、统一 embedding 到 Milvus，兑现「三路并行 by pk」。这是「混合检索」名实相符的前提。
4. **A-3 + A-4 解析落地（P1）**：PDF 离线解析器（替代不可用的 MinerU 或修其离线部署）、表格语义投影补齐。否则金融文档（PDF/表格）无法进入新链路。
5. **B-3 global 语义（P2）**：bigram → 语义检索或 LLM 社区摘要，提升 global 答案质量（离线用本地 LLM）。
6. **C-3 rerank（P2）**：相对阈值 + 交叉编码器，降低离线 LLM 依赖与非确定性。
7. **D 系列治理（P2）**：双副本校验、切读开关、部署定义、pk 迁移，逐个收口。

---

## 6. 事实 / 推断 / 判断边界

- **事实**：§2 全部有 file:line 或设计文档出处；§4 的「现状」列均来自设计文档或本会话实测（如 A-3 MinerU 不可用、D-1 md5 不同）。
- **推断**：B-4 的「漂移根因 = 块身份不稳定 + 增量部分重算」为推断，需实验证实；B-1 的「kb_1004 规模不可接受」为基于设计文档 3.5h 数据的推断，未在本会话实测。
- **判断**：§1 评级与 §5 优先级是架构判断，可被 Owner/独立评审推翻。
- 本评审**未改动任何代码/数据/服务**，不承诺性能数字、不宣称未验证的等价性。
