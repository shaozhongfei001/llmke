# LLMKE + doc2md 工作区迁移操作手册（WSL2 Ubuntu）

> 目标读者：**CodeBuddy（AI 助手）**。本手册给 CodeBuddy 在目标系统（Windows WSL2 的 Ubuntu）上执行迁移与重建用。
> 源系统：Linux，工作区根 `S=/home/szf/data/dev`。
> 目标系统：Windows WSL2 Ubuntu，建议工作区根 `T=/home/<user>/data/dev`（放在 WSL 内部，不要放 `/mnt/c`，否则文件 IO 慢且权限易错）。

---

## 0. 迁移总览（先读这一段）

整个工作区约 110G，但**只有约 25G 需要真正搬运**。按「能不能用 git / wheelhouse 重建」分为三类：

| 类别 | 内容 | 迁移方式 | 大小 |
|---|---|---|---|
| A 源码 | llmke、doc2md | **git clone**（已 push 到 GitHub） | 不搬运 |
| B 模型 | bge/qwen/llama.cpp/mineru 权重 | **打包搬运**（离线不可下载） | ~16G |
| C 依赖 | 各 venv 的 wheelhouse | **打包搬运**（离线 pip install 用） | ~5G |
| D 配置 | nacos yaml / systemd / 启动脚本 / conf | **打包搬运** | ~100M |
| E 共享区 | doc2md.lock / 样本 / 语料 | **打包搬运** | ~10M |
| F 图数据 | graph-root 快照 | 可选（运行态可重建） | 248M |
| G 排除 | legacy-r12(51G)、venv(22G)、services 副本 | **不搬运** | — |

**核心判断**：源码走 git，模型+依赖+配置走 tar 包。不要试图 `cp -r` 整个 `/home/szf/data/dev`（会带上 51G legacy 和 22G venv）。

---

## 1. 迁移范围清单（精确）

### A. 源码（git clone，源系统已 push）
- `llmke`：`git clone git@github.com:shaozhongfei001/llmke.git`（main @ `d26001b1`）
- `doc2md`：`git clone git@github.com:shaozhongfei001/doc2md.git`（main，已同步）

### B. 模型文件（必须打包）
- `S/llmke-runtime/app/platform/r12/models/`（13G）
  - `bge-m3/`（embedding 模型，18090）
  - `bge-reranker-v2-m3/`（rerank 模型，18091）
  - `gguf/`（qwen2.5-7b GGUF，18092）
  - `gguf-vl/`（qwen2.5-vl GGUF，18093）
  - `llama.cpp/`（**含编译产物**，`build/bin/libllama-server-impl.so` 等，启动脚本依赖其动态库）
  - `ocr_models/`
  - `start-all.sh`、`serve_embedding.py`、`serve_rerank.py`（模型服务脚本）
- `S/models/mineru/`（3.3G，MinerU OCR 模型 + `magic-pdf.json`）

### C. 离线 wheelhouse（打包）
- `delivery/wheels-hipporag/`（3.5G）
- `delivery/wheels-r12-parse/`（554M）
- `delivery/wheels-mineru-py311/`（377M）
- `delivery/wheels-r12-models/`（235M）
- `delivery/wheels-r12-alg/`（143M）
- （可选）`delivery/images-r12/`（4.0G，Docker 镜像，如需离线 docker 才搬运）

### D. 运行树配置（打包）
- `llmke-runtime/app/platform/r12/nacos/` + `nacos-data/`（**关键配置**）
- `llmke-runtime/app/platform/r12/systemd/`（r12-*.service 单元）
- `llmke-runtime/app/platform/r12/run/`（`algctl.sh` 等服务启停脚本）
- `llmke-runtime/app/platform/r12/bin/`
- `llmke-runtime/app/platform/r12/conf/`（含 `kb-ingest.env` 模板）
- `llmke-runtime/app/platform/r12/docker/`
- `llmke-runtime/app/platform/r12/parse/`（解析 fixture）

### E. coordination 共享区（打包）
- `coordination/doc2md.lock`（doc2md 冻结版本）
- `coordination/BOUNDARY.yaml`
- `coordination/samples/`（数字/扫描 PDF 样本）
- `coordination/kb9-rebuild-corpus/`

