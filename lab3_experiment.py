import csv
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4
from datetime import datetime
from fastapi.testclient import TestClient
from api import app
import database as db
from generate_datasets import DATA, SIZES

out = Path(__file__).with_name("lab3_results")
out.mkdir(exist_ok=True)
results = []
for name, count in SIZES.items():
    schema = "experiment_" + uuid4().hex
    db.create_experiment_schema(schema)
    try:
        with patch.dict(os.environ, PGOPTIONS="-c search_path=" + schema):
            db.init_from_csv(DATA / "experiments" / name)
            with TestClient(app) as client:
                assert client.get("/api/schedule").status_code == 404
                assert client.get("/api/products/1/operations").status_code == 200
                assert client.post("/api/orders",json={}).status_code == 400
                assert client.delete("/api/orders/-1").status_code == 404
                imp = client.post("/api/products/import",files={"file":("test.csv",b"name\nexample\n,\n")})
                assert imp.json()["loaded"] == imp.json()["rejected"] == 1
                products=client.get("/api/products").json()
                assert client.delete("/api/products/"+str(products[-1]["id"])).status_code==200
                orders = {r["id"]:r for r in client.get("/api/orders").json()}
                trials = []
                for rule,algo in [(r,"priority") for r in ("FIFO","EDD","SPT","LPT","WSPT")] + [(None,"annealing")]:
                    if rule is None:
                        rule=min(trials,key=lambda t:t[2])[0]
                    start=perf_counter()
                    response=client.post("/api/schedule/run",json={"rule":rule,"algorithm":algo})
                    response.raise_for_status()
                    elapsed=perf_counter()-start
                    rows=response.json()
                    assert len(rows)==3*count and rows==client.get("/api/schedule").json()
                    ends={}
                    for row in rows:
                        k=row["order_id"]
                        ends[k]=max(ends.get(k,""),row["end_at"])
                    score=sum(max(0,(datetime.fromisoformat(end)-datetime.fromisoformat(orders[k]["deadline"])).total_seconds())*orders[k]["weight"]/3600 for k,end in ends.items())
                    export=client.get("/api/schedule/export")
                    assert export.status_code==200 and "schedule.csv" in export.headers["content-disposition"]
                    (out/f"{name}_{algo}_{rule}.csv").write_bytes(export.content)
                    trials.append((rule,algo,score,elapsed))
                base=min(trials[:-1],key=lambda t:t[2])
                best=trials[-1]
                assert best[2]<=base[2]+1e-8
                results.append((name,base[0],round(base[2],2),round(best[2],2),round(base[3],3),round(best[3],3)))
    finally:
        db.remove_experiment_schema(schema)
with (out/"comparison.csv").open("w",encoding="utf-8-sig",newline="") as stream:
    writer=csv.writer(stream)
    writer.writerow(("dataset","rule","baseline","optimized","baseline_s","optimized_s"))
    writer.writerows(results)
print(results)
