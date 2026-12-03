using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;

public struct BoardState
{
    public ulong North, East, South, West;
    public int Leader, Trick, TrickLength, EastVoids, WestVoids, Phase;

    public ulong Hand(int seat)
    {
        if (seat == 0) return North;
        if (seat == 1) return East;
        if (seat == 2) return South;
        return West;
    }

    public void Remove(int seat, int card)
    {
        ulong bit = 1UL << card;
        if (seat == 0) North ^= bit;
        else if (seat == 1) East ^= bit;
        else if (seat == 2) South ^= bit;
        else West ^= bit;
    }
}

public struct SearchKey : IEquatable<SearchKey>
{
    public ulong North, East, South, West;
    public uint Details;

    public bool Equals(SearchKey other)
    {
        return North == other.North && East == other.East &&
               South == other.South && West == other.West &&
               Details == other.Details;
    }

    public override bool Equals(object obj)
    {
        return obj is SearchKey && Equals((SearchKey)obj);
    }

    public override int GetHashCode()
    {
        unchecked
        {
            ulong hash = North * 0x9E3779B185EBCA87UL;
            hash ^= East * 0xC2B2AE3D27D4EB4FUL;
            hash ^= South * 0x165667B19E3779F9UL;
            hash ^= West * 0x85EBCA77C2B2AE63UL;
            hash ^= Details * 0x27D4EB2F165667C5UL;
            return (int)(hash ^ (hash >> 32));
        }
    }
}

public sealed class SearchLimitException : Exception { }

public sealed class ExactPolicySearch
{
    public readonly Dictionary<SearchKey, ushort> Bounds;
    public readonly Dictionary<SearchKey, ushort> OracleBounds;
    public long Nodes, CacheHits, OracleCalls;
    public int ProbeScore = 13;
    public string ProbeLine = "";
    public int MaxStoredStates = 1500000;
    public int OracleSchedule = 0;
    private long deadline, maxNodes;
    private int policy, reserve, initialNorth, initialSouth;

    public ExactPolicySearch(ulong[] hands, int fullValue)
    {
        initialNorth = PolicyRules.Count(hands[0] & PolicyRules.Trumps);
        initialSouth = PolicyRules.Count(hands[2] & PolicyRules.Trumps);
        reserve = initialNorth <= initialSouth ? 0 : 2;
        Bounds = new Dictionary<SearchKey, ushort>();
        OracleBounds = new Dictionary<SearchKey, ushort>();
        BoardState state = Initial(hands);
        OracleBounds[Key(state, true)] = Pack(fullValue, fullValue);
    }

    public static BoardState Initial(ulong[] hands)
    {
        return new BoardState {
            North = hands[0], East = hands[1], South = hands[2], West = hands[3],
            Leader = 3, Trick = 0, TrickLength = 0,
            EastVoids = 0, WestVoids = 0, Phase = 0
        };
    }

    public void StartPolicy(int selectedPolicy, double seconds, long nodeLimit)
    {
        // Preserve useful endpoint/switching transpositions on ordinary deals,
        // but do not let a preceding policy fill another policy's entire cache.
        // Clearing certified entries affects performance only, never answers.
        if (selectedPolicy != policy && Bounds.Count > MaxStoredStates / 2)
            Bounds.Clear();
        policy = selectedPolicy;
        Nodes = CacheHits = OracleCalls = 0;
        RefreshBudget(seconds, nodeLimit);
        ProbeScore = 13;
        ProbeLine = "";
    }

    public void RefreshBudget(double seconds, long nodeLimit)
    {
        maxNodes = Nodes + nodeLimit;
        deadline = Stopwatch.GetTimestamp() + (long)(seconds * Stopwatch.Frequency);
    }

