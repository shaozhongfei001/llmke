# R0-L1 证据登记（T-W0-A2 增量可扩展性建模）

## 交付物

| 类型 | 路径 | 说明 |
|---|---|---|
| 决策书 | `docs/architecture/W0-A2-增量可扩展性建模决策书.md` | 三方案 + 外推 + 分片边界 + 增量收益上限 |
| 基准脚本 | `scripts/w0_a2_rebuild_cost_bench.py` | 可复跑分段计时（只读生产快照） |
| 实测证据(GPU) | `loops/R0-L1/evidence/w0_a2_cost_gpu.json` | RTX 3060 分段耗时 |
| 实测证据(CPU) | `loops/R0-L1/evidence/w0_a2_cost_cpu.json` | CPU 分段耗时 |

## 核心实测结论

- kb_1004：3744 块 / 10683 实体 / 15078 三元组 / 图 14427 节点 82324 边。
- `add_synonymy_edges` 全量实体暴力 KNN（O(N²)）是图重建绝对瓶颈：GPU 4.46s / CPU 5.26s，占图重建 95%+。
- 增量(1 新实体) KNN 不省：GPU 4.83s / CPU 5.05s（≈不变）。
- 增量只省 LLM OpenIE 抽取（`add_fact_edges` 增量 0.0005s vs 全量 0.068s）。

## 复跑命令

```bash
SNAP=/home/szf/data/dev/coordination/converge-main/release/data/graph-root/kb_1004/snapshot-20261106215232-210447-g0
/home/szf/data/dev/hipporag-toolenv/bin/python scripts/w0_a2_rebuild_cost_bench.py --snapshot "$SNAP" --device cuda
/home/szf/data/dev/hipporag-toolenv/bin/python scripts/w0_a2_rebuild_cost_bench.py --snapshot "$SNAP" --device cpu
```

## 边界

- 未改引擎代码 / 生产图数据 / 服务；计时脚本只读快照、写 /tmp 后即删。
- LLM 单块 2.76s 为推断（STAGE5.md:86 的 3.5h/4566 doc 换算），本会话 18092 LLM 服务未监听无法复测。
- 本 loop 为 diagnostic（建模/决策书），无独立 QA 签署（architect 产出，非代码实现）。
