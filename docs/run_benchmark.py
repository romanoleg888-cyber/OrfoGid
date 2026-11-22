import json
import time
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent
CASES = json.loads((ROOT / "benchmark-30.json").read_text(encoding="utf-8"))
OUT = ROOT / "benchmark-results.json"
URL = "http://127.0.0.1:5000/check"
results = []
start = time.time()
for i, case in enumerate(CASES, 1):
    t0 = time.time()
    try:
        response = requests.post(URL, json={"text": case["text"]}, timeout=240)
        data = response.json()
        actual = data.get("corrected", "")
        results.append({
            "id": case["id"], "input": case["text"], "expected": case["expected"],
            "actual": actual, "errors": data.get("errors", []),
            "http_status": response.status_code, "exact_match": actual == case["expected"],
            "seconds": round(time.time() - t0, 2), "error": data.get("error")
        })
    except Exception as exc:
        results.append({
            "id": case["id"], "input": case["text"], "expected": case["expected"],
            "actual": "", "errors": [], "http_status": 0, "exact_match": False,
            "seconds": round(time.time() - t0, 2), "error": str(exc)
        })
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{i}/{len(CASES)}: HTTP {results[-1]['http_status']} exact={results[-1]['exact_match']} {results[-1]['seconds']}s", flush=True)

positive = [r for r in results if r["id"] <= 20]
negative = [r for r in results if r["id"] > 20]
summary = {
    "cases": len(results),
    "exact_matches": sum(r["exact_match"] for r in results),
    "exact_accuracy_percent": round(100 * sum(r["exact_match"] for r in results) / len(results), 1),
    "positive_cases": len(positive),
    "positive_exact_matches": sum(r["exact_match"] for r in positive),
    "clean_cases": len(negative),
    "clean_unchanged": sum(r["exact_match"] for r in negative),
    "total_seconds": round(time.time() - start, 1)
}
( ROOT / "benchmark-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("SUMMARY " + json.dumps(summary, ensure_ascii=False), flush=True)
