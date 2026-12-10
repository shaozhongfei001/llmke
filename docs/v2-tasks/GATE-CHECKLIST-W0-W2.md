# W0~W2 波次收口门禁清单（2026-11-16）

> 定位：tech-lead 在「任务收口 / 波次里程碑 / 全局收口」三个时点逐项核对的**操作级清单**。
> 机器门禁引用 `docs/policies/GATE-CATALOG.yaml` 的精确 argv（`make generate/check`、`framework.regressions` 等）；本清单**不新增可执行门禁**。
> 调度口径：依赖驱动并行，波次（W0/W1/W2）是里程碑参考、**不是冻结开关**。

---

## 0. 通用任务收口门禁（每个 loop 收口必过，缺一不得置 `VERIFIED`）

1. **五步闭环完整**：实现 → 反例（先造失败）→ 真实消费者集成 → 端到端验收 → 修复回归，不允许跳验收。
2. **反例/变异成对**：每个验收断言有「变异前失败 / 修复后通过」证据（`git show HEAD:` 未修复版复跑），变异目录用后即删。
3. **证据非空**：`evidence` 指向真实现场日志（命令 + 输出），非空转描述；结论绑定类型化证据。
4. **三类状态分离**：工程候选通过 / 门禁通过 / 独立 QA 与发布，不混写。
5. **契约纪律**：改了 `contracts/**` 或 `scripts/contract_*.py` → `make generate` + `make check` 全 PASS。
6. **tier=low 抽检**：flash 产出由 tech-lead（Pro）抽检反例与验收命令，防低成本档位引入空转断言。
7. **不删失败、不凑 PASS**：失败先追加日志再更新权威状态；`blocker` 未清空的任务不得标 `VERIFIED`。

---

## 1. Wave 0 里程碑（正确性基座）

- [ ] `T-W0-A2` VERIFIED：决策书含可复跑计时命令 + N=100/1000/4520 外推 + 分片边界。
- [ ] `T-W0-A3` VERIFIED：同文件重投影 pk 集合一致 + 同文异源两来源并存；回归 55 passed。
- [ ] `T-W0-A1a` VERIFIED：离线只读口径「未变更内容排序不回退」。
- [ ] `T-W0-A1b` 保持 `TODO` + `blocker`（G-2 阈值 + 18092/18090 恢复 + 依赖 `T-W1-B2`），**不阻塞后续波次**。

> 收口判据：A-2 / A-3 / A-1a 全 VERIFIED；A-1b 显式挂阻塞登记，不误标、不硬闯。

---

## 2. Wave 1 里程碑（混合检索 + 解析）

- [ ] `T-W1-B2`：kb_9/kb_1004 出 collection，doc 数 / pk 与 ES 一一对应（依赖 embedding 18090，未恢复则挂阻塞）。
- [ ] `T-W1-B1`：`search_type` 同时出现 es+milvus+graph 且同 pk 不重复；反例「串行 append」必须 FAIL。
- [ ] `T-W1-B3`：交叉编码器确定性（同输入同输出）；反例「LLM 打分非确定路径」必须 FAIL。
- [ ] `T-W1-C1`：PDF 四件套含 `document_ir.json`；反例「txt 回落 LibreOffice 老路径 / 无 IR 降级 text-only」。
- [ ] `T-W1-C2`：`table_chunks_*` 与正文对齐、单位/正负号不抹除；snapshot 模式可安全切换。

---

## 3. Wave 2 里程碑（质量 + 治理）

- [ ] `T-W2-A4`：字符重合无语义相关的事实被排除；引用逐条可核验（依赖 LLM，未恢复挂阻塞）。
- [ ] `T-W2-D1`：bin/ 关键脚本 md5 对照，不一致 warn 不 fail。
- [ ] `T-W2-D2`：`INGEST_READ_MODE=snapshot` + `INGEST_READ_KBS` 按库灰度，未知值拒绝。
- [ ] `T-W2-D3`：探针校验 `graph_api` 内容，内容不符判不健康。
- [ ] `T-W2-D4`：影子双写 + 别名原子切换后旧发布可读、引用可回指（依赖 `T-W0-A3`）。
- [ ] `T-W2-D5~D10`：P6-BACKLOG 7 项「变异前失败 / 修复后通过」成对；D-6/D-8/D-9 先 CR（integration-agent）。
- [ ] `T-W2-C3`：product-owner 裁决纳入与否；未纳入记「本轮不启动」。

---

## 4. 全局收口门禁（最终交付）

- [ ] 依赖链闭合：所有 `depends_on` 命中项 VERIFIED，无悬空引用。
- [ ] 机器门禁复跑：`make generate` / `make check` / `framework.regressions` 全 PASS（argv 见 `GATE-CATALOG.yaml`）。
- [ ] 独立 QA：`qa-owner` 在受保护环境复跑 + 签署；实现 principal ≠ QA principal。
- [ ] 三类状态分离记录：工程候选 / 门禁通过 / 独立 QA 与发布。
- [ ] 生产发布授权：另等 Owner，清单通过**不自动放行**生产。

---

## 5. 阻塞登记口径（区分「任务阻塞」与「波次冻结」）

- **单一任务遇外部阻塞**：该任务保留 `TODO` + 写 `blocker`，其余无依赖任务继续并行。
- **禁止**：因某个任务阻塞而冻结整波 / 整个流水线（依赖驱动并行原则）。
- **全局阻塞**（G-4 独立 QA principal/公钥、G-2 放行阈值）：汇总上报 Owner 裁定，不硬闯、不自签。
