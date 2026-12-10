# 缺陷收敛交付工作流（架构师派工提示词）

> 角色：全局架构师（编排视角，本文件是**派工提示词**，交给编排系统/子智能体执行）。
> 输入：`docs/architecture/GLOBAL-ARCHITECTURE-REVIEW-20261116.md` §4/§5 + `docs/v2-tasks/P6-BACKLOG.md` + `docs/design/unified-documents-v2/IMPLEMENTATION-QUEUE-V2.md` 未关闭项。
> 对齐：`docs/roles/ROLE-MATRIX.yaml`（角色/职责/独立性）、`AI_GUIDE.md`（十二条纪律、五步闭环、三类状态分离）、`loops/` 与 `loop_guard.py`（loop engineering）。
> 本文件不改变任何授权/验收权语义：CLI 角色名不证明身份；独立 QA 不与实现同 principal；工程候选 ≠ 门禁通过 ≠ 独立 QA 签署。

---

## 0. 使用方式（编排系统读这段）

1. 按 §4 依赖图，自 Wave 0 起逐波、波内可并行的子任务并行派发。
2. 每个子任务 = 一个 loop：由 `tech-lead` 用 `new_loop.py <loop_id>` 起，实例化对应角色的子智能体，注入 §5 的派工卡片提示词 + §3 分配的模型。
3. 每个 loop 严格五步闭环，缺一不得写 DONE；状态只写进 `TASKS.yaml` 权威台账，`STATE` 是唯一权威。
4. 三类状态分开记录：工程候选通过 / 正式门禁通过 / 独立 QA 与发布。
5. 波末由 `tech-lead` 收口：依赖链闭合、门禁复跑、blocker 收敛，再进入下一波。

---

## 1. 缺陷全集（三来源合并、去重、编号）

> 编号 `W{wave}-{seq}` 用于派工卡片；括号内为评审/P6-BACKLOG 出处。

### A 组：架构级正确性 / 可扩展性（P0）
| 编号 | 缺陷 | 出处 |
|---|---|---|
| A-1 | 增量路径检索等价性未验证、已有排序漂移证据 | Review B-4 |
| A-2 | 图增量本质「增量抽取 + 全量重建图」，O(全库) 不可扩展 | Review B-1 |
| A-3 | 块身份 = 文本哈希，改内容换 id、同文异源合并 | Review B-2 |
| A-4 | global 用 bigram 字符重合度筛选事实，无语义 | Review B-3 |

### B 组：混合检索落地（P1）
| 编号 | 缺陷 | 出处 |
|---|---|---|
| B-1 | 三路 RRF 融合未接主查询路径（dense 空转 + 串行 append） | Review C-1 |
| B-2 | 统一 embedding 未到 Milvus（ES 无 dense、Milvus 无 collection） | Review C-2 |
| B-3 | rerank 用 LLM 打分 + 阈值写死 0.001 | Review C-3 |

### C 组：解析落地（P1）
| 编号 | 缺陷 | 出处 |
|---|---|---|
| C-1 | PDF 依赖 MinerU，本机 `magic_pdf` 不可用 | Review A-3 |
| C-2 | 表格语义（表头路径/单位/脚注）与表格通道投影未补齐 | Review A-4 |
| C-3 | 图片 VLM 理解（可选增强） | Review A-5 |

### D 组：治理与遗留（P2）
| 编号 | 缺陷 | 出处 |
|---|---|---|
| D-1 | 部署脚本双副本无一致性校验 | Review D-1 / P6-BACKLOG #7 |
| D-2 | 标准 snapshot 切读开关（INGEST_READ_MODE/KBS）未实现 | Review D-2 |
| D-3 | 部署定义缺失（kb-ingest.env、18096 unit/watchdog） | Review D-3 / P6-BACKLOG 附录A |
| D-4 | pk 迁移（换解析器 pk 全变）影子双写方案未完成 | Review D-4 |
| D-5 | `/health` 与闭包两处读取 env（P6-BACKLOG #1） | P6-BACKLOG |
| D-6 | 契约 §2.2 三项响应字段未实现（P6-BACKLOG #2） | P6-BACKLOG |
| D-7 | `documents` vs `remaining` 计数口径易误读（P6-BACKLOG #3） | P6-BACKLOG |
| D-8 | `GRAPH_API_UNREACHABLE` 双路径双码（P6-BACKLOG #4） | P6-BACKLOG |
| D-9 | `GRAPH_API_UNREACHABLE` vs `GRAPH_UNREACHABLE` 命名不一致（P6-BACKLOG #5） | P6-BACKLOG |
| D-10 | `POLICY_INVALID` HTTP 码依赖参数来源（P6-BACKLOG #6） | P6-BACKLOG |

