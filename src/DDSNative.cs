using System;
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;

// DDS 2.9 target-only API. Compile for x64 with /unsafe.
public static unsafe class DDSNative
{
    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    private struct Deal
    {
        public int Trump;
        public int First;
        public fixed int CurrentTrickSuit[3];
        public fixed int CurrentTrickRank[3];
        public fixed uint RemainCards[16];
    }

    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    private struct FutureTricks
    {
        public int Nodes;
        public int Cards;
        public fixed int Suit[13];
        public fixed int Rank[13];
        public fixed int EqualRanks[13];
        public fixed int Score[13];
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool SetDllDirectory(string path);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr LoadLibrary(string path);

    [DllImport("dds.dll", EntryPoint = "SetMaxThreads", CallingConvention = CallingConvention.Cdecl)]
    private static extern void SetMaxThreads(int threads);

    [DllImport("dds.dll", EntryPoint = "SolveBoard", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SolveBoard(
        Deal deal, int target, int solutions, int mode,
        FutureTricks* future, int threadIndex);

    public static int LastBestCard = -1;
    private static IntPtr module = IntPtr.Zero;

    public static void Initialize(string dllFullPath)
    {
        if (module != IntPtr.Zero) return;
        if (IntPtr.Size != 8)
            throw new NotSupportedException("DDSNative requires an x64 process.");
        if (Marshal.SizeOf(typeof(Deal)) != 96 || Marshal.SizeOf(typeof(FutureTricks)) != 216)
            throw new InvalidOperationException("Unexpected DDS structure size.");
        string path = Path.GetFullPath(dllFullPath);
        if (!File.Exists(path)) throw new FileNotFoundException("DDS DLL was not found.", path);
        if (!SetDllDirectory(Path.GetDirectoryName(path)))
            throw new Win32Exception(Marshal.GetLastWin32Error(), "Could not set DDS DLL directory.");
        module = LoadLibrary(path);
        if (module == IntPtr.Zero)
            throw new Win32Exception(Marshal.GetLastWin32Error(), "Could not load " + path);
        SetMaxThreads(1);
    }

    private static int Count(ulong value)
    {
        unchecked
        {
            value -= (value >> 1) & 0x5555555555555555UL;
            value = (value & 0x3333333333333333UL) + ((value >> 2) & 0x3333333333333333UL);
            value = (value + (value >> 4)) & 0x0F0F0F0F0F0F0F0FUL;
            return (int)((value * 0x0101010101010101UL) >> 56);
        }
    }

    public static bool NSCanForce(
        ulong h0, ulong h1, ulong h2, ulong h3,
        int leader, int trickCode, int trickLen, int needed)
    {
        if (module == IntPtr.Zero)
            throw new InvalidOperationException("Call DDSNative.Initialize first.");
        if (trickLen < 0 || trickLen > 3 || leader < 0 || leader > 3)
            throw new ArgumentOutOfRangeException("Invalid leader or partial-trick length.");
        int cards = Count(h0) + Count(h1) + Count(h2) + Count(h3) + trickLen;
        if (cards % 4 != 0)
            throw new ArgumentException("Remaining cards plus partial trick must be divisible by four.");
        int remainingTricks = cards / 4;
        if (needed <= 0) return true;
        if (needed > remainingTricks) return false;

        Deal deal = new Deal();
        Deal* dealPointer = &deal;
        dealPointer->Trump = 0;
        dealPointer->First = leader;
        for (int i = 0; i < trickLen; i++)
        {
            int card = (trickCode >> (6 * i)) & 63;
            if (card >= 52) throw new ArgumentException("Invalid card id in partial trick.");
            dealPointer->CurrentTrickSuit[i] = card / 13;
            dealPointer->CurrentTrickRank[i] = card % 13 + 2;
        }
        for (int suit = 0; suit < 4; suit++)
        {
            int shift = 13 * suit;
            dealPointer->RemainCards[suit] = (uint)(((h0 >> shift) & 8191UL) << 2);
            dealPointer->RemainCards[4 + suit] = (uint)(((h1 >> shift) & 8191UL) << 2);
            dealPointer->RemainCards[8 + suit] = (uint)(((h2 >> shift) & 8191UL) << 2);
            dealPointer->RemainCards[12 + suit] = (uint)(((h3 >> shift) & 8191UL) << 2);
        }

        bool nsToPlay = ((leader + trickLen) & 1) == 0;
        int target = nsToPlay ? needed : remainingTricks - needed + 1;
        FutureTricks future = new FutureTricks();
        int status = SolveBoard(deal, target, 1, 1, &future, 0);
        if (status != 1)
            throw new InvalidOperationException("DDS SolveBoard error " + status);
        LastBestCard = future.Cards > 0 && nsToPlay ? future.Suit[0]*13+future.Rank[0]-2 : -1;
        bool sideCanReach = future.Cards > 0 && future.Score[0] >= target;
        return nsToPlay ? sideCanReach : !sideCanReach;
    }
}
