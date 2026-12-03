"""Independently aggregate complete, public-card bridge experiments.

The deal is the sampling unit for opening and initial-certificate results.
The selected trace is one exact optimal path per deal, with a worst opening
and smallest-card tie breaks. Lead-state frequencies are descriptive on
those paths; they are not frequencies over every reachable state.

Run with the Python environment containing matplotlib:
    python output/bridge_open_card/analyse_open_results.py
"""

from collections import Counter, defaultdict
from pathlib import Path
import csv
import hashlib
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
ASSETS = ROOT.parent / "figures"
TRUMPS = (1 << 13) - 1
TARGETS = range(7, 14)
SUMMARY_PATH = DATA / "open_summary.json"


def csv_rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def json_lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def count_floor(hands):
    lengths = [(hand & TRUMPS).bit_count() for hand in hands]
    return max(0, max(lengths[0], lengths[2]) - lengths[1] - lengths[3])


def unmatched_trumps(hand, opponents):
    """Independent augmenting-path matching, rather than solver's greedy rule."""
    own = [card for card in range(13) if hand & (1 << card)]
    enemy = [card for card in range(13) if opponents & (1 << card)]
    matched = {}

    def augment(card, visited):
        for higher in enemy:
            if higher <= card or higher in visited:
                continue
            visited.add(higher)
            if higher not in matched or augment(matched[higher], visited):
                matched[higher] = card
                return True
        return False

    maximum_matching = sum(augment(card, set()) for card in own)
    return len(own) - maximum_matching


def rank_floor(hands):
    opponents = hands[1] | hands[3]
    return max(unmatched_trumps(hands[seat], opponents) for seat in (0, 2))


def winner(leader, trick):
    """Compare trumps, then the led suit, independently of DDS."""
    led_suit = trick[0] // 13
    winning_offset = max(
        range(4),
        key=lambda offset: (
            2 if trick[offset] < 13 else
            1 if trick[offset] // 13 == led_suit else 0,
            trick[offset] % 13,
        ),
    )
    return (leader + winning_offset) % 4


