# W0-A1a 离线检索等价性（只读口径）

> 任务：`T-W0-A1a`（Review B-4 第一段，离线部分），loop `R0-L3`，owner=product-owner。
> 日期：2026-11-16。
> 纪律：不触碰 18090（embedding）/ 18092（LLM）服务；只做只读比对 + 代码级确定性分析。

---

## 0. 结论

「未变更内容排序不回退」的**前提**（排序因子确定性）已成立，实测证据如下：

| 排序因子 | 确定性来源 | 验证 |
|---|---|---|
| 块身份 `pk` | T-W0-A3：纯结构种子 `chunk\|index\|file_id\|seq`（去内容哈希） | 复跑 PASS（见 §2） |
| `sources.json` 映射 | `delta_build._write_sources` 按 `text → idx` 映射，逐字节确定 | 代码级（§1.2） |
| `community.json` 标签传播 | `community.build_communities` 排序遍历 + 字典序最小标签 | 复跑 PASS（见 §2） |
| 图结构 | `add_fact_edges`/`add_synonymy_edges` 对相同输入确定（KNN 暴力精确，非随机 ANN） | 代码级（§1.3） |

**因此**：对「未变更内容」，其排序因子（pk / 来源映射 / 社区归属）在增量重建前后**不变**，排序不回退的**充分前提**成立。**真实 full vs delta 检索对照（top1 0.667 漂移的复现与根除）属 T-W0-A1b**，依赖 LLM/embedding 服务恢复。

---

## 1. 排序因子确定性（代码级，事实）

### 1.1 块身份 pk（T-W0-A3 已落地）

`rag_projection/projection.py:_chunk_pk` 种子 = `chunk|index_lower|file_id|seq`（**不含内容哈希**）。同一 `file_id` + 同一 `seq` 永远同 pk，改内容不换 id。这是「未变更内容排序不回退」的**根**：排序键不随内容哈希漂移。

### 1.2 sources.json 映射

`delta_build._write_sources`（`delta_build.py:90-111`）：按 `_text_to_idx(engine)` 得到 `text → idx`，对每个 live 条目 append 到对应 idx 下，`json.dump(indent=1)` 落盘。输入相同 → 输出逐字节相同（`test_delta_build_l9.py::test_d1_write_sources_byte_identical_to_default_build` 已对拍）。未变更内容 → 其 `idx` 不变 → 引用可回指。

### 1.3 community 标签传播

`community.build_communities`（`community.py:61-101`）：
- `nodes = sorted(...)`（第 69 行）—— 遍历顺序确定；
- `for nb in sorted(neighbours)`（第 79 行）—— 邻居遍历确定；
- `best = max(sorted(counts), key=...)`（第 81 行）—— 平票取字典序最小标签；
- 社区编号 `sorted(groups.items(), key=...)`（第 94 行）—— 编号确定。

确定性是显式设计（`community.py:63-67` 注释「社区编号会进报告与后续引用，随机结果无法复现」）。

### 1.4 图结构

`add_synonymy_edges` 的 `retrieve_knn`（`embed_utils.py:6-94`）是**暴力精确 KNN**（`torch.mm` + `torch.topk`），不是近似 ANN、无随机采样；`add_fact_edges` 遍历三元组无随机。相同输入 → 相同图结构。

---

## 2. 只读验证（本会话实测）

命令（不触碰 18090/18092，纯进程内函数复跑）：

```
PYTHONPATH=services/rag-alg/index_data_service python - <<'EOF'
from graph_engine_adapter.community import build_communities
# 构造 200 条合成断言，复跑两次对比
...
EOF
```

结果：

| 验证项 | 结果 |
|---|---|
| `build_communities` 复跑两次签名一致（确定性） | PASS |
| `_chunk_pk` 同 (index,file_id,seq) 同 pk | PASS |
| `_chunk_pk` 内容无关（改内容不换 pk） | PASS |
| `_chunk_pk` 同文异源（不同 file_id）不同 pk | PASS |

---

## 3. 与 T-W0-A1b 的边界

- **本任务（A-1a）**：证明排序因子（pk / sources / community / 图结构）对未变更内容确定 → 「排序不回退」的前提成立。**不跑真实检索**（图检索的 query NER 需要 LLM、dense 需要 embedding，均属 18092/18090）。
- **T-W0-A1b（真实 e2e，阻塞）**：固定 50 条 query，full vs delta 构建后真实检索对照，复现并根除 `top1 0.667 / ordered 0.5 / jaccard 0.75` 漂移；判定 `stability` 达标。依赖 G-2 阈值 + LLM/embedding 恢复 + `T-W1-B2`（dense 路统一 embedding）。

---

## 4. 事实 / 推断边界

- **事实**：§1 的确定性来自代码逐行（file:line）；§2 的验证来自本会话真实复跑输出。
- **推断**：「排序因子确定 → 排序不回退」是逻辑推断。真实检索还有 PPR 数值稳定性（`damping=0.5` 固定）、embedding 数值精度（float32）等潜在非确定源，需 T-W0-A1b 真实对照证实。
- 本任务**未跑真实检索、未触碰模型服务、未改生产数据**。

## 5. 交付物

- 本证据：`docs/architecture/W0-A1a-离线检索等价性.md`
- 依赖：`docs/architecture/W0-A3-块身份稳定化.md`（T-W0-A3）
