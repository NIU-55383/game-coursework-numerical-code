"""Solve all legal opening leads for complete public bridge deals."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import argparse
import csv
import hashlib
import json
import time

import dds_oracle as dds


ROOT = Path(__file__).resolve().parent
SPADES = (1 << 13) - 1
RANKS = "23456789TJQKA"
SUITS = "SHDC"


def card_name(card):
    return SUITS[card // 13] + RANKS[card % 13]


def load_records(source, count):
    """Read the canonical complete N/E/S/W hands."""
    records = []
    with source.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            record = {"deal_id": row["deal_id"], "hands": row["hands"]}
            hands = record["hands"]
            if (len(hands) != 4
                    or not all(isinstance(h, int) and h >= 0 and h.bit_count() == 13 for h in hands)
                    or (hands[0] | hands[1] | hands[2] | hands[3]) != (1 << 52) - 1):
                raise ValueError("Expected four disjoint thirteen-card hands: " + str(record["deal_id"]))
            records.append(record)
            if len(records) == count:
                break
    if len(records) != count:
        raise ValueError("Requested {} deals, found {} in {}".format(count, len(records), source))
    if len({record["deal_id"] for record in records}) != len(records):
        raise ValueError("Duplicate deal_id in source")
    return records


def solve_shard(arguments):
    records, destination = arguments
    results = []
    openings = []
    started = time.perf_counter()
    for record in records:
        hands = tuple(record["hands"])
        assert all(h.bit_count() == 13 for h in hands)
        assert sum(h.bit_count() for h in hands) == 52
        assert hands[0] | hands[1] | hands[2] | hands[3] == (1 << 52) - 1
        values = dds.opening_values(hands)
        value = min(values.values())
        assert dds.ns_value(hands, 3) == value
        counts = [(h & SPADES).bit_count() for h in hands]
        count = max(0, max(counts[0], counts[2]) - counts[1] - counts[3])
        assert value >= count
        results.append({
            "deal_id": record["deal_id"],
            "t_n": counts[0], "t_e": counts[1],
            "t_s": counts[2], "t_w": counts[3],
            "fit": counts[0] + counts[2],
            "count_floor": count,
            "optimal_ns_tricks": value,
            "max_ns_tricks_over_openings": max(values.values()),
            "opening_swing": max(values.values()) - value,
            "optimal_defensive_openings": sum(v == value for v in values.values()),
            "legal_openings": len(values),
        })
        for card, score in sorted(values.items()):
            openings.append({
                "deal_id": record["deal_id"], "lead_card": card,
                "lead": card_name(card), "optimal_ns_tricks": score,
                "optimal_for_defence": int(score == value),
            })
    prefix = Path(destination) / records[0]["deal_id"]
    for rows, suffix in ((results, "_summary.csv"), (openings, "_openings.csv")):
        with prefix.with_name(prefix.name + suffix).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return {
        "deals": len(results), "openings": len(openings),
        "seconds": time.perf_counter() - started,
    }


def merge(paths, target):
    with target.open("w", newline="", encoding="utf-8") as output:
        for index, path in enumerate(paths):
            with path.open(encoding="utf-8") as source:
                if index:
                    next(source)
                output.write(source.read())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--deals", type=int, default=3000)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--shard-size", type=int, default=100)
    parser.add_argument("--source-deals", type=Path, default=ROOT / "data/deals.jsonl",
                        help="Canonical complete NESW hands, before West's opening")
    parser.add_argument("--output", type=Path, default=ROOT / "data",
                        help="Output directory; use a new directory to preserve published results")
    args = parser.parse_args()
    if min(args.deals, args.workers, args.shard_size) < 1:
        parser.error("--deals, --workers and --shard-size must be positive")
    source = args.source_deals
    records = load_records(source, args.deals)
    destination = args.output
    destination.mkdir(parents=True, exist_ok=True)
    shards = destination / "dds_shards"
    shards.mkdir(exist_ok=True)
    deals_output = destination / "deals.jsonl"
    if source.resolve() != deals_output.resolve():
        deals_output.write_text(
            "\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8"
        )
    started = time.perf_counter()
    done = []
    jobs = [
        (records[i:i + args.shard_size], str(shards))
        for i in range(0, len(records), args.shard_size)
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        for future in as_completed([executor.submit(solve_shard, job) for job in jobs]):
            done.append(future.result())
            print(json.dumps({
                "completed_deals": sum(item["deals"] for item in done),
                "opening_values": sum(item["openings"] for item in done),
                "seconds": time.perf_counter() - started,
            }), flush=True)
    # Merge only this run's requested shards; stale generated files are ignored.
    prefixes=[shards / records[i]["deal_id"] for i in range(0,len(records),args.shard_size)]
    merge([p.with_name(p.name+"_summary.csv") for p in prefixes], destination / "dds_deal_summary.csv")
    merge([p.with_name(p.name+"_openings.csv") for p in prefixes], destination / "opening_values.csv")
    rows = list(csv.DictReader((destination / "dds_deal_summary.csv").open()))
    metadata = {
        "deals": len(records), "all_legal_opening_values": 13 * len(records),
        "start": "Four public thirteen-card hands, South declarer, spades trump, before West's opening lead",
        "source": str(source),
        "source_format": "complete N/E/S/W hand masks",
        "distribution": "Canonical seed-20261109 conditional-uniform cohort: NS spade fit at least eight. All opening leads are optimized.",
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "native_solver": dds.solver_info(),
        "dll_sha256": hashlib.sha256(dds.DLL_PATH.read_bytes()).hexdigest(),
        "methods": "SolveBoard target=0 solutions=3 mode=1, expand equivalent rank groups; next-player-side score converted to NS; all opening values reduced by minimum.",
        "full_deal_value_crosschecks": len(records),
        "optimal_ns_trick_histogram": dict(Counter(row["optimal_ns_tricks"] for row in rows)),
        "opening_swing_histogram": dict(Counter(row["opening_swing"] for row in rows)),
        "workers": args.workers, "dds_threads_per_worker": 1,
        "elapsed_seconds": time.perf_counter() - started,
        "status": "PASS",
    }
    (destination / "dds_metadata.json").write_text(json.dumps(metadata, indent=2))
    print(json.dumps(metadata, indent=2), flush=True)


if __name__ == "__main__":
    main()