---

## 2. 角色矩阵（对齐 ROLE-MATRIX，附模型）

| 角色 | 职责（本工作流内） | 默认模型 | 独立性约束 |
|---|---|---|---|
| **architect（架构师）** | 全局规划、依赖编排、方案裁定、评审 | DeepSeek-V4-Pro | 不写实现、不代签 QA |
| **tech-lead** | 切片规划、派工、异常修复预算、台账/门禁收口 | DeepSeek-V4-Pro | 不改证据凑 PASS、不绕业务 P0 |
| **algorithm-owner** | 图/检索/ContextBuilder 实现（A/B 组主体） | DeepSeek-V4-Pro | 不静默混代 |
| **python-engineer** | Python 适配、纯算法测试、机械修复 | flash（低）→ Pro（高） | 不回写业务状态 |
| **integration-agent** | 契约、共享模型、生成/兼容对照、CR | DeepSeek-V4-Pro | 不手改 generated |
| **data-owner** | DDL/字段语义/迁移（D-4、B-2 schema） | DeepSeek-V4-Pro | 不从 CSV 推 DDL |
| **security-owner** | 撤权/可见域/授权校验（涉 A/B 过滤） | DeepSeek-V4-Pro | 不事后过滤代隔离 |
| **product-owner** | 检索等价性 gold 标注、阈值裁定（A-1、B-3） | DeepSeek-V4-Pro | 不看结果改阈值 |
| **qa-owner** | 独立复跑 + 签名（波末） | DeepSeek-V4-Pro | **不可与实现同 principal** |

> 子智能体实例化时，模型由 §3 难度档覆盖上述默认值；角色是职责、principal 是身份，二者分离。

---

## 3. 模型资源分配策略（难度分级标准）

| 档位 | 判据 | 模型 | 典型任务 |
|---|---|---|---|
| **高** | 跨模块接线 / 正确性·一致性证明 / 增量·等价性 / 合同变更 / 多文件上下文推理 / 需要失败根因分析 | **DeepSeek-V4-Pro** | A-1、A-2、A-3、B-1、B-2、D-4 |
| **中** | 单模块实现 + 明确验收 / 有既有测试模式可循 / 少量文件 | **DeepSeek-V4-Pro**（机械子步骤可用 flash 辅） | A-4、B-3、C-1、C-2 |
| **低** | 单文件小改动 / 明确 bug（有现成反例）/ 证据·台账·留痕 | **DeepSeek-V4.1-flash** | D-5~D-10、D-1、证据整理 |

**调度原则**：高/中档用 Pro 保证质量；低档集中用 flash 控制成本；任一 loop 的「验收反例构造 + 变异复验」必须 Pro 复核（防止断言空转），这是成本换正确性的底线，不降级。

---

## 4. 依赖图与波次（Wave）

```
Wave 0（正确性基座，P0，串行为主）
  A-2（增量可扩展性建模，产决策）
    → A-3（块身份稳定化，是 A-1 前提）
      → A-1（检索等价性闭环：固定 query full vs delta 对照 + 根因回归）

Wave 1（混合检索 + 解析，P1，可并行）
  B-1（三路 RRF 融合）   ┐
  B-2（统一 embedding）   ├─ 并行（B-2 完成后 B-1 才有 dense 可融合）
  B-3（rerank）          ┘
  C-1（PDF 离线解析）  ∥ 并行
  C-2（表格语义投影）  ∥ 并行（依赖 B-2 的 embedding 口径）

Wave 2（质量 + 治理，P2，可并行）
  A-4（global 语义） ∥ 并行
  D-1..D-4（治理）   ∥ 并行（D-4 依赖 A-3 的稳定 pk 结论）
  D-5..D-10（P6-BACKLOG 收敛，多为单文件小改，flash 批量并行）
  C-3（图片 VLM，可选，产品决定是否纳入）

依赖硬约束：
- A-1 依赖 A-3（块身份稳定后才能断言等价性不漂移）。
- B-1 依赖 B-2（dense 路有统一向量可召回）。
- D-4 依赖 A-3（稳定 pk 是影子双写的前置）。
- 所有涉及合同变更的项，先改合同源 + CR，再 generate/check（纪律 1/2）。
```

