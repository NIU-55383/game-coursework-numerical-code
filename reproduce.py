"""Reproduce article results from final data, or rerun all complete-deal searches."""
from pathlib import Path
import argparse
import json
import os
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
CORE=ROOT/'src'


def run(script,*args):
    result=subprocess.run([sys.executable,str(CORE/script),*map(str,args)],
        cwd=CORE,capture_output=True,text=True)
    if result.returncode:
        print(result.stdout)
        print(result.stderr,file=sys.stderr)
        raise SystemExit(result.returncode)
    print(f'{script}: PASS',flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--full',action='store_true',help='Rerun all DDS and four-rule searches; expensive, Windows x64')
    mode.add_argument('--resume',action='store_true',help='Retry unresolved four-rule targets with larger budgets')
    p.add_argument('--seconds',type=float,default=30)
    p.add_argument('--workers',type=int,default=4)
    args=p.parse_args()
    (ROOT/'figures').mkdir(exist_ok=True)
    (ROOT/'generated').mkdir(exist_ok=True)
    if args.full or args.resume:
        if sys.platform != 'win32':
            p.error('Fresh searches require Windows x64 and the bundled DDS DLL')
        compiler=Path(os.environ.get('WINDIR','C:/Windows'))/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        if not compiler.exists():
            p.error('The .NET Framework x64 C# compiler is not available')
        subprocess.run([str(compiler),'/nologo','/unsafe','/optimize+','/platform:x64',
            '/out:ExactPolicySolver.exe','PolicyRules.cs','DDSNative.cs','ExactPolicySolver.cs'],
            cwd=CORE,check=True)
        if args.full:
            run('full_opening_experiment.py','--source-deals',CORE/'data/deals.jsonl',
                '--deals',3000,'--workers',args.workers,'--output',CORE/'data')
            run('optimal_play_experiment.py','--deals',3000,'--workers',args.workers,
                '--output',CORE/'data')
        policy_args=['--seconds',args.seconds,'--workers',args.workers]
        if args.resume:policy_args.append('--resume')
        run('solve_policies.py',*policy_args)
    for name in ('analyse_optimal_play.py','analyse_open_results.py','analyse_policy_targets.py'):
        run(name)
    s=json.loads((CORE/'data/policy_comparison.json').read_text())
    expected={'Optimal':[2491,2114,1570,1010,496,188,37],
        'D':[965,541,268,91,18,2,1],'R':[719,339,136,34,6,1,0],
        'D1R':[824,400,169,42,6,0,0],'R1D':[711,349,139,35,7,0,0]}
    assert s['full_deals']==3000 and s['success_counts']==expected
    print('Published counts verified: 3,000 deals, 39,000 openings, four rules, r=7,...,13.')
    print('Two figures: figures/. Numerical summaries: src/data/.')
    if not args.full and not args.resume:
        print('Used supplied exact results; no fresh 3,000-deal solver run was performed.')


if __name__=='__main__':
    main()
