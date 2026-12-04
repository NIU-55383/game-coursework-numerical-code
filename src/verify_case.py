"""Freshly verify the complete ten-versus-nine deal, including all West leads."""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import sys


def restricted_openings(native, hands):
    """All West cards with optimal restricted continuations; scores are NS totals."""
    deal = native.Deal()
    deal.trump, deal.first = 0, 3
    for seat, hand in enumerate(hands):
        for suit in range(4):
            deal.remainCards[seat][suit] = ((hand >> (13*suit)) & 8191) << 2
    result = native.FutureTricks()
    dll = native.library()
    status = dll.SolveBoard(deal, 0, 3, 1, ctypes.byref(result), 0)
    if status != 1:
        message = ctypes.create_string_buffer(256)
        dll.ErrorMessage(status, message)
        raise RuntimeError(f"Restricted DDS status {status}: {message.value!r}")
    values = {}
    for index in range(result.cards):
        ranks = result.equals[index] | (1 << result.rank[index])
        for rank in range(2,15):
            if ranks & (1 << rank):
                values[13*result.suit[index]+rank-2] = 13-result.score[index]
    assert set(values) == {c for c in range(52) if hands[3] & (1 << c)}
    return values


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, default=here)
    parser.add_argument("--output", type=Path, default=here.parent/"generated/case_check.json")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Fresh searches require Windows x64 and the bundled DDS libraries.")
    core = args.src.resolve()
    sys.path.insert(0,str(core))
    import dds_oracle as unrestricted
    import native_oracle as native

    hands = tuple(native.CASE_HANDS)
    assert len(hands) == 4 and all(hand.bit_count() == 13 for hand in hands)
    assert sum(hands) == (1 << 52)-1
    assert all(not (hands[a] & hands[b]) for a in range(4) for b in range(a))
    full = unrestricted.opening_values(hands)
    draw = restricted_openings(native,hands)
    assert set(full) == set(draw) and len(full) == 13
    assert all(0 <= draw[c] <= full[c] <= 13 for c in full)
    value, restricted = min(full.values()), min(draw.values())
    assert (value,restricted) == (10,9), (value,restricted)
    assert unrestricted.ns_value(hands,3) == value
    assert native.ns_value(hands,3)[0] == restricted
    label = lambda c: "SHDC"[c//13]+"23456789TJQKA"[c%13]
    result = {
        "case": "complete ten-versus-nine deal before West's opening lead",
        "trump": "spades", "target": 10,
        "V": value, "V_D": restricted, "delta_D": value-restricted,
        "opening_cards_checked": 13,
        "openings": [{"card":label(c),"V_after_opening":full[c],
                      "V_D_after_opening":draw[c]} for c in sorted(full)],
        "dll_sha256": {name:hashlib.sha256((core/"vendor"/name).read_bytes()).hexdigest()
                       for name in ("dds.dll","dds_restricted.dll")},
        "note": "Each opening faces its own optimal continuation in each game."
    }
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))


if __name__ == "__main__":
    main()