    // A completed legal defensive line is a certificate of an upper bound for
    // a deterministic NS rule. These probes never certify a lower bound.
    public void ProbeUpperBound(ulong[] hands, int trials, int seed)
    {
        Random random = new Random(seed);
        int[] line = new int[52];
        int[] bestPath = new int[52];
        BoardState root = Initial(hands);
        for (int trial = 0; trial < trials; trial++)
        {
            BoardState state = root;
            int score = 0, defensivePly = 0;
            int mutation = trial > 0 && trial % 3 != 0 ? random.Next(26) : -1;
            for (int ply = 0; ply < 52; ply++)
            {
                int seat = (state.Leader + state.TrickLength) & 3;
                int card;
                if ((seat & 1) == 0)
                    card = PolicyRules.Choose(state.North, state.South,
                        state.East | state.West, state.Leader, state.Trick,
                        state.TrickLength, state.EastVoids, state.WestVoids,
                        initialNorth, initialSouth, state.Phase, policy);
                else
                {
                    int leadSuit = state.TrickLength == 0 ? -1 : (state.Trick & 63) / 13;
                    ulong legal = PolicyRules.Legal(state.Hand(seat), leadSuit);
                    card = -1;
                    int count = 0, best = int.MaxValue;
                    bool ordered = trial % 4 != 0;
                    if (mutation >= 0 && defensivePly < mutation)
                        card = bestPath[ply];
                    else for (ulong rest = legal; rest != 0; rest &= rest - 1UL)
                    {
                        int move = PolicyRules.First(rest);
                        // Broad random exploration plus noisy forcing/cashing
                        // lines; all choices are actual legal defensive cards.
                        if (ordered)
                        {
                            int key = MoveScore(state, move) + random.Next(400);
                            if (key < best) { best = key; card = move; }
                        }
                        else if (random.Next(++count) == 0) card = move;
                    }
                    defensivePly++;
                }
                line[ply] = card;
                int won;
                state = Apply(state, card, out won);
                score += won;
            }
            if (score < ProbeScore || ProbeLine.Length == 0)
            {
                Array.Copy(line, bestPath, 52);
                ProbeScore = score;
                ProbeLine = string.Join("-", Array.ConvertAll(line, x => x.ToString()));
                SearchKey key = Key(root, false);
                ushort saved;
                int low = 0, high = score;
                if (Bounds.TryGetValue(key, out saved))
                {
                    low = saved & 15;
                    high = Math.Min(high, saved >> 4);
                }
                if (low > high) throw new Exception("Probe contradicts certified lower bound.");
                Bounds[key] = Pack(low, high);
            }
            if (score == ProbeScore && random.Next(4) == 0 || trial == 0)
                Array.Copy(line, bestPath, 52);
            if (ProbeScore < 7) break;
        }
    }

    private static ushort Pack(int low, int high)
    {
        return (ushort)(low | (high << 4));
    }

    private int FutureMode(BoardState state)
    {
        if (policy <= 1) return policy;
        if (policy == 2) return state.Phase == 0 ? 2 : 1;
        return state.Phase == 0 ? 3 : 0;
    }

    private SearchKey Key(BoardState state, bool oracle)
    {
        ulong anchors = state.North | state.South;
        for (int j = 0; j < state.TrickLength; j++)
            anchors |= 1UL << ((state.Trick >> (6 * j)) & 63);
        ulong live = anchors | state.East | state.West;
        ulong east = 0, west = 0;
        int cursor = 0, previousSuit = -1;
        for (ulong rest = live; rest != 0; rest &= rest - 1UL)
        {
            int card = PolicyRules.First(rest);
            int suit = card / 13;
            if (suit != previousSuit)
            {
                previousSuit = suit;
                cursor = 13 * suit;
            }
            ulong bit = 1UL << card;
            if ((anchors & bit) != 0)
                cursor = card + 1;
            else
            {
                if ((state.East & bit) != 0) east |= 1UL << cursor;
                else west |= 1UL << cursor;
                cursor++;
            }
        }
        uint details = (uint)state.Leader | ((uint)state.TrickLength << 2) |
                       ((uint)state.Trick << 4);
        if (!oracle)
        {
            // Only side-suit void observations that can still affect SideLead
            // belong in the continuation state. Trump-void observations are
            // never read. If EW have no trumps left, no void observation can
            // influence this or any later NS decision.
            int relevantVoids = 0;
            if (((state.East | state.West) & PolicyRules.Trumps) != 0)
                for (int suit = 1; suit < 4; suit++)
                    if (((state.North | state.South) & PolicyRules.SuitMasks[suit]) != 0)
                        relevantVoids |= 1 << suit;
            details |= ((uint)(state.EastVoids & relevantVoids) << 22) |
                       ((uint)(state.WestVoids & relevantVoids) << 26) |
                       ((uint)FutureMode(state) << 30);
        }
        return new SearchKey {
            North = state.North, East = east, South = state.South,
            West = west, Details = details
        };
    }

