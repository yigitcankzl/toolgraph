"""Dev/test split by main tool (PREREG amendment 1)."""
import json
import random

import toolgraph as tg


def split():
    qs = json.load(open(tg.ROOT / "data/tl_instances.json"))
    mains = sorted({q["main_golden_function_name"] for q in qs})
    dev_mains = set(random.Random(5).sample(mains, len(mains) // 2))
    return [q for q in qs if q["main_golden_function_name"] in dev_mains], [q for q in qs if q["main_golden_function_name"] not in dev_mains]
