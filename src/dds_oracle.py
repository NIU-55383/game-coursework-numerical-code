"""Exact all-card-visible bridge values through the bundled DDS 2.x DLL.

Card ids and seats match the earlier Python experiments: card=13*suit+rank-2,
suits SHDC, seats NESW. Hands contain remaining cards only. Trick contains
zero to three already played cards in play order. Leader led that trick.
NS values include the unfinished trick and exclude completed tricks.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DLL_PATH = ROOT / "vendor/dds.dll"


class Deal(ctypes.Structure):
    _fields_ = [
        ("trump", ctypes.c_int),
        ("first", ctypes.c_int),
        ("currentTrickSuit", ctypes.c_int * 3),
        ("currentTrickRank", ctypes.c_int * 3),
        ("remainCards", (ctypes.c_uint * 4) * 4),
    ]


class FutureTricks(ctypes.Structure):
    _fields_ = [
        ("nodes", ctypes.c_int),
        ("cards", ctypes.c_int),
        ("suit", ctypes.c_int * 13),
        ("rank", ctypes.c_int * 13),
        ("equals", ctypes.c_int * 13),
        ("score", ctypes.c_int * 13),
    ]


_dll = None


def library():
    global _dll
    if _dll is None:
        _dll = ctypes.WinDLL(str(DLL_PATH))
        _dll.SetMaxThreads.argtypes = [ctypes.c_int]
        _dll.SetMaxThreads.restype = None
        _dll.SetMaxThreads(1)
        _dll.SolveBoard.argtypes = [
            Deal, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.POINTER(FutureTricks), ctypes.c_int,
        ]
        _dll.SolveBoard.restype = ctypes.c_int
        _dll.ErrorMessage.argtypes = [ctypes.c_int, ctypes.c_char_p]
        _dll.ErrorMessage.restype = None
    return _dll


def make_deal(hands, leader, trick=(), trump=0):
    if len(hands) != 4 or len(trick) > 3:
        raise ValueError("Need four hands and an unfinished trick of length 0..3")
    deal = Deal()
    deal.trump = trump
    deal.first = leader
    for i, card in enumerate(trick):
        deal.currentTrickSuit[i] = card // 13
        deal.currentTrickRank[i] = card % 13 + 2
    for seat, hand in enumerate(hands):
        for suit in range(4):
            deal.remainCards[seat][suit] = ((hand >> (13*suit)) & 8191) << 2
    return deal


def _solve(hands, leader, trick=(), all_moves=False, trump=0):
    remaining = sum(hand.bit_count() for hand in hands) + len(trick)
    if remaining % 4:
        raise ValueError("Remaining cards plus partial trick must be divisible by four")
    tricks = remaining // 4
    if tricks == 0:
        return {} if all_moves else 0
    side = (leader + len(trick)) % 2
    result = FutureTricks()
    status = library().SolveBoard(
        make_deal(hands, leader, trick, trump),
        0 if all_moves else -1,
        3 if all_moves else 1,
        1, ctypes.byref(result), 0,
    )
    if status != 1:
        error = ctypes.create_string_buffer(256)
        library().ErrorMessage(status, error)
        raise RuntimeError(f"DDS status {status}: {error.value.decode(errors='replace')}")
    if not all_moves:
        own_score = result.score[0]
        return own_score if side == 0 else tricks - own_score
    moves = {}
    for i in range(result.cards):
        score = result.score[i] if side == 0 else tricks - result.score[i]
        ranks = result.equals[i] | (1 << result.rank[i])
        for rank in range(2,15):
            if ranks & (1 << rank):
                moves[13*result.suit[i]+rank-2] = score
    return moves


def ns_value(hands, leader, trick=(), trump=0):
    """Optimal NS future tricks with both sides optimising all remaining moves."""
    return _solve(tuple(hands), leader, tuple(trick), trump=trump)


def ns_moves(hands, leader, trick=(), trump=0):
    """Every legal next card mapped to NS tricks under optimal continuation."""
    return _solve(tuple(hands), leader, tuple(trick), all_moves=True, trump=trump)


def ns_can_force(hands, leader, trick, needed, trump=0):
    """Whether optimal NS can win at least needed further tricks.

    This uses DDS's target search directly, without solving every card's exact
    trick value. The current unfinished trick counts among the future tricks.
    """
    cards_left = sum(hand.bit_count() for hand in hands) + len(trick)
    if cards_left % 4:
        raise ValueError("Remaining cards plus partial trick must be divisible by four")
    tricks = cards_left // 4
    if needed <= 0:
        return True
    if needed > tricks:
        return False
    ns_to_play = (leader + len(trick)) % 2 == 0
    target = needed if ns_to_play else tricks - needed + 1
    result = FutureTricks()
    status = library().SolveBoard(
        make_deal(hands, leader, trick, trump),
        target, 1, 1, ctypes.byref(result), 0,
    )
    if status != 1:
        error = ctypes.create_string_buffer(256)
        library().ErrorMessage(status, error)
        raise RuntimeError(f"DDS status {status}: {error.value.decode(errors='replace')}")
    side_reaches_target = result.score[0] >= target
    return side_reaches_target if ns_to_play else not side_reaches_target


def opening_values(hands, trump=0):
    """All thirteen West leads, with optimal subsequent NS trick values."""
    if any(hand.bit_count() != 13 for hand in hands):
        raise ValueError("Opening analysis requires complete thirteen-card hands")
    result = ns_moves(hands, 3, (), trump)
    if len(result) != 13:
        raise AssertionError(f"DDS returned {len(result)} West leads")
    return result


def solver_info():
    """Read the ABI-stable version prefix without assuming later struct fields."""
    dll = library()
    dll.GetDDSInfo.argtypes = [ctypes.c_void_p]
    dll.GetDDSInfo.restype = None
    # DDS releases extend the info structure. A generously sized raw buffer
    # avoids using endplay's outdated trailing-field definition with DDS 2.9.
    info = ctypes.create_string_buffer(4096)
    dll.GetDDSInfo(ctypes.byref(info))
    return {
        "major": ctypes.c_int.from_buffer(info, 0).value,
        "minor": ctypes.c_int.from_buffer(info, 4).value,
        "patch": ctypes.c_int.from_buffer(info, 8).value,
        "version": info.raw[12:22].split(b"\0", 1)[0].decode(),
        "configured_threads": 1,
    }
