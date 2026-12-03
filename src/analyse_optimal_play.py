"""Independently replay complete optimal lines and classify NS lead choices."""

from collections import Counter
from pathlib import Path
import csv
import json


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SUITS = "SHDC"
RANKS = "23456789TJQKA"


def names(mask):
    return {
        SUITS[card // 13] + RANKS[card % 13]
        for card in range(52) if mask & (1 << card)
    }


def replay(game):
    hands = [names(mask) for mask in game["hands"]]
    history = [SUITS[card // 13] + RANKS[card % 13] for card in game["history"]]
    assert all(len(hand) == 13 for hand in hands)
    assert len(history) == len(set(history)) == 52
    leader = 3
    wins = []
    for offset in range(0, 52, 4):
        trick = history[offset:offset+4]
        suit = trick[0][0]
        for position, card in enumerate(trick):
            seat = (leader + position) % 4
            assert card in hands[seat]
            followers = {candidate for candidate in hands[seat] if candidate[0] == suit}
            if position and followers:
                assert card in followers
            hands[seat].remove(card)
        trumps = [i for i, card in enumerate(trick) if card[0] == "S"]
        possible = trumps or [i for i, card in enumerate(trick) if card[0] == suit]
        leader = (leader + max(possible, key=lambda i: RANKS.index(trick[i][1]))) % 4
        wins.append(leader)
    assert not any(hands)
    assert wins == game["trick_winners"]
    assert sum(seat % 2 == 0 for seat in wins) == game["ns_tricks"]


def category(row, target):
    trump = int(row["trump_value"]) >= target
    side = int(row["side_value"]) >= target
    if trump and side:
        return "both_classes_have_a_safe_card"
    if trump:
        return "only_trump_class_can_make"
    if side:
        return "only_side_class_can_make"
    return "neither_class_can_make"


def main():
    games = [json.loads(line) for line in (DATA / "optimal_trace_games.jsonl").read_text().splitlines()]
    root_values = {
        row["deal_id"]: int(row["optimal_ns_tricks"])
        for row in csv.DictReader((DATA / "dds_deal_summary.csv").open())
    }
    for game in games:
        replay(game)
        assert game["ns_tricks"] == root_values[game["deal_id"]]
    rows = list(csv.DictReader((DATA / "lead_decisions.csv").open()))
    for row in rows:
        card_values = list(json.loads(row["all_card_total_values"]).values())
        assert max(card_values) == int(row["dd_total_value"])
        assert min(card_values) >= int(row["count_total_bound"])
    both = [row for row in rows if row["trump_value"] != "" and row["side_value"] != ""]
    targets = {}
    per_deal = []
    for target in range(7, 14):
        live = [row for row in rows if int(row["ns_wins"]) < target]
        live_both = [row for row in both if int(row["ns_wins"]) < target]
        makeable = [row for row in live_both if int(row["dd_total_value"]) >= target]
        counts = Counter(category(row, target) for row in live_both)
        makeable_counts = Counter(category(row, target) for row in makeable)
        assert makeable_counts["neither_class_can_make"] == 0
        certified = [row for row in live if int(row["count_total_bound"]) >= target]
        groups = {}
        for row in makeable:
            groups.setdefault(row["deal_id"], Counter())[category(row, target)] += 1
        targets[str(target)] = {
            "live_ns_lead_states": len(live),
            "live_count_certified_states": len(certified),
            "deals_with_a_live_count_certified_state": len({row["deal_id"] for row in certified}),
            "live_states_with_both_lead_classes": len(live_both),
            "live_both_class_categories": dict(counts),
            "makeable_live_states_with_both_lead_classes": len(makeable),
            "makeable_live_categories": dict(makeable_counts),
            "makeable_deals_with_a_trump_required_state": sum(
                group["only_trump_class_can_make"] > 0 for group in groups.values()
            ),
            "makeable_deals_with_a_side_required_state": sum(
                group["only_side_class_can_make"] > 0 for group in groups.values()
            ),
        }
        for deal_id in root_values:
            group = groups.get(deal_id, Counter())
            per_deal.append({
                "deal_id": deal_id, "target": target,
                "optimal_ns_tricks": root_values[deal_id],
                "trump_required_states": group["only_trump_class_can_make"],
                "side_required_states": group["only_side_class_can_make"],
                "both_safe_states": group["both_classes_have_a_safe_card"],
            })
    summary = {
        "full_deals": len(games), "independent_full_replay_cards": 52 * len(games),
        "ns_lead_states": len(rows), "states_with_both_lead_classes": len(both),
        "lead_class_gap_histogram": dict(Counter(
            abs(int(row["trump_value"]) - int(row["side_value"])) for row in both
        )),
        "targets": targets,
        "scope": "All state counts are on one smallest-card-tie-broken exact optimal full-game path per sampled deal. Live means target not already met. A class is safe when at least one card in that class can reach the target under subsequent optimal play.",
        "independent_string_set_replay": "PASS",
        "every_legal_card_value_at_least_count_total_bound": "PASS",
    }
    (DATA / "optimal_lead_summary.json").write_text(json.dumps(summary, indent=2))
    with (DATA / "optimal_lead_by_deal_target.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(per_deal[0]))
        writer.writeheader()
        writer.writerows(per_deal)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
