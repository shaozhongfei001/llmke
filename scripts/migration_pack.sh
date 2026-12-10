#!/usr/bin/env bash
# LLMKE + doc2md 工作区迁移打包脚本
# 用途：把「非 git、不可在线重建」的内容打包成迁移文件包，供迁移到 WSL2 Ubuntu 后解包重建。
# 源码（llmke/doc2md）走 git clone，不打包；venv 用 wheelhouse 重建，不打包。
#
# 用法：
#   bash scripts/migration_pack.sh [目标目录]
#   默认目标目录：/home/szf/data/dev/migration-bundle
set -euo pipefail

DEV="${LLMKE_DEV_ROOT:-/home/szf/data/dev}"
OUT="${1:-$DEV/migration-bundle}"
TS="$(date +%Y%m%d-%H%M%S)"

echo "== 迁移打包 =="
echo "源根: $DEV"
echo "输出: $OUT"
mkdir -p "$OUT"

# ---------- B 模型文件（必须打包，离线无法下载） ----------
echo "[B] 打包模型文件（bge/qwen/llama.cpp/ocr/mineru）..."
tar -C "$DEV" -czf "$OUT/models-r12.tar.gz" \
  --exclude='__pycache__' \
  llmke-runtime/app/platform/r12/models models/mineru \
  2>&1 | tail -1 || echo "  [警告] 模型打包可能较大，请耐心等待"

# ---------- C 离线 wheelhouse（离线重建 venv 用） ----------
echo "[C] 打包离线 wheelhouse..."
tar -C "$DEV" -czf "$OUT/wheels.tar.gz" \
  delivery/wheels-hipporag delivery/wheels-r12-parse delivery/wheels-mineru-py311 \
  delivery/wheels-r12-models delivery/wheels-r12-alg \
  2>&1 | tail -1

# ---------- D 运行树配置（nacos/systemd/run/bin/conf/docker） ----------
echo "[D] 打包运行树配置..."
tar -C "$DEV/llmke-runtime/app/platform/r12" -czf "$OUT/r12-config.tar.gz" \
  nacos nacos-data systemd run bin conf docker parse \
  2>&1 | tail -1

# ---------- E coordination（doc2md.lock / 样本 / 语料） ----------
echo "[E] 打包 coordination 共享区..."
tar -C "$DEV" -czf "$OUT/coordination.tar.gz" \
  coordination/doc2md.lock coordination/BOUNDARY.yaml \
  coordination/samples coordination/kb9-rebuild-corpus \
  2>&1 | tail -1

# ---------- F 可选：图数据（运行态，可重建，默认不打，传 --with-data 才打） ----------
if [[ "${1:-}" == "--with-data" || "${2:-}" == "--with-data" ]]; then
  echo "[F] 打包图数据（可选）..."
  tar -C "$DEV" -czf "$OUT/graph-data.tar.gz" \
    llmke-runtime/app/platform/r12/data 2>&1 | tail -1
fi

# ---------- 清单 ----------
cat > "$OUT/MANIFEST.md" <<EOF
# 迁移文件包清单

生成时间：$(date '+%Y-%m-%d %H:%M:%S')

## 源码（git clone，不在此包内）
- llmke   → \`git clone git@github.com:shaozhongfei001/llmke.git\`   （main @ $(cd "$DEV/llmke" && git rev-parse --short HEAD)）
- doc2md  → \`git clone git@github.com:shaozhongfei001/doc2md.git\`  （main @ $(cd "$DEV/doc2md" && git rev-parse --short HEAD)）

## 本包内容
| 文件 | 内容 |
|---|---|
| models-r12.tar.gz | 模型：bge-m3 / bge-reranker-v2-m3 / qwen gguf / gguf-vl / llama.cpp（含编译产物）/ ocr_models / mineru |
| wheels.tar.gz | 离线 wheelhouse：hipporag / r12-parse / mineru / r12-models / r12-alg |
| r12-config.tar.gz | 运行配置：nacos yaml / systemd / run(algctl) / bin / conf / docker / parse |
| coordination.tar.gz | doc2md.lock / BOUNDARY.yaml / 样本 / kb9 语料 |
| graph-data.tar.gz | （可选）图数据 graph-root |

## 排除项（不迁移）
- legacy-r12（51G，历史遗留）
- 各 venv（parse-v2-venv / hipporag-toolenv / mineru-toolenv 等，用 wheels 重建）
- llmke-runtime/app/services（源码从 git 同步）
- llmke / doc2md 仓库本体（git clone）
EOF

echo ""
echo "== 完成 =="
echo "文件包目录：$OUT"
ls -lh "$OUT"
