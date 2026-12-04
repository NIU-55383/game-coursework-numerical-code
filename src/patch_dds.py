from pathlib import Path
import argparse

parser = argparse.ArgumentParser(description="Apply the NS draw-first patch to clean DDS v2.9.0 source.")
parser.add_argument("--source", required=True, type=Path, help="DDS src directory")
SRC = parser.parse_args().source.resolve()

move_file = SRC / "Moves.cpp"
s = move_file.read_text()
anchor = "  for (suit = 0; suit < DDS_SUITS; suit++)\n  {\n    unsigned short ris = tpos.rankInSuit[leadHand][suit];"
assert s.count(anchor) == 1
s = s.replace(anchor, """  // Coursework experiment: constrain only North/South opening a trick.
  // Seats are absolute DDS seats (0 North, 1 East, 2 South, 3 West).
#ifdef DDS_RESTRICTED
  const bool forceTrump = trump != DDS_NOTRUMP && (leadHand & 1) == 0 &&
    tpos.rankInSuit[leadHand][trump] != 0 &&
    (tpos.rankInSuit[1][trump] != 0 || tpos.rankInSuit[3][trump] != 0);
#endif
  for (suit = 0; suit < DDS_SUITS; suit++)
  {
#ifdef DDS_RESTRICTED
    if (forceTrump && suit != trump) continue;
#endif
    unsigned short ris = tpos.rankInSuit[leadHand][suit];""")
move_file.write_text(s)

ab_file = SRC / "ABsearch.cpp"
s = ab_file.read_text()
anchor = "const int handDelta[DDS_SUITS] = { 256, 16, 1, 0 };"
assert s.count(anchor) == 1
s = s.replace(anchor, anchor + """

#ifndef DDS_NO_TT
#define DDS_NO_TT 0
#endif

// Free-play tactical bounds can assume a side-suit lead that the rule forbids.
// They are used only after the restriction can never become active again.
static inline bool RestrictedFuture(const pos& p, const int trump)
{
#ifdef DDS_RESTRICTED
  return trump != DDS_NOTRUMP &&
    (p.rankInSuit[0][trump] != 0 || p.rankInSuit[2][trump] != 0) &&
    (p.rankInSuit[1][trump] != 0 || p.rankInSuit[3][trump] != 0);
#else
  return false;
#endif
}
""")
start = s.index("  bool res;\n  TIMER_START(TIMER_NO_QT, depth);")
end = s.index("  if (depth < 20)", start)
block = s[start:end]
s = s[:start] + "  if (! RestrictedFuture(*posPoint, trump))\n  {\n" + block + "  }\n\n" + s[end:]
start = s.index("  TIMER_START(TIMER_NO_QT, depth);", s.index("bool ABsearch1("))
end = s.index("  TIMER_START(TIMER_NO_MOVEGEN, depth);", start)
block = s[start:end]
s = s[:start] + "  if (! RestrictedFuture(*posPoint, trump))\n  {\n" + block + "  }\n\n" + s[end:]
s = s.replace("  if (depth >= 20)", "  if (!DDS_NO_TT && depth >= 20)")
s = s.replace("  if (depth < 20)", "  if (!DDS_NO_TT && depth < 20)")
s = s.replace("  thrp->transTable->Add(", "  if (!DDS_NO_TT) thrp->transTable->Add(")
ab_file.write_text(s)
print("Patched MoveGen0 and protected free-play tactical shortcuts.")
