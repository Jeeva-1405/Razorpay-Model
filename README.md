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

_Run with `gemini-3.6-flash` via `google-generativeai` SDK. 4 of 9 LLM calls returned
real transaction-specific reasoning; the remaining 5 hit the free-tier RPM cap and fell
back to the deterministic heuristic. All failures are logged verbatim in the audit trail.
Upgrade to a paid Gemini API tier to eliminate rate-limit fallback._

| Metric | Value |
|---|---|
| Settlements matched | `46 / 55 (83.6%)` |
| Matched by rules layer | `42` |
| Matched by LLM layer | `4` |
| Accuracy on matches made | `100.0%` |
| Recall (of all real matches) | `86.8%` |
| Exceptions logged | `24` |

## How to run

### Windows (Automated)

Simply run the batch file in the root directory:
```cmd
run.bat
```
This script will automatically verify Python is installed, activate any local virtual environment (like `.venv` or `venv`) if found, load or prompt you for a `GEMINI_API_KEY` (allowing you to press Enter to run in heuristic fallback mode), verify dependencies, and execute all reconciliation phases sequentially.

### macOS / Linux / Manual

```bash
pip install -r requirements.txt
python src/generate_data.py     # creates data/ledger.csv, settlement.csv, ground_truth.csv
export GEMINI_API_KEY=...       # free key from aistudio.google.com — falls back to a heuristic without it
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
  calibration.py       confidence calibration report generator
  review_exceptions.py interactive CLI review for exceptions
output/         matches.csv, exceptions.csv, audit_log.json
```

## CSV Schema Requirements

To run this pipeline against custom datasets, ensure your files match the following schemas:

### Ledger CSV (`ledger.csv`)
*   `txn_id` (String): Unique transaction identifier.
*   `order_id` (String): Order reference identifier.
*   `amount` (Float): Gross transaction amount.
*   `payment_date` (ISO Date: `YYYY-MM-DD`): Date the payment occurred.
*   `customer_ref` (String): Reference to the customer (optional).

### Settlement CSV (`settlement.csv`)
*   `settlement_id` (String): Unique settlement line identifier.
*   `order_ref` (String): Order identifier (can be fuzzy or batch reference).
*   `net_amount` (Float): Net transaction amount received (usually gross minus gateway fees).
*   `settle_date` (ISO Date: `YYYY-MM-DD`): Date the settlement settled.
*   `batch_id` (String): Optional batch identifier for grouped payments.

### Ground Truth CSV (`ground_truth.csv` - optional, for evaluation only)
*   `settlement_id` (String): Settlement ID.
*   `txn_ids` (String): Pipe-separated internal transaction IDs (e.g., `TXN123|TXN456`).

---

## Extras

The following scripts enhance the core reconciliation pipeline:

1.  **Confidence Calibration Report (`src/calibration.py`)**
    *   **Purpose**: Validates whether the LLM's confidence scores accurately reflect matching accuracy (e.g., do high-confidence matches translate to higher accuracy?).
    *   **How to run**: `python src/calibration.py` (after reconciliation). It buckets matches into `0.75-0.85`, `0.85-0.95`, and `0.95-1.0` confidence bands, calculates accuracy against ground truth, flags small samples (fewer than 3), and outputs to `output/calibration_report.csv`.

2.  **Configurable File Paths (`--ledger`, `--settlement`, `--ground-truth`)**
    *   **Purpose**: Point the reconciliation and evaluation scripts at a different dataset without editing source code.
    *   **How to run**: Add `--ledger <path>`, `--settlement <path>`, or `--ground-truth <path>` to `reconcile.py` or `evaluate.py`. Default values ensure the pipeline runs out-of-the-box on simulated data if flags are omitted.

3.  **Human-in-the-Loop Exception Review (`src/review_exceptions.py`)**
    *   **Purpose**: Simulates a real-world scenario where finance operators manually audit reconciliation exceptions.
    *   **How to run**: `python src/review_exceptions.py`. An interactive CLI loops through logged exceptions, allowing operators to approve, manually resolve by entering a match ID and note, or skip them. State is saved progressively to `output/exceptions_reviewed.csv`, supporting Ctrl+C interrupts.

---

## Web UI

A local web application is available to run and visualize the reconciliation process interactively:

### Windows (Automated)

Simply run the batch file in the root directory:
```cmd
run_web.bat
```
This script will automatically detect and activate any virtual environment, prompt or load your `GEMINI_API_KEY`, install/verify dependencies (including Flask), launch your default browser to `http://localhost:5000`, and start the Flask web server.

### macOS / Linux / Manual

1.  **Install dependencies**:
    ```bash
    pip install -r requirements.txt
    ```
2.  **Start the server**:
    ```bash
    python app.py
    ```
3.  **Access the application**:
    Open [http://localhost:5000](http://localhost:5000) in your web browser.