    private static int TrumpRankFloor(ulong own, ulong enemy)
    {
        int matched = 0;
        for (ulong rest = own; rest != 0; rest &= rest - 1UL)
        {
            int card = PolicyRules.First(rest);
            enemy &= ~((1UL << (card + 1)) - 1UL);
            if (enemy != 0)
            {
                enemy &= enemy - 1UL;
                matched++;
            }
        }
        return PolicyRules.Count(own) - matched;
    }

    private static int LowerBound(BoardState state)
    {
        ulong north = state.North & PolicyRules.Trumps;
        ulong south = state.South & PolicyRules.Trumps;
        ulong enemy = (state.East | state.West) & PolicyRules.Trumps;
        for (int j = 0; j < state.TrickLength; j++)
        {
            int card = (state.Trick >> (6 * j)) & 63;
            if (card >= 13) continue;
            int seat = (state.Leader + j) & 3;
            if (seat == 0) north |= 1UL << card;
            else if (seat == 2) south |= 1UL << card;
            else enemy |= 1UL << card;
        }
        return Math.Max(TrumpRankFloor(north, enemy), TrumpRankFloor(south, enemy));
    }

    private bool FreePlayCanForce(BoardState state, int needed, int remaining)
    {
        SearchKey key = Key(state, true);
        int low = 0, high = remaining;
        ushort saved;
        if (OracleBounds.TryGetValue(key, out saved))
        {
            low = saved & 15;
            high = saved >> 4;
        }
        if (needed <= low) return true;
        if (needed > high) return false;
        OracleCalls++;
        bool answer = DDSNative.NSCanForce(
            state.North, state.East, state.South, state.West,
            state.Leader, state.Trick, state.TrickLength, needed);
        if (answer) low = needed;
        else high = needed - 1;
        if (OracleBounds.Count < MaxStoredStates || OracleBounds.ContainsKey(key))
            OracleBounds[key] = Pack(low, high);
        return answer;
    }

    public BoardState Apply(BoardState state, int card, out int won)
    {
        int seat = (state.Leader + state.TrickLength) & 3;
        if (state.TrickLength != 0)
        {
            int leadSuit = (state.Trick & 63) / 13;
            if (card / 13 != leadSuit)
            {
                if (seat == 1) state.EastVoids |= 1 << leadSuit;
                if (seat == 3) state.WestVoids |= 1 << leadSuit;
            }
        }
        if (policy == 2 && state.TrickLength == 0 && (seat & 1) == 0 &&
            card < 13 && ((state.East | state.West) & PolicyRules.Trumps) != 0)
            state.Phase = 1;
        state.Remove(seat, card);
        state.Trick |= card << (6 * state.TrickLength);
        state.TrickLength++;
        won = 0;
        if (state.TrickLength == 4)
        {
            int winner = PolicyRules.CurrentWinner(state.Leader, state.Trick, 4);
            won = (winner & 1) == 0 ? 1 : 0;
            if (policy == 3 && (state.Trick & 63) >= 13 && winner == reserve)
            {
                int offset = (winner - state.Leader + 4) & 3;
                if (((state.Trick >> (6 * offset)) & 63) < 13)
                    state.Phase = 1;
            }
            state.Leader = winner;
            state.Trick = state.TrickLength = 0;
        }
        return state;
    }

    private static unsafe int Representatives(BoardState state, ulong choices, int* moves)
    {
        ulong live = state.North | state.East | state.South | state.West;
        for (int j = 0; j < state.TrickLength; j++)
            live |= 1UL << ((state.Trick >> (6 * j)) & 63);
        bool previousChoice = false;
        int previousSuit = -1, count = 0;
        for (ulong rest = live; rest != 0; rest &= rest - 1UL)
        {
            int card = PolicyRules.First(rest);
            bool chosen = (choices & (1UL << card)) != 0;
            if (chosen && !(previousChoice && card / 13 == previousSuit))
                moves[count++] = card;
            previousChoice = chosen;
            previousSuit = card / 13;
        }
        return count;
    }

