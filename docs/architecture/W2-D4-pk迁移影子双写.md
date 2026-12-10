# W2-D4 pk 迁移影子双写

> 任务：`T-W2-D4`（Review D-4），loop `R2-L5`，owner=data-owner。
> 日期：2026-11-16。
> 依赖：`T-W0-A3`（稳定 pk，已完成）。
> 纪律：影子双写不碰线上命名空间；切换原子；回滚可逆；实际迁移需生产授权。

---

## 0. 结论

pk 迁移（T-W0-A3 改种子后所有 pk 变）所需的基础设施**已全部就绪**，本任务把它们组合成可执行的迁移流程并逐项对账：

| 组件 | 实现位置 | 状态 |
|---|---|---|
| 影子双写（写侧前缀） | `index_writer.DEFAULT_INDEX_PREFIX="v2cand_"`（不碰线上索引名） | 已就绪 |
| 切读开关（读侧） | `projection_read.INGEST_READ_MODE=snapshot` + `INGEST_READ_KBS` 按库灰度 | 已就绪（T-W2-D2） |
| 图指针 CAS + 回滚 | `rebuild._cas_write_pointer` + `_promote.previous` | 已就绪 |
| 稳定 pk | `projection._chunk_pk` 纯结构种子（不含内容哈希） | 已就绪（T-W0-A3） |

迁移 = 把上述组件按 `P-a 影子双写 → P-b required_checks → P-c 原子切读 → P-d 回滚` 串起来，全程**不原地覆盖旧命名空间**。

---

## 1. 迁移流程（对齐 `00-DESIGN.md` §10.2）

### P-a 影子双写

- 新链路（doc2md → 投影 → `index_writer.build`）用新 pk 写入影子命名空间：
  - ES：`v2cand_<kb>`、`v2cand_table_chunks_<kb>`（`index_writer._target_name`，默认前缀 `v2cand_`）；
  - Milvus：`v2cand_kb_<name>`（新 collection，bge-m3 1024 维）；
  - 图：18094 新快照代次（同一 `<root>/<kb>`，`_cas_write_pointer` 原子提升）。
- 旧命名空间（`kb_9` / `kb_9_table_chunks` / 旧图快照）**只读保留**，不删。

### P-b required_checks

全量重建完成后跑门禁：
- 三路 pk 对齐（ES `_id` == Milvus `pk` == 图 `source.pk`，HR-01）；
- 影子 metadata 键集齐全（`source` / `parsed_text_ref` / `n_rows` / `n_cols`，`test_p2_l8_shadow_namespace.py` 已钉）；
- 基线 query 不回退（复用 T-D2MD-18 的 50 条口径，G-2 阈值，见 T-W0-A1b）。

### P-c 原子切读

- 读侧：`INGEST_READ_MODE=snapshot` + `INGEST_READ_KBS=<kb>`（T-W2-D2 按库灰度），检索切到影子名；
- 图侧：图指针已由 `rebuild` 的 CAS 提升到新快照；图召回 `kb` 仍用**原库名**（`projection_read.original_kb`，防止把影子名当库名导致静默空召回）。

### P-d 回滚

- 读侧切回 `legacy`；
- 图指针回退到 `previous` 快照（`_promote.previous` 字段）；
- 旧命名空间 N 天只读后清理（破坏性，另等 Owner 授权）。

---

## 2. 验收口径（对齐 T-W2-D4）

- **切换后旧发布可读**：切到 snapshot 后，旧命名空间（`kb_9`）仍可被 legacy 模式读到（影子是**新增**不是**覆盖**）。
- **引用可回指**：图命中带回的新 pk 能经 `sources.json` 回指到 `file_id + locator`（`_write_sources` 按 idx 映射，T-W0-A3 的 pk 稳定性保证不悬空）。

---

## 3. 边界与待授权

- **实际迁移属运行态变更**：切读（`INGEST_READ_MODE=snapshot`）改的是检索服务环境变量 + 图指针，属生产操作，**需 Owner 授权**；本任务只做离线对账与流程成文，不执行切读。
- **影子双写尚未有真实三路对账**：T-D2MD-17 已做过 STEP2-N 隔离副本 delta 重建（引擎层），但 ES/Milvus 影子命名的**三路 pk 一致**未在真实服务上对账（依赖 18090/18092 恢复 + P6 收口）。
- **`table_summary` 影子未产**（`projection_read.MISSING_CHANNELS`）：写侧 `index_writer` 只产 text/table 两份计划，全量切读前必须补齐，否则表格总结静默空（对齐 T-W2-D2 的已知缺口）。

---

## 4. 事实 / 推断边界

- **事实**：§0 的四项基础设施均为代码既有（file:line + 测试覆盖）。
- **推断**：「组合即迁移」是架构判断；真实三路对账与检索等价性尚未在真实服务实测（依赖 LLM/embedding 服务 + G-2 阈值）。
- **判断**：切读时机、回滚窗口、旧命名空间保留时长，属 Owner 运行裁定，本任务不定。

## 5. 交付物

- 本方案：`docs/architecture/W2-D4-pk迁移影子双写.md`
- 依赖：`docs/architecture/W0-A3-块身份稳定化.md`、`docs/architecture/W0-A1a-离线检索等价性.md`、T-W2-D2（切读开关）
