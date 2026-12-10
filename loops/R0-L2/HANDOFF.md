# R0-L2 交接（T-W0-A3）

## 状态

- T-W0-A3 已完成：四处 pk 种子去内容哈希 + content_hash 追踪 + 反例测试，详见 `docs/architecture/W0-A3-块身份稳定化.md`。
- 本 loop 为 diagnostic（工程候选），无独立 QA 签署；权威状态在 `docs/v2-tasks/TASKS.yaml`。

## 下游解锁

- `T-W0-A1`（检索等价性闭环）依赖 T-W0-A3 已可启动。关键传递结论：**块身份已稳定（改内容不换 pk），增量漂移根因可归因到社区重算/来源映射，而非 pk 不稳定**。
- `T-W2-D4`（pk 迁移影子双写）依赖 T-W0-A3 稳定 pk，实际迁移由该任务承接。

## 遗留/风险

- `seq` 是枚举序，内容变化导致块数变化时 seq 后移、pk 漂移（「结构稳定」未解决，属 T-W0-A1 范畴）。
- 设计文档 `02-CONTRACTS.md:324`、`11_VECTOR_STORE_AND_HYBRID_RETRIEVAL.md:59` 仍记录旧种子规则，需后续 CR 更新（本任务未改设计文档，避免越界）。
