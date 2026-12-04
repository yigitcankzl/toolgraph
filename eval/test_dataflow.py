"""Self-check of the agent test's data-flow metric: .venv/bin/python eval/test_dataflow.py"""
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the product modules (toolgraph, serve, ...) at the repo root
import agent_eval as a

assert a.values('{"a": {"id": "u_123"}, "n": 5, "b": true, "s": "ok"}') == {"u_123", "5", "ok"}
r = {"trace": [{"tool": "get_country_code", "args": {"country_name": "United States"}, "result": '{"country_code": "US"}'},
               {"tool": "get_college_enrollment_by_country", "args": {"country_code": "US", "year": 2020}, "result": "{}"}]}
assert a.data_flow(r) == (1, 1)  # the code from get_country_code reached the next call
r["trace"][1]["args"]["country_code"] = "USA"
assert a.data_flow(r) == (0, 1)  # a made-up value does not count
print("ok")
