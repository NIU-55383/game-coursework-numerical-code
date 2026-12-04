"""Reproduce the current paper's paired optimal-play experiment and figures."""
from pathlib import Path
import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
SRC=ROOT/'src'
DATA=SRC/'data'
GENERATED=ROOT/'generated'


def read_csv(path):
    with path.open(newline='',encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))


def verify_inputs():
    reference=json.loads((DATA/'reference.json').read_text(encoding='utf-8'))
    for relative,expected in reference['sha256'].items():
        actual=hashlib.sha256((ROOT/relative).read_bytes()).hexdigest()
        if actual!=expected:
            raise ValueError('Reference input or native solver changed: '+relative)
    deals=[json.loads(line) for line in (DATA/'deals.jsonl').read_text().splitlines()]
    by_id={d['deal_id']:d for d in deals}
    assert len(deals)==len(by_id)==3000
    for d in deals:
        hands=d['hands']
        assert len(hands)==4 and all(h.bit_count()==13 for h in hands)
        assert sum(h.bit_count() for h in hands)==52
        assert hands[0]|hands[1]|hands[2]|hands[3]==(1<<52)-1
        assert ((hands[0]|hands[2])&8191).bit_count()>=8
    summary={r['deal_id']:r for r in read_csv(DATA/'dds_deal_summary.csv')}
    restricted={r['deal_id']:r for r in read_csv(DATA/'restricted_values.csv')}
    assert set(summary)==set(restricted)==set(by_id)
    assert all(r['status']=='exact' for r in restricted.values())
    openings={key:{} for key in by_id}
    for row in read_csv(DATA/'opening_values.csv'):
        key,card=row['deal_id'],int(row['lead_card'])
        assert card not in openings[key] and by_id[key]['hands'][3]&(1<<card)
        openings[key][card]=int(row['optimal_ns_tricks'])
    assert sum(map(len,openings.values()))==39000
    for key,d in by_id.items():
        assert len(openings[key])==13
        v=int(summary[key]['optimal_ns_tricks'])
        assert v==min(openings[key].values())==int(restricted[key]['unrestricted'])
        assert 0<=int(restricted[key]['restricted'])<=v<=13
        assert [int(summary[key]['t_'+seat]) for seat in ('n','e','s','w')]==[
            (h&8191).bit_count() for h in d['hands']]
    policy=read_csv(DATA/'policy_targets.csv')
    keys={(r['deal_id'],int(r['policy'])) for r in policy}
    assert len(policy)==len(keys)==12000
    assert keys=={(key,p) for key in by_id for p in range(4)}
    for row in policy:
        values=[int(row['r'+str(r)]) for r in range(7,14)]
        assert all(v in (0,1) for v in values), 'Unknown is not a defeat'
        assert values==sorted(values,reverse=True)
    return reference


def run(script,*arguments):
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
    subprocess.run([sys.executable,str(SRC/script),*map(str,arguments)],
                   cwd=SRC,env=env,check=True)


def compile_auxiliary():
    compiler=Path(os.environ.get('WINDIR','C:/Windows'))/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    if not compiler.is_file():
        raise RuntimeError('The Windows x64 .NET Framework C# compiler is required.')
    executable=GENERATED/'ExactPolicySolver.exe'
    subprocess.run([str(compiler),'/nologo','/unsafe','/optimize+','/platform:x64',
                    '/out:'+str(executable),*[str(SRC/name) for name in
                    ('PolicyRules.cs','DDSNative.cs','ExactPolicySolver.cs')]],check=True)
    return executable


