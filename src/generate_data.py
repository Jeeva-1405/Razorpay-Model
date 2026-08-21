"""
Generates two synthetic financial datasets for the reconciliation exercise:

  - ledger.csv       : internal payments ledger (what we think happened)
  - settlement.csv   : bank/gateway settlement report (what actually got paid out)
  - ground_truth.csv : hidden mapping of settlement_id -> ledger txn_ids
                        (NEVER fed into the matcher — used only by evaluate.py)

The messiness is intentional and mirrors real reconciliation pain:
  1. Settlement amount = ledger amount minus a processing fee (not an exact match)
  2. Some settlements batch multiple ledger transactions into one payout line
  3. Some order references get truncated / typo'd on the settlement side
  4. Settlement date lags payment date by 1-2 days
  5. A few ledger transactions never settle (failed payout) -> should end up
     as honest exceptions, not forced matches
  6. A few settlement lines have no matching ledger row at all (e.g. a refund
     reversal) -> also an honest exception
  7. A couple of duplicate ledger rows (double-submitted, later reversed)

Run: python src/generate_data.py
"""

import csv
import os
import random
import string
from datetime import date, timedelta

random.seed(42)  # reproducible dataset

N_LEDGER = 60
FEE_RATE = 0.021  # 2.1% processing fee, matches Razorpay-style pricing
START_DATE = date(2026, 8, 1)

OUT_DIR = "data"


def rand_id(prefix, n=10):
    body = "".join(random.choices(string.digits, k=n))
    return f"{prefix}{body}"


def typo(order_id):
    """Simulate a truncated or mildly corrupted reference on the bank side."""
    if random.random() < 0.5:
        return order_id[:-2]  # truncated
    idx = random.randrange(len(order_id))
    chars = list(order_id)
    chars[idx] = random.choice(string.digits)
    return "".join(chars)  # single digit corrupted


def main():
    ledger_rows = []
    for i in range(N_LEDGER):
        txn_id = rand_id("TXN", 8)
        order_id = rand_id("ORD", 8)
        amount = round(random.uniform(500, 45000), 2)
        pay_date = START_DATE + timedelta(days=random.randint(0, 20))
        ledger_rows.append({
            "txn_id": txn_id,
            "order_id": order_id,
            "amount": amount,
            "payment_date": pay_date.isoformat(),
            "customer_ref": rand_id("CUST", 6),
        })

    # a couple of duplicate ledger rows (double-submitted then reversed) --
    # a realistic wrinkle your matcher should not silently double count
    for _ in range(2):
        dup = dict(random.choice(ledger_rows))
        dup["txn_id"] = rand_id("TXN", 8)
        ledger_rows.append(dup)

    settlement_rows = []
    ground_truth = []  # settlement_id -> list of ledger txn_ids

    # partition ledger rows into: normal 1:1 (70%), batched (10%),
    # id-typo'd (10%), never settles / failed payout (10%)
    pool = ledger_rows.copy()
    random.shuffle(pool)

    n = len(pool)
    n_batch_group = max(1, int(n * 0.10) // 2)  # pairs to batch together
    n_typo = int(n * 0.10)
    n_missing = int(n * 0.10)

    idx = 0
    batched_pairs = pool[idx: idx + n_batch_group * 2]
    idx += n_batch_group * 2
    typo_rows = pool[idx: idx + n_typo]
    idx += n_typo
    missing_rows = pool[idx: idx + n_missing]
    idx += n_missing
    normal_rows = pool[idx:]

    # normal 1:1 settlements
    for row in normal_rows:
        settle_id = rand_id("STL", 8)
        pay_date = date.fromisoformat(row["payment_date"])
        settle_date = pay_date + timedelta(days=random.choice([1, 2]))
        net = round(row["amount"] * (1 - FEE_RATE), 2)
        settlement_rows.append({
            "settlement_id": settle_id,
            "order_ref": row["order_id"],
            "net_amount": net,
            "settle_date": settle_date.isoformat(),
            "batch_id": "",
        })
        ground_truth.append({"settlement_id": settle_id, "txn_ids": row["txn_id"]})

    # id-typo'd settlements (still 1:1, but order_ref is corrupted)
    for row in typo_rows:
        settle_id = rand_id("STL", 8)
        pay_date = date.fromisoformat(row["payment_date"])
        settle_date = pay_date + timedelta(days=random.choice([1, 2]))
        net = round(row["amount"] * (1 - FEE_RATE), 2)
        settlement_rows.append({
            "settlement_id": settle_id,
            "order_ref": typo(row["order_id"]),
            "net_amount": net,
            "settle_date": settle_date.isoformat(),
            "batch_id": "",
        })
        ground_truth.append({"settlement_id": settle_id, "txn_ids": row["txn_id"]})

    # batched settlements (two ledger rows -> one settlement line)
    for i in range(0, len(batched_pairs) - 1, 2):
        a, b = batched_pairs[i], batched_pairs[i + 1]
        settle_id = rand_id("STL", 8)
        latest_pay = max(date.fromisoformat(a["payment_date"]), date.fromisoformat(b["payment_date"]))
        settle_date = latest_pay + timedelta(days=random.choice([1, 2]))
        net = round((a["amount"] + b["amount"]) * (1 - FEE_RATE), 2)
        batch_id = rand_id("BATCH", 6)
        settlement_rows.append({
            "settlement_id": settle_id,
            "order_ref": batch_id,  # bank only gives you the batch ref, not order refs
            "net_amount": net,
            "settle_date": settle_date.isoformat(),
            "batch_id": batch_id,
        })
        ground_truth.append({"settlement_id": settle_id, "txn_ids": f"{a['txn_id']}|{b['txn_id']}"})

    # missing_rows: intentionally produce NO settlement line (failed payout)
    # -> these ledger rows should end up in your matcher's exception list

    # a couple of orphan settlements with no ledger counterpart (e.g. a
    # reversal credit) -> also should end up as an exception, not forced
    for _ in range(2):
        settle_id = rand_id("STL", 8)
        settlement_rows.append({
            "settlement_id": settle_id,
            "order_ref": rand_id("ORD", 8),  # doesn't exist in ledger
            "net_amount": round(random.uniform(500, 5000), 2),
            "settle_date": (START_DATE + timedelta(days=random.randint(0, 22))).isoformat(),
            "batch_id": "",
        })

    random.shuffle(ledger_rows)
    random.shuffle(settlement_rows)

    _write_csv(f"{OUT_DIR}/ledger.csv", ledger_rows,
               ["txn_id", "order_id", "amount", "payment_date", "customer_ref"])
    _write_csv(f"{OUT_DIR}/settlement.csv", settlement_rows,
               ["settlement_id", "order_ref", "net_amount", "settle_date", "batch_id"])
    _write_csv(f"{OUT_DIR}/ground_truth.csv", ground_truth, ["settlement_id", "txn_ids"])

    print(f"ledger.csv:       {len(ledger_rows)} rows")
    print(f"settlement.csv:   {len(settlement_rows)} rows")
    print(f"  - {len(normal_rows)} normal 1:1")
    print(f"  - {len(typo_rows)} with corrupted order_ref")
    print(f"  - {n_batch_group} batched pairs")
    print(f"  - {len(missing_rows)} ledger rows with NO settlement (failed payout)")
    print(f"  - 2 orphan settlements with no ledger counterpart")
    print(f"ground_truth.csv: {len(ground_truth)} rows (DO NOT feed this to your matcher)")


def _write_csv(path, rows, fieldnames):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
