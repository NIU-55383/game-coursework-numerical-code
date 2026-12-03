using System;

/// <summary>
/// The original four deterministic declarer rules.
/// Cards are 0..51, suits SHDC and ranks 2..A.
/// Only the visible hands, unseen union and public memory are inputs.
/// </summary>
public static class PolicyRules
{
    public const ulong Trumps = 8191UL;
    public static readonly ulong[] SuitMasks = {
        8191UL,
        8191UL << 13,
        8191UL << 26,
        8191UL << 39
    };

    public static int Count(ulong mask)
    {
        unchecked
        {
            mask -= (mask >> 1) & 0x5555555555555555UL;
            mask = (mask & 0x3333333333333333UL) +
                   ((mask >> 2) & 0x3333333333333333UL);
            mask = (mask + (mask >> 4)) & 0x0F0F0F0F0F0F0F0FUL;
            return (int)((mask * 0x0101010101010101UL) >> 56);
        }
    }

    public static int Highest(ulong mask)
    {
        if (mask == 0UL)
            throw new ArgumentException("A nonempty card set is required.");
        int card = 0;
        if ((mask >> 32) != 0UL) { mask >>= 32; card += 32; }
        if ((mask >> 16) != 0UL) { mask >>= 16; card += 16; }
        if ((mask >> 8) != 0UL) { mask >>= 8; card += 8; }
        if ((mask >> 4) != 0UL) { mask >>= 4; card += 4; }
        if ((mask >> 2) != 0UL) { mask >>= 2; card += 2; }
        if ((mask >> 1) != 0UL) { card += 1; }
        return card;
    }

    public static int First(ulong mask)
    {
        unchecked
        {
            return Highest(mask & (0UL - mask));
        }
    }

    public static ulong Legal(ulong hand, int leadSuit)
    {
        if (leadSuit < 0)
            return hand;
        ulong follow = hand & SuitMasks[leadSuit];
        return follow != 0UL ? follow : hand;
    }

    public static int Strength(int card, int leadSuit)
    {
        int suit = card / 13;
        int category = suit == 0 ? 2 : (suit == leadSuit ? 1 : 0);
        return category * 13 + card % 13;
    }

    public static int CurrentWinner(int leader, int trickCode, int trickLen)
    {
        if (trickLen <= 0)
            throw new ArgumentException("A nonempty trick is required.");
        int firstCard = trickCode & 63;
        int leadSuit = firstCard / 13;
        int bestOffset = 0;
        int bestStrength = Strength(firstCard, leadSuit);
        for (int offset = 1; offset < trickLen; offset++)
        {
            int card = (trickCode >> (6 * offset)) & 63;
            int score = Strength(card, leadSuit);
            if (score > bestStrength)
            {
                bestOffset = offset;
                bestStrength = score;
            }
        }
        return (leader + bestOffset) & 3;
    }

    public static int Discard(ulong hand, ulong allUnplayed)
    {
        int bestCard = -1;
        int bestTrump = 0;
        int bestTop = 0;
        int bestLength = 0;
        int bestRank = 0;
        for (ulong remaining = hand; remaining != 0UL; remaining &= remaining - 1UL)
        {
            int card = First(remaining);
            int suit = card / 13;
            ulong higher = SuitMasks[suit] & allUnplayed &
                           ~((1UL << (card + 1)) - 1UL);
            int isTrump = suit == 0 ? 1 : 0;
            int isTop = higher == 0UL ? 1 : 0;
            int length = Count(hand & SuitMasks[suit]);
            int rank = card % 13;

            bool better = bestCard < 0 ||
                isTrump < bestTrump ||
                (isTrump == bestTrump && isTop < bestTop) ||
                (isTrump == bestTrump && isTop == bestTop && length < bestLength) ||
                (isTrump == bestTrump && isTop == bestTop && length == bestLength &&
                 rank < bestRank) ||
                (isTrump == bestTrump && isTop == bestTop && length == bestLength &&
                 rank == bestRank && card < bestCard);
            if (better)
            {
                bestCard = card;
                bestTrump = isTrump;
                bestTop = isTop;
                bestLength = length;
                bestRank = rank;
            }
        }
        if (bestCard < 0)
            throw new ArgumentException("A nonempty card set is required.");
        return bestCard;
    }

    public static int Draw(ulong hand, ulong unseen)
    {
        ulong own = hand & Trumps;
        ulong enemy = unseen & Trumps;
        if (enemy != 0UL)
        {
            int threshold = Highest(enemy);
            ulong winners = own & ~((1UL << (threshold + 1)) - 1UL);
            if (winners != 0UL)
                return First(winners);
        }
        return First(own);
    }

    public static bool GlobalTopIn(ulong hand, ulong allUnplayed, int suit)
    {
        ulong union = allUnplayed & SuitMasks[suit];
        return union != 0UL && (hand & (1UL << Highest(union))) != 0UL;
    }

