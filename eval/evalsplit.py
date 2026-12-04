"""Score every committed graph on the dev or test split (PREREG amendment 1). No API key needed: the embedding
ranking ships in data/rankings.json and the graphs are the committed .rl stores.

  .venv/bin/python eval/evalsplit.py test
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import sys

import relate

import split
import toolgraph as tg

GRAPHS = {"stores/toollinkos.rl": "v1", "stores/toollinkos-v2.rl": "v2", "stores/toollinkos-v3.rl": "v3", "stores/toollinkos-v4.rl": "v4",
          "stores/toollinkos-v5.rl": "v5", "stores/toollinkos-f5.rl": "f5"}


def main(part):
    qs = split.split()[0 if part == "dev" else 1]
    rank = tg.rankings()
    for store, v in [(None, None)] + [(s, v) for s, v in GRAPHS.items() if (tg.ROOT / s).exists()]:
        db = store and relate.connect(str(tg.ROOT / store), read_only=True)
        tg.V = v or "v1"
        c = r = 0.0
        for q in qs:
            got = set(tg.graph_rank(db, rank[q["user_query"]]) if db else rank[q["user_query"]][:tg.K])
            want = set(q["golden_function_names"])
            c += want <= got
            r += len(want & got) / len(want)
        print(f"{part} ({len(qs)} queries) {store or 'embedding top-10':18} complete@10 {c / len(qs):.3f}  recall@10 {r / len(qs):.3f}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "test")
