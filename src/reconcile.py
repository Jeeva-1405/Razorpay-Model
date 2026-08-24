"""
Two-layer reconciliation engine.

Layer 1 (rules):   exact order_id + amount-within-fee-tolerance + date window.
                    Fast, deterministic, explainable. Clears the easy majority.

Layer 2 (LLM):      for whatever Layer 1 couldn't resolve, generate plausible
                    candidates (fuzzy id match, or combinations that sum to
                    the settlement amount = batching), then ask an LLM to
                    adjudicate with a confidence score and reasoning.
                    Below the confidence threshold -> exception, not a forced
                    match. If no GEMINI_API_KEY is set, falls back to a
                    deterministic heuristic scorer so the pipeline still runs
                    end-to-end (useful for local dev/demo).

Never forces a match. Every row's fate is logged for the audit trail.

Run: python src/reconcile.py
"""

import argparse
import csv
import itertools
import json
import os

FEE_RATE = 0.021
AMOUNT_TOLERANCE = 1.50     # rupees, rounding slack after fee math
DATE_WINDOW_DAYS = 3        # settle_date must be within [pay_date, pay_date+3]
LLM_CONFIDENCE_THRESHOLD = 0.75
MAX_BATCH_SIZE = 3          # how many ledger rows we'll try combining

DATA_DIR = "data"
OUT_DIR = "output"


