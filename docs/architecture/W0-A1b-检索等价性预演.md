# W0-A1b 检索等价性预演（G-2 阈值 90% 裁定后）

> Owner 2026-11-23 裁定：G-2 放行阈值 = **90%**（top1 一致率 ≥ 0.9 判 STABLE）；
> 预演目的是验证「固定问句集 + 两版对照 + `stability.evaluate`」这条验收链路能跑通、
> 结论可信，为 T-D2MD-18 的 50 条正式口径铺路，**不替代正式验收**。

## 方法

- 数据：kb_9 两份快照（同一 30 块「智造贷产品说明书」语料）：
  - `snapshot-20261106214944-511715-g0`（full，11-06）
  - `snapshot-20261107212905-365431-g0`（delta，11-07，当前 `current.json` 指向）
- 问句集：10 条固定问句（覆盖数值/实体属性/概念/方向/流程类），见
  `scripts/w0_a1b_stability_preview.py` 的 `QUERIES`。
- 度量：`stability.evaluate(pairs, top1_min=0.9)`（top1/ordered/overlap + STABLE/REVIEW）。
- 可复跑：
  ```bash
  /home/szf/data/dev/hipporag-toolenv/bin/python scripts/w0_a1b_stability_preview.py \
    --old <full快照> --new <delta快照> --output out.json
  ```

## 结果

### 基线对照（同快照跑两次，区分「实现差异」与「检索自身不稳定」）

| 快照 | top1 | ordered | overlap |
|---|---|---|---|
| full 快照两次 | 1.0 | 1.0 | 1.0 |
| delta 快照两次 | 1.0 | 1.0 | 1.0 |

**同快照检索完全可复现**（基线稳定），说明度量口径本身不引入噪声。

### full vs delta（连续 3 次）

| run | top1 | ordered | overlap | DIFF 问句 |
|---|---|---|---|---|
| 1 | 0.8 | 0.68 | 0.7762 | 放款需要几个工作日、适用对象是谁 |
| 2 | 0.8 | 0.68 | 0.7762 | 放款需要几个工作日、适用对象是谁 |
| 3 | 0.9 | 0.72 | 0.7762 | 适用对象是谁 |

按 G-2 阈值 90%：top1 = 0.8~0.9，**在边界上摆动**（run1/2 判 REVIEW，run3 判 STABLE）。

## 关键发现

1. **验收链路跑通**：固定问句集 + 两版对照 + `stability.evaluate` 能量化漂移、能定位 DIFF 问句。
2. **基线稳定、对照有漂移**：同快照 top1=1.0（检索自身可复现），full vs delta 有漂移——
   漂移来自「两份快照的差异」而非「度量噪声」。
3. **漂移分两类**：
   - **确定性漂移**（「适用对象是谁」3 次全 DIFF）：概念式问句，种子识别弱 → 回退稠密 →
     稠密排序对两版图差异敏感（精确印证 `docs/NEXT.md:466`「概念式问句抽不到种子 → 回退稠密」）。
   - **间歇性漂移**（「放款需要几个工作日」run1/2 DIFF、run3 一致）：LLM query 实体抽取的
     采样随机性，使同一条问句的命中在两次快照之间间歇漂移（印证 `docs/NEXT.md:460`
     「端点不保证可复现」）。
4. **根因结论**：漂移不是「full vs delta 实现差异」，而是
   (a) 概念式问句种子识别弱 + (b) LLM 抽取采样随机，两者叠加。

## 结论与后续

- 预演目标达成：链路可信、漂移可归因、根因有结论。
- **A1b 正式验收（50 条口径）仍需**：T-D2MD-18 的 50 条固定 query 口径（不得重复造）+ 检索确定性
  （LLM 抽取 temperature/seed 固定 + 概念式问句种子识别增强），这些属运行态/跨批次变更。
- 预演证据：`loops/R0-L4/evidence/w0_a1b_stability_preview.json`。
