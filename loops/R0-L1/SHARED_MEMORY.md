# R0-L1 共享记忆（T-W0-A2）

## 事实锚点

- kb_1004 快照：`/home/szf/data/dev/coordination/converge-main/release/data/graph-root/kb_1004/snapshot-20261106215232-210447-g0`
- 规模：3744 块 / 10683 实体 / 15078 三元组 / 图 14427 节点 82324 边 / embedding 1024 维。
- hipporag 环境：`/home/szf/data/dev/hipporag-toolenv/bin/python`（py3.11 + torch2.5.1+cu124 + hipporag 2.0.0a4）。
- 结论：增量只省 LLM 抽取，不省 `add_synonymy_edges` 全量实体暴力 KNN（O(N²)，占图重建 95%+，增量 1 新实体不省）。

## 判断（待裁定）

- 三方案优先级：短期 C（显式限额）/ 中期 B（分片重建）/ 长期 A（真增量边级 upsert）。
- 分片边界：单分片实体 ≤ 11 万 / 块数 ≤ 3.8 万（增量图重建 ≤ 10 min 预算）。

## 下游

- T-W0-A3（块身份稳定化）依赖本结论：真增量依赖稳定 pk。
