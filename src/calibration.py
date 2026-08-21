import csv
import os

def load_csv(path):
    with open(path) as f:
        return list(csv.DictReader(f))

def main():
    matches_path = os.path.join("output", "matches.csv")
    gt_path = os.path.join("data", "ground_truth.csv")
    
    if not os.path.exists(matches_path):
        print(f"[ERROR] Matches file not found at '{matches_path}'. Please run reconciliation first.")
        return
    if not os.path.exists(gt_path):
        print(f"[ERROR] Ground truth file not found at '{gt_path}'.")
        return

    matches = load_csv(matches_path)
    gt_list = load_csv(gt_path)
    ground_truth = {row["settlement_id"]: set(row["txn_ids"].split("|")) for row in gt_list}

    # Filter to matched_by == "llm"
    llm_matches = [m for m in matches if m.get("matched_by") == "llm"]

    # Define confidence buckets: 0.75-0.85, 0.85-0.95, 0.95-1.0
    buckets = {
        "0.75-0.85": {"min": 0.75, "max": 0.85, "include_max": False, "samples": []},
        "0.85-0.95": {"min": 0.85, "max": 0.95, "include_max": False, "samples": []},
        "0.95-1.0": {"min": 0.95, "max": 1.0, "include_max": True, "samples": []}
    }

    for m in llm_matches:
        try:
            conf = float(m["confidence"])
        except ValueError:
            continue
        
        # Determine correctness of the match against ground truth
        settle_id = m["settlement_id"]
        predicted = set(m["txn_ids"].split("|"))
        truth = ground_truth.get(settle_id)
        is_correct = (truth is not None and predicted == truth)
        
        # Assign match to the appropriate confidence bucket
        for name, b in buckets.items():
            if b["include_max"]:
                in_range = (b["min"] <= conf <= b["max"])
            else:
                in_range = (b["min"] <= conf < b["max"])
                
            if in_range:
                b["samples"].append(is_correct)
                break

    # Generate printout and build CSV data structure
    print("====================================================")
    print("            CONFIDENCE CALIBRATION REPORT")
    print("====================================================")
    print(f"{'Confidence Bucket':<20} | {'Sample Count':<12} | {'Accuracy (%)':<30}")
    print("-" * 70)

    report_rows = []
    for name, b in buckets.items():
        samples = b["samples"]
        count = len(samples)
        if count == 0:
            accuracy_str = "N/A (0 samples)"
            pct = "N/A"
        elif count < 3:
            accuracy_str = "too few samples to be meaningful"
            pct = "too few samples to be meaningful"
        else:
            correct_count = sum(1 for x in samples if x)
            pct_val = (correct_count / count) * 100
            accuracy_str = f"{pct_val:.1f}% ({correct_count}/{count} correct)"
            pct = f"{pct_val:.1f}%"
            
        print(f"{name:<20} | {count:<12} | {accuracy_str}")
        report_rows.append({
            "confidence_bucket": name,
            "sample_count": count,
            "accuracy": pct
        })

    # Save output to output/calibration_report.csv
    out_dir = "output"
    os.makedirs(out_dir, exist_ok=True)
    report_path = os.path.join(out_dir, "calibration_report.csv")
    
    with open(report_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["confidence_bucket", "sample_count", "accuracy"])
        writer.writeheader()
        writer.writerows(report_rows)
        
    print(f"\nReport successfully saved to {report_path}")

if __name__ == "__main__":
    main()
