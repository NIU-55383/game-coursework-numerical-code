# Numerical reproduction

Code for **Trump Management in Double-Dummy Bridge: Trump Guarantees and the Cost of Drawing First**, by Te Niu and Jiahuizi Peng.

The current experiment compares unrestricted optimal play, \(V\), with optimal play under the draw-first restriction, \(V_D\), on the same 3,000 complete deals. Both partnerships optimise every permitted choice, including all 13 West opening cards. The difference is \(\Delta_D=V-V_D\). The original four fixed rules are retained only as auxiliary comparisons.

## Reproduce the paper's statistics and figures

Python 3.13 was used; analysis is portable. Install the two pinned dependencies and run:

```powershell
python -m pip install -r requirements.txt
python reproduce.py
```

This checks the 3,000 complete hands, all 39,000 unrestricted opening values, all restricted answers, four auxiliary-rule target tables, solver/input hashes, and the paired-value inequalities. It regenerates the two current numerical figures in `figures/` and the full statistics in `generated/summary.json`:

- Mean cost: **0.607 tricks**; positive cost: **1,250/3,000 (41.67%)**; maximum observed: **5 tricks**.
- At target ten: **1,010** unrestricted guarantees and **780** draw-first guarantees; **230/3,000 (7.67 percentage points)** lost.
- The loss histogram, all thirteen target thresholds, conditional trump-count groups and four auxiliary comparisons are recomputed from the supplied data.

The `contract_classes` entries in `generated/summary.json` reproduce the four-case table for each contract target \(r=7,\ldots,13\). The count bound is computed directly as \(L=\max\{\max(t_N,t_S)-t_E-t_W,0\}\) before any card is played. The classes \(r\le L\), \(L<r\le V_D\), \(V_D<r\le V\), and \(V<r\) contain **0, 780, 230, and 1,990** deals at \(r=10\). At \(r=7\), the count certificate alone settles **3** deals. These summaries use the existing exact values and require no new searches.

These are exact outcomes for the supplied seed-20261109 cohort, conditioned on an initial NS spade fit of at least eight. They are sample statistics, not universal probabilities. Every deal starts with all 52 cards, before West leads. There are no unresolved reference answers; an unknown fresh answer is never counted as a defeat.

## Fresh optimal searches

Fresh searches require **Windows x64** and use the two bundled DDS DLLs. No compiler is needed for the main paired experiment:

```powershell
python reproduce.py --solve --workers 4 --seconds 180
python reproduce.py --resume --workers 2 --seconds 600
python reproduce.py --case
```

`--solve` recomputes all unrestricted opening values and all 3,000 restricted-optimal values. `--resume` retries unresolved restricted answers. `--case` independently checks every legal opening in the complete ten-versus-nine construction and verifies \(V=10\), \(V_D=9\), \(\Delta_D=1\). Fresh outputs go to `generated/`; supplied reference inputs are unchanged.

Resume files pin the input, DLL, patch and search-code hashes. Changed or missing fingerprints are rejected; use a new `--solve` run after changing the experiment.

A quick native smoke check is:

```powershell
python reproduce.py --solve --limit 5 --workers 1 --seconds 60 --case
```

To freshly recompute the four slower auxiliary fixed-rule comparisons as well:

```powershell
python reproduce.py --solve --auxiliary --workers 4 --seconds 180
python reproduce.py --resume --auxiliary --workers 2 --seconds 600
```

This optional step uses the x64 C# compiler included with Windows .NET Framework. Increase the budget and resume if necessary; runtime varies substantially between deals.

## What the restriction changes

When an NS hand leads a trick, it must lead a trump if it holds a trump and EW still has at least one trump. Otherwise every legal card remains available. Following suit, card ranks, later adaptation and all defensive choices remain optimised. The fixed rule `D` in the auxiliary table is one particular strategy; it is distinct from the entire restricted strategy set whose optimum is \(V_D\).

## Solver source and licenses

Independent legal-card enumeration checks both native solvers on the original 49 one-to-four-trick endings. The extended option adds the original 100 five/six-trick endings (149 altogether) and is much slower:

```powershell
python src/verify_small.py
python src/verify_small.py --extended
```

The unrestricted DLL is DDS 2.9 distributed with endplay 0.5.12. `src/patch_dds.py` is the complete modification to official DDS v2.9.0: it changes only the NS lead generator and disables unrestricted tactical shortcuts while the restriction can still matter. `src/data/reference.json` pins the upstream source archive, DLLs, patch, and canonical inputs. The DDS and endplay licenses are in `src/vendor/`.

An optional rebuild uses a Zig C++ compiler (the supplied restricted DLL used Zig 0.17.1):

```powershell
.\src\build_native.ps1 -ZigPath C:\path\to\zig.exe
```

The script downloads the official, SHA-256-pinned DDS source, applies the supplied patch, and builds the DLL. Compiler archives, upstream build trees, old optimal-play traces, old figures, exception-budget experiments and caches are excluded.

ChatGPT/Codex assisted with implementation, analysis, figures and verification. DDS/endplay remain their authors' work. Students should disclose the actual assistance used in the coursework.