---

## 5. 派工卡片（每张 = 一个 loop 的子智能体提示词）

> 卡片字段：目标 / 难度·模型 / 角色 / 依赖 / 五步闭环要点 / 验收判据 / 失败下一步。编排系统按此注入子智能体。

### W0-A-2 增量可扩展性建模
- **目标**：量化「增量抽取 + 全量重建图」在 kb_1004 规模（4520 doc）的成本，产「真增量（边级 upsert）/ 分片重建 / 维持现状并显式限额」三方案决策。
- **难度·模型**：高 · DeepSeek-V4-Pro
- **角色**：architect 主导，algorithm-owner 提供图重建成本实测。
- **依赖**：无（可先于 A-3）。
- **五步闭环**：实现（成本拆解脚本 + 基准点）→ 反例（构造"增量 1 文件仍全量图重建"的计时证据）→ 集成（接 `rebuild_delta` 实测 add_fact_edges/add_synonymy_edges 耗时）→ 验收（给出 N=100/1000/4520 外推 + 分片边界）→ 回归（决策文档入 `docs/architecture/`）。
- **验收**：输出方案决策书，含可复跑计时命令与「增量收益上限」结论；不得外推小样本（对齐 `08_CAPACITY` 纪律）。
- **失败下一步**：成本拆解粒度不够 → 补分段计时（`metrics.py` 无 build 分段 → 先补），不拿端到端总时长冒充图重建时长。

### W0-A-3 块身份稳定化
- **目标**：块身份与内容哈希分离（改内容不换 id），同文异源走多来源映射而非合并。
- **难度·模型**：高 · DeepSeek-V4-Pro
- **角色**：algorithm-owner 实现，integration-agent 核对契约，data-owner 定迁移。
- **依赖**：A-2 结论（是否仍维持 HippoRAG，决定改适配层还是改引擎）。
- **五步闭环**：实现（稳定 pk 种子去内容依赖 + `sources.json` 1:N 保留）→ 反例（同一内容两次写入 → 断言两个来源都保留、pk 不变）→ 集成（`engine_hipporag` 与 `rag_projection` 全链路）→ 验收（改造前后 pk 集合稳定、引用可回指）→ 回归。
- **验收**：改动前后「同一文件重投影 pk 完全一致」+「同文异源两来源并存」；合同 HR-01/02 不破坏。
- **失败下一步**：pk 种子若仍含文本哈希 → 改用 `(index,file_id,seq)` 纯结构种子，迁移动 `data-owner`。

### W0-A-1 检索等价性闭环
- **目标**：固定 50 条 query，full vs delta 构建后的召回/排序可量化一致，并定位漂移根因。
- **难度·模型**：高 · DeepSeek-V4-Pro
- **角色**：product-owner 定 gold/阈值，algorithm-owner 实现对照，qa-owner 独立复跑。
- **依赖**：A-3（块身份稳定后，漂移根因才可控）。
- **五步闭环**：实现（等价性对照工具 + 50 条固定 query）→ 反例（先复现 top1 0.667 / ordered 0.5 / jaccard 0.75 的三条 DIFF）→ 集成（接 `d10_eval` / `stability` 度量）→ 验收（增量后未变更内容的排序不回退）→ 回归。
- **验收**：`stability.py` 的 top1/ordered/overlap 达标且漂移根因有结论；否则 DELTA 不放量。
- **失败下一步**：漂移仍在 → 回查 A-3 是否彻底、社区重算是否扰动未变块；不得以「样本小」掩盖。

