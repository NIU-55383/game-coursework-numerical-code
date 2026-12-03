# Reproduce the bridge report numerics

This folder contains the final data and sources used for the article's two
figures and numerical results, including the complete exact-search source.

## Quick reproduction

Use Python 3.13, with a terminal in this folder:

```powershell
python -m pip install -r requirements.txt
python reproduce.py
```

This recalculates statistics, replays all 3,000 saved optimal games (156,000
card plays), checks all 39,000 openings and 84,000 fixed-rule target answers,
and regenerates both PDF/PNG figures in `figures/`. Summaries are created in
`src/data/` and numerical LaTeX text in `generated/`. It uses the final exact
results supplied here, rather than rerunning the expensive full searches.

## Fresh full search

Requires **Windows x64**, the bundled DDS DLL and the .NET Framework x64 C#
compiler at `%WINDIR%/Microsoft.NET/Framework64/v4.0.30319/csc.exe`. Run in a
copy: fresh searches replace final data and can take substantial time.

```powershell
python reproduce.py --full --workers 4 --seconds 30
```

This compiles the solver and recomputes every opening, optimal path and all
four fixed rules against all legal defensive continuations. If target queries
time out, the command stops before plotting. Increase budgets and retry:

```powershell
python reproduce.py --resume --workers 2 --seconds 180
```

Repeat if necessary. **Unknown (`-1`) is never failure (`0`)**; success is `1`.
Retries retain certified answers and require overlapping answers to agree.
The C# source is the final reduced-cache-key solver; game rules are unchanged.

## Inputs and dependencies

The six files in `src/data/` are canonical deals, unrestricted deal values,
all opening values, complete optimal paths, lead alternatives and final
four-rule answers. The seed-20261109 sample has 3,000 deals conditional on
an NS spade fit of at least eight. The game starts before West's opening
lead, with four public hands; South declares, spades are trumps and targets
are `r=7,...,13`. Four rules are implemented in `src/PolicyRules.cs`.

`src/vendor/dds.dll` is DDS 2.9 (Bo Haglund and contributors), supplied through
endplay 0.5.12 (Dominic Price and contributors). Their Apache 2.0 and MIT
licences are alongside the DLL. The full endplay package is not needed.
NumPy and Matplotlib are installed separately under their own licences.

The coursework permits optional code submission in any language. This layout
is supplied for convenience. ChatGPT/Codex assisted with implementation,
workflows, validation, figures, packaging and documentation; third-party
DDS/endplay remain their authors' work. The group must verify the work,
disclose assistance in its report and write the report in its own words.
