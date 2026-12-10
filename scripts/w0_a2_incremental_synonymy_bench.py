"""T-W0-A2 补齐另一半：增量 synonymy KNN 成本对比。

用 kb_1004 实体 embedding 实测：全量 KNN（N×N）vs 增量 KNN（M×N，M=新增实体）。
证明补丁「只对新实体做 KNN」在大库小增量时省时间（O(N²)→O(M·N)）。
"""
import argparse
import json
import os
import time

import numpy as np
import pandas as pd


def bench(snapshot, n_new_list, k=2047):
    base = os.path.join(snapshot, "qwen2.5-7b-instruct_text-embedding-bge-m3")
    df = pd.read_parquet(os.path.join(base, "entity_embeddings/vdb_entity.parquet"))
    embs = list(df["embedding"].values)
    N = len(embs)

    from hipporag.utils.embed_utils import retrieve_knn

    out = {"total_entities": N}
    for n_new in n_new_list:
        all_ids = [f"entity-{i}" for i in range(N)]
        new_ids = [f"entity-{i}" for i in range(n_new)]

        t0 = time.time()
        retrieve_knn(query_ids=all_ids, key_ids=all_ids,
                     query_vecs=embs, key_vecs=embs, k=k,
                     query_batch_size=1000, key_batch_size=10000)
        full_dt = time.time() - t0

        t0 = time.time()
        retrieve_knn(query_ids=new_ids, key_ids=all_ids,
                     query_vecs=embs[:n_new], key_vecs=embs, k=k,
                     query_batch_size=1000, key_batch_size=10000)
        incr_dt = time.time() - t0

        out[f"n_new={n_new}"] = {
            "full_knn_s": round(full_dt, 3),
            "incremental_knn_s": round(incr_dt, 3),
            "speedup": round(full_dt / incr_dt, 1) if incr_dt > 0 else None,
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--n-new-list", default="10,50,100,500")
    ap.add_argument("--device", default="cuda")
    args = ap.parse_args()

    os.environ.setdefault("LLMKE_DEVICE", args.device)
    n_new_list = [int(x) for x in args.n_new_list.split(",") if x.strip()]
    result = bench(args.snapshot, n_new_list)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