### F. 可选数据（可重建，按需）
- `llmke-runtime/app/platform/r12/data/`（graph-root，248M）

### G. 排除（不搬运）
- `llmke-runtime/legacy-r12/`（51G，历史遗留运行树）
- 各 venv：`parse-v2-venv`、`hipporag-toolenv`、`mineru-toolenv`、`doc2md-toolenv`、`llmke-runtime/app/platform/r12/venvs`、`llmke-runtime/toolenv`（全部用 wheelhouse 重建）
- `llmke-runtime/app/services/`（1.1G，服务代码副本，从 git 源码同步）
- `llmke/`、`doc2md/` 仓库本体（git clone）
- `WeKnora-*`、`ccb-ccrm`（无关项目）

---

## 2. 源系统打包步骤

在源系统执行（CodeBuddy 在源系统时）：

```bash
cd /home/szf/data/dev/llmke
bash scripts/migration_pack.sh /home/szf/data/dev/migration-bundle
# 如需携带图数据：
bash scripts/migration_pack.sh /home/szf/data/dev/migration-bundle --with-data
```

产物在 `/home/szf/data/dev/migration-bundle/`：
- `models-r12.tar.gz`（~16G）
- `wheels.tar.gz`（~5G）
- `r12-config.tar.gz`（~100M）
- `coordination.tar.gz`（~10M）
- `MANIFEST.md`（清单，含两个仓库的 commit 号）

把这些 tar.gz 通过任意方式搬到目标系统（scp / 移动硬盘 / Windows 共享目录均可）。

---

## 3. 目标系统（WSL2 Ubuntu）重建步骤

### 3.1 基础环境
```bash
# 确认 WSL2 + Ubuntu 版本
wsl -l -v          # Windows PowerShell 里看
uname -a           # 确认是 WSL2 内核
# 建议工作区放 WSL 内部（性能），不要放 /mnt/c
mkdir -p /home/$USER/data/dev && cd /home/$USER/data/dev
```

### 3.2 git clone 源码
```bash
cd /home/$USER/data/dev
git clone git@github.com:shaozhongfei001/llmke.git
git clone git@github.com:shaozhongfei001/doc2md.git
# 确认 commit
cd llmke && git checkout main && git log --oneline -1   # 应为 d26001b1
cd ../doc2md && git checkout main
```
> 前提：目标系统的 SSH key 已加入 GitHub 账号（否则 git clone 会失败）。

### 3.3 解包迁移文件
```bash
cd /home/$USER/data/dev
mkdir -p llmke-runtime/app/platform/r12 models delivery coordination
# 解包模型（13G 解到 llmke-runtime/app/platform/r12/models）
tar -xzf migration-bundle/models-r12.tar.gz
# 解包 wheelhouse
tar -xzf migration-bundle/wheels.tar.gz
# 解包配置
tar -xzf migration-bundle/r12-config.tar.gz -C llmke-runtime/app/platform/r12
# 解包 coordination
tar -xzf migration-bundle/coordination.tar.gz
```

### 3.4 重建服务代码副本
`llmke-runtime/app/services` 是从 llmke 源码同步的副本，从 git 重建：
```bash
mkdir -p /home/$USER/data/dev/llmke-runtime/app/services/rag-alg
cp -r /home/$USER/data/dev/llmke/services/rag-alg/* \
      /home/$USER/data/dev/llmke-runtime/app/services/rag-alg/
```

### 3.5 重建 Python 虚拟环境（用 wheelhouse）
源系统各 venv 用 `python3.11` 或 `python3.10` 重建：
```bash
# hipporag-toolenv（HippoRAG 2.0.0a4）
python3.11 -m venv hipporag-toolenv
pip install --no-index --find-links=delivery/wheels-hipporag hipporag==2.0.0a4

# parse-v2-venv / r12-parse
python3.11 -m venv parse-v2-venv
pip install --no-index --find-links=delivery/wheels-r12-parse -r <(ls delivery/wheels-r12-parse)

# mineru-toolenv
python3.11 -m venv mineru-toolenv
pip install --no-index --find-links=delivery/wheels-mineru-py311 magic-pdf

# r12 运行侧 venv（models / alg）
python3.11 -m venv llmke-runtime/app/platform/r12/venvs/models
python3.11 -m venv llmke-runtime/app/platform/r12/venvs/alg
```
> 注意：MinerU 依赖 numpy 需回锁到 `1.26.4`（历史踩坑），见 `docs/design/unified-documents-v2/A2-MINERU-INTEGRATION.md`。