def compare_fresh(directory,limit,auxiliary=False):
    expected_openings={(r['deal_id'],r['lead_card']):r['optimal_ns_tricks']
                       for r in read_csv(DATA/'opening_values.csv')}
    fresh_openings=read_csv(directory/'opening_values.csv')
    assert len(fresh_openings)==len({(r['deal_id'],r['lead_card']) for r in fresh_openings})==limit*13
    assert all(r['optimal_ns_tricks']==expected_openings[r['deal_id'],r['lead_card']]
               for r in fresh_openings)
    expected={r['deal_id']:r for r in read_csv(DATA/'restricted_values.csv')}
    actual=read_csv(directory/'restricted_values.csv')
    assert len(actual)==len({r['deal_id'] for r in actual})==limit
    for row in actual:
        assert row['status']=='exact', 'Unresolved search: increase --seconds and use --resume'
        for name in ('unrestricted','restricted'):
            assert int(row[name])==int(expected[row['deal_id']][name])
    if auxiliary:
        reference={(r['deal_id'],r['policy']):r for r in read_csv(DATA/'policy_targets.csv')}
        current=read_csv(directory/'policy_targets.csv')
        assert len(current)==limit*4
        for row in current:
            for r in range(7,14):
                field='r'+str(r)
                assert int(row[field]) in (0,1), 'Unknown auxiliary result; increase the budget'
                assert row[field]==reference[row['deal_id'],row['policy']][field]
    result={'fresh_deals':limit,'paired_exact_values_match':True,
            'all_openings_per_deal':13,'opening_values_match':len(fresh_openings),
            'four_auxiliary_rules_checked':auxiliary}
    (GENERATED/'fresh_check.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--solve',action='store_true',help='Freshly solve V and V_D for every supplied deal')
    parser.add_argument('--resume',action='store_true',help='Resume an interrupted restricted search')
    parser.add_argument('--auxiliary',action='store_true',help='Also freshly solve the four fixed rules (can be much slower)')
    parser.add_argument('--case',action='store_true',help='Freshly verify V=10 and V_D=9 for all 13 opening cards')
    parser.add_argument('--limit',type=int,default=3000,help='Use fewer deals for a fresh-search smoke check only')
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--seconds',type=float,default=180,help='Per-deal restricted / per-rule auxiliary search budget')
    args=parser.parse_args()
    if not 1<=args.limit<=3000 or args.workers<1 or args.seconds<=0:
        parser.error('Require 1<=limit<=3000 and positive workers/time budget')
    fresh=args.solve or args.resume or args.auxiliary
    if (fresh or args.case) and sys.platform!='win32':
        parser.error('Fresh native searches require Windows x64; data analysis is portable.')
    reference=verify_inputs()
    GENERATED.mkdir(exist_ok=True)
    run('analyse_results.py','--data',DATA,'--restricted',DATA/'restricted_values.csv','--output',ROOT/'figures')
    result=json.loads((GENERATED/'summary.json').read_text())
    for key,value in reference['expected'].items():
        assert result[key]==value,(key,result[key],value)
    print('PASS: canonical 3,000 paired deals, 39,000 legal openings, and four auxiliary rules.',flush=True)
    if fresh:
        search=GENERATED/('search' if args.limit==3000 else 'smoke-'+str(args.limit))
        search.mkdir(exist_ok=True)
        search_reference={'limit':args.limit,'trump_suit':'spades','opening_player':'West',
                          'reference_sha256':reference['sha256'],
                          'search_code_sha256':{name:hashlib.sha256((SRC/name).read_bytes()).hexdigest()
                              for name in ('run_native.py','full_opening_experiment.py','native_oracle.py',
                                           'dds_oracle.py','solve_policies.py','PolicyRules.cs',
                                           'DDSNative.cs','ExactPolicySolver.cs')}}
        provenance=search/'search_manifest.json'
        if args.resume:
            if not provenance.exists() or json.loads(provenance.read_text())!=search_reference:
                parser.error('Fresh-search inputs or solver differ; start a new --solve run.')
        else:
            provenance.write_text(json.dumps(search_reference,indent=2)+'\n')
        if not args.resume:
            run('full_opening_experiment.py','--source-deals',DATA/'deals.jsonl',
                '--deals',args.limit,'--workers',args.workers,'--output',search)
        if not (search/'dds_deal_summary.csv').exists():
            parser.error('No fresh unrestricted results to resume; run --solve first.')
        policy=search/'policy_targets.csv'
        native=['--data',search,'--limit',args.limit,'--workers',args.workers,
                '--timeout',args.seconds,'--output',search/'restricted_values.csv']
        if not args.resume:native.append('--fresh')
        run('run_native.py',*native)
        if args.auxiliary:
            command=['--data',search,'--output',policy,'--solver',compile_auxiliary(),
                     '--deals',args.limit,'--workers',args.workers,'--seconds',args.seconds]
            if args.resume and policy.exists():command.append('--resume')
            run('solve_policies.py',*command)
        compare_fresh(search,args.limit,args.auxiliary)
    if args.case:run('verify_case.py')
    print('Current figures: figures/delta_contracts.pdf and figures/delta_costs.pdf')
    print('Statistics: generated/summary.json. Supplied reference data remain unchanged.')


if __name__=='__main__':
    main()
