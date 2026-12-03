"""Exact fixed-rule comparison and Figure 1; refuses unresolved targets."""
from pathlib import Path
import argparse
import csv
import json
import hashlib
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT.parent / 'figures'
POLICIES = ('D', 'R', 'D1R', 'R1D')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--policy-folder', type=Path,
                    default=ROOT / 'data')
    args = ap.parse_args()
    folder = args.policy_folder.resolve()
    records = list(csv.DictReader((folder / 'policy_targets.csv').open()))
    deal_rows = list(csv.DictReader((ROOT / 'data/dds_deal_summary.csv').open()))
    summary = json.loads((ROOT / 'data/open_summary.json').read_text())
    all_deals = [json.loads(line) for line in (ROOT / 'data/deals.jsonl').read_text().splitlines()]
    n = len(records) // 4
    ids = [d['deal_id'] for d in all_deals[:n]]
    expected = {(d, str(p)) for d in ids for p in range(4)}
    assert len(records) == 4 * n
    assert {(r['deal_id'], r['policy']) for r in records} == expected
    assert all(int(r[f'r{k}']) in (0, 1) for r in records for k in range(7, 14))
    values = {r['deal_id']: int(r['optimal_ns_tricks']) for r in deal_rows}
    for row in records:
        outcomes = [int(row[f'r{k}']) for k in range(7, 14)]
        assert outcomes == sorted(outcomes, reverse=True)
        assert all(outcomes[k-7] <= int(values[row['deal_id']] >= k) for k in range(7, 14))
    targets = list(range(7, 14))
    counts = {'Optimal': [sum(values[d] >= k for d in ids) for k in targets]}
    for p, name in enumerate(POLICIES):
        selected = [r for r in records if int(r['policy']) == p]
        assert len(selected) == n
        counts[name] = [sum(int(r[f'r{k}']) for r in selected) for k in targets]
    indexed = {(r['deal_id'],int(r['policy'])):r for r in records}
    crossovers = {}
    for k in targets:
        def won(d,p):
            return int(indexed[d,p][f'r{k}']) == 1
        crossovers[str(k)] = {
            'D_success_R_failure':sum(won(d,0) and not won(d,1) for d in ids),
            'R_success_D_failure':sum(won(d,1) and not won(d,0) for d in ids),
            'D1R_success_both_endpoints_fail':sum(won(d,2) and not won(d,0) and not won(d,1) for d in ids),
            'R1D_success_both_endpoints_fail':sum(won(d,3) and not won(d,0) and not won(d,1) for d in ids),
            'either_hybrid_success_both_endpoints_fail':sum((won(d,2) or won(d,3)) and not won(d,0) and not won(d,1) for d in ids),
        }
    result = {
        'full_deals': n,
        'sample': 'First N deals from the fixed random stream; all 4 policies and 7 targets exactly resolved.',
        'success_counts': counts,
        'rates': {name: [c/n for c in cs] for name, cs in counts.items()},
        'source_folder': str(folder.relative_to(ROOT)),
        'source_sha256': hashlib.sha256((folder/'policy_targets.csv').read_bytes()).hexdigest(),
        'timing_crossovers': crossovers,
        'validation': {'closed_prefix': 'PASS', 'all_targets_resolved': 'PASS',
                       'target_monotonicity': 'PASS', 'unrestricted_value_upper_bound': 'PASS'},
    }
    (ROOT/'data/policy_comparison.json').write_text(json.dumps(result, indent=2), encoding='utf-8')

    plt.rcParams.update({'font.family': 'serif', 'font.serif': ['DejaVu Serif'],
        'font.size': 10, 'axes.titlesize': 12, 'axes.labelsize': 10,
        'axes.spines.top': False, 'axes.spines.right': False,
        'pdf.fonttype': 42, 'savefig.facecolor': 'white'})
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.0))
    styles = [('black','o','-',2.0),('0.25','s','--',1.4),
              ('0.4','^',':',1.6),('0.15','D','-.',1.4),('0.55','x','-',1.4)]
    labels = ['Unrestricted optimal', r'$D$: draw first', r'$R$: ruff first',
              r'$D_1R$: draw once, then ruff', r'$R_1D$: ruff once, then draw']
    for (name, cs), style, label in zip(counts.items(), styles, labels):
        color, marker, ls, lw = style
        axes[0].plot(targets, np.array(cs)/n, color=color, marker=marker,
                     linestyle=ls, linewidth=lw, markersize=5,
                     markerfacecolor='white', markeredgewidth=1.2, label=label)
    axes[0].set_title(f'(a) Fixed rules and optimal play: {n:,} deals', pad=48)
    axes[0].legend(loc='lower left', bbox_to_anchor=(-.04,1.01), ncol=2,
                   frameon=False, fontsize=8.1, handlelength=2.2,
                   columnspacing=1.0, labelspacing=.45)
    axes[0].set_ylabel('Fraction with a guaranteed contract')
    lines = [('full_minimax_makeable_rate', 'Worst opening', 'black', 'o', '-'),
             ('uniform_opening_success_rate', 'Uniform opening', '.35', 's', '--'),
             ('favourable_opening_makeable_rate', 'Favourable opening', '.6', '^', ':')]
    for key, label, color, marker, ls in lines:
        ys = [summary['targets'][str(k)][key] for k in targets]
        axes[1].plot(targets, ys, color=color, marker=marker, linestyle=ls,
                     linewidth=1.7, markersize=5, markerfacecolor='white', label=label)
    axes[1].set_title('(b) Opening choice: all 3,000 deals', pad=48)
    axes[1].legend(loc='lower left', bbox_to_anchor=(-.04,1.01), ncol=2,
                   frameon=False, fontsize=8.5, handlelength=2.1)
    axes[1].set_ylabel('Fraction making the contract')
    for ax in axes:
        ax.set_xticks(targets)
        ax.set_xlabel(r'Target $r$')
        ax.set_ylim(-.02,1.02)
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        ax.grid(axis='y', color='.88', linewidth=.7)
        ax.set_axisbelow(True)
    fig.subplots_adjust(left=.075, right=.985, top=.70, bottom=.14, wspace=.31)
    ASSETS.mkdir(exist_ok=True)
    fig.savefig(ASSETS/'open_01_contracts_openings.pdf', bbox_inches='tight', pad_inches=.05)
    fig.savefig(ASSETS/'open_01_contracts_openings.png', dpi=190, bbox_inches='tight', pad_inches=.05)
    plt.close(fig)

    seven = [counts[name][0] for name in POLICIES]
    ten = [counts[name][3] for name in POLICIES]
    optimal7, optimal10 = counts['Optimal'][0], counts['Optimal'][3]
    text = (f'On the same {n:,} deals, unrestricted optimal play guarantees '
            f'seven wins on {optimal7:,} deals and ten on {optimal10:,}. '
            f'For $D,R,D_1R,R_1D$, the respective success counts are '
            + ', '.join(map(str, seven)) + ' at seven tricks and '
            + ', '.join(map(str, ten)) + ' at ten. '
            'A switching rule succeeds where both $D$ and $R$ fail on '
            f"{crossovers['7']['either_hybrid_success_both_endpoints_fail']} deals at seven tricks, "
            f"{crossovers['9']['either_hybrid_success_both_endpoints_fail']} at nine, and "
            f"{crossovers['10']['either_hybrid_success_both_endpoints_fail']} at ten. "
            'Averages can hide these gains on individual deals. '
            'The gap to full optimal play also includes following, entry and side-suit '
            'choices, and ignored information; it does not measure timing alone.')
    macros = f'\\newcommand{{\\PolicyN}}{{{n:,}}}\n\\newcommand{{\\PolicyComparisonText}}{{{text}}}\n'
    (ROOT.parent/'generated/open_policy_results.tex').write_text(macros, encoding='utf-8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
