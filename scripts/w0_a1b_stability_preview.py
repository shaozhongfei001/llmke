"""T-W0-A1b 预演：稳定性度量流程跑通验证（G-2 阈值 = 90%，Owner 2026-11-23 裁定）。

用 kb_9 两份快照（full 11-06 / delta 11-07，同一 30 块语料）跑同一批固定问句，
对比检索命中，量化 top1/ordered/overlap，按 G-2 阈值判 STABLE/REVIEW。

目的：验证「固定问句集 + 两版对照 + stability.evaluate」这条验收链路能跑通、
结论可信（能测出差异、能量化漂移），为 T-D2MD-18 的 50 条正式口径铺路。

注意：检索会调 LLM（query 实体抽取）与 embedding，需 18092/18090 在线。
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                 "services", "rag-alg", "index_data_service"))

from graph_engine_adapter import stability  # noqa: E402
from graph_engine_adapter.engine_hipporag import HippoRAGEngine  # noqa: E402

# 固定问句集：覆盖数值/实体属性/概念/方向/流程类，与 kb_9 语料（智造贷产品说明书）匹配。
QUERIES = [
    "单户最高授信额度是多少",
    "北方重工配件厂的信用评级是什么",
    "流动资金贷款期限最长多久",
    "放款需要几个工作日",
    "适用对象是谁",
    "重点支持哪些产业链",
    "办理流程有哪些环节",
    "文件编号是什么",
    "担保方式有哪些",
    "贷款用途是什么",
]


def load(snapshot, llm, embed):
    return HippoRAGEngine(save_dir=snapshot, llm_base_url=llm,
                          embedding_base_url=embed)


def hits_of(eng, query, top_k):
    out = eng.retrieve(query, top_k=top_k)
    return list(out.get("docs") or [])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True, help="full 快照目录")
    ap.add_argument("--new", required=True, help="delta 快照目录")
    ap.add_argument("--llm", default=os.environ.get("LLMKE_V2_LLM_BASE_URL",
                                                    "http://127.0.0.1:18092/v1"))
    ap.add_argument("--embed", default=os.environ.get("LLMKE_V2_EMBED_BASE_URL",
                                                      "http://127.0.0.1:18090/v1"))
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--top1-min", type=float, default=0.9, help="G-2 放行阈值")
    ap.add_argument("--output", help="JSON 结果写到指定文件（避免 hipporag 解析警告污染 stdout）")
    args = ap.parse_args()

    eng_old = load(args.old, args.llm, args.embed)
    eng_new = load(args.new, args.llm, args.embed)

    pairs, per_query = [], []
    for q in QUERIES:
        a = hits_of(eng_old, q, args.top_k)
        b = hits_of(eng_new, q, args.top_k)
        m = stability.pair_metrics(a, b)
        pairs.append((a, b))
        per_query.append({"query": q, **m})

    agg = stability.evaluate(pairs, top1_min=args.top1_min)
    agg["per_query"] = per_query
    agg["old_snapshot"] = args.old
    agg["new_snapshot"] = args.new
    payload = json.dumps(agg, ensure_ascii=False, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(payload + "\n")
    print(payload)


if __name__ == "__main__":
    main()
