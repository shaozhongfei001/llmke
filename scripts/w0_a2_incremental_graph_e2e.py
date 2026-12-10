"""T-W0-A2 增量图更新端到端验证：在真实 kb_9 快照上增量加 1 块，看图 V/E 是否合理增长。

对比两种模式：
- 增量（补丁）：加载已有快照 + index(新增1块) → synonymy 边只对新实体 KNN；
- 图 V/E 增长应聚焦在「新增块 + 新增实体」上，而不是全量重建。

依赖 18092（LLM OpenIE）+ 18090（embedding）。
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                 "services", "rag-alg", "index_data_service"))

from graph_engine_adapter.engine_hipporag import HippoRAGEngine  # noqa: E402

NEW_TEXT = ("增量图更新验证条款：单笔授信超过十亿元须经董事会审议通过，"
            "放款前需双人复核，关联客户名单按季度更新。")


def graph_info(eng):
    hp = eng.hp
    graph = getattr(hp, "graph", None)
    return {"V": graph.vcount() if graph is not None else None,
            "E": graph.ecount() if graph is not None else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--llm", default=os.environ.get("LLMKE_V2_LLM_BASE_URL",
                                                    "http://127.0.0.1:18092/v1"))
    ap.add_argument("--embed", default=os.environ.get("LLMKE_V2_EMBED_BASE_URL",
                                                      "http://127.0.0.1:18090/v1"))
    args = ap.parse_args()

    eng = HippoRAGEngine(save_dir=args.snapshot, llm_base_url=args.llm,
                         embedding_base_url=args.embed)
    before = graph_info(eng)
    before_entities = len(eng.hp.entity_embedding_store.get_all_id_to_rows())

    # 增量加 1 块：保留现有全部块 + 新增 1 块（apply_delta 语义是"恰好这些文本"）
    existing = list(eng.all_texts())
    out = eng.apply_delta(existing + [NEW_TEXT])

    after = graph_info(eng)
    after_entities = len(eng.hp.entity_embedding_store.get_all_id_to_rows())

    print(json.dumps({
        "before": before, "after": after,
        "before_entities": before_entities, "after_entities": after_entities,
        "entity_delta": after_entities - before_entities,
        "V_delta": (after["V"] or 0) - (before["V"] or 0),
        "E_delta": (after["E"] or 0) - (before["E"] or 0),
        "apply_delta": {k: out.get(k) for k in
                        ("deleted", "added", "reused", "remaining", "consistent")},
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
