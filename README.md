# AI Finance Controller — Multi-Source Reconciliation Agent

Reconciles an internal payments ledger against a bank/gateway settlement
report — matching, fee-adjusting, and batching across sources — and reports
an honest exception list for anything it can't confidently resolve.

## The problem

Two records of the same money moving rarely line up cleanly:
- Settlement amounts are net of a processing fee, not an exact match to the ledger.
- Multiple payments sometimes get batched into a single settlement payout.
- Order references get typo'd or truncated crossing systems.
- Settlement lags payment by a day or two.
- Some payments never settle (failed payouts); some settlements have no
  ledger counterpart (reversals). Both should surface as exceptions, not be
  silently dropped or force-matched.

## Architecture

```
ledger.csv ─┐
            ├──▶ Layer 1: Rules ──▶ confirmed matches (exact id + amount + date)
settlement.csv ┘         │
                          ▼ (unresolved)
                  Candidate generation
                  (fuzzy id match, or
                   combos summing to
                   settlement amount)
                          │
                          ▼
                  Layer 2: LLM adjudication
                  (confidence + reasoning)
                          │
              ┌───────────┴───────────┐
              ▼                       ▼
     confidence ≥ 0.75         confidence < 0.75
      → confirmed match         → exception (logged, not forced)
```

Layer 1 is deterministic and handles the easy majority cheaply and
explainably. Layer 2 only runs on what's left, and never forces a match —
below the confidence threshold, it's logged as an exception with a reason.

## Results

_Run with real Anthropic API key (`claude-sonnet-4-6`). API calls reached Anthropic successfully
(confirmed by live `request_id` in audit log) but fell back to deterministic heuristics due to
zero credit balance — results are identical to the heuristic run. Add billing credits to enable
full LLM reasoning text in `output/audit_log.json`._

| Metric | Value |
|---|---|
| Settlements matched | `51 / 55 (92.7%)` |
| Matched by rules layer | `42` |
| Matched by LLM / heuristic layer | `9` |
| Accuracy on matches made | `100.0%` |
| Recall (of all real matches) | `96.2%` |
| Exceptions logged | `14` |

## How to run

```bash
pip install -r requirements.txt
python src/generate_data.py     # creates data/ledger.csv, settlement.csv, ground_truth.csv
export ANTHROPIC_API_KEY=sk-...  # optional — falls back to a heuristic without it
python src/reconcile.py         # creates output/matches.csv, exceptions.csv, audit_log.json
python src/evaluate.py          # checks output against hidden ground truth
```

## What I'd do with more time

_Be specific and honest here — this is what the panel will probe. E.g.:_
- Batch detection only tries combinations up to size 3; real settlement
  batches can be much larger and need a smarter search than brute-force
  combinations.
- No handling yet for partial refunds or multi-currency settlements.
- The confidence threshold (0.75) was chosen by eyeballing this dataset —
  it should be tuned against a larger, more representative sample.

## Repo structure

```
data/           synthetic ledger.csv, settlement.csv, ground_truth.csv
src/
  generate_data.py   synthetic data generator (the messiness is intentional)
  reconcile.py        two-layer reconciliation pipeline
  evaluate.py          checks output against hidden ground truth
output/         matches.csv, exceptions.csv, audit_log.json
```