### W1-B-2 统一 embedding 到 Milvus
- **目标**：RAG chunk 的 bge-m3（1024）只算一次写 Milvus `kb_<name>`，与 ES `_id` 同 pk。
- **难度·模型**：高 · DeepSeek-V4-Pro
- **角色**：algorithm-owner 实现，data-owner 定 collection schema，integration-agent 核对合同。
- **依赖**：无（可最先）。
- **五步闭环**：实现（embedding 回灌链路）→ 反例（pk 不匹配必须 FAIL）→ 集成（`consume_for_kb` 接真实 Milvus）→ 验收（kb_9/kb_1004 出 collection，doc 数/pk 与 ES 一一对应）→ 回归。
- **验收**：`retrieval_milvus` 对 kb_9/kb_1004 返回非空；对齐合同 HR-03/04。
- **失败下一步**：schema 外字段被 Milvus 静默丢 → 同源校验移到写前，不依赖 Milvus 存溯源字段。

### W1-B-1 三路 RRF 融合接入主路径
- **目标**：dense + lexical + graph 真并行，`merged.py` RRF by pk（k=60）接入 `api.py` 主查询。
- **难度·模型**：高 · DeepSeek-V4-Pro
- **角色**：algorithm-owner 实现，integration-agent 接线。
- **依赖**：B-2。
- **五步闭环**：实现（三路并行 + RRF）→ 反例（同 pk 重复 / 串行 append 必须 FAIL）→ 集成（主查询路径）→ 验收（`search_type` 同时出现 es+milvus+graph、同 pk 不重复）→ 回归。
- **验收**：对齐 `11_VECTOR_STORE_AND_HYBRID_RETRIEVAL.md` §3.4 与 HR-05/06/07。
- **失败下一步**：图路返回 chunk 而非 fact 的映射错位 → 回查 `sources.json` 回指。

### W1-B-3 rerank 交叉编码器 + 相对阈值
- **目标**：bge-reranker 类本地交叉编码器为主，阈值改相对（top×0.3）。
- **难度·模型**：中 · DeepSeek-V4-Pro（可选 flash 做阈值常量替换）
- **角色**：algorithm-owner。
- **依赖**：B-1。
- **五步闭环**：实现 → 反例（LLM 打分非确定 → 交叉编码器确定性断言）→ 集成 → 验收 → 回归。
- **验收**：离线环境零 LLM 依赖完成 rerank；同输入同输出。
- **失败下一步**：模型缺失 → 选型评估 bge-reranker-v2-m3 离线包。

### W1-C-1 PDF 离线解析
- **目标**：替换/修复不可用的 MinerU，产出 PDF 四件套（含 `document_ir.json`）。
- **难度·模型**：中 · DeepSeek-V4-Pro
- **角色**：python-engineer 实现，integration-agent 接 doc2md。
- **依赖**：无。
- **五步闭环**：实现（PDF 解析器接入 + IR 产出）→ 反例（无 IR 不伪造 ParseArtifact）→ 集成（doc2md 四步 CLI）→ 验收（4 类格式含 PDF 各出四件套）→ 回归。
- **验收**：PDF 真实文件走完整链路，`document_ir.json` 通过校验；对齐 VL1-02 的反例（txt 不回落老路径）。
- **失败下一步**：区分「解析器未出 IR」vs「平台未取到」，不降级为 text-only。

### W1-C-2 表格语义投影
- **目标**：TableSemantics（表头路径/单位/脚注）+ 表格通道投影补齐。
- **难度·模型**：中 · DeepSeek-V4-Pro
- **角色**：algorithm-owner + python-engineer。
- **依赖**：B-2（embedding 口径）。
- **五步闭环**：实现 → 反例（缺表格通道 → snapshot 模式拒绝切换）→ 集成 → 验收（`table_chunks_*` 与正文对齐、单位/正负号不抹除）→ 回归。
- **验收**：`IMPLEMENTATION-QUEUE-V2.md:105-106` 的「表格通道未补齐前 snapshot 不得切换」解除。
- **失败下一步**：正负号/范围/总额被归一 → 回查序列化是否只拼数据行。

### W2-A-4 global 语义升级
- **目标**：bigram → 语义检索或 LLM 社区摘要，提升 global 答案质量。
- **难度·模型**：中 · DeepSeek-V4-Pro
- **角色**：algorithm-owner。
- **依赖**：无（独立）。
- **五步闭环**：实现 → 反例（字符重合但无语义相关的事实必须被排除）→ 集成 → 验收 → 回归。
- **验收**：`/v2/graph/global` 相关社区召回准确率提升、引用仍逐条可核验。
- **失败下一步**：不得以「返回 NOT_READY」长期顶替（HR-10）。

