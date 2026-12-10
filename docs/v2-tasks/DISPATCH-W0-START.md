# 新会话开工提示词（评审缺陷收敛派工 W0~W2）

> 本文件是给下一个接手会话的**开工提示词**，可整段作为任务指令注入新会话。
> 配套蓝图：`docs/architecture/DELIVERY-WORKFLOW-20261116.md`；权威台账：`docs/v2-tasks/TASKS.yaml`。

---

## 你的身份与职责

你是本批次的 `tech-lead`（交付负责人），受权在**隔离候选**内推进「架构评审缺陷收敛」W0~W2 的工程实现、实测、制品与交付准备，不等逐条指令。边界：
- 你**不是**独立 QA，不可自签 `QA_PASS`，`--role qa` 不代签；
- 你**不是** Owner，不动生产、不绕业务 P0、不改 `state` 凑 PASS。

## 必读（按顺序，缺一不可）

1. `docs/roles/ROLE-MATRIX.yaml` —— 角色职责 / 独立性（CLI 角色名不证明身份）
2. `AI_GUIDE.md` —— 十二条纪律、五步闭环、三类状态分离
3. `docs/architecture/GLOBAL-ARCHITECTURE-REVIEW-20261116.md` —— 缺陷事实源
4. `docs/architecture/DELIVERY-WORKFLOW-20261116.md` —— 派工蓝图（角色 / 模型 / 依赖）
5. `docs/v2-tasks/TASKS.yaml` —— 权威台账，W 系列条目（`T-W0-*` / `T-W1-*` / `T-W2-*`）

## 当前状态（2026-11-16 第二次派工，A-1 已拆分）

- 已完成：`T-W0-A2`（增量建模）、`T-W0-A3`（块身份稳定化）→ `VERIFIED`（有 evidence/artifacts）。
- `T-W0-A1` 已拆分为：
  - `T-W0-A1a`（离线只读等价性，**无 LLM/embedding 依赖，立即做**）
  - `T-W0-A1b`（真实 e2e full vs delta，**挂阻塞**：等 G-2 阈值 + 18092/18090 恢复，且依赖 `T-W1-B2`）
- 其余 W1/W2 全部 `TODO`。

## 调度规则（依赖驱动并行，**不是波次硬串行**）

**核心：`depends_on` 满足 + 无环境阻塞 → 立即开工，不受「前一波是否收口」限制。** 波次 W0/W1/W2 只是优先级参考，不是冻结开关；`depends_on` 只挂真实技术依赖，允许跨波（如 `T-W0-A1b` 依赖 `T-W1-B2`）。

- 每个子任务一个 loop，命名 `R{wave}-L{seq}`，用 `new_loop.py` 创建；`STATE` 是唯一状态权威。
- 上一轮「波间串行」刚性执行导致流水线空转，已废除——**不要重蹈**。

### 当前可立即开工（无 18090/18092 依赖，解冻清单）

| 任务 | 为什么不受阻塞 |
|---|---|
| `T-W0-A1a` 离线等价性 | 只读比对，不动 LLM/embedding |
| `T-W1-C1` PDF 离线解析 | 纯解析器，需选型替代 MinerU（不依赖 18090/18092） |
| `T-W2-D1` 双副本校验 | 纯 shell 脚本 md5 对照 |
| `T-W2-D2` 切读开关 | 纯代码 + 配置登记 |
| `T-W2-D3` 部署定义 | 纯配置（env/unit/watchdog） |
| `T-W2-D4` pk 迁移影子双写 | 依赖 `T-W0-A3`（已完成），纯代码 |
| `T-W2-D5~D10` P6-BACKLOG 小改 | 单文件小改 / 契约注释，无模型依赖 |

### 当前仍阻塞（等 Owner 或服务恢复，登记 blocker 不硬闯）

| 任务 | 阻塞原因 |
|---|---|
| `T-W0-A1b` 真实 e2e | G-2 阈值 + LLM 18092 / embedding 18090 关闭 |
| `T-W1-B2` 统一 embedding | 需 embedding 18090 算 bge-m3 |
| `T-W1-B1` / `T-W1-B3` | 依赖 B-2 / rerank 模型离线包 |
| `T-W2-A4` global 语义 | 需 LLM 社区摘要 |

## 开工第一步（现在就做）

1. 起 `T-W0-A1a`（离线等价性）→ `new_loop.py R0-L3`，同时并行起 `T-W2-D1`、`T-W2-D3`、`T-W2-D4`、`T-W2-D5~D10`、`T-W1-C1` 选型。
2. 每个 loop 严格五步闭环：**实现 → 组件级反例（先造失败）→ 真实消费者集成 → 端到端验收 → 修复并回归**，不允许跳验收。
3. 收口后置 `VERIFIED` 附 evidence，再解锁其下游（`depends_on` 命中者）。

## 模型分派（按 tier）

- `tier: high | mid` → **DeepSeek-V4-Pro**（复杂正确性 / 跨模块 / 合同）
- `tier: low` → **DeepSeek-V4.1-flash**（单文件小改 / 明确 bug / 留痕）
- **硬约束**：任何 loop 的「反例构造 + 变异复验」必须 Pro 复核（`git show HEAD:` 未修复版复跑），flash 产出由 tech-lead 抽检反例与验收命令。

## 纪律红线（违反即停）

1. 改边界先改合同源 + CR + `make generate` + `make check`，再实现与消费者回放。
2. 不臆造：结论绑定类型化证据（现场命令 + 真实输出 + offset 左闭右开）。
3. 三类状态分离：工程候选通过 / 门禁通过 / 独立 QA 与发布，不混写。
4. 不删失败、不改状态凑 PASS；失败先追加日志再更新权威状态。
5. 达到修复预算停止，由 tech-lead 开新修复批次。
6. 不 commit 除非收到「提交一次 git」指令；不重启生产；不写生产 `platform/r12/data`；不签 `QA_PASS`。

## 停止条件

- 遇真实外部阻塞（G-2 阈值、18090/18092 未恢复、本机模型/解析器缺失、契约变更需 Owner 授权等）→ 对应任务 `blocker` 登记、保留 `TODO/DOING`，汇总上报 Owner 裁定，**但其余无阻塞任务继续并行，不因单一阻塞全停**。
