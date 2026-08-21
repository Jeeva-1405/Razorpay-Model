import csv
import os
import sys

def load_csv(path):
    with open(path) as f:
        return list(csv.DictReader(f))

def save_csv(path, rows, fieldnames):
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

def main():
    exceptions_path = os.path.join("output", "exceptions.csv")
    reviewed_path = os.path.join("output", "exceptions_reviewed.csv")

    if not os.path.exists(exceptions_path):
        print(f"[ERROR] Exceptions file not found at '{exceptions_path}'. Please run reconciliation first.")
        return

    exceptions = load_csv(exceptions_path)
    
    # Load existing reviews if the file already exists, allowing the user to resume progress
    existing_reviews = {}
    if os.path.exists(reviewed_path):
        try:
            for row in load_csv(reviewed_path):
                key = (row["side"], row["id"])
                existing_reviews[key] = {
                    "reviewer_decision": row.get("reviewer_decision", ""),
                    "manual_match_id": row.get("manual_match_id", ""),
                    "reviewer_note": row.get("reviewer_note", "")
                }
        except Exception:
            # If the file is corrupt or unreadable, start fresh
            pass

    decisions = []
    
    print("====================================================")
    print("      HUMAN-IN-THE-LOOP EXCEPTION REVIEW CLI")
    print("====================================================")
    print("Press Ctrl+C at any time to save progress and exit.\n")

    try:
        for idx, exc in enumerate(exceptions, 1):
            key = (exc["side"], exc["id"])
            
            # Skip prompting if this entry has already been reviewed in a previous session
            if key in existing_reviews and existing_reviews[key]["reviewer_decision"] in ["approved", "resolved", "skipped"]:
                dec = existing_reviews[key]
                decisions.append({
                    "side": exc["side"],
                    "id": exc["id"],
                    "reason": exc["reason"],
                    "reviewer_decision": dec["reviewer_decision"],
                    "manual_match_id": dec["manual_match_id"],
                    "reviewer_note": dec["reviewer_note"]
                })
                continue

            print(f"Exception {idx}/{len(exceptions)}:")
            print(f"  Side:   {exc['side']}")
            print(f"  ID:     {exc['id']}")
            print(f"  Reason: {exc['reason']}")
            
            while True:
                choice = input("Action ([a]pprove as genuine / [r]esolve manually / [s]kip): ").strip().lower()
                if choice in ['a', 'approve']:
                    decision = "approved"
                    match_id = ""
                    note = ""
                    print("-> Approved as genuine exception.\n")
                    break
                elif choice in ['r', 'resolve']:
                    decision = "resolved"
                    match_id = input("  Enter matching transaction ID: ").strip()
                    note = input("  Enter reason/note for manual match: ").strip()
                    print(f"-> Manually matched to {match_id}.\n")
                    break
                elif choice in ['s', 'skip']:
                    decision = "skipped"
                    match_id = ""
                    note = ""
                    print("-> Skipped for now.\n")
                    break
                else:
                    print("Invalid input. Please choose 'a', 'r', or 's'.")

            decisions.append({
                "side": exc["side"],
                "id": exc["id"],
                "reason": exc["reason"],
                "reviewer_decision": decision,
                "manual_match_id": match_id,
                "reviewer_note": note
            })
            
        print("All exceptions processed!")

    except KeyboardInterrupt:
        print("\n\n[INFO] Session interrupted by user. Saving progress made so far...")
        # Add remaining unreviewed exceptions to the saved list to preserve them
        reviewed_keys = {(d["side"], d["id"]) for d in decisions}
        for exc in exceptions:
            key = (exc["side"], exc["id"])
            if key not in reviewed_keys:
                dec = existing_reviews.get(key, {"reviewer_decision": "unreviewed", "manual_match_id": "", "reviewer_note": ""})
                decisions.append({
                    "side": exc["side"],
                    "id": exc["id"],
                    "reason": exc["reason"],
                    "reviewer_decision": dec.get("reviewer_decision", "unreviewed"),
                    "manual_match_id": dec.get("manual_match_id", ""),
                    "reviewer_note": dec.get("reviewer_note", "")
                })

    fieldnames = ["side", "id", "reason", "reviewer_decision", "manual_match_id", "reviewer_note"]
    save_csv(reviewed_path, decisions, fieldnames)
    print(f"Reviewed exceptions successfully saved to: {reviewed_path}")

if __name__ == "__main__":
    main()