### 3.6 中间件（Nacos / Milvus / ES / MySQL / Redis）
这些是独立中间件，源系统通过 Docker 编排。目标系统需：
- 安装 Docker（WSL2 内或 Docker Desktop）；
- 从 `llmke-runtime/app/platform/r12/docker/` 的 compose/配置拉起 Nacos（18848）、Milvus（19630）、ES（19200）、MySQL、Redis；
- 端口、账号、口令与源系统保持一致（nacos 配置里的 `${R12_*}` 占位从 `.env` 注入）。

### 3.7 绝对路径修正（关键！）
源系统路径前缀是 `/home/szf/data/dev`，目标系统若不同（如 `/home/ubuntu/data/dev`），需全局修正：
```bash
# 在 llmke-runtime 与 coordination 中替换旧绝对路径
grep -rl '/home/szf/data/dev' llmke-runtime coordination \
  | xargs sed -i 's#/home/szf/data/dev#/home/'"$USER"'/data/dev#g'
# 重点：nacos yaml、kb-ingest.env、systemd 单元、algctl.sh
```

### 3.8 启动服务
```bash
# 1. 模型服务（18090/18091/18092/18093）
bash llmke-runtime/app/platform/r12/models/start-all.sh up
# 2. 算法服务（19526/19527/19995/19996）
bash llmke-runtime/app/platform/r12/run/algctl.sh start all
# 3. 图引擎（18094）
# 按 systemd 单元或原启动命令拉起 graph_engine_adapter
```

---

## 4. 关键配置点（CodeBuddy 必读）

1. **nacos 配置是权威**：`llmke-runtime/app/platform/r12/nacos/alg_*.yaml` 是检索/解析/模型服务的运行配置，含 embedding/rerank/llm 端点、es/milvus 地址。迁移后必须保证这些端点在新系统可达。
2. **模型路径**：`models/` 解包后，`start-all.sh` 里的 `MODELS_DIR` 要指向新路径。
3. **kb-ingest.env 模板**：`platform/r12/conf/kb-ingest.env` 是模板（空口令），真实值在部署仓，迁移后按新环境填。
4. **doc2md.lock**：记录 doc2md 的冻结 commit 与四个版本号，迁移后校验 doc2md 是否与该 lock 一致。
5. **混合检索切读开关**：nacos `alg_retrieval_config_py.yaml` 的 `hybrid_rrf_enabled`（本次切读已置 `true`）。

---

## 5. 验证清单（迁移完成后逐项确认）

```bash
# 1. 7 个关键端口
for p in 18090 18091 18092 18093 18094 19526 19527 19995; do
  ss -tln | grep -q ":$p " && echo "$p OK" || echo "$p DOWN"
done
# 2. 模型服务健康
curl -s http://127.0.0.1:18090/healthz
# 3. 检索三路融合
curl -s -X POST http://127.0.0.1:19995/retrieval_documents \
  -H "Content-Type: application/json" \
  -d '{"query":"单户最高授信额度是多少","knowledge_base_name":["kb_9"],"top_k":5,"top_n":5,"enabled_graph":true}'
# 4. 图端到端
cd llmke && /path/hipporag-toolenv/bin/python scripts/v2_graph_e2e_fullchain.py
# 5. 单元测试基线
cd llmke && python -m pytest tests/test_graph_hipporag_compat.py tests/test_merged.py -q
```

---

## 6. 注意事项 / 红线

- 源系统的 git 已 push（llmke main @ d26001b1），迁移后以 GitHub 为准，勿再依赖源系统本地仓库；
- 模型文件 16G、wheelhouse 5G 是迁移的主要体积，务必完整搬运，缺一个模型服务就起不来；
- 迁移后第一次启动，务必先修正绝对路径（§3.7），否则服务会用旧路径找不到文件；
- 不要搬运 legacy-r12（51G 历史遗留）和任何 venv（wheelhouse 重建）。