def load_csv(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def levenshtein(a, b):
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        prev = cur
    return prev[-1]


def days_between(d1, d2):
    from datetime import date
    return abs((date.fromisoformat(d1) - date.fromisoformat(d2)).days)


def expected_net(gross):
    return round(gross * (1 - FEE_RATE), 2)


def within_amount_tolerance(net_amount, gross_sum):
    return abs(net_amount - expected_net(gross_sum)) <= AMOUNT_TOLERANCE


# ---------- Layer 1: rules ----------

def rules_match(settlements, ledger):
    ledger_by_id = {row["order_id"]: row for row in ledger}
    matched_settlement_ids = set()
    matched_txn_ids = set()
    matches = []

    for s in settlements:
        candidate = ledger_by_id.get(s["order_ref"])
        if not candidate or candidate["txn_id"] in matched_txn_ids:
            continue
        gross = float(candidate["amount"])
        if within_amount_tolerance(float(s["net_amount"]), gross) and \
           days_between(s["settle_date"], candidate["payment_date"]) <= DATE_WINDOW_DAYS:
            matches.append({
                "settlement_id": s["settlement_id"],
                "txn_ids": candidate["txn_id"],
                "matched_by": "rule:exact_id_amount_date",
                "confidence": 1.0,
                "reasoning": "Exact order_id match; amount consistent with fee "
                             "deduction; settlement date within window.",
            })
            matched_settlement_ids.add(s["settlement_id"])
            matched_txn_ids.add(candidate["txn_id"])

    return matches, matched_settlement_ids, matched_txn_ids


# ---------- Layer 2: candidate generation ----------

def generate_candidates(settlement, unmatched_ledger):
    """Return a list of candidate ledger-row combinations that could plausibly
    explain this settlement: either a single fuzzy-id match, or a small
    combination whose fee-adjusted sum matches the settlement's net amount."""
    candidates = []
    net = float(settlement["net_amount"])

    # date-eligible ledger rows only
    eligible = [r for r in unmatched_ledger
                if days_between(settlement["settle_date"], r["payment_date"]) <= DATE_WINDOW_DAYS]

    # single-row fuzzy id candidates
    for row in eligible:
        dist = levenshtein(row["order_id"], settlement["order_ref"])
        if dist <= 2 and within_amount_tolerance(net, float(row["amount"])):
            candidates.append({
                "txn_ids": [row["txn_id"]],
                "basis": f"fuzzy order_ref match (edit distance {dist})",
            })

    # batched combinations (only if not already explained by a single row,
    # and only up to MAX_BATCH_SIZE to keep this tractable)
    if not candidates:
        for size in range(2, MAX_BATCH_SIZE + 1):
            for combo in itertools.combinations(eligible, size):
                gross_sum = sum(float(r["amount"]) for r in combo)
                if within_amount_tolerance(net, gross_sum):
                    candidates.append({
                        "txn_ids": [r["txn_id"] for r in combo],
                        "basis": f"{size}-row batch sums to settlement net amount",
                    })

    return candidates


# ---------- Layer 2: adjudication (LLM, with a deterministic fallback) ----------

def llm_adjudicate(settlement, candidate):
    """Ask an LLM to confirm/reject a candidate match with reasoning + confidence.
    Falls back to a deterministic heuristic if no API key is configured, so the
    pipeline still runs end-to-end without external calls."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return _heuristic_adjudicate(settlement, candidate)

    import time
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    prompt = (
        "You are reconciling a bank settlement against candidate internal "
        "payment record(s). Decide if they represent the same underlying "
        "transaction(s). Reply with ONLY a JSON object, no markdown fences: "
        '{"match": true/false, "confidence": 0.0-1.0, "reasoning": "..."}\n\n'
        f"Settlement: {json.dumps(settlement)}\n"
        f"Candidate basis: {candidate['basis']}\n"
        f"Candidate ledger txn_ids: {candidate['txn_ids']}\n"
    )

    last_err = None
    for attempt in range(3):
        try:
            resp = client.models.generate_content(
                model="gemini-3.6-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)
                )
            )
            text = resp.text.strip()
            # Gemini sometimes wraps JSON in ```json fences despite instructions
            if text.startswith("```"):
                text = text.strip("`")
                if text.startswith("json"):
                    text = text[4:]
                text = text.strip()
            parsed = json.loads(text)
            return parsed.get("confidence", 0.0) if parsed.get("match") else 0.0, parsed.get("reasoning", "")
        except Exception as e:
            last_err = e
            err_str = str(e)
            # Retry on 503 (overloaded) or 429 (rate limit) with backoff
            if "503" in err_str or "429" in err_str or "UNAVAILABLE" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                wait = 2 ** attempt  # 1s, 2s, 4s
                time.sleep(wait)
                continue
            break  # Non-retryable error — fall through immediately

    # All retries exhausted or non-retryable error — use heuristic fallback
    conf, reason = _heuristic_adjudicate(settlement, candidate)
    err_summary = _summarise_api_error(last_err)
    return conf, f"[LLM unavailable ({err_summary}), heuristic used] {reason}"



def _summarise_api_error(exc):
    """Return a short, human-readable summary of a Gemini API exception.
    Avoids dumping the full JSON error body (with links, quota metrics, etc.)
    into the reasoning column."""
    if exc is None:
        return "unknown error"
    s = str(exc)
    # Pull the HTTP status code if present (e.g. "429", "503")
    for code in ("429", "503", "401", "403", "404", "500"):
        if code in s:
            labels = {
                "429": "429 Quota exceeded",
                "503": "503 Service unavailable",
                "401": "401 Unauthorised",
                "403": "403 Forbidden",
                "404": "404 Model not found",
                "500": "500 Internal server error",
            }
            return labels[code]
    # Fallback: first 80 chars, no newlines
    brief = s.replace("\n", " ").strip()
    return brief[:80] + ("…" if len(brief) > 80 else "")


def _heuristic_adjudicate(settlement, candidate):
    """Deterministic stand-in for the LLM call, so the demo runs with no API key."""
    basis = candidate["basis"]
    if "batch sums" in basis:
        return 0.85, f"Accepted: {basis}; no closer single-row explanation exists."
    if "fuzzy" in basis:
        return 0.80, f"Accepted: {basis}; amount and date both consistent."
    return 0.50, "Weak evidence; below confidence threshold."


# ---------- main pipeline ----------

def main():
    parser = argparse.ArgumentParser(description="Reconciliation pipeline")
    parser.add_argument("--ledger", default=os.path.join(DATA_DIR, "ledger.csv"), help="Path to ledger CSV")
    parser.add_argument("--settlement", default=os.path.join(DATA_DIR, "settlement.csv"), help="Path to settlement CSV")
    parser.add_argument("--ground-truth", default=os.path.join(DATA_DIR, "ground_truth.csv"), help="Path to ground truth CSV (unused)")
    args = parser.parse_args()

    settlements = load_csv(args.settlement)
    ledger = load_csv(args.ledger)

    matches, matched_settlement_ids, matched_txn_ids = rules_match(settlements, ledger)

    unmatched_settlements = [s for s in settlements if s["settlement_id"] not in matched_settlement_ids]
    audit_log = list(matches)
    exceptions = []

    for s in unmatched_settlements:
        unmatched_ledger = [r for r in ledger if r["txn_id"] not in matched_txn_ids]
        candidates = generate_candidates(s, unmatched_ledger)

        best = None
        for c in candidates:
            confidence, reasoning = llm_adjudicate(s, c)
            if confidence >= LLM_CONFIDENCE_THRESHOLD and (best is None or confidence > best[0]):
                best = (confidence, c, reasoning)

        if best:
            confidence, c, reasoning = best
            matches.append({
                "settlement_id": s["settlement_id"],
                "txn_ids": "|".join(c["txn_ids"]),
                "matched_by": "llm",
                "confidence": round(confidence, 2),
                "reasoning": reasoning,
            })
            matched_settlement_ids.add(s["settlement_id"])
            matched_txn_ids.update(c["txn_ids"])
        else:
            reason = ("no candidate ledger row found within tolerance/date window"
                      if not candidates else
                      "candidates found but confidence below threshold")
            exceptions.append({
                "side": "settlement", "id": s["settlement_id"], "reason": reason,
            })

    # any ledger row never claimed by a match is a failed-payout exception
    for row in ledger:
        if row["txn_id"] not in matched_txn_ids:
            exceptions.append({
                "side": "ledger", "id": row["txn_id"],
                "reason": "no settlement found for this payment (possible failed payout)",
            })

    os.makedirs(OUT_DIR, exist_ok=True)
    _write_csv(f"{OUT_DIR}/matches.csv", matches,
               ["settlement_id", "txn_ids", "matched_by", "confidence", "reasoning"])
    _write_csv(f"{OUT_DIR}/exceptions.csv", exceptions, ["side", "id", "reason"])
    with open(f"{OUT_DIR}/audit_log.json", "w") as f:
        json.dump({"matches": matches, "exceptions": exceptions}, f, indent=2)

    match_rate = len(matched_settlement_ids) / len(settlements) * 100
    print(f"Settlements matched: {len(matched_settlement_ids)}/{len(settlements)} ({match_rate:.1f}%)")
    print(f"  - by rules: {sum(1 for m in matches if m['matched_by'].startswith('rule'))}")
    print(f"  - by LLM/heuristic layer: {sum(1 for m in matches if m['matched_by'] == 'llm')}")
    print(f"Exceptions logged: {len(exceptions)}")
    print(f"\nOutputs written to {OUT_DIR}/: matches.csv, exceptions.csv, audit_log.json")
    print("Run src/evaluate.py to check accuracy against the hidden ground truth.")


def _write_csv(path, rows, fieldnames):
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