### W2-D-1..D-4（治理，可并行）
- **D-1 双副本校验**：flash。`up.sh verify`/`r12ctl doctor` 加 bin/ 关键脚本 md5 对照（warn 不 fail）。
- **D-2 切读开关**：Pro。实现 `INGEST_READ_MODE=snapshot` + `INGEST_READ_KBS` 按库灰度，登记 `RUNTIME-SWITCHES.yaml`。
- **D-3 部署定义**：flash。kb-ingest.env + 18096 unit/watchdog（探针校验内容，对齐 P6-BACKLOG 附录A）。
- **D-4 pk 迁移**：Pro。影子双写 + 别名原子切换（依赖 A-3 稳定 pk）。
- 各按五步闭环；验收见各自出处；失败下一步不删证据。

### W2-D-5..D-10（P6-BACKLOG 收敛，flash 批量并行）
- 每项单文件/单处小改，均有现成反例与证据；用 **DeepSeek-V4.1-flash** 实现，Pro 复核反例。
- D-5 `/health` 读绑定值；D-6 §2.2 三字段；D-7 口径注释；D-8/D-9 错误码语义/别名；D-10 注释与断言方向。
- **共性验收**：每项「变异前失败/修复后通过」成对证据；D-6/D-8/D-9 涉及契约/错误码须先 CR（integration-agent 介入）。

### W2-C-3 图片 VLM（可选，product-owner 决定纳入与否）
- 中 · Pro；纳入才派发，不纳入则 C-3 记「本轮不启动」。

---

## 6. loop engineering 落地规范（每条必须遵守）

1. **起 loop**：`tech-lead` 用 `new_loop.py <loop_id>`（建议 `R0-L*` / `R1-L*` / `R2-L*`，不冲突现有 P 系列，最终名以 TL 为准）；写 `LOOP.yaml`/`STATE`/`FAILURES`。
2. **五步闭环**：实现 → 组件级反例（**先造失败**）→ 真实消费者集成 → 端到端验收 → 修复并回归；不允许跳到验收。
3. **反例与变异**：每个验收断言须有「变异体 FAIL」证据（`git show HEAD:` 未修复版复跑），防止断言空转；变异目录用后即删。
4. **门禁**：经 `coordination/qa-run.sh`（固定 venv + `MAKEFLAGS`），不用 `|| true`、不打印 PASS 代替断言；日志写仓外避免自引用。
5. **台账**：状态只写 `TASKS.yaml`；三类状态分离（工程候选 / 门禁 / 独立 QA）；不删失败、不改状态凑 PASS。
6. **契约纪律**：任何改边界先改合同源 + CR + `make generate` + `make check`，再实现与消费者回放。
7. **独立 QA**：波末 `qa-owner` 在受保护环境复跑并签署；`--role qa` 不代签；实现 principal ≠ QA principal。
8. **模型调度复核**：低档（flash）子任务产出由 `tech-lead` 用 Pro 抽检反例与验收命令，防止低成本档位引入空转断言。

---

## 7. 全局验收与收口

- **Wave 0 收口**：A-2 决策书 + A-3 稳定 pk + A-1 等价性达标 → 增量方案才可放量。
- **Wave 1 收口**：混合检索三路并行 + 解析四格式闭环 → `IMPLEMENTATION-QUEUE-V2.md` VL1/VL3 相关判据解锁。
- **Wave 2 收口**：P6-BACKLOG 清零 + 治理收口 + global 质量达标。
- **全程红线**：原业务 P0 保持真实状态；L1–L4 进入/合入/发布门槛、独立 QA、生产发布授权不变；不把工程候选当门禁通过。

---

## 8. 事实/推断边界

- 缺陷清单与角色矩阵均来自已引用的真实文件；「A-1 依赖 A-3」「B-1 依赖 B-2」「D-4 依赖 A-3」的依赖关系为架构判断，可被 Owner/TL 调整。
- 模型档位分配为调度建议，不改变各子任务的质量验收判据；任何档位的产出都须过同一验收。