    public static int SideLead(
        ulong hand, ulong partner, ulong unseen, int eastVoids, int westVoids)
    {
        ulong allUnplayed = hand | partner | unseen;
        ulong side = hand & ~Trumps;
        if (side == 0UL)
            return First(hand);

        int bestCard = -1;
        int bestRisk = 0;
        int bestLength = 0;
        int bestRank = 0;
        for (int suit = 1; suit < 4; suit++)
        {
            ulong own = hand & SuitMasks[suit];
            if (own == 0UL || !GlobalTopIn(hand, allUnplayed, suit))
                continue;
            int card = Highest(allUnplayed & SuitMasks[suit]);
            int risk = 0;
            if ((unseen & Trumps) != 0UL)
            {
                if ((eastVoids & (1 << suit)) != 0) risk++;
                if ((westVoids & (1 << suit)) != 0) risk++;
            }
            int length = Count(own);
            int rank = card % 13;
            bool better = bestCard < 0 ||
                risk < bestRisk ||
                (risk == bestRisk && length > bestLength) ||
                (risk == bestRisk && length == bestLength && rank > bestRank) ||
                (risk == bestRisk && length == bestLength && rank == bestRank &&
                 card < bestCard);
            if (better)
            {
                bestCard = card;
                bestRisk = risk;
                bestLength = length;
                bestRank = rank;
            }
        }
        if (bestCard >= 0)
            return bestCard;

        int bestPartnerLength = -1;
        for (int suit = 1; suit < 4; suit++)
        {
            ulong own = hand & SuitMasks[suit];
            if (own == 0UL || !GlobalTopIn(partner, allUnplayed, suit))
                continue;
            int card = First(own);
            int partnerLength = Count(partner & SuitMasks[suit]);
            if (partnerLength > bestPartnerLength ||
                (partnerLength == bestPartnerLength && card < bestCard))
            {
                bestCard = card;
                bestPartnerLength = partnerLength;
            }
        }
        if (bestCard >= 0)
            return bestCard;

        int bestSuit = -1;
        int bestCombined = -1;
        int bestOwn = -1;
        for (int suit = 1; suit < 4; suit++)
        {
            ulong own = hand & SuitMasks[suit];
            if (own == 0UL)
                continue;
            int combined = Count((hand | partner) & SuitMasks[suit]);
            int ownLength = Count(own);
            if (combined > bestCombined ||
                (combined == bestCombined && ownLength > bestOwn) ||
                (combined == bestCombined && ownLength == bestOwn && suit < bestSuit))
            {
                bestSuit = suit;
                bestCombined = combined;
                bestOwn = ownLength;
            }
        }
        return First(hand & SuitMasks[bestSuit]);
    }

    public static int Choose(
        ulong north, ulong south, ulong unseen,
        int leader, int trickCode, int trickLen,
        int eastVoids, int westVoids,
        int initialNorthTrumps, int initialSouthTrumps,
        int phase, int policyIndex)
    {
        if (policyIndex < 0 || policyIndex > 3)
            throw new ArgumentOutOfRangeException("policyIndex");
        int seat = (leader + trickLen) & 3;
        if ((seat & 1) != 0)
            throw new ArgumentException("The decision must belong to North or South.");
        ulong hand = seat == 0 ? north : south;
        ulong partner = seat == 0 ? south : north;
        ulong allUnplayed = hand | partner | unseen;

        // All four policies share the original following rule.
        if (trickLen != 0)
        {
            int leadSuit = (trickCode & 63) / 13;
            ulong choices = Legal(hand, leadSuit);
            if ((CurrentWinner(leader, trickCode, trickLen) & 1) == 0)
                return Discard(choices, allUnplayed);
            int highest = -1;
            for (int offset = 0; offset < trickLen; offset++)
            {
                int card = (trickCode >> (6 * offset)) & 63;
                highest = Math.Max(highest, Strength(card, leadSuit));
            }
            int bestCard = -1;
            int bestStrength = Int32.MaxValue;
            for (ulong remaining = choices; remaining != 0UL; remaining &= remaining - 1UL)
            {
                int card = First(remaining);
                int score = Strength(card, leadSuit);
                if (score > highest &&
                    (score < bestStrength || (score == bestStrength && card < bestCard)))
                {
                    bestCard = card;
                    bestStrength = score;
                }
            }
            return bestCard >= 0 ? bestCard : Discard(choices, allUnplayed);
        }

        bool ruffMode = policyIndex == 1 ||
                        (policyIndex == 2 && phase != 0) ||
                        (policyIndex == 3 && phase == 0);
        if (ruffMode)
        {
            int reserveSeat = initialNorthTrumps <= initialSouthTrumps ? 0 : 2;
            ulong reserve = reserveSeat == 0 ? north : south;
            ulong longHand = reserveSeat == 0 ? south : north;
            int bestSuit = -1;
            int bestReserveLength = Int32.MaxValue;
            int bestLongLength = -1;
            if ((reserve & Trumps) != 0UL)
            {
                for (int suit = 1; suit < 4; suit++)
                {
                    int longLength = Count(longHand & SuitMasks[suit]);
                    int reserveLength = Count(reserve & SuitMasks[suit]);
                    if (longLength == 0 || longLength <= reserveLength)
                        continue;
                    if (reserveLength < bestReserveLength ||
                        (reserveLength == bestReserveLength && longLength > bestLongLength) ||
                        (reserveLength == bestReserveLength && longLength == bestLongLength &&
                         suit < bestSuit))
                    {
                        bestSuit = suit;
                        bestReserveLength = reserveLength;
                        bestLongLength = longLength;
                    }
                }
            }
            if (bestSuit >= 0)
            {
                if (seat != reserveSeat)
                    return First(hand & SuitMasks[bestSuit]);

                // The Python key is (suit, lowest own card), so the first
                // qualifying suit is the exact minimum.
                for (int suit = 1; suit < 4; suit++)
                {
                    ulong own = hand & SuitMasks[suit];
                    if (own != 0UL && GlobalTopIn(longHand, allUnplayed, suit))
                        return First(own);
                }
                if ((hand & ~Trumps) != 0UL)
                    return SideLead(hand, partner, unseen, eastVoids, westVoids);
            }
        }
        if ((unseen & Trumps) != 0UL && (hand & Trumps) != 0UL)
            return Draw(hand, unseen);
        return SideLead(hand, partner, unseen, eastVoids, westVoids);
    }
}
