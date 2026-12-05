"""Rebuild the delta-focused paper figures from the paired 3,000-deal data."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--restricted", type=Path, default=DATA / "restricted_values.csv")
    parser.add_argument("--output", type=Path, default=ROOT.parent / "figures")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output.parent / "generated").mkdir(parents=True, exist_ok=True)
    deals = read_csv(args.data / "dds_deal_summary.csv")
    restricted = read_csv(args.restricted)
    policies = read_csv(args.data / "policy_targets.csv")
    ids = [item["deal_id"] for item in deals]
    lookup = {item["deal_id"]: item for item in restricted}
    assert len(ids) == len(set(ids)) == len(restricted) == len(lookup) == 3000
    assert set(ids) == set(lookup)
    assert all(item["status"] == "exact" for item in restricted)
    full = np.array([int(item["optimal_ns_tricks"]) for item in deals])
    draw = np.array([int(lookup[deal_id]["restricted"]) for deal_id in ids])
    assert all(int(lookup[deal_id]["unrestricted"]) == int(v) for deal_id, v in zip(ids, full))
    assert np.all((0 <= draw) & (draw <= full) & (full <= 13))
    lower = np.array([
        max(max(int(item["t_n"]), int(item["t_s"]))
            - int(item["t_e"]) - int(item["t_w"]), 0)
        for item in deals
    ])
    assert all(int(item["count_floor"]) == int(value) for item, value in zip(deals, lower))
    assert np.all(lower <= draw)
    delta = full - draw
    fit = np.array([int(item["fit"]) for item in deals])
    by_policy = {(item["deal_id"], int(item["policy"])): item for item in policies}
    assert len(by_policy) == len(policies) == 12000
    targets = []
    for r in range(1, 14):
        lost = (draw < r) & (r <= full)
        item = {
            "r": r,
            "full": int((full >= r).sum()),
            "restricted": int((draw >= r).sum()),
            "lost": int(lost.sum()),
        }
        assert item["lost"] == item["full"] - item["restricted"]
        if r >= 7:
            item["fixed_rules"] = {
                name: sum(int(by_policy[deal_id, policy][f"r{r}"]) for deal_id in ids)
                for policy, name in enumerate(("D", "R", "D1R", "R1D"))
            }
            assert item["fixed_rules"]["D"] <= item["restricted"]
            assert all(int(by_policy[deal_id, 0][f"r{r}"]) <= int(vd >= r)
                       for deal_id, vd in zip(ids, draw))
        targets.append(item)
    assert int(delta.sum()) == sum(item["lost"] for item in targets)
    contract_classes = []
    for r in range(7, 14):
        item = {
            "r": r,
            "r <= L": int((r <= lower).sum()),
            "L < r <= V_D": int(((lower < r) & (r <= draw)).sum()),
            "V_D < r <= V": int(((draw < r) & (r <= full)).sum()),
            "V < r": int((full < r).sum()),
        }
        assert sum(value for key, value in item.items() if key != "r") == len(ids)
        assert item["r <= L"] + item["L < r <= V_D"] == targets[r - 1]["restricted"]
        assert item["V_D < r <= V"] == targets[r - 1]["lost"]
        assert len(ids) - item["V < r"] == targets[r - 1]["full"]
        contract_classes.append(item)
    groups = []
    for label, mask in (("8", fit == 8), ("9", fit == 9), (r"$\geq 10$", fit >= 10)):
        values = delta[mask]
        groups.append({
            "fit": label,
            "n": len(values),
            "mean_loss": float(values.mean()),
            "positive": int((values > 0).sum()),
            "histogram": {str(k): int(v) for k, v in sorted(Counter(values).items())},
        })
    count_groups = defaultdict(list)
    for item, value in zip(deals, delta):
        key = tuple(int(item[name]) for name in ("t_n", "t_e", "t_s", "t_w"))
        count_groups[key].append(int(value))
    count_example = count_groups[(4, 2, 4, 3)]
    assert len(count_example) == 210 and sum(value == 0 for value in count_example) == 118
    stats = {
        "n": len(ids), "mean_unrestricted": float(full.mean()),
        "mean_restricted": float(draw.mean()), "mean_delta": float(delta.mean()),
        "positive_delta_count": int((delta > 0).sum()),
        "positive_delta_fraction": float((delta > 0).mean()),
        "sample_maximum_delta": int(delta.max()),
        "delta_histogram": {str(k): int(v) for k, v in sorted(Counter(delta).items())},
        "total_integer_targets_lost": int(delta.sum()),
        "targets": targets, "fit_groups": groups,
        "contract_classes": contract_classes,
        "fixed_count_example": {
            "counts_N_E_S_W": [4, 2, 4, 3], "n": len(count_example),
            "zero_loss": sum(value == 0 for value in count_example),
            "positive_loss": sum(value > 0 for value in count_example),
            "sample_maximum_loss": max(count_example),
        },
        "exact_count_groups_with_both_zero_and_positive_loss": sum(
            min(values) == 0 and max(values) > 0 for values in count_groups.values()),
        "note": "All statistics are empirical under uniform selection from these 3,000 conditioned deals.",
    }
    (args.output.parent / "generated" / "summary.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")

    plt.rcParams.update({
        "font.family": "DejaVu Serif", "mathtext.fontset": "cm", "font.size": 9,
        "axes.labelsize": 9, "axes.titlesize": 9, "xtick.labelsize": 8,
        "ytick.labelsize": 8, "legend.fontsize": 8, "pdf.fonttype": 42,
        "text.color": "black", "axes.labelcolor": "black",
        "xtick.color": "black", "ytick.color": "black",
    })

    def tidy(axis):
        axis.spines[["top", "right"]].set_visible(False)
        axis.grid(axis="y", color=".89", linewidth=.5)
        axis.set_axisbelow(True)

    # Main controlled comparison, wide enough for two paper columns.
    fig, axes = plt.subplots(1, 2, figsize=(7.15, 2.34), gridspec_kw={"width_ratios": [1.05, 1]})
    rs = np.arange(7, 14)
    axes[0].plot(rs, [(full >= r).mean() * 100 for r in rs], "o-", color="black",
                 markersize=3.5, linewidth=1.35, label=r"Unrestricted $V$")
    axes[0].plot(rs, [(draw >= r).mean() * 100 for r in rs], "s--", color="black",
                 markersize=3.1, linewidth=1.15, markerfacecolor="white", label=r"Draw-first optimum $V_D$")
    axes[0].fill_between(rs, [(draw >= r).mean() * 100 for r in rs],
                         [(full >= r).mean() * 100 for r in rs], color=".9", zorder=0)
    axes[0].set(xlabel=r"Contract target $r$", ylabel="Guaranteed contracts (%)",
                xticks=rs, yticks=np.arange(0, 101, 20), ylim=(0, 100),
                title="(a) Same deals, optimal play in both games")
    axes[0].legend(frameon=False, loc="upper right", handlelength=2)
    xs = np.arange(int(delta.max()) + 1)
    counts = np.array([(delta == k).sum() for k in xs])
    bars = axes[1].bar(xs, counts / 30, width=.67, color=".8", edgecolor="black", linewidth=.65)
    for bar, count in zip(bars, counts):
        axes[1].annotate(f"{count:,}", (bar.get_x() + bar.get_width() / 2, bar.get_height()),
                         xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=8)
    axes[1].set(xlabel=r"Guaranteed tricks lost, $\Delta_D$", ylabel="Deals (%)",
                xticks=xs, ylim=(0, 69), title="(b) Cost of the draw-first restriction")
    for axis in axes:
        tidy(axis)
    fig.tight_layout(pad=.4, w_pad=1.5)
    fig.savefig(args.output / "delta_contracts.pdf", bbox_inches="tight")
    fig.savefig(args.output / "delta_contracts.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # A one-column conditional display, with the denominator next to each fit.
    fig, axis = plt.subplots(figsize=(3.45, 2.30))
    x = np.arange(3)
    bottom = np.zeros(3)
    for predicate, label, color, hatch in (
        (lambda d: d == 0, r"$\Delta_D=0$", "white", None),
        (lambda d: d == 1, r"$\Delta_D=1$", ".72", None),
        (lambda d: d >= 2, r"$\Delta_D\geq2$", ".35", "///"),
    ):
        y = np.array([predicate(delta[mask]).mean() * 100
                      for mask in (fit == 8, fit == 9, fit >= 10)])
        axis.bar(x, y, width=.58, bottom=bottom, color=color, edgecolor="black", linewidth=.6,
                 label=label, hatch=hatch)
        bottom += y
    labels = [f"{g['fit']}\n$n={g['n']:,}$" for g in groups]
    axis.set(xticks=x, xticklabels=labels, ylim=(0, 101), yticks=np.arange(0, 101, 25),
             xlabel="Initial North--South trump count", ylabel="Deals within the group (%)")
    axis.legend(frameon=False, ncol=3, loc="lower center", bbox_to_anchor=(.5, 1.02),
                columnspacing=.9, handlelength=1.1, handletextpad=.35, fontsize=8)
    tidy(axis)
    fig.tight_layout(pad=.35)
    fig.savefig(args.output / "delta_costs.pdf", bbox_inches="tight")
    fig.savefig(args.output / "delta_costs.png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
