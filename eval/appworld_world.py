"""One AppWorld task world behind a local HTTP port, for eval/appworld_agent.py (AppWorld stage 2). Runs in AppWorld's own
venv, started by the harness with `python -I` from $APPWORLD_HOME (APPWORLD_ROOT); prints "ready <port>" and serves
POST requests until /close. Everything AppWorld-specific happens here, with AppWorld's own code:

  /open      {task_id, experiment}  AppWorld(task_id, experiment_name, random_seed=100, raise_on_extra_parameters=True),
                                    as AppWorld's function-calling agent configures it
  /prompt    {}                     the official function-calling agent's messages (instructions.txt + demos.json,
                                    rendered with AppWorld's helpers), the API predictor's messages (api_predictor.txt
                                    with its three train demo tasks), every function-calling doc, the allowed API names
  /call      {app, api, args}       world.execute("print(apis.<app>.<api>(**args))"), as the official agent's calls
  /completed {}                     world.task_completed()
  /evaluate  {}                     world.evaluate(): AppWorld's evaluator, unmodified -> success, pass/fail counts
  /close     {}                     world.close(), then the process exits
"""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from appworld import AppWorld
from appworld.common.utils import dump_yaml, load_prompt_to_chat_messages, render_template
from appworld.task import Task

PROMPTS = os.path.join(os.environ["APPWORLD_ROOT"], "prompts")  # from github.com/StonyBrookNLP/appworld experiments/prompts
DEMO_TASKS = ["82e2fac_1", "29caf6f_1", "d0b1f43_1"]  # the API predictor's demos in AppWorld's configs (train tasks)
MAX_STEPS = 50  # AppWorld's simplified function-calling agent configs: max_steps 50 (step 1 is the API prediction)
world = None


def read(name):
    return open(os.path.join(PROMPTS, name)).read()


def prompt():
    """The messages AppWorld's simplified function-calling agent and its API predictor send (their initialize/build_messages)."""
    task = world.task
    apps = dict(task.app_descriptions)
    apps.pop("api_docs", None)
    kw = dict(instruction=task.instruction, app_descriptions=dump_yaml(apps).rstrip(), main_user=task.supervisor, max_steps=MAX_STEPS)
    template = read("instructions.txt")
    agent = (load_prompt_to_chat_messages(render_template(template, **kw), skip_system_message=False, only_header=True)
             + json.loads(read("demos.json"))
             + load_prompt_to_chat_messages(render_template(template, **kw), skip_system_message=True, only_body=True, end_at=1))
    ptemplate = read("api_predictor.txt")
    desc = {app: {api: doc["description"] for api, doc in docs.items()} for app, docs in task.api_docs.items() if app != "api_docs"}
    pred = load_prompt_to_chat_messages(render_template(ptemplate, api_descriptions_string=dump_yaml(desc),
                                                        skip_fields=["instruction", "required_apis_string"]), only_header=True)
    for tid in DEMO_TASKS:
        demo = Task.load(tid, load_ground_truth=True, ground_truth_mode="full")
        pred += load_prompt_to_chat_messages(render_template(ptemplate, instruction=demo.instruction, required_apis_string="\n".join(
            demo.ground_truth.required_apis), skip_fields=["api_descriptions_string"]), skip_system_message=True, only_body=True)
    pred += load_prompt_to_chat_messages(render_template(ptemplate, instruction=task.instruction, skip_fields=[
        "api_descriptions_string", "required_apis_string"]), skip_system_message=True, only_body=True, end_at=1)
    allowed = sorted(f"{app}.{api}".lower() for app, docs in task.api_docs.items() for api in docs)
    return {"agent": agent, "predictor": pred, "functions": task.api_docs.function_calling(), "allowed": allowed,
            "instruction": task.instruction}  # the direct arm's first find_tools (trial)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        global world
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or "{}")
        path, out, stop = self.path.strip("/"), None, False
        try:
            if path == "open":
                world = AppWorld(task_id=body["task_id"], experiment_name=body["experiment"], random_seed=100,
                                 raise_on_extra_parameters=True)
                out = {"ok": True}
            elif path == "prompt":
                out = prompt()
            elif path == "call":
                out = {"text": world.execute(f"print(apis.{body['app']}.{body['api']}(**{body['args']!r}))")}
            elif path == "completed":
                out = {"completed": bool(world.task_completed())}
            elif path == "evaluate":
                t = world.evaluate()
                out = {"success": bool(t.success), "pass": t.pass_count, "fail": t.fail_count, "total": t.total_count}
            elif path == "close":
                world.close()
                out, stop = {"ok": True}, True
            else:
                raise ValueError(f"unknown path {path}")
            code = 200
        except Exception as e:  # noqa: BLE001  the harness records it
            out, code = {"error": f"{type(e).__name__}: {str(e)[:500]}"}, 500
        data = json.dumps(out, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        self.wfile.flush()
        if stop:
            os._exit(0)


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", 0), Handler)
    print(f"ready {server.server_address[1]}", flush=True)
    server.serve_forever()
