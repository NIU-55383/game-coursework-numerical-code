"""DDS 2.9 with an NS-only draw-first action restriction.

The default input is an empty trick. Scores returned are NS future tricks.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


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
        ("nodes", ctypes.c_int), ("cards", ctypes.c_int),
        ("suit", ctypes.c_int * 13), ("rank", ctypes.c_int * 13),
        ("equals", ctypes.c_int * 13), ("score", ctypes.c_int * 13),
    ]


_dll = None


def library():
    global _dll
    if _dll is None:
        _dll = ctypes.WinDLL(os.environ.get("NATIVE_DDS_DLL", str(ROOT / "vendor" / "dds_restricted.dll")))
        _dll.SetMaxThreads.argtypes = [ctypes.c_int]
        _dll.SetMaxThreads.restype = None
        _dll.SetMaxThreads(1)
        _dll.SolveBoard.argtypes = [Deal, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.POINTER(FutureTricks), ctypes.c_int]
        _dll.SolveBoard.restype = ctypes.c_int
        _dll.ErrorMessage.argtypes = [ctypes.c_int, ctypes.c_char_p]
        _dll.ErrorMessage.restype = None
    return _dll


def ns_value(hands, leader=3, trump=0):
    lengths = [hand.bit_count() for hand in hands]
    assert len(set(lengths)) == 1, lengths
    tricks = lengths[0]
    if tricks == 0:
        return 0, 0
    deal = Deal()
    deal.trump, deal.first = trump, leader
    for seat, hand in enumerate(hands):
        for suit in range(4):
            deal.remainCards[seat][suit] = ((hand >> (13 * suit)) & 8191) << 2
    result = FutureTricks()
    status = library().SolveBoard(deal, -1, 1, 1, ctypes.byref(result), 0)
    if status != 1:
        error = ctypes.create_string_buffer(256)
        library().ErrorMessage(status, error)
        raise RuntimeError(f"DDS status {status}: {error.value.decode(errors='replace')}")
    value = result.score[0] if leader % 2 == 0 else tricks - result.score[0]
    return value, result.nodes


def mask(s, h="", d="", c=""):
    ranks = "23456789TJQKA"
    return sum(1 << (13 * suit + ranks.index(rank))
               for suit, cards in enumerate((s, h, d, c)) for rank in cards)


CASE_HANDS = [mask("987", "65432", "", "98765"),
              mask("", "", "AKQJT9876543", "T"),
              mask("AKQJT", "AKQJ", "2", "432"),
              mask("65432", "T987", "", "AKQJ")]
