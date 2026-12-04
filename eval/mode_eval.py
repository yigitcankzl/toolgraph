"""Trial 6 (PREREG "Generalization: trial 6"): 20 labelled dev requests per catalog choose the retrieval mode.

  .venv/bin/python eval/mode_eval.py dev toollinkos toolsandbox ...     # chosen mode scored on the dev sample minus the 20
  .venv/bin/python eval/mode_eval.py test toollinkos toolsandbox ...    # same choice, scored on all test requests
"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import random
import sys

import numpy as np
import relate

import decompose
from decomp_eval import layers_fn, setup

MODES = ("current", "trial 2", "per-action, no graph")  # tie order


def complete(qs, f, k=10):
    return sum(set(q["golden_function_names"]) <= set(f(q, k)) for q in qs) / max(1, len(qs))


def modes(db, base, sd, rk, layers):
    return {"current": lambda q, k: base(db, q, k),
            "trial 2": lambda q, k: decompose.rank_main_first(sd[q["user_query"]], layers, rk[q["user_query"]], k),
            "per-action, no graph": lambda q, k: decompose.rank(sd[q["user_query"]], lambda s: [], rk[q["user_query"]], k)}


def main(part, names):
    for name in names:
        dev, names_, te, describe, rk, pk, store, hops, base = setup(name, "dev")
        labelled = random.Random(23).sample(dev, 20)
        keys = {q["user_query"] for q in labelled}
        qs = [q for q in dev if q["user_query"] not in keys]
        db = relate.connect(str(store), read_only=True)
        sd = decompose.prepare(list(keys), names_, te, describe, pk)
        fs = modes(db, base, sd, rk, layers_fn(db, hops))
        on20 = {m: complete(labelled, fs[m]) for m in MODES}
        best = max(MODES, key=lambda m: (on20[m], -MODES.index(m)))
        if part == "test":
            qs, _, _, _, rk, pk, _, _, base = setup(name, "test")
        sd = decompose.prepare([q["user_query"] for q in qs], names_, te, describe, pk)
        fs = modes(db, base, sd, rk, layers_fn(db, hops))
        scores = {m: (complete(qs, fs[m]), complete(qs, fs[m], 15)) for m in MODES}
        print(f"{name} {part}: {len(qs)} requests; on the 20 labelled: " + ", ".join(f"{m} {v:.2f}" for m, v in on20.items())
              + f" -> chosen: {best}")
        for m in MODES:
            print(f"  {m:22} complete@10 {scores[m][0]:.3f}  complete@15 {scores[m][1]:.3f}" + ("  <- chosen" if m == best else ""))
        db.close()


if __name__ == "__main__":
    assert max(MODES, key=lambda m: ({"current": .5, "trial 2": .5, "per-action, no graph": .4}[m], -MODES.index(m))) == "current"
    main(sys.argv[1], sys.argv[2:])