    private static int MoveScore(BoardState state, int card)
    {
        int seat = (state.Leader + state.TrickLength) & 3;
        if (state.TrickLength != 0)
        {
            int winner = PolicyRules.CurrentWinner(state.Leader, state.Trick, state.TrickLength);
            int leadSuit = (state.Trick & 63) / 13;
            int highest = -1;
            for (int j = 0; j < state.TrickLength; j++)
                highest = Math.Max(highest, PolicyRules.Strength((state.Trick >> (6 * j)) & 63, leadSuit));
            bool wins = PolicyRules.Strength(card, leadSuit) > highest;
            return ((winner & 1) == 0 ? (wins ? 0 : 100) : (card < 13 ? 100 : 0)) + card % 13;
        }
        int suit = card / 13;
        if (suit != 0)
        {
            ulong suitMask = PolicyRules.SuitMasks[suit];
            bool force = ((state.North & suitMask) == 0 && (state.North & PolicyRules.Trumps) != 0) ||
                         ((state.South & suitMask) == 0 && (state.South & PolicyRules.Trumps) != 0);
            if (force) return card % 13;
            ulong liveSuit = (state.North | state.East | state.South | state.West) & suitMask;
            if (PolicyRules.Highest(liveSuit) == card) return 100 + card % 13;
            return 300 + card % 13;
        }
        return 200 + card;
    }

    public unsafe bool CanForce(BoardState state, int needed)
    {
        Nodes++;
        if ((Nodes & 1023) == 0 && (Nodes >= maxNodes || Stopwatch.GetTimestamp() > deadline))
            throw new SearchLimitException();
        if (needed <= 0) return true;
        int remaining = (PolicyRules.Count(state.North) + PolicyRules.Count(state.East) +
                         PolicyRules.Count(state.South) + PolicyRules.Count(state.West) +
                         state.TrickLength) / 4;
        if (needed > remaining) return false;
        int low = LowerBound(state), high = remaining;
        if (low >= needed) return true;
        SearchKey key = Key(state, false);
        ushort saved;
        if (Bounds.TryGetValue(key, out saved))
        {
            CacheHits++;
            low = Math.Max(low, saved & 15);
            high = Math.Min(high, saved >> 4);
        }
        if (low >= needed) return true;
        if (high < needed) return false;
        int seat = (state.Leader + state.TrickLength) & 3;
        bool result;
        if ((seat & 1) == 0)
        {
            int card = PolicyRules.Choose(
                state.North, state.South, state.East | state.West,
                state.Leader, state.Trick, state.TrickLength,
                state.EastVoids, state.WestVoids, initialNorth, initialSouth,
                state.Phase, policy);
            int won;
            BoardState next = Apply(state, card, out won);
            result = CanForce(next, needed - won);
        }
        else
        {
            int leadSuit = state.TrickLength == 0 ? -1 : (state.Trick & 63) / 13;
            ulong choices = PolicyRules.Legal(state.Hand(seat), leadSuit);
            int* moves = stackalloc int[13];
            int count = Representatives(state, choices, moves);
            bool queryOracle = OracleSchedule == 0 ||
                (OracleSchedule == 1 && state.TrickLength != 0 && state.TrickLength != 3) ||
                (OracleSchedule == 2 && needed >= remaining - 2) ||
                (OracleSchedule == 3 && remaining >= 6 && state.TrickLength != 0 && state.TrickLength != 3);
            if (count > 1 && queryOracle && !FreePlayCanForce(state, needed, remaining))
            {
                if (Bounds.Count < MaxStoredStates || Bounds.ContainsKey(key))
                    Bounds[key] = Pack(low, Math.Min(high, needed - 1));
                return false;
            }
            for (int i = 1; i < count; i++)
            {
                int card = moves[i], score = MoveScore(state, card), j = i;
                while (j > 0 && MoveScore(state, moves[j - 1]) > score)
                {
                    moves[j] = moves[j - 1];
                    j--;
                }
                moves[j] = card;
            }
            result = true;
            for (int i = 0; i < count; i++)
            {
                int won;
                BoardState next = Apply(state, moves[i], out won);
                if (!CanForce(next, needed - won))
                {
                    result = false;
                    break;
                }
            }
        }
        if (result) low = Math.Max(low, needed);
        else high = Math.Min(high, needed - 1);
        if (low > high) throw new Exception("Contradictory certified bounds.");
        if (Bounds.Count < MaxStoredStates || Bounds.ContainsKey(key))
            Bounds[key] = Pack(low, high);
        return result;
    }
}

