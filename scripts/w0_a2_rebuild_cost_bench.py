#!/usr/bin/env python3
"""W0-A2 增量可扩展性建模：HippoRAG「全量重建图」分段计时基准。

用途：量化「增量抽取 + 全量重建图」中"全量重建图"的真实成本，证明增量只省
LLM OpenIE 抽取（O(新块)），不省图结构重建（add_synonymy_edges 全量实体暴力 KNN
O(N_entity^2) + augment_graph O(V+E) + save_igraph O(V+E)）。

输入（只读）：kb_1004 真实快照（openie 结果 + entity embedding + graph.pickle）。
输出：各阶段耗时 + 全量 vs 增量(1块) 对照 + 不同 N 标定，JSON 到 stdout。

用法（须用 hipporag 环境解释器，含 torch/pandas/hipporag）：
  <hipporag-env>/bin/python scripts/w0_a2_rebuild_cost_bench.py \
      --snapshot <snapshot-dir> [--device cuda|cpu] [--n-list 1000,3000,5000,10683]

纪律：只读生产快照，不写回；结论绑定真实命令输出。
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import sys
import time
from hashlib import md5

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ---------------------------------------------------------------- 与 HippoRAG 一致的函数（本地镜像，避免 import 引擎副作用）
def text_processing(text):
    import re
    if isinstance(text, list):
        return [text_processing(t) for t in text]
    if not isinstance(text, str):
        text = str(text)
    return re.sub('[^A-Za-z0-9 ]', ' ', text.lower()).strip()


def compute_mdhash_id(content, prefix=""):
    return prefix + md5(content.encode()).hexdigest()


def extract_entity_nodes(chunk_triples):
    chunk_triple_entities = []
    for triples in chunk_triples:
        triple_entities = set()
        for t in triples:
            if len(t) == 3:
                triple_entities.update([t[0], t[2]])
        chunk_triple_entities.append(list(triple_entities))
    graph_nodes = list(np.unique([ent for ents in chunk_triple_entities for ent in ents]))
    return graph_nodes, chunk_triple_entities


def flatten_facts(chunk_triples):
    graph_triples = []
    for triples in chunk_triples:
        graph_triples.extend([tuple(t) for t in triples])
    return list(set(graph_triples))


def simulate_add_fact_edges(chunk_ids, chunk_triples, current_graph_nodes):
    """精确复现 add_fact_edges 的纯 Python 成本（不含 tqdm 进度条渲染）。

    current_graph_nodes：已存在的 chunk 节点集合（全量重建=空集，增量=旧 chunk 全集）。
    返回耗时 + 产生的 node_to_node_stats 边数。
    """
    node_to_node_stats = {}
    ent_node_to_chunk_ids = {}
    t = time.time()
    for chunk_key, triples in zip(chunk_ids, chunk_triples):
        entities_in_chunk = set()
        if chunk_key not in current_graph_nodes:
            for triple in triples:
                triple = tuple(triple)
                node_key = compute_mdhash_id(content=triple[0], prefix="entity-")
                node_2_key = compute_mdhash_id(content=triple[2], prefix="entity-")
                node_to_node_stats[(node_key, node_2_key)] = node_to_node_stats.get((node_key, node_2_key), 0.0) + 1
                node_to_node_stats[(node_2_key, node_key)] = node_to_node_stats.get((node_2_key, node_key), 0.0) + 1
                entities_in_chunk.add(node_key)
                entities_in_chunk.add(node_2_key)
            for node in entities_in_chunk:
                ent_node_to_chunk_ids[node] = ent_node_to_chunk_ids.get(node, set()).union({chunk_key})
    dt = time.time() - t
    return dt, len(node_to_node_stats)


def simulate_add_passage_edges(chunk_ids, chunk_triple_entities, current_graph_nodes):
    node_to_node_stats = {}
    num_new_chunks = 0
    t = time.time()
    for idx, chunk_key in enumerate(chunk_ids):
        if chunk_key not in current_graph_nodes:
            for chunk_ent in chunk_triple_entities[idx]:
                node_key = compute_mdhash_id(chunk_ent, prefix="entity-")
                node_to_node_stats[(chunk_key, node_key)] = 1.0
            num_new_chunks += 1
    dt = time.time() - t
    return dt, num_new_chunks


def time_retrieve_knn(ids, vecs, k, query_batch_size, key_batch_size, device):
    import torch
    from hipporag.utils.embed_utils import retrieve_knn
    # 强制设备：retrieve_knn 内部用 torch.cuda.is_available() 选设备，这里临时改
    orig_avail = torch.cuda.is_available
    if device == "cpu":
        torch.cuda.is_available = lambda: False
    elif device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("cuda 不可用")
    try:
        t = time.time()
        retrieve_knn(query_ids=ids, key_ids=ids, query_vecs=vecs, key_vecs=vecs,
                     k=k, query_batch_size=query_batch_size, key_batch_size=key_batch_size)
        dt = time.time() - t
    finally:
        torch.cuda.is_available = orig_avail
    return dt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    ap.add_argument("--n-list", default="1000,3000,5000,10683")
    args = ap.parse_args()

    snap = args.snapshot
    base = os.path.join(snap, "qwen2.5-7b-instruct_text-embedding-bge-m3")
    out = {"snapshot": snap, "device": args.device}

    # 1. 读 openie 结果，构造 chunk_triples（复现 index() 的图构建输入）
    openie_path = None
    for f in os.listdir(snap):
        if f.startswith("openie_results_ner_") and f.endswith(".json"):
            openie_path = os.path.join(snap, f)
    if not openie_path:
        raise SystemExit("找不到 openie_results_ner_*.json")
    d = json.load(open(openie_path, encoding="utf-8"))
    docs = d.get("docs", [])
    chunk_ids = [doc["idx"] for doc in docs]
    # 注意：index() 里 chunk_ids 来自 chunk_embedding_store（按文本哈希去重），这里用 openie 的 idx
    chunk_triples = []
    for doc in docs:
        triples = doc.get("extracted_triples", [])
        # filter_invalid_triples 在 reformat 阶段已做；这里直接 text_processing
        chunk_triples.append([text_processing(t) for t in triples])

    total_triples = sum(len(t) for t in chunk_triples)
    out["chunk_count"] = len(chunk_ids)
    out["total_triples"] = total_triples

    # 2. extract_entity_nodes + flatten_facts（O(三元组)）
    t = time.time()
    entity_nodes, chunk_triple_entities = extract_entity_nodes(chunk_triples)
    dt_extract = time.time() - t
    t = time.time()
    facts = flatten_facts(chunk_triples)
    dt_flatten = time.time() - t
    out["entity_nodes_unique"] = len(entity_nodes)
    out["facts_unique"] = len(facts)
    out["stage_extract_entity_nodes_s"] = round(dt_extract, 4)
    out["stage_flatten_facts_s"] = round(dt_flatten, 4)

    # 3. add_fact_edges：全量重建（current_graph_nodes 空）
    dt_fact_full, fact_edges = simulate_add_fact_edges(chunk_ids, chunk_triples, set())
    out["stage_add_fact_edges_FULL_s"] = round(dt_fact_full, 4)
    out["add_fact_edges_edges"] = fact_edges

    # 4. add_fact_edges：增量（假设只剩 1 个新 chunk，其余 3743 个在 current_graph_nodes）
    if len(chunk_ids) > 1:
        old_nodes = set(chunk_ids[1:])  # 除第一个外都视为旧 chunk
        dt_fact_delta, fact_edges_delta = simulate_add_fact_edges(chunk_ids, chunk_triples, old_nodes)
        out["stage_add_fact_edges_DELTA_1new_s"] = round(dt_fact_delta, 4)
        out["add_fact_edges_delta_new_edges"] = fact_edges_delta

    # 5. add_passage_edges：全量 vs 增量
    dt_pass_full, new_full = simulate_add_passage_edges(chunk_ids, chunk_triple_entities, set())
    out["stage_add_passage_edges_FULL_s"] = round(dt_pass_full, 4)
    out["add_passage_new_chunks_FULL"] = new_full
    if len(chunk_ids) > 1:
        dt_pass_delta, new_delta = simulate_add_passage_edges(chunk_ids, chunk_triple_entities, set(chunk_ids[1:]))
        out["stage_add_passage_edges_DELTA_1new_s"] = round(dt_pass_delta, 4)
        out["add_passage_new_chunks_DELTA"] = new_delta

    # 6. add_synonymy_edges 的 KNN：全量 vs 增量(1 新实体)
    entity_df = pd.read_parquet(os.path.join(base, "entity_embeddings/vdb_entity.parquet"))
    all_entity_ids = list(entity_df["hash_id"].values)
    all_entity_vecs = list(entity_df["embedding"].values)
    out["entity_store_rows"] = len(all_entity_ids)

    # KNN 标定（不同 N）
    knn_scaling = []
    for n_str in args.n_list.split(","):
        n = int(n_str)
        n = min(n, len(all_entity_ids))
        ids = [f"entity-{i}" for i in range(n)]
        vecs = all_entity_vecs[:n]
        dt = time_retrieve_knn(ids, vecs, k=2047, query_batch_size=1000, key_batch_size=10000, device=args.device)
        knn_scaling.append({"N_entity": n, "seconds": round(dt, 4)})
    out["knn_scaling"] = knn_scaling

    # 全量 vs 增量(1 新实体) KNN 对照：增量仍对全量实体做 KNN，耗时几乎不变
    dt_knn_full = time_retrieve_knn(all_entity_ids, all_entity_vecs, k=2047,
                                    query_batch_size=1000, key_batch_size=10000, device=args.device)
    out["stage_add_synonymy_edges_KNN_FULL_s"] = round(dt_knn_full, 4)
    # 增量：实体集合 = 旧实体 + 1 个新实体（模拟，直接用全量实体+1 个随机向量）
    inc_ids = all_entity_ids + ["entity-incremental-1"]
    inc_vecs = all_entity_vecs + [np.random.rand(len(all_entity_vecs[0])).astype(np.float32)]
    dt_knn_inc = time_retrieve_knn(inc_ids, inc_vecs, k=2047,
                                   query_batch_size=1000, key_batch_size=10000, device=args.device)
    out["stage_add_synonymy_edges_KNN_DELTA_1new_s"] = round(dt_knn_inc, 4)

    # 7. augment_graph（add_new_edges：遍历 node_to_node_stats 边）
    graph_path = os.path.join(base, "graph.pickle")
    if os.path.isfile(graph_path):
        g = pickle.load(open(graph_path, "rb"))
        out["graph_nodes"] = len(g.vs())
        out["graph_edges"] = len(g.es())
        # add_new_edges 的边遍历成本（用真实边数模拟 set 查询 + list 构建）
        n_edges = len(g.es())
        t = time.time()
        valid = []
        for _ in range(n_edges):
            valid.append(True)
        dt_edges = time.time() - t
        out["stage_add_new_edges_simulated_s"] = round(dt_edges, 4)
        # save_igraph 写盘成本（写到 /tmp，不污染快照）
        tmp = "/tmp/w0_a2_graph_rewrite.pickle"
        t = time.time()
        g.write_pickle(tmp)
        dt_pickle = time.time() - t
        out["stage_save_igraph_write_pickle_s"] = round(dt_pickle, 4)
        out["graph_pickle_bytes"] = os.path.getsize(tmp)
        try:
            os.unlink(tmp)
        except OSError:
            pass

    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