def replay_trace(game, initial_hands):
    """Return all thirteen trick-start states, checking all 52 plays."""
    assert game["hands"] == initial_hands
    hands = initial_hands.copy()
    history = game["history"]
    assert len(history) == len(set(history)) == 52
    leader = 3
    wins = 0
    states = []
    observed_winners = []
    for completed in range(13):
        states.append({
            "completed_tricks": completed,
            "leader": leader,
            "ns_wins": wins,
            "hands": hands.copy(),
            "count_floor": count_floor(hands),
            "count_total_bound": wins + count_floor(hands),
        })
        trick = history[4 * completed:4 * completed + 4]
        for position, card in enumerate(trick):
            seat = (leader + position) % 4
            assert hands[seat] & (1 << card)
            if position:
                suit_mask = TRUMPS << (13 * (trick[0] // 13))
                followers = hands[seat] & suit_mask
                assert not followers or followers & (1 << card)
            hands[seat] ^= 1 << card
        leader = winner(leader, trick)
        observed_winners.append(leader)
        wins += int(leader % 2 == 0)
    assert not any(hands)
    assert observed_winners == game["trick_winners"]
    assert wins == game["ns_tricks"]
    return states


def category(row, target):
    safe_trump = int(row["trump_value"]) >= target
    safe_side = int(row["side_value"]) >= target
    if safe_trump and safe_side:
        return "both_classes_safe"
    if safe_side:
        return "side_lead_required"
    if safe_trump:
        return "trump_lead_required"
    return "neither_class_safe"


def fraction(numerator, denominator):
    return numerator / denominator if denominator else None


def analyse():
    deals = {row["deal_id"]: row for row in json_lines(DATA / "deals.jsonl")}
    rows = csv_rows(DATA / "dds_deal_summary.csv")
    assert len(rows) == len(deals) == len({row["deal_id"] for row in rows})
    by_deal = {row["deal_id"]: row for row in rows}
    opening_rows = csv_rows(DATA / "opening_values.csv")
    openings = defaultdict(list)
    for row in opening_rows:
        openings[row["deal_id"]].append(row)
    assert set(openings) == set(deals)
    for deal_id, deal in deals.items():
        hands = deal["hands"]
        assert all(hand.bit_count() == 13 for hand in hands)
        assert hands[0] | hands[1] | hands[2] | hands[3] == (1 << 52) - 1
        row = by_deal[deal_id]
        observed = openings[deal_id]
        assert len(observed) == 13
        cards = {int(item["lead_card"]) for item in observed}
        assert cards == {card for card in range(52) if hands[3] & (1 << card)}
        values = [int(item["optimal_ns_tricks"]) for item in observed]
        lower, upper = min(values), max(values)
        assert lower == int(row["optimal_ns_tricks"])
        assert upper == int(row["max_ns_tricks_over_openings"])
        assert upper - lower == int(row["opening_swing"])
        assert values.count(lower) == int(row["optimal_defensive_openings"])
        for item in observed:
            assert int(item["optimal_for_defence"]) == int(int(item["optimal_ns_tricks"]) == lower)
        counts = [(hand & TRUMPS).bit_count() for hand in hands]
        assert counts == [int(row["t_" + seat]) for seat in ("n", "e", "s", "w")]
        assert counts[0] + counts[2] == int(row["fit"])
        assert count_floor(hands) == int(row["count_floor"])
        assert rank_floor(hands) == int(row["rank_floor"])
        assert lower >= int(row["rank_floor"]) >= int(row["count_floor"])

    games = json_lines(DATA / "optimal_trace_games.jsonl")
    assert len(games) == len(deals) == len({game["deal_id"] for game in games})
    all_starts = {}
    ns_starts = {}
    for game in games:
        deal_id = game["deal_id"]
        assert game["ns_tricks"] == int(by_deal[deal_id]["optimal_ns_tricks"])
        assert game["opening"] == game["history"][0]
        minimum_openings = [
            int(row["lead_card"]) for row in openings[deal_id]
            if int(row["optimal_for_defence"])
        ]
        assert game["opening"] == min(minimum_openings)
        states = replay_trace(game, deals[deal_id]["hands"])
        for state in states:
            key = (deal_id, state["completed_tricks"])
            all_starts[key] = state
            assert state["count_total_bound"] <= game["ns_tricks"]
            if state["leader"] % 2 == 0:
                ns_starts[key] = state

    leads = csv_rows(DATA / "lead_decisions.csv")
    assert len(leads) == len(ns_starts)
    assert len(leads) == len({(row["deal_id"], int(row["completed_tricks"])) for row in leads})
    for row in leads:
        key = (row["deal_id"], int(row["completed_tricks"]))
        state = ns_starts[key]
        for field in ("leader", "ns_wins", "count_floor", "count_total_bound"):
            assert int(row[field]) == state[field]
        assert int(row["dd_total_value"]) == int(by_deal[row["deal_id"]]["optimal_ns_tricks"])
        card_values = {int(card): value for card, value in json.loads(row["all_card_total_values"]).items()}
        legal_cards = {card for card in range(52) if state["hands"][state["leader"]] & (1 << card)}
        assert set(card_values) == legal_cards
        assert max(card_values.values()) == int(row["dd_total_value"])
        assert min(card_values.values()) >= state["count_total_bound"]
        selected = min(card for card, value in card_values.items() if value == max(card_values.values()))
        assert int(row["selected_card"]) == selected
        for prefix, suit_test in (("trump", lambda card: card < 13), ("side", lambda card: card >= 13)):
            values = [value for card, value in card_values.items() if suit_test(card)]
            assert len(values) == int(row["legal_" + prefix + "_cards"])
            assert (int(row[prefix + "_value"]) if row[prefix + "_value"] else None) == (max(values) if values else None)

    previous = json.loads((DATA / "optimal_lead_summary.json").read_text(encoding="utf-8"))
    target_results = {}
    for target in TARGETS:
        makeable = {row["deal_id"] for row in rows if int(row["optimal_ns_tricks"]) >= target}
        favourable = {row["deal_id"] for row in rows if int(row["max_ns_tricks_over_openings"]) >= target}
        initial_count = {row["deal_id"] for row in rows if int(row["count_floor"]) >= target}
        initial_rank = {row["deal_id"] for row in rows if int(row["rank_floor"]) >= target}
        ever = {
            key[0] for key, state in all_starts.items()
            if state["ns_wins"] < target <= state["count_total_bound"]
        }
        ever_ns = {
            key[0] for key, state in ns_starts.items()
            if state["ns_wins"] < target <= state["count_total_bound"]
        }
        assert initial_count <= ever <= makeable
        assert initial_count <= initial_rank <= makeable
        uniform_successes = sum(int(row["optimal_ns_tricks"]) >= target for row in opening_rows)
        both_live = [
            row for row in leads
            if int(row["ns_wins"]) < target
            and row["trump_value"] and row["side_value"]
        ]
        both_live_makeable = [row for row in both_live if int(row["dd_total_value"]) >= target]
        categories = Counter(category(row, target) for row in both_live_makeable)
        assert not categories["neither_class_safe"]
        cats = {name: categories[name] for name in (
            "both_classes_safe", "side_lead_required", "trump_lead_required"
        )}
        assert sum(cats.values()) == len(both_live_makeable)
        prior_target = previous["targets"][str(target)]
        assert len(ever_ns) == prior_target["deals_with_a_live_count_certified_state"]
        assert len(both_live_makeable) == prior_target["makeable_live_states_with_both_lead_classes"]
        for new, old in (
            ("both_classes_safe", "both_classes_have_a_safe_card"),
            ("side_lead_required", "only_side_class_can_make"),
            ("trump_lead_required", "only_trump_class_can_make"),
        ):
            assert cats[new] == prior_target["makeable_live_categories"][old]
        target_results[str(target)] = {
            "deals_denominator": len(deals),
            "full_minimax_makeable_count": len(makeable),
            "full_minimax_makeable_rate": fraction(len(makeable), len(deals)),
            "uniform_opening_success_count": uniform_successes,
            "uniform_opening_denominator": len(opening_rows),
            "uniform_opening_success_rate": fraction(uniform_successes, len(opening_rows)),
            "favourable_opening_makeable_count": len(favourable),
            "favourable_opening_makeable_rate": fraction(len(favourable), len(deals)),
            "opening_decisive_deal_count": len(favourable - makeable),
            "opening_decisive_deal_rate": fraction(len(favourable - makeable), len(deals)),
            "initial_count_certified_count": len(initial_count),
            "initial_count_certified_rate_all_deals": fraction(len(initial_count), len(deals)),
            "initial_count_certified_fraction_of_makeable": fraction(len(initial_count), len(makeable)),
            "initial_rank_certified_count": len(initial_rank),
            "initial_rank_certified_rate_all_deals": fraction(len(initial_rank), len(deals)),
            "initial_rank_certified_fraction_of_makeable": fraction(len(initial_rank), len(makeable)),
            "ever_live_count_certified_deal_count": len(ever),
            "ever_live_count_certified_fraction_of_makeable": fraction(len(ever), len(makeable)),
            "ever_live_count_certified_ns_lead_only_count": len(ever_ns),
            "lead_state_denominator": len(both_live_makeable),
            "lead_state_counts": cats,
            "lead_state_fractions": {
                name: fraction(count, len(both_live_makeable)) for name, count in cats.items()
            },
        }

    source_names = [
        "dds_deal_summary.csv", "opening_values.csv", "deals.jsonl",
        "lead_decisions.csv", "optimal_trace_games.jsonl", "optimal_lead_summary.json",
    ]
    value_histogram = Counter(int(row["optimal_ns_tricks"]) for row in rows)
    swing_histogram = Counter(int(row["opening_swing"]) for row in rows)
    summary = {
        "sample": {
            "deals": len(deals), "legal_opening_values": len(opening_rows),
            "conditioning": "NS spade fit at least eight; same 3000 complete original deals",
            "game": "Four public thirteen-card hands, South declarer, spades trump, before West opens",
            "mean_full_minimax_ns_tricks": sum(int(row["optimal_ns_tricks"]) for row in rows) / len(rows),
            "mean_uniform_opening_ns_tricks": sum(int(row["optimal_ns_tricks"]) for row in opening_rows) / len(opening_rows),
            "mean_favourable_opening_ns_tricks": sum(int(row["max_ns_tricks_over_openings"]) for row in rows) / len(rows),
            "full_minimax_value_histogram": dict(sorted(value_histogram.items())),
            "opening_swing_histogram": dict(sorted(swing_histogram.items())),
            "deals_with_nonzero_opening_swing": sum(count for swing, count in swing_histogram.items() if swing),
            "fraction_with_nonzero_opening_swing": fraction(sum(count for swing, count in swing_histogram.items() if swing), len(deals)),
            "initial_count_floor_histogram": dict(sorted(Counter(int(row["count_floor"]) for row in rows).items())),
            "initial_rank_floor_histogram": dict(sorted(Counter(int(row["rank_floor"]) for row in rows).items())),
        },
        "trace_scope": {
            "full_game_traces": len(games),
            "independently_replayed_cards": 52 * len(games),
            "all_trick_start_states": len(all_starts),
            "ns_lead_states": len(leads),
            "selection": "One fixed exact optimal trace per deal: a worst opening, then exact optimal play by both teams; smallest card id breaks every tie",
            "count_certificate": "At any trick start (including defensive leads), w < r <= w + max(0, max(t_N,t_S)-t_E-t_W); initial state is included. The current-trick-restored count bound is constant within an unfinished trick, so all trick starts suffice.",
            "left_panel_denominator": "Deals with full pre-opening minimax value at least r; this denominator changes with r",
            "right_panel_denominator": "NS lead states on the selected traces with w < r, V >= r, and at least one legal trump and one legal side-suit card",
            "safe_class": "At least one card in that class preserves the target against all subsequent optimal defence",
            "limitation": "State proportions describe these selected traces, not all reachable states, independent random states, or frequencies in human bridge play",
        },
        "targets": target_results,
        "verification": {
            "all_39000_opening_values_independently_reduced": "PASS",
            "initial_count_floors_recomputed_from_hands": "PASS",
            "initial_rank_bounds_independent_augmenting_path_matching": "PASS",
            "all_3000_complete_traces_independently_replayed": "PASS",
            "all_23633_lead_states_reconstructed_and_checked": "PASS",
            "all_legal_card_values_checked_against_count_lower_bound": "PASS",
            "target_categories_crosschecked_against_optimal_lead_summary": "PASS",
        },
        "source_sha256": {name: hashlib.sha256((DATA / name).read_bytes()).hexdigest() for name in source_names},
    }
    return summary


def make_figure(summary):
    """A full-width, monochrome, two-panel journal figure."""
    plt.rcParams.update({
        "font.family": "serif", "font.serif": ["DejaVu Serif"],
        "font.size": 8.0, "axes.titlesize": 8.8, "axes.labelsize": 8.0,
        "xtick.labelsize": 7.2, "ytick.labelsize": 7.4,
        "legend.fontsize": 7.2, "text.color": "black", "axes.labelcolor": "black",
        "xtick.color": "black", "ytick.color": "black", "axes.edgecolor": "black",
        "pdf.fonttype": 42, "ps.fonttype": 42, "hatch.linewidth": 0.55,
    })
    fig, axes = plt.subplots(1, 2, figsize=(7.05, 3.16), gridspec_kw={"wspace": 0.29})
    targets = list(TARGETS)
    results = [summary["targets"][str(target)] for target in targets]
    ax = axes[0]
    initial = [row["initial_count_certified_fraction_of_makeable"] for row in results]
    later = [row["ever_live_count_certified_fraction_of_makeable"] for row in results]
    ax.bar(targets, later, width=0.62, color="0.80", edgecolor="black", linewidth=0.65,
           hatch="//", label="At least once on selected trace", zorder=3)
    ax.plot(targets, initial, color="black", marker="s", markersize=4.2, markerfacecolor="white",
            linewidth=0.8, label="At the deal start", zorder=4, clip_on=False)
    for target, value in zip(targets, later):
        ax.text(target, value + 0.012, f"{100 * value:.1f}%", ha="center", va="bottom", fontsize=7)
    ax.annotate("3 deals", xy=(7, initial[0]), xytext=(6.82, 0.073), fontsize=6.8,
                ha="center", arrowprops={"arrowstyle": "-", "color": "black", "lw": 0.6})
    ax.annotate("1 deal", xy=(8, initial[1]), xytext=(8.2, 0.075), fontsize=6.8,
                ha="center", arrowprops={"arrowstyle": "-", "color": "black", "lw": 0.6})
    ax.set(ylabel="Fraction of makeable deals", ylim=(0, 0.57))
    ax.set_xticks(targets, [f"{target}\n{row['full_minimax_makeable_count']:,}" for target, row in zip(targets, results)])
    ax.set_xlabel("Target $r$\nMakeable-deal denominator")
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.set_yticks([0, .1, .2, .3, .4, .5])
    # Put legends above plotting regions, leaving the data uncluttered.
    handles, labels = ax.get_legend_handles_labels()
    ax.legend(handles[::-1], labels[::-1], loc="lower left", bbox_to_anchor=(-0.025, 1.035),
              frameon=False, borderaxespad=0, handlelength=1.8, labelspacing=.35)

    ax = axes[1]
    classes = (
        ("both_classes_safe", "Both classes safe", "0.82", ""),
        ("side_lead_required", "Side lead required", "white", "///"),
        ("trump_lead_required", "Trump lead required", "0.25", "xx"),
    )
    bottoms = [0.0] * len(targets)
    for key, label, colour, hatch in classes:
        heights = [row["lead_state_fractions"][key] for row in results]
        ax.bar(targets, heights, bottom=bottoms, width=0.62,
               color=colour, edgecolor="black", linewidth=0.55, hatch=hatch, label=label, zorder=3)
        bottoms = [bottom + height for bottom, height in zip(bottoms, heights)]
    assert all(abs(value - 1) < 1e-12 for value in bottoms)
    ax.set(ylabel="Fraction of eligible lead states", ylim=(0, 1.045))
    ax.set_xticks(targets, [f"{target}\n{row['lead_state_denominator']:,}" for target, row in zip(targets, results)])
    ax.set_xlabel("Target $r$\nEligible-state denominator")
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.set_yticks([0, .2, .4, .6, .8, 1])
    ax.legend(loc="lower left", bbox_to_anchor=(-0.025, 1.035), frameon=False,
              borderaxespad=0, handlelength=1.8, labelspacing=.35)
    for axis in axes:
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)
        axis.set_axisbelow(True)
        axis.grid(axis="y", color="0.87", linewidth=0.45)
        axis.tick_params(axis="x", length=0, pad=5)
    fig.subplots_adjust(left=.075, right=.99, top=.685, bottom=.24)
    # Figure coordinates keep the titles above both the two- and three-row legends.
    fig.text(.273, .95, "(a) When does the count bound suffice?",
             ha="center", va="top", fontsize=8.8)
    fig.text(.782, .95, "(b) Which lead class preserves the target?",
             ha="center", va="top", fontsize=8.8)
    fig.text(.5, .015,
             "One fixed optimal trace per deal; counts are not frequencies over all reachable states.",
             ha="center", va="bottom", fontsize=7.2)
    ASSETS.mkdir(parents=True, exist_ok=True)
    for suffix, options in (("pdf", {}), ("png", {"dpi": 240})):
        fig.savefig(ASSETS / ("open_02_counts_timing." + suffix), **options)
    plt.close(fig)


def main():
    summary = analyse()
    summary["figure2_caption"] = (
        "Count certificates and target-preserving lead classes in 3000 complete public-card deals. "
        "(a) Among deals whose pre-opening minimax value is at least r, the proportion certified by the "
        "count bound initially and at least once on the selected optimal trace while the target is still "
        "unmet. All trick-start states, including defensive leads, are checked; the target-dependent "
        "makeable-deal denominators appear below the targets. (b) At live, makeable NS lead states with "
        "both a trump and side-suit card legal, a lead class is safe if some card in it preserves the "
        "target. The stacks distinguish both classes safe, only side leads safe, and only trump leads "
        "safe. Eligible-state denominators appear below the targets. There is one fixed exact optimal "
        "trace per deal, starting with a worst opening and using smallest-card tie breaks; these are "
        "trace statistics, not frequencies over all reachable states."
    )
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    make_figure(summary)
    print("r  worst  uniform  favourable  opening-decisive  initial-count/rank  ever-live  lead-categories")
    for target in TARGETS:
        row = summary["targets"][str(target)]
        cats = row["lead_state_counts"]
        print(
            f"{target:2d} {row['full_minimax_makeable_count']:5d} "
            f"{row['uniform_opening_success_rate']:.6f} "
            f"{row['favourable_opening_makeable_count']:5d} "
            f"{row['opening_decisive_deal_count']:5d} "
            f"{row['initial_count_certified_count']}/{row['initial_rank_certified_count']} "
            f"{row['ever_live_count_certified_deal_count']:5d} "
            f"{cats['both_classes_safe']}/{cats['side_lead_required']}/{cats['trump_lead_required']}"
        )
    print(f"Summary: {SUMMARY_PATH}")
    print(f"Figure: {ASSETS / 'open_02_counts_timing.pdf'}")


if __name__ == "__main__":
    main()