public static class ExactPolicyProgram
{
    private static string Argument(string[] args, string key, string fallback)
    {
        for (int i = 0; i + 1 < args.Length; i++)
            if (args[i] == key) return args[i + 1];
        return fallback;
    }

    public static void Main(string[] args)
    {
        string input = Argument(args, "--input", null);
        string output = Argument(args, "--output", null);
        string dll = Argument(args, "--dll", null);
        double seconds = double.Parse(Argument(args, "--seconds", "20"), CultureInfo.InvariantCulture);
        long maxNodes = long.Parse(Argument(args, "--nodes", "10000000"));
        int rollouts = int.Parse(Argument(args, "--rollouts", "10000"));
        int oracleSchedule = int.Parse(Argument(args, "--oracle-schedule", "4"));
        int selectedPolicy = int.Parse(Argument(args, "--policy", "-1"));
        int ascending = int.Parse(Argument(args, "--ascending", "1"));
        int cacheLimit = int.Parse(Argument(args, "--cache", "5000000"));
        DDSNative.Initialize(dll);
        using (StreamWriter writer = new StreamWriter(output))
        {
            writer.WriteLine("deal_id,policy,r7,r8,r9,r10,r11,r12,r13,nodes,dds_calls,cache_hits,seconds,policy_cache,oracle_cache,probe_upper,probe_line");
            foreach (string line in File.ReadLines(input))
            {
                string[] fields = line.Split(',');
                if (fields[0] == "deal_id") continue;
                ulong[] hands = new ulong[4];
                for (int i = 0; i < 4; i++) hands[i] = ulong.Parse(fields[i + 1]);
                int fullValue = int.Parse(fields[5]);
                ExactPolicySearch search = new ExactPolicySearch(hands, fullValue);
                search.OracleSchedule = oracleSchedule;
                search.MaxStoredStates = cacheLimit;
                for (int policy = 0; policy < 4; policy++)
                {
                    if (selectedPolicy >= 0 && policy != selectedPolicy) continue;
                    search.StartPolicy(policy, seconds, maxNodes);
                    Stopwatch clock = Stopwatch.StartNew();
                    search.ProbeUpperBound(hands, rollouts, 12731 + policy * 997 + int.Parse(fields[0].Substring(5)));
                    int[] result = new int[14];
                    bool guaranteed = false, defeated = false;
                    for (int step = 0; step < 7; step++)
                    {
                        int target = ascending != 0 ? 7 + step : 13 - step;
                        if (target > fullValue) result[target] = 0;
                        else if (guaranteed && ascending == 0) result[target] = 1;
                        else if (defeated && ascending != 0) result[target] = 0;
                        else
                        {
                            try
                            {
                                search.RefreshBudget(seconds, maxNodes);
                                bool answer = search.CanForce(ExactPolicySearch.Initial(hands), target);
                                result[target] = answer ? 1 : 0;
                                if (answer) guaranteed = true;
                                else defeated = true;
                            }
                            catch (SearchLimitException)
                            {
                                result[target] = -1;
                            }
                        }
                    }
                    writer.Write(fields[0] + "," + policy);
                    for (int r = 7; r <= 13; r++) writer.Write("," + result[r]);
                    writer.WriteLine("," + search.Nodes + "," + search.OracleCalls + "," + search.CacheHits +
                                     "," + clock.Elapsed.TotalSeconds.ToString("F6", CultureInfo.InvariantCulture) +
                                     "," + search.Bounds.Count + "," + search.OracleBounds.Count +
                                     "," + search.ProbeScore + "," + search.ProbeLine);
                    writer.Flush();
                }
                Console.WriteLine(fields[0]);
            }
        }
    }
}
