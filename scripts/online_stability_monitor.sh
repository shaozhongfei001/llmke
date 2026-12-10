#!/bin/bash
# 线上稳定性监控（三路 RRF 切读后）：端口 + 检索采样 + 错误计数
# 用法: bash online_stability_monitor.sh [轮数] [间隔秒]   （默认 15 轮 × 60s）
set -u
ROUNDS="${1:-15}"
INTERVAL="${2:-60}"
OUT=/tmp/rrf-stability-monitor.log
LOG=/home/szf/data/dev/llmke-runtime/app/platform/r12/logs/alg_retrieval_service.log
PORTS=(19995 19526 19527 18094 18090 18091 18092)
QUERIES=("单户最高授信额度是多少" "流动资金贷款期限最长多久" "放款需要几个工作日")

: > "$OUT"
for ((r=1; r<=ROUNDS; r++)); do
  ts=$(date '+%m-%d %H:%M:%S')
  echo "=== 第 $r/$ROUNDS 轮 $ts ===" >> "$OUT"
  for p in "${PORTS[@]}"; do
    ss -tln 2>/dev/null | grep -q ":$p " \
      && echo "  port $p OK" >> "$OUT" \
      || echo "  port $p DOWN" >> "$OUT"
  done
  for q in "${QUERIES[@]}"; do
    t0=$(date +%s%N)
    resp=$(curl -sS -m 40 -X POST http://127.0.0.1:19995/retrieval_documents \
      -H "Content-Type: application/json" \
      -d "{\"query\":\"$q\",\"knowledge_base_name\":[\"kb_9\"],\"top_k\":5,\"top_n\":5,\"enabled_graph\":true}" 2>/dev/null)
    t1=$(date +%s%N)
    dt=$(( (t1 - t0) / 1000000 ))
    code=$(echo "$resp" | /home/szf/anaconda3/bin/python3 -c "import json,sys;print(json.load(sys.stdin).get('code','?'))" 2>/dev/null)
    n=$(echo "$resp" | /home/szf/anaconda3/bin/python3 -c "import json,sys;print(len((json.load(sys.stdin).get('data') or {}).get('documents_list') or []))" 2>/dev/null)
    st=$(echo "$resp" | /home/szf/anaconda3/bin/python3 -c "import json,sys;print((json.load(sys.stdin).get('data') or {}).get('documents_list') or [{}])" 2>/dev/null | head -c 1)
    echo "  q='$q' code=$code n=$n ${dt}ms" >> "$OUT"
  done
  errs=$(tail -150 "$LOG" 2>/dev/null | grep -cE "Traceback|ERROR")
  echo "  近150行 ERROR/Traceback: $errs" >> "$OUT"
  [ "$r" -lt "$ROUNDS" ] && sleep "$INTERVAL"
done
echo "监控完成，结果: $OUT"
