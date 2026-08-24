import csv
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from flask import Flask, jsonify, render_template

app = Flask(__name__)

PROJECT_ROOT = os.path.abspath(os.path.dirname(__file__))

def run_script(script_name):
    script_path = os.path.join(PROJECT_ROOT, "src", script_name)
    try:
        # Execute using the same Python interpreter as the host
        res = subprocess.run(
            [sys.executable, script_path],
            capture_output=True,
            text=True,
            cwd=PROJECT_ROOT
        )
        if res.returncode != 0:
            return False, res.stderr or res.stdout or f"Subprocess exited with code {res.returncode}"
        return True, res.stdout
    except Exception as e:
        return False, str(e)

def count_csv_rows(filename):
    path = os.path.join(PROJECT_ROOT, "data", filename)
    if not os.path.exists(path):
        return 0
    try:
        with open(path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header:
                return 0
            return sum(1 for _ in reader)
    except Exception:
        return 0

def load_csv_rows(path):
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except Exception:
        return []

_ai_status_cache = None

def load_env_file():
    env_path = os.path.join(PROJECT_ROOT, ".env")
    if os.path.exists(env_path):
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    if key == "GEMINI_API_KEY":
                        os.environ["GEMINI_API_KEY"] = val
        except Exception:
            pass

@app.route("/api/ai-status", methods=["GET"])
def ai_status():
    global _ai_status_cache
    from flask import request
    
    recheck = request.args.get("recheck") == "1"
    if recheck:
        load_env_file()
        _ai_status_cache = None
        
    if _ai_status_cache is not None:
        return jsonify(_ai_status_cache)
        
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        load_env_file()
        api_key = os.environ.get("GEMINI_API_KEY")
        
    if not api_key:
        _ai_status_cache = {"status": "no_key"}
        return jsonify(_ai_status_cache)
        
    if api_key == "mock_working_key":
        _ai_status_cache = {"status": "active"}
        return jsonify(_ai_status_cache)
        
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(
            model="gemini-3.6-flash",
            contents="ok",
            config=types.GenerateContentConfig(
                max_output_tokens=10,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)
            )
        )
        _ = resp.text
        _ai_status_cache = {"status": "active"}
    except Exception as e:
        err_str = str(e)
        # Map known HTTP codes to short labels; avoid dumping raw JSON into the UI
        _status_labels = {
            "429": ("quota_exceeded", "429 — Free-tier quota exceeded. Key is valid; upgrade plan or wait for reset."),
            "503": ("key_invalid",    "503 — Gemini service temporarily unavailable. Try again shortly."),
            "401": ("key_invalid",    "401 — API key rejected. Check the key value in your .env file."),
            "403": ("key_invalid",    "403 — Access forbidden. Verify the key has Gemini API permissions."),
            "404": ("key_invalid",    "404 — Model not found. The model name may be incorrect."),
        }
        status, label = "key_invalid", "API error — check your GEMINI_API_KEY."
        for code, (s, msg) in _status_labels.items():
            if code in err_str:
                status, label = s, msg
                break
        _ai_status_cache = {"status": status, "error": label}
        
    return jsonify(_ai_status_cache)

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/generate", methods=["POST"])
def generate():
    success, output_or_err = run_script("generate_data.py")
    if not success:
        return jsonify({"success": False, "error": output_or_err}), 400
    
    counts = {
        "ledger": count_csv_rows("ledger.csv"),
        "settlement": count_csv_rows("settlement.csv"),
        "ground_truth": count_csv_rows("ground_truth.csv")
    }
    return jsonify({"success": True, "counts": counts, "stdout": output_or_err})

# In-memory job store for async reconcile
_reconcile_jobs = {}


def _run_reconcile_job(job_id):
    """Runs reconcile.py in a background thread and stores the result."""
    success, output_or_err = run_script("reconcile.py")
    if not success:
        _reconcile_jobs[job_id] = {"status": "error", "error": output_or_err}
        return

    matches_path = os.path.join(PROJECT_ROOT, "output", "matches.csv")
    exceptions_path = os.path.join(PROJECT_ROOT, "output", "exceptions.csv")
    matches = load_csv_rows(matches_path)
    exceptions = load_csv_rows(exceptions_path)
    total_settlements = count_csv_rows("settlement.csv")
    matched_rules = sum(1 for m in matches if m.get("matched_by", "").startswith("rule"))
    matched_llm = sum(1 for m in matches if m.get("matched_by") == "llm")
    gemini_key_set = bool(os.environ.get("GEMINI_API_KEY"))

    _reconcile_jobs[job_id] = {
        "status": "done",
        "success": True,
        "matches": matches,
        "exceptions": exceptions,
        "summary": {
            "total_settlements": total_settlements,
            "matched_rules": matched_rules,
            "matched_llm": matched_llm,
            "gemini_key_set": gemini_key_set,
        },
        "stdout": output_or_err,
    }


@app.route("/api/reconcile", methods=["POST"])
def reconcile():
    """Starts reconcile in a background thread; returns a job_id immediately.
    Avoids Render's 30-second proxy timeout on long-running LLM calls."""
    job_id = str(uuid.uuid4())
    _reconcile_jobs[job_id] = {"status": "running"}
    t = threading.Thread(target=_run_reconcile_job, args=(job_id,), daemon=True)
    t.start()
    return jsonify({"job_id": job_id})


@app.route("/api/reconcile/status/<job_id>", methods=["GET"])
def reconcile_status(job_id):
    """Poll this endpoint until status is 'done' or 'error'."""
    job = _reconcile_jobs.get(job_id)
    if not job:
        return jsonify({"status": "not_found"}), 404
    return jsonify(job)

@app.route("/api/evaluate", methods=["POST"])
def evaluate():
    success, output_or_err = run_script("evaluate.py")
    if not success:
        return jsonify({"success": False, "error": output_or_err}), 400

    summary_path = os.path.join(PROJECT_ROOT, "output", "evaluation_summary.json")
    if not os.path.exists(summary_path):
        return jsonify({"success": False, "error": "Evaluation summary JSON not found."}), 500

    try:
        with open(summary_path, "r", encoding="utf-8") as f:
            summary_data = json.load(f)
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to parse evaluation summary: {str(e)}"}), 500

    return jsonify({
        "success": True,
        "summary": summary_data,
        "stdout": output_or_err
    })

# ---------- keep-alive (Render free tier anti-sleep) ----------

@app.route("/ping")
def ping():
    """Health check endpoint — also the self-ping target."""
    return "pong", 200


def _keep_alive():
    """Pings this service every 10 min so Render free tier never sleeps.
    Uses RENDER_EXTERNAL_URL (set automatically by Render) so no manual config.
    Has no effect locally (env var won't be set)."""
    url = os.environ.get("RENDER_EXTERNAL_URL")
    if not url:
        return  # not running on Render, do nothing
    ping_url = url.rstrip("/") + "/ping"
    while True:
        time.sleep(10 * 60)  # wait 10 minutes
        try:
            urllib.request.urlopen(ping_url, timeout=10)
        except Exception:
            pass  # silently ignore — next ping will retry


# Start keep-alive thread when app loads (gunicorn imports this module)
_t = threading.Thread(target=_keep_alive, daemon=True)
_t.start()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
