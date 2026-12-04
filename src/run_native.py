"""Run restricted-optimal complete deals with resumable exact/unknown results."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import multiprocessing as mp
import os
import queue
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
FIELDS = ["deal_id", "unrestricted", "restricted", "lower", "upper", "status", "seconds", "nodes"]


def worker(slot, jobs, results):
    from native_oracle import library, ns_value
    library()
    results.put(("ready", slot, None))
    while True:
        job = jobs.get()
        if job is None:
            return
        before = time.perf_counter()
        results.put(("started", slot, job["deal_id"]))
        try:
            value, nodes = ns_value(job["hands"])
            if not job["lower"] <= value <= job["unrestricted"]:
                raise AssertionError(f"Bad value {value}, expected interval {job['lower']}..{job['unrestricted']}")
            results.put(("done", slot, dict(deal_id=job["deal_id"], unrestricted=job["unrestricted"],
                        restricted=value, lower=value, upper=value, status="exact",
                        seconds=round(time.perf_counter()-before, 6), nodes=nodes)))
        except BaseException as error:
            results.put(("error", slot, f"{job['deal_id']}: {error!r}"))


def load_jobs(limit, data):
    deals = [json.loads(line) for line in (data / "deals.jsonl").read_text().splitlines()]
    summary = {r["deal_id"]: r for r in csv.DictReader((data / "dds_deal_summary.csv").open())}
    jobs = []
    for deal in deals[:limit]:
        r = summary[deal["deal_id"]]
        lower = int(r["count_floor"])
        jobs.append({**deal, "unrestricted": int(r["optimal_ns_tricks"]), "lower": lower})
    return jobs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=3000)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--output", default="data/restricted_values.csv")
    parser.add_argument("--fresh", action="store_true", help="Ignore saved answers and solve every deal again")
    args = parser.parse_args()
    out = ROOT / args.output
    out.parent.mkdir(parents=True,exist_ok=True)
    dll=Path(os.environ.get('NATIVE_DDS_DLL',str(ROOT/'vendor/dds_restricted.dll')))
    inputs={'deals':args.data/'deals.jsonl','unrestricted':args.data/'dds_deal_summary.csv',
            'dll':dll,'patch':ROOT/'patch_dds.py','wrapper':ROOT/'native_oracle.py',
            'runner':Path(__file__)}
    fingerprint={'rule':'NS lead: trump required iff this hand and EW have trumps',
                 'limit':args.limit,'sha256':{name:hashlib.sha256(path.read_bytes()).hexdigest()
                                           for name,path in inputs.items()}}
    provenance=out.with_suffix('.provenance.json')
    if out.exists() and not args.fresh:
        if not provenance.exists() or json.loads(provenance.read_text())!=fingerprint:
            raise RuntimeError('Saved restricted results have different or missing input/solver fingerprints; use --fresh.')
    provenance.write_text(json.dumps(fingerprint,indent=2)+'\n')
    all_jobs = load_jobs(args.limit, args.data)
    previous = {}
    if out.exists() and not args.fresh:
        previous = {r["deal_id"]: r for r in csv.DictReader(out.open()) if r["status"] == "exact"}
    pending = deque(j for j in all_jobs if j["deal_id"] not in previous)
    results = mp.Queue()
    slots = {}
    def launch(slot):
        jobs = mp.Queue()
        process = mp.Process(target=worker, args=(slot,jobs,results))
        process.start()
        slots[slot] = {"process": process, "jobs": jobs, "job": None, "start": None}
    with out.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        for j in all_jobs:
            if j["deal_id"] in previous:
                writer.writerow(previous[j["deal_id"]])
        file.flush()
        total = len(previous)
        exact = total
        started = time.perf_counter()
        for slot in range(args.workers):
            launch(slot)
        def assign(slot):
            state = slots[slot]
            if pending:
                state["job"] = pending.popleft()
                state["start"] = time.perf_counter()
                state["jobs"].put(state["job"])
            else:
                state["jobs"].put(None)
                state["job"] = None
                state["start"] = None
        while total < len(all_jobs):
            try:
                kind,slot,value = results.get(timeout=.2)
                if kind == "ready":
                    assign(slot)
                elif kind == "started":
                    slots[slot]["start"] = time.perf_counter()
                elif kind == "done":
                    writer.writerow(value)
                    file.flush()
                    total += 1
                    exact += 1
                    if total <= 20 or total % 50 == 0:
                        print(json.dumps({"done":total,"exact":exact,"total":len(all_jobs),
                                          "elapsed":round(time.perf_counter()-started,2),"last":value}),flush=True)
                    assign(slot)
                elif kind == "error":
                    raise RuntimeError(value)
            except queue.Empty:
                pass
            for slot,state in list(slots.items()):
                job = state["job"]
                if job is not None and time.perf_counter()-state["start"] > args.timeout:
                    state["process"].terminate()
                    state["process"].join()
                    row = dict(deal_id=job["deal_id"],unrestricted=job["unrestricted"], restricted=-1,
                               lower=job["lower"], upper=job["unrestricted"],status="unknown",
                               seconds=args.timeout,nodes=-1)
                    writer.writerow(row)
                    file.flush()
                    total += 1
                    print(json.dumps({"timeout":row,"done":total,"exact":exact}),flush=True)
                    launch(slot)
        for state in slots.values():
            state["jobs"].put(None)
            state["process"].join(timeout=2)
            if state["process"].is_alive():
                state["process"].terminate()
        print(json.dumps({"finished":total,"exact":exact,"unknown":total-exact,
                          "seconds":time.perf_counter()-started,"output":str(out)}),flush=True)


if __name__ == "__main__":
    mp.freeze_support()
    main()
