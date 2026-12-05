# Numerical reproduction

Python 3.13; 3,000 full deals; seed `20261109`.

```powershell
python -m pip install -r requirements.txt
python reproduce.py
```

Outputs: `generated/summary.json` and `figures/`.

Fresh searches (Windows x64):

```powershell
python reproduce.py --solve --workers 4 --seconds 180
python reproduce.py --resume --workers 2 --seconds 600
python reproduce.py --case
```

Add `--auxiliary` to recompute the four fixed policies.
DDS/endplay licences: `src/vendor/`.
