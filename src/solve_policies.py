"""Exact fixed-rule targets; retain only final answers and resume unknowns."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import argparse
import csv
import json
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
FIELDS = ['deal_id', 'policy'] + [f'r{k}' for k in range(7, 14)]


def read_csv(path):
    with path.open(newline='', encoding='utf8') as f:
        return list(csv.DictReader(f))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seconds', type=float, default=30)
    p.add_argument('--data', type=Path, default=DATA)
    p.add_argument('--output', type=Path)
    p.add_argument('--solver', type=Path, default=ROOT/'ExactPolicySolver.exe')
    p.add_argument('--nodes', type=int, default=1000000000)
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--cache', type=int, default=8000000)
    p.add_argument('--deals', type=int, default=3000)
    p.add_argument('--resume', action='store_true')
    args = p.parse_args()
    if min(args.seconds, args.nodes, args.workers, args.cache, args.deals) <= 0:
        p.error('Budgets, workers and deal count must be positive')
    deals = [json.loads(x) for x in (args.data/'deals.jsonl').read_text().splitlines()][:args.deals]
    if len(deals) != args.deals:
        p.error('Requested more deals than the canonical cohort contains')
    values = {r['deal_id']: r['optimal_ns_tricks'] for r in read_csv(args.data/'dds_deal_summary.csv')}
    target = args.output or args.data/'policy_targets.csv'
    table = {(d['deal_id'], str(policy)): dict(zip(FIELDS,
        [d['deal_id'], str(policy)] + ['-1']*7)) for d in deals for policy in range(4)}
    if args.resume:
        for row in read_csv(target):
            key = row['deal_id'], row['policy']
            if key in table:
                if not all(int(row[k]) in (-1, 0, 1) for k in FIELDS[2:]):
                    raise ValueError('Invalid archived target answer')
                table[key].update({k:row[k] for k in FIELDS})

    def save():
        temporary = target.with_suffix('.tmp')
        with temporary.open('w', newline='', encoding='utf8') as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(table[k] for k in sorted(table))
        temporary.replace(target)

    # One process handles all four rules of a deal on a fresh run, sharing safe
    # cached information. A retry isolates only unresolved deal/rule pairs.
    jobs = [(d, policy) for d in deals for policy in
            ([p for p in range(4) if '-1' in
              [table[d['deal_id'], str(p)][k] for k in FIELDS[2:]]]
             if args.resume else [-1])]

    def solve(job):
        deal, policy = job
        with tempfile.TemporaryDirectory(prefix='bridge_target_') as temp:
            inp, out = Path(temp)/'input.csv', Path(temp)/'output.csv'
            with inp.open('w', newline='', encoding='utf8') as f:
                w=csv.writer(f)
                w.writerow(['deal_id','north','east','south','west','optimal_ns_tricks'])
                w.writerow([deal['deal_id'],*deal['hands'],values[deal['deal_id']]])
            command=[str(args.solver),'--input',str(inp),
                '--output',str(out),'--dll',str(ROOT/'vendor/dds.dll'),
                '--seconds',str(args.seconds),'--nodes',str(args.nodes),
                '--cache',str(args.cache),'--oracle-schedule','4','--policy',str(policy)]
            result=subprocess.run(command,capture_output=True,text=True,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
            return read_csv(out)

    save()
    with ThreadPoolExecutor(args.workers) as pool:
        for done, future in enumerate(as_completed([pool.submit(solve,j) for j in jobs]),1):
            for new in future.result():
                old=table[new['deal_id'],new['policy']]
                for k in FIELDS[2:]:
                    before, after = int(old[k]), int(new[k])
                    if before >= 0 and after >= 0 and before != after:
                        raise ValueError(('Conflicting exact answers',new['deal_id'],new['policy'],k))
                    if after >= 0:
                        old[k]=str(after)
            save()
            if done % 25 == 0 or done == len(jobs):
                print(f'Completed {done}/{len(jobs)} jobs',flush=True)
    unknown=sum(int(r[k]) < 0 for r in table.values() for k in FIELDS[2:])
    print(f'{len(deals)} deals, {len(table)} rule records, {unknown} unknown target cells')
    if unknown:
        raise SystemExit('Increase budgets and rerun with --resume; unknowns are never failures.')


if __name__ == '__main__':
    main()
