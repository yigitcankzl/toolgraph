"""Self-check for serve.steps:  .venv/bin/python test_steps.py"""
from serve import steps

# commit: status and log are independent, add needs status, commit needs all three
step, checks = steps("commit", {"commit": [("add", "precondition"), ("status", "precondition"), ("log", "state_read")],
                                "add": [("status", "parameter")], "status": [], "log": []})
assert step == {"status": 1, "log": 1, "add": 2, "commit": 3} and checks == {}, step

# a fix edge doesn't order anything: "turn wifi on" rides with its check instead of running first
step, checks = steps("price", {"price": [("ticker", "parameter"), ("wifi", "precondition")], "ticker": [],
                               "wifi": [("wifi_on", "fix")], "wifi_on": []})
assert step == {"ticker": 1, "wifi": 1, "wifi_on": 1, "price": 2} and checks == {"wifi_on": ["wifi"]}, step

# a tool that is also a real prerequisite is not conditional
step, checks = steps("m", {"m": [("a", "precondition"), ("b", "parameter")], "a": [("b", "fix")], "b": []})
assert step == {"b": 1, "a": 1, "m": 2} and checks == {}, step

# the main tool is last even when another tool is unconnected to it
step, _ = steps("m", {"m": [], "x": [("y", "parameter")], "y": []})
assert step == {"y": 1, "x": 2, "m": 3}, step

# cycle: one tool per step, main tool last
step, _ = steps("m", {"m": [("a", "parameter")], "a": [("b", "parameter")], "b": [("a", "parameter")]})
assert step == {"b": 1, "a": 2, "m": 3}, step
# two tools that read the same state before changing it don't share a step
step, _ = steps("m", {"m": [("set_wifi", "precondition"), ("set_airplane", "precondition")],
                      "set_wifi": [("get_wifi", "state_read")], "set_airplane": [("get_wifi", "state_read")], "get_wifi": []})
assert step == {"get_wifi": 1, "set_airplane": 2, "set_wifi": 3, "m": 4}, step

# a host that runs only some servers: the walk never passes through a tool it can't call (demo.rl: git_log -> time)
import relate, toolgraph as tg
db = relate.connect(str(tg.ROOT / "demo.rl"), read_only=True)
assert "time.get_time_ago" in tg.prereqs(db, "git.git_log", "plain", 4)
tg.HOST_SERVERS = ["git"]
assert tg.prereqs(db, "git.git_log", "plain", 4) == [], tg.prereqs(db, "git.git_log", "plain", 4)
tg.HOST_SERVERS = None
db.close()
print("steps: ok")
