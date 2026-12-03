"""Replay one exact optimal full-game path and all its NS lead alternatives."""

from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import argparse
import csv
import json
import time

import dds_oracle as dds


ROOT = Path(__file__).resolve().parent
SPADES = (1 << 13) - 1
SUIT_MASKS = tuple(SPADES << (13 * suit) for suit in range(4))


def cards(mask):
    return [i for i in range(52) if mask & (1 << i)]


def legal(hand, trick):
    if not trick:
        return cards(hand)
    follow = hand & SUIT_MASKS[trick[0] // 13]
    return cards(follow or hand)


def winner(leader, trick):
    trumps = [i for i, card in enumerate(trick) if card // 13 == 0]
    candidates = trumps or [i for i, card in enumerate(trick) if card // 13 == trick[0] // 13]
    return (leader + max(candidates, key=lambda i: trick[i] % 13)) % 4


def trace_game(record, initial_value):
    hands = record["hands"].copy()
    assert all(hand.bit_count() == 13 for hand in hands)
    leader = 3
    trick = []
    history = []
    winners = []
    ns_wins = 0
    decisions = []
    calls = 0
    while any(hands):
        seat = (leader + len(trick)) % 4
        values = dds.ns_moves(hands, leader, trick)
        calls += 1
        assert set(values) == set(legal(hands[seat], trick))
        best = max(values.values()) if seat % 2 == 0 else min(values.values())
        assert ns_wins + best == initial_value
        chosen = min(card for card, value in values.items() if value == best)
        if not trick and seat % 2 == 0:
            counts = [(h & SPADES).bit_count() for h in hands]
            count = max(0, max(counts[0], counts[2]) - counts[1] - counts[3])
            trump_values = [v for c, v in values.items() if c // 13 == 0]
            side_values = [v for c, v in values.items() if c // 13 != 0]
            decisions.append({
                "deal_id": record["deal_id"],
                "completed_tricks": len(winners),
                "leader": leader,
                "ns_wins": ns_wins,
                "t_n": counts[0], "t_e": counts[1],
                "t_s": counts[2], "t_w": counts[3],
                "count_floor": count,
                "count_total_bound": ns_wins + count,
                "dd_total_value": initial_value,
                "trump_value": ns_wins + max(trump_values) if trump_values else None,
                "side_value": ns_wins + max(side_values) if side_values else None,
                "legal_trump_cards": len(trump_values),
                "legal_side_cards": len(side_values),
                "selected_card": chosen,
                "all_card_total_values": json.dumps(
                    {str(card): ns_wins + value for card, value in sorted(values.items())},
                    separators=(",", ":"),
                ),
            })
        hands[seat] ^= 1 << chosen
        history.append(chosen)
        trick.append(chosen)
        if len(trick) == 4:
            leader = winner(leader, trick)
            winners.append(leader)
            ns_wins += int(leader % 2 == 0)
            trick = []
    assert len(history) == len(set(history)) == 52
    assert len(winners) == 13 and ns_wins == initial_value
    return {
        "deal_id": record["deal_id"], "hands": record["hands"],
        "opening": history[0], "history": history,
        "trick_winners": winners, "ns_tricks": ns_wins,
        "dds_calls": calls,
    }, decisions


def solve_shard(arguments):
    records, root_values, destination = arguments
    prefix = Path(destination) / records[0]["deal_id"]
    games = []
    decisions = []
    begin = time.perf_counter()
    for record in records:
        game, leads = trace_game(record, root_values[record["deal_id"]])
        games.append(game)
        decisions.extend(leads)
    prefix.with_name(prefix.name + "_trace.jsonl").write_text(
        "\n".join(json.dumps(game) for game in games) + "\n", encoding="utf-8"
    )
    if decisions:
        with prefix.with_name(prefix.name + "_leads.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(decisions[0]))
            writer.writeheader()
            writer.writerows(decisions)
    return {
        "deals": len(games), "lead_decisions": len(decisions),
        "dds_calls": sum(game["dds_calls"] for game in games),
        "seconds": time.perf_counter() - begin,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--deals", type=int, default=20)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--shard-size", type=int, default=20)
    parser.add_argument("--output", type=Path, default=ROOT / "data/optimal_pilot")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    shards = args.output / "optimal_trace_shards"
    shards.mkdir(exist_ok=True)
    records = [json.loads(line) for line in (ROOT / "data/deals.jsonl").read_text().splitlines()[:args.deals]]
    values = {
        row["deal_id"]: int(row["optimal_ns_tricks"])
        for row in csv.DictReader((ROOT / "data/dds_deal_summary.csv").open())
    }
    begin = time.perf_counter()
    finished = []
    jobs = [
        (records[i:i+args.shard_size], values, str(shards))
        for i in range(0, len(records), args.shard_size)
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        for future in as_completed([executor.submit(solve_shard, job) for job in jobs]):
            finished.append(future.result())
            print(json.dumps({
                "completed_deals": sum(row["deals"] for row in finished),
                "ns_lead_decisions": sum(row["lead_decisions"] for row in finished),
                "seconds": time.perf_counter() - begin,
            }), flush=True)
    for pattern, filename, header in (
        ("*_trace.jsonl", "optimal_trace_games.jsonl", False),
        ("*_leads.csv", "lead_decisions.csv", True),
    ):
        with (args.output / filename).open("w", encoding="utf-8", newline="") as output:
            for i, path in enumerate(sorted(shards.glob(pattern))):
                with path.open(encoding="utf-8") as stream:
                    if header and i:
                        next(stream)
                    output.write(stream.read())
    metadata = {
        "deals": len(records),
        "full_game_traces": sum(row["deals"] for row in finished),
        "ns_lead_decisions": sum(row["lead_decisions"] for row in finished),
        "dds_calls": sum(row["dds_calls"] for row in finished),
        "cards_per_trace": 52, "completed_tricks_per_trace": 13,
        "selection": "At each deal choose a worst West opening, then both teams choose exact optimal actions. Resolve every tie by smallest card id.",
        "lead_values": "NS total tricks under exact optimal continuation after each legal NS lead, including wins already taken",
        "scope": "Lead-state statistics describe one fixed tie-broken optimal path per full deal, not every reachable state.",
        "root_values_equal_all_completed_trace_scores": "PASS",
        "all_legal_card_sets_checked_against_DDS": "PASS",
        "elapsed_seconds": time.perf_counter() - begin,
    }
    (args.output / "optimal_trace_metadata.json").write_text(json.dumps(metadata, indent=2))
    print(json.dumps(metadata, indent=2), flush=True)


if __name__ == "__main__":
    main()
