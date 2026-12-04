import sys, pathlib; sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[1] / d) for d in ("", "eval")]  # run from the repo root
import json, split, relate, toolgraph as tg
dev,_=split.split(); rk=tg.rankings()
picks=json.load(open("results/main-pick-dev.json"))
import sys; db=relate.connect(sys.argv[1] if len(sys.argv)>1 else "stores/toollinkos-v5.rl",read_only=True)
cache={}
def clos(m,h):
    if (m,h) not in cache:
        cache[(m,h)]=list(db.execute(f"MATCH p=(t:Tool {{name:$n}})-[:DEPENDS_ON*1..{h}]->(d:Tool) WHERE d<>t RETURN d.name AS d, min(length(p)) AS hops, count(p) AS paths",{"n":m}))
    return cache[(m,h)]
def run(order, h, mainsel):
    c=0
    for q in dev:
        r=rk[q["user_query"]]; pos={n:i for i,n in enumerate(r)}
        seeds=[mainsel(q)]+[x for x in r if x!=mainsel(q)]
        out=[]
        for hit in seeds:
            for n in [hit]+[x["d"] for x in sorted(clos(hit,h), key=lambda x: order(x,pos))]:
                if n not in out: out.append(n)
                if len(out)==10: break
            if len(out)==10: break
        c+=set(q["golden_function_names"])<=set(out)
    return c/len(dev)
orders={"hops,paths":lambda x,p:(x["hops"],-x["paths"]),
        "hops,qrank":lambda x,p:(x["hops"],p[x["d"]]),
        "qrank":lambda x,p:p[x["d"]],
        "hops*50+qrank":lambda x,p:x["hops"]*50+p[x["d"]],
        "hops*100+qrank":lambda x,p:x["hops"]*100+p[x["d"]],
        "hops*100+qrank-paths*20":lambda x,p:x["hops"]*100+p[x["d"]]-x["paths"]*20}
for mname,ms in (("search",lambda q:rk[q["user_query"]][0]),("LLM pick",lambda q:picks[q["user_query"]])):
    for h in (2,3,4):
        print(mname,h,"  ".join(f"{k}={run(o,h,ms):.3f}" for k,o in orders.items()))
