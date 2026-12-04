"""Independently enumerate the small games used to validate the restricted DDS."""
from __future__ import annotations
import argparse
from functools import lru_cache
import json
from pathlib import Path
import random
import sys
sys.dont_write_bytecode = True

TRUMPS = (1 << 13)-1
SUITS = tuple(TRUMPS << (13*s) for s in range(4))


def exhaustive(hands, restricted):
    """Plain legal-card recursion: no DDS bounds, rank equivalence or pruning."""
    @lru_cache(None)
    def recurse(hands, leader, trick):
        if not any(hands):
            return 0
        seat = (leader+len(trick)) % 4
        legal = hands[seat]
        if trick:
            follow = legal & SUITS[trick[0]//13]
            if follow:
                legal = follow
        elif restricted and seat % 2 == 0 and legal & TRUMPS and (hands[1]|hands[3]) & TRUMPS:
            legal &= TRUMPS
        outcomes = []
        while legal:
            bit = legal & -legal
            legal ^= bit
            card = bit.bit_length()-1
            remaining = list(hands)
            remaining[seat] ^= bit
            played = trick+(card,)
            if len(played) == 4:
                led = played[0]//13
                strength = lambda c: (2 if c//13 == 0 else 1 if c//13 == led else 0)*13+c%13
                winner = (leader+max(range(4),key=lambda i:strength(played[i]))) % 4
                outcome = int(winner % 2 == 0)+recurse(tuple(remaining),winner,())
            else:
                outcome = recurse(tuple(remaining),leader,played)
            outcomes.append(outcome)
        return (max if seat % 2 == 0 else min)(outcomes)
    value = recurse(tuple(hands),3,())
    states = recurse.cache_info().currsize
    recurse.cache_clear()
    return value,states


def cases(extended=False):
    # Same constructed four-trick example and two fixed random streams as the
    # original independent audits; all games start before West chooses a lead.
    yield 'mini_order',(24672,515396075520,100669440,25165848)
    rng = random.Random(20261205)
    for size in range(1,5):
        for j in range(12):
            pool = list(range(13))+list(range(13,20))+list(range(26,33))+list(range(39,46))
            rng.shuffle(pool)
            yield f'small_{size}_{j:03}',tuple(sum(1 << c for c in pool[i*size:(i+1)*size]) for i in range(4))
    if extended:
        rng = random.Random(2026120502)
        for j in range(100):
            size = 5 if j < 90 else 6
            pool = list(range(13))+list(range(13,21))+list(range(26,34))+list(range(39,47))
            rng.shuffle(pool)
            yield f'extended_{size}_{j:03}',tuple(sum(1 << c for c in pool[i*size:(i+1)*size]) for i in range(4))


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--src',type=Path,default=here)
    parser.add_argument('--extended',action='store_true',help='Also rerun the original 100 five/six-trick games; much slower')
    parser.add_argument('--output',type=Path,default=here.parent/'generated/small_games.json')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('Native DLL comparison requires Windows x64.')
    sys.path.insert(0,str(args.src.resolve()))
    import dds_oracle
    import native_oracle
    results = []
    for name,hands in cases(args.extended):
        full,free_states = exhaustive(hands,False)
        draw,restricted_states = exhaustive(hands,True)
        actual_full = dds_oracle.ns_value(hands,3)
        actual_draw = native_oracle.ns_value(hands,3)[0]
        assert (actual_full,actual_draw) == (full,draw), (name,full,draw,actual_full,actual_draw)
        assert 0 <= draw <= full <= hands[0].bit_count()
        results.append(dict(id=name,tricks=hands[0].bit_count(),V=full,V_D=draw,
                            free_states=free_states,restricted_states=restricted_states))
        print(f'{name}: Python = DDS ({full}, {draw})',flush=True)
    report = dict(passed=len(results),expected=149 if args.extended else 49,
                  method='Independent exhaustive Python legal-card recursion compared with both native solvers',
                  results=results)
    assert report['passed'] == report['expected']
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(f"PASS: {len(results)} independently enumerated games",flush=True)


if __name__ == '__main__':
    main()
