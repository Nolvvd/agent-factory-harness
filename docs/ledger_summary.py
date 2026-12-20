"""Figures for RESULTS.md §1c, computed only from a ledger file. Usage (repo root):
    uv run python docs/ledger_summary.py ledger/larkspur-pantry-7a1a07.jsonl"""
import collections, json, sys
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
keys = collections.Counter()
for r in rows:
    keys[(r["stage"] == "delivery", tuple(sorted(r)))] += 1
for (is_d, ks), n in keys.items():
    print(("delivery" if is_d else "stage") + f" rows ({n}): " + ", ".join(ks))
stages = collections.defaultdict(lambda: [0, 0.0, 0.0, set()])
for r in rows:
    s = stages[r["stage"]]; s[0] += 1; s[1] += r.get("cost_usd") or 0; s[2] += r.get("seconds") or 0; s[3].add(r.get("model"))
for k, (n, c, sec, ms) in stages.items():
    print(f"{k}: rows={n} model={sorted(ms)} cost_usd={c:.4f} seconds={sec:.1f}")
d = [r for r in rows if r["stage"] == "delivery"]
model_rows = [r for r in rows if r.get("model") not in (None, "none")]
print(f"rows with a model: {len(model_rows)}; rows with model 'none': {len(rows) - len(model_rows)}")
print(f"deliveries: {len(d)}, model calls: {sum(r.get('calls', 0) for r in d)}, "
      f"tokens in/out: {sum(r.get('input_tokens', 0) for r in d)}/{sum(r.get('output_tokens', 0) for r in d)}")
c = [r["cost_usd"] for r in d]
print(f"cost per delivery: mean {sum(c)/len(c):.5f}, min {min(c):.6f}, max {max(c):.6f}, total {sum(c):.4f}")
print(f"deliveries with more than one model call: {sum(1 for r in d if r.get('calls', 0) > 1)}")
print("fallback count: not recorded (no field in the ledger)")
