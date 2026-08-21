import os
import json

def main():
    print("===================================================")
    print("   AI Reconciliation Pipeline Diagnostic Tool")
    print("===================================================\n")
    
    # 1. Check environment variable
    api_key = os.environ.get("GEMINI_API_KEY")
    if api_key:
        masked = api_key[:6] + "..." + api_key[-4:] if len(api_key) > 10 else "***"
        print(f"[OK] GEMINI_API_KEY is visible in this session: {masked}")
    else:
        print("[WARNING] GEMINI_API_KEY environment variable is NOT set in this session.")
        
    # Check .env file
    if os.path.exists(".env"):
        print("[INFO] Found .env file in root directory.")
        with open(".env") as f:
            for line in f:
                if line.strip().startswith("GEMINI_API_KEY"):
                    parts = line.split("=", 1)
                    if len(parts) > 1:
                        val = parts[1].strip().strip('"').strip("'")
                        if val:
                            masked_env = val[:6] + "..." + val[-4:] if len(val) > 10 else "***"
                            print(f"[INFO] .env file defines GEMINI_API_KEY: {masked_env}")
                            if not api_key:
                                print("[TIP] Although configured in .env, it is not exported to this terminal's environment.")
                                print("      Using 'run.bat' will automatically load and export the key from .env.")
                        else:
                            print("[WARNING] GEMINI_API_KEY is defined in .env but it is EMPTY.")
    else:
        print("[INFO] No .env file found in root directory.")

    print("\n---------------------------------------------------")
    print("   Analyzing Audit Log (output/audit_log.json)")
    print("---------------------------------------------------\n")

    audit_path = os.path.join("output", "audit_log.json")
    if not os.path.exists(audit_path):
        print(f"[ERROR] Audit log not found at '{audit_path}'.")
        print("        Please run the reconciliation pipeline first to generate the log.")
        return

    try:
        with open(audit_path) as f:
            log = json.load(f)
    except Exception as e:
        print(f"[ERROR] Failed to read or parse audit_log.json: {e}")
        return

    matches = log.get("matches", [])
    llm_matches = [m for m in matches if m.get("matched_by") == "llm"]

    print(f"Total Matches: {len(matches)}")
    print(f"LLM/Heuristic Matches: {len(llm_matches)}")
    print()

    if not llm_matches:
        print("[INFO] No transactions were matched by the LLM/heuristic layer.")
        print("       (All matches were resolved deterministically by Layer 1 rules).")
        return

    real_llm_count = 0
    canned_count = 0
    failed_calls = []

    for i, m in enumerate(llm_matches, 1):
        settle_id = m.get("settlement_id")
        reasoning = m.get("reasoning", "")
        confidence = m.get("confidence", 0.0)
        
        print(f"LLM Match #{i}: Settlement ID: {settle_id} (Confidence: {confidence})")
        print(f"  Reasoning: \"{reasoning}\"")
        
        if "[LLM call failed" in reasoning:
            print("  -> Diagnosis: API call failed! Used heuristic fallback.")
            failed_calls.append((settle_id, reasoning))
            canned_count += 1
        elif reasoning.startswith("Accepted: ") and ("no closer single-row" in reasoning or "amount and date both consistent" in reasoning):
            print("  -> Diagnosis: Canned heuristic sentence. No API key was provided at runtime.")
            canned_count += 1
        else:
            print("  -> Diagnosis: Real Gemini LLM reasoning text detected.")
            real_llm_count += 1
        print()

    print("---------------------------------------------------")
    print("   Diagnostic Summary")
    print("---------------------------------------------------")
    print(f"Real LLM Matches:        {real_llm_count}")
    print(f"Heuristic Fallbacks:     {canned_count}")
    
    if failed_calls:
        print(f"\n[CRITICAL] Detected {len(failed_calls)} failed Gemini API calls:")
        for sid, err in failed_calls:
            print(f"  - Settlement {sid}: {err}")
        print("\n[TIP] Check the error message in brackets above to troubleshoot (e.g. rate limits, invalid key, network).")
    elif canned_count > 0 and not api_key:
        print("\n[TIP] The pipeline used heuristic fallback because GEMINI_API_KEY was empty/not set.")
        print("      Add a valid key to your .env file or environment, then run the pipeline again.")
    elif real_llm_count > 0:
        print("\n[SUCCESS] The Gemini API integration is working correctly! Real LLM matches are present.")

if __name__ == "__main__":
    main()
