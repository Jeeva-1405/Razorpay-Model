"""
Checks output/matches.csv against data/ground_truth.csv.

This is the step most people skip -- a high "match rate" is meaningless if
some of those matches are wrong. Since we generated the data ourselves, we
can verify: of the matches we made, how many are actually correct?

Run: python src/evaluate.py   (after generate_data.py and reconcile.py)
"""

import argparse
import csv
import json
import os


def load_csv(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def main():
    parser = argparse.ArgumentParser(description="Evaluate reconciliation results")
    parser.add_argument("--ledger", default=os.path.join("data", "ledger.csv"), help="Path to ledger CSV (unused)")
    parser.add_argument("--settlement", default=os.path.join("data", "settlement.csv"), help="Path to settlement CSV (unused)")
    parser.add_argument("--ground-truth", default=os.path.join("data", "ground_truth.csv"), help="Path to ground truth CSV")
    args = parser.parse_args()

    matches = load_csv("output/matches.csv")
    ground_truth = {row["settlement_id"]: set(row["txn_ids"].split("|"))
                     for row in load_csv(args.ground_truth)}

    correct = 0
    wrong = []
    for m in matches:
        settle_id = m["settlement_id"]
        predicted = set(m["txn_ids"].split("|"))
        truth = ground_truth.get(settle_id)
        if truth is None:
            wrong.append((settle_id, predicted, "TRUTH: no match exists (orphan settlement)"))
        elif predicted == truth:
            correct += 1
        else:
            wrong.append((settle_id, predicted, truth))

    total = len(matches)
    accuracy = correct / total * 100 if total else 0

    print(f"Matches made: {total}")
    print(f"Correct:      {correct} ({accuracy:.1f}%)")
    print(f"Wrong:        {len(wrong)}")

    if wrong:
        print("\n--- Incorrect matches (this is your real signal for what to improve) ---")
        for settle_id, predicted, truth in wrong:
            print(f"  {settle_id}: predicted {predicted} | truth: {truth}")

    # recall: what fraction of all real settlement->ledger relationships did we find
    total_truth = len(ground_truth)
    found_correctly = correct
    recall = found_correctly / total_truth * 100 if total_truth else 0
    print(f"\nRecall (of {total_truth} real matches, how many we correctly found): {recall:.1f}%")
    print("\nReport BOTH accuracy and recall in your README -- a system that only")
    print("attempts easy matches can have high accuracy but low recall.")

    summary = {
        "matches_made": total,
        "correct": correct,
        "accuracy_pct": accuracy,
        "recall_pct": recall,
        "total_ground_truth": total_truth,
        "wrong_count": len(wrong)
    }
    os.makedirs("output", exist_ok=True)
    with open("output/evaluation_summary.json", "w") as f:
        json.dump(summary, f, indent=2)


if __name__ == "__main__":
    main()
